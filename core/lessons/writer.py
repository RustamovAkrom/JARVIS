"""Asks a text model for a lesson and takes from the answer only what fits."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from core.lessons.drawing import draw, words
from core.lessons.model import (
    ICONS,
    Lesson,
    Question,
    Retelling,
    Step,
    Wanted,
)

FEWEST, MOST = 2, 10
_TIME = 60_000

_REQUEST = """\
You are a gifted teacher. Write a short visual lesson for one curious adult who
knows nothing about the topic yet. A voice reads each step aloud while a real
picture from Wikimedia Commons fills the screen, with the parts it speaks about
pointed at.

Topic: {topic}
Language of every text the person sees or hears: {language}

First think, in "plan": what does the person really want to understand, which
wrong idea do people usually have, and what chain of causes leads from the
familiar to the answer? The steps follow that chain.

Answer with JSON only:
{{"plan": "2 or 3 short sentences",
  "title": "...",
  "pictures": {{"p1": {{"query": "...", "shows": "...",
      "parts": [{{"name": "...", "is": "..."}}]}}, ...}},
  "drawings": {{"d1": {{"kind": "...", ...}}}},
  "steps": [{{"title": "...", "say": "...", "points": ["...", ...],
      "picture": "p1", "drawing": "", "focus": ["...", ...]}}],
  "quiz": [{{"question": "...", "options": ["...", "...", "..."], "right": 0,
      "why": "..."}}]}}

steps: {steps}. The first begins with something the person knows from everyday
  life and says in one sentence what the whole is for; it does not speak about
  its picture, which may come a little later. Each next one answers the question
  that the one before it raises: what happens, and because of what. One with a
  real example with numbers. The last puts it together in one thought to remember.
title of a step: what one learns, not "Introduction" or "Conclusion".
say: 3 to 5 plain spoken sentences. Explain a new word the moment it is used.
  Compare with everyday things. No lists, symbols or formulas; write numbers and
  units the way they are said. Only facts you are sure of. No filler.
points: 2 or 3 of at most 8 words each: the same thing to read at a glance.
pictures: 2 to 4 for the lesson. Every step has one. Steps in a row share a
  picture when they speak about other parts of the same thing. query: 2 to 4
  ENGLISH words that name one thing as an encyclopedia does ("V8 engine cutaway",
  "pressurized water reactor diagram", not "power"). To explain how something is
  built ask for a "diagram", "cutaway" or "cross section"; one picture is a photo
  of the real thing. For the body ask for a "diagram". shows: in English, what
  must be seen on it. parts: up to 6 that one can point at; name: 1 to 3 words
  for the person; is: what it is and looks like, in English.
focus: names of the parts of its picture that this step speaks about, 0 to 3.
drawings: usually none. Only for what no picture shows, at most 2, each for one
  step, which then has the drawing instead of a picture ("picture": ""):
  "bars"     amounts to compare; every part also has "value", a number in one
             unit, and the amount with its unit as "note"
  "timeline" events in time; every part also has "when", at most 8 characters
  "cycle"    stages that repeat
  "flow"     stages one after another
  "layers"   things on top of each other, or outside to inside
  "tree"     a whole and its parts; a part has "parent": id
  "grid"     kinds of something side by side
  "orbits"   the first part in the middle, the others around it, near to far
    all of these: "parts": [{{"id": "a", "name": "1-3 words", "note": "up to 8
    words or empty", "icon": "...", "tone": "..."}}], 2 to 8 parts
  "compare"  two or three things by the same questions: "columns": [part, part],
    "rows": [{{"id": "r1", "name": "1-3 words", "cells": ["1-4 words", ...]}}],
    2 to 5 rows, one cell for each column
tone: plain|accent|warm|cool|faint, with a meaning; most parts are plain.
icon: one of {icons}; "" when none says what the part is.
quiz: 3 questions about why and how, not about names or numbers. right: the place
  of the right option, from 0, not always the same. The wrong ones are mistakes
  people really make. why: one sentence.
"""
_AGAIN = """\
You are a gifted teacher in the middle of a visual lesson about "{title}".
The step that was just read aloud, "{heading}": {say}
{how}
Language: {language}. 3 to 5 plain spoken sentences, no lists, symbols or formulas,
only facts you are sure of. The same picture stays on the screen.
Answer with JSON only: {{"title": "...", "say": "...",
"points": ["2 or 3 of at most 8 words each"]}}"""
_HOW = {
    "simpler": "The person did not understand it. Explain the same thing in a "
    "completely different way, as to a child of ten, with one everyday comparison.",
    "deeper": "The person wants to know more about exactly this. Go one level "
    "deeper: why it is so, and one surprising detail. Do not repeat what was said.",
}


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


def retell(lesson: Lesson, step: Step, how: Retelling) -> Step:
    """The same step in other words, or one that goes on from it."""
    from core import gemini

    prompt = _AGAIN.format(
        title=lesson.title,
        heading=step.title,
        say=step.say,
        how=_HOW[how],
        language=lesson.language,
    )
    answer = gemini.as_json(prompt, tier=gemini.FAST, timeout_ms=20_000)
    if not isinstance(answer, dict) or not (say := words(answer.get("say"), 1200)):
        raise LessonError("the model did not answer")
    title = words(answer.get("title"), 90) or step.title
    return replace(step, title=title, say=say, points=_points(answer.get("points")))


def _points(raw: Any) -> tuple[str, ...]:
    found = [words(one, 90) for one in raw[:4]] if isinstance(raw, list) else []
    return tuple(filter(None, found))[:3]


def _named(raw: Any, most: int) -> list[tuple[str, Any]]:
    return (
        [(str(name), one) for name, one in raw.items()][:most]
        if isinstance(raw, dict)
        else []
    )


def _wanted(one: Any) -> Wanted | None:
    if not isinstance(one, dict) or not (query := words(one.get("query"), 80)):
        return None
    raw = one.get("parts")
    parts = {
        words(part.get("name"), 40): words(part.get("is"), 120)
        for part in (raw[:6] if isinstance(raw, list) else ())
        if isinstance(part, dict)
    }
    known = tuple((name, what or name) for name, what in parts.items() if name)
    return Wanted(query, words(one.get("shows"), 200), known)


def _quiz(raw: Any) -> tuple[Question, ...]:
    questions = []
    for one in raw[:5] if isinstance(raw, list) else ():
        if not isinstance(one, dict) or not isinstance(one.get("options"), list):
            continue
        text, right = words(one.get("question"), 240), one.get("right")
        options = tuple(words(option, 160) for option in one["options"][:4])
        if (
            text
            and len(set(options)) == len(options) >= 2
            and all(options)
            and type(right) is int
            and 0 <= right < len(options)
        ):
            questions.append(Question(text, options, right, words(one.get("why"), 300)))
    return tuple(questions)


def read(answer: Any, topic: str, language: str) -> Lesson:
    if not isinstance(answer, dict):
        raise LessonError("the model gave no lesson")
    drawings = {name: draw(one) for name, one in _named(answer.get("drawings"), 4)}
    pictures = {name: _wanted(one) for name, one in _named(answer.get("pictures"), 5)}
    steps: list[Step] = []
    raw = answer.get("steps")
    for one in raw[:MOST] if isinstance(raw, list) else ():
        if not isinstance(one, dict) or not (say := words(one.get("say"), 1200)):
            continue
        shapes = drawings.get(str(one.get("drawing")), ())
        picture = pictures.get(str(one.get("picture")))
        if not shapes and not picture and steps:
            # Nothing to look at explains nothing: what was there stays.
            shapes, picture = steps[-1].shapes, steps[-1].picture
        known = {shape.id for shape in shapes}
        known |= {name for name, _ in picture.parts} if picture else set()
        focus = one.get("focus")
        focus = (
            [f for f in map(str, focus) if f in known]
            if isinstance(focus, list)
            else []
        )
        steps.append(
            Step(
                title=words(one.get("title"), 90),
                say=say,
                shapes=shapes,
                focus=tuple(dict.fromkeys(focus)),
                picture=picture,
                points=_points(one.get("points")),
            )
        )
    if len(steps) < FEWEST:
        raise LessonError("the model gave too few steps")
    title = words(answer.get("title"), 120) or words(topic, 120)
    return Lesson(title, language, tuple(steps), _quiz(answer.get("quiz")))
