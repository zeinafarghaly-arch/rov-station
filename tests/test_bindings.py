import pytest

from rovctl.gui.bindings import BindingDraft, BindingError, Row
from rovctl.input.profiles import Profile
from tests.conftest import GAMEPAD_PROFILE


def draft():
    return BindingDraft.from_profile(Profile.from_dict(GAMEPAD_PROFILE))


def test_round_trip_keeps_the_profile():
    base = Profile.from_dict(GAMEPAD_PROFILE)
    assert BindingDraft.from_profile(base).to_profile("pad", base) == base


def test_binding_any_input_to_any_action():
    d = draft()
    d.set_binding(Row(("button", 5), "gripper1_open"))
    d.set_binding(Row(("hat", 0, "left"), "pump2_toggle"))
    d.set_binding(Row(("key", "z"), "arm"))
    d.set_binding(Row(("key", "x"), "heave", value=-1.0))
    p = d.to_profile("new")
    assert p.buttons[5] == "gripper1_open"
    assert p.hats[0]["left"] == "pump2_toggle"
    assert p.keys["z"].button == "arm"
    assert (p.keys["x"].axis, p.keys["x"].value) == ("heave", -1.0)


def test_conflict_two_actions_on_one_input_is_reported_and_blocks_saving():
    d = draft()
    d.set_binding(Row(("button", 0), "arm")) 
    assert d.conflict_rows() == {i for i, r in enumerate(d.rows) if r.source == ("button", 0)}
    assert "Button 0" in d.warnings()[0]
    with pytest.raises(BindingError):
        d.to_profile("x")


def test_removing_the_duplicate_clears_the_conflict():
    d = draft()
    d.set_binding(Row(("button", 0), "arm"))
    d.remove(len(d.rows) - 1)
    assert d.warnings() == []


def test_axis_and_button_actions_are_not_mixed_up():
    d = draft()
    with pytest.raises(BindingError):
        d.set_binding(Row(("axis", 4), "arm"))
    with pytest.raises(BindingError):
        d.set_binding(Row(("button", 9), "surge"))