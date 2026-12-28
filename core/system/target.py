"""Which program receives the mouse and keyboard, not counting JARVIS itself.

A person types to JARVIS and presses its buttons, so its own window is often in
front at the moment something should be typed elsewhere. What is meant then is
the window behind it. Only Windows says which one that is; on other systems the
answer is the program in front, and nothing when that is JARVIS.
"""

from __future__ import annotations

import sys


def name_of(pid: int) -> str:
    import psutil

    try:
        return psutil.Process(pid).name() if pid else ""
    except psutil.Error:
        return ""


def behind_us() -> tuple[int, int]:
    """(window, process) of the first window in front that is not ours."""
    import ctypes
    from ctypes import wintypes

    from core import appidentity

    ours = appidentity.interface_pids()
    user = ctypes.WinDLL("user32")
    user.GetTopWindow.restype = user.GetWindow.restype = wintypes.HWND
    user.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user.GetForegroundWindow.restype = wintypes.HWND

    def owner(window) -> int:
        pid = wintypes.DWORD()
        user.GetWindowThreadProcessId(wintypes.HWND(window), ctypes.byref(pid))
        return int(pid.value)

    def hidden(window) -> bool:
        """Kept by Windows as "visible" though nobody sees it."""
        value = wintypes.DWORD()
        ctypes.WinDLL("dwmapi").DwmGetWindowAttribute(
            wintypes.HWND(window), 14, ctypes.byref(value), 4
        )
        return bool(value.value)

    front = user.GetForegroundWindow()
    if front and owner(front) not in ours:
        return int(front), owner(front)
    window = user.GetTopWindow(None)
    while window:
        # A title and no "tool window" style: what Alt+Tab would show.
        style = user.GetWindowLongW(wintypes.HWND(window), -20)
        if (
            user.IsWindowVisible(wintypes.HWND(window))
            and not user.IsIconic(wintypes.HWND(window))
            and user.GetWindowTextLengthW(wintypes.HWND(window))
            and not style & 0x80
            and owner(window) not in ours
            and not hidden(window)
        ):
            return int(window), owner(window)
        window = user.GetWindow(window, 2)
    return 0, 0


def program() -> str:
    """The program that the keyboard is meant for; "" when unknown."""
    try:
        if sys.platform == "win32":
            return name_of(behind_us()[1])
        from core import appidentity

        name = appidentity.foreground_application()
        return "" if name.casefold() in appidentity.own_exes() else name
    except Exception as exc:  # noqa: BLE001 - unknown is an answer
        print(f"[Target] {type(exc).__name__}: {exc}")
        return ""


def program_at(x: int, y: int) -> str:
    """The program whose window is at this point; "" when unknown or ours."""
    from core import appidentity, screenview

    pid = screenview.window_pid_at(x, y)
    try:
        return "" if pid in appidentity.interface_pids() else name_of(pid)
    except Exception as exc:  # noqa: BLE001
        print(f"[Target] {type(exc).__name__}: {exc}")
        return ""


def pointer() -> tuple[int, int]:
    import pyautogui

    x, y = pyautogui.position()
    return int(x), int(y)


def step_aside() -> str:
    """Before typing: give the keyboard to the window behind ours when we have
    it. Returns why nothing may be typed, "" when it may."""
    if sys.platform != "win32":
        return ""
    import ctypes
    import time
    from ctypes import wintypes

    from core import appidentity

    user = ctypes.WinDLL("user32")
    user.GetForegroundWindow.restype = wintypes.HWND

    def ours() -> bool:
        pid = wintypes.DWORD()
        front = user.GetForegroundWindow()
        user.GetWindowThreadProcessId(wintypes.HWND(front), ctypes.byref(pid))
        return pid.value in appidentity.interface_pids()

    if not ours():
        return ""
    window, _pid = behind_us()
    if window:
        user.SetForegroundWindow(wintypes.HWND(window))
        for _ in range(20):
            if not ours():
                return ""
            time.sleep(0.02)
    return "JARVIS itself is in front. Open the program that is meant first."


def can_be_drawn_over() -> bool:
    """Whether the window of JARVIS has a layer that lets every click through."""
    return sys.platform == "win32"
