"""The model reads the instructions of one skill (core/skills.py)."""

from __future__ import annotations

from core import skills


def use_skill(parameters: dict) -> str:
    given = parameters or {}
    return skills.read(str(given.get("id") or ""), str(given.get("file") or ""))


TOOL = {
    "name": "use_skill",
    "tier": "core",
    "description": (
        "Reads the instructions of one skill from the list [SKILLS]. Call it before "
        "answering when a request fits a skill, then do the work as they say."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "id": {"type": "STRING", "description": "The id from the list [SKILLS]."},
            "file": {
                "type": "STRING",
                "description": "Another file of this skill, when its instructions name one.",
            },
        },
        "required": ["id"],
    },
    "handler": use_skill,
}
