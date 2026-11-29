from pathlib import Path
from ipad_hub.config import HubConfig
from ipad_hub.server import create_https_hub_app


async def test_signaling_room_relays_sdp_and_ice_between_two_peers(aiohttp_client, tmp_path: Path):
    app = create_https_hub_app(HubConfig(host_ip="127.0.0.1", data_dir=tmp_path))
    client = await aiohttp_client(app)

    page = await client.get("/call")
    assert page.status == 200

    async with client.ws_connect("/ws/call/family-room") as ipad_ws:
        join_a = await ipad_ws.receive_json()
        assert join_a["type"] == "joined" and join_a["peers"] == 1

        async with client.ws_connect("/ws/call/family-room") as android_ws:
            join_b = await android_ws.receive_json()
            assert join_b["type"] == "joined" and join_b["peers"] == 2
            ready_msg = await ipad_ws.receive_json()
            assert ready_msg["type"] == "peer-joined"

            await ipad_ws.send_json({"type": "offer", "sdp": "v=0..."})
            relayed = await android_ws.receive_json()
            assert relayed == {"type": "offer", "sdp": "v=0..."}


async def test_signaling_room_handles_peer_disconnect_and_rejoin(aiohttp_client, tmp_path: Path):
    app = create_https_hub_app(HubConfig(host_ip="127.0.0.1", data_dir=tmp_path))
    client = await aiohttp_client(app)

    async with client.ws_connect("/ws/call/rejoin-room") as ipad_ws:
        await ipad_ws.receive_json()
        android_ws = await client.ws_connect("/ws/call/rejoin-room")
        await android_ws.receive_json()
        await ipad_ws.receive_json()  # peer-joined
        await android_ws.close()

        left_msg = await ipad_ws.receive_json()
        assert left_msg["type"] == "peer-left"

        async with client.ws_connect("/ws/call/rejoin-room") as android_ws2:
            rejoin = await android_ws2.receive_json()
            assert rejoin["peers"] == 2


async def test_lan_call_root_redirects_to_unguessable_room(aiohttp_client, tmp_path: Path):
    app = create_https_hub_app(HubConfig(host_ip="127.0.0.1", data_dir=tmp_path))
    client = await aiohttp_client(app)
    resp = await client.get("/call", allow_redirects=False)
    assert resp.status == 302
    room = resp.headers["Location"].rsplit("/", 1)[1]
    assert len(room) >= 12
    bad = await client.get("/call/<script>")
    assert bad.status == 404


async def test_public_app_serves_only_call_pages(aiohttp_client, tmp_path: Path):
    from ipad_hub.signaling import create_public_call_app

    cfg = HubConfig(host_ip="127.0.0.1", data_dir=tmp_path, public_url="https://laptop.example.ts.net")
    client = await aiohttp_client(create_public_call_app(cfg))
    page = await client.get("/call/abcdEFGH1234")
    assert page.status == 200
    text = await page.text()
    assert "https://laptop.example.ts.net" in text
    assert "href='/'" not in text
    assert (await client.get("/static/call.js")).status == 200
    assert (await client.get("/static/camera.js")).status == 200
    for path in (
        "/", "/call", "/whatsapp", "/chrome", "/desktop", "/youtube",
        "/ws/chrome", "/api/device", "/api/media/status", "/static/chrome.js", "/static/media.js",
    ):
        resp = await client.get(path, allow_redirects=False)
        assert resp.status in (404, 405), path


async def test_public_and_lan_apps_share_rooms(aiohttp_client, tmp_path: Path):
    from ipad_hub.signaling import create_public_call_app

    cfg = HubConfig(host_ip="127.0.0.1", data_dir=tmp_path)
    lan = await aiohttp_client(create_https_hub_app(cfg))
    public = await aiohttp_client(create_public_call_app(cfg))
    async with lan.ws_connect("/ws/call/shared-room-1") as ipad_ws:
        await ipad_ws.receive_json()
        async with public.ws_connect("/ws/call/shared-room-1") as android_ws:
            joined = await android_ws.receive_json()
            assert joined["peers"] == 2
            assert (await ipad_ws.receive_json())["type"] == "peer-joined"


async def test_call_config_includes_turn_when_configured(aiohttp_client, tmp_path: Path):
    cfg = HubConfig(
        host_ip="127.0.0.1", data_dir=tmp_path, turn_url="turn:turn.example:3478",
        turn_user="u", turn_pass="p",
    )
    client = await aiohttp_client(create_https_hub_app(cfg))
    servers = (await (await client.get("/api/call/config")).json())["iceServers"]
    assert servers[0]["urls"].startswith("stun:")
    assert servers[1] == {"urls": "turn:turn.example:3478", "username": "u", "credential": "p"}


async def test_call_page_puts_link_in_pull_panel_and_fades_controls(aiohttp_client, tmp_path: Path):
    import re

    from ipad_hub.signaling import create_public_call_app

    cfg = HubConfig(host_ip="127.0.0.1", data_dir=tmp_path)
    for app in (create_https_hub_app(cfg), create_public_call_app(cfg)):
        client = await aiohttp_client(app)
        html = await (await client.get("/call/abcdEFGH1234")).text()
        assert "id='pullBar'" in html
        assert html.index("pullBar") < html.index("shareUrlBox") < html.index("pullTab")
        assert "ipad-fade" in re.search(r"class='([^']*ipad-callbar[^']*)'", html).group(1)
        assert "ipad-fade" in re.search(r"<div id='callStatus' class='([^']*)'", html).group(1)
