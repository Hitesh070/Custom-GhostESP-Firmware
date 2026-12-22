"""Unit tests for native ESPARGOS/esp-sdr protocol decoders and ESP-WebSDR UI."""
from __future__ import annotations

import struct
import zlib

import numpy as np
from espsdr_client import (
    SPC1_HEADER_STRUCT,
    SPC1_MAGIC,
    SPS1_MAGIC,
    SPS1_STRUCT,
    decode_spc1_frame,
    decode_sps1_stats,
    save_iq_file,
    unpack_iq_payload,
)


def test_decode_spc1_frame_roundtrip_and_crc_reject():
    n_bins = 256
    hdr = SPC1_HEADER_STRUCT.pack(SPC1_MAGIC, 7, 1024, 2560, 4, 0x01, 32, 0, 8, 2)
    bins = bytes([k % 256 for k in range(n_bins)])
    body = hdr + bins
    crc = struct.pack("<I", zlib.crc32(body) & 0xFFFFFFFF)
    frame = decode_spc1_frame(body + crc, center_mhz=2426.0, sample_rate_hz=80_000_000, dc_mode="raw")
    assert frame is not None
    assert frame.seq == 7
    assert frame.fft_bins == 256
    assert frame.is_max_det is True
    assert frame.power_dbfs.shape == (256,)
    assert abs(frame.center_mhz - 2426.0) < 1e-6

    # Flip 1 byte -> must reject CRC mismatch
    bad = bytearray(body + crc)
    bad[30] ^= 0xFF
    assert decode_spc1_frame(bytes(bad), 2426.0, 80_000_000) is None


def test_decode_sps1_stats_and_iq_unpack(tmp_path):
    body = SPS1_STRUCT.pack(SPS1_MAGIC, 250, 800, 120, 0x03, 180000, 131072, 2, 1, 64, 500, 1400)
    crc = struct.pack("<I", zlib.crc32(body) & 0xFFFFFFFF)
    st = decode_sps1_stats(body + crc)
    assert st is not None
    assert st.dual_core is True
    assert st.core0_assists is True
    assert st.core1_load_pct == 80.0
    assert st.ffts_per_s == 1400

    # CAP16: (I, -Q) -> Q negated to standard (I + jQ)
    raw16 = np.array([64, -32, -64, 32], dtype=np.int8).tobytes()
    iq16 = unpack_iq_payload(raw16, 2, 16)
    assert np.isclose(iq16[0].real, 0.5)
    assert np.isclose(iq16[0].imag, 0.25)
    assert np.isclose(iq16[1].real, -0.5)
    assert np.isclose(iq16[1].imag, -0.25)

    # Save .cf32 and .npy
    p_cf32 = tmp_path / "test.cf32"
    p_npy = tmp_path / "test.npy"
    info = save_iq_file(str(p_cf32), iq16)
    assert info["samples"] == 2
    assert p_cf32.stat().st_size == 16
    save_iq_file(str(p_npy), iq16)
    assert np.allclose(np.load(str(p_npy)), iq16)
