# Project Status — iPad Mini 2 Companion Hub (`ipad-hub`)

## What the App Does

`ipad-hub` is a zero-root Ubuntu companion server for an **Apple iPad Mini 2** (`iPad4,4`, iOS `12.5.8`, Safari 12 / WebKit `605.1.15`). It provisions the iPad with a standard Apple Configuration Profile (`.mobileconfig`) containing a local Root CA and 5 full-screen Home Screen WebClips, and serves strict-ES5 web applications over trusted HTTPS (`:8443`) to bypass iOS 12 App Store and WebKit limitations.

## What Is Built

All 6 core modules are implemented and verified (`19/19` pytest tests passing):

1. **USB Inspector, TLS CA & Profile Builder** (`src/ipad_hub/device.py`, `src/ipad_hub/certs.py`, `src/ipad_hub/profile.py`, `src/ipad_hub/config.py`)
   - Reads USB-connected iPad metadata via `libimobiledevice-1.0.so.6` and `libplist-2.0.so.4`.
   - Generates a local Root CA and an 800-day SAN server certificate matching the host LAN IP.
   - Builds `ipad-hub.mobileconfig` with the Root CA and 5 full-screen Home Screen icons (`Chrome Hub`, `WhatsApp`, `Video Call`, `YouTube`, `Antigravity`).
2. **HTTP Onboarding & HTTPS Launchpad Server** (`src/ipad_hub/server.py`, `src/ipad_hub/static/hub.css`)
   - Serves setup instructions, `.mobileconfig`, and Root CA on `:8080`, redirecting app routes to HTTPS.
   - Serves the 5-tile Companion Hub launchpad and `/api/device` status endpoint on `:8443`.
3. **Cross-Platform WebRTC Video Calling** (`src/ipad_hub/signaling.py`, `src/ipad_hub/static/call.js`)
   - 1-to-1 ES5 WebRTC signaling room (`/call`, `/call/{room_id}`, `/ws/call/{room_id}`) enabling direct camera/mic video calls between iPad Safari 12 and Android Chrome.
4. **Google Chrome 158 & WhatsApp Web Wrapper** (`src/ipad_hub/chrome_bridge.py`, `src/ipad_hub/static/chrome.js`)
   - Headless Chrome 158 DevTools Protocol (`Page.startScreencast`) wrapper (`/chrome`, `/whatsapp`, `/ws/chrome`) with touch tap, drag-scroll, and Sinhala/English keyboard input.
5. **H.264 YouTube Search & Stream Proxy** (`src/ipad_hub/youtube_proxy.py`, `src/ipad_hub/static/youtube.js`)
   - `yt-dlp` search and HTTP byte-range MP4 proxy (`/youtube`, `/api/youtube/search`, `/api/youtube/play`) enforcing Safari 12-compatible `avc1` + `mp4a` streams.
6. **Ubuntu Wayland / Antigravity Remote Control** (`src/ipad_hub/desktop_bridge.py`, `src/ipad_hub/static/desktop.js`, `scripts/start_hub.sh`)
   - `xdg-desktop-portal` (`RemoteDesktop` + `ScreenCast`) + PipeWire GStreamer MJPEG stream (`/desktop`, `/api/desktop/start`, `/ws/desktop`) with touch tap, drag, 2-finger scroll, and keyboard forwarding.

## Repository & CI

Done per `SETUP_PLAN.md`: `main`, `staging`, `staging-claude` and `staging-antigravity` branches; CI (lint, test, build) with auto-merge into `staging`; `protect-main` and `protect-staging` rulesets; Claude GitHub App and claude.ai project connected. Flow: [docs/WORKFLOW.md](docs/WORKFLOW.md).

## What Is Next

- **Live iPad E2E Verification:** Open `http://<lan-ip>:8080` in Safari on the iPad Mini 2, install `ipad-hub.mobileconfig`, enable Root CA trust in **Settings › General › About › Certificate Trust Settings**, and verify all 5 Home Screen icons (including an Android WebRTC call and GNOME Wayland screen-share approval).
- **Optional Off-LAN Access:** Configure Tailscale or a tunnel for remote video calls and Antigravity control outside the local Wi-Fi network.

## How to Run It

### Prerequisites (Ubuntu)
- System packages: `python3`, `uv`, `openssl`, `google-chrome`, `yt-dlp`, `gst-launch-1.0` (`pipewiresrc`), `python3-gi`, `python3-pil`, `libimobiledevice-1.0-6`, `libplist-2.0-4`

### Setup & Run
```bash
uv venv --python /usr/bin/python3 --system-site-packages .venv
uv pip install -e ".[dev]"
.venv/bin/ruff check .
.venv/bin/pytest -v
./scripts/start_hub.sh
```
Then open the printed `http://<lan-ip>:8080` URL in iPad Safari.

## Environment Variables (Names Only)

- **None required.** Runtime configuration is currently passed via CLI flags (`--host-ip`, `--http-port`, `--https-port`, `--cdp-port`, `--data-dir`).
