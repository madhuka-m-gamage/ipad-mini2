/* ES5 iPad camera, mic and speaker bridge for WhatsApp calls (iOS 12.5.8 Safari) */
(function () {
  var mediaBtn = document.getElementById("mediaBtn");
  var micBtn = document.getElementById("micBtn");
  var camBtn = document.getElementById("camBtn");
  var flipBtn = document.getElementById("flipBtn");
  var statusEl = document.getElementById("mediaStatus");
  var audioEl = document.getElementById("callAudio");

  var pc = null;
  var stream = null;
  var facing = "user";
  var micMuted = false;
  var camOff = false;

  function videoConstraints() {
    return { facingMode: facing, width: 640, height: 480 };
  }

  function labelFlip(stream) {
    if (!flipBtn) { return; }
    var label = facing === "user" ? "Camera: Front" : "Camera: Back";
    var track = stream && stream.getVideoTracks()[0];
    var settings = track && track.getSettings ? track.getSettings() : null;
    if (settings && settings.width) {
      label += " " + settings.width + "x" + settings.height + (settings.frameRate ? " " + Math.round(settings.frameRate) + "fps" : "");
    }
    flipBtn.textContent = label;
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

  function getMedia(withVideo) {
    return navigator.mediaDevices.getUserMedia({
      audio: true,
      video: withVideo ? videoConstraints() : false
    });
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
    if (stream) {
      var tracks = stream.getTracks();
      for (var i = 0; i < tracks.length; i++) { tracks[i].stop(); }
      stream = null;
    }
    post("/api/media/hangup", {}, function () {});
    mediaBtn.textContent = "Start iPad audio";
    setStatus("Off: calls use the laptop's silent virtual devices");
  }

  function start() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setStatus("Open this page in Safari (not the Home Screen icon) to use the camera and mic");
      return;
    }
    audioEl.play().catch(function () {});
    setStatus("Asking for camera and mic...");
    getMedia(true).then(function (s) {
      stream = s;
      labelFlip(s);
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
      mediaBtn.textContent = "Stop iPad audio";
    }).catch(function (err) {
      setStatus("Camera/mic blocked (" + (err && err.name) + "). Allow them in Settings > Safari");
    });
  }

  function setTrackEnabled(kind, enabled) {
    if (!stream) { return; }
    var tracks = kind === "audio" ? stream.getAudioTracks() : stream.getVideoTracks();
    for (var i = 0; i < tracks.length; i++) { tracks[i].enabled = enabled; }
  }

  function flip() {
    if (!stream || !pc || !pc.getSenders) { return; }
    facing = facing === "user" ? "environment" : "user";
    labelFlip();
    navigator.mediaDevices.getUserMedia({ video: videoConstraints() }).then(function (s) {
      var newTrack = s.getVideoTracks()[0];
      var senders = pc.getSenders();
      for (var i = 0; i < senders.length; i++) {
        if (senders[i].track && senders[i].track.kind === "video") {
          senders[i].track.stop();
          stream.removeTrack(senders[i].track);
          senders[i].replaceTrack(newTrack);
        }
      }
      stream.addTrack(newTrack);
      labelFlip(stream);
      newTrack.enabled = !camOff;
    }).catch(function () {
      facing = facing === "user" ? "environment" : "user";
      labelFlip();
      setStatus("Could not switch camera");
    });
  }

  mediaBtn.onclick = function () { if (pc) { stop(); } else { start(); } };
  micBtn.onclick = function () {
    micMuted = !micMuted;
    setTrackEnabled("audio", !micMuted);
    micBtn.textContent = micMuted ? "Unmute" : "Mute";
  };
  camBtn.onclick = function () {
    camOff = !camOff;
    setTrackEnabled("video", !camOff);
    camBtn.textContent = camOff ? "Camera on" : "Camera off";
  };
  flipBtn.onclick = flip;
  labelFlip();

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
