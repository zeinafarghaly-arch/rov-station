from rovctl.core.messages import TelemetrySnapshot
from rovctl.gui.status import DOWN, OK, UNKNOWN, WARN, StatusModel


def by_name(model, now):
    return {link.name: link.state for link in model.links(now)}


def test_everything_unknown_during_startup_then_down():
    m = StatusModel(started=0.0)
    assert by_name(m, 1.0)["MAVLink"] == UNKNOWN
    assert by_name(m, 30.0)["MAVLink"] == DOWN
    assert any("MAVLink" in a for a in m.alerts(30.0))


def test_mavlink_goes_stale():
    m = StatusModel(started=0.0)
    m.on_telemetry(TelemetrySnapshot(armed=False, mode="MANUAL"), now=10.0)
    assert by_name(m, 10.5)["MAVLink"] == OK
    assert by_name(m, 14.0)["MAVLink"] == DOWN


def test_cameras_partial_and_stale():
    m = StatusModel(started=0.0, cameras=4)
    m.on_frame(0, 10.0)
    m.on_frame(1, 10.0)
    assert by_name(m, 10.5)["Cameras"] == WARN
    assert not m.camera_online(0, 13.0)
    m.on_camera_status(1, False)
    assert not m.camera_online(1, 10.5)


def test_mnflty_states():
    m = StatusModel(started=0.0)
    m.on_payload_state("bridge")
    assert by_name(m, 30.0)["MNFLTY"] == WARN
    m.on_payload_state("ready")
    assert by_name(m, 30.0)["MNFLTY"] == OK


def test_vehicle_text_and_alerts():
    m = StatusModel(started=0.0)
    m.on_telemetry(
        TelemetrySnapshot(True, "ALT_HOLD", 2.5, 1.0, -2.0, 90.0, 15.8, 15), now=1.0
    )
    text = m.vehicle_text()
    assert text["Armed"] == "ARMED" and text["Depth"] == "2.50 m"
    assert "15%" in text["Battery"]
    assert "Battery low: 15%" in m.alerts(1.0)
    m.on_notify("error", "pump failed", now=1.0)
    assert "pump failed" in m.alerts(2.0)
    assert "pump failed" not in m.alerts(20.0)
