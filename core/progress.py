"""What a long task is doing right now, told to whoever talks with the person.

A task on its own thread reports here; the conversation decides what it can do
with that. Nobody listening is fine: then it is not said.
"""

from __future__ import annotations

from typing import Callable, Optional

_listener: Optional[Callable[[str, str, bool], None]] = None


def listen(listener: Optional[Callable[[str, str, bool], None]]) -> None:
    global _listener
    _listener = listener


def tell(task: str, doing: str, *, aloud: bool = True) -> None:
    """`aloud`: False when the task says its steps itself. Never raises."""
    listener = _listener
    if listener is None or not doing.strip():
        return
    try:
        listener(task, " ".join(doing.split()), aloud)
    except Exception as exc:
        print(f"[Progress] {type(exc).__name__}: {exc}")
