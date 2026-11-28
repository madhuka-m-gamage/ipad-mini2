"""H.264 MP4 YouTube search and byte-range stream proxy via yt-dlp."""

from __future__ import annotations

import asyncio
import json
import re
import time
from urllib.parse import parse_qs, urlparse
import aiohttp
from aiohttp import web

VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
STREAM_CACHE_KEY = web.AppKey("yt_stream_cache", dict[str, tuple[float, str]])


def extract_video_id(raw: str) -> str | None:
    """Extract an 11-character YouTube video ID from URL or bare string."""
    val = raw.strip()
    if VIDEO_ID_RE.match(val):
        return val
    try:
        parsed = urlparse(val)
    except ValueError:
        return None
    if parsed.hostname in ("youtu.be", "www.youtu.be"):
        candidate = parsed.path.lstrip("/").split("/")[0]
        return candidate if VIDEO_ID_RE.match(candidate) else None
    if parsed.hostname and parsed.hostname.endswith("youtube.com"):
        qs = parse_qs(parsed.query)
        if "v" in qs and VIDEO_ID_RE.match(qs["v"][0]):
            return qs["v"][0]
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) >= 2 and parts[0] in ("shorts", "embed", "live") and VIDEO_ID_RE.match(parts[1]):
            return parts[1]
    return None


def build_ytdlp_stream_args(video_url: str) -> list[str]:
    """Return yt-dlp arguments selecting Safari 12-compatible H.264 + AAC MP4."""
    return [
        "yt-dlp",
        "--no-playlist",
        "--no-warnings",
        "-f",
        "best[ext=mp4][vcodec^=avc1][acodec^=mp4a][protocol^=http]/18/best[ext=mp4][vcodec^=avc1][acodec^=mp4a]",
        "-g",
        video_url,
    ]


def build_ytdlp_search_args(query: str, limit: int = 12) -> list[str]:
    """Return yt-dlp arguments for fast flat-playlist JSON search."""
    safe_limit = max(1, min(int(limit), 24))
    return [
        "yt-dlp",
        "--flat-playlist",
        "--dump-json",
        "--no-warnings",
        f"ytsearch{safe_limit}:{query}",
    ]


async def _resolve_direct_mp4_url(cache: dict[str, tuple[float, str]], video_id: str) -> str:
    now = time.monotonic()
    cached = cache.get(video_id)
    if cached and (now - cached[0]) < 900:
        return cached[1]

    watch_url = f"https://www.youtube.com/watch?v={video_id}"
    proc = await asyncio.create_subprocess_exec(
        *build_ytdlp_stream_args(watch_url),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, err = await proc.communicate()
    if proc.returncode != 0 or not out.strip():
        msg = err.decode("utf-8", errors="replace").strip() or "Failed to resolve H.264 stream"
        raise RuntimeError(msg)
    direct_url = out.decode("utf-8", errors="replace").strip().splitlines()[0]
    cache[video_id] = (now, direct_url)
    return direct_url


def _youtube_html() -> str:
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<meta name='apple-mobile-web-app-capable' content='yes'>"
        "<link rel='stylesheet' href='/static/hub.css'>"
        "<title>YouTube H.264</title></head><body>"
        "<div class='ipad-topbar'>"
        "<a class='ipad-btn ipad-btn-secondary' href='/'>Hub</a>"
        "<input id='ytQuery' class='ipad-input' style='flex:1;margin:0 8px' "
        "placeholder='Search YouTube or paste video link...'>"
        "<button class='ipad-btn' id='ytSearchBtn' type='button'>Search / Play</button>"
        "</div>"
        "<div class='ipad-wrap'>"
        "<div class='ipad-card' id='playerCard' style='display:none'>"
        "<div id='nowPlayingTitle' style='font-weight:700;margin-bottom:8px'></div>"
        "<video id='ytVideo' controls playsinline webkit-playsinline "
        "style='width:100%;max-height:460px;background:#000;border-radius:8px'></video>"
        "</div>"
        "<div id='ytStatus' style='margin:8px 0;color:#a7b6cc'>Search or paste any YouTube URL above.</div>"
        "<div id='ytResults' class='ipad-grid'></div>"
        "</div>"
        "<script src='/static/youtube.js'></script>"
        "</body></html>"
    )


def register_youtube_routes(app: web.Application) -> None:
    """Mount /youtube, /api/youtube/search, and /api/youtube/play routes."""
    app[STREAM_CACHE_KEY] = {}

    async def handle_page(_request: web.Request) -> web.Response:
        return web.Response(text=_youtube_html(), content_type="text/html")

    async def handle_search(request: web.Request) -> web.Response:
        q = request.query.get("q", "").strip()
        if not q:
            return web.json_response({"items": []})

        direct_id = extract_video_id(q)
        if direct_id:
            return web.json_response(
                {
                    "items": [
                        {
                            "id": direct_id,
                            "title": f"Direct Video ({direct_id})",
                            "channel": "YouTube",
                            "duration": 0,
                            "thumbnail": f"https://i.ytimg.com/vi/{direct_id}/hqdefault.jpg",
                        }
                    ]
                }
            )

        proc = await asyncio.create_subprocess_exec(
            *build_ytdlp_search_args(q, limit=12),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        out, _ = await proc.communicate()
        items = []
        for line in out.decode("utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            vid = entry.get("id")
            if vid and VIDEO_ID_RE.match(str(vid)):
                items.append(
                    {
                        "id": vid,
                        "title": entry.get("title") or vid,
                        "channel": entry.get("uploader") or entry.get("channel") or "",
                        "duration": entry.get("duration") or 0,
                        "thumbnail": f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg",
                    }
                )
        return web.json_response({"items": items})

    async def handle_play(request: web.Request) -> web.StreamResponse:
        raw_id = request.query.get("id", "")
        vid = extract_video_id(raw_id)
        if not vid:
            raise web.HTTPBadRequest(text="Invalid video ID")

        try:
            upstream_url = await _resolve_direct_mp4_url(request.app[STREAM_CACHE_KEY], vid)
        except RuntimeError as exc:
            raise web.HTTPBadGateway(text=str(exc)) from exc

        req_headers: dict[str, str] = {}
        if "Range" in request.headers:
            req_headers["Range"] = request.headers["Range"]

        async with aiohttp.ClientSession() as session:
            async with session.get(upstream_url, headers=req_headers) as up_resp:
                out_headers: dict[str, str] = {
                    "Content-Type": up_resp.headers.get("Content-Type", "video/mp4"),
                    "Accept-Ranges": "bytes",
                }
                for hdr in ("Content-Length", "Content-Range"):
                    if hdr in up_resp.headers:
                        out_headers[hdr] = up_resp.headers[hdr]

                stream_resp = web.StreamResponse(status=up_resp.status, headers=out_headers)
                await stream_resp.prepare(request)
                async for chunk in up_resp.content.iter_chunked(65536):
                    await stream_resp.write(chunk)
                await stream_resp.write_eof()
                return stream_resp

    app.router.add_get("/youtube", handle_page)
    app.router.add_get("/api/youtube/search", handle_search)
    app.router.add_get("/api/youtube/play", handle_play)
