"""JSON configuration: layered files, dotted-key access, validation, live reload."""

from __future__ import annotations

import copy
import json
import logging
import threading
from pathlib import Path
from typing import Any

_MISSING: Any = object()
_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}


class ConfigError(ValueError):
    """Raised when configuration cannot be loaded or fails validation."""


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def _read_layers(paths: tuple[Path, ...]) -> dict[str, Any]:
    data: dict[str, Any] = {}
    for i, path in enumerate(paths):
        if not path.exists():
            if i == 0:
                raise ConfigError(f"Base config not found: {path}")
            continue  # later layers (e.g. local.json) are optional
        try:
            layer = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ConfigError(f"Cannot read {path}: {exc}") from exc
        if not isinstance(layer, dict):
            raise ConfigError(f"{path} must contain a JSON object")
        data = deep_merge(data, layer)
    return data


def _lookup(data: dict[str, Any], dotted: str) -> Any:
    node: Any = data
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return _MISSING
        node = node[part]
    return node


def validate(data: dict[str, Any]) -> None:
    problems: list[str] = []

    def number(key: str, lo: float, hi: float, *, hi_inclusive: bool = True) -> None:
        value = _lookup(data, key)
        ok = isinstance(value, (int, float)) and not isinstance(value, bool)
        ok = ok and value >= lo and (value <= hi if hi_inclusive else value < hi)
        if not ok:
            problems.append(f"{key} must be a number in [{lo}, {hi}{']' if hi_inclusive else ')'}")

    def choice(key: str, allowed: set[str]) -> None:
        if _lookup(data, key) not in allowed:
            problems.append(f"{key} must be one of {sorted(allowed)}")

    number("input.poll_hz", 1, 1000)
    number("input.default_deadzone", 0, 1, hi_inclusive=False)
    number("input.hotplug_retry_s", 0.05, 3600)
    number("input.profile_watch_interval_s", 0, 3600)
    choice("input.backend", {"pygame", "fake"})
    choice("input.keyboard.source", {"window", "bus"})
    choice("logging.level", _LOG_LEVELS)
    choice("logging.console_level", _LOG_LEVELS)
    number("logging.max_bytes", 1024, 1 << 30)
    number("logging.backup_count", 0, 100)
    for key in ("input.profiles_dir", "input.default_profile", "logging.file"):
        if not isinstance(_lookup(data, key), str):
            problems.append(f"{key} must be a string")
    if not isinstance(_lookup(data, "input.keyboard.enabled"), bool):
        problems.append("input.keyboard.enabled must be true or false")
    if problems:
        raise ConfigError("Invalid configuration:\n  - " + "\n  - ".join(problems))


class Config:
    """Thread-safe configuration holder. ``version`` increments on every change."""

    def __init__(
        self, data: dict[str, Any], root: Path | None = None, paths: tuple[Path, ...] = ()
    ) -> None:
        validate(data)
        self._lock = threading.RLock()
        self._data = copy.deepcopy(data)
        self._paths = tuple(Path(p) for p in paths)
        self._version = 0
        self.root = Path(root) if root else Path.cwd()

    @classmethod
    def load(cls, *paths: str | Path, root: str | Path | None = None) -> Config:
        resolved = tuple(Path(p) for p in paths)
        if not resolved:
            raise ConfigError("At least one config path is required")
        data = _read_layers(resolved)
        base_root = Path(root) if root else resolved[0].resolve().parent.parent
        return cls(data, base_root, resolved)

    @property
    def version(self) -> int:
        with self._lock:
            return self._version

    def get(self, dotted: str, default: Any = _MISSING) -> Any:
        with self._lock:
            value = _lookup(self._data, dotted)
            if value is _MISSING:
                if default is _MISSING:
                    raise KeyError(dotted)
                return default
            return copy.deepcopy(value)

    def section(self, name: str) -> dict[str, Any]:
        value = self.get(name)
        if not isinstance(value, dict):
            raise ConfigError(f"{name} is not a section")
        return value

    def set(self, dotted: str, value: Any) -> None:
        """Override one value at runtime (used for CLI flags). Validates before applying."""
        with self._lock:
            candidate = copy.deepcopy(self._data)
            node = candidate
            *parents, leaf = dotted.split(".")
            for part in parents:
                node = node.setdefault(part, {})
            node[leaf] = value
            validate(candidate)
            self._data = candidate
            self._version += 1

    def reload(self) -> None:
        """Re-read the files. On any error the previous configuration stays active."""
        if not self._paths:
            raise ConfigError("Config was not loaded from files; nothing to reload")
        data = _read_layers(self._paths)
        validate(data)
        with self._lock:
            self._data = data
            self._version += 1
        logging.getLogger(__name__).info("Configuration reloaded")

    def resolve_path(self, value: str | Path) -> Path:
        path = Path(value)
        return path if path.is_absolute() else self.root / path
