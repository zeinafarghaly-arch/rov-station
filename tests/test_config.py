import json

import pytest

from rovctl.core.config import Config, ConfigError, deep_merge
from tests.conftest import ROOT


def test_deep_merge_overrides_nested_keys_only():
    merged = deep_merge({"a": {"x": 1, "y": 2}, "b": 1}, {"a": {"y": 3}})
    assert merged == {"a": {"x": 1, "y": 3}, "b": 1}


def test_load_default_config_and_dotted_get():
    cfg = Config.load(ROOT / "config" / "default.json")
    assert cfg.get("input.poll_hz") == 50
    assert cfg.get("input.keyboard.source") == "window"
    assert cfg.get("nope.missing", 7) == 7
    with pytest.raises(KeyError):
        cfg.get("nope.missing")
    assert cfg.root == ROOT


def test_get_returns_copies():
    cfg = Config.load(ROOT / "config" / "default.json")
    section = cfg.section("input")
    section["poll_hz"] = 999
    assert cfg.get("input.poll_hz") == 50


def test_local_layer_overrides_and_is_optional(tmp_path):
    base = ROOT / "config" / "default.json"
    local = tmp_path / "local.json"
    assert Config.load(base, local).get("input.poll_hz") == 50  # missing local is fine
    local.write_text(json.dumps({"input": {"poll_hz": 100}}))
    assert Config.load(base, local).get("input.poll_hz") == 100


def test_missing_base_file_raises(tmp_path):
    with pytest.raises(ConfigError):
        Config.load(tmp_path / "nope.json")


@pytest.mark.parametrize(
    "override",
    [
        {"input": {"poll_hz": 0}},
        {"input": {"default_deadzone": 1.0}},
        {"input": {"backend": "carrier-pigeon"}},
        {"logging": {"level": "LOUD"}},
    ],
)
def test_invalid_values_are_rejected(override):
    data = deep_merge(json.loads((ROOT / "config" / "default.json").read_text()), override)
    with pytest.raises(ConfigError):
        Config(data)


def test_reload_picks_up_changes_and_bumps_version(tmp_path):
    path = tmp_path / "config" / "default.json"
    path.parent.mkdir()
    data = json.loads((ROOT / "config" / "default.json").read_text())
    path.write_text(json.dumps(data))
    cfg = Config.load(path)
    before = cfg.version

    data["input"]["poll_hz"] = 25
    path.write_text(json.dumps(data))
    cfg.reload()

    assert cfg.get("input.poll_hz") == 25
    assert cfg.version > before


def test_failed_reload_keeps_previous_config(tmp_path):
    path = tmp_path / "config" / "default.json"
    path.parent.mkdir()
    path.write_text((ROOT / "config" / "default.json").read_text())
    cfg = Config.load(path)
    path.write_text("{ not json")
    with pytest.raises(ConfigError):
        cfg.reload()
    assert cfg.get("input.poll_hz") == 50


def test_set_validates_before_applying():
    cfg = Config.load(ROOT / "config" / "default.json")
    cfg.set("input.poll_hz", 20)
    assert cfg.get("input.poll_hz") == 20
    with pytest.raises(ConfigError):
        cfg.set("input.poll_hz", -1)
    assert cfg.get("input.poll_hz") == 20
