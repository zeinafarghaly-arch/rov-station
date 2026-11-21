import json

from rovctl.app import Application, main
from rovctl.core.config import Config
from tests.conftest import ROOT, wait_until


def test_application_starts_and_stops_cleanly(make_config):
    app = Application(make_config())
    app.start()
    try:
        assert wait_until(lambda: all(s.is_alive() for s in app.services))
    finally:
        app.stop()
    assert not any(s.is_alive() for s in app.services)


def test_main_reports_bad_config(tmp_path, capsys):
    bad = tmp_path / "config" / "default.json"
    bad.parent.mkdir()
    data = json.loads((ROOT / "config" / "default.json").read_text())
    data["input"]["poll_hz"] = 0
    bad.write_text(json.dumps(data))
    assert main(["--config", str(bad)]) == 2
    assert "poll_hz" in capsys.readouterr().err


def test_shipped_config_is_valid():
    Config.load(ROOT / "config" / "default.json")
