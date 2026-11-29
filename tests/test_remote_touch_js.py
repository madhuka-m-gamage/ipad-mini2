import json
import shutil
import subprocess
from pathlib import Path

import pytest

CHROME_JS = Path("src/ipad_hub/static/chrome.js").read_text()
DESKTOP_JS = Path("src/ipad_hub/static/desktop.js").read_text()
CALL_JS = Path("src/ipad_hub/static/call.js").read_text()

STUBS = """
var out = {}; var sent = []; var els = {};
function makeEl() {
  return { handlers: {}, style: {}, value: "", textContent: "", className: "", width: 100, height: 100,
           addEventListener: function (t, fn) { this.handlers[t] = fn; }, children: [],
           appendChild: function (c) { this.children.push(c); },
           getBoundingClientRect: function () { return { left: 0, top: 0, width: 100, height: 100 }; },
           focus: function () { this.focused = true; }, blur: function () { this.focused = false; },
           setSelectionRange: function () {}, classList: { toggle: function () {} } };
}
var document = { getElementById: function (id) { return (els[id] = els[id] || makeEl()); },
                 createElement: makeEl, body: makeEl(), execCommand: function () {},
                 addEventListener: function () {} };
function WebSocket() { window.lastWs = this; this.readyState = 1; this.send = function (m) { sent.push(JSON.parse(m).action); }; }
function XMLHttpRequest() {
  this.open = function () {};
  this.send = function () {
    this.readyState = 4; this.status = 200; this.responseText = '{"ok":true}';
    if (this.onreadystatechange) { this.onreadystatechange(); }
  };
}
var reloaded = 0; var confirmAnswer = true;
function confirm() { return confirmAnswer; }
var window = { location: { protocol: "http:", host: "x", pathname: "/call/abc", reload: function () { reloaded++; } }, addEventListener: function () {}, confirm: confirm,
  IpadUI: { openBar: function () { out.barOpened = true; }, refresh: function () {}, frameSink: function () { return { push: function () {} }; }, onLayout: function () {},
            coalesce: function (fn) {
              var last = null;
              return { add: function (a, b, x, y) { last = [a, b, x, y]; },
                       flush: function () { if (last) { fn.apply(null, last); last = null; } } };
            } },
  IpadCamera: { describe: function () { return ""; } } };
var navigator = {};
function touch(x, y) {
  var t = { clientX: x, clientY: y };
  return { touches: [t], changedTouches: [t], preventDefault: function () {} };
}
var lift = { touches: [], changedTouches: [{ clientX: 50, clientY: 50 }], preventDefault: function () {} };
"""


def run_js(script_under_test: str, body: str) -> dict:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    script = ("(function () {" + STUBS + script_under_test + body
              + "console.log(JSON.stringify(out)); process.exit(0);})();")
    return json.loads(subprocess.run([node, "-e", script], capture_output=True, text=True, check=True).stdout)


def test_chrome_forgets_a_cancelled_touch():
    out = run_js(CHROME_JS, """
      var c = els.chromeCanvas.handlers;
      c.touchstart(touch(10, 10)); c.touchcancel(lift); c.touchend(lift);
      out.sent = sent;
    """)
    assert out["sent"] == []


def test_desktop_cancelled_drag_releases_the_button_and_forgets_the_touch():
    out = run_js(DESKTOP_JS, """
      els.connectBtn.onclick();
      var c = els.deskCanvas.handlers;
      c.touchstart(touch(10, 10)); c.touchmove(touch(40, 40)); c.touchcancel(lift);
      out.drag = sent.slice(); sent = [];
      c.touchend(lift);
      c.touchstart(touch(10, 10)); c.touchcancel(lift); c.touchend(lift);
      out.after = sent;
    """)
    assert out["drag"] == ["down", "move", "up"]
    assert out["after"] == []


def test_copy_link_releases_focus_so_the_panel_can_auto_hide():
    out = run_js(CALL_JS, """
      els.copyBtn.onclick();
      out.focused = els.shareUrlBox.focused;
    """)
    assert out["focused"] is False


def test_chrome_restart_button_asks_first_then_restarts_and_reloads():
    out = run_js(CHROME_JS, """
      confirmAnswer = false; els.restartBtn.onclick(); out.declined = sent.slice();
      confirmAnswer = true; els.restartBtn.onclick(); out.accepted = sent.slice();
      window.lastWs.onmessage({ data: JSON.stringify({ type: "restarted" }) });
      out.reloaded = reloaded;
    """)
    assert out["declined"] == []
    assert out["accepted"] == ["restartTab"]
    assert out["reloaded"] == 1


def test_chrome_hung_message_offers_restart_from_the_banner():
    out = run_js(CHROME_JS, """
      window.lastWs.onmessage({ data: JSON.stringify({ type: "hung" }) });
      var banner = document.body.children[document.body.children.length - 2];
      out.opened = !!out.barOpened;
      out.banner = banner.textContent;
      banner.onclick(); out.sent = sent.slice();
    """)
    assert out["opened"] is True
    assert "not responding" in out["banner"]
    assert out["sent"] == ["restartTab"]


CALL_TAB_STUBS = """
var timers = []; var setTimeout = function (f) { timers.push(f); return timers.length; };
var clearTimeout = function () {};
var opened = []; window.open = function (u, n) { opened.push([u, n]); return {}; };
var closed = 0; window.close = function () { closed++; };
var urls = []; WebSocket = function (u) { urls.push(u); window.lastWs = this; this.readyState = 1;
                                          this.send = function (m) { sent.push(JSON.parse(m)); }; };
var state = { type: "window", mode: "main", showing: true, hasPopup: true, title: "" };
function feed(msg) { window.lastWs.onmessage({ data: JSON.stringify(msg) }); }
"""
CALL_PAGE = """
window.IPAD_CHROME_WINDOW = "call";
var get = document.getElementById;
var gone = { urlInput: 1, goBtn: 1, backBtn: 1, waBtn: 1, kbdBtn: 1, winBtn: 1 };
document.getElementById = function (id) { return gone[id] ? null : get(id); };
"""


def test_open_call_tab_reuses_named_tab():
    out = run_js(CALL_TAB_STUBS + CHROME_JS, """
      feed(state);
      var banner = document.body.children[0];
      out.text = banner.textContent;
      banner.onclick(); els.winBtn.onclick();
      out.opened = opened; out.shown = els.winBtn.style.display;
      feed({ type: "window", mode: "main", showing: true, hasPopup: false, title: "" });
      out.gone = els.winBtn.style.display; out.banner = banner.style.display;
    """)
    assert out["text"] == "Call window opened. Tap to open it."
    assert out["opened"] == [["/whatsapp/call", "ipadhub-call"]] * 2
    assert out["shown"] == "" and out["gone"] == "none" and out["banner"] == "none"


def test_call_tab_uses_call_socket_waits_and_goes_back_to_chats():
    out = run_js(CALL_TAB_STUBS + CALL_PAGE + CHROME_JS, """
      var banner = document.body.children[0];
      feed({ type: "window", mode: "call", showing: false, hasPopup: false, title: "" });
      out.url = urls[0]; out.waiting = banner.textContent;
      feed({ type: "window", mode: "call", showing: true, hasPopup: true, title: "Call" });
      out.hidden = banner.style.display;
      feed({ type: "url", url: "https://web.whatsapp.com/call" });
      els.restartBtn.onclick();
      out.restart = sent[sent.length - 1];
      els.chatsBtn.onclick(); out.closed = closed;
      timers[timers.length - 1](); out.href = window.location.href;
    """)
    assert out["url"].endswith("/ws/chrome?window=call")
    assert out["waiting"].startswith("Waiting for the call window")
    assert out["hidden"] == "none"
    assert out["restart"] == {"action": "restartTab", "url": "https://web.whatsapp.com"}
    assert out["closed"] == 1 and out["href"] == "/whatsapp"


def test_dropped_tab_reconnects_when_visible_without_renavigating():
    stubs = CALL_TAB_STUBS + """
      var onVisible = null;
      document.addEventListener = function (t, fn) { if (t === "visibilitychange") { onVisible = fn; } };
      window.IPAD_CHROME_INITIAL = "https://web.whatsapp.com";
    """
    out = run_js(stubs + CHROME_JS, """
      document.hidden = true;
      window.lastWs.onclose();
      while (timers.length) { timers.shift()(); }
      out.whileHidden = urls.length;
      document.hidden = false;
      onVisible();
      out.urls = urls;
      onVisible();
      out.count = urls.length;
      window.lastWs.onclose();
      while (timers.length) { timers.shift()(); }
      out.again = urls.length;
    """)
    assert out["whileHidden"] == 1
    assert out["urls"][0].endswith("?initial=https%3A%2F%2Fweb.whatsapp.com")
    assert out["urls"][1].endswith("/ws/chrome")
    assert out["count"] == 2 and out["again"] == 3
