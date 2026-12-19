from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import logging
import os
import socket
import sys
import time
from dataclasses import replace
from pathlib import Path

from .core.config import Config
from .core.events import Topics
from .core.messages import AdminRequest, AdminResult, Notification
from .core.service import Service

log = logging.getLogger(__name__)

DEFAULTS = {"host": "192.168.2.2", "port": 5001, "timeout_s": 25.0}
COMMANDS = ("status", "restart", "reboot", "poweroff")


def send_command(settings: dict, request: AdminRequest) -> AdminResult:
    cfg = {**DEFAULTS, **settings}
    token = os.environ.get("ROV_ADMIN_TOKEN", "")
    if not token:
        return AdminResult(request.command, False, "ROV_ADMIN_TOKEN is not set")
    service = request.service or ""
    try:
        address = (cfg["host"], cfg["port"])
        with socket.create_connection(address, timeout=cfg["timeout_s"]) as sock:
            stream = sock.makefile("rwb")
            nonce = json.loads(stream.readline(4096))["nonce"]
            message = f"{nonce}|{request.command}|{service}".encode()
            mac = hmac.new(token.encode(), message, hashlib.sha256).hexdigest()
            body = {"command": request.command, "service": service, "mac": mac}
            stream.write((json.dumps(body) + "\n").encode())
            stream.flush()
            answer = json.loads(stream.readline(65536))
        return AdminResult(
            request.command, bool(answer["ok"]), str(answer["message"]), answer.get("data", {})
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return AdminResult(request.command, False, f"admin link error: {exc}")


class AdminService(Service):
    name = "admin-client"

    def __init__(self, bus, settings: dict | None = None) -> None:
        super().__init__(bus)
        self.settings = settings or {}
        self._requests = None
        self._reachable: bool | None = None

    def setup(self) -> None:
        self._requests = self.bus.subscribe(Topics.ADMIN_REQUEST, maxsize=16)

    def run(self) -> None:
        poll_s = float(self.settings.get("poll_s", 5.0))
        next_poll = time.monotonic()
        while not self.stopping:
            event = self._requests.get(timeout=0.2)
            if event is not None:
                result = send_command(self.settings, event.payload)
                self.bus.publish(Topics.ADMIN_RESULT, result)
                level = "info" if result.ok else "error"
                self._notify(level, f"{result.command}: {result.message}")
            polling = poll_s > 0 and bool(os.environ.get("ROV_ADMIN_TOKEN"))
            if polling and time.monotonic() >= next_poll:
                result = replace(
                    send_command({**self.settings, "timeout_s": 2.0}, AdminRequest("status")),
                    polled=True,
                )
                next_poll = time.monotonic() + poll_s
                self.bus.publish(Topics.ADMIN_RESULT, result)
                if result.ok != self._reachable:
                    self._reachable = result.ok
                    if result.ok:
                        self._notify("info", "Admin server reachable")
                    else:
                        self._notify("warning", f"Admin server unreachable: {result.message}")

    def _notify(self, level: str, message: str) -> None:
        {"info": log.info, "warning": log.warning, "error": log.error}[level](message)
        text = message if message.startswith("Admin") else f"Admin {message}"
        self.bus.publish(Topics.UI_NOTIFY, Notification(level, text, self.name))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="rovctl.admin")
    parser.add_argument("command", choices=COMMANDS)
    parser.add_argument("service", nargs="?", help="service name for restart")
    parser.add_argument("--host", help="override admin.host")
    parser.add_argument("--yes", action="store_true", help="confirm reboot/poweroff")
    args = parser.parse_args(argv)
    if args.command == "restart" and not args.service:
        parser.error("restart needs a service name")
    if args.command in ("reboot", "poweroff") and not args.yes:
        parser.error(f"add --yes to confirm {args.command}")

    base = Path(__file__).resolve().parents[1] / "config" / "default.json"
    settings = Config.load(base, base.with_name("local.json")).get("admin", {})
    if args.host:
        settings["host"] = args.host
    result = send_command(settings, AdminRequest(args.command, args.service))
    print(("OK: " if result.ok else "FAILED: ") + result.message)
    if result.data:
        print(json.dumps(result.data, indent=2))
    return 0 if result.ok else 1


if __name__ == "__main__":
    sys.exit(main())
