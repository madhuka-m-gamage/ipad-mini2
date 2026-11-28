from pathlib import Path
from ipad_hub.config import HubConfig
from ipad_hub.server import create_https_hub_app
from ipad_hub.youtube_proxy import (
    build_ytdlp_search_args,
    build_ytdlp_stream_args,
    extract_video_id,
)


def test_build_ytdlp_args_enforces_h264_mp4():
    args = build_ytdlp_stream_args("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    fmt = args[args.index("-f") + 1]
    assert "avc1" in fmt
    assert "mp4a" in fmt
    assert "vp9" not in fmt and "av01" not in fmt


def test_build_ytdlp_search_args_uses_flat_playlist_json():
    args = build_ytdlp_search_args("sri lanka music", limit=8)
    assert "ytsearch8:sri lanka music" in args
    assert "--dump-json" in args
    assert "--flat-playlist" in args


def test_extract_video_id_accepts_watch_short_and_bare_ids():
    assert extract_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10s") == "dQw4w9WgXcQ"
    assert extract_video_id("https://youtu.be/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert extract_video_id("dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert extract_video_id("not a valid id!!") is None


async def test_youtube_page_renders_player_shell(aiohttp_client, tmp_path: Path):
    app = create_https_hub_app(HubConfig(host_ip="127.0.0.1", data_dir=tmp_path))
    client = await aiohttp_client(app)
    resp = await client.get("/youtube")
    assert resp.status == 200
    assert "/static/youtube.js" in await resp.text()
