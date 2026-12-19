"""Dead-zone and response-curve maths for analogue axes."""

from __future__ import annotations

import math


def apply_deadzone(value: float, deadzone: float) -> float:
    """Zero out |value| <= deadzone and rescale the rest so output still spans 0..1.

    Rescaling avoids a jump at the dead-zone edge: the output grows smoothly from 0.
    """
    dz = min(max(deadzone, 0.0), 0.99)
    magnitude = abs(value)
    if magnitude <= dz:
        return 0.0
    return math.copysign(min((magnitude - dz) / (1.0 - dz), 1.0), value)


def apply_radial_deadzone(x: float, y: float, deadzone: float) -> tuple[float, float]:
    """Circular dead-zone for a stick pair; preserves the stick's direction."""
    dz = min(max(deadzone, 0.0), 0.99)
    magnitude = math.hypot(x, y)
    if magnitude <= dz:
        return 0.0, 0.0
    scale = min((magnitude - dz) / (1.0 - dz), 1.0) / magnitude
    return x * scale, y * scale


def apply_expo(value: float, expo: float) -> float:
    """Blend linear and cubic response: expo=0 is linear, 1 is fully cubic (fine control)."""
    e = min(max(expo, 0.0), 1.0)
    return (1.0 - e) * value + e * value**3
