"""Logging: levels, rotating file handler and console handler, all driven by config."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from .config import Config

_FORMAT = "%(asctime)s %(levelname)-7s [%(threadName)s] %(name)s: %(message)s"


def setup_logging(config: Config) -> None:
    """Configure the root logger. Safe to call more than once."""
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, "_rovctl", False):
            root.removeHandler(handler)
            handler.close()

    file_level = getattr(logging, str(config.get("logging.level")).upper())
    console_level = getattr(logging, str(config.get("logging.console_level")).upper())
    formatter = logging.Formatter(_FORMAT)

    log_path = config.resolve_path(config.get("logging.file"))
    log_path.parent.mkdir(parents=True, exist_ok=True)
    file_handler = RotatingFileHandler(
        log_path,
        maxBytes=int(config.get("logging.max_bytes")),
        backupCount=int(config.get("logging.backup_count")),
        encoding="utf-8",
    )
    file_handler.setLevel(file_level)
    console_handler = logging.StreamHandler()
    console_handler.setLevel(console_level)

    for handler in (file_handler, console_handler):
        handler.setFormatter(formatter)
        handler._rovctl = True  # type: ignore[attr-defined]
        root.addHandler(handler)
    root.setLevel(min(file_level, console_level))
