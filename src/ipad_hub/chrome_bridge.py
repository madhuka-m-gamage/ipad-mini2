"""Google Chrome 158 DevTools Protocol (CDP) screencast & touch bridge."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any
import aiohttp
from aiohttp import WSMsgType, web

from ipad_hub.config import HubConfig
from ipad_hub.media_devices import chrome_media_env, prefer_virtual_camera

CHROME_MGR_KEY = web.AppKey("chrome_manager", "ChromeSessionManager")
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
        "--use-fake-ui-for-media-stream",
        "--autoplay-policy=no-user-gesture-required",
        "https://www.google.com",
    ]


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


class ChromeSessionManager:
    """Lifecycle manager for the shared Chrome headless process."""

    def __init__(self, chrome_binary: str, cdp_port: int, user_data_dir: Path) -> None:
        self.chrome_binary = chrome_binary
        self.cdp_port = cdp_port
        self.user_data_dir = user_data_dir
        self._proc: asyncio.subprocess.Process | None = None
        self._lock = asyncio.Lock()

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

            base = f"http://127.0.0.1:{self.cdp_port}"
            async with aiohttp.ClientSession() as session:
                for _ in range(40):
                    try:
                        async with session.get(f"{base}/json/list", timeout=1.0) as resp:
                            targets = await resp.json()
                            for tgt in targets:
                                if tgt.get("type") == "page" and tgt.get("webSocketDebuggerUrl"):
                                    return str(tgt["webSocketDebuggerUrl"])
                    except Exception:
                        await asyncio.sleep(0.15)
            raise RuntimeError("Timed out waiting for Chrome DevTools target")

    async def stop(self) -> None:
        if self._proc and self._proc.returncode is None:
            self._proc.terminate()
            try:
                await asyncio.wait_for(self._proc.wait(), timeout=3.0)
            except TimeoutError:
                self._proc.kill()
        self._proc = None


def _chrome_shell_html(initial_url: str, title: str, with_media: bool = False) -> str:
    media_controls = (
        "<button class='ipad-btn' id='mediaBtn' type='button'>Start iPad audio</button> "
        "<button class='ipad-btn ipad-btn-secondary' id='micBtn' type='button'>Mute</button> "
        "<button class='ipad-btn ipad-btn-secondary' id='camBtn' type='button'>Camera off</button> "
        "<button class='ipad-btn ipad-btn-secondary' id='flipBtn' type='button'>Flip</button> "
        "<span id='mediaStatus' style='font-size:13px'></span>"
        "<audio id='callAudio' autoplay playsinline></audio>"
    ) if with_media else ""
    media_script = "<script src='/static/media.js'></script>" if with_media else ""
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no'>"
        "<meta name='apple-mobile-web-app-capable' content='yes'>"
        "<link rel='stylesheet' href='/static/hub.css'>"
        f"<title>{title}</title></head><body>"
        "<div class='ipad-topbar'>"
        "<a class='ipad-btn ipad-btn-secondary' href='/'>Hub</a>"
        "<button class='ipad-btn ipad-btn-secondary' id='backBtn' type='button'>&larr;</button>"
        "<input id='urlInput' class='ipad-input' style='flex:1;margin:0 8px' placeholder='Enter URL or search...'>"
        "<button class='ipad-btn' id='goBtn' type='button'>Go</button> "
        "<button class='ipad-btn ipad-btn-secondary' id='waBtn' type='button'>WhatsApp</button> "
        "<button class='ipad-btn ipad-btn-secondary' id='kbdBtn' type='button'>Keyboard</button>"
        "</div>"
        + (f"<div class='ipad-topbar'>{media_controls}</div>" if with_media else "")
        + "<div class='ipad-stage'>"
        "<canvas id='chromeCanvas' class='ipad-canvas' width='1024' height='768'></canvas>"
        "<input id='kbdProxy' autocomplete='off' autocapitalize='off' "
        "style='position:fixed;left:-9999px;top:0;opacity:0'>"
        "</div>"
        f"<script>window.IPAD_CHROME_INITIAL = {initial_url!r};</script>"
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

    async def handle_ws_chrome(request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=25.0, max_msg_size=8 * 1024 * 1024)
        await ws.prepare(request)

        try:
            cdp_ws_url = await mgr.ensure_started()
        except Exception as exc:
            await ws.send_json({"type": "error", "message": str(exc)})
            await ws.close()
            return ws

        msg_id = 0

        def next_id() -> int:
            nonlocal msg_id
            msg_id += 1
            return msg_id

        async with aiohttp.ClientSession() as session:
            async with session.ws_connect(cdp_ws_url, max_msg_size=16 * 1024 * 1024) as cdp_ws:
                await cdp_ws.send_json({"id": next_id(), "method": "Page.enable"})
                await cdp_ws.send_json(
                    {
                        "id": next_id(),
                        "method": "Emulation.setDeviceMetricsOverride",
                        "params": {
                            "width": 1024,
                            "height": 768,
                            "deviceScaleFactor": 1,
                            "mobile": False,
                        },
                    }
                )
                initial = request.query.get("initial", "")
                if initial:
                    await cdp_ws.send_json(
                        {"id": next_id(), "method": "Page.navigate", "params": {"url": initial}}
                    )
                await cdp_ws.send_json(
                    {
                        "id": next_id(),
                        "method": "Page.startScreencast",
                        "params": {
                            "format": "jpeg",
                            "quality": 74,
                            "maxWidth": 1024,
                            "maxHeight": 768,
                            "everyNthFrame": 1,
                        },
                    }
                )

                async def cdp_to_ipad() -> None:
                    async for cmsg in cdp_ws:
                        if cmsg.type != WSMsgType.TEXT:
                            continue
                        payload = json.loads(cmsg.data)
                        method = payload.get("method")
                        if method == "Page.screencastFrame":
                            params = payload["params"]
                            await cdp_ws.send_json(
                                {
                                    "id": next_id(),
                                    "method": "Page.screencastFrameAck",
                                    "params": {"sessionId": params["sessionId"]},
                                }
                            )
                            if not ws.closed:
                                await ws.send_json({"type": "frame", "data": params["data"]})
                        elif method == "Page.frameNavigated":
                            frame = payload.get("params", {}).get("frame", {})
                            if not frame.get("parentId") and not ws.closed:
                                await ws.send_json({"type": "url", "url": frame.get("url", "")})

                relay_task = asyncio.create_task(cdp_to_ipad())
                try:
                    async for imsg in ws:
                        if imsg.type != WSMsgType.TEXT:
                            continue
                        ev = json.loads(imsg.data)
                        if ev.get("action") == "back":
                            await cdp_ws.send_json(
                                {
                                    "id": next_id(),
                                    "method": "Runtime.evaluate",
                                    "params": {"expression": "history.back()"},
                                }
                            )
                            continue
                        for cmd in translate_touch_to_cdp(ev):
                            cmd["id"] = next_id()
                            await cdp_ws.send_json(cmd)
                finally:
                    relay_task.cancel()

        return ws

    app.router.add_get("/chrome", handle_chrome)
    app.router.add_get("/whatsapp", handle_whatsapp)
    app.router.add_get("/ws/chrome", handle_ws_chrome)
