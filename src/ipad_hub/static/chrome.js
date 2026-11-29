/* ES5 Remote Chrome & WhatsApp Web canvas controller for iOS 12.5.8 Safari */
(function () {
  var canvas = document.getElementById("chromeCanvas");
  var urlInput = document.getElementById("urlInput");
  var goBtn = document.getElementById("goBtn");
  var backBtn = document.getElementById("backBtn");
  var waBtn = document.getElementById("waBtn");
  var kbdBtn = document.getElementById("kbdBtn");
  var kbdProxy = document.getElementById("kbdProxy");
  var winBtn = document.getElementById("winBtn");
  var restartBtn = document.getElementById("restartBtn");
  var chatsBtn = document.getElementById("chatsBtn");
  var callTab = window.IPAD_CHROME_WINDOW === "call";
  var hadPopup = false;

  var proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  var q = callTab ? "?window=call" : window.IPAD_CHROME_INITIAL
    ? "?initial=" + encodeURIComponent(window.IPAD_CHROME_INITIAL)
    : "";
  var wsUrl = proto + "//" + window.location.host + "/ws/chrome";
  var ws = null;
  var sink = window.IpadUI.frameSink(canvas);

  function onMessage(ev) {
    if (typeof ev.data !== "string") {
      // Ack on arrival so the next frame travels while this one decodes; only the newest waits.
      sendEvent({ action: "frameAck" });
      sink.push(ev.data);
      return;
    }
    var msg = JSON.parse(ev.data);
    if (msg.type === "url" && urlInput && document.activeElement !== urlInput) {
      urlInput.value = msg.url;
    } else if (msg.type === "restarted") {
      window.location.reload();
    } else if (msg.type === "hung") {
      showBanner("The remote page is not responding. Tap here to restart it.", false, restartTab);
      window.IpadUI.openBar();
    } else if (msg.type === "notify") {
      showBanner(msg.title + (msg.body ? ": " + msg.body : ""), msg.call);
    } else if (msg.type === "window") {
      if (callTab) {
        if (msg.showing) {
          banner.style.display = "none";
        } else {
          showBanner("Waiting for the call window\u2026", false, null, true);
        }
      } else {
        winBtn.style.display = msg.hasPopup ? "" : "none";
        if (msg.hasPopup && !hadPopup) {
          showBanner("Call window opened. Tap to open it.", true, openCallTab);
        } else if (!msg.hasPopup && hadPopup) {
          banner.style.display = "none";
        }
        hadPopup = msg.hasPopup;
      }
      window.IpadUI.refresh();
    }
  }

  var banner = document.createElement("div");
  banner.className = "ipad-banner";
  banner.style.display = "none";
  document.body.appendChild(banner);
  var bannerTimer = null;
  var bannerAction = null;

  function showBanner(text, isCall, action, stay) {
    bannerAction = action || null;
    banner.textContent = text;
    banner.style.background = isCall ? "#1f9d55" : "#2c3b53";
    banner.style.display = "block";
    if (bannerTimer) { clearTimeout(bannerTimer); }
    if (stay) { return; }
    bannerTimer = setTimeout(function () { banner.style.display = "none"; }, action ? 30000 : isCall ? 15000 : 6000);
  }
  banner.onclick = function () {
    banner.style.display = "none";
    if (bannerAction) { bannerAction(); }
  };

  // A named target, so a second tap goes back to the same Safari tab.
  function openCallTab() {
    window.open("/whatsapp/call", "ipadhub-call");
  }

  function restartTab() {
    var url = callTab ? "https://web.whatsapp.com" : urlInput.value || window.IPAD_CHROME_INITIAL || "";
    sendEvent({ action: "restartTab", url: url });
  }

  function sendEvent(obj) {
    if (ws && ws.readyState === 1) {
      ws.send(JSON.stringify(obj));
    }
  }

  // Ask the remote Chrome for a page the size of the stage, so it reflows on rotation and draws 1:1.
  var stage = document.getElementById("chromeStage");
  var sentW = 0;
  var sentH = 0;
  function syncViewport() {
    var w = stage.clientWidth;
    var h = stage.clientHeight;
    var active = document.activeElement;
    if (active && active.tagName === "INPUT" && sentW) { return; }
    if (!w || !h || (w === sentW && h === sentH) || !ws || ws.readyState !== 1) { return; }
    sentW = w;
    sentH = h;
    sendEvent({ action: "viewport", width: w, height: h });
  }
  window.IpadUI.onLayout(syncViewport);

  // iOS drops the socket of a background tab, so reconnect once this tab is on screen again.
  var dropped = false;
  function connect(url) {
    dropped = false;
    ws = new WebSocket(url);
    ws.binaryType = "blob";
    ws.onmessage = onMessage;
    ws.onopen = function () { sentW = 0; sentH = 0; syncViewport(); };
    ws.onclose = function () {
      dropped = true;
      setTimeout(reconnect, 1000);
    };
  }
  function reconnect() {
    if (dropped && !document.hidden) { connect(wsUrl + (callTab ? q : "")); }
  }
  document.addEventListener("visibilitychange", reconnect, false);

  connect(wsUrl + q);

  function toCanvasCoords(clientX, clientY) {
    var rect = canvas.getBoundingClientRect();
    var x = Math.round(((clientX - rect.left) / rect.width) * canvas.width);
    var y = Math.round(((clientY - rect.top) / rect.height) * canvas.height);
    return { x: Math.max(0, Math.min(canvas.width, x)), y: Math.max(0, Math.min(canvas.height, y)) };
  }

  var ripple = document.createElement("div");
  ripple.style.cssText = "position:fixed;width:44px;height:44px;margin:-22px 0 0 -22px;border-radius:22px;" +
    "background:rgba(38,99,235,0.45);pointer-events:none;display:none;z-index:40";
  document.body.appendChild(ripple);
  var rippleTimer = null;

  function showRipple(x, y) {
    ripple.style.left = x + "px";
    ripple.style.top = y + "px";
    ripple.style.display = "block";
    if (rippleTimer) { clearTimeout(rippleTimer); }
    rippleTimer = setTimeout(function () { ripple.style.display = "none"; }, 250);
  }

  var scroller = window.IpadUI.coalesce(function (dx, dy, x, y) {
    sendEvent({ action: "scroll", x: x, y: y, deltaX: dx, deltaY: dy });
  });
  var touchStart = null;
  var moved = false;

  canvas.addEventListener("touchstart", function (ev) {
    if (ev.touches.length === 1) {
      touchStart = { x: ev.touches[0].clientX, y: ev.touches[0].clientY };
      moved = false;
      showRipple(touchStart.x, touchStart.y);
    }
    ev.preventDefault();
  }, false);

  canvas.addEventListener("touchmove", function (ev) {
    if (ev.touches.length === 1 && touchStart) {
      var dx = touchStart.x - ev.touches[0].clientX;
      var dy = touchStart.y - ev.touches[0].clientY;
      if (Math.abs(dx) > 6 || Math.abs(dy) > 6) {
        if (!moved) { ripple.style.display = "none"; }
        moved = true;
        var pt = toCanvasCoords(ev.touches[0].clientX, ev.touches[0].clientY);
        scroller.add(dx * 2, dy * 2, pt.x, pt.y);
        touchStart = { x: ev.touches[0].clientX, y: ev.touches[0].clientY };
      }
    }
    ev.preventDefault();
  }, false);

  canvas.addEventListener("touchend", function (ev) {
    if (!moved && touchStart) {
      var pt = toCanvasCoords(touchStart.x, touchStart.y);
      sendEvent({ action: "tap", x: pt.x, y: pt.y });
    }
    touchStart = null;
    ev.preventDefault();
  }, false);

  canvas.addEventListener("touchcancel", function () {
    touchStart = null;
    ripple.style.display = "none";
  }, false);

  canvas.addEventListener("click", function (ev) {
    var pt = toCanvasCoords(ev.clientX, ev.clientY);
    sendEvent({ action: "tap", x: pt.x, y: pt.y });
  }, false);

  function navigateCurrent() {
    var val = urlInput.value;
    if (!val) { return; }
    if (val.indexOf(" ") !== -1 || val.indexOf(".") === -1) {
      val = "https://www.google.com/search?q=" + encodeURIComponent(val);
    }
    sendEvent({ action: "navigate", url: val });
    urlInput.blur();
  }

  if (callTab) {
    chatsBtn.onclick = function () {
      window.close();
      // Safari only closes tabs a script opened; otherwise show the chats here.
      setTimeout(function () { window.location.href = "/whatsapp"; }, 300);
    };
  } else {
    goBtn.onclick = navigateCurrent;
    urlInput.onkeydown = function (ev) {
      if (ev.keyCode === 13) { navigateCurrent(); }
    };
    backBtn.onclick = function () { sendEvent({ action: "back" }); };
    waBtn.onclick = function () { sendEvent({ action: "navigate", url: "https://web.whatsapp.com" }); };
    winBtn.onclick = openCallTab;
    kbdBtn.onclick = function () {
      kbdProxy.value = "";
      kbdProxy.focus();
    };
  }

  restartBtn.onclick = function () {
    if (window.confirm("Restart the remote page? A call in progress will end.")) { restartTab(); }
  };

  kbdProxy.addEventListener("input", function () {
    if (kbdProxy.value) {
      sendEvent({ action: "text", text: kbdProxy.value });
      kbdProxy.value = "";
    }
  }, false);

  kbdProxy.addEventListener("keydown", function (ev) {
    if (ev.keyCode === 13) {
      sendEvent({ action: "key", key: "Enter" });
      ev.preventDefault();
    } else if (ev.keyCode === 8) {
      sendEvent({ action: "key", key: "Backspace" });
      ev.preventDefault();
    }
  }, false);
})();
