"""The way from the core to the window it draws itself, see gui.stage.

No Qt here: a core without it must start, and gets a RuntimeError when it is
asked to show something.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from gui.stage import Stage


class Door:
    """The way to the stage from any thread. Made on the first use, so an
    interface that shows nothing here costs nothing."""

    # What plugins look for on the window of the interface.
    _KNOWN = {
        "_hud_cam_stack",
        "_cam_stream_sig",
        "_cam_frame_sig",
        "_cam_stop",
        "_cam_preview_dismissed",
        "screen",
    }

    def __init__(self, sound: Callable[[bool], None], tell: Callable[[str], None]):
        self._sound, self._tell = sound, tell
        self._stage: Stage | None = None

    def __getattr__(self, name: str) -> Any:
        if name not in Door._KNOWN:
            raise AttributeError(name)
        try:
            return self.run(lambda stage: getattr(stage, name))
        except RuntimeError as exc:
            raise AttributeError(name) from exc

    @property
    def opened(self) -> bool:
        return self._stage is not None

    def run(self, job: Callable[[Stage], Any], timeout: float = 20.0) -> Any:
        """`job(stage)` on Qt's thread. RuntimeError when nothing can be shown."""
        from core import guithread

        qt = guithread.app(timeout)
        if qt is None:
            raise RuntimeError("there is no display for this")

        def work() -> Any:
            if self._stage is None:
                from gui.stage import Stage

                self._stage = Stage(self._sound, self._tell)
            return job(self._stage)

        return _on(qt, work, timeout)


def _on(qt: Any, work: Callable[[], Any], timeout: float) -> Any:
    from core.qt.QtCore import QObject, Qt, QThread, Signal, Slot

    if QThread.currentThread() is qt.thread():
        return work()

    class Call(QObject):
        asked = Signal()

        @Slot()
        def answer(self) -> None:
            try:
                result.append(work())
            except Exception as exc:
                failed.append(exc)
            finally:
                done.set()

    result: list[Any] = []
    failed: list[Exception] = []
    done = threading.Event()
    call = Call()
    call.moveToThread(qt.thread())
    call.asked.connect(call.answer, Qt.ConnectionType.QueuedConnection)
    call.asked.emit()
    if not done.wait(timeout):
        raise RuntimeError("the display did not answer")
    if failed:
        raise RuntimeError(f"{type(failed[0]).__name__}: {failed[0]}")
    return result[0]
