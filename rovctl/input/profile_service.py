"""Profile housekeeping thread: file watching, reload, select and save commands.

File I/O lives here, off the polling thread, so a slow disk can never delay sampling.
"""

from __future__ import annotations

import logging
import time

from ..core.bus import EventBus
from ..core.config import Config
from ..core.events import Event, Topics
from ..core.messages import Notification, ProfileChanged
from ..core.service import Service
from .profiles import Profile, ProfileError, ProfileManager

log = logging.getLogger(__name__)


class ProfileService(Service):
    name = "profile-service"

    def __init__(self, bus: EventBus, config: Config, profiles: ProfileManager) -> None:
        super().__init__(bus)
        self._config = config
        self._profiles = profiles
        self._commands = None

    def setup(self) -> None:
        self._commands = self.bus.subscribe(
            Topics.INPUT_PROFILE_SELECT,
            Topics.INPUT_PROFILE_SAVE,
            Topics.INPUT_PROFILES_RELOAD,
            maxsize=64,
        )

    def run(self) -> None:
        assert self._commands is not None
        last_scan = time.monotonic()
        while not self.stopping:
            event = self._commands.get(timeout=0.2)
            if event is not None:
                self._handle(event)
            interval = float(self._config.get("input.profile_watch_interval_s"))
            if interval > 0 and time.monotonic() - last_scan >= interval:
                last_scan = time.monotonic()
                before = self._profiles.active
                if self._profiles.reload_changed():
                    self._announce_if_active_changed(before, "files changed")

    def _handle(self, event: Event) -> None:
        before = self._profiles.active
        try:
            if event.topic == Topics.INPUT_PROFILE_SELECT:
                profile = self._profiles.activate(str(event.payload))
                self.bus.publish(
                    Topics.INPUT_PROFILE_CHANGED, ProfileChanged(profile.name, "operator")
                )
                self._notify("info", f"Profile '{profile.name}' active")
            elif event.topic == Topics.INPUT_PROFILE_SAVE:
                profile = Profile.from_dict(event.payload)
                path = self._profiles.save(profile)
                self._notify("info", f"Profile '{profile.name}' saved to {path.name}")
                self._announce_if_active_changed(before, "saved")
            elif event.topic == Topics.INPUT_PROFILES_RELOAD:
                names = self._profiles.load_all()
                self._notify("info", f"Profiles reloaded: {', '.join(names) or 'none'}")
                self._announce_if_active_changed(before, "reloaded")
        except (ProfileError, OSError) as exc:
            log.error("Profile command %s failed: %s", event.topic, exc)
            self._notify("error", f"Profile command failed: {exc}")

    def _announce_if_active_changed(self, before: Profile, reason: str) -> None:
        after = self._profiles.active
        if after != before:
            self.bus.publish(Topics.INPUT_PROFILE_CHANGED, ProfileChanged(after.name, reason))
            self._notify("info", f"Profile '{after.name}' updated ({reason}) - applied live")

    def _notify(self, level: str, message: str) -> None:
        self.bus.publish(Topics.UI_NOTIFY, Notification(level, message, self.name))
