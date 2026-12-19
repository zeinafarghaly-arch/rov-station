from __future__ import annotations

import logging
import math
import time

from pymavlink import mavutil

from rovctl.core.events import Topics
from rovctl.core.messages import Notification, SetModeRequest, TelemetrySnapshot
from rovctl.core.service import Service

log = logging.getLogger(__name__)
mav = mavutil.mavlink

DEFAULTS = {
    "connection": "udpin:0.0.0.0:14550",
    "send_hz": 20.0,
    "heartbeat_timeout_s": 3.0,
    "input_timeout_s": 0.5,
    "command_timeout_s": 3.0,
    "modes": ["MANUAL", "STABILIZE", "ALT_HOLD"],
}


def manual_control_values(axes: dict[str, float]) -> tuple[int, int, int, int]:
    def axis(name: str) -> float:
        return max(-1.0, min(1.0, axes.get(name, 0.0)))

    return (
        round(axis("surge") * 1000),
        round(axis("sway") * 1000),
        round(500 + axis("heave") * 500),
        round(axis("yaw") * 1000),
    )


class MAVLinkService(Service):
    name = "mavlink"

    def __init__(self, bus, settings: dict | None = None) -> None:
        super().__init__(bus)
        self.settings = {**DEFAULTS, **(settings or {})}
        self.connection = None
        self.connected = False
        self.target: tuple[int, int] | None = None  # (system, component)
        self.vehicle_type: int | None = None
        self.last_heartbeat = 0.0
        self.armed: bool | None = None
        self.mode: str | None = None
        self.depth_m: float | None = None
        self.attitude: tuple[float, float, float] | None = None  # roll, pitch, yaw in degrees
        self.battery_v: float | None = None
        self.battery_pct: int | None = None
        self.pending_arm: tuple[bool, float] | None = None  # (wanted, deadline)
        self.pending_mode: tuple[str, float] | None = None
        self._input = None  # latest InputSnapshot
        self._input_lost = False
        self._commands = None
        self._inputs = None

    def setup(self) -> None:
        self._commands = self.bus.subscribe(
            Topics.MAVLINK_ARM,
            Topics.MAVLINK_DISARM,
            Topics.MAVLINK_SET_MODE,
            Topics.INPUT_BUTTON,
            maxsize=100,
        )
        self._inputs = self.bus.subscribe(Topics.INPUT_STATE, maxsize=1)

    def run(self) -> None:
        url = self.settings["connection"]
        log.info("Connecting to MAVLink: %s", url)
        self.connection = mavutil.mavlink_connection(url, source_system=255)
        self._notify("info", "Waiting for MAVLink heartbeat...")

        send_period = 1.0 / float(self.settings["send_hz"])
        next_send = next_heartbeat = next_telemetry = time.monotonic()
        try:
            while not self.stopping:
                self._receive()
                while (event := self._commands.get(timeout=0)) is not None:
                    self._handle_command(event)

                now = time.monotonic()
                self._check_link(now)
                self._check_pending(now)

                if now >= next_send:
                    self._send_motion(now)
                    next_send = max(next_send + send_period, now)
                if now >= next_heartbeat:
                    self.connection.mav.heartbeat_send(
                        mav.MAV_TYPE_GCS, mav.MAV_AUTOPILOT_INVALID, 0, 0, 0
                    )
                    next_heartbeat = now + 1.0
                if self.connected and now >= next_telemetry:
                    self._publish_telemetry()
                    next_telemetry = now + 0.2
                self.wait(0.005)
        finally:
            try:
                self._send_manual({})  # never leave the vehicle with a stale command
            finally:
                self.connected = False
                self.connection.close()
                self.connection = None

    def _receive(self) -> None:
        for _ in range(100):  # bounded, so sending is never starved
            msg = self.connection.recv_match(blocking=False)
            if msg is None:
                return
            kind = msg.get_type()
            source = (msg.get_srcSystem(), msg.get_srcComponent())
            if kind == "HEARTBEAT":
                self._on_heartbeat(msg, source)
            elif source != self.target:
                continue
            elif kind == "AHRS2":
                self.depth_m = -float(msg.altitude)
            elif kind == "ATTITUDE":
                roll, pitch, yaw = (math.degrees(a) for a in (msg.roll, msg.pitch, msg.yaw))
                self.attitude = (round(roll, 1), round(pitch, 1), round(yaw % 360, 1))
            elif kind == "SYS_STATUS":
                volts = msg.voltage_battery
                self.battery_v = round(volts / 1000, 2) if 0 < volts < 65535 else None
                self.battery_pct = msg.battery_remaining if msg.battery_remaining >= 0 else None
            elif kind == "COMMAND_ACK":
                self._on_ack(msg)

    def _on_heartbeat(self, msg, source: tuple[int, int]) -> None:
        if (
            msg.type == mav.MAV_TYPE_GCS
            or msg.autopilot == mav.MAV_AUTOPILOT_INVALID
            or source[1] != mav.MAV_COMP_ID_AUTOPILOT1
        ):
            return
        if self.target is not None and source != self.target:
            return
        self.target = source
        self.vehicle_type = msg.type
        self.last_heartbeat = time.monotonic()
        self.armed = bool(msg.base_mode & mav.MAV_MODE_FLAG_SAFETY_ARMED)
        self.mode = mavutil.mode_string_v10(msg)

        if not self.connected:
            self.connected = True
            self._notify("info", "MAVLink vehicle connected")
            self.connection.mav.request_data_stream_send(
                *self.target, mav.MAV_DATA_STREAM_ALL, 4, 1
            )
        if self.pending_arm and self.armed == self.pending_arm[0]:
            self._notify("info", "Vehicle armed" if self.armed else "Vehicle disarmed")
            self.pending_arm = None
        if self.pending_mode and self.mode == self.pending_mode[0]:
            self._notify("info", f"Flight mode confirmed: {self.mode}")
            self.pending_mode = None

    def _on_ack(self, msg) -> None:
        if msg.result in (mav.MAV_RESULT_ACCEPTED, mav.MAV_RESULT_IN_PROGRESS):
            log.info("Command %s acknowledged (result %s)", msg.command, msg.result)
            return
        if msg.command == mav.MAV_CMD_COMPONENT_ARM_DISARM and self.pending_arm:
            self.pending_arm = None
            self._notify("error", f"Arm/disarm rejected (result {msg.result})")
        elif msg.command == mav.MAV_CMD_DO_SET_MODE and self.pending_mode:
            self.pending_mode = None
            self._notify("error", f"Mode change rejected (result {msg.result})")

    def _handle_command(self, event) -> None:
        if event.topic == Topics.INPUT_BUTTON:
            press = event.payload
            if not press.pressed:
                return
            if press.action == "arm":
                self._arm(True)
            elif press.action == "disarm":
                self._arm(False)
            elif press.action == "mode_next":
                self._set_mode(self._next_mode())
        elif event.topic == Topics.MAVLINK_ARM:
            self._arm(True)
        elif event.topic == Topics.MAVLINK_DISARM:
            self._arm(False)
        elif event.topic == Topics.MAVLINK_SET_MODE:
            request: SetModeRequest = event.payload
            self._set_mode(request.mode)

    def _command(self, command: int, param1: float, param2: float = 0) -> None:
        self.connection.mav.command_long_send(
            *self.target, command, 0, param1, param2, 0, 0, 0, 0, 0
        )

    def _arm(self, wanted: bool) -> None:
        if not self.connected:
            self._notify("warning", "Cannot arm/disarm: vehicle is not connected")
            return
        self.pending_arm = (wanted, time.monotonic() + self.settings["command_timeout_s"])
        self._command(mav.MAV_CMD_COMPONENT_ARM_DISARM, 1 if wanted else 0)

    def _next_mode(self) -> str:
        modes = self.settings["modes"]
        current = self.pending_mode[0] if self.pending_mode else self.mode
        if current not in modes:
            return modes[0]
        return modes[(modes.index(current) + 1) % len(modes)]

    def _set_mode(self, mode: str) -> None:
        if not self.connected:
            self._notify("warning", "Cannot change mode: vehicle is not connected")
            return
        available = mavutil.mode_mapping_byname(self.vehicle_type) or {}
        if mode not in available:
            self._notify("error", f"Unknown mode: {mode}")
            return
        self.pending_mode = (mode, time.monotonic() + self.settings["command_timeout_s"])
        self._command(
            mav.MAV_CMD_DO_SET_MODE, mav.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED, available[mode]
        )

    def _check_pending(self, now: float) -> None:
        if self.pending_arm and now > self.pending_arm[1]:
            self.pending_arm = None
            self._notify("error", "Arm/disarm not confirmed by the vehicle")
        if self.pending_mode and now > self.pending_mode[1]:
            self._notify("error", f"Mode {self.pending_mode[0]} not confirmed by the vehicle")
            self.pending_mode = None

    def _send_motion(self, now: float) -> None:
        for event in self._inputs.drain():
            self._input = event.payload
        stale = (
            self._input is None or now - self._input.ts > self.settings["input_timeout_s"]
        )
        if self._input is not None and stale != self._input_lost:
            self._input_lost = stale
            if stale:
                self._notify("error", "FAILSAFE: operator input lost - sending neutral")
            else:
                self._notify("info", "Operator input restored")
        # Neutral whenever input or link is bad.
        axes = self._input.axes if self.connected and not stale else {}
        self._send_manual(axes)

    def _send_manual(self, axes: dict[str, float]) -> None:
        if self.target is None:  # never heard a vehicle: nowhere to send
            return
        self.connection.mav.manual_control_send(
            self.target[0], *manual_control_values(axes), 0
        )

    def _check_link(self, now: float) -> None:
        if self.connected and now - self.last_heartbeat > self.settings["heartbeat_timeout_s"]:
            self.connected = False
            self.armed = self.mode = self.depth_m = self.attitude = None
            self.battery_v = self.battery_pct = None
            self.pending_arm = self.pending_mode = None
            self._send_manual({})
            self._notify("error", "FAILSAFE: MAVLink heartbeat lost - sending neutral")
            self._publish_telemetry()


    def _publish_telemetry(self) -> None:
        self.bus.publish(
            Topics.MAVLINK_TELEMETRY,
            TelemetrySnapshot(
                armed=self.armed,
                mode=self.mode,
                depth_m=self.depth_m,
                roll_deg=self.attitude[0] if self.attitude else None,
                pitch_deg=self.attitude[1] if self.attitude else None,
                yaw_deg=self.attitude[2] if self.attitude else None,
                battery_v=self.battery_v,
                battery_pct=self.battery_pct,
            ),
        )

    def _notify(self, level: str, message: str) -> None:
        {"info": log.info, "warning": log.warning, "error": log.error}[level](message)
        self.bus.publish(Topics.UI_NOTIFY, Notification(level, message, self.name))
