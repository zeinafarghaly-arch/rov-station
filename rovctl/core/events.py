from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Event:
    topic: str
    payload: Any = None
    ts: float = field(default_factory=time.monotonic)


class Topics:
    INPUT_STATE = "input.state"
    INPUT_BUTTON = "input.button"
    INPUT_KEY = "input.key"
    INPUT_DEVICE_CONNECTED = "input.device.connected"
    INPUT_DEVICE_DISCONNECTED = "input.device.disconnected"
    INPUT_PROFILE_CHANGED = "input.profile.changed"

    INPUT_PROFILE_SELECT = "input.profile.select"  # payload: profile name (str)
    INPUT_PROFILE_SAVE = "input.profile.save"  # payload: profile dict
    INPUT_PROFILES_RELOAD = "input.profiles.reload"  # payload: None

    GUI_KEY = "gui.key"

    UI_NOTIFY = "ui.notify"

    SYSTEM_SHUTDOWN = "system.shutdown"
    MAVLINK_TELEMETRY = "mavlink.telemetry"
    MAVLINK_ARM = "mavlink.command.arm"
    MAVLINK_DISARM = "mavlink.command.disarm"
    MAVLINK_SET_MODE = "mavlink.command.set_mode"
    ADMIN_REQUEST = "admin.request"
    ADMIN_RESULT = "admin.result"
    PAYLOAD_COMMAND = "payload.command"
    PAYLOAD_STATE = "payload.state"
    PAYLOAD_REPLY = "payload.reply"
    VIDEO_FRAME = "video.frame"
    VIDEO_STATUS = "video.status"

    INPUT_LEARN_START = "input.learn.start" 
    INPUT_LEARN_CANCEL = "input.learn.cancel"  
    INPUT_LEARNED = "input.learned"  
    LOG_RECORD = "log.record"  