/* ES5 camera picker shared by the call pages (iOS 12.5.8 Safari, Android Chrome) */
(function () {
  var SIZES = { small: { width: 352, height: 288 }, normal: { width: 640, height: 480 } };
  var cameraIds = {};

  function stopTracks(stream) {
    if (!stream) { return; }
    var tracks = stream.getTracks();
    for (var i = 0; i < tracks.length; i++) { tracks[i].stop(); }
  }

  function findCameras() {
    if (!navigator.mediaDevices.enumerateDevices) { return Promise.resolve(); }
    return navigator.mediaDevices.enumerateDevices().then(function (list) {
      for (var i = 0; i < list.length; i++) {
        var d = list[i];
        if (d.kind !== "videoinput" || !d.deviceId || !d.label) { continue; }
        if (/front/i.test(d.label)) { cameraIds.user = d.deviceId; }
        if (/back|rear|environment/i.test(d.label)) { cameraIds.environment = d.deviceId; }
      }
    }).catch(function () {});
  }

  // No frameRate or max limits: on iOS 12 they make Safari pick a bigger capture format and scale it down, which adds delay.
  function videoConstraints(facing, size, exact) {
    var s = SIZES[size] || SIZES.small;
    var c = { width: s.width, height: s.height };
    if (exact && cameraIds[facing]) {
      c.deviceId = { exact: cameraIds[facing] };
    } else {
      c.facingMode = exact ? { exact: facing } : facing;
    }
    return c;
  }

  // iOS 12 runs one camera at a time, and a plain facingMode is only a hint, so the old tracks are stopped
  // first and the wanted camera is asked for by its id.
  function open(oldStream, facing, size, withAudio) {
    stopTracks(oldStream);
    var ask = function (exact) {
      return navigator.mediaDevices.getUserMedia({ audio: withAudio, video: videoConstraints(facing, size, exact) });
    };
    return findCameras().then(function () {
      return ask(true).catch(function (err) {
        if (err && (err.name === "OverconstrainedError" || err.name === "ConstraintNotSatisfiedError")) { return ask(false); }
        throw err;
      });
    }).then(function (stream) {
      return findCameras().then(function () { return stream; });
    });
  }

  function describe(stream, facing) {
    var track = stream && stream.getVideoTracks()[0];
    var settings = track && track.getSettings ? track.getSettings() : {};
    var actual = settings.facingMode || facing;
    var label = actual === "environment" ? "Camera: Back" : "Camera: Front";
    if (settings.width) {
      label += " " + settings.width + "x" + settings.height;
      if (settings.frameRate) { label += " " + Math.round(settings.frameRate) + "fps"; }
    }
    return label;
  }

  function replaceSenderTracks(pc, stream) {
    if (!pc || !pc.getSenders) { return; }
    var senders = pc.getSenders();
    for (var i = 0; i < senders.length; i++) {
      var kind = senders[i].track && senders[i].track.kind;
      var next = kind === "audio" ? stream.getAudioTracks()[0] : kind === "video" ? stream.getVideoTracks()[0] : null;
      if (next) { senders[i].replaceTrack(next); }
    }
  }

  window.IpadCamera = {
    open: open,
    describe: describe,
    stopTracks: stopTracks,
    replaceSenderTracks: replaceSenderTracks
  };
})();
