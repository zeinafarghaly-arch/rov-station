from __future__ import annotations

AXIS_ACTIONS = ("surge", "sway", "heave", "yaw")

BUTTON_ACTIONS = (
    "arm",
    "disarm",
    "mode_next",
    "gripper1_open",
    "gripper1_close",
    "gripper_toggle",
    "gripper2_open",
    "gripper2_close",
    "gripper2_toggle",
    "pump1_on",
    "pump1_off",
    "pump1_toggle",
    "pump2_on",
    "pump2_off",
    "pump2_toggle",
    "lights_toggle",
    "camera_next",
    "camera_tilt_up",
    "camera_tilt_down",
    "gain_up",
    "gain_down",
)

LABELS = {
    "gripper_toggle": "gripper1_toggle (open/close)",
    "gripper2_toggle": "gripper2_toggle (open/close)",
    "pump1_toggle": "pump1_toggle (on/off)",
    "pump2_toggle": "pump2_toggle (on/off)",
}


def label(action: str) -> str:
    return LABELS.get(action, action)
