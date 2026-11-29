# WhatsApp Call In Its Own Safari Tab: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** When WhatsApp opens a call window (the "expand / open in new window" button next to Decline), the iPad shows it in its own Safari tab at full size, while the WhatsApp tab keeps showing the chats.

**Architecture:** Today one `/ws/chrome` connection shows one Chrome window and jumps between the chats page and the newest popup (`WindowPicker`). That changes to two connections, each with one job. The `/whatsapp` tab always shows the chats page and is told when a call window exists. A new `/whatsapp/call` tab (`/ws/chrome?window=call`) always shows the newest call window. The chats page is found by `openerId` from `Target.getTargets`, not by list order.

**Tech Stack:** Python 3.11+, aiohttp, Chrome DevTools Protocol (Chrome 158 headless), strict ES5 browser JS for iOS 12 Safari, pytest plus node-run JS tests.

**Spec:** the owner's report in chat (2026-11-29), quoted in *Context* below. Also follows `AGENTS.md` and `CLAUDE.md`.

## Context

PR #29 (merged into `staging`) re-applies the iPad size when a window goes fullscreen. The owner tested and reports that the call still won't expand. Tapping WhatsApp's "expand the video call in another tab" button freezes the view. The owner suspects the hub tries to show two Chrome tabs in one Safari viewport. What they asked for:

- When the expand button opens a new Chrome tab or window, show only that call window in a **separate** Safari tab or page.
- Keep WhatsApp chats in the original tab, so chats and the call work as two separate apps.
- Trigger this only when a call window opens.

Facts from the code that shape the design:
- `ChromeSessionManager.ensure_started()` returns the **first** page in `/json/list`. Chrome lists the newest page first. If any page reconnects while a call window is open, it can take the call window for the chats page. That is a likely cause of the freeze and a real bug for the new tab.
- `WindowPicker` ignores windows that existed before the socket connected. A call tab opened *after* the call window would never show it.
- `wait_for_switch` keeps only the chats page awake. A first call window that opened the expanded one is not kept awake.
- `list_pages()` keeps only `type == "page"`. If WhatsApp's expanded window is a different target type (Document Picture-in-Picture, for example), the hub never sees it.
- iOS 12 Safari opens a new tab only from a tap handler. The chats tab therefore shows a tap-to-open banner and button; it cannot open the tab on its own.
- `/api/media/offer` keeps one iPad media session and closes the old one. The call tab can carry its own Start iPad audio, mic and camera controls and take the call's media over from the chats tab. This matters because iOS suspends media in a background tab.

## Global Constraints

- Browser JS in `src/ipad_hub/static/` stays strict ES5 (`tests/test_desktop_and_es5.py` guards this).
- No env vars; configuration stays CLI flags.
- Never run state-changing JavaScript or CDP commands on the live Chrome (port 9222). Read-only inspection only (`/json/list`, `Target.getTargets`, `Browser.getWindowForTarget`). Experiments use a throwaway Chrome on a spare port (9334) with a temp profile.
- Work from a fresh worktree off `origin/staging`. PR from `staging-claude` into `staging`, and ask before merging `staging` → `main`.
- Checks: `.venv/bin/ruff check .` and `PYTHONPATH=src .venv/bin/pytest -v`. `PYTHONPATH=src` is needed because the shared venv imports the main checkout's `src`.
- New Safari tab name: `ipadhub-call`. New route: `/whatsapp/call`. New socket query: `window=call`.

## Review Focus

1. **The call tab opens before the call window exists, or after it closes.** Expected: it says "Waiting for the call window…" and shows it as soon as it appears, with no error loop. → Task 2 test `test_call_mode_waits_then_follows_new_window`.
2. **The chats tab reloads while a call window is open.** Expected: it still shows the chats page, not the call. → Task 1 test `test_split_windows_finds_main_by_opener_not_order`.
3. **The expand button opens a second window from the first call window.** Expected: the call tab moves to the newest window, and the older window stays awake. → Task 2 tests `test_call_mode_follows_newest_popup` and `test_keep_awake_targets_every_other_window`.
4. **The expanded window is not `type: "page"`.** Expected: it is still shown. → Task 0 records the real type; Task 1 includes it in `split_windows` with a test.
5. **The owner taps the banner twice, or taps the button while the call tab is already open.** Expected: the same Safari tab is reused (named target), not a pile of tabs. → Task 4 test `test_open_call_tab_reuses_named_tab`.

---

### Task 0: Observe what the expand button really creates (owner plus read-only script)

**Files:**
- Create (scratchpad only, not committed): `watch_targets.py`

- [ ] **Step 1:** Write a read-only script for the live browser socket (`/json/version` → `webSocketDebuggerUrl`). Every 0.5 s it sends `Target.getTargets` and, for each new target, `Browser.getWindowForTarget`. It logs a line for each target that appears or disappears: `type`, `targetId`, `openerId`, `url`, `title`, window bounds and state. It sends no other commands.
- [ ] **Step 2:** Run it in the background. Ask the owner to place a WhatsApp video call on the iPad and tap the expand button next to Decline.
- [ ] **Step 3:** Record in the shared notes folder: how many windows open (the small call view and the expanded view), their `type`s, which has an `openerId`, and whether the first one closes. Decision rule:
  - A non-`page` type (e.g. `other` or a picture-in-picture type) gets added to `WINDOW_TYPES` in Task 1.
  - If the small call view is in-page (no new target), the call tab only ever shows the expanded window. That is fine; nothing changes.

### Task 1: Find the chats page by opener, list call windows

**Files:**
- Modify: `src/ipad_hub/chrome_bridge.py` (`ChromeSessionManager.ensure_started`, `list_pages`; new `split_windows`, `ChromeSessionManager.windows`)
- Test: `tests/test_chrome_bridge.py`

**Interfaces:**
- Produces: `WINDOW_TYPES: tuple[str, ...] = ("page",)`, plus anything Task 0 found.
- Produces: `split_windows(targets: list[dict], port: int) -> tuple[dict | None, list[dict]]`. Input is `Target.getTargets` `targetInfos`. It returns `(main, popups)`. Each dict has `id`, `title`, `url`, `webSocketDebuggerUrl` (`ws://127.0.0.1:{port}/devtools/page/{targetId}`), matching what the handler uses today. `main` is the first window-type target with no `openerId`. `popups` are window-type targets with an `openerId`, in input order.
- Produces: `async ChromeSessionManager.windows() -> tuple[dict | None, list[dict]]`. It sends one `Target.getTargets` over the browser socket and returns `(None, [])` on error.

- [ ] **Step 1: Write the failing tests**

```python
def test_split_windows_finds_main_by_opener_not_order():
    from ipad_hub.chrome_bridge import split_windows
    infos = [
        {"targetId": "P", "type": "page", "openerId": "M", "url": "https://web.whatsapp.com/call", "title": "Call"},
        {"targetId": "W", "type": "service_worker", "url": "https://web.whatsapp.com/sw.js", "title": ""},
        {"targetId": "M", "type": "page", "url": "https://web.whatsapp.com/", "title": "WhatsApp"},
    ]
    main, popups = split_windows(infos, 9222)
    assert main["id"] == "M" and main["webSocketDebuggerUrl"] == "ws://127.0.0.1:9222/devtools/page/M"
    assert [p["id"] for p in popups] == ["P"]
    assert split_windows([], 9222) == (None, [])
```

Also add `test_manager_windows_reads_target_infos`. It uses `fake_cdp`, extended so that `/browser` answers `Target.getTargets` with the list above. It asserts `await mgr.windows()` returns main `M` and popups `[P]`.

- [ ] **Step 2:** Run `PYTHONPATH=src .venv/bin/pytest tests/test_chrome_bridge.py -k "split_windows or manager_windows" -v`. Expected: FAIL (ImportError / AttributeError).
- [ ] **Step 3:** Implement `split_windows` and `windows()`. Make `ensure_started()` return `main["webSocketDebuggerUrl"]` from `windows()`, keeping its existing launch-and-retry loop.
- [ ] **Step 4:** Run the same command. Expected: PASS. Then run the full suite; it must stay green.
- [ ] **Step 5:** Commit `fix: find the WhatsApp chats page by opener, not list order`.

### Task 2: Two socket modes, chats and call

**Files:**
- Modify: `src/ipad_hub/chrome_bridge.py` (replace `WindowPicker` and its `switchWindow` / `prefer_main` path; `handle_ws_chrome`, `wait_for_switch`, `poll_for_switch`)
- Test: `tests/test_chrome_bridge.py` (replace `test_window_picker_follows_new_windows_ignores_old_and_can_pin_main`)

**Interfaces:**
- Consumes: `ChromeSessionManager.windows()` from Task 1.
- Produces: `pick_window(mode: str, main: dict | None, popups: list[dict]) -> dict | None`. For `"main"` it returns `main`. For `"call"` it returns `popups[-1]` or `None`.
- Produces: `keep_awake_ids(shown_id: str, main: dict | None, popups: list[dict]) -> list[str]`. These are all window ids except the one shown.
- Produces the socket message `{"type": "window", "mode": "main"|"call", "showing": bool, "hasPopup": bool, "title": str}`. The server sends it on connect and whenever `hasPopup` or the shown target changes. `/ws/chrome?window=call` selects call mode; anything else is main.

- [ ] **Step 1: Write the failing tests**

```python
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
```

Also add the async `test_call_mode_waits_then_follows_new_window`. It uses `aiohttp_client`, with `mgr.windows` monkeypatched to return no popups first and then one popup, and `mgr.ensure_started` / `grant_whatsapp_permissions` stubbed. It connects `/ws/chrome?window=call`. The first JSON message must be `showing: False`. After the popup appears, it must be `showing: True` with the popup's title.

- [ ] **Step 2:** Run `PYTHONPATH=src .venv/bin/pytest tests/test_chrome_bridge.py -k "mode or keep_awake" -v`. Expected: FAIL.
- [ ] **Step 3:** Implement. The handler loop calls `mgr.windows()` and `pick_window(mode, ...)`.
  - **No target in call mode:** send `showing: False` and poll every 0.5 s. Do not break the loop.
  - **Keep-awake:** while showing a target, send `Page.setWebLifecycleState {"state": "active"}` every 2 s to each `keep_awake_ids` target. Reuse the current `wait_for_switch` loop, one socket per target, plus `Emulation.setFocusEmulationEnabled` on the shown one.
  - **Main mode:** re-send the window message whenever `hasPopup` changes, without reattaching.
  - **Unchanged:** `apply_view`, `view_fix`, `FrameGate`, `watch_hang` and the notification hook (main mode only).
  - **Removed:** the `switchWindow` action and `WindowPicker`.
- [ ] **Step 4:** Run the same command. Expected: PASS. Run the full suite.
- [ ] **Step 5:** Commit `feat: separate chats and call-window modes for the Chrome socket`.

### Task 3: `/whatsapp/call` page

**Files:**
- Modify: `src/ipad_hub/chrome_bridge.py` (`_chrome_shell_html` gains `window_mode: str = "main"`; new route `/whatsapp/call`)
- Test: `tests/test_chrome_bridge.py`

**Interfaces:**
- Produces: `window.IPAD_CHROME_WINDOW = 'call'` in the call page's HTML, with no initial URL. Media controls are on (`with_media=True`). The panel has no URL bar, Go, WhatsApp or Keyboard buttons. It keeps Hub, Restart, the media row and a new `<button id='chatsBtn'>Back to chats</button>`. The `/whatsapp` page's `winBtn` label becomes "Open call".

- [ ] **Step 1: Write the failing test** `test_whatsapp_call_page_renders_call_mode_with_media`. `GET /whatsapp/call` returns 200. The HTML contains `IPAD_CHROME_WINDOW = 'call'`, `id='mediaBtn'`, `id='chatsBtn'` and `/static/chrome.js`, and does not contain `id='urlInput'`. `GET /whatsapp` still has `id='winBtn'` and no `chatsBtn`.
- [ ] **Step 2:** Run it. Expected: FAIL (404).
- [ ] **Step 3:** Implement the route and the HTML switch. Make sure `chrome.js` tolerates the missing `urlInput`, `goBtn`, `waBtn` and `kbdBtn` elements; Task 4 tests this.
- [ ] **Step 4:** Run it. Expected: PASS. Then run the full suite.
- [ ] **Step 5:** Commit `feat: WhatsApp call page for its own Safari tab`.

### Task 4: `chrome.js` opens and drives the call tab

**Files:**
- Modify: `src/ipad_hub/static/chrome.js`
- Test: `tests/test_remote_touch_js.py`, reusing its node `STUBS`. Add `window.open` and `window.close` stubs that record calls.

**Interfaces:**
- Consumes: the window message from Task 2 and `IPAD_CHROME_WINDOW` from Task 3.
- Behaviour:
  - The socket URL adds `window=call` when `window.IPAD_CHROME_WINDOW === "call"`.
  - **Main tab:** on `hasPopup` turning true, show the green banner "Call window opened. Tap to open it." with action `openCallTab`, and show `winBtn`. `winBtn.onclick = openCallTab`. `openCallTab()` calls `window.open("/whatsapp/call", "ipadhub-call")`.
  - **Call tab:** with `showing: false`, the banner reads "Waiting for the call window…". `chatsBtn` calls `window.close()`; if the tab stays open after 300 ms, it sets `location.href = "/whatsapp"`.
  - Null-guard every element `getElementById` may not find on the call page.

- [ ] **Step 1: Write the failing tests**
  - `test_open_call_tab_reuses_named_tab`: feed `{"type":"window","mode":"main","showing":true,"hasPopup":true}`, click the banner, then click `winBtn`. Assert both `window.open` calls are `["/whatsapp/call", "ipadhub-call"]`.
  - `test_call_tab_uses_call_socket_and_waits`: with `IPAD_CHROME_WINDOW = "call"`, the socket URL ends in `?window=call`. After `showing:false`, the banner text starts with "Waiting for the call window".
- [ ] **Step 2:** Run `PYTHONPATH=src .venv/bin/pytest tests/test_remote_touch_js.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement in ES5.
- [ ] **Step 4:** Run it plus `tests/test_desktop_and_es5.py`. Expected: PASS. Then run the full suite and ruff.
- [ ] **Step 5:** Commit `feat: open the WhatsApp call in its own Safari tab`.

### Task 5: End-to-end check, ship, owner test

- [ ] **Step 1:** Start the throwaway Chrome on 9334 with the test pages: `main.html` opens a popup, and the popup has a button that opens a second window. Drive both sockets in one script: `/ws/chrome` and `/ws/chrome?window=call`, both through `TestClient` with `ensure_started` pointed at 9334, as in the PR #29 check. Expected:
  - The chats socket's frames stay on `main.html`, and its `hasPopup` goes true.
  - The call socket shows the popup, then the second window, at the stage size in portrait and in landscape.
  - The older popup still answers `Runtime.evaluate("1")`.
- [ ] **Step 2:** Run ruff and the full pytest suite. Push `HEAD:staging-claude` and open a PR into `staging`.
- [ ] **Step 3:** After CI merges, the owner places a call on the iPad, taps expand and taps "Call window opened". Expected: a second Safari tab shows the call full-screen with working iPad audio, and the first tab still shows the chats. Then ask before merging `staging` → `main`.

## Verification

- `.venv/bin/ruff check .` and `PYTHONPATH=src .venv/bin/pytest -v` pass.
- The Task 5 Step 1 script passes against the throwaway Chrome.
- The owner confirms on the iPad: chats in one tab, the expanded call full-size in the other, with audio and camera.
