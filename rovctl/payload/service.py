from __future__ import annotations

import logging
import socket
import time

from ..core.events import Topics
from ..core.messages import Notification, PayloadCommand, PayloadReply, PayloadState
from ..core.service import Service
from . import protocol as P

log = logging.getLogger(__name__)

DEFAULTS = {
    "host": "192.168.2.2",
    "port": 5002,
    "connect_timeout_s": 1.0,
    "heartbeat_s": 1.0,
    "timeout_s": 3.0,  # nothing received from the bridge for this long -> reconnect
    "command_timeout_s": 1.0,
    "backoff_min_s": 0.5,
    "backoff_max_s": 8.0,
}
TOGGLES = {
    "gripper_toggle": (P.GRIPPER_1, P.GRIPPER_CLOSE, P.GRIPPER_OPEN),
    "gripper1_toggle": (P.GRIPPER_1, P.GRIPPER_CLOSE, P.GRIPPER_OPEN),
    "gripper2_toggle": (P.GRIPPER_2, P.GRIPPER_CLOSE, P.GRIPPER_OPEN),
    "pump1_toggle": (P.PUMP_1, P.PUMP_ON, P.PUMP_OFF),
    "pump2_toggle": (P.PUMP_2, P.PUMP_ON, P.PUMP_OFF),
}

DIRECT = {
    "gripper1_open": (P.GRIPPER_1, P.GRIPPER_OPEN),
    "gripper1_close": (P.GRIPPER_1, P.GRIPPER_CLOSE),
    "gripper2_open": (P.GRIPPER_2, P.GRIPPER_OPEN),
    "gripper2_close": (P.GRIPPER_2, P.GRIPPER_CLOSE),
    "pump1_on": (P.PUMP_1, P.PUMP_ON),
    "pump1_off": (P.PUMP_1, P.PUMP_OFF),
    "pump2_on": (P.PUMP_2, P.PUMP_ON),
    "pump2_off": (P.PUMP_2, P.PUMP_OFF),
}

class PayloadService(Service):
    name = "payload"

    def __init__(self, bus, settings: dict | None = None) -> None:
        super().__init__(bus)
        self.cfg = {**DEFAULTS, **(settings or {})}
        self.state = ("disconnected", "")
        self._sock: socket.socket | None = None
        self._seq = 0
        self._pending: dict[int, tuple[PayloadCommand, float]] = {}
        self._last_action: dict[int, int] = {}
        self._inbox = None
        self._warned = False  # one warning per outage, not one per retry

    def setup(self) -> None:
        self._inbox = self.bus.subscribe(Topics.PAYLOAD_COMMAND, Topics.INPUT_BUTTON, maxsize=100)
        self._set_state("disconnected")

    def run(self) -> None:
        cfg = self.cfg
        backoff = cfg["backoff_min_s"]
        while not self.stopping:
            if self._connect():
                self._warned = False
                healthy = self._session()
                self._close()
                if healthy:
                    backoff = cfg["backoff_min_s"]
            elif not self._warned:
                self._warned = True
                where = f"{cfg['host']}:{cfg['port']}"
                self._notify("warning", f"Payload bridge unreachable at {where}")
            if self.stopping:
                break
            self._set_state("disconnected", f"retrying in {backoff:.1f}s")
            self.wait(backoff)
            backoff = min(backoff * 2, cfg["backoff_max_s"])
        self._close()

    def _connect(self) -> bool:
        self._set_state("connecting", f"{self.cfg['host']}:{self.cfg['port']}")
        try:
            sock = socket.create_connection(
                (self.cfg["host"], self.cfg["port"]), timeout=self.cfg["connect_timeout_s"]
            )
        except OSError as exc:
            log.debug("Connect failed: %s", exc)
            return False
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.settimeout(0.05)
        self._sock = sock
        self._pending.clear()
        self._inbox.drain()  # never fire commands that were queued while offline
        self._set_state("bridge", "waiting for microcontroller")
        return True

    def _close(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None

    def _session(self) -> bool:
        parser = P.FrameParser()
        last_rx = next_beat = time.monotonic()
        healthy = False
        try:
            while not self.stopping:
                now = time.monotonic()
                self._send_commands(now)
                if now >= next_beat:
                    self._send(P.PING)
                    next_beat = now + self.cfg["heartbeat_s"]
                try:
                    data = self._sock.recv(1024)
                    if not data:
                        self._notify("warning", "Payload bridge closed the connection")
                        return healthy
                    last_rx = now
                    for frame in parser.feed(data):
                        healthy = True
                        self._on_frame(frame)
                except TimeoutError:
                    pass
                if now - last_rx > self.cfg["timeout_s"]:
                    self._notify("warning", "Payload bridge timed out")
                    return healthy
                self._expire(now)
        except OSError as exc:
            self._notify("warning", f"Payload link error: {exc}")
        return healthy

    # -- frames --------------------------------------------------------------------------

    def _send(self, type_: int, data: bytes = b"") -> int:
        self._seq = self._seq % 255 + 1
        self._sock.sendall(P.encode(P.Frame(self._seq, type_, data)))
        return self._seq

    def _on_frame(self, frame: P.Frame) -> None:
        if frame.type == P.PONG:
            self._set_state("ready")
        elif frame.type == P.REPLY and len(frame.data) == 3:
            status, payload, action = frame.data
            entry = self._pending.pop(frame.seq, None)
            if entry is None:  # reply to a heartbeat: the bridge is telling us the MCU is down
                if status in (P.ERR_LINK_DOWN, P.ERR_NO_RESPONSE):
                    self._set_state("bridge", P.STATUS_NAMES[status])
                return
            text = f"{P.action_name(payload, action)}: {P.STATUS_NAMES.get(status, status)}"
            if status == P.OK:
                self._last_action[payload] = action
            self.bus.publish(Topics.PAYLOAD_REPLY, PayloadReply(payload, action, status, text))
            self._notify("info" if status == P.OK else "error", text)

    def _send_commands(self, now: float) -> None:
        for event in self._inbox.drain():
            cmd = self._to_command(event)
            if cmd is None:
                continue
            if self.state[0] != "ready":
                self._notify("warning", "Payload link not ready; command ignored")
                continue
            seq = self._send(P.CMD, bytes([cmd.payload, cmd.action, cmd.arg]))
            self._pending[seq] = (cmd, now + self.cfg["command_timeout_s"])

    def _to_command(self, event) -> PayloadCommand | None:
        if event.topic == Topics.PAYLOAD_COMMAND:
            return event.payload
        press = event.payload 
        if not press.pressed:
            return None
        if press.action in DIRECT:
            return PayloadCommand(*DIRECT[press.action])
        if press.action not in TOGGLES:
            return None
        payload, first, second = TOGGLES[press.action]
        return PayloadCommand(payload, second if self._last_action.get(payload) == first else first)

    def _expire(self, now: float) -> None:
        for seq in [s for s, (_, due) in self._pending.items() if now > due]:
            cmd, _ = self._pending.pop(seq)
            self._notify("error", f"{P.action_name(cmd.payload, cmd.action)}: no reply")


    def _set_state(self, state: str, detail: str = "") -> None:
        if (state, detail) == self.state and state != "disconnected":
            return
        previous = self.state[0]
        self.state = (state, detail)
        self.bus.publish(Topics.PAYLOAD_STATE, PayloadState(state, detail))
        if state != previous and state not in ("connecting", "disconnected"):
            level = "info" if state in ("ready", "bridge") else "warning"
            self._notify(level, f"Payload link: {state}" + (f" ({detail})" if detail else ""))

    def _notify(self, level: str, message: str) -> None:
        {"info": log.info, "warning": log.warning, "error": log.error}[level](message)
        self.bus.publish(Topics.UI_NOTIFY, Notification(level, message, self.name))