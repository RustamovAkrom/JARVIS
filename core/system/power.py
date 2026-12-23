"""Locking, turning off the screen, restarting and shutting down.

Whether any of this is allowed is decided before, by the tool policy. Every
function raises when the system refuses.
"""

import sys

from core.system.process import command

DELAY = 10  # seconds the person has to stop a shutdown on Windows


def lock_screen() -> None:
    if sys.platform == "win32":
        import ctypes

        if not ctypes.windll.user32.LockWorkStation():
            raise RuntimeError("Windows refused to lock the screen")
    elif sys.platform == "darwin":
        command(["pmset", "displaysleepnow"])
    else:
        _first_that_works(
            ["gnome-screensaver-command", "-l"],
            ["xdg-screensaver", "lock"],
            # Last: it reports success even when no program obeys it.
            ["loginctl", "lock-session"],
        )


def screen_off() -> None:
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.SendMessageW(0xFFFF, 0x0112, 0xF170, 2)
    elif sys.platform == "darwin":
        command(["pmset", "displaysleepnow"])
    else:
        command(["xset", "dpms", "force", "off"])


def restart() -> None:
    if sys.platform == "win32":
        command(["shutdown", "/r", "/t", str(DELAY)])
    elif sys.platform == "darwin":
        command(["osascript", "-e", 'tell application "System Events" to restart'], 30)
    else:
        command(["systemctl", "reboot"], 30)


def shut_down() -> None:
    if sys.platform == "win32":
        command(["shutdown", "/s", "/t", str(DELAY)])
    elif sys.platform == "darwin":
        command(
            ["osascript", "-e", 'tell application "System Events" to shut down'], 30
        )
    else:
        command(["systemctl", "poweroff"], 30)


def _first_that_works(*commands: list[str]) -> None:
    problems = []
    for args in commands:
        try:
            command(args)
            return
        except RuntimeError as error:
            problems.append(str(error))
    raise RuntimeError("; ".join(problems))
