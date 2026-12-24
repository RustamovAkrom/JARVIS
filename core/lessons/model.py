"""A lesson as data: steps, each with one drawing, the parts it is about, and
the words spoken while exactly that is on the screen.

Drawings are made of shapes on a sheet of 1000 by 600, so every interface can
paint them the same way without knowing what they are about.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

WIDTH, HEIGHT = 1000.0, 600.0

ShapeKind = Literal["box", "ellipse", "polygon", "line", "arrow", "text"]
Tone = Literal["plain", "accent", "warm", "cool", "faint"]
Playing = Literal["preparing", "playing", "paused", "finished"]


@dataclass(frozen=True)
class Shape:
    """`points` are x, y pairs. Box, ellipse and text have two: the upper left
    and the lower right corner."""

    id: str
    kind: ShapeKind
    points: tuple[float, ...]
    text: str = ""
    note: str = ""
    tone: Tone = "plain"


@dataclass(frozen=True)
class Picture:
    """Somebody else's picture, with what must be said about it."""

    path: str
    title: str
    author: str
    license: str
    link: str  # the page that describes it


@dataclass(frozen=True)
class Step:
    title: str
    say: str
    shapes: tuple[Shape, ...] = ()
    focus: tuple[str, ...] = ()  # ids of the shapes it is about
    picture: str = ""  # what to look for


@dataclass(frozen=True)
class Lesson:
    title: str
    language: str
    steps: tuple[Step, ...]


@dataclass(frozen=True)
class View:
    """What an interface shows now. The next one replaces it."""

    title: str
    playing: Playing
    number: int = 0  # from 1; 0 while the lesson is being prepared
    count: int = 0
    heading: str = ""
    text: str = ""
    shapes: tuple[Shape, ...] = ()
    focus: tuple[str, ...] = ()
    picture: Picture | None = None
