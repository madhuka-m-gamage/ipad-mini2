"""Two-peer WebRTC signaling relay for iPad Safari 12 and Android browsers."""

from __future__ import annotations

import re
import secrets
from pathlib import Path

from aiohttp import WSMsgType, web

from ipad_hub.config import HubConfig

ROOMS_KEY = web.AppKey("call_rooms", dict[str, list[web.WebSocketResponse]])
STATIC_DIR = Path(__file__).parent / "static"
ROOM_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
PUBLIC_STATIC_FILES = ("call.js", "camera.js", "hub.css")

# One registry for the LAN hub and the public call-only app, so the iPad and the Android phone meet.
_SHARED_ROOMS: dict[str, list[web.WebSocketResponse]] = {}


def new_room_id() -> str:
    return secrets.token_urlsafe(9)


def ice_servers(config: HubConfig) -> list[dict[str, object]]:
    servers: list[dict[str, object]] = [{"urls": "stun:stun.l.google.com:19302"}]
    if config.turn_url:
        servers.append(
            {"urls": config.turn_url, "username": config.turn_user, "credential": config.turn_pass}
        )
    return servers


def share_base_url(config: HubConfig, request: web.Request) -> str:
    if config.public_url:
        return config.public_url.rstrip("/")
    return f"{request.scheme}://{request.host}"


def _call_html(room_id: str, share_base: str, can_create: bool) -> str:
    new_link = (
        "<a class='ipad-btn ipad-btn-secondary' href='/call'>New link</a> " if can_create else ""
    )
    hub_link = "<a class='ipad-btn ipad-btn-secondary' href='/'>Hub</a>" if can_create else "<span></span>"
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1,maximum-scale=1'>"
        "<meta name='apple-mobile-web-app-capable' content='yes'>"
        "<link rel='stylesheet' href='/static/hub.css'>"
        "<title>Video Call</title></head><body>"
        "<div class='ipad-topbar'>"
        f"{hub_link}"
        "<strong>Video Call</strong>"
        "<div>"
        f"{new_link}"
        "<button class='ipad-btn ipad-btn-secondary' id='copyBtn' type='button'>Copy Link</button> "
        "<button class='ipad-btn ipad-btn-secondary' id='flipBtn' type='button'>Camera: Front</button> "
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
        "<button class='ipad-btn' id='playBtn' type='button' "
        "style='position:absolute;left:50%;top:50%;margin-left:-90px;width:180px;display:none'>"
        "Tap to hear</button>"
        "<input id='shareUrlBox' class='ipad-input' readonly "
        "style='position:absolute;left:14px;bottom:14px;width:360px;font-size:13px'>"
        "</div>"
        f"<script>window.IPAD_CALL_ROOM = {room_id!r}; window.IPAD_CALL_SHARE_BASE = {share_base!r};</script>"
        "<script src='/static/camera.js'></script><script src='/static/call.js'></script>"
        "</body></html>"
    )


def _add_room_routes(app: web.Application, config: HubConfig, can_create: bool) -> None:
    app[ROOMS_KEY] = _SHARED_ROOMS

    async def handle_call_room(request: web.Request) -> web.Response:
        room_id = request.match_info["room_id"]
        if not ROOM_ID_RE.match(room_id):
            raise web.HTTPNotFound()
        html = _call_html(room_id, share_base_url(config, request), can_create)
        return web.Response(text=html, content_type="text/html")

    async def handle_call_config(_request: web.Request) -> web.Response:
        return web.json_response({"iceServers": ice_servers(config)})

    async def handle_ws_call(request: web.Request) -> web.WebSocketResponse:
        room_id = request.match_info["room_id"]
        if not ROOM_ID_RE.match(room_id):
            raise web.HTTPNotFound()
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

    app.router.add_get("/call/{room_id}", handle_call_room)
    app.router.add_get("/ws/call/{room_id}", handle_ws_call)
    app.router.add_get("/api/call/config", handle_call_config)


def register_call_routes(app: web.Application, config: HubConfig) -> None:
    """Mount /call (new link), /call/{room_id}, /ws/call/{room_id} and the ICE config on the LAN hub."""

    async def handle_call_root(_request: web.Request) -> web.Response:
        raise web.HTTPFound(location=f"/call/{new_room_id()}")

    app.router.add_get("/call", handle_call_root)
    _add_room_routes(app, config, can_create=True)


def create_public_call_app(config: HubConfig) -> web.Application:
    """Call-only app published to the internet. It can join a room by link and nothing else."""
    app = web.Application()
    _add_room_routes(app, config, can_create=False)

    async def handle_static(request: web.Request) -> web.FileResponse:
        name = request.match_info["name"]
        if name not in PUBLIC_STATIC_FILES:
            raise web.HTTPNotFound()
        return web.FileResponse(STATIC_DIR / name)

    app.router.add_get("/static/{name}", handle_static)
    return app
