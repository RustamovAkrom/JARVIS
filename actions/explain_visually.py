"""Explains a topic with a visual lesson; the work is done by core/lessons."""

from __future__ import annotations

from core import lessons, outcome
from core.lessons.drawing import words

_CONTROLS = {"continue": "resume"} | {name: name for name in lessons.CONTROLS}

_DONE = "Done; the window shows it. Say nothing now: the lesson speaks itself."


def explain_visually(parameters: dict, player=None, **_) -> str:
    wanted = parameters or {}
    action = str(wanted.get("action") or "start").strip().lower()
    if action == "close":
        closed = lessons.close()
        return "The lesson is closed." if closed else "No lesson is open."
    if action == "go":
        try:
            there = lessons.go(int(wanted.get("steps") or 0))
        except (TypeError, ValueError):
            there = False
        if not there:
            return outcome.failed("explain_visually", "there is no such step")
        return _DONE
    if action != "start":
        if action not in _CONTROLS:
            return outcome.failed("explain_visually", f"there is no action {action!r}")
        if not lessons.control(_CONTROLS[action]):
            return outcome.failed("explain_visually", "no lesson is open")
        return _DONE
    topic = words(wanted.get("topic"), 300)
    if not topic:
        return outcome.failed("explain_visually", "no topic was given")
    if not lessons.can_show(player):
        return outcome.failed(
            "explain_visually",
            "only the new JARVIS window can show lessons; explain it in words",
        )
    language = words(wanted.get("language"), 40) or "the language of the topic"
    try:
        steps = int(wanted.get("steps") or 6)
    except (TypeError, ValueError):
        steps = 6
    if not lessons.start(player, topic, language, steps):
        return outcome.failed("explain_visually", "the window is not connected")
    return outcome.started(
        "explain_visually",
        topic=topic,
        now="Say one short sentence: you are preparing the lesson. Do not explain "
        "the topic yourself; the lesson starts and is read aloud step by step.",
    )


TOOL = {
    "name": "explain_visually",
    "description": (
        "Teaches a topic visually: a window with real pictures and their "
        "sources, parts pointed at, read aloud step by step, and questions at the end. Use it when the "
        "user wants to understand how something works or is built (an engine, the "
        "heart, the solar system, CPU registers) or asks to be shown or taught it. "
        "Not for a quick fact. While a lesson is open it is also its remote control: "
        "next, previous, pause, continue, repeat (this step again), go (to a step), "
        "simpler (they did not understand this step), deeper (more about this step), "
        "close. Other questions about the lesson you answer yourself."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "start (default) | next | previous | pause | continue "
                "| repeat | go | simpler | deeper | close",
            },
            "topic": {
                "type": "STRING",
                "description": "start: what to explain, with what the user wants to "
                "know about it",
            },
            "language": {
                "type": "STRING",
                "description": "start: the language the user speaks, e.g. Russian",
            },
            "steps": {
                "type": "INTEGER",
                "description": "start: 3 (brief) to 10 (thorough), usually 6. "
                "go: the number of the step",
            },
        },
    },
    "handler": explain_visually,
}
