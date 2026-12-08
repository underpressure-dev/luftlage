"""Schlanke Anbindung an librtlsdr (Windows: rtlsdr.dll aus SDR++, Linux: librtlsdr.so), ohne zusätzliche Pakete."""
from __future__ import annotations

import ctypes as C
import os

import numpy as np

DLL_DIR = os.environ.get("RTLSDR_DIR", r"L:\sdrpp_windows_x64\sdrpp_windows_x64")


class RtlSdr:
    def __init__(self, index: int = 0):
        if os.name == "nt":
            os.add_dll_directory(DLL_DIR)
            self.lib = C.CDLL(os.path.join(DLL_DIR, "rtlsdr.dll"))
        else:   # Linux, z. B. Raspberry Pi: Paket librtlsdr0
            import ctypes.util
            self.lib = C.CDLL(ctypes.util.find_library("rtlsdr") or "librtlsdr.so.0")
        L = self.lib
        L.rtlsdr_get_device_count.restype = C.c_uint32
        L.rtlsdr_get_device_name.restype = C.c_char_p
        L.rtlsdr_open.argtypes = [C.POINTER(C.c_void_p), C.c_uint32]
        for f in ("rtlsdr_close", "rtlsdr_reset_buffer"):
            getattr(L, f).argtypes = [C.c_void_p]
        L.rtlsdr_set_center_freq.argtypes = [C.c_void_p, C.c_uint32]
        L.rtlsdr_set_sample_rate.argtypes = [C.c_void_p, C.c_uint32]
        L.rtlsdr_set_tuner_gain_mode.argtypes = [C.c_void_p, C.c_int]
        L.rtlsdr_set_tuner_gain.argtypes = [C.c_void_p, C.c_int]
        L.rtlsdr_set_agc_mode.argtypes = [C.c_void_p, C.c_int]
        L.rtlsdr_get_tuner_gains.argtypes = [C.c_void_p, C.POINTER(C.c_int)]
        L.rtlsdr_read_sync.argtypes = [C.c_void_p, C.c_void_p, C.c_int, C.POINTER(C.c_int)]
        n = L.rtlsdr_get_device_count()
        if n == 0:
            raise RuntimeError("kein RTL-SDR gefunden")
        self.name = L.rtlsdr_get_device_name(index).decode()
        self.dev = C.c_void_p()
        r = L.rtlsdr_open(C.byref(self.dev), index)
        if r != 0:
            raise RuntimeError(f"rtlsdr_open fehlgeschlagen ({r}), ist SDR++ noch offen?")

    def gains(self) -> list[int]:
        n = self.lib.rtlsdr_get_tuner_gains(self.dev, None)
        arr = (C.c_int * n)()
        self.lib.rtlsdr_get_tuner_gains(self.dev, arr)
        return list(arr)  # Zehntel-dB

    def setup(self, freq=1_090_000_000, rate=2_000_000, gain_tenth_db: int | None = None):
        L = self.lib
        L.rtlsdr_set_sample_rate(self.dev, rate)
        L.rtlsdr_set_center_freq(self.dev, freq)
        L.rtlsdr_set_agc_mode(self.dev, 0)
        if gain_tenth_db is None:
            gain_tenth_db = max(self.gains())
        L.rtlsdr_set_tuner_gain_mode(self.dev, 1)
        L.rtlsdr_set_tuner_gain(self.dev, gain_tenth_db)
        L.rtlsdr_reset_buffer(self.dev)
        return gain_tenth_db

    def read(self, n_bytes: int) -> np.ndarray:
        buf = (C.c_uint8 * n_bytes)()
        got = C.c_int()
        r = self.lib.rtlsdr_read_sync(self.dev, buf, n_bytes, C.byref(got))
        if r != 0:
            raise RuntimeError(f"rtlsdr_read_sync {r}")
        return np.frombuffer(buf, dtype=np.uint8, count=got.value).copy()

    def close(self):
        if self.dev:
            self.lib.rtlsdr_close(self.dev)
            self.dev = C.c_void_p()


def magnitude(raw: np.ndarray) -> np.ndarray:
    """IQ-Bytes (I,Q,I,Q, ... um 127.5) -> Betrag."""
    iq = raw.astype(np.float32) - 127.5
    return np.hypot(iq[0::2], iq[1::2])
