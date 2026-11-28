"""Local Root CA and iOS 12-compliant SAN leaf certificate generator."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(slots=True)
class TlsBundle:
    """Paths to generated CA and server TLS artifacts."""

    ca_cert: Path
    ca_key: Path
    server_cert: Path
    server_key: Path


def _cert_has_all_sans(server_cert: Path, san_ips: list[str]) -> bool:
    if not server_cert.exists():
        return False
    try:
        out = subprocess.check_output(
            ["openssl", "x509", "-in", str(server_cert), "-noout", "-ext", "subjectAltName"],
            text=True,
            stderr=subprocess.DEVNULL,
        )
    except subprocess.CalledProcessError:
        return False
    return all(f"IP Address:{ip}" in out for ip in san_ips)


def ensure_tls_bundle(certs_dir: Path, san_ips: list[str]) -> TlsBundle:
    """Ensure a local Root CA and <=825-day SAN server certificate exist."""
    certs_dir.mkdir(parents=True, exist_ok=True)
    ca_key = certs_dir / "ca.key"
    ca_cert = certs_dir / "ca.crt"
    server_key = certs_dir / "server.key"
    server_cert = certs_dir / "server.crt"

    unique_ips = list(dict.fromkeys(["127.0.0.1", *san_ips]))

    if not ca_key.exists() or not ca_cert.exists():
        ca_cnf = certs_dir / "ca.cnf"
        ca_cnf.write_text(
            "[req]\n"
            "distinguished_name = dn\n"
            "x509_extensions = v3_ca\n"
            "prompt = no\n"
            "[dn]\n"
            "CN = iPad Companion Hub Root CA\n"
            "O = Madhuka Personal Hub\n"
            "[v3_ca]\n"
            "basicConstraints = critical,CA:TRUE\n"
            "keyUsage = critical,keyCertSign,cRLSign\n"
            "subjectKeyIdentifier = hash\n",
            encoding="utf-8",
        )
        subprocess.run(
            [
                "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                "-keyout", str(ca_key),
                "-out", str(ca_cert),
                "-days", "3650",
                "-sha256",
                "-config", str(ca_cnf),
            ],
            check=True,
            capture_output=True,
        )

    if not server_key.exists() or not _cert_has_all_sans(server_cert, unique_ips):
        csr_path = certs_dir / "server.csr"
        ext_path = certs_dir / "server_ext.cnf"
        san_entries = ",".join([f"IP:{ip}" for ip in unique_ips] + ["DNS:localhost"])
        ext_path.write_text(
            "basicConstraints = CA:FALSE\n"
            "keyUsage = critical,digitalSignature,keyEncipherment\n"
            "extendedKeyUsage = serverAuth\n"
            f"subjectAltName = {san_entries}\n",
            encoding="utf-8",
        )
        subprocess.run(
            [
                "openssl", "req", "-newkey", "rsa:2048", "-nodes",
                "-keyout", str(server_key),
                "-out", str(csr_path),
                "-subj", f"/CN={unique_ips[-1]}/O=Madhuka Personal Hub",
            ],
            check=True,
            capture_output=True,
        )
        # iOS 12/13 TLS policy enforces max validity <= 825 days for server certs
        subprocess.run(
            [
                "openssl", "x509", "-req",
                "-in", str(csr_path),
                "-CA", str(ca_cert),
                "-CAkey", str(ca_key),
                "-CAcreateserial",
                "-out", str(server_cert),
                "-days", "800",
                "-sha256",
                "-extfile", str(ext_path),
            ],
            check=True,
            capture_output=True,
        )

    return TlsBundle(
        ca_cert=ca_cert,
        ca_key=ca_key,
        server_cert=server_cert,
        server_key=server_key,
    )
