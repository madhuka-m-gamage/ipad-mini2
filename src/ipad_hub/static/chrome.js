/* ES5 Remote Chrome & WhatsApp Web canvas controller for iOS 12.5.8 Safari */
(function () {
  var canvas = document.getElementById("chromeCanvas");
  var ctx = canvas.getContext("2d");
  var urlInput = document.getElementById("urlInput");
  var goBtn = document.getElementById("goBtn");
  var backBtn = document.getElementById("backBtn");
  var waBtn = document.getElementById("waBtn");
  var kbdBtn = document.getElementById("kbdBtn");
  var kbdProxy = document.getElementById("kbdProxy");
  var winBtn = document.getElementById("winBtn");

  var proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  var q = window.IPAD_CHROME_INITIAL
    ? "?initial=" + encodeURIComponent(window.IPAD_CHROME_INITIAL)
    : "";
  var ws = new WebSocket(proto + "//" + window.location.host + "/ws/chrome" + q);

  ws.binaryType = "blob";
  var URLApi = window.URL || window.webkitURL;
  var img = new Image();
  var frameUrl = null;

  var nextBlob = null;

  function decode(blob) {
    frameUrl = URLApi.createObjectURL(blob);
    img.src = frameUrl;
  }
  function frameDone() {
    if (frameUrl) { URLApi.revokeObjectURL(frameUrl); frameUrl = null; }
    if (nextBlob) { var b = nextBlob; nextBlob = null; decode(b); }
  }
  img.onload = function () {
    if (canvas.width !== img.width || canvas.height !== img.height) {
      canvas.width = img.width;
      canvas.height = img.height;
    }
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    frameDone();
  };
  img.onerror = frameDone;

  ws.onmessage = function (ev) {
    if (typeof ev.data !== "string") {
      // Ack on arrival so the next frame travels while this one decodes; only the newest waits.
      sendEvent({ action: "frameAck" });
      if (frameUrl) { nextBlob = ev.data; } else { decode(ev.data); }
      return;
    }
    var msg = JSON.parse(ev.data);
    if (msg.type === "url" && document.activeElement !== urlInput) {
      urlInput.value = msg.url;
    } else if (msg.type === "notify") {
      showBanner(msg.title + (msg.body ? ": " + msg.body : ""), msg.call);
    } else if (msg.type === "window") {
      if (msg.popup) { showBanner("Showing the call window", true); }
      winBtn.style.display = msg.hasPopup ? "" : "none";
      winBtn.textContent = msg.popup ? "Show chats" : "Show call";
      window.IpadUI.refresh();
    }
  };

  var banner = document.createElement("div");
  banner.className = "ipad-banner";
  banner.style.display = "none";
  document.body.appendChild(banner);
  var bannerTimer = null;

  function showBanner(text, isCall) {
    banner.textContent = text;
    banner.style.background = isCall ? "#1f9d55" : "#2c3b53";
    banner.style.display = "block";
    if (bannerTimer) { clearTimeout(bannerTimer); }
    bannerTimer = setTimeout(function () { banner.style.display = "none"; }, isCall ? 15000 : 6000);
  }
  banner.onclick = function () { banner.style.display = "none"; };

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
    if (!w || !h || (w === sentW && h === sentH) || ws.readyState !== 1) { return; }
    sentW = w;
    sentH = h;
    sendEvent({ action: "viewport", width: w, height: h });
  }
  ws.onopen = function () { sentW = 0; sentH = 0; syncViewport(); };
  window.IpadUI.onLayout(syncViewport);

  function toCanvasCoords(clientX, clientY) {
    var rect = canvas.getBoundingClientRect();
    var x = Math.round(((clientX - rect.left) / rect.width) * canvas.width);
    var y = Math.round(((clientY - rect.top) / rect.height) * canvas.height);
    return { x: Math.max(0, Math.min(canvas.width, x)), y: Math.max(0, Math.min(canvas.height, y)) };
  }

  var touchStart = null;
  var moved = false;

  canvas.addEventListener("touchstart", function (ev) {
    if (ev.touches.length === 1) {
      touchStart = { x: ev.touches[0].clientX, y: ev.touches[0].clientY };
      moved = false;
    }
    ev.preventDefault();
  }, false);

  canvas.addEventListener("touchmove", function (ev) {
    if (ev.touches.length === 1 && touchStart) {
      var dx = touchStart.x - ev.touches[0].clientX;
      var dy = touchStart.y - ev.touches[0].clientY;
      if (Math.abs(dx) > 6 || Math.abs(dy) > 6) {
        moved = true;
        var pt = toCanvasCoords(ev.touches[0].clientX, ev.touches[0].clientY);
        sendEvent({ action: "scroll", x: pt.x, y: pt.y, deltaX: dx * 2, deltaY: dy * 2 });
        touchStart = { x: ev.touches[0].clientX, y: ev.touches[0].clientY };
      }
    }
    ev.preventDefault();
  }, false);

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

  canvas.addEventListener("touchend", function (ev) {
    if (!moved && touchStart) {
      var pt = toCanvasCoords(touchStart.x, touchStart.y);
      sendEvent({ action: "tap", x: pt.x, y: pt.y });
      showRipple(touchStart.x, touchStart.y);
    }
    touchStart = null;
    ev.preventDefault();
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

  goBtn.onclick = navigateCurrent;
  urlInput.onkeydown = function (ev) {
    if (ev.keyCode === 13) { navigateCurrent(); }
  };
  backBtn.onclick = function () { sendEvent({ action: "back" }); };
  waBtn.onclick = function () { sendEvent({ action: "navigate", url: "https://web.whatsapp.com" }); };

  winBtn.onclick = function () { sendEvent({ action: "switchWindow" }); };

  kbdBtn.onclick = function () {
    kbdProxy.value = "";
    kbdProxy.focus();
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
