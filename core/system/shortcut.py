"""One key combination that works while another program is in front.

Windows only: the system calls us, so nothing is polled. Elsewhere `listen`
answers False and the person uses the window, the tray or their voice.
"""

from __future__ import annotations

import sys
import threading
from collections.abc import Callable

_MODIFIERS = {"alt": 1, "ctrl": 2, "shift": 4}
_NO_REPEAT = 0x4000
_WM_HOTKEY = 0x0312


def listen(keys: str, pressed: Callable[[], None]) -> bool:
    """Call `pressed` on "Ctrl+Alt+F9" and the like. False: not available, or
    another program has taken it."""
    *modifiers, key = keys.casefold().split("+")
    if sys.platform != "win32" or not key.startswith("f"):
        return False
    ready, works = threading.Event(), []

    def serve() -> None:
        import ctypes
        from ctypes import wintypes

        user = ctypes.WinDLL("user32", use_last_error=True)
        flags = sum(_MODIFIERS[name] for name in modifiers) | _NO_REPEAT
        try:
            if not user.RegisterHotKey(None, 1, flags, 0x6F + int(key[1:])):
                return
            works.append(True)
        finally:
            ready.set()
        message = wintypes.MSG()
        while user.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == _WM_HOTKEY:
                try:
                    pressed()
                except Exception as exc:  # noqa: BLE001 - keep listening
                    print(f"[Shortcut] {type(exc).__name__}: {exc}")

    threading.Thread(target=serve, daemon=True, name="shortcut").start()
    ready.wait(5)
    return bool(works)
