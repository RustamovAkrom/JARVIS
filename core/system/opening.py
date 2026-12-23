"""Opening a file, folder or address with the program the system uses for it."""

import os
import subprocess
import sys
from pathlib import Path

_QUIET = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}


def open_target(target: str | Path) -> None:
    """Hand a path or an address to the system. No shell is involved.

    Raises when the system refuses it. Returning means only that the request was
    accepted: no system reports whether a window really appeared.
    """
    text = str(target)
    if not text or text.startswith("-"):
        raise ValueError("not a file or an address")  # it would be read as an option
    if sys.platform == "win32":
        os.startfile(text)
    elif sys.platform == "darwin":
        subprocess.run(["open", text], check=True, timeout=10, **_QUIET)
    else:
        subprocess.Popen(["xdg-open", text], **_QUIET)


def show_in_folder(path: str | Path) -> None:
    """Open the folder of a file, with the file selected where that is possible."""
    path = Path(path)
    if not path.is_file():
        open_target(path)
    elif sys.platform == "win32":
        # One string: Explorer does not accept the usual quoting of a list.
        subprocess.Popen(f'explorer /select,"{path}"')
    elif sys.platform == "darwin":
        subprocess.run(["open", "-R", str(path)], check=True, timeout=10, **_QUIET)
    else:
        open_target(path.parent)
