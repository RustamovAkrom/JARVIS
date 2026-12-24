"""Stop everything: one way to end all that JARVIS is doing.

Whatever goes on by itself registers here how it is stopped. The window, the
tray, the shortcut, a typed, spoken or Telegram message all call `everything`.
None of them goes through the model, and nobody needs a right to stop.

A step that is already in the hands of the system (a file being moved, a message
being sent) ends by itself; nothing new begins after it.
"""

from __future__ import annotations

import re
import threading
import unicodedata
from collections.abc import Callable

SHORTCUT = "Ctrl+Alt+F9"

_stoppers: dict[str, Callable[[], object]] = {}
_lock = threading.Lock()

_PHRASES = frozenset(
    {
        "stop everything",
        "stop it all",
        "emergency stop",
        "останови все",
        "остановить все",
        "остановите все",
        "стоп все",
        "прекрати все",
        "аварийная остановка",
        "hammasini toxtat",
        "hammasini toxtating",
        "hamma narsani toxtat",
    }
)
_EXTRA_WORDS = re.compile(r"^(jarvis|джарвис) | (jarvis|джарвис|please|пожалуйста)$")


def register(name: str, stop: Callable[[], object]) -> None:
    """`stop` must return quickly: it asks for an end and does not wait for it."""
    with _lock:
        _stoppers[name] = stop


def everything() -> list[str]:
    """Stop all of it. Returns the names of what could not be stopped."""
    with _lock:
        stoppers = list(_stoppers.items())
    failed = []
    for name, stop in stoppers:
        try:
            stop()
        except Exception as exc:  # noqa: BLE001 - the others must still stop
            print(f"[Stop] {name}: {type(exc).__name__}: {exc}")
            failed.append(name)
    return failed


def asked_for(text: str) -> bool:
    """Whether the whole message is this request, in one of our languages."""
    words = re.sub(r"[‘’ʻʼ'`]", "", str(text or "").casefold())
    words = unicodedata.normalize("NFC", words).replace("ё", "е")
    words = " ".join(re.sub(r"[^\w\s]", " ", words).split())
    words = _EXTRA_WORDS.sub("", _EXTRA_WORDS.sub("", words))
    return words in _PHRASES
