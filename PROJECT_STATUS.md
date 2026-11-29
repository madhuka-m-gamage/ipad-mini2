# Project Status — iPad Mini 2 Companion Hub (`ipad-hub`)

## What the App Does

`ipad-hub` is a zero-root Ubuntu companion server for an **Apple iPad Mini 2** (`iPad4,4`, iOS `12.5.8`, Safari 12 / WebKit `605.1.15`). It provisions the iPad with a standard Apple Configuration Profile (`.mobileconfig`) containing a local Root CA and 5 Home Screen WebClips (WhatsApp and Video Call open in Safari, where iOS 12 allows the camera and mic), and serves strict-ES5 web applications over trusted HTTPS (`:8443`) to bypass iOS 12 App Store and WebKit limitations.

## What Is Built

All 6 core modules are implemented (`36` pytest tests passing):

1. **USB Inspector, TLS CA & Profile Builder** (`src/ipad_hub/device.py`, `src/ipad_hub/certs.py`, `src/ipad_hub/profile.py`, `src/ipad_hub/config.py`)
   - Reads USB-connected iPad metadata via `libimobiledevice-1.0.so.6` and `libplist-2.0.so.4`.
   - Generates a local Root CA and an 800-day SAN server certificate matching the host LAN IP.
   - Builds `ipad-hub.mobileconfig` with the Root CA and 5 full-screen Home Screen icons (`Chrome Hub`, `WhatsApp`, `Video Call`, `YouTube`, `Antigravity`).
2. **HTTP Onboarding & HTTPS Launchpad Server** (`src/ipad_hub/server.py`, `src/ipad_hub/static/hub.css`)
   - Serves setup instructions, `.mobileconfig`, and Root CA on `:8080`, redirecting app routes to HTTPS.
   - Serves the 5-tile Companion Hub launchpad and `/api/device` status endpoint on `:8443`.
3. **Cross-Platform WebRTC Video Calling** (`src/ipad_hub/signaling.py`, `src/ipad_hub/static/call.js`)
   - 1-to-1 ES5 WebRTC rooms (`/call` makes a new unguessable link, `/call/{room_id}`, `/ws/call/{room_id}`) between iPad Safari 12 and Android Chrome, with reconnect, ICE restart and camera flip.
   - A call-only public app on `127.0.0.1:8090` for Tailscale Funnel (`scripts/start_public_link.sh`), sharing rooms with the LAN hub. WhatsApp, Chrome and desktop routes are not reachable there. Optional TURN via `--turn-*` flags.
4. **Google Chrome 158 & WhatsApp Web Wrapper** (`src/ipad_hub/chrome_bridge.py`, `src/ipad_hub/static/chrome.js`)
   - Headless Chrome 158 DevTools Protocol (`Page.startScreencast`) wrapper (`/chrome`, `/whatsapp`, `/ws/chrome`) with touch tap, drag-scroll, and Sinhala/English keyboard input.
   - Follows WhatsApp call windows and shows WhatsApp notifications as iPad banners (green for calls).
   - **WhatsApp calls with the iPad's own devices** (`media_devices.py`, `media_bridge.py`, `static/media.js`): Chrome plays into a PipeWire virtual speaker and records from a virtual mic, and uses the `/dev/video10` "iPad Camera" (v4l2loopback, `scripts/setup_virtual_camera.sh`). The iPad sends its camera and mic over WebRTC (`aiortc`) and gets the call audio back, so the laptop stays silent.
5. **H.264 YouTube Search & Stream Proxy** (`src/ipad_hub/youtube_proxy.py`, `src/ipad_hub/static/youtube.js`)
   - `yt-dlp` search and HTTP byte-range MP4 proxy (`/youtube`, `/api/youtube/search`, `/api/youtube/play`) enforcing Safari 12-compatible `avc1` + `mp4a` streams.
6. **Ubuntu Wayland / Antigravity Remote Control** (`src/ipad_hub/desktop_bridge.py`, `src/ipad_hub/static/desktop.js`, `scripts/start_hub.sh`)
   - `xdg-desktop-portal` (`RemoteDesktop` + `ScreenCast`) + PipeWire GStreamer MJPEG stream (`/desktop`, `/api/desktop/start`, `/ws/desktop`) with touch tap, drag, 2-finger scroll, and keyboard forwarding.

## Repository & CI

Done per `SETUP_PLAN.md`: `main`, `staging`, `staging-claude` and `staging-antigravity` branches; CI (lint, test, build) with auto-merge into `staging`; `protect-main` and `protect-staging` rulesets; Claude GitHub App and claude.ai project connected. Flow: [docs/WORKFLOW.md](docs/WORKFLOW.md).

## What Is Next

Plan: [docs/superpowers/plans/2026-11-29-whatsapp-calls-and-android-video.md](docs/superpowers/plans/2026-11-29-whatsapp-calls-and-android-video.md).

- **Live tests by the owner:** a real WhatsApp voice and video call on the iPad (hear from the iPad, the other side sees and hears the iPad, the laptop is silent), and an Android call by link on Wi-Fi and on mobile data.
- **TURN if needed:** if the mobile-data Android test fails, add a TURN server with `--turn-url/--turn-user/--turn-pass`.
- **Known limit:** iOS 12 cannot ring a locked iPad or a closed Safari tab; keep the WhatsApp page open with Auto-Lock off while waiting for calls.

## How to Run It

### Prerequisites (Ubuntu)
- System packages: `python3`, `uv`, `openssl`, `google-chrome`, `yt-dlp`, `gst-launch-1.0` (`pipewiresrc`), `python3-gi`, `python3-pil`, `libimobiledevice-1.0-6`, `libplist-2.0-4`, `ffmpeg`, `pulseaudio-utils`, `v4l2loopback-dkms`, `tailscale`
- One time: `sudo ./scripts/setup_virtual_camera.sh`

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

- **None required.** Runtime configuration is passed via CLI flags (`--host-ip`, `--http-port`, `--https-port`, `--cdp-port`, `--data-dir`, `--public-port`, `--public-url`, `--turn-url`, `--turn-user`, `--turn-pass`).
