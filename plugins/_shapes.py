"""3D models made of simple shapes, for the hologram of the Holo Desk.

A model is plain data that a language model can write and anybody can change:

    {"name": "Robot", "parts": [
        {"name": "head", "shape": "box", "size": [1, 1, 1], "at": [0, 2, 0],
         "turn": [0, 20, 0], "color": "#7fd4ff"}]}

x goes to the viewer's right, y up and z towards the viewer. `clean` takes
only what can be drawn; nothing of a model is ever run as a program.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

import numpy as np

SHAPES = ("box", "ball", "dome", "tube", "cone", "ring", "turned", "plate")
MAX_PARTS = 80
FACES = 2600  # of the whole model: every picture draws them all anew
COLOR = "#3fd0ec"

ASK = """You design 3D models out of simple shapes. Answer with ONE JSON object and nothing else:
{"name": "short name in the user's language", "parts": [ ... ]}

A part: {"name": "...", "shape": "...", "size": [w, h, d], "at": [x, y, z], "turn": [x, y, z], "color": "#rrggbb"}
x is right, y is up, z is towards the viewer; the front of the thing looks along +z. "at" is the
middle of the part, "turn" is in degrees around x, then y, then z. The whole model is about 4 units high.
Shapes (each fills its size):
- "box", "ball" (stretched by size: egg, disc, eye), "dome" (the upper half of a ball)
- "tube" (a cylinder standing along y), "cone" (point up; "top": 0..1 cuts the point off, "sides": 4 makes a pyramid)
- "ring" (lies flat, "thick": 0.05..0.9 is the thickness of its tube)
- "turned": a profile turned around y, for vases, bottles, chess pieces, shells and masks. "points": [[radius, height], ...]
  from the bottom to the top in units, no size. "smooth": true rounds the profile (faces, vases, bottles). "arc": 180 keeps only the half that faces the viewer (a mask, a shield).
- "plate": a flat outline with a thickness, for wings, blades, ears, stars, letters. "points": [[x, y], ...] in units
  around the outline, "thick": its depth.
"mirror": true adds the same part on the other side (x becomes -x): use it for eyes, arms, wheels, ears.
Make it recognisable at once: right proportions, 12 to 40 parts, the parts touch or overlap, details that
everybody expects of the thing, fitting colours. Small parts on a surface must stick out of it.
"""


def _number(value, default: float, low: float = -100.0, high: float = 100.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number)) if math.isfinite(number) else default


def _three(value, default: float, low: float = -100.0) -> list[float]:
    if isinstance(value, (int, float)):
        value = [value] * 3
    if not isinstance(value, (list, tuple)):
        value = []
    value = [*value, default, default, default][:3]
    high = 100.0 if low > -1000 else 100000.0
    return [round(_number(v, default, low, high), 4) for v in value]


def color(value, default: str = COLOR) -> str:
    text = str(value or "").strip()
    if re.fullmatch(r"#[0-9a-fA-F]{6}", text):
        return text.lower()
    if re.fullmatch(r"#[0-9a-fA-F]{3}", text):
        return "#" + "".join(c * 2 for c in text[1:]).lower()
    return default


def clean(model) -> dict:
    """Only what can be drawn of `model`. {} when nothing is left."""
    if not isinstance(model, dict):
        return {}
    parts = []
    rows = model.get("parts")
    for i, row in enumerate(rows if isinstance(rows, list) else []):
        if len(parts) >= MAX_PARTS:
            break
        if not isinstance(row, dict) or row.get("shape") not in SHAPES:
            continue
        part = {
            "name": str(row.get("name") or f"part {i + 1}")[:40],
            "shape": row["shape"],
            "size": _three(row.get("size"), 1.0, 0.01),
            "at": _three(row.get("at"), 0.0),
            "turn": _three(row.get("turn"), 0.0, -1000.0),
            "color": color(row.get("color")),
        }
        if row["shape"] in ("turned", "plate"):
            points = [
                [round(_number(q[0], 0.0), 4), round(_number(q[1], 0.0), 4)]
                for q in (row.get("points") or [])
                if isinstance(q, (list, tuple)) and len(q) >= 2
            ][:48]
            if len(points) < (2 if row["shape"] == "turned" else 3):
                continue
            part["points"] = points
            del part["size"]
        if row["shape"] in ("ring", "plate"):
            thick = 0.25 if row["shape"] == "ring" else 0.15
            part["thick"] = _number(row.get("thick"), thick, 0.01, 20.0)
        if row["shape"] == "turned":
            part["arc"] = _number(row.get("arc"), 360.0, 10.0, 360.0)
            if row.get("smooth") is True:
                part["smooth"] = True
        if row["shape"] == "cone":
            part["top"] = _number(row.get("top"), 0.0, 0.0, 1.0)
            part["sides"] = int(_number(row.get("sides"), 0, 0, 24))
        if row.get("mirror") is True:
            part["mirror"] = True
        parts.append(part)
    if not parts:
        return {}
    return {"name": str(model.get("name") or "3D")[:60], "parts": parts}


# ── the surfaces ─────────────────────────────────────────────────────────────


def _lathe(profile, around: int, arc: float = 360.0):
    """Corners and four-cornered faces of a profile turned around y."""
    whole = arc >= 359.9
    n = around if whole else around + 1
    # the middle of a part of a turn looks at the viewer (+z)
    angles = np.radians(np.linspace(-arc / 2, arc / 2, around + 1)[:n])
    rows = [
        np.c_[r * np.sin(angles), np.full(n, y), r * np.cos(angles)] for r, y in profile
    ]
    faces = []
    for i in range(len(profile) - 1):
        for k in range(around):
            j = (k + 1) % n
            a, b = i * n, (i + 1) * n
            faces.append([a + k, a + j, b + j, b + k])
    return np.concatenate(rows), faces


def _rounded(profile, steps: int = 4) -> list:
    """A soft line through the same points (Catmull-Rom)."""
    p = np.asarray([profile[0], *profile, profile[-1]], float)
    out = []
    for a, b, c, d in zip(p, p[1:], p[2:], p[3:]):
        for t in np.arange(steps) / steps:
            q = b + 0.5 * t * (
                c - a + t * (2 * a - 5 * b + 4 * c - d + t * (3 * (b - c) + d - a))
            )
            out.append((max(0.0, q[0]), q[1]))
    return [*out, tuple(profile[-1])]


def _triangles(outline) -> list[list[int]]:
    """An outline without holes cut into triangles (ear clipping)."""
    pts = np.asarray(outline, float)
    x, y = pts[:, 0], pts[:, 1]
    area = float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))
    left = list(range(len(pts)))
    if area < 0:
        left.reverse()

    def side(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    out = []
    while len(left) > 3:
        for i in range(len(left)):
            ia, ib, ic = left[i - 1], left[i], left[(i + 1) % len(left)]
            a, b, c = pts[ia], pts[ib], pts[ic]
            if side(a, b, c) <= 1e-12:
                continue
            if any(
                side(a, b, pts[k]) >= 0
                and side(b, c, pts[k]) >= 0
                and side(c, a, pts[k]) >= 0
                for k in left
                if k not in (ia, ib, ic)
            ):
                continue
            out.append([ia, ib, ic])
            left.pop(i)
            break
        else:  # an outline that crosses itself: a fan is better than nothing
            break
    out += [[left[0], left[k], left[k + 1]] for k in range(1, len(left) - 1)]
    return out


def _surface(part: dict, fine: int):
    """(corners, faces, closed) of one part around its own middle."""
    shape = part["shape"]
    half = [(math.sin(a), math.cos(a)) for a in np.linspace(math.pi, 0, fine // 2 + 1)]
    closed = True
    if shape == "box":
        verts, faces = [], []
        for axis in range(3):
            for end in (-0.5, 0.5):
                a = len(verts)
                for u, v in ((-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)):
                    # turned the same way round on every side
                    p = [0.0, 0.0, 0.0]
                    p[axis], p[(axis + 1) % 3], p[(axis + 2) % 3] = end, u, v
                    verts.append(p)
                face = [a, a + 1, a + 2, a + 3]
                faces.append(face if end > 0 else face[::-1])
        verts = np.array(verts)
    elif shape == "ball":
        verts, faces = _lathe([(r / 2, y / 2) for r, y in half], fine)
    elif shape == "dome":
        arch = [(math.cos(a) / 2, math.sin(a) - 0.5) for a in np.linspace(0, math.pi / 2, max(3, fine // 3))]
        verts, faces = _lathe([(0, -0.5), *arch], fine)
    elif shape == "tube":
        verts, faces = _lathe([(0, -0.5), (0.5, -0.5), (0.5, 0.5), (0, 0.5)], fine)
    elif shape == "cone":
        top = part.get("top", 0.0) / 2
        sides = part.get("sides") or 0
        around = sides if sides >= 3 else fine
        verts, faces = _lathe([(0, -0.5), (0.5, -0.5), (top, 0.5), (0, 0.5)], around)
        if around == 4:  # a pyramid stands with a side to the viewer, not an edge
            verts = verts @ np.array([[1, 0, -1], [0, 1, 0], [1, 0, 1]])
    elif shape == "ring":
        tube = min(0.24, part["thick"] / 4)
        around = max(6, fine // 2)
        verts, faces = _lathe(
            [
                (0.5 - tube + tube * math.cos(a), math.sin(a) / 2)
                for a in np.linspace(0, 2 * math.pi, around + 1)
            ],
            fine,
        )
    elif shape == "turned":
        profile = part["points"]
        if part.get("smooth") and len(profile) > 2:
            profile = _rounded(profile)
        verts, faces = _lathe([(abs(r), y) for r, y in profile], fine, part["arc"])
        ends = part["points"][0][0], part["points"][-1][0]
        closed = part["arc"] >= 359.9 and max(map(abs, ends)) < 1e-6
    else:  # plate
        pts = np.asarray(part["points"], float)
        n, d = len(pts), part["thick"] / 2
        verts = np.concatenate([np.c_[pts, np.full(n, d)], np.c_[pts, np.full(n, -d)]])
        faces = [[a, b, c, c] for a, b, c in _triangles(pts)]
        faces += [[c + n, b + n, a + n, a + n] for a, b, c, _ in list(faces)]
        x, y = pts[:, 0], pts[:, 1]
        right_way = np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y) > 0
        for i in range(n):
            j = (i + 1) % n
            side = [i, i + n, j + n, j]
            faces.append(side if right_way else side[::-1])
    if "size" in part:
        verts = verts * np.asarray(part["size"])
    return verts, np.asarray(faces, np.int64), closed


def _turn(degrees) -> np.ndarray:
    a, b, c = np.radians(degrees)
    x = [[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]]
    y = [[math.cos(b), 0, math.sin(b)], [0, 1, 0], [-math.sin(b), 0, math.cos(b)]]
    z = [[math.cos(c), -math.sin(c), 0], [math.sin(c), math.cos(c), 0], [0, 0, 1]]
    return np.array(z) @ np.array(y) @ np.array(x)


def mesh(model: dict) -> dict:
    """The surface of a cleaned model: `verts`, `faces` (four corners each, a
    triangle names its last twice), `part` and `closed` of every face."""
    count = sum(2 if p.get("mirror") else 1 for p in model["parts"])
    fine = max(8, min(24, int(math.sqrt(2 * FACES / max(1, count))) // 2 * 2))
    verts, faces, owner, closed = [], [], [], []
    base = 0
    for i, part in enumerate(model["parts"]):
        v, f, shut = _surface(part, fine)
        v = v @ _turn(part["turn"]).T + np.asarray(part["at"])
        for side in (1, -1) if part.get("mirror") else (1,):
            corners = v * [side, 1, 1]
            a, b, c = corners[f[:, 0]], corners[f[:, 1]], corners[f[:, 2]]
            d = corners[f[:, 3]]
            volume = np.sum(np.cross(a, b) * c) + np.sum(np.cross(a, c) * d)
            # every face of a closed part looks outwards
            faces.append((f[:, ::-1] if shut and volume < 0 else f) + base)
            verts.append(corners)
            owner.append(np.full(len(f), i))
            closed.append(np.full(len(f), shut))
            base += len(corners)
    return {
        "verts": np.concatenate(verts),
        "faces": np.concatenate(faces),
        "part": np.concatenate(owner),
        "closed": np.concatenate(closed),
    }


def split(m: dict, size: float, most: int) -> dict:
    """The same surface in faces no longer than `size` (longer when there would
    be more than `most`). Faces are drawn one after another, the farthest
    first; only among small ones is "the farthest" right for every point."""
    c = m["verts"][m["faces"]]
    wide = np.maximum(
        np.linalg.norm(c[:, 1] - c[:, 0], axis=1),
        np.linalg.norm(c[:, 2] - c[:, 3], axis=1),
    )
    tall = np.maximum(
        np.linalg.norm(c[:, 3] - c[:, 0], axis=1),
        np.linalg.norm(c[:, 2] - c[:, 1], axis=1),
    )
    while True:
        across = np.maximum(1, np.ceil(wide / size)).astype(int)
        up = np.maximum(1, np.ceil(tall / size)).astype(int)
        if (across * up).sum() <= max(most, len(c)) or size > 4:
            break
        size *= 1.15
    verts, faces, rows, base = [], [], [], 0
    for n, k in {(int(a), int(b)) for a, b in zip(across, up)}:
        some = np.flatnonzero((across == n) & (up == k))
        u = np.tile(np.linspace(0, 1, n + 1), k + 1)[None, :, None]
        v = np.repeat(np.linspace(0, 1, k + 1), n + 1)[None, :, None]
        q = c[some][:, :, None, :]
        grid = (q[:, 0] * (1 - u) + q[:, 1] * u) * (1 - v)
        grid += (q[:, 3] * (1 - u) + q[:, 2] * u) * v
        first = (np.arange(k)[:, None] * (n + 1) + np.arange(n)).ravel()
        cell = np.c_[first, first + 1, first + n + 2, first + n + 1]
        starts = base + np.arange(len(some)) * (n + 1) * (k + 1)
        verts.append(grid.reshape(-1, 3))
        faces.append((cell[None] + starts[:, None, None]).reshape(-1, 4))
        rows.append(np.repeat(some, n * k))
        base += verts[-1].shape[0]
    rows = np.concatenate(rows)
    return {
        "verts": np.concatenate(verts),
        "faces": np.concatenate(faces),
        "part": m["part"][rows],
        "closed": m["closed"][rows],
    }


# ── changing and keeping ─────────────────────────────────────────────────────


def find(model: dict, name: str) -> list[int]:
    """The parts meant by `name`: the same name, else those that contain it."""
    name = " ".join(str(name or "").lower().split())
    if not name:
        return []
    names = [p["name"].lower() for p in model["parts"]]
    return [i for i, n in enumerate(names) if n == name] or [
        i for i, n in enumerate(names) if name in n or n in name
    ]


def change(model: dict, which: list[int], **what) -> dict:
    """A copy with the parts `which` changed: `color`, `scale` (times), `move`
    ([x, y, z]), `turn` (degrees to add) or `remove`."""
    new = json.loads(json.dumps(model))
    if what.get("remove"):
        new["parts"] = [p for i, p in enumerate(new["parts"]) if i not in which]
        return clean(new)
    times = _number(what.get("scale"), 1.0, 0.05, 20.0)
    for i in which:
        part = new["parts"][i]
        if what.get("color"):
            part["color"] = color(what["color"], part["color"])
        if times != 1.0:
            if "size" in part:
                part["size"] = [v * times for v in part["size"]]
            else:
                part["points"] = [[a * times, b * times] for a, b in part["points"]]
                if "thick" in part:
                    part["thick"] *= times
        for key in ("move", "turn"):
            if what.get(key):
                add = _three(what[key], 0.0)
                place = "at" if key == "move" else "turn"
                part[place] = [a + b for a, b in zip(part[place], add)]
    return clean(new)


def write_obj(model: dict, path: Path) -> None:
    """The model for other 3D programs and printers: an .obj and its colours."""
    m = mesh(model)
    paint = path.with_suffix(".mtl")
    lines = [f"mtllib {paint.name}"]
    lines += [f"v {x:.5f} {y:.5f} {z:.5f}" for x, y, z in m["verts"]]
    last = -1
    for face, owner in zip(m["faces"] + 1, m["part"]):
        if owner != last:
            last = owner
            lines += [f"o part{owner + 1}", f"usemtl part{owner + 1}"]
        corners = list(dict.fromkeys(face.tolist()))
        if len(corners) >= 3:
            lines.append("f " + " ".join(map(str, corners)))
    colors = []
    for i, part in enumerate(model["parts"], 1):
        rgb = [int(part["color"][k : k + 2], 16) / 255 for k in (1, 3, 5)]
        colors += [f"newmtl part{i}", "Kd " + " ".join(f"{c:.4f}" for c in rgb)]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    paint.write_text("\n".join(colors) + "\n", encoding="utf-8")


def read_obj(path: Path) -> dict:
    """The surface of an .obj file, as `mesh` gives it. {} when it has none."""
    verts, faces = [], []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("v "):
            verts.append([float(x) for x in line.split()[1:4]])
        elif line.startswith("f "):
            idx = [int(tok.split("/")[0]) for tok in line.split()[1:]]
            idx = [i - 1 if i > 0 else len(verts) + i for i in idx]
            if len(idx) == 4:
                faces.append(idx)
            else:
                faces += [
                    [idx[0], idx[k], idx[k + 1], idx[k + 1]]
                    for k in range(1, len(idx) - 1)
                ]
    if not verts or not faces:
        return {}
    verts, faces = np.array(verts, float), np.array(faces, np.int64)
    faces = faces[((faces >= 0) & (faces < len(verts))).all(axis=1)]
    if not len(faces):
        return {}
    none = np.zeros(len(faces), np.int64)
    return {"verts": verts, "faces": faces, "part": none, "closed": none.astype(bool)}


def edges(faces: np.ndarray) -> np.ndarray:
    """Every line of the faces once."""
    e = np.concatenate([faces[:, [k, (k + 1) % 4]] for k in range(4)])
    e = np.sort(e[e[:, 0] != e[:, 1]], axis=1)
    return np.unique(e, axis=0)
