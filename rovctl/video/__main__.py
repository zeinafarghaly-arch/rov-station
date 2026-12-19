import argparse
import time

from ..core.bus import EventBus
from ..core.events import Topics
from .viewer import VideoService


def main() -> None:
    parser = argparse.ArgumentParser(prog="rovctl.video")
    parser.add_argument("--port", type=int, default=5600)
    parser.add_argument("--headless", action="store_true", help="print stats, open no windows")
    args = parser.parse_args()
    bus = EventBus()
    frames = bus.subscribe(Topics.VIDEO_FRAME, maxsize=8)
    notes = bus.subscribe(Topics.UI_NOTIFY, maxsize=50)
    service = VideoService(bus, {"port": args.port})
    service.start()
    cv2 = None
    if not args.headless:
        import cv2
    counts: dict[int, int] = {}
    last_report = time.monotonic()
    try:
        while True:
            for note in notes.drain():
                print(f"[{note.payload.level.upper()}] {note.payload.message}", flush=True)
            event = frames.get(timeout=0.03)
            if event is not None:
                frame = event.payload
                counts[frame.camera] = counts.get(frame.camera, 0) + 1
                if cv2 is not None:
                    cv2.imshow(f"CAM {frame.camera}", frame.frame)
            if cv2 is not None and cv2.waitKey(1) & 0xFF == ord("q"):
                break
            if args.headless and time.monotonic() - last_report >= 1.0:
                print("frames/s:", dict(sorted(counts.items())), flush=True)
                counts.clear()
                last_report = time.monotonic()
    except KeyboardInterrupt:
        pass
    finally:
        service.stop()
        service.join(2.0)
        if cv2 is not None:
            cv2.destroyAllWindows()


main()
