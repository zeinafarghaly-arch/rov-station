"""Thread-safe publish/subscribe event bus.

Every subscriber owns a bounded queue. ``publish`` never blocks: if a subscriber is slow
its oldest event is dropped, so a stalled GUI or network thread can never stall input
sampling. Subscribers pull events from their own thread with ``get``/``drain``.
"""

from __future__ import annotations

import queue
import threading

from .events import Event


def _matches(pattern: str, topic: str) -> bool:
    if pattern == "*" or pattern == topic:
        return True
    if pattern.endswith(".*"):
        return topic.startswith(pattern[:-1])
    return False


class Subscription:
    def __init__(self, bus: EventBus, patterns: tuple[str, ...], maxsize: int) -> None:
        self._bus = bus
        self.patterns = patterns
        self._queue: queue.Queue[Event] = queue.Queue(maxsize=maxsize)
        self._lock = threading.Lock()
        self._dropped = 0

    @property
    def dropped(self) -> int:
        with self._lock:
            return self._dropped

    def matches(self, topic: str) -> bool:
        return any(_matches(p, topic) for p in self.patterns)

    def offer(self, event: Event) -> None:
        """Enqueue without ever blocking; drop the oldest event when full."""
        try:
            self._queue.put_nowait(event)
            return
        except queue.Full:
            pass
        try:
            self._queue.get_nowait()
        except queue.Empty:
            pass
        lost = 1
        try:
            self._queue.put_nowait(event)
        except queue.Full:
            lost += 1
        with self._lock:
            self._dropped += lost

    def get(self, timeout: float | None = None) -> Event | None:
        try:
            return self._queue.get(timeout=timeout)
        except queue.Empty:
            return None

    def drain(self) -> list[Event]:
        events: list[Event] = []
        while True:
            try:
                events.append(self._queue.get_nowait())
            except queue.Empty:
                return events

    def close(self) -> None:
        self._bus.unsubscribe(self)


class EventBus:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscriptions: tuple[Subscription, ...] = ()

    def subscribe(self, *patterns: str, maxsize: int = 1000) -> Subscription:
        """Subscribe to topics. Patterns: exact name, ``"prefix.*"``, or ``"*"``."""
        if not patterns:
            raise ValueError("subscribe() needs at least one topic pattern")
        sub = Subscription(self, tuple(patterns), maxsize)
        with self._lock:
            self._subscriptions = (*self._subscriptions, sub)
        return sub

    def unsubscribe(self, sub: Subscription) -> None:
        with self._lock:
            self._subscriptions = tuple(s for s in self._subscriptions if s is not sub)

    def publish(self, topic: str, payload: object = None) -> Event:
        event = Event(topic, payload)
        with self._lock:
            subscriptions = self._subscriptions
        for sub in subscriptions:
            if sub.matches(topic):
                sub.offer(event)
        return event