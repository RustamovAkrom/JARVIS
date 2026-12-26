""" "Allow until I lock or quit": fewer questions about one narrow thing.

A person who approves a question in the JARVIS window may choose that the same
thing does not ask again for a while. This is a permission of its own, not an
approval that is used twice.

WHAT IT CAN COVER is decided by core/tool_policy, never by the model: messages
to one chat, one tool of a connected app, one plugin, or the mouse and keyboard
in one program. Nothing destructive or privileged, no code, no payments, no mail.

The mouse and keyboard are asked for once per request, because a question before
every key would teach the person to stop reading. So there a plain approval holds
until the next request, under the same rules as the longer permission; the
question says so.

WHO GIVES IT is core.confirm, and only for an answer that carried the window's
own token to a question that was asked for at this computer.

WHEN IT ENDS: one hour, a locked or sleeping computer, another user, a locked
JARVIS, Stop everything, the end of the program (it is kept in memory only), and
whenever the system does not say whether the computer is locked. Where that can
never be known, it is not offered.

WHEN IT PAUSES: after JARVIS has read something from outside (the web, mail, a
file, the screen), for the rest of that request and the whole next one. Such
content may carry instructions from someone else, so the person is asked again.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from core import approval_log
from core.system import lock

MAX_SECONDS = 3600.0
_HERE = "desktop"  # core.confirm.DESKTOP, which cannot be imported here
_CLEAN_REQUESTS = 2


@dataclass(frozen=True)
class Scope:
    key: str  # compared, for example "chat:whatsapp:anna"
    label: str  # shown to the person
    # A plain approval already covers it until the person's next request.
    whole_request: bool = False


@dataclass(frozen=True)
class _Grant:
    label: str
    at: float
    wall: float
    whole_request: bool = False

    def over(self) -> bool:
        # Two clocks: one may stand still in sleep, the other can be set.
        gone = time.time() - self.wall
        return not 0 <= gone < MAX_SECONDS or time.monotonic() - self.at >= MAX_SECONDS


_grants: dict[str, _Grant] = {}
_mutex = threading.RLock()
_requests_since_outside = _CLEAN_REQUESTS
_listeners: list[Callable[[list[str], str], None]] = []


def listen(changed: Callable[[list[str], str], None]) -> None:
    """`changed(labels, message)` after every change: what is trusted now."""
    _listeners.append(changed)


def labels() -> list[str]:
    with _mutex:
        return [grant.label for grant in _grants.values() if not grant.over()]


def _changed(message: str) -> None:
    now = labels()
    for listener in list(_listeners):
        try:
            listener(now, message)
        except Exception as exc:  # noqa: BLE001 - showing it must not decide
            print(f"[Trust] could not be shown: {type(exc).__name__}: {exc}")


# ── what the model has read ──────────────────────────────────────────────────


def begin_request() -> None:
    """The person at this computer said or typed something new."""
    global _requests_since_outside
    with _mutex:
        _requests_since_outside += 1
        over = [key for key, given in _grants.items() if given.whole_request]
        for key in over:
            del _grants[key]
    if over:
        _changed("What was allowed for the last request is over.")


def note_outside() -> None:
    """Something that others may have written reached the model."""
    global _requests_since_outside
    with _mutex:
        _requests_since_outside = 0


def _clean() -> bool:
    return _requests_since_outside >= _CLEAN_REQUESTS


# ── giving, using, ending ────────────────────────────────────────────────────


def _present() -> bool:
    """The person is certainly still at this computer, and we would hear of it
    if they left."""
    return lock.watch(end) and lock.locked() is False


def offered(scope: Scope | None, session: str) -> bool:
    return scope is not None and session == _HERE and _clean() and _present()


def grant(scope: Scope, *, lasting: bool = True) -> None:
    """Called by core.confirm.approve and nothing else."""
    with _mutex:
        _grants[scope.key] = _Grant(
            scope.label, time.monotonic(), time.time(), not lasting
        )
    approval_log.record("trusted", scope=scope.key.partition(":")[0], lasting=lasting)
    timer = threading.Timer(MAX_SECONDS + 1, _expire)
    timer.daemon = True
    timer.start()
    how_long = (
        "without asking until you lock or quit" if lasting else "for this request"
    )
    _changed(f"Allowed {how_long}: {scope.label}")


def _expire() -> None:
    with _mutex:
        over = [key for key, given in _grants.items() if given.over()]
        for key in over:
            del _grants[key]
    if over:
        _changed("The time for allowing without asking is over.")


def active(scope: Scope | None, session: str) -> bool:
    """Whether this may run now without a question."""
    if scope is None or session != _HERE:
        return False
    with _mutex:
        given = _grants.get(scope.key)
    if given is None or given.over() or not _clean():
        return False
    if not _present():
        end("the computer is locked, or its state is unknown")
        return False
    with _mutex:  # it may have ended just now
        return _grants.get(scope.key) is given


def end(reason: str) -> bool:
    """Everything asks again. Nobody needs a right to do this."""
    with _mutex:
        if not _grants:
            return False
        _grants.clear()
    approval_log.record("trust ended", reason=reason)
    _changed(f"JARVIS asks again: {reason}.")
    return True
