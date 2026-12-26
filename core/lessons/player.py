"""Plays a lesson: shows a step, has it spoken, and goes on when the voice ends.

The end of the voice is the only clock, so words and drawing cannot drift
apart. Every control cuts the voice first and then changes the step.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import replace
from typing import Literal, Protocol, get_args

from core.lessons.model import Lesson, Picture, Playing, Retelling, Step, View, Wanted

Said = Literal["said", "stopped", "interrupted", "failed"]
Control = Literal["previous", "next", "pause", "resume", "repeat", "simpler", "deeper"]
CONTROLS: tuple[Control, ...] = get_args(Control)

_PICTURE_WAIT = 10.0
Find = Callable[
    [list[Wanted], Callable[[Wanted, tuple[Picture, ...]], None], Callable[[], bool]],
    None,
]
Retell = Callable[[Lesson, Step, Retelling], Step]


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
        find: Find,
        retell: Retell,
    ) -> None:
        self.lesson = lesson
        self._show = show
        self._voice = voice
        self._find = find
        self._retell = retell
        self._pictures: dict[Wanted, tuple[Picture, ...]] = {}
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

    def _to_see(self) -> tuple[Picture, ...]:
        """The pictures of this step. When none was found for it and it has no
        drawing, one of another step, the nearest before it first."""
        step = self.step
        own = self._pictures.get(step.picture, ()) if step.picture else ()
        if own or step.shapes or self._searching():
            return own
        steps = self.lesson.steps
        for other in (*reversed(steps[: self._at]), *steps[self._at + 1 :]):
            if other.picture and (found := self._pictures.get(other.picture)):
                return tuple(replace(one, marks=()) for one in found)
        return ()

    def _searching(self) -> bool:
        wanted = self.step.picture
        return wanted is not None and wanted not in self._pictures

    def view(self) -> View:
        with self._change:
            step, pictures = self.step, self._to_see()
            return View(
                title=self.lesson.title,
                playing=self._playing,
                number=self._at + 1,
                count=len(self.lesson.steps),
                heading=step.title,
                text=step.say,
                shapes=() if pictures else step.shapes,
                focus=step.focus,
                pictures=pictures,
                points=step.points,
                searching=self._searching(),
                quiz=self.lesson.quiz if self._playing == "finished" else (),
            )

    def control(self, what: Control) -> None:
        with self._change:
            if self._closed:
                return
            if what in ("simpler", "deeper"):
                self._tell_again(what)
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
                if self._playing not in ("playing", "preparing"):
                    return
                playing = "paused"
            elif what == "resume":
                if self._playing == "playing":
                    return
                if self._playing == "finished":
                    self._at = 0
            self._now(playing)

    def go(self, number: int) -> bool:
        """To a step by its number, from 1."""
        with self._change:
            if self._closed or not 0 < number <= len(self.lesson.steps):
                return False
            self._at = number - 1
            self._now("playing")
            return True

    def _now(self, playing: Playing) -> None:
        self._playing = playing
        self._turn += 1
        # Before the new step is spoken, or it would be cut instead.
        self._voice.stop()
        self._draw()
        self._change.notify_all()

    def _tell_again(self, how: Retelling) -> None:
        self._now("preparing")
        turn, step = self._turn, self.step

        def ask() -> None:
            try:
                other = self._retell(self.lesson, step, how)
            except Exception as exc:  # noqa: BLE001 - the lesson goes on without
                print(f"[Lesson] not told again: {type(exc).__name__}")
                other = None
            with self._change:
                if self._closed or self._turn != turn:
                    return  # the person went on meanwhile
                steps = list(self.lesson.steps)
                if other and how == "deeper":
                    self._at += 1
                    steps.insert(self._at, other)
                elif other:
                    steps[self._at] = other
                self.lesson = replace(self.lesson, steps=tuple(steps))
                self._now("playing" if other else "paused")

        threading.Thread(target=ask, name="lesson-again", daemon=True).start()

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
                # The words are about the picture too, so it comes first. Those
                # of the first step are not, and nobody waits in silence.
                self._change.wait_for(
                    lambda turn=turn, step=step: (
                        self._closed
                        or self._turn != turn
                        or self._at == 0
                        or step.picture is None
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
        wanted = [step.picture for step in self.lesson.steps if step.picture]
        self._find(list(dict.fromkeys(wanted)), self._found, lambda: not self._closed)

    def _found(self, wanted: Wanted, pictures: tuple[Picture, ...]) -> None:
        with self._change:
            before = self.view()
            self._pictures[wanted] = pictures
            if self.view() != before:
                self._draw()
            self._change.notify_all()
