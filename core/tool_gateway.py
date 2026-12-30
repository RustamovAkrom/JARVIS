"""The one door through which a tool runs.

    answer = gateway.authorise(name, args, caller)   a Permit, or an Answer: why not
    result = gateway.execute(permit)                 once, exactly what was allowed

THE ORDER, ALWAYS THE SAME
    1. resolve     the name in a registry the program filled itself
    2. normalise   the arguments: plain data, of the declared types, a private copy
    3. identify    the caller: where the request comes from and for which session
    4. decide      core/tool_policy, or the stricter list of a background agent
    5. confirm     core/confirm, when a person has to agree and has not allowed
                   it for the session (core/trust)
    6. execute     the handler that was resolved
    7. record      logs/tool_calls.jsonl: names, never contents

WHY IT CANNOT BE FORGOTTEN
    The places that finally run something (an action, a plugin, a call to a
    connected app, a mouse click of the screen agent) ask `claim` or `may_act`
    first. Without a permit for exactly this name and these arguments they raise
    `NotAuthorised` or refuse, and the attempt is recorded. New code that calls
    them directly therefore fails at once instead of quietly going round.

LIMITS
    Everything here is one process. This binds the code that is shipped with
    JARVIS and what a model can ask for; it is no sandbox against hostile code
    that already runs inside, such as a malicious plugin the user installed and
    approved.
"""

from __future__ import annotations

import json
import math
import re
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from core import approval_log, confirm, trust
from core.tool_policy import ALLOW, ASK, DENY, Decision

MAX_ARGUMENT_BYTES = 1_000_000
MAX_DEPTH = 20
# Who may ask for a tool. A background agent and the server cannot wait for a
# person, so what needs a confirmation is refused there.
CHANNELS = {"conversation": True, "telegram": True, "window": True}
CHANNELS |= {"task": False, "cloud": False}

# Answers other than a permit
UNKNOWN, INVALID, BLOCKED, DENIED, PENDING = (
    "unknown",
    "invalid",
    "blocked",
    "denied",
    "pending",
)


class NotAuthorised(PermissionError):
    """Something tried to run a tool without passing the gateway."""


@dataclass(frozen=True)
class Caller:
    channel: str
    session: str = confirm.DESKTOP

    def __post_init__(self) -> None:
        if self.channel not in CHANNELS:
            raise ValueError(f"unknown channel {self.channel!r}")


@dataclass(frozen=True)
class Tool:
    """What the registry says about a name. Nothing here comes from a model."""

    name: str
    run: Callable[[dict], Any]
    source: str = "built-in"  # built-in, action, plugin, connected, task, remote
    schema: Mapping | None = None
    external: bool = False  # installed by the user, not shipped with JARVIS


@dataclass(frozen=True)
class Answer:
    """Why there is no permit. ``text`` is for the model."""

    status: str
    text: str


class Permit:
    """One run of one tool with exactly these arguments. Made by the gateway."""

    __slots__ = (
        "active",
        "approved",
        "args",
        "caller",
        "claimed",
        "digest",
        "gateway",
        "tool",
    )

    def __init__(
        self,
        gateway: ToolGateway,
        tool: Tool,
        args: dict,
        caller: Caller,
        approved: Callable[[Any], None] | None = None,
    ):
        self.gateway, self.tool, self.args, self.caller = gateway, tool, args, caller
        self.approved = approved
        self.digest = _digest(tool.name, args)
        self.active = self.claimed = False


# How the news of an approved call begins when nothing came of it.
NOT_DONE = "It was not done:"

_current: ContextVar[Permit | None] = ContextVar("tool_permit", default=None)


def _digest(name: str, args: Any) -> str:
    return confirm.digest(name, args, "")


# ── the gateway ──────────────────────────────────────────────────────────────


class ToolGateway:
    def __init__(
        self,
        find: Callable[[str], Tool | None],
        decide: Callable[[Tool, dict], Decision],
        *,
        blocked: Callable[[str, bool], str] = lambda _name, _approved: "",
    ) -> None:
        """``blocked(name, approved)`` says why nothing may run at the moment,
        for example because JARVIS is locked; "" when it may."""
        self._find, self._decide, self._blocked = find, decide, blocked
        self._issued: set[Permit] = set()
        self._lock = threading.Lock()

    def authorise(
        self,
        name: str,
        args: Any,
        caller: Caller,
        *,
        approved: Callable[[Any], None] | None = None,
    ) -> Permit | Answer:
        """``approved(result)`` hears what came of a call that had to wait, also
        when that is a failure. A tool that asks from within another one, as those
        of connected apps do, tells whoever asked for the outer one."""
        name = str(name or "")
        outer = _active()
        if approved is None and outer is not None:
            approved = outer.approved
        tool = self._find(name)
        if tool is None or tool.name != name:
            _record("unknown", name if name.isidentifier() else "?", caller)
            return Answer(UNKNOWN, f"Unknown tool: {name[:80]}")
        try:
            args = normalise(args, tool.schema)
        except ValueError as problem:
            _record("invalid", tool, caller)
            return Answer(INVALID, f"{name}: {problem}")
        reason = self._blocked(name, False)
        if reason:
            _record("blocked", tool, caller, args)
            return Answer(BLOCKED, reason)
        decision = self._decision(tool, args)
        if decision.outcome == ASK and not CHANNELS[caller.channel]:
            decision = Decision(
                DENY, f"'{name}' needs a person's confirmation, which is not possible"
            )
        if decision.outcome == ALLOW:
            return self._issue(tool, args, caller, approved)
        if (
            decision.outcome == ASK
            and caller.channel != "telegram"
            and decision.risk <= confirm.TRUST_LIMIT
            and trust.active(decision.trust, caller.session)
        ):
            _record("trusted", tool, caller, args)
            return self._issue(tool, args, caller, approved)
        if decision.outcome != ASK:
            _record("denied", tool, caller, args)
            return Answer(DENIED, decision.message)

        def tell(result: Any) -> None:
            if approved is not None:
                approved(result)

        def run() -> Any:
            # The approval answers the question that was asked. It does not
            # outlive a mode, a permission or a tool that changed meanwhile.
            reason = self._blocked(name, True)
            current = self._find(name)
            if not reason and (current is None or current.external != tool.external):
                reason = "The tool is no longer available."
            if not reason:
                now = self._decision(tool, args)
                reason = now.message if now.outcome == DENY else ""
                if not reason and decision.place and now.place != decision.place:
                    reason = (
                        "the file is not the same any more."
                        if name == "send_message"
                        else "another program is in front now."
                    )
            if reason:
                _record("denied", tool, caller, args)
                tell(f"{NOT_DONE} {reason}")
                return f"Action cancelled: {reason}"
            try:
                result = self.execute(self._issue(tool, args, caller, approved))
            except Exception as error:
                tell(f"{NOT_DONE} {error}")
                raise
            tell(result)
            return result or "Done."

        text = confirm.request(
            key=f"tool:{name}:{time.monotonic_ns()}",
            title=decision.title,
            detail=decision.detail,
            run=run,
            risk=decision.risk,
            action=decision.action or name,
            args=args,
            session=caller.session,
            privilege=decision.privilege,
            trust=decision.trust,
            told=True,
        )
        _record("asked", tool, caller, args)
        return Answer(PENDING, text)

    def _decision(self, tool: Tool, args: dict) -> Decision:
        try:
            decision = self._decide(tool, args)
            if decision.outcome in (ALLOW, ASK, DENY):
                return decision
            problem = "no decision"
        except Exception as error:  # noqa: BLE001 - whatever it is, do not run
            problem = type(error).__name__
        return Decision(
            DENY,
            f"Permission settings are unavailable ({problem}); "
            "the action was not performed.",
        )

    def _issue(
        self,
        tool: Tool,
        args: dict,
        caller: Caller,
        approved: Callable[[Any], None] | None,
    ) -> Permit:
        permit = Permit(self, tool, args, caller, approved)
        with self._lock:
            self._issued.add(permit)
        return permit

    def execute(self, permit: Permit) -> Any:
        """Run it. What the handler raises comes through, after the record."""
        with self._lock:
            known = isinstance(permit, Permit) and permit in self._issued
            self._issued.discard(permit)
        if not known:
            _record("bypass", "?", None)
            raise NotAuthorised("this permit was not issued here or is used up")
        from core import tool_policy

        tool, args = permit.tool, permit.args
        if _digest(tool.name, args) != permit.digest:
            _record("bypass", tool, permit.caller, args)
            raise NotAuthorised("the arguments changed after they were allowed")
        started = time.monotonic()
        permit.active = True
        token = _current.set(permit)
        event, extra = "ran", {}
        try:
            result = tool.run(args)
            extra["status"] = _status(result)
            return result
        except BaseException as error:
            event, extra = "failed", {"error": type(error).__name__}
            raise
        finally:
            permit.active = False
            _current.reset(token)
            if tool.external or not tool_policy.is_quiet(tool.name, args):
                trust.note_outside()
            took = round((time.monotonic() - started) * 1000)
            _record(
                event, tool, permit.caller, args, digest=permit.digest, ms=took, **extra
            )

    def call(self, name: str, args: Any, caller: Caller) -> Any:
        """Both steps, for callers that treat every refusal alike."""
        permit = self.authorise(name, args, caller)
        if isinstance(permit, Permit):
            return self.execute(permit)
        if permit.status == PENDING:
            return permit.text
        raise Refused(permit)


class Refused(PermissionError):
    def __init__(self, answer: Answer) -> None:
        super().__init__(answer.text)
        self.answer = answer


# ── where something finally runs ─────────────────────────────────────────────


def _active() -> Permit | None:
    permit = _current.get()
    return permit if permit is not None and permit.active else None


def claim(name: str, args: Any) -> None:
    """Called right before a handler. One permit covers one handler."""
    permit = _active()
    if permit is None or permit.claimed or permit.tool.name != name:
        problem = "it did not come through the tool gateway"
    elif _digest(name, args) != permit.digest:
        problem = "its arguments are not the ones that were allowed"
    else:
        permit.claimed = True
        return
    _record("bypass", name, permit.caller if permit else None)
    raise NotAuthorised(f"'{name}' was not run: {problem}")


def nested(name: str, args: Any) -> Any:
    """A tool that uses another one. The other tool's own rules still apply; one
    that would have to ask is refused, unless the policy says that the question
    for the outer tool already covers it (tool_policy.USES)."""
    from core import tool_policy

    outer = _active()
    if outer is None:
        _record("bypass", name, None)
        raise NotAuthorised(f"'{name}' was not run: no tool is running")
    gateway = outer.gateway
    tool = gateway._find(name)
    if tool is None:
        raise Refused(Answer(UNKNOWN, f"Unknown tool: {name}"))
    args = normalise(args, tool.schema)
    reason = gateway._blocked(name, True)
    decision = gateway._decision(tool, args)
    covered = name in tool_policy.USES.get(outer.tool.name, ()) and not (
        outer.tool.external
    )
    if not reason and decision.outcome != ALLOW:
        if decision.outcome == DENY:
            reason = decision.message
        elif not covered:
            reason = f"'{name}' has to be asked for by itself."
    if reason:
        _record("denied", tool, outer.caller, args, by=outer.tool.name)
        raise Refused(Answer(DENIED, reason))
    return gateway.execute(gateway._issue(tool, args, outer.caller, outer.approved))


class Lease:
    """The right of a tool that goes on by itself after its call has returned:
    the screen agent and the chat takeover. It lasts until `end`. The user's
    settings are still read before every single action."""

    def __init__(self, permit: Permit) -> None:
        self.tool, self.caller = permit.tool, permit.caller
        self._gateway = permit.gateway
        self._ended = threading.Event()

    def end(self) -> None:
        self._ended.set()

    @contextmanager
    def step(self, action: str) -> Iterator[None]:
        """Around one action of the task."""
        reason = "the task has ended" if self._ended.is_set() else ""
        reason = reason or self._gateway._blocked(self.tool.name, True)
        if reason:
            _record("denied", self.tool, self.caller, action=action)
            raise NotAuthorised(reason)
        permit = Permit(self._gateway, self.tool, {}, self.caller)
        permit.claimed = permit.active = True  # moves the mouse, runs no handler
        token = _current.set(permit)
        try:
            yield
        finally:
            permit.active = False
            _current.reset(token)
            _record("step", self.tool, self.caller, action=action)


def lease() -> Lease:
    """For the tool that is running now, and only if it is one of those."""
    from core import tool_policy

    permit = _active()
    if (
        permit is None
        or permit.tool.external
        or permit.tool.name not in tool_policy.AUTONOMOUS
    ):
        _record("bypass", "lease", None)
        raise NotAuthorised("only a running screen tool may go on by itself")
    return Lease(permit)


def may_act() -> str:
    """Why the mouse and keyboard may not be used from here; "" when they may."""
    from core import tool_policy

    permit = _active()
    if permit and not permit.tool.external:
        if permit.tool.name in tool_policy.AUTONOMOUS:
            return ""
    _record("bypass", "hands", permit.caller if permit else None)
    return "This did not come through the tool gateway."


# ── arguments ────────────────────────────────────────────────────────────────


def normalise(args: Any, schema: Mapping | None = None) -> dict:
    """A private copy as plain data, with the declared types.

    What a model often gets wrong but means clearly ("5" for 5) is corrected.
    What cannot be read is refused, so that the policy and the handler never see
    different things. A missing or additional argument is the handler's matter.
    """
    if args is None:
        args = {}
    if not isinstance(args, Mapping):
        raise ValueError("the arguments have to be an object")
    plain = _plain(args, 0)
    if len(json.dumps(plain, ensure_ascii=False).encode("utf-8", "replace")) > (
        MAX_ARGUMENT_BYTES
    ):
        raise ValueError("the arguments are too long")
    known = (schema or {}).get("properties") or {}
    return {
        key: _typed(value, known[key], key) if key in known else value
        for key, value in plain.items()
    }


def _plain(value: Any, depth: int) -> Any:
    if depth > MAX_DEPTH:
        raise ValueError("the arguments are nested too deeply")
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("a number is not a real number")
        return float(value)
    if isinstance(value, Mapping):
        if not all(isinstance(key, str) for key in value):
            raise ValueError("an argument has no proper name")
        return {str(key): _plain(item, depth + 1) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item, depth + 1) for item in value]
    raise ValueError(f"{type(value).__name__} is not a value a tool can take")


_TRUE, _FALSE = ("true", "yes", "1", "on"), ("false", "no", "0", "off", "")


def _typed(value: Any, spec: Any, name: str) -> Any:
    kind = str(spec.get("type") or "").upper() if isinstance(spec, Mapping) else ""
    if value is None or not kind:
        return value
    try:
        if kind == "STRING" and not isinstance(value, str):
            if isinstance(value, (dict, list)):
                raise ValueError
            return str(value).lower() if isinstance(value, bool) else str(value)
        if kind == "INTEGER" and not isinstance(value, int):
            number = float(value)
            if number != int(number):
                raise ValueError
            return int(number)
        if kind == "NUMBER" and (
            isinstance(value, bool) or not isinstance(value, (int, float))
        ):
            number = float(value)
            if not math.isfinite(number):
                raise ValueError
            return number
        if kind == "BOOLEAN" and not isinstance(value, bool):
            word = str(value).strip().lower()
            if word not in _TRUE + _FALSE:
                raise ValueError
            return word in _TRUE
        if kind == "ARRAY":
            if isinstance(value, dict):
                raise ValueError
            items = value if isinstance(value, list) else [value]
            return [_typed(item, spec.get("items"), name) for item in items]
        if kind == "OBJECT":
            if isinstance(value, str):
                value = _plain(json.loads(value or "{}"), 1)
            if not isinstance(value, dict):
                raise ValueError
            known = spec.get("properties") or {}
            return {k: _typed(v, known.get(k), f"{name}.{k}") for k, v in value.items()}
    except (ValueError, TypeError, OverflowError):
        raise ValueError(f"'{name[:60]}' has to be {kind.lower()}") from None
    return value


# ── the record ───────────────────────────────────────────────────────────────


def _status(result: Any) -> str:
    """What the tool itself says came of it (core/outcome); "" if nothing."""
    if not isinstance(result, str):
        return ""
    if result.startswith("[CONFIRMATION_PENDING]"):
        return "ask"
    found = re.search(r"\bstatus=(done|unverified|failed|ask|started)\b", result[:2000])
    return found.group(1) if found else ""


def _record(
    event: str,
    tool: Tool | str,
    caller: Caller | None,
    args: Mapping | None = None,
    *,
    action: str = "",
    digest: str = "",
    **more: Any,
) -> None:
    args = args or {}
    action = action or str(args.get("action") or "")
    approval_log.record(
        event,
        log="tool_calls",
        tool=(tool.name if isinstance(tool, Tool) else str(tool))[:64],
        source=tool.source if isinstance(tool, Tool) else "",
        action=action[:30] if action.replace("_", "").isalnum() else "",
        channel=caller.channel if caller else "",
        session=approval_log.session_label(caller.session) if caller else "",
        arguments=sorted(key[:40] for key in args)[:40],
        digest=digest[:16],
        **more,
    )
