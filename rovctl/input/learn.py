from __future__ import annotations

from collections.abc import Iterable

from ..core.messages import LearnedInput
from .backends import ControllerState

AXIS_THRESHOLD = 0.6 


class Detector:
    def __init__(self, axis_threshold: float = AXIS_THRESHOLD) -> None:
        self.axis_threshold = axis_threshold
        self._rest: dict[int, tuple[float, ...]] = {}
        self._held: dict[int, set[tuple]] = {}

    def update(
        self, controller: ControllerState | None, key_events: Iterable[tuple[str, bool]] = ()
    ) -> LearnedInput | None:
        for key, down in (key_events or ()):
            if down:
                return LearnedInput("key", key=key)
        if controller is None:
            return None

        pressed: set[tuple] = {("button", i) for i, on in enumerate(controller.buttons) if on}
        for i, (x, y) in enumerate(controller.hats):
            for direction, active in (
                ("right", x > 0),
                ("left", x < 0),
                ("up", y > 0),
                ("down", y < 0),
            ):
                if active:
                    pressed.add(("hat", i, direction))

        pad = controller.instance_id
        first_sight = pad not in self._rest
        if first_sight:
            self._rest[pad] = controller.axes
        before = pressed if first_sight else self._held.get(pad, set())
        self._held[pad] = pressed

        who = {"controller": controller.name, "guid": controller.guid}
        for item in sorted(pressed - before, key=str):
            if item[0] == "button":
                return LearnedInput("button", item[1], **who)
            return LearnedInput("hat", item[1], item[2], **who)

        rest = self._rest[pad]
        for i, value in enumerate(controller.axes):
            moved = value - (rest[i] if i < len(rest) else 0.0)
            if abs(moved) >= self.axis_threshold:
                return LearnedInput("axis", i, value=round(moved, 2), **who)
        return None


def inputs_idle(controller: ControllerState | None, keys_down: Iterable[str]) -> bool:
    if any(True for _ in keys_down):
        return False
    if controller is None:
        return True
    return (
        not any(controller.buttons)
        and all(hat == (0, 0) for hat in controller.hats)
        and all(abs(axis) < AXIS_THRESHOLD for axis in controller.axes)
    )