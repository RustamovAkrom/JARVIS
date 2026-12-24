"""Asks a text model for a lesson and takes from the answer only what fits."""

from __future__ import annotations

from typing import Any

from core.lessons.drawing import draw, words
from core.lessons.model import Lesson, Step

FEWEST, MOST = 2, 10
_TIME = 60_000

_REQUEST = """\
Write a short visual lesson for one curious adult. A voice reads each step aloud
while its drawing is on the screen, with the parts it speaks about highlighted.

Topic: {topic}
Language of every text: {language}

Answer with JSON only:
{{"title": "...",
  "drawings": {{"d1": {{"kind": "...", ...}}, "d2": ...}},
  "steps": [{{"title": "...", "say": "...", "drawing": "d1",
             "focus": ["id", ...], "picture": "..."}}]}}

steps: {steps}, from the overall idea to the details, each about one thing.
  Several steps in a row may share a drawing and highlight other parts of it.
say: 2 to 4 plain spoken sentences. No lists, symbols or formulas; write
  numbers and units the way they are said. Only facts you are sure of.
focus: ids of the parts this step is about. Never all of them.
picture: 2 to 4 ENGLISH words to find a real photo or illustration on Wikimedia
  Commons, in at most 4 steps, where seeing the real thing helps; otherwise "".
  For the body ask for a "diagram" or "illustration".
drawings: 1 to 4. Choose the kind that fits:
  "flow"    stages one after another
  "cycle"   stages that repeat
  "layers"  things on top of each other
  "tree"    a whole and its parts; a part has "parent": id
  "grid"    things side by side to compare
  "orbits"  the first part in the middle, the others around it, near to far
    all of these: "parts": [{{"id": "a", "name": "1-3 words", "note": "up to 8
    words or empty"}}], 2 to 9 parts
  "drawing" a cross-section or an organ, where the place of things matters:
    "shapes": [{{"id": "a", "kind": "box|ellipse|polygon|line|arrow|text",
    "points": [x, y, x, y], "name": "", "tone": "plain|accent|warm|cool|faint"}}]
    The sheet is 1000 wide and 600 high, 0,0 is the upper left. box, ellipse and
    text: two corners. arrow: from, to. polygon and line: more pairs. Later
    shapes cover earlier ones. Put names beside small shapes as "text" of at
    least 160 by 30 with the same id as the shape, and let nothing overlap.
"""


class LessonError(RuntimeError):
    """No lesson, with a reason that can be told to the person."""


def _request(topic: str, language: str, steps: int) -> Any:
    from core import gemini

    # Placing things takes a model that reasons; the voice model only stands in.
    ladder = [m for m in gemini._LADDERS[gemini.SMART] if m != gemini.LIVE]
    ready = gemini.usable_rungs(ladder) or [gemini.SMART]
    prompt = _REQUEST.format(topic=topic, language=language, steps=steps)
    return gemini.as_json(prompt, tier=ready[0], timeout_ms=_TIME)


def write(topic: str, language: str, steps: int = 6) -> Lesson:
    steps = min(MOST, max(FEWEST, steps))
    problem = "the model did not answer"
    for _ in range(2):  # an answer cut off in the middle happens
        answer = _request(topic, language, steps)
        if answer is None:
            continue
        try:
            return read(answer, topic, language)
        except LessonError as exc:
            problem = str(exc)
    raise LessonError(problem)


def read(answer: Any, topic: str, language: str) -> Lesson:
    if not isinstance(answer, dict):
        raise LessonError("the model gave no lesson")
    raw = answer.get("drawings")
    drawings = {
        str(name): draw(one)
        for name, one in list(raw.items() if isinstance(raw, dict) else ())[:8]
    }
    steps = []
    raw = answer.get("steps")
    for one in raw[:MOST] if isinstance(raw, list) else ():
        if not isinstance(one, dict) or not (say := words(one.get("say"), 900)):
            continue
        shapes = drawings.get(str(one.get("drawing")), ())
        known = {shape.id for shape in shapes}
        focus = one.get("focus")
        focus = [f for f in focus if f in known] if isinstance(focus, list) else []
        steps.append(
            Step(
                title=words(one.get("title"), 90),
                say=say,
                shapes=shapes,
                focus=tuple(dict.fromkeys(focus)),
                picture=words(one.get("picture"), 80),
            )
        )
    if len(steps) < FEWEST:
        raise LessonError("the model gave too few steps")
    title = words(answer.get("title"), 120) or words(topic, 120)
    return Lesson(title, language, tuple(steps))
