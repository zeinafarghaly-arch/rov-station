from __future__ import annotations

import logging
import socket
import threading
import time
from collections import deque

from ..core.events import Topics
from ..core.messages import CameraFrame, CameraStatus, Notification
from ..core.service import Service
from .protocol import newer, parse

log = logging.getLogger(__name__)

DEFAULTS = {"host": "0.0.0.0", "port": 5600, "offline_s": 2.0, "overlay": True}


class _Assembly:
    __slots__ = ("frame_id", "count", "capture_ms", "chunks", "done", "seen")

    def __init__(self, frame_id: int, count: int, capture_ms: int) -> None:
        self.frame_id, self.count, self.capture_ms = frame_id, count, capture_ms
        self.seen = time.monotonic()  # last time a chunk of this frame was accepted
        self.chunks: dict[int, bytes] = {}
        self.done = False


class _Camera:
    def __init__(self) -> None:
        self.online = False
        self.last_rx = 0.0
        self.arrivals: deque[float] = deque()
        self.min_delta: float | None = None


class VideoService(Service):
    name = "video-viewer"

    def __init__(self, bus, settings: dict | None = None) -> None:
        super().__init__(bus)
        self.cfg = {**DEFAULTS, **(settings or {})}
        self._asm: dict[int, _Assembly] = {}
        self._latest: dict[int, tuple[int, int, float, bytes]] = {}
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._cams: dict[int, _Camera] = {}
        self.skipped = 0  # frames replaced before they were decoded

    def run(self) -> None:
        try:
            import cv2
            import numpy
        except ImportError:
            self._notify("error", "Video disabled: install opencv-python")
            return self._idle()
        self._cv2, self._np = cv2, numpy
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024 * 1024)
            sock.bind((self.cfg["host"], self.cfg["port"]))
        except OSError as exc:
            sock.close()
            self._notify("error", f"Video disabled: cannot bind UDP {self.cfg['port']} ({exc})")
            return self._idle()
        sock.settimeout(0.1)
        decoder = threading.Thread(target=self._decode_loop, name="video-decoder", daemon=True)
        decoder.start()
        log.info("Video viewer listening on UDP %s:%d", self.cfg["host"], self.cfg["port"])
        try:
            while not self.stopping:
                try:
                    data, _ = sock.recvfrom(65535)
                except (TimeoutError, ConnectionResetError):  # reset: Windows UDP quirk
                    continue
                parsed = parse(data)
                if parsed is not None:
                    self._reassemble(*parsed)
        finally:
            sock.close()
            self._wake.set()
            decoder.join(1.0)

    def _idle(self) -> None:
        while not self.stopping:
            self.wait(0.5)

    # -- receive side --------------------------------------------------------------------

    def _reassemble(self, cam, frame_id, index, count, capture_ms, payload) -> None:
        asm = self._asm.get(cam)
        # A stream that restarted counts from 0 again: after a gap, accept any frame id.
        restarted = asm is not None and time.monotonic() - asm.seen > 1.0
        if asm is None or restarted or newer(frame_id, asm.frame_id):
            asm = self._asm[cam] = _Assembly(frame_id, count, capture_ms)  # drops a partial frame
        elif frame_id != asm.frame_id or asm.done:
            return  # late datagram of an older frame
        asm.chunks[index] = payload
        asm.seen = time.monotonic()
        if len(asm.chunks) == asm.count:
            asm.done = True
            jpeg = b"".join(asm.chunks[i] for i in range(asm.count))
            with self._lock:
                if cam in self._latest:
                    self.skipped += 1
                self._latest[cam] = (frame_id, capture_ms, time.monotonic(), jpeg)
            self._wake.set()

    # -- decode side ---------------------------------------------------------------------

    def _decode_loop(self) -> None:
        while not self.stopping:
            self._wake.wait(0.2)
            self._wake.clear()
            with self._lock:
                items, self._latest = self._latest, {}
            for cam, (frame_id, capture_ms, rx_time, jpeg) in items.items():
                self._publish(cam, frame_id, capture_ms, rx_time, jpeg)
            self._check_offline(time.monotonic())

    def _publish(self, cam: int, frame_id: int, capture_ms: int, rx_time: float, jpeg) -> None:
        cv2 = self._cv2
        image = cv2.imdecode(self._np.frombuffer(jpeg, self._np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            return  # corrupt JPEG
        state = self._cams.setdefault(cam, _Camera())
        state.last_rx = rx_time
        state.arrivals.append(rx_time)
        while state.arrivals and rx_time - state.arrivals[0] > 1.0:
            state.arrivals.popleft()
        fps = float(len(state.arrivals))
        # Latency above the best case seen so far: works even if the two clocks are offset.
        delta = time.time() * 1000.0 - capture_ms
        state.min_delta = delta if state.min_delta is None else min(state.min_delta, delta)
        latency = delta - state.min_delta
        if not state.online:
            state.online = True
            self.bus.publish(Topics.VIDEO_STATUS, CameraStatus(cam, True))
            self._notify("info", f"Camera {cam} online")
        if self.cfg["overlay"]:
            label = f"CAM {cam}  {fps:.0f} FPS  +{latency:.0f} ms"
            for color, thick in (((0, 0, 0), 3), ((0, 255, 0), 1)):
                cv2.putText(image, label, (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, thick)
        self.bus.publish(
            Topics.VIDEO_FRAME, CameraFrame(cam, image, frame_id, fps, latency, time.monotonic())
        )

    def _check_offline(self, now: float) -> None:
        for cam, state in self._cams.items():
            if state.online and now - state.last_rx > self.cfg["offline_s"]:
                state.online = False
                state.arrivals.clear()
                self.bus.publish(Topics.VIDEO_STATUS, CameraStatus(cam, False))
                self._notify("warning", f"Camera {cam} offline")

    def _notify(self, level: str, message: str) -> None:
        {"info": log.info, "warning": log.warning, "error": log.error}[level](message)
        self.bus.publish(Topics.UI_NOTIFY, Notification(level, message, self.name))
