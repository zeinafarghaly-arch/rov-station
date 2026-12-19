from __future__ import annotations

from dataclasses import dataclass, field, replace

from ..input.profiles import AxisBinding, KeyBinding, Profile
from .actions import AXIS_ACTIONS, BUTTON_ACTIONS

Source = tuple


class BindingError(ValueError):
    pass


@dataclass(frozen=True)
class Row:
    source: Source
    action: str
    invert: bool = False  
    value: float = 1.0 

    @property
    def kind(self) -> str:
        return self.source[0]

    @property
    def is_axis_action(self) -> bool:
        return self.action in AXIS_ACTIONS

    @property
    def source_text(self) -> str:
        if self.kind == "axis":
            return f"Axis {self.source[1]}"
        if self.kind == "button":
            return f"Button {self.source[1]}"
        if self.kind == "hat":
            return f"Hat {self.source[1]} {self.source[2]}"
        return f"Key '{self.source[1]}'"


def check_compatible(source: Source, action: str) -> None:
    if source[0] == "axis":
        if action not in AXIS_ACTIONS:
            raise BindingError(f"{action} is not an axis action (use surge/sway/heave/yaw)")
    elif source[0] in ("button", "hat"):
        if action not in BUTTON_ACTIONS:
            raise BindingError(f"{action} is an axis action; buttons need a button action")
    elif source[0] != "key" or (action not in AXIS_ACTIONS and action not in BUTTON_ACTIONS):
        raise BindingError(f"unknown action '{action}'")


@dataclass
class BindingDraft:
    rows: list[Row] = field(default_factory=list)
    match_names: tuple[str, ...] = ()
    match_guids: tuple[str, ...] = ()

    @classmethod
    def from_profile(cls, profile: Profile) -> BindingDraft:
        rows: list[Row] = []
        for i, b in sorted(profile.axes.items()):
            rows.append(Row(("axis", i), b.action, invert=b.invert))
        for i, action in sorted(profile.buttons.items()):
            rows.append(Row(("button", i), action))
        for i, dirs in sorted(profile.hats.items()):
            for direction, action in dirs.items():
                rows.append(Row(("hat", i, direction), action))
        for key, kb in sorted(profile.keys.items()):
            rows.append(Row(("key", key), kb.axis or kb.button or "", value=kb.value))
        return cls(rows, profile.match_names, profile.match_guids)

    def set_binding(self, row: Row) -> None:
        check_compatible(row.source, row.action)
        if row not in self.rows:
            self.rows.append(row)

    def replace(self, index: int, row: Row) -> None:
        check_compatible(row.source, row.action)
        self.rows[index] = row

    def remove(self, index: int) -> None:
        del self.rows[index]

    def conflicts(self) -> dict[Source, list[int]]:
        seen: dict[Source, list[int]] = {}
        for i, row in enumerate(self.rows):
            seen.setdefault(row.source, []).append(i)
        return {s: idx for s, idx in seen.items() if len(idx) > 1}

    def conflict_rows(self) -> set[int]:
        return {i for idx in self.conflicts().values() for i in idx}

    def warnings(self) -> list[str]:
        out = []
        for idx in self.conflicts().values():
            actions = ", ".join(self.rows[i].action for i in idx)
            out.append(f"{self.rows[idx[0]].source_text} is bound to {len(idx)} actions: {actions}")
        return out

    def to_profile(self, name: str, base: Profile | None = None) -> Profile:
        if not name.strip():
            raise BindingError("profile needs a name")
        if self.conflicts():
            raise BindingError("fix the conflicting bindings first")
        axes: dict[int, AxisBinding] = {}
        buttons: dict[int, str] = {}
        hats: dict[int, dict[str, str]] = {}
        keys: dict[str, KeyBinding] = {}
        for row in self.rows:  # rows were validated when added; loaded ones are kept as-is
            if row.kind == "axis":
                old = base.axes.get(row.source[1]) if base else None
                axes[row.source[1]] = (
                    replace(old, action=row.action, invert=row.invert)
                    if old
                    else AxisBinding(row.action, invert=row.invert)
                )
            elif row.kind == "button":
                buttons[row.source[1]] = row.action
            elif row.kind == "hat":
                hats.setdefault(row.source[1], {})[row.source[2]] = row.action
            elif row.is_axis_action:
                keys[row.source[1]] = KeyBinding(axis=row.action, value=row.value)
            else:
                keys[row.source[1]] = KeyBinding(button=row.action)
        return Profile(
            name=name.strip(),
            match_names=self.match_names,
            match_guids=self.match_guids,
            axes=axes,
            buttons=buttons,
            hats=hats,
            keys=keys,
        )