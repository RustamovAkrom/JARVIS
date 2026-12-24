"""Has a step read aloud in the running conversation and waits until it was
heard. There is no second voice: JARVIS himself reads, so the person can ask
about it and he knows what was said."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Protocol

from core.lessons.player import Said

_READ = (
    "[Visual lesson: read this aloud to the user in {language}, word for word, as "
    "a calm teacher. Add nothing before or after it and call no tools. If the user "
    "asks something afterwards, the lesson waits: answer, then ask whether to go "
    "on; to go on call explain_visually with action='continue'.]\n{text}"
)
_LOOK = 0.05
# The microphone is closed while JARVIS speaks, so between two steps there is
# time to say something.
_LISTEN = 1.6
_CALM = 25.0  # for an answer that is still being given
_ANSWER = 25.0  # until the first sound
_LONGEST = 150.0
_SILENT = 2.0  # answered, and still no sound
_READING = 14.0  # letters a second, for somebody who reads instead


class Conversation(Protocol):
    """What of the conversation this needs; main.py provides it."""

    @property
    def speaking(self) -> bool: ...
    @property
    def answering(self) -> bool:
        """An answer is due, being given, or still being heard."""

    @property
    def last_user_speech(self) -> float: ...
    @property
    def cuts(self) -> int:
        """How often an answer was cut off."""

    def read_aloud(self, text: str) -> bool: ...
    def interrupt(self) -> None: ...


class LiveVoice:
    def __init__(self, live: Conversation) -> None:
        self._live = live
        self._reading = False
        self._spoke = 0.0  # when the last step ended

    def stop(self) -> None:
        if self._reading and self._live.answering:
            self._live.interrupt()

    def _wait(
        self, until: Callable[[], bool], going: Callable[[], bool], longest: float
    ) -> bool | None:
        """None when it is no longer wanted, False when it took too long."""
        end = time.monotonic() + longest
        while going():
            if until():
                return True
            if time.monotonic() > end:
                return False
            time.sleep(_LOOK)
        return None

    def say(self, text: str, language: str, going: Callable[[], bool]) -> Said:
        live, since = self._live, self._spoke
        if since and time.monotonic() - since < _LISTEN:
            # Something said now is a question, unless it is a control.
            asked = self._wait(
                lambda: live.last_user_speech > since or live.answering, going, _LISTEN
            )
            if asked is None:
                return "stopped"
            if asked:
                self._spoke = 0.0
                return "interrupted"
        calm = self._wait(lambda: not live.answering, going, _CALM)
        if not calm:
            return "stopped" if calm is None else "interrupted"
        cuts, asked_at = live.cuts, live.last_user_speech
        self._reading = True
        try:
            if not live.read_aloud(_READ.format(language=language, text=text)):
                return "failed"

            def cut() -> bool:
                return live.cuts != cuts or live.last_user_speech > asked_at

            began = quiet = time.monotonic()

            def sounds_or_is_silent() -> bool:
                nonlocal quiet
                now = time.monotonic()
                if live.answering:
                    quiet = now
                return live.speaking or cut() or now - quiet > _SILENT

            heard = self._wait(sounds_or_is_silent, going, _ANSWER)
            if heard and not live.speaking and not cut():
                # A model without a voice: the words are in the window, so there
                # is time to read them. A sound that comes late still counts.
                left = began + len(text) / _READING - time.monotonic()
                heard = self._wait(lambda: live.speaking or cut(), going, left)
                heard = True if heard is False else heard
            if heard and live.speaking:
                heard = self._wait(lambda: not live.answering or cut(), going, _LONGEST)
            if heard is None:
                return "stopped"
            if not heard:
                return "failed"
            return "interrupted" if cut() else "said"
        finally:
            self._reading = False
            self._spoke = time.monotonic()
