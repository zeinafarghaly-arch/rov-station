import socket
import time

from rovctl.payload import protocol as P

HOST, PORT = "127.0.0.1", 5003


def execute(payload: int, action: int, arg: int) -> int:
    if payload not in P.PAYLOAD_NAMES:
        return P.ERR_PAYLOAD
    if action not in P.ACTION_NAMES[payload]:
        return P.ERR_ACTION
    print(f"  {P.action_name(payload, action)}" + (f" speed={arg}" if arg else ""), flush=True)
    return P.OK


def serve(conn: socket.socket) -> None:
    parser = P.FrameParser()
    while data := conn.recv(256):
        for frame in parser.feed(data):
            if frame.type == P.PING:
                conn.sendall(P.encode(P.Frame(frame.seq, P.PONG)))
            elif frame.type == P.CMD and len(frame.data) == 3:
                payload, action, arg = frame.data
                conn.sendall(P.reply(frame.seq, execute(payload, action, arg), payload, action))
            elif frame.type == P.CMD:
                conn.sendall(P.reply(frame.seq, P.ERR_LENGTH))


def main() -> None:
    with socket.socket() as server:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind((HOST, PORT))
        server.listen(1)
        print(f"Simulated microcontroller on {HOST}:{PORT}", flush=True)
        while True:
            conn, _ = server.accept()
            print("Bridge connected", flush=True)
            try:
                with conn:
                    serve(conn)
            except OSError:
                pass
            print("Bridge disconnected", flush=True)
            time.sleep(0.1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
