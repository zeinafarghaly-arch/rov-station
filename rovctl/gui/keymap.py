from __future__ import annotations

from PySide6.QtCore import Qt

_NAMED = {
    Qt.Key.Key_Up: "up",
    Qt.Key.Key_Down: "down",
    Qt.Key.Key_Left: "left",
    Qt.Key.Key_Right: "right",
    Qt.Key.Key_Return: "return",
    Qt.Key.Key_Enter: "return",
    Qt.Key.Key_Space: "space",
    Qt.Key.Key_Tab: "tab",
    Qt.Key.Key_Escape: "escape",
    Qt.Key.Key_Backspace: "backspace",
    Qt.Key.Key_Shift: "left shift",
    Qt.Key.Key_Control: "left ctrl",
    Qt.Key.Key_Alt: "left alt",
    Qt.Key.Key_PageUp: "page up",
    Qt.Key.Key_PageDown: "page down",
    Qt.Key.Key_Home: "home",
    Qt.Key.Key_End: "end",
    Qt.Key.Key_Delete: "delete",
    Qt.Key.Key_Insert: "insert",
}


def key_name(qt_key: int) -> str | None:
    for key, name in _NAMED.items():
        if int(key) == qt_key:
            return name
    if Qt.Key.Key_F1 <= qt_key <= Qt.Key.Key_F12:
        return f"f{qt_key - int(Qt.Key.Key_F1) + 1}"
    if 0x20 < qt_key < 0x7F:
        return chr(qt_key).lower()
    return None
