from __future__ import annotations
import logging
import time

from pymavlink import mavutil

from rovctl.core.service import Service
from rovctl.core.events import Topics
from rovctl.core.messages import Notification, TelemetrySnapshot, SetModeRequest

log = logging.getLogger(__name__)

class MAVLinkService(Service):
    name = "mavlink"

    def __init__(
        self,
        bus,
        connection_string: str = "udpin:0.0.0.0:14550",
    ) -> None:
        super().__init__(bus)

        self.connection_string = connection_string
        self.connection = None
        self.connected = False
        self.last_heartbeat = 0.0
        self.armed = None
        self.mode = None
        self.depth_m = None
        self.pending_armed = None
        self.pending_mode = None
        self.pending_command = None
        self._command_sub = None

    def setup(self) -> None:
        self._command_sub = self.bus.subscribe(
            Topics.MAVLINK_ARM,
            Topics.MAVLINK_DISARM,
            Topics.MAVLINK_SET_MODE,
            maxsize=100,
        )

    def _handle_command(self, event) -> None:
        if not self.connected or self.connection is None:
            log.warning("Cannot send command: vehicle is not connected")
            return

        try:
            if event.topic == Topics.MAVLINK_ARM:
                self.connection.arducopter_arm()
                self.pending_armed = True
                self.pending_command = mavutil.mavlink.MAV_CMD_COMPONENT_ARM_DISARM
                log.info("Arm command sent; waiting for confirmation")

            elif event.topic == Topics.MAVLINK_DISARM:
                self.connection.arducopter_disarm()
                self.pending_armed = False
                self.pending_command = mavutil.mavlink.MAV_CMD_COMPONENT_ARM_DISARM
                log.info("Disarm command sent; waiting for confirmation")

            elif event.topic == Topics.MAVLINK_SET_MODE:
                request: SetModeRequest = event.payload

                available_modes = self.connection.mode_mapping()

                if request.mode not in available_modes:
                    log.warning(
                        "Invalid mode: %s. Available modes: %s",
                        request.mode,
                        list(available_modes.keys()),
                    )
                    return

                self.connection.set_mode(request.mode)
                self.pending_mode = request.mode
                log.info("Mode change requested: %s; waiting for confirmation", request.mode)

        except Exception:
            log.exception("Failed to send MAVLink command")

    def run(self) -> None:
        """Connect and continuously monitor the vehicle heartbeat."""

        try:
            log.info(
                "Connecting to MAVLink: %s",
                self.connection_string,
            )

            self.connection = mavutil.mavlink_connection(
                self.connection_string
            )

            self.bus.publish(
                Topics.UI_NOTIFY,
                Notification(
                    "info",
                    "Waiting for MAVLink heartbeat...",
                    self.name,
                ),
            )

            while not self.stopping:

                if self._command_sub is not None:
                    event = self._command_sub.get(timeout=0)
                    if event is not None:
                        self._handle_command(event)

                message = self.connection.recv_match(
                    blocking=True,
                    timeout=1,
                )
                if message is not None:
                    log.info("Received MAVLink message: %s", message.get_type())
                    if message.get_type() == "HEARTBEAT":
                        self.last_heartbeat = time.monotonic()

                        self.armed = bool(
                            message.base_mode
                            & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED
                        )

                        self.mode = mavutil.mode_string_v10(message)
                        if self.pending_armed is not None:
                            if self.armed == self.pending_armed:
                                log.info("Armed state confirmed: %s", self.armed)
                                self.pending_armed = None

                        if self.pending_mode is not None:
                            if self.mode == self.pending_mode:
                                log.info("Flight mode confirmed: %s", self.mode)
                                self.pending_mode = None
                        
                        if not self.connected:
                            self.connected = True

                            log.info("MAVLink heartbeat received")

                            self.bus.publish(
                                Topics.UI_NOTIFY,
                                Notification(
                                    "info",
                                    "MAVLink vehicle connected",
                                    self.name,
                                ),
                            )
                    elif message.get_type() == "AHRS2":
                        self.depth_m = abs(float(message.altitude))
                        log.info("Depth received: %.2f m", self.depth_m)

                    elif message.get_type() == "COMMAND_ACK":
                        if message.command == self.pending_command:
                            if message.result == mavutil.mavlink.MAV_RESULT_ACCEPTED:
                                log.info(
                                    "Command accepted: %s",
                                    message.command,
                                )
                                self.pending_command = None
                        
                            elif message.result == mavutil.mavlink.MAV_RESULT_IN_PROGRESS:
                                log.info("Command in progress: %s", message.command)

                            else:
                                log.warning(
                                    "Command rejected or not completed. Command: %s, Result: %s",
                                    message.command,
                                    message.result,
                                )
                                self.pending_command = None

                    self.bus.publish(
                        Topics.MAVLINK_TELEMETRY,
                        TelemetrySnapshot(
                            armed=self.armed,
                            mode=self.mode,
                            depth_m=self.depth_m,
                        ),
                    )


                if (
                    self.connected
                    and time.monotonic() - self.last_heartbeat > 3
                ):
                    self.connected = False

                    log.warning("MAVLink heartbeat lost")

                    self.bus.publish(
                        Topics.UI_NOTIFY,
                        Notification(
                            "warning",
                            "MAVLink heartbeat lost",
                            self.name,
                        ),
                    )

        finally:
            self.connected = False

            if self.connection is not None:
                self.connection.close()
                self.connection = None