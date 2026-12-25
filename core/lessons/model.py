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
Retelling = Literal["simpler", "deeper"]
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
class Mark:
    """A part on a picture, in thousandths of it: left, top, right, bottom."""

    name: str
    box: tuple[int, int, int, int]


@dataclass(frozen=True)
class Wanted:
    """A picture to look for."""

    query: str
    shows: str = ""  # what must be seen on it
    # To point at: the name for the person, and what it is in English.
    parts: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Picture:
    """Somebody else's picture, with what must be said about it."""

    path: str
    title: str
    author: str
    license: str
    link: str  # the page that describes it
    width: int = 0
    height: int = 0
    marks: tuple[Mark, ...] = ()


@dataclass(frozen=True)
class Step:
    title: str
    say: str
    shapes: tuple[Shape, ...] = ()
    # What it is about: ids of shapes, or names of parts of the picture.
    focus: tuple[str, ...] = ()
    picture: Wanted | None = None
    points: tuple[str, ...] = ()  # the same in a few words, to be read


@dataclass(frozen=True)
class Question:
    """To check oneself after the lesson."""

    text: str
    options: tuple[str, ...]
    right: int  # its place in the options, from 0
    why: str


@dataclass(frozen=True)
class Lesson:
    title: str
    language: str
    steps: tuple[Step, ...]
    quiz: tuple[Question, ...] = ()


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
    pictures: tuple[Picture, ...] = ()  # the best first
    points: tuple[str, ...] = ()
    searching: bool = False  # its picture is still being looked for
    quiz: tuple[Question, ...] = ()  # only when it is over
