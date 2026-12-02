<p align="center">
  <img width="720" alt="GhostESP Logo" src="https://github.com/user-attachments/assets/36005ffd-9cfc-433e-a306-1606feb18107" />
</p>

<h1 align="center">Custom GhostESP Firmware — God Mode V4/V5 & PySide6 Command Center</h1>

<p align="center">
  <b>ESP-IDF-Native Wireless Security Research Platform for 7Semi ESP32-S3-WROOM-1-N16R8</b><br>
  <i>Hardened ESP-IDF v6.1.1 firmware featuring multi-vector Rogue AP &amp; Deauth detection, a 3-view NRF24L01+ RF Lab, ST7789 240×320 + XPT2046 touch UI, native RGB565 Screen Mirror, on-chip thermal telemetry, and a PySide6 + NumPy DSP Desktop Command Center.</i>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Target-ESP32--S3_N16R8-E7352C?style=for-the-badge&logo=espressif&logoColor=white" alt="ESP32-S3 N16R8" />
  <img src="https://img.shields.io/badge/Framework-ESP--IDF_v6.1.1-orange?style=for-the-badge&logo=espressif&logoColor=white" alt="ESP-IDF v6.1.1" />
  <img src="https://img.shields.io/badge/Desktop-PySide6_%7C_NumPy_DSP-41CD52?style=for-the-badge&logo=qt&logoColor=white" alt="PySide6 Desktop" />
  <img src="https://img.shields.io/badge/RF_Lab-NRF24L01%2B_%7C_WiFi_%7C_BLE-009688?style=for-the-badge" alt="RF Lab" />
  <a href="LICENSE">
    <img src="https://img.shields.io/badge/License-GPL--3.0-blue.svg?style=for-the-badge" alt="License GPL-3.0" />
  </a>
</p>

> [!WARNING]
> **Ethical & Legal Research Disclaimer:** GhostESP is intended solely for educational use, hardware diagnostics, and authorized wireless security research. Unauthorized interception, deauthentication, or RF interference is illegal. Always obtain explicit permission before testing any network or wireless infrastructure.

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
- [12. API Documentation (Serial CLI & Telemetry Protocol)](#12-api-documentation-serial-cli--telemetry-protocol)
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

**Custom GhostESP Firmware** is a customized, hardware-hardened fork of [GhostESP-Revival/GhostESP](https://github.com/GhostESP-Revival/GhostESP) (branch `v4`) engineered specifically around the **7Semi ESP32-S3-WROOM-1-N16R8** (16 MB Flash, 8 MB Octal PSRAM) and paired with the **GhostESP Command Center V5** (`desktop/`), a 17-view PySide6 + Matplotlib + NumPy DSP engineering workstation. Built directly on Espressif's **ESP-IDF v6.1.1** without Arduino abstractions, it provides deterministic dual-SPI bus isolation, live RGB565 screen mirroring, multi-vector wireless threat detection, and a 2.4 GHz NRF24L01+ spectrum & packet-hopping laboratory.

---

## 2. Overview

### Problem Statement
Generic multi-board ESP32 security firmwares often suffer from three engineering limitations on custom ESP32-S3 hardware:
1. **Pin & Bus Collisions**: Unverified GPIO assignments conflict with Octal PSRAM (`GPIO 33–38`), Octal/Quad Flash (`GPIO 27–32`), or Native USB-OTG (`GPIO 19–20`), causing brownouts or boot loops.
2. **Raw Console Overload**: Serial CLI outputs contain ANSI color codes and unstructured text that are difficult to correlate across Wi-Fi, BLE, and 2.4 GHz ISM bands in real time.
3. **Lack of Host-Side DSP & Persistence**: On-device MCUs cannot easily perform temporal IIR averaging, Hanning spectral smoothing, waterfall matrix rendering, or long-term SQLite session auditing.

### Proposed Solution
This repository resolves those gaps through tightly coupled firmware and desktop engineering:
- **Canonical 7Semi Hardware Authority**: Locks silicon-reserved pins (`GPIO 19–20`, `27–38`), isolates `SPI2_HOST` (NRF24L01+PA+LNA) from `SPI3_HOST` (ST7789 240×320 + XPT2046 resistive touch), and enforces 8 dynamic power/radio profiles (`profile`).
- **God Mode V3/V4 Firmware Modules (`main/modules/`)**: Adds native C implementations for `rogue_detector.c`, `deauth_monitor.c`, `nrf24_lab.c`, `profile_manager.c`, `self_test.c`, `temp_monitor.c`, and `ghost_eastereggs.c`.
- **GhostESP Command Center V5 (`desktop/`)**: A PySide6 desktop suite featuring an ANSI-safe stateful parser (`parsers.py`), thread-safe `GhostSerialTransceiver`, 7-table SQLite WAL database (`ghost_telemetry.db`), NumPy DSP engine (`dsp.py`), OUI vendor lookup (`oui.py`), Foxhunt RSSI tracker, and live 16-bit RGB565 Screen Mirror with D-pad control.

### Project Objectives
- Maintain 100% upstream GhostESP-Revival wireless capabilities (Wi-Fi, BLE, BadUSB, IR, NFC, SubGHz, LoRa, GhostLink, GhostScript) while adding deterministic 7Semi ESP32-S3 stability.
- Provide real-time 2.400–2.525 GHz RF analytics via a 3-view NRF24 suite (126-channel RPD sweep, waterfall, and hop sniffer with PCAP export).
- Deliver a fully tested desktop companion (`pytest` suite in `desktop/tests/`) packaged for Windows via PyInstaller (`GhostESP_Command_Center.spec`).

### Intended Applications & Use Cases
- Authorized Wi-Fi security auditing (Evil Twin / Rogue AP detection, passive 802.11 deauth burst attribution, PMKID/EAPOL capture).
- 2.4 GHz ISM band interference analysis, NRF24L01+ register debugging, and channel-utilization optimization.
- BLE device discovery, distance estimation, and OUI vendor profiling.
- Embedded ESP32-S3 thermal profiling, hardware self-testing, and LVGL GUI mirroring.

---

## 3. Key Features

### Custom God Mode Additions (V3 / V4 / V5)
- **Multi-Vector Rogue AP & Evil Twin Engine (`roguedetect`)**: Correlates duplicate SSIDs across BSSIDs, checks OUI vendor mismatches, detects security downgrades (WPA3/WPA2 to Open/WEP), flags >25 dBm RSSI jumps, and computes 0–100% threat scores.
- **Passive 802.11 Deauth Monitor (`deauthmon`)**: Sliding-window frame rate monitor (>= 5 fps burst alerts) with transmitter/victim MAC attribution and IEEE 802.11 reason code decoding.
- **3-View NRF24 RF Lab & Hop Sniffer (`nrf24lab`)**: Full 24-register bitfield inspector (`CONFIG` through `FEATURE`), 126-channel RPD spectrum sweep (2.400–2.525 GHz), 100-packet link integrity benchmark, and NRF24 PCAP export (`write_nrf24_pcap`).
- **ST7789 240×320 + XPT2046 Touch & RGB565 Screen Mirror**: Thread-safe LVGL invalidation, native 16-bit RGB565 frame streaming (`screen_mirror.c`), and bidirectional D-pad / touch control from the desktop GUI.
- **On-Chip Thermal Telemetry (`temp_monitor.c`)**: Real-time ESP32-S3 internal temperature sensor streaming (`[TEMP_JSON]`) with configurable polling intervals and live desktop charting.
- **Configuration Profile Engine (`profile`) & Self-Test (`selftest`)**: 8 power-isolated operational profiles (`Combined`, `WiFi-Research`, `BLE-Research`, `NRF24-Lab`, `IR-Lab`, `USB-Lab`, `Diagnostics`, `Custom`) plus automated validation of SRAM, Octal PSRAM, I2C0, SPI2, SPI3, UART1, USB CDC, and GPIO 48 WS2812B NeoPixel.
- **GhostESP Desktop Command Center (`desktop/`)**: 17-view PySide6 GUI with NumPy DSP (`smooth_spectrum` 5-tap Hanning + IIR/EMA, `process_waterfall_matrix`, `recommend_wifi_channel`, `estimate_ble_distance`), Foxhunt view, RGB LED controller, SQLite WAL persistence, and `GhostSDRInterface` host check.

### Upstream GhostESP Platform Capabilities
- **Wi-Fi**: AP/STA/Airspace Monitor, Evil Portal, Karma, Beacon Spam, Handshake/PMKID PCAP & `hc22000` export, Wireshark USB extcap streaming, DHCP starvation, ARP/port/SSH/mDNS/NetBIOS/SNMP scanners, WPA3/SAE tests, DNS Sinkhole, and WiGLE wardriving.
- **BLE**: General/AirTag/Flipper/raw scans, `bledetect` (Tile, SmartTag, Chipolo, AirPods, FindMy, Fast Pair), BLE spam, GATT enumeration, and OpenDroneID detection.
- **USB / BadUSB**: ESP32-S3 USB keyboard host, USB SD card passthrough, BadUSB DuckyScript runner, mouse jiggler, and trackpad control.
- **IR, NFC, SubGHz & LoRa**: Universal IR + Flipper `.ir`, PN532 & ST25R3916 NFC (MIFARE Classic hardnested, EMV, DESFire), CC1101 SubGHz (`.sub`, 20+ decoders), and dual-stack SX1262 LoRa (Meshtastic + MeshCore).
- **Apps & Extensibility**: LVGL GUI with 21 themes, GhostLink dual-ESP32 pairing, `gbt` native SD app SDK, GhostScript (Lua 5.4), Ghostchi 50-level virtual pet, and Game Boy / GBC emulator.

---

## 4. System Architecture

```mermaid
flowchart LR
    subgraph Hardware ["7Semi ESP32-S3-WROOM-1-N16R8"]
        WiFiBLE["Wi-Fi / BLE Radios<br/>ESP-IDF v6.1.1"]
        SPI2["SPI2_HOST<br/>NRF24L01+PA+LNA"]
        SPI3["SPI3_HOST<br/>ST7789 + XPT2046"]
        TempRGB["Internal Temp Sensor<br/>WS2812B GPIO 48"]
        Core["GhostESP Core &amp; God Mode Modules<br/>roguedetect, deauthmon, nrf24lab, selftest"]
        WiFiBLE --> Core
        SPI2 <--> Core
        Core --> SPI3
        TempRGB <--> Core
    end

    subgraph Desktop ["GhostESP Command Center V5 (desktop/)"]
        Serial["GhostSerialTransceiver<br/>serial_comm.py"]
        Parser["GhostTelemetryParser<br/>parsers.py"]
        DSP["NumPy DSP Engine<br/>dsp.py"]
        DB["SQLite WAL Store<br/>ghost_telemetry.db"]
        GUI["17-View PySide6 GUI<br/>Spectrum, Mirror, Thermal, Foxhunt"]
        Serial --> Parser
        Parser --> DSP
        Parser --> DB
        DSP --> GUI
        DB --> GUI
        GUI --> Serial
    end

    Core <-->|"USB-Serial-JTAG (COM5) / UART1 (COM6)<br/>CLI + [TEMP_JSON] + RGB565 Mirror"| Serial
```

---

## 5. Technology Stack

| Subsystem | Technologies |
| :--- | :--- |
| **Firmware Core** | C / C++, Espressif ESP-IDF `v6.1.1`, FreeRTOS, LWIP (DHCP hostname: `Hitesh's ESP S3`), NimBLE, LVGL |
| **Desktop GUI** | Python `3.10+`, PySide6 (`>=6.5.0`), Matplotlib (`>=3.8.0`), PyInstaller (`GhostESP_Command_Center.spec`) |
| **DSP & Analytics** | NumPy (5-tap Hanning convolution, temporal IIR/EMA, waterfall matrices, path-loss distance estimation) |
| **Serial & Storage** | `pyserial` (`>=3.5`), SQLite3 in WAL mode (7-table schema in `desktop/database.py`), CSV/JSON/PCAP exporters |
| **Testing & Tooling** | `pytest` (`>=8.0.0`), `esptool`, CMake, PowerShell (`flash_v3.ps1`), `build.py` |

---

## 6. Repository Structure

```text
Custom-GhostESP-Firmware/
├── binaries/                        # Pre-built V3 firmware binaries (bootloader, partition-table, Ghost_ESP_IDF.bin)
├── components/                      # Custom ESP-IDF components & drivers
├── configs/                         # Board-specific sdkconfig overrides
├── desktop/                         # GhostESP Command Center V5 (PySide6 Desktop Suite)
│   ├── modules/
│   │   └── sdr_abstraction.py       # Host-side SDR interface check (RTL-SDR / HackRF)
│   ├── tests/
│   │   ├── test_app_protocol_db.py  # Protocol & SQLite database unit tests
│   │   └── test_v5_exhaustive.py    # Exhaustive V5 parser, DSP & GUI tests
│   ├── app.py                       # 17-view PySide6 Command Center application
│   ├── database.py                  # Thread-safe 7-table SQLite WAL store
│   ├── dsp.py                       # NumPy RF spectrum, waterfall, thermal & BLE DSP engine
│   ├── oui.py                       # IEEE OUI vendor lookup table
│   ├── parsers.py                   # ANSI-safe telemetry parser, RGB565 decoder & NRF24 PCAP writer
│   ├── serial_comm.py               # Thread-safe serial transceiver
│   ├── theme.py                     # Dark engineering Qt stylesheet
│   ├── GhostESP_Command_Center.spec # PyInstaller Windows executable build spec
│   └── requirements.txt             # Desktop Python dependencies
├── docs/                            # Audits (v4_audit, v5_desktop_audit), Hugo docs & images
├── main/                            # ESP-IDF application source
│   ├── core/                        # CLI, Screen Mirror, serial manager, Ghostchi, crypto, OUI DB
│   ├── features/                    # Wi-Fi, BLE, and Ethernet feature engines
│   ├── gui/                         # LVGL router, themes, live charts, touch & animation views
│   ├── hardware/                    # Board config, display/touch/RGB/sensor drivers
│   ├── managers/                    # Radio, SD, USB, IR, NFC, LoRa, SubGHz, Plugin & OTA managers
│   ├── modules/                     # God Mode modules: rogue_detector, deauth_monitor, nrf24_lab, profile_manager, self_test, temp_monitor
│   ├── scans/                       # PCAP, radiotap, and scan engines
│   └── main.c                       # Firmware entry point
├── scripts/                         # ESP-IDF Kconfig alignment & build helpers
├── CMakeLists.txt                   # Root ESP-IDF CMake configuration
├── flash_v3.ps1                     # Windows PowerShell flashing script for 16MB ESP32-S3
├── sdkconfig.defaults               # Baseline ESP32-S3 N16R8 Kconfig defaults
├── LICENSE                          # GNU General Public License v3.0
└── README.md                        # Master repository documentation
```

---

## 7. Hardware Requirements

### Authoritative 7Semi ESP32-S3-WROOM-1-N16R8 Pinout (`desktop/app.py`)

| GPIO Assignment | Subsystem | Hardware Details | Lock Status |
| :--- | :--- | :--- | :--- |
| `GPIO 5, 6, 7, 15, 16` | **SPI3 Display** | 2.8" ST7789 240×320 (`CS=5`, `DC=6`, `RST=7`, `MOSI=15`, `SCK=16`) | Locked |
| `GPIO 21, 39, 40` | **Resistive Touch** | XPT2046 Touch Controller (`T_CS=21`, `T_DO=39`, `T_IRQ=40`) | Locked |
| `GPIO 10, 11, 12, 13, 14` | **SPI2 RF Front-End** | NRF24L01+PA+LNA (`CS=10`, `MOSI=11`, `SCK=12`, `MISO=13`, `CE=14`) | HW Dependent |
| `GPIO 8, 9` | **I2C0 Primary** | External I2C Bus (`SDA=8`, `SCL=9`) | Configured |
| `GPIO 1, 2, 4, 47` | **SD Card (SPI/SDMMC)** | Optional SD Slot (`CS=4`, `CLK=1`, `MOSI=2`, `MISO=47`) | Board Config |
| `GPIO 17, 18` | **UART2 / Peer Comm** | Internal Peer UART2 (`TX=17`, `RX=18`) | Relocated V4 |
| `GPIO 19, 20` | **USB-OTG Native PHY** | USB-Serial-JTAG (`COM5`) & TinyUSB BadUSB/MSC | Silicon Locked |
| `GPIO 27–32` | **Internal Flash** | 16 MB Quad/Octal SPI Flash | Silicon Locked |
| `GPIO 33–38` | **Internal PSRAM** | 8 MB Octal PSRAM (`AP_3v3`) | Silicon Locked |
| `GPIO 43, 44` | **UART1 Telemetry** | CP210x Bridge (`COM6`) / GPS `RX=44` | Active |
| `GPIO 48` | **Onboard RGB** | WS2812B NeoPixel Status LED | Active |

---

## 8. Software Requirements

- **Firmware Build**: Espressif **ESP-IDF v6.1.1** (`idf.py`), Python 3.10+, and `esptool`.
- **Desktop Command Center**: Python 3.10+, `pyserial >= 3.5`, `PySide6 >= 6.5.0`, `matplotlib >= 3.8.0`, `numpy`, and `pytest >= 8.0.0`.
- **Operating System**: Windows 10/11 (PowerShell `flash_v3.ps1` & PyInstaller `.exe`), Linux, or macOS.

---

## 9. Installation and Setup

### 1. Clone the Repository
```powershell
git clone https://github.com/Hitesh070/Custom-GhostESP-Firmware.git
cd Custom-GhostESP-Firmware
```

### 2. Flash Pre-Built Firmware (Windows)
Ensure the ESP32-S3 is connected via Native USB (`COM5` or target port) and run:
```powershell
.\flash_v3.ps1 -Port COM5 -Baud 460800
```

### 3. Build Firmware from Source (ESP-IDF v6.1.1)
```powershell
idf.py set-target esp32s3
idf.py build
idf.py -p COM5 flash monitor
```

### 4. Install Desktop Command Center Dependencies
```powershell
pip install -r desktop/requirements.txt
pip install numpy
```

---

## 10. Usage Instructions

### Launching the PySide6 Desktop Command Center
```powershell
python desktop/app.py
```

### Running the Automated Desktop Test Suite
```powershell
pytest -v desktop/tests/
```

### Packaging a Standalone Windows Executable
```powershell
cd desktop
pyinstaller GhostESP_Command_Center.spec
```
The compiled binary is output to `desktop/dist/GhostESP_Command_Center.exe`.

---

## 11. System Workflow

```mermaid
sequenceDiagram
    autonumber
    participant ESP as "ESP32-S3 Firmware"
    participant RF as "Wi-Fi / BLE / NRF24"
    participant Ser as "Serial / USB CDC"
    participant Desk as "PySide6 Command Center"
    participant DB as "SQLite WAL + DSP"

    Desk->>Ser: "Send command (e.g. profile, roguedetect, nrf24lab sweep)"
    Ser->>ESP: "Dispatch CLI command"
    ESP->>RF: "Configure radio / execute scan or sweep"
    RF-->>ESP: "Raw frames, RPD energy, or thermal sample"
    ESP-->>Ser: "Emit structured logs, [TEMP_JSON], or RGB565 frames"
    Ser-->>Desk: "GhostTelemetryParser strips ANSI and decodes"
    Desk->>DB: "Apply NumPy DSP smoothing and persist to SQLite"
    DB-->>Desk: "Render Spectrum, Waterfall, Thermal, or Screen Mirror"
```

---

## 12. API Documentation (Serial CLI & Telemetry Protocol)

All interfaces (on-device LVGL UI, Desktop Command Center, and USB Serial) drive the same firmware CLI:

| Command | Module | Description |
| :--- | :--- | :--- |
| `help` / `help godmode` | Core CLI | Lists standard and God Mode research commands |
| `selftest` | `self_test.c` | Runs SRAM, Octal PSRAM, I2C0, SPI2, SPI3, UART1, USB, and RGB LED checks |
| `profile [name]` | `profile_manager.c` | Switches between 8 radio/power isolation profiles (`profile list`) |
| `roguedetect` | `rogue_detector.c` | Starts/reports multi-vector Rogue AP & Evil Twin threat scoring |
| `deauthmon` | `deauth_monitor.c` | Monitors 802.11 deauth/disassoc bursts with MAC & reason code attribution |
| `nrf24lab [subcmd]` | `nrf24_lab.c` | Inspects 24 NRF24 registers, runs 126-ch RPD sweep, or executes link benchmark |
| `temp [json\|c\|f\|interval]` | `temp_monitor.c` | Streams `[TEMP_JSON]` on-chip thermal telemetry |
| `scanap` / `list -a` | Wi-Fi Manager | Scans and lists discovered access points |
| `blescan -t` / `bledetect` | BLE Manager | Scans BLE devices with tracker/OUI classification |
| `ghost [matrix\|radar\|companion]` | `ghost_eastereggs.c` | Launches terminal animations and achievement tracking |

---

## 13. Results and Demonstration

- **Hardware Bring-Up & Pin Isolation**: Verified concurrent operation of ST7789 240×320 (`SPI3_HOST`), XPT2046 touch, NRF24L01+PA+LNA (`SPI2_HOST`), and 8 MB Octal PSRAM without boot-strapping or DMA conflicts.
- **Desktop Suite Verification**: Automated protocol, SQLite WAL, and V5 DSP/GUI unit tests are maintained in `desktop/tests/test_app_protocol_db.py` and `desktop/tests/test_v5_exhaustive.py`.
- **Audit Reports**: Detailed engineering audit logs are preserved in `docs/v4_audit/` and `docs/v5_desktop_audit/`.

---

## 14. Configuration

- **Firmware Kconfig**: `sdkconfig.defaults` and `CMakeLists.txt` (includes `scripts/prepare_idf_wifi_kconfig.py` for ESP-IDF v6.1 Wi-Fi cache alignment).
- **Partition Tables**: 16 MB and 8 MB partition layouts (`partitions_ota_16mb.csv`, `partitions.csv`, etc.).
- **Desktop Persistence**: Telemetry and session logs are stored locally in `desktop/ghost_telemetry.db` using SQLite WAL mode.

---

## 15. Troubleshooting

| Issue | Probable Cause | Resolution |
| :--- | :--- | :--- |
| **COM port not detected or flash fails** | Board not in USB-Serial-JTAG mode or wrong port | Hold `BOOT`, tap `RESET`, release `BOOT`, and pass `-Port COMx` to `flash_v3.ps1`. |
| **NRF24L01+ sweep returns all zeros** | Insufficient 3.3 V current or SPI2 wiring mismatch | Verify 10–100 µF decoupling capacitor on NRF24 VCC and check `GPIO 10–14` (`SPI2_HOST`). |
| **Screen Mirror appears blank** | Display driver disabled in active profile | Switch to `Combined` profile or verify `ST7789` on `SPI3_HOST` (`GPIO 5/6/7/15/16`). |
| **PySide6 GUI fails to launch** | Missing `numpy` or `PySide6` dependency | Run `pip install -r desktop/requirements.txt` and `pip install numpy`. |

---

## 16. Future Improvements

- [ ] **Host SDR Correlation**: Complete live IQ/spectrum streaming hooks in `desktop/modules/sdr_abstraction.py` for RTL-SDR and HackRF alongside NRF24 sweeps.
- [ ] **Automated CI Desktop Tests**: Add GitHub Actions workflow running `pytest desktop/tests/` on pull requests.
- [ ] **Signed Firmware Manifests**: Integrate cryptographic verification for local `binaries/` releases.

---

## 17. Contributing

Contributions, bug reports, and hardware profile improvements are welcome:
1. Fork the repository and create a feature branch from `v4`.
2. Verify firmware compilation with `idf.py build` and desktop tests with `pytest -v desktop/tests/`.
3. Open a Pull Request describing hardware tested and verification results.

---

## 18. License

This project is licensed under the **GNU General Public License v3.0** — see [LICENSE](LICENSE) for details. Third-party attributions (including `curve25519-donna` BSD license) are located in `LICENSES/`.

---

## 19. Acknowledgements and References

- **[GhostESP-Revival/GhostESP](https://github.com/GhostESP-Revival/GhostESP)**: Upstream ESP-IDF-native wireless research platform and community contributors.
- **Espressif Systems**: ESP-IDF v6.1.1 SDK, NimBLE, and LVGL hardware acceleration support.
- **Meshtastic®**, **RadioLib**, **Momentum-Firmware**, and **Flipper Zero** open-source protocol references credited in upstream GhostESP.

---

## 20. Author / Project Maintainer

- **Developer**: Hitesh V S
- **GitHub**: [@Hitesh070](https://github.com/Hitesh070)
