import socket
import time
from pymavlink.dialects.v20 import ardupilotmega as mavlink

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

mav = mavlink.MAVLink(None)
mav.srcSystem = 1

print("Sending simulated heartbeats...")

for i in range(10):
    msg = mavlink.MAVLink_heartbeat_message(
        mavlink.MAV_TYPE_SUBMARINE,
        mavlink.MAV_AUTOPILOT_ARDUPILOTMEGA,
        0, 0,
        mavlink.MAV_STATE_ACTIVE,
        3
    )

    sock.sendto(msg.pack(mav), ("127.0.0.1", 14550))

    depth_msg = mavlink.MAVLink_ahrs2_message(
        0.0,  
        0.0,   
        0.0,   
        -2.5,   
        0,      
        0      
    )
    print("Sending AHRS2:", depth_msg)

    sock.sendto(depth_msg.pack(mav), ("127.0.0.1", 14550))

    time.sleep(1)

print("Heartbeat test finished!")
sock.close()