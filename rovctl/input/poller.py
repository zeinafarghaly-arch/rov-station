from __future__ import annotations

import logging
import time

from ..core.bus import EventBus
from ..core.config import Config
from ..core.events import Topics
from ..core.messages import (
    ButtonEvent,
    DeviceEvent,
    InputSnapshot,
    KeyPress,
    Notification,
    ProfileChanged,
)
from ..core.service import Service
from .backends import BackendFrame, ControllerState, InputBackend
from .learn import Detector, inputs_idle
from .mapper import map_inputs
from .profiles import ProfileManager

log = logging.getLogger(__name__)

LEARN_TIMEOUT_S = 10.0  
RELEASE_TIMEOUT_S = 3.0  


class InputPoller(Service):
    name = "input-poller"

    def __init__(
        self, bus: EventBus, config: Config, backend: InputBackend, profiles: ProfileManager
    ) -> None:
        super().__init__(bus)
        self._config = config
        self._backend = backend
        self._profiles = profiles

        self._known: dict[int, ControllerState] = {}
        self._primary: int | None = None
        self._keys_down: set[str] = set()
        self._prev_buttons: dict[str, bool] = {}
        self._seq = 0
        self._overruns = 0

        self._backend_ok = False
        self._backend_alerted = False
        self._next_retry = 0.0

        self._settings_version = -1
        self._period = 0.02
        self._default_deadzone = 0.1
        self._retry_s = 1.0
        self._keyboard_enabled = True
        self._gui_keys = None
        self._learn_cmds = None
        self._detector: Detector | None = None
        self._learn_deadline = 0.0
        self._release_deadline: float | None = None

    def setup(self) -> None:
        self._gui_keys = self.bus.subscribe(Topics.GUI_KEY, maxsize=256)
        self._learn_cmds = self.bus.subscribe(
            Topics.INPUT_LEARN_START, Topics.INPUT_LEARN_CANCEL, maxsize=16
        )
        self._load_settings()

    def _load_settings(self) -> None:
        cfg = self._config
        self._settings_version = cfg.version
        self._period = 1.0 / float(cfg.get("input.poll_hz"))
        self._default_deadzone = float(cfg.get("input.default_deadzone"))
        self._retry_s = float(cfg.get("input.hotplug_retry_s"))
        self._keyboard_enabled = bool(cfg.get("input.keyboard.enabled"))

    def run(self) -> None:
        log.info("Input poller running at %.1f Hz", 1.0 / self._period)
        self._try_start_backend()
        next_tick = time.perf_counter()
        try:
            while not self.stopping:
                if self._config.version != self._settings_version:
                    self._load_settings()
                    log.info("Input settings reloaded (%.1f Hz)", 1.0 / self._period)
                self._tick()
                next_tick += self._period  # absolute schedule: no cumulative drift
                delay = next_tick - time.perf_counter()
                if delay > 0:
                    self.wait(delay)
                else:
                    self._overruns += 1
                    if delay < -5 * self._period:  # fell far behind: resync, don't burst
                        next_tick = time.perf_counter()
        finally:
            self._publish_neutral()
            try:
                self._backend.stop()
            except Exception:
                log.debug("Backend stop failed", exc_info=True)
            log.info("Input poller stopped (%d overrun(s))", self._overruns)


    def _tick(self) -> None:
        frame = self._poll()
        self._update_devices(frame)
        key_events = self._handle_keys(frame)

        profile = self._profiles.active
        controller = self._known.get(self._primary) if self._primary is not None else None
        held_neutral = self._learn_step(controller, key_events)
        axes, buttons = map_inputs(
            profile,
            None if held_neutral else controller,
            () if held_neutral else self._keys_down,
            self._default_deadzone,
        )
        self._publish_button_edges(buttons)
        self._seq += 1
        self.bus.publish(
            Topics.INPUT_STATE,
            InputSnapshot(
                seq=self._seq,
                ts=time.monotonic(),
                controller=controller.name if controller else None,
                axes=axes,
                buttons=buttons,
                keys_down=frozenset(self._keys_down),
            ),
        )

    def _learn_step(
        self, controller: ControllerState | None, key_events: list[tuple[str, bool]]
    ) -> bool:
        now = time.monotonic()
        for event in self._learn_cmds.drain():
            if event.topic == Topics.INPUT_LEARN_START:
                self._detector = Detector()
                self._learn_deadline = now + LEARN_TIMEOUT_S
                self._release_deadline = None
                log.info("Learn mode: waiting for an input")
            else:
                self._detector = None
                self._release_deadline = now + RELEASE_TIMEOUT_S
        if self._detector is not None:
            found = self._detector.update(controller, key_events)
            if found is not None or now > self._learn_deadline:
                self.bus.publish(Topics.INPUT_LEARNED, found)  # None means timed out
                self._detector = None
                self._release_deadline = now + RELEASE_TIMEOUT_S
            return True
        if self._release_deadline is not None:
            if now > self._release_deadline or inputs_idle(controller, self._keys_down):
                self._release_deadline = None
                return False
            return True
        return False

    def _poll(self) -> BackendFrame:
        if not self._backend_ok:
            if time.monotonic() >= self._next_retry:
                self._try_start_backend()
            if not self._backend_ok:
                return BackendFrame()
        try:
            return self._backend.poll()
        except Exception:
            log.exception("Input backend poll failed")
            self._backend_failed("poll failed")
            return BackendFrame()

    def _try_start_backend(self) -> None:
        try:
            self._backend.start()
        except Exception as exc:
            if self._backend_alerted:
                log.debug("Backend restart failed: %s", exc)
            else:
                log.error("Input backend failed to start: %s", exc)
            self._backend_failed(f"start failed: {exc}")
            return
        self._backend_ok = True
        if self._backend_alerted:
            self._backend_alerted = False
            self._notify("info", "Input backend recovered")

    def _backend_failed(self, reason: str) -> None:
        self._backend_ok = False
        self._next_retry = time.monotonic() + self._retry_s
        try:
            self._backend.stop()
        except Exception:
            log.debug("Backend stop after failure raised", exc_info=True)
        if not self._backend_alerted:
            self._backend_alerted = True
            self._notify(
                "error", f"Input backend unavailable ({reason}); retrying every {self._retry_s:g}s"
            )


    def _update_devices(self, frame: BackendFrame) -> None:
        old_ids, new_ids = set(self._known), set(frame.controllers)
        removed = [self._known[i] for i in sorted(old_ids - new_ids)]
        added = [frame.controllers[i] for i in sorted(new_ids - old_ids)]
        self._known = dict(frame.controllers)

        for pad in removed:
            log.warning("Controller disconnected: %s", pad.name)
            self.bus.publish(
                Topics.INPUT_DEVICE_DISCONNECTED,
                DeviceEvent(pad.instance_id, pad.name, pad.guid, connected=False),
            )
            self._notify("warning", f"Controller disconnected: {pad.name} - controls neutral")
        for pad in added:
            log.info("Controller connected: %s", pad.name)
            self.bus.publish(
                Topics.INPUT_DEVICE_CONNECTED,
                DeviceEvent(pad.instance_id, pad.name, pad.guid, connected=True),
            )
            self._notify("info", f"Controller connected: {pad.name}")
            self._auto_profile(pad)

        if self._primary not in self._known:
            self._primary = min(self._known) if self._known else None

    def _auto_profile(self, pad: ControllerState) -> None:
        match = self._profiles.for_controller(pad.name, pad.guid)
        if match is None:
            log.info("No profile matches '%s'; keeping '%s'", pad.name, self._profiles.active.name)
            return
        if match.name == self._profiles.active.name:
            return
        self._profiles.activate(match.name)
        self.bus.publish(
            Topics.INPUT_PROFILE_CHANGED, ProfileChanged(match.name, f"controller:{pad.name}")
        )
        self._notify("info", f"Profile '{match.name}' loaded for {pad.name}")

    def _handle_keys(self, frame: BackendFrame) -> list[tuple[str, bool]]:
        events = [(e.key, e.down) for e in frame.key_events]
        if self._gui_keys is not None:
            events += [(e.payload.key, e.payload.down) for e in self._gui_keys.drain()]

        if frame.release_all_keys or not self._keyboard_enabled:
            for key in sorted(self._keys_down):  # no KEYUP will come: never leave keys stuck
                self._publish_key(key, False)
            self._keys_down.clear()
            if not self._keyboard_enabled:
                return

        for key, down in events:
            if down:
                self._keys_down.add(key)
            else:
                self._keys_down.discard(key)
            self._publish_key(key, down)

    def _publish_key(self, key: str, down: bool) -> None:
        binding = self._profiles.active.keys.get(key)
        action = (binding.axis or binding.button) if binding else None
        self.bus.publish(Topics.INPUT_KEY, KeyPress(key, down, action))

    def _publish_button_edges(self, buttons: dict[str, bool]) -> None:
        now = time.monotonic()
        for action, pressed in buttons.items():
            if pressed != self._prev_buttons.get(action, False):
                self.bus.publish(Topics.INPUT_BUTTON, ButtonEvent(action, pressed, now))
        for action, was_pressed in self._prev_buttons.items():
            if was_pressed and action not in buttons:  # profile switched mid-press
                self.bus.publish(Topics.INPUT_BUTTON, ButtonEvent(action, False, now))
        self._prev_buttons = dict(buttons)


    def _publish_neutral(self) -> None:
        """Final all-zero sample so downstream consumers never keep a stale command."""
        axes, buttons = map_inputs(self._profiles.active, None, (), self._default_deadzone)
        self._seq += 1
        self.bus.publish(
            Topics.INPUT_STATE,
            InputSnapshot(self._seq, time.monotonic(), None, axes, buttons, frozenset()),
        )

    def _notify(self, level: str, message: str) -> None:
        {"info": log.info, "warning": log.warning, "error": log.error}[level](message)
        self.bus.publish(Topics.UI_NOTIFY, Notification(level, message, self.name))