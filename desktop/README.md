# GhostESP Command Center V5 — Desktop Suite

The **GhostESP Command Center** is a PySide6 + Matplotlib + SQLite WAL desktop engineering suite for the **7Semi ESP32-S3-WROOM-1-N16R8** GhostESP firmware.

## Quick Start
```powershell
pip install -r desktop/requirements.txt
python desktop/app.py
```

## Automated Tests
```powershell
pytest -v desktop/tests/
```

## Architecture
- `app.py` — 21-view PySide6 GUI, Matplotlib live thermal & dual-NRF24 spectrum/waterfall/capture charts, command-context routing, CSV/JSON/PCAP export.
- `parsers.py` — Stateful ANSI-safe serial telemetry parser (`[TEMP_JSON]`, `scanap`/`list -a`, `bledetect`/`blescan -t`, `roguedetect`, `deauthmon`, `selftest`, `profile list`, `nrf24lab` single/dual sweep/status/linktest/packets).
- `serial_comm.py` — Thread-safe `GhostSerialTransceiver` with queued TX, prompt-flush RX, and honest `GhostSDRInterface` host check.
- `database.py` — Thread-safe 7-table SQLite WAL store (`ghost_telemetry.db`).
- `theme.py` — Theme engine with three switchable palettes (**Obsidian Mint**, **Midnight Violet**, **Carbon Ember**), tokenized colors, and the full Qt stylesheet.

## Interface
- Sidebar modules are grouped into **OPERATIONS**, **DEVICE**, **WIRELESS**, **RF LAB**, **TOOLS**, and **DATA**, with live filtering via `Ctrl+K`.
- Each module page carries an eyebrow/category, title, subtitle, and category chip for orientation.
- Palette, serial port, baud rate, and the connection action live in the persistent top bar; the active palette applies instantly across every view and chart.
