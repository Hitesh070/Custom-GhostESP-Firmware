#!/usr/bin/env python3
"""Programmatic 6x4 inch (60x40 @ 2.54 mm) Dotted Perfboard Layout Generator.

Generates high-resolution Front (component side), Back (horizontally mirrored
solder & point-to-point bus wiring side), and Combined Reference Sheet PNGs for:
  - 7Semi ESP32-S3-WROOM-1-N16R8 (Left 22-pin + Right 16-pin headers, Dual USB-C)
  - Dual NRF24L01+PA+LNA + 5V AMS1117 Socket Adapters (Top-Right & Bottom-Right)
  - u-blox NEO-6M GPS (Top-Left-Center Quiet Bay, TX -> GPIO 18)
  - Reserved Future Bays: 2.8" SPI3 Touch Display + MicroSD (SDMMC),
    CC1101 SubGHz, NFC (PN532/ST25R3916 I2C0), IR TX/RX, 5-Button TCA9535 I2C0
  - 5V / 3.3V / GND power distribution rails + decoupling capacitors

Enforces programmatic bounding-box non-overlap checks and exact X_back = 59 - X_front
horizontal mirror symmetry before writing any output PNG.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import sys
from typing import Iterable

import matplotlib

matplotlib.use("Agg")
import matplotlib.patches as patches
from matplotlib.patches import FancyBboxPatch
import matplotlib.pyplot as plt
from PIL import Image


# =============================================================================
# 1. PHYSICAL BOARD & GRID CONSTANTS (6.0 in x 4.0 in @ 2.54 mm pitch)
# =============================================================================
COLS = 60  # X = 0 .. 59 (6.0 in = 152.4 mm)
ROWS = 40  # Y = 0 .. 39 (4.0 in = 101.6 mm)
PITCH_MM = 2.54

ROOT_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT_DIR / "docs" / "images"
FRONT_PNG = OUT_DIR / "pcb_6x4_front_layout.png"
BACK_PNG = OUT_DIR / "pcb_6x4_back_wiring.png"
COMBINED_PNG = OUT_DIR / "pcb_6x4_combined_sheet.png"


# =============================================================================
# 2. COLOR PALETTE (HIGH-CONTRAST DARK FR4 PERFBOARD + COLOR-CODED NETS)
# =============================================================================
BG_FIG = "#0B111E"
BG_BOARD = "#0F241D"       # Classic deep emerald-slate perfboard
BG_BOARD_BACK = "#101E28"  # Distinct solder-side slate-teal FR4
PAD_GOLD = "#D4A74A"
HOLE_DARK = "#070C10"
GRID_DOT = "#27473A"
GRID_DOT_BACK = "#263B4D"
SILK_WHITE = "#F1F5F9"
SILK_MUTED = "#94A3B8"
KEEP_OUT_AMBER = "#F59E0B"

NET_COLORS: dict[str, str] = {
    "5V": "#EF4444",       # Red
    "3V3": "#F97316",      # Orange
    "GND": "#CBD5E1",      # Slate / Silver-White for crisp visibility on dark FR4
    "SPI2": "#06B6D4",     # Cyan (MOSI=11, SCK=12, MISO=13)
    "SPI3": "#A855F7",     # Purple (Display + Touch)
    "SDMMC": "#3B82F6",    # Blue (1, 2, 4, 47)
    "I2C0": "#22C55E",     # Green (8, 9)
    "GPS": "#FACC15",      # Gold (GPIO 18)
    "CTRL": "#EC4899",     # Magenta (CS/CE/IRQ: 10, 14, 41, 42, 17, 3, 46)
    "SYS": "#94A3B8",      # Muted Slate (UART0 43/44, BOOT0, RGB48, Strapping)
    "FORBID": "#FF2E2E",   # Bright Alert Red (GPIO 38 Octal PSRAM)
}


# =============================================================================
# 3. DATA MODELS & AUTHORITATIVE PLACEMENT REGISTRY
# =============================================================================
@dataclass(frozen=True)
class BBox:
    name: str
    x0: int
    y0: int
    x1: int
    y1: int
    category: str  # "M3", "MCU", "RF", "GPS", "FUTURE", "PWR", "USB", "AUX"
    fill: str
    edge: str
    label: str

    def overlaps(self, other: BBox) -> bool:
        return not (
            self.x1 < other.x0
            or self.x0 > other.x1
            or self.y1 < other.y0
            or self.y0 > other.y1
        )

    def mirrored(self) -> BBox:
        return BBox(
            name=self.name,
            x0=(COLS - 1) - self.x1,
            y0=self.y0,
            x1=(COLS - 1) - self.x0,
            y1=self.y1,
            category=self.category,
            fill=self.fill,
            edge=self.edge,
            label=self.label,
        )


@dataclass(frozen=True)
class PinPad:
    x: int
    y: int
    net: str          # Key in NET_COLORS
    pin_label: str    # Short pad identifier
    gpio: str         # e.g. "IO18", "5V", "GND", "NC"
    group: str        # Owning component name


@dataclass(frozen=True)
class WireRun:
    net: str
    signal: str       # Canonical signal identifier (e.g. "5V", "IO11", "IO40")
    pts: tuple[tuple[float, float], ...]
    lw: float = 1.6
    ls: str = "-"


def mirror_x(x_front: int) -> int:
    return (COLS - 1) - x_front


# Top-level disjoint bounding boxes (inclusive 0..59 x 0..39 grid coordinates)
COMPONENTS: list[BBox] = [
    # Corner M3 mounting holes (2-hole clearance radius)
    BBox("M3_TL", 0, 0, 3, 3, "M3", "#1E293B", "#94A3B8", "M3"),
    BBox("M3_TR", 56, 0, 59, 3, "M3", "#1E293B", "#94A3B8", "M3"),
    BBox("M3_BL", 0, 36, 3, 39, "M3", "#1E293B", "#94A3B8", "M3"),
    BBox("M3_BR", 56, 36, 59, 39, "M3", "#1E293B", "#94A3B8", "M3"),
    # Left Board Edge: Dual USB-C cable insertion clearance & ports (X=0..4 corridor)
    BBox(
        "USB_C_EDGE",
        0,
        12,
        4,
        28,
        "USB",
        "#132234",
        "#38BDF8",
        "DUAL USB-C",
    ),
    # ESP32-S3 PCB Wi-Fi/BLE Antenna Keep-Out Zone (above WROOM shield)
    BBox(
        "ESP32_ANT_KO",
        8,
        4,
        15,
        8,
        "MCU",
        "#2A1810",
        KEEP_OUT_AMBER,
        "Wi-Fi/BLE ANT KEEP-OUT",
    ),
    # 7Semi ESP32-S3-WROOM-1-N16R8 centered-left (X=5..19, Y=9..31)
    BBox(
        "ESP32_S3",
        5,
        9,
        19,
        31,
        "MCU",
        "#172536",
        "#38BDF8",
        "7Semi ESP32-S3-WROOM-1-N16R8",
    ),
    # Top-Left-Center Quiet Bay: u-blox NEO-6M GPS
    BBox(
        "NEO6M_GPS",
        22,
        1,
        34,
        10,
        "GPS",
        "#1B2B22",
        "#FACC15",
        "u-blox NEO-6M GPS",
    ),
    # Upper Power Distribution Rail (5V / 3.3V / GND + Bulk Caps)
    BBox(
        "PWR_RAIL_TOP",
        22,
        11,
        39,
        13,
        "PWR",
        "#25181C",
        "#F87171",
        "5V / 3V3 / GND Bus",
    ),
    # Reserved Future Bay 1: 2.8" SPI3 Touch Display + MicroSD (SDMMC + 10k pull-ups)
    BBox(
        "DISP_SD_BAY",
        22,
        15,
        39,
        20,
        "FUTURE",
        "#1F1830",
        "#A855F7",
        '2.8" SPI3 TFT+Touch & SDMMC',
    ),
    # Reserved Future Bay 2: NFC (PN532 / ST25R3916) I2C0 + 4.7k pull-ups
    BBox(
        "NFC_I2C0_BAY",
        22,
        22,
        30,
        26,
        "FUTURE",
        "#132A21",
        "#22C55E",
        "NFC I2C0 + 4.7k PU",
    ),
    # Reserved Future Bay 3: IR TX / RX Bay
    BBox(
        "IR_TXRX_BAY",
        32,
        22,
        39,
        26,
        "FUTURE",
        "#2B1928",
        "#EC4899",
        "IR RX/TX + FET",
    ),
    # Reserved Future Bay 4: 5-Button / TCA9535 I2C0 Bay
    BBox(
        "BTN_TCA9535_BAY",
        22,
        28,
        39,
        32,
        "FUTURE",
        "#132A24",
        "#34D399",
        "5-Btn / TCA9535 I2C0",
    ),
    # Lower Power Distribution Rail (5V / 3.3V / GND)
    BBox(
        "PWR_RAIL_BOT",
        22,
        33,
        39,
        35,
        "PWR",
        "#25181C",
        "#F87171",
        "Lower 5V / 3V3 / GND Rail",
    ),
    # Top-Right RF Bay: NRF24L01+PA+LNA #1 + 5V AMS1117 Socket Adapter + Caps
    BBox(
        "NRF24_1_BAY",
        41,
        4,
        57,
        13,
        "RF",
        "#132934",
        "#06B6D4",
        "NRF24 #1 + 5V Adapter",
    ),
    # Center-Right Reserved Future Bay 5: CC1101 SubGHz Bay
    BBox(
        "CC1101_BAY",
        41,
        16,
        57,
        23,
        "FUTURE",
        "#1A2633",
        "#38BDF8",
        "CC1101 SubGHz Bay",
    ),
    # Bottom-Right RF Bay: NRF24L01+PA+LNA #2 + 5V AMS1117 Socket Adapter + Caps
    BBox(
        "NRF24_2_BAY",
        41,
        26,
        57,
        35,
        "RF",
        "#132934",
        "#06B6D4",
        "NRF24 #2 + 5V Adapter",
    ),
    # Bottom-Left Aux Test Points & Boot/Reset Pads
    BBox(
        "AUX_TEST_BOT",
        5,
        33,
        19,
        37,
        "AUX",
        "#1B222D",
        "#94A3B8",
        "Power / UART0 / Test Pads",
    ),
]


def build_pin_pads() -> list[PinPad]:
    pads: list[PinPad] = []

    # 1. ESP32-S3 Left Header (22 pins at X=6, Y=9..30)
    left_hdr = [
        ("P1:4", "SD_D0", "SDMMC"),
        ("P2:3V3", "3V3", "3V3"),
        ("P3:5", "TFT_CS", "SPI3"),
        ("P4:6", "TFT_DC", "SPI3"),
        ("P5:7", "TFT_RS", "SPI3"),
        ("P6:15", "S3_MO", "SPI3"),
        ("P7:16", "S3_CK", "SPI3"),
        ("P8:17", "CC_CS", "CTRL"),
        ("P9:18", "GPS_RX", "GPS"),
        ("P10:8", "SDA", "I2C0"),
        ("P11:3", "NFC_IQ", "CTRL"),
        ("P12:9", "SCL", "I2C0"),
        ("P13:10", "RF1_CS", "CTRL"),
        ("P14:11", "S2_MO", "SPI2"),
        ("P15:12", "S2_CK", "SPI2"),
        ("P16:13", "S2_MI", "SPI2"),
        ("P17:14", "RF1_CE", "CTRL"),
        ("P18:45", "STRAP", "SYS"),
        ("P19:46", "IR_RX", "CTRL"),
        ("P20:GND", "GND", "GND"),
        ("P21:5V", "5V", "5V"),
        ("P22:GND", "GND", "GND"),
    ]
    for idx, (lbl, gpio, net) in enumerate(left_hdr):
        pads.append(PinPad(6, 9 + idx, net, lbl, gpio, "ESP32_LEFT"))

    # 2. ESP32-S3 Right Header (16 primary God Mode pins at X=17, Y=9..24)
    right_hdr = [
        ("P1:1", "SD_CK", "SDMMC"),
        ("P2:2", "SD_CM", "SDMMC"),
        ("P3:42", "RF2_CE", "CTRL"),
        ("P4:41", "RF2_CS", "CTRL"),
        ("P5:40", "T_IRQ", "SPI3"),
        ("P6:39", "T_DO", "SPI3"),
        ("P7:38", "PSRAM!", "FORBID"),
        ("P8:21", "T_CS", "SPI3"),
        ("P9:47", "SD_CD", "SDMMC"),
        ("P10:43", "U0_TX", "SYS"),
        ("P11:44", "U0_RX", "SYS"),
        ("P12:0", "BOOT", "SYS"),
        ("P13:48", "RGB", "SYS"),
        ("P14:3V3", "3V3", "3V3"),
        ("P15:GND", "GND", "GND"),
        ("P16:GND", "GND", "GND"),
    ]
    for idx, (lbl, gpio, net) in enumerate(right_hdr):
        pads.append(PinPad(17, 9 + idx, net, lbl, gpio, "ESP32_RIGHT"))

    # 3. u-blox NEO-6M GPS 4-Pin Header (X=25..28, Y=9)
    gps_pins = [
        (25, 9, "5V", "VCC", "5V"),
        (26, 9, "GND", "GND", "GND"),
        (27, 9, "GPS", "TX->18", "IO18"),
        (28, 9, "SYS", "RX(NC)", "NC"),
    ]
    for x, y, net, lbl, gpio in gps_pins:
        pads.append(PinPad(x, y, net, lbl, gpio, "NEO6M_GPS"))

    # 4. NRF24 #1 2x4 Header (X=43..44, Y=6..9) + Adjacent 100uF & 0.1uF Caps (X=41..42, Y=6..7)
    nrf1_pins = [
        (43, 6, "GND", "1:GND", "GND"),
        (44, 6, "5V", "2:5V", "5V"),
        (43, 7, "CTRL", "3:CE", "IO14"),
        (44, 7, "CTRL", "4:CSN", "IO10"),
        (43, 8, "SPI2", "5:SCK", "IO12"),
        (44, 8, "SPI2", "6:MOSI", "IO11"),
        (43, 9, "SPI2", "7:MISO", "IO13"),
        (44, 9, "SYS", "8:IRQ", "NC"),
        # Decoupling caps 100uF + 0.1uF right next to 5V/GND
        (41, 6, "GND", "C1-", "GND"),
        (42, 6, "5V", "C1+", "5V"),
        (41, 7, "GND", "C2-", "GND"),
        (42, 7, "5V", "C2+", "5V"),
    ]
    for x, y, net, lbl, gpio in nrf1_pins:
        pads.append(PinPad(x, y, net, lbl, gpio, "NRF24_1"))

    # 5. NRF24 #2 2x4 Header (X=43..44, Y=28..31) + Adjacent 100uF & 0.1uF Caps
    nrf2_pins = [
        (43, 28, "GND", "1:GND", "GND"),
        (44, 28, "5V", "2:5V", "5V"),
        (43, 29, "CTRL", "3:CE", "IO42"),
        (44, 29, "CTRL", "4:CSN", "IO41"),
        (43, 30, "SPI2", "5:SCK", "IO12"),
        (44, 30, "SPI2", "6:MOSI", "IO11"),
        (43, 31, "SPI2", "7:MISO", "IO13"),
        (44, 31, "SYS", "8:IRQ", "NC"),
        # Decoupling caps 100uF + 0.1uF
        (41, 28, "GND", "C3-", "GND"),
        (42, 28, "5V", "C3+", "5V"),
        (41, 29, "GND", "C4-", "GND"),
        (42, 29, "5V", "C4+", "5V"),
    ]
    for x, y, net, lbl, gpio in nrf2_pins:
        pads.append(PinPad(x, y, net, lbl, gpio, "NRF24_2"))

    # 6. CC1101 SubGHz Bay 2x4 Header (X=43..44, Y=18..21)
    cc_pins = [
        (43, 18, "GND", "1:GND", "GND"),
        (44, 18, "3V3", "2:3V3", "3V3"),
        (43, 19, "SDMMC", "3:GDO0", "IO47"),
        (44, 19, "CTRL", "4:CSN", "IO17"),
        (43, 20, "SPI2", "5:SCK", "IO12"),
        (44, 20, "SPI2", "6:MOSI", "IO11"),
        (43, 21, "SPI2", "7:MISO", "IO13"),
        (44, 21, "SYS", "8:GDO2", "NC"),
    ]
    for x, y, net, lbl, gpio in cc_pins:
        pads.append(PinPad(x, y, net, lbl, gpio, "CC1101"))

    # 7. 2.8" SPI3 Touch Display (14-pin, X=23..36, Y=16) + MicroSD SDMMC (4-pin, X=23..28, Y=19)
    tft_pins = [
        ("3V3", "VCC", "3V3"),
        ("GND", "GND", "GND"),
        ("SPI3", "CS", "IO5"),
        ("SPI3", "RST", "IO7"),
        ("SPI3", "DC", "IO6"),
        ("SPI3", "MOSI", "IO15"),
        ("SPI3", "SCK", "IO16"),
        ("3V3", "LED", "3V3"),
        ("SYS", "MISO", "NC"),
        ("SPI3", "T_CK", "IO16"),
        ("SPI3", "T_CS", "IO21"),
        ("SPI3", "T_DI", "IO15"),
        ("SPI3", "T_DO", "IO39"),
        ("SPI3", "T_IQ", "IO40"),
    ]
    for i, (net, lbl, gpio) in enumerate(tft_pins):
        pads.append(PinPad(23 + i, 16, net, lbl, gpio, "DISP_14P"))

    sd_pins = [
        (23, 19, "SDMMC", "CLK", "IO1"),
        (24, 19, "SDMMC", "CMD", "IO2"),
        (25, 19, "SDMMC", "D0", "IO4"),
        (26, 19, "SDMMC", "CD", "IO47"),
        (27, 19, "3V3", "3V3", "3V3"),
        (28, 19, "GND", "GND", "GND"),
        # 10k pull-up resistor pads to 3.3V on CMD & D0
        (31, 19, "3V3", "R1_3V", "3V3"),
        (32, 19, "SDMMC", "R1_CM", "IO2"),
        (34, 19, "3V3", "R2_3V", "3V3"),
        (35, 19, "SDMMC", "R2_D0", "IO4"),
    ]
    for x, y, net, lbl, gpio in sd_pins:
        pads.append(PinPad(x, y, net, lbl, gpio, "SDMMC_4P"))

    # 8. NFC (PN532 / ST25R3916) I2C0 Bay (5-pin at X=23..27, Y=23) + 4.7k pull-ups (Y=25)
    nfc_pins = [
        (23, 23, "3V3", "3V3", "3V3"),
        (24, 23, "GND", "GND", "GND"),
        (25, 23, "I2C0", "SDA", "IO8"),
        (26, 23, "I2C0", "SCL", "IO9"),
        (27, 23, "CTRL", "IRQ", "IO3"),
        # 4.7k pull-ups
        (23, 25, "3V3", "PU_3V", "3V3"),
        (25, 25, "I2C0", "PU_DA", "IO8"),
        (26, 25, "I2C0", "PU_CL", "IO9"),
    ]
    for x, y, net, lbl, gpio in nfc_pins:
        pads.append(PinPad(x, y, net, lbl, gpio, "NFC_I2C0"))

    # 9. IR TX / RX Bay (X=33..37, Y=23 & Y=25)
    ir_pins = [
        (33, 23, "CTRL", "IR_RX", "IO46"),
        (34, 23, "GND", "GND", "GND"),
        (35, 23, "3V3", "3V3", "3V3"),
        (33, 25, "CTRL", "IR_TX", "IO17"),
        (34, 25, "5V", "5V", "5V"),
        (35, 25, "GND", "GND", "GND"),
        (37, 25, "GND", "FET_S", "GND"),
    ]
    for x, y, net, lbl, gpio in ir_pins:
        pads.append(PinPad(x, y, net, lbl, gpio, "IR_BAY"))

    # 10. 5-Button / TCA9535 I2C0 Bay (4-pin at X=23..26, Y=29 + tactile pads)
    btn_pins = [
        (23, 29, "3V3", "3V3", "3V3"),
        (24, 29, "GND", "GND", "GND"),
        (25, 29, "I2C0", "SDA", "IO8"),
        (26, 29, "I2C0", "SCL", "IO9"),
    ]
    for x, y, net, lbl, gpio in btn_pins:
        pads.append(PinPad(x, y, net, lbl, gpio, "BTN_TCA9535"))

    # 11. Power Distribution Bus Tap Pads (Ends only so center is clear for crisp labels)
    for x in (22, 24, 37, 39):
        pads.append(PinPad(x, 11, "5V", "5V", "5V", "PWR_TOP"))
        pads.append(PinPad(x, 12, "3V3", "3V3", "3V3", "PWR_TOP"))
        pads.append(PinPad(x, 13, "GND", "GND", "GND", "PWR_TOP"))
        pads.append(PinPad(x, 33, "5V", "5V", "5V", "PWR_BOT"))
        pads.append(PinPad(x, 34, "3V3", "3V3", "3V3", "PWR_BOT"))
        pads.append(PinPad(x, 35, "GND", "GND", "GND", "PWR_BOT"))

    return pads


def canonical_signal(pad: PinPad) -> str:
    """Return canonical electrical signal identifier so distinct signals on a shared net are isolated."""
    if pad.net in ("5V", "3V3", "GND"):
        return pad.net
    if pad.net == "FORBID":
        return "FORBID_IO38"
    alias_map = {
        "S2_MO": "IO11",
        "S2_CK": "IO12",
        "S2_MI": "IO13",
        "TFT_CS": "IO5",
        "TFT_DC": "IO6",
        "TFT_RS": "IO7",
        "S3_MO": "IO15",
        "S3_CK": "IO16",
        "T_CS": "IO21",
        "T_DO": "IO39",
        "T_IRQ": "IO40",
        "SD_CK": "IO1",
        "SD_CM": "IO2",
        "SD_D0": "IO4",
        "SD_CD": "IO47",
        "SDA": "IO8",
        "SCL": "IO9",
        "GPS_RX": "IO18",
        "RF1_CS": "IO10",
        "RF1_CE": "IO14",
        "RF2_CS": "IO41",
        "RF2_CE": "IO42",
        "CC_CS": "IO17",
        "NFC_IQ": "IO3",
        "IR_RX": "IO46",
    }
    if pad.gpio in alias_map:
        return alias_map[pad.gpio]
    if pad.gpio.startswith("IO"):
        return pad.gpio
    return f"{pad.net}_{pad.group}_{pad.pin_label}"


def build_back_wires() -> list[WireRun]:
    """Structured back-side point-to-point wiring (stored in Front X/Y coordinates, mirrored when drawn)."""
    return [
        # 1. 5V Bus (Red)
        WireRun("5V", "5V", ((6, 29), (20, 29), (20, 11), (39, 11)), lw=2.2),
        WireRun("5V", "5V", ((25, 9), (25, 11)), lw=1.8),
        WireRun("5V", "5V", ((39, 11), (40, 11), (40, 5), (44, 5), (44, 6)), lw=2.0),
        WireRun("5V", "5V", ((42, 5), (42, 6), (42, 7)), lw=1.8),
        WireRun("5V", "5V", ((20, 29), (20, 33), (40, 33), (40, 27), (44, 27), (44, 28)), lw=2.0),
        WireRun("5V", "5V", ((42, 27), (42, 28), (42, 29)), lw=1.8),
        WireRun("5V", "5V", ((34, 25), (34, 33)), lw=1.3, ls="--"),

        # 2. 3.3V Bus (Orange)
        WireRun("3V3", "3V3", ((17, 22), (20, 22), (20, 12), (39, 12)), lw=2.0),
        WireRun("3V3", "3V3", ((6, 10), (5, 10), (5, 31), (20, 31), (20, 34), (39, 34)), lw=1.8),
        WireRun("3V3", "3V3", ((20, 22), (20, 31)), lw=2.0),
        WireRun("3V3", "3V3", ((23, 16), (23, 12)), lw=1.5),
        WireRun("3V3", "3V3", ((30, 16), (30, 12)), lw=1.5),
        WireRun("3V3", "3V3", ((27, 19), (27, 21), (20, 21)), lw=1.6),
        WireRun("3V3", "3V3", ((23, 23), (23, 34)), lw=1.4, ls="--"),
        WireRun("3V3", "3V3", ((39, 12), (40, 12), (40, 17), (44, 17), (44, 18)), lw=1.6, ls="--"),

        # 3. GND Star Bus (Slate/Silver) - route (6,28) around P21:5V (6,29) via X=19
        WireRun("GND", "GND", ((6, 28), (19, 28), (19, 30), (21, 30), (21, 13), (39, 13)), lw=2.2),
        WireRun("GND", "GND", ((6, 30), (19, 30)), lw=2.2),
        WireRun("GND", "GND", ((17, 23), (17, 24), (21, 24)), lw=1.8),
        WireRun("GND", "GND", ((26, 9), (26, 13)), lw=1.6),
        WireRun("GND", "GND", ((39, 13), (41, 13), (41, 4), (43, 4), (43, 6)), lw=1.8),
        WireRun("GND", "GND", ((21, 30), (21, 35), (41, 35), (41, 26), (43, 26), (43, 28)), lw=1.8),
        WireRun("GND", "GND", ((41, 13), (41, 18), (43, 18)), lw=1.5, ls="--"),

        # 4. SPI2 Shared RF Bus (Cyan: MOSI=IO11, SCK=IO12, MISO=IO13 -> NRF24 #1, CC1101, NRF24 #2)
        WireRun("SPI2", "IO11", ((6, 22), (4, 22), (4, 3), (47, 3), (47, 30), (44, 30)), lw=1.8),
        WireRun("SPI2", "IO11", ((47, 8), (44, 8)), lw=1.8),
        WireRun("SPI2", "IO11", ((47, 20), (44, 20)), lw=1.8, ls="--"),
        WireRun("SPI2", "IO12", ((6, 23), (3, 23), (3, 4), (5, 4), (5, 2), (46, 2), (46, 32), (42, 32), (42, 30), (43, 30)), lw=1.8),
        WireRun("SPI2", "IO12", ((46, 10), (42, 10), (42, 8), (43, 8)), lw=1.8),
        WireRun("SPI2", "IO12", ((46, 22), (42, 22), (42, 20), (43, 20)), lw=1.8, ls="--"),
        WireRun("SPI2", "IO13", ((6, 24), (2, 24), (2, 5), (6, 5), (6, 1), (45, 1), (45, 33), (43, 33), (43, 31)), lw=1.8),
        WireRun("SPI2", "IO13", ((45, 11), (43, 11), (43, 9)), lw=1.8),
        WireRun("SPI2", "IO13", ((45, 23), (43, 23), (43, 21)), lw=1.8, ls="--"),

        # 5. SPI3 Display + Touch Bus (Purple)
        WireRun("SPI3", "IO5", ((6, 11), (11, 11), (11, 30.5), (18.2, 30.5), (18.2, 17.0), (25, 17.0), (25, 16)), lw=1.4, ls="--"),
        WireRun("SPI3", "IO6", ((6, 12), (10, 12), (10, 31.0), (18.6, 31.0), (18.6, 17.3), (27, 17.3), (27, 16)), lw=1.4, ls="--"),
        WireRun("SPI3", "IO7", ((6, 13), (9, 13), (9, 31.5), (19.0, 31.5), (19.0, 17.6), (26, 17.6), (26, 16)), lw=1.4, ls="--"),
        WireRun("SPI3", "IO15", ((6, 14), (8, 14), (8, 32.0), (19.4, 32.0), (19.4, 17.9), (34, 17.9), (34, 16)), lw=1.4, ls="--"),
        WireRun("SPI3", "IO15", ((28, 17.9), (28, 16)), lw=1.4, ls="--"),
        WireRun("SPI3", "IO16", ((6, 15), (7, 15), (7, 32.5), (19.8, 32.5), (19.8, 18.2), (32, 18.2), (32, 16)), lw=1.4, ls="--"),
        WireRun("SPI3", "IO16", ((29, 18.2), (29, 16)), lw=1.4, ls="--"),
        WireRun("SPI3", "IO40", ((17, 13), (19, 13), (19, 14), (36, 14), (36, 16)), lw=1.5, ls="--"),
        WireRun("SPI3", "IO39", ((17, 14), (18, 14), (18, 15), (35, 15), (35, 16)), lw=1.5, ls="--"),
        WireRun("SPI3", "IO21", ((17, 16), (18, 16), (18, 15.5), (33, 15.5), (33, 16)), lw=1.5, ls="--"),

        # 6. SDMMC 1-Bit Bus (Blue)
        WireRun("SDMMC", "IO1", ((17, 9), (18, 9), (18, 19), (23, 19)), lw=1.5, ls="--"),
        WireRun("SDMMC", "IO2", ((17, 10), (17.6, 10), (17.6, 20.0), (24, 20.0), (24, 19)), lw=1.5, ls="--"),
        WireRun("SDMMC", "IO4", ((6, 9), (5, 9), (5, 3.5), (21.5, 3.5), (21.5, 20.5), (25, 20.5), (25, 19)), lw=1.4, ls="--"),
        WireRun("SDMMC", "IO47", ((17, 17), (17.8, 17), (17.8, 18.6), (26, 18.6), (26, 19)), lw=1.5, ls="--"),

        # 7. I2C0 Shared Bus (Green: SDA=IO8, SCL=IO9)
        WireRun("I2C0", "IO8", ((6, 18), (12, 18), (12, 27), (25, 27)), lw=1.6, ls="--"),
        WireRun("I2C0", "IO8", ((25, 23), (25, 29)), lw=1.6, ls="--"),
        WireRun("I2C0", "IO9", ((6, 20), (13, 20), (13, 29.5), (26, 29.5), (26, 23)), lw=1.6, ls="--"),

        # 8. UART1 GPS RX (Gold: NEO-6M TX -> GPIO 18)
        WireRun("GPS", "IO18", ((6, 17), (14, 17), (14, 26), (20.5, 26), (20.5, 8), (27, 8), (27, 9)), lw=2.4),

        # 9. Dedicated CS / CE Control Lines (Magenta)
        WireRun("CTRL", "IO10", ((6, 21), (15, 21), (15, 25.5), (40.5, 25.5), (40.5, 14.5), (45.2, 14.5), (45.2, 7), (44, 7)), lw=1.6),
        WireRun("CTRL", "IO14", ((6, 25), (16, 25), (16, 26.5), (39.5, 26.5), (39.5, 7.5), (43, 7.5), (43, 7)), lw=1.6),
        WireRun("CTRL", "IO42", ((17, 11), (19.5, 11), (19.5, 14.2), (38.5, 14.2), (38.5, 29.5), (43, 29.5), (43, 29)), lw=1.6),
        WireRun("CTRL", "IO41", ((17, 12), (19.0, 12), (19.0, 14.6), (38.0, 14.6), (38.0, 27.5), (45.2, 27.5), (45.2, 29), (44, 29)), lw=1.6),
    ]


def _point_to_orth_segment_dist(px: float, py: float, x0: float, y0: float, x1: float, y1: float) -> float:
    if abs(x0 - x1) < 1e-9:
        lo, hi = min(y0, y1), max(y0, y1)
        cy = min(max(py, lo), hi)
        return ((px - x0) ** 2 + (py - cy) ** 2) ** 0.5
    lo, hi = min(x0, x1), max(x0, x1)
    cx = min(max(px, lo), hi)
    return ((px - cx) ** 2 + (py - y0) ** 2) ** 0.5


def validate_layout(components: list[BBox], pads: list[PinPad], wires: list[WireRun]) -> None:
    """Programmatic assertions: bounds, zero bbox overlap, exact X_back symmetry, and wire-to-pad integrity."""
    for c in components:
        assert 0 <= c.x0 <= c.x1 < COLS, f"{c.name} X out of bounds: {c.x0}..{c.x1}"
        assert 0 <= c.y0 <= c.y1 < ROWS, f"{c.name} Y out of bounds: {c.y0}..{c.y1}"

    overlaps: list[str] = []
    for i, a in enumerate(components):
        for b in components[i + 1 :]:
            if a.overlaps(b):
                overlaps.append(f"{a.name} overlaps {b.name}")
    assert not overlaps, "Bounding-box overlaps detected: " + "; ".join(overlaps)

    seen_front: set[tuple[int, int]] = set()
    seen_back: set[tuple[int, int]] = set()
    pad_by_xy: dict[tuple[int, int], PinPad] = {}
    for p in pads:
        assert 0 <= p.x < COLS and 0 <= p.y < ROWS, f"Pad out of bounds: {p}"
        assert (p.x, p.y) not in seen_front, f"Duplicate front pad at {(p.x, p.y)}: {p}"
        seen_front.add((p.x, p.y))
        pad_by_xy[(p.x, p.y)] = p
        xb = mirror_x(p.x)
        assert xb == (COLS - 1) - p.x, f"Mirror symmetry mismatch for {p}"
        assert (xb, p.y) not in seen_back, f"Duplicate mirrored back pad at {(xb, p.y)}"
        seen_back.add((xb, p.y))

    assert (17, 15) in pad_by_xy and pad_by_xy[(17, 15)].net == "FORBID", "GPIO 38 FORBID pad missing"

    # Wire validation: orthogonality, endpoint pad/tee matching, and zero pad/GPIO38 crossings
    for w_idx, w in enumerate(wires):
        assert len(w.pts) >= 2, f"Wire {w_idx} ({w.net}/{w.signal}) needs >=2 points"
        for (x0, y0), (x1, y1) in zip(w.pts, w.pts[1:]):
            is_vert = abs(x0 - x1) < 1e-9
            is_horiz = abs(y0 - y1) < 1e-9
            assert is_vert ^ is_horiz, (
                f"Non-orthogonal or zero-length segment in wire {w_idx} ({w.net}/{w.signal}): {(x0, y0)} -> {(x1, y1)}"
            )
            # Check no segment touches GPIO 38 (17, 15) or any unrelated PinPad
            for p in pads:
                if p.net == w.net and canonical_signal(p) == w.signal:
                    continue
                dist = _point_to_orth_segment_dist(p.x, p.y, x0, y0, x1, y1)
                assert dist >= 0.35, (
                    f"Wire {w_idx} ({w.net}/{w.signal}) segment {(x0, y0)}->{(x1, y1)} "
                    f"crosses/grazes unrelated pad {(p.x, p.y)} ({p.net}/{p.pin_label}/{p.gpio}, dist={dist:.2f})"
                )

        # Every endpoint must land on a matching-net/signal PinPad OR on a segment of a sibling WireRun
        for end_pt in (w.pts[0], w.pts[-1]):
            ex, ey = end_pt
            matched_pad = None
            if abs(ex - round(ex)) < 1e-9 and abs(ey - round(ey)) < 1e-9:
                matched_pad = pad_by_xy.get((int(round(ex)), int(round(ey))))
            if matched_pad is not None:
                assert matched_pad.net == w.net and canonical_signal(matched_pad) == w.signal, (
                    f"Wire {w_idx} ({w.net}/{w.signal}) endpoint {end_pt} lands on mismatched pad "
                    f"{matched_pad.net}/{canonical_signal(matched_pad)} ({matched_pad.pin_label})"
                )
            else:
                on_sibling = any(
                    _point_to_orth_segment_dist(ex, ey, sx0, sy0, sx1, sy1) < 1e-6
                    for s_idx, sw in enumerate(wires)
                    if s_idx != w_idx and sw.net == w.net and sw.signal == w.signal
                    for (sx0, sy0), (sx1, sy1) in zip(sw.pts, sw.pts[1:])
                )
                assert on_sibling, (
                    f"Wire {w_idx} ({w.net}/{w.signal}) endpoint {end_pt} does not land on a matching PinPad or same-signal bus segment"
                )


# =============================================================================
# 4. DRAWING HELPERS (PERFBOARD GRID, COMPONENTS, WIRES, CALLOUTS)
# =============================================================================
def _draw_perfboard_base(ax: plt.Axes, is_back: bool, compact: bool = False) -> None:
    bg = BG_BOARD_BACK if is_back else BG_BOARD
    dot = GRID_DOT_BACK if is_back else GRID_DOT
    ax.set_facecolor(BG_FIG)

    board = FancyBboxPatch(
        (-0.8, -0.8),
        COLS + 0.6,
        ROWS + 0.6,
        boxstyle="round,pad=0.2,rounding_size=0.6",
        facecolor=bg,
        edgecolor="#475569",
        linewidth=2.0,
        zorder=1,
    )
    ax.add_patch(board)

    xs = [x for x in range(COLS) for _ in range(ROWS)]
    ys = [y for _ in range(COLS) for y in range(ROWS)]
    ax.scatter(xs, ys, s=7 if compact else 8, color=dot, marker="o", linewidths=0, zorder=2)

    for x in range(0, COLS, 5):
        ax.axvline(x, color="#1E3A30" if not is_back else "#1E3142", lw=0.45, ls=":", zorder=1.5)
        ax.text(x, -1.3, str(x), color=SILK_MUTED, fontsize=6.0 if compact else 6.5, ha="center", va="bottom", fontfamily="monospace")
        ax.text(x, ROWS + 0.35, str(x), color=SILK_MUTED, fontsize=6.0 if compact else 6.5, ha="center", va="top", fontfamily="monospace")
    for y in range(0, ROWS, 5):
        ax.axhline(y, color="#1E3A30" if not is_back else "#1E3142", lw=0.45, ls=":", zorder=1.5)
        ax.text(-1.2, y, str(y), color=SILK_MUTED, fontsize=6.0 if compact else 6.5, ha="right", va="center", fontfamily="monospace")
        ax.text(COLS + 0.25, y, str(y), color=SILK_MUTED, fontsize=6.0 if compact else 6.5, ha="left", va="center", fontfamily="monospace")

    if compact:
        title_txt = (
            '6.0"x4.0" (60x40 @ 2.54mm) — BACK (Mirrored: X_back = 59 - X_front)'
            if is_back
            else '6.0"x4.0" (60x40 @ 2.54mm) — FRONT (Component Side)'
        )
        title_fs = 8.0
    else:
        title_txt = (
            '6.00 in (152.4 mm) — 60 Columns @ 2.54 mm (0.1") Pitch   |   '
            + (
                "BACK VIEW (SOLDER SIDE — HORIZONTALLY MIRRORED: X_back = 59 - X_front)"
                if is_back
                else "FRONT VIEW (COMPONENT SIDE — LOOKING DOWN)"
            )
        )
        title_fs = 9.0

    ax.text((COLS - 1) / 2, -2.55, title_txt, color=SILK_WHITE, fontsize=title_fs, fontweight="bold", ha="center", va="bottom")
    ax.text(
        -2.75,
        (ROWS - 1) / 2,
        '4.00 in (101.6 mm) — 40 Rows @ 2.54 mm',
        color=SILK_WHITE,
        fontsize=7.5 if compact else 8.5,
        fontweight="bold",
        rotation=90,
        ha="right",
        va="center",
    )

    ax.set_xlim(-4.2, COLS + 5.2)
    ax.set_ylim(ROWS + 2.6, -4.0)
    ax.set_aspect("equal")
    ax.axis("off")


def _draw_m3_holes(ax: plt.Axes) -> None:
    for cx, cy in [(1, 1), (58, 1), (1, 38), (58, 38)]:
        clr = patches.Circle((cx, cy), radius=2.0, facecolor="#1E293B", edgecolor="#94A3B8", lw=1.0, ls="--", alpha=0.55, zorder=3)
        drill = patches.Circle((cx, cy), radius=0.65, facecolor=HOLE_DARK, edgecolor=PAD_GOLD, lw=1.5, zorder=4)
        ax.add_patch(clr)
        ax.add_patch(drill)
        ax.text(cx, cy + 1.55 if cy < 10 else cy - 1.55, "M3", color=SILK_MUTED, fontsize=5.8, ha="center", va="center", fontweight="bold", zorder=5)


def _draw_pads(ax: plt.Axes, pads: Iterable[PinPad], is_back: bool) -> None:
    for p in pads:
        px = mirror_x(p.x) if is_back else p.x
        py = p.y
        c = NET_COLORS.get(p.net, SILK_WHITE)
        ring = patches.Circle((px, py), radius=0.36, facecolor=c, edgecolor="#0F172A", lw=0.65, zorder=8)
        hole = patches.Circle((px, py), radius=0.13, facecolor=HOLE_DARK, edgecolor="none", zorder=9)
        ax.add_patch(ring)
        ax.add_patch(hole)


def draw_front_view(ax: plt.Axes, pads: list[PinPad], compact: bool = False) -> None:
    _draw_perfboard_base(ax, is_back=False, compact=compact)
    _draw_m3_holes(ax)

    for b in COMPONENTS:
        if b.category == "M3":
            continue
        ls = "--" if b.category in ("FUTURE", "USB") or b.name == "ESP32_ANT_KO" else "-"
        alpha = 0.55 if b.category == "FUTURE" else 0.85
        rect = FancyBboxPatch(
            (b.x0 - 0.45, b.y0 - 0.45),
            (b.x1 - b.x0) + 0.9,
            (b.y1 - b.y0) + 0.9,
            boxstyle="round,pad=0.05,rounding_size=0.3",
            facecolor=b.fill,
            edgecolor=b.edge,
            linewidth=1.4,
            linestyle=ls,
            alpha=alpha,
            zorder=4,
        )
        ax.add_patch(rect)

    # ESP32-S3 Internal WROOM-1 Shield & Heatsink Keep-Out Zone
    # Positioned inside X=9.8..13.2 so both Left (X=6) and Right (X=17) header labels have clean clearance!
    shield = FancyBboxPatch(
        (9.8, 10.2),
        3.4,
        8.2,
        boxstyle="round,pad=0.05,rounding_size=0.25",
        facecolor="#334155",
        edgecolor=KEEP_OUT_AMBER,
        linewidth=1.3,
        linestyle="--",
        hatch="///",
        alpha=0.85,
        zorder=5,
    )
    ax.add_patch(shield)
    ax.text(
        11.5,
        14.3,
        "WROOM\nSHIELD\nHEATSINK\nKEEP-OUT",
        color="#FDE68A",
        fontsize=4.1 if compact else 5.0,
        fontweight="bold",
        ha="center",
        va="center",
        zorder=6,
    )
    ax.text(
        12.5,
        25.8,
        "7Semi ESP32-S3\nN16R8\n(X=5..19, Y=9..31)",
        color=SILK_WHITE,
        fontsize=4.6 if compact else 5.6,
        fontweight="bold",
        ha="center",
        va="center",
        zorder=6,
    )

    # ESP32 Antenna Keep-Out label
    ax.text(
        11.5,
        6.0,
        "PCB Wi-Fi/BLE\nANTENNA KEEP-OUT\n(No Copper/Parts)",
        color="#FDBA74",
        fontsize=4.6 if compact else 5.6,
        fontweight="bold",
        ha="center",
        va="center",
        zorder=6,
    )

    # Dual USB-C Ports at Left Board Edge (X=0..4, completely clear of Left Header labels!)
    for y_port, port_lbl in [(15.5, "USB-C\nUART0"), (22.5, "USB-C\nOTG")]:
        port_rect = patches.Rectangle((0.0, y_port), 3.6, 3.6, facecolor="#334155", edgecolor="#38BDF8", lw=1.2, zorder=6)
        ax.add_patch(port_rect)
        ax.text(1.8, y_port + 1.8, port_lbl, color="#E0F2FE", fontsize=4.4 if compact else 5.3, fontweight="bold", ha="center", va="center", zorder=7)
        ax.annotate("", xy=(-0.9, y_port + 1.8), xytext=(0.1, y_port + 1.8), arrowprops=dict(arrowstyle="->", color="#38BDF8", lw=1.2), zorder=7)
    ax.text(2.0, 13.4, "LEFT EDGE\nCABLE CLEAR", color="#7DD3FC", fontsize=4.2 if compact else 5.1, fontweight="bold", ha="center", va="center", zorder=6)

    # NEO-6M GPS Ceramic Patch Antenna + 4-pin header label
    patch_ant = patches.Rectangle((24.0, 1.8), 8.0, 5.0, facecolor="#785A28", edgecolor="#FACC15", lw=1.2, zorder=5)
    ax.add_patch(patch_ant)
    ax.text(28.0, 4.3, "NEO-6M\nCERAMIC PATCH\nANTENNA", color="#FEF08A", fontsize=4.8 if compact else 5.8, fontweight="bold", ha="center", va="center", zorder=6)
    ax.text(28.0, 7.75, "4-Pin: 5V | GND | TX->IO18 | RX=NC", color="#FEF9C3", fontsize=4.3 if compact else 5.2, ha="center", va="center", zorder=6)

    # Power Rails Labels (centered in X=25.5..35.5, zero pad overlap!)
    ax.text(30.5, 11.0, "5V BUS RAIL", color="#FCA5A5", fontsize=4.5 if compact else 5.3, fontweight="bold", ha="center", va="center", zorder=7)
    ax.text(30.5, 12.0, "3.3V BUS RAIL", color="#FDBA74", fontsize=4.5 if compact else 5.3, fontweight="bold", ha="center", va="center", zorder=7)
    ax.text(30.5, 13.0, "GND + 470uF / 0.1uF", color="#E2E8F0", fontsize=4.4 if compact else 5.2, fontweight="bold", ha="center", va="center", zorder=7)
    ax.text(30.5, 34.0, "Lower Bus: 5V(Y33) | 3V3(Y34) | GND(Y35)", color="#FCA5A5", fontsize=4.2 if compact else 5.0, fontweight="bold", ha="center", va="center", zorder=7)

    # Display + SDMMC Bay labels
    ax.text(30.5, 15.0, '2.8" SPI3 TFT+Touch (IO5,6,7,15,16,21,39,40)', color="#E9D5FF", fontsize=4.1 if compact else 4.9, fontweight="bold", ha="center", va="center", zorder=6)
    ax.text(25.5, 17.7, "SDMMC (1,2,4,47)", color="#93C5FD", fontsize=4.2 if compact else 5.0, fontweight="bold", ha="center", va="center", zorder=6)
    ax.text(33.0, 17.7, "10k Pull-Ups", color="#93C5FD", fontsize=4.1 if compact else 4.9, ha="center", va="center", zorder=6)

    # NFC & IR Bays
    ax.text(26.0, 22.0, "NFC I2C0 (8,9,3)", color="#86EFAC", fontsize=4.3 if compact else 5.1, fontweight="bold", ha="center", va="center", zorder=6)
    ax.text(28.5, 25.0, "4.7k PU", color="#86EFAC", fontsize=4.1 if compact else 4.9, ha="center", va="center", zorder=6)
    ax.text(35.5, 22.0, "IR RX (46)", color="#F9A8D4", fontsize=4.3 if compact else 5.1, fontweight="bold", ha="center", va="center", zorder=6)
    ax.text(35.5, 24.0, "IR TX + FET", color="#F9A8D4", fontsize=4.1 if compact else 4.9, ha="center", va="center", zorder=6)

    # 5-Button TCA9535 Bay + 5 Tactile Pads
    ax.text(24.5, 30.8, "TCA9535\nI2C0 (8,9)", color="#6EE7B7", fontsize=4.1 if compact else 4.9, fontweight="bold", ha="center", va="center", zorder=6)
    for bx, by, bl in [(30, 30, "L"), (33, 29, "U"), (33, 30, "OK"), (33, 31, "D"), (36, 30, "R")]:
        sw = patches.Rectangle((bx - 0.45, by - 0.4), 0.9, 0.8, facecolor="#064E3B", edgecolor="#34D399", lw=0.9, zorder=6)
        ax.add_patch(sw)
        ax.text(bx, by, bl, color="#ECFDF5", fontsize=3.8 if compact else 4.5, fontweight="bold", ha="center", va="center", zorder=7)

    # NRF24 #1 & #2 + Decoupling Caps + SMA Antennas off Right Edge
    for y_base, title, sub, cap_lbl, sma_y in [
        (4, "NRF24 #1 + 5V AMS1117", "2x4: IO10/14 + SPI2", "100uF\n0.1uF", 8.0),
        (26, "NRF24 #2 + 5V AMS1117", "2x4: IO41/42 + SPI2", "100uF\n0.1uF", 30.0),
    ]:
        mod = patches.Rectangle((44.6, y_base + 1.0), 11.4, 7.0, facecolor="#0E3A4A", edgecolor="#22D3EE", lw=1.2, zorder=5)
        ax.add_patch(mod)
        ax.text(50.3, y_base + 3.4, title, color="#ECFEFF", fontsize=4.7 if compact else 5.6, fontweight="bold", ha="center", va="center", zorder=6)
        ax.text(50.3, y_base + 5.6, sub, color="#A5F3FC", fontsize=4.3 if compact else 5.1, ha="center", va="center", zorder=6)
        ax.text(41.5, y_base + 4.8, cap_lbl, color="#FCA5A5", fontsize=4.0 if compact else 4.8, fontweight="bold", ha="center", va="center", zorder=6)
        sma = patches.Rectangle((56.2, sma_y - 0.8), 3.6, 1.6, facecolor="#B45309", edgecolor="#FBBF24", lw=1.1, zorder=6)
        ax.add_patch(sma)
        ax.text(58.0, sma_y, "SMA", color="#FEF3C7", fontsize=4.2 if compact else 5.0, fontweight="bold", ha="center", va="center", zorder=7)
        ax.plot([59.8, 62.6], [sma_y, sma_y], color="#FBBF24", lw=2.8, solid_capstyle="round", zorder=6)
        ax.text(61.3, sma_y - 1.2, "2.4GHz\nANT", color="#FDE68A", fontsize=4.0 if compact else 4.8, fontweight="bold", ha="center", va="bottom", zorder=7)

    # CC1101 Bay details
    cc_mod = patches.Rectangle((44.8, 17.0), 10.8, 5.0, facecolor="#172A3A", edgecolor="#38BDF8", lw=1.1, ls="--", zorder=5)
    ax.add_patch(cc_mod)
    ax.text(50.2, 19.0, "CC1101 SubGHz\n(SPI2 + CS17 + GDO47)", color="#BAE6FD", fontsize=4.4 if compact else 5.3, fontweight="bold", ha="center", va="center", zorder=6)
    ax.plot([55.8, 59.5], [19.5, 19.5], color="#38BDF8", lw=2.0, ls="--", zorder=6)
    ax.text(58.2, 18.4, "SubGHz", color="#7DD3FC", fontsize=4.0 if compact else 4.8, ha="center", va="bottom", zorder=7)

    # Separation Callouts (>= 30 mm between NRF24s, >= 35 mm from ESP32 Antenna)
    ax.annotate("", xy=(42.2, 13.6), xytext=(42.2, 25.8), arrowprops=dict(arrowstyle="<->", color="#34D399", lw=1.1, ls="--"), zorder=7)
    ax.text(42.6, 14.8, ">= 33 mm", color="#6EE7B7", fontsize=4.2 if compact else 5.0, fontweight="bold", ha="left", va="center", zorder=7)
    ax.annotate("", xy=(15.5, 0.05), xytext=(41.0, 0.05), arrowprops=dict(arrowstyle="<->", color="#FBBF24", lw=1.0, ls=":"), zorder=7)
    ax.text(
        28.25,
        0.05,
        "ESP32 Ant <-> NRF24 #1: 68.6 mm (>= 35 mm req)",
        color="#FDE68A",
        fontsize=4.1 if compact else 5.0,
        fontweight="bold",
        ha="center",
        va="center",
        bbox=dict(boxstyle="round,pad=0.12", fc=BG_BOARD, ec="none", alpha=0.95),
        zorder=8,
    )

    ax.text(12.0, 35.0, "TP: 5V / 3V3 / GND / UART0 (43,44) / BOOT0", color=SILK_MUTED, fontsize=4.2 if compact else 5.1, ha="center", va="center", zorder=6)

    _draw_pads(ax, pads, is_back=False)

    # Crisp non-overlapping header pin callouts:
    # Left Header labels sit INSIDE the left side of the ESP32-S3 module (X=6.50 -> right)
    # Right Header labels sit INSIDE the right side of the ESP32-S3 module (X=16.50 -> left, clear of WROOM shield and X=19 border!)
    for p in pads:
        if p.group == "ESP32_LEFT":
            ax.text(
                p.x + 0.50,
                p.y,
                f"{p.pin_label} {p.gpio}",
                color=NET_COLORS[p.net],
                fontsize=3.2 if compact else 4.0,
                fontweight="bold",
                ha="left",
                va="center",
                zorder=10,
            )
        elif p.group == "ESP32_RIGHT":
            ax.text(
                p.x - 0.50,
                p.y,
                f"{p.pin_label} {p.gpio}",
                color=NET_COLORS[p.net],
                fontsize=3.2 if compact else 4.0,
                fontweight="bold",
                ha="right",
                va="center",
                zorder=10,
            )

    # GPIO 38 Hazard X-Mark
    ax.scatter([17], [15], s=85 if compact else 125, color="#FF2E2E", marker="x", linewidths=2.2, zorder=11)


def _draw_wire_run(ax: plt.Axes, pts: Iterable[tuple[float, float]], net: str, lw: float = 1.6, ls: str = "-") -> None:
    xs = [mirror_x(x) for x, _ in pts]
    ys = [y for _, y in pts]
    ax.plot(xs, ys, color=NET_COLORS[net], linewidth=lw, linestyle=ls, solid_capstyle="round", solid_joinstyle="round", alpha=0.92, zorder=6)


def draw_back_view(ax: plt.Axes, pads: list[PinPad], wires: list[WireRun], compact: bool = False) -> None:
    _draw_perfboard_base(ax, is_back=True, compact=compact)
    _draw_m3_holes(ax)

    for b in COMPONENTS:
        if b.category == "M3":
            continue
        mb = b.mirrored()
        rect = FancyBboxPatch(
            (mb.x0 - 0.45, mb.y0 - 0.45),
            (mb.x1 - mb.x0) + 0.9,
            (mb.y1 - mb.y0) + 0.9,
            boxstyle="round,pad=0.05,rounding_size=0.3",
            facecolor="#132230",
            edgecolor="#475569",
            linewidth=1.0,
            linestyle=":",
            alpha=0.55,
            zorder=3,
        )
        ax.add_patch(rect)

    # Point-to-Point Color-Coded Bus Routing (Front X coords mirrored via _draw_wire_run)
    for w in wires:
        _draw_wire_run(ax, w.pts, w.net, lw=w.lw, ls=w.ls)

    _draw_pads(ax, pads, is_back=True)

    # Mirrored Labels & Explicit GPIO 38 DO NOT SOLDER Warning Callout
    xb_38 = mirror_x(17)  # 42
    ax.scatter([xb_38], [15], s=130 if compact else 180, color="#FF2E2E", marker="x", linewidths=2.5, zorder=12)
    halo = patches.Circle((xb_38, 15), radius=0.85, facecolor="none", edgecolor="#FF2E2E", lw=1.8, zorder=11)
    ax.add_patch(halo)
    ax.annotate(
        "GPIO 38 (DO NOT SOLDER / OCTAL PSRAM!)",
        xy=(xb_38 - 0.85, 15),
        xytext=(xb_38 - 2.3, 14.3),
        color="#FECACA",
        fontsize=4.5 if compact else 5.6,
        fontweight="bold",
        ha="right",
        va="center",
        bbox=dict(boxstyle="round,pad=0.22", fc="#7F1D1D", ec="#EF4444", lw=1.1),
        arrowprops=dict(arrowstyle="->", color="#EF4444", lw=1.4),
        zorder=13,
    )

    for b in COMPONENTS:
        if b.category == "M3":
            continue
        mb = b.mirrored()
        cx = (mb.x0 + mb.x1) / 2
        cy = (mb.y0 + mb.y1) / 2
        if b.name == "ESP32_S3":
            ax.text(
                cx,
                cy - 7.5,
                "ESP32-S3 BACK\n(X_back=40..54)\nLeft Hdr @ X=53\nRight Hdr @ X=42",
                color="#BAE6FD",
                fontsize=4.6 if compact else 5.6,
                fontweight="bold",
                ha="center",
                va="center",
                bbox=dict(boxstyle="round,pad=0.18", fc=BG_BOARD_BACK, ec="#38BDF8", lw=0.6, alpha=0.88),
                zorder=10,
            )
        elif b.name == "NRF24_1_BAY":
            ax.text(cx - 2.0, cy, "NRF24 #1 BACK\n5V@X15, GND@X16", color="#A5F3FC", fontsize=4.4 if compact else 5.3, fontweight="bold", ha="center", va="center", zorder=8)
        elif b.name == "NRF24_2_BAY":
            ax.text(cx - 2.0, cy, "NRF24 #2 BACK\nCS41/CE42 @ X15-16", color="#A5F3FC", fontsize=4.4 if compact else 5.3, fontweight="bold", ha="center", va="center", zorder=8)
        elif b.name == "NEO6M_GPS":
            ax.text(cx, cy - 1.5, "GPS BACK\nTX->IO18 @ (32,9)", color="#FEF08A", fontsize=4.4 if compact else 5.3, fontweight="bold", ha="center", va="center", zorder=8)
        elif b.name == "DISP_SD_BAY":
            ax.text(
                cx,
                17.5,
                "SPI3 TFT (Y16) + SDMMC (Y19) BACK",
                color="#E9D5FF",
                fontsize=4.2 if compact else 5.0,
                fontweight="bold",
                ha="center",
                va="center",
                bbox=dict(boxstyle="round,pad=0.14", fc=BG_BOARD_BACK, ec="#A855F7", lw=0.5, alpha=0.90),
                zorder=10,
            )
        elif b.name == "CC1101_BAY":
            ax.text(cx - 1.5, cy, "CC1101 BACK", color="#7DD3FC", fontsize=4.4 if compact else 5.2, fontweight="bold", ha="center", va="center", zorder=8)
        elif b.name == "USB_C_EDGE":
            ax.text(cx, cy, "USB-C\nRIGHT\n(FLIPPED)", color="#7DD3FC", fontsize=4.2 if compact else 5.0, fontweight="bold", ha="center", va="center", zorder=8)


def _draw_wire_legend(ax: plt.Axes) -> None:
    ax.set_facecolor(BG_FIG)
    ax.axis("off")
    legend_items = [
        ("5V Bus (Red)", NET_COLORS["5V"], "ESP32 VIN -> NRF24 #1/#2 AMS1117 + NEO-6M VCC + IR TX"),
        ("3.3V Bus (Orange)", NET_COLORS["3V3"], "ESP32 3V3 -> TFT, SDMMC + 10k PU, NFC + 4.7k PU, CC1101, TCA9535"),
        ("GND Star Bus (Slate)", NET_COLORS["GND"], "Common Ground + 100uF/0.1uF NRF24 decoupling caps"),
        ("SPI2 RF Bus (Cyan)", NET_COLORS["SPI2"], "MOSI=11, SCK=12, MISO=13 -> NRF24 #1 + NRF24 #2 + CC1101"),
        ("SPI3 Display (Purple)", NET_COLORS["SPI3"], "CS=5, DC=6, RST=7, MOSI=15, SCK=16, T_CS=21, T_DO=39, T_IRQ=40"),
        ("SDMMC 1-Bit (Blue)", NET_COLORS["SDMMC"], "CLK=1, CMD=2, D0=4 (+10k PU), CD=47 (or CC1101 GDO0)"),
        ("I2C0 Shared (Green)", NET_COLORS["I2C0"], "SDA=8, SCL=9 (+4.7k PU) -> NFC + TCA9535 5-Button"),
        ("UART1 GPS (Gold)", NET_COLORS["GPS"], "NEO-6M TX -> GPIO 18 (Left Pin 9 @ 9600 bps, UART0 43/44 free)"),
        ("CS / CE / IRQ (Magenta)", NET_COLORS["CTRL"], "RF1:10/14 | RF2:41/42 | CC1101:17 | NFC_IRQ:3 | IR_RX:46"),
        ("FORBIDDEN (Bright Red)", NET_COLORS["FORBID"], "GPIO 38 (Right Pin 7) = Octal PSRAM Tap — NEVER SOLDER!"),
    ]
    ax.text(0.01, 0.94, "WIRE COLOR BUS & PINOUT/BOM LEGEND (6.0 x 4.0 in / 60 x 40 @ 2.54 mm)", color=SILK_WHITE, fontsize=10.5, fontweight="bold", va="top")
    for idx, (title, col, desc) in enumerate(legend_items):
        col_i = idx // 5
        row_i = idx % 5
        x0 = 0.01 + col_i * 0.50
        y0 = 0.74 - row_i * 0.16
        ax.plot([x0, x0 + 0.022], [y0, y0], color=col, lw=3.2, solid_capstyle="round", transform=ax.transAxes)
        ax.text(x0 + 0.028, y0, f"{title}: ", color=col, fontsize=8.0, fontweight="bold", va="center", transform=ax.transAxes)
        ax.text(x0 + 0.178, y0, desc, color=SILK_WHITE, fontsize=7.6, va="center", transform=ax.transAxes)


def generate_all() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    pads = build_pin_pads()
    wires = build_back_wires()
    validate_layout(COMPONENTS, pads, wires)

    # 1. Front View PNG (3600 x 2400 px @ 300 DPI)
    fig_f, ax_f = plt.subplots(figsize=(12.0, 8.0), dpi=300, facecolor=BG_FIG)
    fig_f.subplots_adjust(left=0.03, right=0.97, top=0.93, bottom=0.04)
    draw_front_view(ax_f, pads, compact=False)
    fig_f.suptitle(
        "GhostESP God Mode V2 — 6x4 Dotted PCB Front Layout (Component Side)",
        color=SILK_WHITE,
        fontsize=13,
        fontweight="bold",
        y=0.975,
    )
    fig_f.savefig(FRONT_PNG, dpi=300, facecolor=BG_FIG)
    plt.close(fig_f)

    # 2. Back View PNG (3600 x 2400 px @ 300 DPI)
    fig_b, ax_b = plt.subplots(figsize=(12.0, 8.0), dpi=300, facecolor=BG_FIG)
    fig_b.subplots_adjust(left=0.03, right=0.97, top=0.93, bottom=0.04)
    draw_back_view(ax_b, pads, wires, compact=False)
    fig_b.suptitle(
        "GhostESP God Mode V2 — 6x4 Dotted PCB Back Wiring (Mirrored Solder Side)",
        color=SILK_WHITE,
        fontsize=13,
        fontweight="bold",
        y=0.975,
    )
    fig_b.savefig(BACK_PNG, dpi=300, facecolor=BG_FIG)
    plt.close(fig_b)

    # 3. Combined Sheet PNG (5400 x 3000 px @ 300 DPI)
    fig_c = plt.figure(figsize=(18.0, 10.0), dpi=300, facecolor=BG_FIG)
    gs = fig_c.add_gridspec(2, 2, height_ratios=[3.4, 1.15], hspace=0.08, wspace=0.05, left=0.02, right=0.98, top=0.92, bottom=0.02)
    ax_cf = fig_c.add_subplot(gs[0, 0])
    ax_cb = fig_c.add_subplot(gs[0, 1])
    ax_leg = fig_c.add_subplot(gs[1, :])

    draw_front_view(ax_cf, pads, compact=True)
    draw_back_view(ax_cb, pads, wires, compact=True)
    _draw_wire_legend(ax_leg)

    fig_c.suptitle(
        "GhostESP God Mode V2 — 6x4 Perfboard Master Assembly Sheet (Front + Mirrored Back + Wiring Legend)",
        color=SILK_WHITE,
        fontsize=14,
        fontweight="bold",
        y=0.965,
    )
    fig_c.savefig(COMBINED_PNG, dpi=300, facecolor=BG_FIG)
    plt.close(fig_c)

    for path in (FRONT_PNG, BACK_PNG, COMBINED_PNG):
        with Image.open(path) as im:
            w, h = im.size
            print(f"Generated {path.relative_to(ROOT_DIR)}: {w}x{h} px ({im.mode})")
            assert w >= 2400 and h >= 1600, f"{path} below minimum 2400x1600 resolution: {w}x{h}"


if __name__ == "__main__":
    try:
        generate_all()
        print("SUCCESS: All 6x4 PCB layout validations and PNG exports passed.")
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
