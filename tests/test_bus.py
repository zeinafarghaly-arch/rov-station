import threading

import pytest

from rovctl.core.bus import EventBus


def test_exact_and_wildcard_subscriptions():
    bus = EventBus()
    exact = bus.subscribe("input.state")
    prefix = bus.subscribe("input.*")
    everything = bus.subscribe("*")
    other = bus.subscribe("ui.notify")

    bus.publish("input.state", 1)
    bus.publish("input.device.connected", 2)

    assert [e.payload for e in exact.drain()] == [1]
    assert [e.payload for e in prefix.drain()] == [1, 2]
    assert len(everything.drain()) == 2
    assert other.drain() == []


def test_prefix_pattern_does_not_match_sibling_names():
    bus = EventBus()
    sub = bus.subscribe("input.*")
    bus.publish("inputs.other")
    assert sub.drain() == []


def test_publish_never_blocks_and_drops_oldest_when_full():
    bus = EventBus()
    sub = bus.subscribe("n", maxsize=3)
    for i in range(10):
        bus.publish("n", i)  # would deadlock if publish blocked on a full queue
    assert [e.payload for e in sub.drain()] == [7, 8, 9]
    assert sub.dropped == 7


def test_unsubscribe_stops_delivery():
    bus = EventBus()
    sub = bus.subscribe("t")
    sub.close()
    bus.publish("t")
    assert sub.drain() == []


def test_get_times_out_with_none():
    assert EventBus().subscribe("t").get(timeout=0.01) is None


def test_subscribe_requires_a_pattern():
    with pytest.raises(ValueError):
        EventBus().subscribe()


def test_concurrent_publishers_lose_nothing():
    bus = EventBus()
    sub = bus.subscribe("t", maxsize=10_000)
    threads = [
        threading.Thread(target=lambda: [bus.publish("t", i) for i in range(500)]) for _ in range(8)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(sub.drain()) == 4000
