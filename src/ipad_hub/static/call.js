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

  function send(obj) {
    if (ws && ws.readyState === 1) { ws.send(JSON.stringify(obj)); }
  }

  function playRemote() {
    var p = remoteVideo.play();
    if (p && p.catch) {
      p.catch(function () { playBtn.style.display = "block"; });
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
        setStatus(msg.peers === 1 ? "Waiting. Send the link below to the other phone" : "Joining call...");
      } else if (msg.type === "peer-joined") {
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
    navigator.mediaDevices.getUserMedia({ video: videoConstraints(), audio: true })
      .then(function (stream) {
        localStream = stream;
        labelFlip(stream);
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
    facing = facing === "user" ? "environment" : "user";
    labelFlip();
    navigator.mediaDevices.getUserMedia({ video: videoConstraints() }).then(function (s) {
      var newTrack = s.getVideoTracks()[0];
      var oldTracks = localStream.getVideoTracks();
      for (var i = 0; i < oldTracks.length; i++) { oldTracks[i].stop(); localStream.removeTrack(oldTracks[i]); }
      localStream.addTrack(newTrack);
      labelFlip(localStream);
      localVideo.srcObject = localStream;
      if (pc && pc.getSenders) {
        var senders = pc.getSenders();
        for (var j = 0; j < senders.length; j++) {
          if (senders[j].track === null || (senders[j].track && senders[j].track.kind === "video")) {
            senders[j].replaceTrack(newTrack);
          }
        }
      }
    }).catch(function () {
      facing = facing === "user" ? "environment" : "user";
      labelFlip();
      setStatus("Could not switch camera");
    });
  }

  if (copyBtn) {
    copyBtn.onclick = function () {
      shareBox.focus();
      shareBox.setSelectionRange(0, shareBox.value.length);
      try { document.execCommand("copy"); setStatus("Link copied. Paste it into a WhatsApp chat."); } catch (e) {}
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
