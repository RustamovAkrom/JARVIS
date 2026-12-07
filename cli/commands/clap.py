"""Lifecycle controls shared by JARVIS CLI and Settings."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

from core.runtime_paths import PATHS

_QT_APP = None


def _ensure_qcore_application():
    """Keep a process-wide Qt core application alive for local IPC calls."""
    global _QT_APP

    from PyQt6.QtCore import QCoreApplication

    app = QCoreApplication.instance()
    if app is None:
        app = QCoreApplication(["JARVIS"])
    _QT_APP = app
    return app


def listener_status() -> dict | None:
    _ensure_qcore_application()
    from core.clap_ipc import status

    return status()


def _listener_command() -> list[str]:
    if getattr(sys, "frozen", False):
        return [str(Path(sys.executable).resolve()), "--clap-listener"]

    executable = Path(sys.executable)
    if sys.platform == "win32":
        windowless = executable.with_name("pythonw.exe")
        if windowless.exists():
            executable = windowless
    return [str(executable), str(PATHS.app_root / "main.py"), "--clap-listener"]


def start_listener(*, foreground: bool = False):
    """Detach by default so the listener survives terminal closure."""
    if foreground:
        from cli.commands.clap_listener import run_listener

        return run_listener()

    current = listener_status()
    if current is not None:
        return True, str(current.get("text") or "JARVIS listener is already running.")

    PATHS.logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = PATHS.logs_dir / "clap_listener.log"
    command = _listener_command()
    try:
        with log_path.open("ab", buffering=0) as log_file:
            kwargs = {
                "stdin": subprocess.DEVNULL,
                "stdout": log_file,
                "stderr": subprocess.STDOUT,
                "close_fds": True,
            }
            if os.name == "nt":
                flags = (
                    getattr(subprocess, "DETACHED_PROCESS", 0)
                    | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                    | getattr(subprocess, "CREATE_NO_WINDOW", 0)
                )
                startup = subprocess.STARTUPINFO()
                startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                startup.wShowWindow = subprocess.SW_HIDE
                kwargs["creationflags"] = flags
                kwargs["startupinfo"] = startup
            else:
                kwargs["start_new_session"] = True
            process = subprocess.Popen(command, cwd=str(PATHS.app_root), **kwargs)
    except OSError as exc:
        return False, f"Could not start JARVIS listener: {exc}"

    return True, f"JARVIS listener started in background (PID {process.pid})."


def stop_listener():
    _ensure_qcore_application()
    if listener_status() is None:
        return True, "JARVIS listener is already stopped."

    from core.clap_ipc import ask

    reply = ask("quit", timeout_ms=1600)
    if reply == "ok":
        return True, "JARVIS listener is stopping."
    return False, "JARVIS listener did not respond to the stop request."


def restart_listener():
    stopped, message = stop_listener()
    if not stopped:
        return False, message

    # The listener schedules its Qt shutdown after replying to IPC. Wait for
    # the IPC server and singleton lock to be released before restarting.
    deadline = time.monotonic() + 4.0
    while time.monotonic() < deadline:
        if listener_status() is None:
            return start_listener()
        time.sleep(0.1)

    return (
        False,
        "JARVIS listener did not stop within 4 seconds; restart was cancelled.",
    )


def autostart_enabled() -> bool:
    from cli.commands.clap_listener import Autostart

    Autostart.migrate_legacy()
    return Autostart.enabled()


def set_autostart_enabled(enabled: bool) -> bool:
    from cli.commands.clap_listener import Autostart

    Autostart.set(bool(enabled))
    return Autostart.enabled()
