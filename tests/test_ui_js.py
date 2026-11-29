import json
import shutil
import subprocess
from pathlib import Path

import pytest

UI_JS = Path("src/ipad_hub/static/ui.js").read_text()

STUBS = """
var out = {};
var frames = [];
function requestAnimationFrame(fn) { frames.push(fn); return frames.length; }
function runFrames() { var f = frames; frames = []; for (var i = 0; i < f.length; i++) { f[i](); } }
var window = { addEventListener: function () {}, innerHeight: 1024, pageYOffset: 0,
               requestAnimationFrame: requestAnimationFrame };
var document = { addEventListener: function () {}, querySelectorAll: function () { return []; },
                 getElementById: function () { return null; } };
"""


def run_js(body: str) -> dict:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    script = "(function () {" + STUBS + UI_JS + body + "console.log(JSON.stringify(out));})();"
    return json.loads(subprocess.run([node, "-e", script], capture_output=True, text=True, check=True).stdout)


def test_settle_open_rules():
    out = run_js("""
      var s = window.IpadUI.settleOpen;
      out.r = [s(3, 120, false), s(3, 120, true), s(40, 120, false), s(20, 120, false),
               s(-40, 120, true), s(-20, 120, true)];
    """)
    assert out["r"] == [True, False, True, False, False, True]


def test_coalesce_sends_one_summed_update_per_frame():
    out = run_js("""
      var sent = [];
      var c = window.IpadUI.coalesce(function (dx, dy, x, y) { sent.push([dx, dy, x, y]); });
      c.add(2, 3, 10, 10); c.add(4, 5, 20, 30);
      out.before = sent.length; out.queued = frames.length;
      runFrames();
      out.first = sent.slice();
      c.add(1, 1, 5, 5); runFrames();
      out.second = sent[1];
      c.add(2, 2, 7, 7); c.flush();
      out.flushed = sent[2];
      runFrames();
      out.total = sent.length;
    """)
    assert out["before"] == 0 and out["queued"] == 1
    assert out["first"] == [[6, 8, 20, 30]]
    assert out["second"] == [1, 1, 5, 5]
    assert out["flushed"] == [2, 2, 7, 7] and out["total"] == 3


def test_frame_sink_decodes_one_and_keeps_only_newest():
    out = run_js("""
      var imgs = []; var n = 0; var revoked = []; var drawn = 0;
      function Image() { imgs.push(this); }
      window.Image = Image;
      window.URL = { createObjectURL: function (b) { n += 1; return "u" + n + ":" + b; },
                     revokeObjectURL: function (u) { revoked.push(u); } };
      var canvas = { width: 0, height: 0, getContext: function () { return { drawImage: function () { drawn++; } }; } };
      var sink = window.IpadUI.frameSink(canvas);
      sink.push("a"); sink.push("b"); sink.push("c");
      var img = imgs[0];
      out.firstSrc = img.src;
      img.width = 800; img.height = 600; img.onload();
      out.nextSrc = img.src; out.revoked = revoked.slice(); out.drawn = drawn;
      out.size = [canvas.width, canvas.height];
    """)
    assert out["firstSrc"] == "u1:a"
    assert out["nextSrc"] == "u2:c"
    assert out["revoked"] == ["u1:a"] and out["drawn"] == 1 and out["size"] == [800, 600]


BAR_DOM = """
  function el() {
    return { handlers: {}, className: "ipad-pull", style: {}, attrs: {}, parentNode: null,
             addEventListener: function (t, fn) { this.handlers[t] = fn; },
             setAttribute: function (k, v) { this.attrs[k] = v; } };
  }
  var bar = el(); var tab = el();
  bar.firstChild = { offsetHeight: 120, parentNode: bar };
  var docHandlers = {}; var rootProps = {};
  document.getElementById = function (id) { return id === "pullBar" ? bar : id === "pullTab" ? tab : null; };
  document.addEventListener = function (t, fn) { (docHandlers[t] = docHandlers[t] || []).push(fn); };
  document.documentElement = { style: { setProperty: function (k, v) { rootProps[k] = v; } } };
  function touch(y) { return { touches: [{ clientY: y }], targetTouches: [{ clientY: y }], preventDefault: function () {} }; }
"""


def run_with_bar(body: str) -> dict:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    script = ("(function () {" + STUBS + BAR_DOM + UI_JS
              + "var ready = docHandlers.DOMContentLoaded; for (var i = 0; i < ready.length; i++) { ready[i](); }"
              + body + "console.log(JSON.stringify(out));})();")
    return json.loads(subprocess.run([node, "-e", script], capture_output=True, text=True, check=True).stdout)


def test_cancelled_tab_drag_leaves_no_half_open_panel():
    out = run_with_bar("""
      tab.handlers.touchstart(touch(10));
      tab.handlers.touchmove(touch(60));
      out.dragging = bar.style.transform;
      tab.handlers.touchcancel(touch(60));
      out.cls = bar.className; out.transform = bar.style.transform;
    """)
    assert out["dragging"] != ""
    assert out["cls"] == "ipad-pull" and out["transform"] == ""


def test_open_panel_publishes_its_height_for_overlays_below_it():
    out = run_with_bar("""
      window.IpadUI.openBar(true); out.open = rootProps["--pull-h"];
      window.IpadUI.closeBar(); out.closed = rootProps["--pull-h"];
    """)
    assert out["open"] == "120px" and out["closed"] == "0px"


def test_mouse_click_outside_closes_panel_without_clicking_the_page():
    out = run_with_bar("""
      var log = [];
      function ev(target) {
        return { target: target, preventDefault: function () { log.push("prevent"); },
                 stopPropagation: function () { log.push("stop"); } };
      }
      function fire(type, e) { var f = docHandlers[type] || []; for (var i = 0; i < f.length; i++) { f[i](e); } }
      var outside = { parentNode: null };
      window.IpadUI.openBar(true);
      fire("mousedown", ev(outside));
      out.cls = bar.className;
      log = []; fire("click", ev(outside)); out.swallowed = log.slice();
      log = []; fire("mousedown", ev(outside)); fire("click", ev(outside)); out.next = log.slice();
    """)
    assert out["cls"] == "ipad-pull"
    assert out["swallowed"] == ["stop", "prevent"]
    assert out["next"] == []


def test_mouse_activity_in_the_panel_restarts_auto_hide():
    out = run_with_bar("""
      var armed = 0;
      window.IpadUI.openBar();
      setTimeout = function () { armed++; return armed; };
      clearTimeout = function () {};
      bar.handlers.mousemove({}); bar.handlers.mousedown({});
      out.armed = armed;
    """)
    assert out["armed"] == 2
