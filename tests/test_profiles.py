import json

import pytest

from rovctl.input.profiles import Profile, ProfileError, ProfileManager
from tests.conftest import GAMEPAD_PROFILE, ROOT


def test_dict_roundtrip_is_lossless():
    profile = Profile.from_dict(GAMEPAD_PROFILE)
    assert Profile.from_dict(profile.to_dict()) == profile


def test_shipped_profiles_are_valid():
    for path in (ROOT / "config" / "profiles").glob("*.json"):
        Profile.from_dict(json.loads(path.read_text()))


@pytest.mark.parametrize(
    "bad",
    [
        [],
        {"name": ""},
        {"name": "x", "axes": {"zero": {"action": "a"}}},
        {"name": "x", "axes": {"0": {}}},
        {"name": "x", "axes": {"0": {"action": "a", "deadzone": 1.5}}},
        {"name": "x", "hats": {"0": {"sideways": "a"}}},
        {"name": "x", "keys": {"w": {"axis": "a", "button": "b"}}},
        {"name": "x", "keys": {"w": {}}},
        {"name": "x", "buttons": {"-1": "a"}},
    ],
)
def test_malformed_profiles_raise(bad):
    with pytest.raises(ProfileError):
        Profile.from_dict(bad)


def test_manager_loads_directory_and_activates_default(profiles_dir):
    manager = ProfileManager(profiles_dir, "pad")
    assert manager.load_all() == ["other", "pad"]
    assert manager.active.name == "pad"


def test_builtin_profile_used_when_directory_empty(tmp_path):
    manager = ProfileManager(tmp_path / "none", "default")
    assert manager.load_all() == []
    assert manager.active.name == "builtin"


def test_activate_unknown_raises(profiles_dir):
    manager = ProfileManager(profiles_dir, "pad")
    manager.load_all()
    with pytest.raises(ProfileError):
        manager.activate("ghost")


def test_for_controller_matches_name_case_insensitively(profiles_dir):
    manager = ProfileManager(profiles_dir, "pad")
    manager.load_all()
    assert manager.for_controller("Wireless Controller").name == "other"
    assert manager.for_controller("Totally Unknown") is None


def test_guid_match_beats_name_match(profiles_dir):
    data = {"name": "guid-one", "match": {"guids": ["abc123"]}}
    (profiles_dir / "guid.json").write_text(json.dumps(data))
    manager = ProfileManager(profiles_dir, "pad")
    manager.load_all()
    assert manager.for_controller("Fake Pad", "ABC123").name == "guid-one"


def test_bad_file_keeps_previous_version(profiles_dir):
    manager = ProfileManager(profiles_dir, "pad")
    manager.load_all()
    (profiles_dir / "pad.json").write_text("{ broken")
    manager.load_all()
    assert manager.get("pad").axes  # still the last good copy
    assert manager.active.name == "pad"


def test_reload_changed_applies_edits_without_restart(profiles_dir):
    manager = ProfileManager(profiles_dir, "pad")
    manager.load_all()
    assert manager.reload_changed() is False

    edited = {**GAMEPAD_PROFILE, "axes": {"0": {"action": "roll"}}}
    (profiles_dir / "pad.json").write_text(json.dumps(edited, indent=4))

    assert manager.reload_changed() is True
    assert [a.action for a in manager.active.axes.values()] == ["roll"]


def test_save_writes_readable_json_and_reloads(profiles_dir):
    manager = ProfileManager(profiles_dir, "pad")
    manager.load_all()
    path = manager.save(Profile.from_dict({"name": "My Profile!", "axes": {"2": {"action": "z"}}}))
    assert path.name == "My_Profile_.json"
    assert json.loads(path.read_text())["axes"]["2"]["action"] == "z"
    assert "My Profile!" in manager.names()
    assert manager.reload_changed() is False  # our own save must not trigger a reload


def test_associate_adds_controller_match(profiles_dir):
    manager = ProfileManager(profiles_dir, "pad")
    manager.load_all()
    manager.associate("pad", controller_name="Joystick 9000", guid="g-1")
    assert manager.for_controller("Joystick 9000 Deluxe").name == "pad"
    assert manager.for_controller("x", "g-1").name == "pad"
