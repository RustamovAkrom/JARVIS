"""Where the new window's own program is, for those who start JARVIS."""

from __future__ import annotations

import os
from pathlib import Path

_NAME = "jarvis-desktop.exe" if os.name == "nt" else "jarvis-desktop"


def find(root: Path) -> Path | None:
    """The built program of this copy of JARVIS, or None when there is none and
    the previous window has to be opened."""
    for place in (root, root / "desktop/target/release"):
        if (program := place / _NAME).is_file():
            return program
    return None


def is_running(root: Path) -> bool:
    """Also while it is hidden beside the clock."""
    import psutil

    if (program := find(root)) is None:
        return False
    ours = os.path.normcase(str(program.resolve()))
    for process in psutil.process_iter(["name"]):
        try:
            if (process.info.get("name") or "").casefold() != _NAME:
                continue
            if os.path.normcase(process.exe()) == ours:
                return True
        except psutil.Error:
            continue
    return False
