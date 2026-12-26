"""Which of the three systems this is, in the words of the settings."""

from __future__ import annotations

import sys


def this_system() -> str:
    if sys.platform == "win32":
        return "windows"
    return "mac" if sys.platform == "darwin" else "linux"


def system_and_version() -> str:
    """For people, for example "Windows 11"."""
    import platform

    if sys.platform == "darwin":
        return f"macOS {platform.mac_ver()[0]}"
    return f"{platform.system()} {platform.release()}"
