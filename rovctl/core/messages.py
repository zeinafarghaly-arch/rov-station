from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class InputSnapshot:
    seq: int
    ts: float
    controller: str | None
    axes: dict[str, float] = field(default_factory=dict)
    buttons: dict[str, bool] = field(default_factory=dict)
    keys_down: frozenset[str] = frozenset()


@dataclass(frozen=True)
class ButtonEvent:
    action: str
    pressed: bool
    ts: float


@dataclass(frozen=True)
class KeyPress:
    key: str
    down: bool
    action: str | None = None


@dataclass(frozen=True)
class DeviceEvent:
    instance_id: int
    name: str
    guid: str
    connected: bool


@dataclass(frozen=True)
class ProfileChanged:
    name: str
    reason: str


@dataclass(frozen=True)
class Notification:
    level: str  # "info" | "warning" | "error"
    message: str
    source: str

@dataclass(frozen=True)
class TelemetrySnapshot:
    armed: bool | None = None
    mode: str | None = None
    depth_m: float | None = None
    roll_deg: float | None = None
    pitch_deg: float | None = None
    yaw_deg: float | None = None
    battery_v: float | None = None
    battery_pct: int | None = None

@dataclass(frozen=True)
class SetModeRequest:
    mode: str


@dataclass(frozen=True)
class AdminRequest:
    command: str 
    service: str | None = None


@dataclass(frozen=True)
class AdminResult:
    command: str
    ok: bool
    message: str
    data: dict = field(default_factory=dict)
    polled: bool = False

@dataclass(frozen=True)
class PayloadCommand:
    payload: int
    action: int
    arg: int = 0


@dataclass(frozen=True)
class PayloadState:
    state: str
    detail: str = ""


@dataclass(frozen=True)
class PayloadReply:
    payload: int
    action: int
    status: int
    text: str


@dataclass(frozen=True)
class CameraFrame:
    camera: int
    frame: object
    frame_id: int
    fps: float
    latency_ms: float 
    ts: float


@dataclass(frozen=True)
class CameraStatus:
    camera: int
    online: bool



@dataclass(frozen=True)
class LearnedInput:
    kind: str 
    index: int = 0  
    direction: str = "" 
    key: str = ""
    value: float = 0.0  
    controller: str = ""
    guid: str = ""


@dataclass(frozen=True)
class LogMessage:
    levelno: int
    level: str
    logger: str
    message: str
    ts: float