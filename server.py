from aiohttp import web, WSMsgType
from datetime import datetime
from pathlib import Path
import json

PUBLIC_DIR = Path(__file__).parent / "public"

# device_id -> {"websocket": ..., "role": "sender"/"receiver", "name": "Alex"}
connected_clients = {}

# event_id -> device_id of the sender that created the alert,
# so ACKs can be sent back to the right phone.
alert_owner = {}

# Messages a sender produces that must reach every receiver.
FORWARD_TO_RECEIVERS = {"possible_fall", "fall_cancelled", "crash_alert", "accel"}


def log(text):
    # Local time of the computer running the server (San Sam).
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {text}", flush=True)


def name_of(device_id):
    client = connected_clients.get(device_id)
    return client["name"] if client else device_id


async def send_safe(websocket, data):
    """Send without crashing the server if that phone just disconnected."""
    if websocket.closed:
        return False
    try:
        await websocket.send_json(data)
        return True
    except Exception as error:
        log(f"Could not send: {error}")
        return False


async def send_to_receivers(data):
    delivered = []
    for client in list(connected_clients.values()):
        if client["role"] == "receiver":
            if await send_safe(client["websocket"], data):
                delivered.append(client["name"])
    return delivered


async def broadcast_client_list():
    """Tell everybody who is online, so the pages can show it."""
    clients = [
        {"name": c["name"], "role": c["role"]}
        for c in connected_clients.values()
    ]
    for client in list(connected_clients.values()):
        await send_safe(client["websocket"], {"type": "clients", "clients": clients})


async def sender_page(request):
    return web.FileResponse(PUBLIC_DIR / "sender.html")


async def receiver_page(request):
    return web.FileResponse(PUBLIC_DIR / "receiver.html")


async def home(request):
    raise web.HTTPFound("/receiver")


async def websocket_handler(request):
    websocket = web.WebSocketResponse(heartbeat=20)
    await websocket.prepare(request)

    device_id = None

    try:
        async for message in websocket:
            if message.type == WSMsgType.ERROR:
                log(f"WebSocket error: {websocket.exception()}")
                continue
            if message.type != WSMsgType.TEXT:
                continue

            try:
                data = json.loads(message.data)
            except json.JSONDecodeError:
                log("Invalid JSON received")
                continue

            message_type = data.get("type")

            if message_type == "register":
                device_id = data.get("device_id")
                role = data.get("role")
                name = (data.get("name") or "No name")[:20]
                is_new = device_id not in connected_clients

                connected_clients[device_id] = {
                    "websocket": websocket,
                    "role": role,
                    "name": name,
                }
                if is_new:
                    log(f"{name} connected as {role}")
                else:
                    log(f"{name} updated ({role})")

                await send_safe(websocket, {
                    "type": "registration_success",
                    "device_id": device_id,
                    "name": name,
                })
                await broadcast_client_list()

            elif message_type in FORWARD_TO_RECEIVERS:
                if message_type == "crash_alert":
                    alert_owner[data.get("event_id")] = device_id
                    log(f"CRASH ALERT from {data.get('name')} "
                        f"(reason: {data.get('reason')}, cause: {data.get('cause')})")
                elif message_type == "possible_fall":
                    log(f"Possible fall of {data.get('name')}, asking if they are OK")
                elif message_type == "fall_cancelled":
                    log(f"{data.get('name')} answered 'I'm OK', alert cancelled")

                delivered = await send_to_receivers(data)

                if message_type == "crash_alert":
                    if delivered:
                        log(f"  Alert forwarded to: {', '.join(delivered)}")
                    else:
                        log("  WARNING: no receivers connected!")

            elif message_type == "ack":
                event_id = data.get("event_id")
                log(f"ACK from {data.get('name')} for {event_id}")
                owner = connected_clients.get(alert_owner.get(event_id))
                if owner:
                    await send_safe(owner["websocket"], data)

    finally:
        # Only remove it if this connection is still the current one
        # (the phone may have already reconnected with a new connection).
        client = connected_clients.get(device_id)
        if client and client["websocket"] is websocket:
            del connected_clients[device_id]
            log(f"{client['name']} disconnected")
            await broadcast_client_list()

    return websocket


app = web.Application()
app.router.add_get("/", home)
app.router.add_get("/ws", websocket_handler)
app.router.add_get("/sender", sender_page)
app.router.add_get("/receiver", receiver_page)
app.router.add_static("/static", PUBLIC_DIR)

if __name__ == "__main__":
    from tunnel import lan_ip, start_tunnel

    PORT = 8080
    log("Starting FallAlert server...")
    public = start_tunnel(PORT)
    if public:
        links = (
            "Open these links on the phones (Wi-Fi or mobile data):\n"
            f"Sender:   {public}/sender\n"
            f"Receiver: {public}/receiver\n"
        )
        (Path(__file__).parent / "links.txt").write_text(links, encoding="utf-8")
        log("Open these links on the phones (same link works on Wi-Fi or mobile data):")
        log(f"  Sender:   {public}/sender")
        log(f"  Receiver: {public}/receiver")
        log("Saved a copy in links.txt. If a warning page appears, tap Visit Site once.")
    else:
        ip = lan_ip()
        log("No public HTTPS link. Phones must be on the same Wi-Fi:")
        log(f"  Sender:   http://{ip}:{PORT}/sender")
        log(f"  Receiver: http://{ip}:{PORT}/receiver")
        log("iPhone motion detection needs HTTPS, so this Wi-Fi address is not enough for an iPhone sender.")
    web.run_app(app, host="0.0.0.0", port=PORT)
