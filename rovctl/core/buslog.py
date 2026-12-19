from __future__ import annotations

import logging
import time

from .bus import EventBus
from .events import Topics
from .messages import LogMessage


class BusLogHandler(logging.Handler):
    def __init__(self, bus: EventBus, level: int = logging.DEBUG) -> None:
        super().__init__(level)
        self._bus = bus

    def emit(self, record: logging.LogRecord) -> None:
        try:
            text = record.getMessage()
            if record.exc_info:
                text += "\n" + logging.Formatter().formatException(record.exc_info)
            self._bus.publish(
                Topics.LOG_RECORD,
                LogMessage(record.levelno, record.levelname, record.name, text, time.time()),
            )
        except Exception:
            self.handleError(record)
