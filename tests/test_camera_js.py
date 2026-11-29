import json
import shutil
import subprocess
from pathlib import Path

import pytest

CAMERA_JS = Path("src/ipad_hub/static/camera.js").read_text()

HARNESS = """
(function () {
var log = [];
var failExact = %(fail_exact)s;
function track(kind, facing) {
  return { kind: kind, stop: function () { log.push("stop " + kind + " " + facing); },
           getSettings: function () { return { facingMode: facing, width: 352, height: 288, frameRate: 30 }; } };
}
function stream(tracks) {
  return { getTracks: function () { return tracks; },
           getVideoTracks: function () { return tracks.filter(function (t) { return t.kind === "video"; }); },
           getAudioTracks: function () { return tracks.filter(function (t) { return t.kind === "audio"; }); } };
}
var window = {};
var navigator = { mediaDevices: {
  enumerateDevices: function () {
    return Promise.resolve([
      { kind: "videoinput", deviceId: "front-id", label: "Front Camera" },
      { kind: "videoinput", deviceId: "back-id", label: "Back Camera" },
      { kind: "audioinput", deviceId: "mic-id", label: "iPad Microphone" }
    ]);
  },
  getUserMedia: function (c) {
    log.push("gum " + JSON.stringify(c.video));
    if (failExact && (c.video.deviceId || (c.video.facingMode && c.video.facingMode.exact))) {
      return Promise.reject({ name: "OverconstrainedError" });
    }
    var facing = c.video.deviceId ? (c.video.deviceId.exact === "back-id" ? "environment" : "user")
      : (c.video.facingMode.exact || c.video.facingMode);
    return Promise.resolve(stream([track("audio", facing), track("video", facing)]));
  }
} };
%(camera_js)s
var old = stream([track("audio", "user"), track("video", "user")]);
window.IpadCamera.open(old, "environment", "small", true).then(function (s) {
  console.log(JSON.stringify({ log: log, label: window.IpadCamera.describe(s, "environment") }));
});
})();
"""


def run_open(fail_exact: bool) -> dict:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    script = HARNESS % {"fail_exact": "true" if fail_exact else "false", "camera_js": CAMERA_JS}
    out = subprocess.run([node, "-e", script], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def test_flip_stops_old_camera_then_asks_for_back_camera_by_id():
    result = run_open(fail_exact=False)
    assert result["log"][:2] == ["stop audio user", "stop video user"]
    assert result["log"][2] == 'gum {"width":352,"height":288,"deviceId":{"exact":"back-id"}}'
    assert result["label"] == "Camera: Back 352x288 30fps"


def test_flip_falls_back_to_a_facing_hint_when_exact_is_refused():
    result = run_open(fail_exact=True)
    assert result["log"][-1] == 'gum {"width":352,"height":288,"facingMode":"environment"}'
