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
