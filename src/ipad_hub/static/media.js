/* ES5 iPad camera, mic and speaker bridge for WhatsApp calls (iOS 12.5.8 Safari) */
(function () {
  var mediaBtn = document.getElementById("mediaBtn");
  var micBtn = document.getElementById("micBtn");
  var camBtn = document.getElementById("camBtn");
  var flipBtn = document.getElementById("flipBtn");
  var sizeBtn = document.getElementById("sizeBtn");
  var statusEl = document.getElementById("mediaStatus");
  var audioEl = document.getElementById("callAudio");

  var pc = null;
  var stream = null;
  var facing = "user";
  var size = "small";
  var micMuted = false;
  var camOff = false;

  function labelCamera() {
    if (flipBtn) { flipBtn.textContent = window.IpadCamera.describe(stream, facing); }
    if (sizeBtn) { sizeBtn.textContent = size === "small" ? "Size: Small" : "Size: Normal"; }
  }

  function setOn(on) {
    mediaBtn.textContent = on ? "Stop iPad audio" : "Start iPad audio";
    mediaBtn.className = "ipad-btn " + (on ? "ipad-btn-danger" : "ipad-btn-success");
  }

  function setStatus(txt) {
    if (statusEl) { statusEl.textContent = txt; }
  }

  function post(path, body, done) {
    var xhr = new XMLHttpRequest();
    xhr.open("POST", path, true);
    xhr.setRequestHeader("Content-Type", "application/json");
    xhr.onload = function () {
      if (xhr.status === 200) { done(null, JSON.parse(xhr.responseText)); } else { done(new Error("HTTP " + xhr.status)); }
    };
    xhr.onerror = function () { done(new Error("network")); };
    xhr.send(JSON.stringify(body || {}));
  }

  function waitForIce(peer) {
    return new Promise(function (resolve) {
      if (peer.iceGatheringState === "complete") { resolve(); return; }
      var timer = setTimeout(resolve, 3000);
      peer.onicecandidate = function (ev) {
        if (!ev.candidate) { clearTimeout(timer); resolve(); }
      };
    });
  }

  function stop() {
    if (pc) { try { pc.close(); } catch (e) {} pc = null; }
    window.IpadCamera.stopTracks(stream);
    stream = null;
    post("/api/media/hangup", {}, function () {});
    setOn(false);
    setStatus("Off: calls use the laptop's silent virtual devices");
  }

  function start() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setStatus("Open this page in Safari (not the Home Screen icon) to use the camera and mic");
      return;
    }
    audioEl.play().catch(function () {});
    setStatus("Asking for camera and mic...");
    window.IpadCamera.open(null, facing, size, true).then(function (s) {
      stream = s;
      labelCamera();
      pc = new RTCPeerConnection({ iceServers: [] });
      var tracks = s.getTracks();
      for (var i = 0; i < tracks.length; i++) { pc.addTrack(tracks[i], s); }
      pc.ontrack = function (ev) {
        audioEl.srcObject = ev.streams && ev.streams[0] ? ev.streams[0] : new MediaStream([ev.track]);
        audioEl.play().catch(function () { setStatus("Tap Start again to hear the call audio"); });
      };
      pc.oniceconnectionstatechange = function () {
        if (!pc) { return; }
        var st = pc.iceConnectionState;
        if (st === "connected" || st === "completed") { setStatus("On: iPad camera, mic and speaker are live"); }
        if (st === "failed" || st === "disconnected") { setStatus("Connection lost, tap Start again"); }
      };
      return pc.createOffer()
        .then(function (offer) { return pc.setLocalDescription(offer); })
        .then(function () { return waitForIce(pc); })
        .then(function () {
          post("/api/media/offer", { sdp: pc.localDescription.sdp, type: pc.localDescription.type }, function (err, ans) {
            if (err) { setStatus("Hub error: " + err.message); return; }
            pc.setRemoteDescription(new RTCSessionDescription(ans)).catch(function (e) { setStatus("Answer error: " + e); });
          });
        });
    }).then(function () {
      setOn(true);
    }).catch(function (err) {
      setStatus("Camera/mic blocked (" + (err && err.name) + "). Allow them in Settings > Safari");
    });
  }

  function setTrackEnabled(kind, enabled) {
    if (!stream) { return; }
    var tracks = kind === "audio" ? stream.getAudioTracks() : stream.getVideoTracks();
    for (var i = 0; i < tracks.length; i++) { tracks[i].enabled = enabled; }
  }

  function reopen(nextFacing, nextSize) {
    var prevFacing = facing;
    var prevSize = size;
    facing = nextFacing;
    size = nextSize;
    if (!stream || !pc) { labelCamera(); return; }
    setStatus("Switching camera...");
    window.IpadCamera.open(stream, facing, size, true).then(function (s) {
      stream = s;
      window.IpadCamera.replaceSenderTracks(pc, s);
      setTrackEnabled("audio", !micMuted);
      setTrackEnabled("video", !camOff);
      labelCamera();
      setStatus("On: iPad camera, mic and speaker are live");
    }).catch(function (err) {
      facing = prevFacing;
      size = prevSize;
      stop();
      labelCamera();
      setStatus("Could not switch camera (" + (err && err.name) + "), tap Start again");
    });
  }

  mediaBtn.onclick = function () { if (pc) { stop(); } else { start(); } };
  micBtn.onclick = function () {
    micMuted = !micMuted;
    setTrackEnabled("audio", !micMuted);
    micBtn.textContent = micMuted ? "Unmute" : "Mute";
    micBtn.classList.toggle("is-active", micMuted);
  };
  camBtn.onclick = function () {
    camOff = !camOff;
    setTrackEnabled("video", !camOff);
    camBtn.textContent = camOff ? "Camera on" : "Camera off";
    camBtn.classList.toggle("is-active", camOff);
  };
  flipBtn.onclick = function () { reopen(facing === "user" ? "environment" : "user", size); };
  if (sizeBtn) { sizeBtn.onclick = function () { reopen(facing, size === "small" ? "normal" : "small"); }; }
  labelCamera();

  var volLabel = document.getElementById("volLabel");
  var gain = 2;
  function setGain(value) {
    post("/api/media/volume", { gain: value }, function (err, res) {
      if (!err) { gain = res.gain; volLabel.textContent = Math.round(gain * 100) + "%"; }
    });
  }
  document.getElementById("volUpBtn").onclick = function () { setGain(gain + 0.5); };
  document.getElementById("volDownBtn").onclick = function () { setGain(gain - 0.5); };
  setGain(gain);

  setStatus("Tap Start before a call so you hear and talk from the iPad");
})();
