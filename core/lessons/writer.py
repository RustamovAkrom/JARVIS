"""Asks a text model for a lesson and takes from the answer only what fits."""

from __future__ import annotations

from typing import Any

from core.lessons.drawing import draw, words
from core.lessons.model import ICONS, Lesson, Step

FEWEST, MOST = 2, 10
_TIME = 60_000

_REQUEST = """\
You are a gifted teacher. Write a short visual lesson for one curious adult who
knows nothing about the topic yet. A voice reads each step aloud while its
drawing is on the screen, with the parts it speaks about highlighted.

Topic: {topic}
Language of every text the person sees or hears: {language}

First think, in "plan": what does the person really want to understand, which
wrong idea do people usually have, and what chain of causes leads from the
familiar to the answer? The steps follow that chain.

Answer with JSON only:
{{"plan": "3 to 5 short sentences",
  "title": "...",
  "drawings": {{"d1": {{"kind": "...", ...}}, "d2": ...}},
  "steps": [{{"title": "...", "say": "...", "drawing": "d1", "focus": ["id", ...],
             "picture": "...", "shows": "..."}}]}}

steps: {steps}. The first begins with something the person knows from everyday
  life and says in one sentence what the whole is for. Each next one answers the
  question that the one before it raises: what happens, and because of what. One
  with a real example with numbers. The last puts it together in one thought to
  remember. Several steps in a row may share a drawing and highlight other parts.
title of a step: what one learns, not "Introduction" or "Conclusion".
say: 3 to 5 plain spoken sentences. Explain a new word the moment it is used.
  Compare with everyday things. Speak about what is on the screen, by the names
  that stand in the drawing. No lists, symbols or formulas; write numbers and
  units the way they are said. Only facts you are sure of. No filler.
focus: ids of the parts this step is about. Never all of them.
picture: 2 to 4 ENGLISH words that name one thing, to find a real photo or
  illustration on Wikimedia Commons ("V8 engine cutaway", not "power"), in 1 to 3
  steps where seeing the real thing helps; otherwise "". For the body ask for a
  "diagram" or "illustration". shows: in English, what must be seen on it.
drawings: 2 to 4 of DIFFERENT kinds, each the one that fits best:
  "flow"     stages one after another
  "cycle"    stages that repeat
  "timeline" events in time; every part also has "when", at most 8 characters
  "layers"   things on top of each other, or outside to inside
  "tree"     a whole and its parts; a part has "parent": id
  "grid"     kinds of something side by side
  "orbits"   the first part in the middle, the others around it, near to far
  "bars"     amounts to compare; every part also has "value", a number in one
             unit, and the amount with its unit as "note"
    all of these: "parts": [{{"id": "a", "name": "1-3 words", "note": "up to 8
    words or empty", "icon": "...", "tone": "..."}}], 2 to 9 parts
  "compare"  two or three things by the same questions: "columns": [part, part],
    "rows": [{{"id": "r1", "name": "1-3 words", "cells": ["1-4 words", ...]}}],
    2 to 5 rows, one cell for each column
  "drawing"  a cross-section or an organ, where the place of things matters:
    "shapes": [{{"id": "a", "kind": "box|pill|ellipse|polygon|line|arrow|text",
    "points": [x, y, x, y], "name": "", "tone": "..."}}]
    The sheet is 1000 wide and 600 high, 0,0 is the upper left. box, pill,
    ellipse and text: two corners. arrow: from, to. polygon and line: more pairs.
    Fill the sheet and keep true proportions. Later shapes cover earlier ones.
    Put names beside small shapes as "text" of at least 160 by 30 with the same
    id as the shape, and let nothing overlap.
tone: plain|accent|warm|cool|faint. Give it a meaning and keep it through the
  lesson, such as warm for heat and cool for cold; most parts are plain.
icon: one of {icons}; "" when none says what the part is.
"""


class LessonError(RuntimeError):
    """No lesson, with a reason that can be told to the person."""


def _request(topic: str, language: str, steps: int) -> Any:
    from core import gemini

    # Placing things takes a model that reasons; the voice model only stands in.
    ladder = [m for m in gemini._LADDERS[gemini.SMART] if m != gemini.LIVE]
    ready = gemini.usable_rungs(ladder) or [gemini.SMART]
    prompt = _REQUEST.format(
        topic=topic, language=language, steps=steps, icons=" ".join(sorted(ICONS))
    )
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
        if not isinstance(one, dict) or not (say := words(one.get("say"), 1200)):
            continue
        # An empty sheet explains nothing: then the last drawing stays.
        shapes = drawings.get(str(one.get("drawing"))) or (
            steps[-1].shapes if steps else ()
        )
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
                shows=words(one.get("shows"), 200),
            )
        )
    if len(steps) < FEWEST:
        raise LessonError("the model gave too few steps")
    title = words(answer.get("title"), 120) or words(topic, 120)
    return Lesson(title, language, tuple(steps))
