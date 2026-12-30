"""Bounded diagnostics for a child we launch. Never persist the stream contents."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
import threading

LIMIT = 64 * 1024
MARKERS = {
    "steam_init": (b"steamapi_init() failed", b"steamapi_init failed",
                   b"failed to initialize steam", b"steam init failed",
                   b"steam must be running", b"steam is not running"),
    "steam_restart": (b"steamapi_restartappifnecessary", b"restarting through steam"),
    "missing_file": (b"file not found", b"no such file", b"cannot find the file"),
    "library_load": (b"failed to load library", b"could not load library",
                     b"unable to load dll", b"bad image"),
    "access_denied": (b"access is denied", b"permission denied"),
    "graphics_init": (b"could not create window", b"failed to create window",
                      b"failed to initialize opengl", b"opengl is not supported"),
    "lua_error": (b"lua error", b"stack traceback:", b"error loading module"),
}


class StreamSummary:
    """Drain in the background even after the prefix limit. Never wait for descendants."""

    def __init__(self, pipe):
        self._lock = threading.Lock()
        self._prefix = bytearray()
        self._count = 0
        self._complete = False
        self._thread = threading.Thread(target=self._read, args=(pipe,), daemon=True)
        self._thread.start()

    def _read(self, pipe):
        try:
            with pipe:
                while chunk := pipe.read(8192):
                    with self._lock:
                        self._count += len(chunk)
                        self._prefix.extend(chunk[:LIMIT - len(self._prefix)])
            with self._lock:
                self._complete = True
        except (OSError, ValueError):
            pass  # Partial capture is marked incomplete.

    def summary(self) -> dict:
        self._thread.join(timeout=0.4)
        with self._lock:
            data = bytes(self._prefix).replace(b"\0", b"").lower()
            return {"bytes_read": self._count, "complete": self._complete,
                    "truncated": self._count > LIMIT,
                    "markers": [label for label, needles in MARKERS.items()
                                if any(needle in data for needle in needles)]}


def lifetime_ms(child) -> float | None:
    """Windows process wall time, independent of the observer's post-exit wait."""
    handle = getattr(child, "_handle", None)
    if os.name != "nt" or not isinstance(handle, int) or child.returncode is None:
        return None
    try:
        times = ctypes.WinDLL("kernel32", use_last_error=True).GetProcessTimes
        times.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
        times.restype = wintypes.BOOL
        values = [wintypes.FILETIME() for _ in range(4)]
        if not times(handle, *(ctypes.byref(t) for t in values)):
            return None
        start, end = ((t.dwHighDateTime << 32) | t.dwLowDateTime for t in values[:2])
        return round((end - start) / 10000, 3) if end >= start > 0 else None
    except (AttributeError, OSError, ValueError, ctypes.ArgumentError):
        return None
