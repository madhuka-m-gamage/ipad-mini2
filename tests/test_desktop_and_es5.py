import asyncio
import re
from pathlib import Path
from types import SimpleNamespace

from ipad_hub.chrome_bridge import FrameGate
from ipad_hub.config import HubConfig
from ipad_hub.desktop_bridge import _pump_frames, extract_jpeg_frames, normalize_pointer_coords
from ipad_hub.server import create_https_hub_app

FORBIDDEN_POST_ES5 = re.compile(r"(\?\.|\?\?|\bglobalThis\b|\breplaceAll\s*\()")


def test_normalize_pointer_coords_clamps_to_stream_bounds():
    x, y = normalize_pointer_coords(0.5, 0.25, stream_w=1920, stream_h=1080)
    assert (x, y) == (960.0, 270.0)
    x2, y2 = normalize_pointer_coords(1.5, -0.2, stream_w=1920, stream_h=1080)
    assert (x2, y2) == (1920.0, 0.0)


def test_extract_jpeg_frames_splits_soi_eoi_markers():
    buf = bytearray(b"junk\xff\xd8hello\xff\xd9mid\xff\xd8world\xff\xd9tail\xff\xd8part")
    frames = extract_jpeg_frames(buf)
    assert frames == [b"\xff\xd8hello\xff\xd9", b"\xff\xd8world\xff\xd9"]
    assert bytes(buf) == b"\xff\xd8part"


def test_static_js_contains_no_post_es5_tokens():
    static_dir = Path("src/ipad_hub/static")
    js_files = sorted(static_dir.glob("*.js"))
    assert len(js_files) >= 4
    for js_file in js_files:
        text = js_file.read_text(encoding="utf-8")
        match = FORBIDDEN_POST_ES5.search(text)
        assert match is None, f"Post-ES5 token {match.group(0)!r} found in {js_file}"


async def test_desktop_page_renders_shell(aiohttp_client, tmp_path: Path):
    app = create_https_hub_app(HubConfig(host_ip="127.0.0.1", data_dir=tmp_path))
    client = await aiohttp_client(app)
    resp = await client.get("/desktop")
    assert resp.status == 200
    html = await resp.text()
    assert "/static/desktop.js" in html
    assert "id='pullBar'" in html and html.index("connectBtn") < html.index("deskStage")


async def test_pump_frames_sends_binary_newest_frame_through_gate(monkeypatch):
    class FakeStdout:
        def __init__(self):
            self.chunks = [b"\xff\xd8A\xff\xd9\xff\xd8B\xff\xd9", b""]

        async def read(self, _n):
            return self.chunks.pop(0)

    class FakeProc:
        stdout = FakeStdout()
        returncode = 0

        async def wait(self):
            return 0

    async def fake_exec(*_args, **_kwargs):
        return FakeProc()

    class FakeWs:
        closed = False

        def __init__(self):
            self.sent_bytes, self.sent_json = [], []

        async def send_bytes(self, data, compress=None):
            self.sent_bytes.append((data, compress))

        async def send_json(self, data):
            self.sent_json.append(data)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    bridge = SimpleNamespace(pw_fd=3, node_id=1)
    ws = FakeWs()
    await _pump_frames(bridge, ws, FrameGate())
    assert ws.sent_bytes == [(b"\xff\xd8B\xff\xd9", 0)]
    assert ws.sent_json == []
