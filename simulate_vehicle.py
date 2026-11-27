import socket
import time

from pymavlink.dialects.v20 import ardupilotmega as mavlink

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

sock.bind(("127.0.0.1", 14551))

mav = mavlink.MAVLink(None)
mav.srcSystem = 1

armed = False

print("Simulated vehicle started!")
sock.settimeout(0.1)
decoder = mavlink.MAVLink(None)
def send_heartbeat():
    base_mode = 0

    if armed:
        base_mode |= mavlink.MAV_MODE_FLAG_SAFETY_ARMED

    message = mavlink.MAVLink_heartbeat_message(
        mavlink.MAV_TYPE_SUBMARINE,
        mavlink.MAV_AUTOPILOT_ARDUPILOTMEGA,
        base_mode,
        0,
        mavlink.MAV_STATE_ACTIVE,
        3,
    )

    sock.sendto(message.pack(mav), ("127.0.0.1", 14550))

def receive_command():
    try:
        data, address = sock.recvfrom(1024)

        messages = decoder.parse_buffer(data)

        if messages:
            for message in messages:
                print("Received:", message.get_type())
                handle_command(message)

    except socket.timeout:
        pass
    except ConnectionResetError:
        pass

def handle_command(message):
    global armed

    if message.get_type() != "COMMAND_LONG":
        return

    if message.command == mavlink.MAV_CMD_COMPONENT_ARM_DISARM:

        if message.param1 == 1:
            armed = True
            print("Vehicle ARMED")

        elif message.param1 == 0:
            armed = False
            print("Vehicle DISARMED")

        ack = mavlink.MAVLink_command_ack_message(
            mavlink.MAV_CMD_COMPONENT_ARM_DISARM,
            mavlink.MAV_RESULT_ACCEPTED,
        )

        sock.sendto(ack.pack(mav), ("127.0.0.1", 14550))
        print("COMMAND_ACK sent")


try:
    print("Waiting for GCS commands...")

    while True:
        send_heartbeat()
        receive_command()
        time.sleep(1)

except KeyboardInterrupt:
    print("\nSimulated vehicle stopped.")

finally:
    sock.close()