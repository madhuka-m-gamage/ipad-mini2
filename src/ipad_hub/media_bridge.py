"""WebRTC bridge: iPad camera and mic into the virtual devices, call audio back to the iPad."""

from __future__ import annotations

import array
import asyncio
import contextlib
import fractions

import av
from aiohttp import web
from aiortc import MediaStreamTrack, RTCPeerConnection, RTCSessionDescription
from aiortc.mediastreams import MediaStreamError

from ipad_hub.media_devices import CAMERA_SIZE, MEDIA_DEVICES_KEY, MIC_FEED_SINK, SPEAKER_SINK

SAMPLE_RATE = 48000
CHANNELS = 2
FRAME_SAMPLES = 960
FRAME_BYTES = FRAME_SAMPLES * CHANNELS * 2

MEDIA_PEERS_KEY = web.AppKey("media_peers", set)
SPEAKER_GAIN_KEY = web.AppKey("speaker_gain", dict)
DEFAULT_GAIN = 2.0
MIN_GAIN = 1.0
MAX_GAIN = 4.0


def _pulse_raw_args(tool: str, device: str) -> list[str]:
    return [
        tool, "--raw", f"--device={device}", f"--rate={SAMPLE_RATE}",
        f"--channels={CHANNELS}", "--format=s16le", "--latency-msec=40",
    ]


def build_speaker_capture_args() -> list[str]:
    return _pulse_raw_args("parec", f"{SPEAKER_SINK}.monitor")


def build_mic_playback_args() -> list[str]:
    return _pulse_raw_args("pacat", MIC_FEED_SINK)


def video_frame_to_yuv420p(frame: av.VideoFrame, size: tuple[int, int] = CAMERA_SIZE) -> bytes:
    """Scale any decoded frame to the virtual camera size as tightly packed yuv420p."""
    w, h = size
    scaled = frame.reformat(width=w, height=h, format="yuv420p")
    out = bytearray()
    for plane, (pw, ph) in zip(scaled.planes, ((w, h), (w // 2, h // 2), (w // 2, h // 2))):
        data = bytes(plane)
        if plane.line_size == pw:
            out += data[: pw * ph]
        else:
            for row in range(ph):
                start = row * plane.line_size
                out += data[start : start + pw]
    return bytes(out)


def apply_gain(pcm: bytes, gain: float) -> bytes:
    """Boost s16 PCM, clipping instead of wrapping; iOS plays WebRTC audio quietly while the mic is on."""
    if gain == 1.0:
        return pcm
    samples = array.array("h", pcm)
    return array.array(
        "h", [32767 if v * gain > 32767 else -32768 if v * gain < -32768 else int(v * gain) for v in samples]
    ).tobytes()


def clamp_gain(value: float) -> float:
    return round(max(MIN_GAIN, min(MAX_GAIN, value)), 2)


def pcm_to_audio_frame(pcm: bytes, pts: int) -> av.AudioFrame:
    frame = av.AudioFrame(format="s16", layout="stereo", samples=FRAME_SAMPLES)
    frame.planes[0].update(pcm)
    frame.sample_rate = SAMPLE_RATE
    frame.pts = pts
    frame.time_base = fractions.Fraction(1, SAMPLE_RATE)
    return frame


class SpeakerTrack(MediaStreamTrack):
    """Streams whatever Chrome plays into the virtual speaker."""

    kind = "audio"

    def __init__(self, gain: dict[str, float] | None = None) -> None:
        super().__init__()
        self._gain = gain if gain is not None else {"value": 1.0}
        self._proc: asyncio.subprocess.Process | None = None
        self._pts = 0

    async def recv(self) -> av.AudioFrame:
        if self._proc is None:
            self._proc = await asyncio.create_subprocess_exec(
                *build_speaker_capture_args(),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
        assert self._proc.stdout
        try:
            pcm = await self._proc.stdout.readexactly(FRAME_BYTES)
        except asyncio.IncompleteReadError as exc:
            self.stop()
            raise MediaStreamError from exc
        frame = pcm_to_audio_frame(apply_gain(pcm, self._gain["value"]), self._pts)
        self._pts += FRAME_SAMPLES
        return frame

    def stop(self) -> None:
        super().stop()
        if self._proc and self._proc.returncode is None:
            self._proc.kill()


async def _pump_ipad_video(track: MediaStreamTrack, devices) -> None:
    try:
        while True:
            frame = await track.recv()
            devices.push_camera_frame(video_frame_to_yuv420p(frame))
    except MediaStreamError:
        pass
    finally:
        devices.push_camera_frame(None)


async def _pump_ipad_audio(track: MediaStreamTrack) -> None:
    proc = await asyncio.create_subprocess_exec(
        *build_mic_playback_args(),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    assert proc.stdin
    resampler = av.AudioResampler(format="s16", layout="stereo", rate=SAMPLE_RATE)
    try:
        while True:
            frame = await track.recv()
            for out in resampler.resample(frame):
                proc.stdin.write(bytes(out.planes[0])[: out.samples * CHANNELS * 2])
            await proc.stdin.drain()
    except (MediaStreamError, BrokenPipeError, ConnectionResetError):
        pass
    finally:
        if proc.returncode is None:
            proc.kill()


def register_media_bridge_routes(app: web.Application) -> None:
    """Mount POST /api/media/offer; one iPad media session at a time."""
    peers: set[RTCPeerConnection] = set()
    app[MEDIA_PEERS_KEY] = peers
    gain = {"value": DEFAULT_GAIN}
    app[SPEAKER_GAIN_KEY] = gain

    async def _close_all() -> None:
        for pc in list(peers):
            await pc.close()
        peers.clear()

    async def _cleanup(_app: web.Application) -> None:
        await _close_all()

    app.on_cleanup.append(_cleanup)

    async def handle_offer(request: web.Request) -> web.Response:
        body = await request.json()
        await _close_all()
        devices = request.app[MEDIA_DEVICES_KEY]
        pc = RTCPeerConnection()
        peers.add(pc)
        tasks: list[asyncio.Task[None]] = []

        @pc.on("track")
        def on_track(track: MediaStreamTrack) -> None:
            if track.kind == "video":
                tasks.append(asyncio.create_task(_pump_ipad_video(track, devices)))
            elif track.kind == "audio":
                tasks.append(asyncio.create_task(_pump_ipad_audio(track)))

        @pc.on("connectionstatechange")
        async def on_state() -> None:
            if pc.connectionState in ("failed", "closed"):
                for task in tasks:
                    task.cancel()
                peers.discard(pc)
                with contextlib.suppress(Exception):
                    await pc.close()

        await pc.setRemoteDescription(RTCSessionDescription(sdp=body["sdp"], type=body["type"]))
        pc.addTrack(SpeakerTrack(gain))
        answer = await pc.createAnswer()
        await pc.setLocalDescription(answer)
        return web.json_response({"sdp": pc.localDescription.sdp, "type": pc.localDescription.type})

    async def handle_hangup(_request: web.Request) -> web.Response:
        await _close_all()
        return web.json_response({"ok": True})

    async def handle_volume(request: web.Request) -> web.Response:
        body = await request.json()
        gain["value"] = clamp_gain(float(body.get("gain", gain["value"])))
        return web.json_response({"gain": gain["value"]})

    app.router.add_post("/api/media/offer", handle_offer)
    app.router.add_post("/api/media/volume", handle_volume)
    app.router.add_post("/api/media/hangup", handle_hangup)
