"""Who has the mouse: the person comes first.

Between two actions the agent touches nothing, so a cursor that has moved, or a
key that was pressed, is the person. The agent then waits until they have been
still for a moment, and looks at the screen anew.
"""

from __future__ import annotations

import time
from collections.abc import Callable

from core.presence import _SYSTEM, os_idle_seconds

STILL_S = 2.5  # how long nothing is touched before the agent goes on
_MOVED = 12  # pixels; a mouse on a rough table trembles by one or two


def _cursor() -> tuple[int, int] | None:
    try:
        import pyautogui

        at = pyautogui.position()
        return int(at[0]), int(at[1])
    except Exception:  # noqa: BLE001 - no screen, no mouse
        return None


def _idle() -> float | None:
    """Only where asking is instant; elsewhere the mouse alone has to do."""
    return os_idle_seconds() if _SYSTEM == "Windows" else None


class Person:
    def __init__(
        self,
        cursor: Callable = _cursor,
        idle: Callable = _idle,
        clock: Callable = time.monotonic,
        sleep: Callable = time.sleep,
    ) -> None:
        self._cursor, self._idle = cursor, idle
        self._clock, self._sleep = clock, sleep
        self.mark()

    def mark(self) -> None:
        """Whatever was touched until now was the agent, or is known."""
        self._at, self._since = self._cursor(), self._clock()

    def used(self) -> bool:
        """Whether the person has touched the mouse or the keyboard since."""
        now = self._cursor()
        if now and self._at:
            far = max(abs(now[0] - self._at[0]), abs(now[1] - self._at[1]))
            if far:
                return far > _MOVED
        idle = self._idle()
        return idle is not None and self._clock() - idle > self._since + 0.15

    def wait(self, stopped: Callable[[], bool]) -> None:
        """Until they have not touched anything for a moment."""
        self.mark()
        still = self._clock()
        while self._clock() - still < STILL_S and not stopped():
            self._sleep(0.1)
            if self.used():
                still = self._clock()
                self.mark()
