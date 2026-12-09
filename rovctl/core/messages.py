from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class InputSnapshot:
    """One fixed-rate sample of operator intent. Treat the dicts as read-only."""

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
    """Latest telemetry received from the ROV."""

    armed: bool | None = None
    mode: str | None = None
    depth_m: float | None = None

@dataclass(frozen=True)
class SetModeRequest:
    """Request a change to the vehicle's flight mode."""

    mode: str


@dataclass(frozen=True)
class AdminRequest:
    """An admin command for the bottomside computer."""

    command: str  # "status" | "restart" | "reboot" | "poweroff"
    service: str | None = None


@dataclass(frozen=True)
class AdminResult:
    command: str
    ok: bool
    message: str
    data: dict = field(default_factory=dict)

@dataclass(frozen=True)
class PayloadCommand:
    """Ask the microcontroller to do something (ids are in rovctl.payload.protocol)."""

    payload: int
    action: int
    arg: int = 0


@dataclass(frozen=True)
class PayloadState:
    """Link state: "disconnected" | "connecting" | "bridge" (TCP up) | "ready" (MCU answering)."""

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
    frame: object  # BGR numpy array, overlay already drawn if enabled
    frame_id: int
    fps: float
    latency_ms: float  # above the best case seen; approximate
    ts: float


@dataclass(frozen=True)
class CameraStatus:
    camera: int
    online: bool