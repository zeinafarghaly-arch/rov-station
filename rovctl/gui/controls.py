from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ..core.bus import EventBus
from ..core.events import Topics
from ..core.messages import AdminRequest, PayloadCommand, SetModeRequest
from ..payload import protocol as P


def _button(text: str, slot) -> QPushButton:
    button = QPushButton(text)
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # keys must keep driving the vehicle
    button.clicked.connect(slot)
    return button


class VehiclePanel(QGroupBox):
    def __init__(self, bus: EventBus, modes: list[str]) -> None:
        super().__init__("Vehicle")
        self.bus = bus
        self.mode = QComboBox()
        self.mode.addItems(modes)
        self.mode.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        row = QHBoxLayout(self)
        self.arm_button = _button("ARM", lambda: bus.publish(Topics.MAVLINK_ARM))
        self.disarm_button = _button("DISARM", lambda: bus.publish(Topics.MAVLINK_DISARM))
        self.arm_button.setStyleSheet("background:#8a2a2a;color:white;font-weight:700")
        row.addWidget(self.arm_button)
        row.addWidget(self.disarm_button)
        row.addWidget(QLabel("Flight mode:"))
        row.addWidget(self.mode, 1)
        row.addWidget(_button("Set mode", self.set_mode))
        row.addWidget(_button("Emergency stop", self.emergency_stop))

    def set_mode(self) -> None:
        self.bus.publish(Topics.MAVLINK_SET_MODE, SetModeRequest(self.mode.currentText()))

    def emergency_stop(self) -> None:
        self.bus.publish(Topics.MAVLINK_DISARM)
        for pump in (P.PUMP_1, P.PUMP_2):
            self.bus.publish(Topics.PAYLOAD_COMMAND, PayloadCommand(pump, P.PUMP_OFF))


class PayloadPanel(QGroupBox):
    def __init__(self, bus: EventBus) -> None:
        super().__init__("Payloads")
        self.bus = bus
        self.state = QLabel("disconnected")
        self.status: dict[int, QLabel] = {}
        self.speed: dict[int, QSlider] = {}
        self.buttons: list[QPushButton] = []
        grid = QGridLayout(self)
        grid.addWidget(QLabel("Link:"), 0, 0)
        grid.addWidget(self.state, 0, 1, 1, 4)
        for row, payload in enumerate((P.GRIPPER_1, P.GRIPPER_2, P.PUMP_1, P.PUMP_2), start=1):
            grid.addWidget(QLabel(P.PAYLOAD_NAMES[payload]), row, 0)
            if payload in (P.GRIPPER_1, P.GRIPPER_2):
                items = [
                    ("Open", P.GRIPPER_OPEN),
                    ("Close", P.GRIPPER_CLOSE),
                    ("Stop", P.GRIPPER_STOP),
                ]
            else:
                items = [("On", P.PUMP_ON), ("Off", P.PUMP_OFF)]
            for col, (text, action) in enumerate(items, start=1):
                button = _button(text, lambda _=False, p=payload, a=action: self.send(p, a))
                self.buttons.append(button)
                grid.addWidget(button, row, col)
            if payload in (P.PUMP_1, P.PUMP_2):
                slider = QSlider(Qt.Orientation.Horizontal)
                slider.setRange(1, 255)
                slider.setValue(255)
                slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                self.speed[payload] = slider
                grid.addWidget(slider, row, 3)
            label = QLabel("--")
            label.setMinimumWidth(110)
            self.status[payload] = label
            grid.addWidget(label, row, 4)
        self.set_link_state("disconnected")

    def send(self, payload: int, action: int) -> None:
        use_speed = payload in self.speed and action == P.PUMP_ON
        arg = self.speed[payload].value() if use_speed else 0
        self.bus.publish(Topics.PAYLOAD_COMMAND, PayloadCommand(payload, action, arg))

    def set_link_state(self, state: str, detail: str = "") -> None:
        self.state.setText(f"{state} {detail}".strip())
        enabled = state == "ready"  # commands only make sense with the Arduino answering
        for button in self.buttons:
            button.setEnabled(enabled)

    def on_reply(self, payload: int, text: str, ok: bool) -> None:
        label = self.status.get(payload)
        if label is not None:
            label.setText(text)
            label.setStyleSheet("color:#2e9e4f" if ok else "color:#d64545")


class AdminTab(QWidget):
    def __init__(self, bus: EventBus, services: list[str]) -> None:
        super().__init__()
        self.bus = bus
        self.service = QComboBox()
        self.service.addItems(services)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        form = QFormLayout()
        form.addRow("Service:", self.service)
        row = QHBoxLayout()
        row.addWidget(_button("Status", lambda: self.request("status")))
        row.addWidget(_button("Restart service", lambda: self.request("restart", confirm=True)))
        row.addWidget(_button("Reboot bottomside", lambda: self.request("reboot", confirm=True)))
        row.addWidget(_button("Power off", lambda: self.request("poweroff", confirm=True)))
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addLayout(row)
        layout.addWidget(self.output, 1)

    def request(self, command: str, confirm: bool = False) -> None:
        if confirm:
            answer = QMessageBox.question(self, "Confirm", f"Really send '{command}' to the ROV?")
            if answer != QMessageBox.StandardButton.Yes:
                return
        service = self.service.currentText() if command == "restart" else None
        self.bus.publish(Topics.ADMIN_REQUEST, AdminRequest(command, service))

    def on_result(self, command: str, ok: bool, message: str, polled: bool) -> None:
        if polled:
            return  # periodic status polls only feed the status panel
        self.output.appendPlainText(f"[{'OK' if ok else 'FAIL'}] {command}: {message}")
