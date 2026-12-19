"""Mapping profiles: human-readable JSON, multiple named profiles, hot reload, auto-match."""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import threading
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

HAT_DIRECTIONS = ("up", "down", "left", "right")


class ProfileError(ValueError):
    """Raised for malformed profile data or unknown profile names."""


@dataclass(frozen=True)
class AxisBinding:
    action: str
    deadzone: float | None = None  # None -> use input.default_deadzone
    invert: bool = False
    scale: float = 1.0
    expo: float = 0.0


@dataclass(frozen=True)
class KeyBinding:
    axis: str | None = None  # key contributes `value` to this axis while held
    value: float = 1.0
    button: str | None = None  # or acts as this button while held


@dataclass(frozen=True)
class Profile:
    name: str
    match_names: tuple[str, ...] = ()
    match_guids: tuple[str, ...] = ()
    axes: dict[int, AxisBinding] = field(default_factory=dict)
    buttons: dict[int, str] = field(default_factory=dict)
    hats: dict[int, dict[str, str]] = field(default_factory=dict)
    keys: dict[str, KeyBinding] = field(default_factory=dict)

    def matches_guid(self, guid: str) -> bool:
        return bool(guid) and guid.lower() in {g.lower() for g in self.match_guids}

    def matches_name(self, controller_name: str) -> bool:
        lowered = controller_name.lower()
        return any(n.lower() in lowered for n in self.match_names)

    @classmethod
    def from_dict(cls, data: Any) -> Profile:
        if not isinstance(data, dict):
            raise ProfileError("profile must be a JSON object")
        name = data.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ProfileError("profile needs a non-empty 'name'")
        match = data.get("match", {})
        if not isinstance(match, dict):
            raise ProfileError(f"{name}: 'match' must be an object")

        axes: dict[int, AxisBinding] = {}
        for key, spec in _section(data, "axes", name).items():
            if not isinstance(spec, dict) or not isinstance(spec.get("action"), str):
                raise ProfileError(f"{name}: axis {key} needs an 'action' string")
            deadzone = spec.get("deadzone")
            if deadzone is not None and not (_is_num(deadzone) and 0 <= deadzone < 1):
                raise ProfileError(f"{name}: axis {key} deadzone must be in [0, 1)")
            expo = spec.get("expo", 0.0)
            if not (_is_num(expo) and 0 <= expo <= 1):
                raise ProfileError(f"{name}: axis {key} expo must be in [0, 1]")
            scale = spec.get("scale", 1.0)
            if not _is_num(scale):
                raise ProfileError(f"{name}: axis {key} scale must be a number")
            axes[_index(key, name)] = AxisBinding(
                spec["action"],
                None if deadzone is None else float(deadzone),
                bool(spec.get("invert", False)),
                float(scale),
                float(expo),
            )

        buttons: dict[int, str] = {}
        for key, action in _section(data, "buttons", name).items():
            if not isinstance(action, str):
                raise ProfileError(f"{name}: button {key} must map to an action string")
            buttons[_index(key, name)] = action

        hats: dict[int, dict[str, str]] = {}
        for key, dirs in _section(data, "hats", name).items():
            if not isinstance(dirs, dict) or not set(dirs) <= set(HAT_DIRECTIONS):
                raise ProfileError(f"{name}: hat {key} keys must be from {HAT_DIRECTIONS}")
            if not all(isinstance(a, str) for a in dirs.values()):
                raise ProfileError(f"{name}: hat {key} actions must be strings")
            hats[_index(key, name)] = dict(dirs)

        keys: dict[str, KeyBinding] = {}
        for key, spec in _section(data, "keys", name).items():
            if not isinstance(spec, dict) or not (("axis" in spec) ^ ("button" in spec)):
                raise ProfileError(f"{name}: key '{key}' needs exactly one of 'axis' or 'button'")
            value = spec.get("value", 1.0)
            if not _is_num(value):
                raise ProfileError(f"{name}: key '{key}' value must be a number")
            keys[key.lower()] = KeyBinding(spec.get("axis"), float(value), spec.get("button"))

        return cls(
            name=name.strip(),
            match_names=tuple(str(n) for n in match.get("controller_names", [])),
            match_guids=tuple(str(g) for g in match.get("guids", [])),
            axes=axes,
            buttons=buttons,
            hats=hats,
            keys=keys,
        )

    def to_dict(self) -> dict[str, Any]:
        axes: dict[str, Any] = {}
        for index, b in sorted(self.axes.items()):
            spec: dict[str, Any] = {"action": b.action}
            if b.deadzone is not None:
                spec["deadzone"] = b.deadzone
            if b.invert:
                spec["invert"] = True
            if b.scale != 1.0:
                spec["scale"] = b.scale
            if b.expo:
                spec["expo"] = b.expo
            axes[str(index)] = spec
        keys: dict[str, Any] = {}
        for key, kb in sorted(self.keys.items()):
            keys[key] = {"axis": kb.axis, "value": kb.value} if kb.axis else {"button": kb.button}
        return {
            "name": self.name,
            "match": {
                "controller_names": list(self.match_names),
                "guids": list(self.match_guids),
            },
            "axes": axes,
            "buttons": {str(i): a for i, a in sorted(self.buttons.items())},
            "hats": {str(i): d for i, d in sorted(self.hats.items())},
            "keys": keys,
        }


def _is_num(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _section(data: dict[str, Any], key: str, name: str) -> dict[str, Any]:
    section = data.get(key, {})
    if not isinstance(section, dict):
        raise ProfileError(f"{name}: '{key}' must be an object")
    return section


def _index(key: Any, name: str) -> int:
    try:
        index = int(key)
    except (TypeError, ValueError):
        raise ProfileError(f"{name}: '{key}' is not a valid index") from None
    if index < 0:
        raise ProfileError(f"{name}: index {index} must be >= 0")
    return index


BUILTIN_PROFILE = Profile.from_dict(
    {
        "name": "builtin",
        "axes": {
            "0": {"action": "sway"},
            "1": {"action": "surge", "invert": True},
            "2": {"action": "yaw"},
            "3": {"action": "heave", "invert": True},
        },
        "keys": {
            "w": {"axis": "surge", "value": 1.0},
            "s": {"axis": "surge", "value": -1.0},
            "d": {"axis": "sway", "value": 1.0},
            "a": {"axis": "sway", "value": -1.0},
        },
    }
)


class ProfileManager:
    """Loads profiles from a directory and tracks the active one. Thread-safe."""

    def __init__(self, directory: Path, default_name: str = "default") -> None:
        self.directory = Path(directory)
        self._default_name = default_name
        self._lock = threading.RLock()
        self._by_file: dict[str, Profile] = {}
        self._profiles: dict[str, Profile] = {}
        self._signature: tuple[tuple[str, int, int], ...] | None = None
        self._active: Profile = BUILTIN_PROFILE

    @property
    def active(self) -> Profile:
        with self._lock:
            return self._active

    def names(self) -> list[str]:
        with self._lock:
            return sorted(self._profiles)

    def get(self, name: str) -> Profile:
        with self._lock:
            try:
                return self._profiles[name]
            except KeyError:
                raise ProfileError(f"unknown profile '{name}'") from None

    def _scan_signature(self) -> tuple[tuple[str, int, int], ...]:
        entries = []
        for path in sorted(self.directory.glob("*.json")):
            try:
                st = path.stat()
            except OSError:
                continue
            entries.append((path.name, st.st_mtime_ns, st.st_size))
        return tuple(entries)

    def load_all(self) -> list[str]:
        """(Re)read every profile file. A file that fails to parse keeps its previous version."""
        with self._lock:
            signature = self._scan_signature()  # taken first: edits during parsing re-trigger
            by_file: dict[str, Profile] = {}
            for path in sorted(self.directory.glob("*.json")):
                try:
                    by_file[path.name] = Profile.from_dict(
                        json.loads(path.read_text(encoding="utf-8"))
                    )
                except (OSError, ValueError) as exc:
                    log.error("Ignoring bad profile file %s: %s", path.name, exc)
                    if path.name in self._by_file:
                        by_file[path.name] = self._by_file[path.name]
            profiles: dict[str, Profile] = {}
            for filename, profile in by_file.items():
                if profile.name in profiles:
                    log.warning("Duplicate profile name '%s' in %s", profile.name, filename)
                profiles[profile.name] = profile
            self._by_file = by_file
            self._profiles = profiles
            self._signature = signature

            if self._active.name in profiles:
                self._active = profiles[self._active.name]
            elif self._active is BUILTIN_PROFILE and self._default_name in profiles:
                self._active = profiles[self._default_name]
            log.info("Loaded %d profile(s): %s", len(profiles), ", ".join(sorted(profiles)))
            return sorted(profiles)

    def reload_changed(self) -> bool:
        """Reload only if files were added, removed or modified. Returns True if reloaded."""
        with self._lock:
            if self._scan_signature() == self._signature:
                return False
            self.load_all()
            return True

    def activate(self, name: str) -> Profile:
        with self._lock:
            profile = self.get(name)
            self._active = profile
            return profile

    def for_controller(self, controller_name: str, guid: str = "") -> Profile | None:
        """Profile associated with a controller: GUID matches win over name matches."""
        with self._lock:
            ordered = [self._profiles[n] for n in sorted(self._profiles)]
        for profile in ordered:
            if profile.matches_guid(guid):
                return profile
        for profile in ordered:
            if profile.matches_name(controller_name):
                return profile
        return None

    def save(self, profile: Profile) -> Path:
        """Write a profile atomically to <dir>/<name>.json, then reload."""
        self.directory.mkdir(parents=True, exist_ok=True)
        filename = re.sub(r"[^A-Za-z0-9_.-]+", "_", profile.name) + ".json"
        target = self.directory / filename
        text = json.dumps(profile.to_dict(), indent=2) + "\n"
        fd, tmp_name = tempfile.mkstemp(dir=self.directory, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(text)
            os.replace(tmp_name, target)
        except BaseException:
            Path(tmp_name).unlink(missing_ok=True)
            raise
        with self._lock:
            self.load_all()
        log.info("Saved profile '%s' to %s", profile.name, target)
        return target

    def associate(self, profile_name: str, controller_name: str = "", guid: str = "") -> Path:
        """Remember that a controller (by name fragment and/or GUID) uses this profile."""
        profile = self.get(profile_name)
        names = profile.match_names
        guids = profile.match_guids
        if controller_name and controller_name not in names:
            names = (*names, controller_name)
        if guid and guid not in guids:
            guids = (*guids, guid)
        return self.save(replace(profile, match_names=names, match_guids=guids))
