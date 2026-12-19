"""Hostile-input, concurrency, and regression tests for GhostESP Command Center."""

from __future__ import annotations

import struct
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DESKTOP_DIR = Path(__file__).resolve().parents[1]
if str(DESKTOP_DIR) not in sys.path:
    sys.path.insert(0, str(DESKTOP_DIR))

from database import GhostDatabase
from parsers import (
    MIRROR_END_BYTES,
    MIRROR_HDR_FMT,
    GhostTelemetryParser,
    decode_nrf24_packet,
    extract_mirror_packets,
)


def test_parser_hostile_lines_do_not_raise():
    p = GhostTelemetryParser()
    hostile_lines = [
        "",
        "   \r\n",
        "\x00\x00\x00",
        "[NRF24_SWEEP]",
        "[NRF24_SWEEP] ",
        "[NRF24_SWEEP] 1,2,3",
        "[NRF24_SWEEP] " + ",".join(["10"] * 125),
        "[NRF24_SWEEP] " + ",".join(["10"] * 127),
        "[NRF24_SWEEP] " + ",".join(["abc"] * 126),
        "[NRF24_SWEEP] " + ",".join(["-50"] * 126),
        "[NRF24_SWEEP] " + ",".join(["999"] * 126),
        "[NRF24_PKT] radio=0 ch=2 rate=1Mbps hex=AABBCC",
        "[NRF24_PKT] radio=99 ch=999 pipe=99 rate=1Mbps rpd=9 hex=AABBCC",
        "[NRF24_PKT] radio=1 ch=2 rate=1Mbps hex=",
        "[NRF24_PKT] radio=1 ch=2 rate=1Mbps hex=ZZZZ",
        "[NRF24_STATUS] r1=999 r2=-1",
        "[NRF24_STATUS] r1=abc r2=def",
        "[NRF24_DUAL_SWEEP] mode=split elapsed_ms=999999999999 r1=1 r2=1",
        "[NRF24_LINK] ch=999 sent=0 rx=0 ok_pct=999.99",
        "[NRF24_SNIFF] STARTED",
        "[NRF24_SNIFF] STOPPED",
        "[NRF24_DETECT]",
        "[NRF24_DETECT] active=bad occ_pct=-1 peak_ch=999 class=",
        "\x1b[31;1;4m[NRF24_PKT]\x1b[0m radio=2 ch=26 rate=2Mbps hex=" + "AA" * 32,
        "A" * 102400,
        "\x00[NRF24_STATUS] r1=1 r2=0\x00",
    ]
    for ln in hostile_lines:
        assert isinstance(p.feed_line(ln), list)


def test_nrf24_pkt_odd_length_hex_regression():
    """Regression: odd-length hex in [NRF24_PKT] must not raise KeyError('entropy')."""
    p = GhostTelemetryParser()
    evs = p.feed_line("[NRF24_PKT] radio=1 ch=2 rate=1Mbps hex=ABC")
    assert len(evs) == 1
    assert evs[0].kind == "nrf24_packet"
    assert evs[0].data["protocol"] == "INVALID"
    assert "entropy" in evs[0].data


def test_decode_nrf24_packet_empty_hex_regression():
    """Regression: empty or whitespace hex must not raise IndexError and malformed hex must include entropy."""
    for h in ("", "   ", "A", "ABC", "ZZZZ"):
        dec = decode_nrf24_packet(10, "1Mbps", h)
        assert dec["protocol"] == "INVALID"
        assert "entropy" in dec


def test_database_concurrent_readers_writers_and_clear(tmp_path):
    db_path = tmp_path / "sub dir with spaces" / "concurrent.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db = GhostDatabase(str(db_path))

    def writer(tid: int) -> None:
        for i in range(60):
            db.log_nrf24_bin(i % 126, 2400 + (i % 126), i % 101)
            db.log_ap(f"AA:BB:CC:DD:{tid:02X}:{i % 256:02X}", f"SSID_{i}", (i % 11) + 1, -60)
            db.log_ble_device(f"11:22:33:44:{tid:02X}:{i % 256:02X}", f"BLE_{i}", -70)
            db.log_temp_sample(40.0 + (i % 10), 104.0)
            db.log_event("STRESS", "TICK", "INFO", f"t={tid} i={i}")
            if i % 25 == 0:
                db.clear_telemetry()

    def reader() -> None:
        for _ in range(90):
            db.get_latest_nrf24_sweep(126)
            db.get_wifi_aps()
            db.get_ble_devices()
            db.get_temp_samples(50)
            db.get_events(50)

    try:
        with ThreadPoolExecutor(max_workers=5) as pool:
            futs = [pool.submit(writer, t) for t in range(3)]
            futs.extend(pool.submit(reader) for _ in range(2))
            for fut in futs:
                fut.result()
    finally:
        db.close()


def test_malformed_pseg_oom_guard(tmp_path, monkeypatch):
    """Regression: malformed PSEG coordinates/trailers must be rejected without OOM."""
    # 1. Oversized coordinates (> 800x800) must be dropped by extract_mirror_packets
    bad_payload = b"\x00" * 16
    oversized_hdr = struct.pack(MIRROR_HDR_FMT, 0x47455350, 0x04, 0, 0, 900, 900, len(bad_payload))
    buf = bytearray(oversized_hdr + bad_payload + MIRROR_END_BYTES)
    assert extract_mirror_packets(buf) == []

    # 2. Missing GEND trailer must be dropped instead of decoding garbage
    missing_end_hdr = struct.pack(MIRROR_HDR_FMT, 0x47455350, 0x04, 0, 0, 1, 1, 4)
    buf2 = bytearray(missing_end_hdr + b"\x01\x02\x03\x04" + b"XXXX")
    assert extract_mirror_packets(buf2) == []

    # 3. Direct UI dispatch with out-of-bounds coordinates (>= 800) must not allocate or increment frames
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from app import GhostCommandCenterWindow
    from PySide6.QtWidgets import QApplication

    qapp = QApplication.instance() or QApplication([])
    win = GhostCommandCenterWindow(db_path=str(tmp_path / "pseg_guard.db"))
    try:
        win._on_mirror_packet_ui(0x02, 0, 0, 900, 900, b"\x00" * 64)
        assert win.mirror_frames == 0
        assert win.mirror_w == 240
        assert win.mirror_h == 320
    finally:
        win.close()
        qapp.processEvents()


def test_temp_json_nonfinite_sram_overflow_guard(tmp_path, monkeypatch):
    """Regression: Infinity / 1e309 / NaN in [TEMP_JSON] integer fields must not raise OverflowError."""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from app import GhostCommandCenterWindow
    from PySide6.QtWidgets import QApplication

    qapp = QApplication.instance() or QApplication([])
    win = GhostCommandCenterWindow(db_path=str(tmp_path / "temp_overflow.db"))
    try:
        assert win._safe_int(float("inf"), 7) == 7
        assert win._safe_int(float("-inf"), 7) == 7
        assert win._safe_int(float("nan"), 7) == 7
        assert win._safe_int(True, 0) == 1

        win._on_serial_line_ui('[TEMP_JSON] {"temp_c": 42.0, "sram_free_kb": Infinity}')
        assert win.kpi_temp.text() == "42.0 C"
        assert win.kpi_sram.text() == "0 KB"

        win._on_serial_line_ui(
            '[TEMP_JSON] {"temp_c": 43.5, "sram_free_kb": 1e309, "psram_free_kb": -Infinity, "samples": NaN}'
        )
        assert win.kpi_temp.text() == "43.5 C"
        assert win.kpi_sram.text() == "0 KB"
        assert win.kpi_psram.text() == "0.0 MB"
    finally:
        win.close()
        qapp.processEvents()


def test_classify_ism_broadband_vs_wifi_congestion():
    """Verify realistic single/dual Wi-Fi channels stay WIFI_CONGESTION while >=40/50 wideband is BROADBAND."""
    from dsp import classify_ism_interference

    # Realistic dual non-overlapping Wi-Fi channels (Ch 1 + Ch 11 -> 42 active bins) -> WIFI_CONGESTION
    dual_wifi = [2] * 126
    for c in range(2, 23):
        dual_wifi[c] = 65
    for c in range(52, 73):
        dual_wifi[c] = 60
    assert classify_ism_interference(dual_wifi)["class"] == "WIFI_CONGESTION"

    # Wideband flat occupancy across >=50 channels inside 0..83 -> BROADBAND_INTERFERENCE
    wide_55 = [30 if c < 55 else 0 for c in range(126)]
    assert classify_ism_interference(wide_55)["class"] == "BROADBAND_INTERFERENCE"

    # Flat occupancy across >=40 channels in 0..83 without a localized Wi-Fi peak -> BROADBAND_INTERFERENCE
    flat_45 = [28 if c < 45 else 0 for c in range(126)]
    assert classify_ism_interference(flat_45)["class"] == "BROADBAND_INTERFERENCE"
