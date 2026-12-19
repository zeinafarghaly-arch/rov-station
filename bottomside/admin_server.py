from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import logging
import os
import secrets
import shutil
import signal
import socket
import socketserver
import subprocess
import threading
from pathlib import Path

log = logging.getLogger("admin-server")

POWER_COMMANDS = {"poweroff": "poweroff", "reboot": "reboot"}


class AdminServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, address, token: str, services: dict[str, str], dry_run: bool) -> None:
        super().__init__(address, Handler)
        self.token = token.encode()
        self.services = services  # friendly name -> systemd unit
        self.dry_run = dry_run

    def systemctl(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["systemctl", *args], capture_output=True, text=True, timeout=20
        )

    def execute(self, command: str, service: str) -> dict:
        if command == "status":
            return reply(True, "status", self.status())
        if command in POWER_COMMANDS:
            if not self.dry_run:
                # Delay so the reply reaches the client first.
                threading.Timer(1.0, self.systemctl, (POWER_COMMANDS[command],)).start()
            return reply(True, f"{command} accepted" + (" (dry run)" if self.dry_run else ""))
        if command == "restart":
            unit = self.services.get(service)
            if unit is None:
                allowed = ", ".join(sorted(self.services))
                return reply(False, f"service '{service}' not allowed (allowed: {allowed})")
            if self.dry_run:
                return reply(True, f"restart {service} accepted (dry run)")
            result = self.systemctl("restart", unit)
            if result.returncode != 0:
                return reply(False, result.stderr.strip() or f"restart {service} failed")
            return reply(True, f"{service} restarted")
        return reply(False, f"unknown command '{command}'")

    def status(self) -> dict:
        disk = shutil.disk_usage("/")
        states = {}
        for name, unit in self.services.items():
            if self.dry_run:
                states[name] = "dry-run"
            else:
                states[name] = self.systemctl("is-active", unit).stdout.strip() or "unknown"
        data = {
            "host": socket.gethostname(),
            "disk_free_gb": round(disk.free / 1e9, 1),
            "services": states,
        }
        if hasattr(os, "getloadavg"):
            data["load_1m"] = round(os.getloadavg()[0], 2)
        return data


def reply(ok: bool, message: str, data: dict | None = None) -> dict:
    return {"ok": ok, "message": message, "data": data or {}}


class Handler(socketserver.StreamRequestHandler):
    timeout = 5  # drop idle clients

    def handle(self) -> None:
        try:
            nonce = secrets.token_hex(16)
            self.send({"nonce": nonce})
            try:
                request = json.loads(self.rfile.readline(4096))
                command = str(request["command"])
                service = str(request.get("service") or "")
                mac = str(request["mac"]).encode()
            except (ValueError, KeyError, TypeError, AttributeError):
                self.send(reply(False, "malformed request"))
                return
            message = f"{nonce}|{command}|{service}".encode()
            expected = hmac.new(self.server.token, message, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(expected.encode(), mac):
                log.warning("Rejected unauthenticated request from %s", self.client_address[0])
                self.send(reply(False, "authentication failed"))
                return
            log.info("%s from %s %s", command, self.client_address[0], service)
            try:
                self.send(self.server.execute(command, service))
            except (OSError, subprocess.SubprocessError) as exc:
                log.exception("Command failed")
                self.send(reply(False, f"{command} failed: {exc}"))
        except OSError as exc:
            log.warning("Connection error: %s", exc)

    def send(self, data: dict) -> None:
        self.wfile.write((json.dumps(data) + "\n").encode())


def main() -> None:
    parser = argparse.ArgumentParser()
    default = Path(__file__).resolve().parents[1] / "config" / "admin_server.json"
    parser.add_argument("--config", type=Path, default=default)
    parser.add_argument("--dry-run", action="store_true", help="never call systemctl")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    token = os.environ.get("ROV_ADMIN_TOKEN", "")
    if len(token) < 16:
        parser.error("set ROV_ADMIN_TOKEN to a secret of at least 16 characters")
    config = json.loads(args.config.read_text(encoding="utf-8"))
    address = (config["bind"], config["port"])
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    with AdminServer(address, token, config["services"], args.dry_run) as server:
        log.info("Listening on %s:%s%s", *address, " (dry run)" if args.dry_run else "")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            log.info("Stopped")


if __name__ == "__main__":
    main()
