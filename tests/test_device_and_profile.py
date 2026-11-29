import plistlib
import subprocess
from pathlib import Path
from ipad_hub.certs import ensure_tls_bundle
from ipad_hub.config import detect_lan_ip
from ipad_hub.device import DeviceInfo, inspect_usb_ipad
from ipad_hub.profile import build_mobileconfig


def test_inspect_usb_ipad_returns_device_or_none():
    info = inspect_usb_ipad()
    assert info is None or (isinstance(info, DeviceInfo) and bool(info.product_type))


def test_detect_lan_ip_returns_ipv4():
    ip = detect_lan_ip()
    parts = ip.split(".")
    assert len(parts) == 4 and all(p.isdigit() for p in parts)


def test_ensure_tls_bundle_embeds_dynamic_san_ips(tmp_path: Path):
    bundle = ensure_tls_bundle(tmp_path / "certs", ["127.0.0.1", "10.144.208.93"])
    out = subprocess.check_output(
        ["openssl", "x509", "-in", str(bundle.server_cert), "-noout", "-ext", "subjectAltName"],
        text=True,
    )
    assert "IP Address:10.144.208.93" in out
    assert "IP Address:127.0.0.1" in out


def test_build_mobileconfig_contains_root_ca_and_five_webclips(tmp_path: Path):
    bundle = ensure_tls_bundle(tmp_path / "certs", ["10.144.208.93"])
    der = subprocess.check_output(
        ["openssl", "x509", "-in", str(bundle.ca_cert), "-outform", "DER"]
    )
    raw = build_mobileconfig("https://10.144.208.93:8443", der)
    doc = plistlib.loads(raw)
    payloads = doc["PayloadContent"]
    types = [p["PayloadType"] for p in payloads]
    assert types.count("com.apple.security.root") == 1
    assert types.count("com.apple.webClip.managed") == 5
    urls = {p["URL"] for p in payloads if p["PayloadType"] == "com.apple.webClip.managed"}
    assert urls == {
        "https://10.144.208.93:8443/chrome",
        "https://10.144.208.93:8443/whatsapp",
        "https://10.144.208.93:8443/call",
        "https://10.144.208.93:8443/youtube",
        "https://10.144.208.93:8443/desktop",
    }
    fullscreen = {
        p["URL"].rsplit("/", 1)[1]: p["FullScreen"]
        for p in payloads
        if p["PayloadType"] == "com.apple.webClip.managed"
    }
    assert fullscreen == {
        "chrome": True, "youtube": True, "desktop": True, "whatsapp": False, "call": False,
    }
