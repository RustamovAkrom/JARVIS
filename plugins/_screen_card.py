"""The small window of a task on the screen: its name, what is being done now,
the step and the time. In the language of the interface, in words of ours: what
the model thinks to itself and what was measured is not for reading.

Only for an interface that draws panels itself (core.panels); the Qt window
keeps the full list of steps.
"""

from __future__ import annotations

import threading
import time

from core import panels
from core.i18n import t
from core.panels import Panel, Row

KEY = "screen_agent"
EVERY = 0.5  # s between two pictures
STAYS = {"done": 6.0, "stopped": 3.0}  # s after the end
STAYS_ELSE = 15.0

DOING = {
    "look": "Looking at the screen",
    "step_aside": "Looking at the screen",
    "think": "Thinking what to do next",
    "click": "Clicking",
    "double_click": "Clicking",
    "right_click": "Clicking",
    "drag": "Dragging",
    "type": "Typing",
    "press": "Pressing keys",
    "scroll": "Scrolling",
    "open": "Opening a program",
    "focus": "Going to another window",
    "wait": "Waiting for the screen",
    "answer": "Waiting for the other side",
    "paused": "Paused",
    "person": "You have the mouse, I am waiting",
    "question": "Waiting for your answer",
    "done": "Done",
    "stopped": "Stopped",
    "you": "This part needs you",
    "failed": "It did not work out",
}


class Card:
    def __init__(self, player, name: str) -> None:
        self._name = " ".join(name.split())
        self._doing, self._step, self._began = "look", 0, time.monotonic()
        self._took: float | None = None
        self._closed = threading.Event()
        # Closed by the person: it stays closed until the next task.
        panels.show(player, self._draw, every=EVERY, ended=self._closed.set)

    def _draw(self) -> Panel:
        took = self._took
        seconds = int(time.monotonic() - self._began if took is None else took)
        return Panel(
            key=KEY,
            title=self._name or t("Task on the screen"),
            subtitle=t(DOING.get(self._doing, "Working")),
            rows=(
                Row(
                    t("Step {number}", number=max(1, self._step)),
                    f"{seconds // 60}:{seconds % 60:02}",
                ),
            ),
        )

    def step(self) -> None:
        self._step += 1

    def now(self, doing: str) -> None:
        if self._took is None:
            self._doing = doing

    def end(self, how: str) -> None:
        self._doing, self._took = how, time.monotonic() - self._began

        def leave() -> None:
            # Not when it is closed already: the next task may have its own.
            if not self._closed.wait(STAYS.get(how, STAYS_ELSE)):
                panels.hide(KEY)

        threading.Thread(target=leave, name="screen-card", daemon=True).start()
