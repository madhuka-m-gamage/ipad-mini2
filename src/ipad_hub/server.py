"""HTTP onboarding listener and HTTPS companion hub application."""

from __future__ import annotations

import argparse
import asyncio
import dataclasses
import ssl
import subprocess
from pathlib import Path
from aiohttp import web

from ipad_hub.certs import TlsBundle, ensure_tls_bundle
from ipad_hub.config import HubConfig, detect_lan_ip
from ipad_hub.device import inspect_usb_ipad
from ipad_hub.media_bridge import register_media_bridge_routes
from ipad_hub.media_devices import attach_media_lifecycle, register_media_device_routes
from ipad_hub.profile import build_mobileconfig
from ipad_hub.signaling import create_public_call_app

STATIC_DIR = Path(__file__).parent / "static"
APP_ROUTES = ("/chrome", "/whatsapp", "/call", "/youtube", "/desktop")
HUB_CONFIG_KEY = web.AppKey("hub_config", HubConfig)


def create_http_bootstrap_app(config: HubConfig, tls: TlsBundle) -> web.Application:
    """Create the plain-HTTP onboarding server (:8080) for iOS 12 setup."""
    app = web.Application()
    ca_der = subprocess.check_output(
        ["openssl", "x509", "-in", str(tls.ca_cert), "-outform", "DER"]
    )
    mobileconfig_bytes = build_mobileconfig(config.base_https_url, ca_der)
    ca_pem_bytes = tls.ca_cert.read_bytes()

    async def handle_index(_request: web.Request) -> web.Response:
        html = (
            "<!doctype html><html><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<title>iPad Mini 2 Setup</title>"
            "<style>body{font-family:-apple-system,sans-serif;background:#0f141d;color:#eef3fb;"
            "padding:24px;max-width:760px;margin:auto}"
            ".box{background:#192334;padding:18px;border-radius:12px;margin:14px 0}"
            "a.btn{display:inline-block;background:#2663eb;color:#fff;padding:12px 18px;"
            "border-radius:8px;text-decoration:none;font-weight:700}</style></head><body>"
            "<h1>Madhuka iPad Mini 2 Companion Setup</h1>"
            "<div class='box'><h3>Step 1: Install Companion Profile</h3>"
            "<p>Tap below in Safari, then open <b>Settings &gt; General &gt; Profile</b> to install.</p>"
            "<p><a class='btn' href='/ipad-hub.mobileconfig'>Install iPad Hub Profile</a></p></div>"
            "<div class='box'><h3>Step 2: Enable Certificate Trust (Required for Video Calls)</h3>"
            "<p>Open <b>Settings &gt; General &gt; About &gt; Certificate Trust Settings</b> "
            "and switch ON trust for <b>iPad Companion Hub Root CA</b>.</p></div>"
            f"<div class='box'><h3>Step 3: Launch Hub</h3>"
            f"<p><a class='btn' href='{config.base_https_url}/'>Open HTTPS Companion Hub</a></p></div>"
            "</body></html>"
        )
        return web.Response(text=html, content_type="text/html")

    async def handle_mobileconfig(_request: web.Request) -> web.Response:
        return web.Response(
            body=mobileconfig_bytes,
            headers={
                "Content-Type": "application/x-apple-aspen-config",
                "Content-Disposition": 'attachment; filename="ipad-hub.mobileconfig"',
            },
        )

    async def handle_ca(_request: web.Request) -> web.Response:
        return web.Response(
            body=ca_pem_bytes,
            headers={"Content-Type": "application/x-x509-ca-cert"},
        )

    async def handle_redirect(request: web.Request) -> web.Response:
        target = f"{config.base_https_url}{request.rel_url}"
        raise web.HTTPFound(location=target)

    app.router.add_get("/", handle_index)
    app.router.add_get("/ipad-hub.mobileconfig", handle_mobileconfig)
    app.router.add_get("/ca.crt", handle_ca)
    for route in APP_ROUTES:
        app.router.add_get(route, handle_redirect)
    return app


def create_https_hub_app(config: HubConfig) -> web.Application:
    """Create the HTTPS companion hub server (:8443) for iOS 12 WebClips."""
    app = web.Application()
    app[HUB_CONFIG_KEY] = config

    async def handle_launchpad(_request: web.Request) -> web.Response:
        dev = inspect_usb_ipad()
        badge = (
            f"{dev.device_name} ({dev.product_type} — iOS {dev.product_version})"
            if dev
            else "Wi-Fi Companion Mode"
        )
        html = (
            "<!doctype html><html><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<meta name='apple-mobile-web-app-capable' content='yes'>"
            "<link rel='stylesheet' href='/static/hub.css'>"
            "<title>iPad Companion Hub</title></head><body>"
            f"<div class='ipad-topbar'><strong>iPad Companion Hub</strong><span>{badge}</span></div>"
            "<div class='ipad-wrap'><div class='ipad-grid'>"
            "<a class='ipad-tile' href='/chrome'><strong>Chrome Hub</strong>"
            "<span>Desktop Chrome 158 with Sinhala &amp; English input</span></a>"
            "<a class='ipad-tile' href='/whatsapp'><strong>WhatsApp Web</strong>"
            "<span>Full WhatsApp messaging via Chrome session</span></a>"
            "<a class='ipad-tile' href='/call'><strong>Video Call</strong>"
            "<span>Direct camera &amp; mic calls with Android phones</span></a>"
            "<a class='ipad-tile' href='/youtube'><strong>YouTube H.264</strong>"
            "<span>Hardware-decoded MP4 video search &amp; playback</span></a>"
            "<a class='ipad-tile' href='/desktop'><strong>Antigravity Remote</strong>"
            "<span>Touch control for Ubuntu Wayland &amp; Antigravity IDE</span></a>"
            "</div></div></body></html>"
        )
        return web.Response(text=html, content_type="text/html")

    async def handle_device_api(_request: web.Request) -> web.Response:
        dev = inspect_usb_ipad()
        if dev is None:
            return web.json_response({"connected": False, "device": None})
        return web.json_response({"connected": True, "device": dataclasses.asdict(dev)})

    app.router.add_get("/", handle_launchpad)
    app.router.add_get("/api/device", handle_device_api)
    app.router.add_static("/static", STATIC_DIR)

    # Feature modules register routes automatically as implemented
    register_media_device_routes(app)
    register_media_bridge_routes(app)

    try:
        from ipad_hub.signaling import register_call_routes
        register_call_routes(app, config)
    except ImportError:
        pass

    try:
        from ipad_hub.chrome_bridge import register_chrome_routes
        register_chrome_routes(app, config)
    except ImportError:
        pass

    try:
        from ipad_hub.youtube_proxy import register_youtube_routes
        register_youtube_routes(app)
    except ImportError:
        pass

    try:
        from ipad_hub.desktop_bridge import register_desktop_routes
        register_desktop_routes(app)
    except ImportError:
        pass

    return app


async def _serve_both(config: HubConfig) -> None:
    tls = ensure_tls_bundle(config.data_dir / "certs", [config.host_ip, "127.0.0.1"])
    http_app = create_http_bootstrap_app(config, tls)
    https_app = create_https_hub_app(config)
    attach_media_lifecycle(https_app)

    ssl_ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    ssl_ctx.load_cert_chain(certfile=str(tls.server_cert), keyfile=str(tls.server_key))

    http_runner = web.AppRunner(http_app)
    https_runner = web.AppRunner(https_app)
    public_runner = web.AppRunner(create_public_call_app(config))
    await http_runner.setup()
    await https_runner.setup()
    await public_runner.setup()

    await web.TCPSite(http_runner, "0.0.0.0", config.http_port).start()
    await web.TCPSite(https_runner, "0.0.0.0", config.https_port, ssl_context=ssl_ctx).start()
    await web.TCPSite(public_runner, "127.0.0.1", config.public_port).start()

    print(f"Setup URL (open in iPad Safari): {config.base_http_url}")
    print(f"HTTPS Hub URL:                   {config.base_https_url}")
    if config.public_url:
        print(f"Public call links:               {config.public_url}/call/<room>")
    try:
        await asyncio.Event().wait()
    finally:
        await public_runner.cleanup()
        await https_runner.cleanup()
        await http_runner.cleanup()


def main() -> None:
    parser = argparse.ArgumentParser(description="Start iPad Mini 2 Companion Hub")
    parser.add_argument("--host-ip", default=detect_lan_ip())
    parser.add_argument("--http-port", type=int, default=8080)
    parser.add_argument("--https-port", type=int, default=8443)
    parser.add_argument("--cdp-port", type=int, default=9222)
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--public-port", type=int, default=8090)
    parser.add_argument("--public-url", default="", help="e.g. https://laptop.tailnet.ts.net")
    parser.add_argument("--turn-url", default="")
    parser.add_argument("--turn-user", default="")
    parser.add_argument("--turn-pass", default="")
    args = parser.parse_args()
    cfg = HubConfig(
        host_ip=args.host_ip,
        http_port=args.http_port,
        https_port=args.https_port,
        cdp_port=args.cdp_port,
        data_dir=args.data_dir,
        public_port=args.public_port,
        public_url=args.public_url,
        turn_url=args.turn_url,
        turn_user=args.turn_user,
        turn_pass=args.turn_pass,
    )
    asyncio.run(_serve_both(cfg))


if __name__ == "__main__":
    main()
