from __future__ import annotations

import struct

HEADER = struct.Struct("!BBIHHQ")
MAGIC = 0xC5
CHUNK = 1200  # keeps every datagram under a 1500-byte MTU
MAX_CAMERAS = 4


def split_frame(camera: int, frame_id: int, capture_ms: int, jpeg: bytes) -> list[bytes]:
    pieces = [jpeg[i : i + CHUNK] for i in range(0, len(jpeg), CHUNK)] or [b""]
    return [
        HEADER.pack(MAGIC, camera, frame_id, i, len(pieces), capture_ms) + piece
        for i, piece in enumerate(pieces)
    ]


def parse(datagram: bytes) -> tuple[int, int, int, int, int, bytes] | None:
    """Return (camera, frame_id, index, count, capture_ms, payload) or None if invalid."""
    if len(datagram) < HEADER.size:
        return None
    magic, camera, frame_id, index, count, capture_ms = HEADER.unpack_from(datagram)
    if magic != MAGIC or camera >= MAX_CAMERAS or count == 0 or index >= count:
        return None
    return camera, frame_id, index, count, capture_ms, datagram[HEADER.size :]


def newer(a: int, b: int) -> bool:
    """True if frame id a is later than b (handles 32-bit wrap-around)."""
    return a != b and ((a - b) & 0xFFFFFFFF) < 0x80000000
