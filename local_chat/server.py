"""
Local network chat server.

    pip install "websockets>=13"
    python server.py                 # serves on port 8080
    python server.py --port 9000

Then open http://<this-pc-ip>:8080 on any device on the same Wi-Fi / LAN.
The same port serves the web page and the WebSocket.
"""

import argparse
import asyncio
import json
import os
import socket
from http import HTTPStatus

from websockets.asyncio.server import serve
from websockets.datastructures import Headers
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Response

HERE = os.path.dirname(os.path.abspath(__file__))
MAX_MESSAGE_BYTES = 5 * 1024 * 1024        # room for small images sent as data URLs
MAX_NAME_LEN = 32

clients = {}                                # username -> websocket


def lan_ips():
    """This PC's IPv4 addresses, most likely Wi-Fi / Ethernet first.

    VPNs (often 10.x) and virtual adapters (WSL / Hyper-V, often 172.x) can own
    the default route, so home-network ranges (192.168.x) are ranked first.
    """
    ips = []
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))          # UDP: no packet is sent
        ips.append(s.getsockname()[0])
    except OSError:
        pass
    finally:
        s.close()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in ips:
                ips.append(ip)
    except OSError:
        pass
    ips = [ip for ip in ips if not ip.startswith(("127.", "169.254."))]

    def rank(ip):
        a, b = (int(x) for x in ip.split(".")[:2])
        if a == 192 and b == 168:
            return 0
        if a == 10:
            return 1
        if a == 172 and 16 <= b <= 31:
            return 2
        return 3

    ips.sort(key=rank)                      # stable: default-route order kept within a rank
    return ips or ["127.0.0.1"]


def serve_page(connection, request):
    """Plain HTTP requests get the chat page; WebSocket upgrades pass through."""
    if request.headers.get("Upgrade", "").lower() == "websocket":
        return None
    if request.path.split("?")[0] not in ("/", "/index.html"):
        return connection.respond(HTTPStatus.NOT_FOUND, "Not found\n")
    with open(os.path.join(HERE, "client.html"), "rb") as fh:
        body = fh.read()
    headers = Headers([("Content-Type", "text/html; charset=utf-8"),
                       ("Content-Length", str(len(body))),
                       ("Cache-Control", "no-store")])
    return Response(200, "OK", headers, body)


async def send(ws, obj):
    try:
        await ws.send(json.dumps(obj))
    except ConnectionClosed:
        pass


async def broadcast_users():
    users = sorted(clients)
    await asyncio.gather(*(send(ws, {"type": "users", "users": users})
                           for ws in list(clients.values())))


async def handler(websocket):
    # first message must be {"type": "login", "name": "..."}  (a bare name also works)
    try:
        first = await asyncio.wait_for(websocket.recv(), timeout=30)
    except (asyncio.TimeoutError, ConnectionClosed):
        return
    try:
        username = json.loads(first).get("name", "")
    except (json.JSONDecodeError, AttributeError):
        username = first
    username = str(username).strip()[:MAX_NAME_LEN]

    if not username:
        await send(websocket, {"type": "error", "msg": "Username required"})
        return
    if username in clients:
        await send(websocket, {"type": "error", "msg": f"'{username}' is already online"})
        return

    clients[username] = websocket
    print(f"[+] {username} connected ({len(clients)} online)")
    await send(websocket, {"type": "welcome", "name": username})
    await broadcast_users()

    try:
        async for data in websocket:
            try:
                obj = json.loads(data)
                kind = obj["type"]
            except (json.JSONDecodeError, KeyError, TypeError):
                continue

            if kind == "message":
                target, msg, msg_id = obj.get("to"), obj.get("msg"), obj.get("id")
                if not isinstance(msg, str) or not msg:
                    continue
                if target in clients:
                    await send(clients[target], {"type": "message", "from": username,
                                                 "msg": msg, "id": msg_id})
                    await send(websocket, {"type": "delivered", "id": msg_id})
                else:
                    await send(websocket, {"type": "system", "id": msg_id,
                                           "msg": f"User '{target}' is not online"})

            elif kind == "seen":
                sender = obj.get("to")
                if sender in clients:
                    await send(clients[sender], {"type": "seen", "id": obj.get("id")})

            elif kind == "typing":
                target = obj.get("to")
                if target in clients:
                    await send(clients[target], {"type": "typing", "from": username})
    except ConnectionClosed:
        pass
    finally:
        # only remove our own entry (never a newer connection with the same name)
        if clients.get(username) is websocket:
            del clients[username]
        print(f"[-] {username} disconnected ({len(clients)} online)")
        await broadcast_users()


async def main(host, port):
    async with serve(handler, host, port, process_request=serve_page,
                     max_size=MAX_MESSAGE_BYTES):
        print(f"[SERVER] Chat running. Open in a browser:")
        print(f"         this PC : http://localhost:{port}")
        ips = lan_ips()
        print(f"         LAN     : http://{ips[0]}:{port}")
        for ip in ips[1:]:
            print(f"         also    : http://{ip}:{port}   (other network adapter)")
        print("         Ctrl+C to stop")
        await asyncio.Future()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Local network chat server")
    ap.add_argument("--host", default="0.0.0.0", help="0.0.0.0 = whole LAN, 127.0.0.1 = this PC only")
    ap.add_argument("--port", type=int, default=8080)
    args = ap.parse_args()
    try:
        asyncio.run(main(args.host, args.port))
    except KeyboardInterrupt:
        print("\n[SERVER] stopped")
