from __future__ import annotations

import argparse
import logging
import signal
import sys
import threading
import time
from pathlib import Path

from .admin import AdminService
from .core.bus import EventBus
from .core.config import Config, ConfigError
from .core.events import Topics
from .core.logging_setup import setup_logging
from .core.messages import InputSnapshot, Notification
from .core.service import Service
from .input import InputPoller, ProfileManager, ProfileService, create_backend
from .mavlink.service import MAVLinkService
from .payload.service import PayloadService
from .video.viewer import VideoService

log = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parents[1]


class ConsoleMonitor(Service):
    name = "console-monitor"

    def __init__(self, bus: EventBus, show_state: bool, state_hz: float = 5.0) -> None:
        super().__init__(bus)
        self._show_state = show_state
        self._min_gap = 1.0 / state_hz
        self._sub = None

    def setup(self) -> None:
        topics = [Topics.UI_NOTIFY, Topics.MAVLINK_TELEMETRY]
        if self._show_state:
            topics += [Topics.INPUT_STATE, Topics.INPUT_BUTTON]
        self._sub = self.bus.subscribe(*topics, maxsize=500)

    def run(self) -> None:
        assert self._sub is not None
        last_print = 0.0
        last_line = ""
        last_telemetry = None
        while not self.stopping:
            event = self._sub.get(timeout=0.2)
            if event is None:
                continue
            if event.topic == Topics.UI_NOTIFY:
                note: Notification = event.payload
                print(f"[{note.level.upper()}] {note.message}", flush=True)
            elif event.topic == Topics.MAVLINK_TELEMETRY:
                telemetry = event.payload
                if telemetry == last_telemetry:
                    continue
                last_telemetry = telemetry
                print(
                    f"[TELEMETRY] Armed: {telemetry.armed} | "
                    f"Mode: {telemetry.mode} | "
                    f"Depth: {telemetry.depth_m} m",
                    flush=True,
                )
            elif event.topic == Topics.INPUT_BUTTON:
                press = event.payload
                print(f"  button {press.action}: {'down' if press.pressed else 'up'}", flush=True)
            elif event.topic == Topics.INPUT_STATE:
                now = time.monotonic()
                if now - last_print < self._min_gap:
                    continue
                line = self._format(event.payload)
                if line != last_line:
                    print(line, flush=True)
                    last_line, last_print = line, now

    @staticmethod
    def _format(snap: InputSnapshot) -> str:
        axes = " ".join(f"{name}={value:+.2f}" for name, value in sorted(snap.axes.items()))
        held = ",".join(sorted(a for a, on in snap.buttons.items() if on)) or "-"
        return f"{snap.controller or 'no controller':<24} {axes} | buttons: {held}"


class Application:
    def __init__(self, config: Config, monitor: bool = False, console: bool = True) -> None:
        self.config = config
        setup_logging(config)
        self.bus = EventBus()
        self.profiles = ProfileManager(
            config.resolve_path(config.get("input.profiles_dir")),
            str(config.get("input.default_profile")),
        )
        self.profiles.load_all()
        self._shutdown = threading.Event()
        self.services: list[Service] = [
            MAVLinkService(self.bus, config.get("mavlink")),
            AdminService(self.bus, config.get("admin", {})),
            PayloadService(self.bus, config.get("payload", {})),
            VideoService(self.bus, config.get("video", {})),
            ProfileService(self.bus, config, self.profiles),
            InputPoller(self.bus, config, create_backend(config), self.profiles),
        ]
        if console: 
            self.services.insert(0, ConsoleMonitor(self.bus, show_state=monitor))

    def start(self) -> None:
        for service in self.services:
            service.start()
        log.info("Started %d service(s)", len(self.services))

    def stop(self) -> None:
        self.bus.publish(Topics.SYSTEM_SHUTDOWN)
        for service in reversed(self.services):
            service.stop()
        for service in reversed(self.services):
            service.join(timeout=3.0)
            if service.is_alive():
                log.warning("Service %s did not stop in time", service.name)
        log.info("Shutdown complete")

    def request_shutdown(self) -> None:
        self._shutdown.set()

    def run(self) -> int:
        signal.signal(signal.SIGINT, lambda *_: self.request_shutdown())
        signal.signal(signal.SIGTERM, lambda *_: self.request_shutdown())
        self.start()
        try:
            while not self._shutdown.wait(0.5):
                dead = [s.name for s in self.services if not s.is_alive()]
                if dead:
                    log.critical("Service(s) died: %s - shutting down", ", ".join(dead))
                    return 1
        finally:
            self.stop()
        return 0


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="rovctl", description="Operator station (Phase 1)")
    parser.add_argument(
        "--config", type=Path, default=_PROJECT_ROOT / "config" / "default.json", help="base config"
    )
    parser.add_argument(
        "--headless", action="store_true", help="no GUI: run in the console (Phases 1-3 style)"
    )
    parser.add_argument("--monitor", action="store_true", help="print live input state (headless)")
    parser.add_argument("--backend", choices=["pygame", "fake"], help="override input.backend")
    parser.add_argument("--profile", help="override input.default_profile")
    parser.add_argument("--poll-hz", type=float, help="override input.poll_hz")
    parser.add_argument(
        "--log-level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="override console log level",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        config = Config.load(args.config, args.config.with_name("local.json"))
        if args.backend:
            config.set("input.backend", args.backend)
        if args.profile:
            config.set("input.default_profile", args.profile)
        if args.poll_hz:
            config.set("input.poll_hz", args.poll_hz)
        if args.log_level:
            config.set("logging.console_level", args.log_level)
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2
    if args.headless or args.monitor:
        return Application(config, monitor=args.monitor).run()
    try:
        from .gui.window import run_gui
    except ImportError as exc:
        print(
            f"GUI unavailable ({exc}). Install it with: python -m pip install PySide6-Essentials",
            file=sys.stderr,
        )
        print("Or run without a GUI: python -m rovctl --headless", file=sys.stderr)
        return 2
    config.set("input.keyboard.source", "bus") 
    return run_gui(Application(config, console=False))


if __name__ == "__main__":
    sys.exit(main())