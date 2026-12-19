import time

from rovctl.core.bus import EventBus
from rovctl.core.events import Topics
from rovctl.mavlink.service import MAVLinkService

bus = EventBus()

mavlink_service = MAVLinkService(bus)

mavlink_service.start()

print("Waiting for vehicle connection...")
time.sleep(5)
print("Vehicle connected:", mavlink_service.connected)

print("Sending ARM command...")
bus.publish(Topics.MAVLINK_ARM)

time.sleep(3)

print("Sending DISARM command...")
bus.publish(Topics.MAVLINK_DISARM)

time.sleep(3)

mavlink_service.stop()
mavlink_service.join()

print("Test finished!")
