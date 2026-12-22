"""ESP-WebSDR styled Spectrum + Synchronized Waterfall widget (reused for ESP-SDR and NRF24)."""
from __future__ import annotations

from collections import deque

import matplotlib
import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

matplotlib.use("QtAgg")
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure

# Custom colormap matching ESP-WebSDR's deep navy -> teal -> yellow -> white waterfall
WEBSDR_CMAP = LinearSegmentedColormap.from_list(
    "esp_websdr",
    [
        (0.00, "#070c1a"),
        (0.18, "#0c1e3e"),
        (0.38, "#164d72"),
        (0.58, "#3995a0"),
        (0.76, "#9ed9b0"),
        (0.90, "#f2e783"),
        (1.00, "#ffffff"),
    ],
)

WS_BG = "#0f1514"
WS_PANEL = "#141c1a"
WS_PLOT = "#0c1211"
WS_GRID = "#1f2e29"
WS_TEXT = "#dce8e3"
WS_MUTED = "#7e968d"
WS_GREEN = "#39d96f"
WS_GREEN_SOFT = "#1a3b28"
WS_BORDER = "#243530"


class WebSdrDisplayWidget(QWidget):
    """Exact ESP-WebSDR-style stacked Power Spectrum + Waterfall with draggable splitter."""

    def __init__(
        self,
        title_top: str = "Power spectrum",
        title_wf: str = "Waterfall",
        unit_label: str = "dBFS",
        ref_db: float = -30.0,
        floor_db: float = -84.0,
        history_len: int = 160,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.unit_label = unit_label
        self.ref_db = ref_db
        self.floor_db = floor_db
        self.history: deque[np.ndarray] = deque(maxlen=history_len)
        self._last_freqs: np.ndarray | None = None
        self._last_power: np.ndarray | None = None
        self._max_hold: np.ndarray | None = None
        self._show_max_hold = False
        self._cmap_obj = WEBSDR_CMAP

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(4)

        self.splitter = QSplitter(Qt.Orientation.Vertical)
        self.splitter.setHandleWidth(5)
        self.splitter.setStyleSheet(
            f"QSplitter::handle {{ background: {WS_BORDER}; border-radius: 2px; margin: 1px 120px; }}"
            f"QSplitter::handle:hover {{ background: {WS_GREEN}; }}"
        )

        # ---- Top Power Spectrum Card ----
        top_frame = QFrame()
        top_frame.setStyleSheet(
            f"QFrame {{ background: {WS_PANEL}; border: 1px solid {WS_BORDER}; border-radius: 8px; }}"
        )
        top_l = QVBoxLayout(top_frame)
        top_l.setContentsMargins(10, 6, 10, 6)
        top_l.setSpacing(2)

        top_hdr = QHBoxLayout()
        self.lbl_title = QLabel(title_top)
        self.lbl_title.setStyleSheet(f"color: {WS_MUTED}; font-size: 11px; border: none;")
        top_hdr.addWidget(self.lbl_title)
        top_hdr.addStretch(1)
        self.lbl_peak = QLabel(f"— MHz · — {unit_label}")
        self.lbl_peak.setStyleSheet(
            f"color: {WS_TEXT}; font-family: 'Cascadia Mono', 'Consolas', monospace; font-size: 11px; border: none;"
        )
        top_hdr.addWidget(self.lbl_peak)
        top_l.addLayout(top_hdr)

        self.spec_fig = Figure(figsize=(8, 2.7), facecolor=WS_PLOT)
        self.spec_canvas = FigureCanvas(self.spec_fig)
        self.spec_canvas.setStyleSheet("background: transparent;")
        self.spec_ax = self.spec_fig.add_subplot(111)
        self._style_spec_ax()
        top_l.addWidget(self.spec_canvas, 1)

        self.lbl_meta = QLabel(
            f"Start —   Center —   Span —   Stop —   RBW —   Bins —   Ref {ref_db:.0f} {unit_label}   Div {(ref_db - floor_db)/4:.1f} dB"
        )
        self.lbl_meta.setStyleSheet(
            f"color: {WS_MUTED}; font-family: 'Cascadia Mono', 'Consolas', monospace; font-size: 10px; border: none;"
        )
        top_l.addWidget(self.lbl_meta)

        self.lbl_meta2 = QLabel("Idle · Ready")
        self.lbl_meta2.setStyleSheet(
            f"color: {WS_TEXT}; font-family: 'Cascadia Mono', 'Consolas', monospace; font-size: 10px; border: none;"
        )
        top_l.addWidget(self.lbl_meta2)

        # ---- Bottom Waterfall Card ----
        wf_frame = QFrame()
        wf_frame.setStyleSheet(
            f"QFrame {{ background: {WS_PANEL}; border: 1px solid {WS_BORDER}; border-radius: 8px; }}"
        )
        wf_l = QVBoxLayout(wf_frame)
        wf_l.setContentsMargins(10, 6, 10, 6)
        wf_l.setSpacing(2)

        wf_hdr = QHBoxLayout()
        self.lbl_wf_title = QLabel(title_wf)
        self.lbl_wf_title.setStyleSheet(f"color: {WS_MUTED}; font-size: 11px; border: none;")
        wf_hdr.addWidget(self.lbl_wf_title)
        wf_hdr.addStretch(1)
        self.lbl_wf_range = QLabel(f"{floor_db:.0f} -> {ref_db:.0f} {unit_label}")
        self.lbl_wf_range.setStyleSheet(
            f"color: {WS_MUTED}; font-family: 'Cascadia Mono', 'Consolas', monospace; font-size: 10px; border: none;"
        )
        wf_hdr.addWidget(self.lbl_wf_range)
        wf_l.addLayout(wf_hdr)

        self.wf_fig = Figure(figsize=(8, 3.0), facecolor=WS_PLOT)
        self.wf_canvas = FigureCanvas(self.wf_fig)
        self.wf_canvas.setStyleSheet("background: transparent;")
        self.wf_ax = self.wf_fig.add_subplot(111)
        self._style_wf_ax()
        wf_l.addWidget(self.wf_canvas, 1)

        self.splitter.addWidget(top_frame)
        self.splitter.addWidget(wf_frame)
        self.splitter.setSizes([310, 360])
        root.addWidget(self.splitter, 1)

        # ---- Bottom live stats bar ----
        self.lbl_stats = QLabel("0 spectra/s   ·   Idle   ·   — peak MHz   ·   #0")
        self.lbl_stats.setStyleSheet(
            f"color: {WS_MUTED}; font-family: 'Cascadia Mono', 'Consolas', monospace; font-size: 10px; padding: 2px 4px;"
        )
        root.addWidget(self.lbl_stats)

        self._spec_line = None
        self._hold_line = None
        self._peak_marker = None
        self._wf_img = None

    def _style_spec_ax(self) -> None:
        ax = self.spec_ax
        ax.set_facecolor(WS_PLOT)
        ax.grid(True, color=WS_GRID, linewidth=0.6, alpha=0.85)
        ax.tick_params(axis="x", colors=WS_MUTED, labelsize=8, pad=2)
        ax.tick_params(axis="y", colors=WS_MUTED, labelsize=8, pad=2)
        for spine in ax.spines.values():
            spine.set_color(WS_BORDER)
        ax.set_ylim(self.floor_db, self.ref_db)
        ax.set_yticks(np.linspace(self.floor_db, self.ref_db, 5))
        self.spec_fig.subplots_adjust(left=0.055, right=0.992, top=0.96, bottom=0.14)

    def _style_wf_ax(self) -> None:
        ax = self.wf_ax
        ax.set_facecolor("#070c1a")
        ax.set_xticks([])
        ax.set_yticks([])
        for spine in ax.spines.values():
            spine.set_color(WS_BORDER)
        self.wf_fig.subplots_adjust(left=0.005, right=0.995, top=0.99, bottom=0.01)

    def set_range(self, floor_db: float, ref_db: float) -> None:
        if ref_db <= floor_db:
            return
        self.floor_db = float(floor_db)
        self.ref_db = float(ref_db)
        self.lbl_wf_range.setText(f"{self.floor_db:.0f} -> {self.ref_db:.0f} {self.unit_label}")
        self.spec_ax.set_ylim(self.floor_db, self.ref_db)
        self.spec_ax.set_yticks(np.linspace(self.floor_db, self.ref_db, 5))
        if self._wf_img is not None:
            self._wf_img.set_clim(self.floor_db, self.ref_db)
            self.wf_canvas.draw_idle()
        self.spec_canvas.draw_idle()

    def set_colormap(self, cmap_name: str) -> None:
        if cmap_name == "websdr":
            self._cmap_obj = WEBSDR_CMAP
        else:
            self._cmap_obj = matplotlib.colormaps.get_cmap(cmap_name)
        if self._wf_img is not None:
            self._wf_img.set_cmap(self._cmap_obj)
            self.wf_canvas.draw_idle()

    def set_max_hold(self, enabled: bool) -> None:
        self._show_max_hold = enabled
        if not enabled:
            self._max_hold = None
            if self._hold_line is not None:
                self._hold_line.set_visible(False)
                self.spec_canvas.draw_idle()

    def clear(self) -> None:
        self.history.clear()
        self._max_hold = None
        self._wf_img = None
        self.wf_ax.clear()
        self._style_wf_ax()
        self.spec_ax.clear()
        self._style_spec_ax()
        self._spec_line = None
        self._hold_line = None
        self._peak_marker = None
        self.lbl_peak.setText(f"— MHz · — {self.unit_label}")
        self.wf_canvas.draw_idle()
        self.spec_canvas.draw_idle()

    def update_trace(
        self,
        freqs_mhz: np.ndarray,
        power: np.ndarray,
        meta_line1: str = "",
        meta_line2: str = "",
        stats_line: str = "",
    ) -> None:
        if freqs_mhz.size == 0 or power.size != freqs_mhz.size:
            return
        self._last_freqs = freqs_mhz
        self._last_power = power

        if self._show_max_hold:
            if self._max_hold is None or self._max_hold.shape != power.shape:
                self._max_hold = power.copy()
            else:
                self._max_hold = np.maximum(self._max_hold, power)

        pk_idx = int(np.argmax(power))
        pk_f = float(freqs_mhz[pk_idx])
        pk_p = float(power[pk_idx])
        self.lbl_peak.setText(f"{pk_f:.5f} MHz · {pk_p:.1f} {self.unit_label}")

        # Fast line update on Power Spectrum
        f0 = float(freqs_mhz[0])
        f1 = float(freqs_mhz[-1])
        if self._spec_line is None or len(self._spec_line.get_xdata()) != freqs_mhz.size:
            self.spec_ax.clear()
            self._style_spec_ax()
            (self._spec_line,) = self.spec_ax.plot(freqs_mhz, power, color=WS_GREEN, linewidth=1.05, antialiased=True)
            (self._hold_line,) = self.spec_ax.plot(
                freqs_mhz,
                self._max_hold if self._max_hold is not None else power,
                color="#f2c14e",
                linewidth=0.75,
                alpha=0.85,
                visible=self._show_max_hold,
            )
            (self._peak_marker,) = self.spec_ax.plot([pk_f], [pk_p], marker="v", color="#ff9f43", markersize=5, linestyle="None")
            self.spec_ax.set_xlim(f0, f1)
        else:
            self._spec_line.set_data(freqs_mhz, power)
            self.spec_ax.set_xlim(f0, f1)
            if self._hold_line is not None:
                if self._show_max_hold and self._max_hold is not None:
                    self._hold_line.set_data(freqs_mhz, self._max_hold)
                    self._hold_line.set_visible(True)
                else:
                    self._hold_line.set_visible(False)
            if self._peak_marker is not None:
                self._peak_marker.set_data([pk_f], [pk_p])

        if meta_line1:
            self.lbl_meta.setText(meta_line1)
        if meta_line2:
            self.lbl_meta2.setText(meta_line2)
        if stats_line:
            self.lbl_stats.setText(stats_line)

        # Push row to Waterfall (downsample horizontally to <= 512 px for crisp speed)
        row = power
        if row.size > 512:
            step = row.size // 512
            usable = (row.size // step) * step
            row = row[:usable].reshape(-1, step).max(axis=1)
        self.history.appendleft(row.astype(np.float32, copy=False))
        mat = np.vstack(list(self.history))
        if self._wf_img is None or self._wf_img.get_array().shape != mat.shape:
            self.wf_ax.clear()
            self._style_wf_ax()
            self._wf_img = self.wf_ax.imshow(
                mat,
                aspect="auto",
                interpolation="nearest",
                cmap=self._cmap_obj,
                vmin=self.floor_db,
                vmax=self.ref_db,
                origin="upper",
            )
        else:
            self._wf_img.set_data(mat)

        self.spec_canvas.draw_idle()
        self.wf_canvas.draw_idle()
