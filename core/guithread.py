"""Qt inside the core, started only when something wants to draw with it.

The new window draws in a process of its own. Some plugins and the video player
still draw with Qt themselves. The core keeps its main thread free for them:
`serve` waits there, and the first `app` call starts Qt on it. A core that never
draws never starts Qt, and one without Qt installed gets None here.
"""

from __future__ import annotations

import threading
from typing import Any

_wanted = threading.Event()  # somebody wants to draw, or it is the end
_ready = threading.Event()  # Qt runs, or never will
_over = threading.Event()
_serving = False


def _running() -> Any:
    try:
        from core.qt.QtWidgets import QApplication
    except ImportError:
        return None
    return QApplication.instance()


def app(timeout: float = 20.0) -> Any:
    """The running QApplication, started if need be. None when there is none."""
    known = _running()
    if known is not None or not _serving or _over.is_set():
        return known
    _wanted.set()
    _ready.wait(timeout)
    return _running()


def serve() -> None:
    """Give this thread, the main one, to Qt. Returns after `end`."""
    global _serving
    _serving = True
    _wanted.wait()
    if _over.is_set():
        return
    try:
        from core.qt.QtCore import QTimer
        from core.qt.QtWidgets import QApplication

        qt = QApplication(["JARVIS"])
        qt.setApplicationName("JARVIS")
        # Closing the last picture must not end the assistant.
        qt.setQuitOnLastWindowClosed(False)
    except Exception as exc:
        print(f"[Display] Qt could not start: {type(exc).__name__}: {exc}")
        _ready.set()
        _over.wait()
        return

    def look() -> None:
        _ready.set()
        if _over.is_set():
            qt.quit()

    watch = QTimer()
    watch.timeout.connect(look)
    watch.start(100)
    QTimer.singleShot(0, look)
    qt.exec()


def end() -> None:
    """The core is done. Safe from any thread."""
    _over.set()
    _wanted.set()
