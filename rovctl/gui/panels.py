from __future__ import annotations

import time
from collections import deque

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QImage, QPixmap, QTextCursor
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .status import DOWN, OK, UNKNOWN, WARN, LinkStatus

STATE_COLORS = {OK: "#2e9e4f", WARN: "#d9a521", DOWN: "#d64545", UNKNOWN: "#8a8f98"}
STALE_S = 1.5


def frame_to_pixmap(frame) -> QPixmap:
    height, width = frame.shape[:2]
    image = QImage(frame.data, width, height, frame.strides[0], QImage.Format.Format_BGR888)
    return QPixmap.fromImage(image)


class CameraTile(QLabel):
    def __init__(self, camera: int) -> None:
        super().__init__()
        self.camera = camera
        self.pixmap_src: QPixmap | None = None
        self.last_frame = 0.0
        self.offline = True
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(QSize(160, 90))
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self._show_placeholder()

    def set_frame(self, frame, now: float) -> None:
        self.pixmap_src = frame_to_pixmap(frame)
        self.last_frame = now
        self.offline = False
        self._rescale()

    def mark_offline(self) -> None:
        if not self.offline:
            self.offline = True
            self._show_placeholder()

    def refresh(self, now: float) -> None:
        if not self.offline and now - self.last_frame > STALE_S:
            self.mark_offline()

    def _show_placeholder(self) -> None:
        self.pixmap_src = None
        self.setPixmap(QPixmap())
        self.setText(f"Camera {self.camera + 1}\nCamera Offline")
        self.setStyleSheet(
            "background:#1b1e24;color:#9aa0aa;font-size:16px;border:1px solid #3a3f4a;"
        )

    def _rescale(self) -> None:
        if self.pixmap_src is None:
            return
        self.setStyleSheet("background:#000;border:1px solid #3a3f4a;")
        self.setPixmap(
            self.pixmap_src.scaled(
                self.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.FastTransformation,
            )
        )

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._rescale()


class CameraGrid(QWidget):
    def __init__(self, cols: int = 2, rows: int = 2) -> None:
        super().__init__()
        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.tiles = [CameraTile(i) for i in range(cols * rows)]
        for i, tile in enumerate(self.tiles):
            layout.addWidget(tile, i // cols, i % cols)
            layout.setRowStretch(i // cols, 1)
            layout.setColumnStretch(i % cols, 1)

    def on_frame(self, camera: int, frame, now: float) -> None:
        if 0 <= camera < len(self.tiles):
            self.tiles[camera].set_frame(frame, now)

    def on_offline(self, camera: int) -> None:
        if 0 <= camera < len(self.tiles):
            self.tiles[camera].mark_offline()

    def refresh(self, now: float) -> None:
        for tile in self.tiles:
            tile.refresh(now)


class StatusPanel(QWidget):
    def __init__(self, vehicle_keys: list[str], link_names: tuple[str, ...]) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.addWidget(self._heading("Links"))
        self._links: dict[str, tuple[QLabel, QLabel]] = {}
        for name in link_names:
            row = QHBoxLayout()
            dot, text = QLabel("●"), QLabel(name)
            row.addWidget(dot)
            row.addWidget(text, 1)
            layout.addLayout(row)
            self._links[name] = (dot, text)
        layout.addWidget(self._heading("Vehicle"))
        self._vehicle: dict[str, QLabel] = {}
        grid = QGridLayout()
        for i, key in enumerate(vehicle_keys):
            grid.addWidget(QLabel(key), i, 0)
            value = QLabel("--")
            value.setStyleSheet("font-weight:600")
            grid.addWidget(value, i, 1)
            self._vehicle[key] = value
        layout.addLayout(grid)
        layout.addStretch(1)

    @staticmethod
    def _heading(text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet("font-weight:700;margin-top:6px")
        return label

    def update_links(self, links: list[LinkStatus]) -> None:
        for link in links:
            dot, text = self._links[link.name]
            dot.setStyleSheet(f"color:{STATE_COLORS[link.state]};font-size:18px")
            text.setText(f"{link.name}: {link.detail}" if link.detail else link.name)

    def update_vehicle(self, values: dict[str, str]) -> None:
        for key, value in values.items():
            self._vehicle[key].setText(value)
            if key == "Armed":
                self._vehicle[key].setStyleSheet(
                    "font-weight:700;color:" + ("#d64545" if value == "ARMED" else "#2e9e4f")
                )


LEVEL_COLORS = {"DEBUG": "#8a8f98", "INFO": "#d0d4db", "WARNING": "#e0b030", "ERROR": "#f06060"}
LEVEL_ORDER = {"DEBUG": 10, "INFO": 20, "WARNING": 30, "ERROR": 40}


class LogPanel(QWidget):
    MAX_RECORDS = 5000

    def __init__(self, level: str = "INFO") -> None:
        super().__init__()
        self.records: deque[tuple[float, int, str, str, str]] = deque(maxlen=self.MAX_RECORDS)
        self.view = QTextEdit()
        self.view.setReadOnly(True)
        self.view.setStyleSheet("background:#14161a;font-family:Consolas,monospace;font-size:12px")
        self.view.document().setMaximumBlockCount(self.MAX_RECORDS)
        self.level = QComboBox()
        self.level.addItems(list(LEVEL_ORDER))
        self.level.setCurrentText(level if level in LEVEL_ORDER else "INFO")
        self.level.currentTextChanged.connect(self._rebuild)
        clear = QPushButton("Clear")
        clear.clicked.connect(self.clear)
        top = QHBoxLayout()
        top.addWidget(QLabel("Log level:"))
        top.addWidget(self.level)
        top.addStretch(1)
        top.addWidget(clear)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addLayout(top)
        layout.addWidget(self.view)

    def add(self, ts: float, levelno: int, level: str, logger: str, message: str) -> None:
        self.records.append((ts, levelno, level, logger, message))
        if LEVEL_ORDER.get(level, 0) >= LEVEL_ORDER[self.level.currentText()]:
            self._append(ts, level, logger, message)

    def clear(self) -> None:
        self.records.clear()
        self.view.clear()

    def _rebuild(self) -> None:
        self.view.clear()
        minimum = LEVEL_ORDER[self.level.currentText()]
        for ts, _n, level, logger, message in self.records:
            if LEVEL_ORDER.get(level, 0) >= minimum:
                self._append(ts, level, logger, message)

    def _append(self, ts: float, level: str, logger: str, message: str) -> None:
        stamp = time.strftime("%H:%M:%S", time.localtime(ts))
        short = logger.rsplit(".", 1)[-1]
        cursor = self.view.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        fmt = cursor.charFormat()
        fmt.setForeground(QColor(LEVEL_COLORS.get(level, "#d0d4db")))
        cursor.setCharFormat(fmt)
        prefix = "" if not self.view.toPlainText() else "\n"
        cursor.insertText(f"{prefix}{stamp} {level:<7} {short}: {message}")
        self.view.verticalScrollBar().setValue(self.view.verticalScrollBar().maximum())
