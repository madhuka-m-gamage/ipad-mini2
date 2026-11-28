from pathlib import Path
from ipad_hub.certs import ensure_tls_bundle
from ipad_hub.config import HubConfig
from ipad_hub.server import create_http_bootstrap_app, create_https_hub_app


async def test_http_bootstrap_serves_profile_and_redirects_apps_to_https(aiohttp_client, tmp_path: Path):
    cfg = HubConfig(host_ip="10.144.208.93", http_port=8080, https_port=8443, data_dir=tmp_path)
    tls = ensure_tls_bundle(tmp_path / "certs", ["127.0.0.1", "10.144.208.93"])
    client = await aiohttp_client(create_http_bootstrap_app(cfg, tls))

    prof = await client.get("/ipad-hub.mobileconfig")
    assert prof.status == 200
    assert prof.headers["Content-Type"] == "application/x-apple-aspen-config"

    redir = await client.get("/call", allow_redirects=False)
    assert redir.status == 302
    assert redir.headers["Location"] == "https://10.144.208.93:8443/call"


async def test_https_hub_home_renders_launchpad_and_device_status(aiohttp_client, tmp_path: Path):
    cfg = HubConfig(host_ip="10.144.208.93", data_dir=tmp_path)
    client = await aiohttp_client(create_https_hub_app(cfg))
    resp = await client.get("/")
    html = await resp.text()
    assert resp.status == 200
    for path in ("/chrome", "/whatsapp", "/call", "/youtube", "/desktop"):
        assert path in html

    dev_resp = await client.get("/api/device")
    assert dev_resp.status == 200
    dev_json = await dev_resp.json()
    assert "connected" in dev_json
