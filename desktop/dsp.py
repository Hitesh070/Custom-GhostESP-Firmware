"""Advanced NumPy-backed DSP & RF Analytics Engine for GhostESP Command Center."""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence

import numpy as np

_HANNING_5 = np.array([0.08, 0.22, 0.40, 0.22, 0.08], dtype=np.float64)


def smooth_spectrum(
    raw_126: Sequence[float],
    prev_ema: np.ndarray | None = None,
    alpha: float = 0.45,
    spatial_smooth: bool = True,
) -> tuple[np.ndarray, np.ndarray]:
    """Apply temporal IIR/EMA averaging and optional 5-tap Hanning spectral smoothing."""
    arr = np.asarray(raw_126, dtype=np.float64)
    if arr.shape != (126,):
        padded = np.zeros(126, dtype=np.float64)
        n = min(len(arr), 126)
        if n > 0:
            padded[:n] = arr[:n]
        arr = padded

    alpha = float(np.clip(alpha, 0.05, 1.0))
    if prev_ema is None or prev_ema.shape != (126,):
        ema = arr.copy()
    else:
        ema = alpha * arr + (1.0 - alpha) * prev_ema

    if spatial_smooth:
        smoothed = np.convolve(ema, _HANNING_5, mode="same")
    else:
        smoothed = ema.copy()

    return np.clip(smoothed, 0.0, 100.0), ema


def analyze_spectrum_metrics(bins_126: Sequence[float]) -> dict[str, object]:
    """Compute noise floor, peak, occupied bandwidth, and cleanest 802.11 Wi-Fi channel."""
    arr = np.asarray(bins_126, dtype=np.float64)
    if arr.shape != (126,):
        arr = np.zeros(126, dtype=np.float64)

    noise_floor = float(np.percentile(arr, 25))
    peak_ch = int(np.argmax(arr))
    peak_val = float(arr[peak_ch])
    obw_mhz = int(np.sum(arr >= max(10.0, noise_floor + 8.0)))

    # 802.11 2.4 GHz Wi-Fi channels 1..11: center NRF24 ch = 12 + 5*(wifi_ch - 1), +/- 10 MHz
    wifi_scores: dict[int, float] = {}
    for wch in range(1, 12):
        center = 12 + 5 * (wch - 1)
        lo = max(0, center - 10)
        hi = min(126, center + 11)
        wifi_scores[wch] = float(np.mean(arr[lo:hi]))

    best_1_6_11 = min((1, 6, 11), key=lambda c: wifi_scores[c])
    return {
        "noise_floor": round(noise_floor, 1),
        "peak_ch": peak_ch,
        "peak_freq_mhz": 2400 + peak_ch,
        "peak_val": round(peak_val, 1),
        "obw_mhz": obw_mhz,
        "best_wifi_ch": best_1_6_11,
        "best_wifi_load": round(wifi_scores[best_1_6_11], 1),
    }


def process_waterfall_matrix(
    rows: Sequence[Sequence[float]],
    spatial_smooth: bool = True,
    persistence: float = 0.25,
) -> np.ndarray:
    """Apply 2D DSP filtering (spectral Hanning + temporal persistence) to waterfall rows."""
    if not rows:
        return np.zeros((1, 126), dtype=np.float64)

    mat = np.asarray(rows, dtype=np.float64)
    if mat.ndim != 2 or mat.shape[1] != 126:
        return np.zeros((1, 126), dtype=np.float64)

    # Newest row at top (index 0)
    out = mat[::-1].copy()

    if persistence > 0.0 and out.shape[0] > 1:
        p = float(np.clip(persistence, 0.0, 0.85))
        # Forward pass from oldest to newest
        for i in range(out.shape[0] - 2, -1, -1):
            out[i] = np.maximum(out[i], out[i + 1] * p)

    if spatial_smooth:
        for i in range(out.shape[0]):
            out[i] = np.convolve(out[i], _HANNING_5, mode="same")

    return np.clip(out, 0.0, 100.0)


def shannon_entropy(data: bytes) -> float:
    """Compute Shannon entropy in bits/byte (0.0 to 8.0)."""
    if not data:
        return 0.0
    counts = np.bincount(np.frombuffer(data, dtype=np.uint8), minlength=256)
    probs = counts[counts > 0] / float(len(data))
    return float(-np.sum(probs * np.log2(probs)))


def analyze_temperature_series(temps: Iterable[float], interval_ms: int = 2000) -> dict[str, object]:
    """Compute EMA trend, thermal slope (C/min), 3-sigma outliers, and headroom to 85 C."""
    vals = [float(x) for x in temps]
    if not vals:
        return {"ema": [], "slope_c_per_min": 0.0, "outliers": 0, "headroom_c": 85.0}

    arr = np.asarray(vals, dtype=np.float64)
    alpha = 0.3
    ema = np.empty_like(arr)
    ema[0] = arr[0]
    for i in range(1, len(arr)):
        ema[i] = alpha * arr[i] + (1.0 - alpha) * ema[i - 1]

    slope_c_per_min = 0.0
    if len(arr) >= 3:
        dt_min = max(interval_ms, 200) / 60000.0
        xs = np.arange(len(arr), dtype=np.float64) * dt_min
        slope_c_per_min = float(np.polyfit(xs, arr, 1)[0])

    std = float(np.std(arr))
    mean = float(np.mean(arr))
    outliers = int(np.sum(np.abs(arr - mean) > 3.0 * std)) if std > 0.05 else 0
    headroom = 85.0 - float(arr[-1])

    return {
        "ema": ema.tolist(),
        "slope_c_per_min": round(slope_c_per_min, 2),
        "outliers": outliers,
        "headroom_c": round(headroom, 1),
    }


def estimate_ble_distance(rssi: int, tx_power: int = -59, path_loss_n: float = 2.4) -> tuple[float, str]:
    """Log-distance path loss proximity estimator from BLE RSSI."""
    if rssi >= 0 or rssi < -115:
        return (0.0, "UNKNOWN")
    dist = 10.0 ** ((tx_power - rssi) / (10.0 * path_loss_n))
    dist = round(float(np.clip(dist, 0.1, 99.9)), 1)
    if dist < 1.5:
        zone = "IMMEDIATE"
    elif dist < 5.0:
        zone = "NEAR"
    else:
        zone = "FAR"
    return (dist, zone)


def recommend_wifi_channel(aps: Iterable[dict]) -> tuple[int, float]:
    """Score 2.4 GHz Wi-Fi channels 1, 6, 11 by co/adjacent-channel RSSI energy."""
    scores = {1: 0.0, 6: 0.0, 11: 0.0}
    for ap in aps:
        try:
            ch = int(ap.get("channel", 0))
            rssi = float(ap.get("rssi", -95))
        except (TypeError, ValueError):
            continue
        if ch < 1 or ch > 14:
            continue
        # Convert dBm to linear mW-scaled weight so strong APs dominate
        weight = math.pow(10.0, (rssi + 100.0) / 20.0)
        for cand in (1, 6, 11):
            dist = abs(ch - cand)
            if dist <= 4:
                overlap = max(0.0, 1.0 - dist * 0.22)
                scores[cand] += weight * overlap
    best = min(scores, key=lambda c: scores[c])
    return best, round(scores[best], 1)


def _normalize_bins_126(bins: Sequence[float]) -> np.ndarray:
    """Coerce an arbitrary sequence into a finite (126,) float64 array in [0, 100]."""
    try:
        arr = np.asarray(list(bins), dtype=np.float64)
    except (TypeError, ValueError):
        return np.zeros(126, dtype=np.float64)
    if arr.ndim != 1 or arr.shape != (126,):
        flat = arr.ravel() if arr.size > 0 else np.zeros(0, dtype=np.float64)
        padded = np.zeros(126, dtype=np.float64)
        n = min(len(flat), 126)
        if n > 0:
            padded[:n] = flat[:n]
        arr = padded
    arr = np.nan_to_num(arr, nan=0.0, posinf=100.0, neginf=0.0)
    return np.clip(arr, 0.0, 100.0)


def classify_ism_interference(
    bins_126: Sequence[float],
    peak_hold_126: Sequence[float] | None = None,
) -> dict[str, object]:
    """Passive, defensive 2.4 GHz ISM band activity & interference classifier.

    Purely analytical (read-only) classification over 126 1-MHz NRF24 bins (2400..2525 MHz).
    """
    arr = _normalize_bins_126(bins_126)
    ph_arr = _normalize_bins_126(peak_hold_126) if peak_hold_126 is not None else arr

    active_channels = int(np.sum(arr >= 25.0))
    occupancy_pct = round(active_channels * 100.0 / 126.0, 1)

    # BLE primary advertising channels: 37 (2402 MHz -> ch 2), 38 (2426 MHz -> ch 26), 39 (2480 MHz -> ch 80)
    ble_adv: dict[int, float] = {
        37: round(float(arr[2]), 1),
        38: round(float(arr[26]), 1),
        39: round(float(arr[80]), 1),
    }

    # 802.11 2.4 GHz Wi-Fi channels 1..14 (+/-10 MHz passband around center frequency)
    wifi_loads: dict[int, float] = {}
    for wch in range(1, 15):
        center = 84 if wch == 14 else 12 + 5 * (wch - 1)
        lo = max(0, center - 10)
        hi = min(126, center + 11)
        wifi_loads[wch] = round(float(np.mean(arr[lo:hi])), 1)

    best_wifi_ch = min((1, 6, 11), key=lambda c: wifi_loads[c])
    peak_ch = int(np.argmax(arr))
    peak_val = round(float(arr[peak_ch]), 1)
    peak_hold_max = round(float(np.max(ph_arr)), 1)

    ble_max = max(ble_adv.values())
    wifi_primary_max = max(wifi_loads[c] for c in (1, 6, 11))
    wifi_any_max = max(wifi_loads.values())
    wifi_contrast = wifi_primary_max - wifi_loads[best_wifi_ch]
    high_bins = int(np.sum(arr >= 70.0))

    if active_channels >= 50:
        ism_class = "BROADBAND_INTERFERENCE"
    elif (
        peak_val >= 70.0
        and high_bins <= 8
        and wifi_primary_max < 35.0
        and (ble_max < 50.0 or peak_ch not in (2, 26, 80))
    ):
        ism_class = "NARROWBAND_CARRIER"
    elif ble_max >= 40.0 and wifi_primary_max < 35.0 and active_channels <= 20:
        ism_class = "BLE_BURST"
    elif active_channels >= 40 and (wifi_primary_max < 30.0 or wifi_contrast < 15.0):
        # Wideband / flat occupancy across >=40 bins without a localized Wi-Fi peak
        ism_class = "BROADBAND_INTERFERENCE"
    elif wifi_primary_max >= 30.0 or (active_channels >= 15 and wifi_any_max >= 25.0):
        ism_class = "WIFI_CONGESTION"
    elif peak_val >= 70.0 and high_bins <= 10:
        ism_class = "NARROWBAND_CARRIER"
    else:
        ism_class = "CLEAN"

    return {
        "class": ism_class,
        "active_channels": active_channels,
        "occupancy_pct": occupancy_pct,
        "ble_adv": ble_adv,
        "wifi_loads": wifi_loads,
        "best_wifi_ch": best_wifi_ch,
        "peak_ch": peak_ch,
        "peak_val": peak_val,
        "peak_hold_max": peak_hold_max,
    }
