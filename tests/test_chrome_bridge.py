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
    chrome_html = await chrome_resp.text()
    assert "/static/chrome.js" in chrome_html
    assert "pullBar" in chrome_html and "mediaBtn" not in chrome_html

    wa_resp = await client.get("/whatsapp")
    assert wa_resp.status == 200
    wa_html = await wa_resp.text()
    assert "web.whatsapp.com" in wa_html
    assert "id='pullBar'" in wa_html
    assert wa_html.index("pullBar") < wa_html.index("mediaBtn") < wa_html.index("chromeStage")
    assert wa_html.index("callAudio") > wa_html.index("pullTab")


def test_window_picker_follows_new_windows_ignores_old_and_can_pin_main():
    from ipad_hub.chrome_bridge import WindowPicker

    main = {"id": "M"}
    stale = {"id": "S"}
    call1 = {"id": "C1"}
    call2 = {"id": "C2"}
    picker = WindowPicker("M", ["M", "S"])
    assert picker.choose([stale, main]) is main
    assert picker.choose([call1, stale, main]) is call1
    assert picker.choose([main, call1, call2, stale]) is call2
    assert picker.choose([call1, main]) is call1
    picker.prefer_main = True
    assert picker.choose([call1, main]) is main
    assert picker.has_popup([call1, main]) is True
    assert WindowPicker("M", ["M"]).choose([]) is None


def test_notification_event_flags_calls():
    import json

    from ipad_hub.chrome_bridge import NOTIFY_BINDING, notification_event

    call = notification_event(
        {"name": NOTIFY_BINDING, "payload": json.dumps({"title": "Amma", "body": "Incoming video call"})}
    )
    assert call == {"type": "notify", "title": "Amma", "body": "Incoming video call", "call": True}
    msg = notification_event({"name": NOTIFY_BINDING, "payload": json.dumps({"title": "Amma", "body": "Hi"})})
    assert msg["call"] is False
    assert notification_event({"name": "other", "payload": "{}"}) is None


def test_frame_gate_keeps_one_in_flight_and_only_newest_pending():
    from ipad_hub.chrome_bridge import FrameGate

    gate = FrameGate(stall_timeout=1.0)
    assert gate.offer(b"f1", now=0.0) == b"f1"
    assert gate.offer(b"f2", now=0.1) is None
    assert gate.offer(b"f3", now=0.2) is None
    assert gate.ack(now=0.3) == b"f3"
    assert gate.ack(now=0.4) is None
    assert gate.offer(b"f4", now=0.5) == b"f4"
    assert gate.offer(b"f5", now=2.0) == b"f5"


def test_frame_gate_ignores_the_late_ack_of_a_stalled_frame():
    from ipad_hub.chrome_bridge import FrameGate

    gate = FrameGate(stall_timeout=1.0)
    assert gate.offer(b"f1", now=0.0) == b"f1"
    assert gate.offer(b"f2", now=1.5) == b"f2"
    assert gate.offer(b"f3", now=1.6) is None
    assert gate.ack(now=1.7) is None  # late ack of f1: f2 is still in flight
    assert gate.ack(now=1.8) == b"f3"


def test_frame_gate_recovers_when_a_stalled_ack_never_arrives():
    from ipad_hub.chrome_bridge import FrameGate

    gate = FrameGate(stall_timeout=1.0)
    gate.offer(b"f1", now=0.0)
    gate.offer(b"f2", now=1.5)
    assert gate.ack(now=1.6) is None  # f1's ack was lost, this one is f2's
    assert gate.offer(b"f3", now=3.0) == b"f3"
    assert gate.offer(b"f4", now=3.1) is None
    assert gate.ack(now=3.2) == b"f4"
