"""Virtual speaker, mic and camera on Ubuntu that stand in for the iPad's own devices."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
from pathlib import Path

from aiohttp import web

SPEAKER_SINK = "ipadhub_speaker"
MIC_FEED_SINK = "ipadhub_mic_feed"
MIC_SOURCE = "ipadhub_mic"
CAMERA_DEVICE = Path("/dev/video10")
CAMERA_SIZE = (640, 480)
CAMERA_FPS = 15

MEDIA_DEVICES_KEY = web.AppKey("media_devices", "VirtualMediaDevices")


def build_pactl_load_commands() -> list[list[str]]:
    return [
        [
            "pactl", "load-module", "module-null-sink",
            f"sink_name={SPEAKER_SINK}",
            "sink_properties=device.description=iPad-Hub-Speaker",
        ],
        [
            "pactl", "load-module", "module-null-sink",
            f"sink_name={MIC_FEED_SINK}",
            "sink_properties=device.description=iPad-Hub-Mic-Feed",
        ],
        [
            "pactl", "load-module", "module-remap-source",
            f"source_name={MIC_SOURCE}",
            f"master={MIC_FEED_SINK}.monitor",
            "source_properties=device.description=iPad-Hub-Mic",
        ],
    ]


def chrome_media_env(base_env: dict[str, str] | None = None) -> dict[str, str]:
    """Environment that makes Chrome play into the virtual speaker and record from the virtual mic."""
    env = dict(os.environ if base_env is None else base_env)
    env["PULSE_SINK"] = SPEAKER_SINK
    env["PULSE_SOURCE"] = MIC_SOURCE
    return env


def prefer_virtual_camera(user_data_dir: Path, device: Path = CAMERA_DEVICE) -> None:
    """Make the iPad Camera Chrome's default, ahead of the laptop webcam. Chrome must not be running."""
    prefs_path = user_data_dir / "Default" / "Preferences"
    prefs = json.loads(prefs_path.read_text()) if prefs_path.exists() else {}
    media = prefs.setdefault("media", {})
    media["default_video_capture_Device"] = str(device)
    media.pop("video_input", None)
    prefs_path.parent.mkdir(parents=True, exist_ok=True)
    prefs_path.write_text(json.dumps(prefs))


def build_camera_writer_args(device: Path = CAMERA_DEVICE) -> list[str]:
    w, h = CAMERA_SIZE
    return [
        "ffmpeg", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{w}x{h}", "-r", str(CAMERA_FPS),
        "-i", "-",
        "-f", "v4l2", "-pix_fmt", "yuv420p", str(device),
    ]


def placeholder_frame(size: tuple[int, int] = CAMERA_SIZE) -> bytes:
    """A dark grey yuv420p frame shown while the iPad camera is off."""
    w, h = size
    return bytes([40]) * (w * h) + bytes([128]) * (w * h // 2)


def _list_names(kind: str) -> set[str]:
    try:
        out = subprocess.run(
            ["pactl", "list", "short", kind], capture_output=True, text=True, check=True
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return set()
    return {line.split("\t")[1] for line in out.splitlines() if "\t" in line}


class VirtualMediaDevices:
    """Creates the virtual audio devices and keeps the virtual camera fed with frames."""

    def __init__(self, camera_device: Path = CAMERA_DEVICE) -> None:
        self.camera_device = camera_device
        self._module_ids: list[str] = []
        self._camera_proc: asyncio.subprocess.Process | None = None
        self._camera_task: asyncio.Task[None] | None = None
        self._latest_frame: bytes | None = None

    def setup_audio(self) -> None:
        if {SPEAKER_SINK, MIC_FEED_SINK} <= _list_names("sinks") and MIC_SOURCE in _list_names("sources"):
            return
        for cmd in build_pactl_load_commands():
            try:
                res = subprocess.run(cmd, capture_output=True, text=True, check=True)
            except (OSError, subprocess.CalledProcessError):
                return
            self._module_ids.append(res.stdout.strip())

    def teardown_audio(self) -> None:
        for module_id in reversed(self._module_ids):
            subprocess.run(["pactl", "unload-module", module_id], capture_output=True)
        self._module_ids.clear()

    def push_camera_frame(self, frame: bytes | None) -> None:
        """Send a yuv420p frame to the virtual camera; None falls back to the placeholder."""
        self._latest_frame = frame

    async def start_camera(self) -> None:
        if self._camera_task or not self.camera_device.exists():
            return
        try:
            self._camera_proc = await asyncio.create_subprocess_exec(
                *build_camera_writer_args(self.camera_device),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
        except OSError:
            return
        self._camera_task = asyncio.create_task(self._feed_camera())

    async def _feed_camera(self) -> None:
        placeholder = placeholder_frame()
        proc = self._camera_proc
        assert proc and proc.stdin
        while proc.returncode is None:
            proc.stdin.write(self._latest_frame or placeholder)
            try:
                await proc.stdin.drain()
            except (BrokenPipeError, ConnectionResetError):
                return
            await asyncio.sleep(1 / CAMERA_FPS)

    async def stop_camera(self) -> None:
        if self._camera_task:
            self._camera_task.cancel()
            self._camera_task = None
        if self._camera_proc and self._camera_proc.returncode is None:
            self._camera_proc.kill()
            await self._camera_proc.wait()
        self._camera_proc = None

    def status(self) -> dict[str, bool]:
        sinks = _list_names("sinks")
        return {
            "speaker": SPEAKER_SINK in sinks,
            "mic": MIC_FEED_SINK in sinks and MIC_SOURCE in _list_names("sources"),
            "camera": self.camera_device.exists(),
            "camera_feeding": self._camera_task is not None and not self._camera_task.done(),
        }


def register_media_device_routes(app: web.Application) -> None:
    devices = VirtualMediaDevices()
    app[MEDIA_DEVICES_KEY] = devices

    async def handle_status(_request: web.Request) -> web.Response:
        return web.json_response(devices.status())

    app.router.add_get("/api/media/status", handle_status)


def attach_media_lifecycle(app: web.Application) -> None:
    """Create the devices when the real server starts; tests skip this so they never touch the host."""
    devices = app[MEDIA_DEVICES_KEY]

    async def _startup(_app: web.Application) -> None:
        devices.setup_audio()
        await devices.start_camera()

    async def _cleanup(_app: web.Application) -> None:
        await devices.stop_camera()
        devices.teardown_audio()

    app.on_startup.append(_startup)
    app.on_cleanup.append(_cleanup)
