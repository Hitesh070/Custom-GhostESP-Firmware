# 6x4 Inch Dotted PCB Master Layout & Wiring Guide
## GhostESP God Mode V2 (7Semi ESP32-S3-WROOM-1-N16R8 + Dual NRF24L01+PA+LNA + u-blox NEO-6M GPS)

**Board Spec:** 6.00 in x 4.00 in (152.4 mm x 101.6 mm) Phenolic / FR4 Dotted Perfboard  
**Grid:** 60 Columns (`X = 0..59`) x 40 Rows (`Y = 0..39`) at 2.54 mm (0.1 in) Pitch  
**Source of Truth:** `scripts/generate_pcb_layout.py`, `include/hardware/board_config.h`, `sdkconfig`

---

## 1. Visual Assembly Diagrams

- **Front View (Component Side, Looking Down):** [docs/images/pcb_6x4_front_layout.png](images/pcb_6x4_front_layout.png) (`3600 x 2400 px`, 300 DPI)
- **Back View (Solder Side, Horizontally Mirrored):** [docs/images/pcb_6x4_back_wiring.png](images/pcb_6x4_back_wiring.png) (`3600 x 2400 px`, 300 DPI)
- **Combined Master Sheet (Front + Mirrored Back + Wire Legend):** [docs/images/pcb_6x4_combined_sheet.png](images/pcb_6x4_combined_sheet.png) (`5400 x 3000 px`, 300 DPI)

Regenerate diagrams and run programmatic bounding-box non-overlap checks with:

```powershell
python scripts/generate_pcb_layout.py
```

---

## 2. Physical Specification & Mirror Convention

1. **Grid Origin:** `(X_front = 0, Y = 0)` is the **top-left** hole when looking down at the component (front) side.
2. **Coordinate Limits:** `X_front` spans `0..59` (152.4 mm), `Y` spans `0..39` (101.6 mm). Each grid step equals `2.54 mm`.
3. **Corner M3 Mounting Holes:** Drill 3.2 mm holes centered at `(1, 1)`, `(58, 1)`, `(1, 38)`, and `(58, 38)` with a 2-hole keep-out radius (`X = 0..3` or `56..59`, `Y = 0..3` or `36..39`). Use nylon or insulated M3 standoffs.
4. **Horizontal Mirror Formula (Back Side):** Flip the board horizontally (left-to-right) around the vertical centerline to solder the back side:
   ```text
   X_back = 59 - X_front
   Y_back = Y_front
   ```
   Every pad coordinate in this guide includes both `(X_front, Y)` and `(X_back, Y)` so you can verify pad locations directly from either side.

---

## 3. Component Zone Bounding Boxes

| Zone ID | Module / Bay | Front BBox (`X0..X1, Y0..Y1`) | Back BBox (`X0..X1, Y0..Y1`) | Status |
|---|---|---|---|---|
| `M3_TL` / `M3_TR` | Top M3 Mounts | `(0..3, 0..3)` / `(56..59, 0..3)` | `(56..59, 0..3)` / `(0..3, 0..3)` | Mechanical |
| `M3_BL` / `M3_BR` | Bottom M3 Mounts | `(0..3, 36..39)` / `(56..59, 36..39)` | `(56..59, 36..39)` / `(0..3, 36..39)` | Mechanical |
| `USB_C_EDGE` | Dual USB-C Cable Clearance | `(0..4, 12..28)` | `(55..59, 12..28)` | Active (Left Edge) |
| `ESP32_ANT_KO` | ESP32 PCB Wi-Fi/BLE Antenna Keep-Out | `(8..15, 4..8)` | `(44..51, 4..8)` | No Copper / Parts |
| `ESP32_S3` | 7Semi ESP32-S3-WROOM-1-N16R8 | `(5..19, 9..31)` | `(40..54, 9..31)` | Active |
| `NEO6M_GPS` | u-blox NEO-6M GPS Module | `(22..34, 1..10)` | `(25..37, 1..10)` | Active |
| `PWR_RAIL_TOP` | Upper 5V / 3.3V / GND Bus + Caps | `(22..39, 11..13)` | `(20..37, 11..13)` | Active |
| `DISP_SD_BAY` | 2.8" SPI3 TFT+Touch + MicroSD (SDMMC) | `(22..39, 15..20)` | `(20..37, 15..20)` | Reserved Header |
| `NFC_I2C0_BAY` | NFC (PN532 / ST25R3916) I2C0 + 4.7k PU | `(22..30, 22..26)` | `(29..37, 22..26)` | Reserved Header |
| `IR_TXRX_BAY` | IR RX (IO46) + IR TX (IO17) N-MOSFET | `(32..39, 22..26)` | `(20..27, 22..26)` | Reserved Header |
| `BTN_TCA9535_BAY` | 5-Button / TCA9535 I2C0 Bay | `(22..39, 28..32)` | `(20..37, 28..32)` | Reserved Header |
| `PWR_RAIL_BOT` | Lower 5V / 3.3V / GND Bus | `(22..39, 33..35)` | `(20..37, 33..35)` | Active |
| `NRF24_1_BAY` | NRF24 #1 + 5V AMS1117 Adapter + Caps | `(41..57, 4..13)` | `(2..18, 4..13)` | Active |
| `CC1101_BAY` | CC1101 SubGHz Bay (SPI2) | `(41..57, 16..23)` | `(2..18, 16..23)` | Reserved Header |
| `NRF24_2_BAY` | NRF24 #2 + 5V AMS1117 Adapter + Caps | `(41..57, 26..35)` | `(2..18, 26..35)` | Active |
| `AUX_TEST_BOT` | Power / UART0 / BOOT0 Test Pads | `(5..19, 33..37)` | `(40..54, 33..37)` | Active |

---

## 4. Exact Front & Back Pin Coordinates

### 4.1 7Semi ESP32-S3-WROOM-1-N16R8 Headers & Dual USB-C

Mount the 7Semi board with its **Dual USB-C ports facing the left board edge (`X_front = 0..4`)** so USB cables clear the board cleanly, and orient the **PCB Wi-Fi/BLE antenna toward the top (`Y = 4..8`)**. Keep the WROOM-1 metal shield zone (`X_front = 9.8..13.2, Y = 10.2..18.4`) clear for a heatsink.

#### Left Header (22 Pins at `X_front = 6`, `X_back = 53`)
| Pin | `(X_front, Y)` | `(X_back, Y)` | Signal / GPIO | Net Color | Assignment |
|---:|---|---|---|---|---|
| 1 | `(6, 9)` | `(53, 9)` | `GPIO 4` | Blue (`SDMMC`) | 1-bit SDMMC D0 (10k pull-up) / Shared SPI3 CS |
| 2 | `(6, 10)` | `(53, 10)` | `3V3` | Orange (`3V3`) | 3.3V System Logic Rail |
| 3 | `(6, 11)` | `(53, 11)` | `GPIO 5` | Purple (`SPI3`) | 2.8" ST7789 Display CS |
| 4 | `(6, 12)` | `(53, 12)` | `GPIO 6` | Purple (`SPI3`) | 2.8" ST7789 Display DC / A0 |
| 5 | `(6, 13)` | `(53, 13)` | `GPIO 7` | Purple (`SPI3`) | 2.8" ST7789 Display RST |
| 6 | `(6, 14)` | `(53, 14)` | `GPIO 15` | Purple (`SPI3`) | Shared SPI3 MOSI (TFT + XPT2046) |
| 7 | `(6, 15)` | `(53, 15)` | `GPIO 16` | Purple (`SPI3`) | Shared SPI3 SCK (TFT + XPT2046) |
| 8 | `(6, 16)` | `(53, 16)` | `GPIO 17` | Magenta (`CTRL`) | UART2 TX / Future CC1101 CSN / Optional IR TX |
| 9 | `(6, 17)` | `(53, 17)` | **`GPIO 18`** | **Gold (`GPS`)** | **u-blox NEO-6M GPS UART1 RX (`CONFIG_GPS_UART_RX_PIN=18`)** |
| 10 | `(6, 18)` | `(53, 18)` | `GPIO 8` | Green (`I2C0`) | Primary I2C0 SDA (4.7k pull-up to 3.3V) |
| 11 | `(6, 19)` | `(53, 19)` | `GPIO 3` | Magenta (`CTRL`) | Strapping Caution / Future NFC IRQ |
| 12 | `(6, 20)` | `(53, 20)` | `GPIO 9` | Green (`I2C0`) | Primary I2C0 SCL (4.7k pull-up to 3.3V) |
| 13 | `(6, 21)` | `(53, 21)` | `GPIO 10` | Magenta (`CTRL`) | NRF24 #1 CSN (SPI2) |
| 14 | `(6, 22)` | `(53, 22)` | `GPIO 11` | Cyan (`SPI2`) | Shared SPI2 MOSI (NRF24 #1 + #2 + CC1101) |
| 15 | `(6, 23)` | `(53, 23)` | `GPIO 12` | Cyan (`SPI2`) | Shared SPI2 SCK (NRF24 #1 + #2 + CC1101) |
| 16 | `(6, 24)` | `(53, 24)` | `GPIO 13` | Cyan (`SPI2`) | Shared SPI2 MISO (NRF24 #1 + #2 + CC1101) |
| 17 | `(6, 25)` | `(53, 25)` | `GPIO 14` | Magenta (`CTRL`) | NRF24 #1 CE |
| 18 | `(6, 26)` | `(53, 26)` | `GPIO 45` | Slate (`SYS`) | VDD_SPI Strapping (keep HIGH at boot) |
| 19 | `(6, 27)` | `(53, 27)` | `GPIO 46` | Magenta (`CTRL`) | Input-Only Silicon / Future IR RX |
| 20 | `(6, 28)` | `(53, 28)` | `GND` | Silver (`GND`) | Common Ground |
| 21 | `(6, 29)` | `(53, 29)` | `5V (VIN)` | Red (`5V`) | 5V Power Rail (NRF24 #1 & #2 Adapters + GPS) |
| 22 | `(6, 30)` | `(53, 30)` | `GND` | Silver (`GND`) | Common Ground |

#### Right Header (16 Pins at `X_front = 17`, `X_back = 42`)
| Pin | `(X_front, Y)` | `(X_back, Y)` | Signal / GPIO | Net Color | Assignment |
|---:|---|---|---|---|---|
| 1 | `(17, 9)` | `(42, 9)` | `GPIO 1` | Blue (`SDMMC`) | 1-bit SDMMC CLK |
| 2 | `(17, 10)` | `(42, 10)` | `GPIO 2` | Blue (`SDMMC`) | 1-bit SDMMC CMD (10k pull-up to 3.3V) |
| 3 | `(17, 11)` | `(42, 11)` | **`GPIO 42`** | **Magenta (`CTRL`)** | **NRF24 #2 CE (`CONFIG_NRF24_2_CE_PIN=42`)** |
| 4 | `(17, 12)` | `(42, 12)` | **`GPIO 41`** | **Magenta (`CTRL`)** | **NRF24 #2 CSN (`CONFIG_NRF24_2_CSN_PIN=41`)** |
| 5 | `(17, 13)` | `(42, 13)` | `GPIO 40` | Purple (`SPI3`) | XPT2046 Touch IRQ |
| 6 | `(17, 14)` | `(42, 14)` | `GPIO 39` | Purple (`SPI3`) | XPT2046 Touch MISO (SPI3) |
| **7** | **`(17, 15)`** | **`(42, 15)`** | **`GPIO 38`** | **Bright Red (`FORBID`)** | **OCTAL PSRAM BUS TAP: DO NOT SOLDER OR WIRE** |
| 8 | `(17, 16)` | `(42, 16)` | `GPIO 21` | Purple (`SPI3`) | XPT2046 Touch CS (SPI3) |
| 9 | `(17, 17)` | `(42, 17)` | `GPIO 47` | Blue (`SDMMC`) | SDMMC CD / Shared SPI3 MISO / CC1101 GDO0 |
| 10 | `(17, 18)` | `(42, 18)` | `GPIO 43` | Slate (`SYS`) | Console UART0 TX (keep free) |
| 11 | `(17, 19)` | `(42, 19)` | `GPIO 44` | Slate (`SYS`) | Console UART0 RX (keep free; never wire GPS here) |
| 12 | `(17, 20)` | `(42, 20)` | `GPIO 0` | Slate (`SYS`) | BOOT Strapping Button |
| 13 | `(17, 21)` | `(42, 21)` | `GPIO 48` | Slate (`SYS`) | Onboard WS2812B RGB LED |
| 14 | `(17, 22)` | `(42, 22)` | `3V3` | Orange (`3V3`) | 3.3V Logic Rail |
| 15 | `(17, 23)` | `(42, 23)` | `GND` | Silver (`GND`) | Common Ground |
| 16 | `(17, 24)` | `(42, 24)` | `GND` | Silver (`GND`) | Common Ground |

---

### 4.2 NRF24L01+PA+LNA #1 & #2 (+ 5V AMS1117 Socket Adapters + Decoupling Caps)

Both NRF24 modules mount on 2x4 female headers inside 5V AMS1117 socket adapters. Place a **100 uF electrolytic** capacitor and a **0.1 uF ceramic** capacitor directly across the 5V/GND pads beside each adapter to absorb PA+LNA TX current spikes.

#### NRF24 #1 (Top-Right RF Bay, `X_front = 41..44, Y = 6..9`)
| Pad | `(X_front, Y)` | `(X_back, Y)` | Function | ESP32-S3 Connection |
|---|---|---|---|---|
| 1 (`GND`) | `(43, 6)` | `(16, 6)` | Common Ground | `GND` Star Bus |
| 2 (`VCC`) | `(44, 6)` | `(15, 6)` | **5V VIN** (AMS1117 input) | Left Pin 21 (`5V`) |
| 3 (`CE`) | `(43, 7)` | `(16, 7)` | Radio #1 CE | `GPIO 14` (Left Pin 17) |
| 4 (`CSN`) | `(44, 7)` | `(15, 7)` | Radio #1 CSN | `GPIO 10` (Left Pin 13) |
| 5 (`SCK`) | `(43, 8)` | `(16, 8)` | Shared SPI2 SCK | `GPIO 12` (Left Pin 15) |
| 6 (`MOSI`) | `(44, 8)` | `(15, 8)` | Shared SPI2 MOSI | `GPIO 11` (Left Pin 14) |
| 7 (`MISO`) | `(43, 9)` | `(16, 9)` | Shared SPI2 MISO | `GPIO 13` (Left Pin 16) |
| 8 (`IRQ`) | `(44, 9)` | `(15, 9)` | Unused (`GPIO_NUM_NC`) | Leave NC |
| `C1` (100 uF) | `(41, 6)` / `(42, 6)` | `(18, 6)` / `(17, 6)` | `GND` (-) / `5V` (+) | Across adapter 5V/GND |
| `C2` (0.1 uF) | `(41, 7)` / `(42, 7)` | `(18, 7)` / `(17, 7)` | `GND` / `5V` | Across adapter 5V/GND |

#### NRF24 #2 (Bottom-Right RF Bay, `X_front = 41..44, Y = 28..31`)
| Pad | `(X_front, Y)` | `(X_back, Y)` | Function | ESP32-S3 Connection |
|---|---|---|---|---|
| 1 (`GND`) | `(43, 28)` | `(16, 28)` | Common Ground | `GND` Star Bus |
| 2 (`VCC`) | `(44, 28)` | `(15, 28)` | **5V VIN** (AMS1117 input) | Left Pin 21 (`5V`) |
| 3 (`CE`) | `(43, 29)` | `(16, 29)` | Radio #2 CE | **`GPIO 42`** (Right Pin 3) |
| 4 (`CSN`) | `(44, 29)` | `(15, 29)` | Radio #2 CSN | **`GPIO 41`** (Right Pin 4) |
| 5 (`SCK`) | `(43, 30)` | `(16, 30)` | Shared SPI2 SCK | `GPIO 12` (Left Pin 15) |
| 6 (`MOSI`) | `(44, 30)` | `(15, 30)` | Shared SPI2 MOSI | `GPIO 11` (Left Pin 14) |
| 7 (`MISO`) | `(43, 31)` | `(16, 31)` | Shared SPI2 MISO | `GPIO 13` (Left Pin 16) |
| 8 (`IRQ`) | `(44, 31)` | `(15, 31)` | Unused (`GPIO_NUM_NC`) | Leave NC |
| `C3` (100 uF) | `(41, 28)` / `(42, 28)` | `(18, 28)` / `(17, 28)` | `GND` (-) / `5V` (+) | Across adapter 5V/GND |
| `C4` (0.1 uF) | `(41, 29)` / `(42, 29)` | `(18, 29)` / `(17, 29)` | `GND` / `5V` | Across adapter 5V/GND |

---

### 4.3 u-blox NEO-6M GPS Module (Top-Left-Center Quiet Bay)

Placed in `(X_front = 22..34, Y = 1..10)` with the ceramic patch antenna facing upward away from high-power RF PAs. Standard GY-GPS6MV2 modules include an onboard 3.3V LDO, accepting `5V` on `VCC` and outputting `3.3V` CMOS NMEA sentences at `9600 bps` directly into `GPIO 18`. (For a bare 3.3V-only module without an onboard LDO, jumper `VCC` to the adjacent `3.3V` bus rail at `Y = 12` instead of `5V`.)

| Pin | `(X_front, Y)` | `(X_back, Y)` | Signal | ESP32-S3 Connection | Notes |
|---:|---|---|---|---|---|
| 1 | `(25, 9)` | `(34, 9)` | `VCC` | `5V` Upper Bus (`Y = 11`) | 5V input to GY-GPS6MV2 LDO |
| 2 | `(26, 9)` | `(33, 9)` | `GND` | `GND` Upper Bus (`Y = 13`) | Common Ground |
| 3 | `(27, 9)` | `(32, 9)` | `TX` (GPS Out) | **`GPIO 18`** (Left Pin 9) | `UART_NUM_1` RX @ 9600 bps; keeps UART0 (`43/44`) free |
| 4 | `(28, 9)` | `(31, 9)` | `RX` (GPS In) | `NC` | GhostESP `MicroNMEA` is RX-only |

---

### 4.4 Reserved Future Peripheral Bays & Power Distribution Rails

#### 2.8" SPI3 Touch Display (14-Pin Header, `X_front = 23..36, Y = 16`)
| Pin | `(X_front, Y)` | `(X_back, Y)` | Signal | Net | ESP32-S3 GPIO |
|---:|---|---|---|---|---|
| 1 | `(23, 16)` | `(36, 16)` | `VCC` | `3V3` | `3.3V` |
| 2 | `(24, 16)` | `(35, 16)` | `GND` | `GND` | `GND` |
| 3 | `(25, 16)` | `(34, 16)` | `TFT_CS` | `SPI3` | `GPIO 5` |
| 4 | `(26, 16)` | `(33, 16)` | `TFT_RST` | `SPI3` | `GPIO 7` |
| 5 | `(27, 16)` | `(32, 16)` | `TFT_DC` | `SPI3` | `GPIO 6` |
| 6 | `(28, 16)` | `(31, 16)` | `TFT_MOSI` | `SPI3` | `GPIO 15` |
| 7 | `(29, 16)` | `(30, 16)` | `TFT_SCK` | `SPI3` | `GPIO 16` |
| 8 | `(30, 16)` | `(29, 16)` | `LED (BL)` | `3V3` | `3.3V` (hardwired active) |
| 9 | `(31, 16)` | `(28, 16)` | `TFT_MISO` | `SYS` | `NC` (half-duplex write) |
| 10 | `(32, 16)` | `(27, 16)` | `T_CLK` | `SPI3` | `GPIO 16` |
| 11 | `(33, 16)` | `(26, 16)` | `T_CS` | `SPI3` | `GPIO 21` |
| 12 | `(34, 16)` | `(25, 16)` | `T_DIN` | `SPI3` | `GPIO 15` |
| 13 | `(35, 16)` | `(24, 16)` | `T_DO` | `SPI3` | `GPIO 39` |
| 14 | `(36, 16)` | `(23, 16)` | `T_IRQ` | `SPI3` | `GPIO 40` |

#### MicroSD 1-Bit SDMMC Header & 10k Pull-Ups (`Y = 19`)
| Pad | `(X_front, Y)` | `(X_back, Y)` | Signal | ESP32-S3 GPIO / Rail |
|---|---|---|---|---|
| 1 (`CLK`) | `(23, 19)` | `(36, 19)` | `SDMMC_CLK` | `GPIO 1` (Right Pin 1) |
| 2 (`CMD`) | `(24, 19)` | `(35, 19)` | `SDMMC_CMD` | `GPIO 2` (Right Pin 2) |
| 3 (`D0`) | `(25, 19)` | `(34, 19)` | `SDMMC_D0` | `GPIO 4` (Left Pin 1) |
| 4 (`CD`) | `(26, 19)` | `(33, 19)` | `SDMMC_CD` | `GPIO 47` (Right Pin 9) |
| 5 (`3V3`) | `(27, 19)` | `(32, 19)` | `3.3V` | `3.3V` |
| 6 (`GND`) | `(28, 19)` | `(31, 19)` | `GND` | `GND` |
| `R1` (10k PU) | `(31, 19)` to `(32, 19)` | `(28, 19)` to `(27, 19)` | `3V3` to `CMD` | `3.3V` to `GPIO 2` |
| `R2` (10k PU) | `(34, 19)` to `(35, 19)` | `(25, 19)` to `(24, 19)` | `3V3` to `D0` | `3.3V` to `GPIO 4` |

#### CC1101 SubGHz Bay (`2x4` Header, `X_front = 43..44, Y = 18..21`)
| Pin | `(X_front, Y)` | `(X_back, Y)` | Signal | ESP32-S3 GPIO / Rail |
|---:|---|---|---|---|
| 1 | `(43, 18)` | `(16, 18)` | `GND` | `GND` |
| 2 | `(44, 18)` | `(15, 18)` | `VCC` | `3.3V` (CC1101 is 3.3V only) |
| 3 | `(43, 19)` | `(16, 19)` | `GDO0` | `GPIO 47` (or `GPIO 1/2` if SD uses SPI3) |
| 4 | `(44, 19)` | `(15, 19)` | `CSN` | `GPIO 17` (Left Pin 8) |
| 5 | `(43, 20)` | `(16, 20)` | `SCK` | `GPIO 12` (Shared SPI2) |
| 6 | `(44, 20)` | `(15, 20)` | `MOSI` | `GPIO 11` (Shared SPI2) |
| 7 | `(43, 21)` | `(16, 21)` | `MISO` | `GPIO 13` (Shared SPI2) |
| 8 | `(44, 21)` | `(15, 21)` | `GDO2` | `NC` |

#### NFC I2C0 Bay + 4.7k Pull-Ups (`X_front = 23..27, Y = 23 & 25`)
| Pad | `(X_front, Y)` | `(X_back, Y)` | Signal | ESP32-S3 GPIO / Rail |
|---|---|---|---|---|
| 1 (`3V3`) | `(23, 23)` | `(36, 23)` | `3.3V` | `3.3V` |
| 2 (`GND`) | `(24, 23)` | `(35, 23)` | `GND` | `GND` |
| 3 (`SDA`) | `(25, 23)` | `(34, 23)` | `I2C0_SDA` | `GPIO 8` (Left Pin 10) |
| 4 (`SCL`) | `(26, 23)` | `(33, 23)` | `I2C0_SCL` | `GPIO 9` (Left Pin 12) |
| 5 (`IRQ`) | `(27, 23)` | `(32, 23)` | `NFC_IRQ` | `GPIO 3` (Left Pin 11, optional) |
| `PU_3V` | `(23, 25)` | `(36, 25)` | `3.3V` | Common node for 4.7k pull-ups |
| `PU_SDA` | `(25, 25)` | `(34, 25)` | `GPIO 8` | 4.7k resistor to `(23, 25)` |
| `PU_SCL` | `(26, 25)` | `(33, 25)` | `GPIO 9` | 4.7k resistor to `(23, 25)` |

#### IR TX / RX Bay (`X_front = 33..37, Y = 23 & 25`)
| Pad | `(X_front, Y)` | `(X_back, Y)` | Signal | ESP32-S3 GPIO / Rail |
|---|---|---|---|---|
| `IR_RX_SIG` | `(33, 23)` | `(26, 23)` | TSOP38238 Out | `GPIO 46` (Left Pin 19, input-only) |
| `IR_RX_GND` | `(34, 23)` | `(25, 23)` | `GND` | `GND` |
| `IR_RX_3V3` | `(35, 23)` | `(24, 23)` | `3.3V` | `3.3V` |
| `IR_TX_GATE` | `(33, 25)` | `(26, 25)` | N-MOSFET Gate | `GPIO 17` (or `GPIO 1` if SD uses SPI3) |
| `IR_TX_5V` | `(34, 25)` | `(25, 25)` | IR LED Anode (`5V`) | `5V` (via current-limiting resistor) |
| `IR_TX_GND` | `(35, 25)` | `(24, 25)` | `GND` | `GND` |
| `FET_SRC` | `(37, 25)` | `(22, 25)` | MOSFET Source | `GND` |

#### 5-Button / TCA9535 I2C0 Bay (`X_front = 23..36, Y = 29..31`)
| Pad | `(X_front, Y)` | `(X_back, Y)` | Signal | ESP32-S3 GPIO / Rail |
|---|---|---|---|---|
| `3V3` | `(23, 29)` | `(36, 29)` | `3.3V` | `3.3V` |
| `GND` | `(24, 29)` | `(35, 29)` | `GND` | `GND` |
| `SDA` | `(25, 29)` | `(34, 29)` | `I2C0_SDA` | `GPIO 8` (shared I2C0) |
| `SCL` | `(26, 29)` | `(33, 29)` | `I2C0_SCL` | `GPIO 9` (shared I2C0) |
| Tactile `L / U / OK / D / R` | `(30,30), (33,29), (33,30), (33,31), (36,30)` | `(29,30), (26,29), (26,30), (26,31), (23,30)` | D-Pad Switches | Wire to TCA9535 P00..P04 + `GND` |

#### Power Distribution Rail Tap Pads (`PWR_RAIL_TOP` & `PWR_RAIL_BOT`)
- **Top Rail (`Y = 11..13`):** Tap pads at `X_front in {22, 24, 37, 39}` (`X_back in {37, 35, 22, 20}`): `Y=11` is `5V`, `Y=12` is `3.3V`, `Y=13` is `GND`. Mount a `470 uF` electrolytic + `0.1 uF` ceramic bulk capacitor across `5V/GND` here.
- **Bottom Rail (`Y = 33..35`):** Tap pads at `X_front in {22, 24, 37, 39}` (`X_back in {37, 35, 22, 20}`): `Y=33` is `5V`, `Y=34` is `3.3V`, `Y=35` is `GND`.

---

## 5. Back-Side Color-Coded Point-to-Point Wiring Guide

Use 30 AWG Kynar (wire-wrap) or 26 AWG silicone insulated wire on the mirrored back side (`X_back = 59 - X_front`). Keep power and ground buses thicker (22 to 24 AWG solid bare copper or insulated bus wire).

| Net | Wire Color | Back-Side Routing Summary (`X_back, Y`) |
|---|---|---|
| `5V` | **Red** | From ESP32 `5V` `(53, 29)` to `(39, 29) -> (39, 11) -> (20, 11)` upper rail; branch `(34, 9) -> (34, 11)` to GPS VCC; branch `(20, 11) -> (19, 11) -> (19, 5) -> (15, 5) -> (15, 6)` to NRF24 #1 VCC with cap tap `(17, 5) -> (17, 6) -> (17, 7)`; branch `(39, 29) -> (39, 33) -> (19, 33) -> (19, 27) -> (15, 27) -> (15, 28)` to NRF24 #2 VCC with cap tap `(17, 27) -> (17, 28) -> (17, 29)`; dashed IR TX branch `(25, 25) -> (25, 33)`. |
| `3V3` | **Orange** | From ESP32 Right `3V3` `(42, 22) -> (39, 22) -> (39, 12) -> (20, 12)` upper rail and ESP32 Left `3V3` `(53, 10) -> (54, 10) -> (54, 31) -> (39, 31) -> (39, 34) -> (20, 34)` lower rail (spine `(39, 22) -> (39, 31)`); tap `(36, 16) -> (36, 12)` and `(29, 16) -> (29, 12)` for TFT `VCC`/`LED`; route `(32, 19) -> (32, 21) -> (39, 21)`; dashed NFC/TCA9535 `(36, 23) -> (36, 34)`; dashed CC1101 `(20, 12) -> (19, 12) -> (19, 17) -> (15, 17) -> (15, 18)`. |
| `GND` | **Slate / Black** | Star bus from ESP32 `GND` `(53, 28) -> (40, 28) -> (40, 30) -> (38, 30) -> (38, 13) -> (20, 13)` (routing around `5V` `(53, 29)`), `(53, 30) -> (40, 30)`, and `(42, 23) -> (42, 24) -> (38, 24)`; tap `(33, 9) -> (33, 13)` (GPS GND), `(20, 13) -> (18, 13) -> (18, 4) -> (16, 4) -> (16, 6)` (NRF24 #1 GND + `C1-/C2-`), `(38, 30) -> (38, 35) -> (18, 35) -> (18, 26) -> (16, 26) -> (16, 28)` (NRF24 #2 GND + `C3-/C4-`), and dashed `(18, 13) -> (18, 18) -> (16, 18)` (CC1101 GND). |
| `SPI2` | **Cyan** | `MOSI=IO11` `(53, 22) -> (55, 22) -> (55, 3) -> (12, 3) -> (12, 30) -> (15, 30)` with taps `(12, 8) -> (15, 8)` (NRF24 #1 `6:MOSI`) and `(12, 20) -> (15, 20)` (CC1101 `6:MOSI`); `SCK=IO12` `(53, 23) -> (56, 23) -> (56, 4) -> (54, 4) -> (54, 2) -> (13, 2) -> (13, 32) -> (17, 32) -> (17, 30) -> (16, 30)` with taps `(13, 10) -> (17, 10) -> (17, 8) -> (16, 8)` (NRF24 #1 `5:SCK`) and `(13, 22) -> (17, 22) -> (17, 20) -> (16, 20)` (CC1101 `5:SCK`); `MISO=IO13` `(53, 24) -> (57, 24) -> (57, 5) -> (53, 5) -> (53, 1) -> (14, 1) -> (14, 33) -> (16, 33) -> (16, 31)` with taps `(14, 11) -> (16, 11) -> (16, 9)` (NRF24 #1 `7:MISO`) and `(14, 23) -> (16, 23) -> (16, 21)` (CC1101 `7:MISO`). |
| `SPI3` | **Purple** | Route Display `CS=IO5 (53, 11)`, `DC=IO6 (53, 12)`, `RST=IO7 (53, 13)`, `MOSI=IO15 (53, 14)`, `SCK=IO16 (53, 15)` below `Y = 30.5..32.5`, up `X_back = 39.2..40.8`, and across `Y = 17.0..18.2` to `(34, 16)`, `(32, 16)`, `(33, 16)`, `(25, 16)`+`(31, 16)`, and `(27, 16)`+`(30, 16)`; route Touch `T_IRQ=IO40 (42, 13) -> (40, 13) -> (40, 14) -> (23, 14) -> (23, 16)`, `T_DO=IO39 (42, 14) -> (41, 14) -> (41, 15) -> (24, 15) -> (24, 16)`, and `T_CS=IO21 (42, 16) -> (41, 16) -> (41, 15.5) -> (26, 15.5) -> (26, 16)` (`(26..23, 16)`), keeping `(42, 15)` clear. |
| `SDMMC` | **Blue** | Route `CLK=IO1 (42, 9) -> (41, 9) -> (41, 19) -> (36, 19)`, `CMD=IO2 (42, 10) -> (41.4, 10) -> (41.4, 20) -> (35, 20) -> (35, 19)`, `D0=IO4 (53, 9) -> (54, 9) -> (54, 3.5) -> (37.5, 3.5) -> (37.5, 20.5) -> (34, 20.5) -> (34, 19)`, and `CD=IO47 (42, 17) -> (41.2, 17) -> (41.2, 18.6) -> (33, 18.6) -> (33, 19)` without crossing adjacent SDMMC or I2C0 pads. |
| `I2C0` | **Green** | Route `SDA=IO8 (53, 18) -> (47, 18) -> (47, 27) -> (34, 27)` into the vertical NFC/TCA9535 `SDA` bus `(34, 23) -> (34, 29)`, and `SCL=IO9 (53, 20) -> (46, 20) -> (46, 29.5) -> (33, 29.5) -> (33, 23)` (clear of `UART0/BOOT0` and NFC `3V3/GND`). |
| `GPS` | **Gold** | Route `NEO-6M TX -> IO18` from `(53, 17) -> (45, 17) -> (45, 26) -> (38.5, 26) -> (38.5, 8) -> (32, 8) -> (32, 9)` (clear of `SD_CD` `(42, 17)`). Leave `RX (31, 9)` unconnected. |
| `CTRL` | **Magenta** | `RF1_CS=IO10` `(53, 21) -> (44, 21) -> (44, 25.5) -> (18.5, 25.5) -> (18.5, 14.5) -> (13.8, 14.5) -> (13.8, 7) -> (15, 7)`; `RF1_CE=IO14` `(53, 25) -> (43, 25) -> (43, 26.5) -> (19.5, 26.5) -> (19.5, 7.5) -> (16, 7.5) -> (16, 7)`; `RF2_CE=IO42` `(42, 11) -> (39.5, 11) -> (39.5, 14.2) -> (20.5, 14.2) -> (20.5, 29.5) -> (16, 29.5) -> (16, 29)`; `RF2_CS=IO41` `(42, 12) -> (40, 12) -> (40, 14.6) -> (21, 14.6) -> (21, 27.5) -> (13.8, 27.5) -> (13.8, 29) -> (15, 29)`. |

---

## 6. Critical Hardware Safety Warnings

### WARNING 1: GPIO 38 (Octal PSRAM) - DO NOT SOLDER
- **Location:** ESP32-S3 Right Header Pin 7 at Front `(17, 15)` / Back `(42, 15)`.
- **Reason:** The 7Semi ESP32-S3-WROOM-1-N16R8 uses an 8 MB Octal PSRAM die (`AP_3v3` @ 80 MHz DDR) wired internally to GPIO 33 through GPIO 38. GPIO 38 is exposed on the module header.
- **Action:** **Leave `(17, 15)` / `(42, 15)` completely unsoldered** (or clip/remove Pin 7 on the female receptacle, or do not populate a socket pin at `(17, 15)`). Any external wire, pull-up, or solder bridge on GPIO 38 causes immediate `Guru Meditation` CPU panics.

### WARNING 2: NRF24 Mandatory 5V Adapter Power & Decoupling
- Power both NRF24L01+PA+LNA modules strictly through their **5V AMS1117 socket adapters** fed from `5V (VIN)`. Do **not** feed the PA+LNA modules directly from the ESP32-S3 onboard 3.3V regulator.
- Solder the `100 uF` electrolytic (watch polarity: `-` to `GND`, `+` to `5V`) and `0.1 uF` ceramic capacitors immediately adjacent to each adapter (`X_front = 41..42`).

### WARNING 3: Console UART0 Isolation (`GPIO 43 / 44`)
- Keep `GPIO 43 (Right Pin 10)` and `GPIO 44 (Right Pin 11)` completely clear of external peripherals. They carry UART0 serial console traffic. Wire the NEO-6M GPS `TX` exclusively to **`GPIO 18` (Left Pin 9)**.

---

## 7. RF Antenna Clearances

1. **ESP32-S3 PCB Antenna <-> NRF24 #1:** Horizontal span from `X_front = 15` to `X_front = 41` equals `26 * 2.54 mm = 66.0 mm` edge-to-edge (`68.6 mm` to adapter header), exceeding the `35 mm` minimum requirement. Keep `(8..15, 4..8)` free of copper wires and metal parts.
2. **NRF24 #1 <-> NRF24 #2 Separation:** Vertical bay edge spacing from `Y = 13` to `Y = 26` equals `13 * 2.54 mm = 33.0 mm` (`>= 30 mm` minimum), with the reserved CC1101 bay centered between them (`Y = 16..23`).
3. **SMA & Patch Orientation:** Point both NRF24 SMA connectors off the right board edge (`X > 57`) at `Y = 8` and `Y = 30`. Keep the NEO-6M ceramic patch antenna centered in the quiet top bay `(24..32, 1.8..6.8)`, clear of the high-power 2.4 GHz PAs.

---

## 8. Recommended Soldering Sequence

1. **Mechanical Prep:** Drill the four 3.2 mm M3 mounting holes at `(1, 1)`, `(58, 1)`, `(1, 38)`, and `(58, 38)` and install M3 nylon standoffs.
2. **Power Rails & Bulk Caps:** Solder the upper `(22..39, 11..13)` and lower `(22..39, 33..35)` `5V`, `3.3V`, and `GND` bus rails plus the `470 uF` / `0.1 uF` bulk capacitors.
3. **Socket Headers (No Active Boards Installed):**
   - Solder the 22-pin Left Header `(6, 9..30)` and 16-pin Right Header `(17, 9..24)` for the 7Semi ESP32-S3 (**omit or clip Pin 7 / GPIO 38 at `(17, 15)`**).
   - Solder the two 2x4 headers for NRF24 #1 `(43..44, 6..9)` and NRF24 #2 `(43..44, 28..31)` plus their adjacent `100 uF` + `0.1 uF` decoupling capacitors `(41..42)`.
   - Solder the 4-pin NEO-6M GPS header `(25..28, 9)`.
   - Optionally populate the reserved 2.8" Display/SDMMC, CC1101, NFC, IR, and TCA9535 female headers.
4. **Point-to-Point Back Wiring:** Solder wires in order: `GND` star bus (silver/black), `5V` bus (red), `3.3V` bus (orange), `SPI2` (cyan), `GPS TX->18` (gold), and `CS/CE` control lines (magenta).
5. **Pre-Power Continuity Check (Mandatory Before Inserting Boards):**
   - Verify **open circuit** (`> 10 kOhm`) between `5V` and `GND`, `3.3V` and `GND`, and `5V` and `3.3V`.
   - Verify **zero continuity** from `GPIO 38` `(17, 15)` to any adjacent pin or rail.
   - Verify `SPI2` continuity (`11, 12, 13`) to both NRF24 sockets and confirm `CSN1 (10)` and `CSN2 (41)` do not short to `GND` or each other.
6. **Bench Smoke Test:** Plug in the ESP32-S3 USB-C cable (without NRF24 modules inserted) and confirm `5.0V` and `3.3V` at the headers. Power off, insert NRF24 #1, NRF24 #2, and NEO-6M GPS, then run `selftest`, `nrf24lab diag`, and `gpspin` over serial.
