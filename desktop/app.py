"""GhostESP Command Center — Industry-Grade PySide6 Engineering Suite."""

from __future__ import annotations

import csv
import json
import math
import sys
import time
from collections import deque
from pathlib import Path
from typing import Dict, List, Optional

from PySide6.QtCore import QEvent, QObject, Qt, QStringListModel, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPixmap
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

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure

from database import GhostDatabase
from dsp import (
    analyze_spectrum_metrics,
    analyze_temperature_series,
    estimate_ble_distance,
    process_waterfall_matrix,
    recommend_wifi_channel,
    smooth_spectrum,
)
from oui import lookup_oui
from parsers import GhostTelemetryParser, decode_mirror_pixels, write_nrf24_pcap
from serial_comm import GhostSDRInterface, GhostSerialTransceiver
from theme import APP_STYLESHEET, PALETTE


PINOUT_ROWS = [
    ("GPIO 1 / 2 / 4 / 47", "SD Card (SPI/SDMMC)", "Optional Slot (CS=4, CLK=1, MOSI=2, MISO=47)", "Board Config"),
    ("GPIO 5 / 6 / 7 / 15 / 16 (+21/39/40)", "SPI3 Display + Touch", "2.8\" ST7789 240x320 (CS=5, DC=6, RST=7, MOSI=15, SCK=16) + XPT2046 (T_CS=21, T_DO=39, T_IRQ=40)", "Locked"),
    ("GPIO 8 / 9", "I2C0 Primary", "External I2C Bus (SDA=8, SCL=9)", "Configured"),
    ("GPIO 10 / 11 / 12 / 13 / 14", "SPI2 RF Front-End", "NRF24L01+PA+LNA (CS=10, MOSI=11, SCK=12, MISO=13, CE=14)", "HW Dependent"),
    ("GPIO 17 / 18", "UART2 / ESP Comm", "Internal Peer UART2 (TX=17, RX=18)", "Relocated V4"),
    ("GPIO 19 / 20", "USB-OTG Native PHY", "USB-Serial-JTAG (COM5) & TinyUSB BadUSB/MSC", "Silicon Locked"),
    ("GPIO 27 - 32", "Octal/Quad Flash", "16 MB Internal SPI Flash", "Silicon Locked"),
    ("GPIO 33 - 38", "Octal PSRAM", "8 MB Internal Octal PSRAM (AP_3v3)", "Silicon Locked"),
    ("GPIO 43 / 44", "UART1 Telemetry", "CP210x Bridge (COM6) / GPS RX=44", "Active"),
    ("GPIO 48", "Onboard RGB", "WS2812B NeoPixel Status LED", "Active"),
]

COMMON_COMMANDS = [
    "help", "help all", "help godmode", "chipinfo", "temp", "temp json", "temp history",
    "temp c", "temp f", "temp interval 2000", "temp reset", "selftest", "version", "mem",
    "ps", "df", "ifconfig", "uptime", "scanap", "stopscan", "list -a", "wpa3check",
    "congestion", "roguedetect start", "roguedetect status", "roguedetect stop",
    "roguedetect clear", "deauthmon start", "deauthmon status", "deauthmon stop",
    "deauthmon clear", "blescan", "bledetect", "listairtags", "listflippers",
    "nrf24lab diag", "nrf24lab sweep 10", "nrf24lab benchmark 100",
    "profile list", "profile apply 0", "profile apply 1", "profile apply 2",
    "ghost status", "ghost radar", "ghost achievements", "ghost version",
    "sd status", "sd list", "badusb list", "usbkbd status", "irpin", "nfctest", "coredump",
]


class SerialSignals(QObject):
    """Thread-safe Qt signal bridge from serial background threads to UI."""
    line_received = Signal(str)
    status_changed = Signal(bool, str)
    mirror_packet = Signal(int, int, int, int, int, bytes)


class MplChartWidget(QWidget):
    """Dark-themed Matplotlib canvas wrapper."""

    def __init__(self, title: str, parent: Optional[QWidget] = None) -> None:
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


def make_card(title: str) -> tuple[QFrame, QVBoxLayout]:
    card = QFrame()
    card.setObjectName("Card")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(12, 10, 12, 10)
    layout.setSpacing(6)
    lbl = QLabel(title.upper())
    lbl.setObjectName("SectionTitle")
    lbl.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
    layout.addWidget(lbl)
    return card, layout


def make_kpi(label: str, default_val: str = "--", accent: str = PALETTE["text_primary"]) -> tuple[QFrame, QLabel]:
    card = QFrame()
    card.setObjectName("Card")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(12, 10, 12, 10)
    layout.setSpacing(3)
    hdr = QLabel(label.upper())
    hdr.setObjectName("SectionTitle")
    val = QLabel(default_val)
    val.setObjectName("MetricValue")
    val.setStyleSheet(f"color: {accent};")
    layout.addWidget(hdr)
    layout.addWidget(val)
    return card, val


class GhostCommandCenterWindow(QMainWindow):
    """Main GhostESP Command Center desktop window."""

    def __init__(self, db_path: str = "ghost_telemetry.db") -> None:
        super().__init__()
        self.setWindowTitle("GhostESP Command Center V4 // 7Semi ESP32-S3-WROOM-1-N16R8")
        self.resize(1460, 900)
        self.setStyleSheet(APP_STYLESHEET)

        self.db = GhostDatabase(db_path=db_path)
        self.parser = GhostTelemetryParser()
        self.sdr = GhostSDRInterface()
        self.signals = SerialSignals()
        self.signals.line_received.connect(self._on_serial_line_ui)
        self.signals.status_changed.connect(self._on_status_changed_ui)
        self.signals.mirror_packet.connect(self._on_mirror_packet_ui)

        self.serial = GhostSerialTransceiver(
            on_line_callback=self.signals.line_received.emit,
            on_status_callback=self.signals.status_changed.emit,
            on_mirror_callback=self.signals.mirror_packet.emit,
        )

        self.session_id: Optional[int] = None
        self.known_aps: Dict[str, int] = {}
        self.known_bles: Dict[str, int] = {}
        self.temp_points: deque = deque(maxlen=120)
        self.sweep_bins: Dict[int, int] = {}
        self.nrf_peak_hold: Dict[int, int] = {}
        self.nrf_ema_state = None
        self.nrf_waterfall_history: deque = deque(maxlen=120)
        self.wifi_aps_cache: Dict[str, dict] = {}
        self.foxhunt_target: str = ""
        self.nrf_pkt_counter: int = 0
        self.cmd_history: List[str] = []
        self._history_idx: int = -1
        self.nav_buttons: List[QPushButton] = []
        self._last_cmd: str = ""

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

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # Top connection & hardware identity bar
        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        top_bar.setFixedHeight(52)
        tb = QHBoxLayout(top_bar)
        tb.setContentsMargins(14, 6, 14, 6)
        tb.setSpacing(10)

        brand = QLabel("GHOSTESP // COMMAND V4")
        brand.setStyleSheet(f"color: {PALETTE['accent_green']}; font-size: 15px; font-weight: 800; letter-spacing: 1px;")
        tb.addWidget(brand)

        hw_lbl = QLabel("7Semi ESP32-S3 N16R8")
        hw_lbl.setStyleSheet(f"color: {PALETTE['text_secondary']}; font-size: 11px;")
        tb.addWidget(hw_lbl)
        tb.addStretch(1)

        self.port_combo = QComboBox()
        self.port_combo.setMinimumWidth(140)
        tb.addWidget(QLabel("Port:"))
        tb.addWidget(self.port_combo)

        self.baud_combo = QComboBox()
        self.baud_combo.addItems(["115200", "460800", "921600"])
        tb.addWidget(QLabel("Baud:"))
        tb.addWidget(self.baud_combo)

        btn_refresh = QPushButton("Refresh")
        btn_refresh.clicked.connect(self._refresh_ports)
        tb.addWidget(btn_refresh)

        self.btn_connect = QPushButton("CONNECT")
        self.btn_connect.setObjectName("PrimaryBtn")
        self.btn_connect.clicked.connect(self._toggle_connect)
        tb.addWidget(self.btn_connect)

        self.conn_badge = QLabel("OFFLINE")
        self.conn_badge.setObjectName("BadgeOffline")
        tb.addWidget(self.conn_badge)
        root_layout.addWidget(top_bar)

        # Workspace splitter: Left sidebar + Stacked Views
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(220)
        sb_scroll = QScrollArea()
        sb_scroll.setWidgetResizable(True)
        sb_scroll.setFrameShape(QFrame.Shape.NoFrame)
        sb_inner = QWidget()
        sb_inner.setStyleSheet(f"background-color: {PALETTE['bg_sidebar']};")
        self.sb_layout = QVBoxLayout(sb_inner)
        self.sb_layout.setContentsMargins(0, 8, 0, 8)
        self.sb_layout.setSpacing(2)
        sb_scroll.setWidget(sb_inner)
        sb_wrap = QVBoxLayout(sidebar)
        sb_wrap.setContentsMargins(0, 0, 0, 0)
        sb_wrap.addWidget(sb_scroll)
        body.addWidget(sidebar)

        self.stack = QStackedWidget()
        body.addWidget(self.stack, 1)
        root_layout.addLayout(body, 1)

        # Build all 21 views cleanly
        views = [
            ("Dashboard", self._view_dashboard()),
            ("Device & Serial", self._view_serial()),
            ("Hardware Pinout", self._view_hardware()),
            ("Temperature Monitor", self._view_temperature()),
            ("Screen Mirror", self._view_screen_mirror()),
            ("RGB LED Control", self._view_rgb_led()),
            ("Wi-Fi Discovery", self._view_wifi()),
            ("Rogue & Deauth", self._view_security()),
            ("BLE Lab", self._view_ble()),
            ("NRF24 RF Spectrum", self._view_nrf24_spectrum()),
            ("NRF24 Waterfall", self._view_nrf24_waterfall()),
            ("NRF24 Signal Capture", self._view_nrf24_capture()),
            ("SDR Interface", self._view_sdr()),
            ("IR / NFC / Sub-GHz", self._view_rf_misc()),
            ("BadUSB / USB HID", self._view_usb()),
            ("SD & PCAP Storage", self._view_storage()),
            ("Profiles & Config", self._view_profiles()),
            ("Memory & RTOS", self._view_system_health()),
            ("Timeline & Alerts", self._view_timeline()),
            ("Command Console", self._view_console()),
            ("Help & V4 Audit", self._view_help()),
        ]
        for idx, (name, widget) in enumerate(views):
            btn = QPushButton(f"  {idx + 1:02d}. {name}")
            btn.setObjectName("NavBtn")
            btn.clicked.connect(lambda _=False, i=idx: self._switch_page(i))
            self.sb_layout.addWidget(btn)
            self.nav_buttons.append(btn)
            self.stack.addWidget(widget)
        self.sb_layout.addStretch(1)
        self._switch_page(0)

        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("Ready | Select serial port (COM5 USB-JTAG or COM6 UART) and click CONNECT.")

    def _switch_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        for i, btn in enumerate(self.nav_buttons):
            btn.setProperty("active", "true" if i == index else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    # ---------------- 17 Structured Engineering Views ----------------

    def _view_dashboard(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(12)

        grid = QGridLayout()
        grid.setSpacing(10)
        c1, self.kpi_temp = make_kpi("Silicon Die Temp", "--.- C", PALETTE["accent_amber"])
        c2, self.kpi_sram = make_kpi("Internal SRAM Free", "-- KB", PALETTE["accent_green"])
        c3, self.kpi_psram = make_kpi("Octal PSRAM Free", "-- MB", PALETTE["accent_cyan"])
        c4, self.kpi_aps = make_kpi("Discovered APs", "0", PALETTE["text_primary"])
        c5, self.kpi_ble = make_kpi("BLE Advertisers", "0", PALETTE["accent_purple"])
        c6, self.kpi_threats = make_kpi("Rogue / Deauth Alerts", "0 / 0 fps", PALETTE["accent_red"])
        for col, card in enumerate((c1, c2, c3, c4, c5, c6)):
            grid.addWidget(card, 0, col)
        lay.addLayout(grid)

        act_card, act_lay = make_card("Quick Hardware & Security Workflows")
        row = QHBoxLayout()
        for label, cmd, obj in [
            ("Read Die Temp (JSON)", "temp json", "PrimaryBtn"),
            ("Run Self-Test", "selftest", ""),
            ("Start Wi-Fi Scan", "scanap", ""),
            ("Stop Scan", "stopscan", ""),
            ("Start BLE Detect", "bledetect", ""),
            ("Rogue Status", "roguedetect status", ""),
            ("Deauth Status", "deauthmon status", ""),
            ("Profiles List", "profile list", ""),
        ]:
            b = QPushButton(label)
            if obj:
                b.setObjectName(obj)
            b.clicked.connect(lambda _=False, c=cmd: self._send_cmd(c))
            row.addWidget(b)
        act_lay.addLayout(row)
        lay.addWidget(act_card)

        feed_card, feed_lay = make_card("Live Operational Telemetry Feed")
        self.dash_log = QPlainTextEdit()
        self.dash_log.setReadOnly(True)
        self.dash_log.setMaximumBlockCount(400)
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
        cl.addLayout(btns)
        self.serial_log = QPlainTextEdit()
        self.serial_log.setReadOnly(True)
        self.serial_log.setMaximumBlockCount(1000)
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
        b = QPushButton("Execute Live Hardware Self-Test")
        b.setObjectName("PrimaryBtn")
        b.clicked.connect(lambda: self._send_cmd("selftest"))
        sl.addWidget(b)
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
        self.temp_now_lbl.setStyleSheet(f"color: {PALETTE['accent_amber']}; font-size: 20px; font-weight: 800; font-family: Consolas;")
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
        self.temp_stats_lbl.setStyleSheet(f"color: {PALETTE['text_secondary']}; font-family: Consolas;")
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
        self.mirror_canvas.setStyleSheet(f"background-color: {PALETTE['bg_console']}; border: 1px solid {PALETTE['border_subtle']};")
        self.mirror_canvas.setMinimumSize(1, 1)
        self.mirror_canvas.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        c_lay.addWidget(self.mirror_canvas, 1)
        self.mirror_info_lbl = QLabel("Resolution: 240x320 (ST7789 Ready) | Frames: 0 | Mode: Sharp (1:1)")
        self.mirror_info_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.mirror_info_lbl.setStyleSheet(f"color: {PALETTE['text_secondary']}; font-family: Consolas; font-size: 11px;")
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
        hint.setStyleSheet(f"color: {PALETTE['text_muted']}; font-size: 10px;")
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
        bar = QHBoxLayout()
        for label, cmd, obj in [
            ("Start AP Scan", "scanap", "PrimaryBtn"),
            ("Stop Scan", "stopscan", "DangerBtn"),
            ("List Cached APs", "list -a", ""),
            ("WPA3 Check", "wpa3check", ""),
            ("Channel Congestion", "congestion", ""),
            ("Clear Table", "__clear", ""),
            ("Export CSV", "__csv", ""),
        ]:
            b = QPushButton(label)
            if obj:
                b.setObjectName(obj)
            if cmd == "__clear":
                b.clicked.connect(self._clear_wifi)
            elif cmd == "__csv":
                b.clicked.connect(self._export_wifi_csv)
            else:
                b.clicked.connect(lambda _=False, c=cmd: self._send_cmd(c))
            bar.addWidget(b)
        self.wifi_dsp_lbl = QLabel("Cleanest 2.4G Ch: --")
        self.wifi_dsp_lbl.setStyleSheet(f"color: {PALETTE['accent_cyan']}; font-family: 'Consolas', monospace;")
        bar.addStretch(1)
        bar.addWidget(self.wifi_dsp_lbl)
        cl.addLayout(bar)

        self.wifi_table = QTableWidget(0, 7)
        self.wifi_table.setHorizontalHeaderLabels(["BSSID", "SSID", "Ch", "RSSI", "Security", "Vendor", "Threat"])
        self.wifi_table.setSortingEnabled(True)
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

        bar = QHBoxLayout()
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
        lay.addLayout(bar)

        self.sec_summary = QLabel("Rogue Detector: IDLE | Deauth Monitor: IDLE (0 fps)")
        self.sec_summary.setStyleSheet(f"color: {PALETTE['accent_cyan']}; font-family: Consolas; font-weight: bold;")
        lay.addWidget(self.sec_summary)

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
        bar = QHBoxLayout()
        for label, cmd, obj in [
            ("BLE Detect (bledetect)", "bledetect", "PrimaryBtn"),
            ("BLE Scan -t", "blescan -t", ""),
            ("BLE Scan -adv", "blescan -adv", ""),
            ("List Adv", "listadv", ""),
            ("Stop BLE Scan", "stopscan", "DangerBtn"),
            ("AirTags", "listairtags", ""),
            ("Flippers", "listflippers", ""),
            ("Clear", "__clear", ""),
            ("Export CSV", "__csv", ""),
        ]:
            b = QPushButton(label)
            if obj:
                b.setObjectName(obj)
            if cmd == "__clear":
                b.clicked.connect(self._clear_ble)
            elif cmd == "__csv":
                b.clicked.connect(self._export_ble_csv)
            else:
                b.clicked.connect(lambda _=False, c=cmd: self._send_cmd(c))
            bar.addWidget(b)
        self.wifi_dsp_lbl = QLabel("Cleanest 2.4G Ch: --")
        self.wifi_dsp_lbl.setStyleSheet(f"color: {PALETTE['accent_cyan']}; font-family: 'Consolas', monospace;")
        bar.addStretch(1)
        bar.addWidget(self.wifi_dsp_lbl)
        cl.addLayout(bar)

        self.ble_table = QTableWidget(0, 5)
        self.ble_table.setHorizontalHeaderLabels(["MAC", "Name", "RSSI (dBm)", "Type", "Raw Details"])
        self.ble_table.setSortingEnabled(True)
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
        hdr_card, hdr_l = make_card("NRF24L01+PA+LNA 2.4 GHz Real-Time Spectrum Analyzer (SPI2)")
        hdr_row = QHBoxLayout()
        self.nrf_badge = QLabel("HW DEPENDENT / UNPROBED")
        self.nrf_badge.setObjectName("BadgeSimulated")
        hdr_row.addWidget(self.nrf_badge)
        self.nrf_spec_readout = QLabel(
            "Center: 2.4625 GHz   |   Span: 126.0 MHz (2.400 - 2.525 GHz)   |   Peak: --   |   Active Ch: 0"
        )
        self.nrf_spec_readout.setStyleSheet(f"color: {PALETTE['accent_cyan']}; font-family: 'Consolas', monospace; font-size: 11px;")
        hdr_row.addWidget(self.nrf_spec_readout)
        hdr_row.addStretch(1)
        hdr_l.addLayout(hdr_row)
        lay.addWidget(hdr_card)

        body = QHBoxLayout()
        body.setSpacing(10)

        # Left: Full-height filled spectrum canvas
        plot_card, plot_l = make_card("2.4 GHz Carrier Power & Max-Hold Envelope")
        self.nrf_chart = MplChartWidget("2.4 GHz Spectrum Trace (0 - 125 CH / 2400 - 2525 MHz)")
        plot_l.addWidget(self.nrf_chart, 1)
        body.addWidget(plot_card, 4)

        # Right: Rigol-style instrument control rail
        ctrl_card, ctrl_l = make_card("Instrument Controls")
        ctrl_card.setFixedWidth(250)

        ctrl_l.addWidget(QLabel("Samples / Channel:"))
        self.nrf_samples_combo = QComboBox()
        self.nrf_samples_combo.addItems(["10", "25", "50", "100"])
        self.nrf_samples_combo.setCurrentText("25")
        ctrl_l.addWidget(self.nrf_samples_combo)

        b_sweep = QPushButton("Single 126-Ch Sweep")
        b_sweep.setObjectName("PrimaryBtn")
        b_sweep.clicked.connect(lambda: self._send_cmd(f"nrf24lab sweep {self.nrf_samples_combo.currentText()} fast"))
        ctrl_l.addWidget(b_sweep)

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
        self.nrf_wf_readout.setStyleSheet(f"color: {PALETTE['accent_cyan']}; font-family: 'Consolas', monospace; font-size: 11px;")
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
        ctrl_card, ctrl_l = make_card("Waterfall Controls")
        ctrl_card.setFixedWidth(250)

        self.nrf_live_btn = QPushButton("Live Waterfall: OFF")
        self.nrf_live_btn.setCheckable(True)
        self.nrf_live_btn.toggled.connect(self._toggle_nrf_live_sweep)
        ctrl_l.addWidget(self.nrf_live_btn)

        b_once = QPushButton("Capture Single Row")
        b_once.setObjectName("PrimaryBtn")
        b_once.clicked.connect(lambda: self._send_cmd("nrf24lab sweep 25 fast"))
        ctrl_l.addWidget(b_once)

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
        cap_top = QHBoxLayout()

        cap_top.addWidget(QLabel("Preset:"))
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
        cap_top.addWidget(self.nrf_sniff_preset)

        cap_top.addWidget(QLabel("Ch (0-125):"))
        self.nrf_sniff_ch = QSpinBox()
        self.nrf_sniff_ch.setRange(0, 125)
        self.nrf_sniff_ch.setValue(2)
        cap_top.addWidget(self.nrf_sniff_ch)

        cap_top.addWidget(QLabel("Rate:"))
        self.nrf_sniff_rate = QComboBox()
        self.nrf_sniff_rate.addItems(["1Mbps", "2Mbps", "250kbps"])
        cap_top.addWidget(self.nrf_sniff_rate)

        b_start = QPushButton("Start Capture")
        b_start.setObjectName("PrimaryBtn")
        b_start.clicked.connect(self._start_nrf_sniff)
        cap_top.addWidget(b_start)

        b_hop_ble = QPushButton("Hop BLE")
        b_hop_ble.clicked.connect(lambda: self._send_cmd(f"nrf24lab sniff hop ble {self.nrf_sniff_rate.currentText()}"))
        cap_top.addWidget(b_hop_ble)

        b_hop_all = QPushButton("Hop All")
        b_hop_all.clicked.connect(lambda: self._send_cmd(f"nrf24lab sniff hop all {self.nrf_sniff_rate.currentText()}"))
        cap_top.addWidget(b_hop_all)

        b_stop = QPushButton("Stop Capture")
        b_stop.setObjectName("DangerBtn")
        b_stop.clicked.connect(lambda: self._send_cmd("nrf24lab stop"))
        cap_top.addWidget(b_stop)

        b_clear = QPushButton("Clear")
        b_clear.clicked.connect(self._clear_nrf_packets)
        cap_top.addWidget(b_clear)

        b_exp = QPushButton("Export CSV")
        b_exp.clicked.connect(self._export_nrf_packets_csv)
        cap_top.addWidget(b_exp)

        b_pcap = QPushButton("Export PCAP")
        b_pcap.clicked.connect(self._export_nrf_packets_pcap)
        cap_top.addWidget(b_pcap)

        cap_top.addStretch(1)
        self.nrf_pkt_count_lbl = QLabel("0 pkts")
        self.nrf_pkt_count_lbl.setStyleSheet(f"color: {PALETTE['text_secondary']}; font-family: 'Consolas', monospace;")
        cap_top.addWidget(self.nrf_pkt_count_lbl)

        self.nrf_sniff_status = QLabel("IDLE")
        self.nrf_sniff_status.setObjectName("BadgeSimulated")
        cap_top.addWidget(self.nrf_sniff_status)
        cap_l.addLayout(cap_top)

        flt_row = QHBoxLayout()
        flt_row.addWidget(QLabel("Filter:"))
        self.nrf_pkt_filter = QLineEdit()
        self.nrf_pkt_filter.setPlaceholderText("Filter by protocol, channel, ASCII, or hex...")
        self.nrf_pkt_filter.textChanged.connect(self._filter_nrf_packets)
        flt_row.addWidget(self.nrf_pkt_filter)
        cap_l.addLayout(flt_row)

        self.nrf_pkt_table = QTableWidget(0, 7)
        self.nrf_pkt_table.setHorizontalHeaderLabels(
            ["#", "Time", "Ch / Freq", "Rate", "Protocol Decode", "Address / Summary", "Raw Hex (32B)"]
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
        self.nrf_pkt_table.itemSelectionChanged.connect(self._inspect_selected_nrf_packet)
        cap_l.addWidget(self.nrf_pkt_table, 3)

        lay.addWidget(cap_card, 3)

        insp_card, insp_l = make_card("Packet Hex / ASCII & Bitfield Inspector (Select a frame above)")
        self.nrf_pkt_inspector = QPlainTextEdit()
        self.nrf_pkt_inspector.setReadOnly(True)
        self.nrf_pkt_inspector.setStyleSheet("font-family: 'Consolas', monospace; font-size: 11px;")
        self.nrf_pkt_inspector.setPlainText("Select any captured frame in the table above to inspect its 32-byte Hex + ASCII dump and decoded fields.")
        insp_l.addWidget(self.nrf_pkt_inspector)
        lay.addWidget(insp_card, 1)
        return w

    def _view_sdr(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)
        card, cl = make_card("External Host SDR Interface")
        badge = QLabel("EXTERNAL HARDWARE REQUIRED / NOT AN SDR MCU")
        badge.setObjectName("BadgeSimulated")
        cl.addWidget(badge, alignment=Qt.AlignmentFlag.AlignLeft)

        info = self.sdr.get_info()
        txt = QPlainTextEdit()
        txt.setReadOnly(True)
        txt.setPlainText(
            f"Driver        : {info['driver']}\n"
            f"Hardware      : {info['hardware']}\n"
            f"Status        : {info['status']}\n"
            f"Tuning Range  : {info['tuning_range']}\n\n"
            "Architecture Notice:\n"
            "  The 7Semi ESP32-S3 + NRF24L01+ front-end operates on 802.11 / BLE / ISM 2.4 GHz packets.\n"
            "  True wideband I/Q demodulation requires an external USB SDR (RTL-SDR, HackRF One, BladeRF)\n"
            "  attached to the host PC."
        )
        cl.addWidget(txt)
        lay.addWidget(card)
        return w

    def _view_rf_misc(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)
        card, cl = make_card("Infrared / Sub-GHz / NFC Peripheral Controls")
        badge = QLabel("EXTERNAL MODULES (HW DEPENDENT)")
        badge.setObjectName("BadgeSimulated")
        cl.addWidget(badge, alignment=Qt.AlignmentFlag.AlignLeft)
        row = QHBoxLayout()
        for label, cmd in [("Check IR Pin Config", "irpin"), ("Run NFC Self-Test", "nfctest"), ("GPS Info", "gpsinfo -s")]:
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, c=cmd: self._send_cmd(c))
            row.addWidget(b)
        cl.addLayout(row)
        self.rf_misc_log = QPlainTextEdit()
        self.rf_misc_log.setReadOnly(True)
        cl.addWidget(self.rf_misc_log)
        lay.addWidget(card)
        return w

    def _view_usb(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)
        card, cl = make_card("BadUSB & USB Host Keyboard Laboratory (GPIO19/20 Shared PHY)")
        warn = QLabel("WARNING: Activating BadUSB or USB Host Keyboard detaches Native USB-Serial-JTAG (COM5). Monitor over CP210x UART (COM6).")
        warn.setStyleSheet(f"color: {PALETTE['accent_amber']}; font-weight: bold;")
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
        cl.addLayout(row)
        self.usb_log = QPlainTextEdit()
        self.usb_log.setReadOnly(True)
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
        cl.addLayout(row)
        self.storage_log = QPlainTextEdit()
        self.storage_log.setReadOnly(True)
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
        info_lbl.setStyleSheet(f"color: {PALETTE['text_secondary']}; font-size: 11px;")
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
        cl.addLayout(row)
        self.health_log = QPlainTextEdit()
        self.health_log.setReadOnly(True)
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
        card, cl = make_card("GhostESP Firmware Reference & God Mode V4 Notes")
        row = QHBoxLayout()
        for label, cmd in [("help", "help"), ("help godmode", "help godmode"), ("help wifi", "help wifi"), ("help ble", "help ble"), ("ghost version", "ghost version")]:
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, c=cmd: self._send_cmd(c))
            row.addWidget(b)
        cl.addLayout(row)
        self.help_log = QPlainTextEdit()
        self.help_log.setReadOnly(True)
        self.help_log.setPlainText(
            "GhostESP Command Center V4 (PySide6 Edition)\n"
            "- Thread-safe serial transport with queued writes & WAL SQLite persistence\n"
            "- Integrated ESP32-S3 Internal Die Temperature Monitor ([TEMP_JSON])\n"
            "- Honest hardware gating for unplugged peripherals (NRF24, SD Card, Host SDR)\n"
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
            self.db.end_session(self.session_id)
            self.session_id = None
            self.db.log_event("SYSTEM", "DISCONNECT", "INFO", message)
            self._append_timeline("SYSTEM", "INFO", message)

        for widget in (self.btn_connect, self.conn_badge):
            widget.style().unpolish(widget)
            widget.style().polish(widget)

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

        if x2 < x1 or y2 < y1:
            return
        w = x2 - x1 + 1
        h = y2 - y1 + 1
        if x2 >= self.mirror_w or y2 >= self.mirror_h:
            new_w = max(self.mirror_w, x2 + 1)
            new_h = max(self.mirror_h, y2 + 1)
            if new_w <= 800 and new_h <= 800:
                self.mirror_w, self.mirror_h = new_w, new_h
                self.mirror_img = QImage(new_w, new_h, QImage.Format.Format_RGB888)
                self.mirror_img.fill(QColor(PALETTE["bg_console"]))

        rgb = decode_mirror_pixels(cmd, w, h, payload, swap_bytes=self.mirror_swap)
        patch = QImage(rgb, w, h, w * 3, QImage.Format.Format_RGB888)
        from PySide6.QtGui import QPainter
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
        from parsers import strip_ansi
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
            if cmd in ("irpin", "nfctest", "gpsinfo") or any(k in clean for k in ("IR", "NFC", "GPS")):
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
    def _safe_float(val, default: float = 0.0) -> Optional[float]:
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
        try:
            return int(val)
        except (TypeError, ValueError):
            return default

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
            if c > 75.0 and getattr(self, "alert_temp_chk", None) and self.alert_temp_chk.isChecked():
                self._append_timeline("THERMAL_ALERT", "HIGH", f"ESP32-S3 Die Temp reached {c:.1f} C (> 75 C)")
                self.status_bar.showMessage(f"ALERT: High Die Temp {c:.1f} C")
                self.db.log_temp_sample(
                    c, f,
                    min_c if min_c is not None else c,
                    max_c if max_c is not None else c,
                    avg_c if avg_c is not None else c,
                    sram, psram,
                )
        elif kind == "temp_text":
            self.kpi_temp.setText(f"{d['temp_c']:.1f} C")
            self.temp_now_lbl.setText(f"{d['temp_c']:.1f} C ({d['temp_f']:.1f} F) [{d['band']}]")
            self.temp_points.append(float(d["temp_c"]))
            self._redraw_temp_chart()
            if c > 75.0 and getattr(self, "alert_temp_chk", None) and self.alert_temp_chk.isChecked():
                self._append_timeline("THERMAL_ALERT", "HIGH", f"ESP32-S3 Die Temp reached {c:.1f} C (> 75 C)")
                self.status_bar.showMessage(f"ALERT: High Die Temp {c:.1f} C")
        elif kind == "wifi_ap":
            self._upsert_wifi(d)
        elif kind == "ble_device":
            self._upsert_ble(d)
        elif kind == "nrf24_line":
            self.nrf_log.appendPlainText(d["text"])
            if "UNRESPONSIVE" in d["text"]:
                self.nrf_badge.setText("DISCONNECTED / UNPOWERED")
                self.nrf_badge.setObjectName("BadgeOffline")
            elif "RESPONSIVE" in d["text"]:
                self.nrf_badge.setText("NRF24L01+ CONNECTED")
                self.nrf_badge.setObjectName("BadgeLive")
            self.nrf_badge.style().unpolish(self.nrf_badge)
            self.nrf_badge.style().polish(self.nrf_badge)
        elif kind == "nrf24_sweep_start":
            self.sweep_bins.clear()
        elif kind == "nrf24_sweep_bin":
            ch = d["channel"]
            pct = d["activity_pct"]
            self.sweep_bins[ch] = pct
            if pct > self.nrf_peak_hold.get(ch, 0):
                self.nrf_peak_hold[ch] = pct
            self.db.log_nrf24_bin(ch, d["freq_mhz"], pct)
            self._redraw_nrf_chart()
        elif kind == "nrf24_sweep_fast":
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
            self.nrf_pkt_table.insertRow(0)
            vals = [
                str(self.nrf_pkt_counter),
                ts,
                f"CH {d['channel']} ({d['freq_mhz']})",
                d["rate"],
                d["protocol"],
                d["summary"],
                d["hex"],
            ]
            for idx, val in enumerate(vals):
                self.nrf_pkt_table.setItem(0, idx, QTableWidgetItem(val))
            while self.nrf_pkt_table.rowCount() > 300:
                self.nrf_pkt_table.removeRow(self.nrf_pkt_table.rowCount() - 1)
            self.nrf_pkt_count_lbl.setText(f"{self.nrf_pkt_table.rowCount()} pkts")
            if self.nrf_pkt_filter.text().strip():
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
            self.db.log_deauth_event(d["frame_type"], d["transmitter"], d["receiver"], d["reason"])
        elif kind == "timeline":
            self.db.log_event(d["subsystem"], "EVENT", d["severity"], d["details"])
            self._append_timeline(d["subsystem"], d["severity"], d["details"])

    @staticmethod
    def _find_row_by_col0(tbl: QTableWidget, key: str) -> Optional[int]:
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

    def _append_timeline(self, subsystem: str, severity: str, details: str) -> None:
        self.timeline_table.insertRow(0)
        ts = time.strftime("%H:%M:%S")
        for c, v in enumerate((ts, subsystem, severity, details)):
            self.timeline_table.setItem(0, c, QTableWidgetItem(v))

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
        ax = self.nrf_chart.ax
        ax.clear()
        self.nrf_chart._style_axes()
        xs = list(range(126))
        raw_ys = [self.sweep_bins.get(c, 0) for c in xs]

        if any(raw_ys) or self.nrf_peak_hold:
            alpha = 0.40 if self.nrf_ema_chk.isChecked() else 1.0
            smoothed, self.nrf_ema_state = smooth_spectrum(
                raw_ys,
                prev_ema=self.nrf_ema_state if self.nrf_ema_chk.isChecked() else None,
                alpha=alpha,
                spatial_smooth=self.nrf_hanning_chk.isChecked(),
            )
            ys = smoothed.tolist()
            metrics = analyze_spectrum_metrics(ys)

            ax.fill_between(xs, ys, 0, color=PALETTE["accent_cyan"], alpha=0.28, label="DSP Carrier")
            ax.plot(xs, ys, color=PALETTE["accent_cyan"], linewidth=1.6)

            if self.nrf_max_hold_chk.isChecked() and self.nrf_peak_hold:
                peaks = [self.nrf_peak_hold.get(c, 0) for c in xs]
                ax.plot(xs, peaks, color=PALETTE["accent_amber"], linewidth=1.1, linestyle="--", alpha=0.9, label="Max-Hold")

            if self.nrf_markers_chk.isChecked():
                for ch_m, lbl, col in [
                    (12, "WiFi Ch1", "#38bdf8"),
                    (37, "WiFi Ch6", "#38bdf8"),
                    (62, "WiFi Ch11", "#38bdf8"),
                    (2, "BLE37", "#c084fc"),
                    (26, "BLE38", "#c084fc"),
                    (80, "BLE39", "#c084fc"),
                ]:
                    ax.axvline(ch_m, color=col, linestyle=":", linewidth=0.9, alpha=0.65)
                    ax.text(ch_m + 0.8, 96, lbl, color=col, fontsize=7, va="top")

            peak_ch = int(metrics["peak_ch"])
            peak_val = float(metrics["peak_val"])
            if peak_val > 0:
                ax.scatter([peak_ch], [peak_val], color=PALETTE["accent_amber"], s=36, zorder=5, marker="D")
                ax.annotate(
                    f"PK CH{peak_ch} ({2400 + peak_ch} MHz: {peak_val:.1f}%)",
                    xy=(peak_ch, peak_val),
                    xytext=(min(peak_ch + 3, 90), min(peak_val + 8, 92)),
                    color=PALETTE["accent_amber"],
                    fontsize=8,
                    fontweight="bold",
                )
            self.nrf_spec_readout.setText(
                f"NoiseFloor: {metrics['noise_floor']}%  |  OBW: {metrics['obw_mhz']} MHz  |  "
                f"Peak: CH {peak_ch} ({metrics['peak_freq_mhz']} MHz @ {peak_val:.1f}%)  |  "
                f"Best WiFi: CH {metrics['best_wifi_ch']}"
            )

        ax.set_ylim(0, 102)
        ax.set_xlim(0, 125)
        ax.set_xticks([0, 20, 40, 60, 80, 100, 125])
        ax.set_xticklabels(["2.400", "2.420", "2.440", "2.460", "2.480", "2.500", "2.525 GHz"])
        ax.set_ylabel("Carrier %", color=PALETTE["text_secondary"], fontsize=8)
        self.nrf_chart.canvas.draw_idle()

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
                self._send_cmd("nrf24lab sweep 25 fast")
        else:
            self.nrf_live_timer.stop()
        self._redraw_nrf_waterfall()

    def _poll_nrf_sweep(self) -> None:
        if self.serial.running:
            self._send_cmd("nrf24lab sweep 25 fast")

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
        rate = self.nrf_sniff_rate.currentText()
        self._send_cmd(f"nrf24lab sniff {ch} {rate}")

    def _clear_nrf_packets(self) -> None:
        self.nrf_pkt_table.setRowCount(0)
        self.nrf_pkt_counter = 0
        self.nrf_pkt_count_lbl.setText("0 pkts")
        self.nrf_pkt_inspector.setPlainText(
            "Select any captured frame in the table above to inspect its 32-byte Hex + ASCII dump and decoded fields."
        )

    def _filter_nrf_packets(self, query: str) -> None:
        q = query.strip().lower()
        for r in range(self.nrf_pkt_table.rowCount()):
            row_txt = " ".join(
                (self.nrf_pkt_table.item(r, c).text() if self.nrf_pkt_table.item(r, c) else "")
                for c in range(self.nrf_pkt_table.columnCount())
            ).lower()
            self.nrf_pkt_table.setRowHidden(r, bool(q and q not in row_txt))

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
        for r in reversed(rows):
            self.temp_points.append(float(r["temp_c"]))
        self._redraw_temp_chart()
        self._switch_page(3)
        self.status_bar.showMessage(f"Replayed {len(self.temp_points)} temperature samples from DB.")

    def _replay_db_spectrum(self) -> None:
        cur = self.db._conn.execute(
            "SELECT channel, activity_pct FROM nrf24_sweeps ORDER BY id DESC LIMIT 126"
        )
        rows = cur.fetchall()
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

    def closeEvent(self, event) -> None:
        self.temp_poll_timer.stop()
        self.nrf_live_timer.stop()
        self._profile_refresh_timer.stop()
        self.serial.disconnect()
        self.db.close()
        super().closeEvent(event)


def main() -> int:
    app = QApplication(sys.argv)
    win = GhostCommandCenterWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
