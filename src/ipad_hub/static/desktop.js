/* ES5 Desktop remote viewer for iPad Mini 2 (iOS 12.5.8 Safari) */
(function () {
  var canvas = document.getElementById("deskCanvas");
  var statusEl = document.getElementById("deskStatus");
  var connectBtn = document.getElementById("connectBtn");
  var modeBtn = document.getElementById("modeBtn");
  var fitBtn = document.getElementById("fitBtn");
  var kbdBtn = document.getElementById("kbdBtn");
  var kbdProxy = document.getElementById("kbdProxy");

  var ws = null;
  var button = "left";
  var fit = true;
  var sink = window.IpadUI.frameSink(canvas);
  var mover = window.IpadUI.coalesce(function (dx, dy, x, y) {
    send({ action: "move", nx: x, ny: y });
  });

  function setStatus(txt) {
    statusEl.style.display = txt ? "block" : "none";
    statusEl.textContent = txt || "";
  }

  function send(obj) {
    if (ws && ws.readyState === 1) { ws.send(JSON.stringify(obj)); }
  }

  function norm(clientX, clientY) {
    var r = canvas.getBoundingClientRect();
    return {
      nx: Math.max(0, Math.min(1, (clientX - r.left) / r.width)),
      ny: Math.max(0, Math.min(1, (clientY - r.top) / r.height))
    };
  }

  function openSocket() {
    var proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    ws = new WebSocket(proto + "//" + window.location.host + "/ws/desktop");
    ws.binaryType = "blob";
    ws.onmessage = function (ev) {
      if (typeof ev.data !== "string") {
        send({ action: "frameAck" });
        sink.push(ev.data);
        setStatus("");
        return;
      }
      var msg = JSON.parse(ev.data);
      if (msg.type === "status") {
        setStatus(msg.message);
      }
    };
    ws.onclose = function () { setStatus("Disconnected. Tap Connect to resume."); };
  }

  connectBtn.onclick = function () {
    setStatus("Approve the share dialog on the laptop...");
    var xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/desktop/start", true);
    xhr.onreadystatechange = function () {
      if (xhr.readyState !== 4) { return; }
      var data = {};
      try { data = JSON.parse(xhr.responseText); } catch (e) {}
      if (xhr.status === 200 && data.ok) {
        setStatus("Connected, waiting for video...");
        openSocket();
      } else {
        setStatus("Could not connect: " + (data.error || xhr.status));
      }
    };
    xhr.send("");
  };

  modeBtn.onclick = function () {
    button = button === "left" ? "right" : "left";
    modeBtn.textContent = button === "left" ? "Left click" : "Right click";
  };

  fitBtn.onclick = function () {
    fit = !fit;
    canvas.style.maxWidth = fit ? "100%" : "none";
    canvas.style.maxHeight = fit ? "100%" : "none";
    fitBtn.textContent = fit ? "Fit" : "1:1";
  };

  kbdBtn.onclick = function () {
    kbdProxy.value = "";
    kbdProxy.focus();
  };

  kbdProxy.addEventListener("input", function () {
    if (kbdProxy.value) {
      send({ action: "text", text: kbdProxy.value });
      kbdProxy.value = "";
    }
  }, false);

  kbdProxy.addEventListener("keydown", function (ev) {
    if (ev.keyCode === 13) {
      send({ action: "key", key: "Enter" });
      ev.preventDefault();
    } else if (ev.keyCode === 8) {
      send({ action: "key", key: "Backspace" });
      ev.preventDefault();
    }
  }, false);

  var startPt = null;
  var dragging = false;
  var lastY = null;
  var scrollAcc = 0;

  canvas.addEventListener("touchstart", function (ev) {
    if (ev.touches.length === 1) {
      startPt = { x: ev.touches[0].clientX, y: ev.touches[0].clientY };
      dragging = false;
    } else if (ev.touches.length === 2) {
      lastY = ev.touches[0].clientY;
      scrollAcc = 0;
    }
    ev.preventDefault();
  }, false);

  canvas.addEventListener("touchmove", function (ev) {
    if (ev.touches.length === 2 && lastY !== null) {
      var y = ev.touches[0].clientY;
      scrollAcc += (lastY - y);
      lastY = y;
      if (Math.abs(scrollAcc) > 24) {
        var p2 = norm(ev.touches[0].clientX, y);
        send({ action: "scroll", nx: p2.nx, ny: p2.ny, dy: scrollAcc > 0 ? 1 : -1 });
        scrollAcc = 0;
      }
    } else if (ev.touches.length === 1 && startPt) {
      var t = ev.touches[0];
      var moved = Math.abs(t.clientX - startPt.x) + Math.abs(t.clientY - startPt.y);
      var p = norm(t.clientX, t.clientY);
      if (!dragging && moved > 10) {
        var sp = norm(startPt.x, startPt.y);
        send({ action: "down", nx: sp.nx, ny: sp.ny, button: button });
        dragging = true;
      }
      if (dragging) { mover.add(0, 0, p.nx, p.ny); }
    }
    ev.preventDefault();
  }, false);

  // A cancelled drag must still release the button, or the laptop keeps dragging.
  canvas.addEventListener("touchcancel", function (ev) {
    if (dragging) {
      var p = norm(ev.changedTouches[0].clientX, ev.changedTouches[0].clientY);
      mover.flush();
      send({ action: "up", nx: p.nx, ny: p.ny, button: button });
    }
    startPt = null;
    dragging = false;
    lastY = null;
  }, false);

  canvas.addEventListener("touchend", function (ev) {
    if (dragging) {
      var last = ev.changedTouches[0];
      var p = norm(last.clientX, last.clientY);
      mover.flush();
      send({ action: "up", nx: p.nx, ny: p.ny, button: button });
    } else if (startPt && ev.touches.length === 0 && lastY === null) {
      var q = norm(startPt.x, startPt.y);
      send({ action: "tap", nx: q.nx, ny: q.ny, button: button });
    }
    if (ev.touches.length === 0) {
      startPt = null;
      dragging = false;
      lastY = null;
    }
    ev.preventDefault();
  }, false);
})();
