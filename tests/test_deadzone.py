import math

import pytest

from rovctl.input.deadzone import apply_deadzone, apply_expo, apply_radial_deadzone


@pytest.mark.parametrize("value", [0.0, 0.05, -0.05, 0.1, -0.1])
def test_inside_deadzone_is_zero(value):
    assert apply_deadzone(value, 0.1) == 0.0


def test_rescaled_so_output_starts_at_zero_and_reaches_one():
    assert apply_deadzone(0.1001, 0.1) == pytest.approx(0.0, abs=1e-3)
    assert apply_deadzone(1.0, 0.1) == pytest.approx(1.0)
    assert apply_deadzone(0.55, 0.1) == pytest.approx(0.5)


def test_symmetric_for_negative_values():
    assert apply_deadzone(-0.55, 0.1) == pytest.approx(-0.5)
    assert apply_deadzone(-1.0, 0.1) == pytest.approx(-1.0)


def test_output_is_clamped():
    assert apply_deadzone(1.5, 0.1) == 1.0


def test_zero_deadzone_is_identity():
    assert apply_deadzone(0.37, 0.0) == pytest.approx(0.37)


def test_radial_deadzone_keeps_direction():
    assert apply_radial_deadzone(0.05, 0.05, 0.2) == (0.0, 0.0)
    x, y = apply_radial_deadzone(0.6, 0.8, 0.2)
    assert math.atan2(y, x) == pytest.approx(math.atan2(0.8, 0.6))
    assert math.hypot(x, y) == pytest.approx(1.0)


def test_expo_blends_linear_and_cubic():
    assert apply_expo(0.5, 0.0) == pytest.approx(0.5)
    assert apply_expo(0.5, 1.0) == pytest.approx(0.125)
    assert apply_expo(-0.5, 1.0) == pytest.approx(-0.125)
    assert apply_expo(1.0, 0.7) == pytest.approx(1.0)
