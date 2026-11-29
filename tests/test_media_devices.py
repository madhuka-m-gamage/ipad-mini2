from pathlib import Path

from ipad_hub.chrome_bridge import build_chrome_launch_args
from ipad_hub.config import HubConfig
from ipad_hub.media_devices import (
    CAMERA_SIZE,
    MIC_SOURCE,
    SPEAKER_SINK,
    build_camera_writer_args,
    build_pactl_load_commands,
    chrome_media_env,
    placeholder_frame,
    prefer_virtual_camera,
)
from ipad_hub.server import create_https_hub_app


def test_pactl_commands_create_speaker_and_mic_from_feed_monitor():
    cmds = build_pactl_load_commands()
    assert [c[2] for c in cmds] == ["module-null-sink", "module-null-sink", "module-remap-source"]
    assert f"sink_name={SPEAKER_SINK}" in cmds[0]
    assert f"source_name={MIC_SOURCE}" in cmds[2]
    assert "master=ipadhub_mic_feed.monitor" in cmds[2]


def test_chrome_env_routes_audio_to_virtual_devices_without_touching_base():
    base = {"HOME": "/home/x"}
    env = chrome_media_env(base)
    assert env["PULSE_SINK"] == SPEAKER_SINK
    assert env["PULSE_SOURCE"] == MIC_SOURCE
    assert env["HOME"] == "/home/x"
    assert "PULSE_SINK" not in base


def test_chrome_args_auto_allow_camera_and_mic(tmp_path: Path):
    args = build_chrome_launch_args("/usr/bin/google-chrome", 9222, tmp_path)
    assert "--use-fake-ui-for-media-stream" in args
    assert "--autoplay-policy=no-user-gesture-required" in args


def test_camera_writer_targets_loopback_device_with_yuv420p():
    args = build_camera_writer_args(Path("/dev/video10"))
    assert args[-1] == "/dev/video10"
    assert args[args.index("-s") + 1] == f"{CAMERA_SIZE[0]}x{CAMERA_SIZE[1]}"
    w, h = CAMERA_SIZE
    assert len(placeholder_frame()) == w * h * 3 // 2


async def test_media_status_endpoint_reports_device_flags(aiohttp_client, tmp_path: Path):
    app = create_https_hub_app(HubConfig(host_ip="127.0.0.1", data_dir=tmp_path))
    client = await aiohttp_client(app)
    resp = await client.get("/api/media/status")
    assert resp.status == 200
    body = await resp.json()
    assert set(body) == {"speaker", "mic", "camera", "camera_feeding"}


def test_prefer_virtual_camera_keeps_other_prefs_and_resets_ranking(tmp_path: Path):
    prefs = tmp_path / "Default" / "Preferences"
    prefs.parent.mkdir(parents=True)
    prefs.write_text('{"media": {"device_id_salt": "x", "video_input": {"r": 1}}, "other": 2}')
    prefer_virtual_camera(tmp_path, Path("/dev/video10"))
    import json
    data = json.loads(prefs.read_text())
    assert data["other"] == 2
    assert data["media"]["device_id_salt"] == "x"
    assert data["media"]["default_video_capture_Device"] == "/dev/video10"
    assert "video_input" not in data["media"]
