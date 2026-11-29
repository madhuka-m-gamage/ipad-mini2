"""Pure helpers for the desktop stream viewer (coordinates and JPEG framing)."""

from __future__ import annotations

SOI = b"\xff\xd8"
EOI = b"\xff\xd9"


def normalize_pointer_coords(
    nx: float, ny: float, stream_w: int, stream_h: int
) -> tuple[float, float]:
    """Clamp normalized coordinates to [0, 1] and scale to stream pixels."""
    cx = min(1.0, max(0.0, float(nx)))
    cy = min(1.0, max(0.0, float(ny)))
    return (cx * stream_w, cy * stream_h)


def extract_jpeg_frames(buf: bytearray) -> list[bytes]:
    """Pop complete JPEG frames from buf, leaving any trailing partial frame."""
    frames: list[bytes] = []
    while True:
        start = buf.find(SOI)
        if start < 0:
            buf.clear()
            return frames
        end = buf.find(EOI, start + 2)
        if end < 0:
            del buf[:start]
            return frames
        frames.append(bytes(buf[start : end + 2]))
        del buf[: end + 2]


# --- xdg-desktop-portal session (user approves the share dialog each session) ---

import asyncio
import time
import uuid

PORTAL_BUS = "org.freedesktop.portal.Desktop"
PORTAL_PATH = "/org/freedesktop/portal/desktop"
BTN_LEFT = 272
BTN_RIGHT = 273
SPECIAL_KEYS = {"Enter": 0xFF0D, "Backspace": 0xFF08, "Tab": 0xFF09, "Escape": 0xFF1B}


def char_to_keysym(ch: str) -> int:
    """Map one character to an X11 keysym (Unicode keysyms for non-ASCII)."""
    code = ord(ch)
    if code == 10:
        return SPECIAL_KEYS["Enter"]
    return code if code < 0x80 else 0x01000000 + code


class WaylandDesktopBridge:
    """Screen share and input injection through the standard desktop portal."""

    def __init__(self) -> None:
        self.session_handle: str | None = None
        self.node_id: int = 0
        self.stream_w: int = 1920
        self.stream_h: int = 1080
        self.pw_fd: int | None = None
        self._conn = None
        self._lock = asyncio.Lock()

    @property
    def active(self) -> bool:
        return self.session_handle is not None and self.pw_fd is not None

    async def start(self) -> None:
        async with self._lock:
            if self.active:
                return
            await asyncio.to_thread(self._start_blocking)

    def _wait_response(self, glib, ctx, conn, call, token: str, timeout: float = 180.0) -> dict:
        sender = conn.get_unique_name().lstrip(":").replace(".", "_")
        path = f"{PORTAL_PATH}/request/{sender}/{token}"
        box: dict = {}

        def on_response(_c, _s, _p, _i, _n, params, *_a):
            code, results = params.unpack()
            box["code"] = code
            box["results"] = results

        sub = conn.signal_subscribe(
            PORTAL_BUS, "org.freedesktop.portal.Request", "Response", path, None, 0, on_response
        )
        try:
            call()
            deadline = time.monotonic() + timeout
            while "code" not in box:
                if time.monotonic() > deadline:
                    raise RuntimeError("Timed out waiting for desktop share approval")
                ctx.iteration(False)
                time.sleep(0.03)
        finally:
            conn.signal_unsubscribe(sub)
        if box["code"] != 0:
            raise RuntimeError("Desktop share was cancelled or denied")
        return box["results"]

    def _start_blocking(self) -> None:
        import gi

        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib

        ctx = GLib.MainContext.new()
        ctx.push_thread_default()
        try:
            conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            self._conn = conn

            def tok() -> str:
                return "ipad" + uuid.uuid4().hex[:12]

            def opts(token: str, extra: dict | None = None):
                d = {"handle_token": GLib.Variant("s", token)}
                if extra:
                    d.update(extra)
                return GLib.Variant("a{sv}", d)

            def call(iface, method, params, reply="(o)"):
                return conn.call_sync(
                    PORTAL_BUS, PORTAL_PATH, iface, method, params,
                    GLib.VariantType(reply), Gio.DBusCallFlags.NONE, -1, None,
                )

            rd = "org.freedesktop.portal.RemoteDesktop"
            sc = "org.freedesktop.portal.ScreenCast"

            t = tok()
            create_opts = opts(t, {"session_handle_token": GLib.Variant("s", tok())})
            res = self._wait_response(
                GLib, ctx, conn, lambda: call(rd, "CreateSession", GLib.Variant("(a{sv})", (create_opts,))), t
            )
            session = res["session_handle"]

            t = tok()
            sel_dev = opts(t, {"types": GLib.Variant("u", 3)})
            self._wait_response(
                GLib, ctx, conn,
                lambda: call(rd, "SelectDevices", GLib.Variant("(oa{sv})", (session, sel_dev))), t,
            )

            t = tok()
            sel_src = opts(t, {
                "types": GLib.Variant("u", 3),
                "multiple": GLib.Variant("b", False),
                "cursor_mode": GLib.Variant("u", 2),
            })
            self._wait_response(
                GLib, ctx, conn,
                lambda: call(sc, "SelectSources", GLib.Variant("(oa{sv})", (session, sel_src))), t,
            )

            t = tok()
            start_opts = opts(t)
            res = self._wait_response(
                GLib, ctx, conn,
                lambda: call(rd, "Start", GLib.Variant("(osa{sv})", (session, "", start_opts))), t,
            )
            streams = res.get("streams") or []
            if not streams:
                raise RuntimeError("Portal returned no screen streams")
            node_id, props = streams[0]
            size = props.get("size", (1920, 1080))

            reply, fd_list = conn.call_with_unix_fd_list_sync(
                PORTAL_BUS, PORTAL_PATH, sc, "OpenPipeWireRemote",
                GLib.Variant("(oa{sv})", (session, GLib.Variant("a{sv}", {}))),
                GLib.VariantType("(h)"), Gio.DBusCallFlags.NONE, -1, None, None,
            )
            self.pw_fd = fd_list.get(reply.unpack()[0])
            self.session_handle = session
            self.node_id = int(node_id)
            self.stream_w, self.stream_h = int(size[0]), int(size[1])
        finally:
            ctx.pop_thread_default()

    def _notify(self, method: str, signature: str, *args) -> None:
        if not self.active or self._conn is None:
            return
        from gi.repository import Gio, GLib

        self._conn.call_sync(
            PORTAL_BUS, PORTAL_PATH, "org.freedesktop.portal.RemoteDesktop", method,
            GLib.Variant(signature, (self.session_handle, {}) + args),
            None, Gio.DBusCallFlags.NONE, 2000, None,
        )

    def pointer_abs(self, nx: float, ny: float) -> None:
        x, y = normalize_pointer_coords(nx, ny, self.stream_w, self.stream_h)
        self._notify("NotifyPointerMotionAbsolute", "(oa{sv}udd)", self.node_id, x, y)

    def button(self, code: int, pressed: bool) -> None:
        self._notify("NotifyPointerButton", "(oa{sv}iu)", code, 1 if pressed else 0)

    def scroll(self, steps: int) -> None:
        self._notify("NotifyPointerAxisDiscrete", "(oa{sv}ui)", 0, int(steps))

    def keysym(self, sym: int, pressed: bool) -> None:
        self._notify("NotifyKeyboardKeysym", "(oa{sv}iu)", sym, 1 if pressed else 0)

    def type_text(self, text: str) -> None:
        for ch in text:
            sym = char_to_keysym(ch)
            self.keysym(sym, True)
            self.keysym(sym, False)

    def press_key(self, name: str) -> None:
        sym = SPECIAL_KEYS.get(name)
        if sym is not None:
            self.keysym(sym, True)
            self.keysym(sym, False)

    async def stop(self) -> None:
        if self._conn is not None and self.session_handle:
            try:
                from gi.repository import Gio

                self._conn.call_sync(
                    PORTAL_BUS, self.session_handle, "org.freedesktop.portal.Session", "Close",
                    None, None, Gio.DBusCallFlags.NONE, 2000, None,
                )
            except Exception:
                pass
        if self.pw_fd is not None:
            try:
                os.close(self.pw_fd)
            except OSError:
                pass
        self.pw_fd = None
        self.session_handle = None


# --- HTTP routes and WebSocket frame streaming ---

import json
import os
from aiohttp import WSMsgType, web

from ipad_hub.chrome_bridge import FrameGate
from ipad_hub.pages import page_head, pull_bar

BRIDGE_KEY = web.AppKey("desktop_bridge", WaylandDesktopBridge)


def _desktop_html() -> str:
    return (
        page_head("Antigravity Remote", zoomable=False, body_class="ipad-app")
        + pull_bar(
            "Desktop controls",
            "<div class='ipad-topbar'>"
            "<a class='ipad-btn ipad-btn-secondary' href='/'>&#8249; Hub</a>"
            "<span class='ipad-title'>Antigravity Remote</span>"
            "<span class='ipad-spacer'></span>"
            "<div class='ipad-group'>"
            "<button class='ipad-btn' id='connectBtn' type='button'>Connect</button>"
            "<button class='ipad-btn ipad-btn-secondary' id='modeBtn' type='button'>Left click</button>"
            "<button class='ipad-btn ipad-btn-secondary' id='fitBtn' type='button'>Fit</button>"
            "<button class='ipad-btn ipad-btn-secondary' id='kbdBtn' type='button' data-pull-close>Keyboard</button>"
            "</div></div>",
        )
        + "<div class='ipad-stage' id='deskStage' style='overflow:auto;-webkit-overflow-scrolling:touch'>"
        "<canvas id='deskCanvas' class='ipad-canvas' width='1280' height='720' style='margin:0 auto'></canvas>"
        "<div id='deskStatus' class='ipad-pill' role='status'>"
        "Tap Connect, then approve the share dialog on the laptop.</div>"
        "<input id='kbdProxy' class='ipad-offscreen' autocomplete='off' autocorrect='off' autocapitalize='off'>"
        "</div><script src='/static/desktop.js'></script></body></html>"
    )


async def _pump_frames(bridge: WaylandDesktopBridge, ws: web.WebSocketResponse, gate: FrameGate) -> None:
    """Run GStreamer on the PipeWire stream and forward the newest JPEG frames."""
    fd = bridge.pw_fd
    if fd is None:
        return
    pipeline = (
        f"pipewiresrc fd={fd} path={bridge.node_id} do-timestamp=true ! videorate ! "
        "video/x-raw,framerate=12/1 ! videoconvert ! videoscale ! "
        "video/x-raw,width=1280,pixel-aspect-ratio=1/1 ! jpegenc quality=65 ! fdsink fd=1"
    )
    proc = await asyncio.create_subprocess_exec(
        "gst-launch-1.0", "-q", *pipeline.split(),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, pass_fds=(fd,),
    )
    buf = bytearray()
    try:
        assert proc.stdout is not None
        while not ws.closed:
            chunk = await proc.stdout.read(65536)
            if not chunk:
                break
            buf.extend(chunk)
            frames = extract_jpeg_frames(buf)
            frame = gate.offer(frames[-1], time.monotonic()) if frames else None
            if frame is not None:
                await ws.send_bytes(frame, compress=0)
    finally:
        if proc.returncode is None:
            proc.kill()
        await proc.wait()


def _apply_input(bridge: WaylandDesktopBridge, ev: dict) -> None:
    action = ev.get("action")
    code = BTN_RIGHT if ev.get("button") == "right" else BTN_LEFT
    if action in ("move", "down", "up", "tap", "scroll"):
        bridge.pointer_abs(float(ev.get("nx", 0)), float(ev.get("ny", 0)))
    if action == "down":
        bridge.button(code, True)
    elif action == "up":
        bridge.button(code, False)
    elif action == "tap":
        bridge.button(code, True)
        bridge.button(code, False)
    elif action == "scroll":
        bridge.scroll(int(ev.get("dy", 0)))
    elif action == "text":
        bridge.type_text(str(ev.get("text", "")))
    elif action == "key":
        bridge.press_key(str(ev.get("key", "")))


def register_desktop_routes(app: web.Application) -> None:
    """Mount /desktop, /api/desktop/start, and /ws/desktop."""
    bridge = WaylandDesktopBridge()
    app[BRIDGE_KEY] = bridge

    async def _cleanup(_app: web.Application) -> None:
        await bridge.stop()

    app.on_cleanup.append(_cleanup)

    async def handle_page(_request: web.Request) -> web.Response:
        return web.Response(text=_desktop_html(), content_type="text/html")

    async def handle_start(_request: web.Request) -> web.Response:
        try:
            await bridge.start()
        except Exception as exc:
            return web.json_response({"ok": False, "error": str(exc)})
        return web.json_response({"ok": True, "width": bridge.stream_w, "height": bridge.stream_h})

    async def handle_ws(request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=25.0)
        await ws.prepare(request)
        if not bridge.active:
            await ws.send_json({"type": "status", "message": "Tap Connect"})
            await ws.close()
            return ws
        gate = FrameGate()
        pump = asyncio.create_task(_pump_frames(bridge, ws, gate))
        try:
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    try:
                        ev = json.loads(msg.data)
                        if ev.get("action") == "frameAck":
                            frame = gate.ack(time.monotonic())
                            if frame is not None and not ws.closed:
                                await ws.send_bytes(frame, compress=0)
                            continue
                        await asyncio.to_thread(_apply_input, bridge, ev)
                    except Exception:
                        continue
        finally:
            pump.cancel()
        return ws

    app.router.add_get("/desktop", handle_page)
    app.router.add_post("/api/desktop/start", handle_start)
    app.router.add_get("/ws/desktop", handle_ws)
