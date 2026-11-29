"""Apple Configuration Profile (.mobileconfig) builder for iOS 12 WebClips & CA."""

from __future__ import annotations

import io
import plistlib
import uuid
from PIL import Image, ImageDraw, ImageFont


WEBCLIP_SPECS: tuple[tuple[str, str, str, tuple[int, int, int], str], ...] = (
    ("chrome", "Chrome Hub", "/chrome", (26, 115, 232), "G"),
    ("whatsapp", "WhatsApp", "/whatsapp", (37, 211, 102), "W"),
    ("call", "Video Call", "/call", (0, 150, 136), "V"),
    ("youtube", "YouTube", "/youtube", (229, 57, 53), "Y"),
    ("desktop", "Antigravity", "/desktop", (103, 58, 183), "A"),
)
# iOS 12 only allows camera and mic inside Safari itself, not in full-screen Home Screen apps.
SAFARI_WEBCLIPS = frozenset({"whatsapp", "call"})


def _render_icon_png(bg_rgb: tuple[int, int, int], glyph: str) -> bytes:
    img = Image.new("RGB", (180, 180), color=bg_rgb)
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((12, 12, 168, 168), radius=34, outline=(255, 255, 255), width=4)
    font = ImageFont.load_default()
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 92)
    except OSError:
        pass
    bbox = draw.textbbox((0, 0), glyph, font=font)
    w = bbox[2] - bbox[0]
    h = bbox[3] - bbox[1]
    draw.text(((180 - w) / 2 - bbox[0], (180 - h) / 2 - bbox[1]), glyph, fill=(255, 255, 255), font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _det_uuid(seed: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"madhuka.ipad.hub.{seed}")).upper()


def build_mobileconfig(base_https_url: str, ca_cert_der: bytes) -> bytes:
    """Return an Apple XML .mobileconfig with the Root CA and 5 Home Screen WebClips."""
    base = base_https_url.rstrip("/")
    payloads: list[dict[str, object]] = [
        {
            "PayloadCertificateFileName": "ipad-hub-ca.cer",
            "PayloadContent": ca_cert_der,
            "PayloadDescription": "Trusts the local Ubuntu Companion Hub HTTPS server",
            "PayloadDisplayName": "iPad Companion Hub Root CA",
            "PayloadIdentifier": "local.madhuka.ipadhub.ca",
            "PayloadType": "com.apple.security.root",
            "PayloadUUID": _det_uuid("root-ca"),
            "PayloadVersion": 1,
        }
    ]

    for slug, label, path, color, glyph in WEBCLIP_SPECS:
        payloads.append(
            {
                "FullScreen": slug not in SAFARI_WEBCLIPS,
                "Icon": _render_icon_png(color, glyph),
                "IsRemovable": True,
                "Label": label,
                "PayloadDescription": f"Launches {label}",
                "PayloadDisplayName": label,
                "PayloadIdentifier": f"local.madhuka.ipadhub.webclip.{slug}",
                "PayloadType": "com.apple.webClip.managed",
                "PayloadUUID": _det_uuid(f"webclip-{slug}"),
                "PayloadVersion": 1,
                "Precomposed": True,
                "URL": f"{base}{path}",
            }
        )

    profile: dict[str, object] = {
        "PayloadContent": payloads,
        "PayloadDescription": (
            "Installs local HTTPS certificate and Home Screen Chrome, WhatsApp, "
            "Video Call, YouTube, and Antigravity apps for iPad Mini 2."
        ),
        "PayloadDisplayName": "Madhuka iPad Mini 2 Companion Hub",
        "PayloadIdentifier": "local.madhuka.ipadhub.profile",
        "PayloadOrganization": "Madhuka Personal Lab",
        "PayloadRemovalDisallowed": False,
        "PayloadType": "Configuration",
        "PayloadUUID": _det_uuid("profile-root"),
        "PayloadVersion": 1,
    }
    return plistlib.dumps(profile, fmt=plistlib.FMT_XML)
