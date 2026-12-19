import time

from rovctl.core.events import Topics
from tests.conftest import wait_for
from tests.test_poller import rig  


def test_learn_reports_the_pressed_button_and_does_not_actuate(rig):
    r = rig()
    learned = r.bus.subscribe(Topics.INPUT_LEARNED)
    buttons = r.bus.subscribe(Topics.INPUT_BUTTON, maxsize=100)
    r.backend.add_controller()
    r.poller.start()
    time.sleep(0.2)
    r.bus.publish(Topics.INPUT_LEARN_START)
    time.sleep(0.2)
    r.backend.set_button(1, True)  # bound to "arm" in the test profile
    event = wait_for(learned, lambda e: True)
    assert event is not None and (event.payload.kind, event.payload.index) == ("button", 1)
    time.sleep(0.3)
    r.backend.set_button(1, False)
    time.sleep(0.3)
    assert buttons.drain() == [] 


def test_normal_operation_resumes_after_learning(rig):  
    r = rig()
    learned = r.bus.subscribe(Topics.INPUT_LEARNED)
    buttons = r.bus.subscribe(Topics.INPUT_BUTTON, maxsize=100)
    r.backend.add_controller()
    r.poller.start()
    r.bus.publish(Topics.INPUT_LEARN_START)
    time.sleep(0.2)
    r.backend.set_button(1, True)
    assert wait_for(learned, lambda e: True) is not None
    r.backend.set_button(1, False)
    time.sleep(0.3)
    r.backend.set_button(1, True)
    assert wait_for(buttons, lambda e: e.payload.action == "arm") is not None