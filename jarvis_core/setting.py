"""What a setting is, and how the pages of `jarvis_core/settings.py` make one."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

Kind = Literal[
    "toggle",
    "choice",
    "text",
    "long",
    "secret",
    "action",
    "folder",
    "squares",
    "swatches",
]
Mark = Literal["none", "on", "off", "problem"]
Option = tuple[str, str]  # value, label
ON, OFF = "on", "off"


class Refused(Exception):
    """The value cannot be used. The text is for the person."""


@dataclass(frozen=True)
class Setting:
    id: str
    kind: Kind
    label: str
    help: str = ""
    value: str = ""  # "squares": rows of 0 and 1
    options: tuple[Option, ...] = ()
    filled: bool = False  # a secret is stored
    confirm: str = ""  # asked before the change
    confirm_value: str = ""  # only for this value; "" means for every one
    # Returns a remark for the person, or "".
    write: Callable[[str], str | None] | None = field(default=None, repr=False)
    slow: bool = False  # waits for a network, a download or the person


@dataclass(frozen=True)
class Group:
    title: str
    settings: tuple[Setting, ...]
    note: str = ""
    folded: bool = False
    headed: bool = False  # the first setting stands beside the title
    # Of a page with shelves; see SettingGroup in core/ipc/messages.py.
    shelf: str = ""
    state: str = ""
    mark: Mark = "none"
    icon: str = ""
    steps: tuple[str, ...] = ()


@dataclass(frozen=True)
class Page:
    id: str
    title: str
    groups: tuple[Group, ...]
    shelves: tuple[Option, ...] = ()


def _t(text: str, **values: Any) -> str:
    from memory.config_manager import get_ui_language
    from memory.translations import translate

    return translate(text, get_ui_language(), **values)


def _toggle(id: str, label: str, on: Any, write, help: str = "", **more) -> Setting:
    def change(value: str) -> str | None:
        if value not in (ON, OFF):
            raise Refused(_t("This value cannot be used."))
        return write(value == ON)

    state = ON if on else OFF
    return Setting(id, "toggle", _t(label), _t(help), state, write=change, **more)


def _choice(
    id,
    label,
    value,
    options,
    write,
    help="",
    translated=True,
    kind: Kind = "choice",
    **more,
):
    shown = tuple((str(v), _t(text) if translated else text) for v, text in options)
    known = {v for v, _ in shown}

    def change(chosen: str) -> str | None:
        if chosen not in known:
            raise Refused(_t("This value cannot be used."))
        return write(chosen)

    return Setting(
        id, kind, _t(label), _t(help), str(value), shown, write=change, **more
    )


def _text(id, label, value, write, help="", limit=80, kind: Kind = "text") -> Setting:
    def change(text: str) -> str | None:
        if len(text) > limit:
            raise Refused(_t("At most {limit} characters.", limit=limit))
        return write(text.strip())

    return Setting(id, kind, _t(label), _t(help), str(value or ""), write=change)


def _number(id, label, value, low, high, write, help="") -> Setting:
    def change(text: str) -> str | None:
        try:
            number = int(text)
        except ValueError:
            number = low - 1
        if not low <= number <= high:
            raise Refused(_t("A number from {low} to {high}.", low=low, high=high))
        return write(number)

    return _text(id, label, value, change, help)


def _first_sentence(text: str) -> str:
    """What follows in a plugin's description is written for the model."""
    text = " ".join(str(text).split())
    first = re.split(r"(?<=[.!?]) (?=[A-ZА-Я])", text, maxsplit=1)[0]
    return first if len(first) <= 200 else first[:199].rstrip() + "…"
