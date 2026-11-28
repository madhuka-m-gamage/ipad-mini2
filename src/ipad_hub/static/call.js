/* ES5 WebRTC Video Call client for iPad Mini 2 (iOS 12.5.8 Safari) & Android */
(function () {
  var room = window.IPAD_CALL_ROOM || "home";
  var statusEl = document.getElementById("callStatus");
  var localVideo = document.getElementById("localVideo");
  var remoteVideo = document.getElementById("remoteVideo");
  var shareBox = document.getElementById("shareUrlBox");
  var copyBtn = document.getElementById("copyBtn");
  var muteBtn = document.getElementById("muteBtn");
  var hangupBtn = document.getElementById("hangupBtn");

  var shareUrl = window.location.protocol + "//" + window.location.host + "/call/" + encodeURIComponent(room);
  if (shareBox) { shareBox.value = shareUrl; }
  if (window.history && window.history.replaceState) {
    window.history.replaceState(null, "", "/call/" + encodeURIComponent(room));
  }

  var pc = null;
  var ws = null;
  var localStream = null;
  var muted = false;

  function setStatus(txt) {
    if (statusEl) { statusEl.textContent = txt; }
  }

  function createPeer(isCaller) {
    if (pc) {
      try { pc.close(); } catch (e) {}
    }
    var PeerConn = window.RTCPeerConnection || window.webkitRTCPeerConnection;
    pc = new PeerConn({ iceServers: [{ urls: "stun:stun.l.google.com:19302" }] });

    if (localStream) {
      if (pc.addTrack) {
        var tracks = localStream.getTracks();
        for (var i = 0; i < tracks.length; i++) {
          pc.addTrack(tracks[i], localStream);
        }
      } else if (pc.addStream) {
        pc.addStream(localStream);
      }
    }

    pc.onicecandidate = function (ev) {
      if (ev.candidate && ws && ws.readyState === 1) {
        ws.send(JSON.stringify({ type: "candidate", candidate: ev.candidate }));
      }
    };

    pc.ontrack = function (ev) {
      if (ev.streams && ev.streams[0]) {
        remoteVideo.srcObject = ev.streams[0];
        setStatus("Connected in live video call");
      }
    };
    pc.onaddstream = function (ev) {
      remoteVideo.srcObject = ev.stream;
      setStatus("Connected in live video call");
    };

    if (isCaller) {
      pc.createOffer({ offerToReceiveAudio: true, offerToReceiveVideo: true })
        .then(function (offer) { return pc.setLocalDescription(offer); })
        .then(function () {
          if (ws && ws.readyState === 1) {
            ws.send(JSON.stringify({ type: "offer", sdp: pc.localDescription }));
          }
        })
        .catch(function (err) { setStatus("Offer error: " + err); });
    }
  }

  function connectSignaling() {
    var proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    ws = new WebSocket(proto + "//" + window.location.host + "/ws/call/" + encodeURIComponent(room));

    ws.onmessage = function (ev) {
      var msg = JSON.parse(ev.data);
      if (msg.type === "joined") {
        setStatus(msg.peers === 1 ? "Share link with Android phone to start call" : "Peer ready, connecting...");
      } else if (msg.type === "peer-joined") {
        setStatus("Participant joined, starting H.264 stream...");
        createPeer(true);
      } else if (msg.type === "offer") {
        createPeer(false);
        pc.setRemoteDescription(new RTCSessionDescription(msg.sdp))
          .then(function () { return pc.createAnswer(); })
          .then(function (ans) { return pc.setLocalDescription(ans); })
          .then(function () {
            ws.send(JSON.stringify({ type: "answer", sdp: pc.localDescription }));
          })
          .catch(function (err) { setStatus("Answer error: " + err); });
      } else if (msg.type === "answer" && pc) {
        pc.setRemoteDescription(new RTCSessionDescription(msg.sdp));
      } else if (msg.type === "candidate" && pc && msg.candidate) {
        pc.addIceCandidate(new RTCIceCandidate(msg.candidate)).catch(function () {});
      } else if (msg.type === "peer-left") {
        remoteVideo.srcObject = null;
        if (pc) { try { pc.close(); } catch (e) {} pc = null; }
        setStatus("Other participant left. Waiting in room...");
      } else if (msg.type === "room-full") {
        setStatus("Room already has 2 participants.");
      }
    };

    ws.onclose = function () {
      setStatus("Signaling disconnected. Tap Reset to reconnect.");
    };
  }

  function initMedia() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setStatus("Camera requires HTTPS + trusted Hub Root CA on iOS 12.");
      connectSignaling();
      return;
    }
    navigator.mediaDevices.getUserMedia({ video: { facingMode: "user" }, audio: true })
      .then(function (stream) {
        localStream = stream;
        localVideo.srcObject = stream;
        connectSignaling();
      })
      .catch(function (err) {
        setStatus("Camera/Mic denied (" + err.name + ") — joining receive-only");
        connectSignaling();
      });
  }

  if (copyBtn) {
    copyBtn.onclick = function () {
      if (shareBox) {
        shareBox.focus();
        shareBox.select();
        try { document.execCommand("copy"); setStatus("Copied link: " + shareUrl); } catch (e) {}
      }
    };
  }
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

  initMedia();
})();
