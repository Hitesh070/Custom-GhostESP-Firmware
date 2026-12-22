"""Native ESPARGOS/esp-sdr serial client for ESP32-S3 (SPEC, SPS1, CAP16/CAP20, GHOST)."""
from __future__ import annotations

import json
import math
import struct
import threading
import time
import zlib
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import serial

SPC1_MAGIC = b"SPC1"
SPS1_MAGIC = b"SPS1"
SPC1_HEADER_STRUCT = struct.Struct("<4sIQIHBBHBB")  # 28 bytes
# SPS1 exact layout from docs/spectrum.md:
# 0: u32 magic ("SPS1")
# 4: u16 load0_pm, 6: u16 load1_pm, 8: u16 cov_pm, 10: u16 flags
# 12: u32 heap_free, 16: u32 heap_largest
# 20: u32 abandoned, 24: u32 drops
# 28: u16 late_max, 30: u16 q_fill_pm
# 32: u32 ffts_per_s  -> total 36 bytes + 4 byte CRC32 = 40 bytes
SPS1_STRUCT = struct.Struct("<4sHHHHIIIIHHI")
assert SPC1_HEADER_STRUCT.size == 28, f"SPC1 header size {SPC1_HEADER_STRUCT.size}"
assert SPS1_STRUCT.size == 36, f"SPS1 body size {SPS1_STRUCT.size}"

RATE_CODE_HZ = {
    0: 80_000_000,
    1: 40_000_000,
    2: 20_000_000,
    3: 10_000_000,
    4: 8_000_000,
    5: 4_000_000,
    6: 16_000_000,
    7: 32_000_000,
    8: 10_666_667,
    9: 6_400_000,
}

# Approximate Hann-window power offset converting Q15 log-power codes (0..255, step 0.5 dB)
# into relative dBFS matching ESP-WebSDR's visual scale (-95 to -10 dBFS).
HANN_DBFS_OFFSET = -96.0


@dataclass
class EspSdrSpectrumFrame:
    seq: int
    sample_index: int
    samples_spanned: int
    fft_count: int
    flags: int
    gain_meta: int
    drops_total: int
    fft_bins: int
    db_step: int
    center_mhz: float
    sample_rate_hz: int
    power_dbfs: np.ndarray
    freqs_mhz: np.ndarray
    peak_mhz: float
    peak_dbfs: float
    is_max_det: bool
    bytes_on_wire: int


@dataclass
class EspSdrStats:
    core0_load_pct: float = 0.0
    core1_load_pct: float = 0.0
    coverage_pct: float = 0.0
    dual_core: bool = False
    core0_assists: bool = False
    heap_free: int = 0
    heap_largest: int = 0
    abandoned: int = 0
    drops: int = 0
    late_max_samples: int = 0
    q_fill_pct: float = 0.0
    ffts_per_s: int = 0


@dataclass
class EspSdrCapabilities:
    info: str = ""
    caps: list[str] = field(default_factory=list)
    freq_min_mhz: int = 2300
    freq_max_mhz: int = 2600
    gain_min: int = 0
    gain_max: int = 82
    gain_step: int = 1
    bw_min: int = 0
    bw_max: int = 60
    bw_default: int = 50
    rates: list[int] = field(default_factory=lambda: [0, 1, 6])
    bits: list[int] = field(default_factory=lambda: [16, 20])
    continuous: bool = True
    profiles: list[list[int]] = field(default_factory=list)
    is_espsdr: bool = False


def decode_spc1_frame(
    raw_bytes: bytes,
    center_mhz: float,
    sample_rate_hz: int,
    dc_mode: str = "fill",
) -> EspSdrSpectrumFrame | None:
    """Validate and decode one SPC1 binary packet (header + N bins + CRC32)."""
    if len(raw_bytes) < 32:
        return None
    magic, seq, sample_idx, spanned, fft_cnt, flags, gain_meta, drops, log2_n, db_step = (
        SPC1_HEADER_STRUCT.unpack_from(raw_bytes, 0)
    )
    if magic != SPC1_MAGIC or log2_n < 6 or log2_n > 13 or db_step == 0:
        return None
    n_bins = 1 << log2_n
    expected = 28 + n_bins + 4
    if len(raw_bytes) != expected:
        return None
    crc_rx = struct.unpack_from("<I", raw_bytes, 28 + n_bins)[0]
    crc_calc = zlib.crc32(raw_bytes[: 28 + n_bins]) & 0xFFFFFFFF
    if crc_rx != crc_calc:
        return None

    codes = np.frombuffer(raw_bytes, dtype=np.uint8, count=n_bins, offset=28).astype(np.float32)
    # Natural FFT order -> fftshift so DC is at N//2
    shifted = np.fft.fftshift(codes)
    dbfs = (shifted / float(db_step)) + HANN_DBFS_OFFSET

    # Optional zero-IF DC bin display treatment matching ESP-WebSDR
    mid = n_bins // 2
    if dc_mode == "fill" and n_bins >= 16:
        lo = max(0, mid - 2)
        hi = min(n_bins - 1, mid + 2)
        left_v = dbfs[max(0, lo - 1)]
        right_v = dbfs[min(n_bins - 1, hi + 1)]
        dbfs[lo : hi + 1] = np.linspace(left_v, right_v, hi - lo + 1, dtype=np.float32)
    elif dc_mode == "notch" and n_bins >= 16:
        dbfs[max(0, mid - 1) : min(n_bins, mid + 2)] = np.min(dbfs)

    span_mhz = sample_rate_hz / 1_000_000.0
    freqs = np.linspace(center_mhz - span_mhz / 2.0, center_mhz + span_mhz / 2.0, n_bins, endpoint=False, dtype=np.float64)
    pk_idx = int(np.argmax(dbfs))
    return EspSdrSpectrumFrame(
        seq=seq,
        sample_index=sample_idx,
        samples_spanned=spanned,
        fft_count=fft_cnt,
        flags=flags,
        gain_meta=gain_meta,
        drops_total=drops,
        fft_bins=n_bins,
        db_step=db_step,
        center_mhz=center_mhz,
        sample_rate_hz=sample_rate_hz,
        power_dbfs=dbfs,
        freqs_mhz=freqs,
        peak_mhz=float(freqs[pk_idx]),
        peak_dbfs=float(dbfs[pk_idx]),
        is_max_det=bool(flags & 1),
        bytes_on_wire=expected,
    )


def decode_sps1_stats(raw_bytes: bytes) -> EspSdrStats | None:
    """Validate and decode one 40-byte SPS1 statistics record."""
    if len(raw_bytes) != 40:
        return None
    crc_rx = struct.unpack_from("<I", raw_bytes, 36)[0]
    crc_calc = zlib.crc32(raw_bytes[:36]) & 0xFFFFFFFF
    if crc_rx != crc_calc:
        return None
    magic, l0, l1, cov, flags, hfree, hlarg, aband, drops, late, qfill, ffts = SPS1_STRUCT.unpack_from(raw_bytes, 0)
    if magic != SPS1_MAGIC:
        return None
    return EspSdrStats(
        core0_load_pct=l0 / 10.0,
        core1_load_pct=l1 / 10.0,
        coverage_pct=cov / 10.0,
        dual_core=bool(flags & 1),
        core0_assists=bool(flags & 2),
        heap_free=hfree,
        heap_largest=hlarg,
        abandoned=aband,
        drops=drops,
        late_max_samples=late,
        q_fill_pct=qfill / 10.0,
        ffts_per_s=ffts,
    )


def unpack_iq_payload(payload: bytes, samples: int, bits: int) -> np.ndarray:
    """Decode ESP-SDR CAP16/CAP20 (I, -Q) bytes into standard complex64 (I + jQ)."""
    if bits == 16:
        raw = np.frombuffer(payload, dtype=np.int8, count=samples * 2).astype(np.float32)
        i_val = raw[0::2] / 128.0
        q_val = -raw[1::2] / 128.0  # Negate Q per docs/protocol.md
        return (i_val + 1j * q_val).astype(np.complex64)
    if bits == 20:
        # 20 bits per complex sample (10-bit signed I, 10-bit signed -Q), LSB first
        total_bytes = math.ceil(samples * 20 / 8)
        if len(payload) < total_bytes:
            raise ValueError(f"Short CAP20 payload: got {len(payload)}, expected {total_bytes}")
        out = np.empty(samples, dtype=np.complex64)
        buf = int.from_bytes(payload[:total_bytes], "little")
        mask10 = 0x3FF
        for k in range(samples):
            word = (buf >> (k * 20)) & 0xFFFFF
            i_u = word & mask10
            q_u = (word >> 10) & mask10
            if i_u & 0x200:
                i_u -= 0x400
            if q_u & 0x200:
                q_u -= 0x400
            out[k] = (i_u / 512.0) + 1j * (-q_u / 512.0)
        return out
    raise ValueError(f"Unsupported IQ bit width: {bits}")


class EspSdrClient:
    """Thread-safe serial client for native ESPARGOS/esp-sdr firmware."""

    def __init__(
        self,
        on_spectrum: Callable[[EspSdrSpectrumFrame], None] | None = None,
        on_stats: Callable[[EspSdrStats], None] | None = None,
        on_status: Callable[[str], None] | None = None,
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        self.on_spectrum = on_spectrum
        self.on_stats = on_stats
        self.on_status = on_status
        self.on_error = on_error
        self._ser: serial.Serial | None = None
        self._lock = threading.RLock()
        self._streaming = False
        self._stop_evt = threading.Event()
        self._thread: threading.Thread | None = None
        self.caps = EspSdrCapabilities()
        self.center_mhz: float = 2426.0
        self.sample_rate_hz: int = 80_000_000
        self.dc_mode: str = "fill"
        self.port: str = ""

    @property
    def connected(self) -> bool:
        return bool(self._ser and self._ser.is_open)

    @property
    def streaming(self) -> bool:
        return self._streaming

    def connect(self, port: str, baud: int = 2_000_000) -> EspSdrCapabilities:
        self.disconnect()
        ser = serial.Serial()
        ser.port = port
        ser.baudrate = baud
        ser.timeout = 0.6
        ser.write_timeout = 1.0
        ser.dtr = False
        ser.rts = False
        ser.open()
        self._ser = ser
        self.port = port

        # Flush any lingering SPEC bytes and synchronize on a fresh SYNC <nonce> reply
        nonce = int(time.monotonic() * 1000) & 0xFFFFFFFF
        target = f"SYNC {nonce}".encode("ascii")
        ser.reset_input_buffer()
        ser.write(f"\nSYNC {nonce}\n".encode("ascii"))
        deadline = time.monotonic() + 2.5
        synced = False
        buf = bytearray()
        while time.monotonic() < deadline:
            chunk = ser.read(1024)
            if not chunk:
                continue
            buf.extend(chunk)
            if target in buf:
                idx = buf.index(target)
                if b"\n" in buf[idx:]:
                    synced = True
                    break
            if len(buf) > 16384:
                del buf[:-256]
        if not synced:
            self.disconnect()
            raise RuntimeError(f"No ESP-SDR SYNC reply on {port}. Boot ESP-SDR partition first.")

        info = self.command("INFO")
        caps_line = self.command("CAPS")
        caps = EspSdrCapabilities(
            info=info,
            caps=caps_line.split()[1:] if caps_line.startswith("CAPS ") else [],
            is_espsdr=("SDR" in info.upper()),
        )
        rng = self.command("RANGE?")
        if rng.startswith("RANGE "):
            parts = rng.split()
            if len(parts) >= 3:
                caps.freq_min_mhz = int(parts[1])
                caps.freq_max_mhz = int(parts[2])
        lim = self.command("LIMITS?")
        if lim.startswith("LIMITS "):
            try:
                obj = json.loads(lim[len("LIMITS "):])
                if isinstance(obj.get("gain"), list) and len(obj["gain"]) >= 3:
                    caps.gain_min, caps.gain_max, caps.gain_step = [int(x) for x in obj["gain"][:3]]
                if isinstance(obj.get("bandwidth"), list) and len(obj["bandwidth"]) >= 4:
                    caps.bw_min, caps.bw_max, _, caps.bw_default = [int(x) for x in obj["bandwidth"][:4]]
                if isinstance(obj.get("rates"), list):
                    caps.rates = [int(x) for x in obj["rates"]]
                if isinstance(obj.get("bits"), list):
                    caps.bits = [int(x) for x in obj["bits"]]
            except (ValueError, TypeError):
                pass
        sinfo = self.command("SPECINFO?")
        if sinfo.startswith("SPECINFO "):
            try:
                obj = json.loads(sinfo[len("SPECINFO "):])
                caps.continuous = bool(obj.get("continuous", True))
                if isinstance(obj.get("profiles"), list):
                    caps.profiles = obj["profiles"]
            except (ValueError, TypeError):
                pass
        self.caps = caps
        if self.on_status:
            self.on_status(f"Connected {port} · {info}")
        return caps

    def disconnect(self) -> None:
        self.stop_spectrum()
        with self._lock:
            ser = self._ser
            self._ser = None
        if ser:
            try:
                if ser.is_open:
                    ser.write(b"RELEASE\n")
                    time.sleep(0.03)
                    ser.close()
            except (OSError, serial.SerialException):
                self._ser = None
        if self.on_status:
            self.on_status("Disconnected")

    def command(self, cmd: str, timeout: float = 1.5) -> str:
        if self._streaming:
            raise RuntimeError("Stop active SPEC stream before sending control commands")
        with self._lock:
            if not self._ser or not self._ser.is_open:
                raise RuntimeError("ESP-SDR not connected")
            old_to = self._ser.timeout
            self._ser.timeout = timeout
            try:
                self._ser.write((cmd.strip() + "\n").encode("ascii"))
                line = self._ser.readline().decode("ascii", "replace").strip()
            finally:
                self._ser.timeout = old_to
            return line

    def set_freq(self, mhz: int) -> str:
        self.center_mhz = float(int(mhz))
        return self.command(f"FREQ {int(mhz)}")

    def set_gain_auto(self) -> str:
        return self.command("GAIN HARDWARE")

    def set_gain_manual(self, index: int) -> str:
        return self.command(f"GAIN MANUAL {int(index)}")

    def set_bandwidth(self, mhz: int) -> str:
        return self.command(f"BANDWIDTH {int(mhz)}")

    def set_dc_mode(self, slow_tracker: bool) -> str:
        return self.command(f"DC {1 if slow_tracker else 0}")

    def return_to_ghostesp(self) -> str:
        """Send dual-boot GHOST command to reboot back into GhostESP (ota_0)."""
        self.stop_spectrum()
        resp = self.command("GHOST", timeout=1.5)
        with self._lock:
            if self._ser and self._ser.is_open:
                try:
                    self._ser.close()
                except (OSError, serial.SerialException):
                    self._ser = None
            self._ser = None
        return resp

    def capture_iq(self, samples: int, rate_code: int, bits: int = 16) -> tuple[np.ndarray, int]:
        """Perform one synchronous CAP16/CAP20 burst capture and verify CRC32."""
        if self._streaming:
            self.stop_spectrum()
        with self._lock:
            if not self._ser or not self._ser.is_open:
                raise RuntimeError("ESP-SDR not connected")
            cmd = f"CAP{bits} {int(samples)} {int(rate_code)}\n"
            self._ser.timeout = 4.0
            self._ser.write(cmd.encode("ascii"))
            hdr = self._ser.readline().decode("ascii", "replace").strip()
            if not hdr.startswith("DATA "):
                raise RuntimeError(f"Capture rejected: {hdr}")
            parts = hdr.split()
            n_samp = int(parts[1])
            crc_hex = parts[2]
            cap_us = int(parts[3]) if len(parts) >= 4 else 0
            n_bytes = math.ceil(n_samp * bits / 8)
            payload = bytearray()
            deadline = time.monotonic() + 5.0
            while len(payload) < n_bytes and time.monotonic() < deadline:
                chunk = self._ser.read(n_bytes - len(payload))
                if chunk:
                    payload.extend(chunk)
            if len(payload) != n_bytes:
                raise RuntimeError(f"Incomplete IQ transfer: {len(payload)}/{n_bytes} bytes")
            crc_calc = zlib.crc32(payload) & 0xFFFFFFFF
            if crc_calc != int(crc_hex, 16):
                raise RuntimeError("IQ CRC32 mismatch")
            iq = unpack_iq_payload(bytes(payload), n_samp, bits)
            return iq, cap_us

    def start_spectrum(
        self,
        rate_code: int,
        fft_bins: int,
        detector: int = 0,
        want_stats: bool = True,
    ) -> None:
        self.stop_spectrum()
        if not self.connected:
            raise RuntimeError("ESP-SDR not connected")
        self.sample_rate_hz = RATE_CODE_HZ.get(rate_code, 80_000_000)
        stats_arg = " 1" if want_stats and "SPECSTAT" in self.caps.caps else ""
        hdr = self.command(f"SPEC 0 1 1 {int(detector)} {int(rate_code)} {int(fft_bins)}{stats_arg}", timeout=2.0)
        if not hdr.startswith("SPEC "):
            raise RuntimeError(f"SPEC failed: {hdr}")
        parts = hdr.split()
        if len(parts) >= 5:
            fft_bins = int(parts[1])
            self.sample_rate_hz = int(parts[2])
            self.center_mhz = float(parts[4])
        self._stop_evt.clear()
        self._streaming = True
        self._thread = threading.Thread(target=self._stream_loop, args=(fft_bins,), daemon=True)
        self._thread.start()

    def _resync_locked(self, timeout: float = 2.0) -> None:
        """Drain trailing SPEC bytes and synchronize on a fresh SYNC <nonce> reply."""
        if not self._ser or not self._ser.is_open:
            return
        nonce = int(time.monotonic() * 1000) & 0xFFFFFFFF
        target = f"SYNC {nonce}"
        old_to = self._ser.timeout
        self._ser.timeout = 0.2
        try:
            # Drain any in-flight SPC1/SPS1/SPECEND bytes
            self._ser.reset_input_buffer()
            self._ser.write(f"\nSYNC {nonce}\n".encode("ascii"))
            deadline = time.monotonic() + timeout
            buf = bytearray()
            while time.monotonic() < deadline:
                chunk = self._ser.read(1024)
                if not chunk:
                    continue
                buf.extend(chunk)
                if target.encode("ascii") in buf:
                    idx = buf.index(target.encode("ascii"))
                    if b"\n" in buf[idx:]:
                        return
                # Prevent unbounded growth while draining binary frames
                if len(buf) > 16384:
                    del buf[:-256]
            self._ser.reset_input_buffer()
        finally:
            self._ser.timeout = old_to

    def stop_spectrum(self) -> None:
        if not self._streaming and not (self._thread and self._thread.is_alive()):
            return
        self._stop_evt.set()
        ser = self._ser
        if ser and ser.is_open:
            try:
                ser.write(b"\n")
            except (OSError, serial.SerialException):
                self._streaming = False
        if self._thread:
            self._thread.join(timeout=2.0)
            self._thread = None
        self._streaming = False
        with self._lock:
            try:
                self._resync_locked(timeout=1.5)
            except (OSError, serial.SerialException):
                self._streaming = False

    def _read_exact(self, n: int) -> bytes:
        out = bytearray()
        ser = self._ser
        while len(out) < n and ser and ser.is_open and not self._stop_evt.is_set():
            chunk = ser.read(n - len(out))
            if chunk:
                out.extend(chunk)
        return bytes(out)

    def _stream_loop(self, expected_bins: int) -> None:
        ser = self._ser
        if not ser:
            self._streaming = False
            return
        old_to = ser.timeout
        ser.timeout = 0.25
        frame_len = 28 + expected_bins + 4
        try:
            while not self._stop_evt.is_set() and ser.is_open:
                magic = self._read_exact(4)
                if not magic:
                    continue
                if magic == SPC1_MAGIC:
                    rest = self._read_exact(frame_len - 4)
                    if len(rest) != frame_len - 4:
                        break
                    frame = decode_spc1_frame(
                        magic + rest,
                        center_mhz=self.center_mhz,
                        sample_rate_hz=self.sample_rate_hz,
                        dc_mode=self.dc_mode,
                    )
                    if frame and self.on_spectrum:
                        self.on_spectrum(frame)
                elif magic == SPS1_MAGIC:
                    rest = self._read_exact(36)
                    if len(rest) != 36:
                        break
                    stats = decode_sps1_stats(magic + rest)
                    if stats and self.on_stats:
                        self.on_stats(stats)
                elif magic == b"SPEC":
                    _ = ser.readline()
                    break
                else:
                    # Resync byte-by-byte toward next magic header
                    buf = bytearray(magic)
                    while not self._stop_evt.is_set() and ser.is_open:
                        b = ser.read(1)
                        if not b:
                            break
                        buf.extend(b)
                        if len(buf) > 4:
                            buf.pop(0)
                        if bytes(buf) in (SPC1_MAGIC, SPS1_MAGIC, b"SPEC"):
                            if bytes(buf) == b"SPEC":
                                _ = ser.readline()
                                return
                            if bytes(buf) == SPS1_MAGIC:
                                rest = self._read_exact(36)
                                stats = decode_sps1_stats(SPS1_MAGIC + rest) if len(rest) == 36 else None
                                if stats and self.on_stats:
                                    self.on_stats(stats)
                            else:
                                rest = self._read_exact(frame_len - 4)
                                frame = (
                                    decode_spc1_frame(SPC1_MAGIC + rest, self.center_mhz, self.sample_rate_hz, self.dc_mode)
                                    if len(rest) == frame_len - 4
                                    else None
                                )
                                if frame and self.on_spectrum:
                                    self.on_spectrum(frame)
                            break
        except (OSError, RuntimeError, ValueError, serial.SerialException) as exc:
            if self.on_error and not self._stop_evt.is_set():
                self.on_error(str(exc))
        finally:
            try:
                if ser.is_open:
                    ser.timeout = old_to
            except (OSError, serial.SerialException):
                self._streaming = False
            self._streaming = False


def save_iq_file(path: str, iq: np.ndarray) -> dict[str, Any]:
    """Save complex64 IQ samples as .cf32 (interleaved float32) or .npy."""
    arr = np.asarray(iq, dtype=np.complex64)
    if path.lower().endswith(".npy"):
        np.save(path, arr)
    else:
        arr.view(np.float32).tofile(path)
    return {"path": path, "samples": int(arr.size), "bytes": int(arr.nbytes)}
