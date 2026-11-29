"""Google Chrome 158 DevTools Protocol (CDP) screencast & touch bridge."""

from __future__ import annotations

import asyncio
import base64
import json
import time
from pathlib import Path
from typing import Any
import aiohttp
from aiohttp import WSMsgType, web

from ipad_hub.config import HubConfig
from ipad_hub.media_devices import chrome_media_env, prefer_virtual_camera
from ipad_hub.pages import page_head, pull_bar

CHROME_MGR_KEY = web.AppKey("chrome_manager", "ChromeSessionManager")
DEFAULT_VIEWPORT = (1024, 768)
DESKTOP_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36"
)


def build_chrome_launch_args(
    chrome_binary: str, cdp_port: int, user_data_dir: Path
) -> list[str]:
    """Return CLI arguments for an isolated 1024x768 Chrome session."""
    return [
        chrome_binary,
        "--headless=new",
        f"--remote-debugging-port={cdp_port}",
        "--remote-allow-origins=*",
        "--window-size=1024,768",
        f"--user-data-dir={user_data_dir}",
        f"--user-agent={DESKTOP_UA}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-dev-shm-usage",
        # Keep WhatsApp's main page running while its call window is in front; a frozen main page
        # leaves the call window blank.
        "--disable-renderer-backgrounding",
        "--disable-background-timer-throttling",
        "--disable-backgrounding-occluded-windows",
        "--disable-features=IntensiveWakeUpThrottling,CalculateNativeWinOcclusion",
        "--use-fake-ui-for-media-stream",
        "--autoplay-policy=no-user-gesture-required",
        "https://www.google.com",
    ]


def clamp_viewport(width: Any, height: Any) -> tuple[int, int]:
    """Keep the iPad's requested page size inside what the remote Chrome renders well."""
    try:
        w, h = int(width), int(height)
    except (TypeError, ValueError):
        return DEFAULT_VIEWPORT
    return max(320, min(1366, w)), max(240, min(1366, h))


def metrics_override(width: int, height: int) -> dict[str, Any]:
    return {
        "method": "Emulation.setDeviceMetricsOverride",
        "params": {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False},
    }


def view_fix(metadata: dict[str, Any], view: list[int]) -> dict[str, Any] | None:
    """Going fullscreen (a call window's maximize button) drops the emulated iPad size and snaps headless
    Chrome to its own 800x600 screen; the screencast frame's size shows it, so re-apply the iPad's."""
    size = [metadata.get("deviceWidth"), metadata.get("deviceHeight")]
    if None in size or size == list(view):
        return None
    return metrics_override(*view)


def translate_touch_to_cdp(event: dict[str, Any]) -> list[dict[str, Any]]:
    """Map touch/scroll/keyboard UI events from iPad Safari into CDP commands."""
    action = event.get("action")
    x = int(event.get("x", 0))
    y = int(event.get("y", 0))

    if action == "tap":
        return [
            {
                "method": "Input.dispatchMouseEvent",
                "params": {
                    "type": "mousePressed",
                    "x": x,
                    "y": y,
                    "button": "left",
                    "clickCount": 1,
                },
            },
            {
                "method": "Input.dispatchMouseEvent",
                "params": {
                    "type": "mouseReleased",
                    "x": x,
                    "y": y,
                    "button": "left",
                    "clickCount": 1,
                },
            },
        ]

    if action == "scroll":
        return [
            {
                "method": "Input.dispatchMouseEvent",
                "params": {
                    "type": "mouseWheel",
                    "x": x,
                    "y": y,
                    "deltaX": int(event.get("deltaX", 0)),
                    "deltaY": int(event.get("deltaY", 0)),
                },
            }
        ]

    if action == "text":
        txt = str(event.get("text", ""))
        return [{"method": "Input.insertText", "params": {"text": txt}}] if txt else []

    if action == "key":
        key_name = str(event.get("key", "Enter"))
        vk_map = {"Enter": 13, "Backspace": 8, "Tab": 9, "Escape": 27}
        vk = vk_map.get(key_name, 13)
        return [
            {
                "method": "Input.dispatchKeyEvent",
                "params": {
                    "type": "rawKeyDown",
                    "key": key_name,
                    "code": key_name,
                    "windowsVirtualKeyCode": vk,
                    "nativeVirtualKeyCode": vk,
                },
            },
            {
                "method": "Input.dispatchKeyEvent",
                "params": {
                    "type": "keyUp",
                    "key": key_name,
                    "code": key_name,
                    "windowsVirtualKeyCode": vk,
                    "nativeVirtualKeyCode": vk,
                },
            },
        ]

    if action == "navigate":
        url = str(event.get("url", "")).strip()
        if url and "://" not in url:
            url = "https://" + url
        return [{"method": "Page.navigate", "params": {"url": url}}] if url else []

    return []


WHATSAPP_ORIGIN = "https://web.whatsapp.com"
WHATSAPP_PERMISSIONS = ["notifications", "audioCapture", "videoCapture"]
NOTIFY_BINDING = "ipadHubNotify"
NOTIFY_HOOK_JS = (
    "(function(){if(window.__ipadHubHook||!window.Notification){return;}window.__ipadHubHook=1;"
    "var N=window.Notification;"
    "function H(t,o){try{window.ipadHubNotify(JSON.stringify({title:String(t),"
    "body:o&&o.body?String(o.body):''}));}catch(e){}return new N(t,o);}"
    "H.prototype=N.prototype;"
    "H.requestPermission=function(cb){if(cb){cb('granted');}return Promise.resolve('granted');};"
    "Object.defineProperty(H,'permission',{get:function(){return 'granted';}});"
    "window.Notification=H;})();"
)
CALL_WORDS = ("call", "calling", "ringing")
RESTART_FALLBACK_URL = "https://www.google.com"
HANG_CHECK_SECONDS = 5.0


WINDOW_TYPES = ("page",)


def split_windows(targets: list[dict[str, Any]], port: int) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Split Target.getTargets into the main page (the first one opened by nobody) and every other window."""
    main: dict[str, Any] | None = None
    popups: list[dict[str, Any]] = []
    for info in targets:
        if info.get("type") not in WINDOW_TYPES:
            continue
        window = {
            "id": info["targetId"],
            "title": info.get("title", ""),
            "url": info.get("url", ""),
            "webSocketDebuggerUrl": f"ws://127.0.0.1:{port}/devtools/page/{info['targetId']}",
        }
        if main is None and not info.get("openerId"):
            main = window
        else:
            popups.append(window)
    return main, popups


def restart_url(url: Any) -> str:
    """The page a restarted tab opens: the iPad's current web page, never a script or local URL."""
    text = str(url or "")
    return text if text.startswith(("https://", "http://")) else RESTART_FALLBACK_URL


async def page_responds(ws_url: str, timeout: float = 4.0) -> bool:
    """True when the page's own thread can still run a trivial script; a hung page never answers."""
    try:
        async with aiohttp.ClientSession() as session:
            async with asyncio.timeout(timeout):
                async with session.ws_connect(ws_url) as page:
                    await page.send_json({"id": 1, "method": "Runtime.evaluate", "params": {"expression": "1"}})
                    async for msg in page:
                        if msg.type == WSMsgType.TEXT and json.loads(msg.data).get("id") == 1:
                            return True
    except Exception:
        return False
    return False


class HangWatch:
    """Report a hung page once, after two missed checks in a row, and again only after it has recovered."""

    def __init__(self) -> None:
        self.misses = 0

    def note(self, ok: bool) -> bool:
        self.misses = 0 if ok else self.misses + 1
        return self.misses == 2


class FrameGate:
    """Keep at most one frame in flight to the iPad and only the newest one waiting, so delay never piles up."""

    def __init__(self, stall_timeout: float = 1.0) -> None:
        self.stall_timeout = stall_timeout
        self.pending: bytes | None = None
        self.sent_at: float | None = None
        self._stale = False
        self._skipped = False

    def offer(self, frame: bytes, now: float) -> bytes | None:
        if self.sent_at is None or now - self.sent_at > self.stall_timeout:
            # After a stall the old frame's ack may still arrive; ignore it once. If the last ignored ack was
            # followed by another stall, that ack was never coming, so do not ignore the next one.
            self._stale = self.sent_at is not None and not self._skipped
            self._skipped = False
            self.sent_at = now
            self.pending = None
            return frame
        self.pending = frame
        return None

    def ack(self, now: float) -> bytes | None:
        self._skipped = self._stale
        if self._stale:
            self._stale = False
            return None
        frame, self.pending = self.pending, None
        self.sent_at = now if frame is not None else None
        return frame


def pick_window(
    mode: str, main: dict[str, Any] | None, popups: list[dict[str, Any]]
) -> dict[str, Any] | None:
    """The chats socket always shows the main page; the call socket shows the newest other window."""
    if mode != "call":
        return main
    return popups[-1] if popups else None


def keep_awake_ids(shown_id: str, main: dict[str, Any] | None, popups: list[dict[str, Any]]) -> list[str]:
    return [w["id"] for w in ([main] if main else []) + popups if w["id"] != shown_id]


def notification_event(params: dict[str, Any]) -> dict[str, Any] | None:
    """Turn a hooked WhatsApp notification into a banner event for the iPad."""
    if params.get("name") != NOTIFY_BINDING:
        return None
    try:
        data = json.loads(params.get("payload", ""))
    except ValueError:
        return None
    title = str(data.get("title", ""))
    body = str(data.get("body", ""))
    text = f"{title} {body}".lower()
    return {"type": "notify", "title": title, "body": body, "call": any(w in text for w in CALL_WORDS)}


class ChromeSessionManager:
    """Lifecycle manager for the shared Chrome headless process."""

    def __init__(self, chrome_binary: str, cdp_port: int, user_data_dir: Path) -> None:
        self.chrome_binary = chrome_binary
        self.cdp_port = cdp_port
        self.user_data_dir = user_data_dir
        self._proc: asyncio.subprocess.Process | None = None
        self._lock = asyncio.Lock()
        self._main_id = ""
        self._opened: list[str] = []

    async def ensure_started(self) -> str:
        """Start Chrome if needed and return the first page target WebSocket URL."""
        async with self._lock:
            if self._proc is None or self._proc.returncode is not None:
                self.user_data_dir.mkdir(parents=True, exist_ok=True)
                prefer_virtual_camera(self.user_data_dir)
                args = build_chrome_launch_args(
                    self.chrome_binary, self.cdp_port, self.user_data_dir
                )
                self._proc = await asyncio.create_subprocess_exec(
                    *args,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                    env=chrome_media_env(),
                )

            for _ in range(40):
                main, _popups = await self.windows()
                if main:
                    return str(main["webSocketDebuggerUrl"])
                await asyncio.sleep(0.15)
            raise RuntimeError("Timed out waiting for Chrome DevTools target")

    async def windows(self) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
        """The main page and the other windows in opening order, as Chrome has them now."""
        try:
            async with aiohttp.ClientSession() as session:
                base = f"http://127.0.0.1:{self.cdp_port}"
                async with session.get(f"{base}/json/version", timeout=2.0) as resp:
                    browser_ws = (await resp.json())["webSocketDebuggerUrl"]
                async with asyncio.timeout(3.0):
                    async with session.ws_connect(browser_ws, max_msg_size=16 * 1024 * 1024) as bws:
                        await bws.send_json({"id": 1, "method": "Target.getTargets"})
                        reply = await bws.receive_json()
            main, popups = split_windows(reply["result"]["targetInfos"], self.cdp_port)
        except Exception:
            return None, []
        # Keep the page already known as main, and list the rest oldest first: a window opened with
        # noopener has no openerId, and Chrome promises no order.
        found = ([main] if main else []) + popups
        by_id = {w["id"]: w for w in found}
        if self._main_id not in by_id:
            self._main_id = main["id"] if main else ""
        others = [w["id"] for w in found if w["id"] != self._main_id]
        self._opened = [i for i in self._opened if i in others] + [i for i in others if i not in self._opened]
        return by_id.get(self._main_id), [by_id[i] for i in self._opened]

    async def grant_whatsapp_permissions(self) -> None:
        """Real notification permission, so WhatsApp stops asking and sends call/message notifications."""
        base = f"http://127.0.0.1:{self.cdp_port}"
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(f"{base}/json/version", timeout=2.0) as resp:
                    browser_ws = (await resp.json())["webSocketDebuggerUrl"]
                async with session.ws_connect(browser_ws) as bws:
                    await bws.send_json(
                        {
                            "id": 1,
                            "method": "Browser.grantPermissions",
                            "params": {"origin": WHATSAPP_ORIGIN, "permissions": WHATSAPP_PERMISSIONS},
                        }
                    )
                    await bws.receive(timeout=2.0)
        except Exception:
            pass

    async def restart_tab(self, url: str) -> None:
        """Replace every page with a fresh one at url. Chrome's browser side does this even when a page is hung."""
        base = f"http://127.0.0.1:{self.cdp_port}"
        async with aiohttp.ClientSession() as session:
            # Every page target: Chrome leaves out the debugger URL of a page someone is attached to.
            async with session.get(f"{base}/json/list", timeout=2.0) as resp:
                pages = [t for t in await resp.json() if t.get("type") == "page"]
            async with session.get(f"{base}/json/version", timeout=2.0) as resp:
                browser_ws = (await resp.json())["webSocketDebuggerUrl"]
            async with session.ws_connect(browser_ws) as bws:
                calls = [("Target.createTarget", {"url": url})]
                calls += [("Target.closeTarget", {"targetId": p["id"]}) for p in pages]
                for msg_id, (method, params) in enumerate(calls, 1):
                    await bws.send_json({"id": msg_id, "method": method, "params": params})
                    async with asyncio.timeout(5.0):
                        async for msg in bws:
                            if msg.type == WSMsgType.TEXT and json.loads(msg.data).get("id") == msg_id:
                                break

    async def stop(self) -> None:
        if self._proc and self._proc.returncode is None:
            self._proc.terminate()
            try:
                await asyncio.wait_for(self._proc.wait(), timeout=3.0)
            except TimeoutError:
                self._proc.kill()
        self._proc = None


def _chrome_shell_html(initial_url: str, title: str, with_media: bool = False, window_mode: str = "main") -> str:
    media_controls = (
        "<div class='ipad-topbar'>"
        "<button class='ipad-btn ipad-btn-success' id='mediaBtn' type='button'>Start iPad audio</button>"
        "<div class='ipad-group'>"
        "<button class='ipad-btn ipad-btn-secondary' id='micBtn' type='button'>Mute</button>"
        "<button class='ipad-btn ipad-btn-secondary' id='camBtn' type='button'>Camera off</button>"
        "</div><div class='ipad-group'>"
        "<button class='ipad-btn ipad-btn-secondary' id='flipBtn' type='button'>Camera: Front</button>"
        "<button class='ipad-btn ipad-btn-secondary' id='sizeBtn' type='button'>Size: Small</button>"
        "</div><div class='ipad-group'>"
        "<button class='ipad-btn ipad-btn-secondary ipad-btn-icon' id='volDownBtn' type='button' "
        "aria-label='Volume down'>&minus;</button>"
        "<span id='volLabel' class='ipad-meter'></span>"
        "<button class='ipad-btn ipad-btn-secondary ipad-btn-icon' id='volUpBtn' type='button' "
        "aria-label='Volume up'>+</button>"
        "</div>"
        "<span id='mediaStatus' class='ipad-status' role='status'></span>"
        "</div>"
    ) if with_media else ""
    media_audio = "<audio id='callAudio' autoplay playsinline></audio>" if with_media else ""
    media_script = "<script src='/static/camera.js'></script><script src='/static/media.js'></script>" if with_media else ""
    restart = "<button class='ipad-btn ipad-btn-danger' id='restartBtn' type='button' data-pull-close>Restart</button>"
    hub = "<a class='ipad-btn ipad-btn-secondary' href='/'>&#8249; Hub</a>"
    if window_mode == "call":
        controls = (
            "<div class='ipad-topbar'>" + hub +
            "<button class='ipad-btn' id='chatsBtn' type='button'>Back to chats</button>" + restart + "</div>"
        )
    else:
        window_label = "Open call" if with_media else "New window"
        controls = (
            "<div class='ipad-topbar'>"
            "<div class='ipad-group'>" + hub +
            "<button class='ipad-btn ipad-btn-secondary ipad-btn-icon' id='backBtn' type='button' "
            "aria-label='Back'>&larr;</button>"
            "</div>"
            "<input id='urlInput' class='ipad-input ipad-fill' type='text' autocomplete='off' "
            "autocorrect='off' autocapitalize='off' spellcheck='false' placeholder='Enter URL or search'>"
            "<div class='ipad-group'>"
            "<button class='ipad-btn' id='goBtn' type='button' data-pull-close>Go</button>"
            "<button class='ipad-btn ipad-btn-secondary' id='waBtn' type='button' data-pull-close>WhatsApp</button>"
            "<button class='ipad-btn ipad-btn-secondary' id='kbdBtn' type='button' data-pull-close>Keyboard</button>"
            + restart +
            "<button class='ipad-btn ipad-btn-success' id='winBtn' type='button' style='display:none'>"
            f"{window_label}</button>"
            "</div></div>"
        )
    return (
        page_head(title, zoomable=False, body_class="ipad-app")
        + pull_bar("Browser controls", controls, media_controls)
        + media_audio
        + "<div class='ipad-stage ipad-stage-center' id='chromeStage'>"
        "<canvas id='chromeCanvas' class='ipad-canvas' width='1024' height='768'></canvas>"
        "<input id='kbdProxy' class='ipad-offscreen' autocomplete='off' autocorrect='off' autocapitalize='off'>"
        "</div>"
        f"<script>window.IPAD_CHROME_INITIAL = {initial_url!r}; window.IPAD_CHROME_WINDOW = {window_mode!r};</script>"
        "<script src='/static/chrome.js'></script>"
        f"{media_script}"
        "</body></html>"
    )


def register_chrome_routes(app: web.Application, config: HubConfig) -> None:
    """Mount /chrome, /whatsapp, and /ws/chrome routes."""
    mgr = ChromeSessionManager(
        config.chrome_binary,
        config.cdp_port,
        config.data_dir / "chrome-profile",
    )
    app[CHROME_MGR_KEY] = mgr

    async def _cleanup(_app: web.Application) -> None:
        await mgr.stop()

    app.on_cleanup.append(_cleanup)

    async def handle_chrome(request: web.Request) -> web.Response:
        initial = request.query.get("initial", "")
        return web.Response(text=_chrome_shell_html(initial, "Chrome Hub"), content_type="text/html")

    async def handle_whatsapp(_request: web.Request) -> web.Response:
        return web.Response(
            text=_chrome_shell_html("https://web.whatsapp.com", "WhatsApp Web", with_media=True),
            content_type="text/html",
        )

    async def handle_whatsapp_call(_request: web.Request) -> web.Response:
        return web.Response(
            text=_chrome_shell_html("", "WhatsApp Call", with_media=True, window_mode="call"),
            content_type="text/html",
        )

    async def handle_ws_chrome(request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=25.0, max_msg_size=8 * 1024 * 1024)
        await ws.prepare(request)

        try:
            await mgr.ensure_started()
        except Exception as exc:
            await ws.send_json({"type": "error", "message": str(exc)})
            await ws.close()
            return ws

        await mgr.grant_whatsapp_permissions()
        mode = "call" if request.query.get("window") == "call" else "main"
        initial = request.query.get("initial", "")
        current: dict[str, Any] = {"cdp": None}
        view = list(DEFAULT_VIEWPORT)
        gate = FrameGate()

        async def send_frame(frame: bytes | None) -> None:
            if frame is not None and not ws.closed:
                await ws.send_bytes(frame, compress=0)
        msg_id = 0

        def next_id() -> int:
            nonlocal msg_id
            msg_id += 1
            return msg_id

        async def send_cmd(cdp_ws: aiohttp.ClientWebSocketResponse, method: str, params: dict | None = None) -> None:
            await cdp_ws.send_json({"id": next_id(), "method": method, "params": params or {}})

        async def apply_view(cdp_ws: aiohttp.ClientWebSocketResponse) -> None:
            # The remote page takes the iPad stage's size, so it reflows on rotation and draws 1:1.
            width, height = view
            fix = metrics_override(width, height)
            await send_cmd(cdp_ws, fix["method"], fix["params"])
            await send_cmd(
                cdp_ws,
                "Page.startScreencast",
                {"format": "jpeg", "quality": 62, "maxWidth": width, "maxHeight": height, "everyNthFrame": 1},
            )

        async def ipad_to_cdp() -> None:
            async for imsg in ws:
                if imsg.type != WSMsgType.TEXT:
                    continue
                ev = json.loads(imsg.data)
                cdp_ws = current["cdp"]
                if ev.get("action") == "restartTab":
                    await mgr.restart_tab(restart_url(ev.get("url")))
                    if not ws.closed:
                        await ws.send_json({"type": "restarted"})
                        await ws.close()
                    return
                if ev.get("action") == "viewport":
                    view[:] = clamp_viewport(ev.get("width"), ev.get("height"))
                    if cdp_ws is not None and not cdp_ws.closed:
                        await send_cmd(cdp_ws, "Page.stopScreencast")
                        await apply_view(cdp_ws)
                    continue
                if cdp_ws is None or cdp_ws.closed:
                    continue
                if ev.get("action") == "frameAck":
                    await send_frame(gate.ack(time.monotonic()))
                    continue
                if ev.get("action") == "back":
                    await send_cmd(cdp_ws, "Runtime.evaluate", {"expression": "history.back()"})
                    continue
                for cmd in translate_touch_to_cdp(ev):
                    cmd["id"] = next_id()
                    await cdp_ws.send_json(cmd)

        async def cdp_to_ipad(cdp_ws: aiohttp.ClientWebSocketResponse) -> None:
            async for cmsg in cdp_ws:
                if cmsg.type != WSMsgType.TEXT:
                    continue
                payload = json.loads(cmsg.data)
                method = payload.get("method")
                if method == "Page.screencastFrame":
                    params = payload["params"]
                    await send_cmd(cdp_ws, "Page.screencastFrameAck", {"sessionId": params["sessionId"]})
                    fix = view_fix(params.get("metadata", {}), view)
                    if fix:
                        await send_cmd(cdp_ws, fix["method"], fix["params"])
                    await send_frame(gate.offer(base64.b64decode(params["data"]), time.monotonic()))
                elif method == "Page.frameNavigated":
                    frame = payload.get("params", {}).get("frame", {})
                    if not frame.get("parentId") and not ws.closed:
                        await ws.send_json({"type": "url", "url": frame.get("url", "")})
                elif method == "Runtime.bindingCalled" and not ws.closed:
                    event = notification_event(payload.get("params", {}))
                    if event:
                        await ws.send_json(event)

        announced: tuple[str, bool] | None = None

        async def announce(target: dict[str, Any] | None, popups: list[dict[str, Any]]) -> None:
            nonlocal announced
            state = (target["id"] if target else "", bool(popups))
            if state == announced or ws.closed:
                return
            announced = state
            await ws.send_json(
                {
                    "type": "window",
                    "mode": mode,
                    "showing": target is not None,
                    "hasPopup": bool(popups),
                    "title": target.get("title", "") if target else "",
                }
            )

        async def watch_windows(target_id: str) -> None:
            """Return when this socket should show another window. Meanwhile keep the windows it does not
            show awake: WhatsApp's main page drives the call window, and a frozen page leaves it blank."""
            awake: dict[str, aiohttp.ClientWebSocketResponse] = {}
            async with aiohttp.ClientSession() as keep_session:
                try:
                    woken_at = 0.0
                    while True:
                        main, popups = await mgr.windows()
                        target = pick_window(mode, main, popups)
                        await announce(target, popups)
                        if target is None or target["id"] != target_id:
                            return
                        if time.monotonic() - woken_at >= 2.0:
                            woken_at = time.monotonic()
                            others = keep_awake_ids(target_id, main, popups)
                            for window in ([main] if main else []) + popups:
                                wid = window["id"]
                                if wid not in others:
                                    continue
                                try:
                                    if wid not in awake or awake[wid].closed:
                                        awake[wid] = await keep_session.ws_connect(
                                            window["webSocketDebuggerUrl"], max_msg_size=16 * 1024 * 1024
                                        )
                                        await send_cmd(
                                            awake[wid], "Emulation.setFocusEmulationEnabled", {"enabled": True}
                                        )
                                    await send_cmd(awake[wid], "Page.setWebLifecycleState", {"state": "active"})
                                except (aiohttp.ClientError, ConnectionError):
                                    awake.pop(wid, None)
                        await asyncio.sleep(0.5)
                finally:
                    for sock in awake.values():
                        await sock.close()

        async def watch_hang(page_ws_url: str) -> None:
            watch = HangWatch()
            while not ws.closed:
                await asyncio.sleep(HANG_CHECK_SECONDS)
                if watch.note(await page_responds(page_ws_url)) and not ws.closed:
                    await ws.send_json({"type": "hung"})

        async def show(session: aiohttp.ClientSession, target: dict[str, Any]) -> None:
            nonlocal initial
            async with session.ws_connect(target["webSocketDebuggerUrl"], max_msg_size=16 * 1024 * 1024) as cdp_ws:
                await send_cmd(cdp_ws, "Page.enable")
                await send_cmd(cdp_ws, "Emulation.setFocusEmulationEnabled", {"enabled": True})
                if mode == "main":
                    await send_cmd(cdp_ws, "Runtime.enable")
                    await send_cmd(cdp_ws, "Runtime.addBinding", {"name": NOTIFY_BINDING})
                    await send_cmd(cdp_ws, "Page.addScriptToEvaluateOnNewDocument", {"source": NOTIFY_HOOK_JS})
                    await send_cmd(cdp_ws, "Runtime.evaluate", {"expression": NOTIFY_HOOK_JS})
                    # Reloading a page already there would end a call in progress.
                    if initial and not target.get("url", "").startswith(initial):
                        await send_cmd(cdp_ws, "Page.navigate", {"url": initial})
                    initial = ""
                await apply_view(cdp_ws)
                current["cdp"] = cdp_ws
                relay = asyncio.create_task(cdp_to_ipad(cdp_ws))
                watcher = asyncio.create_task(watch_windows(target["id"]))
                hang = asyncio.create_task(watch_hang(target["webSocketDebuggerUrl"]))
                try:
                    await asyncio.wait({reader, relay, watcher}, return_when=asyncio.FIRST_COMPLETED)
                finally:
                    current["cdp"] = None
                    relay.cancel()
                    watcher.cancel()
                    hang.cancel()

        reader = asyncio.create_task(ipad_to_cdp())
        try:
            async with aiohttp.ClientSession() as session:
                while not reader.done():
                    main, popups = await mgr.windows()
                    target = pick_window(mode, main, popups)
                    if target is None and mode == "main":
                        break
                    await announce(target, popups)
                    if target is not None:
                        try:
                            await show(session, target)
                            continue
                        except aiohttp.ClientError:
                            pass  # the window closed between listing it and attaching
                    await asyncio.wait({reader}, timeout=0.5)
        finally:
            reader.cancel()

        return ws

    app.router.add_get("/chrome", handle_chrome)
    app.router.add_get("/whatsapp", handle_whatsapp)
    app.router.add_get("/whatsapp/call", handle_whatsapp_call)
    app.router.add_get("/ws/chrome", handle_ws_chrome)
