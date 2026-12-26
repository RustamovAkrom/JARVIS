"""What a packaged jarvis-core.exe does that a Python would do from source."""

from __future__ import annotations

import runpy
import subprocess
import sys
from pathlib import Path


def open_window() -> bool:
    """Start the new window where the program has one. `classic` avoids it."""
    if not getattr(sys, "frozen", False):
        return False
    from core.runtime_paths import PATHS
    from core.system import window_program

    program = window_program.find(PATHS.app_root)
    if program is None:
        return False
    subprocess.Popen([str(program)], cwd=str(program.parent), close_fds=True)
    return True


def run_script(arguments: list[str]) -> bool:
    """Scheduled jobs call `<this program> <script.py> …`, which only a Python
    understands. Two kinds of scripts are ours: reminders, found by name since
    the data may have moved, and plugins that came with the program."""
    if not getattr(sys, "frozen", False) or not arguments:
        return False
    asked = Path(arguments[0])
    if asked.suffix.casefold() != ".py":
        return False
    from core.runtime_paths import PATHS

    for folder in (PATHS.databases_dir / "reminders", PATHS.resource_root / "plugins"):
        script = folder / asked.name
        if asked.parent.name == folder.name and script.is_file():
            sys.argv = [str(script), *arguments[1:]]
            runpy.run_path(str(script), run_name="__main__")
            return True
    return False
