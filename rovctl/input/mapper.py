"""Pure function: raw controller state + held keys + profile -> named actions."""

from __future__ import annotations

from collections.abc import Iterable

from .backends import ControllerState
from .deadzone import apply_deadzone, apply_expo
from .profiles import Profile


def map_inputs(
    profile: Profile,
    controller: ControllerState | None,
    keys_down: Iterable[str],
    default_deadzone: float,
) -> tuple[dict[str, float], dict[str, bool]]:
    """Return (axes, buttons) keyed by action name.

    Controller and keyboard contributions are summed (axes, clamped to -1..1) or OR-ed
    (buttons), so both devices work at the same time. Every action the profile declares
    is always present, at neutral when idle or when no controller is connected.
    """
    axes: dict[str, float] = {b.action: 0.0 for b in profile.axes.values()}
    buttons: dict[str, bool] = {a: False for a in profile.buttons.values()}
    for directions in profile.hats.values():
        for action in directions.values():
            buttons.setdefault(action, False)
    for binding in profile.keys.values():
        if binding.axis:
            axes.setdefault(binding.axis, 0.0)
        if binding.button:
            buttons.setdefault(binding.button, False)

    if controller is not None:
        for index, axis in profile.axes.items():
            if index >= len(controller.axes):
                continue
            deadzone = default_deadzone if axis.deadzone is None else axis.deadzone
            value = apply_deadzone(controller.axes[index], deadzone)
            if axis.invert:
                value = -value
            axes[axis.action] += apply_expo(value, axis.expo) * axis.scale
        for index, action in profile.buttons.items():
            if index < len(controller.buttons) and controller.buttons[index]:
                buttons[action] = True
        for index, directions in profile.hats.items():
            if index >= len(controller.hats):
                continue
            x, y = controller.hats[index]
            active = {"right": x > 0, "left": x < 0, "up": y > 0, "down": y < 0}
            for direction, action in directions.items():
                if active[direction]:
                    buttons[action] = True

    for key in keys_down:
        binding = profile.keys.get(key)
        if binding is None:
            continue
        if binding.axis:
            axes[binding.axis] += binding.value
        if binding.button:
            buttons[binding.button] = True

    # `+ 0.0` turns -0.0 into 0.0 so neutral always reads as plain zero.
    return {k: max(-1.0, min(1.0, v)) + 0.0 for k, v in axes.items()}, buttons
