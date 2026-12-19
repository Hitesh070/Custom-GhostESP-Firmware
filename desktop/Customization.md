# GhostESP Command Center Customization

This guide maps the desktop app’s visible UI to the files and methods that define it. Use it for manual text, color, and layout changes.

## Where to edit

Most visible UI is defined in two files:

- [`app.py`](app.py) builds the top bar, sidebar, page headers, controls, and all 21 desktop views.
- [`theme.py`](theme.py) defines the shared color palettes and Qt stylesheet used across the app.

Use `app.py` for page-specific copy or layout. Use `theme.py` for colors and styles that should apply consistently across the app.

## App sections and their builders

The page names, sidebar groups, icons, and subtitles are in `VIEW_META` near the top of `app.py`. The page content is built by these methods in `GhostCommandCenterWindow`:

| App section | Builder method |
|---|---|
| Dashboard | `_view_dashboard()` |
| Device & Serial | `_view_serial()` |
| Hardware Pinout | `_view_hardware()` |
| Temperature Monitor | `_view_temperature()` |
| Screen Mirror | `_view_screen_mirror()` |
| RGB LED Control | `_view_rgb_led()` |
| Wi-Fi Discovery | `_view_wifi()` |
| Rogue & Deauth | `_view_security()` |
| BLE Lab | `_view_ble()` |
| NRF24 RF Spectrum | `_view_nrf24_spectrum()` |
| NRF24 Waterfall | `_view_nrf24_waterfall()` |
| NRF24 Signal Capture | `_view_nrf24_capture()` |
| SDR Interface | `_view_sdr()` |
| IR / NFC / Sub-GHz | `_view_rf_misc()` |
| BadUSB / USB HID | `_view_usb()` |
| SD & PCAP Storage | `_view_storage()` |
| Profiles & Config | `_view_profiles()` |
| Memory & RTOS | `_view_system_health()` |
| Timeline & Alerts | `_view_timeline()` |
| Command Console | `_view_console()` |
| Help & V5 Audit | `_view_help()` |

To change a sidebar label or page subtitle, edit its tuple in `VIEW_META`. The same metadata feeds each page header. Top-bar branding is built in `_build_top_bar()`.

## Colors and styling

`theme.py` contains:

- `PALETTES`: named color tokens for Obsidian Mint, Midnight Violet, and Carbon Ember.
- `QSS_TEMPLATE`: shared Qt styles for the top bar, sidebar, page headers, cards, buttons, inputs, tables, scrollbars, and other controls.
- `build_stylesheet()` and `apply_theme()`: render and apply the selected palette.

For a global color change, update the appropriate token in each palette so all three themes remain coherent. For a reusable widget-style change, update the matching selector in `QSS_TEMPLATE`. Prefer existing tokens such as `${bg_surface}` and `${accent_primary}` over hard-coded colors.

Some page widgets use inline `setStyleSheet()` calls in `app.py`, especially chart readouts and RGB controls. If a global theme change misses one widget, search `app.py` for `setStyleSheet`, `PALETTE`, or the color value.

Chart calculations belong in `dsp.py`; chart colors and axes are generally set in `MplChartWidget` and the chart redraw methods in `app.py`.

## Desktop file map

| File | Purpose |
|---|---|
| `app.py` | Main PySide6 window, navigation, page layouts, labels, controls, and UI event handlers. |
| `theme.py` | Color palettes and shared Qt stylesheet. |
| `assets/arrow_down.svg`, `assets/check.svg` | Small UI icons used by the app. |
| `serial_comm.py` | Serial port discovery, connection, command transmission, and receive handling. |
| `parsers.py` | Converts firmware output and telemetry into structured desktop events. |
| `dsp.py` | Temperature, Wi-Fi, BLE, spectrum, and waterfall analysis helpers. |
| `database.py` | SQLite persistence for telemetry and event history. |
| `oui.py` | MAC address vendor lookup. |
| `modules/sdr_abstraction.py` | External SDR abstraction and capability reporting. |
| `GhostESP_Command_Center.spec` | PyInstaller packaging recipe for the Windows executable. |
| `requirements.txt` | Python dependencies for running the desktop app. |
| `tests/` | Automated checks for parser, database, and app behavior. |

## Preview and package the desktop app

From PowerShell, install the desktop dependencies once:

```powershell
cd "C:\Users\hites\OneDrive\Documents\Projects\Custom GhostESP Firmware"
python -m pip install -r desktop/requirements.txt
python -m pip install pyinstaller
```

Run the app from its directory to preview UI edits:

```powershell
cd desktop
python app.py
```

Package the Windows executable from the same `desktop` directory:

```powershell
python -m PyInstaller --noconfirm --clean GhostESP_Command_Center.spec
```

The executable is written to `desktop/dist/GhostESP_Command_Center.exe`.

This packages the desktop app. To compile the ESP firmware, return to the repository root and run `idf.py build`; that produces `build/Ghost_ESP_IDF.bin`.
