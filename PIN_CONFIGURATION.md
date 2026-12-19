# Exhaustive Pin Configuration & Hardware Allocation Specification
## GhostESP God Mode V2: 7Semi ESP32-S3-WROOM-1-N16R8 Authority

**Document Version:** 3.0.0  
**Status:** Approved Pinout Authority  
**Target Platform:** 7Semi ESP32-S3-WROOM-1-N16R8 (Dual USB-C, 16 MB DIO Flash, 8 MB Octal PSRAM `AP_3v3`)  
**Cross-References:** `include/hardware/board_config.h`, `sdkconfig`, `scripts/generate_pcb_layout.py`, [docs/PCB_6X4_LAYOUT_GUIDE.md](docs/PCB_6X4_LAYOUT_GUIDE.md)

---

## 1. Executive Summary

This specification defines the conflict-free GPIO allocation and bus partition for the **7Semi ESP32-S3-WROOM-1-N16R8** running **GhostESP God Mode V2**. Every physical GPIO (GPIO 0 through GPIO 48) is assigned across active subsystems (`SPI2` Dual NRF24L01+PA+LNA, `UART1` u-blox NEO-6M GPS, `UART0` Console, `I2C0`, `RGB`) and verified future peripherals (2.8" `SPI3` ST7789 + XPT2046 Touch Display, 1-bit `SDMMC` MicroSD, `CC1101` SubGHz, `NFC` I2C0, `IR` TX/RX, and 5-button `TCA9535` I2C0).

```text
               7Semi ESP32-S3 PHYSICAL PINOUT & BUS PARTITION
                              +---------------+
          SDMMC D0 (IO4)     -| 1          22 |- GND
          3.3V Logic Rail    -| 2          21 |- 5V (VIN: NRF24 #1/#2 + GPS)
          TFT CS (IO5)       -| 3          20 |- GND
          TFT DC (IO6)       -| 4          19 |- Future IR RX (IO46, Input-Only)
          TFT RST (IO7)      -| 5          18 |- Strapping VDD_SPI (IO45)
          SPI3 MOSI (IO15)   -| 6          17 |- NRF24 #1 CE (IO14)
          SPI3 SCK (IO16)    -| 7          16 |- Shared SPI2 MISO (IO13)
          CC1101 CSN (IO17)  -| 8          15 |- Shared SPI2 SCK (IO12)
          GPS UART1 RX (IO18)-| 9          14 |- Shared SPI2 MOSI (IO11)
          I2C0 SDA (IO8)     -| 10         13 |- NRF24 #1 CSN (IO10)
          NFC IRQ / Strap(3) -| 11         12 |- I2C0 SCL (IO9)
                              +---------------+
                                LEFT HEADER

                              +---------------+
          SDMMC CLK (IO1)    -| 1          16 |- GND
          SDMMC CMD (IO2)    -| 2          15 |- GND
          NRF24 #2 CE (IO42) -| 3          14 |- 3.3V Logic Rail
          NRF24 #2 CSN (IO41)-| 4          13 |- Onboard WS2812B RGB (IO48)
          Touch IRQ (IO40)   -| 5          12 |- BOOT Button (IO0)
          Touch MISO (IO39)  -| 6          11 |- Console UART0 RX (IO44)
          FORBIDDEN PSRAM(38)-| 7          10 |- Console UART0 TX (IO43)
          Touch CS (IO21)    -| 8           9 |- SDMMC CD / CC1101 GDO0 (IO47)
                              +---------------+
                                RIGHT HEADER
```

---

## 2. Exhaustive GPIO Allocation Matrix (GPIO 0 to GPIO 48)

| GPIO | Physical Header Location | Assigned Function | Direction | Constraints / Notes | State |
|---:|---|---|---|---|---|
| **0** | Right Pin 12 / BOOT Button | BOOT Mode / Strapping | Input | High = SPI boot; Low = ROM download. | System Locked |
| **1** | Right Pin 1 | SD Card `SDMMC CLK` (`CONFIG_SD_MMC_CLK=1`) | Output | Free if MicroSD shares `SPI3` (frees IO1 for IR TX). | Reserved (SD) |
| **2** | Right Pin 2 | SD Card `SDMMC CMD` (`CONFIG_SD_MMC_CMD=2`) | Bi-dir | Requires 10 kOhm pull-up to 3.3V in SDMMC mode. | Reserved (SD) |
| **3** | Left Pin 11 | Future NFC IRQ / JTAG Strapping | Input | Avoid pulling low at boot; safe for active-high/OD IRQ. | Reserved (NFC) |
| **4** | Left Pin 1 | SD Card `SDMMC D0` (`CONFIG_SD_MMC_D0=4`) / Shared SPI3 CS | Bi-dir / Out | Requires 10 kOhm pull-up to 3.3V in SDMMC mode. | Reserved (SD) |
| **5** | Left Pin 3 | 2.8" ST7789 Display CS (`CONFIG_LV_DISP_SPI_CS=5`) | Output | Dedicated `SPI3_HOST` TFT chip select (Active Low). | Reserved (Display) |
| **6** | Left Pin 4 | 2.8" ST7789 Display DC (`CONFIG_LV_DISP_PIN_DC=6`) | Output | Dedicated `SPI3_HOST` Data/Command line. | Reserved (Display) |
| **7** | Left Pin 5 | 2.8" ST7789 Display RST (`CONFIG_LV_DISP_PIN_RST=7`) | Output | Dedicated `SPI3_HOST` hardware reset (Active Low). | Reserved (Display) |
| **8** | Left Pin 10 | Primary `I2C0` SDA (`BOARD_PIN_I2C_SDA=8`) | Bi-dir (OD) | Shared bus (4.7 kOhm pull-up): NFC, TCA9535, RTC. | Dedicated (I2C0) |
| **9** | Left Pin 12 | Primary `I2C0` SCL (`BOARD_PIN_I2C_SCL=9`) | Output (OD) | Shared bus (4.7 kOhm pull-up) @ 400 kHz. | Dedicated (I2C0) |
| **10** | Left Pin 13 | NRF24 #1 CSN (`CONFIG_NRF24_CSN_PIN=10`) | Output | Active-low `SPI2_HOST` CSN; driven HIGH when idle. | Dedicated (NRF24 #1) |
| **11** | Left Pin 14 | Shared `SPI2` MOSI (`CONFIG_NRF24_SPI_MOSI_PIN=11`) | Output | Shared RF bus: NRF24 #1 + NRF24 #2 + future CC1101. | Shared RF (`SPI2`) |
| **12** | Left Pin 15 | Shared `SPI2` SCK (`CONFIG_NRF24_SPI_SCK_PIN=12`) | Output | Shared RF bus @ 8 MHz. | Shared RF (`SPI2`) |
| **13** | Left Pin 16 | Shared `SPI2` MISO (`CONFIG_NRF24_SPI_MISO_PIN=13`) | Input | Shared RF bus: NRF24 #1 + NRF24 #2 + future CC1101. | Shared RF (`SPI2`) |
| **14** | Left Pin 17 | NRF24 #1 CE (`CONFIG_NRF24_CE_PIN=14`) | Output | RX/TX dwell enable for Radio #1; driven LOW when idle. | Dedicated (NRF24 #1) |
| **15** | Left Pin 6 | Shared `SPI3` MOSI (`CONFIG_LV_DISP_SPI_MOSI=15`) | Output | Shared by ST7789 TFT + XPT2046 Touch (+ optional SD). | Reserved (`SPI3`) |
| **16** | Left Pin 7 | Shared `SPI3` SCK (`CONFIG_LV_DISP_SPI_CLK=16`) | Output | Shared by ST7789 TFT + XPT2046 Touch (+ optional SD). | Reserved (`SPI3`) |
| **17** | Left Pin 8 | UART2 TX / Future CC1101 CSN / Optional IR TX | Output | Multi-purpose expansion output; available for CC1101 CSN. | Reserved (CC1101/Aux) |
| **18** | **Left Pin 9** | **u-blox NEO-6M GPS RX (`CONFIG_GPS_UART_RX_PIN=18`)** | **Input** | **`UART_NUM_1` RX @ 9600 bps; keeps UART0 (`43/44`) free.** | **Dedicated (GPS RX)** |
| **19** | Onboard USB-C OTG | Native USB D- (`BOARD_PIN_USB_DM=19`) | Bi-dir | USB-Serial-JTAG & TinyUSB PHY. Never reassign. | Silicon Locked |
| **20** | Onboard USB-C OTG | Native USB D+ (`BOARD_PIN_USB_DP=20`) | Bi-dir | USB-Serial-JTAG & TinyUSB PHY. Never reassign. | Silicon Locked |
| **21** | Right Pin 8 | XPT2046 Touch CS (`CONFIG_LV_TOUCH_SPI_CS=21`) | Output | Configured in `sdkconfig` on `SPI3_HOST`. | Reserved (Touch) |
| **22 to 25** | Unrouted | Not bonded on QFN56 | N/A | Does not exist physically on ESP32-S3-WROOM-1. | Unbonded |
| **26** | Internal | PSRAM CS (`CONFIG_DEFAULT_PSRAM_CS_IO`) | N/A | Internal memory control only. | Silicon Locked |
| **27 to 32** | Internal Flash | 16 MB SPI Flash (`DIO @ 80 MHz`) | Bi-dir | Internal XIP Flash bus (`CLK=30`). | Silicon Locked |
| **33 to 37** | Internal PSRAM | 8 MB Octal PSRAM (`AP_3v3`) | Bi-dir | High-speed 80 MHz DDR Octal PSRAM bus. | Strictly Forbidden |
| **38** | **Right Pin 7** | **Octal PSRAM Bus Tap** | **Bi-dir** | **STRICTLY FORBIDDEN: touching GPIO 38 panics CPU.** | **FORBIDDEN (PSRAM)** |
| **39** | Right Pin 6 | XPT2046 Touch MISO (`CONFIG_LV_TOUCH_SPI_MISO=39`) | Input | Configured in `sdkconfig` on `SPI3_HOST`. | Reserved (Touch) |
| **40** | Right Pin 5 | XPT2046 Touch IRQ (`CONFIG_LV_TOUCH_PIN_IRQ=40`) | Input | Configured in `sdkconfig` for touch pressure detect. | Reserved (Touch) |
| **41** | **Right Pin 4** | **NRF24 #2 CSN (`CONFIG_NRF24_2_CSN_PIN=41`)** | **Output** | **Dedicated `SPI2_HOST` CSN for Radio #2; pulled HIGH idle.** | **Dedicated (NRF24 #2)** |
| **42** | **Right Pin 3** | **NRF24 #2 CE (`CONFIG_NRF24_2_CE_PIN=42`)** | **Output** | **Dedicated CE for Radio #2; driven LOW idle.** | **Dedicated (NRF24 #2)** |
| **43** | Right Pin 10 / USB-UART | Console UART0 TX | Output | Hardware serial console TX (`USB-UART` bridge). | Dedicated (UART0) |
| **44** | Right Pin 11 / USB-UART | Console UART0 RX | Input | Hardware serial console RX (NEVER wire GPS here). | Dedicated (UART0) |
| **45** | Left Pin 18 | Strapping (`VDD_SPI`) | Input | Must stay HIGH at boot; never attach pull-down loads. | Caution / Strapping |
| **46** | Left Pin 19 | Input-Only Silicon / Future IR RX | Input Only | No output driver on silicon; ideal for TSOP38238 IR RX. | Reserved (IR RX) |
| **47** | Right Pin 9 | SDMMC CD / Shared SPI3 MISO / Future CC1101 GDO0 | Bi-dir / In | Optional SD Card Detect or CC1101 GDO0. | Reserved (SD/CC1101) |
| **48** | Onboard NeoPixel | WS2812B RGB Data (`CONFIG_LED_DATA_PIN=48`) | Output | Driven by RMT peripheral @ 800 kHz. | Dedicated (RGB) |

---

## 3. Active Peripheral Wiring & Bus Isolation

### 3.1 Dual-NRF24L01+PA+LNA on Shared `SPI2_HOST`

Dual-radio mode is enabled by default in the 7Semi configuration. Disable `CONFIG_HAS_NRF24_2` on single-radio boards or when GPIO 41/42 are used by other hardware. Both radios share the `SPI2_HOST` data/clock lines (`MOSI=11`, `SCK=12`, `MISO=13`; default 8 MHz) under `nrf24_lab_bus_lock()` mutex protection, with independent, software-driven `CSN` lines and dedicated `CE` pins. Both modules **must** be powered via 5V AMS1117 socket adapters fed from `5V (VIN)` with `100 uF` + `0.1 uF` decoupling capacitors.

| Adapter Pin | Signal | NRF24 #1 (GPIO / Header) | NRF24 #2 (GPIO / Header) | Notes |
|---:|---|---|---|---|
| 1 | `GND` | `GND` (Left 20/22) | `GND` (Left 20/22 or Right 15/16) | Common Ground |
| 2 | `VCC (5V)` | `5V (VIN)` (Left 21) | `5V (VIN)` (Left 21) | Mandatory 5V adapter input; add 100 uF + 0.1 uF caps |
| 3 | `CE` | `GPIO 14` (Left 17) | **`GPIO 42`** (Right 3) | `CONFIG_NRF24_CE_PIN=14`, `CONFIG_NRF24_2_CE_PIN=42` |
| 4 | `CSN` | `GPIO 10` (Left 13) | **`GPIO 41`** (Right 4) | `CONFIG_NRF24_CSN_PIN=10`, `CONFIG_NRF24_2_CSN_PIN=41` |
| 5 | `SCK` | `GPIO 12` (Left 15) | `GPIO 12` (Left 15) | Shared `SPI2_HOST` SCK |
| 6 | `MOSI` | `GPIO 11` (Left 14) | `GPIO 11` (Left 14) | Shared `SPI2_HOST` MOSI |
| 7 | `MISO` | `GPIO 13` (Left 16) | `GPIO 13` (Left 16) | Shared `SPI2_HOST` MISO |
| 8 | `IRQ` | `NC` | `NC` | Unused (`GPIO_NUM_NC`); polled over SPI |

### 3.2 u-blox NEO-6M GPS Integration (`GPIO 18`)

Previous `sdkconfig` defaults set `CONFIG_GPS_UART_RX_PIN=44`, colliding with Console UART0 RX (`GPIO 44`). GhostESP moves GPS RX to **`GPIO 18`** (`CONFIG_GPS_UART_RX_PIN=18`, `CONFIG_GPS_UART_BAUD_RATE=9600`, `CONFIG_HAS_GPS=y`), keeping Console UART0 (`43/44`) completely isolated. When no GPS module is connected, `selftest` reports `HW REQUIRED` without failing boot or blocking peripherals.

| NEO-6M Pin | Signal | ESP32-S3 Pin / Rail | 7Semi Header | Notes |
|---:|---|---|---|---|
| 1 | `VCC` | `5V (VIN)` (or `3.3V` for bare module) | Left Pin 21 (`5V`) | Standard GY-GPS6MV2 uses an onboard 3.3V LDO (`3.3V` to `5V` VIN, `3.3V` CMOS TX) |
| 2 | `GND` | `GND` | Left Pin 20/22 | Common Ground |
| 3 | `TX` (GPS Out) | **`GPIO 18`** (`BOARD_PIN_GPS_RX`) | **Left Pin 9** | `UART_NUM_1` RX @ 9600 bps NMEA (3.3V logic, no level shifter required) |
| 4 | `RX` (GPS In) | `NC` | Unconnected | `MicroNMEA.c` is RX-only (`UART_PIN_NO_CHANGE` TX) |

### 3.3 Dual-SPI Bus Separation (`SPI2_HOST` vs `SPI3_HOST`)

- **`SPI2_HOST` (FSPI, 8 MHz):** Dedicated exclusively to RF transceivers (`NRF24 #1`, `NRF24 #2`, and future `CC1101`).
- **`SPI3_HOST` (HSPI, 20 MHz):** Dedicated exclusively to the 2.8" `ST7789` TFT (`240x320`) and `XPT2046` Touch controller (`5, 6, 7, 15, 16, 21, 39, 40`).
- **Isolation Benefit:** High-speed display frame flushes and RF 126-channel sweeps execute on separate hardware SPI controllers and DMA channels with zero bus contention.

---

## 4. Silicon Restriction & Safety Matrix

| Restriction Category | Affected GPIOs | Hardware Cause | Permitted Usage | Forbidden Usage |
|---|---|---|---|---|
| **Octal PSRAM Bus** | **GPIO 33 to 38** | 80 MHz DDR Octal PSRAM (`AP_3v3`) | Internal PSRAM only. | Any external wire, pull-up, or solder joint (especially **GPIO 38**, Right Pin 7). |
| **Native USB PHY** | **GPIO 19 (D-), 20 (D+)** | Internal USB-OTG differential pair | USB CDC, BadUSB HID, USB-JTAG. | GPIO, I2C, SPI, or UART reassignment. |
| **Console UART0** | **GPIO 43 (TX), 44 (RX)** | USB-UART serial bridge | Firmware flashing and serial CLI. | Wiring GPS or auxiliary UART devices. |
| **Internal SPI Flash** | **GPIO 27 to 32** | 16 MB DIO NOR Flash die | Internal XIP code/data execution. | External connections or GPIO configuration. |
| **Input-Only Silicon** | **GPIO 46** | Lacks output driver transistors | Digital input (e.g., TSOP38238 IR RX). | Configuring as `GPIO_MODE_OUTPUT`. |
| **Strapping Pins** | **GPIO 0, 3, 45, 46** | Sampled at boot by ROM | Normal I/O after boot completes. | Pulling `GPIO 0` LOW (forces download mode) or `GPIO 45` LOW (selects 1.8V flash) at reset. |

---

## 5. Future Peripheral Budget (Verified Conflict-Free)

| Subsystem | Interface | Assigned GPIOs | Notes / Pull-Ups |
|---|---|---|---|
| **2.8" Touch Display** | `SPI3_HOST` | `CS=5, DC=6, RST=7, MOSI=15, SCK=16, T_CS=21, T_DO=39, T_IRQ=40` | Matches `sdkconfig` `ST7789` + `XPT2046`. |
| **MicroSD Slot (Primary)** | 1-bit `SDMMC` | `CLK=1, CMD=2, D0=4`, optional `CD=47` | `CONFIG_USING_MMC_1_BIT=y`; add 10 kOhm pull-ups to 3.3V on `CMD` and `D0`. |
| **MicroSD Slot (Alt Shared)** | Shared `SPI3` | `CS=4, MISO=47, MOSI=15, SCK=16` | Frees `GPIO 1` and `GPIO 2` for IR TX or extra GPIO. |
| **CC1101 SubGHz** | Shared `SPI2` | `MOSI=11, SCK=12, MISO=13, CSN=17, GDO0=47` (or `1/2` if SD shares `SPI3`) | 3.3V power only. |
| **NFC (PN532 / ST25R3916)** | `I2C0` | `SDA=8, SCL=9`, optional `IRQ=3` | Add 4.7 kOhm pull-ups to 3.3V on `SDA` and `SCL`. |
| **IR TX / RX** | GPIO / RMT | `IR_RX=46` (input-only), `IR_TX=1` (if SD uses `SPI3`) or `17` | Drive IR TX LED via an N-MOSFET on `5V`. |
| **5 Navigation Buttons** | `I2C0` (`TCA9535`) | `SDA=8, SCL=9` | Uses 0 extra ESP32 GPIOs alongside XPT2046 touch. |

---

## 6. Master 6x4 Dotted PCB Layout

For exact `60 x 40` (`2.54 mm`) Front and horizontally mirrored Back (`X_back = 59 - X_front`) coordinates, point-to-point wire color routing, decoupling capacitor placement, and soldering instructions, refer to [docs/PCB_6X4_LAYOUT_GUIDE.md](docs/PCB_6X4_LAYOUT_GUIDE.md) and the combined assembly sheet at `docs/images/pcb_6x4_combined_sheet.png`.
