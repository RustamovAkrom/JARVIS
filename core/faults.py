"""What is wrong with the ears, the model or the voice, and what to do about it.

Fixed sentences in the language of the interface: when the model itself is what
does not work, nobody else is there to explain it. Every fault also goes to the
log, without keys and without anything that was said.
"""

from __future__ import annotations

import errno
import logging
import traceback
from dataclasses import dataclass
from typing import Any

from core.i18n import t
from core.security_logging import redact_sensitive_text

_LOGGER = logging.getLogger("jarvis.faults")

PARTS = {"stt": "Speech recognition", "llm": "AI model", "tts": "Spoken voice"}

# kind: (what is wrong, what to do)
_SAID = {
    "off": (
        "the program does not answer on this computer.",
        "Start it, or choose something else in Settings → AI Providers.",
    ),
    "unreachable": (
        "the service cannot be reached.",
        "Check the internet. Without it only what is on this computer works.",
    ),
    "download": (
        "its files are not here yet and could not be downloaded.",
        "Connect to the internet once. After that it works without it.",
    ),
    "slow": (
        "there was no answer in time.",
        "Try again. If it happens often, choose a smaller or faster model.",
    ),
    "key": (
        "the key was not accepted.",
        "Enter a new key in Settings → AI Providers.",
    ),
    "credit": (
        "the account has no balance, or its limit is reached.",
        "Top it up, or choose another model in Settings → AI Providers.",
    ),
    "broken": (
        "the service has a fault of its own right now.",
        "Try again in a minute, or choose another one in Settings → AI Providers.",
    ),
    "busy": ("there are too many requests right now.", "Try again in a minute."),
    "no_model": (
        "the model “{model}” is not there.",
        "Choose or download another one in Settings → AI Providers.",
    ),
    "not_chosen": (
        "nothing is chosen, or something is not filled in: {detail}.",
        "Fill it in in Settings → AI Providers.",
    ),
    "not_installed": (
        "a part of the program is not installed.",
        "Install it in Settings → AI Providers. A button for it is there.",
    ),
    "memory": (
        "the computer does not have enough free memory for it.",
        "Close other programs, or choose a smaller model.",
    ),
    "disk": ("there is no free space on the disk.", "Free some space and try again."),
    "unknown": (
        "it does not work: {detail}",
        "Press “Check everything” in Settings → AI Providers. More is in the log.",
    ),
}


class Missing(RuntimeError):
    """A field that only the person can fill in."""


@dataclass(frozen=True)
class Fault:
    part: str  # a key of PARTS
    kind: str  # a key of _SAID
    text: str  # for the person, in the language of the interface


def _chain(exc: BaseException | None) -> list[BaseException]:
    found: list[BaseException] = []
    while exc is not None and exc not in found:
        found.append(exc)
        exc = exc.__cause__ or exc.__context__
    return found


def kind_of(exc: BaseException, *, part: str, local: bool) -> str:
    """Which of the known troubles this is."""
    from providers.llm_openai import _unpaid

    chain = _chain(exc)
    names = " ".join(type(one).__name__ for one in chain).lower()
    text = " ".join(str(one) for one in chain)
    low = text.lower()
    code = getattr(getattr(exc, "response", None), "status_code", None)
    code = code or getattr(exc, "status", None)
    code = str(code or text[:3])
    if isinstance(exc, Missing):
        return "not_chosen"
    if any(isinstance(one, ImportError) for one in chain) or "not installed" in low:
        return "not_installed"
    if any(getattr(one, "errno", None) == errno.ENOSPC for one in chain):
        return "disk"
    if (
        any(isinstance(one, MemoryError) for one in chain)
        or "out of memory" in low
        or "more system memory" in low
        or "bad allocation" in low
    ):
        return "memory"
    if code in ("401", "403") or "api key not valid" in low:
        return "key"
    if code == "402" or (code == "429" and _unpaid(text)):
        return "credit"
    if code == "429":
        return "busy"
    if code == "404" and part == "llm":
        return "no_model"
    # Ears and a voice of this computer need the network only for their files.
    network = "connect" in names or "offline" in names or "urlerror" in names
    network = network or "gaierror" in names or "localentrynotfound" in names
    if network:
        if part != "llm" and local:
            return "download"
        return "off" if local else "unreachable"
    if "timeout" in names or "timed out" in low:
        return "slow"
    if code in ("500", "502", "503", "529"):
        return "broken"
    return "unknown"


def explain(
    part: str,
    exc: BaseException,
    *,
    name: str = "",
    model: str = "",
    local: bool = False,
) -> Fault:
    """The sentence for the person: which part, what is wrong, what to do."""
    kind = kind_of(exc, part=part, local=local)
    detail = redact_sensitive_text(" ".join(str(exc).split()))[:160]
    detail = detail or type(exc).__name__
    wrong, help = _SAID[kind]
    who = t(PARTS[part]) + (f" ({name})" if name else "")
    said = t(wrong, model=model, detail=detail)
    return Fault(part, kind, f"{who}: {said} {t(help)}")


def _ours(value: str, *, models: bool = False) -> str:
    """The same name out of our own lists, or that it is the person's own.

    What was typed into a field never goes into the log itself: a key put into
    the wrong field would stand there for anybody to read.
    """
    from core import local_models
    from providers import registry

    if not value:
        return "-"
    known: list[str] = []
    if models:
        tags = [one.tag for one in local_models.MODELS]
        known = tags + [local_models.PREFIX + tag for tag in tags]
    for decl in registry.discover():
        entries = decl.get("catalog") or ()
        if models:
            known += [(one.get("values") or {}).get("model") or "" for one in entries]
        else:
            known += [decl["id"], *(one["label"] for one in entries)]
    return next((one for one in known if one and value in (one, t(one))), "(own)")


def note(part: str, exc: BaseException, *, name: str = "", model: str = "") -> None:
    """Into the log: where, which, and the way there."""
    frames = traceback.extract_tb(exc.__traceback__)
    way = " < ".join(
        f"{frame.filename.replace(chr(92), '/').rsplit('/', 1)[-1]}:{frame.lineno}"
        for frame in reversed(frames[-6:])
    )
    text = redact_sensitive_text(" ".join(str(exc).split()))[:400]
    _LOGGER.error(
        "part=%s service=%s model=%s %s: %s [%s]",
        part,
        _ours(name),
        _ours(model, models=True),
        type(exc).__name__,
        text,
        way or "-",
    )


def about(provider: Any) -> dict[str, Any]:
    """Name, model and place of a running provider, for `explain`."""
    if provider is None:
        return {"name": "", "model": "", "local": False}
    model = ""
    for field in ("model", "model_name", "voice", "voice_id"):
        value = getattr(provider, field, "")
        if isinstance(value, str) and value:
            model = value
            break
    from providers.llm_openai import _is_own_hardware

    base = getattr(provider, "base", "") or getattr(provider, "base_url", "")
    base = base if isinstance(base, str) else ""
    title = str(getattr(provider, "title", "") or "")
    here = getattr(provider, "here", None)
    return {
        # Without a name the address says which one it was.
        "name": title or base.partition("://")[2].partition("/")[0],
        "model": model,
        "local": _is_own_hardware(base) if here is None else bool(here),
    }


def of(part: str, exc: BaseException, provider: Any) -> Fault:
    """Explain a fault of a running provider and put it into the log."""
    facts = about(provider)
    note(part, exc, name=facts["name"], model=facts["model"])
    return explain(part, exc, **facts)
