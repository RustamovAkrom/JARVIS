"""Starting and stopping other programs."""

import os
import signal
import subprocess

# Extra arguments for subprocess: no console window flashes up on Windows.
HIDDEN: dict = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}


def command(args: list[str], timeout: float = 10) -> str:
    """Run a system program and return what it printed.

    Raises RuntimeError when it is missing, refuses or does not answer, so that
    a failure cannot be reported to the person as done.
    """
    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            **HIDDEN,
        )
    except FileNotFoundError:
        raise RuntimeError(f"{args[0]} is not installed") from None
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"{args[0]} did not answer") from None
    if result.returncode:
        lines = (result.stderr or result.stdout or "").strip().splitlines()
        raise RuntimeError(lines[0] if lines else f"{args[0]} refused the request")
    return result.stdout or ""


def kill_tree(pid: int, *, group: bool = False) -> str:
    """Stop a program at once. Returns what the system said, empty if nothing.

    On Windows everything it started stops too. Elsewhere that needs `group`,
    which is only right for a program started in a session of its own.
    """
    if os.name == "nt":
        result = subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return result.stderr.strip()
    if group:
        os.killpg(pid, signal.SIGKILL)
    else:
        os.kill(pid, signal.SIGKILL)
    return ""
