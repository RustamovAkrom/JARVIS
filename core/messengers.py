"""core/messengers.py - which messenger can send what on this computer.

Here and not in actions/send_message, because the question to the person is
made first (core/tool_policy): asking about a file that cannot be sent would
waste their answer.
"""

from __future__ import annotations

from collections.abc import Mapping

from core import installed_apps, recent_files
from core.runtime_paths import PATHS

_PRIVATE = (PATHS.config_dir, PATHS.memory_dir, PATHS.databases_dir, PATHS.logs_dir)


def uses_unigram() -> bool:
    """Telegram is there as Unigram only, its app from the Microsoft Store."""
    return not installed_apps.find("Telegram") and bool(installed_apps.find("Unigram"))


def file_problem(params: Mapping) -> str:
    """Why the file asked for cannot be sent, "" when it can."""
    said = str(params.get("file") or "").strip()
    if not said:
        return ""
    meant, others = recent_files.find(said)
    if others:
        names = "; ".join(str(path) for path in others)
        return f"Several files fit '{said}'. Ask the user which one: {names}"
    if meant is None:
        return (
            f"There is no file '{said}', so nothing was sent. Do not make up a "
            f"path: give the file's name, or ask the user where it is."
        )
    if any(folder.resolve() in meant.parents for folder in _PRIVATE):
        return "JARVIS's own settings and data are not sent to anyone."
    platform = str(params.get("platform") or "whatsapp").casefold().strip()
    if platform not in ("telegram", "tg", "unigram") or not uses_unigram():
        return (
            f"send_message cannot attach files in {platform} on this computer. "
            f"Offer the user to do it on the screen with screen_agent, and give "
            f"it this path: {meant}"
        )
    return ""
