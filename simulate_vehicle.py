import socket
import time

from pymavlink.dialects.v20 import ardupilotmega as mavlink

GCS = ("127.0.0.1", 14550)
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.bind(("127.0.0.1", 14551))
sock.settimeout(0.05)
mav = mavlink.MAVLink(None, srcSystem=1, srcComponent=1)
decoder = mavlink.MAVLink(None)

armed = False
mode = 19  # MANUAL
next_status = next_print = 0.0


def send(message):
    sock.sendto(message.pack(mav), GCS)


def ack(command):
    send(mavlink.MAVLink_command_ack_message(command, mavlink.MAV_RESULT_ACCEPTED))


print("Simulated vehicle started")
try:
    while True:
        now = time.monotonic()
        if now >= next_status:
            base = mavlink.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED
            if armed:
                base |= mavlink.MAV_MODE_FLAG_SAFETY_ARMED
            send(mavlink.MAVLink_heartbeat_message(
                mavlink.MAV_TYPE_SUBMARINE, mavlink.MAV_AUTOPILOT_ARDUPILOTMEGA,
                base, mode, mavlink.MAV_STATE_ACTIVE, 3))
            send(mavlink.MAVLink_ahrs2_message(0.0, 0.0, 0.0, -2.5, 0, 0))
            send(mavlink.MAVLink_attitude_message(0, 0.05, -0.02, 1.0, 0, 0, 0))
            send(mavlink.MAVLink_sys_status_message(0, 0, 0, 0, 15800, 0, 76, 0, 0, 0, 0, 0, 0))
            next_status = now + 1.0
        try:
            data, _ = sock.recvfrom(2048)
        except (socket.timeout, ConnectionResetError):
            continue
        for msg in decoder.parse_buffer(data) or []:
            kind = msg.get_type()
            if kind == "MANUAL_CONTROL" and now >= next_print:
                print(f"x={msg.x} y={msg.y} z={msg.z} r={msg.r}")
                next_print = now + 0.5
            elif kind == "COMMAND_LONG":
                if msg.command == mavlink.MAV_CMD_COMPONENT_ARM_DISARM:
                    armed = msg.param1 == 1
                    print("ARMED" if armed else "DISARMED")
                    ack(msg.command)
                elif msg.command == mavlink.MAV_CMD_DO_SET_MODE:
                    mode = int(msg.param2)
                    print("MODE", mode)
                    ack(msg.command)
except KeyboardInterrupt:
    print("Simulated vehicle stopped")
finally:
    sock.close()