from __future__ import annotations

from dataclasses import dataclass

from ..core.messages import TelemetrySnapshot

UNKNOWN, OK, WARN, DOWN = "unknown", "ok", "warn", "down"

LINKS = ("Bottomside", "MAVLink", "MNFLTY", "Cameras", "Admin", "Controller")
TELEMETRY_STALE_S = 2.0
CAMERA_STALE_S = 2.0
ADMIN_STALE_S = 15.0
STARTUP_GRACE_S = 5.0
ALERT_TTL_S = 10.0


@dataclass(frozen=True)
class LinkStatus:
    name: str
    state: str
    detail: str = ""


def fmt(value: float | None, unit: str = "", digits: int = 1) -> str:
    return "--" if value is None else f"{value:.{digits}f}{unit}"


class StatusModel:
    def __init__(self, started: float, cameras: int = 4) -> None:
        self.started = started
        self.camera_count = cameras
        self.telemetry = TelemetrySnapshot()
        self.telemetry_ts: float | None = None
        self.payload_state = ("disconnected", "")
        self.camera_seen: dict[int, float] = {}
        self.camera_offline: set[int] = set()
        self.admin_ok: bool | None = None
        self.admin_ts: float | None = None
        self.admin_detail = ""
        self.controller: str | None = None
        self.profile = ""
        self._notes: list[tuple[float, str, str]] = []

    def on_telemetry(self, snap: TelemetrySnapshot, now: float) -> None:
        self.telemetry, self.telemetry_ts = snap, now

    def on_payload_state(self, state: str, detail: str = "") -> None:
        self.payload_state = (state, detail)

    def on_frame(self, camera: int, now: float) -> None:
        self.camera_seen[camera] = now
        self.camera_offline.discard(camera)

    def on_camera_status(self, camera: int, online: bool) -> None:
        if online:
            self.camera_offline.discard(camera)
        else:
            self.camera_offline.add(camera)

    def on_admin(self, ok: bool, message: str, now: float) -> None:
        self.admin_ok, self.admin_ts, self.admin_detail = ok, now, message

    def on_notify(self, level: str, message: str, now: float) -> None:
        if level in ("warning", "error"):
            self._notes.append((now, level, message))
            self._notes = self._notes[-50:]

    def on_input(self, controller: str | None) -> None:
        self.controller = controller

    def camera_online(self, camera: int, now: float) -> bool:
        seen = self.camera_seen.get(camera)
        if seen is None or camera in self.camera_offline:
            return False
        return now - seen < CAMERA_STALE_S

    def mavlink_ok(self, now: float) -> bool:
        return (
            self.telemetry.armed is not None
            and self.telemetry_ts is not None
            and now - self.telemetry_ts < TELEMETRY_STALE_S
        )

    def links(self, now: float) -> list[LinkStatus]:
        grace = now - self.started < STARTUP_GRACE_S
        down = UNKNOWN if grace else DOWN

        mav = OK if self.mavlink_ok(now) else down
        state, detail = self.payload_state
        if state == "ready":
            mnflty = LinkStatus("MNFLTY", OK, "Arduino responding")
        elif state == "bridge":
            mnflty = LinkStatus("MNFLTY", WARN, "bridge up, no Arduino")
        elif state == "connecting":
            mnflty = LinkStatus("MNFLTY", UNKNOWN if grace else WARN, "connecting")
        else:
            mnflty = LinkStatus("MNFLTY", down, detail or "bridge unreachable")

        online = [c for c in range(self.camera_count) if self.camera_online(c, now)]
        if len(online) == self.camera_count:
            cams = LinkStatus("Cameras", OK, f"{len(online)}/{self.camera_count} online")
        elif online:
            cams = LinkStatus("Cameras", WARN, f"{len(online)}/{self.camera_count} online")
        else:
            cams = LinkStatus("Cameras", down, "no video")

        if self.admin_ts is not None and now - self.admin_ts < ADMIN_STALE_S:
            admin = LinkStatus("Admin", OK if self.admin_ok else DOWN, self.admin_detail[:60])
        else:
            admin = LinkStatus("Admin", UNKNOWN, "no recent status")

        any_up = self.mavlink_ok(now) or state in ("bridge", "ready") or bool(online)
        any_up = any_up or bool(admin.state == OK)
        bottom = LinkStatus("Bottomside", OK if any_up else down, "reachable" if any_up else "")
        pad = (
            LinkStatus("Controller", OK, self.controller)
            if self.controller
            else LinkStatus("Controller", WARN, "none (keyboard only)")
        )
        return [bottom, LinkStatus("MAVLink", mav), mnflty, cams, admin, pad]

    def vehicle_text(self) -> dict[str, str]:
        t = self.telemetry
        armed = "--" if t.armed is None else ("ARMED" if t.armed else "disarmed")
        battery = fmt(t.battery_v, " V", 2)
        if t.battery_pct is not None:
            battery += f" ({t.battery_pct}%)"
        return {
            "Armed": armed,
            "Mode": t.mode or "--",
            "Depth": fmt(t.depth_m, " m", 2),
            "Roll": fmt(t.roll_deg, "°"),
            "Pitch": fmt(t.pitch_deg, "°"),
            "Yaw": fmt(t.yaw_deg, "°"),
            "Battery": battery,
        }

    def alerts(self, now: float) -> list[str]:
        out = [
            f"{link.name} link DOWN"
            for link in self.links(now)
            if link.state == DOWN and link.name != "Admin"
        ]
        t = self.telemetry
        if t.battery_pct is not None and t.battery_pct <= 20:
            out.append(f"Battery low: {t.battery_pct}%")
        out += [m for ts, _lvl, m in self._notes if now - ts < ALERT_TTL_S]
        return out
