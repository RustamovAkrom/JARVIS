"""
core/confirm.py — a confirmation the model cannot forge.

THE PROBLEM WITH THE OLD GATE
    computer_settings guarded shutdown and restart like this:

        confirmed = str(params.get("confirmed", "")).lower()
        if confirmed not in ("yes", "true", "1", "confirm"):
            return "Please confirm by calling again with confirmed=yes."

    `confirmed` is a tool parameter, which means the *model* writes it. Nothing
    stops it from sending confirmed=yes on the first call, and nothing checks
    that a human was ever involved. It is a convention, not a gate — and its
    coverage was two actions, so deleting files and switching off the WiFi the
    assistant is talking over went through with no gate at all.

THE DESIGN HERE
    The confirmation token is issued by the *interface*, never by the model:

      1. An action calls `request(...)` with a callable that does the real work.
      2. This module hands the UI a banner with CONFIRM / CANCEL and returns
         IMMEDIATELY with a sentence for the model to say out loud.
      3. If — and only if — the user presses CONFIRM, the UI calls `resolve()`,
         which runs the stored callable off the Qt thread.

    Nothing blocks. The model keeps talking while the banner is up, so this
    costs no latency at all; in fact it is cheaper than the old gate, which
    burned two tool round trips (reject, then re-call) on every shutdown.

WHO MAY APPROVE
    Every question carries a Risk, set by the code that asks and never by the
    model. What is not stated counts as DESTRUCTIVE.

        LOW, MEDIUM                      this computer, or the remote chat that
                                         asked for the action
        HIGH, DESTRUCTIVE, PRIVILEGED    this computer's own window, nothing else

    `bind()` returns the token that proves an answer came from the window. It is
    made anew each time and given only to the interface. Full Access is not
    consulted here, so it cannot skip or answer a question.

    The window may add "and do not ask again until I lock or quit" where the
    asking code offers it (`trust`). That is a separate permission, core/trust.

WHAT AN APPROVAL IS GOOD FOR
    One run of one question. It is tied to a random id, to the arguments as they
    were when the question was asked, and to the session that asked. Arguments
    that changed since, a used id, another session or a late answer are refused.

    Anyone may CANCEL, from anywhere, at any time: that is always the safe way.

LIMITS
    Plugins shipped with JARVIS run in this process, so this is a rule for what
    they are written to do, not a sandbox against hostile code in them.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from enum import IntEnum
from contextlib import contextmanager
from typing import Any, Callable, Iterator, Optional

from core import approval_log, trust
from core.i18n import t

_trust = trust  # request() has an argument of that name

# A pending confirmation is abandoned after this long. Chosen to outlast a
# normal "hang on, let me look at the screen" pause without leaving a live
# shutdown button sitting on the HUD for the rest of the day.
TIMEOUT_SECONDS = 90.0
# Wrong ids from a remote chat before the question stops listening to it.
MAX_REMOTE_MISSES = 5
DESKTOP = "desktop"


class Risk(IntEnum):
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    DESTRUCTIVE = 4
    PRIVILEGED = 5


# The highest risk anything but the desktop window may approve.
REMOTE_LIMIT = Risk.MEDIUM
# The highest risk that may stop asking for a while (core/trust).
TRUST_LIMIT = Risk.HIGH


class LocalApprover:
    """Proof that an answer came from the desktop window. See bind()."""

    __slots__ = ()


@dataclass(frozen=True)
class RemoteApprover:
    """An answer from elsewhere, named by its session ("telegram:<chat>")."""

    session: str


class GestureApprover:
    """A thumb shown to this computer's camera: a person is there, but it is not
    the window, so it answers only what a remote chat could."""

    __slots__ = ()


@dataclass(frozen=True)
class Answer:
    ok: bool
    message: str = ""


@dataclass
class _Pending:
    key: str
    title: str
    detail: str
    run: Callable[[], str]
    at: float
    on_cancel: Optional[Callable[[], None]] = None
    risk: Risk = Risk.DESTRUCTIVE
    session: str = DESKTOP
    action: str = ""
    args: Any = None  # the caller's own object, compared with `digest` later
    digest: str = ""
    privilege: str = ""
    report: Optional[Callable[[str], None]] = None
    trust: Optional[trust.Scope] = None
    covers_request: bool = False  # and the question said so
    told: bool = False  # the caller tells the conversation what came of it
    wall: float = field(default_factory=time.time)
    misses: int = 0
    id: str = field(default_factory=lambda: secrets.token_hex(4).upper())

    def expired(self) -> bool:
        # Two clocks: one does not count sleep on every system, the other can
        # be set back. Either of them running out is enough.
        return (
            time.monotonic() - self.at > TIMEOUT_SECONDS
            or time.time() - self.wall > TIMEOUT_SECONDS
        )


_pending: Optional[_Pending] = None
_lock = threading.Lock()

# Set once at startup by main.py. Signature: (title, detail, id) -> None for
# show, and () -> None for hide. Both are marshalled onto the Qt thread by the UI.
_show_cb: Optional[Callable[[str, str, str], None]] = None
_hide_cb: Optional[Callable[[], None]] = None
_log_cb: Optional[Callable[[str], None]] = None
_tell_cb: Optional[Callable[[str, str], None]] = None
_local: Optional[LocalApprover] = None
_session_probe: Optional[Callable[[], str]] = None
# The remote session whose request came last; "" once somebody is heard here.
_served = ""
_handing_over = threading.local()


def bind(show, hide, log=None, tell=None) -> LocalApprover:
    """Wire this module to the HUD. Called once from main.py at startup.
    `tell(action, result)` brings what came of a "yes" to the conversation,
    which has only heard that somebody was asked.

    Returns the token the window answers with; an older one stops working."""
    global _show_cb, _hide_cb, _log_cb, _tell_cb, _local
    _show_cb, _hide_cb, _log_cb, _tell_cb = show, hide, log, tell
    _local = LocalApprover()
    return _local


def bind_session_probe(probe: Optional[Callable[[], str]]) -> None:
    """`probe()` names the remote session being served right now, or ''."""
    global _session_probe
    _session_probe = probe


def serve(session: str) -> None:
    """A request has come from a phone. It stays the phone's however long the
    work takes, until somebody says or types something at this computer."""
    global _served
    _served = session


@contextmanager
def remote(session: str) -> Iterator[None]:
    """The same while a request is handed over in this thread by the way that
    the person at the computer uses as well."""
    serve(session)
    _handing_over.now = True
    try:
        yield
    finally:
        _handing_over.now = False


def asked_here() -> None:
    """Something was said or typed. Nothing changes while a phone's request is
    being handed over."""
    if not getattr(_handing_over, "now", False):
        serve("")


def current_session() -> str:
    """The session a question asked now belongs to; the desktop when unsure,
    which is the one that no remote chat can answer for."""
    try:
        return (_session_probe() if _session_probe else "") or _served or DESKTOP
    except Exception:
        return _served or DESKTOP


def clip(text: object, limit: int = 4000) -> str:
    """Text for a question, saying so when some of it is not shown."""
    value = str(text or "").strip()
    if len(value) <= limit:
        return value
    return f"{value[:limit]}… ({len(value) - limit} more characters not shown)"


def digest(action: str, args: Any, session: str) -> str:
    """Identity of one exact call, independent of key order."""
    body = json.dumps(
        [action, args, session], sort_keys=True, ensure_ascii=True, default=repr
    )
    return hashlib.sha256(body.encode()).hexdigest()


def _log(msg: str) -> None:
    if _log_cb:
        try:
            from core.security_logging import redact_sensitive_text

            _log_cb(redact_sensitive_text(msg))
        except Exception:
            pass


def _audit(event: str, p: _Pending, **more) -> None:
    approval_log.record(
        event,
        id=p.id,
        action=p.action,
        risk=p.risk.name.lower(),
        session=approval_log.session_label(p.session),
        digest=p.digest[:16],
        arguments=sorted(map(str, p.args))[:40] if isinstance(p.args, dict) else [],
        **more,
    )


def request(
    key: str,
    title: str,
    detail: str,
    run: Callable[[], str],
    on_cancel: Optional[Callable[[], None]] = None,
    *,
    risk: Risk = Risk.DESTRUCTIVE,
    action: str = "",
    args: Any = None,
    session: Optional[str] = None,
    privilege: str = "",
    report: Optional[Callable[[str], None]] = None,
    trust: Optional[trust.Scope] = None,
    told: bool = False,
) -> str:
    """Park an irreversible action behind the on-screen gate.

    `args` is what the approval is tied to: pass the object `run` will use, so
    a change to it before the answer is noticed. `privilege` names a right from
    core/os_privileges the action needs. `report` receives the result instead
    of the activity log and the conversation; `told` says that the caller tells
    the conversation itself. `trust` names what the window may allow for longer; it
    is ignored for a risk above TRUST_LIMIT.

    Returns the sentence the tool should hand back to the model — phrased as an
    instruction so the assistant asks the user out loud in their own language,
    rather than reading an English string verbatim."""
    global _pending

    if _show_cb is None:
        # No interface bound (headless, or a very early call). Refuse rather
        # than silently performing something irreversible.
        return (
            f"I cannot confirm '{title}' right now because the interface is "
            f"not available, so I have not done it."
        )

    session = session or current_session()
    if risk > TRUST_LIMIT or privilege:
        trust = None
    covers_request = bool(
        trust and trust.whole_request and _trust.offered(trust, session)
    )
    if trust and trust.whole_request:
        detail += (
            "\n" + t("This allows {what} until your next request.", what=trust.label)
            if covers_request
            else "\n" + t("This allows only this one step.")
        )
    # For the log only: a caller's key may contain a path or an address.
    action = action or re.split(r"[:\s]", str(key))[0]
    p = _Pending(
        key=key,
        title=title,
        detail=detail,
        run=run,
        at=time.monotonic(),
        on_cancel=on_cancel,
        risk=Risk(risk),
        session=session,
        action=action,
        args=args,
        digest=digest(action, args, session),
        privilege=privilege,
        report=report,
        trust=trust,
        covers_request=covers_request,
        told=told,
    )
    with _lock:
        if _pending is not None and not _pending.expired():
            if (_pending.title, _pending.detail) == (title, detail):
                return (
                    "[CONFIRMATION_PENDING] This very question is still on the "
                    "screen. Do not call the tool again; say in a few words that "
                    "the button is waiting."
                )
            return (
                f"I cannot ask to confirm '{title}' yet: '{_pending.title}' is "
                "still waiting on the screen. Name it to the user in a few words: "
                "they press its button, or say no and you cancel it."
            )
        expired, _pending = _pending, p

    if expired is not None:
        _audit("expired", expired)
        _cancel(expired)

    _audit("requested", p)
    try:
        _show_cb(title, detail, p.id)
    except Exception as e:
        if _take(p.id) is not None:
            _audit("cancelled", p, by="interface error")
            _cancel(p)
        return f"Could not ask for confirmation: {e}. Nothing was done."

    timer = threading.Timer(TIMEOUT_SECONDS + 0.5, _expire, args=(p.id,))
    timer.daemon = True
    timer.start()

    _log(f"SYS: Awaiting confirmation — {title}")
    return (
        f"[CONFIRMATION_PENDING] I have put a confirmation on screen for: {title}. "
        f"Say ONE short sentence in the user's own language telling them you need "
        f"them to confirm it on the HUD before you do it. Do not claim it is done."
    )


def _take(request_id: str) -> Optional[_Pending]:
    """Remove this question and return it; None when it is not the one waiting.
    The only way a question leaves, so it can be answered once."""
    global _pending
    with _lock:
        if _pending is None or _pending.id != request_id:
            return None
        p, _pending = _pending, None
        return p


def _hide() -> None:
    if _hide_cb:
        try:
            _hide_cb()
        except Exception:
            pass


def _cancel(p: _Pending) -> None:
    if p.on_cancel is None:
        return
    try:
        p.on_cancel()
    except Exception as e:
        _log(f"ERR: Confirmation cancellation callback failed — {e}")


def _expire(request_id: str) -> None:
    p = _take(request_id)
    if p is None:
        return
    _hide()
    _audit("expired", p)
    _log(f"SYS: Confirmation expired — {p.title}")
    _cancel(p)


def _refusal(p: _Pending, approver: object) -> str:
    """Why this approver may not approve this question; "" when it may."""
    if isinstance(approver, LocalApprover):
        return "" if approver is _local else "This window is no longer in charge."
    if not isinstance(approver, (RemoteApprover, GestureApprover)):
        return "Only a person can approve this, in the JARVIS window."
    if p.risk > REMOTE_LIMIT:
        return "This can only be approved at the computer, in the JARVIS window."
    if isinstance(approver, GestureApprover):
        return "" if p.session == DESKTOP else "This was asked for from elsewhere."
    if p.session == DESKTOP or approver.session != p.session:
        return "This was not asked for from here, so it cannot be approved from here."
    if p.misses >= MAX_REMOTE_MISSES:
        return "Too many wrong codes. Approve it at the computer."
    return ""


def _can_trust(p: _Pending, approver: object) -> bool:
    return (
        approver is not None
        and approver is _local
        and trust.offered(p.trust, p.session)
    )


def approve(request_id: str, approver: object, *, lasting: bool = False) -> Answer:
    """Run the question with this id, if `approver` may and nothing changed.

    `lasting`: the person also chose not to be asked again for a while. Where
    that is not possible (any more), the approval still counts, once."""
    with _lock:
        p = _pending
        if p is None or p.id != request_id:
            if p is not None and isinstance(approver, RemoteApprover):
                p.misses += 1
            approval_log.record("refused", reason="unknown, used or replaced id")
            return Answer(False, "That request is no longer waiting.")
        reason = _refusal(p, approver)
    who = (
        approver.session
        if isinstance(approver, RemoteApprover)
        else "gesture" if isinstance(approver, GestureApprover) else DESKTOP
    )
    label = approval_log.session_label(who)
    if p.expired():
        _expire(p.id)
        return Answer(False, "That request has expired.")
    if reason:
        # Left waiting: a refused remote answer must not cancel the question.
        _audit("refused", p, by=label, reason=reason)
        return Answer(False, reason)
    if _take(request_id) is None:  # answered on another thread just now
        return Answer(False, "That request is no longer waiting.")

    _hide()
    if digest(p.action, p.args, p.session) != p.digest:
        problem = "The action changed after it was shown, so it was not performed."
    else:
        from core import os_privileges

        problem = os_privileges.missing(p.privilege)
    if problem:
        _audit("rejected", p, by=label, reason=problem)
        _log(f"ERR: {p.title} — {problem}")
        _cancel(p)
        return Answer(False, problem)
    _audit("approved", p, by=label)
    if (lasting or p.covers_request) and _can_trust(p, approver):
        trust.grant(p.trust, lasting=lasting)

    def _worker():
        try:
            result = p.run() or "Done."
            _audit("finished", p)
            if p.report is not None:
                p.report(result)
            else:
                _log(f"SYS: Confirmed — {p.title}. {result}")
                _tell(p, result)
        except Exception as e:
            _audit("failed", p, error=type(e).__name__)
            _log(f"ERR: {p.title} failed — {e}")
            _tell(p, f"It failed: {type(e).__name__}")

    threading.Thread(target=_worker, daemon=True, name=f"confirm-{p.key}").start()
    return Answer(True)


def _tell(p: _Pending, result: str) -> None:
    if _tell_cb is None or p.told or p.report is not None or p.session != DESKTOP:
        return
    try:
        _tell_cb(p.action, str(result))
    except Exception as exc:  # noqa: BLE001 - it is done, telling it must not matter
        print(f"[Confirm] could not be told: {type(exc).__name__}")


def cancel(
    request_id: str = "", *, key: str = "", by: str = DESKTOP, reason: str = ""
) -> bool:
    """Withdraw the waiting question at once. Nobody needs a right to do this.
    With an id or a key, only that question is withdrawn."""
    with _lock:
        p = _pending
        if p is None or (request_id and p.id != request_id) or (key and p.key != key):
            return False
    if _take(p.id) is None:
        return False
    _hide()
    _audit("cancelled", p, by=approval_log.session_label(by), reason=reason)
    _log(f"SYS: Cancelled — {p.title}")
    _cancel(p)
    return True


def resolve(
    accepted: bool,
    key: Optional[str] = None,
    *,
    request_id: str = "",
    approver: object = None,
    lasting: bool = False,
) -> Answer:
    """Answer the waiting question: the window's buttons, or a cancellation.

    An acceptance needs the id that was shown and the window's token. Without
    them it is refused and the question keeps waiting."""
    if not accepted:
        return Answer(cancel(request_id, key=key or ""))
    return approve(request_id, approver, lasting=lasting)


def _waiting() -> Optional[_Pending]:
    with _lock:
        return None if _pending is None or _pending.expired() else _pending


def pending_title() -> str:
    """Return the current confirmation title, or an empty string."""
    p = _waiting()
    return p.title if p else ""


def pending_since() -> Optional[float]:
    """Return the monotonic timestamp at which the current confirmation appeared."""
    p = _waiting()
    return p.at if p else None


def pending_for(approver: object) -> Optional[dict]:
    """The waiting question as this approver may see it.

    The id and the full details are given only to someone who may approve."""
    p = _waiting()
    if p is None:
        return None
    reason = _refusal(p, approver)
    shown = {"title": p.title, "risk": p.risk.name.lower(), "reason": reason}
    if not reason:
        shown.update(id=p.id, detail=p.detail)
        if _can_trust(p, approver):
            shown["trust"] = p.trust.label
    return shown
