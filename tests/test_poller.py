import time
from types import SimpleNamespace

import pytest

from rovctl.core.bus import EventBus
from rovctl.core.events import Topics
from rovctl.core.messages import KeyPress
from rovctl.input import FakeBackend, InputPoller, ProfileManager
from tests.conftest import wait_for, wait_until


@pytest.fixture
def rig(make_config, profiles_dir):
    def build(**config_overrides):
        bus = EventBus()
        config = make_config(**config_overrides)
        profiles = ProfileManager(profiles_dir, "pad")
        profiles.load_all()
        backend = FakeBackend()
        poller = InputPoller(bus, config, backend, profiles)
        return SimpleNamespace(
            bus=bus, config=config, profiles=profiles, backend=backend, poller=poller
        )

    created = []

    def factory(**kwargs):
        r = build(**kwargs)
        created.append(r)
        return r

    yield factory
    for r in created:
        r.poller.stop()
        r.poller.join(2)


def state_with(predicate):
    return lambda e: e.topic == Topics.INPUT_STATE and predicate(e.payload)


def test_publishes_state_at_the_configured_rate(rig):
    r = rig(input={"poll_hz": 50})
    sub = r.bus.subscribe(Topics.INPUT_STATE, maxsize=1000)
    r.poller.start()
    time.sleep(1.0)
    r.poller.stop()
    r.poller.join(2)
    count = len(sub.drain()) - 1  # last one is the final neutral sample
    assert 35 <= count <= 60


def test_axes_are_deadzoned_and_mapped(rig):
    r = rig()
    sub = r.bus.subscribe(Topics.INPUT_STATE, maxsize=2000)
    r.backend.add_controller()
    r.backend.set_axis(0, 0.05)  # drift, inside dead-zone
    r.backend.set_axis(1, -1.0)
    r.poller.start()
    event = wait_for(sub, state_with(lambda s: s.controller == "Fake Pad"))
    assert event is not None
    assert event.payload.axes["sway"] == 0.0
    assert event.payload.axes["surge"] == pytest.approx(1.0)


def test_controller_and_keyboard_simultaneously(rig):
    r = rig()
    sub = r.bus.subscribe(Topics.INPUT_STATE, maxsize=2000)
    keys = r.bus.subscribe(Topics.INPUT_KEY, maxsize=100)
    r.backend.add_controller()
    r.backend.set_axis(1, -0.55)
    r.backend.key("d", True)
    r.poller.start()
    event = wait_for(sub, state_with(lambda s: s.axes["sway"] == 1.0 and s.axes["surge"] > 0))
    assert event is not None
    assert "d" in event.payload.keys_down
    key_event = wait_for(keys, lambda e: True)
    assert key_event.payload == KeyPress("d", True, "sway")

    r.backend.key("d", False)
    assert wait_for(sub, state_with(lambda s: s.axes["sway"] == 0.0)) is not None


def test_button_edges_are_published_once(rig):
    r = rig()
    buttons = r.bus.subscribe(Topics.INPUT_BUTTON, maxsize=100)
    r.backend.add_controller()
    r.poller.start()
    time.sleep(0.1)
    r.backend.set_button(0, True)
    down = wait_for(buttons, lambda e: e.payload.action == "lights_toggle")
    assert down.payload.pressed is True
    time.sleep(0.15)
    r.backend.set_button(0, False)
    up = wait_for(buttons, lambda e: e.payload.action == "lights_toggle")
    assert up.payload.pressed is False
    assert buttons.drain() == []  # held-down ticks produced no extra events


def test_hotplug_disconnect_zeroes_controls_and_notifies_then_reconnects(rig):
    r = rig()
    sub = r.bus.subscribe(Topics.INPUT_STATE, maxsize=5000)
    notes = r.bus.subscribe(Topics.UI_NOTIFY, maxsize=100)
    devices = r.bus.subscribe("input.device.*", maxsize=100)
    r.backend.add_controller()
    r.backend.set_axis(0, 1.0)
    r.poller.start()
    assert wait_for(sub, state_with(lambda s: s.axes["sway"] == 1.0)) is not None
    assert wait_for(devices, lambda e: e.topic == Topics.INPUT_DEVICE_CONNECTED) is not None

    r.backend.remove_controller()
    assert wait_for(devices, lambda e: e.topic == Topics.INPUT_DEVICE_DISCONNECTED) is not None
    gone = wait_for(sub, state_with(lambda s: s.controller is None))
    assert gone.payload.axes["sway"] == 0.0  # vehicle must not keep the last command
    warning = wait_for(notes, lambda e: e.payload.level == "warning")
    assert "disconnected" in warning.payload.message

    r.backend.add_controller()
    r.backend.set_axis(0, 0.6)
    assert wait_for(devices, lambda e: e.topic == Topics.INPUT_DEVICE_CONNECTED) is not None
    assert wait_for(sub, state_with(lambda s: s.axes["sway"] > 0.4)) is not None
    assert r.poller.is_alive()


def test_backend_exceptions_do_not_kill_the_poller(rig):
    r = rig(input={"hotplug_retry_s": 0.05})
    sub = r.bus.subscribe(Topics.INPUT_STATE, maxsize=5000)
    notes = r.bus.subscribe(Topics.UI_NOTIFY, maxsize=100)
    r.backend.add_controller()
    r.backend.set_axis(0, 1.0)
    r.poller.start()
    assert wait_for(sub, state_with(lambda s: s.axes["sway"] == 1.0)) is not None

    r.backend.fail_polls = 1
    error = wait_for(notes, lambda e: e.payload.level == "error")
    assert error is not None and "unavailable" in error.payload.message
    assert wait_for(notes, lambda e: "recovered" in e.payload.message) is not None
    assert wait_for(sub, state_with(lambda s: s.axes["sway"] == 1.0)) is not None
    assert r.poller.is_alive()


def test_backend_that_fails_to_start_is_retried(rig):
    r = rig(input={"hotplug_retry_s": 0.05})
    r.backend.fail_starts = 2
    notes = r.bus.subscribe(Topics.UI_NOTIFY, maxsize=100)
    r.poller.start()
    assert wait_for(notes, lambda e: "recovered" in e.payload.message, timeout=3) is not None
    assert r.backend.starts == 1


def test_controller_connect_auto_loads_its_profile(rig):
    r = rig()
    changed = r.bus.subscribe(Topics.INPUT_PROFILE_CHANGED, maxsize=10)
    r.poller.start()
    time.sleep(0.1)
    assert r.profiles.active.name == "pad"
    r.backend.add_controller(name="Wireless Controller")
    event = wait_for(changed, lambda e: True)
    assert event.payload.name == "other"
    assert r.profiles.active.name == "other"


def test_unrecognised_controller_keeps_current_profile(rig):
    r = rig()
    changed = r.bus.subscribe(Topics.INPUT_PROFILE_CHANGED, maxsize=10)
    r.backend.add_controller(name="Mystery Stick")
    r.poller.start()
    time.sleep(0.2)
    assert changed.drain() == []
    assert r.profiles.active.name == "pad"


def test_keys_can_arrive_over_the_bus_from_the_gui(rig):
    r = rig()
    sub = r.bus.subscribe(Topics.INPUT_STATE, maxsize=5000)
    r.poller.start()
    r.bus.publish(Topics.GUI_KEY, KeyPress("w", True))
    assert wait_for(sub, state_with(lambda s: s.axes["surge"] == 1.0)) is not None
    r.bus.publish(Topics.GUI_KEY, KeyPress("w", False))
    assert wait_for(sub, state_with(lambda s: s.axes["surge"] == 0.0)) is not None


def test_focus_loss_releases_held_keys(rig):
    r = rig()
    sub = r.bus.subscribe(Topics.INPUT_STATE, maxsize=5000)
    r.backend.key("w", True)
    r.poller.start()
    assert wait_for(sub, state_with(lambda s: s.axes["surge"] == 1.0)) is not None
    r.backend.release_all_keys()
    assert wait_for(sub, state_with(lambda s: s.axes["surge"] == 0.0)) is not None


def test_slow_subscriber_cannot_stall_sampling(rig):
    r = rig(input={"poll_hz": 100})
    stalled = r.bus.subscribe(Topics.INPUT_STATE, maxsize=5)  # never read
    counter = r.bus.subscribe(Topics.INPUT_STATE, maxsize=5000)
    r.poller.start()
    time.sleep(0.5)
    r.poller.stop()
    r.poller.join(2)
    assert len(counter.drain()) >= 35
    assert stalled.dropped > 0


def test_rate_change_applies_live_without_restart(rig):
    r = rig(input={"poll_hz": 20})
    sub = r.bus.subscribe(Topics.INPUT_STATE, maxsize=5000)
    r.poller.start()
    time.sleep(0.5)
    slow = len(sub.drain())
    r.config.set("input.poll_hz", 100)
    time.sleep(0.5)
    fast = len(sub.drain())
    assert fast > slow * 2


def test_final_neutral_sample_on_stop(rig):
    r = rig()
    sub = r.bus.subscribe(Topics.INPUT_STATE, maxsize=5000)
    r.backend.add_controller()
    r.backend.set_axis(0, 1.0)
    r.poller.start()
    assert wait_for(sub, state_with(lambda s: s.axes["sway"] == 1.0)) is not None
    r.poller.stop()
    assert wait_until(lambda: not r.poller.is_alive())
    last = sub.drain()[-1].payload
    assert last.controller is None and last.axes["sway"] == 0.0
