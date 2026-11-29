import asyncio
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


def test_main_mode_never_leaves_the_chats_page():
    from ipad_hub.chrome_bridge import pick_window

    m, p1 = {"id": "M"}, {"id": "P1"}
    assert pick_window("main", m, [p1]) is m


def test_call_mode_follows_newest_popup():
    from ipad_hub.chrome_bridge import pick_window

    m, p1, p2 = {"id": "M"}, {"id": "P1"}, {"id": "P2"}
    assert pick_window("call", m, [p1, p2]) is p2
    assert pick_window("call", m, []) is None


def test_keep_awake_targets_every_other_window():
    from ipad_hub.chrome_bridge import keep_awake_ids

    assert keep_awake_ids("P2", {"id": "M"}, [{"id": "P1"}, {"id": "P2"}]) == ["M", "P1"]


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



TARGET_INFOS = [
    {"targetId": "P", "type": "page", "openerId": "M", "url": "https://web.whatsapp.com/call", "title": "Call"},
    {"targetId": "W", "type": "service_worker", "url": "https://web.whatsapp.com/sw.js", "title": ""},
    {"targetId": "M", "type": "page", "url": "https://web.whatsapp.com/", "title": "WhatsApp"},
]


async def fake_cdp(aiohttp_server, answer_pages: bool = True, infos: list | None = None):
    from aiohttp import web

    calls = []

    async def json_list(request):
        port = request.url.port
        return web.json_response([
            {"id": "A", "type": "page", "url": "https://web.whatsapp.com/",
             "webSocketDebuggerUrl": f"ws://127.0.0.1:{port}/page/A"},
            {"id": "W", "type": "service_worker", "url": "https://web.whatsapp.com/sw.js"},
            {"id": "B", "type": "page", "url": "about:blank", "webSocketDebuggerUrl": f"ws://127.0.0.1:{port}/page/B"},
            {"id": "C", "type": "page", "url": "https://web.whatsapp.com/"},  # attached elsewhere: no debugger URL
        ])

    async def json_version(request):
        return web.json_response({"webSocketDebuggerUrl": f"ws://127.0.0.1:{request.url.port}/browser"})

    async def socket(request):
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        async for msg in ws:
            data = msg.json()
            calls.append((request.path, data["method"], data.get("params", {})))
            if request.path == "/browser" or answer_pages:
                result = {"targetInfos": TARGET_INFOS if infos is None else infos} if data["method"] == "Target.getTargets" else {}
                await ws.send_json({"id": data["id"], "result": result})
        return ws

    app = web.Application()
    app.router.add_get("/json/list", json_list)
    app.router.add_get("/json/version", json_version)
    app.router.add_get("/browser", socket)
    app.router.add_get("/page/{id}", socket)
    server = await aiohttp_server(app)
    return server, calls


async def test_restart_tab_opens_a_fresh_page_then_closes_every_old_page(aiohttp_server, tmp_path: Path):
    from ipad_hub.chrome_bridge import ChromeSessionManager

    server, calls = await fake_cdp(aiohttp_server)
    mgr = ChromeSessionManager("chrome", server.port, tmp_path)
    await mgr.restart_tab("https://web.whatsapp.com")
    assert [(m, p) for _, m, p in calls] == [
        ("Target.createTarget", {"url": "https://web.whatsapp.com"}),
        ("Target.closeTarget", {"targetId": "A"}),
        ("Target.closeTarget", {"targetId": "B"}),
        ("Target.closeTarget", {"targetId": "C"}),
    ]


async def test_page_responds_tells_a_live_page_from_a_hung_one(aiohttp_server):
    from ipad_hub.chrome_bridge import page_responds

    live, _ = await fake_cdp(aiohttp_server, answer_pages=True)
    hung, _ = await fake_cdp(aiohttp_server, answer_pages=False)
    assert await page_responds(f"ws://127.0.0.1:{live.port}/page/A", timeout=0.5) is True
    assert await page_responds(f"ws://127.0.0.1:{hung.port}/page/A", timeout=0.5) is False
    assert await page_responds("ws://127.0.0.1:1/page/A", timeout=0.5) is False


def test_hang_watch_reports_once_after_two_missed_checks_and_rearms_on_recovery():
    from ipad_hub.chrome_bridge import HangWatch

    watch = HangWatch()
    assert [watch.note(ok) for ok in (True, False, False, False, True, False, False)] == [
        False, False, True, False, False, False, True,
    ]


def test_restart_url_only_reopens_web_pages():
    from ipad_hub.chrome_bridge import restart_url

    assert restart_url("https://web.whatsapp.com") == "https://web.whatsapp.com"
    assert restart_url("http://example.com/a") == "http://example.com/a"
    assert restart_url("javascript:alert(1)") == "https://www.google.com"
    assert restart_url(None) == "https://www.google.com"


async def test_browser_pages_offer_a_restart_button_in_the_panel(aiohttp_client, tmp_path: Path):
    client = await aiohttp_client(create_https_hub_app(HubConfig(host_ip="127.0.0.1", data_dir=tmp_path)))
    for path in ("/chrome", "/whatsapp"):
        html = await (await client.get(path)).text()
        assert html.index("pullBar") < html.index("id='restartBtn'") < html.index("pullTab")


def test_view_fix_restores_the_ipad_size_when_a_window_goes_fullscreen():
    from ipad_hub.chrome_bridge import view_fix

    # Fullscreen (a call window's maximize button) snaps headless Chrome to its own 800x600 screen.
    assert view_fix({"deviceWidth": 800, "deviceHeight": 600}, [768, 1004]) == {
        "method": "Emulation.setDeviceMetricsOverride",
        "params": {"width": 768, "height": 1004, "deviceScaleFactor": 1, "mobile": False},
    }
    assert view_fix({"deviceWidth": 1024, "deviceHeight": 704}, [1024, 704]) is None
    assert view_fix({}, [1024, 704]) is None


def test_split_windows_finds_main_by_opener_not_order():
    from ipad_hub.chrome_bridge import split_windows

    main, popups = split_windows(TARGET_INFOS, 9222)
    assert main["id"] == "M" and main["webSocketDebuggerUrl"] == "ws://127.0.0.1:9222/devtools/page/M"
    assert [p["id"] for p in popups] == ["P"]
    assert split_windows([], 9222) == (None, [])


async def test_manager_windows_reads_target_infos(aiohttp_server, tmp_path: Path):
    from ipad_hub.chrome_bridge import ChromeSessionManager

    server, _ = await fake_cdp(aiohttp_server)
    main, popups = await ChromeSessionManager("chrome", server.port, tmp_path).windows()
    assert main["id"] == "M" and [p["id"] for p in popups] == ["P"]


async def test_manager_windows_keeps_its_main_page_and_opening_order(aiohttp_server, tmp_path: Path):
    from ipad_hub.chrome_bridge import ChromeSessionManager

    def page(tid, **extra):
        return {"targetId": tid, "type": "page", "url": "https://web.whatsapp.com/", "title": tid, **extra}

    infos = [page("M")]
    server, _ = await fake_cdp(aiohttp_server, infos=infos)
    mgr = ChromeSessionManager("chrome", server.port, tmp_path)
    await mgr.windows()
    infos[:] = [page("P1", openerId="M"), page("M")]
    await mgr.windows()
    # A noopener window has no openerId, and Chrome's list order is not the opening order.
    infos[:] = [page("N"), page("P1", openerId="M"), page("M")]
    main, popups = await mgr.windows()
    assert main["id"] == "M" and [p["id"] for p in popups] == ["P1", "N"]


async def test_call_mode_waits_then_follows_new_window(aiohttp_client, aiohttp_server, tmp_path: Path):
    from ipad_hub.chrome_bridge import CHROME_MGR_KEY

    server, calls = await fake_cdp(aiohttp_server)

    def window(tid):
        return {"id": tid, "title": tid, "url": "", "webSocketDebuggerUrl": f"ws://127.0.0.1:{server.port}/page/{tid}"}

    popups: list = []
    app = create_https_hub_app(HubConfig(host_ip="127.0.0.1", data_dir=tmp_path))
    mgr = app[CHROME_MGR_KEY]

    async def ensure_started():
        return window("M")["webSocketDebuggerUrl"]

    async def windows():
        return window("M"), list(popups)

    async def nothing():
        return None

    mgr.ensure_started, mgr.windows, mgr.grant_whatsapp_permissions = ensure_started, windows, nothing
    client = await aiohttp_client(app)
    ws = await client.ws_connect("/ws/chrome?window=call")
    first = await ws.receive_json(timeout=2)
    assert first == {"type": "window", "mode": "call", "showing": False, "hasPopup": False, "title": ""}
    popups.append(window("Call"))
    second = await ws.receive_json(timeout=3)
    assert second == {"type": "window", "mode": "call", "showing": True, "hasPopup": True, "title": "Call"}
    await ws.close()
    assert not any(path == "/page/M" and method == "Page.startScreencast" for path, method, _ in calls)


async def test_reopening_the_chats_tab_does_not_reload_whatsapp(aiohttp_client, aiohttp_server, tmp_path: Path):
    from ipad_hub.chrome_bridge import CHROME_MGR_KEY

    server, calls = await fake_cdp(aiohttp_server)
    main = {"id": "M", "title": "WhatsApp", "url": "https://web.whatsapp.com/",
            "webSocketDebuggerUrl": f"ws://127.0.0.1:{server.port}/page/M"}
    app = create_https_hub_app(HubConfig(host_ip="127.0.0.1", data_dir=tmp_path))
    mgr = app[CHROME_MGR_KEY]

    async def ensure_started():
        return main["webSocketDebuggerUrl"]

    async def windows():
        return main, []

    async def nothing():
        return None

    mgr.ensure_started, mgr.windows, mgr.grant_whatsapp_permissions = ensure_started, windows, nothing
    client = await aiohttp_client(app)
    ws = await client.ws_connect("/ws/chrome?initial=https%3A%2F%2Fweb.whatsapp.com")
    await ws.receive_json(timeout=2)
    for _ in range(40):
        if any(method == "Page.startScreencast" for _, method, _ in calls):
            break
        await asyncio.sleep(0.05)
    await ws.close()
    methods = [method for _, method, _ in calls]
    assert "Page.startScreencast" in methods and "Page.navigate" not in methods


async def test_whatsapp_call_page_renders_call_mode_with_media(aiohttp_client, tmp_path: Path):
    client = await aiohttp_client(create_https_hub_app(HubConfig(host_ip="127.0.0.1", data_dir=tmp_path)))
    resp = await client.get("/whatsapp/call")
    assert resp.status == 200
    html = await resp.text()
    for part in ("IPAD_CHROME_WINDOW = 'call'", "id='mediaBtn'", "id='chatsBtn'", "id='restartBtn'",
                 "/static/chrome.js", "/static/media.js"):
        assert part in html
    assert "id='urlInput'" not in html and "id='kbdProxy'" in html
    chats = await (await client.get("/whatsapp")).text()
    assert "id='winBtn'" in chats and "Open call" in chats
    assert "chatsBtn" not in chats and "IPAD_CHROME_WINDOW = 'main'" in chats
    assert "New window" in await (await client.get("/chrome")).text()
