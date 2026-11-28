from pathlib import Path
from ipad_hub.chrome_bridge import build_chrome_launch_args, translate_touch_to_cdp
from ipad_hub.config import HubConfig
from ipad_hub.server import create_https_hub_app


def test_build_chrome_launch_args_uses_isolated_profile_and_retina_viewport(tmp_path: Path):
    args = build_chrome_launch_args("/usr/bin/google-chrome", 9222, tmp_path / "profile")
    assert "--headless=new" in args
    assert "--remote-debugging-port=9222" in args
    assert "--window-size=1024,768" in args
    assert any(a.startswith("--user-data-dir=") for a in args)


def test_translate_touch_to_cdp_maps_tap_scroll_and_text():
    tap_cmds = translate_touch_to_cdp({"action": "tap", "x": 320, "y": 240})
    assert [c["method"] for c in tap_cmds] == ["Input.dispatchMouseEvent", "Input.dispatchMouseEvent"]
    assert tap_cmds[0]["params"]["type"] == "mousePressed"
    assert tap_cmds[1]["params"]["type"] == "mouseReleased"

    scroll_cmds = translate_touch_to_cdp({"action": "scroll", "x": 500, "y": 400, "deltaX": 0, "deltaY": -120})
    assert scroll_cmds[0]["method"] == "Input.dispatchMouseEvent"
    assert scroll_cmds[0]["params"]["type"] == "mouseWheel"

    text_cmds = translate_touch_to_cdp({"action": "text", "text": "ආයුබෝවන්"})
    assert text_cmds == [{"method": "Input.insertText", "params": {"text": "ආයුබෝවන්"}}]


async def test_chrome_and_whatsapp_routes_render_shell(aiohttp_client, tmp_path: Path):
    app = create_https_hub_app(HubConfig(host_ip="127.0.0.1", data_dir=tmp_path))
    client = await aiohttp_client(app)

    chrome_resp = await client.get("/chrome")
    assert chrome_resp.status == 200
    assert "/static/chrome.js" in await chrome_resp.text()

    wa_resp = await client.get("/whatsapp")
    assert wa_resp.status == 200
    assert "web.whatsapp.com" in await wa_resp.text()
