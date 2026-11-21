import json

import pytest

from rovctl.core.bus import EventBus
from rovctl.core.events import Topics
from rovctl.input import ProfileManager, ProfileService
from tests.conftest import GAMEPAD_PROFILE, wait_for


@pytest.fixture
def service(make_config, profiles_dir):
    bus = EventBus()
    config = make_config(input={"profile_watch_interval_s": 0.1})
    profiles = ProfileManager(profiles_dir, "pad")
    profiles.load_all()
    svc = ProfileService(bus, config, profiles)
    svc.start()
    yield bus, profiles, svc
    svc.stop()
    svc.join(2)


def test_select_command_switches_profile(service):
    bus, profiles, _ = service
    changed = bus.subscribe(Topics.INPUT_PROFILE_CHANGED, maxsize=10)
    bus.publish(Topics.INPUT_PROFILE_SELECT, "other")
    event = wait_for(changed, lambda e: True)
    assert event.payload.name == "other"
    assert profiles.active.name == "other"


def test_select_unknown_profile_notifies_error_and_keeps_active(service):
    bus, profiles, _ = service
    notes = bus.subscribe(Topics.UI_NOTIFY, maxsize=10)
    bus.publish(Topics.INPUT_PROFILE_SELECT, "ghost")
    assert wait_for(notes, lambda e: e.payload.level == "error") is not None
    assert profiles.active.name == "pad"


def test_editing_the_active_profile_file_applies_live(service, profiles_dir):
    bus, profiles, _ = service
    changed = bus.subscribe(Topics.INPUT_PROFILE_CHANGED, maxsize=10)
    edited = {**GAMEPAD_PROFILE, "axes": {"0": {"action": "roll"}}}
    (profiles_dir / "pad.json").write_text(json.dumps(edited, indent=2))
    assert wait_for(changed, lambda e: True, timeout=3) is not None
    assert [a.action for a in profiles.active.axes.values()] == ["roll"]


def test_save_command_writes_a_new_profile(service, profiles_dir):
    bus, profiles, _ = service
    notes = bus.subscribe(Topics.UI_NOTIFY, maxsize=10)
    bus.publish(Topics.INPUT_PROFILE_SAVE, {"name": "fresh", "axes": {"0": {"action": "a"}}})
    assert wait_for(notes, lambda e: "saved" in e.payload.message) is not None
    assert (profiles_dir / "fresh.json").exists()
    assert "fresh" in profiles.names()


def test_reload_command_rereads_files(service, profiles_dir):
    bus, profiles, _ = service
    notes = bus.subscribe(Topics.UI_NOTIFY, maxsize=10)
    (profiles_dir / "extra.json").write_text(json.dumps({"name": "extra"}))
    bus.publish(Topics.INPUT_PROFILES_RELOAD)
    assert wait_for(notes, lambda e: "reloaded" in e.payload.message) is not None
    assert "extra" in profiles.names()
