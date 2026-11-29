"""Configuration and network detection for iPad Companion Hub."""

from __future__ import annotations

import socket
from dataclasses import dataclass, field
from pathlib import Path


def detect_lan_ip() -> str:
    """Return the active outbound IPv4 address, or 127.0.0.1 when offline."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        return ip if ip else "127.0.0.1"
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


@dataclass(slots=True)
class HubConfig:
    """Runtime settings for the HTTP onboarding and HTTPS companion servers."""

    host_ip: str = field(default_factory=detect_lan_ip)
    http_port: int = 8080
    https_port: int = 8443
    cdp_port: int = 9222
    data_dir: Path = field(default_factory=lambda: Path("data"))
    chrome_binary: str = "/usr/bin/google-chrome"
    public_port: int = 8090
    public_url: str = ""
    turn_url: str = ""
    turn_user: str = ""
    turn_pass: str = ""

    @property
    def base_https_url(self) -> str:
        return f"https://{self.host_ip}:{self.https_port}"

    @property
    def base_http_url(self) -> str:
        return f"http://{self.host_ip}:{self.http_port}"
