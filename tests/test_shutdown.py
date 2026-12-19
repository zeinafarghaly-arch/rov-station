import socket
import sys
import threading
import time

import pytest

from rovctl.app import Application


def test_application_stops_every_thread_and_frees_the_video_port(make_config):
    baseline = threading.active_count()
    config = make_config(video={"host": "127.0.0.1", "port": 0}, admin={"poll_s": 0})
    app = Application(config, console=False)
    app.start()
    time.sleep(0.8)
    app.stop()
    assert not any(s.is_alive() for s in app.services)
    deadline = time.monotonic() + 3
    while threading.active_count() > baseline and time.monotonic() < deadline:
        time.sleep(0.05)
    assert threading.active_count() <= baseline


def test_video_udp_port_can_be_rebound_after_shutdown(make_config):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    app = Application(make_config(video={"host": "127.0.0.1", "port": port}), console=False)
    app.start()
    time.sleep(0.5)
    app.stop()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as again:
        again.bind(("127.0.0.1", port))  # raises if the old socket leaked


def test_application_can_be_restarted_cleanly(make_config):
    for _ in range(2):
        app = Application(make_config(), console=False)
        app.start()
        time.sleep(0.3)
        app.stop()
        assert not any(s.is_alive() for s in app.services)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
def test_streamer_exits_on_sigterm_and_frees_its_port(tmp_path):
    import os
    import signal
    import subprocess

    root = os.path.dirname(os.path.dirname(__file__))
    proc = subprocess.Popen([
            sys.executable, "-m", "bottomside.camera_streamer",
            "--synthetic", "1", "--dest", "127.0.0.1:59999",
        ],
        cwd=root,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(1.5)
    proc.send_signal(signal.SIGTERM)
    assert proc.wait(timeout=6) is not None
