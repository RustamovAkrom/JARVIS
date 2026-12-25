"""Plays a lesson: shows a step, has it spoken, and goes on when the voice ends.

The end of the voice is the only clock, so words and drawing cannot drift
apart. Every control cuts the voice first and then changes the step.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Literal, Protocol

from core.lessons.model import Lesson, Picture, Playing, Step, View

Said = Literal["said", "stopped", "interrupted", "failed"]
Control = Literal["previous", "next", "pause", "resume", "repeat"]
CONTROLS: tuple[Control, ...] = ("previous", "next", "pause", "resume", "repeat")

_PICTURE_WAIT = 9.0
_MOST_PICTURES = 4


class Voice(Protocol):
    def say(self, text: str, language: str, going: Callable[[], bool]) -> Said:
        """Blocks until it was heard. "stopped" once `going` is false,
        "interrupted" when the person spoke, wrote or stopped it."""

    def stop(self) -> None:
        """Silence, at once, if a lesson is being read."""


class Player:
    def __init__(
        self,
        lesson: Lesson,
        show: Callable[[View], bool],
        voice: Voice,
        find: Callable[[str, str], Picture | None],
    ) -> None:
        self.lesson = lesson
        self._show = show
        self._voice = voice
        self._find = find
        self._pictures: dict[str, Picture | None] = {}
        self._change = threading.Condition(threading.RLock())
        self._at = 0
        self._playing: Playing = "playing"
        self._turn = 0  # grows with every control; an older voice is not heeded
        self._closed = False

    def start(self) -> None:
        for name, job in (("lesson", self._run), ("lesson-pictures", self._collect)):
            threading.Thread(target=job, name=name, daemon=True).start()

    @property
    def step(self) -> Step:
        return self.lesson.steps[self._at]

    @property
    def playing(self) -> Playing:
        return self._playing

    def view(self) -> View:
        with self._change:
            step = self.step
            return View(
                title=self.lesson.title,
                playing=self._playing,
                number=self._at + 1,
                count=len(self.lesson.steps),
                heading=step.title,
                text=step.say,
                shapes=step.shapes,
                focus=step.focus,
                picture=self._pictures.get(step.picture),
            )

    def control(self, what: Control) -> None:
        with self._change:
            if self._closed:
                return
            last = len(self.lesson.steps) - 1
            playing: Playing = "playing"
            if what == "previous":
                self._at = max(0, self._at - 1)
            elif what == "next":
                if self._at == last:
                    playing = "finished"
                self._at = min(last, self._at + 1)
            elif what == "pause":
                if self._playing != "playing":
                    return
                playing = "paused"
            elif what == "resume":
                if self._playing == "playing":
                    return
                if self._playing == "finished":
                    self._at = 0
            self._playing = playing
            self._turn += 1
            # Before the new step is spoken, or it would be cut instead.
            self._voice.stop()
            self._draw()
            self._change.notify_all()

    def close(self) -> None:
        with self._change:
            if self._closed:
                return
            self._closed = True
            self._turn += 1
            self._voice.stop()
            self._change.notify_all()

    def _draw(self) -> None:
        # Under the lock, so that two pictures of it never change places.
        if not self._closed and not self._show(self.view()):
            self._closed = True

    def _run(self) -> None:
        while True:
            with self._change:
                self._change.wait_for(lambda: self._closed or self.playing == "playing")
                if self._closed:
                    return
                turn, step = self._turn, self.step
                self._draw()
                # The words are about the picture too, so it comes first.
                self._change.wait_for(
                    lambda turn=turn, step=step: (
                        self._closed
                        or self._turn != turn
                        or not step.picture
                        or step.picture in self._pictures
                    ),
                    _PICTURE_WAIT,
                )
                if self._closed:
                    return
                if self._turn != turn:
                    continue
            said = self._voice.say(
                step.say, self.lesson.language, lambda turn=turn: self._turn == turn
            )
            with self._change:
                if self._closed:
                    return
                if self._turn != turn or said == "stopped":
                    continue
                if said != "said":
                    self._playing = "paused"
                elif self._at + 1 < len(self.lesson.steps):
                    self._at += 1
                else:
                    self._playing = "finished"
                self._draw()

    def _collect(self) -> None:
        wanted: dict[str, str] = {}
        for step in self.lesson.steps:
            if step.picture:
                wanted.setdefault(step.picture, step.shows)
        for number, (query, shows) in enumerate(wanted.items()):
            if self._closed:
                return
            found = self._find(query, shows) if number < _MOST_PICTURES else None
            with self._change:
                self._pictures[query] = found
                if found and self.step.picture == query:
                    self._draw()
                self._change.notify_all()
