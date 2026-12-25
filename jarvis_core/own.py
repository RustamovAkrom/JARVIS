"""The settings that JARVIS may change himself when the person asks for it.

A closed list. Each of them can be put back with one sentence, and none decides
what JARVIS is allowed to do, whom he talks to, what is kept or deleted, or
whether he can still hear. Those stay with the person, in the settings window.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from jarvis_core.setting import OFF, ON, Refused, Setting

if TYPE_CHECKING:
    from jarvis_core.settings import Settings

OWN = (
    # the windows
    "theme",
    "accent",
    "surface",
    "density",
    "tint",
    "corners",
    "scale",
    "folds",
    "offers",
    "sounds",
    # the person
    "language",
    "country",
    "typed_language",
    "user_name",
    "brief",
    "presence",
    "away_minutes",
    "greet",
    # how JARVIS answers
    "assistant_name",
    "voice",
    "assistant_personality",
    "assistant_response_style",
    "thinking",
    "proactive_audio",
    "turn_tuning",
    "turn_silence",
    "wake_threshold",
    "media_resolution",
    "parallel_tasks",
)
_KINDS = ("toggle", "choice", "swatches", "text")
_NAMES = ("user_name", "assistant_name")
_WORDS = {"true": ON, "yes": ON, "1": ON, "false": OFF, "no": OFF, "0": OFF}


def change(settings: Settings, id: str, value: str) -> tuple[bool, str]:
    """Whether it was changed, and what to tell the model about it."""
    found = settings.find(id) if id in OWN else None
    if found is None or found.kind not in _KINDS or found.confirm or found.slow:
        return False, (
            "Not done: only the user changes this, in the settings window "
            "(show_jarvis_settings)."
        )
    value = value.strip()
    if found.kind != "text":
        value = value.casefold()
        if found.kind == "toggle":
            value = _WORDS.get(value, value)
        # As it is written in the list: some voices have capital letters.
        value = next((v for v, _ in found.options if v.casefold() == value), value)
    choices = _choices(found)
    if not value:
        return False, f"{id} is now {found.value or 'empty'}.{choices}"
    # A name stands in the instructions of the model, so it is only a name.
    if id in _NAMES and not re.fullmatch(r"[^\W\d_][\w .'‘’ʻʼ-]{0,29}", value):
        return False, "Not done: a name of at most 30 letters is needed."
    if value == found.value:
        return False, f"{id} is {value} already."
    try:
        remark = found.write(value) if found.write else None
    except Refused as exc:
        return False, f"Not done: {exc}{choices}"
    said = f"Changed: {id} was {found.value or 'empty'}, now {value}."
    return True, f"{said} {remark}" if remark else said


def _choices(setting: Setting) -> str:
    known = [value for value, _ in setting.options]
    if setting.kind == "toggle":
        known = [ON, OFF]
    return f" Possible: {', '.join(known)}." if known else ""
