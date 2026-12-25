"""A lesson as data: steps, each with one drawing, the parts it is about, and
the words spoken while exactly that is on the screen.

Drawings are made of shapes on a sheet of 1000 by 600, so every interface can
paint them the same way without knowing what they are about.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

WIDTH, HEIGHT = 1000.0, 600.0

ShapeKind = Literal["box", "pill", "ellipse", "polygon", "line", "arrow", "text"]
Tone = Literal["plain", "accent", "warm", "cool", "faint"]
# Small pictures that every interface has. Another name is left out.
ICONS = frozenset(
    "zap flame droplet wind sun moon snowflake thermometer heart brain eye ear hand "
    "user users leaf sprout dna microscope flask-conical atom magnet battery plug cpu "
    "server database cloud wifi radio lock key shield mail file folder globe map-pin "
    "car plane ship rocket cog wrench factory building house coins clock book music "
    "camera bug fish egg mountain lightbulb recycle utensils pill bone "
    "gauge fuel search arrow-up arrow-down".split()
)
Playing = Literal["preparing", "playing", "paused", "finished"]


@dataclass(frozen=True)
class Shape:
    """`points` are x, y pairs. Box, pill, ellipse and text have two: the upper left
    and the lower right corner."""

    id: str
    kind: ShapeKind
    points: tuple[float, ...]
    text: str = ""
    note: str = ""
    tone: Tone = "plain"
    icon: str = ""  # one of ICONS, drawn with the name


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
    shows: str = ""  # what must be seen on it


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
