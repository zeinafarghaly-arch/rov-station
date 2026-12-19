from __future__ import annotations

from dataclasses import dataclass

START = 0x7E
MAX_LEN = 16

CMD, REPLY, PING, PONG = 1, 2, 3, 4
TYPE_NAMES = {CMD: "CMD", REPLY: "REPLY", PING: "PING", PONG: "PONG"}

GRIPPER_1, GRIPPER_2, PUMP_1, PUMP_2 = 1, 2, 3, 4
PAYLOAD_NAMES = {GRIPPER_1: "gripper1", GRIPPER_2: "gripper2", PUMP_1: "pump1", PUMP_2: "pump2"}

GRIPPER_OPEN, GRIPPER_CLOSE, GRIPPER_STOP = 1, 2, 3
PUMP_ON, PUMP_OFF = 1, 2  # PUMP_ON arg = speed 1..255 (0 means full speed)
_GRIPPER_ACTIONS = {GRIPPER_OPEN: "open", GRIPPER_CLOSE: "close", GRIPPER_STOP: "stop"}
_PUMP_ACTIONS = {PUMP_ON: "on", PUMP_OFF: "off"}
ACTION_NAMES = {
    GRIPPER_1: _GRIPPER_ACTIONS,
    GRIPPER_2: _GRIPPER_ACTIONS,
    PUMP_1: _PUMP_ACTIONS,
    PUMP_2: _PUMP_ACTIONS,
}

# Status codes. 0x00-0x0F come from the microcontroller, 0x10+ from the bridge.
OK, ERR_CRC, ERR_PAYLOAD, ERR_ACTION, ERR_LENGTH = 0, 1, 2, 3, 4
ERR_LINK_DOWN, ERR_NO_RESPONSE = 0x10, 0x11
STATUS_NAMES = {
    OK: "OK",
    ERR_CRC: "bad CRC",
    ERR_PAYLOAD: "unknown payload",
    ERR_ACTION: "unknown action",
    ERR_LENGTH: "bad length",
    ERR_LINK_DOWN: "microcontroller port not connected",
    ERR_NO_RESPONSE: "microcontroller not responding",
}


@dataclass(frozen=True)
class Frame:
    seq: int
    type: int
    data: bytes = b""


def crc8(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x07) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


def encode(frame: Frame) -> bytes:
    if len(frame.data) > MAX_LEN - 2:
        raise ValueError("frame data too long")
    body = bytes([len(frame.data) + 2, frame.seq & 0xFF, frame.type]) + frame.data
    return bytes([START]) + body + bytes([crc8(body)])


def command(seq: int, payload: int, action: int, arg: int = 0) -> bytes:
    return encode(Frame(seq, CMD, bytes([payload, action, arg])))


def reply(seq: int, status: int, payload: int = 0, action: int = 0) -> bytes:
    return encode(Frame(seq, REPLY, bytes([status, payload, action])))


class FrameParser:
    """Feed it bytes in any chunking; returns complete CRC-valid frames, resyncs on garbage."""

    def __init__(self) -> None:
        self._buf = bytearray()
        self.errors = 0

    def feed(self, chunk: bytes) -> list[Frame]:
        self._buf += chunk
        out: list[Frame] = []
        buf = self._buf
        while True:
            start = buf.find(START)
            if start < 0:
                buf.clear()
                break
            del buf[:start]
            if len(buf) < 2:
                break
            length = buf[1]
            if length < 2 or length > MAX_LEN:
                self.errors += 1
                del buf[0]
                continue
            total = length + 3
            if len(buf) < total:
                break
            body = bytes(buf[1 : total - 1])
            if crc8(body) != buf[total - 1]:
                self.errors += 1
                del buf[0]
                continue
            out.append(Frame(body[1], body[2], body[3:]))
            del buf[:total]
        return out


def action_name(payload: int, action: int) -> str:
    if payload == 0:
        return ""
    name = PAYLOAD_NAMES.get(payload, f"payload{payload}")
    return f"{name} {ACTION_NAMES.get(payload, {}).get(action, f'action{action}')}"


def describe(frame: Frame) -> str:
    text = f"{TYPE_NAMES.get(frame.type, hex(frame.type))} seq={frame.seq}"
    if frame.type == CMD and len(frame.data) == 3:
        text += " " + action_name(frame.data[0], frame.data[1])
        if frame.data[2]:
            text += f" arg={frame.data[2]}"
    elif frame.type == REPLY and len(frame.data) == 3:
        text += f" {STATUS_NAMES.get(frame.data[0], frame.data[0])} " + action_name(
            frame.data[1], frame.data[2]
        )
    return f"{text.rstrip()}  [{encode(frame).hex(' ')}]"
