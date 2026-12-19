from rovctl.input.backends import ControllerState
from rovctl.input.learn import Detector, inputs_idle


def pad(axes=(0.0, 0.0), buttons=(False, False), hats=((0, 0),), instance_id=0):
    return ControllerState(instance_id, "Pad", "guid", tuple(axes), tuple(buttons), tuple(hats))


def test_button_press_is_detected_once_released_first():
    d = Detector()
    assert d.update(pad()) is None
    found = d.update(pad(buttons=(False, True)))
    assert (found.kind, found.index) == ("button", 1)


def test_input_already_held_when_learning_starts_is_ignored():
    d = Detector()
    assert d.update(pad(buttons=(True, False))) is None  
    assert d.update(pad(buttons=(True, False))) is None
    assert d.update(pad(buttons=(True, True))).index == 1


def test_axis_must_move_far_from_rest_and_reports_direction():
    d = Detector()
    d.update(pad(axes=(-1.0, 0.0))) 
    assert d.update(pad(axes=(-0.9, 0.2))) is None
    found = d.update(pad(axes=(-1.0, -0.8)))
    assert (found.kind, found.index) == ("axis", 1)
    assert found.value < 0


def test_hat_direction_and_keyboard():
    d = Detector()
    d.update(pad())
    found = d.update(pad(hats=((0, 1),)))
    assert (found.kind, found.index, found.direction) == ("hat", 0, "up")
    assert Detector().update(None, [("w", False), ("a", True)]).key == "a"


def test_inputs_idle():
    assert inputs_idle(pad(), [])
    assert not inputs_idle(pad(buttons=(True, False)), [])
    assert not inputs_idle(None, ["w"])
    assert not inputs_idle(pad(axes=(0.9, 0.0)), [])