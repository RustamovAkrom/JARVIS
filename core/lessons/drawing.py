"""Turns a description of a drawing into shapes.

A model is good at saying what belongs together and bad at placing it, so for
the usual diagrams it only names the parts and the places are computed here.
Only `drawing` (a cross-section, an organ) has places of its own.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from itertools import pairwise
from typing import Any, get_args

from core.lessons.model import HEIGHT, ICONS, WIDTH, Shape, ShapeKind, Tone

MOST_PARTS = 12
MOST_SHAPES = 40
_GAP = 46.0
_EDGE = 20.0

Part = dict[str, Any]


def words(value: Any, most: int) -> str:
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        return ""
    return " ".join(str(value).split())[:most]


def draw(description: Any) -> tuple[Shape, ...]:
    """Nothing when the description makes no sense: a step without a drawing is
    better than one with a wrong drawing."""
    if not isinstance(description, dict):
        return ()
    kind = description.get("kind")
    if kind == "drawing":
        return _free(description.get("shapes"))
    if kind == "compare":
        return _compare(description)
    place = _KINDS.get(kind) if isinstance(kind, str) else None
    parts = _parts(description.get("parts"))
    return tuple(place(parts)) if place and parts else ()


def _parts(raw: Any) -> list[Part]:
    parts: list[Part] = []
    known: set[str] = set()
    for one in raw if isinstance(raw, list) else ():
        if not isinstance(one, dict):
            continue
        name = words(one.get("name"), 60)
        id = words(one.get("id"), 40) or name
        if name and id not in known and len(parts) < MOST_PARTS:
            known.add(id)
            parts.append(
                {
                    "id": id,
                    "name": name,
                    "note": words(one.get("note"), 90),
                    "parent": words(one.get("parent"), 40),
                    "icon": _icon(one),
                    "tone": _tone(one),
                    "when": words(one.get("when"), 24),
                    "value": one.get("value"),
                }
            )
    return parts


def _icon(one: dict) -> str:
    icon = one.get("icon")
    return icon if isinstance(icon, str) and icon in ICONS else ""


def _tone(one: dict) -> Tone:
    tone = one.get("tone")
    return tone if isinstance(tone, str) and tone in get_args(Tone) else "plain"


def _box(
    part: Part, x: float, y: float, w: float, h: float, kind: ShapeKind = "box"
) -> Shape:
    return Shape(
        part["id"],
        kind,
        (x, y, x + w, y + h),
        part["name"],
        part["note"],
        part["tone"],
        part["icon"],
    )


def _middle(box: Shape) -> tuple[float, float]:
    left, top, right, bottom = box.points
    return (left + right) / 2, (top + bottom) / 2


def _edge(box: Shape, towards: tuple[float, float]) -> tuple[float, float]:
    """Where the way from the middle of the box to a point leaves the box."""
    x, y = _middle(box)
    dx, dy = towards[0] - x, towards[1] - y
    w, h = box.points[2] - x + 6, box.points[3] - y + 6
    share = min(w / abs(dx) if dx else math.inf, h / abs(dy) if dy else math.inf)
    return (x + dx * share, y + dy * share) if share < 1 else (x, y)


def _join(a: Shape, b: Shape, kind: ShapeKind = "arrow") -> Shape:
    start, end = _edge(a, _middle(b)), _edge(b, _middle(a))
    return Shape(f"{a.id}>{b.id}", kind, (*start, *end), tone="faint")


def _rows(count: int) -> list[int]:
    """How many boxes stand in each row."""
    if count <= 4:
        return [count]
    rows = math.ceil(count / 4)
    each, more = divmod(count, rows)
    return [each + (row < more) for row in range(rows)]


def _placed(parts: list[Part], snake: bool) -> list[Shape]:
    rows = _rows(len(parts))
    height = min(170.0, (HEIGHT - 2 * _EDGE - _GAP * (len(rows) - 1)) / len(rows))
    used = height * len(rows) + _GAP * (len(rows) - 1)
    across = rows[0]
    width = (WIDTH - 2 * _EDGE - _GAP * (across - 1)) / across
    width = min(width, 300.0)
    left = (WIDTH - width * across - _GAP * (across - 1)) / 2
    boxes, at = [], 0
    for row, count in enumerate(rows):
        y = (HEIGHT - used) / 2 + row * (height + _GAP)
        for place in range(count):
            # A way that turns at the end of a row never crosses a box.
            column = across - 1 - place if snake and row % 2 else place
            x = left + column * (width + _GAP)
            boxes.append(_box(parts[at], x, y, width, height))
            at += 1
    return boxes


def _flow(parts: list[Part]) -> list[Shape]:
    boxes = _placed(parts, snake=True)
    return boxes + [_join(a, b) for a, b in pairwise(boxes)]


def _grid(parts: list[Part]) -> list[Shape]:
    return _placed(parts, snake=False)


def _cycle(parts: list[Part]) -> list[Shape]:
    if len(parts) < 3:
        return _flow(parts)
    parts = parts[:8]
    w, h = (230.0, 116.0) if len(parts) <= 6 else (190.0, 100.0)
    rx, ry = WIDTH / 2 - _EDGE - w / 2, HEIGHT / 2 - _EDGE - h / 2
    boxes = []
    for i, part in enumerate(parts):
        angle = 2 * math.pi * i / len(parts) - math.pi / 2
        x = WIDTH / 2 + rx * math.cos(angle)
        y = HEIGHT / 2 + ry * math.sin(angle)
        boxes.append(_box(part, x - w / 2, y - h / 2, w, h, "pill"))
    return boxes + [_join(a, b) for a, b in zip(boxes, boxes[1:] + boxes[:1])]


def _layers(parts: list[Part]) -> list[Shape]:
    parts = parts[:8]
    gap = 10.0
    height = min(100.0, (HEIGHT - 2 * _EDGE + gap) / len(parts) - gap)
    top = (HEIGHT - len(parts) * (height + gap) + gap) / 2
    return [
        _box(part, 140, top + i * (height + gap), WIDTH - 280, height)
        for i, part in enumerate(parts)
    ]


def _tree(parts: list[Part]) -> list[Shape]:
    ids = {part["id"] for part in parts}
    under: dict[str, list[Part]] = {}
    for i, part in enumerate(parts):
        parent = part["parent"] if part["parent"] in ids else ""
        # Whatever is not told apart belongs to the first one.
        under.setdefault(parent or ("" if i == 0 else parts[0]["id"]), []).append(part)
    rows: list[list[Part]] = []
    row, seen = under.get("", []), set()
    while row and len(rows) < 4:
        rows.append(row)
        seen |= {part["id"] for part in row}
        row = [
            child
            for part in row
            for child in under.get(part["id"], ())
            if child["id"] not in seen
        ]
    if sum(map(len, rows)) < len(parts) or max(map(len, rows)) > 6:
        return _grid(parts)
    height = min(130.0, (HEIGHT - 2 * _EDGE) / len(rows) - _GAP)
    boxes: dict[str, Shape] = {}
    for depth, row in enumerate(rows):
        room = (WIDTH - 2 * _EDGE) / len(row)
        width = min(280.0, room - 20)
        y = _EDGE + depth * (HEIGHT - 2 * _EDGE - height) / max(1, len(rows) - 1)
        for i, part in enumerate(row):
            x = _EDGE + room * (i + 0.5) - width / 2
            boxes[part["id"]] = _box(part, x, y, width, height)
    joins = [
        _join(boxes[parent], boxes[child["id"]], "line")
        for parent, children in under.items()
        if parent
        for child in children
    ]
    return [*boxes.values(), *joins]


def _orbits(parts: list[Part]) -> list[Shape]:
    """The first part in the middle, the others around it, near to far."""
    centre, around = parts[0], parts[1:10]
    cx, cy = WIDTH / 2, HEIGHT / 2
    rings, bodies = [], []
    for i, part in enumerate(around):
        share = (i + 1) / len(around)
        rx, ry = 95 + (WIDTH / 2 - 160) * share, 66 + (HEIGHT / 2 - 116) * share
        ring = (cx - rx, cy - ry, cx + rx, cy + ry)
        rings.append(Shape(f"{part['id']} ring", "ellipse", ring, tone="faint"))
        angle = math.radians(-35 + i * 137.5)  # neighbours stand far apart
        x, y = cx + rx * math.cos(angle), cy + ry * math.sin(angle)
        body = (x - 17, y - 17, x + 17, y + 17)
        tone = part["tone"] if part["tone"] != "plain" else "cool"
        bodies.append(Shape(part["id"], "ellipse", body, tone=tone))
        label = (x - 85, y + 19, x + 85, y + 47)
        bodies.append(Shape(part["id"], "text", label, part["name"]))
    sun = (cx - 62, cy - 48, cx + 62, cy + 48)
    return [*rings, Shape(centre["id"], "ellipse", sun, centre["name"], "", "warm")] + (
        bodies
    )


def _timeline(parts: list[Part]) -> list[Shape]:
    """Along a line, the texts above and below it in turn."""
    if len(parts) < 2:
        return _flow(parts)
    parts = parts[:8]
    middle, room = HEIGHT / 2, (WIDTH - 2 * _EDGE) / len(parts)
    side = (len(parts) + 1) // 2  # so many above, as many or one less below
    width = min(300.0, (WIDTH - 2 * _EDGE + 12) / side - 12)
    lefts = [_EDGE + room * (i + 0.5) - width / 2 for i in range(len(parts))]
    # Pushed apart from the left, then back in from the right.
    for i in range(len(parts)):
        lefts[i] = max(lefts[i], lefts[i - 2] + width + 12 if i > 1 else _EDGE)
    for i in reversed(range(len(parts))):
        most = (
            lefts[i + 2] - width - 12 if i + 2 < len(parts) else WIDTH - _EDGE - width
        )
        lefts[i] = min(lefts[i], most)
    shapes = [Shape("line of time", "arrow", (_EDGE, middle, WIDTH - _EDGE, middle))]
    for i, part in enumerate(parts):
        x = _EDGE + room * (i + 0.5)
        above = i % 2 == 0
        top = 60.0 if above else HEIGHT - 60 - 160
        near, far = (top + 160, middle - 14) if above else (top, middle + 14)
        shapes.append(
            Shape(f"{part['id']} stem", "line", (x, near, x, far), tone="faint")
        )
        shapes.append(_box(part, lefts[i], top, width, 160))
        dot = (x - 13, middle - 13, x + 13, middle + 13)
        shapes.append(Shape(part["id"], "ellipse", dot, tone="accent"))
        if part["when"]:
            y = middle + 18 if above else middle - 50
            wide = min(150.0, room - 6) / 2
            at = (x - wide, y, x + wide, y + 32)
            shapes.append(Shape(part["id"], "text", at, part["when"]))
    return shapes


def _bars(parts: list[Part]) -> list[Shape]:
    """How much, as lengths that start at the same line."""
    values = [part["value"] for part in parts]
    if not all(
        isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v < 1e15
        for v in values
    ) or not (most := max(values)):
        return _grid(parts)
    height = min(84.0, (HEIGHT - 2 * _EDGE) / len(parts) - 18)
    top = (HEIGHT - len(parts) * (height + 18) + 18) / 2
    shapes, start, longest = [], 300.0, WIDTH - 300 - 190
    for i, part in enumerate(parts):
        y = top + i * (height + 18)
        end = start + max(6.0, longest * part["value"] / most)
        tone = part["tone"] if part["tone"] not in ("plain", "faint") else "accent"
        name = (_EDGE, y, start - 14, y + height)
        shapes += [
            Shape(part["id"], "text", name, part["name"], icon=part["icon"]),
            Shape(part["id"], "box", (start, y, end, y + height), tone=tone),
        ]
        if part["note"]:
            text = (end + 8, y, end + 182, y + height)
            shapes.append(Shape(part["id"], "text", text, part["note"]))
    return shapes


def _compare(description: dict) -> tuple[Shape, ...]:
    """Two or three things in columns, with the same questions in the rows."""
    heads = _parts(description.get("columns"))[:3]
    raw = description.get("rows")
    rows = []
    for one in raw[:5] if isinstance(raw, list) else ():
        cells = one.get("cells") if isinstance(one, dict) else None
        if not isinstance(cells, list) or len(cells) != len(heads):
            continue
        if part := _parts([one]):
            rows.append((part[0], [words(cell, 60) for cell in cells]))
    if len(heads) < 2 or not rows:
        return ()
    side, gap = 210.0, 12.0
    width = (WIDTH - 2 * _EDGE - side) / len(heads) - gap
    height = min(100.0, (HEIGHT - 2 * _EDGE - 100) / len(rows) - gap)
    top = (HEIGHT - 100 - len(rows) * (height + gap)) / 2
    shapes: list[Shape] = []
    tones: tuple[Tone, ...] = ("accent", "warm", "cool")
    for column, head in enumerate(heads):
        x = _EDGE + side + gap + column * (width + gap)
        if head["tone"] == "plain":
            head["tone"] = tones[column]
        shapes.append(_box(head, x, top, width, 88, "pill"))
        for i, (part, cells) in enumerate(rows):
            y = top + 100 + i * (height + gap)
            at = (x, y, x + width, y + height)
            shapes.append(Shape(part["id"], "box", at, cells[column]))
    for i, (part, _) in enumerate(rows):
        y = top + 100 + i * (height + gap)
        at = (_EDGE, y, _EDGE + side, y + height)
        shapes.append(Shape(part["id"], "text", at, part["name"], icon=part["icon"]))
    return tuple(shapes)


_KINDS: dict[str, Callable[[list[Part]], list[Shape]]] = {
    "flow": _flow,
    "cycle": _cycle,
    "layers": _layers,
    "grid": _grid,
    "tree": _tree,
    "orbits": _orbits,
    "timeline": _timeline,
    "bars": _bars,
}
KINDS = (*_KINDS, "compare", "drawing")


def _free(raw: Any) -> tuple[Shape, ...]:
    shapes = []
    for i, one in enumerate(raw[:MOST_SHAPES] if isinstance(raw, list) else ()):
        if not isinstance(one, dict) or one.get("kind") not in get_args(ShapeKind):
            continue
        kind, points = one["kind"], one.get("points")
        if not isinstance(points, list) or not all(
            isinstance(p, (int, float)) and math.isfinite(p) for p in points
        ):
            continue
        least, most = (6, 60) if kind == "polygon" else (4, 4)
        if kind == "line":
            most = 60
        if len(points) % 2 or not least <= len(points) <= most:
            continue
        points = [
            min(HEIGHT if at % 2 else WIDTH, max(0.0, float(p)))
            for at, p in enumerate(points)
        ]
        text = words(one.get("name"), 60)
        if kind in ("box", "pill", "ellipse", "text"):
            (x1, x2), (y1, y2) = sorted(points[::2]), sorted(points[1::2])
            points = [x1, y1, x2, y2]
            if x2 - x1 < 4 or y2 - y1 < 4:
                continue
        if kind == "text" and not text:
            continue
        shapes.append(
            Shape(
                words(one.get("id"), 40) or f"shape {i}",
                kind,
                tuple(points),
                text,
                words(one.get("note"), 90),
                _tone(one),
                _icon(one),
            )
        )
    return tuple(shapes)
