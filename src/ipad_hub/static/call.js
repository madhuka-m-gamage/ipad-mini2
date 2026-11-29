/* ES5 WebRTC Video Call client for iPad Mini 2 (iOS 12.5.8 Safari) & Android */
(function () {
  var room = window.IPAD_CALL_ROOM || "home";
  var shareBase = window.IPAD_CALL_SHARE_BASE || (window.location.protocol + "//" + window.location.host);
  var statusEl = document.getElementById("callStatus");
  var localVideo = document.getElementById("localVideo");
  var remoteVideo = document.getElementById("remoteVideo");
  var shareBox = document.getElementById("shareUrlBox");
  var copyBtn = document.getElementById("copyBtn");
  var flipBtn = document.getElementById("flipBtn");
  var muteBtn = document.getElementById("muteBtn");
  var hangupBtn = document.getElementById("hangupBtn");
  var playBtn = document.getElementById("playBtn");

  var shareUrl = shareBase + "/call/" + encodeURIComponent(room);
  if (shareBox) { shareBox.value = shareUrl; }

  var iceServers = [{ urls: "stun:stun.l.google.com:19302" }];
  var pc = null;
  var ws = null;
  var localStream = null;
  var muted = false;
  var facing = "user";
  var isCaller = false;
  var retryDelay = 1000;

  function labelFlip() {
    if (flipBtn) { flipBtn.textContent = window.IpadCamera.describe(localStream, facing); }
  }

  // Once connected, the call controls fade after a quiet spell and come back on any touch.
  var stage = document.getElementById("callStage");
  var connected = false;
  var idleTimer = null;
  function wake() {
    stage.className = stage.className.replace(" ipad-idle", "");
    if (idleTimer) { clearTimeout(idleTimer); }
    idleTimer = connected ? setTimeout(function () { stage.className += " ipad-idle"; }, 5000) : null;
  }
  stage.addEventListener("touchstart", wake, false);
  stage.addEventListener("mousemove", wake, false);

  function setStatus(txt) {
    if (statusEl) { statusEl.textContent = txt; }
    connected = txt === "Connected";
    wake();
  }

  function send(obj) {
    if (ws && ws.readyState === 1) { ws.send(JSON.stringify(obj)); }
  }

  function playRemote() {
    var p = remoteVideo.play();
    if (p && p.catch) {
      p.catch(function () { playBtn.style.display = ""; });
    }
  }

  function closePeer() {
    if (pc) { try { pc.close(); } catch (e) {} pc = null; }
  }

  function makeOffer(restart) {
    if (!pc) { return; }
    pc.createOffer({ offerToReceiveAudio: true, offerToReceiveVideo: true, iceRestart: !!restart })
      .then(function (offer) { return pc.setLocalDescription(offer); })
      .then(function () { send({ type: "offer", sdp: pc.localDescription }); })
      .catch(function (err) { setStatus("Offer error: " + err); });
  }

  function createPeer(caller) {
    closePeer();
    isCaller = caller;
    var PeerConn = window.RTCPeerConnection || window.webkitRTCPeerConnection;
    pc = new PeerConn({ iceServers: iceServers });

    if (localStream) {
      var tracks = localStream.getTracks();
      for (var i = 0; i < tracks.length; i++) { pc.addTrack(tracks[i], localStream); }
    }

    pc.onicecandidate = function (ev) {
      if (ev.candidate) { send({ type: "candidate", candidate: ev.candidate }); }
    };

    pc.ontrack = function (ev) {
      if (ev.streams && ev.streams[0] && remoteVideo.srcObject !== ev.streams[0]) {
        remoteVideo.srcObject = ev.streams[0];
        playRemote();
      }
    };

    pc.oniceconnectionstatechange = function () {
      if (!pc) { return; }
      var st = pc.iceConnectionState;
      if (st === "connected" || st === "completed") {
        setStatus("Connected");
      } else if (st === "disconnected") {
        setStatus("Connection unstable, reconnecting...");
      } else if (st === "failed") {
        setStatus("Connection failed, retrying...");
        if (isCaller) { makeOffer(true); }
      }
    };

    if (caller) { makeOffer(false); }
  }

  function connectSignaling() {
    var proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    ws = new WebSocket(proto + "//" + window.location.host + "/ws/call/" + encodeURIComponent(room));

    ws.onopen = function () { retryDelay = 1000; };

    ws.onmessage = function (ev) {
      var msg = JSON.parse(ev.data);
      if (msg.type === "joined") {
        if (msg.peers === 1) {
          setStatus("Waiting. Copy the link from the top panel");
          window.IpadUI.openBar(true);
        } else {
          setStatus("Joining call...");
        }
      } else if (msg.type === "peer-joined") {
        window.IpadUI.closeBar();
        setStatus("Other person joined, connecting...");
        createPeer(true);
      } else if (msg.type === "offer") {
        if (!pc) { createPeer(false); }
        pc.setRemoteDescription(new RTCSessionDescription(msg.sdp))
          .then(function () { return pc.createAnswer(); })
          .then(function (ans) { return pc.setLocalDescription(ans); })
          .then(function () { send({ type: "answer", sdp: pc.localDescription }); })
          .catch(function (err) { setStatus("Answer error: " + err); });
      } else if (msg.type === "answer" && pc) {
        pc.setRemoteDescription(new RTCSessionDescription(msg.sdp)).catch(function () {});
      } else if (msg.type === "candidate" && pc && msg.candidate) {
        pc.addIceCandidate(new RTCIceCandidate(msg.candidate)).catch(function () {});
      } else if (msg.type === "peer-left") {
        remoteVideo.srcObject = null;
        closePeer();
        setStatus("The other person left. Waiting in the room...");
      } else if (msg.type === "room-full") {
        setStatus("This call already has 2 people.");
        ws.onclose = null;
      }
    };

    ws.onclose = function () {
      setStatus("Reconnecting...");
      setTimeout(connectSignaling, retryDelay);
      retryDelay = Math.min(retryDelay * 2, 10000);
    };
  }

  function loadIceConfig(done) {
    var xhr = new XMLHttpRequest();
    xhr.open("GET", "/api/call/config", true);
    xhr.onload = function () {
      try { iceServers = JSON.parse(xhr.responseText).iceServers || iceServers; } catch (e) {}
      done();
    };
    xhr.onerror = done;
    xhr.send();
  }

  function initMedia() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setStatus("Camera needs Safari (not the Home Screen icon) and the trusted hub certificate.");
      connectSignaling();
      return;
    }
    window.IpadCamera.open(null, facing, "normal", true)
      .then(function (stream) {
        localStream = stream;
        labelFlip();
        localVideo.srcObject = stream;
        connectSignaling();
      })
      .catch(function (err) {
        setStatus("Camera/Mic blocked (" + err.name + "), joining to watch only");
        connectSignaling();
      });
  }

  function flipCamera() {
    if (!localStream) { return; }
    var prevFacing = facing;
    facing = facing === "user" ? "environment" : "user";
    window.IpadCamera.open(localStream, facing, "normal", true).then(function (s) {
      localStream = s;
      var audio = s.getAudioTracks();
      for (var i = 0; i < audio.length; i++) { audio[i].enabled = !muted; }
      localVideo.srcObject = s;
      window.IpadCamera.replaceSenderTracks(pc, s);
      labelFlip();
    }).catch(function (err) {
      facing = prevFacing;
      localStream = null;
      labelFlip();
      setStatus("Could not switch camera (" + (err && err.name) + "), tap Reset");
    });
  }

  if (copyBtn) {
    copyBtn.onclick = function () {
      shareBox.focus();
      shareBox.setSelectionRange(0, shareBox.value.length);
      try { document.execCommand("copy"); setStatus("Link copied. Paste it into a WhatsApp chat."); } catch (e) {}
      shareBox.blur();
    };
  }
  if (flipBtn) { flipBtn.onclick = flipCamera; }
  labelFlip();
  if (muteBtn) {
    muteBtn.onclick = function () {
      if (!localStream) { return; }
      muted = !muted;
      var tracks = localStream.getAudioTracks();
      for (var i = 0; i < tracks.length; i++) { tracks[i].enabled = !muted; }
      muteBtn.textContent = muted ? "Unmute" : "Mute";
      muteBtn.classList.toggle("is-active", muted);
    };
  }
  if (hangupBtn) {
    hangupBtn.onclick = function () { window.location.reload(); };
  }
  if (playBtn) {
    playBtn.onclick = function () { playBtn.style.display = "none"; playRemote(); };
  }

  loadIceConfig(initMedia);
})();
