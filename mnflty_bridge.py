from __future__ import annotations

import argparse
import asyncio
import logging
import logging.handlers
import queue
import signal
import threading
import time

import serial

from rovctl.payload import protocol as P

log = logging.getLogger("bridge")
SILENT_AFTER_S = 3.0


class SerialLink(threading.Thread):
    def __init__(self, url: str, baud: int, on_frame) -> None:
        super().__init__(daemon=True, name="serial-link")
        self.url, self.baud, self.on_frame = url, baud, on_frame
        self.tx: queue.Queue[bytes] = queue.Queue(maxsize=256)
        self.connected = False
        self.last_rx = time.monotonic()
        self._halt = threading.Event()

    def stop(self) -> None:
        self._halt.set()

    def run(self) -> None:
        delay = 0.5
        while not self._halt.is_set():
            try:
                ser = serial.serial_for_url(self.url, self.baud, timeout=0.02, write_timeout=1)
            except (serial.SerialException, OSError, ValueError) as exc:
                log.warning("Serial open failed (%s); retry in %.1fs", exc, delay)
                self._halt.wait(delay)
                delay = min(delay * 2, 5.0)
                continue
            delay = 0.5
            log.info("Serial connected: %s @ %d", self.url, self.baud)
            self.connected = True
            self.last_rx = time.monotonic()
            try:
                self._pump(ser)
            except (serial.SerialException, OSError) as exc:
                log.warning("Serial lost: %s", exc)
            finally:
                self.connected = False
                ser.close()
                while not self.tx.empty():
                    self.tx.get_nowait()

    def _pump(self, ser) -> None:
        parser = P.FrameParser()
        while not self._halt.is_set():
            try:
                raw = self.tx.get_nowait()
                ser.write(raw)
            except queue.Empty:
                pass
            data = ser.read(ser.in_waiting or 1)
            if data:
                self.last_rx = time.monotonic()
                for frame in parser.feed(data):
                    self.on_frame(frame)


class Bridge:
    def __init__(self, args) -> None:
        self.args = args
        self.clients: dict[asyncio.StreamWriter, str] = {}
        self.pending: dict[int, tuple[asyncio.StreamWriter, int, float]] = {}
        self._seq = 0
        self.loop: asyncio.AbstractEventLoop | None = None
        self.link: SerialLink | None = None

    async def serve(self) -> None:
        self.loop = asyncio.get_running_loop()
        self.link = SerialLink(self.args.serial, self.args.baud, self._from_serial)
        self.link.start()
        server = await asyncio.start_server(self._client, self.args.listen, self.args.port)
        log.info("Listening on %s:%d", self.args.listen, self.args.port)
        try:
            async with server:
                await server.serve_forever()
        finally:
            for writer in list(self.clients):
                writer.close()

    def _from_serial(self, frame: P.Frame) -> None:  # serial thread
        self.loop.call_soon_threadsafe(self._deliver, frame)

    def _deliver(self, frame: P.Frame) -> None:
        log.info("SERIAL -> BRIDGE  %s", P.describe(frame))
        entry = self.pending.pop(frame.seq, None) if frame.type in (P.REPLY, P.PONG) else None
        if entry is not None and entry[0] in self.clients:
            writer, client_seq, _ = entry
            self._write(writer, P.Frame(client_seq, frame.type, frame.data))
            return
        for writer in list(self.clients):  # unsolicited or unmatched: tell everyone
            self._write(writer, frame)

    def _write(self, writer: asyncio.StreamWriter, frame: P.Frame) -> None:
        log.info("BRIDGE -> %s  %s", self.clients.get(writer, "?"), P.describe(frame))
        writer.write(P.encode(frame))


    async def _client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        host, port = writer.get_extra_info("peername")[:2]
        peer = f"{host}:{port}"
        self.clients[writer] = peer
        log.info("Client connected: %s (%d total)", peer, len(self.clients))
        parser = P.FrameParser()
        try:
            while data := await reader.read(256):
                for frame in parser.feed(data):
                    log.info("%s -> BRIDGE  %s", peer, P.describe(frame))
                    self._forward(writer, frame)
        except ConnectionError:
            pass
        finally:
            self.clients.pop(writer, None)
            for seq in [s for s, e in self.pending.items() if e[0] is writer]:
                del self.pending[seq]
            writer.close()
            log.info("Client disconnected: %s (%d left)", peer, len(self.clients))

    def _forward(self, writer: asyncio.StreamWriter, frame: P.Frame) -> None:
        if frame.type not in (P.CMD, P.PING):
            log.warning("Ignoring frame type %s from client", frame.type)
            return
        payload = frame.data[:3] if frame.type == P.CMD and len(frame.data) == 3 else b"\0\0\0"
        if not self.link.connected:
            self._write(writer, self._status(frame, P.ERR_LINK_DOWN, payload))
            return
        if frame.type == P.PING and time.monotonic() - self.link.last_rx > SILENT_AFTER_S:
            self._write(writer, self._status(frame, P.ERR_NO_RESPONSE, payload))
        bridge_seq = self._new_seq()
        self.pending[bridge_seq] = (writer, frame.seq, time.monotonic())
        raw = P.encode(P.Frame(bridge_seq, frame.type, frame.data))
        log.info("BRIDGE -> SERIAL  %s", P.describe(P.Frame(bridge_seq, frame.type, frame.data)))
        try:
            self.link.tx.put_nowait(raw)
        except queue.Full:
            self._write(writer, self._status(frame, P.ERR_NO_RESPONSE, payload))

    @staticmethod
    def _status(frame: P.Frame, status: int, payload: bytes) -> P.Frame:
        return P.Frame(frame.seq, P.REPLY, bytes([status, payload[0], payload[1]]))

    def _new_seq(self) -> int:
        cutoff = time.monotonic() - 5.0
        for seq in [s for s, e in self.pending.items() if e[2] < cutoff]:
            del self.pending[seq]
        for _ in range(255):
            self._seq = self._seq % 255 + 1  # 1..255, never 0
            if self._seq not in self.pending:
                return self._seq
        self.pending.clear()
        return 1


def main() -> None:
    parser = argparse.ArgumentParser(description="MNFLTY bridge")
    parser.add_argument("--serial", required=True, help="port (/dev/ttyUSB0) or pyserial URL")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--listen", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=5002)
    parser.add_argument("--log-file", default="mnflty_bridge.log")
    args = parser.parse_args()
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    handlers = [
        logging.StreamHandler(),
        logging.handlers.RotatingFileHandler(args.log_file, maxBytes=2_000_000, backupCount=3),
    ]
    for handler in handlers:
        handler.setFormatter(fmt)
    logging.basicConfig(level=logging.INFO, handlers=handlers)
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    bridge = Bridge(args)
    try:
        asyncio.run(bridge.serve())
    except KeyboardInterrupt:
        log.info("Stopped")
    finally:
        if bridge.link is not None:
            bridge.link.stop()
            bridge.link.join(2.0)


if __name__ == "__main__":
    main()
