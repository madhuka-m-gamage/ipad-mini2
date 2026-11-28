# iPad Mini 2 Companion Hub Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a zero-root Ubuntu companion hub (`ipad-hub`) that provisions `Madhuka’s iPad` (`iPad4,4`, iOS `12.5.8`, Build `16H88`) via a standard Apple `.mobileconfig` profile with four full-screen Home Screen web apps: Modern Google Chrome & WhatsApp Web wrapper, Android-compatible H.264 WebRTC Video Calling, H.264 YouTube streaming, and Ubuntu GNOME Wayland / Antigravity IDE touch remote control.

**Architecture:** An `aiohttp` dual-listener server on Ubuntu (`http://<lan-ip>:8080` for one-tap `.mobileconfig` & CA bootstrap; `https://<lan-ip>:8443` for trusted TLS app routes) bridges Safari 12 (`WebKit 605.1.15`) to modern host capabilities. All browser client scripts use strict ES5 JavaScript (`var`, `<canvas>`, standard `WebSocket`, `RTCPeerConnection`, `<video>`) so iOS 12.5.8 renders every view natively without ES2020+ syntax failures.

**Tech Stack:** Python 3.12+ (`uv` `.venv`, `aiohttp`, `pytest`, `pytest-aiohttp`), `ctypes` (`libimobiledevice-1.0.so.6`, `libplist-2.0.so.4`), OpenSSL CLI, Google Chrome `158` DevTools Protocol (CDP), `yt-dlp`, GStreamer + PipeWire + `org.freedesktop.portal.RemoteDesktop` (`python3-gi`).

**Spec:** `/home/madhuka/.gemini/antigravity/brain/552dd8fc-301a-4ddb-b4d7-79d157e6f2ac/implementation_plan.md`

## Global Constraints

- Target client device: `iPad4,4` (`Madhuka’s iPad`), iOS `12.5.8` (`16H88`), Safari 12 (`WebKit 605.1.15`), Retina `2048x1536` (`1024x768` CSS px).
- Zero `sudo` / root commands: use `uv venv --system-site-packages .venv` so system `gi` (`python3-gi`), `PIL`, and `websockets` remain accessible alongside `aiohttp` and `pytest`.
- Zero post-ES5 syntax in `src/ipad_hub/static/*.js`: never use `?.`, `??`, `globalThis`, `BigInt`, class private fields `#x`, or `replaceAll`.
- Media codec floor for iOS 12 `<video>` and WebRTC: H.264 (`avc1`) video + AAC/Opus audio only; never serve VP9 or AV1 streams to iOS 12.
- Secrets & generated certs (`data/certs/`, `data/chrome-profile/`) must be gitignored in `.gitignore`.

## Review Focus

- Post-ES5 JavaScript tokens (`?.`, `??`, `globalThis`, `replaceAll`) in `static/*.js` cause silent blank screens on iOS 12.5.8 Safari — pinned by `test_static_js_contains_no_post_es5_tokens` in Task 6.
- DHCP LAN IP changes on `wlp1s0` invalidate TLS Subject Alternative Names if hardcoded — pinned by `test_ensure_tls_bundle_embeds_dynamic_san_ips` in Task 1.
- iOS 12 Safari disables `navigator.mediaDevices.getUserMedia` on plain HTTP, breaking video calls unless HTTP `:8080` redirects app routes to HTTPS `:8443` — pinned by `test_http_bootstrap_serves_profile_and_redirects_apps_to_https` in Task 2.
- Mid-call browser refresh by either the iPad or Android participant leaves stale peers in a room unless disconnect cleanup runs — pinned by `test_signaling_room_handles_peer_disconnect_and_rejoin` in Task 3.
- Default `yt-dlp` format selection returns WebM/VP9/AV1 that Safari 12 refuses to play — pinned by `test_build_ytdlp_args_enforces_h264_mp4` in Task 5.

---

### Task 1: Workspace Initialization, USB Device Inspector, TLS CA & `.mobileconfig` Generator

**Files:**
- Create: `.gitignore`
- Create: `pyproject.toml`
- Create: `src/ipad_hub/__init__.py`
- Create: `src/ipad_hub/config.py`
- Create: `src/ipad_hub/device.py`
- Create: `src/ipad_hub/certs.py`
- Create: `src/ipad_hub/profile.py`
- Test: `tests/test_device_and_profile.py`

**Interfaces:**
- Consumes: System `libimobiledevice-1.0.so.6`, `libplist-2.0.so.4`, `/usr/bin/openssl`.
- Produces:
  - `HubConfig(host_ip: str, http_port: int = 8080, https_port: int = 8443, cdp_port: int = 9222, data_dir: Path = Path("data"))` and `detect_lan_ip() -> str` in `src/ipad_hub/config.py`
  - `DeviceInfo(device_name: str, product_type: str, product_version: str, build_version: str, udid: str, wifi_address: str)` and `inspect_usb_ipad() -> DeviceInfo | None` in `src/ipad_hub/device.py`
  - `TlsBundle(ca_cert: Path, ca_key: Path, server_cert: Path, server_key: Path)` and `ensure_tls_bundle(certs_dir: Path, san_ips: list[str]) -> TlsBundle` in `src/ipad_hub/certs.py`
  - `build_mobileconfig(base_https_url: str, ca_cert_der: bytes) -> bytes` in `src/ipad_hub/profile.py`

- [ ] **Step 1: Initialize git repo, `.gitignore`, `pyproject.toml`, and `.venv`**

Create git repo (`git init`), `.gitignore` ignoring `.venv/`, `data/`, `__pycache__/`, `*.pyc`, and `pyproject.toml` declaring package `ipad-hub` with dependencies `aiohttp>=3.9` and dev dependencies `pytest>=8.0`, `pytest-aiohttp>=1.0`. Create venv via `uv venv --system-site-packages .venv && uv pip install -e ".[dev]"`.

- [ ] **Step 2: Write failing tests in `tests/test_device_and_profile.py`**

```python
import plistlib
import subprocess
from pathlib import Path
from ipad_hub.certs import ensure_tls_bundle
from ipad_hub.config import detect_lan_ip
from ipad_hub.profile import build_mobileconfig


def test_detect_lan_ip_returns_ipv4():
    ip = detect_lan_ip()
    parts = ip.split(".")
    assert len(parts) == 4 and all(p.isdigit() for p in parts)


def test_ensure_tls_bundle_embeds_dynamic_san_ips(tmp_path: Path):
    bundle = ensure_tls_bundle(tmp_path / "certs", ["127.0.0.1", "10.144.208.93"])
    out = subprocess.check_output(
        ["openssl", "x509", "-in", str(bundle.server_cert), "-noout", "-ext", "subjectAltName"],
        text=True,
    )
    assert "IP Address:10.144.208.93" in out
    assert "IP Address:127.0.0.1" in out


def test_build_mobileconfig_contains_root_ca_and_four_fullscreen_webclips(tmp_path: Path):
    bundle = ensure_tls_bundle(tmp_path / "certs", ["10.144.208.93"])
    der = subprocess.check_output(
        ["openssl", "x509", "-in", str(bundle.ca_cert), "-outform", "DER"]
    )
    raw = build_mobileconfig("https://10.144.208.93:8443", der)
    doc = plistlib.loads(raw)
    payloads = doc["PayloadContent"]
    types = [p["PayloadType"] for p in payloads]
    assert types.count("com.apple.security.root") == 1
    assert types.count("com.apple.webClip.managed") == 5
    urls = {p["URL"] for p in payloads if p["PayloadType"] == "com.apple.webClip.managed"}
    assert urls == {
        "https://10.144.208.93:8443/chrome",
        "https://10.144.208.93:8443/whatsapp",
        "https://10.144.208.93:8443/call",
        "https://10.144.208.93:8443/youtube",
        "https://10.144.208.93:8443/desktop",
    }
    assert all(
        p["FullScreen"] is True
        for p in payloads
        if p["PayloadType"] == "com.apple.webClip.managed"
    )
```

- [ ] **Step 3: Run tests to verify failure**

Run: `.venv/bin/pytest tests/test_device_and_profile.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'ipad_hub.certs'`

- [ ] **Step 4: Implement `config.py`, `device.py`, `certs.py`, and `profile.py`**

- `config.py`: `detect_lan_ip()` opens a UDP socket to `8.8.8.8:80` (with fallback `127.0.0.1`) to get the active interface IP.
- `device.py`: `inspect_usb_ipad()` loads `libimobiledevice-1.0.so.6` and `libplist-2.0.so.4` via `ctypes` and reads `DeviceName`, `ProductType`, `ProductVersion`, `BuildVersion`, `UniqueDeviceID`, and `WiFiAddress`, returning `None` cleanly when unplugged.
- `certs.py`: `ensure_tls_bundle(certs_dir, san_ips)` uses `openssl` to generate a 10-year RSA-2048 Root CA (`BC=CA:TRUE`) and an 825-day leaf cert (`extendedKeyUsage=serverAuth`, `subjectAltName=IP:...`; regenerates leaf if any IP in `san_ips` is missing from current cert SANs). Note: iOS 12+ requires leaf cert validity <= 825 days.
- `profile.py`: `build_mobileconfig(base_https_url, ca_cert_der)` builds a `plistlib.dumps(..., fmt=plistlib.FMT_XML)` configuration profile with the DER root CA payload and 5 `FullScreen=True`, `Precomposed=True` WebClip payloads (including generated 180x180 PNG icons via `PIL.ImageDraw`).

- [ ] **Step 5: Run tests to verify pass**

Run: `.venv/bin/pytest tests/test_device_and_profile.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add .gitignore pyproject.toml src/ipad_hub/__init__.py src/ipad_hub/config.py src/ipad_hub/device.py src/ipad_hub/certs.py src/ipad_hub/profile.py tests/test_device_and_profile.py
git commit -m "feat: add USB iPad inspector, TLS CA generator, and iOS 12 mobileconfig builder"
```

---

### Task 2: Dual HTTP/HTTPS Bootstrap & Portal Server

**Files:**
- Create: `src/ipad_hub/server.py`
- Create: `src/ipad_hub/static/hub.css`
- Test: `tests/test_server_bootstrap.py`

**Interfaces:**
- Consumes: `HubConfig`, `TlsBundle`, `ensure_tls_bundle`, `build_mobileconfig`, `inspect_usb_ipad`.
- Produces:
  - `create_http_bootstrap_app(config: HubConfig, tls: TlsBundle) -> aiohttp.web.Application`
  - `create_https_hub_app(config: HubConfig) -> aiohttp.web.Application`
  - `main() -> None` CLI entry point (`ipad-hub` script in `pyproject.toml`)

- [ ] **Step 1: Write failing tests in `tests/test_server_bootstrap.py`**

```python
from pathlib import Path
from ipad_hub.certs import ensure_tls_bundle
from ipad_hub.config import HubConfig
from ipad_hub.server import create_http_bootstrap_app, create_https_hub_app


async def test_http_bootstrap_serves_profile_and_redirects_apps_to_https(aiohttp_client, tmp_path: Path):
    cfg = HubConfig(host_ip="10.144.208.93", http_port=8080, https_port=8443, data_dir=tmp_path)
    tls = ensure_tls_bundle(tmp_path / "certs", ["127.0.0.1", "10.144.208.93"])
    client = await aiohttp_client(create_http_bootstrap_app(cfg, tls))

    prof = await client.get("/ipad-hub.mobileconfig")
    assert prof.status == 200
    assert prof.headers["Content-Type"] == "application/x-apple-aspen-config"

    redir = await client.get("/call", allow_redirects=False)
    assert redir.status == 302
    assert redir.headers["Location"] == "https://10.144.208.93:8443/call"


async def test_https_hub_home_renders_launchpad_and_device_status(aiohttp_client, tmp_path: Path):
    cfg = HubConfig(host_ip="10.144.208.93", data_dir=tmp_path)
    client = await aiohttp_client(create_https_hub_app(cfg))
    resp = await client.get("/")
    html = await resp.text()
    assert resp.status == 200
    for path in ("/chrome", "/whatsapp", "/call", "/youtube", "/desktop"):
        assert path in html
```

- [ ] **Step 2: Run tests to verify failure**

Run: `.venv/bin/pytest tests/test_server_bootstrap.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'ipad_hub.server'`

- [ ] **Step 3: Implement `server.py` and `static/hub.css`**

- HTTP bootstrap app (`:8080`): serves step-by-step Sinhala + English onboarding instructions at `/` (1. Tap to install `ipad-hub.mobileconfig`, 2. Enable Root Certificate Trust in `Settings > General > About > Certificate Trust Settings`, 3. Open Home Screen icons), serves `/ipad-hub.mobileconfig` (`application/x-apple-aspen-config`) and `/ca.crt` (`application/x-x509-ca-cert`), and 302-redirects `/chrome`, `/whatsapp`, `/call`, `/youtube`, `/desktop` to `https://<host_ip>:<https_port><path>`.
- HTTPS hub app (`:8443`): serves `/` launchpad, `/api/device` JSON status from `inspect_usb_ipad()`, `/static/*`, and wires feature route registrars from Tasks 3–6 as they are added.

- [ ] **Step 4: Run tests to verify pass**

Run: `.venv/bin/pytest tests/test_server_bootstrap.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/ipad_hub/server.py src/ipad_hub/static/hub.css tests/test_server_bootstrap.py
git commit -m "feat: add HTTP onboarding server and HTTPS companion hub launchpad"
```

---

### Task 3: Cross-Platform ES5 WebRTC Video Calling (iPad Safari 12 <-> Android Chrome)

**Files:**
- Create: `src/ipad_hub/signaling.py`
- Create: `src/ipad_hub/static/call.js`
- Modify: `src/ipad_hub/server.py`
- Test: `tests/test_signaling.py`

**Interfaces:**
- Consumes: `aiohttp.web.Application` from `server.py`.
- Produces: `register_call_routes(app: web.Application) -> None` mounting `GET /call`, `GET /call/{room_id}`, and `GET /ws/call/{room_id}`.

- [ ] **Step 1: Write failing tests in `tests/test_signaling.py`**

```python
from pathlib import Path
from ipad_hub.config import HubConfig
from ipad_hub.server import create_https_hub_app


async def test_signaling_room_relays_sdp_and_ice_between_two_peers(aiohttp_client, tmp_path: Path):
    app = create_https_hub_app(HubConfig(host_ip="127.0.0.1", data_dir=tmp_path))
    client = await aiohttp_client(app)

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
```

- [ ] **Step 2: Run tests to verify failure**

Run: `.venv/bin/pytest tests/test_signaling.py -v`
Expected: FAIL with `404` on `/ws/call/family-room`

- [ ] **Step 3: Implement `signaling.py` and ES5 `static/call.js`, and wire into `server.py`**

- `signaling.py`: Room registry (max 2 peers per room for 1-to-1 H.264 calls), relays `offer`, `answer`, and `candidate` JSON frames, emits `joined`, `peer-joined`, and `peer-left` on disconnect, and renders `GET /call` with a shareable room link button (`navigator.clipboard` fallback `<input select()>` for iOS 12).
- `static/call.js`: Pure ES5 (`var`, `function`) using `RTCPeerConnection` with STUN (`stun:stun.l.google.com:19302`), `playsinline` + `webkit-playsinline` attributes on `<video>` (mandatory on iOS 12 Safari so video renders inline instead of hijacking fullscreen), mute/camera flip buttons, and SDP H.264 preference ordering.

- [ ] **Step 4: Run tests to verify pass**

Run: `.venv/bin/pytest tests/test_signaling.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/ipad_hub/signaling.py src/ipad_hub/static/call.js src/ipad_hub/server.py tests/test_signaling.py
git commit -m "feat: add iOS 12 Safari to Android WebRTC video call room"
```

---

### Task 4: Modern Google Chrome & WhatsApp Web Remote Wrapper (CDP Screencast)

**Files:**
- Create: `src/ipad_hub/chrome_bridge.py`
- Create: `src/ipad_hub/static/chrome.js`
- Modify: `src/ipad_hub/server.py`
- Test: `tests/test_chrome_bridge.py`

**Interfaces:**
- Consumes: `/usr/bin/google-chrome`, `HubConfig.cdp_port`, `HubConfig.data_dir`.
- Produces:
  - `ChromeSessionManager(chrome_binary: str, cdp_port: int, user_data_dir: Path)` with `ensure_started() -> None`, `stop() -> None`, and `translate_touch_to_cdp(event: dict) -> list[dict]`
  - `register_chrome_routes(app: web.Application, config: HubConfig) -> None` mounting `GET /chrome`, `GET /whatsapp`, and `GET /ws/chrome`

- [ ] **Step 1: Write failing tests in `tests/test_chrome_bridge.py`**

```python
from pathlib import Path
from ipad_hub.chrome_bridge import build_chrome_launch_args, translate_touch_to_cdp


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
```

- [ ] **Step 2: Run tests to verify failure**

Run: `.venv/bin/pytest tests/test_chrome_bridge.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'ipad_hub.chrome_bridge'`

- [ ] **Step 3: Implement `chrome_bridge.py` and ES5 `static/chrome.js`, and wire into `server.py`**

- `chrome_bridge.py`: Spawns `/usr/bin/google-chrome --headless=new --no-first-run --disable-gpu --remote-debugging-port=9222 --window-size=1024,768 --user-data-dir=data/chrome-profile` on first client connect; connects via `aiohttp.ClientSession().ws_connect` to CDP target WebSocket; runs `Page.startScreencast(format="jpeg", quality=75, maxWidth=1024, maxHeight=768)` + `Page.screencastFrameAck`; forwards frames + current URL/title over `/ws/chrome`; supports navigation (`Page.navigate`), Back/Forward, Reload, quick presets (`https://web.whatsapp.com`, `https://www.google.com`, `https://mail.google.com`, `https://drive.google.com`), tap/drag/wheel, special keys (`Enter`, `Backspace`, `Tab`), and Unicode/Sinhala `Input.insertText`. `GET /whatsapp` boots `/chrome?initial=https://web.whatsapp.com`.
- `static/chrome.js`: Pure ES5 `<canvas>` renderer with top compact toolbar (Back, Forward, URL bar, Keyboard toggle button that focuses an offscreen `<input>` so iPad iOS 12's native English/Sinhala touch keyboard types directly into Chrome!), touch tap, drag-to-scroll (`mouseWheel`), and long-press right-click.

- [ ] **Step 4: Run tests to verify pass**

Run: `.venv/bin/pytest tests/test_chrome_bridge.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/ipad_hub/chrome_bridge.py src/ipad_hub/static/chrome.js src/ipad_hub/server.py tests/test_chrome_bridge.py
git commit -m "feat: add CDP remote Google Chrome and WhatsApp Web wrapper for iOS 12"
```

---

### Task 5: Native H.264 YouTube Search & Hardware-Decoded Player (`yt-dlp` Proxy)

**Files:**
- Create: `src/ipad_hub/youtube_proxy.py`
- Create: `src/ipad_hub/static/youtube.js`
- Modify: `src/ipad_hub/server.py`
- Test: `tests/test_youtube_proxy.py`

**Interfaces:**
- Consumes: `/usr/bin/yt-dlp`.
- Produces:
  - `build_ytdlp_stream_args(video_url: str) -> list[str]`
  - `build_ytdlp_search_args(query: str, limit: int = 12) -> list[str]`
  - `register_youtube_routes(app: web.Application) -> None` mounting `GET /youtube`, `GET /api/youtube/search`, and `GET /api/youtube/play`

- [ ] **Step 1: Write failing tests in `tests/test_youtube_proxy.py`**

```python
from ipad_hub.youtube_proxy import build_ytdlp_search_args, build_ytdlp_stream_args


def test_build_ytdlp_args_enforces_h264_mp4():
    args = build_ytdlp_stream_args("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    fmt = args[args.index("-f") + 1]
    assert "avc1" in fmt
    assert "mp4a" in fmt
    assert "vp9" not in fmt and "av01" not in fmt


def test_build_ytdlp_search_args_uses_flat_playlist_json():
    args = build_ytdlp_search_args("sri lanka music", limit=8)
    assert "ytsearch8:sri lanka music" in args
    assert "--dump-json" in args
    assert "--flat-playlist" in args
```

- [ ] **Step 2: Run tests to verify failure**

Run: `.venv/bin/pytest tests/test_youtube_proxy.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'ipad_hub.youtube_proxy'`

- [ ] **Step 3: Implement `youtube_proxy.py` and ES5 `static/youtube.js`, and wire into `server.py`**

- `youtube_proxy.py`:
  - `build_ytdlp_search_args(query, limit=12)` runs `yt-dlp --flat-playlist --dump-json ytsearch{limit}:{query}` asynchronously (`asyncio.create_subprocess_exec`) and returns `[{id, title, channel, duration, thumbnail}]`.
  - `build_ytdlp_stream_args(video_url)` selects progressive or HLS H.264+AAC (`-f "best[ext=mp4][vcodec^=avc1][acodec^=mp4a]/best[vcodec^=avc1]/18" -g`) and proxies or streams byte-ranges (`Range` header passthrough via `aiohttp.ClientSession`) at `/api/youtube/play?id=<video_id>` so Safari 12 `<video controls playsinline>` gets smooth seeking and full-screen A7 hardware decoding without CORS or IP-binding blocks.
- `static/youtube.js`: Pure ES5 touch-friendly iPad grid UI with search box, direct YouTube URL paste, and native HTML5 `<video>` player.

- [ ] **Step 4: Run tests to verify pass**

Run: `.venv/bin/pytest tests/test_youtube_proxy.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/ipad_hub/youtube_proxy.py src/ipad_hub/static/youtube.js src/ipad_hub/server.py tests/test_youtube_proxy.py
git commit -m "feat: add H.264 YouTube search and byte-range stream proxy for iPad Mini 2"
```

---

### Task 6: Ubuntu GNOME Wayland / Antigravity Touch Remote Control & Full-Suite Verification

**Files:**
- Create: `src/ipad_hub/desktop_bridge.py`
- Create: `src/ipad_hub/static/desktop.js`
- Create: `scripts/start_hub.sh`
- Modify: `src/ipad_hub/server.py`
- Test: `tests/test_desktop_and_es5.py`

**Interfaces:**
- Consumes: `gi.repository.Gio` (`org.freedesktop.portal.RemoteDesktop` & `org.freedesktop.portal.ScreenCast` D-Bus APIs), `/usr/bin/gst-launch-1.0` (`pipewiresrc ! videoconvert ! videoscale ! jpegenc`), `server.py`.
- Produces:
  - `WaylandDesktopBridge` and `register_desktop_routes(app: web.Application) -> None` mounting `GET /desktop`, `POST /api/desktop/start`, and `GET /ws/desktop`
  - `scripts/start_hub.sh` launcher printing live LAN URLs + USB iPad status

- [ ] **Step 1: Write failing tests in `tests/test_desktop_and_es5.py`**

```python
import re
from pathlib import Path
from ipad_hub.desktop_bridge import normalize_pointer_coords

FORBIDDEN_POST_ES5 = re.compile(r"(\?\.|\?\?|\bglobalThis\b|\breplaceAll\s*\()")


def test_normalize_pointer_coords_clamps_to_stream_bounds():
    x, y = normalize_pointer_coords(0.5, 0.25, stream_w=1920, stream_h=1080)
    assert (x, y) == (960.0, 270.0)
    x2, y2 = normalize_pointer_coords(1.5, -0.2, stream_w=1920, stream_h=1080)
    assert (x2, y2) == (1920.0, 0.0)


def test_static_js_contains_no_post_es5_tokens():
    static_dir = Path("src/ipad_hub/static")
    js_files = sorted(static_dir.glob("*.js"))
    assert len(js_files) >= 4
    for js_file in js_files:
        text = js_file.read_text(encoding="utf-8")
        match = FORBIDDEN_POST_ES5.search(text)
        assert match is None, f"Post-ES5 token {match.group(0)!r} found in {js_file}"
```

- [ ] **Step 2: Run tests to verify failure**

Run: `.venv/bin/pytest tests/test_desktop_and_es5.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'ipad_hub.desktop_bridge'`

- [ ] **Step 3: Implement `desktop_bridge.py`, ES5 `static/desktop.js`, and `scripts/start_hub.sh`**

- `desktop_bridge.py`: Uses `Gio.DBusProxy` against `org.freedesktop.portal.Desktop` (`org.freedesktop.portal.RemoteDesktop` + `ScreenCast`) to request a user-approved Wayland monitor/window session (so the user can pick either the **Antigravity** window alone or the entire Ubuntu desktop!), launches `gst-launch-1.0 pipewiresrc fd=<fd> path=<node_id> ! videorate ! video/x-raw,framerate=15/1 ! videoscale ! video/x-raw,width=1280 ! jpegenc quality=70 ! multipartmux boundary=frame ! fdsink fd=1` to stream JPEG frames over `/ws/desktop`, and forwards touch tap, right-click, drag, scroll, and keyboard keysyms back through `RemoteDesktop.NotifyPointerMotionAbsolute`, `NotifyPointerButton`, `NotifyPointerAxisDiscrete`, and `NotifyKeyboardKeysym`.
- `static/desktop.js`: Pure ES5 `<canvas>` viewer with Fit/1:1 zoom toggle, Left/Right click mode switch, Keyboard input overlay for typing prompts into Antigravity from the iPad, and one-tap "Connect Desktop / Window" trigger.
- `scripts/start_hub.sh`: Activates `.venv`, prints detected USB iPad (`Madhuka’s iPad — iPad4,4 — iOS 12.5.8`) and setup URL `http://<lan-ip>:8080`, and starts `ipad-hub`.

- [ ] **Step 4: Run full test suite to verify everything passes**

Run: `.venv/bin/pytest -v`
Expected: All tests across all 6 test modules PASS.

- [ ] **Step 5: Commit**

```bash
chmod +x scripts/start_hub.sh
git add src/ipad_hub/desktop_bridge.py src/ipad_hub/static/desktop.js scripts/start_hub.sh src/ipad_hub/server.py tests/test_desktop_and_es5.py
git commit -m "feat: add Wayland Antigravity remote control bridge and ES5 syntax guard"
```
