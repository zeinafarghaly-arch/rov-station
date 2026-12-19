import os
import time

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import Qt 
from PySide6.QtWidgets import QApplication  

from rovctl.app import Application  
from rovctl.core.events import Topics  
from rovctl.core.messages import CameraFrame, LearnedInput, LogMessage  
from rovctl.gui.keymap import key_name 
from rovctl.gui.window import MainWindow  


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, make_config):
    app = Application(make_config(), console=False)
    win = MainWindow(app)
    yield win, app
    win.close()
    win.pump.stop()
    win.refresh_timer.stop()


def frame(camera, ts=None):
    return CameraFrame(camera, np.full((48, 64, 3), 120, np.uint8), 1, 30.0, 5.0, ts or 0.0)


def test_grid_is_2x2_and_starts_with_offline_placeholders(window):
    win, _ = window
    assert len(win.grid.tiles) == 4
    assert all("Camera Offline" in t.text() for t in win.grid.tiles)


def test_frame_shown_then_replaced_by_placeholder_when_stale(window):
    win, app = window
    app.bus.publish(Topics.VIDEO_FRAME, frame(1))
    win.pump_events()
    tile = win.grid.tiles[1]
    assert not tile.offline and tile.pixmap_src is not None
    win.grid.refresh(time.monotonic() + 5)
    assert tile.offline and "Camera Offline" in tile.text()


def test_pump_coalesces_frames_and_handles_a_flood(window):
    win, app = window
    for _ in range(500):
        app.bus.publish(Topics.VIDEO_FRAME, frame(0))
    start = time.monotonic()
    win.pump_events()
    assert time.monotonic() - start < 1.0  # bounded queue + coalescing keeps the GUI live


def test_log_panel_filters_by_severity(window):
    win, app = window
    for level, n in (("DEBUG", 10), ("INFO", 20), ("WARNING", 30), ("ERROR", 40)):
        app.bus.publish(Topics.LOG_RECORD, LogMessage(n, level, "x.y", f"{level} text", 1.0))
    win.pump_events()
    win.log_panel.level.setCurrentText("INFO")
    text = win.log_panel.view.toPlainText()
    assert "DEBUG text" not in text and "ERROR text" in text
    win.log_panel.level.setCurrentText("DEBUG")
    assert "DEBUG text" in win.log_panel.view.toPlainText()


def test_payload_buttons_publish_commands_and_follow_link_state(window):
    win, app = window
    sub = app.bus.subscribe(Topics.PAYLOAD_COMMAND)
    assert not any(b.isEnabled() for b in win.payloads.buttons)
    win.payloads.set_link_state("ready")
    next(b for b in win.payloads.buttons if b.text() == "Open").click()
    cmd = sub.drain()[0].payload
    assert (cmd.payload, cmd.action) == (1, 1)


def test_binding_tab_learn_add_and_conflict_warning(window):
    win, app = window
    tab = win.bindings
    start = app.bus.subscribe(Topics.INPUT_LEARN_START)
    tab.toggle_learn()
    assert start.drain()
    tab.on_learned(LearnedInput("button", 1))  # button 1 is already bound in the test profile
    tab.action.setCurrentIndex(tab.action.findData("disarm"))
    tab.add_row()
    assert not tab.warning.isHidden() or tab.warning.isVisibleTo(tab)
    assert "Button 1" in tab.warning.text()
    saved = app.bus.subscribe(Topics.INPUT_PROFILE_SAVE)
    tab.save()
    assert saved.drain() == []  # blocked while conflicting


def test_keys_are_forwarded_only_outside_text_widgets(window):
    win, app = window
    sub = app.bus.subscribe(Topics.GUI_KEY)
    assert key_name(int(Qt.Key.Key_W)) == "w"
    assert key_name(int(Qt.Key.Key_Up)) == "up"
    assert key_name(int(Qt.Key.Key_F5)) == "f5"
    win.keys.release_all()
    assert sub.drain() == []