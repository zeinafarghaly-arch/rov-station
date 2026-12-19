from __future__ import annotations

from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core.bus import EventBus
from ..core.events import Topics
from ..core.messages import LearnedInput
from ..input.profiles import Profile, ProfileManager
from .actions import AXIS_ACTIONS, BUTTON_ACTIONS, label
from .bindings import BindingDraft, BindingError, Row

HAT_DIRS = ("up", "down", "left", "right")


class BindingsTab(QWidget):
    def __init__(self, bus: EventBus, profiles: ProfileManager) -> None:
        super().__init__()
        self.bus = bus
        self.profiles = profiles
        self.draft = BindingDraft()
        self.base: Profile | None = None
        self.learning = False
        self.source: tuple | None = None

        self.profile_box = QComboBox()
        self.profile_box.addItems(profiles.names())
        self.profile_box.setCurrentText(profiles.active.name)
        load = QPushButton("Load")
        load.clicked.connect(lambda: self.load_profile(self.profile_box.currentText()))
        top = QHBoxLayout()
        top.addWidget(QLabel("Profile:"))
        top.addWidget(self.profile_box, 1)
        top.addWidget(load)

        self.warning = QLabel("")
        self.warning.setWordWrap(True)
        self.warning.setStyleSheet(
            "background:#5a1f1f;color:#ffd7d7;padding:6px;border-radius:4px;font-weight:600"
        )
        self.warning.hide()

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Input", "Action", "Options"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setColumnWidth(0, 160)
        self.table.setColumnWidth(1, 220)
        self.table.itemSelectionChanged.connect(self._load_selected)

        self.learn_button = QPushButton("Learn input")
        self.learn_button.clicked.connect(self.toggle_learn)
        self.input_label = QLabel("(no input chosen)")
        self.kind = QComboBox()
        self.kind.addItems(["axis", "button", "hat", "key"])
        self.index = QDoubleSpinBox()
        self.index.setDecimals(0)
        self.index.setRange(0, 63)
        self.direction = QComboBox()
        self.direction.addItems(HAT_DIRS)
        self.key_edit = QLineEdit()
        self.key_edit.setPlaceholderText("key, e.g. w")
        self.key_edit.setMaximumWidth(90)
        self.action = QComboBox()
        self.invert = QCheckBox("invert")
        self.value = QDoubleSpinBox()
        self.value.setRange(-1.0, 1.0)
        self.value.setSingleStep(0.1)
        self.value.setValue(1.0)
        self.value.setPrefix("key value ")
        for widget in (self.kind, self.index, self.direction, self.key_edit, self.value):
            widget.setToolTip("Set the input by hand, or press 'Learn input'")
        self.kind.currentTextChanged.connect(self._kind_changed)
        self.key_edit.textChanged.connect(self._manual_changed)
        self.index.valueChanged.connect(self._manual_changed)
        self.direction.currentTextChanged.connect(self._manual_changed)

        edit = QHBoxLayout()
        for widget in (
            self.learn_button,
            self.input_label,
            self.kind,
            self.index,
            self.direction,
            self.key_edit,
        ):
            edit.addWidget(widget)
        edit.addStretch(1)
        edit2 = QHBoxLayout()
        edit2.addWidget(QLabel("Action:"))
        edit2.addWidget(self.action, 1)
        edit2.addWidget(self.invert)
        edit2.addWidget(self.value)
        add = QPushButton("Add")
        add.clicked.connect(self.add_row)
        update = QPushButton("Update selected")
        update.clicked.connect(self.update_row)
        remove = QPushButton("Remove selected")
        remove.clicked.connect(self.remove_row)
        for widget in (add, update, remove):
            edit2.addWidget(widget)

        self.name_edit = QLineEdit()
        save = QPushButton("Save && activate")
        save.clicked.connect(self.save)
        bottom = QHBoxLayout()
        bottom.addWidget(QLabel("Save as:"))
        bottom.addWidget(self.name_edit, 1)
        bottom.addWidget(save)

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.warning)
        layout.addWidget(self.table, 1)
        layout.addLayout(edit)
        layout.addLayout(edit2)
        layout.addLayout(bottom)
        self.status = QLabel("")
        layout.addWidget(self.status)

        self._kind_changed("axis")
        self.load_profile(profiles.active.name)

    def load_profile(self, name: str) -> None:
        try:
            self.base = self.profiles.get(name)
        except Exception as exc:
            self.status.setText(f"Cannot load '{name}': {exc}")
            return
        self.draft = BindingDraft.from_profile(self.base)
        self.name_edit.setText(name)
        self.refresh()

    def refresh_names(self) -> None:
        current = self.profile_box.currentText()
        self.profile_box.clear()
        self.profile_box.addItems(self.profiles.names())
        self.profile_box.setCurrentText(current)

    def refresh(self) -> None:
        bad = self.draft.conflict_rows()
        self.table.setRowCount(len(self.draft.rows))
        for i, row in enumerate(self.draft.rows):
            opts = "inverted" if row.invert else ""
            if row.kind == "key" and row.is_axis_action:
                opts = f"value {row.value:+.1f}"
            for col, text in enumerate((row.source_text, label(row.action), opts)):
                item = QTableWidgetItem(text)
                if i in bad:
                    item.setBackground(QBrush(QColor("#7a2a2a")))
                self.table.setItem(i, col, item)
        messages = self.draft.warnings()
        if messages:
            self.warning.setText("⚠ Conflicting bindings:\n" + "\n".join(messages))
            self.warning.show()
        else:
            self.warning.hide()

    def _load_selected(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows or self.learning:
            return
        row = self.draft.rows[rows[0].row()]
        self.set_source(row.source)
        self.action.setCurrentIndex(max(0, self.action.findData(row.action)))
        self.invert.setChecked(row.invert)
        self.value.setValue(row.value)

    def _kind_changed(self, kind: str) -> None:
        self.index.setVisible(kind in ("axis", "button", "hat"))
        self.direction.setVisible(kind == "hat")
        self.key_edit.setVisible(kind == "key")
        self.invert.setVisible(kind == "axis")
        self.value.setVisible(kind == "key")
        names = AXIS_ACTIONS if kind == "axis" else BUTTON_ACTIONS
        if kind == "key":
            names = AXIS_ACTIONS + BUTTON_ACTIONS
        self.action.clear()
        for name in names:
            self.action.addItem(label(name), name)
        self._manual_changed()

    def _manual_changed(self, *_args) -> None:
        self.source = self._source_from_widgets()
        self.input_label.setText(self._source_text())

    def _source_from_widgets(self) -> tuple | None:
        kind = self.kind.currentText()
        if kind == "key":
            key = self.key_edit.text().strip().lower()
            return ("key", key) if key else None
        if kind == "hat":
            return ("hat", int(self.index.value()), self.direction.currentText())
        return (kind, int(self.index.value()))

    def _source_text(self) -> str:
        return Row(self.source, "x").source_text if self.source else "(no input chosen)"

    def set_source(self, source: tuple) -> None:
        for w in (self.kind, self.index, self.direction, self.key_edit):
            w.blockSignals(True)
        self.kind.setCurrentText(source[0])
        if source[0] == "key":
            self.key_edit.setText(source[1])
        else:
            self.index.setValue(source[1])
        if source[0] == "hat":
            self.direction.setCurrentText(source[2])
        for w in (self.kind, self.index, self.direction, self.key_edit):
            w.blockSignals(False)
        self._kind_changed(source[0])
        self.source = source
        self.input_label.setText(self._source_text())

    def toggle_learn(self) -> None:
        if self.learning:
            self.bus.publish(Topics.INPUT_LEARN_CANCEL)
            self._end_learn("Learn cancelled")
        else:
            self.learning = True
            self.learn_button.setText("Cancel")
            self.input_label.setText("Press the input you want to bind...")
            self.bus.publish(Topics.INPUT_LEARN_START)

    def on_learned(self, found: LearnedInput | None) -> None:
        if not self.learning:
            return
        if found is None:
            self._end_learn("Timed out - nothing was pressed")
            return
        if found.kind == "key":
            source = ("key", found.key)
        elif found.kind == "hat":
            source = ("hat", found.index, found.direction)
        else:
            source = (found.kind, found.index)
        self._end_learn(f"Learned {Row(source, 'x').source_text}")
        self.set_source(source)
        if found.kind == "axis":
            self.invert.setChecked(found.value < 0)

    def _end_learn(self, message: str) -> None:
        self.learning = False
        self.learn_button.setText("Learn input")
        self.status.setText(message)
        self.input_label.setText(self._source_text())

    def _row_from_widgets(self) -> Row | None:
        if self.source is None:
            self.status.setText("Choose an input first (Learn input, or type it)")
            return None
        action = self.action.currentData()
        return Row(self.source, action, self.invert.isChecked(), self.value.value())

    def add_row(self) -> None:
        row = self._row_from_widgets()
        if row is None:
            return
        try:
            self.draft.set_binding(row)
        except BindingError as exc:
            self.status.setText(str(exc))
            return
        self.refresh()

    def update_row(self) -> None:
        picked = self.table.selectionModel().selectedRows()
        row = self._row_from_widgets()
        if not picked or row is None:
            self.status.setText("Select a row to update")
            return
        try:
            self.draft.replace(picked[0].row(), row)
        except BindingError as exc:
            self.status.setText(str(exc))
            return
        self.refresh()

    def remove_row(self) -> None:
        picked = self.table.selectionModel().selectedRows()
        if picked:
            self.draft.remove(picked[0].row())
            self.refresh()

    def save(self) -> None:
        name = self.name_edit.text().strip()
        try:
            profile = self.draft.to_profile(name, self.base)
        except BindingError as exc:
            self.status.setText(f"Not saved: {exc}")
            return
        self.bus.publish(Topics.INPUT_PROFILE_SAVE, profile.to_dict())
        self.bus.publish(Topics.INPUT_PROFILE_SELECT, profile.name)
        self.status.setText(f"Saved '{profile.name}' and activated it")
        self.profile_box.clear()
        self.profile_box.addItems(sorted({*self.profiles.names(), profile.name}))
        self.profile_box.setCurrentText(profile.name)
