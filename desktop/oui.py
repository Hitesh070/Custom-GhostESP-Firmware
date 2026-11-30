"""Offline IEEE MAC OUI Vendor Lookup for Wi-Fi & BLE Discovery."""

from __future__ import annotations

import re

# Curated high-frequency IEEE OUI prefixes (XX:XX:XX -> Vendor)
OUI_TABLE: dict[str, str] = {
    "44:BD:8D": "Espressif",
    "24:0A:C4": "Espressif",
    "30:AE:A4": "Espressif",
    "7C:9E:BD": "Espressif",
    "A4:CF:12": "Espressif",
    "EC:62:60": "Espressif",
    "F4:12:FA": "Espressif",
    "B4:E6:2D": "Espressif",
    "00:1A:79": "Apple",
    "28:CF:E9": "Apple",
    "3C:15:C2": "Apple",
    "40:B3:95": "Apple",
    "A4:83:E7": "Apple",
    "F0:18:98": "Apple",
    "BC:92:6B": "Apple",
    "00:16:32": "Samsung",
    "18:67:B0": "Samsung",
    "34:23:BA": "Samsung",
    "8C:77:12": "Samsung",
    "D0:22:BE": "Samsung",
    "3C:5A:B4": "Google",
    "54:60:09": "Google",
    "F4:F5:D8": "Google",
    "94:EB:2C": "Google",
    "AA:24:51": "Motorola (Local)",
    "00:0E:C6": "ASIX/Motorola",
    "1C:56:FE": "Motorola",
    "40:78:6A": "Motorola",
    "14:CC:20": "TP-Link",
    "50:C7:BF": "TP-Link",
    "98:DA:C4": "TP-Link",
    "B0:BE:76": "TP-Link",
    "C0:25:E9": "TP-Link",
    "E8:DE:27": "TP-Link",
    "00:14:6C": "Netgear",
    "28:C6:8E": "Netgear",
    "A4:2B:8C": "Netgear",
    "04:D4:C4": "ASUS",
    "1C:87:2C": "ASUS",
    "B0:6E:BF": "ASUS",
    "04:CF:8C": "Xiaomi",
    "28:6C:07": "Xiaomi",
    "64:09:80": "Xiaomi",
    "78:11:DC": "Xiaomi",
    "B8:27:EB": "Raspberry Pi",
    "DC:A6:32": "Raspberry Pi",
    "E4:5F:01": "Raspberry Pi",
    "2C:CF:67": "Raspberry Pi",
    "00:1B:63": "Apple",
    "C4:41:1E": "Belkin",
    "00:17:88": "Philips Hue",
    "18:B4:30": "Nest",
    "74:75:48": "Amazon",
    "F0:F0:A4": "Amazon",
    "00:0C:29": "VMware",
    "00:50:56": "VMware",
    "08:00:27": "VirtualBox",
    "D8:3A:DD": "Raspberry Pi",
    "00:1E:52": "Intel",
    "80:86:F2": "Intel",
    "C8:5B:76": "Realtek",
    "00:E0:4C": "Realtek",
    "E4:A7:A0": "Broadcom",
    "00:10:18": "Broadcom",
    "CC:2D:E0": "Routerboard",
    "4C:5E:0C": "MikroTik",
    "FC:EC:DA": "Ubiquiti",
    "74:83:C2": "Ubiquiti",
}


def lookup_oui(mac: str) -> str:
    """Resolve MAC address to vendor string using offline OUI table."""
    if not mac:
        return ""
    cleaned = re.sub(r"[^0-9A-Fa-f]", "", mac).upper()
    if len(cleaned) < 6:
        return ""
    prefix = f"{cleaned[0:2]}:{cleaned[2:4]}:{cleaned[4:6]}"
    if prefix in OUI_TABLE:
        return OUI_TABLE[prefix]
    # Check locally administered MAC bit (bit 1 of first byte)
    if int(cleaned[0:2], 16) & 0x02:
        return "Randomized/Local"
    return ""
