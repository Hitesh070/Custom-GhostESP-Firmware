"""Unit and integration tests for GhostESP Command Center parsers & SQLite persistence."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

DESKTOP_DIR = Path(__file__).resolve().parents[1]
if str(DESKTOP_DIR) not in sys.path:
    sys.path.insert(0, str(DESKTOP_DIR))

from database import GhostDatabase
from parsers import GhostTelemetryParser, strip_ansi


def test_strip_ansi():
    raw = "\x1b[38;5;36mghost\x1b[0m> scanap\r\n"
    assert strip_ansi(raw) == "ghost> scanap"


def test_parse_temp_json_and_text():
    parser = GhostTelemetryParser()
    line = (
        '[TEMP_JSON] {"sensor":"ESP32 CHIP INTERNAL TEMPERATURE","init":true,"valid":true,'
        '"temp_c":46.5,"temp_f":115.7,"min_c":44.0,"max_c":48.0,"avg_c":46.0,'
        '"unit":"C","interval_ms":2000,"samples":12,"errors":0,"last_ms":24000,'
        '"range_min":-10,"range_max":80,"sram_free_kb":64,"psram_free_kb":7900}'
    )
    events = parser.feed_line(line)
    assert len(events) == 1
    assert events[0].kind == "temp_json"
    assert events[0].data["temp_c"] == pytest.approx(46.5)
    assert events[0].data["sram_free_kb"] == 64

    # Malformed JSON must not raise
    bad = parser.feed_line("[TEMP_JSON] {not-valid-json")
    assert bad == []


def test_parse_scanap_multiline_block():
    parser = GhostTelemetryParser()
    lines = [
        "[0] SSID: VITC-HOS2-4,",
        "     BSSID: 70:3A:0E:E7:F6:01,",
        "     RSSI: -74,",
        "     Channel: 1,",
        "     Vendor: Ruckus Wireless",
        "[1] SSID: OpenHotspot,",
        "     BSSID: aa:bb:cc:dd:ee:ff,",
        "     RSSI: -52,",
        "     Channel: 6,",
        "ghost> ",
    ]
    all_events = []
    for ln in lines:
        all_events.extend(parser.feed_line(ln))

    aps = [e.data for e in all_events if e.kind == "wifi_ap"]
    assert len(aps) == 2
    assert aps[0]["ssid"] == "VITC-HOS2-4"
    assert aps[0]["bssid"] == "70:3A:0E:E7:F6:01"
    assert aps[0]["rssi"] == -74
    assert aps[0]["channel"] == 1
    assert aps[0]["vendor"] == "Ruckus Wireless"
    assert aps[1]["bssid"] == "AA:BB:CC:DD:EE:FF"


def test_parse_roguedetect_deauth_profiles_and_selftest():
    parser = GhostTelemetryParser()
    ev1 = parser.feed_line(" 70:3A:0E:E7:F6:01 | 1  | -74  | WPA2_PSK       | CorpWiFi             | EVIL_TWIN")
    kinds1 = {e.kind for e in ev1}
    assert "wifi_ap" in kinds1
    assert "timeline" in kinds1

    ev2 = parser.feed_line(" Status: ACTIVE | Total Deauths: 15 | Disassocs: 2 | Live Rate: 7 fps")
    assert ev2[0].kind == "deauth_summary"
    assert ev2[0].data["total_deauths"] == 15
    assert ev2[0].data["rate_fps"] == 7

    ev3 = parser.feed_line("  1 | WiFi-Research   | YES *  | Dedicated 802.11 monitor")
    assert ev3[0].kind == "profile_row"
    assert ev3[0].data["active"] is True
    assert ev3[0].data["id"] == 1

    ev4 = parser.feed_line(" RF Front-End| NRF24L01+ on SPI2 (CS10)    | HW REQUIRED | Disconnected / Unpowered")
    assert ev4[0].kind == "selftest_row"
    assert ev4[0].data["result"] == "HW REQUIRED"


def test_parse_nrf24_sweep_and_ble():
    parser = GhostTelemetryParser()
    ev_sw = parser.feed_line("  37 | 2.437 GHz |  80% | ####################     ")
    assert ev_sw[0].kind == "nrf24_sweep_bin"
    assert ev_sw[0].data["channel"] == 37
    assert ev_sw[0].data["freq_mhz"] == 2437
    assert ev_sw[0].data["activity_pct"] == 80

    ev_ble = parser.feed_line("[0] Advertiser | AA:BB:CC:11:22:33 | -61 dBm | Flipper_Test")
    assert ev_ble[0].kind == "ble_device"
    assert ev_ble[0].data["mac"] == "AA:BB:CC:11:22:33"
    assert ev_ble[0].data["rssi"] == -61


def test_database_wal_and_roundtrip(tmp_path):
    db_file = tmp_path / "test_ghost.db"
    db = GhostDatabase(str(db_file))
    try:
        sid = db.start_session("COM5", "ESP32-S3", "V4")
        db.log_ap("11:22:33:44:55:66", "TestAP", 6, -55, "WPA2_PSK", 0, "CLEAN", "Espressif")
        db.log_ap("11:22:33:44:55:66", "TestAP", 6, -49, "WPA2_PSK", 1, "Channel Jump", "Espressif")
        db.log_ble_device("AA:BB:CC:DD:EE:01", "Beacon1", -68, "iBeacon", "raw")
        db.log_temp_sample(45.2, 113.36, 44.0, 47.0, 45.1, 70, 7900)
        db.log_deauth_event("Deauth", "AA:AA:AA:AA:AA:AA", "BB:BB:BB:BB:BB:BB", "Unspecified")
        db.log_event("SYSTEM", "CONNECT", "INFO", "Session opened")
        db.end_session(sid)

        aps = db.get_wifi_aps()
        assert len(aps) == 1
        assert aps[0]["rssi"] == -49
        assert aps[0]["is_rogue"] == 1

        bles = db.get_ble_devices()
        assert len(bles) == 1
        assert bles[0]["name"] == "Beacon1"

        temps = db.get_temp_samples()
        assert len(temps) == 1
        assert temps[0]["temp_c"] == pytest.approx(45.2)

        out_json = tmp_path / "events.json"
        cnt = db.export_events_json(str(out_json))
        assert cnt == 1
        loaded = json.loads(out_json.read_text(encoding="utf-8"))
        assert loaded[0]["subsystem"] == "SYSTEM"
    finally:
        db.close()


def test_pyside6_window_offscreen_smoke(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from app import GhostCommandCenterWindow
    from PySide6.QtWidgets import QApplication

    qapp = QApplication.instance() or QApplication([])
    win = GhostCommandCenterWindow(db_path=str(tmp_path / "ui_test.db"))
    try:
        assert win.stack.count() == 21
        win._on_serial_line_ui(
            '[TEMP_JSON] {"sensor":"ESP32 CHIP INTERNAL TEMPERATURE","init":true,"valid":true,'
            '"temp_c":49.2,"temp_f":120.6,"min_c":45.0,"max_c":50.1,"avg_c":47.5,'
            '"unit":"C","interval_ms":2000,"samples":5,"errors":0,"last_ms":10000,'
            '"range_min":-10,"range_max":80,"sram_free_kb":88,"psram_free_kb":7850}'
        )
        assert win.kpi_temp.text() == "49.2 C"
        assert win.kpi_sram.text() == "88 KB"

        win._on_serial_line_ui("[0] Advertiser | AA:BB:CC:DD:EE:11 | -55 dBm | Pixel_9")
        assert win.ble_table.rowCount() == 1
        assert win.kpi_ble.text() == "1"

        win._on_serial_line_ui(" Thermal     | On-Chip Die Temp Sensor     | PASS        | 49.2 C (Verified)")
        assert win.selftest_table.rowCount() == 1

        # ESP-IDF BLE_INIT log must NOT become a scanned BLE device with timestamp as RSSI
        win._on_serial_line_ui("I (88734) BLE_INIT: Bluetooth MAC: 44:bd:8d:68:db:66")
        assert win.ble_table.rowCount() == 1
        # Bare `MAC:` lines from `blescan -t` must populate BLE Lab
        win._on_serial_line_ui("MAC: 65:42:60:3c:15:61")
        win._on_serial_line_ui("MAC: d6:3e:82:00:d7:56")
        assert win.ble_table.rowCount() == 3

        # Sorting-safe Wi-Fi upsert must not produce empty rows
        win._upsert_wifi({"bssid": "ZZ:11:22:33:44:55", "ssid": "Z_Net", "channel": 6, "rssi": -60, "security": "WPA2", "vendor": "V1", "threat": "CLEAN"})
        win._upsert_wifi({"bssid": "AA:11:22:33:44:55", "ssid": "A_Net", "channel": 1, "rssi": -70, "security": "OPEN", "vendor": "V2", "threat": "CLEAN"})
        for r in range(win.wifi_table.rowCount()):
            assert win.wifi_table.item(r, 1).text() in ("Z_Net", "A_Net")

        # NRF24 waterfall + packet decode
        win._on_serial_line_ui("Starting 126-Channel RF Activity Sweep (2.400 - 2.525 GHz, 5 samples/ch)...")
        win._on_serial_line_ui("  19 | 2.419 GHz |  90% | ######################   ")
        win._on_serial_line_ui("Sweep complete (126/126 channels scanned).")
        assert len(win.nrf_waterfall_history) == 1
        assert win.nrf_waterfall_history[0][19] == 90

        win._on_serial_line_ui("[NRF24_SNIFF] STARTED ch=2 freq=2402MHz rate=1Mbps")
        assert "SNIFFING" in win.nrf_sniff_status.text()
        win._on_serial_line_ui("[NRF24_PKT] ch=2 rate=1Mbps hex=AA112233445566778899AABBCCDDEEFF00112233445566778899AABBCCDDEEFF")
        assert win.nrf_pkt_table.rowCount() == 1
        assert win.nrf_pkt_table.item(0, 4).text() == "BLE Adv / 1M GFSK"
        win.nrf_pkt_table.selectRow(0)
        assert "0000:" in win.nrf_pkt_inspector.toPlainText()
        win._on_serial_line_ui("[NRF24_SNIFF] STOPPED")
        assert win.nrf_sniff_status.text() == "IDLE"
    finally:
        win.close()
        qapp.processEvents()


def test_dsp_engine_and_fast_sweep():
    from dsp import (
        analyze_spectrum_metrics,
        analyze_temperature_series,
        estimate_ble_distance,
        process_waterfall_matrix,
        recommend_wifi_channel,
        shannon_entropy,
        smooth_spectrum,
    )

    raw = [0] * 126
    raw[12] = 90
    smoothed, _ema = smooth_spectrum(raw, prev_ema=None, alpha=0.5, spatial_smooth=True)
    assert len(smoothed) == 126
    assert smoothed[12] > 30.0
    metrics = analyze_spectrum_metrics(smoothed)
    assert metrics["peak_ch"] == 12
    assert metrics["best_wifi_ch"] in (6, 11)

    wf = process_waterfall_matrix([[0] * 126, raw], spatial_smooth=True, persistence=0.3)
    assert wf.shape == (2, 126)

    assert shannon_entropy(b"\x00" * 32) == pytest.approx(0.0)
    assert shannon_entropy(bytes(range(32))) > 4.5

    tdsp = analyze_temperature_series([40.0, 40.5, 41.0, 41.5], interval_ms=2000)
    assert len(tdsp["ema"]) == 4
    assert tdsp["slope_c_per_min"] > 0

    dist, zone = estimate_ble_distance(-59)
    assert dist == pytest.approx(1.0)
    assert zone == "IMMEDIATE"

    best_ch, _ = recommend_wifi_channel([{"channel": 1, "rssi": -40}, {"channel": 6, "rssi": -45}])
    assert best_ch == 11

    parser = GhostTelemetryParser()
    fast_line = "[NRF24_SWEEP] " + ",".join("50" if i == 37 else "0" for i in range(126))
    ev = parser.feed_line(fast_line)
    assert ev[0].kind == "nrf24_sweep_fast"
    assert ev[0].data["bins"][37] == 50

    ev_pkt = parser.feed_line("[NRF24_PKT] ch=2 pipe=1 rate=1Mbps rpd=1 hex=55112233445566778899AABBCCDDEEFF00112233445566778899AABBCCDDEEFF")
    assert ev_pkt[0].kind == "nrf24_packet"
    assert ev_pkt[0].data["pipe"] == 1
    assert ev_pkt[0].data["rpd"] == 1
    assert ev_pkt[0].data["entropy"] > 3.0


def test_oui_dewhiten_pcap_and_alerts(tmp_path, monkeypatch):
    from oui import lookup_oui
    from parsers import dewhiten_ble, write_nrf24_pcap

    assert lookup_oui("44:BD:8D:68:DB:64") == "Espressif"
    assert lookup_oui("AA:24:51:A9:A3:0D") == "Motorola (Local)"

    raw_ble = b"\x02\x01\x06\x05\x09TEST"
    w = dewhiten_ble(raw_ble, 37)
    assert dewhiten_ble(w, 37) == raw_ble

    pcap_path = tmp_path / "test_nrf.pcap"
    cnt = write_nrf24_pcap(str(pcap_path), [{"channel": 2, "pipe": 0, "hex": "AA" * 32}])
    assert cnt == 1
    assert pcap_path.stat().st_size > 24

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from app import GhostCommandCenterWindow
    from PySide6.QtWidgets import QApplication

    qapp = QApplication.instance() or QApplication([])
    win = GhostCommandCenterWindow(db_path=str(tmp_path / "p3_test.db"))
    try:
        win.foxhunt_input.setText("44:BD:8D:68:DB:64")
        win.alert_mac_input.setText("44:BD:8D:68:DB:64")
        win._upsert_wifi({
            "bssid": "44:BD:8D:68:DB:64", "ssid": "TestESP", "channel": 6,
            "rssi": -45, "security": "WPA2", "vendor": "", "threat": "CLEAN",
        })
        assert win.wifi_table.item(0, 5).text() == "Espressif"
        assert win.foxhunt_bar.value() > 50
        assert win.timeline_table.rowCount() >= 1
    finally:
        win.close()
        qapp.processEvents()


def test_classify_ism_interference_all_classes():
    from dsp import classify_ism_interference

    # 1. CLEAN
    res_clean = classify_ism_interference([5] * 126)
    assert res_clean["class"] == "CLEAN"
    assert res_clean["active_channels"] == 0
    assert res_clean["occupancy_pct"] == 0.0

    # 2. WIFI_CONGESTION (Wi-Fi Ch 6 -> NRF24 ch 27..47 high)
    wifi_bins = [2] * 126
    for c in range(27, 48):
        wifi_bins[c] = 65
    res_wifi = classify_ism_interference(wifi_bins)
    assert res_wifi["class"] == "WIFI_CONGESTION"
    assert res_wifi["wifi_loads"][6] >= 60.0
    assert res_wifi["best_wifi_ch"] in (1, 11)

    # 3. BLE_BURST (BLE adv channels 37/38/39 = NRF24 ch 2, 26, 80)
    ble_bins = [0] * 126
    ble_bins[2] = 75
    ble_bins[26] = 80
    ble_bins[80] = 60
    res_ble = classify_ism_interference(ble_bins)
    assert res_ble["class"] == "BLE_BURST"
    assert res_ble["ble_adv"] == {37: 75.0, 38: 80.0, 39: 60.0}

    # 4. BROADBAND_INTERFERENCE
    broad_bins = [55] * 126
    res_broad = classify_ism_interference(broad_bins, peak_hold_126=[90] * 126)
    assert res_broad["class"] == "BROADBAND_INTERFERENCE"
    assert res_broad["active_channels"] == 126
    assert res_broad["peak_hold_max"] == 90.0

    # 5. NARROWBAND_CARRIER
    narrow_bins = [0] * 126
    narrow_bins[95] = 94
    narrow_bins[96] = 72
    res_narrow = classify_ism_interference(narrow_bins)
    assert res_narrow["class"] == "NARROWBAND_CARRIER"
    assert res_narrow["peak_ch"] == 95
    assert res_narrow["peak_val"] == 94.0

    # Short/malformed input safety
    res_short = classify_ism_interference([10, 20])
    assert res_short["class"] == "CLEAN"


def test_parse_nrf24_detect_event():
    parser = GhostTelemetryParser()
    evs = parser.feed_line(
        "[NRF24_DETECT] active=18 occ_pct=14 peak_ch=37 peak_pct=82 ble37=12 ble38=5 ble39=4 best_wifi=11 class=WIFI_CONGESTION"
    )
    assert len(evs) == 1
    assert evs[0].kind == "nrf24_detect"
    assert evs[0].data == {
        "active": 18,
        "occ_pct": 14,
        "peak_ch": 37,
        "peak_pct": 82,
        "ble37": 12,
        "ble38": 5,
        "ble39": 4,
        "best_wifi": 11,
        "class": "WIFI_CONGESTION",
    }


def test_temp_json_normal_db_persistence_and_chronological_replay(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from app import GhostCommandCenterWindow
    from PySide6.QtWidgets import QApplication

    qapp = QApplication.instance() or QApplication([])
    win = GhostCommandCenterWindow(db_path=str(tmp_path / "temp_replay.db"))
    try:
        samples = [41.0, 42.5, 44.0]
        for val in samples:
            win._on_serial_line_ui(
                f'[TEMP_JSON] {{"temp_c":{val},"temp_f":{val * 1.8 + 32:.1f},'
                '"min_c":40.0,"max_c":45.0,"avg_c":42.5,"valid":true,"samples":3,'
                '"sram_free_kb":64,"psram_free_kb":7900}'
            )
        persisted = win.db.get_temp_samples(limit=10)
        assert [round(float(r["temp_c"]), 1) for r in persisted] == samples

        win.temp_points.clear()
        win._replay_db_temp()
        assert list(win.temp_points) == samples
    finally:
        win.close()
        qapp.processEvents()


def test_nrf24_radio2_and_neither_radio_badge_isolation(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from app import GhostCommandCenterWindow
    from PySide6.QtWidgets import QApplication

    qapp = QApplication.instance() or QApplication([])
    win = GhostCommandCenterWindow(db_path=str(tmp_path / "nrf_badges.db"))
    try:
        win._on_serial_line_ui("[NRF24_STATUS] r1=1 r2=0")
        assert "CONNECTED" in win.nrf_badge.text()
        assert win.nrf_badge.objectName() == "BadgeLive"
        assert "DISCONNECTED" in win.nrf2_badge.text()
        assert win.nrf2_badge.objectName() == "BadgeOffline"

        # R2 unresponsive line must NOT clobber R1 CONNECTED badge
        win._on_serial_line_ui("[RADIO 2] HARDWARE UNRESPONSIVE (CS=41)")
        assert "CONNECTED" in win.nrf_badge.text()
        assert win.nrf_badge.objectName() == "BadgeLive"
        assert "DISCONNECTED" in win.nrf2_badge.text()
        assert win.nrf2_badge.objectName() == "BadgeOffline"

        # Neither radio line must mark BOTH R1 and R2 disconnected
        win._on_serial_line_ui("Neither Radio #1 nor Radio #2 responded on SPI2.")
        assert "DISCONNECTED" in win.nrf_badge.text()
        assert "DISCONNECTED" in win.nrf2_badge.text()
    finally:
        win.close()
        qapp.processEvents()
