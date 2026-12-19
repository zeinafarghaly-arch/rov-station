import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from rovctl.core.bus import EventBus
from rovctl.core.config import Config, deep_merge
from rovctl.input import FakeBackend, InputPoller, ProfileManager

ROOT = Path(__file__).resolve().parents[1]

GAMEPAD_PROFILE = {
    "name": "pad",
    "match": {"controller_names": ["fake pad"]},
    "axes": {
        "0": {"action": "sway", "deadzone": 0.1},
        "1": {"action": "surge", "deadzone": 0.1, "invert": True},
    },
    "buttons": {"0": "lights_toggle", "1": "arm"},
    "hats": {"0": {"up": "tilt_up", "down": "tilt_down"}},
    "keys": {
        "d": {"axis": "sway", "value": 1.0},
        "w": {"axis": "surge", "value": 1.0},
        "space": {"button": "disarm"},
    },
}

OTHER_PROFILE = {
    "name": "other",
    "match": {"controller_names": ["wireless controller"]},
    "axes": {"0": {"action": "yaw"}},
}


@pytest.fixture
def profiles_dir(tmp_path):
    directory = tmp_path / "profiles"
    directory.mkdir()
    (directory / "pad.json").write_text(json.dumps(GAMEPAD_PROFILE))
    (directory / "other.json").write_text(json.dumps(OTHER_PROFILE))
    return directory


@pytest.fixture
def make_config(tmp_path, profiles_dir):
    def _make(**overrides):
        data = json.loads((ROOT / "config" / "default.json").read_text())
        data = deep_merge(data, overrides)
        data["input"]["profiles_dir"] = str(profiles_dir)
        data["input"]["default_profile"] = "pad"
        data["input"]["backend"] = "fake"
        data["logging"]["file"] = str(tmp_path / "test.log")
        return Config(data, root=tmp_path)

    return _make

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

def wait_for(sub, predicate, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        event = sub.get(timeout=0.05)
        if event is not None and predicate(event):
            return event
    return None


def wait_until(condition, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.01)
    return False
