"""Two-peer WebRTC signaling relay for iPad Safari 12 and Android browsers."""

from __future__ import annotations

import secrets
from aiohttp import WSMsgType, web

ROOMS_KEY = web.AppKey("call_rooms", dict[str, list[web.WebSocketResponse]])


def _call_html(room_id: str) -> str:
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1,maximum-scale=1'>"
        "<meta name='apple-mobile-web-app-capable' content='yes'>"
        "<link rel='stylesheet' href='/static/hub.css'>"
        "<title>Video Call</title></head><body>"
        "<div class='ipad-topbar'>"
        "<a class='ipad-btn ipad-btn-secondary' href='/'>Hub</a>"
        f"<strong>Room: <span id='roomLabel'>{room_id}</span></strong>"
        "<div>"
        "<button class='ipad-btn ipad-btn-secondary' id='copyBtn' type='button'>Copy Link</button> "
        "<button class='ipad-btn ipad-btn-secondary' id='muteBtn' type='button'>Mute</button> "
        "<button class='ipad-btn ipad-btn-danger' id='hangupBtn' type='button'>Reset</button>"
        "</div></div>"
        "<div class='ipad-stage' style='display:-webkit-flex;display:flex;"
        "-webkit-align-items:center;align-items:center;-webkit-justify-content:center;justify-content:center'>"
        "<video id='remoteVideo' autoplay playsinline webkit-playsinline "
        "style='width:100%;height:100%;object-fit:contain;background:#000'></video>"
        "<video id='localVideo' autoplay muted playsinline webkit-playsinline "
        "style='position:absolute;right:14px;bottom:14px;width:210px;height:158px;"
        "border:2px solid #2663eb;border-radius:10px;background:#111;object-fit:cover'></video>"
        "<div id='callStatus' style='position:absolute;left:14px;top:14px;"
        "background:rgba(15,20,29,0.82);padding:8px 12px;border-radius:8px;font-size:14px'>"
        "Connecting room...</div>"
        "<input id='shareUrlBox' class='ipad-input' readonly "
        "style='position:absolute;left:14px;bottom:14px;width:320px;font-size:13px'>"
        "</div>"
        f"<script>window.IPAD_CALL_ROOM = {room_id!r};</script>"
        "<script src='/static/call.js'></script>"
        "</body></html>"
    )


def register_call_routes(app: web.Application) -> None:
    """Mount /call, /call/{room_id}, and /ws/call/{room_id} routes."""
    app[ROOMS_KEY] = {}

    async def handle_call_root(_request: web.Request) -> web.Response:
        default_room = "madhuka-" + secrets.token_hex(2)
        return web.Response(text=_call_html(default_room), content_type="text/html")

    async def handle_call_room(request: web.Request) -> web.Response:
        room_id = request.match_info["room_id"]
        return web.Response(text=_call_html(room_id), content_type="text/html")

    async def handle_ws_call(request: web.Request) -> web.WebSocketResponse:
        room_id = request.match_info["room_id"]
        rooms = request.app[ROOMS_KEY]
        peers = rooms.setdefault(room_id, [])

        ws = web.WebSocketResponse(heartbeat=25.0)
        await ws.prepare(request)

        if len(peers) >= 2:
            await ws.send_json({"type": "room-full"})
            await ws.close()
            return ws

        peers.append(ws)
        await ws.send_json({"type": "joined", "room": room_id, "peers": len(peers)})

        for other in list(peers):
            if other is not ws and not other.closed:
                await other.send_json({"type": "peer-joined", "peers": len(peers)})

        try:
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    for other in list(peers):
                        if other is not ws and not other.closed:
                            await other.send_str(msg.data)
                elif msg.type == WSMsgType.ERROR:
                    break
        finally:
            if ws in peers:
                peers.remove(ws)
            if not peers:
                rooms.pop(room_id, None)
            else:
                for other in list(peers):
                    if not other.closed:
                        await other.send_json({"type": "peer-left", "peers": len(peers)})

        return ws

    app.router.add_get("/call", handle_call_root)
    app.router.add_get("/call/{room_id}", handle_call_room)
    app.router.add_get("/ws/call/{room_id}", handle_ws_call)
