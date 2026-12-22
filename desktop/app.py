"""GhostESP Command Center V5 — Industry-Grade PySide6 Engineering Suite."""

from __future__ import annotations

import csv
import math
import os
import sys
import time
from collections import deque
from pathlib import Path

# Import PySide6 BEFORE matplotlib. Matplotlib's Qt backend binds to whichever
# Qt binding is already imported; if PyQt6/PyQt5 is installed it would otherwise
# load its older Qt DLLs first and PySide6's QtCore import then fails with
# "DLL load failed ... The specified procedure could not be found".
from PySide6.QtCore import QEvent, QObject, QStringListModel, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QCompleter,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QStatusBar,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

# isort: split

import numpy as np
from database import GhostDatabase
from dsp import (
    analyze_spectrum_metrics,
    analyze_temperature_series,
    classify_ism_interference,
    estimate_ble_distance,
    process_waterfall_matrix,
    recommend_wifi_channel,
    smooth_spectrum,
)
from espsdr_client import (
    EspSdrClient,
    EspSdrSpectrumFrame,
    EspSdrStats,
    save_iq_file,
)
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
from oui import lookup_oui
from parsers import (
    GhostTelemetryParser,
    decode_mirror_pixels,
    strip_ansi,
    write_nrf24_pcap,
)
from serial_comm import GhostSDRInterface, GhostSerialTransceiver
from theme import (
    APP_STYLESHEET,
    PALETTE,
    THEME_LABELS,
    THEME_ORDER,
    apply_theme,
)
from websdr_widget import (
    WS_BORDER,
    WS_GREEN,
    WS_GREEN_SOFT,
    WS_MUTED,
    WS_PANEL,
    WS_TEXT,
    WebSdrDisplayWidget,
)

PINOUT_ROWS = [
    ("GPIO 0 / 3 / 45 / 46", "Strapping / Input", "BOOT=0, JTAG=3, VDD_SPI=45, Input-Only=46 (IR RX / NFC IRQ)", "System / Reserved"),
    ("GPIO 1 / 2 / 4 / 47", "SD Card (SDMMC / SPI3)", "1-bit SDMMC (CLK=1, CMD=2, D0=4, CD=47) or Shared SPI3 (CS=4, MISO=47)", "Configured"),
    ("GPIO 5 / 6 / 7 / 15 / 16 (+21/39/40)", "SPI3 Display + Touch", "ST7789 (CS=5, DC=6, RST=7, MOSI=15, SCK=16) + XPT2046 (T_CS=21, T_DO=39, T_IRQ=40)", "Locked"),
    ("GPIO 8 / 9", "I2C0 Primary", "Shared I2C Bus (SDA=8, SCL=9; NFC / 5-Btn IO Expander)", "Configured"),
    ("GPIO 10 / 11 / 12 / 13 / 14", "SPI2 NRF24 #1", "NRF24L01+PA+LNA #1 (CSN=10, MOSI=11, SCK=12, MISO=13, CE=14, 5V VIN)", "HW Dependent"),
    ("GPIO 41 / 42 (+11/12/13)", "SPI2 NRF24 #2", "NRF24L01+PA+LNA #2 (CSN=41, CE=42, shared SPI2 11/12/13, 5V VIN, IRQ=NC)", "HW Dependent"),
    ("GPIO 17", "UART2 TX / Future CC1101", "UART2 TX / Future CC1101 CSN", "Allocated"),
    ("GPIO 18", "GPS UART1 RX", "u-blox NEO-6M GPS RX (UART1 @ 9600 bps)", "Configured"),
    ("GPIO 19 / 20", "USB-OTG Native PHY", "USB-Serial-JTAG (COM5) & TinyUSB BadUSB/MSC", "Silicon Locked"),
    ("GPIO 27 - 32", "Internal SPI Flash", "16 MB Internal SPI Flash (DIO @ 80 MHz)", "Silicon Locked"),
    ("GPIO 33 - 38", "Octal PSRAM", "8 MB Internal Octal PSRAM (AP_3v3) — STRICTLY FORBIDDEN", "Silicon Locked"),
    ("GPIO 43 / 44", "UART0 Console", "Console UART0 (TX=43, RX=44)", "Active"),
    ("GPIO 48", "Onboard RGB", "WS2812B NeoPixel Status LED (RMT @ 800 kHz)", "Active"),
]

COMMON_COMMANDS = [
    "help", "help all", "help godmode", "chipinfo", "temp", "temp json", "temp history",
    "temp c", "temp f", "temp interval 2000", "temp reset", "selftest", "version", "mem",
    "ps", "df", "ifconfig", "uptime", "scanap", "stopscan", "list -a", "wpa3check",
    "congestion", "roguedetect start", "roguedetect status", "roguedetect stop",
    "roguedetect clear", "deauthmon start", "deauthmon status", "deauthmon stop",
    "deauthmon clear", "blescan", "bledetect", "listairtags", "listflippers",
    "nrf24lab diag", "nrf24lab diag all", "nrf24lab scan", "nrf24lab monitor",
    "nrf24lab sweep 10", "nrf24lab sweep 25 fast",
    "nrf24lab dualsweep 25", "nrf24lab dualsniff 2 26 1mbps", "nrf24lab linktest 76 20",
    "nrf24lab benchmark 100", "nrf24lab benchmark 100 all", "nrf24lab stop",
    "gpsinfo", "gpsinfo -s", "gpspin", "gpsbaud",
    "profile list", "profile apply 0", "profile apply 1", "profile apply 2",
    "ghost status", "ghost radar", "ghost achievements", "ghost version",
    "sd status", "sd list", "badusb list", "usbkbd status", "irpin", "nfctest", "coredump",
    "sdrboot", "sdrboot status",
]

# Page metadata drives the grouped sidebar, page headers and breadcrumbs.
# Order is fixed: stack index == page index == nav_buttons index.
VIEW_META = [
    ("Dashboard", "OPERATIONS", "◆", "Mission overview — silicon vitals, RF front-end state and live telemetry."),
    ("Device & Serial", "DEVICE", "⌁", "Serial link health, silicon identity and board-level diagnostics."),
    ("Hardware Pinout", "DEVICE", "⊞", "Verified ESP32-S3 pin authority and live hardware self-test."),
    ("Temperature Monitor", "DEVICE", "◐", "ESP32-S3 internal die temperature with live trend analysis."),
    ("Screen Mirror", "DEVICE", "▣", "Native 240×320 ST7789 frame mirror with D-pad control."),
    ("RGB LED Control", "DEVICE", "◉", "WS2812B status LED effects, colour mixer and brightness."),
    ("Wi-Fi Discovery", "WIRELESS", "≋", "802.11 AP discovery, WPA3 audit and channel congestion analysis."),
    ("Rogue & Deauth", "WIRELESS", "⚠", "Rogue AP detection and deauthentication frame monitoring."),
    ("BLE Lab", "WIRELESS", "◈", "NimBLE advertiser scanning, proximity DSP and tracker detection."),
    ("NRF24 RF Spectrum", "RF LAB", "∿", "Dual NRF24L01 real-time 2.4 GHz spectrum analysis."),
    ("NRF24 Waterfall", "RF LAB", "▥", "Time-frequency spectrogram with synchronised power trace."),
    ("NRF24 Signal Capture", "RF LAB", "⟐", "2.4 GHz packet capture, protocol decode and PCAP export."),
    ("ESP-WebSDR (2.4 GHz)", "RF LAB", "∿", "Native ESPARGOS/esp-sdr dual-boot spectrum, waterfall & raw IQ capture."),
    ("IR / NFC / Sub-GHz", "RF LAB", "◇", "Peripheral controls for infrared, NFC and sub-GHz modules."),
    ("BadUSB / USB HID", "TOOLS", "⇥", "USB-OTG HID laboratory guarded by explicit confirmation."),
    ("SD & PCAP Storage", "TOOLS", "▦", "FATFS storage browser and PCAP capture management."),
    ("Profiles & Config", "TOOLS", "⚙", "Pre-tuned research profiles and runtime configuration."),
    ("Memory & RTOS", "TOOLS", "◫", "FreeRTOS task telemetry, heap usage and coredump audit."),
    ("Timeline & Alerts", "DATA", "☰", "Unified security timeline, alert rules and session export."),
    ("Command Console", "DATA", "›_", "ANSI-cleaned CLI with autocomplete and command history."),
    ("Help & V5 Audit", "DATA", "?", "Firmware reference, capability notes and audit trail."),
]

NAV_GROUPS = ["OPERATIONS", "DEVICE", "WIRELESS", "RF LAB", "TOOLS", "DATA"]


def _resolve_default_db_path() -> str:
    """Resolve a writable default SQLite telemetry path (frozen-safe)."""
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        probe = exe_dir / ".ghost_write_test"
        try:
            probe.write_text("", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return str(exe_dir / "ghost_telemetry.db")
        except OSError:
            fallback_dir = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "GhostESP"
            fallback_dir.mkdir(parents=True, exist_ok=True)
            return str(fallback_dir / "ghost_telemetry.db")
    return "ghost_telemetry.db"


class SerialSignals(QObject):
    """Thread-safe Qt signal bridge from serial background threads to UI."""
    line_received = Signal(str)
    status_changed = Signal(bool, str)
    mirror_packet = Signal(int, int, int, int, int, bytes)
    sdr_spectrum = Signal(object)
    sdr_stats = Signal(object)
    sdr_status = Signal(str)
    sdr_error = Signal(str)


class MplChartWidget(QWidget):
    """Dark-themed Matplotlib canvas wrapper."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.figure = Figure(figsize=(6, 2.8), dpi=100, facecolor=PALETTE["bg_surface"])
        self.canvas = FigureCanvas(self.figure)
        self.canvas.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.canvas.setMinimumSize(200, 140)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.ax = self.figure.add_subplot(111)
        self.title = title
        self._style_axes()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.canvas)

    def _style_axes(self) -> None:
        self.ax.set_facecolor(PALETTE["bg_console"])
        self.ax.set_title(self.title, color=PALETTE["accent_cyan"], fontsize=10, fontweight="bold")
        self.ax.tick_params(colors=PALETTE["text_secondary"], labelsize=8)
        for spine in self.ax.spines.values():
            spine.set_color(PALETTE["border_subtle"])
        self.ax.grid(True, color=PALETTE["border_subtle"], linestyle="--", linewidth=0.5, alpha=0.7)
        self.figure.subplots_adjust(left=0.06, right=0.985, top=0.91, bottom=0.10)

    def restyle(self) -> None:
        """Re-apply the active palette colours without rebuilding the plot."""
        self.figure.set_facecolor(PALETTE["bg_surface"])
        self.ax.set_facecolor(PALETTE["bg_console"])
        self.ax.title.set_color(PALETTE["accent_cyan"])
        self.ax.tick_params(colors=PALETTE["text_secondary"], labelsize=8)
        for spine in self.ax.spines.values():
            spine.set_color(PALETTE["border_subtle"])
        self.ax.grid(True, color=PALETTE["border_subtle"], linestyle="--", linewidth=0.5, alpha=0.7)
        self.canvas.draw_idle()


def make_card(title: str) -> tuple[QFrame, QVBoxLayout]:
    card = QFrame()
    card.setObjectName("Card")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(14, 12, 14, 13)
    layout.setSpacing(8)
    head = QHBoxLayout()
    head.setSpacing(7)
    mark = QLabel("◆")
    mark.setObjectName("SectionMark")
    mark.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    lbl = QLabel(title.upper())
    lbl.setObjectName("SectionTitle")
    lbl.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
    head.addWidget(mark, 0, Qt.AlignmentFlag.AlignVCenter)
    head.addWidget(lbl, 0, Qt.AlignmentFlag.AlignVCenter)
    head.addStretch(1)
    layout.addLayout(head)
    return card, layout


def make_kpi(label: str, default_val: str = "--", accent: str = "primary") -> tuple[QFrame, QLabel]:
    card = QFrame()
    card.setObjectName("KpiCard")
    card.setProperty("accent", accent)
    layout = QVBoxLayout(card)
    layout.setContentsMargins(14, 11, 14, 11)
    layout.setSpacing(4)
    hdr = QLabel(label.upper())
    hdr.setObjectName("KpiLabel")
    val = QLabel(default_val)
    val.setObjectName("MetricValue")
    val.setProperty("accent", accent)
    layout.addWidget(hdr)
    layout.addWidget(val)
    return card, val


def make_scroll_card(title: str) -> tuple[QFrame, QVBoxLayout]:
    """Card whose body scrolls — ideal for dense instrument control rails."""
    card = QFrame()
    card.setObjectName("Card")
    outer = QVBoxLayout(card)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    inner = QWidget()
    inner.setObjectName("RailInner")
    layout = QVBoxLayout(inner)
    layout.setContentsMargins(14, 12, 14, 13)
    layout.setSpacing(8)
    head = QHBoxLayout()
    head.setSpacing(7)
    mark = QLabel("◆")
    mark.setObjectName("SectionMark")
    lbl = QLabel(title.upper())
    lbl.setObjectName("SectionTitle")
    head.addWidget(mark, 0, Qt.AlignmentFlag.AlignVCenter)
    head.addWidget(lbl, 0, Qt.AlignmentFlag.AlignVCenter)
    head.addStretch(1)
    layout.addLayout(head)
    scroll.setWidget(inner)
    outer.addWidget(scroll)
    return card, layout


class GhostCommandCenterWindow(QMainWindow):
    """Main GhostESP Command Center desktop window."""

    def __init__(self, db_path: str = "ghost_telemetry.db") -> None:
        super().__init__()
        self.setWindowTitle("GhostESP Command Center V5 · 7Semi ESP32-S3-WROOM-1-N16R8")
        self.resize(1520, 940)
        self.setMinimumSize(1180, 720)
        self.setStyleSheet(APP_STYLESHEET)

        self.db = GhostDatabase(db_path=db_path)
        self.parser = GhostTelemetryParser()
        self.sdr = GhostSDRInterface()
        self.signals = SerialSignals()
        self.signals.line_received.connect(self._on_serial_line_ui)
        self.signals.status_changed.connect(self._on_status_changed_ui)
        self.signals.mirror_packet.connect(self._on_mirror_packet_ui)
        self.signals.sdr_spectrum.connect(self._on_espsdr_spectrum_ui)
        self.signals.sdr_stats.connect(self._on_espsdr_stats_ui)
        self.signals.sdr_status.connect(self._on_espsdr_status_ui)
        self.signals.sdr_error.connect(self._on_espsdr_error_ui)

        self.espsdr = EspSdrClient(
            on_spectrum=self._on_espsdr_spectrum_bg,
            on_stats=self.signals.sdr_stats.emit,
            on_status=self.signals.sdr_status.emit,
            on_error=self.signals.sdr_error.emit,
        )
        self._sdr_gain_timer = QTimer(self)
        self._sdr_gain_timer.setSingleShot(True)
        self._sdr_gain_timer.setInterval(100)
        self._sdr_gain_timer.timeout.connect(self._espsdr_apply_gain)
        self._sdr_frame_count: int = 0
        self._sdr_rate_ts: float = time.monotonic()
        self._sdr_rate_frames: int = 0
        self._sdr_rate_bytes: int = 0
        self._sdr_last_spec_rate: float = 0.0
        self._sdr_last_kbs: float = 0.0
        self._sdr_last_stats: EspSdrStats | None = None
        self._last_iq_samples = None
        self._nrf_spec_count: int = 0

        self.serial = GhostSerialTransceiver(
            on_line_callback=self.signals.line_received.emit,
            on_status_callback=self.signals.status_changed.emit,
            on_mirror_callback=self.signals.mirror_packet.emit,
        )

        self.session_id: int | None = None
        self.known_aps: dict[str, int] = {}
        self.known_bles: dict[str, int] = {}
        self.temp_points: deque = deque(maxlen=120)
        self.sweep_bins: dict[int, int] = {}
        self.nrf_peak_hold: dict[int, int] = {}
        self.nrf_ema_state = None
        self.nrf_waterfall_history: deque = deque(maxlen=120)
        self.wifi_aps_cache: dict[str, dict] = {}
        self.foxhunt_target: str = ""
        self.nrf_pkt_counter: int = 0
        self._nrf_detect_seen_in_sweep: bool = False
        self.cmd_history: list[str] = []
        self._history_idx: int = -1
        self.nav_buttons: list[QPushButton] = []
        self._nav_entries: list[tuple[int, QPushButton, str]] = []
        self._nav_section_labels: dict[str, QLabel] = {}
        self._active_page: int = 0
        self._last_cmd: str = ""
        self._wardrive_active: bool = False
        self._wardrive_path: str = ""
        self._wardrive_mode: str = ""
        self._wardrive_rows: int = 0

        self._f11_shortcut = QShortcut(QKeySequence(Qt.Key.Key_F11), self)
        self._f11_shortcut.activated.connect(self._toggle_fullscreen)

        self.temp_poll_timer = QTimer(self)
        self.temp_poll_timer.timeout.connect(self._poll_temperature)
        self.nrf_live_timer = QTimer(self)
        self.nrf_live_timer.timeout.connect(self._poll_nrf_sweep)
        self._profile_refresh_timer = QTimer(self)
        self._profile_refresh_timer.setSingleShot(True)
        self._profile_refresh_timer.timeout.connect(
            lambda: self.serial.running and self._send_cmd("profile list")
        )

        self._build_ui()
        for tbl in self.findChildren(QTableWidget):
            tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._refresh_ports()
        self._load_persisted_snapshot()

    def _build_top_bar(self, root_layout: QVBoxLayout) -> None:
        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        top_bar.setFixedHeight(64)
        tb = QHBoxLayout(top_bar)
        tb.setContentsMargins(18, 8, 18, 8)
        tb.setSpacing(12)

        self.btn_toggle_sidebar = QPushButton("☰")
        self.btn_toggle_sidebar.setObjectName("GhostBtn")
        self.btn_toggle_sidebar.setFixedWidth(34)
        self.btn_toggle_sidebar.setToolTip("Collapse / expand sidebar (Ctrl+B)")
        self.btn_toggle_sidebar.clicked.connect(self._toggle_sidebar)
        tb.addWidget(self.btn_toggle_sidebar, 0, Qt.AlignmentFlag.AlignVCenter)
        self._sidebar_shortcut = QShortcut(QKeySequence("Ctrl+B"), self)
        self._sidebar_shortcut.activated.connect(self._toggle_sidebar)

        mark = QLabel("◈")
        mark.setObjectName("BrandMark")
        tb.addWidget(mark, 0, Qt.AlignmentFlag.AlignVCenter)

        brand_box = QVBoxLayout()
        brand_box.setSpacing(0)
        brand_title = QLabel("GHOSTESP")
        brand_title.setObjectName("BrandTitle")
        brand_sub = QLabel("COMMAND CENTER · V5")
        brand_sub.setObjectName("BrandSub")
        brand_box.addWidget(brand_title)
        brand_box.addWidget(brand_sub)
        tb.addLayout(brand_box)

        divider = QFrame()
        divider.setObjectName("TopDivider")
        tb.addWidget(divider, 0, Qt.AlignmentFlag.AlignVCenter)

        hw_lbl = QLabel("ESP32-S3 · N16R8")
        hw_lbl.setObjectName("HardwareChip")
        tb.addWidget(hw_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
        tb.addStretch(1)

        def field(text: str, widget: QWidget) -> QWidget:
            box = QWidget()
            v = QVBoxLayout(box)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(1)
            lbl = QLabel(text)
            lbl.setObjectName("FieldLabel")
            v.addWidget(lbl)
            v.addWidget(widget)
            return box

        self.theme_combo = QComboBox()
        self.theme_combo.setMinimumWidth(150)
        for key in THEME_ORDER:
            self.theme_combo.addItem(THEME_LABELS[key], userData=key)
        self.theme_combo.currentIndexChanged.connect(self._on_theme_selected)
        tb.addWidget(field("PALETTE", self.theme_combo), 0, Qt.AlignmentFlag.AlignVCenter)

        self.port_combo = QComboBox()
        self.port_combo.setMinimumWidth(170)
        tb.addWidget(field("PORT", self.port_combo), 0, Qt.AlignmentFlag.AlignVCenter)

        self.baud_combo = QComboBox()
        self.baud_combo.addItems(["115200", "460800", "921600"])
        self.baud_combo.setMinimumWidth(96)
        tb.addWidget(field("BAUD", self.baud_combo), 0, Qt.AlignmentFlag.AlignVCenter)

        btn_refresh = QPushButton("Refresh")
        btn_refresh.setObjectName("GhostBtn")
        btn_refresh.setToolTip("Re-scan available serial ports")
        btn_refresh.clicked.connect(self._refresh_ports)
        tb.addWidget(btn_refresh, 0, Qt.AlignmentFlag.AlignBottom)

        self.btn_connect = QPushButton("CONNECT")
        self.btn_connect.setObjectName("PrimaryBtn")
        self.btn_connect.setMinimumWidth(112)
        self.btn_connect.clicked.connect(self._toggle_connect)
        tb.addWidget(self.btn_connect, 0, Qt.AlignmentFlag.AlignBottom)

        self.conn_badge = QLabel("OFFLINE")
        self.conn_badge.setObjectName("BadgeOffline")
        tb.addWidget(self.conn_badge, 0, Qt.AlignmentFlag.AlignBottom)
        root_layout.addWidget(top_bar)

    def _build_sidebar(self, body: QHBoxLayout) -> None:
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(252)
        self.sidebar = sidebar
        sb_wrap = QVBoxLayout(sidebar)
        sb_wrap.setContentsMargins(0, 0, 0, 0)
        sb_wrap.setSpacing(0)

        search_wrap = QWidget()
        search_lay = QVBoxLayout(search_wrap)
        search_lay.setContentsMargins(12, 14, 12, 6)
        self.nav_search = QLineEdit()
        self.nav_search.setObjectName("NavSearch")
        self.nav_search.setPlaceholderText("Search modules…  (Ctrl+K)")
        self.nav_search.setClearButtonEnabled(True)
        self.nav_search.textChanged.connect(self._filter_nav)
        search_lay.addWidget(self.nav_search)
        self.nav_search_shortcut = QShortcut(QKeySequence("Ctrl+K"), self)
        self.nav_search_shortcut.activated.connect(self._focus_nav_search)
        sb_wrap.addWidget(search_wrap)

        self.nav_scroll = QScrollArea()
        self.nav_scroll.setWidgetResizable(True)
        self.nav_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sb_inner = QWidget()
        sb_inner.setObjectName("SidebarInner")
        self.sb_layout = QVBoxLayout(sb_inner)
        self.sb_layout.setContentsMargins(0, 2, 0, 8)
        self.sb_layout.setSpacing(1)
        self.nav_scroll.setWidget(sb_inner)
        sb_wrap.addWidget(self.nav_scroll, 1)

        footer_wrap = QWidget()
        footer_lay = QVBoxLayout(footer_wrap)
        footer_lay.setContentsMargins(10, 6, 10, 12)
        self.nav_footer = QLabel()
        self.nav_footer.setObjectName("NavFooter")
        self.nav_footer.setTextFormat(Qt.TextFormat.RichText)
        self.nav_footer.setWordWrap(True)
        footer_lay.addWidget(self.nav_footer)
        sb_wrap.addWidget(footer_wrap)

        body.addWidget(sidebar)

    def _toggle_sidebar(self) -> None:
        if hasattr(self, "sidebar"):
            vis = not self.sidebar.isVisible()
            self.sidebar.setVisible(vis)
            if hasattr(self, "btn_toggle_sidebar"):
                self.btn_toggle_sidebar.setText("☰" if vis else "▸")

    def _focus_nav_search(self) -> None:
        if hasattr(self, "sidebar") and not self.sidebar.isVisible():
            self._toggle_sidebar()
        self.nav_search.setFocus()

    def _build_sidebar_nav(self) -> None:
        for group in NAV_GROUPS:
            label = QLabel(group)
            label.setObjectName("NavSection")
            self.sb_layout.addWidget(label)
            self._nav_section_labels[group] = label
            for idx, meta in enumerate(VIEW_META):
                if meta[1] != group:
                    continue
                name, _category, icon, _subtitle = meta
                btn = QPushButton(f"{icon}   {name}")
                btn.setObjectName("NavBtn")
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setToolTip(f"{idx + 1:02d} · {name}")
                btn.clicked.connect(lambda _=False, i=idx: self._switch_page(i))
                self.sb_layout.addWidget(btn)
                self.nav_buttons[idx] = btn
                self._nav_entries.append((idx, btn, group))
        self.sb_layout.addStretch(1)

    def _filter_nav(self, text: str) -> None:
        def squash(value: str) -> str:
            return value.lower().replace(" ", "").replace("-", "").replace("/", "").replace("_", "")

        needle = squash(text.strip())
        populated: set[str] = set()
        for idx, btn, group in self._nav_entries:
            meta = VIEW_META[idx]
            haystack = squash(f"{meta[0]} {meta[1]} {btn.text()}")
            match = not needle or needle in haystack
            btn.setVisible(match)
            if match:
                populated.add(group)
        for group, label in self._nav_section_labels.items():
            label.setVisible(group in populated)

    def _wrap_page(self, index: int, meta: tuple[str, str, str, str], content: QWidget) -> QWidget:
        name, category, _icon, subtitle = meta
        page = QWidget()
        page.setObjectName("Page")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(22, 16, 22, 18)
        lay.setSpacing(14)

        header = QFrame()
        header.setObjectName("PageHeader")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(0, 0, 0, 10)
        hl.setSpacing(14)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        eyebrow = QLabel(f"{category}   ·   MODULE {index + 1:02d} / {len(VIEW_META)}")
        eyebrow.setObjectName("Eyebrow")
        title = QLabel(name)
        title.setObjectName("PageTitle")
        desc = QLabel(subtitle)
        desc.setObjectName("PageSubtitle")
        desc.setWordWrap(True)
        text_col.addWidget(eyebrow)
        text_col.addWidget(title)
        text_col.addWidget(desc)
        hl.addLayout(text_col, 1)

        chip = QLabel(f"●  {category}")
        chip.setObjectName("SectionChip")
        chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hl.addWidget(chip, 0, Qt.AlignmentFlag.AlignTop)
        lay.addWidget(header)

        if content.layout() is not None:
            content.layout().setContentsMargins(0, 0, 0, 0)
        lay.addWidget(content, 1)
        return page

    def _on_theme_selected(self, index: int) -> None:
        key = self.theme_combo.itemData(index) or THEME_ORDER[0]
        self._apply_theme(str(key))

    def _apply_theme(self, key: str) -> None:
        self.setStyleSheet(apply_theme(key))
        for widget in self.findChildren(QWidget):
            widget.style().unpolish(widget)
            widget.style().polish(widget)
        for chart in self.findChildren(MplChartWidget):
            chart.restyle()
        if hasattr(self, "nrf_wf_figure"):
            self.nrf_wf_figure.set_facecolor(PALETTE["bg_surface"])
            self._redraw_nrf_waterfall()
        if hasattr(self, "nrf_websdr"):
            self.nrf_ema_state = None
            self._redraw_nrf_chart()
        if hasattr(self, "temp_chart"):
            self._redraw_temp_chart()
        if hasattr(self, "rgb_sliders"):
            self._update_rgb_preview()
        self._update_nav_footer()
        self.status_bar.showMessage(f"Palette applied · {THEME_LABELS.get(key, key)}", 4000)

    def _update_nav_footer(self) -> None:
        if not hasattr(self, "nav_footer"):
            return
        _name, _category, _icon, _subtitle = VIEW_META[self._active_page]
        live = bool(self.serial.running)
        dot = PALETTE["accent_primary"] if live else PALETTE["text_muted"]
        state = "LIVE" if live else "OFFLINE"
        self.nav_footer.setText(
            f"<span style='color:{dot};'>●</span> <b>{VIEW_META[self._active_page][0]}</b><br/>"
            f"<span style='color:{PALETTE['text_muted']};'>Module {self._active_page + 1:02d} / {len(VIEW_META)} · {state}</span>"
        )

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self._build_top_bar(root_layout)

        # Workspace: grouped sidebar + stacked module views
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self._build_sidebar(body)

        self.stack = QStackedWidget()
        body.addWidget(self.stack, 1)
        root_layout.addLayout(body, 1)

        builders = [
            self._view_dashboard,
            self._view_serial,
            self._view_hardware,
            self._view_temperature,
            self._view_screen_mirror,
            self._view_rgb_led,
            self._view_wifi,
            self._view_security,
            self._view_ble,
            self._view_nrf24_spectrum,
            self._view_nrf24_waterfall,
            self._view_nrf24_capture,
            self._view_sdr,
            self._view_rf_misc,
            self._view_usb,
            self._view_storage,
            self._view_profiles,
            self._view_system_health,
            self._view_timeline,
            self._view_console,
            self._view_help,
        ]
        self.nav_buttons = [None] * len(builders)  # type: ignore[list-item]
        for idx, builder in enumerate(builders):
            content = builder()
            self.stack.addWidget(self._wrap_page(idx, VIEW_META[idx], content))
        self._build_sidebar_nav()
        self._switch_page(0)

        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage(
            "Ready · select a port (COM5 USB-JTAG or COM6 UART) and click CONNECT to open the telemetry link."
        )

    def _switch_page(self, index: int) -> None:
        self._active_page = index
        self.stack.setCurrentIndex(index)
        for i, btn in enumerate(self.nav_buttons):
            if btn is None:
                continue
            btn.setProperty("active", "true" if i == index else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        self._update_nav_footer()
        active = self.nav_buttons[index] if index < len(self.nav_buttons) else None
        if active is not None and hasattr(self, "nav_scroll"):
            self.nav_scroll.ensureWidgetVisible(active, 0, 60)

    # ---------------- 21 Structured Engineering Views ----------------

    def _view_dashboard(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(12)

        grid = QGridLayout()
        grid.setSpacing(10)
        c1, self.kpi_temp = make_kpi("Silicon Die Temp", "--.- C", "amber")
        c2, self.kpi_sram = make_kpi("Internal SRAM Free", "-- KB", "green")
        c3, self.kpi_psram = make_kpi("Octal PSRAM Free", "-- MB", "cyan")
        c4, self.kpi_aps = make_kpi("Discovered APs", "0", "primary")
        c5, self.kpi_ble = make_kpi("BLE Advertisers", "0", "purple")
        c6, self.kpi_threats = make_kpi("Rogue / Deauth Alerts", "0 / 0 fps", "red")
        for col, card in enumerate((c1, c2, c3, c4, c5, c6)):
            grid.addWidget(card, 0, col)
            grid.setColumnStretch(col, 1)
        lay.addLayout(grid)

        mid = QHBoxLayout()
        mid.setSpacing(12)

        act_card, act_lay = make_card("Quick Hardware & Security Workflows")
        act_grid = QGridLayout()
        act_grid.setSpacing(8)
        actions = [
            ("Read Die Temp (JSON)", "temp json", "PrimaryBtn"),
            ("Run Self-Test", "selftest", ""),
            ("Start Wi-Fi Scan", "scanap", ""),
            ("Stop Scan", "stopscan", ""),
            ("Start BLE Detect", "bledetect", ""),
            ("Rogue Status", "roguedetect status", ""),
            ("Deauth Status", "deauthmon status", ""),
            ("Profiles List", "profile list", ""),
        ]
        for i, (label, cmd, obj) in enumerate(actions):
            b = QPushButton(label)
            if obj:
                b.setObjectName(obj)
            b.clicked.connect(lambda _=False, c=cmd: self._send_cmd(c))
            act_grid.addWidget(b, i // 4, i % 4)
        for col in range(4):
            act_grid.setColumnStretch(col, 1)
        act_lay.addLayout(act_grid)

        self.dash_nrf_lbl = QLabel("NRF24 R1 (CS10): UNPROBED  ·  R2 (CS41): UNPROBED")
        self.dash_nrf_lbl.setObjectName("Readout")
        act_lay.addWidget(self.dash_nrf_lbl)

        nrf_row = QHBoxLayout()
        nrf_row.setSpacing(8)
        for label, cmd in (
            ("Dual Diag (R1+R2)", "nrf24lab diag all"),
            ("Dual Split Sweep", "nrf24lab dualsweep 25"),
            ("Passive Band Scan", "nrf24lab scan 25"),
            ("RF Link Test", "nrf24lab linktest 76 20"),
        ):
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, c=cmd: self._send_cmd(c))
            nrf_row.addWidget(b)
        b_open_nrf = QPushButton("Open NRF24 Lab")
        b_open_nrf.setObjectName("PrimaryBtn")
        b_open_nrf.clicked.connect(lambda: self._switch_page(9))
        nrf_row.addWidget(b_open_nrf)
        act_lay.addLayout(nrf_row)

        wd_row = QHBoxLayout()
        wd_row.setSpacing(8)
        wd_lbl = QLabel("WARDRIVING:")
        wd_lbl.setObjectName("FieldLabel")
        wd_row.addWidget(wd_lbl)
        self.wd_mode_combo = QComboBox()
        self.wd_mode_combo.addItems(["Wi-Fi (startwd)", "BLE (blewardriving)", "Dual Wi-Fi + BLE (dualwd)"])
        wd_row.addWidget(self.wd_mode_combo)
        self.wd_start_btn = QPushButton("Start Wardriving (Laptop CSV)")
        self.wd_start_btn.setObjectName("PrimaryBtn")
        self.wd_start_btn.clicked.connect(self._start_wardriving_ui)
        wd_row.addWidget(self.wd_start_btn)
        self.wd_stop_btn = QPushButton("Stop Wardriving")
        self.wd_stop_btn.setObjectName("DangerBtn")
        self.wd_stop_btn.clicked.connect(self._stop_wardriving_ui)
        wd_row.addWidget(self.wd_stop_btn)
        act_lay.addLayout(wd_row)

        self.dash_wd_lbl = QLabel("Wardriving: IDLE (standalone ESP32 saves to SD card; connected app saves to laptop)")
        self.dash_wd_lbl.setObjectName("ReadoutMuted")
        self.dash_wd_lbl.setWordWrap(True)
        act_lay.addWidget(self.dash_wd_lbl)
        mid.addWidget(act_card, 3)

        status_card, status_lay = make_card("Link & Session Status")
        status_card.setMinimumWidth(250)
        link_lbl = QLabel("SERIAL LINK")
        link_lbl.setObjectName("FieldLabel")
        self.dash_link_lbl = QLabel("○  OFFLINE — no active session")
        self.dash_link_lbl.setObjectName("ReadoutAccentStrong")
        self.dash_link_lbl.setWordWrap(True)
        store_lbl = QLabel("TELEMETRY STORE")
        store_lbl.setObjectName("FieldLabel")
        self.dash_store_lbl = QLabel("SQLite WAL · ghost_telemetry.db")
        self.dash_store_lbl.setObjectName("Readout")
        self.dash_store_lbl.setWordWrap(True)
        profile_lbl = QLabel("PROFILE")
        profile_lbl.setObjectName("FieldLabel")
        self.dash_profile_lbl = QLabel("Auto profile scan queued on connect")
        self.dash_profile_lbl.setObjectName("ReadoutMuted")
        self.dash_profile_lbl.setWordWrap(True)
        status_lay.addWidget(link_lbl)
        status_lay.addWidget(self.dash_link_lbl)
        status_lay.addSpacing(4)
        status_lay.addWidget(store_lbl)
        status_lay.addWidget(self.dash_store_lbl)
        status_lay.addSpacing(4)
        status_lay.addWidget(profile_lbl)
        status_lay.addWidget(self.dash_profile_lbl)
        status_lay.addStretch(1)
        mid.addWidget(status_card, 1)
        lay.addLayout(mid)

        feed_card, feed_lay = make_card("Live Operational Telemetry Feed")
        self.dash_log = QPlainTextEdit()
        self.dash_log.setReadOnly(True)
        self.dash_log.setMaximumBlockCount(400)
        self.dash_log.setPlaceholderText("Connect a device to stream live telemetry, alerts and command output…")
        feed_lay.addWidget(self.dash_log)
        lay.addWidget(feed_card, 1)
        return w

    def _view_serial(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)
        card, cl = make_card("Serial Link Diagnostics & Silicon Identity")
        btns = QHBoxLayout()
        for label, cmd in [
            ("chipinfo", "chipinfo"),
            ("version", "version"),
            ("uuid", "uuid"),
            ("macaddr", "macaddr all"),
            ("uptime", "uptime"),
            ("Hardware Reset (DTR/RTS Low)", "__dtr_low"),
        ]:
            b = QPushButton(label)
            if cmd == "__dtr_low":
                b.setToolTip("Deasserts DTR/RTS lines (triggers USB_UART_CHIP_RESET on ESP32-S3)")
                b.clicked.connect(self._hardware_reset_dtr_rts)
            else:
                b.clicked.connect(lambda _=False, c=cmd: self._send_cmd(c))
            btns.addWidget(b)
        btns.addStretch(1)
        cl.addLayout(btns)
        self.serial_log = QPlainTextEdit()
        self.serial_log.setReadOnly(True)
        self.serial_log.setMaximumBlockCount(1000)
        self.serial_log.setPlaceholderText("Silicon identity, uptime, MAC and reset diagnostics appear here…")
        cl.addWidget(self.serial_log)
        lay.addWidget(card)
        return w

    def _view_hardware(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)

        p_card, pl = make_card("7Semi ESP32-S3-WROOM-1-N16R8 Verified Pin Authority")
        tbl = QTableWidget(len(PINOUT_ROWS), 4)
        tbl.setHorizontalHeaderLabels(["GPIO Pins", "Subsystem", "Assignment", "Lock Status"])
        tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for r, row in enumerate(PINOUT_ROWS):
            for c, val in enumerate(row):
                tbl.setItem(r, c, QTableWidgetItem(val))
        pl.addWidget(tbl)
        lay.addWidget(p_card, 1)

        s_card, sl = make_card("Live Automated Self-Test (`selftest`)")
        selftest_row = QHBoxLayout()
        b = QPushButton("Execute Live Hardware Self-Test")
        b.setObjectName("PrimaryBtn")
        b.setMaximumWidth(320)
        b.clicked.connect(lambda: self._send_cmd("selftest"))
        selftest_row.addWidget(b)
        selftest_row.addStretch(1)
        sl.addLayout(selftest_row)
        self.selftest_table = QTableWidget(0, 4)
        self.selftest_table.setHorizontalHeaderLabels(["Subsystem", "Diagnostic Test", "Result", "Details"])
        self.selftest_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        sl.addWidget(self.selftest_table)
        lay.addWidget(s_card, 1)
        return w

    def _view_temperature(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)

        ctl_card, ctl_lay = make_card("ESP32 Chip Internal Temperature Monitor")
        row = QHBoxLayout()
        self.temp_now_lbl = QLabel("--.- C (--.- F)")
        self.temp_now_lbl.setObjectName("TempValue")
        row.addWidget(self.temp_now_lbl)
        row.addStretch(1)

        b_sample = QPushButton("Sample Now")
        b_sample.setObjectName("PrimaryBtn")
        b_sample.clicked.connect(lambda: self._send_cmd("temp json"))
        row.addWidget(b_sample)

        b_c = QPushButton("Unit: C")
        b_c.clicked.connect(lambda: self._send_cmd("temp c"))
        b_f = QPushButton("Unit: F")
        b_f.clicked.connect(lambda: self._send_cmd("temp f"))
        b_rst = QPushButton("Reset Stats")
        b_rst.clicked.connect(self._reset_temp)
        b_exp = QPushButton("Export CSV")
        b_exp.clicked.connect(self._export_temp_csv)
        row.addWidget(b_c)
        row.addWidget(b_f)
        row.addWidget(b_rst)
        row.addWidget(b_exp)

        self.auto_temp_chk = QCheckBox("Auto-Poll")
        self.auto_temp_chk.toggled.connect(self._toggle_temp_poll)
        self.temp_poll_spin = QSpinBox()
        self.temp_poll_spin.setRange(500, 60000)
        self.temp_poll_spin.setValue(2000)
        self.temp_poll_spin.setSuffix(" ms")
        self.temp_poll_spin.valueChanged.connect(self._on_temp_interval_changed)
        row.addWidget(self.auto_temp_chk)
        row.addWidget(self.temp_poll_spin)
        ctl_lay.addLayout(row)

        self.temp_stats_lbl = QLabel("Min: -- | Max: -- | Avg: -- | HW Range: -10..80 C | Samples: 0")
        self.temp_stats_lbl.setObjectName("Readout")
        ctl_lay.addWidget(self.temp_stats_lbl)
        lay.addWidget(ctl_card)

        self.temp_chart = MplChartWidget("ESP32-S3 Die Temperature (C)")
        lay.addWidget(self.temp_chart, 1)
        return w

    def _view_screen_mirror(self) -> QWidget:
        w = QWidget()
        w.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        w.installEventFilter(self)
        self.mirror_page = w
        lay = QHBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(12)

        self.mirror_w = 240
        self.mirror_h = 320
        self.mirror_swap = False
        self.mirror_smooth = False
        self.mirror_frames = 0
        self.mirror_img = QImage(self.mirror_w, self.mirror_h, QImage.Format.Format_RGB888)
        self.mirror_img.fill(QColor(PALETTE["bg_console"]))

        canvas_wrap = QFrame()
        canvas_wrap.setObjectName("Card")
        c_lay = QVBoxLayout(canvas_wrap)
        c_lay.setContentsMargins(8, 8, 8, 8)
        self.mirror_canvas = QLabel()
        self.mirror_canvas.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.mirror_canvas.setObjectName("MirrorCanvas")
        self.mirror_canvas.setMinimumSize(1, 1)
        self.mirror_canvas.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        c_lay.addWidget(self.mirror_canvas, 1)
        self.mirror_info_lbl = QLabel("Resolution: 240x320 (ST7789 Ready) | Frames: 0 | Mode: Sharp (1:1)")
        self.mirror_info_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.mirror_info_lbl.setObjectName("Readout")
        c_lay.addWidget(self.mirror_info_lbl)
        lay.addWidget(canvas_wrap, 1)

        ctrl = QFrame()
        ctrl.setObjectName("Card")
        ctrl.setFixedWidth(220)
        cl = QVBoxLayout(ctrl)
        cl.setContentsMargins(12, 12, 12, 12)
        cl.setSpacing(10)
        hdr = QLabel("CONTROLS")
        hdr.setObjectName("SectionTitle")
        hdr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cl.addWidget(hdr)

        dpad = QGridLayout()
        dpad.setSpacing(6)
        btn_up = QPushButton("▲")
        btn_left = QPushButton("◀")
        btn_ok = QPushButton("●")
        btn_right = QPushButton("▶")
        btn_down = QPushButton("▼")
        for b, act in ((btn_up, "up"), (btn_left, "left"), (btn_ok, "select"), (btn_right, "right"), (btn_down, "down")):
            b.setFixedSize(46, 40)
            b.clicked.connect(lambda _=False, a=act: self._send_cmd(f"input {a}"))
        dpad.addWidget(btn_up, 0, 1)
        dpad.addWidget(btn_left, 1, 0)
        dpad.addWidget(btn_ok, 1, 1)
        dpad.addWidget(btn_right, 1, 2)
        dpad.addWidget(btn_down, 2, 1)
        cl.addLayout(dpad)

        hint = QLabel("WASD / Arrows / Enter")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setObjectName("HintText")
        cl.addWidget(hint)

        r1 = QHBoxLayout()
        b_start = QPushButton("Start")
        b_start.setObjectName("PrimaryBtn")
        b_start.clicked.connect(lambda: self._send_cmd("mirror on"))
        b_stop = QPushButton("Stop")
        b_stop.setObjectName("DangerBtn")
        b_stop.clicked.connect(lambda: self._send_cmd("mirror off"))
        r1.addWidget(b_start)
        r1.addWidget(b_stop)
        cl.addLayout(r1)

        b_ref = QPushButton("Refresh Frame")
        b_ref.clicked.connect(lambda: self._send_cmd("mirror refresh"))
        cl.addWidget(b_ref)

        r2 = QHBoxLayout()
        self.btn_mirror_swap = QPushButton("Swap: OFF")
        self.btn_mirror_swap.clicked.connect(self._toggle_mirror_swap)
        self.btn_mirror_qual = QPushButton("Sharp")
        self.btn_mirror_qual.clicked.connect(self._toggle_mirror_quality)
        r2.addWidget(self.btn_mirror_swap)
        r2.addWidget(self.btn_mirror_qual)
        cl.addLayout(r2)

        b_shot = QPushButton("Screenshot")
        b_shot.clicked.connect(self._save_mirror_screenshot)
        cl.addWidget(b_shot)
        cl.addStretch(1)
        lay.addWidget(ctrl)

        self._render_mirror_pixmap()
        return w

    def _view_rgb_led(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)

        top_card, tl = make_card("Onboard WS2812B RGB LED — Advance Controller (GPIO 48)")
        # Effects row
        eff_row = QHBoxLayout()
        for label, mode, obj in [
            ("Rainbow", "rainbow", "PrimaryBtn"),
            ("Knight Rider", "knight", ""),
            ("Police", "police", ""),
            ("Strobe", "strobe", ""),
            ("LED Off", "off", "DangerBtn"),
        ]:
            b = QPushButton(label)
            if obj:
                b.setObjectName(obj)
            b.clicked.connect(lambda _=False, m=mode: self._send_cmd(f"rgbmode {m}"))
            eff_row.addWidget(b)
        tl.addLayout(eff_row)

        # Static Color Presets row
        col_row = QHBoxLayout()
        for label, cname, hex_c in [
            ("Red", "red", "#ef4444"),
            ("Green", "green", "#22c55e"),
            ("Blue", "blue", "#3b82f6"),
            ("Yellow", "yellow", "#eab308"),
            ("Purple", "twh-purple", "#7300e1"),
            ("Cyan", "cyan", "#06b6d4"),
            ("Orange", "orange", "#f97316"),
            ("White", "white", "#f8fafc"),
            ("Pink", "pink", "#f472b6"),
        ]:
            b = QPushButton(label)
            b.setStyleSheet(f"border-bottom: 3px solid {hex_c};")
            b.clicked.connect(lambda _=False, c=cname: self._send_cmd(f"rgbmode {c}"))
            col_row.addWidget(b)
        tl.addLayout(col_row)

        # Slideable LED intensity controller right in the top bar
        int_row = QHBoxLayout()
        int_row.addWidget(QLabel("LED Intensity:"))
        self.rgb_bright_sld = QSlider(Qt.Orientation.Horizontal)
        self.rgb_bright_sld.setRange(0, 100)
        self.rgb_bright_sld.setValue(80)
        self.rgb_bright_lbl = QLabel("80%")
        self.rgb_bright_lbl.setFixedWidth(40)
        self.rgb_bright_sld.valueChanged.connect(lambda v: self.rgb_bright_lbl.setText(f"{v}%"))
        self.rgb_bright_sld.sliderReleased.connect(
            lambda: self.serial.running and self._send_cmd(f"setneopixelbrightness {self.rgb_bright_sld.value()}")
        )
        btn_br = QPushButton("Apply Intensity")
        btn_br.clicked.connect(lambda: self._send_cmd(f"setneopixelbrightness {self.rgb_bright_sld.value()}"))
        btn_get_br = QPushButton("Read")
        btn_get_br.clicked.connect(lambda: self._send_cmd("getneopixelbrightness"))
        int_row.addWidget(self.rgb_bright_sld, 1)
        int_row.addWidget(self.rgb_bright_lbl)
        int_row.addWidget(btn_br)
        int_row.addWidget(btn_get_br)
        tl.addLayout(int_row)
        lay.addWidget(top_card, 0)

        adv_card, al = make_card("Custom RGB Mixer & Hardware Config")
        mix_grid = QGridLayout()
        self.rgb_sliders = {}
        self.rgb_val_lbls = {}
        for row_idx, (ch_name, ch_color) in enumerate([("R", "#ef4444"), ("G", "#22c55e"), ("B", "#3b82f6")]):
            lbl = QLabel(f"{ch_name}:")
            lbl.setStyleSheet(f"color: {ch_color}; font-weight: bold;")
            sld = QSlider(Qt.Orientation.Horizontal)
            sld.setRange(0, 255)
            sld.setValue(0 if ch_name != "G" else 229)
            val_lbl = QLabel(str(sld.value()))
            val_lbl.setFixedWidth(36)
            sld.valueChanged.connect(lambda _v, k=ch_name: self._update_rgb_preview())
            self.rgb_sliders[ch_name] = sld
            self.rgb_val_lbls[ch_name] = val_lbl
            mix_grid.addWidget(lbl, row_idx, 0)
            mix_grid.addWidget(sld, row_idx, 1)
            mix_grid.addWidget(val_lbl, row_idx, 2)

        self.rgb_swatch = QLabel("#00E500")
        self.rgb_swatch.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.rgb_swatch.setFixedSize(110, 68)
        mix_grid.addWidget(self.rgb_swatch, 0, 3, 3, 1)

        btn_pick = QPushButton("Color Picker")
        btn_pick.clicked.connect(self._open_rgb_picker)
        btn_apply_rgb = QPushButton("Apply Nearest Preset")
        btn_apply_rgb.setObjectName("PrimaryBtn")
        btn_apply_rgb.clicked.connect(self._apply_custom_rgb)
        mix_grid.addWidget(btn_pick, 0, 4)
        mix_grid.addWidget(btn_apply_rgb, 1, 4, 2, 1)
        al.addLayout(mix_grid)

        cfg_row = QHBoxLayout()
        cfg_row.addWidget(QLabel("Boot Mode:"))
        for lbl_m, mode_cmd in [("Normal", "normal"), ("Rainbow", "rainbow"), ("Stealth", "stealth")]:
            bm = QPushButton(lbl_m)
            bm.clicked.connect(lambda _=False, m=mode_cmd: self._send_cmd(f"setrgbmode {m}"))
            cfg_row.addWidget(bm)
        cfg_row.addStretch(1)
        cfg_row.addWidget(QLabel("Pin:"))
        self.rgb_pin_spin = QSpinBox()
        self.rgb_pin_spin.setRange(0, 48)
        self.rgb_pin_spin.setValue(48)
        cfg_row.addWidget(self.rgb_pin_spin)
        cfg_row.addWidget(QLabel("Count:"))
        self.rgb_cnt_spin = QSpinBox()
        self.rgb_cnt_spin.setRange(1, 64)
        self.rgb_cnt_spin.setValue(1)
        cfg_row.addWidget(self.rgb_cnt_spin)
        btn_hw_rgb = QPushButton("Apply Pin/Count")
        btn_hw_rgb.clicked.connect(self._apply_rgb_hw_config)
        cfg_row.addWidget(btn_hw_rgb)
        al.addLayout(cfg_row)
        lay.addWidget(adv_card, 0)

        self.rgb_log = QPlainTextEdit()
        self.rgb_log.setReadOnly(True)
        self.rgb_log.setMaximumHeight(110)
        self.rgb_log.setMaximumBlockCount(2000)
        self.rgb_log.setPlaceholderText("RGB LED status & intensity telemetry appears here...")
        lay.addWidget(self.rgb_log, 0)
        lay.addStretch(1)
        self._update_rgb_preview()
        return w

    def _view_wifi(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)

        card, cl = make_card("802.11 Access Point Discovery & Security Analyzer")
        bar = QVBoxLayout()
        bar.setSpacing(8)
        scan_row = QHBoxLayout()
        util_row = QHBoxLayout()
        scan_row.setSpacing(8)
        util_row.setSpacing(8)
        scan_actions = [
            ("Start AP Scan", "scanap", "PrimaryBtn"),
            ("Stop Scan", "stopscan", "DangerBtn"),
            ("List Cached APs", "list -a", ""),
            ("WPA3 Check", "wpa3check", ""),
            ("Channel Congestion", "congestion", ""),
        ]
        util_actions = [
            ("Clear Table", "__clear", ""),
            ("Export CSV", "__csv", ""),
        ]
        for target, actions in ((scan_row, scan_actions), (util_row, util_actions)):
            for label, cmd, obj in actions:
                b = QPushButton(label)
                if obj:
                    b.setObjectName(obj)
                if cmd == "__clear":
                    b.clicked.connect(self._clear_wifi)
                elif cmd == "__csv":
                    b.clicked.connect(self._export_wifi_csv)
                else:
                    b.clicked.connect(lambda _=False, c=cmd: self._send_cmd(c))
                target.addWidget(b)
        scan_row.addStretch(1)
        self.wifi_dsp_lbl = QLabel("Cleanest 2.4G Ch: --")
        self.wifi_dsp_lbl.setObjectName("ReadoutAccent")
        util_row.addStretch(1)
        util_row.addWidget(self.wifi_dsp_lbl)
        bar.addLayout(scan_row)
        bar.addLayout(util_row)
        cl.addLayout(bar)

        self.wifi_table = QTableWidget(0, 7)
        self.wifi_table.setHorizontalHeaderLabels(["BSSID", "SSID", "Ch", "RSSI", "Security", "Vendor", "Threat"])
        self.wifi_table.setSortingEnabled(True)
        self.wifi_table.horizontalHeader().setSortIndicatorShown(False)
        self.wifi_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        cl.addWidget(self.wifi_table, 2)

        fox_row = QHBoxLayout()
        fox_row.addWidget(QLabel("RF Foxhunt Target MAC:"))
        self.foxhunt_input = QLineEdit()
        self.foxhunt_input.setPlaceholderText("AA:BB:CC:DD:EE:FF (or click Lock Selected AP)")
        self.foxhunt_input.setMaximumWidth(220)
        fox_row.addWidget(self.foxhunt_input)
        b_lock = QPushButton("Lock Selected AP")
        b_lock.clicked.connect(self._lock_selected_foxhunt_ap)
        fox_row.addWidget(b_lock)
        self.foxhunt_bar = QProgressBar()
        self.foxhunt_bar.setRange(0, 100)
        self.foxhunt_bar.setValue(0)
        self.foxhunt_bar.setFormat("Signal: -- dBm")
        fox_row.addWidget(self.foxhunt_bar, 1)
        cl.addLayout(fox_row)

        self.wifi_report_log = QPlainTextEdit()
        self.wifi_report_log.setReadOnly(True)
        self.wifi_report_log.setMaximumHeight(170)
        self.wifi_report_log.setMaximumBlockCount(500)
        self.wifi_report_log.setPlaceholderText("WPA3 Check, Channel Congestion, and AP scan reports appear here...")
        cl.addWidget(self.wifi_report_log, 1)
        lay.addWidget(card)
        return w

    def _view_security(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)

        ctrl_card, ctrl_l = make_card("Rogue AP Detector & Deauthentication Monitor")
        bar = QHBoxLayout()
        bar.setSpacing(8)
        for label, cmd in [
            ("Rogue Start", "roguedetect start"),
            ("Rogue Status", "roguedetect status"),
            ("Rogue Stop", "roguedetect stop"),
            ("DeauthMon Start", "deauthmon start"),
            ("DeauthMon Status", "deauthmon status"),
            ("DeauthMon Stop", "deauthmon stop"),
        ]:
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, c=cmd: self._send_cmd(c))
            bar.addWidget(b)
        bar.addStretch(1)
        ctrl_l.addLayout(bar)

        self.sec_summary = QLabel("Rogue Detector: IDLE | Deauth Monitor: IDLE (0 fps)")
        self.sec_summary.setObjectName("ReadoutAccentStrong")
        ctrl_l.addWidget(self.sec_summary)
        lay.addWidget(ctrl_card)

        card, cl = make_card("Deauthentication / Disassociation Frame Log")
        self.deauth_table = QTableWidget(0, 5)
        self.deauth_table.setHorizontalHeaderLabels(["Time (s)", "Type", "Transmitter MAC", "Receiver MAC", "Reason"])
        self.deauth_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        cl.addWidget(self.deauth_table)
        lay.addWidget(card, 1)
        return w

    def _view_ble(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)

        card, cl = make_card("BLE Lab & Advertiser Telemetry (Fixed NimBLE 6KB Stack)")
        bar = QVBoxLayout()
        bar.setSpacing(8)
        scan_row = QHBoxLayout()
        util_row = QHBoxLayout()
        scan_row.setSpacing(8)
        util_row.setSpacing(8)
        scan_actions = [
            ("BLE Detect (bledetect)", "bledetect", "PrimaryBtn"),
            ("BLE Scan -t", "blescan -t", ""),
            ("BLE Scan -adv", "blescan -adv", ""),
            ("List Adv", "listadv", ""),
            ("Stop BLE Scan", "stopscan", "DangerBtn"),
        ]
        util_actions = [
            ("AirTags", "listairtags", ""),
            ("Flippers", "listflippers", ""),
            ("Clear", "__clear", ""),
            ("Export CSV", "__csv", ""),
        ]
        for target, actions in ((scan_row, scan_actions), (util_row, util_actions)):
            for label, cmd, obj in actions:
                b = QPushButton(label)
                if obj:
                    b.setObjectName(obj)
                if cmd == "__clear":
                    b.clicked.connect(self._clear_ble)
                elif cmd == "__csv":
                    b.clicked.connect(self._export_ble_csv)
                else:
                    b.clicked.connect(lambda _=False, c=cmd: self._send_cmd(c))
                target.addWidget(b)
        scan_row.addStretch(1)
        self.ble_dsp_lbl = QLabel("BLE Proximity DSP: Ready")
        self.ble_dsp_lbl.setObjectName("ReadoutAccent")
        util_row.addStretch(1)
        util_row.addWidget(self.ble_dsp_lbl)
        bar.addLayout(scan_row)
        bar.addLayout(util_row)
        cl.addLayout(bar)

        self.ble_table = QTableWidget(0, 5)
        self.ble_table.setHorizontalHeaderLabels(["MAC", "Name", "RSSI (dBm)", "Type", "Raw Details"])
        self.ble_table.setSortingEnabled(True)
        self.ble_table.horizontalHeader().setSortIndicatorShown(False)
        self.ble_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        cl.addWidget(self.ble_table, 2)

        self.ble_log = QPlainTextEdit()
        self.ble_log.setReadOnly(True)
        self.ble_log.setMaximumHeight(150)
        self.ble_log.setMaximumBlockCount(500)
        self.ble_log.setPlaceholderText("BLE scanner, AirTag, Flipper, and advertiser output appears here...")
        cl.addWidget(self.ble_log, 1)
        lay.addWidget(card)
        return w

    def _view_nrf24_spectrum(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)

        # Rigol RSA-style instrument telemetry header
        hdr_card, hdr_l = make_card("Dual NRF24L01+PA+LNA 2.4 GHz Real-Time Spectrum Analyzer (SPI2)")
        hdr_row = QVBoxLayout()
        hdr_row.setSpacing(6)
        badge_row = QHBoxLayout()
        badge_row.setSpacing(8)
        self.nrf_badge = QLabel("R1 (CS10): UNPROBED")
        self.nrf_badge.setObjectName("BadgeSimulated")
        badge_row.addWidget(self.nrf_badge)
        self.nrf2_badge = QLabel("R2 (CS41): UNPROBED")
        self.nrf2_badge.setObjectName("BadgeSimulated")
        badge_row.addWidget(self.nrf2_badge)
        self.nrf_interf_badge = QLabel("ISM: CLEAN")
        self.nrf_interf_badge.setObjectName("BadgeLive")
        badge_row.addWidget(self.nrf_interf_badge)
        badge_row.addStretch(1)
        hdr_row.addLayout(badge_row)
        self.nrf_spec_readout = QLabel(
            "Center 2.4625 GHz   ·   Span 126.0 MHz   ·   Peak --   ·   Active Ch 0"
        )
        self.nrf_spec_readout.setObjectName("ReadoutAccent")
        self.nrf_spec_readout.setWordWrap(True)
        hdr_row.addWidget(self.nrf_spec_readout)
        self.nrf_band_readout = QLabel(
            "Occupancy: --%   ·   BLE Adv (37/38/39): --/--/--%   ·   Best WiFi: CH --"
        )
        self.nrf_band_readout.setObjectName("Readout")
        self.nrf_band_readout.setWordWrap(True)
        hdr_row.addWidget(self.nrf_band_readout)
        hdr_l.addLayout(hdr_row)
        lay.addWidget(hdr_card)

        body = QHBoxLayout()
        body.setSpacing(10)

        # Left: ESP-WebSDR style stacked Power Spectrum + Waterfall
        self.nrf_websdr = WebSdrDisplayWidget(
            title_top="NRF24 Power spectrum (2.4 GHz ISM)",
            title_wf="NRF24 Waterfall",
            unit_label="%",
            ref_db=100.0,
            floor_db=0.0,
            history_len=120,
        )
        body.addWidget(self.nrf_websdr, 4)

        # Right: Rigol-style instrument control rail
        ctrl_card, ctrl_l = make_scroll_card("Instrument Controls")
        ctrl_card.setFixedWidth(258)

        ctrl_l.addWidget(QLabel("Samples / Channel:"))
        self.nrf_samples_combo = QComboBox()
        self.nrf_samples_combo.addItems(["10", "25", "50", "100"])
        self.nrf_samples_combo.setCurrentText("25")
        ctrl_l.addWidget(self.nrf_samples_combo)

        b_sweep = QPushButton("Single 126-Ch Sweep")
        b_sweep.setObjectName("PrimaryBtn")
        b_sweep.clicked.connect(lambda: self._send_cmd(f"nrf24lab sweep {self.nrf_samples_combo.currentText()} fast"))
        ctrl_l.addWidget(b_sweep)

        b_dualsweep = QPushButton("Dual Split-Band Sweep")
        b_dualsweep.clicked.connect(lambda: self._send_cmd(f"nrf24lab dualsweep {self.nrf_samples_combo.currentText()}"))
        ctrl_l.addWidget(b_dualsweep)

        b_scan = QPushButton("Passive Band Scan")
        b_scan.clicked.connect(lambda: self._send_cmd("nrf24lab scan"))
        ctrl_l.addWidget(b_scan)

        self.nrf_monitor_btn = QPushButton("Continuous Monitor: OFF")
        self.nrf_monitor_btn.setCheckable(True)
        self.nrf_monitor_btn.toggled.connect(self._toggle_nrf_monitor)
        ctrl_l.addWidget(self.nrf_monitor_btn)

        b_stop_spec = QPushButton("Stop Radio")
        b_stop_spec.setObjectName("DangerBtn")
        b_stop_spec.clicked.connect(self._stop_nrf_radio)
        ctrl_l.addWidget(b_stop_spec)

        self.nrf_dual_sweep_chk = QCheckBox("Dual Sweep Mode")
        self.nrf_dual_sweep_chk.setChecked(True)
        ctrl_l.addWidget(self.nrf_dual_sweep_chk)

        self.nrf_spec_live_btn = QPushButton("Live Sweep: OFF")
        self.nrf_spec_live_btn.setCheckable(True)
        self.nrf_spec_live_btn.toggled.connect(self._toggle_nrf_live_sweep)
        ctrl_l.addWidget(self.nrf_spec_live_btn)

        self.nrf_ema_chk = QCheckBox("DSP Trace Avg (EMA)")
        self.nrf_ema_chk.setChecked(True)
        self.nrf_ema_chk.toggled.connect(lambda _: self._redraw_nrf_chart())
        ctrl_l.addWidget(self.nrf_ema_chk)

        self.nrf_hanning_chk = QCheckBox("Hanning Spectral Filter")
        self.nrf_hanning_chk.setChecked(True)
        self.nrf_hanning_chk.toggled.connect(lambda _: self._redraw_nrf_chart())
        ctrl_l.addWidget(self.nrf_hanning_chk)

        self.nrf_max_hold_chk = QCheckBox("Max-Hold Envelope")
        self.nrf_max_hold_chk.setChecked(True)
        self.nrf_max_hold_chk.toggled.connect(lambda _: self._redraw_nrf_chart())
        ctrl_l.addWidget(self.nrf_max_hold_chk)

        self.nrf_markers_chk = QCheckBox("Wi-Fi / BLE Band Markers")
        self.nrf_markers_chk.setChecked(True)
        self.nrf_markers_chk.toggled.connect(lambda _: self._redraw_nrf_chart())
        ctrl_l.addWidget(self.nrf_markers_chk)

        b_rst_peak = QPushButton("Reset Max-Hold Peak")
        b_rst_peak.clicked.connect(self._reset_nrf_peak_hold)
        ctrl_l.addWidget(b_rst_peak)

        for label, cmd in [
            ("Inspect Registers", "nrf24lab diag"),
            ("Dual Diag (R1+R2)", "nrf24lab diag all"),
            ("RF Link Test (R1->R2)", "nrf24lab linktest"),
            ("Dual Benchmark", "nrf24lab benchmark 100 all"),
            ("SPI2 Echo Diagnostic", "nrf24lab benchmark 100"),
            ("TFT Spectrum ON", "nrf24lab screen on"),
            ("TFT Spectrum OFF", "nrf24lab screen off"),
        ]:
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, c=cmd: self._send_cmd(c))
            ctrl_l.addWidget(b)

        ctrl_l.addWidget(QLabel("Register / SPI2 Log:"))
        self.nrf_log = QPlainTextEdit()
        self.nrf_log.setReadOnly(True)
        self.nrf_log.setMaximumBlockCount(400)
        self.nrf_log.setPlaceholderText("Register dumps and SPI2 diagnostics appear here…")
        ctrl_l.addWidget(self.nrf_log, 1)

        body.addWidget(ctrl_card)
        lay.addLayout(body, 1)
        return w

    def _view_nrf24_waterfall(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)

        hdr_card, hdr_l = make_card("NRF24L01+PA+LNA 2.4 GHz Waterfall Spectrogram (SDR# / RSA View)")
        hdr_row = QHBoxLayout()
        self.nrf_wf_readout = QLabel("Center: 2.4625 GHz   |   Span: 126.0 MHz   |   Sweeps: 0 / 120   |   Mode: IDLE")
        self.nrf_wf_readout.setObjectName("ReadoutAccent")
        hdr_row.addWidget(self.nrf_wf_readout)
        hdr_row.addStretch(1)
        hdr_l.addLayout(hdr_row)
        lay.addWidget(hdr_card)

        body = QHBoxLayout()
        body.setSpacing(10)

        # Left: Linked mini-spectrum + full-height waterfall with colorbar
        wf_card, wf_l = make_card("Time-Frequency Waterfall & Synchronized Spectrum")
        self.nrf_wf_figure = Figure(figsize=(7, 5), dpi=100, facecolor=PALETTE["bg_surface"])
        self.nrf_wf_canvas = FigureCanvas(self.nrf_wf_figure)
        self.nrf_wf_canvas.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.nrf_wf_canvas.setMinimumSize(200, 200)
        gs = self.nrf_wf_figure.add_gridspec(2, 2, height_ratios=[1, 3.4], width_ratios=[40, 1.2], hspace=0.08, wspace=0.03)
        self.nrf_wf_top_ax = self.nrf_wf_figure.add_subplot(gs[0, 0])
        self.nrf_wf_ax = self.nrf_wf_figure.add_subplot(gs[1, 0], sharex=self.nrf_wf_top_ax)
        self.nrf_wf_cax = self.nrf_wf_figure.add_subplot(gs[1, 1])
        self.nrf_wf_figure.subplots_adjust(left=0.06, right=0.94, top=0.95, bottom=0.09)
        wf_l.addWidget(self.nrf_wf_canvas, 1)
        body.addWidget(wf_card, 4)

        # Right: Waterfall control rail
        ctrl_card, ctrl_l = make_scroll_card("Waterfall Controls")
        ctrl_card.setFixedWidth(258)

        self.nrf_live_btn = QPushButton("Live Waterfall: OFF")
        self.nrf_live_btn.setCheckable(True)
        self.nrf_live_btn.toggled.connect(self._toggle_nrf_live_sweep)
        ctrl_l.addWidget(self.nrf_live_btn)

        b_once = QPushButton("Capture Single Row")
        b_once.setObjectName("PrimaryBtn")
        b_once.clicked.connect(lambda: self._send_cmd("nrf24lab sweep 25 fast"))
        ctrl_l.addWidget(b_once)

        b_wf_scan = QPushButton("Passive Band Scan")
        b_wf_scan.clicked.connect(lambda: self._send_cmd("nrf24lab scan"))
        ctrl_l.addWidget(b_wf_scan)

        self.nrf_wf_monitor_btn = QPushButton("Continuous Monitor: OFF")
        self.nrf_wf_monitor_btn.setCheckable(True)
        self.nrf_wf_monitor_btn.toggled.connect(self._toggle_nrf_monitor)
        ctrl_l.addWidget(self.nrf_wf_monitor_btn)

        b_wf_stop = QPushButton("Stop Radio")
        b_wf_stop.setObjectName("DangerBtn")
        b_wf_stop.clicked.connect(self._stop_nrf_radio)
        ctrl_l.addWidget(b_wf_stop)

        self.nrf_wf_smooth_chk = QCheckBox("DSP Spectral Smoothing")
        self.nrf_wf_smooth_chk.setChecked(True)
        self.nrf_wf_smooth_chk.toggled.connect(lambda _: self._redraw_nrf_waterfall())
        ctrl_l.addWidget(self.nrf_wf_smooth_chk)

        self.nrf_wf_persist_lbl = QLabel("Persistence Decay: 0.25")
        ctrl_l.addWidget(self.nrf_wf_persist_lbl)
        self.nrf_wf_persist = QSlider(Qt.Orientation.Horizontal)
        self.nrf_wf_persist.setRange(0, 75)
        self.nrf_wf_persist.setValue(25)
        self.nrf_wf_persist.valueChanged.connect(self._on_wf_persist_changed)
        ctrl_l.addWidget(self.nrf_wf_persist)

        ctrl_l.addWidget(QLabel("Poll Interval:"))
        self.nrf_wf_interval = QComboBox()
        self.nrf_wf_interval.addItems(["1500 ms", "2500 ms", "4000 ms"])
        self.nrf_wf_interval.setCurrentText("2500 ms")
        self.nrf_wf_interval.currentTextChanged.connect(self._update_nrf_poll_interval)
        ctrl_l.addWidget(self.nrf_wf_interval)

        ctrl_l.addWidget(QLabel("Colormap:"))
        self.nrf_wf_cmap = QComboBox()
        self.nrf_wf_cmap.addItems(["turbo", "jet", "inferno", "viridis", "plasma"])
        self.nrf_wf_cmap.currentTextChanged.connect(lambda _: self._redraw_nrf_waterfall())
        ctrl_l.addWidget(self.nrf_wf_cmap)

        ctrl_l.addWidget(QLabel("Interpolation:"))
        self.nrf_wf_interp = QComboBox()
        self.nrf_wf_interp.addItems(["bilinear", "nearest", "bicubic"])
        self.nrf_wf_interp.currentTextChanged.connect(lambda _: self._redraw_nrf_waterfall())
        ctrl_l.addWidget(self.nrf_wf_interp)

        self.nrf_wf_gain_lbl = QLabel("Contrast / Gain: 1.0x")
        ctrl_l.addWidget(self.nrf_wf_gain_lbl)
        self.nrf_wf_gain = QSlider(Qt.Orientation.Horizontal)
        self.nrf_wf_gain.setRange(10, 30)
        self.nrf_wf_gain.setValue(10)
        self.nrf_wf_gain.valueChanged.connect(self._on_wf_gain_changed)
        ctrl_l.addWidget(self.nrf_wf_gain)

        b_clr = QPushButton("Clear Waterfall")
        b_clr.clicked.connect(self._clear_nrf_waterfall)
        ctrl_l.addWidget(b_clr)

        b_png = QPushButton("Export Waterfall PNG")
        b_png.clicked.connect(self._export_nrf_waterfall_png)
        ctrl_l.addWidget(b_png)

        ctrl_l.addStretch(1)
        body.addWidget(ctrl_card)
        lay.addLayout(body, 1)
        self._redraw_nrf_waterfall()
        return w

    def _view_nrf24_capture(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)

        cap_card, cap_l = make_card("NRF24 2.4 GHz Signal Capture & Protocol Decoder (GFSK / ShockBurst / BLE)")
        cap_top = QVBoxLayout()
        cap_top.setSpacing(8)
        setup_row = QHBoxLayout()
        action_row = QHBoxLayout()
        setup_row.setSpacing(8)
        action_row.setSpacing(8)

        setup_row.addWidget(QLabel("Preset:"))
        self.nrf_sniff_preset = QComboBox()
        self.nrf_sniff_preset.addItems([
            "Custom",
            "BLE Adv Ch37 (CH 2)",
            "BLE Adv Ch38 (CH 26)",
            "BLE Adv Ch39 (CH 80)",
            "Wi-Fi Ch1 (CH 12)",
            "Wi-Fi Ch6 (CH 37)",
            "Wi-Fi Ch11 (CH 62)",
        ])
        self.nrf_sniff_preset.currentTextChanged.connect(self._apply_nrf_sniff_preset)
        setup_row.addWidget(self.nrf_sniff_preset)

        setup_row.addWidget(QLabel("Ch (0-125):"))
        self.nrf_sniff_ch = QSpinBox()
        self.nrf_sniff_ch.setRange(0, 125)
        self.nrf_sniff_ch.setValue(2)
        setup_row.addWidget(self.nrf_sniff_ch)

        setup_row.addWidget(QLabel("Ch2 (R2):"))
        self.nrf_sniff_ch2 = QSpinBox()
        self.nrf_sniff_ch2.setRange(0, 125)
        self.nrf_sniff_ch2.setValue(26)
        setup_row.addWidget(self.nrf_sniff_ch2)

        setup_row.addWidget(QLabel("Rate:"))
        self.nrf_sniff_rate = QComboBox()
        self.nrf_sniff_rate.addItems(["1Mbps", "2Mbps", "250kbps"])
        setup_row.addWidget(self.nrf_sniff_rate)
        setup_row.addStretch(1)

        self.nrf_sniff_status = QLabel("IDLE")
        self.nrf_sniff_status.setObjectName("BadgeSimulated")
        setup_row.addWidget(self.nrf_sniff_status)

        b_start = QPushButton("Start Capture")
        b_start.setObjectName("PrimaryBtn")
        b_start.clicked.connect(self._start_nrf_sniff)
        action_row.addWidget(b_start)

        b_stop = QPushButton("Stop Capture")
        b_stop.setObjectName("DangerBtn")
        b_stop.clicked.connect(lambda: self._send_cmd("nrf24lab stop"))
        action_row.addWidget(b_stop)

        b_dual_sniff = QPushButton("Dual Sniff (R1+R2)")
        b_dual_sniff.clicked.connect(self._start_nrf_dual_sniff)
        action_row.addWidget(b_dual_sniff)

        b_hop_ble = QPushButton("Hop BLE")
        b_hop_ble.clicked.connect(lambda: self._send_cmd(f"nrf24lab sniff hop ble {self.nrf_sniff_rate.currentText().lower()}"))
        action_row.addWidget(b_hop_ble)

        b_hop_all = QPushButton("Hop All")
        b_hop_all.clicked.connect(lambda: self._send_cmd(f"nrf24lab sniff hop all {self.nrf_sniff_rate.currentText().lower()}"))
        action_row.addWidget(b_hop_all)

        action_row.addStretch(1)
        self.nrf_pkt_count_lbl = QLabel("0 pkts")
        self.nrf_pkt_count_lbl.setObjectName("Readout")
        action_row.addWidget(self.nrf_pkt_count_lbl)

        cap_top.addLayout(setup_row)
        cap_top.addLayout(action_row)
        cap_l.addLayout(cap_top)

        flt_row = QHBoxLayout()
        flt_row.setSpacing(8)
        flt_row.addWidget(QLabel("Filter:"))
        self.nrf_pkt_filter = QLineEdit()
        self.nrf_pkt_filter.setPlaceholderText("Filter by protocol, channel, ASCII, or hex...")
        self.nrf_pkt_filter.textChanged.connect(self._filter_nrf_packets)
        flt_row.addWidget(self.nrf_pkt_filter, 1)
        flt_row.addWidget(QLabel("Radio:"))
        self.nrf_pkt_radio_filter = QComboBox()
        self.nrf_pkt_radio_filter.addItems(["All Radios", "R1 (CS10)", "R2 (CS41)"])
        self.nrf_pkt_radio_filter.currentTextChanged.connect(
            lambda _: self._filter_nrf_packets(self.nrf_pkt_filter.text())
        )
        flt_row.addWidget(self.nrf_pkt_radio_filter)

        b_clear = QPushButton("Clear")
        b_clear.clicked.connect(self._clear_nrf_packets)
        flt_row.addWidget(b_clear)

        b_exp = QPushButton("Export CSV")
        b_exp.clicked.connect(self._export_nrf_packets_csv)
        flt_row.addWidget(b_exp)

        b_pcap = QPushButton("Export PCAP")
        b_pcap.clicked.connect(self._export_nrf_packets_pcap)
        flt_row.addWidget(b_pcap)
        cap_l.addLayout(flt_row)

        self.nrf_pkt_table = QTableWidget(0, 8)
        self.nrf_pkt_table.setHorizontalHeaderLabels(
            ["#", "Time", "Ch / Freq", "Rate", "Protocol Decode", "Address / Summary", "Raw Hex (32B)", "Radio"]
        )
        self.nrf_pkt_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.nrf_pkt_table.horizontalHeader().setStretchLastSection(True)
        self.nrf_pkt_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.nrf_pkt_table.setColumnWidth(0, 48)
        self.nrf_pkt_table.setColumnWidth(1, 75)
        self.nrf_pkt_table.setColumnWidth(2, 105)
        self.nrf_pkt_table.setColumnWidth(3, 68)
        self.nrf_pkt_table.setColumnWidth(4, 175)
        self.nrf_pkt_table.setColumnWidth(5, 240)
        self.nrf_pkt_table.setColumnWidth(6, 220)
        self.nrf_pkt_table.setColumnWidth(7, 52)
        self.nrf_pkt_table.itemSelectionChanged.connect(self._inspect_selected_nrf_packet)
        cap_l.addWidget(self.nrf_pkt_table, 3)

        lay.addWidget(cap_card, 3)

        insp_card, insp_l = make_card("Packet Hex / ASCII & Bitfield Inspector (Select a frame above)")
        self.nrf_pkt_inspector = QPlainTextEdit()
        self.nrf_pkt_inspector.setReadOnly(True)
        self.nrf_pkt_inspector.setPlainText("Select any captured frame in the table above to inspect its 32-byte Hex + ASCII dump and decoded fields.")
        insp_l.addWidget(self.nrf_pkt_inspector)
        lay.addWidget(insp_card, 1)
        return w

    def _view_sdr(self) -> QWidget:
        w = QWidget()
        root = QVBoxLayout(w)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        # ---- Top ESP-WebSDR Header Bar ----
        hdr = QFrame()
        hdr.setStyleSheet(
            f"QFrame {{ background: {WS_PANEL}; border: 1px solid {WS_BORDER}; border-radius: 8px; }}"
        )
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(12, 8, 12, 8)
        hl.setSpacing(10)

        logo = QLabel("ESP-WebSDR")
        logo.setStyleSheet(
            f"color: {WS_GREEN}; font-weight: bold; font-size: 14px; border: none;"
        )
        hl.addWidget(logo)
        sub = QLabel("Raw IQ & On-Chip Spectrum (ESPARGOS/esp-sdr · ota_1)")
        sub.setStyleSheet(f"color: {WS_MUTED}; font-size: 11px; border: none;")
        hl.addWidget(sub)
        hl.addStretch(1)

        self.sdr_status_lbl = QLabel("● Disconnected")
        self.sdr_status_lbl.setStyleSheet(f"color: {WS_MUTED}; font-size: 11px; border: none;")
        hl.addWidget(self.sdr_status_lbl)

        self.sdr_boot_btn = QPushButton("Boot ESP-SDR")
        self.sdr_boot_btn.setToolTip("Set boot partition to ota_1 (ESP-SDR) and reboot ESP32-S3")
        self.sdr_boot_btn.clicked.connect(self._espsdr_boot_partition)
        hl.addWidget(self.sdr_boot_btn)

        self.sdr_conn_btn = QPushButton("Connect SDR")
        self.sdr_conn_btn.setStyleSheet(
            f"QPushButton {{ background: {WS_GREEN}; color: #07120c; font-weight: bold; border-radius: 6px; padding: 5px 14px; }}"
        )
        self.sdr_conn_btn.clicked.connect(self._espsdr_toggle_connect)
        hl.addWidget(self.sdr_conn_btn)

        self.sdr_ghost_btn = QPushButton("Return to GhostESP")
        self.sdr_ghost_btn.setToolTip("Send GHOST command to reboot back into ota_0 (GhostESP)")
        self.sdr_ghost_btn.clicked.connect(self._espsdr_return_to_ghost)
        hl.addWidget(self.sdr_ghost_btn)
        root.addWidget(hdr)

        # ---- Main Split: Left Control Rail + Right Spectrum/Waterfall ----
        body = QHBoxLayout()
        body.setSpacing(10)

        ctrl_frame = QFrame()
        ctrl_frame.setFixedWidth(286)
        ctrl_frame.setStyleSheet(
            f"QFrame {{ background: {WS_PANEL}; border: 1px solid {WS_BORDER}; border-radius: 8px; }}"
            f"QLabel {{ border: none; }}"
            f"QCheckBox {{ color: {WS_TEXT}; font-size: 11px; border: none; }}"
        )
        cl = QVBoxLayout(ctrl_frame)
        cl.setContentsMargins(10, 8, 10, 8)
        cl.setSpacing(5)

        def _lbl(text: str) -> QLabel:
            lb = QLabel(text)
            lb.setStyleSheet(f"color: {WS_MUTED}; font-size: 10px; border: none;")
            return lb

        cl.addWidget(_lbl("Center frequency (MHz)"))
        freq_row = QHBoxLayout()
        freq_row.setSpacing(6)
        self.sdr_freq_spin = QSpinBox()
        self.sdr_freq_spin.setRange(100, 6000)
        self.sdr_freq_spin.setValue(2426)
        self.sdr_freq_spin.valueChanged.connect(self._espsdr_apply_freq)
        freq_row.addWidget(self.sdr_freq_spin, 2)
        self.sdr_band_24 = QPushButton("2.4G")
        self.sdr_band_24.setStyleSheet(
            f"QPushButton {{ background: {WS_GREEN_SOFT}; color: {WS_TEXT}; border: 1px solid {WS_GREEN}; border-radius: 5px; padding: 3px 6px; }}"
        )
        self.sdr_band_24.clicked.connect(lambda: self.sdr_freq_spin.setValue(2426))
        self.sdr_band_55 = QPushButton("5.5G")
        self.sdr_band_55.setEnabled(False)
        self.sdr_band_55.setToolTip("ESP32-S3 RF front-end is 2.4 GHz only (5 GHz requires ESP32-C5)")
        freq_row.addWidget(self.sdr_band_24, 1)
        freq_row.addWidget(self.sdr_band_55, 1)
        cl.addLayout(freq_row)

        cl.addWidget(_lbl("0 Hz (zero-IF)"))
        self.sdr_dc_combo = QComboBox()
        self.sdr_dc_combo.addItems(["fill DC bins", "notch DC", "raw"])
        self.sdr_dc_combo.currentTextChanged.connect(self._espsdr_update_dc_display)
        cl.addWidget(self.sdr_dc_combo)

        self.sdr_dc_track_chk = QCheckBox("On-chip slow DC tracker (DC 1)")
        self.sdr_dc_track_chk.setChecked(True)
        self.sdr_dc_track_chk.toggled.connect(self._espsdr_apply_dc_tracker)
        cl.addWidget(self.sdr_dc_track_chk)

        cl.addWidget(_lbl("RX gain mode"))
        self.sdr_gain_mode = QComboBox()
        self.sdr_gain_mode.addItems(["Manual", "Hardware AGC"])
        self.sdr_gain_mode.currentTextChanged.connect(self._espsdr_apply_gain)
        cl.addWidget(self.sdr_gain_mode)

        g_hdr = QHBoxLayout()
        g_hdr.addWidget(_lbl("Manual gain index"))
        g_hdr.addStretch(1)
        self.sdr_gain_lbl = QLabel("32 / 82")
        self.sdr_gain_lbl.setStyleSheet(f"color: {WS_TEXT}; font-family: monospace; font-size: 10px; border: none;")
        g_hdr.addWidget(self.sdr_gain_lbl)
        cl.addLayout(g_hdr)

        self.sdr_gain_slider = QSlider(Qt.Orientation.Horizontal)
        self.sdr_gain_slider.setRange(0, 82)
        self.sdr_gain_slider.setValue(32)
        self.sdr_gain_slider.valueChanged.connect(self._espsdr_on_gain_slider)
        cl.addWidget(self.sdr_gain_slider)

        cl.addWidget(_lbl("Analog bandwidth (MHz)"))
        bw_row = QHBoxLayout()
        bw_row.setSpacing(6)
        self.sdr_bw_spin = QSpinBox()
        self.sdr_bw_spin.setRange(1, 60)
        self.sdr_bw_spin.setValue(50)
        self.sdr_bw_spin.valueChanged.connect(self._espsdr_apply_bw)
        bw_row.addWidget(self.sdr_bw_spin, 1)
        self.sdr_bw_wide_chk = QCheckBox("Wide open")
        self.sdr_bw_wide_chk.setChecked(True)
        self.sdr_bw_wide_chk.toggled.connect(self._espsdr_apply_bw)
        bw_row.addWidget(self.sdr_bw_wide_chk)
        cl.addLayout(bw_row)

        cl.addWidget(_lbl("Sample rate / nominal span"))
        self.sdr_rate_combo = QComboBox()
        self.sdr_rate_combo.addItem("80 MS/s · 80 MHz", 0)
        self.sdr_rate_combo.addItem("40 MS/s · 40 MHz", 1)
        self.sdr_rate_combo.addItem("16 MS/s · 16 MHz", 6)
        self.sdr_rate_combo.currentIndexChanged.connect(self._espsdr_restart_if_streaming)
        cl.addWidget(self.sdr_rate_combo)

        cl.addWidget(_lbl("Capture mode"))
        self.sdr_spec_btn = QPushButton("On-Chip Spectrum")
        self.sdr_spec_btn.setCheckable(True)
        self.sdr_spec_btn.setStyleSheet(
            f"QPushButton {{ background: {WS_GREEN_SOFT}; color: {WS_TEXT}; border: 1px solid {WS_GREEN}; border-radius: 6px; padding: 5px; font-weight: bold; }}"
            f"QPushButton:checked {{ background: {WS_GREEN}; color: #07120c; }}"
        )
        self.sdr_spec_btn.toggled.connect(self._espsdr_toggle_spectrum)
        cl.addWidget(self.sdr_spec_btn)

        fft_hdr = QHBoxLayout()
        fft_hdr.addWidget(_lbl("FFT bins"))
        fft_hdr.addWidget(_lbl("Detector"))
        cl.addLayout(fft_hdr)
        fft_row = QHBoxLayout()
        fft_row.setSpacing(6)
        self.sdr_bins_combo = QComboBox()
        self.sdr_bins_combo.addItems(["256", "512", "1024", "2048"])
        self.sdr_bins_combo.setCurrentText("2048")
        self.sdr_bins_combo.currentTextChanged.connect(self._espsdr_restart_if_streaming)
        self.sdr_det_combo = QComboBox()
        self.sdr_det_combo.addItem("average", 0)
        self.sdr_det_combo.addItem("max-hold", 1)
        self.sdr_det_combo.currentIndexChanged.connect(self._espsdr_restart_if_streaming)
        fft_row.addWidget(self.sdr_bins_combo, 1)
        fft_row.addWidget(self.sdr_det_combo, 1)
        cl.addLayout(fft_row)

        rng_hdr = QHBoxLayout()
        rng_hdr.addWidget(_lbl("Floor (dBFS)"))
        rng_hdr.addWidget(_lbl("Ref (dBFS)"))
        cl.addLayout(rng_hdr)
        rng_row = QHBoxLayout()
        rng_row.setSpacing(6)
        self.sdr_floor_spin = QSpinBox()
        self.sdr_floor_spin.setRange(-120, 0)
        self.sdr_floor_spin.setValue(-84)
        self.sdr_floor_spin.setSuffix(" dB")
        self.sdr_floor_spin.valueChanged.connect(self._espsdr_apply_range)
        self.sdr_ref_spin = QSpinBox()
        self.sdr_ref_spin.setRange(-90, 20)
        self.sdr_ref_spin.setValue(-30)
        self.sdr_ref_spin.setSuffix(" dB")
        self.sdr_ref_spin.valueChanged.connect(self._espsdr_apply_range)
        rng_row.addWidget(self.sdr_floor_spin, 1)
        rng_row.addWidget(self.sdr_ref_spin, 1)
        cl.addLayout(rng_row)

        cl.addWidget(_lbl("Raw IQ Capture (CAP16 / CAP20)"))
        iq_row = QHBoxLayout()
        iq_row.setSpacing(6)
        self.sdr_iq_samples = QComboBox()
        self.sdr_iq_samples.addItems(["4096", "8192", "16380"])
        self.sdr_iq_samples.setCurrentText("16380")
        self.sdr_iq_bits = QComboBox()
        self.sdr_iq_bits.addItems(["16-bit", "20-bit"])
        iq_row.addWidget(self.sdr_iq_samples, 1)
        iq_row.addWidget(self.sdr_iq_bits, 1)
        cl.addLayout(iq_row)

        b_cap = QPushButton("Capture & Save IQ (.cf32/.npy)")
        b_cap.clicked.connect(self._espsdr_capture_and_save_iq)
        cl.addWidget(b_cap)

        b_clr = QPushButton("Clear Waterfall")
        b_clr.clicked.connect(lambda: self.sdr_websdr.clear())
        cl.addWidget(b_clr)

        cl.addStretch(1)
        body.addWidget(ctrl_frame)

        self.sdr_websdr = WebSdrDisplayWidget(
            title_top="Power spectrum",
            title_wf="Waterfall",
            unit_label="dBFS",
            ref_db=-30.0,
            floor_db=-84.0,
            history_len=180,
        )
        body.addWidget(self.sdr_websdr, 1)
        root.addLayout(body, 1)
        return w

    def _view_rf_misc(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)
        card, cl = make_card("Infrared / Sub-GHz / NFC / GPS Peripheral Controls")
        badge = QLabel("EXTERNAL MODULES (HW DEPENDENT)")
        badge.setObjectName("BadgeSimulated")
        cl.addWidget(badge, alignment=Qt.AlignmentFlag.AlignLeft)
        row = QHBoxLayout()
        for label, cmd in [
            ("Check IR Pin Config", "irpin"),
            ("Run NFC Self-Test", "nfctest"),
            ("GPS Start", "gpsinfo"),
            ("GPS Stop", "gpsinfo -s"),
            ("GPS Pin", "gpspin"),
            ("GPS Baud", "gpsbaud"),
        ]:
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, c=cmd: self._send_cmd(c))
            row.addWidget(b)
        row.addStretch(1)
        cl.addLayout(row)
        self.rf_misc_log = QPlainTextEdit()
        self.rf_misc_log.setReadOnly(True)
        self.rf_misc_log.setMaximumBlockCount(2000)
        self.rf_misc_log.setPlaceholderText("IR pin, NFC self-test and GPS module responses appear here…")
        cl.addWidget(self.rf_misc_log)
        lay.addWidget(card)
        return w

    def _view_usb(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)
        card, cl = make_card("BadUSB & USB Host Keyboard Laboratory (GPIO19/20 Shared PHY)")
        warn = QLabel("WARNING: Activating BadUSB or USB Host Keyboard detaches Native USB-Serial-JTAG (COM5). Monitor over CP210x UART (COM6).")
        warn.setObjectName("WarningText")
        warn.setWordWrap(True)
        cl.addWidget(warn)

        self.badusb_confirm_chk = QCheckBox("Explicitly confirm active HID USB-OTG execution (--confirm)")
        cl.addWidget(self.badusb_confirm_chk)

        row = QHBoxLayout()
        for label, cmd in [
            ("BadUSB List", "badusb list"),
            ("USB Kbd Status", "usbkbd status"),
            ("Run Builtin BadUSB", "__badusb_builtin"),
            ("Stop BadUSB", "badusb stop"),
        ]:
            b = QPushButton(label)
            if cmd == "__badusb_builtin":
                b.clicked.connect(self._run_badusb_builtin)
            else:
                b.clicked.connect(lambda _=False, c=cmd: self._send_cmd(c))
            row.addWidget(b)
        row.addStretch(1)
        cl.addLayout(row)
        self.usb_log = QPlainTextEdit()
        self.usb_log.setReadOnly(True)
        self.usb_log.setMaximumBlockCount(2000)
        self.usb_log.setPlaceholderText("BadUSB script listings and USB HID status output appear here…")
        cl.addWidget(self.usb_log)
        lay.addWidget(card)
        return w

    def _view_storage(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)
        card, cl = make_card("SD Card (FATFS) & PCAP Capture Browser")
        row = QHBoxLayout()
        for label, cmd in [
            ("SD Config", "sd_config"),
            ("List SD Root", "sd list"),
            ("Capture List", "capture -list"),
            ("Stop Capture", "capture -stop"),
        ]:
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, c=cmd: self._send_cmd(c))
            row.addWidget(b)
        row.addStretch(1)
        cl.addLayout(row)
        self.storage_log = QPlainTextEdit()
        self.storage_log.setReadOnly(True)
        self.storage_log.setMaximumBlockCount(2000)
        self.storage_log.setPlaceholderText("SD card directory listings and PCAP capture state appear here…")
        cl.addWidget(self.storage_log)
        lay.addWidget(card)
        return w

    def _view_profiles(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)
        card, cl = make_card("Research Profiles & System Settings")
        info_lbl = QLabel(
            "Profiles switch GhostESP between pre-tuned research modes (e.g. Combined starts passive Rogue + Deauth monitors; "
            "Diagnostics stops active radios for bus self-tests)."
        )
        info_lbl.setWordWrap(True)
        info_lbl.setObjectName("HintText")
        cl.addWidget(info_lbl)

        row = QHBoxLayout()
        b_list = QPushButton("Refresh Profiles")
        b_list.setObjectName("PrimaryBtn")
        b_list.clicked.connect(lambda: self._send_cmd("profile list"))
        row.addWidget(b_list)
        for pid, pname in [(0, "Combined"), (1, "WiFi-Research"), (2, "BLE-Research"), (3, "NRF24-Lab"), (6, "Diagnostics")]:
            bp = QPushButton(f"Apply {pid}: {pname}")
            bp.clicked.connect(lambda _=False, i=pid: self._apply_profile(i))
            row.addWidget(bp)
        row.addStretch(1)
        cl.addLayout(row)

        self.profile_table = QTableWidget(0, 4)
        self.profile_table.setHorizontalHeaderLabels(["ID", "Profile Name", "Active", "Description"])
        self.profile_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        cl.addWidget(self.profile_table, 2)

        self.profile_log = QPlainTextEdit()
        self.profile_log.setReadOnly(True)
        self.profile_log.setMaximumHeight(140)
        self.profile_log.setMaximumBlockCount(300)
        self.profile_log.setPlaceholderText("Profile switch confirmations appear here...")
        cl.addWidget(self.profile_log, 1)
        lay.addWidget(card)
        return w

    def _view_system_health(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)
        card, cl = make_card("FreeRTOS Task Telemetry, Memory & Coredump Audit")
        row = QHBoxLayout()
        for label, cmd in [("Memory (mem)", "mem"), ("Tasks (ps)", "ps"), ("Filesystems (df)", "df"), ("Coredump", "coredump")]:
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, c=cmd: self._send_cmd(c))
            row.addWidget(b)
        row.addStretch(1)
        cl.addLayout(row)
        self.health_log = QPlainTextEdit()
        self.health_log.setReadOnly(True)
        self.health_log.setMaximumBlockCount(2000)
        self.health_log.setPlaceholderText("FreeRTOS task, heap, filesystem and coredump telemetry appears here…")
        cl.addWidget(self.health_log)
        lay.addWidget(card)
        return w

    def _view_timeline(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)
        card, cl = make_card("Real-Time Security & System Timeline")
        row = QHBoxLayout()
        b_clear = QPushButton("Clear View")
        b_clear.clicked.connect(lambda: self.timeline_table.setRowCount(0))
        b_rep_t = QPushButton("Replay DB Temp")
        b_rep_t.clicked.connect(self._replay_db_temp)
        b_rep_s = QPushButton("Replay DB Spectrum")
        b_rep_s.clicked.connect(self._replay_db_spectrum)
        b_exp_j = QPushButton("Export Timeline JSON")
        b_exp_j.clicked.connect(self._export_timeline_json)
        b_exp_b = QPushButton("Export Full Session Bundle")
        b_exp_b.setObjectName("PrimaryBtn")
        b_exp_b.clicked.connect(self._export_bundle_json)
        row.addWidget(b_clear)
        row.addWidget(b_rep_t)
        row.addWidget(b_rep_s)
        row.addStretch(1)
        row.addWidget(b_exp_j)
        row.addWidget(b_exp_b)
        cl.addLayout(row)

        alert_row = QHBoxLayout()
        alert_row.addWidget(QLabel("Alert Rules:"))
        self.alert_temp_chk = QCheckBox("High Temp > 75 C")
        self.alert_temp_chk.setChecked(True)
        alert_row.addWidget(self.alert_temp_chk)
        alert_row.addWidget(QLabel("Watchlist MAC:"))
        self.alert_mac_input = QLineEdit()
        self.alert_mac_input.setPlaceholderText("Optional target MAC (e.g., AA:BB:CC:11:22:33)")
        self.alert_mac_input.setMaximumWidth(240)
        alert_row.addWidget(self.alert_mac_input)
        alert_row.addStretch(1)
        cl.addLayout(alert_row)

        self.timeline_table = QTableWidget(0, 4)
        self.timeline_table.setHorizontalHeaderLabels(["Timestamp", "Subsystem", "Severity", "Details"])
        self.timeline_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        cl.addWidget(self.timeline_table)
        lay.addWidget(card)
        return w

    def _view_console(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)
        card, cl = make_card("ANSI-Cleaned Serial Console & Command Autocomplete")
        self.console_out = QPlainTextEdit()
        self.console_out.setReadOnly(True)
        self.console_out.setMaximumBlockCount(5000)
        self.console_out.setPlaceholderText("Serial console output appears here. Try `help`, `temp json`, `scanap` or `selftest`…")
        cl.addWidget(self.console_out, 1)

        in_row = QHBoxLayout()
        in_row.addWidget(QLabel("ghost>"))
        self.console_in = QLineEdit()
        self.console_in.setPlaceholderText("Enter CLI command (Tab/type for autocomplete, e.g., temp json, scanap, bledetect)...")
        completer = QCompleter()
        completer.setModel(QStringListModel(COMMON_COMMANDS))
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.console_in.setCompleter(completer)
        self.console_in.installEventFilter(self)
        self.console_in.returnPressed.connect(self._send_console_input)
        in_row.addWidget(self.console_in, 1)
        btn = QPushButton("SEND")
        btn.setObjectName("PrimaryBtn")
        btn.clicked.connect(self._send_console_input)
        in_row.addWidget(btn)
        btn_clr = QPushButton("Clear")
        btn_clr.clicked.connect(self.console_out.clear)
        in_row.addWidget(btn_clr)
        cl.addLayout(in_row)
        lay.addWidget(card)
        return w

    def _view_help(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)
        card, cl = make_card("GhostESP Firmware Reference & God Mode V5 Notes")
        row = QHBoxLayout()
        for label, cmd in [("help", "help"), ("help godmode", "help godmode"), ("help wifi", "help wifi"), ("help ble", "help ble"), ("ghost version", "ghost version")]:
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, c=cmd: self._send_cmd(c))
            row.addWidget(b)
        row.addStretch(1)
        cl.addLayout(row)
        self.help_log = QPlainTextEdit()
        self.help_log.setReadOnly(True)
        self.help_log.setMaximumBlockCount(2000)
        self.help_log.setPlainText(
            "GhostESP Command Center V5 (PySide6 Edition)\n"
            "- Thread-safe serial transport with queued writes & WAL SQLite persistence\n"
            "- Dual-NRF24L01+PA+LNA SPI2 spectrum analyzer, split-band sweep, dual-channel sniffer & linktest\n"
            "- Integrated ESP32-S3 Internal Die Temperature Monitor ([TEMP_JSON])\n"
            "- Honest hardware gating for unplugged peripherals (NRF24 #1/#2, SD Card, Host SDR)\n"
            "- Explicit --confirm authorization guard on BadUSB execution\n"
        )
        cl.addWidget(self.help_log)
        lay.addWidget(card)
        return w

    # ---------------- Actions & Serial Handlers ----------------

    def _refresh_ports(self) -> None:
        self.port_combo.clear()
        ports = GhostSerialTransceiver.list_available_ports()
        if not ports:
            self.port_combo.addItem("No Ports Detected")
            return
        for p in ports:
            self.port_combo.addItem(f"{p['device']} — {p['description']}", userData=p["device"])

    def _toggle_connect(self) -> None:
        if self.serial.running:
            self.temp_poll_timer.stop()
            self.auto_temp_chk.setChecked(False)
            self.serial.disconnect()
            return
        port = self.port_combo.currentData() or self.port_combo.currentText()
        if not port or "No Ports" in str(port):
            QMessageBox.warning(self, "Serial Port", "No valid serial port selected.")
            return
        baud = int(self.baud_combo.currentText())
        ok, msg = self.serial.connect(str(port), baudrate=baud)
        if not ok:
            QMessageBox.critical(self, "Connection Failed", msg)

    def _on_status_changed_ui(self, connected: bool, message: str) -> None:
        self.status_bar.showMessage(message)
        if connected:
            self.btn_connect.setText("DISCONNECT")
            self.btn_connect.setObjectName("DangerBtn")
            self.conn_badge.setText("LIVE")
            self.conn_badge.setObjectName("BadgeLive")
            self.session_id = self.db.start_session(str(self.serial.current_port_name or ""))
            self.db.log_event("SYSTEM", "CONNECT", "INFO", message)
            self._append_timeline("SYSTEM", "INFO", message)
            QTimer.singleShot(250, lambda: self._send_cmd("temp json"))
            QTimer.singleShot(650, lambda: self._send_cmd("profile list"))
        else:
            self.btn_connect.setText("CONNECT")
            self.btn_connect.setObjectName("PrimaryBtn")
            self.conn_badge.setText("OFFLINE")
            self.conn_badge.setObjectName("BadgeOffline")
            self.kpi_temp.setText("--.- C")
            self.kpi_sram.setText("-- KB")
            self.kpi_psram.setText("-- MB")
            self.temp_now_lbl.setText("--.- C (OFFLINE)")
            self.sec_summary.setText("Rogue Detector: IDLE (OFFLINE) | Deauth Monitor: IDLE (OFFLINE)")
            if self.nrf_live_timer.isActive() or self.nrf_live_btn.isChecked() or self.nrf_spec_live_btn.isChecked():
                self._toggle_nrf_live_sweep(False)
            self._set_nrf_monitor_ui(False)
            self._set_nrf_badge(self.nrf_badge, "R1 (CS10): UNPROBED", "BadgeSimulated")
            self._set_nrf_badge(self.nrf2_badge, "R2 (CS41): UNPROBED", "BadgeSimulated")
            self._set_nrf_badge(self.nrf_interf_badge, "ISM: CLEAN", "BadgeLive")
            self._update_dash_nrf_summary()
            self.db.end_session(self.session_id)
            self.session_id = None
            self.db.log_event("SYSTEM", "DISCONNECT", "INFO", message)
            self._append_timeline("SYSTEM", "INFO", message)

        for widget in (self.btn_connect, self.conn_badge):
            widget.style().unpolish(widget)
            widget.style().polish(widget)

        if connected:
            port_name = self.serial.current_port_name or "serial link"
            self.dash_link_lbl.setText(f"●  LIVE — {port_name}")
            self.dash_profile_lbl.setText("Profile list requested · session persisted to WAL")
        else:
            self.dash_link_lbl.setText("○  OFFLINE — no active session")
            self.dash_profile_lbl.setText("Auto profile scan queued on connect")
        self._update_nav_footer()

    def _send_cmd(self, cmd: str) -> None:
        if not self.serial.running:
            QMessageBox.information(self, "Offline", f"Connect to ESP32-S3 before sending `{cmd}`.")
            return
        base = cmd.strip().split()[0].lower()
        if base == "selftest":
            self.selftest_table.setRowCount(0)
        self._last_cmd = base
        self.serial.send_command(cmd)
        self.console_out.appendPlainText(f"> {cmd}")
        self.cmd_history.append(cmd)
        self._history_idx = -1

    def eventFilter(self, obj, event):
        console_in = getattr(self, "console_in", None)
        if console_in is not None and obj is console_in and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if key == Qt.Key.Key_Up and self.cmd_history:
                if self._history_idx == -1:
                    self._history_idx = len(self.cmd_history) - 1
                elif self._history_idx > 0:
                    self._history_idx -= 1
                self.console_in.setText(self.cmd_history[self._history_idx])
                return True
            if key == Qt.Key.Key_Down and self.cmd_history:
                if self._history_idx == -1:
                    return True
                if self._history_idx < len(self.cmd_history) - 1:
                    self._history_idx += 1
                    self.console_in.setText(self.cmd_history[self._history_idx])
                else:
                    self._history_idx = -1
                    self.console_in.clear()
                return True
        if obj is getattr(self, "mirror_page", None) and event.type() == QEvent.Type.KeyPress:
            key_map = {
                Qt.Key.Key_Up: "up", Qt.Key.Key_W: "up",
                Qt.Key.Key_Down: "down", Qt.Key.Key_S: "down",
                Qt.Key.Key_Left: "left", Qt.Key.Key_A: "left",
                Qt.Key.Key_Right: "right", Qt.Key.Key_D: "right",
                Qt.Key.Key_Return: "select", Qt.Key.Key_Enter: "select", Qt.Key.Key_Space: "select",
            }
            act = key_map.get(event.key())
            if act:
                self._send_cmd(f"input {act}")
                return True
        return super().eventFilter(obj, event)

    def _on_mirror_packet_ui(self, cmd: int, x1: int, y1: int, x2: int, y2: int, payload: bytes) -> None:
        if cmd == 0x01:  # MIRROR_CMD_INFO
            w = max(1, min(800, x1))
            h = max(1, min(800, y1))
            if w != self.mirror_w or h != self.mirror_h:
                self.mirror_w, self.mirror_h = w, h
                self.mirror_img = QImage(w, h, QImage.Format.Format_RGB888)
                self.mirror_img.fill(QColor(PALETTE["bg_console"]))
            self._render_mirror_pixmap()
            return

        if x1 > x2 or y1 > y2 or x2 >= 800 or y2 >= 800:
            return
        w = x2 - x1 + 1
        h = y2 - y1 + 1
        if w <= 0 or h <= 0 or w * h > 800 * 800:
            return
        if x2 >= self.mirror_w or y2 >= self.mirror_h:
            new_w = max(self.mirror_w, x2 + 1)
            new_h = max(self.mirror_h, y2 + 1)
            if new_w <= 800 and new_h <= 800:
                self.mirror_w, self.mirror_h = new_w, new_h
                self.mirror_img = QImage(new_w, new_h, QImage.Format.Format_RGB888)
                self.mirror_img.fill(QColor(PALETTE["bg_console"]))

        rgb = decode_mirror_pixels(cmd, w, h, payload, swap_bytes=self.mirror_swap)
        if len(rgb) < w * h * 3:
            return
        patch = QImage(rgb, w, h, w * 3, QImage.Format.Format_RGB888)
        painter = QPainter(self.mirror_img)
        painter.drawImage(x1, y1, patch)
        painter.end()
        self.mirror_frames += 1
        self._render_mirror_pixmap()

    def _render_mirror_pixmap(self) -> None:
        pix = QPixmap.fromImage(self.mirror_img)
        target_sz = self.mirror_canvas.size()
        w_avail = max(1, target_sz.width() - 4)
        h_avail = max(1, target_sz.height() - 4)
        if w_avail > 20 and h_avail > 20:
            mode = Qt.TransformationMode.SmoothTransformation if self.mirror_smooth else Qt.TransformationMode.FastTransformation
            pix = pix.scaled(w_avail, h_avail, Qt.AspectRatioMode.KeepAspectRatio, mode)
        self.mirror_canvas.setPixmap(pix)
        q_lbl = "Smooth" if self.mirror_smooth else "Sharp (1:1)"
        self.mirror_info_lbl.setText(f"Resolution: {self.mirror_w}x{self.mirror_h} | Frames: {self.mirror_frames} | Mode: {q_lbl}")

    def _toggle_mirror_swap(self) -> None:
        self.mirror_swap = not self.mirror_swap
        self.btn_mirror_swap.setText(f"Swap: {'ON' if self.mirror_swap else 'OFF'}")

    def _toggle_mirror_quality(self) -> None:
        self.mirror_smooth = not self.mirror_smooth
        self.btn_mirror_qual.setText("Smooth" if self.mirror_smooth else "Sharp")
        self._render_mirror_pixmap()

    def _save_mirror_screenshot(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save Screen Mirror", "ghostesp_screen.png", "PNG Files (*.png)")
        if path:
            self.mirror_img.save(path, "PNG")
            self.status_bar.showMessage(f"Saved screen capture to {path}")

    def _update_rgb_preview(self) -> None:
        r = self.rgb_sliders["R"].value()
        g = self.rgb_sliders["G"].value()
        b = self.rgb_sliders["B"].value()
        for k, v in (("R", r), ("G", g), ("B", b)):
            self.rgb_val_lbls[k].setText(str(v))
        hex_c = f"#{r:02X}{g:02X}{b:02X}"
        luma = 0.299 * r + 0.587 * g + 0.114 * b
        fg = "#04120c" if luma > 130 else "#f8fafc"
        self.rgb_swatch.setText(hex_c)
        self.rgb_swatch.setStyleSheet(f"background-color: {hex_c}; color: {fg}; font-family: Consolas; font-weight: bold; border-radius: 6px; border: 1px solid {PALETTE['border_subtle']};")

    def _open_rgb_picker(self) -> None:
        cur = QColor(self.rgb_sliders["R"].value(), self.rgb_sliders["G"].value(), self.rgb_sliders["B"].value())
        chosen = QColorDialog.getColor(cur, self, "Select RGB LED Color")
        if chosen.isValid():
            self.rgb_sliders["R"].setValue(chosen.red())
            self.rgb_sliders["G"].setValue(chosen.green())
            self.rgb_sliders["B"].setValue(chosen.blue())

    def _apply_custom_rgb(self) -> None:
        r = self.rgb_sliders["R"].value()
        g = self.rgb_sliders["G"].value()
        b = self.rgb_sliders["B"].value()
        presets = [
            ("off", (0, 0, 0)),
            ("red", (255, 0, 0)),
            ("green", (0, 255, 0)),
            ("blue", (0, 0, 255)),
            ("yellow", (255, 255, 0)),
            ("twh-purple", (115, 0, 225)),
            ("cyan", (0, 255, 255)),
            ("orange", (255, 165, 0)),
            ("white", (255, 255, 255)),
            ("pink", (255, 192, 203)),
        ]
        nearest = min(presets, key=lambda item: (item[1][0] - r) ** 2 + (item[1][1] - g) ** 2 + (item[1][2] - b) ** 2)[0]
        self._send_cmd(f"rgbmode {nearest}")

    def _apply_rgb_hw_config(self) -> None:
        p = self.rgb_pin_spin.value()
        c = self.rgb_cnt_spin.value()
        self._send_cmd(f"setrgbpins {p} {p} {p}")
        self._send_cmd(f"setrgbcount {c}")

    def _hardware_reset_dtr_rts(self) -> None:
        if not self.serial.running:
            QMessageBox.information(self, "Offline", "Connect to ESP32-S3 before toggling DTR/RTS.")
            return
        ok = self.serial.set_control_lines(False, False)
        self.status_bar.showMessage("DTR/RTS set LOW (hardware reset signal sent)." if ok else "Failed to set DTR/RTS.")

    def _on_temp_interval_changed(self, ms: int) -> None:
        if self.auto_temp_chk.isChecked():
            self.temp_poll_timer.start(ms)

    def _apply_profile(self, pid: int) -> None:
        self._send_cmd(f"profile apply {pid}")
        if self.serial.running:
            self._profile_refresh_timer.start(500)

    def _send_console_input(self) -> None:
        cmd = self.console_in.text().strip()
        if cmd:
            self._send_cmd(cmd)
            self.console_in.clear()

    def _poll_temperature(self) -> None:
        if self.serial.running:
            self.serial.send_command("temp json")

    def _toggle_temp_poll(self, enabled: bool) -> None:
        if enabled:
            self.temp_poll_timer.start(self.temp_poll_spin.value())
        else:
            self.temp_poll_timer.stop()

    def _reset_temp(self) -> None:
        self.temp_points.clear()
        self._redraw_temp_chart()
        if self.serial.running:
            self._send_cmd("temp reset")

    def _run_badusb_builtin(self) -> None:
        if not self.badusb_confirm_chk.isChecked():
            QMessageBox.warning(self, "Confirmation Required", "Check the explicit BadUSB confirmation box first.")
            return
        self._send_cmd("badusb run builtin --confirm")

    def _on_serial_line_ui(self, raw_line: str) -> None:
        clean = strip_ansi(raw_line)
        self.console_out.appendPlainText(clean)
        if clean:
            self.dash_log.appendPlainText(clean)
            cmd = self._last_cmd
            if cmd in ("chipinfo", "version", "uuid", "macaddr", "uptime") or any(
                k in clean for k in ("IDF", "Chip", "ESP32", "Git:", "App:", "up ", "Enabled Features:")
            ):
                self.serial_log.appendPlainText(clean)
            if cmd in ("mem", "ps", "df", "coredump") or any(
                k in clean for k in ("Free", "Heap", "Task", "task=", "/mnt", "df:", "Core", "Panic reason")
            ):
                self.health_log.appendPlainText(clean)
            if cmd in ("wpa3check", "congestion", "list", "scanap", "stopscan") or any(
                k in clean for k in ("WPA3", "Channel Congestion", "PMF:", "Cipher:", "Summary:")
            ):
                self.wifi_report_log.appendPlainText(clean)
            if cmd in ("bledetect", "blescan", "listairtags", "listflippers", "listadv", "listgatt") or any(
                k in clean for k in ("AirTag", "Flipper", "BLE ", "Advertiser")
            ):
                self.ble_log.appendPlainText(clean)
            if cmd == "profile" or "Profile" in clean:
                self.profile_log.appendPlainText(clean)
            if cmd in ("sd", "sd_config", "capture") or any(k in clean for k in ("SD", "PCAP", "/mnt")):
                self.storage_log.appendPlainText(clean)
            if cmd in ("irpin", "nfctest", "gpsinfo", "gpspin", "gpsbaud") or any(k in clean for k in ("IR", "NFC", "GPS", "NMEA")):
                self.rf_misc_log.appendPlainText(clean)
            if cmd in ("badusb", "usbkbd") or any(k in clean for k in ("BadUSB", "USB", "usbkbd")):
                self.usb_log.appendPlainText(clean)
            if cmd in ("rgbmode", "setrgbmode", "setneopixelbrightness", "getneopixelbrightness", "setrgbpins", "setrgbcount") or any(
                k in clean for k in ("RGB", "Neopixel", "Rainbow", "Police", "Strobe", "Knight")
            ):
                self.rgb_log.appendPlainText(clean)
            if cmd in ("help", "ghost") or any(k in clean for k in ("Usage:", "Commands:", "Description:")):
                self.help_log.appendPlainText(clean)

        for ev in self.parser.feed_line(raw_line):
            self._dispatch_event(ev.kind, ev.data)

        self.status_bar.showMessage(
            f"{self.serial.current_port_name or 'Disconnected'} | RX: {self.serial.rx_bytes} B | TX: {self.serial.tx_bytes} B"
        )

    @staticmethod
    def _safe_float(val, default: float = 0.0) -> float | None:
        if val is None:
            return None
        try:
            f = float(val)
        except (TypeError, ValueError):
            return None
        return f if math.isfinite(f) else None

    @staticmethod
    def _safe_int(val, default: int = 0) -> int:
        if val is None:
            return default
        if isinstance(val, bool):
            return int(val)
        if isinstance(val, float) and not math.isfinite(val):
            return default
        try:
            return int(val)
        except (TypeError, ValueError, OverflowError):
            return default

    @staticmethod
    def _set_nrf_badge(badge: QLabel, text: str, obj_name: str) -> None:
        badge.setText(text)
        badge.setObjectName(obj_name)
        badge.style().unpolish(badge)
        badge.style().polish(badge)

    def _update_dash_nrf_summary(self) -> None:
        if getattr(self, "dash_nrf_lbl", None) is not None:
            self.dash_nrf_lbl.setText(f"NRF24 {self.nrf_badge.text()}  |  {self.nrf2_badge.text()}")

    def _dispatch_event(self, kind: str, d: dict) -> None:
        if kind == "temp_json":
            c = self._safe_float(d.get("temp_c"))
            f = self._safe_float(d.get("temp_f"))
            if c is None:
                return
            if f is None:
                f = (c * 9.0 / 5.0) + 32.0
            sram = max(0, self._safe_int(d.get("sram_free_kb"), 0))
            psram = max(0, self._safe_int(d.get("psram_free_kb"), 0))
            min_c = self._safe_float(d.get("min_c"))
            max_c = self._safe_float(d.get("max_c"))
            avg_c = self._safe_float(d.get("avg_c"))
            samples = self._safe_int(d.get("samples"), 0)
            self.kpi_temp.setText(f"{c:.1f} C")
            self.kpi_sram.setText(f"{sram} KB")
            self.kpi_psram.setText(f"{psram / 1024.0:.1f} MB")
            self.temp_now_lbl.setText(f"{c:.1f} C ({f:.1f} F)")
            self.temp_stats_lbl.setText(
                f"Min: {(min_c if min_c is not None else c):.1f} C | "
                f"Max: {(max_c if max_c is not None else c):.1f} C | "
                f"Avg: {(avg_c if avg_c is not None else c):.1f} C | "
                f"HW Range: {self._safe_int(d.get('range_min'), -10)}..{self._safe_int(d.get('range_max'), 80)} C | "
                f"Samples: {samples}"
            )
            if d.get("valid"):
                self.temp_points.append(c)
                self._redraw_temp_chart()
                self.db.log_temp_sample(
                    c, f,
                    min_c if min_c is not None else c,
                    max_c if max_c is not None else c,
                    avg_c if avg_c is not None else c,
                    sram, psram,
                )
            if c > 75.0 and getattr(self, "alert_temp_chk", None) and self.alert_temp_chk.isChecked():
                self._append_timeline("THERMAL_ALERT", "HIGH", f"ESP32-S3 Die Temp reached {c:.1f} C (> 75 C)")
                self.status_bar.showMessage(f"ALERT: High Die Temp {c:.1f} C")
        elif kind == "temp_text":
            c = float(d["temp_c"])
            self.kpi_temp.setText(f"{c:.1f} C")
            self.temp_now_lbl.setText(f"{c:.1f} C ({d['temp_f']:.1f} F) [{d['band']}]")
            self.temp_points.append(c)
            self._redraw_temp_chart()
            if c > 75.0 and getattr(self, "alert_temp_chk", None) and self.alert_temp_chk.isChecked():
                self._append_timeline("THERMAL_ALERT", "HIGH", f"ESP32-S3 Die Temp reached {c:.1f} C (> 75 C)")
                self.status_bar.showMessage(f"ALERT: High Die Temp {c:.1f} C")
        elif kind == "wifi_ap":
            self._upsert_wifi(d)
        elif kind == "ble_device":
            self._upsert_ble(d)
        elif kind == "nrf24_status":
            r1 = bool(d.get("r1"))
            r2 = bool(d.get("r2"))
            self._set_nrf_badge(self.nrf_badge, f"R1 (CS10): {'CONNECTED' if r1 else 'DISCONNECTED'}", "BadgeLive" if r1 else "BadgeOffline")
            self._set_nrf_badge(self.nrf2_badge, f"R2 (CS41): {'CONNECTED' if r2 else 'DISCONNECTED'}", "BadgeLive" if r2 else "BadgeOffline")
            self._update_dash_nrf_summary()
        elif kind == "nrf24_dual_sweep":
            r1 = bool(d.get("r1"))
            r2 = bool(d.get("r2"))
            self._set_nrf_badge(self.nrf_badge, f"R1 (CS10): {'CONNECTED' if r1 else 'DISCONNECTED'}", "BadgeLive" if r1 else "BadgeOffline")
            self._set_nrf_badge(self.nrf2_badge, f"R2 (CS41): {'CONNECTED' if r2 else 'DISCONNECTED'}", "BadgeLive" if r2 else "BadgeOffline")
            self._update_dash_nrf_summary()
            msg = f"NRF24 Sweep [{d['mode']}] {d['elapsed_ms']} ms (R1={'ON' if r1 else 'OFF'}, R2={'ON' if r2 else 'OFF'})"
            self.nrf_log.appendPlainText(msg)
            self.status_bar.showMessage(msg)
        elif kind == "nrf24_detect":
            self._nrf_detect_seen_in_sweep = True
            self._apply_ism_detection(d, log_alert=True)
        elif kind == "nrf24_linktest":
            msg = f"RF Link Test CH {d['channel']}: {d['rx']}/{d['sent']} ACKs ({d['ok_pct']:.1f}%)"
            self.nrf_log.appendPlainText(msg)
            self.status_bar.showMessage(msg)
        elif kind == "wardrive_csv":
            self._append_wardrive_row(d["row"])
        elif kind == "nrf24_line":
            txt = d["text"]
            self.nrf_log.appendPlainText(txt)
            is_r2 = any(tok in txt for tok in ("[RADIO 2]", "CS=41", "Radio #2", "Radio 2", "NRF24 #2"))
            is_r1 = any(tok in txt for tok in ("[RADIO 1]", "CS=10", "Radio #1", "Radio 1", "NRF24 #1"))
            targets: list[tuple[QLabel, str]] = []
            if is_r1:
                targets.append((self.nrf_badge, "R1 (CS10)"))
            if is_r2:
                targets.append((self.nrf2_badge, "R2 (CS41)"))
            if not targets:
                targets.append((self.nrf_badge, "R1 (CS10)"))
            if "UNRESPONSIVE" in txt or "DUAL RADIO REQUIRED" in txt or "Neither Radio" in txt or "Radio 2 unresponsive" in txt:
                for badge, prefix in targets:
                    if "DUAL RADIO REQUIRED" in txt and badge is self.nrf_badge:
                        continue
                    self._set_nrf_badge(badge, f"{prefix}: DISCONNECTED", "BadgeOffline")
            elif "RESPONSIVE" in txt:
                for badge, prefix in targets:
                    self._set_nrf_badge(badge, f"{prefix}: CONNECTED", "BadgeLive")
            self._update_dash_nrf_summary()
        elif kind == "nrf24_sweep_start":
            self.sweep_bins.clear()
            self._nrf_detect_seen_in_sweep = False
        elif kind == "nrf24_sweep_bin":
            ch = d["channel"]
            pct = d["activity_pct"]
            self.sweep_bins[ch] = pct
            if pct > self.nrf_peak_hold.get(ch, 0):
                self.nrf_peak_hold[ch] = pct
            self.db.log_nrf24_bin(ch, d["freq_mhz"], pct)
            self._redraw_nrf_chart()
        elif kind == "nrf24_sweep_fast":
            self._nrf_detect_seen_in_sweep = False
            for ch, pct in enumerate(d["bins"]):
                self.sweep_bins[ch] = pct
                if pct > self.nrf_peak_hold.get(ch, 0):
                    self.nrf_peak_hold[ch] = pct
                if pct > 0:
                    self.db.log_nrf24_bin(ch, 2400 + ch, pct)
            self._redraw_nrf_chart()
        elif kind == "nrf24_sweep_complete":
            row = [self.sweep_bins.get(c, 0) for c in range(126)]
            self.nrf_waterfall_history.append(row)
            if not self._nrf_detect_seen_in_sweep:
                peak_row = [self.nrf_peak_hold.get(c, 0) for c in range(126)]
                cls_res = classify_ism_interference(row, peak_row)
                ble_adv = cls_res["ble_adv"]
                self._apply_ism_detection(
                    {
                        "active": cls_res["active_channels"],
                        "occ_pct": cls_res["occupancy_pct"],
                        "peak_ch": cls_res["peak_ch"],
                        "peak_pct": cls_res["peak_val"],
                        "ble37": ble_adv[37],
                        "ble38": ble_adv[38],
                        "ble39": ble_adv[39],
                        "best_wifi": cls_res["best_wifi_ch"],
                        "class": cls_res["class"],
                    },
                    log_alert=True,
                )
            self._nrf_detect_seen_in_sweep = False
            self._redraw_nrf_chart()
            self._redraw_nrf_waterfall()
        elif kind == "nrf24_sniff_state":
            state = d["state"]
            if state == "STARTED":
                self.nrf_sniff_status.setText(f"SNIFFING ({d['details']})")
                self.nrf_sniff_status.setObjectName("BadgeLive")
            else:
                self.nrf_sniff_status.setText("IDLE")
                self.nrf_sniff_status.setObjectName("BadgeSimulated")
            self.nrf_sniff_status.style().unpolish(self.nrf_sniff_status)
            self.nrf_sniff_status.style().polish(self.nrf_sniff_status)
        elif kind == "nrf24_packet":
            self.nrf_pkt_counter += 1
            ts = time.strftime("%H:%M:%S")
            radio_lbl = f"R{d.get('radio', 1)}"
            self.nrf_pkt_table.insertRow(0)
            vals = [
                str(self.nrf_pkt_counter),
                ts,
                f"CH {d['channel']} ({d['freq_mhz']})",
                d["rate"],
                d["protocol"],
                d["summary"],
                d["hex"],
                radio_lbl,
            ]
            for idx, val in enumerate(vals):
                self.nrf_pkt_table.setItem(0, idx, QTableWidgetItem(val))
            while self.nrf_pkt_table.rowCount() > 300:
                self.nrf_pkt_table.removeRow(self.nrf_pkt_table.rowCount() - 1)
            self.nrf_pkt_count_lbl.setText(f"{self.nrf_pkt_table.rowCount()} pkts")
            if self.nrf_pkt_filter.text().strip() or self.nrf_pkt_radio_filter.currentIndex() != 0:
                self._filter_nrf_packets(self.nrf_pkt_filter.text())
        elif kind == "profile_row":
            self._upsert_profile(d)
        elif kind == "selftest_row":
            self._upsert_selftest(d)
        elif kind == "rogue_summary":
            self.sec_summary.setText(f"Rogue Detector: {d['status']} | APs: {d['tracked_aps']} | Threats: {d['threats']}")
        elif kind == "deauth_summary":
            self.kpi_threats.setText(f"{d['total_deauths']} / {d['rate_fps']} fps")
            self.sec_summary.setText(
                f"DeauthMon: {d['status']} | Deauths: {d['total_deauths']} | Disassocs: {d['disassocs']} | Rate: {d['rate_fps']} fps"
            )
        elif kind == "deauth_event":
            r = self.deauth_table.rowCount()
            self.deauth_table.insertRow(r)
            for idx, key in enumerate(("time_s", "frame_type", "transmitter", "receiver", "reason")):
                self.deauth_table.setItem(r, idx, QTableWidgetItem(str(d[key])))
            while self.deauth_table.rowCount() > 500:
                self.deauth_table.removeRow(0)
            self.db.log_deauth_event(d["frame_type"], d["transmitter"], d["receiver"], d["reason"])
        elif kind == "timeline":
            self.db.log_event(d["subsystem"], "EVENT", d["severity"], d["details"])
            self._append_timeline(d["subsystem"], d["severity"], d["details"])

    @staticmethod
    def _find_row_by_col0(tbl: QTableWidget, key: str) -> int | None:
        for r in range(tbl.rowCount()):
            it = tbl.item(r, 0)
            if it is not None and it.text() == key:
                return r
        return None

    def _upsert_wifi(self, d: dict) -> None:
        bssid = d["bssid"]
        vendor = d["vendor"] or lookup_oui(bssid)
        vals = [bssid, d["ssid"], str(d["channel"]), str(d["rssi"]), d["security"], vendor, d["threat"]]
        was_sorting = self.wifi_table.isSortingEnabled()
        self.wifi_table.setSortingEnabled(False)
        try:
            row = self._find_row_by_col0(self.wifi_table, bssid)
            if row is None:
                row = self.wifi_table.rowCount()
                self.wifi_table.insertRow(row)
            self.known_aps[bssid] = row
            for c, v in enumerate(vals):
                self.wifi_table.setItem(row, c, QTableWidgetItem(v))
        finally:
            self.wifi_table.setSortingEnabled(was_sorting)
        self.wifi_aps_cache[bssid] = d
        best_ch, best_load = recommend_wifi_channel(self.wifi_aps_cache.values())
        self.wifi_dsp_lbl.setText(f"Cleanest 2.4G Ch: CH {best_ch} (Interference: {best_load})")
        self.kpi_aps.setText(str(len(self.known_aps)))
        self._update_foxhunt_rssi(bssid, int(d["rssi"]), d["ssid"])
        self._check_watchlist_mac(bssid, f"WiFi {d['ssid']} ({d['rssi']} dBm)")
        self.db.log_ap(
            bssid, d["ssid"], int(d["channel"]), int(d["rssi"]), d["security"],
            0 if d["threat"] in ("CLEAN", "NONE") else 1, d["threat"], vendor,
        )

    def _upsert_ble(self, d: dict) -> None:
        mac = d["mac"]
        dist_m, zone = estimate_ble_distance(int(d["rssi"]))
        oui = lookup_oui(mac)
        oui_tag = f"[{oui}] " if oui else ""
        prox_tag = f"[{zone} ~{dist_m}m] " if dist_m > 0 else ""
        details = f"{oui_tag}{prox_tag}{d['details']}"
        vals = [mac, d["name"], str(d["rssi"]), d["dev_type"], details]
        self._update_foxhunt_rssi(mac, int(d["rssi"]), d["name"])
        self._check_watchlist_mac(mac, f"BLE {d['name']} ({d['rssi']} dBm)")
        was_sorting = self.ble_table.isSortingEnabled()
        self.ble_table.setSortingEnabled(False)
        try:
            row = self._find_row_by_col0(self.ble_table, mac)
            if row is None:
                row = self.ble_table.rowCount()
                self.ble_table.insertRow(row)
            self.known_bles[mac] = row
            for c, v in enumerate(vals):
                self.ble_table.setItem(row, c, QTableWidgetItem(v))
        finally:
            self.ble_table.setSortingEnabled(was_sorting)
        self.kpi_ble.setText(str(len(self.known_bles)))
        self.db.log_ble_device(mac, d["name"], int(d["rssi"]), d["dev_type"], d["details"])

    def _upsert_profile(self, d: dict) -> None:
        pid = d["id"]
        while self.profile_table.rowCount() <= pid:
            self.profile_table.insertRow(self.profile_table.rowCount())
        for c, val in enumerate([str(pid), d["name"], "ACTIVE *" if d["active"] else "no", d["description"]]):
            self.profile_table.setItem(pid, c, QTableWidgetItem(val))

    def _upsert_selftest(self, d: dict) -> None:
        r = self.selftest_table.rowCount()
        self.selftest_table.insertRow(r)
        for c, key in enumerate(("subsystem", "test", "result", "details")):
            item = QTableWidgetItem(str(d[key]))
            if d["result"] == "PASS":
                item.setForeground(QColor(PALETTE["accent_green"]))
            elif d["result"] == "FAIL":
                item.setForeground(QColor(PALETTE["accent_red"]))
            elif d["result"] in ("WARNING", "HW REQUIRED"):
                item.setForeground(QColor(PALETTE["accent_amber"]))
            self.selftest_table.setItem(r, c, item)
        test_name = str(d.get("test", ""))
        if "NRF24L01+ #1" in test_name or "CS10" in test_name:
            if d["result"] == "PASS":
                self._set_nrf_badge(self.nrf_badge, "R1 (CS10): CONNECTED", "BadgeLive")
            else:
                self._set_nrf_badge(self.nrf_badge, "R1 (CS10): DISCONNECTED", "BadgeOffline")
            self._update_dash_nrf_summary()
        elif "NRF24L01+ #2" in test_name or "CS41" in test_name:
            if d["result"] == "PASS":
                self._set_nrf_badge(self.nrf2_badge, "R2 (CS41): CONNECTED", "BadgeLive")
            else:
                self._set_nrf_badge(self.nrf2_badge, "R2 (CS41): DISCONNECTED", "BadgeOffline")
            self._update_dash_nrf_summary()

    def _append_timeline(self, subsystem: str, severity: str, details: str) -> None:
        self.timeline_table.insertRow(0)
        ts = time.strftime("%H:%M:%S")
        for c, v in enumerate((ts, subsystem, severity, details)):
            self.timeline_table.setItem(0, c, QTableWidgetItem(v))
        while self.timeline_table.rowCount() > 500:
            self.timeline_table.removeRow(self.timeline_table.rowCount() - 1)

    def _redraw_temp_chart(self) -> None:
        self.temp_chart.ax.clear()
        self.temp_chart._style_axes()
        if self.temp_points:
            xs = list(range(len(self.temp_points)))
            ys = list(self.temp_points)
            dsp_t = analyze_temperature_series(ys, self.temp_poll_spin.value())
            self.temp_chart.ax.plot(xs, ys, color=PALETTE["accent_amber"], linewidth=1.6, marker="o", markersize=2.5, alpha=0.85, label="Raw Die Temp")
            if dsp_t["ema"]:
                self.temp_chart.ax.plot(xs, dsp_t["ema"], color=PALETTE["accent_cyan"], linewidth=1.8, linestyle="--", label="EMA Trend")
            self.temp_chart.ax.set_ylabel("C", color=PALETTE["text_secondary"], fontsize=8)
            y_lo = min(ys) - 3.0
            y_hi = max(ys) + 3.0
            self.temp_chart.ax.set_ylim(y_lo, y_hi)
            if len(xs) > 1:
                self.temp_chart.ax.set_xlim(0, len(xs) - 1)
            self.temp_chart.ax.legend(loc="upper left", fontsize=7, facecolor=PALETTE["bg_surface"], edgecolor=PALETTE["border_subtle"], labelcolor=PALETTE["text_primary"])
        self.temp_chart.canvas.draw_idle()

    def _redraw_nrf_chart(self) -> None:
        if not hasattr(self, "nrf_websdr"):
            return
        xs = list(range(126))
        raw_ys = [self.sweep_bins.get(c, 0) for c in xs]
        if not (any(raw_ys) or self.nrf_peak_hold):
            return

        alpha = 0.40 if self.nrf_ema_chk.isChecked() else 1.0
        smoothed, self.nrf_ema_state = smooth_spectrum(
            raw_ys,
            prev_ema=self.nrf_ema_state if self.nrf_ema_chk.isChecked() else None,
            alpha=alpha,
            spatial_smooth=self.nrf_hanning_chk.isChecked(),
        )
        ys = smoothed.tolist()
        metrics = analyze_spectrum_metrics(ys)
        peak_ch = int(metrics["peak_ch"])
        peak_val = float(metrics["peak_val"])

        self._nrf_spec_count += 1
        freqs = np.arange(126, dtype=np.float64) + 2400.0
        self.nrf_websdr.set_max_hold(self.nrf_max_hold_chk.isChecked())
        self.nrf_websdr.update_trace(
            freqs_mhz=freqs,
            power=smoothed,
            meta_line1=(
                "Start 2.400000 GHz   Center 2.462500 GHz   Span 126.000 MHz   "
                "Stop 2.525000 GHz   RBW 1.00 MHz   Bins 126   Ref 100 %   Div 25 %"
            ),
            meta_line2=(
                f"NoiseFloor {metrics['noise_floor']}%  ·  OBW {metrics['obw_mhz']} MHz  ·  "
                f"Best WiFi CH {metrics['best_wifi_ch']}  ·  Mode NRF24L01+ SPI2"
            ),
            stats_line=(
                f"2.4 GHz ISM Sweep  ·  {peak_ch} CH ({metrics['peak_freq_mhz']} MHz) peak @ {peak_val:.1f}%  ·  "
                f"NRF24 #{self._nrf_spec_count}"
            ),
        )
        self.nrf_spec_readout.setText(
            f"NoiseFloor: {metrics['noise_floor']}%  |  OBW: {metrics['obw_mhz']} MHz  |  "
            f"Peak: CH {peak_ch} ({metrics['peak_freq_mhz']} MHz @ {peak_val:.1f}%)  |  "
            f"Best WiFi: CH {metrics['best_wifi_ch']}"
        )

    def _redraw_nrf_waterfall(self) -> None:
        top_ax = self.nrf_wf_top_ax
        wf_ax = self.nrf_wf_ax
        cax = self.nrf_wf_cax
        top_ax.clear()
        wf_ax.clear()
        cax.clear()

        for ax in (top_ax, wf_ax):
            ax.set_facecolor(PALETTE["bg_console"])
            ax.tick_params(colors=PALETTE["text_secondary"], labelsize=8)
            for spine in ax.spines.values():
                spine.set_color(PALETTE["border_subtle"])

        xs = list(range(126))
        raw_ys = [self.sweep_bins.get(c, 0) for c in xs]
        ys_s, _ = smooth_spectrum(raw_ys, prev_ema=self.nrf_ema_state, alpha=0.5, spatial_smooth=self.nrf_wf_smooth_chk.isChecked())
        ys = ys_s.tolist()
        top_ax.fill_between(xs, ys, 0, color=PALETTE["accent_cyan"], alpha=0.32)
        top_ax.plot(xs, ys, color=PALETTE["accent_cyan"], linewidth=1.3)
        if self.nrf_peak_hold:
            peaks = [self.nrf_peak_hold.get(c, 0) for c in xs]
            top_ax.plot(xs, peaks, color=PALETTE["accent_amber"], linewidth=1.0, linestyle="--", alpha=0.85, label="Max-Hold")
        top_ax.set_ylim(0, 102)
        top_ax.set_xlim(0, 125)
        top_ax.grid(True, color=PALETTE["border_subtle"], linestyle="--", linewidth=0.5, alpha=0.6)
        top_ax.tick_params(labelbottom=False)
        top_ax.set_ylabel("Act %", color=PALETTE["text_secondary"], fontsize=8)

        gain = self.nrf_wf_gain.value() / 10.0
        vmax = max(20.0, 100.0 / gain)
        cmap = self.nrf_wf_cmap.currentText()
        interp = self.nrf_wf_interp.currentText()
        persist = self.nrf_wf_persist.value() / 100.0

        matrix = process_waterfall_matrix(
            list(self.nrf_waterfall_history),
            spatial_smooth=self.nrf_wf_smooth_chk.isChecked(),
            persistence=persist,
        )
        im = wf_ax.imshow(
            matrix,
            aspect="auto",
            cmap=cmap,
            vmin=0,
            vmax=vmax,
            origin="upper",
            extent=[0, 125, len(matrix), 0],
            interpolation=interp,
        )
        for ch_m in (12, 37, 62):
            wf_ax.axvline(ch_m, color="#ffffff", linestyle=":", linewidth=0.6, alpha=0.25)

        wf_ax.set_xlim(0, 125)
        wf_ax.set_xticks([0, 20, 40, 60, 80, 100, 125])
        wf_ax.set_xticklabels(["2.400", "2.420", "2.440", "2.460", "2.480", "2.500", "2.525 GHz"])
        wf_ax.set_xlabel("Frequency (GHz)", color=PALETTE["text_secondary"], fontsize=8)
        wf_ax.set_ylabel("Sweep History", color=PALETTE["text_secondary"], fontsize=8)

        cb = self.nrf_wf_figure.colorbar(im, cax=cax)
        cb.ax.tick_params(colors=PALETTE["text_secondary"], labelsize=7)
        cb.outline.set_edgecolor(PALETTE["border_subtle"])

        mode = "LIVE" if self.nrf_live_btn.isChecked() else "IDLE"
        self.nrf_wf_readout.setText(
            f"Center: 2.4625 GHz   |   Span: 126.0 MHz   |   Sweeps: {len(self.nrf_waterfall_history)} / 120   |   Mode: {mode}"
        )
        self.nrf_wf_canvas.draw_idle()

    def _on_wf_persist_changed(self, val: int) -> None:
        self.nrf_wf_persist_lbl.setText(f"Persistence Decay: {val / 100.0:.2f}")
        self._redraw_nrf_waterfall()

    def _reset_nrf_peak_hold(self) -> None:
        self.nrf_peak_hold.clear()
        self._redraw_nrf_chart()
        self._redraw_nrf_waterfall()

    def _set_nrf_monitor_ui(self, checked: bool) -> None:
        for btn in (self.nrf_monitor_btn, self.nrf_wf_monitor_btn):
            btn.blockSignals(True)
            btn.setChecked(checked)
            btn.setText("Continuous Monitor: ON" if checked else "Continuous Monitor: OFF")
            btn.setObjectName("PrimaryBtn" if checked else "")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
            btn.blockSignals(False)

    def _toggle_nrf_monitor(self, checked: bool) -> None:
        if checked:
            if not self.serial.running:
                self._set_nrf_monitor_ui(False)
                self._send_cmd("nrf24lab monitor")
                return
            self._set_nrf_monitor_ui(True)
            if self.nrf_live_timer.isActive() or self.nrf_live_btn.isChecked() or self.nrf_spec_live_btn.isChecked():
                self._toggle_nrf_live_sweep(False)
            self._send_cmd("nrf24lab monitor")
        else:
            self._set_nrf_monitor_ui(False)
            if self.serial.running:
                self._send_cmd("nrf24lab stop")

    def _stop_nrf_radio(self) -> None:
        if self.nrf_live_timer.isActive() or self.nrf_live_btn.isChecked() or self.nrf_spec_live_btn.isChecked():
            self._toggle_nrf_live_sweep(False)
        self._set_nrf_monitor_ui(False)
        self._send_cmd("nrf24lab stop")

    def _apply_ism_detection(self, d: dict, log_alert: bool = True) -> None:
        cls_name = str(d.get("class", "CLEAN")).upper()
        occ = d.get("occ_pct", 0)
        b37 = d.get("ble37", 0)
        b38 = d.get("ble38", 0)
        b39 = d.get("ble39", 0)
        best_wifi = d.get("best_wifi", 1)
        peak_ch = d.get("peak_ch", 0)
        peak_pct = d.get("peak_pct", 0)

        if cls_name == "CLEAN":
            badge_txt, badge_obj = "ISM: CLEAN", "BadgeLive"
        elif cls_name == "WIFI_CONGESTION":
            badge_txt, badge_obj = "ISM: WIFI CONGESTION", "BadgeSimulated"
        elif cls_name == "BLE_BURST":
            badge_txt, badge_obj = "ISM: BLE BURST", "BadgeSimulated"
        else:
            badge_txt, badge_obj = "ISM: INTERFERENCE DETECTED", "BadgeOffline"

        self._set_nrf_badge(self.nrf_interf_badge, badge_txt, badge_obj)
        self.nrf_band_readout.setText(
            f"Occupancy: {occ}%   ·   BLE Adv (37/38/39): {b37}/{b38}/{b39}%   ·   "
            f"Best WiFi: CH {best_wifi}   ·   Class: {cls_name}"
        )

        if log_alert and cls_name in ("BROADBAND_INTERFERENCE", "NARROWBAND_CARRIER"):
            details = (
                f"{cls_name} detected (occ={occ}%, peak=CH {peak_ch} @ {peak_pct}%, "
                f"best_wifi=CH {best_wifi})"
            )
            self.db.log_event("NRF24_ISM", "DETECT", "HIGH", details)
            self._append_timeline("NRF24_ISM", "HIGH", details)
            self.status_bar.showMessage(f"ISM ALERT: {details}")

    def _on_wf_gain_changed(self, val: int) -> None:
        self.nrf_wf_gain_lbl.setText(f"Contrast / Gain: {val / 10.0:.1f}x")
        self._redraw_nrf_waterfall()

    def _update_nrf_poll_interval(self, text: str) -> None:
        ms = int(text.split()[0])
        if self.nrf_live_timer.isActive():
            self.nrf_live_timer.start(ms)

    def _clear_nrf_waterfall(self) -> None:
        self.nrf_waterfall_history.clear()
        self._redraw_nrf_waterfall()

    def _export_nrf_waterfall_png(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export Waterfall PNG", "nrf24_waterfall.png", "PNG Images (*.png)")
        if path:
            self.nrf_wf_figure.savefig(path, dpi=150, facecolor=self.nrf_wf_figure.get_facecolor())
            self.status_bar.showMessage(f"Exported waterfall spectrogram to {path}")

    def _toggle_nrf_live_sweep(self, checked: bool) -> None:
        for btn, off_txt, on_txt in (
            (self.nrf_live_btn, "Live Waterfall: OFF", "Live Waterfall: ON"),
            (self.nrf_spec_live_btn, "Live Sweep: OFF", "Live Sweep: ON"),
        ):
            btn.blockSignals(True)
            btn.setChecked(checked)
            btn.setText(on_txt if checked else off_txt)
            btn.setObjectName("PrimaryBtn" if checked else "")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
            btn.blockSignals(False)

        if checked:
            ms = int(self.nrf_wf_interval.currentText().split()[0])
            self.nrf_live_timer.start(ms)
            if self.serial.running:
                cmd = "nrf24lab dualsweep 25" if self.nrf_dual_sweep_chk.isChecked() else "nrf24lab sweep 25 fast"
                self._send_cmd(cmd)
        else:
            self.nrf_live_timer.stop()
        self._redraw_nrf_waterfall()

    def _poll_nrf_sweep(self) -> None:
        if self.serial.running:
            cmd = "nrf24lab dualsweep 25" if self.nrf_dual_sweep_chk.isChecked() else "nrf24lab sweep 25 fast"
            self._send_cmd(cmd)

    def _apply_nrf_sniff_preset(self, text: str) -> None:
        presets = {
            "BLE Adv Ch37 (CH 2)": (2, "1Mbps"),
            "BLE Adv Ch38 (CH 26)": (26, "1Mbps"),
            "BLE Adv Ch39 (CH 80)": (80, "1Mbps"),
            "Wi-Fi Ch1 (CH 12)": (12, "2Mbps"),
            "Wi-Fi Ch6 (CH 37)": (37, "2Mbps"),
            "Wi-Fi Ch11 (CH 62)": (62, "2Mbps"),
        }
        if text in presets:
            ch, rate = presets[text]
            self.nrf_sniff_ch.setValue(ch)
            self.nrf_sniff_rate.setCurrentText(rate)

    def _start_nrf_sniff(self) -> None:
        if self.nrf_live_btn.isChecked():
            self._toggle_nrf_live_sweep(False)
        ch = self.nrf_sniff_ch.value()
        rate = self.nrf_sniff_rate.currentText().lower()
        self._send_cmd(f"nrf24lab sniff {ch} {rate}")

    def _start_nrf_dual_sniff(self) -> None:
        if self.nrf_live_btn.isChecked():
            self._toggle_nrf_live_sweep(False)
        ch1 = self.nrf_sniff_ch.value()
        ch2 = self.nrf_sniff_ch2.value()
        rate = self.nrf_sniff_rate.currentText().lower()
        self._send_cmd(f"nrf24lab dualsniff {ch1} {ch2} {rate}")

    def _clear_nrf_packets(self) -> None:
        self.nrf_pkt_table.setRowCount(0)
        self.nrf_pkt_counter = 0
        self.nrf_pkt_count_lbl.setText("0 pkts")
        self.nrf_pkt_inspector.setPlainText(
            "Select any captured frame in the table above to inspect its 32-byte Hex + ASCII dump and decoded fields."
        )

    def _filter_nrf_packets(self, query: str) -> None:
        q = query.strip().lower()
        rfilter = self.nrf_pkt_radio_filter.currentText() if getattr(self, "nrf_pkt_radio_filter", None) else "All Radios"
        want_radio = "R1" if "R1" in rfilter else ("R2" if "R2" in rfilter else "")
        for r in range(self.nrf_pkt_table.rowCount()):
            row_txt = " ".join(
                (self.nrf_pkt_table.item(r, c).text() if self.nrf_pkt_table.item(r, c) else "")
                for c in range(self.nrf_pkt_table.columnCount())
            ).lower()
            radio_txt = self.nrf_pkt_table.item(r, 7).text() if self.nrf_pkt_table.item(r, 7) else ""
            hide_q = bool(q and q not in row_txt)
            hide_r = bool(want_radio and radio_txt != want_radio)
            self.nrf_pkt_table.setRowHidden(r, hide_q or hide_r)

    def _inspect_selected_nrf_packet(self) -> None:
        rows = self.nrf_pkt_table.selectionModel().selectedRows()
        if not rows:
            return
        r = rows[0].row()
        pkt_id = self.nrf_pkt_table.item(r, 0).text()
        ts = self.nrf_pkt_table.item(r, 1).text()
        ch_freq = self.nrf_pkt_table.item(r, 2).text()
        rate = self.nrf_pkt_table.item(r, 3).text()
        proto = self.nrf_pkt_table.item(r, 4).text()
        summary = self.nrf_pkt_table.item(r, 5).text()
        hex_str = self.nrf_pkt_table.item(r, 6).text()

        try:
            raw = bytes.fromhex(hex_str)
        except ValueError:
            raw = b""

        lines = [
            f"Frame #{pkt_id}  |  Time: {ts}  |  {ch_freq} MHz  |  Rate: {rate}  |  Protocol: {proto}",
            f"Summary: {summary}",
            "-" * 78,
        ]
        for off in range(0, len(raw), 16):
            chunk = raw[off:off + 16]
            hex_part = " ".join(f"{b:02X}" for b in chunk)
            ascii_part = "".join(chr(b) if 32 <= b <= 126 else "." for b in chunk)
            lines.append(f"{off:04X}:  {hex_part:<47}  |{ascii_part}|")
        self.nrf_pkt_inspector.setPlainText("\n".join(lines))

    def _export_nrf_packets_csv(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export NRF24 Packets", "nrf24_packets.csv", "CSV Files (*.csv)")
        if path:
            try:
                self._export_table_csv(self.nrf_pkt_table, path)
                self.status_bar.showMessage(f"Exported {self.nrf_pkt_table.rowCount()} NRF24 packets to {path}")
            except OSError as exc:
                QMessageBox.critical(self, "Export Error", f"Failed to export CSV: {exc}")

    def _export_nrf_packets_pcap(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export NRF24 PCAP (Wireshark)", "nrf24_capture.pcap", "PCAP Files (*.pcap)")
        if path:
            try:
                pkts = []
                for r in range(self.nrf_pkt_table.rowCount()):
                    ch_txt = self.nrf_pkt_table.item(r, 2).text() if self.nrf_pkt_table.item(r, 2) else "CH 0"
                    ch_num = int(ch_txt.split()[1]) if len(ch_txt.split()) > 1 and ch_txt.split()[1].isdigit() else 0
                    hex_str = self.nrf_pkt_table.item(r, 6).text() if self.nrf_pkt_table.item(r, 6) else ""
                    pkts.append({"channel": ch_num, "pipe": 0, "hex": hex_str})
                cnt = write_nrf24_pcap(path, pkts)
                self.status_bar.showMessage(f"Exported {cnt} NRF24 frames to PCAP: {path}")
            except OSError as exc:
                QMessageBox.critical(self, "Export Error", f"Failed to export PCAP: {exc}")

    def _lock_selected_foxhunt_ap(self) -> None:
        rows = self.wifi_table.selectionModel().selectedRows()
        if rows:
            bssid = self.wifi_table.item(rows[0].row(), 0).text()
            self.foxhunt_input.setText(bssid)
            self.foxhunt_target = bssid.upper()
            self.status_bar.showMessage(f"Foxhunt locked onto {self.foxhunt_target}")

    def _update_foxhunt_rssi(self, mac: str, rssi: int, label: str = "") -> None:
        target = self.foxhunt_input.text().strip().upper() if getattr(self, "foxhunt_input", None) else ""
        if not target or mac.upper() != target:
            return
        pct = max(0, min(100, int((rssi + 95) * 100 / 70)))
        self.foxhunt_bar.setValue(pct)
        self.foxhunt_bar.setFormat(f"{label or mac}: {rssi} dBm ({pct}%)")

    def _check_watchlist_mac(self, mac: str, context: str) -> None:
        watch = self.alert_mac_input.text().strip().upper() if getattr(self, "alert_mac_input", None) else ""
        if watch and mac.upper() == watch:
            self._append_timeline("WATCHLIST_HIT", "HIGH", f"Target {mac} detected: {context}")
            self.status_bar.showMessage(f"WATCHLIST ALERT: {mac} ({context})")

    def _replay_db_temp(self) -> None:
        rows = self.db.get_temp_samples(limit=120)
        if not rows:
            self.status_bar.showMessage("No saved temperature samples in SQLite DB to replay.")
            return
        self.temp_points.clear()
        for r in rows:
            self.temp_points.append(float(r["temp_c"]))
        self._redraw_temp_chart()
        self._switch_page(3)
        self.status_bar.showMessage(f"Replayed {len(self.temp_points)} temperature samples from DB.")

    def _replay_db_spectrum(self) -> None:
        rows = self.db.get_latest_nrf24_sweep(126)
        if not rows:
            self.status_bar.showMessage("No saved NRF24 sweep bins in SQLite DB to replay.")
            return
        self.sweep_bins.clear()
        for r in rows:
            self.sweep_bins[int(r["channel"])] = int(r["activity_pct"])
        row = [self.sweep_bins.get(c, 0) for c in range(126)]
        self.nrf_waterfall_history.append(row)
        self._redraw_nrf_chart()
        self._redraw_nrf_waterfall()
        self._switch_page(9)
        self.status_bar.showMessage(f"Replayed {len(rows)} NRF24 spectrum bins from DB.")

    def _load_persisted_snapshot(self) -> None:
        for ev in self.db.get_events(limit=50):
            self.timeline_table.insertRow(self.timeline_table.rowCount())
            r = self.timeline_table.rowCount() - 1
            for c, k in enumerate(("timestamp", "subsystem", "severity", "details")):
                self.timeline_table.setItem(r, c, QTableWidgetItem(str(ev[k] or "")))

    def _clear_wifi(self) -> None:
        self.wifi_table.setRowCount(0)
        self.known_aps.clear()
        self.kpi_aps.setText("0")

    def _clear_ble(self) -> None:
        self.ble_table.setRowCount(0)
        self.known_bles.clear()
        self.kpi_ble.setText("0")

    def _export_wifi_csv(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export Wi-Fi APs", "wifi_aps.csv", "CSV Files (*.csv)")
        if path:
            self._export_table_csv(self.wifi_table, path)

    def _export_ble_csv(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export BLE Devices", "ble_devices.csv", "CSV Files (*.csv)")
        if path:
            self._export_table_csv(self.ble_table, path)

    def _export_temp_csv(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export Temperature Samples", "temp_samples.csv", "CSV Files (*.csv)")
        if path:
            try:
                rows = self.db.get_temp_samples(limit=5000)
                with open(path, "w", newline="", encoding="utf-8") as fh:
                    writer = csv.writer(fh)
                    writer.writerow(["timestamp", "temp_c", "temp_f", "min_c", "max_c", "avg_c", "sram_free_kb", "psram_free_kb"])
                    for r in rows:
                        writer.writerow([r[k] for k in ("timestamp", "temp_c", "temp_f", "min_c", "max_c", "avg_c", "sram_free_kb", "psram_free_kb")])
                self.status_bar.showMessage(f"Exported {len(rows)} temperature samples to {path}")
            except OSError as exc:
                QMessageBox.critical(self, "Export Error", f"Failed to export CSV: {exc}")

    @staticmethod
    def _export_table_csv(tbl: QTableWidget, path: str) -> None:
        headers = [tbl.horizontalHeaderItem(c).text() for c in range(tbl.columnCount())]
        with open(path, "w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(headers)
            for r in range(tbl.rowCount()):
                writer.writerow([tbl.item(r, c).text() if tbl.item(r, c) else "" for c in range(tbl.columnCount())])

    def _export_timeline_json(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export Timeline", "timeline.json", "JSON Files (*.json)")
        if path:
            try:
                cnt = self.db.export_events_json(path)
                self.status_bar.showMessage(f"Exported {cnt} timeline events to {path}")
            except OSError as exc:
                QMessageBox.critical(self, "Export Error", f"Failed to export JSON: {exc}")

    def _export_bundle_json(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export Session Bundle", "ghostesp_bundle.json", "JSON Files (*.json)")
        if path:
            try:
                self.db.export_session_bundle(path)
                self.status_bar.showMessage(f"Exported full session bundle to {path}")
            except OSError as exc:
                QMessageBox.critical(self, "Export Error", f"Failed to export bundle: {exc}")

    def _toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showMaximized()
        else:
            self.showFullScreen()

    def _close_wardrive_file(self) -> None:
        self._wardrive_active = False

    def _start_wardriving_ui(self) -> None:
        if not self.serial.running:
            QMessageBox.information(
                self,
                "Device Not Connected",
                "Connect the ESP32-S3 over USB first to save wardriving logs to your laptop.\n"
                "When running standalone without the app, GhostESP saves wardriving CSVs to the SD card.",
            )
            return
        if self._wardrive_active:
            QMessageBox.information(self, "Wardriving Active", f"Already logging to {self._wardrive_path}")
            return

        mode_idx = self.wd_mode_combo.currentIndex()
        cmd_map = {
            0: ("startwd", "startwd --stream", "wifi_wardrive.csv"),
            1: ("blewardriving", "blewardriving --stream", "ble_wardrive.csv"),
            2: ("dualwd", "dualwd --stream", "dual_wardrive.csv"),
        }
        base_cmd, stream_cmd, default_name = cmd_map.get(mode_idx, cmd_map[0])
        save_path, _ = QFileDialog.getSaveFileName(
            self,
            "Choose Laptop Location for Wardriving CSV",
            default_name,
            "WiGLE CSV Files (*.csv);;All Files (*)",
        )
        if not save_path:
            return

        try:
            with open(save_path, "w", encoding="utf-8", newline="") as fh:
                fh.write(
                    "WigleWifi-1.4,appRelease=GhostESP-CommandCenter,model=GhostESP,"
                    "release=v4,device=ESP32-S3,display=None,board=7Semi-ESP32-S3,brand=GhostESP\n"
                    "MAC,SSID,AuthMode,FirstSeen,Channel,RSSI,CurrentLatitude,CurrentLongitude,"
                    "AltitudeMeters,AccuracyMeters,Type\n"
                )
        except OSError as exc:
            QMessageBox.critical(self, "Save Error", f"Could not open {save_path}: {exc}")
            return

        self._wardrive_active = True
        self._wardrive_path = save_path
        self._wardrive_mode = base_cmd
        self._wardrive_rows = 0
        self.dash_wd_lbl.setText(f"Wardriving ACTIVE ({base_cmd}) · 0 rows -> {save_path}")
        self._send_cmd(stream_cmd)

    def _stop_wardriving_ui(self) -> None:
        stop_cmd = f"{self._wardrive_mode} -s" if self._wardrive_mode else "startwd -s"
        if self.serial.running:
            self._send_cmd(stop_cmd)
        rows = self._wardrive_rows
        path = self._wardrive_path
        self._close_wardrive_file()
        self._wardrive_mode = ""
        if path:
            self.dash_wd_lbl.setText(f"Wardriving STOPPED · {rows} rows saved to {path}")
        else:
            self.dash_wd_lbl.setText("Wardriving: IDLE (standalone ESP32 saves to SD card; connected app saves to laptop)")

    def _append_wardrive_row(self, row: str) -> None:
        if not self._wardrive_active or not self._wardrive_path:
            return
        try:
            with open(self._wardrive_path, "a", encoding="utf-8", newline="") as fh:
                fh.write(row.rstrip("\r\n") + "\n")
            self._wardrive_rows += 1
            self.dash_wd_lbl.setText(
                f"Wardriving ACTIVE ({self._wardrive_mode}) · {self._wardrive_rows} rows -> {self._wardrive_path}"
            )
        except OSError as exc:
            self._close_wardrive_file()
            self.status_bar.showMessage(f"Wardriving CSV write error: {exc}")

    def _espsdr_boot_partition(self) -> None:
        if not self.serial.running:
            QMessageBox.information(
                self,
                "GhostESP Not Connected",
                "Connect to GhostESP on COM5 first, then click Boot ESP-SDR.",
            )
            return
        self._send_cmd("sdrboot enter")
        self.status_bar.showMessage("Rebooting ESP32-S3 into ESP-SDR (ota_1)… Disconnect GhostESP, then click Connect SDR.")
        QTimer.singleShot(800, self.serial.disconnect)

    def _espsdr_toggle_connect(self) -> None:
        if self.espsdr.connected:
            self.sdr_spec_btn.setChecked(False)
            self.espsdr.disconnect()
            self.sdr_conn_btn.setText("Connect SDR")
            return
        port = self.port_combo.currentData() or self.port_combo.currentText().split()[0]
        if self.serial.running:
            self.serial.disconnect()
        try:
            caps = self.espsdr.connect(port)
            self.sdr_conn_btn.setText("Disconnect")
            self.sdr_freq_spin.blockSignals(True)
            self.sdr_freq_spin.setRange(caps.freq_min_mhz, caps.freq_max_mhz)
            self.sdr_freq_spin.blockSignals(False)
            self.sdr_gain_slider.blockSignals(True)
            self.sdr_gain_slider.setRange(caps.gain_min, caps.gain_max)
            self.sdr_gain_slider.blockSignals(False)
            self._espsdr_apply_freq(self.sdr_freq_spin.value())
            self._espsdr_apply_gain()
            self._espsdr_apply_bw()
            self._espsdr_apply_dc_tracker(self.sdr_dc_track_chk.isChecked())
            self.sdr_spec_btn.setChecked(True)
        except (OSError, RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, "ESP-SDR Connect Failed", str(exc))

    def _espsdr_return_to_ghost(self) -> None:
        if not self.espsdr.connected:
            QMessageBox.information(
                self,
                "ESP-SDR Not Connected",
                "Connect to ESP-SDR first (or hold BOOT button on ESP32-S3 while pressing RST).",
            )
            return
        try:
            self.sdr_spec_btn.setChecked(False)
            self.espsdr.return_to_ghostesp()
            self.sdr_conn_btn.setText("Connect SDR")
            self.status_bar.showMessage("Rebooting back to GhostESP (ota_0)… Reconnect in top bar.")
        except (OSError, RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, "Return Failed", str(exc))

    def _espsdr_apply_freq(self, mhz: int) -> None:
        if not self.espsdr.connected:
            self.espsdr.center_mhz = float(mhz)
            return
        was_streaming = self.espsdr.streaming
        if was_streaming:
            self.espsdr.stop_spectrum()
        try:
            self.espsdr.set_freq(mhz)
        except (OSError, RuntimeError, ValueError) as exc:
            self.status_bar.showMessage(f"FREQ failed: {exc}")
        if was_streaming:
            self._espsdr_start_spectrum()

    def _espsdr_update_dc_display(self, text: str) -> None:
        if "fill" in text:
            self.espsdr.dc_mode = "fill"
        elif "notch" in text:
            self.espsdr.dc_mode = "notch"
        else:
            self.espsdr.dc_mode = "raw"

    def _espsdr_apply_dc_tracker(self, slow: bool) -> None:
        if not self.espsdr.connected:
            return
        was_streaming = self.espsdr.streaming
        if was_streaming:
            self.espsdr.stop_spectrum()
        try:
            self.espsdr.set_dc_mode(slow)
        except (OSError, RuntimeError, ValueError) as exc:
            self.status_bar.showMessage(f"DC failed: {exc}")
        if was_streaming:
            self._espsdr_start_spectrum()

    def _espsdr_on_gain_slider(self, val: int) -> None:
        self.sdr_gain_lbl.setText(f"{val} / {self.sdr_gain_slider.maximum()}")
        if self.sdr_gain_mode.currentText() == "Manual":
            self._sdr_gain_timer.start()

    def _espsdr_apply_gain(self) -> None:
        if not self.espsdr.connected:
            return
        was_streaming = self.espsdr.streaming
        if was_streaming:
            self.espsdr.stop_spectrum()
        try:
            if self.sdr_gain_mode.currentText() == "Manual":
                self.espsdr.set_gain_manual(self.sdr_gain_slider.value())
            else:
                self.espsdr.set_gain_auto()
        except (OSError, RuntimeError, ValueError) as exc:
            self.status_bar.showMessage(f"GAIN failed: {exc}")
        if was_streaming:
            self._espsdr_start_spectrum()

    def _espsdr_apply_bw(self) -> None:
        bw = 0 if self.sdr_bw_wide_chk.isChecked() else self.sdr_bw_spin.value()
        self.sdr_bw_spin.setEnabled(not self.sdr_bw_wide_chk.isChecked())
        if not self.espsdr.connected:
            return
        was_streaming = self.espsdr.streaming
        if was_streaming:
            self.espsdr.stop_spectrum()
        try:
            self.espsdr.set_bandwidth(bw)
        except (OSError, RuntimeError, ValueError) as exc:
            self.status_bar.showMessage(f"BANDWIDTH failed: {exc}")
        if was_streaming:
            self._espsdr_start_spectrum()

    def _espsdr_apply_range(self) -> None:
        if self.sdr_ref_spin.value() > self.sdr_floor_spin.value():
            self.sdr_websdr.set_range(self.sdr_floor_spin.value(), self.sdr_ref_spin.value())

    def _espsdr_start_spectrum(self) -> None:
        rate_code = int(self.sdr_rate_combo.currentData())
        bins = int(self.sdr_bins_combo.currentText())
        det = int(self.sdr_det_combo.currentData())
        try:
            self.espsdr.start_spectrum(rate_code=rate_code, fft_bins=bins, detector=det, want_stats=True)
        except (OSError, RuntimeError, ValueError) as exc:
            self.sdr_spec_btn.blockSignals(True)
            self.sdr_spec_btn.setChecked(False)
            self.sdr_spec_btn.blockSignals(False)
            self.status_bar.showMessage(f"SPEC error: {exc}")

    def _espsdr_toggle_spectrum(self, enabled: bool) -> None:
        if enabled:
            if not self.espsdr.connected:
                self.sdr_spec_btn.blockSignals(True)
                self.sdr_spec_btn.setChecked(False)
                self.sdr_spec_btn.blockSignals(False)
                return
            self._espsdr_start_spectrum()
        else:
            self.espsdr.stop_spectrum()

    def _espsdr_restart_if_streaming(self) -> None:
        if self.espsdr.connected and self.sdr_spec_btn.isChecked():
            self._espsdr_start_spectrum()

    def _espsdr_capture_and_save_iq(self) -> None:
        if not self.espsdr.connected:
            QMessageBox.information(self, "ESP-SDR Not Connected", "Connect to ESP-SDR first.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Raw IQ Capture",
            f"espsdr_{self.sdr_freq_spin.value()}MHz.cf32",
            "Complex Float32 (*.cf32);;NumPy Complex64 (*.npy);;All Files (*)",
        )
        if not path:
            return
        samples = int(self.sdr_iq_samples.currentText())
        bits = 20 if "20" in self.sdr_iq_bits.currentText() else 16
        rate_code = int(self.sdr_rate_combo.currentData())
        was_streaming = self.espsdr.streaming
        try:
            iq, cap_us = self.espsdr.capture_iq(samples=samples, rate_code=rate_code, bits=bits)
            self._last_iq_samples = iq
            info = save_iq_file(path, iq)
            self.status_bar.showMessage(
                f"Saved {info['samples']} IQ samples ({info['bytes']} B, {cap_us} us) -> {info['path']}"
            )
        except (OSError, RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, "IQ Capture Failed", str(exc))
        finally:
            if was_streaming and self.sdr_spec_btn.isChecked():
                self._espsdr_start_spectrum()

    def _on_espsdr_spectrum_bg(self, frame: EspSdrSpectrumFrame) -> None:
        """Runs on serial reader thread: zero Qt signal flood; widget paints at 30 FPS."""
        self._sdr_frame_count += 1
        self._sdr_rate_frames += 1
        self._sdr_rate_bytes += frame.bytes_on_wire
        now = time.monotonic()
        dt = now - self._sdr_rate_ts
        if dt >= 0.5:
            self._sdr_last_spec_rate = self._sdr_rate_frames / dt
            self._sdr_last_kbs = (self._sdr_rate_bytes / 1024.0) / dt
            self._sdr_rate_ts = now
            self._sdr_rate_frames = 0
            self._sdr_rate_bytes = 0

        if not hasattr(self, "sdr_websdr"):
            return
        span_mhz = frame.sample_rate_hz / 1_000_000.0
        start_ghz = (frame.center_mhz - span_mhz / 2.0) / 1000.0
        center_ghz = frame.center_mhz / 1000.0
        stop_ghz = (frame.center_mhz + span_mhz / 2.0) / 1000.0
        rbw_khz = (frame.sample_rate_hz / max(1, frame.fft_bins)) * 1.44 / 1000.0
        det_str = "max-hold" if frame.is_max_det else "average"
        st_obj = self._sdr_last_stats
        cov_str = f"FFT on {st_obj.coverage_pct:.0f}% of samples" if st_obj else "continuous capture"
        ref_db = self.sdr_websdr.ref_db
        floor_db = self.sdr_websdr.floor_db
        div_db = (ref_db - floor_db) / 4.0
        chip_msps = frame.sample_rate_hz // 1_000_000
        self.sdr_websdr.update_trace(
            freqs_mhz=frame.freqs_mhz,
            power=frame.power_dbfs,
            meta_line1=(
                f"Start {start_ghz:.6f} GHz   Center {center_ghz:.6f} GHz   Span {span_mhz:.3f} MHz   "
                f"Stop {stop_ghz:.6f} GHz   RBW {rbw_khz:.1f} kHz   Bins {frame.fft_bins}   "
                f"Ref {ref_db:.0f} dBFS   Div {div_db:.1f} dB   Det {det_str}"
            ),
            meta_line2=(
                f"Seq #{frame.seq}  ·  {frame.fft_count} FFT/frame  ·  Drops {frame.drops_total}  ·  Mode SPEC on-chip"
            ),
            stats_line=(
                f"{self._sdr_last_spec_rate:.0f} spectra/s   ·   "
                f"{self._sdr_last_kbs:.0f} kB/s over USB · {chip_msps} MS/s on chip · {cov_str}   ·   "
                f"{frame.peak_mhz:.4f} peak MHz   ·   #{self._sdr_frame_count}"
            ),
        )

    def _on_espsdr_spectrum_ui(self, frame: EspSdrSpectrumFrame) -> None:
        self._on_espsdr_spectrum_bg(frame)

    def _on_espsdr_stats_ui(self, stats: EspSdrStats) -> None:
        self._sdr_last_stats = stats

    def _on_espsdr_status_ui(self, text: str) -> None:
        if hasattr(self, "sdr_status_lbl"):
            color = WS_GREEN if "Connected" in text else WS_MUTED
            self.sdr_status_lbl.setText(f"● {text}")
            self.sdr_status_lbl.setStyleSheet(f"color: {color}; font-size: 11px; border: none;")

    def _on_espsdr_error_ui(self, msg: str) -> None:
        self.status_bar.showMessage(f"ESP-SDR error: {msg}")
        if hasattr(self, "sdr_spec_btn"):
            self.sdr_spec_btn.blockSignals(True)
            self.sdr_spec_btn.setChecked(False)
            self.sdr_spec_btn.blockSignals(False)

    def closeEvent(self, event) -> None:
        self._close_wardrive_file()
        self.espsdr.disconnect()
        self.temp_poll_timer.stop()
        self.nrf_live_timer.stop()
        self._profile_refresh_timer.stop()
        self.serial.disconnect()
        self.db.close()
        super().closeEvent(event)


def main() -> int:
    app = QApplication(sys.argv)
    win = GhostCommandCenterWindow(db_path=_resolve_default_db_path())
    win.showMaximized()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
