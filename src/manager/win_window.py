"""Minimal Win32 window inventory for the verified Slotbound process.

Only a query/synchronize process handle and public window APIs are used.
No injected DLL, input synthesis, game memory operations or keyboard hooks.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes as W
import os
from pathlib import Path

from .window_follow import Rect

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
SYNCHRONIZE = 0x00100000
WAIT_TIMEOUT = 258
VK_F10 = 0x79
GA_ROOT = 2
FILETIME_EPOCH_TICKS = 504911232000000000


def enable_dpi_awareness():
    if os.name != "nt":
        raise OSError("SBSE game companion requires Windows")
    user = ctypes.WinDLL("user32", use_last_error=True)
    # Best effort before any toolkit window. Older/manifest-aware processes
    # may reject changing awareness, so window geometry still needs visual test.
    try:
        set_context = user.SetProcessDpiAwarenessContext
        set_context.argtypes = [W.HANDLE]
        set_context.restype = W.BOOL
        if set_context(ctypes.c_void_p(-4)):
            return
    except AttributeError:
        pass
    user.SetProcessDPIAware()


def filetime_ticks(low: int, high: int) -> int:
    return ((high << 32) | low) + FILETIME_EPOCH_TICKS


class WindowsWindow:
    def __init__(self, identity: dict):
        if os.name != "nt" or ctypes.sizeof(ctypes.c_void_p) != 8:
            raise OSError("SBSE game companion requires 64-bit Windows Python")
        self.pid = identity["pid"]
        self.own_pid = os.getpid()
        self.handle = None
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self._configure()
        self.handle = self.kernel.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE,
                                              False, self.pid)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            self._verify_identity(identity)
        except BaseException:
            self.close()
            raise

    def _configure(self):
        u, k = self.user, self.kernel
        def sig(lib, name, args, result):
            fn = getattr(lib, name)
            fn.argtypes = args
            fn.restype = result
        sig(k, "OpenProcess", [W.DWORD, W.BOOL, W.DWORD], W.HANDLE)
        sig(k, "CloseHandle", [W.HANDLE], W.BOOL)
        sig(k, "WaitForSingleObject", [W.HANDLE, W.DWORD], W.DWORD)
        sig(k, "GetProcessTimes", [W.HANDLE] + [ctypes.POINTER(W.FILETIME)] * 4, W.BOOL)
        sig(k, "QueryFullProcessImageNameW", [W.HANDLE, W.DWORD, W.LPWSTR,
                                             ctypes.POINTER(W.DWORD)], W.BOOL)
        sig(u, "GetForegroundWindow", [], W.HWND)
        sig(u, "GetWindowThreadProcessId", [W.HWND, ctypes.POINTER(W.DWORD)], W.DWORD)
        sig(u, "GetAncestor", [W.HWND, W.UINT], W.HWND)
        sig(u, "IsWindow", [W.HWND], W.BOOL)
        sig(u, "IsWindowVisible", [W.HWND], W.BOOL)
        sig(u, "IsIconic", [W.HWND], W.BOOL)
        sig(u, "GetClientRect", [W.HWND, ctypes.POINTER(W.RECT)], W.BOOL)
        sig(u, "ClientToScreen", [W.HWND, ctypes.POINTER(W.POINT)], W.BOOL)
        sig(u, "GetAsyncKeyState", [ctypes.c_int], ctypes.c_short)
        sig(u, "SetWindowPos", [W.HWND, W.HWND, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, W.UINT], W.BOOL)
        sig(u, "SetForegroundWindow", [W.HWND], W.BOOL)

    def _verify_identity(self, identity):
        if not self.alive():
            raise ValueError("Slotbound exited before the window was attached")
        created, ended, kernel, user = (W.FILETIME() for _ in range(4))
        if not self.kernel.GetProcessTimes(self.handle, ctypes.byref(created),
                                           ctypes.byref(ended), ctypes.byref(kernel), ctypes.byref(user)):
            raise ctypes.WinError(ctypes.get_last_error())
        if str(filetime_ticks(created.dwLowDateTime, created.dwHighDateTime)) != identity["start_ticks"]:
            raise ValueError("Running game identity changed after verification")
        buffer = ctypes.create_unicode_buffer(32768)
        size = W.DWORD(len(buffer))
        if not self.kernel.QueryFullProcessImageNameW(self.handle, 0, buffer, ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        if Path(buffer.value).resolve(strict=True) != Path(identity["path"]).resolve(strict=True):
            raise ValueError("Running image path changed after verification")

    def alive(self) -> bool:
        return bool(self.handle and self.kernel.WaitForSingleObject(self.handle, 0) == WAIT_TIMEOUT)

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None

    def pid_of(self, hwnd) -> int | None:
        if not hwnd:
            return None
        pid = W.DWORD()
        if not self.user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)):
            return None
        return pid.value

    def foreground(self):
        hwnd = self.user.GetForegroundWindow()
        pid = self.pid_of(hwnd)
        if pid == self.pid and hwnd:
            return "game", self.user.GetAncestor(hwnd, GA_ROOT) or hwnd
        if pid == self.own_pid:
            return "companion", hwnd
        return "other", None

    def game_client(self, hwnd) -> Rect | None:
        u = self.user
        if not (self.alive() and hwnd and u.IsWindow(hwnd) and self.pid_of(hwnd) == self.pid
                and u.IsWindowVisible(hwnd) and not u.IsIconic(hwnd)):
            return None
        rect = W.RECT()
        point = W.POINT(0, 0)
        if not u.GetClientRect(hwnd, ctypes.byref(rect)) or not u.ClientToScreen(hwnd, ctypes.byref(point)):
            return None
        return Rect(point.x, point.y, rect.right - rect.left, rect.bottom - rect.top)

    def is_companion_root(self, hwnd, root_id) -> bool:
        outer = self.user.GetAncestor(root_id, GA_ROOT) or root_id
        return bool(hwnd and hwnd == outer and self.pid_of(outer) == self.own_pid)

    def f10_down(self, focus, hwnd) -> bool:
        # Sample only F10 while the verified game or own main window is foreground.
        # High bit only; do not consume input or use the unreliable low bit.
        if focus not in ("game", "companion") or not hwnd or self.foreground() != (focus, hwnd):
            return False
        return bool(self.user.GetAsyncKeyState(VK_F10) & 0x8000)

    def position_own_window(self, hwnd, rect: Rect):
        outer = self.user.GetAncestor(hwnd, GA_ROOT) or hwnd
        if self.pid_of(outer) != self.own_pid:
            raise ValueError("Refusing to move a window not owned by SBSE")
        # HWND_TOPMOST, SWP_NOACTIVATE | SWP_NOOWNERZORDER.
        if not self.user.SetWindowPos(outer, ctypes.c_void_p(-1), rect.left, rect.top,
                                     rect.width, rect.height, 0x0010 | 0x0200):
            raise ctypes.WinError(ctypes.get_last_error())

    def return_to_game(self, hwnd):
        # Only a user-initiated return, never a focus-loss or timer action.
        if self.foreground()[0] == "companion" and self.game_client(hwnd):
            self.user.SetForegroundWindow(hwnd)
