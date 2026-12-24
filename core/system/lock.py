"""Is this computer locked? Asked by core/trust, which must not guess.

Two independent ways, so that one missed event is not enough:

    watch(ended)   calls `ended(reason)` when the session is locked, left or
                   switched, or the computer goes to sleep
    locked()       asks the system now; None when it does not say

Only Windows is covered yet. Elsewhere `watch` answers False and nothing that
depends on it is offered.
"""

from __future__ import annotations

import sys
import threading
from collections.abc import Callable

_thread: threading.Thread | None = None
_starting = threading.Lock()
_ended: Callable[[str], None] | None = None
_window = 0  # the hidden window that receives the events


def locked() -> bool | None:
    if sys.platform != "win32":
        return None
    try:
        return _ask_windows()
    except (OSError, AttributeError):
        return None


def watch(ended: Callable[[str], None]) -> bool:
    """True while events are being received. Cheap to call again."""
    global _thread, _ended
    if sys.platform != "win32":
        return False
    with _starting:
        _ended = ended
        if _thread is not None and _thread.is_alive():
            return True
        ready, works = threading.Event(), []
        _thread = threading.Thread(
            target=_listen, args=(ready, works), daemon=True, name="session-lock"
        )
        _thread.start()
        ready.wait(5)
        return bool(works)


def _tell(reason: str) -> None:
    if _ended is not None:
        _ended(reason)


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _SESSION_INFO_EX = 25  # WTSSessionInfoEx
    _ACTIVE, _LOCKED, _UNLOCKED = 0, 0, 1
    _WM_POWERBROADCAST, _WM_WTSSESSION_CHANGE = 0x0218, 0x02B1
    _PBT_APMSUSPEND, _WTS_SESSION_UNLOCK = 4, 8

    _wts = ctypes.WinDLL("wtsapi32", use_last_error=True)
    _user = ctypes.WinDLL("user32", use_last_error=True)
    _wts.WTSQuerySessionInformationW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(wintypes.DWORD),
    ]
    _wts.WTSFreeMemory.argtypes = [ctypes.c_void_p]
    _wts.WTSFreeMemory.restype = None
    _wts.WTSRegisterSessionNotification.argtypes = [wintypes.HWND, wintypes.DWORD]
    _user.DefWindowProcW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    _user.DefWindowProcW.restype = ctypes.c_ssize_t
    _user.CreateWindowExW.restype = wintypes.HWND
    _user.CreateWindowExW.argtypes = [
        wintypes.DWORD,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.DWORD,
        *[ctypes.c_int] * 4,
        wintypes.HWND,
        wintypes.HMENU,
        wintypes.HINSTANCE,
        wintypes.LPVOID,
    ]

    class _Info(ctypes.Structure):
        """The beginning of WTSINFOEXW, whose union starts at a multiple of 8."""

        _fields_ = [
            ("level", wintypes.DWORD),
            ("_gap", wintypes.DWORD),
            ("session", wintypes.ULONG),
            ("state", ctypes.c_int),
            ("flags", ctypes.c_long),
        ]

    def _ask_windows() -> bool | None:
        data, size = ctypes.c_void_p(), wintypes.DWORD()
        if not _wts.WTSQuerySessionInformationW(
            None, 0xFFFFFFFF, _SESSION_INFO_EX, ctypes.byref(data), ctypes.byref(size)
        ):
            return None
        try:
            if size.value < ctypes.sizeof(_Info):
                return None
            info = _Info.from_address(data.value)
            if info.level != 1:
                return None
            if info.state != _ACTIVE:
                return True  # another user, or nobody, is at the screen
            return {_LOCKED: True, _UNLOCKED: False}.get(info.flags)
        finally:
            _wts.WTSFreeMemory(data)

    _Procedure = ctypes.WINFUNCTYPE(
        ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
    )

    class _Class(ctypes.Structure):
        _fields_ = [
            ("style", wintypes.UINT),
            ("procedure", _Procedure),
            ("class_extra", ctypes.c_int),
            ("window_extra", ctypes.c_int),
            ("instance", wintypes.HINSTANCE),
            ("icon", wintypes.HICON),
            ("cursor", wintypes.HANDLE),
            ("background", wintypes.HBRUSH),
            ("menu", wintypes.LPCWSTR),
            ("name", wintypes.LPCWSTR),
        ]

    @_Procedure
    def _receive(window, message, what, extra):
        try:
            if message == _WM_WTSSESSION_CHANGE and what != _WTS_SESSION_UNLOCK:
                _tell("the computer was locked")
            elif message == _WM_POWERBROADCAST and what == _PBT_APMSUSPEND:
                _tell("the computer went to sleep")
        except Exception as exc:  # noqa: BLE001 - must not reach Windows
            print(f"[Lock] {type(exc).__name__}: {exc}")
        return _user.DefWindowProcW(window, message, what, extra)

    def _listen(ready: threading.Event, works: list) -> None:
        global _window
        try:
            name = "JarvisSessionLock"
            _user.RegisterClassW(ctypes.byref(_Class(procedure=_receive, name=name)))
            # An ordinary window that is never shown: a message-only one would
            # not be told about sleep.
            _window = _user.CreateWindowExW(
                0, name, name, 0, 0, 0, 0, 0, None, None, None, None
            )
            if not _window or not _wts.WTSRegisterSessionNotification(_window, 0):
                return
            works.append(True)
            ready.set()
            message = wintypes.MSG()
            while _user.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                _user.DispatchMessageW(ctypes.byref(message))
        finally:
            _window = 0
            ready.set()
