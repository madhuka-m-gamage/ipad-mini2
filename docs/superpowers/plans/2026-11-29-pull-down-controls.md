# Pull-Down Controls and Lower Input Lag Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** On the full-screen hub pages (Remote Chrome, WhatsApp, Desktop remote, Video Call), give the whole screen to the remote view. Move every toolbar into a hidden pull-down panel that slides over the view, and cut touch-to-screen lag.

**Architecture:** A shared pull-down panel (`pull_bar()` in `pages.py`, `.ipad-pull*` in `hub.css`, and a controller in `ui.js`) is fixed at the top and translated off-screen. A small grab tab stays visible. Tapping or dragging the tab opens the panel, and it closes on its own after a few seconds. Because the panel overlays the stage, the stage keeps its full size, so the remote Chrome page never reflows when the panel moves. Lag work: coalesce touch moves into one message per animation frame, give feedback at touchstart, and send desktop frames as binary with the same one-in-flight `FrameGate` that Chrome already uses.

**Tech Stack:** Python 3.11+, aiohttp, strict-ES5 browser JS for iOS 12.5.8 Safari, plain CSS, pytest (+ node harness tests that skip when node is missing, as in `tests/test_camera_js.py`).

**Spec:** this plan. The user's request: "Optimize layout and button placements … sliding panels, pull down navigate bar with buttons … maximize actual viewport … improve responsive and input lag." Choices confirmed in chat: hidden pull-down on the app pages only; Hub home and YouTube stay as they are.

## Context

On the app pages the toolbars sit above the remote screen and eat its height. WhatsApp stacks two bars (navigation plus media controls), and in portrait (768 wide) they wrap to 3–4 rows, about 200px. The remote Chrome page is sized to whatever is left below them. Input lag comes from three places:
- Every `touchmove` sends a WebSocket message (Chrome scroll, desktop move), so messages pile up on the A7 CPU and on the CDP side.
- Tap feedback only appears on `touchend`.
- Desktop frames arrive as base64 JSON, turned into `data:` URLs with no backpressure. That makes them 33% larger, slow to decode, and frames queue up.

## Global Constraints

- Browser JS stays strict ES5 (`var`, `function`, no arrows, `let`/`const`, template strings or classes). `tests/test_desktop_and_es5.py` guards part of this.
- Target iOS 12.5.8 Safari. That rules out `<dialog>`, `popover`, `inert`, `:has()`, `contain`/`content-visibility`, `svh`/`dvh`, and scroll-driven animations. Use `-webkit-` prefixed transform and transition next to unprefixed ones, as `hub.css` already does.
- Every touch control has at least a 44×44px hit area (an existing test checks `.ipad-btn`).
- Keep the existing element IDs (`mediaBtn`, `urlInput`, `flipBtn`, …). `media.js`, `call.js` and the tests look them up.
- No comments unless the *why* is not obvious. Keep diffs small and reuse the existing patterns.
- Checks: `.venv/bin/ruff check .` and `.venv/bin/pytest -v`.
- Git: work in `.claude/worktrees/next-task`. Rename the branch to `claude/pull-down-controls`. Ship through `staging-claude` and a PR into `staging`, as in CLAUDE.md.

## modern-web-guidance applied (adapted to iOS 12)

- `content-first-noise-reduction`: "Keep every fixed or sticky bar under 12% of the viewport height … don't stack several sticky bars". When closed, the tab is the only fixed chrome. Moving it uses `transform`, so content does not jump.
- `navigation-drawer`: an overlay panel dismissed by swipe, by a tap outside, or by its own control. It also says to label the trigger (`aria-expanded`, `aria-controls`). Its `<dialog>` and scroll-snap mechanism is not available on iOS 12, so this plan drives a `translate3d` transform from touch events instead.
- `toolbar`: `role="toolbar"` and `aria-label` on the panel, `aria-label` on icon-only buttons.
- `form-factor-adaptation`: 44px targets, safe-area padding on edge-anchored UI, no clipped controls (the panel scrolls inside itself when it is taller than 75vh).

## Review Focus

1. Typing in the URL field inside the open panel: the panel must not auto-hide while an input inside it has focus.
2. The tap that closes the open panel by touching the remote screen must not also tap the remote page (no accidental WhatsApp click).
3. Opening or closing the panel must never change the stage size, so no `viewport` message is sent and the remote Chrome page does not reflow.
4. Rotating while the panel is open or half-dragged: the panel settles fully open or fully closed, and the next drag uses the new sheet height.
5. A desktop frame ack never arrives (tab backgrounded, socket stalled): `FrameGate`'s 1s stall timeout resumes the stream.

---

### Task 0: Save the plan and name the branch

- [ ] Copy this file to `docs/superpowers/plans/2026-11-29-pull-down-controls.md`.
- [ ] `git branch -m claude/next-task claude/pull-down-controls`
- [ ] Commit: `docs: plan pull-down controls and input lag work`

### Task 1: Shared pull-down panel

**Files:**
- Modify: `src/ipad_hub/pages.py` (add `pull_bar`)
- Modify: `src/ipad_hub/static/hub.css` (add `.ipad-pull*`; app stage defaults to full height)
- Modify: `src/ipad_hub/static/ui.js` (panel controller + pure helpers)
- Test: `tests/test_pages.py`, new `tests/test_ui_js.py`

**Interfaces:**
- Produces (Python): `pull_bar(label: str, *rows: str) -> str` returns:
  `<div class='ipad-pull' id='pullBar' role='toolbar' aria-label='{escaped label}'><div class='ipad-pull-sheet'>{rows joined}</div><button class='ipad-pull-tab' id='pullTab' type='button' aria-label='Show controls' aria-expanded='false' aria-controls='pullBar'></button></div>`. Each row is an existing `<div class='ipad-topbar'>…</div>` string.
- Produces (JS, on `window.IpadUI`):
  - `settleOpen(dragPx, sheetPx, wasOpen) -> boolean`. If `|dragPx| < 8`, it was a tap: return `!wasOpen`. If it was open, it stays open unless `dragPx < -0.25 * sheetPx`. If it was closed, it opens if `dragPx > 0.25 * sheetPx`.
  - `coalesce(send) -> { add(dx, dy, x, y), flush() }`. `add` sums `dx`/`dy`, keeps the latest `x`/`y`, and schedules at most one `requestAnimationFrame` (fallback `setTimeout(…, 16)`). That frame calls `send(sumDx, sumDy, x, y)` once, then resets. `flush()` sends any pending update now, and the frame already scheduled then sends nothing.
  - `frameSink(canvas) -> { push(blob) }`. Moved out of `chrome.js`: one blob-URL decode in flight, only the newest blob waiting, resize the canvas to the image, `drawImage`, revoke the URL.
  - `openBar(pin)`, `closeBar()`. `pin === true` turns off auto-hide until the panel is closed.
- Controller behaviour (runs on `DOMContentLoaded` when `#pullBar` exists):
  - Closed is `transform: translate3d(0,-100%,0)` on `.ipad-pull`. The tab sits at `top:100%`, so it stays visible. Open is the `.is-open` class.
  - Drag: on tab `touchstart`, record the start Y and `sheet.offsetHeight`, then add `.is-dragging` (`transition:none`). On `touchmove`, set an inline transform clamped to `[-sheetPx, 0]`. On `touchend`, call `settleOpen`, clear the inline transform and set the state. Call `preventDefault` on all three.
  - Auto-hide: 5000ms after the last touch inside the panel, close it, unless pinned or unless `document.activeElement` is an `INPUT` inside the panel (then check again in 5000ms).
  - Dismiss: a capture-phase `touchstart` on `document` whose target is outside `#pullBar` while the panel is open calls `closeBar()`, then `stopPropagation()` and `preventDefault()`. This is what keeps the remote page from getting a click.
  - A button with the `data-pull-close` attribute closes the panel after its click.
  - Keep the tab's `aria-expanded` and `aria-label` (`Show controls` / `Hide controls`) in sync.
- CSS values:
  - `.ipad-pull`: `position:fixed; left:0; right:0; top:0; z-index:30`. Transition: `transform 180ms ease-out`.
  - `.ipad-pull-sheet`: `background: var(--bar)`, `padding-top: env(safe-area-inset-top)`, `max-height: 75vh`, `overflow-y:auto`, `-webkit-overflow-scrolling:touch`, `box-shadow: 0 8px 24px rgba(0,0,0,0.45)`.
  - `.ipad-pull-tab`: `position:absolute; top:100%; left:50%; width:64px; margin-left:-32px; height:44px`, transparent and borderless. Its `::before` is a 64×22 pill, `rgba(15,20,29,0.6)`, bottom corners rounded 11px. Its `::after` is a 36×5 grabber, `rgba(255,255,255,0.7)`.
  - `body.ipad-app .ipad-stage { height: 100vh; }`. `ui.js` `fit()` already sets the exact pixel height from `innerHeight − top`, and that now comes to the full height.

- [ ] **Step 1: Write the failing tests**
  - `tests/test_pages.py::test_pull_bar_wraps_rows_in_labelled_toolbar_with_tab`: `html = pull_bar("Chrome controls", "<div class='ipad-topbar'>A</div>", "<div class='ipad-topbar'>B</div>")`. Assert that `"role='toolbar'"`, `"aria-label='Chrome controls'"`, `"id='pullTab'"`, `"aria-expanded='false'"` and `"aria-controls='pullBar'"` are in `html`, and that `html.index(">A<") < html.index(">B<") < html.index("pullTab")`.
  - `tests/test_pages.py::test_pull_tab_is_a_44px_target_and_panel_slides_with_transform`: regex the `.ipad-pull-tab {…}` block and assert it contains `height: 44px` and `width: 64px`. Assert the `.ipad-pull {…}` block contains `position: fixed` and `translate3d(0, -100%, 0)` (match the spacing you write).
  - `tests/test_ui_js.py` uses the node-harness pattern of `tests/test_camera_js.py` (skip when there is no `node`). Stub `window`, `document` (`addEventListener`, `querySelectorAll` → `[]`, `getElementById` → `null`), and a manual `requestAnimationFrame` queue. Then:
    - `test_settle_open_rules`: `settleOpen(3, 120, false) === true`; `settleOpen(3, 120, true) === false`; `settleOpen(40, 120, false) === true`; `settleOpen(20, 120, false) === false`; `settleOpen(-40, 120, true) === false`; `settleOpen(-20, 120, true) === true`.
    - `test_coalesce_sends_one_summed_update_per_frame`: `add(2,3,10,10)`, `add(4,5,20,30)`. Before the frame runs, `flush` has not been called and exactly 1 rAF is queued. After running it, `send` was called once with `(6, 8, 20, 30)`. A later `add(1,1,5,5)` queues a new frame and sends `(1, 1, 5, 5)`. Then `add(2,2,7,7)` followed by `flush()` sends `(2, 2, 7, 7)` at once, and running the queued frame sends nothing more.
    - `test_frame_sink_decodes_one_and_keeps_only_newest`: use a stub `Image` whose `src` setter records the value, a stub `URL.createObjectURL` → `"u1"`, `"u2"`, … and a stub canvas context. Push blobs a, b and c before any `onload`: only `"u1"` is decoding. After `onload`, the next `src` is the URL of blob c (b was dropped), and `revokeObjectURL("u1")` was called.
- [ ] **Step 2: Run and confirm they fail:** `.venv/bin/pytest tests/test_pages.py tests/test_ui_js.py -v` fails with an ImportError for `pull_bar` and `IpadUI.settleOpen` undefined.
- [ ] **Step 3: Implement** `pull_bar`, the CSS and the `ui.js` additions as specified above. Keep the existing `fit`/`onLayout`/`refresh`.
- [ ] **Step 4: Run the tests and confirm they pass:** `.venv/bin/pytest -v` and `.venv/bin/ruff check .` → all green.
- [ ] **Step 5: Commit:** `feat: shared pull-down control panel for full-screen pages`

### Task 2: Chrome / WhatsApp page in the panel, smoother scrolling

**Files:**
- Modify: `src/ipad_hub/chrome_bridge.py` (`_chrome_shell_html`)
- Modify: `src/ipad_hub/static/chrome.js`
- Test: `tests/test_chrome_bridge.py`, `tests/test_media_bridge.py`

**Interfaces:**
- Consumes: `pull_bar`, `IpadUI.coalesce`, `IpadUI.frameSink`, and the `data-pull-close` attribute from Task 1.
- Markup:
  - `pull_bar("Browser controls", nav_row, media_row)`. `nav_row` is the current first `ipad-topbar`. `media_row` is the current media `ipad-topbar`, or `""` when `with_media` is false.
  - The stage follows the panel directly in the body.
  - Add `data-pull-close` to `goBtn`, `waBtn` and `kbdBtn`.
  - `<audio id='callAudio'>` moves out of the bar and sits just before the stage, so hiding the panel never affects it.
- `chrome.js`:
  - Replace the inline image/blob logic with `var sink = IpadUI.frameSink(canvas)`. Ack on arrival stays as it is, then `sink.push(ev.data)`.
  - `touchmove` scroll: once past the 6px tap threshold, call `scroller.add(dx * 2, dy * 2, pt.x, pt.y)`. `scroller = IpadUI.coalesce(function (dx, dy, x, y) { sendEvent({ action: "scroll", x: x, y: y, deltaX: dx, deltaY: dy }); })`.
  - Show the ripple at `touchstart`. Hide it as soon as `moved` becomes true.
  - When a `window` message makes `winBtn` visible with `msg.popup`, call `IpadUI.openBar()` so the user sees "Show chats".

- [ ] **Step 1: Write the failing tests**
  - Extend `test_chrome_and_whatsapp_routes_render_shell`. For `/whatsapp`, assert that `id='pullBar'` is in the HTML, that `html.index("pullBar") < html.index("mediaBtn") < html.index("chromeStage")`, and that `callAudio` comes after the closing `</div>` of `pullBar` (`html.index("callAudio") > html.index("pullTab")`). For `/chrome`, assert `"mediaBtn" not in html` and `"pullBar" in html`.
- [ ] **Step 2: Run and confirm they fail.**
- [ ] **Step 3: Implement** the markup and `chrome.js` changes above.
- [ ] **Step 4: Run the tests and confirm they pass:** `.venv/bin/pytest -v`, `.venv/bin/ruff check .`.
- [ ] **Step 5: Commit:** `feat: remote Chrome and WhatsApp controls in the pull-down panel, coalesced scrolling`

### Task 3: Desktop remote in the panel, binary frames with backpressure

**Files:**
- Modify: `src/ipad_hub/desktop_bridge.py` (`_desktop_html`, `_pump_frames`, `handle_ws`)
- Modify: `src/ipad_hub/static/desktop.js`
- Test: `tests/test_desktop_and_es5.py`

**Interfaces:**
- Consumes: `pull_bar`, `IpadUI.frameSink`, `IpadUI.coalesce`, and `FrameGate` from `ipad_hub.chrome_bridge` (reused as it is, not copied).
- Server:
  - Change the signature to `_pump_frames(bridge, ws, gate: FrameGate)`. For each newest frame, run `frame = gate.offer(frames[-1], time.monotonic())`, then `await ws.send_bytes(frame)` when `frame` is not `None`. The base64/JSON frame path goes away.
  - `handle_ws` creates `gate = FrameGate()`. Before `_apply_input`, a TEXT message with `{"action": "frameAck"}` sends `gate.ack(time.monotonic())` via `send_bytes` when it is not `None`.
  - Status messages stay JSON.
- Markup: `pull_bar("Desktop controls", row)`, where `row` is the current `ipad-topbar`. Add `data-pull-close` to `kbdBtn`.
- `desktop.js`:
  - Set `ws.binaryType = "blob"`. A non-string message → `send({action:"frameAck"})`, then `sink.push(ev.data)`, then `setStatus("")`. A string message → JSON status, as now.
  - One-finger drag `move`: go through `IpadUI.coalesce(function (dx, dy, x, y) { send({ action: "move", nx: x, ny: y }); })` and `add(0, 0, p.nx, p.ny)`.
  - `down`/`up`/`tap` stay immediate. On `touchend` while dragging, call `mover.flush()` before sending `up`, so no stale `move` arrives after the release.

- [ ] **Step 1: Write the failing tests**
  - `test_desktop_page_renders_shell`: also assert `"id='pullBar'" in html` and that `connectBtn` comes before `deskStage`.
  - `test_pump_frames_sends_binary_newest_frame_through_gate`:
    - Monkeypatch `asyncio.create_subprocess_exec` to return a fake proc. Its `stdout.read` yields one chunk with two JPEGs (`b"\xff\xd8A\xff\xd9\xff\xd8B\xff\xd9"`) and then `b""`, and it has `returncode = 0` and an async `wait`.
    - Use a fake bridge with `pw_fd=3` and `node_id=1`, and a fake ws with `closed=False` that records `send_bytes`/`send_json`.
    - After awaiting `_pump_frames(bridge, ws, FrameGate())`: `sent_bytes == [b"\xff\xd8B\xff\xd9"]` and `send_json` was never called.
  - `test_static_js_contains_no_post_es5_tokens` already covers the JS.
- [ ] **Step 2: Run and confirm they fail.**
- [ ] **Step 3: Implement** the server and client changes above.
- [ ] **Step 4: Run the tests and confirm they pass:** `.venv/bin/pytest -v`, `.venv/bin/ruff check .`.
- [ ] **Step 5: Commit:** `perf: binary desktop frames with one-in-flight backpressure; desktop controls in pull-down panel`

### Task 4: Video call page in the panel, call controls fade when idle

**Files:**
- Modify: `src/ipad_hub/signaling.py` (`_call_html`)
- Modify: `src/ipad_hub/static/call.js`, `src/ipad_hub/static/hub.css`
- Test: `tests/test_signaling.py`

**Interfaces:**
- Consumes: `pull_bar`, `IpadUI.openBar(pin)`, `IpadUI.closeBar()`.
- Markup: `pull_bar("Call controls", row)`, where `row` is the current `ipad-topbar` (Hub, title, link box, Copy, New link). This holds on both the LAN and the public app. The callbar and `#callStatus` get the class `ipad-fade`.
- CSS:
  - `.ipad-fade { transition: opacity 250ms; }`
  - `.ipad-idle .ipad-fade { opacity: 0; pointer-events: none; }`
  - Add the prefixed `-webkit-transition` too.
- `call.js`:
  - Add `ipad-idle` to the stage 5000ms after the last `touchstart` on the stage, and remove it on any stage `touchstart`.
  - Never go idle while not `Connected`, so status messages stay readable. Add the class only when the last status was `"Connected"`.
  - While waiting alone (`msg.peers === 1`): set the status to `"Waiting. Copy the link from the top panel"` and call `IpadUI.openBar(true)`. When the other person joins, call `IpadUI.closeBar()`.

- [ ] **Step 1: Write the failing tests**
  - `tests/test_signaling.py::test_call_page_puts_link_in_pull_panel_and_fades_controls`. On both the LAN app (`/call/abcdEFGH1234`) and the public app, assert:
    - `"id='pullBar'"` is in the HTML.
    - `html.index("pullBar") < html.index("shareUrlBox") < html.index("pullTab")`.
    - The callbar's class attribute contains `ipad-fade`.
  - Add a CSS assertion in `tests/test_pages.py`: the `.ipad-idle .ipad-fade {…}` block contains `pointer-events: none`.
- [ ] **Step 2: Run and confirm they fail.**
- [ ] **Step 3: Implement** the markup, CSS and `call.js` changes above.
- [ ] **Step 4: Run the tests and confirm they pass:** `.venv/bin/pytest -v`, `.venv/bin/ruff check .`.
- [ ] **Step 5: Commit:** `feat: call link in pull-down panel, call controls fade when idle`

### Task 5: Verify end-to-end and ship

- [ ] Full checks: `.venv/bin/ruff check .`, `.venv/bin/pytest -v`, `python -m build`.
- [ ] Local smoke test: start the hub (`./scripts/start_hub.sh`, or the owner's running hub after merge). In the built-in browser, emulate 768×1024 and 1024×768 with touch and open `/chrome`, `/whatsapp`, `/desktop` and `/call`. Check:
  - Only the tab shows at the top, and the stage fills the full height.
  - Tapping the tab opens the panel. Dragging it down partway and letting go settles it open or closed.
  - Touching the stage closes it without passing the tap to the page.
  - It auto-hides after 5s, but not while the URL field is focused.
  - Rotating keeps the stage full height and sends no extra `viewport` message.
  - Send screenshots to the user with SendUserFile.
- [ ] Ask the owner to try it on the real iPad Mini 2 (WhatsApp scrolling feel, desktop drag), since iOS 12 Safari cannot be emulated exactly.
- [ ] Ship per CLAUDE.md:
  - `git fetch origin`, then merge `origin/staging` into `staging-claude`, and merge this branch into it.
  - `git push origin HEAD:staging-claude`
  - `gh pr create --base staging --head staging-claude`
  - After CI auto-merges, close and reopen (or open) the `staging` → `main` PR and ask the owner before merging.
