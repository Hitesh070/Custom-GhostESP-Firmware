"""GhostESP Command Center V5 — design tokens, palettes & Qt stylesheet.

The UI ships with three interchangeable engineering palettes:

* ``obsidian`` — deep navy graphite with a mint/cyan signature (default)
* ``violet``   — midnight indigo with an ultraviolet signature
* ``ember``    — warm carbon graphite with an amber signature

``apply_theme(name)`` mutates the shared :data:`PALETTE` dict in place and
returns a freshly rendered stylesheet, so callers that imported ``PALETTE``
keep a live view of the active tokens.
"""

from __future__ import annotations

from pathlib import Path
from string import Template

ASSET_DIR = (Path(__file__).resolve().parent / "assets").as_posix()

PALETTES: dict[str, dict[str, str]] = {
    "obsidian": {
        "bg_canvas": "#070b12",
        "bg_sidebar": "#0a101b",
        "bg_surface": "#0f1726",
        "bg_elevated": "#162135",
        "bg_input": "#0a111e",
        "bg_console": "#05080e",
        "bg_hover": "#1b2a42",
        "bg_active": "#22344f",
        "border_subtle": "#1e2a3f",
        "border_strong": "#2d3d59",
        "border_active": "#2ee6a8",
        "text_primary": "#e8eefb",
        "text_secondary": "#9aa9c4",
        "text_muted": "#5f708c",
        "accent_primary": "#2ee6a8",
        "accent_secondary": "#22b8f0",
        "accent_hover": "#4cf2ba",
        "accent_green": "#2ee6a8",
        "accent_cyan": "#4cc9f0",
        "accent_amber": "#f5b544",
        "accent_red": "#f2526b",
        "accent_purple": "#b388ff",
        "accent_soft": "#0d2f28",
        "accent_line": "#1d6b57",
        "red_soft": "#33121b",
        "red_line": "#70273a",
        "amber_soft": "#33250f",
        "amber_line": "#6e531d",
        "on_accent": "#04120c",
        "on_danger": "#ffffff",
        "selection_bg": "#123a4d",
    },
    "violet": {
        "bg_canvas": "#090714",
        "bg_sidebar": "#0c0a1a",
        "bg_surface": "#131026",
        "bg_elevated": "#1c1835",
        "bg_input": "#0d0a1d",
        "bg_console": "#060410",
        "bg_hover": "#241f45",
        "bg_active": "#2e2757",
        "border_subtle": "#282245",
        "border_strong": "#3c3363",
        "border_active": "#b794ff",
        "text_primary": "#ece9ff",
        "text_secondary": "#a9a4c9",
        "text_muted": "#6f6991",
        "accent_primary": "#b794ff",
        "accent_secondary": "#67e8f9",
        "accent_hover": "#cbb0ff",
        "accent_green": "#86efac",
        "accent_cyan": "#67e8f9",
        "accent_amber": "#fbbf24",
        "accent_red": "#fb7185",
        "accent_purple": "#f472b6",
        "accent_soft": "#211a3d",
        "accent_line": "#4d3a83",
        "red_soft": "#331521",
        "red_line": "#70273a",
        "amber_soft": "#33280f",
        "amber_line": "#6e541c",
        "on_accent": "#120a24",
        "on_danger": "#ffffff",
        "selection_bg": "#2a1f52",
    },
    "ember": {
        "bg_canvas": "#0b0806",
        "bg_sidebar": "#110d0a",
        "bg_surface": "#191310",
        "bg_elevated": "#241a14",
        "bg_input": "#120d09",
        "bg_console": "#080504",
        "bg_hover": "#2d2118",
        "bg_active": "#3a2a1e",
        "border_subtle": "#33251b",
        "border_strong": "#4a3627",
        "border_active": "#ff9f45",
        "text_primary": "#f7efe7",
        "text_secondary": "#c3ae9b",
        "text_muted": "#8a7563",
        "accent_primary": "#ff9f45",
        "accent_secondary": "#fbbf24",
        "accent_hover": "#ffb56b",
        "accent_green": "#7ee2b8",
        "accent_cyan": "#7dd3fc",
        "accent_amber": "#ffd166",
        "accent_red": "#f87171",
        "accent_purple": "#c084fc",
        "accent_soft": "#35220f",
        "accent_line": "#7a4a1e",
        "red_soft": "#331413",
        "red_line": "#6e2a28",
        "amber_soft": "#33290f",
        "amber_line": "#6e5a1e",
        "on_accent": "#1c0f03",
        "on_danger": "#ffffff",
        "selection_bg": "#43291a",
    },
}

THEME_ORDER = ["obsidian", "violet", "ember"]
THEME_LABELS = {
    "obsidian": "Obsidian Mint",
    "violet": "Midnight Violet",
    "ember": "Carbon Ember",
}

DEFAULT_THEME = "obsidian"
CURRENT_THEME = DEFAULT_THEME
PALETTE: dict[str, str] = dict(PALETTES[DEFAULT_THEME])

QSS_TEMPLATE = Template(
    """
* {
    outline: none;
}

QMainWindow, QWidget {
    background-color: ${bg_canvas};
    color: ${text_primary};
    font-family: "Segoe UI", "Inter", "Segoe UI Variable", sans-serif;
    font-size: 12px;
}

QWidget#Page,
QStackedWidget {
    background-color: ${bg_canvas};
}

QLabel {
    background: transparent;
}

/* ------------------------------------------------ top bar */

QFrame#TopBar {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 ${bg_surface}, stop:0.62 ${bg_surface}, stop:1 ${bg_sidebar});
    border-bottom: 1px solid ${border_subtle};
}

QLabel#BrandMark {
    color: ${accent_primary};
    font-size: 27px;
    font-weight: 800;
}

QLabel#BrandTitle {
    color: ${text_primary};
    font-size: 15px;
    font-weight: 800;
    letter-spacing: 2px;
}

QLabel#BrandSub {
    color: ${text_muted};
    font-size: 9px;
    font-weight: 700;
    letter-spacing: 1.6px;
}

QLabel#HardwareChip {
    background-color: ${bg_elevated};
    color: ${text_secondary};
    border: 1px solid ${border_subtle};
    border-radius: 8px;
    padding: 6px 11px;
    font-size: 10px;
    font-weight: 600;
}

QLabel#FieldLabel {
    color: ${text_muted};
    font-size: 9px;
    font-weight: 800;
    letter-spacing: 1px;
}

QFrame#TopDivider {
    background-color: ${border_subtle};
    min-width: 1px;
    max-width: 1px;
    min-height: 26px;
    max-height: 26px;
}

/* ------------------------------------------------ sidebar */

QFrame#Sidebar {
    background-color: ${bg_sidebar};
    border-right: 1px solid ${border_subtle};
}

QWidget#SidebarInner {
    background-color: ${bg_sidebar};
}

QScrollArea {
    border: none;
    background: transparent;
}

QScrollArea > QWidget > QWidget,
QWidget#RailInner {
    background: transparent;
}

QLineEdit#NavSearch {
    background-color: ${bg_input};
    color: ${text_primary};
    border: 1px solid ${border_subtle};
    border-radius: 8px;
    padding: 7px 10px;
    font-size: 11px;
}

QLineEdit#NavSearch:focus {
    border-color: ${accent_primary};
}

QLabel#NavSection {
    color: ${text_muted};
    background: transparent;
    font-size: 9px;
    font-weight: 800;
    letter-spacing: 1.6px;
    padding: 13px 18px 4px 18px;
}

QPushButton#NavBtn {
    text-align: left;
    padding: 8px 12px;
    margin: 1px 10px;
    border: 1px solid transparent;
    border-radius: 7px;
    background-color: transparent;
    color: ${text_secondary};
    font-weight: 600;
    font-size: 11px;
}

QPushButton#NavBtn:hover {
    background-color: ${bg_elevated};
    color: ${text_primary};
}

QPushButton#NavBtn[active="true"] {
    background-color: ${accent_soft};
    color: ${accent_primary};
    border: 1px solid ${accent_line};
}

QLabel#NavFooter {
    background-color: ${bg_surface};
    color: ${text_muted};
    border: 1px solid ${border_subtle};
    border-radius: 8px;
    padding: 9px 11px;
    font-size: 10px;
}

/* ------------------------------------------------ page headers */

QFrame#PageHeader {
    background: transparent;
    border: none;
    border-bottom: 1px solid ${border_subtle};
}

QLabel#Eyebrow {
    color: ${accent_primary};
    font-size: 9px;
    font-weight: 800;
    letter-spacing: 1.8px;
}

QLabel#PageTitle {
    color: ${text_primary};
    font-size: 21px;
    font-weight: 800;
}

QLabel#PageSubtitle {
    color: ${text_secondary};
    font-size: 11px;
}

QLabel#SectionChip {
    background-color: ${accent_soft};
    color: ${accent_primary};
    border: 1px solid ${accent_line};
    border-radius: 9px;
    padding: 5px 11px;
    font-size: 9px;
    font-weight: 800;
    letter-spacing: 1px;
}

/* ------------------------------------------------ cards */

QFrame#Card {
    background-color: ${bg_surface};
    border: 1px solid ${border_subtle};
    border-radius: 10px;
}

QLabel#SectionMark {
    color: ${accent_primary};
    font-size: 9px;
    font-weight: 700;
}

QLabel#SectionTitle {
    color: ${text_secondary};
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 1.2px;
}

QFrame#KpiCard {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 ${bg_elevated}, stop:1 ${bg_surface});
    border: 1px solid ${border_subtle};
    border-top: 2px solid ${border_strong};
    border-radius: 10px;
}

QFrame#KpiCard[accent="green"] { border-top-color: ${accent_green}; }
QFrame#KpiCard[accent="cyan"] { border-top-color: ${accent_cyan}; }
QFrame#KpiCard[accent="amber"] { border-top-color: ${accent_amber}; }
QFrame#KpiCard[accent="red"] { border-top-color: ${accent_red}; }
QFrame#KpiCard[accent="purple"] { border-top-color: ${accent_purple}; }
QFrame#KpiCard[accent="primary"] { border-top-color: ${accent_primary}; }

QLabel#KpiLabel {
    color: ${text_muted};
    font-size: 9px;
    font-weight: 800;
    letter-spacing: 1px;
}

QLabel#MetricValue {
    color: ${text_primary};
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 22px;
    font-weight: 700;
}

QLabel#MetricValue[accent="green"] { color: ${accent_green}; }
QLabel#MetricValue[accent="cyan"] { color: ${accent_cyan}; }
QLabel#MetricValue[accent="amber"] { color: ${accent_amber}; }
QLabel#MetricValue[accent="red"] { color: ${accent_red}; }
QLabel#MetricValue[accent="purple"] { color: ${accent_purple}; }
QLabel#MetricValue[accent="primary"] { color: ${text_primary}; }

/* ------------------------------------------------ badges & readouts */

QLabel#BadgeLive {
    background-color: ${accent_soft};
    color: ${accent_primary};
    border: 1px solid ${accent_line};
    border-radius: 6px;
    padding: 3px 8px;
    font-weight: 800;
    font-size: 9px;
    letter-spacing: 1px;
}

QLabel#BadgeSimulated {
    background-color: ${amber_soft};
    color: ${accent_amber};
    border: 1px solid ${amber_line};
    border-radius: 6px;
    padding: 3px 8px;
    font-weight: 800;
    font-size: 9px;
    letter-spacing: 1px;
}

QLabel#BadgeOffline {
    background-color: ${red_soft};
    color: ${accent_red};
    border: 1px solid ${red_line};
    border-radius: 6px;
    padding: 3px 8px;
    font-weight: 800;
    font-size: 9px;
    letter-spacing: 1px;
}

QLabel#Readout,
QLabel#StatLine,
QLabel#ReadoutMuted {
    color: ${text_secondary};
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
}

QLabel#ReadoutAccent {
    color: ${accent_cyan};
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
}

QLabel#ReadoutAccentStrong {
    color: ${accent_cyan};
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
    font-weight: 700;
}

QLabel#TempValue {
    color: ${accent_amber};
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 20px;
    font-weight: 800;
}

QLabel#WarningText {
    color: ${accent_amber};
    font-weight: 700;
}

QLabel#HintText {
    color: ${text_muted};
    font-size: 10px;
}

QLabel#MonoSmall {
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
}

QLabel#MirrorCanvas {
    background-color: ${bg_console};
    border: 1px solid ${border_subtle};
    border-radius: 8px;
}

/* ------------------------------------------------ buttons */

QPushButton {
    background-color: ${bg_elevated};
    color: ${text_primary};
    border: 1px solid ${border_subtle};
    border-radius: 7px;
    padding: 6px 13px;
    min-height: 18px;
    font-weight: 600;
}

QPushButton:hover {
    background-color: ${bg_hover};
    border-color: ${border_strong};
}

QPushButton:pressed {
    background-color: ${bg_active};
}

QPushButton:focus {
    border-color: ${accent_cyan};
}

QPushButton:disabled {
    color: ${text_muted};
    background-color: ${bg_input};
    border-color: ${border_subtle};
}

QPushButton#PrimaryBtn {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 ${accent_primary}, stop:1 ${accent_secondary});
    color: ${on_accent};
    border: 1px solid ${accent_line};
    font-weight: 800;
}

QPushButton#PrimaryBtn:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 ${accent_hover}, stop:1 ${accent_primary});
}

QPushButton#PrimaryBtn:pressed {
    background: ${accent_primary};
}

QPushButton#DangerBtn {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 ${accent_red}, stop:1 ${red_line});
    color: ${on_danger};
    border: 1px solid ${red_line};
    font-weight: 800;
}

QPushButton#DangerBtn:hover {
    background: ${accent_red};
}

QPushButton#GhostBtn {
    background-color: transparent;
    color: ${text_secondary};
    border: 1px solid ${border_subtle};
}

QPushButton#GhostBtn:hover {
    background-color: ${bg_elevated};
    color: ${text_primary};
    border-color: ${border_strong};
}

QPushButton:checked {
    background-color: ${accent_soft};
    color: ${accent_primary};
    border: 1px solid ${accent_line};
}

/* ------------------------------------------------ inputs */

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: ${bg_input};
    color: ${text_primary};
    border: 1px solid ${border_subtle};
    border-radius: 7px;
    padding: 5px 9px;
    min-height: 18px;
    selection-background-color: ${selection_bg};
    selection-color: #ffffff;
}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border-color: ${accent_primary};
}

QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled {
    color: ${text_muted};
}

QComboBox::drop-down {
    border: none;
    width: 20px;
}

QComboBox::down-arrow {
    image: url(${asset_arrow});
    width: 10px;
    height: 10px;
    margin-right: 6px;
}

QComboBox QAbstractItemView {
    background-color: ${bg_surface};
    color: ${text_primary};
    border: 1px solid ${border_strong};
    border-radius: 7px;
    padding: 4px;
    outline: none;
    selection-background-color: ${accent_soft};
    selection-color: ${accent_primary};
}

QCheckBox {
    color: ${text_secondary};
    background: transparent;
    spacing: 8px;
}

QCheckBox::indicator {
    width: 14px;
    height: 14px;
    border: 1px solid ${border_strong};
    border-radius: 4px;
    background-color: ${bg_input};
}

QCheckBox::indicator:hover {
    border-color: ${accent_primary};
}

QCheckBox::indicator:checked {
    background-color: ${accent_primary};
    border-color: ${accent_primary};
    image: url(${asset_check});
}

/* ------------------------------------------------ sliders & progress */

QSlider::groove:horizontal {
    height: 6px;
    border-radius: 3px;
    background: ${bg_input};
    border: 1px solid ${border_subtle};
}

QSlider::sub-page:horizontal {
    background: ${accent_primary};
    border-radius: 3px;
}

QSlider::handle:horizontal {
    background: ${text_primary};
    border: 2px solid ${accent_primary};
    width: 12px;
    height: 12px;
    margin: -5px 0;
    border-radius: 8px;
}

QSlider::handle:horizontal:hover {
    background: ${accent_hover};
}

QProgressBar {
    background-color: ${bg_input};
    color: ${text_secondary};
    border: 1px solid ${border_subtle};
    border-radius: 7px;
    text-align: center;
    min-height: 16px;
    font-size: 10px;
}

QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 ${accent_primary}, stop:1 ${accent_secondary});
    border-radius: 6px;
}

/* ------------------------------------------------ text surfaces */

QPlainTextEdit, QTextEdit {
    background-color: ${bg_console};
    color: ${text_primary};
    border: 1px solid ${border_subtle};
    border-radius: 8px;
    padding: 8px;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
    selection-background-color: ${selection_bg};
    selection-color: #ffffff;
}

QPlainTextEdit:focus, QTextEdit:focus {
    border-color: ${border_strong};
}

/* ------------------------------------------------ tables */

QTableWidget, QTreeWidget, QTableView {
    background-color: ${bg_surface};
    alternate-background-color: ${bg_canvas};
    color: ${text_primary};
    gridline-color: ${border_subtle};
    border: 1px solid ${border_subtle};
    border-radius: 8px;
    selection-background-color: ${selection_bg};
    selection-color: #ffffff;
    font-size: 11px;
}

QTableWidget::item {
    padding: 5px 8px;
    border: none;
}

QTableWidget::item:selected {
    background-color: ${selection_bg};
    color: #ffffff;
}

QHeaderView::section {
    background-color: ${bg_elevated};
    color: ${text_secondary};
    border: none;
    border-bottom: 1px solid ${border_strong};
    border-right: 1px solid ${border_subtle};
    padding: 7px 9px;
    font-weight: 700;
    font-size: 10px;
    letter-spacing: 0.6px;
}

QTableCornerButton::section {
    background-color: ${bg_elevated};
    border: none;
}

/* ------------------------------------------------ scrollbars */

QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 2px;
}

QScrollBar::handle:vertical {
    background: ${border_strong};
    border-radius: 5px;
    min-height: 30px;
}

QScrollBar::handle:vertical:hover {
    background: ${text_muted};
}

QScrollBar::add-line:vertical,
QScrollBar::sub-line:vertical {
    height: 0px;
}

QScrollBar::add-page:vertical,
QScrollBar::sub-page:vertical {
    background: transparent;
}

QScrollBar:horizontal {
    background: transparent;
    height: 10px;
    margin: 2px;
}

QScrollBar::handle:horizontal {
    background: ${border_strong};
    border-radius: 5px;
    min-width: 30px;
}

QScrollBar::handle:horizontal:hover {
    background: ${text_muted};
}

QScrollBar::add-line:horizontal,
QScrollBar::sub-line:horizontal {
    width: 0px;
}

QScrollBar::add-page:horizontal,
QScrollBar::sub-page:horizontal {
    background: transparent;
}

/* ------------------------------------------------ chrome */

QStatusBar {
    background-color: ${bg_sidebar};
    color: ${text_muted};
    border-top: 1px solid ${border_subtle};
    font-size: 11px;
}

QStatusBar::item {
    border: none;
}

QToolTip {
    background-color: ${bg_elevated};
    color: ${text_primary};
    border: 1px solid ${border_strong};
    border-radius: 6px;
    padding: 6px 8px;
}

QMenu {
    background-color: ${bg_surface};
    color: ${text_primary};
    border: 1px solid ${border_strong};
    border-radius: 7px;
    padding: 4px;
}

QMenu::item {
    padding: 5px 18px;
    border-radius: 5px;
}

QMenu::item:selected {
    background-color: ${accent_soft};
    color: ${accent_primary};
}
"""
)


def palette(name: str = DEFAULT_THEME) -> dict[str, str]:
    """Return a copy of the requested palette (defaults to Obsidian Mint)."""
    return dict(PALETTES.get(name, PALETTES[DEFAULT_THEME]))


def build_stylesheet(pal: dict[str, str] | None = None) -> str:
    """Render the Qt stylesheet for a palette mapping."""
    tokens = dict(PALETTE if pal is None else pal)
    tokens["asset_arrow"] = f"{ASSET_DIR}/arrow_down.svg"
    tokens["asset_check"] = f"{ASSET_DIR}/check.svg"
    return QSS_TEMPLATE.substitute(tokens)


def apply_theme(name: str = DEFAULT_THEME) -> str:
    """Activate ``name`` in the shared PALETTE and return its stylesheet."""
    global CURRENT_THEME
    if name not in PALETTES:
        name = DEFAULT_THEME
    PALETTE.clear()
    PALETTE.update(PALETTES[name])
    CURRENT_THEME = name
    return build_stylesheet(PALETTE)


APP_STYLESHEET = build_stylesheet(PALETTE)
