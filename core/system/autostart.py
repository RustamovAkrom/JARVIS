"""Whether JARVIS starts when the person signs in, and with which program.

There is one entry, whichever window writes it, so JARVIS never starts twice.
"""

from __future__ import annotations

import plistlib
import subprocess
import sys
from pathlib import Path

_NAME = "JARVIS_AI"
_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_PLIST = Path("Library/LaunchAgents/com.jarvis.assistant.plist")
_DESKTOP = Path(".config/autostart/jarvis.desktop")


def _file() -> Path:
    return Path.home() / (_PLIST if sys.platform == "darwin" else _DESKTOP)


def entry() -> str:
    """What is started, as the system has it written down; "" for nothing."""
    if sys.platform == "win32":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _KEY) as key:
                return str(winreg.QueryValueEx(key, _NAME)[0])
        except OSError:
            return ""
    try:
        return _file().read_text("utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def written(command: list[str], name: str = "JARVIS") -> str:
    """How the system writes this command down."""
    if sys.platform == "win32":
        # Always in quotes: a path with a space is otherwise read as two parts.
        return " ".join(f'"{part}"' for part in command)
    if sys.platform == "darwin":
        entry = {
            "Label": "com.jarvis.assistant",
            "ProgramArguments": command,
            "RunAtLoad": True,
        }
        return plistlib.dumps(entry).decode("utf-8")
    return (
        f"[Desktop Entry]\nName={name}\nExec={subprocess.list2cmdline(command)}\n"
        "Type=Application\nTerminal=false\nX-GNOME-Autostart-enabled=true\n"
    )


def turn_on(command: list[str], name: str = "JARVIS") -> None:
    if sys.platform == "win32":
        import winreg

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _KEY) as key:
            winreg.SetValueEx(key, _NAME, 0, winreg.REG_SZ, written(command))
        return
    _file().parent.mkdir(parents=True, exist_ok=True)
    _file().write_text(written(command, name), "utf-8")


def turn_off() -> None:
    if sys.platform == "win32":
        import winreg

        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, _KEY, 0, winreg.KEY_SET_VALUE
            ) as key:
                winreg.DeleteValue(key, _NAME)
        except FileNotFoundError:
            pass
        return
    _file().unlink(missing_ok=True)
