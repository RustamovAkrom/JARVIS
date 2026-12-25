"""Which of the three systems this is, in the words of the settings."""

from __future__ import annotations

import sys


def this_system() -> str:
    if sys.platform == "win32":
        return "windows"
    return "mac" if sys.platform == "darwin" else "linux"
