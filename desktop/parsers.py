"""Stateful and line-oriented telemetry parsers for GhostESP serial output."""

from __future__ import annotations

import json
import re
import struct
import time
from dataclasses import dataclass, field
from typing import Any

from dsp import shannon_entropy

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]")
MAC_RE = re.compile(r"\b([0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5})\b")

MIRROR_MAGIC_BYTES = struct.pack("<I", 0x47455350)  # b"PSEG"
MIRROR_END_BYTES = struct.pack("<I", 0x444E4547)    # b"GEND"
MIRROR_HDR_FMT = "<IBHHHHI"
MIRROR_HDR_SIZE = struct.calcsize(MIRROR_HDR_FMT)   # 17 bytes


def extract_mirror_packets(buf: bytearray) -> list[tuple[int, int, int, int, int, bytes]]:
    """Extract binary GhostESP ScreenMirror packets from a serial RX buffer in-place."""
    packets: list[tuple[int, int, int, int, int, bytes]] = []
    while True:
        idx = buf.find(MIRROR_MAGIC_BYTES)
        if idx == -1:
            break
        if len(buf) - idx < MIRROR_HDR_SIZE:
            break
        _marker, cmd, x1, y1, x2, y2, data_len = struct.unpack_from(MIRROR_HDR_FMT, buf, idx)
        if cmd < 1 or cmd > 6 or data_len > 256000:
            # False sync; skip magic byte and continue scanning
            del buf[idx : idx + 1]
            continue
        if cmd == 1:
            if x1 == 0 or y1 == 0 or x1 > 1024 or y1 > 1024 or data_len != 0:
                del buf[idx : idx + 1]
                continue
        elif x1 > x2 or y1 > y2 or x2 >= 1024 or y2 >= 1024 or (x2 - x1 + 1) * (y2 - y1 + 1) > 800 * 800:
            del buf[idx : idx + 1]
            continue
        cs_len = 2 if cmd in (2, 3) else 0
        extra = 0 if cmd == 1 else (cs_len + 4)  # [2B cs] + 4B GEND
        total_len = MIRROR_HDR_SIZE + data_len + extra
        if len(buf) - idx < total_len:
            break
        payload_start = idx + MIRROR_HDR_SIZE
        if cmd != 1:
            end_off = payload_start + data_len + cs_len
            if buf[end_off : end_off + 4] != MIRROR_END_BYTES:
                del buf[idx : idx + 1]
                continue
        payload = bytes(buf[payload_start : payload_start + data_len])
        del buf[idx : idx + total_len]
        packets.append((cmd, x1, y1, x2, y2, payload))
    return packets


def decode_mirror_pixels(cmd: int, w: int, h: int, payload: bytes, swap_bytes: bool = False) -> bytes:
    """Decode GhostESP ScreenMirror payload (cmd 0x02..0x06) into tightly packed RGB888 bytes."""
    if w <= 0 or h <= 0 or w * h > 800 * 800:
        return b""
    n = w * h
    out = bytearray(n * 3)

    if cmd == 0x04:  # 8-bit RGB332
        for i in range(min(n, len(payload))):
            v = payload[i]
            out[i * 3] = ((v >> 5) & 0x07) * 255 // 7
            out[i * 3 + 1] = ((v >> 2) & 0x07) * 255 // 7
            out[i * 3 + 2] = (v & 0x03) * 255 // 3
    elif cmd == 0x05:  # 8-bit RGB332 RLE
        px = 0
        p = 0
        while p + 1 < len(payload) and px < n:
            cnt = payload[p]
            v = payload[p + 1]
            p += 2
            r = ((v >> 5) & 0x07) * 255 // 7
            g = ((v >> 2) & 0x07) * 255 // 7
            b = (v & 0x03) * 255 // 3
            for _ in range(cnt):
                if px >= n:
                    break
                out[px * 3 : px * 3 + 3] = bytes((r, g, b))
                px += 1
    elif cmd == 0x06:  # 12-bit packed RGB444 (2 px -> 3 bytes)
        px = 0
        p = 0
        while p < len(payload) and px < n:
            if p + 2 < len(payload) and px + 1 < n:
                b0, b1, b2 = payload[p], payload[p + 1], payload[p + 2]
                p += 3
                p0 = (b0 << 4) | (b1 >> 4)
                p1 = ((b1 & 0x0F) << 8) | b2
                for val in (p0, p1):
                    out[px * 3] = ((val >> 8) & 0x0F) * 17
                    out[px * 3 + 1] = ((val >> 4) & 0x0F) * 17
                    out[px * 3 + 2] = (val & 0x0F) * 17
                    px += 1
            elif p + 1 < len(payload):
                p0 = (payload[p] << 4) | (payload[p + 1] >> 4)
                p += 2
                out[px * 3] = ((p0 >> 8) & 0x0F) * 17
                out[px * 3 + 1] = ((p0 >> 4) & 0x0F) * 17
                out[px * 3 + 2] = (p0 & 0x0F) * 17
                px += 1
            else:
                break
    elif cmd == 0x02:  # 16-bit RGB565 raw
        for i in range(min(n, len(payload) // 2)):
            b0, b1 = payload[i * 2], payload[i * 2 + 1]
            val = ((b0 << 8) | b1) if swap_bytes else ((b1 << 8) | b0)
            out[i * 3] = ((val >> 11) & 0x1F) * 255 // 31
            out[i * 3 + 1] = ((val >> 5) & 0x3F) * 255 // 63
            out[i * 3 + 2] = (val & 0x1F) * 255 // 31
    elif cmd == 0x03:  # 16-bit RGB565 RLE (big-endian val in screen_mirror.c)
        px = 0
        p = 0
        while p + 2 < len(payload) and px < n:
            cnt = payload[p]
            b0, b1 = payload[p + 1], payload[p + 2]
            p += 3
            val = ((b1 << 8) | b0) if swap_bytes else ((b0 << 8) | b1)
            r = ((val >> 11) & 0x1F) * 255 // 31
            g = ((val >> 5) & 0x3F) * 255 // 63
            b = (val & 0x1F) * 255 // 31
            for _ in range(cnt):
                if px >= n:
                    break
                out[px * 3 : px * 3 + 3] = bytes((r, g, b))
                px += 1
    return bytes(out)


def strip_ansi(text: str) -> str:
    """Remove ANSI escape sequences, NUL bytes, and trailing whitespace."""
    return ANSI_RE.sub("", text or "").replace("\x00", "").strip()


@dataclass
class ParsedEvent:
    kind: str
    data: dict[str, Any] = field(default_factory=dict)


def decode_nrf24_packet(channel: int, rate: str, hex_str: str) -> dict[str, Any]:
    """Heuristically decode a raw 32-byte NRF24 promiscuous frame."""
    try:
        raw = bytes.fromhex((hex_str or "").strip())
    except ValueError:
        return {"protocol": "INVALID", "ascii": "", "summary": "Malformed hex", "entropy": 0.0}
    if not raw:
        return {"protocol": "INVALID", "ascii": "", "summary": "Malformed hex", "entropy": 0.0}

    ascii_chars = "".join(chr(b) if 32 <= b <= 126 else "." for b in raw[:16])
    addr_guess = ":".join(f"{b:02X}" for b in raw[:5])

    # Heuristic protocol classification
    if channel in (2, 26, 80) and rate == "1Mbps":
        # BLE advertising channels: 2402, 2426, 2480 MHz
        proto = "BLE Adv / 1M GFSK"
    elif len(raw) >= 10 and raw[5] in (0x00, 0x0F, 0xC1, 0xC2, 0xD1, 0x4F) and rate == "2Mbps":
        proto = "Logitech Unifying / HID"
    elif raw[0] in (0xAA, 0x55, 0xAB, 0x54):
        proto = "Enhanced ShockBurst (ESB)"
    elif sum(1 for b in raw[:16] if 32 <= b <= 126) >= 10:
        proto = "Telemetry / ASCII Frame"
    else:
        proto = f"GFSK Raw ({rate})"

    summary = f"Addr~[{addr_guess}] | H={shannon_entropy(raw):.2f}b/B | {ascii_chars}"
    return {"protocol": proto, "ascii": ascii_chars, "summary": summary, "entropy": round(shannon_entropy(raw), 2)}


def dewhiten_ble(data: bytes, ble_channel: int) -> bytes:
    """Apply BLE 7-bit LFSR de-whitening (x^7 + x^4 + 1) for a given BLE channel."""
    lfsr = (ble_channel & 0x3F) | 0x40
    out = bytearray(len(data))
    for i, b in enumerate(data):
        val = 0
        for bit in range(8):
            msb = (lfsr >> 6) & 1
            lfsr = ((lfsr << 1) & 0x7F) | msb
            if msb:
                lfsr ^= 0x10  # x^4 feedback
            in_bit = (b >> bit) & 1
            val |= (in_bit ^ msb) << bit
        out[i] = val
    return bytes(out)


def write_nrf24_pcap(path: str, packets: list[dict[str, Any]]) -> int:
    """Export captured NRF24 frames to a Wireshark-readable .pcap file (DLT_USER0=147)."""
    # Global header: magic, v2.4, tz=0, sigfigs=0, snaplen=256, network=147 (DLT_USER0)
    hdr = struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 256, 147)
    count = 0
    with open(path, "wb") as fh:
        fh.write(hdr)
        base_ts = int(time.time())
        for idx, pkt in enumerate(packets):
            hex_str = str(pkt.get("hex", ""))
            try:
                raw = bytes.fromhex(hex_str)
            except ValueError:
                continue
            ch = int(pkt.get("channel", 0)) & 0xFF
            pipe = int(pkt.get("pipe", 0)) & 0xFF
            # Prepend 2-byte metadata header (ch, pipe) + raw payload
            frame = bytes([ch, pipe]) + raw
            rec_hdr = struct.pack("<IIII", base_ts + idx, 0, len(frame), len(frame))
            fh.write(rec_hdr)
            fh.write(frame)
            count += 1
    return count


class GhostTelemetryParser:
    """Incrementally parses GhostESP CLI lines into structured events."""

    def __init__(self) -> None:
        self._current_ap: dict[str, Any] | None = None
        self._current_ble: dict[str, Any] | None = None
        self._ap_block_idx = 0
        self._in_ble_table = False

    def flush_pending_ap(self) -> ParsedEvent | None:
        """Flush buffered multi-line AP entry (e.g., on prompt or next block)."""
        if self._current_ap and self._current_ap.get("bssid"):
            ap = dict(self._current_ap)
            self._current_ap = None
            return ParsedEvent("wifi_ap", ap)
        self._current_ap = None
        return None

    def flush_pending_ble(self) -> ParsedEvent | None:
        """Flush buffered multi-line BLE entry (`bledetect` / `listadv`)."""
        if self._current_ble and self._current_ble.get("mac"):
            ble = dict(self._current_ble)
            self._current_ble = None
            return ParsedEvent("ble_device", ble)
        self._current_ble = None
        return None

    def feed_line(self, raw_line: str) -> list[ParsedEvent]:
        """Parse one incoming serial line and emit 0..N structured events."""
        clean = strip_ansi(raw_line)
        events: list[ParsedEvent] = []
        if not clean:
            return events

        # Flush pending AP/BLE blocks if we hit the prompt or an unrelated section banner
        if clean.startswith(("ghost>", "ghost >", "===")):
            flushed = self.flush_pending_ap()
            if flushed:
                events.append(flushed)
            flushed_ble = self.flush_pending_ble()
            if flushed_ble:
                events.append(flushed_ble)

        # 1. Structured [TEMP_JSON] telemetry
        if "[TEMP_JSON]" in clean:
            idx = clean.find("{")
            if idx != -1:
                try:
                    payload = json.loads(clean[idx:])
                    events.append(ParsedEvent("temp_json", payload))
                    return events
                except json.JSONDecodeError:
                    pass

        # Text fallback for `temp` command
        m_temp = re.search(r"Current Die Temp\s*:\s*(-?\d+(?:\.\d+)?)\s*C\s*\((-?\d+(?:\.\d+)?)\s*F\)\s*\[([^\]]+)\]", clean)
        if m_temp:
            events.append(ParsedEvent("temp_text", {
                "temp_c": float(m_temp.group(1)),
                "temp_f": float(m_temp.group(2)),
                "band": m_temp.group(3).strip(),
            }))
            return events

        # 2. Multi-line `scanap` / `list -a` AP block parsing
        m_ssid = re.match(r"^\[\d+\]\s*SSID:\s*(.*?)(?:,\s*)?$", clean)
        if m_ssid:
            flushed = self.flush_pending_ap()
            if flushed:
                events.append(flushed)
            ssid = m_ssid.group(1).strip().rstrip(",")
            self._current_ap = {
                "bssid": "",
                "ssid": ssid or "<Hidden>",
                "channel": 0,
                "rssi": -100,
                "security": "UNKNOWN",
                "vendor": "",
                "threat": "CLEAN",
            }
            return events

        if self._current_ap is not None:
            m_bssid = re.search(r"BSSID:\s*([0-9A-Fa-f:]{17})", clean)
            if m_bssid:
                self._current_ap["bssid"] = m_bssid.group(1).upper()
                return events
            m_rssi = re.search(r"RSSI:\s*(-?\d+)", clean)
            if m_rssi:
                self._current_ap["rssi"] = int(m_rssi.group(1))
                return events
            m_ch = re.search(r"Channel:\s*(\d+)", clean)
            if m_ch:
                self._current_ap["channel"] = int(m_ch.group(1))
                return events
            m_sec = re.search(r"(?:Security|Auth|Encryption):\s*([^,]+)", clean, re.IGNORECASE)
            if m_sec:
                self._current_ap["security"] = m_sec.group(1).strip().rstrip(",")
                return events
            m_vnd = re.search(r"Vendor:\s*(.+)", clean)
            if m_vnd:
                self._current_ap["vendor"] = m_vnd.group(1).strip().rstrip(",")
                flushed = self.flush_pending_ap()
                if flushed:
                    events.append(flushed)
                return events

        # 3. `roguedetect status` table rows: BSSID | Ch | RSSI | Security | SSID | Threat
        if "|" in clean:
            parts = [p.strip() for p in clean.split("|")]
            if len(parts) >= 6 and MAC_RE.fullmatch(parts[0]):
                try:
                    ch_val = int(re.sub(r"[^0-9]", "", parts[1]) or "0")
                except ValueError:
                    ch_val = 0
                try:
                    rssi_val = int(re.sub(r"[^0-9-]", "", parts[2]) or "-100")
                except ValueError:
                    rssi_val = -100
                threat = parts[5] or "CLEAN"
                ap_data = {
                    "bssid": parts[0].upper(),
                    "channel": ch_val,
                    "rssi": rssi_val,
                    "security": parts[3] or "UNKNOWN",
                    "ssid": parts[4] or "<Hidden>",
                    "vendor": "",
                    "threat": threat,
                }
                events.append(ParsedEvent("wifi_ap", ap_data))
                if threat.upper() not in ("CLEAN", "NONE", "IDLE", "OK", "-"):
                    events.append(ParsedEvent("timeline", {
                        "subsystem": "WIFI_ROGUE",
                        "severity": "HIGH",
                        "details": f"{ap_data['ssid']} [{ap_data['bssid']}] {threat}",
                    }))
                return events

            # 4. `nrf24lab sweep` row: CH | 2.xxx GHz | pct% | bar
            m_sweep = re.match(r"^\s*(\d+)\s*\|\s*2\.(\d+)\s*GHz\s*\|\s*(\d+)%", clean)
            if m_sweep:
                events.append(ParsedEvent("nrf24_sweep_bin", {
                    "channel": int(m_sweep.group(1)),
                    "freq_mhz": round(float(f"2.{m_sweep.group(2)}") * 1000),
                    "activity_pct": int(m_sweep.group(3)),
                }))
                return events

            # 5. `profile list` row: ID | Name | YES * / no | Desc
            if parts[0].isdigit() and len(parts) >= 4 and parts[2].upper().startswith(("YES", "NO")):
                events.append(ParsedEvent("profile_row", {
                    "id": int(parts[0]),
                    "name": parts[1],
                    "active": "YES" in parts[2].upper(),
                    "description": parts[3],
                }))
                return events

            # 6. `deauthmon status` row: Time (s) | Type | Transmitter MAC | Receiver MAC | Reason
            if len(parts) >= 5 and MAC_RE.search(parts[2]) and MAC_RE.search(parts[3]):
                events.append(ParsedEvent("deauth_event", {
                    "time_s": parts[0],
                    "frame_type": parts[1],
                    "transmitter": MAC_RE.search(parts[2]).group(1).upper(),
                    "receiver": MAC_RE.search(parts[3]).group(1).upper(),
                    "reason": parts[4],
                }))
                return events

            # 7. `selftest` row: Subsystem | Diagnostic Test | Result | Details
            if len(parts) >= 4 and parts[2] in ("PASS", "FAIL", "WARNING", "HW REQUIRED", "UNTESTED"):
                events.append(ParsedEvent("selftest_row", {
                    "subsystem": parts[0],
                    "test": parts[1],
                    "result": parts[2],
                    "details": parts[3],
                }))
                return events

        # 8. `roguedetect status` summary header
        m_rogue_sum = re.search(r"Status:\s*(ACTIVE[^|]*|IDLE)\s*\|\s*Tracked APs:\s*(\d+)\s*\|\s*Threats Detected:\s*(\d+)", clean)
        if m_rogue_sum:
            events.append(ParsedEvent("rogue_summary", {
                "status": m_rogue_sum.group(1).strip(),
                "tracked_aps": int(m_rogue_sum.group(2)),
                "threats": int(m_rogue_sum.group(3)),
            }))
            return events

        # 9. `deauthmon status` summary header
        m_deauth_sum = re.search(r"Status:\s*(ACTIVE|IDLE)\s*\|\s*Total Deauths:\s*(\d+)\s*\|\s*Disassocs:\s*(\d+)\s*\|\s*Live Rate:\s*(\d+)\s*fps", clean)
        if m_deauth_sum:
            events.append(ParsedEvent("deauth_summary", {
                "status": m_deauth_sum.group(1).strip(),
                "total_deauths": int(m_deauth_sum.group(2)),
                "disassocs": int(m_deauth_sum.group(3)),
                "rate_fps": int(m_deauth_sum.group(4)),
            }))
            return events

        # 10. Multi-line & single-line BLE device discoveries (`bledetect`, `blescan`, `listadv`, `listairtags`, `listflippers`)
        if re.match(r"^[IWEVD]\s*\(\d+\)\s*(?:BLE_INIT|BLE_MANAGER|NimBLE|wifi|ap_manager):", clean):
            return events

        m_ble_hdr = re.match(r"^\[\d+\]\s+(?:(BLE Advertiser)|(.+?)\s+found)\s*$", clean)
        if m_ble_hdr:
            flushed_ble = self.flush_pending_ble()
            if flushed_ble:
                events.append(flushed_ble)
            dtype = "BLE Advertiser" if m_ble_hdr.group(1) else m_ble_hdr.group(2).strip()
            self._current_ble = {
                "mac": "",
                "name": dtype,
                "rssi": -90,
                "dev_type": dtype,
                "details": clean,
            }
            return events

        if self._current_ble is not None:
            m_bmac = re.match(r"^MAC:\s*([0-9A-Fa-f:]{17})", clean)
            if m_bmac:
                self._current_ble["mac"] = m_bmac.group(1).upper()
                return events
            m_brssi = re.search(r"RSSI:\s*(-?\d+)\s*dBm", clean)
            if m_brssi:
                self._current_ble["rssi"] = int(m_brssi.group(1))
                return events
            m_bname = re.match(r"^(?:Name|Variant|Manufacturer):\s*(.+)", clean)
            if m_bname:
                val = m_bname.group(1).strip()
                if val:
                    self._current_ble["name"] = val
                    if clean.startswith("Variant:"):
                        self._current_ble["dev_type"] = val
                return events

        # Bare `MAC: xx:xx:xx:xx:xx:xx` lines from `blescan -t`
        m_bare_mac = re.match(r"^MAC:\s*([0-9A-Fa-f:]{17})\b", clean)
        if m_bare_mac:
            events.append(ParsedEvent("ble_device", {
                "mac": m_bare_mac.group(1).upper(),
                "name": "BLE Raw",
                "rssi": 0,
                "dev_type": "BLE Raw",
                "details": clean,
            }))
            return events

        m_mac = MAC_RE.search(clean)
        if m_mac and any(tok in clean for tok in ("Advertiser", "AirTag", "Flipper", "iBeacon", "Skimmer", "Fast Pair", "Apple Watch")):
            mac = m_mac.group(1).upper()
            rssi_m = re.search(r"(-?\d+)\s*dBm", clean)
            if not rssi_m:
                rssi_m = re.search(r"RSSI[:\s]+(-?\d+)", clean)
            rssi_val = int(rssi_m.group(1)) if rssi_m else -90
            if "|" in clean:
                bparts = [p.strip() for p in clean.split("|")]
                dev_type = bparts[0] if bparts else "BLE"
                name = bparts[3] if len(bparts) > 3 else (bparts[-1] if len(bparts) > 1 else "Unknown")
            else:
                name_m = re.search(r"Name:\s*([^,\r\n]+)", clean)
                name = name_m.group(1).strip() if name_m else "BLE Node"
                dev_type = "AirTag" if "AirTag" in clean else ("Flipper" if "Flipper" in clean else "BLE")
            events.append(ParsedEvent("ble_device", {
                "mac": mac,
                "name": name or "Unknown",
                "rssi": rssi_val,
                "dev_type": dev_type,
                "details": clean,
            }))
            return events

        # 11. Memory & NRF24 lines
        m_sram = re.search(r"Internal SRAM\s*:\s*(\d+)\s*KB free", clean)
        if m_sram:
            events.append(ParsedEvent("memory", {"sram_free_kb": int(m_sram.group(1))}))
            return events
        m_psram = re.search(r"Octal PSRAM\s*:\s*(\d+)\s*(KB|MB)\s*(?:total )?free", clean)
        if m_psram:
            val = int(m_psram.group(1))
            kb = val * 1024 if m_psram.group(2) == "MB" else val
            events.append(ParsedEvent("memory", {"psram_free_kb": kb}))
            return events

        if "Starting 126-Channel RF Activity Sweep" in clean:
            events.append(ParsedEvent("nrf24_sweep_start", {}))
            return events
        if clean.startswith("Sweep complete (126/126 channels scanned"):
            events.append(ParsedEvent("nrf24_sweep_complete", {}))
            return events

        m_status = re.match(r"^\[NRF24_STATUS\]\s+r1=(-?\d+)\s+r2=(-?\d+)(?:\s+(.*))?$", clean)
        if m_status:
            events.append(ParsedEvent("nrf24_status", {
                "r1": int(m_status.group(1)) > 0,
                "r2": int(m_status.group(2)) > 0,
                "raw": clean,
            }))
            return events

        m_dsw = re.match(r"^\[NRF24_DUAL_SWEEP\]\s+mode=(\S+)\s+elapsed_ms=(\d+)\s+r1=(-?\d+)\s+r2=(-?\d+)$", clean)
        if m_dsw:
            events.append(ParsedEvent("nrf24_dual_sweep", {
                "mode": m_dsw.group(1),
                "elapsed_ms": int(m_dsw.group(2)),
                "r1": int(m_dsw.group(3)) > 0,
                "r2": int(m_dsw.group(4)) > 0,
            }))
            return events

        m_detect = re.match(
            r"^\[NRF24_DETECT\]\s+active=(\d+)\s+occ_pct=(\d+)\s+peak_ch=(\d+)\s+peak_pct=(\d+)\s+"
            r"ble37=(\d+)\s+ble38=(\d+)\s+ble39=(\d+)\s+best_wifi=(\d+)\s+class=(\S+)$",
            clean,
        )
        if m_detect:
            events.append(ParsedEvent("nrf24_detect", {
                "active": int(m_detect.group(1)),
                "occ_pct": int(m_detect.group(2)),
                "peak_ch": int(m_detect.group(3)),
                "peak_pct": int(m_detect.group(4)),
                "ble37": int(m_detect.group(5)),
                "ble38": int(m_detect.group(6)),
                "ble39": int(m_detect.group(7)),
                "best_wifi": int(m_detect.group(8)),
                "class": m_detect.group(9),
            }))
            return events

        m_lnk = re.match(r"^\[NRF24_LINK\]\s+ch=(-?\d+)\s+sent=(-?\d+)\s+rx=(-?\d+)\s+ok_pct=([0-9.]+)$", clean)
        if m_lnk:
            events.append(ParsedEvent("nrf24_linktest", {
                "channel": int(m_lnk.group(1)),
                "sent": int(m_lnk.group(2)),
                "rx": int(m_lnk.group(3)),
                "ok_pct": float(m_lnk.group(4)),
            }))
            return events

        m_sniff_state = re.match(r"^\[NRF24_SNIFF\]\s+(STARTED|STOPPED)(.*)$", clean)
        if m_sniff_state:
            events.append(ParsedEvent("nrf24_sniff_state", {
                "state": m_sniff_state.group(1),
                "details": m_sniff_state.group(2).strip(),
            }))
            return events

        if clean.startswith("[NRF24_SWEEP]"):
            raw_vals = clean[len("[NRF24_SWEEP]"):].strip().split(",")
            bins: list[int] = []
            for v in raw_vals[:126]:
                try:
                    bins.append(int(v.strip()))
                except ValueError:
                    bins.append(0)
            if len(bins) == 126:
                events.append(ParsedEvent("nrf24_sweep_fast", {"bins": bins}))
            return events

        m_pkt = re.match(
            r"^\[NRF24_PKT\]\s+(?:radio=(\d+)\s+)?ch=(\d+)\s+(?:pipe=(\d+)\s+)?rate=([^\s]+)\s+(?:rpd=(\d+)\s+)?hex=([0-9A-Fa-f]+)$",
            clean,
        )
        if m_pkt:
            radio = int(m_pkt.group(1)) if m_pkt.group(1) is not None else 1
            ch = int(m_pkt.group(2))
            pipe = int(m_pkt.group(3)) if m_pkt.group(3) is not None else 0
            rate = m_pkt.group(4)
            rpd = int(m_pkt.group(5)) if m_pkt.group(5) is not None else 0
            hex_str = m_pkt.group(6).upper()
            dec = decode_nrf24_packet(ch, rate, hex_str)
            events.append(ParsedEvent("nrf24_packet", {
                "radio": radio,
                "channel": ch,
                "freq_mhz": 2400 + ch,
                "pipe": pipe,
                "rate": rate,
                "rpd": rpd,
                "hex": hex_str,
                "protocol": dec["protocol"],
                "ascii": dec["ascii"],
                "summary": dec["summary"],
                "entropy": dec["entropy"],
            }))
            return events

        if any(
            tok in clean
            for tok in (
                "HARDWARE UNRESPONSIVE",
                "MODULE CONNECTED & RESPONSIVE",
                "0x00 CONFIG",
                "[RADIO 2]",
                "CS=41",
                "DUAL RADIO REQUIRED",
                "Neither Radio #1 nor Radio #2",
                "Radio 2 unresponsive",
                "Cannot start NRF24",
            )
        ):
            events.append(ParsedEvent("nrf24_line", {"text": clean}))

        # 11b. Streamed host-app wardriving CSV rows
        if clean.startswith("[WD_CSV]"):
            row = clean[len("[WD_CSV]"):].strip()
            if row:
                events.append(ParsedEvent("wardrive_csv", {"row": row}))
            return events

        # 12. High-signal timeline notifications
        if "ROGUE ALERT" in clean or "Evil Twin" in clean:
            events.append(ParsedEvent("timeline", {"subsystem": "WIFI_ROGUE", "severity": "HIGH", "details": clean}))
        elif "DEAUTH STORM" in clean:
            events.append(ParsedEvent("timeline", {"subsystem": "WIFI_DEAUTH", "severity": "CRITICAL", "details": clean}))
        elif "WiFi Scan started" in clean or "WiFi scan stopped" in clean or ("Found" in clean and "access points" in clean):
            events.append(ParsedEvent("timeline", {"subsystem": "WIFI_SCAN", "severity": "INFO", "details": clean}))
        elif "Profile" in clean and ("applied" in clean.lower() or "switched" in clean.lower()):
            events.append(ParsedEvent("timeline", {"subsystem": "PROFILE", "severity": "INFO", "details": clean}))
        elif "Self-Test Summary" in clean:
            events.append(ParsedEvent("timeline", {"subsystem": "SELFTEST", "severity": "INFO", "details": clean}))

        return events
