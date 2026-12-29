"""The one setting for the computer: Off, Ask or On.

    OFF   JARVIS answers and reads. It changes nothing on the computer.
    ASK   it works, and asks before it uses the mouse and keyboard.
    ON    it asks only about what is dangerous: until the person changes it, or
          for a time of an hour at most; then ASK.

What core/tool_policy always asks about, it asks about in ON as well. ON without
an end is for the person at this computer: a phone is asked as with ASK.

It replaces a mode, an access level and six switches. Their values stay in the
settings file untouched, so that an older JARVIS finds them again, and until the
person has made a choice the answer is worked out from them. That never allows
more than they did:

    Chat mode, or any switch off      OFF
    "Ask for approval"                ASK, and still about every action
    "Approve for me"                  ASK
    Full access, still running        ON, until the same moment
"""

from __future__ import annotations

import json
import time
from collections.abc import Mapping
from pathlib import Path

OFF, ASK, ON = "off", "ask", "on"
CHOICES = (OFF, ASK, ON)
MAX_MINUTES = 60
ALWAYS = "always"  # a word on purpose: an older JARVIS reads it as "over"
CAPABILITIES = (
    "observe_screen",
    "find_elements",
    "move_mouse",
    "click",
    "type",
    "clipboard",
)
KEYS = ("computer_control", "computer_control_until", "computer_control_every_action")
OLD_KEYS = (
    "computer_mode",
    "computer_access_level",
    "computer_access_expires_at",
    "computer_permissions",
)


def _time(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0.0
    return float(value)


def _may_look(settings: Mapping) -> bool:
    """The old switch for looking at the screen. On unless it was turned off."""
    old = settings.get("computer_permissions")
    return not isinstance(old, Mapping) or old.get("observe_screen") is not False


def from_old(settings: Mapping, now: float) -> dict:
    """What the settings of an older JARVIS mean, as the new keys."""
    old = settings.get("computer_permissions")
    old = old if isinstance(old, Mapping) else {}
    allowed = _may_look(settings) and all(
        old.get(name) is True for name in CAPABILITIES[1:]
    )
    level = str(settings.get("computer_access_level", "approve")).lower()
    until = _time(settings.get("computer_access_expires_at"))
    agent = str(settings.get("computer_mode", "")).lower() == "agent"
    choice = OFF
    if agent and allowed:
        running = now < until <= now + MAX_MINUTES * 60
        choice = ON if level == "full" and running else ASK
    return {
        "computer_control": choice,
        "computer_control_until": until if choice == ON else 0.0,
        "computer_control_every_action": level == "ask",
    }


def read(settings: Mapping, now: float | None = None) -> dict:
    """What is in force now. Anything unreadable is OFF."""
    now = time.time() if now is None else now
    if "computer_control" not in settings:
        settings = {**settings, **from_old(settings, now)}
    choice = settings.get("computer_control")
    choice = choice if choice in CHOICES else OFF
    until = _time(settings.get("computer_control_until"))
    always = choice == ON and settings.get("computer_control_until") == ALWAYS
    if choice == ON and not always and not now < until <= now + MAX_MINUTES * 60:
        choice = ASK  # over, or a clock that was set back
    on = choice == ON
    return {
        "choice": choice,
        "every_action": choice == ASK
        and settings.get("computer_control_every_action") is True,
        "always": always,
        "expires_at": until if on else 0.0,
        "remaining_seconds": int(until - now) if on and not always else 0,
    }


def capabilities(settings: Mapping, now: float | None = None) -> dict[str, bool]:
    """What the code may do. OFF leaves looking, unless that was turned off."""
    if read(settings, now)["choice"] != OFF:
        return dict.fromkeys(CAPABILITIES, True)
    return {**dict.fromkeys(CAPABILITIES, False), "observe_screen": _may_look(settings)}


def chosen(choice: str, minutes: int | str = 15, now: float | None = None) -> dict:
    """The keys for what a person picked just now."""
    if choice not in CHOICES:
        raise ValueError("The choice is Off, Ask or On.")
    now = time.time() if now is None else now
    until: float | str = 0.0
    if choice == ON and minutes == ALWAYS:
        until = ALWAYS
    elif choice == ON:
        until = now + max(1, min(MAX_MINUTES, int(minutes))) * 60
    return {
        "computer_control": choice,
        "computer_control_until": until,
        "computer_control_every_action": False,
    }


# ── the way there and back ───────────────────────────────────────────────────


def back_up(settings: Mapping, file: Path) -> None:
    """The old values, and nothing else of the settings: no key, no token."""
    from core.user_data import atomic_write_text

    old = {key: settings[key] for key in OLD_KEYS if key in settings}
    file.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(file, json.dumps(old, indent=2, ensure_ascii=False))
    if json.loads(file.read_text(encoding="utf-8")) != old:
        raise OSError("the copy of the computer settings could not be read back")


def restore(settings: dict, file: Path) -> None:
    """Undo the change in `settings`: the new keys go, the old values return."""
    old = json.loads(file.read_text(encoding="utf-8"))
    if not isinstance(old, dict) or not set(old) <= set(OLD_KEYS):
        raise ValueError("this is not a copy of the computer settings")
    for key in KEYS + OLD_KEYS:
        settings.pop(key, None)
    settings.update(old)
