from rovctl.payload import protocol as P
from rovctl.video.protocol import newer, parse, split_frame


def test_frame_roundtrip():
    raw = P.command(7, P.PUMP_1, P.PUMP_ON, 128)
    [frame] = P.FrameParser().feed(raw)
    assert (frame.seq, frame.type, frame.data) == (7, P.CMD, bytes([P.PUMP_1, P.PUMP_ON, 128]))


def test_parser_resyncs_after_garbage_and_bad_crc():
    good = P.command(1, P.GRIPPER_1, P.GRIPPER_CLOSE)
    bad = bytearray(P.command(2, P.GRIPPER_1, P.GRIPPER_OPEN))
    bad[-1] ^= 0xFF
    parser = P.FrameParser()
    frames = parser.feed(b"\x00\x7e\xff" + bytes(bad) + good[:3])
    frames += parser.feed(good[3:])  # split across two reads
    assert [f.seq for f in frames] == [1]
    assert parser.errors >= 1


def test_video_split_and_parse():
    jpeg = bytes(range(256)) * 20
    parts = [parse(d) for d in split_frame(2, 99, 1234, jpeg)]
    assert all(p and p[0] == 2 and p[1] == 99 and p[3] == len(parts) for p in parts)
    assert b"".join(p[5] for p in sorted(parts, key=lambda p: p[2])) == jpeg
    assert parse(b"junk") is None


def test_frame_id_wraparound():
    assert newer(1, 0xFFFFFFFF) and not newer(0xFFFFFFFF, 1) and not newer(5, 5)
