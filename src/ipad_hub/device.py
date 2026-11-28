"""USB iPad inspection via system libimobiledevice and libplist."""

from __future__ import annotations

import ctypes
from dataclasses import dataclass


@dataclass(slots=True)
class DeviceInfo:
    """Metadata read over USB lockdownd from a connected iOS device."""

    device_name: str
    product_type: str
    product_version: str
    build_version: str
    udid: str
    wifi_address: str


def inspect_usb_ipad() -> DeviceInfo | None:
    """Return metadata for the first USB-connected iPad/iOS device, or None."""
    try:
        imob = ctypes.CDLL("libimobiledevice-1.0.so.6")
        plist = ctypes.CDLL("libplist-2.0.so.4")
    except OSError:
        return None

    dev = ctypes.c_void_p()
    if imob.idevice_new(ctypes.byref(dev), None) != 0 or not dev:
        return None

    lockdown = ctypes.c_void_p()
    try:
        rc = imob.lockdownd_client_new_with_handshake(
            dev, ctypes.byref(lockdown), b"ipad-hub"
        )
        if rc != 0:
            rc = imob.lockdownd_client_new(
                dev, ctypes.byref(lockdown), b"ipad-hub"
            )
        if rc != 0 or not lockdown:
            return None

        values: dict[str, str] = {}
        keys = (
            b"DeviceName",
            b"ProductType",
            b"ProductVersion",
            b"BuildVersion",
            b"UniqueDeviceID",
            b"WiFiAddress",
        )
        for key in keys:
            node = ctypes.c_void_p()
            if (
                imob.lockdownd_get_value(lockdown, None, key, ctypes.byref(node)) == 0
                and node
            ):
                val = ctypes.c_char_p()
                plist.plist_get_string_val(node, ctypes.byref(val))
                values[key.decode("ascii")] = (
                    val.value.decode("utf-8", errors="replace") if val.value else ""
                )
                plist.plist_free(node)

        if not values.get("UniqueDeviceID") and not values.get("ProductType"):
            return None

        return DeviceInfo(
            device_name=values.get("DeviceName", "iPad"),
            product_type=values.get("ProductType", "Unknown"),
            product_version=values.get("ProductVersion", "Unknown"),
            build_version=values.get("BuildVersion", "Unknown"),
            udid=values.get("UniqueDeviceID", ""),
            wifi_address=values.get("WiFiAddress", ""),
        )
    finally:
        if lockdown:
            imob.lockdownd_client_free(lockdown)
        if dev:
            imob.idevice_free(dev)
