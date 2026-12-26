"""How the Holo Desk looks: the colours, the glass, the line icons and the
drop with JARVIS's eyes. The same look as the window (desktop/crates/app/src/
look.rs, orb.rs), drawn with Qt. Nothing here knows about hands or data."""

from __future__ import annotations

import math
from functools import lru_cache

from core.qt.QtCore import QPointF, QRectF, Qt
from core.qt.QtGui import (
    QBrush,
    QColor,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)

CYAN = QColor(0x3F, 0xD0, 0xEC)
CYAN_DIM = QColor(0x2B, 0x7C, 0x8E)
TEXT = QColor(0xEF, 0xEF, 0xEC)
TEXT_DIM = QColor(0xA9, 0xB1, 0xB4)
GREEN = QColor(0x5F, 0xD3, 0x8D)
ORANGE = QColor(0xFF, 0xAB, 0x5E)
AMBER = QColor(0xF0, 0xB4, 0x29)
RED = QColor(0xFF, 0x7A, 0x70)

RADIUS = 20.0


def tone(color: QColor, alpha: float) -> QColor:
    """The colour at `alpha` (0..1)."""
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, alpha)))
    return c


def rounded(r: QRectF, radius: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(r, radius, radius)
    return path


def glass(
    p: QPainter,
    r: QRectF,
    radius: float,
    frost: QImage | None = None,
) -> None:
    """A sheet of glass at `r`, lit from above. `frost`: what is behind the
    whole window, blurred and darkened; without it (the panels float over the
    screen) the glass is plain and dark."""
    if frost is not None:
        brush = QBrush()
        brush.setTextureImage(frost)
    else:
        shade = QLinearGradient(r.topLeft(), r.bottomLeft())
        shade.setColorAt(0, QColor(34, 38, 41, 205))
        shade.setColorAt(1, QColor(16, 18, 20, 225))
        brush = QBrush(shade)
    p.fillPath(rounded(r, radius), brush)
    top = QRectF(r.left(), r.top(), r.width(), min(r.height(), 90.0))
    lit = QLinearGradient(top.topLeft(), top.bottomLeft())
    lit.setColorAt(0, QColor(255, 255, 255, 32))
    lit.setColorAt(0.7, QColor(255, 255, 255, 0))
    p.fillPath(rounded(top, radius), QBrush(lit))


_SPREAD = 26  # px round the sheet that the shadow takes


@lru_cache(maxsize=64)
def _shadow_tile(radius: int, lift: int) -> QImage:
    """The shadow of a small sheet: its corners are any sheet's corners, and
    its middle row and column stretch along the sides. Drawn once: strokes
    this wide round every panel would take half of each frame."""
    side = 2 * (_SPREAD + radius) + 2
    tile = QImage(side, side, QImage.Format.Format_ARGB32_Premultiplied)
    tile.fill(Qt.GlobalColor.transparent)
    p = QPainter(tile)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    sheet = QRectF(_SPREAD, _SPREAD, 2 * radius + 2, 2 * radius + 2)
    p.setPen(Qt.PenStyle.NoPen)
    for i in range(11):
        grow = 1 + 2.2 * i
        p.setBrush(QBrush(QColor(0, 0, 0, 9 + lift)))
        p.drawPath(rounded(sheet.adjusted(-grow, -grow, grow, grow), radius + grow))
    p.end()
    return tile


def shadow(p: QPainter, r: QRectF, radius: float, lift: float) -> None:
    """A soft shadow round the sheet, deeper as it rises. Only what the glass
    does not cover is drawn."""
    tile = _shadow_tile(max(1, round(radius)), round(4 * max(0.0, min(1.0, lift))))
    side = tile.width()
    k = (side - 2) // 2
    out = r.adjusted(-_SPREAD, -_SPREAD, _SPREAD, _SPREAD).translated(0, 3 + 5 * lift)
    x0, y0 = round(out.left()), round(out.top())
    x1, y1 = round(out.right()) - k, round(out.bottom()) - k
    if x1 <= x0 + k or y1 <= y0 + k:
        return
    wide, high = x1 - x0 - k, y1 - y0 - k
    edge = _SPREAD + 6
    for tx, ty, tw, th, sx, sy, sw, sh in (
        (x0, y0, k, k, 0, 0, k, k),
        (x1, y0, k, k, k + 2, 0, k, k),
        (x0, y1, k, k, 0, k + 2, k, k),
        (x1, y1, k, k, k + 2, k + 2, k, k),
        (x0 + k, y0, wide, edge, k, 0, 1, edge),
        (x0 + k, y1 + k - edge, wide, edge, k, side - edge, 1, edge),
        (x0, y0 + k, edge, high, 0, k, edge, 1),
        (x1 + k - edge, y0 + k, edge, high, side - edge, k, edge, 1),
    ):
        p.drawImage(QRectF(tx, ty, tw, th), tile, QRectF(sx, sy, sw, sh))


def rim(p: QPainter, r: QRectF, radius: float, color: QColor | None = None) -> None:
    """The edge of the glass: light above, fading below; or one colour."""
    p.setBrush(Qt.BrushStyle.NoBrush)
    if color is not None:
        p.setPen(QPen(tone(color, 0.22), 6))
        p.drawRoundedRect(r, radius, radius)
        p.setPen(QPen(color, 1.8))
    else:
        edge = QLinearGradient(r.topLeft(), r.bottomLeft())
        edge.setColorAt(0, QColor(255, 255, 255, 92))
        edge.setColorAt(0.5, QColor(255, 255, 255, 30))
        edge.setColorAt(1, QColor(255, 255, 255, 46))
        p.setPen(QPen(QBrush(edge), 1.2))
    p.drawRoundedRect(r, radius, radius)


# ── icons ────────────────────────────────────────────────────────────────────
#
# Each is drawn in a square from -1 to 1, in lines of one width, so they look
# alike whatever fonts the computer has.


def _clock(d):
    d.circle(0, 0, 0.8)
    d.line((0, -0.48), (0, 0), (0.34, 0.2))


def _system(d):
    d.box(-0.55, -0.55, 0.55, 0.55, 0.14)
    d.box(-0.2, -0.2, 0.2, 0.2, 0.05)
    for v in (-0.28, 0.28):
        d.line((v, -0.55), (v, -0.85))
        d.line((v, 0.55), (v, 0.85))
        d.line((-0.55, v), (-0.85, v))
        d.line((0.55, v), (0.85, v))


def _weather(d):
    d.circle(-0.28, -0.3, 0.3)
    for a in (150, 195, 240, 285):
        x, y = math.cos(math.radians(a)), math.sin(math.radians(a))
        d.line((-0.28 + 0.46 * x, -0.3 + 0.46 * y), (-0.28 + 0.62 * x, -0.3 + 0.62 * y))
    d.curve(
        (-0.5, 0.7),
        ((-0.95, 0.7), (-0.9, 0.12), (-0.42, 0.2)),
        ((-0.25, -0.3), (0.45, -0.25), (0.46, 0.18)),
        ((0.95, 0.12), (0.95, 0.7), (0.5, 0.7)),
        ((0.2, 0.7), (-0.2, 0.7), (-0.5, 0.7)),
    )


def _news(d):
    d.box(-0.75, -0.65, 0.75, 0.65, 0.12)
    d.box(-0.5, -0.38, -0.05, 0.05, 0.03)
    d.line((0.18, -0.34), (0.5, -0.34))
    d.line((0.18, 0.0), (0.5, 0.0))
    d.line((-0.5, 0.36), (0.5, 0.36))


def _notes(d):
    d.line((-0.7, 0.72), (-0.58, 0.3), (0.42, -0.7), (0.72, -0.4), (-0.28, 0.6))
    d.line((-0.28, 0.6), (-0.7, 0.72))
    d.line((0.2, -0.48), (0.5, -0.18))


def _routines(d):
    d.box(-0.7, -0.58, 0.7, 0.72, 0.14)
    d.line((-0.7, -0.2), (0.7, -0.2))
    d.line((-0.34, -0.8), (-0.34, -0.42))
    d.line((0.34, -0.8), (0.34, -0.42))
    d.line((-0.26, 0.24), (-0.05, 0.44), (0.32, 0.04))


def _model(d):
    d.line((0, -0.82), (0.72, -0.42), (0.72, 0.42), (0, 0.82))
    d.line((0, 0.82), (-0.72, 0.42), (-0.72, -0.42), (0, -0.82))
    d.line((-0.72, -0.42), (0, 0), (0.72, -0.42))
    d.line((0, 0), (0, 0.82))


def _timer(d):
    d.circle(0, 0.12, 0.68)
    d.line((-0.22, -0.84), (0.22, -0.84))
    d.line((0, -0.84), (0, -0.58))
    d.line((0, 0.12), (0.26, -0.2))


def _image(d):
    d.box(-0.78, -0.62, 0.78, 0.62, 0.14)
    d.circle(-0.36, -0.22, 0.14)
    d.line((-0.72, 0.46), (-0.2, 0.02), (0.1, 0.28), (0.36, 0.04), (0.74, 0.38))


def _video(d):
    d.box(-0.78, -0.62, 0.78, 0.62, 0.18)
    d.line((-0.2, -0.3), (0.32, 0), (-0.2, 0.3), (-0.2, -0.3))


def _text(d):
    d.box(-0.6, -0.8, 0.6, 0.8, 0.14)
    for y, x in ((-0.4, 0.32), (0.0, 0.32), (0.4, 0.05)):
        d.line((-0.32, y), (x, y))


def _help(d):
    d.curve(
        (-0.36, -0.36),
        ((-0.36, -0.95), (0.46, -0.9), (0.4, -0.34)),
        ((0.36, 0.0), (0.0, 0.0), (0.0, 0.36)),
    )
    d.line((0, 0.7), (0, 0.72))


def _mode(d):
    d.box(-0.8, -0.72, 0.36, 0.2, 0.12)
    d.box(-0.3, -0.18, 0.8, 0.72, 0.12)


def _close(d):
    d.line((-0.5, -0.5), (0.5, 0.5))
    d.line((-0.5, 0.5), (0.5, -0.5))


def _hand(d):
    d.curve(
        (-0.42, 0.12),
        ((-0.75, -0.2), (-0.95, 0.06), (-0.72, 0.3)),
        ((-0.5, 0.6), (-0.3, 0.84), (0.1, 0.84)),
        ((0.5, 0.84), (0.66, 0.5), (0.66, 0.1)),
    )
    d.line((-0.42, 0.12), (-0.42, -0.52))
    d.line((-0.08, -0.02), (-0.08, -0.8))
    d.line((0.28, -0.02), (0.28, -0.68))
    d.line((0.66, 0.1), (0.66, -0.36))


ICONS = {
    "clock": _clock,
    "system": _system,
    "weather": _weather,
    "news": _news,
    "notes": _notes,
    "routines": _routines,
    "model": _model,
    "timer": _timer,
    "image": _image,
    "video": _video,
    "text": _text,
    "help": _help,
    "teach": _hand,
    "__help__": _help,
    "__teach__": _hand,
    "__mode__": _mode,
    "__close__": _close,
}


class _Lines:
    def __init__(self, c: QPointF, half: float):
        self.c, self.k, self.path = c, half, QPainterPath()

    def at(self, xy) -> QPointF:
        return QPointF(self.c.x() + xy[0] * self.k, self.c.y() + xy[1] * self.k)

    def line(self, *points):
        self.path.moveTo(self.at(points[0]))
        for q in points[1:]:
            self.path.lineTo(self.at(q))

    def curve(self, start, *parts):
        self.path.moveTo(self.at(start))
        for part in parts:
            self.path.cubicTo(*(self.at(q) for q in part))

    def circle(self, x, y, r):
        self.path.addEllipse(self.at((x, y)), r * self.k, r * self.k)

    def box(self, x0, y0, x1, y1, r):
        self.path.addRoundedRect(
            QRectF(self.at((x0, y0)), self.at((x1, y1))), r * self.k, r * self.k
        )


def icon(p: QPainter, name: str, c: QPointF, size: float, color: QColor) -> bool:
    """The icon `name` round `c`, `size` across; False if there is none."""
    draw = ICONS.get(name)
    if draw is None:
        return False
    lines = _Lines(c, size / 2)
    draw(lines)
    p.setBrush(Qt.BrushStyle.NoBrush)
    pen = QPen(color, max(1.4, size / 13))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.drawPath(lines.path)
    return True


# ── the drop ─────────────────────────────────────────────────────────────────


def drop(
    p: QPainter, c: QPointF, radius: float, t: float, state: str, look: tuple
) -> None:
    """JARVIS on the desk: a drop of glass with two lights for eyes. It looks
    where `look` says (-1..1 each way), breathes, blinks, and shows by its
    colour what it is doing."""
    color = {
        "speaking": CYAN,
        "listening": GREEN,
        "thinking": AMBER,
    }.get(state, TEXT_DIM)
    busy = {"speaking": 1.0, "thinking": 0.7, "listening": 0.35}.get(state, 0.12)
    halo = QRadialGradient(c, radius * 2.1)
    halo.setColorAt(0, tone(color, 0.20 + 0.16 * busy))
    halo.setColorAt(1, tone(color, 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(halo))
    p.drawEllipse(c, radius * 2.1, radius * 2.1)
    path = QPainterPath()
    for i in range(97):
        a = 2 * math.pi * i / 96
        swell = 0.03 * math.sin(3 * a + t * 1.7) + 0.02 * math.sin(2 * a - t * 1.1)
        swell += 0.022 * busy * math.sin(4 * a + t * 5.0)
        r = radius * (1 + swell)
        q = QPointF(c.x() + r * math.cos(a), c.y() + r * math.sin(a))
        path.moveTo(q) if i == 0 else path.lineTo(q)
    path.closeSubpath()
    body = QRadialGradient(
        QPointF(c.x() - radius * 0.3, c.y() - radius * 0.45), radius * 1.7
    )
    body.setColorAt(0, QColor(92, 104, 110, 235))
    body.setColorAt(0.55, QColor(30, 35, 38, 235))
    body.setColorAt(1, QColor(10, 12, 13, 240))
    p.setBrush(QBrush(body))
    p.setPen(QPen(tone(color, 0.75), 1.6))
    p.drawPath(path)
    p.setPen(Qt.PenStyle.NoPen)
    shine = QRadialGradient(
        QPointF(c.x() - radius * 0.35, c.y() - radius * 0.55), radius * 0.5
    )
    shine.setColorAt(0, QColor(255, 255, 255, 120))
    shine.setColorAt(1, QColor(255, 255, 255, 0))
    p.setBrush(QBrush(shine))
    p.drawEllipse(
        QPointF(c.x() - radius * 0.35, c.y() - radius * 0.55),
        radius * 0.5,
        radius * 0.32,
    )
    # a blink every few seconds
    since = t % 4.3
    shut = max(0.12, abs(since - 0.09) / 0.09) if since < 0.18 else 1.0
    lx = max(-1.0, min(1.0, look[0])) * radius * 0.2
    ly = max(-1.0, min(1.0, look[1])) * radius * 0.16
    for side in (-1, 1):
        eye = QPointF(c.x() + lx + side * radius * 0.3, c.y() + ly)
        glow = QRadialGradient(eye, radius * 0.42)
        glow.setColorAt(0, tone(CYAN, 0.55))
        glow.setColorAt(1, tone(CYAN, 0))
        p.setBrush(QBrush(glow))
        p.drawEllipse(eye, radius * 0.42, radius * 0.42)
        p.setBrush(QBrush(QColor(236, 252, 255)))
        p.drawEllipse(eye, radius * 0.105, radius * 0.19 * shut)
    p.setBrush(Qt.BrushStyle.NoBrush)
