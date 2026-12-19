"""Input backends: the only place that touches pygame. Everything else sees plain data."""

from __future__ import annotations

import logging
import os
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from ..core.config import Config

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class KeyEvent:
    key: str
    down: bool


@dataclass(frozen=True)
class ControllerState:
    instance_id: int
    name: str
    guid: str
    axes: tuple[float, ...] = ()
    buttons: tuple[bool, ...] = ()
    hats: tuple[tuple[int, int], ...] = ()


@dataclass
class BackendFrame:
    """Everything a backend observed since the previous poll."""

    controllers: dict[int, ControllerState] = field(default_factory=dict)
    key_events: list[KeyEvent] = field(default_factory=list)
    release_all_keys: bool = False  # e.g. window lost focus: no KEYUP will ever arrive


class InputBackend(ABC):
    """Called only from the poller thread, so implementations need no locking of their own."""

    @abstractmethod
    def start(self) -> None: ...

    @abstractmethod
    def stop(self) -> None: ...

    @abstractmethod
    def poll(self) -> BackendFrame: ...


class FakeBackend(InputBackend):
    """Scriptable backend for tests and dry runs. Its setters are safe from any thread."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pads: dict[int, dict[str, Any]] = {}
        self._keys: list[KeyEvent] = []
        self._release_all = False
        self.fail_polls = 0
        self.fail_starts = 0
        self.starts = 0

    def start(self) -> None:
        with self._lock:
            if self.fail_starts > 0:
                self.fail_starts -= 1
                raise RuntimeError("simulated start failure")
            self.starts += 1

    def stop(self) -> None:
        pass

    def add_controller(
        self,
        instance_id: int = 0,
        name: str = "Fake Pad",
        guid: str = "fake-guid",
        axes: int = 6,
        buttons: int = 12,
        hats: int = 1,
    ) -> None:
        with self._lock:
            self._pads[instance_id] = {
                "name": name,
                "guid": guid,
                "axes": [0.0] * axes,
                "buttons": [False] * buttons,
                "hats": [(0, 0)] * hats,
            }

    def remove_controller(self, instance_id: int = 0) -> None:
        with self._lock:
            self._pads.pop(instance_id, None)

    def set_axis(self, index: int, value: float, instance_id: int = 0) -> None:
        with self._lock:
            self._pads[instance_id]["axes"][index] = value

    def set_button(self, index: int, pressed: bool, instance_id: int = 0) -> None:
        with self._lock:
            self._pads[instance_id]["buttons"][index] = pressed

    def set_hat(self, index: int, value: tuple[int, int], instance_id: int = 0) -> None:
        with self._lock:
            self._pads[instance_id]["hats"][index] = value

    def key(self, key: str, down: bool) -> None:
        with self._lock:
            self._keys.append(KeyEvent(key, down))

    def release_all_keys(self) -> None:
        with self._lock:
            self._release_all = True

    def poll(self) -> BackendFrame:
        with self._lock:
            if self.fail_polls > 0:
                self.fail_polls -= 1
                raise RuntimeError("simulated poll failure")
            controllers = {
                iid: ControllerState(
                    iid,
                    pad["name"],
                    pad["guid"],
                    tuple(pad["axes"]),
                    tuple(pad["buttons"]),
                    tuple(pad["hats"]),
                )
                for iid, pad in self._pads.items()
            }
            frame = BackendFrame(controllers, list(self._keys), self._release_all)
            self._keys.clear()
            self._release_all = False
            return frame


class PygameBackend(InputBackend):
    """Game controllers (axes, buttons, hats) and keyboard events via pygame/SDL.

    Keyboard ``source="window"`` opens a tiny window whose focus receives key presses
    (fine on Linux/Windows; on macOS SDL wants the main thread, so use ``"bus"`` there and
    let the GUI forward keys on ``gui.key``). With ``"bus"`` no window is created.
    """

    def __init__(self, keyboard_enabled: bool = True, keyboard_source: str = "window") -> None:
        self._keyboard = keyboard_enabled
        self._use_window = keyboard_enabled and keyboard_source == "window"
        self._pg: Any = None
        self._joysticks: dict[int, Any] = {}

    def start(self) -> None:
        import pygame

        self._pg = pygame
        os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")
        if not self._use_window:
            os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        try:
            pygame.display.init()
        except pygame.error:
            log.warning("No display available; using SDL dummy video driver")
            os.environ["SDL_VIDEODRIVER"] = "dummy"
            self._use_window = False
            pygame.display.quit()
            pygame.display.init()
        pygame.joystick.init()
        if self._use_window:
            pygame.display.set_mode((320, 80))
            pygame.display.set_caption("rovctl input (focus for keyboard)")
        for index in range(pygame.joystick.get_count()):
            self._add_joystick(index)
        log.info("Pygame input backend started (%d controller(s))", len(self._joysticks))

    def stop(self) -> None:
        pg = self._pg
        if pg is None:
            return
        for joystick in self._joysticks.values():
            try:
                joystick.quit()
            except pg.error:
                pass
        self._joysticks.clear()
        pg.joystick.quit()
        pg.display.quit()
        self._pg = None

    def _add_joystick(self, device_index: int) -> None:
        pg = self._pg
        try:
            joystick = pg.joystick.Joystick(device_index)
            instance_id = joystick.get_instance_id()
        except pg.error as exc:
            log.warning("Could not open controller %s: %s", device_index, exc)
            return
        if instance_id not in self._joysticks:
            self._joysticks[instance_id] = joystick

    def poll(self) -> BackendFrame:
        pg = self._pg
        if pg is None:
            raise RuntimeError("PygameBackend not started")
        frame = BackendFrame()
        focus_lost = getattr(pg, "WINDOWFOCUSLOST", None)
        for event in pg.event.get():
            if event.type == pg.JOYDEVICEADDED:
                self._add_joystick(event.device_index)
            elif event.type == pg.JOYDEVICEREMOVED:
                self._joysticks.pop(event.instance_id, None)
            elif event.type in (pg.KEYDOWN, pg.KEYUP) and self._keyboard:
                name = pg.key.name(event.key).lower()
                if name:
                    frame.key_events.append(KeyEvent(name, event.type == pg.KEYDOWN))
            elif focus_lost is not None and event.type == focus_lost:
                frame.release_all_keys = True
        for instance_id, joystick in list(self._joysticks.items()):
            try:
                frame.controllers[instance_id] = ControllerState(
                    instance_id,
                    joystick.get_name(),
                    joystick.get_guid(),
                    tuple(joystick.get_axis(i) for i in range(joystick.get_numaxes())),
                    tuple(bool(joystick.get_button(i)) for i in range(joystick.get_numbuttons())),
                    tuple(tuple(joystick.get_hat(i)) for i in range(joystick.get_numhats())),
                )
            except pg.error:
                # Unplugged between the event pump and the read: treat as gone.
                self._joysticks.pop(instance_id, None)
        return frame


def create_backend(config: Config) -> InputBackend:
    kind = config.get("input.backend")
    if kind == "fake":
        return FakeBackend()
    return PygameBackend(
        keyboard_enabled=bool(config.get("input.keyboard.enabled")),
        keyboard_source=str(config.get("input.keyboard.source")),
    )
