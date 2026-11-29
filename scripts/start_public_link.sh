#!/usr/bin/env bash
# Publish only the call-only app (127.0.0.1:8090) to the internet with Tailscale Funnel.
set -euo pipefail

PORT="${1:-8090}"
tailscale funnel --bg "$PORT"
tailscale funnel status
echo "Restart the hub with ./scripts/start_hub.sh so call links use the public address."
