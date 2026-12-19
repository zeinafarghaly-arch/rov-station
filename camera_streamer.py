from __future__ import annotations

import argparse
import logging
import signal
import socket
import threading
import time

import cv2
import numpy as np

from rovctl.video.protocol import MAX_CAMERAS, split_frame

log = logging.getLogger("streamer")


def synthetic_reader(camera: int, width: int, height: int):
    count = 0

    def read():
        nonlocal count
        count += 1
        image = np.full((height, width, 3), (60 + camera * 50) % 255, np.uint8)
        x = (count * 8) % (width - 60)
        cv2.rectangle(image, (x, height // 2 - 30), (x + 60, height // 2 + 30), (255, 255, 255), -1)
        cv2.putText(image, f"synthetic {camera} #{count}", (10, height - 12),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
        return True, image

    return read


def open_camera(spec: str, args):
    cap = cv2.VideoCapture(int(spec) if spec.isdigit() else spec)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)
    cap.set(cv2.CAP_PROP_FPS, args.fps)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)  # always the newest frame
    return cap if cap.isOpened() else None


def stream(index: int, spec: str | None, args, sock, dest, halt: threading.Event) -> None:
    read = synthetic_reader(index, args.width, args.height) if spec is None else None
    cap = None
    frame_id = int(time.time() * 1000) & 0x7FFFFFFF  # keeps rising across restarts
    period = 1.0 / args.fps
    next_time = time.monotonic()
    while not halt.is_set():
        if spec is not None:
            if cap is None:
                cap = open_camera(spec, args)
                if cap is None:
                    log.warning("Camera %d (%s) not available; retrying", index, spec)
                    halt.wait(1.0)
                    continue
                log.info("Camera %d (%s) opened", index, spec)
            ok, image = cap.read()
            if not ok:
                log.warning("Camera %d lost; reopening", index)
                cap.release()
                cap = None
                halt.wait(0.5)
                continue
        else:
            ok, image = read()
        capture_ms = int(time.time() * 1000)
        ok, jpeg = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, args.quality])
        if ok:
            for datagram in split_frame(index, frame_id, capture_ms, jpeg.tobytes()):
                sock.sendto(datagram, dest)
            frame_id = (frame_id + 1) & 0xFFFFFFFF
        next_time += period
        delay = next_time - time.monotonic()
        if delay > 0:
            halt.wait(delay)
        else:
            next_time = time.monotonic()
    if cap is not None:
        cap.release()


def main() -> None:
    parser = argparse.ArgumentParser(description="Camera streamer")
    parser.add_argument("--dest", default="192.168.2.1:5600", help="GCS host:port")
    parser.add_argument("--cameras", nargs="*", default=["0"], help="indices or device paths")
    parser.add_argument("--synthetic", type=int, default=0, help="N fake cameras for testing")
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--height", type=int, default=480)
    parser.add_argument("--fps", type=float, default=15)
    parser.add_argument("--quality", type=int, default=70, help="JPEG quality 1-100")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    host, _, port = args.dest.rpartition(":")
    dest = (host, int(port))
    sources: list[str | None] = [None] * args.synthetic if args.synthetic else list(args.cameras)
    if len(sources) > MAX_CAMERAS:
        parser.error(f"at most {MAX_CAMERAS} cameras")
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 2 * 1024 * 1024)
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    halt = threading.Event()
    threads = [
        threading.Thread(target=stream, args=(i, spec, args, sock, dest, halt), daemon=True)
        for i, spec in enumerate(sources)
    ]
    for thread in threads:
        thread.start()
    log.info("Streaming %d camera(s) to %s:%d", len(sources), *dest)
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        halt.set()
        for thread in threads:
            thread.join(2.0)
        sock.close()


if __name__ == "__main__":
    main()
