import pytest

from rovctl.input.backends import ControllerState
from rovctl.input.mapper import map_inputs
from rovctl.input.profiles import Profile
from tests.conftest import GAMEPAD_PROFILE

PROFILE = Profile.from_dict(GAMEPAD_PROFILE)


def pad(axes=(0.0, 0.0), buttons=(False, False), hats=((0, 0),)):
    return ControllerState(0, "Fake Pad", "g", tuple(axes), tuple(buttons), tuple(hats))


def test_all_declared_actions_present_and_neutral_without_controller():
    axes, buttons = map_inputs(PROFILE, None, (), 0.1)
    assert axes == {"sway": 0.0, "surge": 0.0}
    assert set(buttons) == {"lights_toggle", "arm", "tilt_up", "tilt_down", "disarm"}
    assert not any(buttons.values())


def test_stick_drift_inside_deadzone_is_ignored():
    axes, _ = map_inputs(PROFILE, pad(axes=(0.06, -0.08)), (), 0.1)
    assert axes == {"sway": 0.0, "surge": 0.0}


def test_invert_and_deadzone_rescale():
    axes, _ = map_inputs(PROFILE, pad(axes=(0.0, -0.55)), (), 0.1)
    assert axes["surge"] == pytest.approx(0.5)  # inverted, dead-zone rescaled


def test_default_deadzone_used_when_binding_has_none():
    profile = Profile.from_dict({"name": "n", "axes": {"0": {"action": "a"}}})
    assert map_inputs(profile, pad(axes=(0.3,)), (), 0.5)[0]["a"] == 0.0
    assert map_inputs(profile, pad(axes=(0.3,)), (), 0.1)[0]["a"] > 0.0


def test_buttons_and_hat_directions():
    _, buttons = map_inputs(PROFILE, pad(buttons=(True, False), hats=((0, 1),)), (), 0.1)
    assert buttons["lights_toggle"] and buttons["tilt_up"]
    assert not buttons["arm"] and not buttons["tilt_down"]


def test_keyboard_and_controller_work_simultaneously():
    axes, buttons = map_inputs(PROFILE, pad(axes=(0.0, -1.0)), {"d", "space"}, 0.1)
    assert axes["surge"] == pytest.approx(1.0)  # from the stick
    assert axes["sway"] == pytest.approx(1.0)  # from the 'd' key
    assert buttons["disarm"]


def test_keyboard_works_with_no_controller_at_all():
    axes, _ = map_inputs(PROFILE, None, {"w"}, 0.1)
    assert axes["surge"] == 1.0


def test_contributions_are_clamped():
    axes, _ = map_inputs(PROFILE, pad(axes=(1.0, 0.0)), {"d"}, 0.1)
    assert axes["sway"] == 1.0


def test_unmapped_keys_and_out_of_range_indices_are_ignored():
    profile = Profile.from_dict({"name": "n", "axes": {"9": {"action": "a"}}})
    axes, _ = map_inputs(profile, pad(), {"z"}, 0.1)
    assert axes == {"a": 0.0}


def test_neutral_axes_are_positive_zero():
    axes, _ = map_inputs(PROFILE, pad(axes=(0.0, 0.0)), (), 0.1)
    assert str(axes["surge"]) == "0.0"  # not "-0.0"
