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
# As speech recognition writes it; endings may follow ("Джарвису").
_NAMES = "jarvis|jarviz|djarvis|джарвис|жарвис|ҷарвис"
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


def _plain(text: str) -> str:
    words = re.sub(r"[‘’ʻʼ'`]", "", str(text or "").casefold())
    words = unicodedata.normalize("NFC", words).replace("ё", "е")
    return " ".join(re.sub(r"[^\w\s]", " ", words).split())


def names_jarvis(text: str, name: str = "") -> bool:
    """Whether the words are said to the assistant, by its name."""
    names = "|".join(filter(None, [_NAMES, re.escape(_plain(name))]))
    return re.search(rf"\b({names})", _plain(text)) is not None


def asked_for(text: str) -> bool:
    """Whether the whole message is this request, in one of our languages."""
    words = _plain(text)
    words = _EXTRA_WORDS.sub("", _EXTRA_WORDS.sub("", words))
    return words in _PHRASES
