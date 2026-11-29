import av

from ipad_hub.config import HubConfig
from ipad_hub.media_bridge import (
    FRAME_BYTES,
    FRAME_SAMPLES,
    build_mic_playback_args,
    build_speaker_capture_args,
    pcm_to_audio_frame,
    video_frame_to_yuv420p,
)
from ipad_hub.media_devices import CAMERA_SIZE
from ipad_hub.server import create_https_hub_app


def test_pulse_tools_target_virtual_speaker_monitor_and_mic_feed():
    assert "--device=ipadhub_speaker.monitor" in build_speaker_capture_args()
    assert build_speaker_capture_args()[0] == "parec"
    assert "--device=ipadhub_mic_feed" in build_mic_playback_args()
    assert build_mic_playback_args()[0] == "pacat"


def test_video_frame_is_scaled_to_packed_camera_size():
    frame = av.VideoFrame(width=1280, height=720, format="yuv420p")
    out = video_frame_to_yuv420p(frame)
    w, h = CAMERA_SIZE
    assert len(out) == w * h * 3 // 2


def test_pcm_chunk_becomes_20ms_stereo_frame():
    frame = pcm_to_audio_frame(b"\x01\x00" * (FRAME_BYTES // 2), pts=960)
    assert frame.samples == FRAME_SAMPLES
    assert frame.sample_rate == 48000
    assert frame.pts == 960
    assert bytes(frame.planes[0])[:2] == b"\x01\x00"


async def test_whatsapp_page_loads_media_controls(aiohttp_client, tmp_path):
    app = create_https_hub_app(HubConfig(host_ip="127.0.0.1", data_dir=tmp_path))
    client = await aiohttp_client(app)
    text = await (await client.get("/whatsapp")).text()
    assert "/static/media.js" in text and "mediaBtn" in text
    assert "/static/camera.js" in text and "sizeBtn" in text
    chrome_text = await (await client.get("/chrome")).text()
    assert "/static/media.js" not in chrome_text


async def test_hangup_without_session_is_ok(aiohttp_client, tmp_path):
    app = create_https_hub_app(HubConfig(host_ip="127.0.0.1", data_dir=tmp_path))
    client = await aiohttp_client(app)
    resp = await client.post("/api/media/hangup")
    assert resp.status == 200


def test_apply_gain_boosts_and_clips():
    import array

    from ipad_hub.media_bridge import apply_gain

    pcm = array.array("h", [1000, -1000, 20000, -20000]).tobytes()
    out = array.array("h", apply_gain(pcm, 2.0))
    assert list(out) == [2000, -2000, 32767, -32768]
    assert apply_gain(pcm, 1.0) == pcm


async def test_volume_endpoint_clamps_gain(aiohttp_client, tmp_path):
    app = create_https_hub_app(HubConfig(host_ip="127.0.0.1", data_dir=tmp_path))
    client = await aiohttp_client(app)
    assert (await (await client.post("/api/media/volume", json={"gain": 3})).json()) == {"gain": 3.0}
    assert (await (await client.post("/api/media/volume", json={"gain": 9})).json()) == {"gain": 4.0}
    assert (await (await client.post("/api/media/volume", json={"gain": 0})).json()) == {"gain": 1.0}
