<p align="center">
  <img width="720" alt="GhostESP Logo" src="https://github.com/user-attachments/assets/36005ffd-9cfc-433e-a306-1606feb18107" />
</p>

<h1 align="center">Custom GhostESP Firmware — v6 (Dual-Boot ESP-SDR, Dual NRF24 &amp; PySide6 Command Center)</h1>

<p align="center">
  <b>ESP-IDF-Native Wireless Security &amp; RF Research Platform for 7Semi ESP32-S3-WROOM-1-N16R8</b><br>
  <i>16 MB dual-boot ESP-IDF v6.1.1 firmware combining GhostESP God Mode, ESPARGOS/esp-sdr native SDR streaming, dual NRF24L01+PA+LNA radios, NEO-6M GPS wardriving, ST7789 240×320 + XPT2046 touch UI, RGB565 Screen Mirror, and a 21-view PySide6 + NumPy DSP + 30 FPS WebSDR Desktop Command Center.</i>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Branch-v6-7c5cff?style=for-the-badge" alt="Branch v6" />
  <img src="https://img.shields.io/badge/Target-ESP32--S3_N16R8-E7352C?style=for-the-badge&logo=espressif&logoColor=white" alt="ESP32-S3 N16R8" />
  <img src="https://img.shields.io/badge/Framework-ESP--IDF_v6.1.1-orange?style=for-the-badge&logo=espressif&logoColor=white" alt="ESP-IDF v6.1.1" />
  <img src="https://img.shields.io/badge/Desktop-PySide6_%7C_WebSDR_30fps-41CD52?style=for-the-badge&logo=qt&logoColor=white" alt="PySide6 Desktop" />
  <img src="https://img.shields.io/badge/RF_Lab-Dual_NRF24_%7C_ESP--SDR_%7C_GPS-009688?style=for-the-badge" alt="Dual NRF24 and ESP-SDR" />
  <a href="LICENSE">
    <img src="https://img.shields.io/badge/License-GPL--3.0-blue.svg?style=for-the-badge" alt="License GPL-3.0" />
  </a>
</p>

> [!WARNING]
> **Ethical & Legal Research Disclaimer:** GhostESP and ESP-SDR are intended solely for educational use, hardware diagnostics, and authorized wireless security research. Unauthorized interception, deauthentication, or RF interference is illegal. Always obtain explicit permission before testing any network or wireless infrastructure.

---

## Table of Contents
- [1. Project Title & Overview](#1-project-title--overview)
- [2. Overview](#2-overview)
  - [Problem Statement](#problem-statement)
  - [Proposed Solution](#proposed-solution)
  - [Project Objectives](#project-objectives)
  - [Intended Applications & Use Cases](#intended-applications--use-cases)
- [3. Key Features](#3-key-features)
- [4. System Architecture](#4-system-architecture)
- [5. Technology Stack](#5-technology-stack)
- [6. Repository Structure](#6-repository-structure)
- [7. Hardware Requirements](#7-hardware-requirements)
- [8. Software Requirements](#8-software-requirements)
- [9. Installation and Setup](#9-installation-and-setup)
- [10. Usage Instructions](#10-usage-instructions)
- [11. System Workflow](#11-system-workflow)
- [12. API Documentation (Serial CLI & ESP-SDR Protocol)](#12-api-documentation-serial-cli--esp-sdr-protocol)
- [13. Results and Demonstration](#13-results-and-demonstration)
- [14. Configuration](#14-configuration)
- [15. Troubleshooting](#15-troubleshooting)
- [16. Future Improvements](#16-future-improvements)
- [17. Contributing](#17-contributing)
- [18. License](#18-license)
- [19. Acknowledgements and References](#19-acknowledgements-and-references)
- [20. Author / Project Maintainer](#20-author--project-maintainer)

---

## 1. Project Title & Overview

**Custom GhostESP Firmware (`v6`)** is a customized, hardware-hardened fork of [GhostESP-Revival/GhostESP](https://github.com/GhostESP-Revival/GhostESP) engineered around the **7Semi ESP32-S3-WROOM-1-N16R8** (16 MB Flash, 8 MB Octal PSRAM). It introduces **16 MB dual-boot switching** between GhostESP (`ota_0`, 5 MB) and **ESPARGOS/`esp-sdr`** (`ota_1`, 2 MB), **dual NRF24L01+PA+LNA radios** on a shared `SPI2_HOST` bus, **u-blox NEO-6M GPS wardriving**, a documented **6×4 perfboard/PCB layout**, and the **21-view PySide6 Command Center** (`desktop/`) with a custom `QPainter`/`QImage` **ESP-WebSDR** spectrum/waterfall widget running at up to 30 FPS.

---

## 2. Overview

### Problem Statement
Generic multi-board ESP32 security firmwares present four practical bottlenecks on custom ESP32-S3 RF builds:
1. **Pin & Bus Collisions**: Unverified GPIO assignments conflict with Octal PSRAM (`GPIO 33–38`), internal SPI Flash (`GPIO 27–32`), or Native USB-OTG (`GPIO 19–20`).
2. **Single-Radio Blind Spots**: A single NRF24 transceiver cannot simultaneously monitor activity and execute comparative sweeps or secondary sniffing roles.
3. **Lack of Native SDR Visualization**: Switching between GhostESP security tooling and raw ESP32-S3 wideband spectrum capture (`esp-sdr`) traditionally required manual reflashing.
4. **Slow Desktop UIs & Unstructured Console Logs**: ANSI-heavy serial outputs and slow Matplotlib redraws bottleneck live waterfall, spectrum, and telemetry correlation.

### Proposed Solution
This `v6` release unifies embedded firmware, dual-boot partitioning, PCB documentation, and a high-performance desktop suite:
- **16 MB Dual-Boot Partitioning (`partitions_16mb_espsdr.csv`)**: Preserves NVS at `0x9000` (`0x7000` bytes) while allocating `ota_0` (`0x20000`, 5 MB) to GhostESP and `ota_1` (`0x520000`, 2 MB) to patched ESPARGOS/`esp-sdr` (`scripts/patches/esp_sdr_dualboot.patch`).
- **Dual NRF24L01+PA+LNA + NEO-6M GPS**: Runs two NRF24 modules on shared `SPI2_HOST` (`GPIO 11/12/13`) at a reliable `2 MHz` default (`CONFIG_NRF24_SPI_CLOCK_HZ`) with independent `CSN`/`CE` pairs (`#1: 10/14`, `#2: 41/42`), alongside u-blox NEO-6M GPS (`GPIO 18`, 9600 bps).
- **21-View PySide6 Command Center (`desktop/`)**: Features a collapsible, scrollbar-free sidebar with `Ctrl+K` filtering, 3 instant switchable themes (**Obsidian Mint**, **Midnight Violet**, **Carbon Ember**), fast buffered serial I/O, **ESP-WebSDR** (`QPainter`/`QImage` @ 30 FPS) for both SDR and NRF24, NumPy DSP (`dsp.py`), SQLite WAL persistence (`ghost_telemetry.db`), and native 16-bit RGB565 Screen Mirror.

### Project Objectives
- Retain full upstream GhostESP-Revival capabilities (Wi-Fi, BLE, BadUSB, IR, NFC, SubGHz, LoRa, GhostLink, GhostScript) with deterministic 7Semi ESP32-S3 hardware isolation.
- Enable seamless dual-boot toggling between GhostESP and `esp-sdr` over serial/desktop without wiping NVS settings.
- Provide reproducible hardware assembly guidance via `docs/PCB_6X4_LAYOUT_GUIDE.md` and `scripts/generate_pcb_layout.py`.

### Intended Applications & Use Cases
- Authorized Wi-Fi security auditing (Rogue AP / Evil Twin scoring, passive 802.11 deauth burst attribution, PMKID/EAPOL capture).
- Dual-radio 2.400–2.525 GHz ISM band RF analysis, hop sniffing, link benchmarking, and wideband `esp-sdr` IQ/spectrum capture.
- GPS-tagged Wi-Fi/BLE wardriving (`NEO-6M`) with live desktop mapping and telemetry logging.
- Embedded ESP32-S3 thermal profiling, hardware self-testing, and remote LVGL GUI mirroring.

---

## 3. Key Features

### V6 Firmware & RF Additions
- **16 MB Dual-Boot ESPARGOS/`esp-sdr` (`partitions_16mb_espsdr.csv`)**: Co-resident GhostESP (`ota_0`) + patched native `esp-sdr` (`ota_1`) with preserved NVS (`0x9000`) and OTA-slot switching via CLI and desktop.
- **Dual NRF24L01+PA+LNA (`main/modules/nrf24_lab.c`)**:
  - Reliable dual-radio SPI arbitration at `2 MHz` default (`CONFIG_NRF24_SPI_CLOCK_HZ`).
  - Full 24-register bitfield inspector (`CONFIG`–`FEATURE`), single/dual 126-channel RPD sweeps (2.400–2.525 GHz), 100-packet link benchmarks, case-insensitive CLI data rates, and PCAP export (`write_nrf24_pcap`).
- **u-blox NEO-6M GPS & Wardriving Stream (`gps_logger.c`)**: Dedicated `UART1 RX` (`GPIO 18`, 9600 bps) feeding live wardriving telemetry.
- **Multi-Vector Rogue AP & Evil Twin Engine (`rogue_detector.c`)**: Duplicate SSID/BSSID correlation, OUI vendor mismatch checks, security downgrade detection, >25 dBm RSSI jump alerts, and 0–100% threat scoring.
- **Passive 802.11 Deauth Monitor (`deauth_monitor.c`)**: Sliding-window burst detection (>= 5 fps) with MAC attribution and IEEE 802.11 reason code decoding.
- **ST7789 240×320 + XPT2046 Touch & RGB565 Screen Mirror (`screen_mirror.c`)**: Thread-safe LVGL invalidation, native 16-bit RGB565 streaming, and remote D-pad control.
- **Thermal Telemetry, Profiles & Self-Test**: On-chip `[TEMP_JSON]` streaming (`temp_monitor.c`), 8 power-isolated operational profiles (`profile_manager.c`), and full peripheral self-testing (`self_test.c`).

### Desktop Command Center V6 (`desktop/`)
- **21-View PySide6 GUI (`desktop/app.py`)**: Grouped into **OPERATIONS**, **DEVICE**, **WIRELESS**, **RF LAB**, **TOOLS**, and **DATA**, with a collapsible sidebar, scrollbar-free layouts, and `Ctrl+K` quick filtering.
- **ESP-WebSDR Engine (`espsdr_client.py`, `websdr_widget.py`)**: Native `SPC1`/`SPS1`/`CAP16`/`CAP20`/`GHOST` serial protocol client paired with a `QPainter`/`QImage`-accelerated 30 FPS spectrum & waterfall display for both **SDR** and **NRF24**, plus IQ recording (`save_iq_file`).
- **Theme Engine (`theme.py`, `Customization.md`)**: 3 switchable palettes — **Obsidian Mint**, **Midnight Violet**, and **Carbon Ember** — applied instantly across all views and charts.
- **NumPy DSP & Persistence**: 5-tap Hanning + IIR/EMA spectral smoothing, waterfall matrices, BLE distance estimation, Wi-Fi channel recommendations (`dsp.py`), IEEE OUI lookup (`oui.py`), and 7-table SQLite WAL storage (`ghost_telemetry.db`).

### Upstream GhostESP Platform Capabilities
- **Wi-Fi, BLE, USB/BadUSB, IR, NFC, SubGHz & LoRa**: Airspace Monitor, Evil Portal, Karma, Handshake/PMKID & `hc22000`, Wireshark extcap, `bledetect`, OpenDroneID, BadUSB DuckyScript, USB SD passthrough, Universal IR (`.ir`), PN532/ST25R3916 NFC, CC1101 SubGHz (`.sub`), and dual-stack SX1262 LoRa (Meshtastic + MeshCore).
- **Apps & Extensibility**: LVGL UI with 21 themes, GhostLink dual-ESP32 pairing, `gbt` SD app SDK, GhostScript (Lua 5.4), Ghostchi pet, and Game Boy / GBC emulator.

---

## 4. System Architecture

```mermaid
flowchart LR
    subgraph Hardware ["7Semi ESP32-S3-WROOM-1-N16R8 (16 MB Dual-Boot)"]
        OTA0["ota_0: GhostESP v6<br/>(5 MB, Wi-Fi/BLE/God Mode)"]
        OTA1["ota_1: ESPARGOS/esp-sdr<br/>(2 MB, Native SDR)"]
        SPI2["SPI2_HOST (2 MHz)<br/>Dual NRF24L01+PA+LNA"]
        SPI3["SPI3_HOST<br/>ST7789 + XPT2046"]
        GPS["UART1 RX (GPIO 18)<br/>NEO-6M GPS 9600 bps"]
        SPI2 <--> OTA0
        OTA0 --> SPI3
        GPS --> OTA0
    end

    subgraph Desktop ["PySide6 Command Center V6 (desktop/)"]
        Serial["GhostSerialTransceiver<br/>&amp; EspSdrClient (SPC1/SPS1)"]
        Parser["GhostTelemetryParser<br/>(ANSI-Safe + RGB565)"]
        DSP["NumPy DSP &amp; WebSDR<br/>(QPainter/QImage 30 FPS)"]
        DB["SQLite WAL Store<br/>ghost_telemetry.db"]
        GUI["21-View Collapsible GUI<br/>3 Themes + Ctrl+K"]
        Serial --> Parser
        Serial --> DSP
        Parser --> DB
        DSP --> GUI
        DB --> GUI
    end

    OTA0 <-->|"USB-Serial-JTAG (COM5)<br/>CLI, [TEMP_JSON], RGB565"| Serial
    OTA1 <-->|"USB-Serial-JTAG (COM5)<br/>SPC1, SPS1, CAP16/CAP20"| Serial
```

---

## 5. Technology Stack

| Subsystem | Technologies |
| :--- | :--- |
| **Firmware Core** | C / C++, Espressif ESP-IDF `v6.1.1`, FreeRTOS, LWIP (`Hitesh's ESP S3`), NimBLE, LVGL |
| **Dual-Boot SDR** | ESPARGOS/`esp-sdr` (`scripts/patches/esp_sdr_dualboot.patch`, `partitions_16mb_espsdr.csv`) |
| **Desktop GUI** | Python `3.10+`, PySide6 (`>=6.5.0`), Matplotlib (`>=3.8.0`), `QPainter`/`QImage` WebSDR @ 30 FPS, PyInstaller |
| **DSP & Analytics** | NumPy (`>=1.26.0`) — 5-tap Hanning, IIR/EMA, waterfall matrix, BLE path-loss, channel recommendation |
| **Serial & Storage** | `pyserial` (`>=3.5`), SQLite3 WAL (7 tables in `ghost_telemetry.db`), CSV/JSON/PCAP/IQ exporters |
| **Testing & Tooling** | `pytest` (`>=8.0.0`, 4 test suites), `esptool`, CMake, PowerShell (`flash_v3.ps1`), `scripts/generate_pcb_layout.py` |

---

## 6. Repository Structure

```text
Custom-GhostESP-Firmware/
├── binaries/                        # Local firmware binaries
├── components/                      # Custom ESP-IDF components & drivers
├── configs/                         # Board-specific sdkconfig overrides
├── desktop/                         # PySide6 Command Center V6 (21-view suite)
│   ├── assets/                      # UI SVG icons (arrow_down.svg, check.svg)
│   ├── modules/sdr_abstraction.py   # Host-side SDR interface check (RTL-SDR / HackRF)
│   ├── tests/
│   │   ├── test_app_protocol_db.py  # Protocol & SQLite DB tests
│   │   ├── test_espsdr.py           # ESP-SDR SPC1/SPS1 client & framing tests
│   │   ├── test_hostile_inputs.py   # Parser fuzzing / hostile-input resilience tests
│   │   └── test_v5_exhaustive.py    # Exhaustive GUI, DSP & parser tests
│   ├── app.py                       # 21-view PySide6 GUI & collapsible sidebar
│   ├── Customization.md             # Desktop theme & customization guide
│   ├── database.py                  # Thread-safe 7-table SQLite WAL store
│   ├── dsp.py                       # NumPy RF spectrum, waterfall, thermal & BLE DSP
│   ├── espsdr_client.py             # Native ESPARGOS/esp-sdr serial client & IQ writer
│   ├── oui.py                       # IEEE OUI vendor lookup
│   ├── parsers.py                   # ANSI-safe telemetry parser, RGB565 & PCAP writer
│   ├── serial_comm.py               # Thread-safe buffered serial transceiver
│   ├── theme.py                     # 3-palette theme engine (Obsidian Mint, Midnight Violet, Carbon Ember)
│   ├── websdr_widget.py             # QPainter/QImage 30 FPS WebSDR spectrum/waterfall widget
│   ├── GhostESP_Command_Center.spec # PyInstaller Windows executable spec
│   └── requirements.txt             # Desktop Python dependencies
├── docs/
│   ├── PCB_6X4_LAYOUT_GUIDE.md      # 6x4 perfboard/PCB wiring & build guide
│   ├── images/                      # pcb_6x4_front_layout.png, back_wiring, combined_sheet
│   ├── v4_audit/                    # V4 firmware & hardware audit reports
│   └── v5_desktop_audit/            # V5 desktop audit reports
├── main/                            # ESP-IDF application source
│   ├── core/                        # CLI, Screen Mirror, serial manager, Ghostchi, crypto
│   ├── features/                    # Wi-Fi, BLE & Ethernet engines
│   ├── gui/                         # LVGL router, themes & views
│   ├── hardware/                    # Board config, display/touch/RGB/sensor drivers
│   ├── managers/                    # Radio, NRF24, SD, USB, IR, NFC, LoRa, SubGHz, Plugin & OTA managers
│   ├── modules/                     # rogue_detector, deauth_monitor, nrf24_lab, profile_manager, self_test, temp_monitor, ghost_eastereggs
│   ├── scans/                       # PCAP, radiotap & scan engines
│   ├── vendor/GPS/                  # NEO-6M GPS logger (UART1 @ 9600 bps)
│   └── main.c
├── scripts/
│   ├── generate_pcb_layout.py       # 6x4 PCB diagram generator
│   └── patches/esp_sdr_dualboot.patch # ESPARGOS/esp-sdr dual-boot patch
├── partitions_16mb_espsdr.csv       # 16 MB dual-boot partition table (ota_0 5MB + ota_1 2MB)
├── PIN_CONFIGURATION.md             # Canonical 7Semi pinout authority
├── sdkconfig.defaults               # Baseline ESP32-S3 N16R8 Kconfig defaults
├── flash_v3.ps1                     # Windows PowerShell flashing script
├── LICENSE                          # GNU General Public License v3.0
└── README.md                        # Master repository documentation
```

---

## 7. Hardware Requirements

### Authoritative 7Semi ESP32-S3-WROOM-1-N16R8 Pinout (`desktop/app.py` & `PIN_CONFIGURATION.md`)

| GPIO Assignment | Subsystem | Hardware Details | Status |
| :--- | :--- | :--- | :--- |
| `GPIO 0, 3, 45, 46` | **Strapping / Input** | `BOOT=0`, `JTAG=3`, `VDD_SPI=45`, Input-Only `46` (IR RX / NFC IRQ) | Reserved |
| `GPIO 1, 2, 4, 47` | **SD Card** | 1-bit SDMMC (`CLK=1`, `CMD=2`, `D0=4`, `CD=47`) or shared SPI3 (`CS=4`, `MISO=47`) | Configured |
| `GPIO 5, 6, 7, 15, 16` | **SPI3 Display** | ST7789 240×320 (`CS=5`, `DC=6`, `RST=7`, `MOSI=15`, `SCK=16`) | Locked |
| `GPIO 21, 39, 40` | **Resistive Touch** | XPT2046 (`T_CS=21`, `T_DO=39`, `T_IRQ=40`) | Locked |
| `GPIO 8, 9` | **I2C0 Primary** | Shared I2C Bus (`SDA=8`, `SCL=9`; NFC / 5-button IO expander) | Configured |
| `GPIO 10, 11, 12, 13, 14` | **SPI2 NRF24 #1** | NRF24L01+PA+LNA #1 (`CSN=10`, `MOSI=11`, `SCK=12`, `MISO=13`, `CE=14`, 5V VIN) | HW Dependent |
| `GPIO 41, 42` (+`11, 12, 13`) | **SPI2 NRF24 #2** | NRF24L01+PA+LNA #2 (`CSN=41`, `CE=42`, shared SPI2, 5V VIN, `IRQ=NC`) | HW Dependent |
| `GPIO 17` | **UART2 TX / Future** | UART2 TX / future CC1101 CSN | Allocated |
| `GPIO 18` | **GPS UART1 RX** | u-blox NEO-6M GPS RX (`UART1 @ 9600 bps`) | Configured |
| `GPIO 19, 20` | **USB-OTG Native** | USB-Serial-JTAG (`COM5`) & TinyUSB BadUSB/MSC | Silicon Locked |
| `GPIO 27–32` | **Internal Flash** | 16 MB SPI Flash (`DIO @ 80 MHz`) | Silicon Locked |
| `GPIO 33–38` | **Octal PSRAM** | 8 MB Octal PSRAM (`AP_3v3`) — strictly forbidden | Silicon Locked |
| `GPIO 43, 44` | **UART0 Console** | Console UART0 (`TX=43`, `RX=44`) | Active |
| `GPIO 48` | **Onboard RGB** | WS2812B NeoPixel Status LED (`RMT @ 800 kHz`) | Active |

---

## 8. Software Requirements

- **Firmware Build**: Espressif **ESP-IDF v6.1.1** (`idf.py`), Python `3.10+`, and `esptool`.
- **Desktop Command Center**: Python `3.10+`, `pyserial >= 3.5`, `PySide6 >= 6.5.0`, `matplotlib >= 3.8.0`, `numpy >= 1.26.0`, and `pytest >= 8.0.0`.
- **Operating System**: Windows 10/11 (PowerShell flashing & PyInstaller `.exe`), Linux, or macOS.

---

## 9. Installation and Setup

### 1. Clone the Repository
```powershell
git clone -b v6 https://github.com/Hitesh070/Custom-GhostESP-Firmware.git
cd Custom-GhostESP-Firmware
```

### 2. Build Firmware from Source (ESP-IDF v6.1.1)
```powershell
idf.py set-target esp32s3
idf.py build
idf.py -p COM5 flash monitor
```

### 3. Flash Pre-Built Binaries (Windows Helper)
```powershell
.\flash_v3.ps1 -Port COM5 -Baud 460800
```

### 4. Install Desktop Command Center Dependencies
```powershell
pip install -r desktop/requirements.txt
```

---

## 10. Usage Instructions

### Launch the 21-View PySide6 Command Center
```powershell
python desktop/app.py
```
- Press `Ctrl+K` to filter sidebar modules across **OPERATIONS**, **DEVICE**, **WIRELESS**, **RF LAB**, **TOOLS**, and **DATA**.
- Switch palettes (**Obsidian Mint**, **Midnight Violet**, **Carbon Ember**) from the persistent top bar; see [desktop/Customization.md](desktop/Customization.md) for styling customization.

### Run the Automated Desktop Test Suite
```powershell
pytest -v desktop/tests/
```

### Package Standalone Windows Executable
```powershell
cd desktop
pyinstaller GhostESP_Command_Center.spec
```
Output executable: `desktop/dist/GhostESP_Command_Center.exe`.

---

## 11. System Workflow

```mermaid
sequenceDiagram
    autonumber
    participant Desk as "PySide6 Command Center (V6)"
    participant Ser as "Buffered Serial / USB-OTG"
    participant OTA0 as "GhostESP (ota_0)"
    participant OTA1 as "ESPARGOS/esp-sdr (ota_1)"
    participant RF as "Dual NRF24 / Wi-Fi / BLE / GPS"

    Desk->>Ser: "Send CLI command (nrf24lab, roguedetect, profile)"
    Ser->>OTA0: "Dispatch to firmware"
    OTA0->>RF: "Execute dual-radio sweep, GPS log or scan"
    RF-->>OTA0: "RPD energy, frames, NMEA or temp sample"
    OTA0-->>Desk: "Stream ANSI-safe logs, [TEMP_JSON], RGB565 Mirror"

    opt Dual-Boot SDR Mode
        Desk->>OTA0: "Reboot into ota_1 (esp-sdr)"
        OTA1-->>Ser: "Stream SPC1, SPS1 &amp; CAP16/CAP20 frames"
        Ser-->>Desk: "Render QPainter/QImage WebSDR @ 30 FPS + save IQ"
    end
```

---

## 12. API Documentation (Serial CLI & ESP-SDR Protocol)

### GhostESP CLI Commands
| Command | Module | Description |
| :--- | :--- | :--- |
| `help` / `help godmode` | Core CLI | Lists standard and God Mode research commands |
| `selftest` | `self_test.c` | Validates SRAM, Octal PSRAM, I2C0, SPI2, SPI3, UART, USB, and RGB LED |
| `profile [name]` | `profile_manager.c` | Switches between 8 radio/power isolation profiles (`profile list`) |
| `roguedetect [start\|status\|stop\|clear]` | `rogue_detector.c` | Multi-vector Rogue AP & Evil Twin threat scoring |
| `deauthmon [start\|status\|stop\|clear]` | `deauth_monitor.c` | Passive 802.11 deauth/disassoc burst monitor |
| `nrf24lab [diag\|scan\|monitor\|sweep ...]` | `nrf24_lab.c` | Dual-radio 24-register inspector, 126-ch sweeps & link tests (case-insensitive rates) |
| `temp [json\|history\|c\|f\|interval\|reset]` | `temp_monitor.c` | On-chip `[TEMP_JSON]` thermal telemetry |
| `scanap` / `list -a` / `blescan` / `bledetect` | Wi-Fi / BLE | Wireless access point and BLE tracker scanning |

### Native ESP-SDR Binary Framing (`desktop/espsdr_client.py`)
- **`SPC1`**: 28-byte spectrum header (`<4sIQIHBBHBB`) + quantized log-power bins (0.5 dB step).
- **`SPS1`**: 36-byte stats body (`<4sHHHHIIIIHHI`) + 4-byte CRC32 (`load0/1`, heap free/largest, drops, FFTs/s).
- **`CAP16` / `CAP20` / `GHOST`**: Raw IQ capture export (`save_iq_file`) and GhostESP dual-boot control.

---

## 13. Results and Demonstration

### 6×4 Perfboard / PCB Hardware Layout (`docs/PCB_6X4_LAYOUT_GUIDE.md`)
Generated reproducibly via `scripts/generate_pcb_layout.py`:

<p align="center">
  <img src="docs/images/pcb_6x4_combined_sheet.png" width="760" alt="6x4 PCB Combined Layout Sheet" />
</p>

### Automated Verification
- **Desktop Suite (`desktop/tests/`)**: `test_app_protocol_db.py`, `test_espsdr.py`, `test_hostile_inputs.py`, and `test_v5_exhaustive.py` run via `pytest -v desktop/tests/`.
- **Audit Logs**: Detailed hardware/software audit documentation is stored in `docs/v4_audit/` and `docs/v5_desktop_audit/`.

---

## 14. Configuration

- **Dual-Boot Partition Table**: `partitions_16mb_espsdr.csv` (`nvs` `0x9000`, `ota_0` GhostESP `5 MB`, `ota_1` `esp-sdr` `2 MB`, `coredump` `0x720000`).
- **NRF24 SPI Clock**: Defaults to `2 MHz` via `CONFIG_NRF24_SPI_CLOCK_HZ` (`main/Kconfig.projbuild`).
- **Firmware Kconfig**: `sdkconfig.defaults` and `CMakeLists.txt` (ESP-IDF v6.1 Wi-Fi cache alignment).
- **Desktop Persistence**: 7-table SQLite WAL store in `desktop/ghost_telemetry.db`.

---

## 15. Troubleshooting

| Issue | Probable Cause | Resolution |
| :--- | :--- | :--- |
| **Dual NRF24 read/write glitches** | SPI clock too high for jumper wires or power sag | Keep `CONFIG_NRF24_SPI_CLOCK_HZ` at `2 MHz` default and add 10–100 µF decoupling caps on each radio. |
| **COM port missing or flash fails** | Not in USB-Serial-JTAG bootloader mode | Hold `BOOT`, tap `RESET`, release `BOOT`, and pass `-Port COMx`. |
| **ESP-WebSDR shows no frames** | Still booted into `ota_0` (GhostESP) instead of `ota_1` (`esp-sdr`) | Reboot into `ota_1` for native SDR streaming or select NRF24 mode inside WebSDR. |
| **PySide6 GUI fails to launch** | Missing `numpy` or `PySide6` | Run `pip install -r desktop/requirements.txt`. |

---

## 16. Future Improvements

- [ ] **CC1101 SubGHz Module Wiring**: Integrate CC1101 using pre-allocated `GPIO 17` (`CSN`).
- [ ] **Host SDR Correlation**: Extend `desktop/modules/sdr_abstraction.py` for live RTL-SDR / HackRF correlation alongside `esp-sdr` and dual NRF24.
- [ ] **Automated CI for Desktop Suite**: Add GitHub Actions workflow running `pytest desktop/tests/` on pull requests.

---

## 17. Contributing

1. Fork the repository and create a feature branch from `v6`.
2. Verify firmware builds with `idf.py build` and desktop tests with `pytest -v desktop/tests/`.
3. Open a Pull Request describing tested hardware and changes.

---

## 18. License

This project is licensed under the **GNU General Public License v3.0** — see [LICENSE](LICENSE) for details. Third-party attributions (including `curve25519-donna` BSD license) are in `LICENSES/`.

---

## 19. Acknowledgements and References

- **[GhostESP-Revival/GhostESP](https://github.com/GhostESP-Revival/GhostESP)**: Upstream ESP-IDF-native wireless security platform.
- **[ESPARGOS/esp-sdr](https://github.com/ESPARGOS/esp-sdr)**: Native ESP32-S3 SDR firmware integrated via `ota_1` dual-boot.
- **Espressif Systems**: ESP-IDF `v6.1.1` SDK, NimBLE, and LVGL hardware acceleration.
- **Meshtastic®**, **RadioLib**, **Momentum-Firmware**, and **Flipper Zero** open-source protocol references.

---

## 20. Author / Project Maintainer

- **Developer**: Hitesh V S
- **GitHub**: [@Hitesh070](https://github.com/Hitesh070)
