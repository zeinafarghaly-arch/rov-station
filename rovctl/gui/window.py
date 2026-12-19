from __future__ import annotations

import logging
import signal
import time

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QDockWidget,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..core.bus import EventBus
from ..core.events import Topics
from ..input.backends import KeyEvent
from .bindings_tab import BindingsTab
from .controls import AdminTab, PayloadPanel, VehiclePanel
from .keymap import key_name
from .panels import CameraGrid, LogPanel, StatusPanel
from .status import LINKS, StatusModel

log = logging.getLogger(__name__)

PUMP_MS = 30  
REFRESH_MS = 250  
TEXT_WIDGETS = (
    QLineEdit,
    QComboBox,
    QAbstractSpinBox,
    QAbstractItemView,
    QTextEdit,
    QPlainTextEdit,
)


class KeyForwarder(QObject):
    def __init__(self, bus: EventBus) -> None:
        super().__init__()
        self.bus = bus
        self.held: set[str] = set()
        self.enabled = True

    def eventFilter(self, obj, event) -> bool:
        kind = event.type()
        if kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            if event.isAutoRepeat():
                return False
            name = key_name(event.key())
            if name is None:
                return False
            if kind == QEvent.Type.KeyPress:
                focus = QApplication.focusWidget()
                if not self.enabled or isinstance(focus, TEXT_WIDGETS):
                    return False
                if name not in self.held:
                    self.held.add(name)
                    self.bus.publish(Topics.GUI_KEY, KeyEvent(name, True))
            elif name in self.held:
                self.held.discard(name)
                self.bus.publish(Topics.GUI_KEY, KeyEvent(name, False))
        elif kind == QEvent.Type.ApplicationDeactivate:
            self.release_all()
        return False

    def release_all(self) -> None:
        for name in sorted(self.held):
            self.bus.publish(Topics.GUI_KEY, KeyEvent(name, False))
        self.held.clear()


class MainWindow(QMainWindow):
    def __init__(self, app, now=time.monotonic) -> None:
        super().__init__()
        self.app = app
        self.bus: EventBus = app.bus
        self.now = now
        config = app.config
        self.setWindowTitle("ROV operator station")
        self.resize(1280, 800)
        self.events = self.bus.subscribe(
            Topics.MAVLINK_TELEMETRY,
            Topics.PAYLOAD_STATE,
            Topics.PAYLOAD_REPLY,
            Topics.VIDEO_STATUS,
            Topics.ADMIN_RESULT,
            Topics.UI_NOTIFY,
            Topics.INPUT_LEARNED,
            Topics.INPUT_STATE,
            Topics.LOG_RECORD,
            Topics.INPUT_PROFILE_CHANGED,
            maxsize=2000,
        )
        self.frames = self.bus.subscribe(Topics.VIDEO_FRAME, maxsize=8)

        cols = int(config.get("gui.grid_cols", 2))
        rows = int(config.get("gui.grid_rows", 2))
        self.status_model = StatusModel(self.now(), cameras=cols * rows)
        self.grid = CameraGrid(cols, rows)
        self.vehicle = VehiclePanel(self.bus, list(config.get("mavlink.modes", ["MANUAL"])))
        self.payloads = PayloadPanel(self.bus)
        self.bindings = BindingsTab(self.bus, app.profiles)
        self.admin = AdminTab(self.bus, list(config.get("admin.services", ["mavlink", "mnflty"])))
        self.status_panel = StatusPanel(list(self.status_model.vehicle_text()), LINKS)
        self.log_panel = LogPanel(str(config.get("gui.log_level", "INFO")))

        operate = QWidget()
        layout = QVBoxLayout(operate)
        self.alert_bar = QLabel("")
        self.alert_bar.setStyleSheet(
            "background:#6b2020;color:#fff;font-weight:700;padding:5px;border-radius:4px"
        )
        self.alert_bar.hide()
        layout.addWidget(self.alert_bar)
        layout.addWidget(self.grid, 1)
        layout.addWidget(self.vehicle)
        layout.addWidget(self.payloads)

        self.tabs = QTabWidget()
        self.tabs.addTab(operate, "Operate")
        self.tabs.addTab(self.bindings, "Bindings")
        self.tabs.addTab(self.admin, "Admin")
        self.tabs.currentChanged.connect(lambda _i: self._clear_focus())
        self.setCentralWidget(self.tabs)
        self._dock("Status", self.status_panel, Qt.DockWidgetArea.RightDockWidgetArea)
        self._dock("Log", self.log_panel, Qt.DockWidgetArea.BottomDockWidgetArea)
        self.statusBar().showMessage("Starting...")

        self.keys = KeyForwarder(self.bus)
        QApplication.instance().installEventFilter(self.keys)
        self.tabs.currentChanged.connect(self._on_tab)

        self.pump = QTimer(self)
        self.pump.timeout.connect(self.pump_events)
        self.pump.start(PUMP_MS)
        self.refresh_timer = QTimer(self)
        self.refresh_timer.timeout.connect(self.refresh_status)
        self.refresh_timer.start(REFRESH_MS)

    def _dock(self, title: str, widget: QWidget, area) -> None:
        dock = QDockWidget(title, self)
        dock.setWidget(widget)
        dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetMovable)
        self.addDockWidget(area, dock)

    def _clear_focus(self) -> None:
        focus = QApplication.focusWidget()
        if focus is not None:
            focus.clearFocus()

    def _on_tab(self, index: int) -> None:
        self.keys.enabled = self.tabs.widget(index) is not self.bindings
        if not self.keys.enabled:
            self.keys.release_all()

    def pump_events(self) -> None:
        now = self.now()
        latest: dict[int, object] = {}
        for event in self.frames.drain():
            latest[event.payload.camera] = event.payload.frame
        for camera, frame in latest.items():
            self.grid.on_frame(camera, frame, now)
            self.status_model.on_frame(camera, now)
        for event in self.events.drain():
            self._handle(event, now)

    def _handle(self, event, now: float) -> None:
        topic, data = event.topic, event.payload
        if topic == Topics.MAVLINK_TELEMETRY:
            self.status_model.on_telemetry(data, now)
        elif topic == Topics.PAYLOAD_STATE:
            self.status_model.on_payload_state(data.state, data.detail)
            self.payloads.set_link_state(data.state, data.detail)
        elif topic == Topics.PAYLOAD_REPLY:
            self.payloads.on_reply(data.payload, data.text, data.status == 0)
        elif topic == Topics.VIDEO_STATUS:
            self.status_model.on_camera_status(data.camera, data.online)
            if not data.online:
                self.grid.on_offline(data.camera)
        elif topic == Topics.ADMIN_RESULT:
            self.status_model.on_admin(data.ok, data.message, now)
            self.admin.on_result(data.command, data.ok, data.message, data.polled)
        elif topic == Topics.UI_NOTIFY:
            self.status_model.on_notify(data.level, data.message, now)
            self.statusBar().showMessage(data.message, 5000)
        elif topic == Topics.INPUT_LEARNED:
            self.bindings.on_learned(data)
        elif topic == Topics.INPUT_STATE:
            self.status_model.on_input(data.controller)
        elif topic == Topics.LOG_RECORD:
            self.log_panel.add(data.ts, data.levelno, data.level, data.logger, data.message)
        elif topic == Topics.INPUT_PROFILE_CHANGED:
            self.bindings.refresh_names()

    def refresh_status(self) -> None:
        now = self.now()
        self.grid.refresh(now)
        self.status_panel.update_links(self.status_model.links(now))
        self.status_panel.update_vehicle(self.status_model.vehicle_text())
        alerts = self.status_model.alerts(now)
        if alerts:
            self.alert_bar.setText("⚠ " + "   |   ".join(alerts[:4]))
            self.alert_bar.show()
        else:
            self.alert_bar.hide()

    def closeEvent(self, event) -> None:
        self.keys.release_all()
        self.pump.stop()
        self.refresh_timer.stop()
        QApplication.instance().removeEventFilter(self.keys)
        super().closeEvent(event)


def run_gui(app) -> int:
    from ..core.buslog import BusLogHandler

    qt = QApplication.instance() or QApplication([])
    handler = BusLogHandler(app.bus)
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)  # handlers filter; the file keeps the configured level
    app.start()
    window = MainWindow(app)
    window.show()
    qt.aboutToQuit.connect(window.close)

    # Python signal handlers only run while Python code runs: tick so Ctrl+C works.
    signal.signal(signal.SIGINT, lambda *_: qt.quit())
    signal.signal(signal.SIGTERM, lambda *_: qt.quit())
    watchdog = QTimer()
    watchdog.timeout.connect(lambda: None)
    watchdog.start(200)
    health = QTimer()

    def check_services() -> None:
        dead = [s.name for s in app.services if not s.is_alive()]
        if dead:
            log.critical("Service(s) died: %s - closing", ", ".join(dead))
            qt.exit(1)

    health.timeout.connect(check_services)
    health.start(1000)
    try:
        code = qt.exec()
    finally:
        root.removeHandler(handler)
        app.stop()
    return code