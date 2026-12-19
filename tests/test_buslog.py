import logging

from rovctl.core.bus import EventBus
from rovctl.core.buslog import BusLogHandler
from rovctl.core.events import Topics


def test_log_records_reach_the_bus_with_severity():
    bus = EventBus()
    sub = bus.subscribe(Topics.LOG_RECORD)
    logger = logging.getLogger("test.buslog")
    logger.setLevel(logging.DEBUG)
    handler = BusLogHandler(bus)
    logger.addHandler(handler)
    try:
        logger.debug("d")
        logger.warning("careful %d", 3)
        logger.error("bad")
    finally:
        logger.removeHandler(handler)
    got = [(e.payload.level, e.payload.message) for e in sub.drain()]
    assert got == [("DEBUG", "d"), ("WARNING", "careful 3"), ("ERROR", "bad")]
