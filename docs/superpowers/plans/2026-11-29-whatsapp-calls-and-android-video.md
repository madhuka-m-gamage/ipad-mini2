# Plan: WhatsApp calls on the iPad, and Android video calls by link

Date: 2026-11-29. Status: built (PRs #9 to #13); waiting on the owner's live tests. Owner: Madhuka. Builder: Claude Code (on the Ubuntu laptop).

## Goals, in priority order

1. **WhatsApp Web from the iPad, fully working.** Read and send messages (works today), plus receive and make
   voice calls and video calls. The iPad camera and mic must be what the other person sees and hears, and the
   call audio must come out of the iPad, not the laptop.
2. **Video call with an Android phone through a shareable link.** The iPad creates a link, the Android user opens
   it in Chrome (on Wi-Fi or mobile data), and both see and hear each other.

Desktop control and YouTube are out of scope for this plan.

## Where we are today

| Part | Today | Gap |
|---|---|---|
| WhatsApp Web | Headless Chrome on Ubuntu, JPEG screencast to the iPad canvas, taps and keyboard sent back (`chrome_bridge.py`, `chrome.js`) | Chrome uses the laptop camera, mic and speakers. Only pictures reach the iPad. Calls open in a separate popup window that the bridge never shows. |
| Video Call room | Two-peer WebRTC signaling relay (`signaling.py`, `call.js`) on `https://<lan-ip>:8443` | Works only on the home Wi-Fi. The Android phone does not trust the hub's private certificate. No TURN, no reconnect, no ICE restart. |
| Home Screen icons | All five WebClips are `FullScreen: true` (`profile.py`) | On iOS 12, a full-screen Home Screen web app **cannot use the camera or mic** (`getUserMedia` only works inside Safari itself until iOS 13.4). So the Video Call icon cannot work as it is. |

Facts checked on this laptop (2026-11-29): Chrome 158, PipeWire 1.6.2 with the PulseAudio layer (`pactl`,
`pacat`, `parec` present), `ffmpeg` and `gst-launch-1.0` present, the `v4l2loopback` kernel module is installed
through DKMS but not loaded, `tailscale` is installed but stopped, Python 3.14.

## Design

```
 iPad Safari (LAN, https :8443)                       Ubuntu laptop
 ┌──────────────────────────────┐                    ┌───────────────────────────────────────────────┐
 │ /whatsapp page               │  WebSocket         │ chrome_bridge.py ── CDP ──► Chrome (WhatsApp) │
 │  canvas  ◄── JPEG frames ────┼────────────────────┤   screencast of the active window/popup       │
 │  taps/keys ──────────────────┼───────────────────►│                                               │
 │                              │                    │                     camera = /dev/video10     │
 │  getUserMedia(cam+mic)       │  WebRTC (aiortc)   │ media_bridge.py     mic    = ipadhub_mic      │
 │   video ─────────────────────┼───────────────────►│  ├─ video ─► ffmpeg ─► /dev/video10 (v4l2loopback)
 │   audio ─────────────────────┼───────────────────►│  ├─ audio ─► pacat  ─► ipadhub_mic_feed sink  │
 │  <audio> ◄── call audio ─────┼────────────────────┤  └─ parec ◄─ ipadhub_speaker.monitor          │
 └──────────────────────────────┘                    │        (Chrome plays into ipadhub_speaker)    │
                                                     └───────────────────────────────────────────────┘
```

Key decisions:

- **Virtual camera: `v4l2loopback`** at `/dev/video10`, label "iPad Camera", `exclusive_caps=1` so Chrome lists it
  as a camera. It needs one `sudo` step from the owner to load and persist the module. Fallback if that is refused:
  Chrome's `--use-file-for-fake-video-capture` reading a Y4M named pipe (no root, but less reliable).
- **Virtual mic and speaker: PipeWire through `pactl`** (no root). A null sink `ipadhub_speaker` that Chrome plays
  into, so the laptop stays silent, and a null sink `ipadhub_mic_feed` plus a remapped source `ipadhub_mic` that
  Chrome records from. Chrome is started with `PULSE_SINK=ipadhub_speaker` and `PULSE_SOURCE=ipadhub_mic`, so the
  laptop's own default devices are untouched.
- **iPad media transport: WebRTC with `aiortc`** on the hub. Safari 12 sends H.264/VP8 video and Opus audio; the
  hub answers with one Opus audio track carrying the call audio. LAN only, host candidates, no STUN needed.
- **Permissions inside Chrome:** `--use-fake-ui-for-media-stream` and CDP `Browser.grantPermissions`
  (`audioCapture`, `videoCapture`, `notifications`) for `https://web.whatsapp.com`, so no Chrome prompt ever blocks.
- **Call windows:** WhatsApp Web opens a call in a new window. The bridge will follow `Target.targetCreated` and
  switch the screencast to the call window, with a small window switcher on the iPad.
- **Android link: a separate public, call-only web app** on `127.0.0.1:8090` that serves only `/call/<room>`,
  `/ws/call/<room>` and the call assets. It is published with **Tailscale Funnel**, which gives a real HTTPS
  certificate that Android trusts. WhatsApp, Chrome and desktop routes are never reachable from the internet. The
  iPad keeps joining on the LAN; both apps share one room registry.

## Phases and pull requests

Every PR goes from `staging-claude` into `staging`, after `ruff check .` and `pytest -v` pass locally. CI
auto-merges it; review comments that arrive after the merge are handled in the next PR.

### Phase 0: spike (no PR unless code is kept)

Prove the risky parts on this laptop before building on them:

1. Load `v4l2loopback`, push a test pattern with `ffmpeg`, and check that Chrome 158 lists "iPad Camera".
2. Start Chrome with the `PULSE_SINK` / `PULSE_SOURCE` env vars and check with `pactl list sink-inputs` and
   `source-outputs` that it uses the virtual devices.
3. Check that WhatsApp Web shows the call buttons in this Chrome. If it hides them for Linux, try a Windows
   desktop user agent. If headless Chrome cannot make calls, run it headful inside a hidden display
   (`Xvfb` or a headless Wayland compositor) instead.
4. Install `aiortc` into the venv on Python 3.14 and run a loopback offer/answer.

Result: a short "spike results" section added to this file in PR 2.

#### Spike results (2026-11-29)

- **WhatsApp Web shows "Voice call" and "Video call"** in the hub's headless Chrome 158 with the Linux user agent,
  and the account is already linked. No user-agent change or headful Chrome is needed.
- **Virtual audio works without root.** A tone played into `ipadhub_mic_feed` is recorded back from
  `ipadhub_mic`. A headless Chrome started with `PULSE_SINK` / `PULSE_SOURCE` plays into the virtual speaker and
  records from the virtual mic (seen in `pactl list sink-inputs` / `source-outputs`), and
  `--use-fake-ui-for-media-stream` grants the mic with no prompt.
- **`aiortc` 1.17 with PyAV 19** installs and imports on Python 3.14.
- **Virtual camera: waiting on the owner.** `v4l2loopback` is installed but loading it needs `sudo`
  (`scripts/setup_virtual_camera.sh`). With `exclusive_caps=1` Chrome only lists the camera while something
  writes to it, so the hub keeps a placeholder frame flowing from startup.

### Phase 1 (PR 2): virtual devices and Chrome launch

- New `src/ipad_hub/media_devices.py`: builds and runs the `pactl` commands that create and remove the virtual
  sink and source, and checks for `/dev/video10`. Created at hub start, removed at hub stop.
- `chrome_bridge.py`: launch Chrome with the env vars, the media flags and `--autoplay-policy=no-user-gesture-required`,
  and grant WhatsApp's permissions over CDP.
- New `scripts/setup_virtual_camera.sh` (owner runs it once with `sudo`): loads `v4l2loopback` and writes
  `/etc/modules-load.d/ipad-hub.conf` and `/etc/modprobe.d/ipad-hub-v4l2loopback.conf`.
- New `/api/media/status` showing whether the camera, mic and speaker are ready.
- Tests: command builders, Chrome args and env, status endpoint (no real `pactl` in CI).

### Phase 2 (PR 3): iPad camera, mic and speaker bridge

- Add `aiortc` to `pyproject.toml`.
- New `src/ipad_hub/media_bridge.py` with `POST /api/media/offer`:
  - iPad video track → raw YUV frames → `ffmpeg -f v4l2 /dev/video10` (640x480, 30 fps). When the iPad camera is
    off, a placeholder frame keeps the virtual camera alive so WhatsApp never loses it.
  - iPad audio track → 48 kHz s16le → `pacat` into `ipadhub_mic_feed`.
  - `parec` from `ipadhub_speaker.monitor` → an `aiortc` audio track sent back to the iPad.
- New `src/ipad_hub/static/media.js` (strict ES5) loaded by the WhatsApp page: a "Start call audio" button
  (iOS needs a tap before it plays sound), camera on/off, front/back camera, mute, and a status dot.
- Tests: frame conversion and chunking, `ffmpeg` / `pacat` / `parec` argument builders, the offer endpoint with a
  fake peer, and the ES5 guard on `media.js`.

### Phase 3 (PR 4): WhatsApp call experience on the iPad

- Follow new Chrome windows (`Target.setDiscoverTargets`) and switch the screencast to WhatsApp's call window when
  it opens, back when it closes. Add a window switcher to the top bar.
- Detect an incoming call (a `Runtime.addBinding` hook plus a DOM watcher on the call screen) and show a large
  "Incoming call" banner on the iPad. The ringtone already reaches the iPad through the speaker bridge.
- During a call, raise the screencast quality and frame rate so the other person's video looks smooth.
- Profile change in `profile.py`: the WhatsApp and Video Call icons become `FullScreen: false`, so they open in
  Safari, where the camera and mic work on iOS 12. The other icons stay full screen.
- Onboarding page: add the Safari camera and microphone step.
- Tests: target switching logic, incoming-call event mapping, profile flags.

### Phase 4 (PR 5): Android video call by shareable link

- New public, call-only app on `127.0.0.1:8090` (new CLI flags `--public-port` and `--public-url`). A test proves
  that `/whatsapp`, `/chrome`, `/desktop`, `/youtube` and `/api/*` return 404 there.
- Unguessable room ids (`secrets.token_urlsafe`), a "New call link" button on the iPad that shows the public link
  and a QR code, and a copy button.
- `call.js`: reconnect the signaling socket, ICE restart when the connection fails, a "Tap to unmute" button for
  iOS autoplay, a camera flip button, a real hang-up, and clearer status messages.
- ICE servers come from the hub (`/api/call/config`): Google STUN by default, plus an optional TURN server from new
  CLI flags `--turn-url`, `--turn-user`, `--turn-pass` for phones on strict mobile networks.
- `scripts/start_public_link.sh`: runs `tailscale funnel --bg 8090` and prints the public base URL.
- Tests: public route isolation, room id format, shared room registry across both apps, config endpoint.

### Phase 5 (PR 6): docs and status

- Update `PROJECT_STATUS.md` and `README.md` with the new features, the setup steps and the known limits.

## Steps that need your hands

Claude will ask for each one at the right time, with the exact command or screen.

1. **Load the virtual camera once (laptop):** run `sudo ./scripts/setup_virtual_camera.sh`. Claude cannot type
   your password.
2. **Link WhatsApp (iPad + phone):** open the WhatsApp icon on the iPad, then on your phone go to WhatsApp ›
   Settings › Linked devices › Link a device, and scan the QR code shown on the iPad.
3. **Reinstall the iPad profile:** Settings › General › Profiles, remove the old "Madhuka iPad Mini 2 Companion
   Hub" profile, then install the new one from `http://<lan-ip>:8080`.
4. **Allow camera and mic on the iPad:** tap **Allow** when Safari asks, and check Settings › Safari › Camera &
   Microphone Access is on.
5. **Keep the iPad awake while you wait for calls:** Settings › Display & Brightness › Auto-Lock › Never, with
   the WhatsApp page open in Safari. iOS 12 cannot wake a web page for an incoming call.
6. **Turn on Tailscale Funnel (laptop, once):** `sudo tailscale up`, sign in, enable HTTPS and Funnel for this
   machine in the Tailscale admin console, then run `./scripts/start_public_link.sh`.
7. **Test calls and report back:**
   - WhatsApp: someone calls your WhatsApp (voice, then video). You answer on the iPad. You hear them from the iPad,
     they see and hear you, the laptop stays silent. Then you call them from the iPad.
   - Android: send the call link to the Android phone, open it in Chrome on Wi-Fi, then again on mobile data.

## Risks and open questions

- **WhatsApp Web calling on Linux Chrome** may be limited by WhatsApp. Phase 0 checks this first; the fallbacks are
  a Windows user agent and headful Chrome in a hidden display.
- **No ring when the iPad is locked or Safari is closed.** iOS 12 has no web push. The workaround is step 5.
- **Mobile data without TURN:** some Android carriers block direct WebRTC. If the mobile-data test fails, you
  choose between a hosted TURN service (a username and password, passed as CLI flags) and self-hosting `coturn`
  on this laptop (needs a router port forward).
- **Echo:** the iPad's own echo cancellation handles the hub audio in most cases; if there is echo, Phase 2 adds
  a mute-while-speaking toggle.
- **Delay:** the target is under half a second from iPad mic to WhatsApp. The screencast video of the other person
  will lag a little more than a native app.
