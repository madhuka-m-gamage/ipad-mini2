#!/usr/bin/env bash
# Start the iPad Mini 2 Companion Hub and print the setup URL.
set -euo pipefail
cd "$(dirname "$0")/.."

.venv/bin/python - <<'PY'
from ipad_hub.config import detect_lan_ip
from ipad_hub.device import inspect_usb_ipad

dev = inspect_usb_ipad()
if dev:
    print(f"USB iPad: {dev.device_name} — {dev.product_type} — iOS {dev.product_version}")
else:
    print("No USB iPad detected (Wi-Fi companion mode still works)")
print(f"Setup URL (open in iPad Safari): http://{detect_lan_ip()}:8080")
PY

exec .venv/bin/ipad-hub "$@"
