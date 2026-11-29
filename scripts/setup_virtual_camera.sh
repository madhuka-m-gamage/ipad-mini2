#!/usr/bin/env bash
# One-time setup: create the "iPad Camera" virtual webcam at /dev/video10 and keep it after reboots.
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "Please run with sudo: sudo $0"
  exit 1
fi

echo 'options v4l2loopback devices=1 video_nr=10 card_label="iPad Camera" exclusive_caps=1' \
  > /etc/modprobe.d/ipad-hub-v4l2loopback.conf
echo v4l2loopback > /etc/modules-load.d/ipad-hub.conf

modprobe -r v4l2loopback 2>/dev/null || true
modprobe v4l2loopback

ls -l /dev/video10
echo "Virtual camera ready. Restart the hub with ./scripts/start_hub.sh"
