/* ES5 shared touch and layout helpers for the hub pages (iOS 12.5.8 Safari, Android Chrome) */
(function () {
  var listeners = [];
  var timer = null;
  var HIDE_MS = 5000;

  // iOS Safari only shows :active pressed states when the page has a touchstart listener.
  document.addEventListener("touchstart", function () {}, true);

  function fit() {
    var stages = document.querySelectorAll(".ipad-stage");
    for (var i = 0; i < stages.length; i++) {
      var top = stages[i].getBoundingClientRect().top + (window.pageYOffset || 0);
      stages[i].style.height = Math.max(160, window.innerHeight - top) + "px";
    }
    for (var j = 0; j < listeners.length; j++) { listeners[j](); }
  }

  // During a rotation iOS 12 first reports the old size, so measure again once it settles.
  function schedule() {
    fit();
    if (timer) { clearTimeout(timer); }
    timer = setTimeout(fit, 400);
  }

  function nextFrame(fn) {
    if (window.requestAnimationFrame) { window.requestAnimationFrame(fn); } else { setTimeout(fn, 16); }
  }

  function settleOpen(dragPx, sheetPx, wasOpen) {
    if (Math.abs(dragPx) < 8) { return !wasOpen; }
    if (wasOpen) { return dragPx >= -0.25 * sheetPx; }
    return dragPx > 0.25 * sheetPx;
  }

  // Many touchmoves become one message per frame, so the link and the remote side never queue up.
  function coalesce(send) {
    var dx = 0;
    var dy = 0;
    var x = 0;
    var y = 0;
    var pending = false;
    function flush() {
      if (!pending) { return; }
      var sx = dx;
      var sy = dy;
      pending = false;
      dx = 0;
      dy = 0;
      send(sx, sy, x, y);
    }
    return {
      add: function (ddx, ddy, nx, ny) {
        dx += ddx;
        dy += ddy;
        x = nx;
        y = ny;
        if (!pending) {
          pending = true;
          nextFrame(flush);
        }
      },
      flush: flush
    };
  }

  // Decode one frame at a time and keep only the newest waiting, so the picture never lags behind.
  function frameSink(canvas) {
    var ctx = canvas.getContext("2d");
    var URLApi = window.URL || window.webkitURL;
    var img = new Image();
    var url = null;
    var next = null;
    function decode(blob) {
      url = URLApi.createObjectURL(blob);
      img.src = url;
    }
    function done() {
      if (url) { URLApi.revokeObjectURL(url); url = null; }
      if (next) { var b = next; next = null; decode(b); }
    }
    img.onload = function () {
      if (canvas.width !== img.width || canvas.height !== img.height) {
        canvas.width = img.width;
        canvas.height = img.height;
      }
      ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
      done();
    };
    img.onerror = done;
    return {
      push: function (blob) {
        if (url) { next = blob; } else { decode(blob); }
      }
    };
  }

  var bar = null;
  var tab = null;
  var sheet = null;
  var isOpen = false;
  var pinned = false;
  var hideTimer = null;

  function inside(el) {
    while (el) {
      if (el === bar) { return true; }
      el = el.parentNode;
    }
    return false;
  }

  function armHide() {
    if (hideTimer) { clearTimeout(hideTimer); }
    hideTimer = null;
    if (!isOpen || pinned) { return; }
    hideTimer = setTimeout(function () {
      var active = document.activeElement;
      if (active && active.tagName === "INPUT" && inside(active)) { armHide(); return; }
      setOpen(false);
    }, HIDE_MS);
  }

  function setOpen(open, pin) {
    if (!bar) { return; }
    isOpen = open;
    pinned = open && pin === true;
    bar.className = open ? "ipad-pull is-open" : "ipad-pull";
    bar.style.webkitTransform = "";
    bar.style.transform = "";
    // Overlays that sit at the top of the stage (status pill, self-view) move below the open panel.
    document.documentElement.style.setProperty("--pull-h", open ? sheet.offsetHeight + "px" : "0px");
    tab.setAttribute("aria-expanded", open ? "true" : "false");
    tab.setAttribute("aria-label", open ? "Hide controls" : "Show controls");
    if (!open) {
      var active = document.activeElement;
      if (active && inside(active) && active.blur) { active.blur(); }
    }
    armHide();
  }

  function initBar() {
    bar = document.getElementById("pullBar");
    if (!bar) { return; }
    tab = document.getElementById("pullTab");
    sheet = bar.firstChild;
    var startY = null;
    var sheetPx = 0;
    var dragPx = 0;

    tab.addEventListener("touchstart", function (ev) {
      startY = ev.targetTouches[0].clientY;
      sheetPx = sheet.offsetHeight;
      dragPx = 0;
      bar.className += " is-dragging";
      ev.preventDefault();
    }, false);
    tab.addEventListener("touchmove", function (ev) {
      if (startY === null) { return; }
      dragPx = ev.targetTouches[0].clientY - startY;
      var y = Math.max(-sheetPx, Math.min(0, (isOpen ? 0 : -sheetPx) + dragPx));
      bar.style.webkitTransform = "translate3d(0," + y + "px,0)";
      bar.style.transform = "translate3d(0," + y + "px,0)";
      ev.preventDefault();
    }, false);
    tab.addEventListener("touchend", function (ev) {
      if (startY === null) { return; }
      startY = null;
      setOpen(settleOpen(dragPx, sheetPx, isOpen));
      ev.preventDefault();
    }, false);
    tab.addEventListener("touchcancel", function () {
      startY = null;
      setOpen(isOpen, pinned);
    }, false);
    tab.addEventListener("click", function () { setOpen(!isOpen); }, false);

    bar.addEventListener("touchstart", armHide, false);
    bar.addEventListener("mousedown", armHide, false);
    bar.addEventListener("mousemove", armHide, false);
    bar.addEventListener("click", function (ev) {
      var el = ev.target;
      while (el && el !== bar) {
        if (el.getAttribute && el.getAttribute("data-pull-close") !== null) { setOpen(false); return; }
        el = el.parentNode;
      }
    }, false);

    // The touch that closes the panel stays here, so the remote page behind it never gets a stray tap.
    document.addEventListener("touchstart", function (ev) {
      if (isOpen && !inside(ev.target)) {
        setOpen(false);
        ev.stopPropagation();
        ev.preventDefault();
      }
    }, { capture: true, passive: false });

    // A mouse still fires click after a prevented mousedown, so that click is swallowed too.
    var swallowClick = false;
    document.addEventListener("mousedown", function (ev) {
      swallowClick = isOpen && !inside(ev.target);
      if (swallowClick) {
        setOpen(false);
        ev.stopPropagation();
        ev.preventDefault();
      }
    }, true);
    document.addEventListener("click", function (ev) {
      if (swallowClick) {
        swallowClick = false;
        ev.stopPropagation();
        ev.preventDefault();
      }
    }, true);
  }

  window.addEventListener("resize", schedule, false);
  window.addEventListener("orientationchange", schedule, false);
  document.addEventListener("DOMContentLoaded", schedule, false);
  document.addEventListener("DOMContentLoaded", initBar, false);

  window.IpadUI = {
    onLayout: function (fn) { listeners.push(fn); },
    refresh: schedule,
    settleOpen: settleOpen,
    coalesce: coalesce,
    frameSink: frameSink,
    openBar: function (pin) { setOpen(true, pin); },
    closeBar: function () { setOpen(false); }
  };
})();
