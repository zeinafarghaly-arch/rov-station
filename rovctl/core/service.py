"""Base class for the long-running workers (input, networking, MAVLink, video, GUI...)."""

from __future__ import annotations

import logging
import threading
from abc import ABC, abstractmethod

from .bus import EventBus
from .events import Topics
from .messages import Notification

log = logging.getLogger(__name__)


class Service(ABC):
    """A named worker thread with a cooperative stop flag.

    Subclasses talk to the rest of the program only through ``self.bus``. Create
    subscriptions in ``setup`` (called on the starting thread, before the worker thread
    runs) so no event published right after ``start()`` can be missed.
    """

    name = "service"

    def __init__(self, bus: EventBus) -> None:
        self.bus = bus
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def setup(self) -> None:  # noqa: B027 - optional hook
        """Optional hook: create bus subscriptions here."""

    @abstractmethod
    def run(self) -> None:
        """Worker body. Loop until ``self.stopping`` is true."""

    @property
    def stopping(self) -> bool:
        return self._stop_event.is_set()

    def wait(self, timeout: float) -> bool:
        """Sleep up to ``timeout`` seconds; returns True early if a stop was requested."""
        return self._stop_event.wait(timeout)

    def start(self) -> None:
        if self.is_alive():
            return
        self._stop_event.clear()
        self.setup()
        self._thread = threading.Thread(target=self._run_guarded, name=self.name, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def join(self, timeout: float | None = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout)

    def is_alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _run_guarded(self) -> None:
        try:
            self.run()
        except Exception:
            log.exception("Service %s crashed", self.name)
            self.bus.publish(
                Topics.UI_NOTIFY,
                Notification("error", f"Service '{self.name}' crashed - see log", self.name),
            )
