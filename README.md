# ipad-hub — iPad Mini 2 Companion Hub

A zero-root Ubuntu companion server for an iPad Mini 2 (iOS 12.5.8). It provisions the iPad with a
configuration profile (local Root CA + Home Screen web clips) and serves strict-ES5 web apps over
trusted HTTPS: remote Chrome / WhatsApp Web, WebRTC video calls with Android, an H.264 YouTube proxy,
and Wayland desktop remote control.

See [PROJECT_STATUS.md](PROJECT_STATUS.md) for what is built and what is next.

## Run it (Ubuntu)

System packages: `python3`, `uv`, `openssl`, `google-chrome`, `yt-dlp`, `gst-launch-1.0` (`pipewiresrc`),
`python3-gi`, `libimobiledevice-1.0-6`, `libplist-2.0-4`.

```bash
uv venv --python /usr/bin/python3 --system-site-packages .venv
uv pip install -e ".[dev]"
.venv/bin/pytest -v
./scripts/start_hub.sh
```

Open the printed `http://<lan-ip>:8080` URL in iPad Safari. Runtime options are CLI flags
(`--host-ip`, `--http-port`, `--https-port`, `--cdp-port`, `--data-dir`); no environment variables or secrets.

## Checks (same as CI)

```bash
.venv/bin/ruff check .
.venv/bin/pytest -v
python -m build
```

## Contributing

Branches, PR flow and agent rules: [docs/WORKFLOW.md](docs/WORKFLOW.md), [CLAUDE.md](CLAUDE.md), [AGENTS.md](AGENTS.md).
