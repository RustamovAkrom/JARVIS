"""Visual lessons: JARVIS explains something step by step, with pictures
from the internet, a few drawings of its own and its voice (ADR-023, ADR-035).

One lesson at a time. The interface draws `View`s; everything is decided here.
"""

from __future__ import annotations

import threading
from typing import Any

from core.lessons import pictures, writer
from core.lessons.model import View
from core.lessons.player import CONTROLS, Control, Player, Voice

_lock = threading.Lock()
_voice: Voice | None = None
_open: Player | None = None
_screen: Any = None
_round = 0  # a lesson that is still being written is given up when it changes


def use_voice(voice: Voice | None) -> None:
    global _voice
    _voice = voice


def can_show(interface: Any) -> bool:
    return callable(getattr(interface, "show_lesson", None))


def start(interface: Any, topic: str, language: str, steps: int = 6) -> bool:
    """Prepares the lesson on a thread of its own and plays it. False when the
    window is not there."""
    global _screen, _round
    close()
    if _voice is None or not interface.show_lesson(View(topic, "preparing")):
        return False
    with _lock:
        _round += 1
        _screen, mine = interface, _round
    threading.Thread(
        target=_prepare,
        args=(mine, topic, language, steps),
        name="lesson-writer",
        daemon=True,
    ).start()
    return True


def _prepare(mine: int, topic: str, language: str, steps: int) -> None:
    global _open
    try:
        written = writer.write(topic, language, steps)
    except Exception as exc:  # noqa: BLE001 - whatever it was, the person is told
        print(f"[Lesson] not written: {type(exc).__name__}: {exc}")
        if mine != _round:
            return
        screen, voice = _screen, _voice
        close()
        if screen is not None:
            screen.write_log("ERR: The lesson could not be prepared.")
        if voice is not None:
            voice.say(
                "The visual lesson could not be prepared. You can ask me again.",
                language,
                lambda: _open is None,
            )
        return
    with _lock:
        if mine != _round or _voice is None:
            return
        _open = Player(
            written, _screen.show_lesson, _voice, pictures.find, writer.retell
        )
        _open.start()


def open_lesson() -> Player | None:
    return _open


def is_playing() -> bool:
    lesson = _open
    return lesson is not None and lesson.playing == "playing"


def control(what: Control) -> bool:
    lesson = _open
    if lesson is None or what not in CONTROLS:
        return False
    lesson.control(what)
    return True


def go(number: int) -> bool:
    lesson = _open
    return lesson is not None and lesson.go(number)


def question() -> None:
    """The person wrote something: the lesson waits for the answer."""
    if _open is not None:
        _open.control("pause")


def close() -> bool:
    """Also gives up one that is still being written."""
    global _open, _screen, _round
    with _lock:
        lesson, screen = _open, _screen
        _open = _screen = None
        _round += 1
    if lesson is not None:
        lesson.close()
    if screen is not None:
        screen.hide_lesson()
    return screen is not None
