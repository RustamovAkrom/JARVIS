"""How the stage looks: the same colours and sizes as the new window, whose
numbers are in desktop/crates/app/src/look.rs."""

from __future__ import annotations

from dataclasses import dataclass

from core.qt.QtCore import QPointF, QRectF, QSize, Qt
from core.qt.QtGui import (
    QColor,
    QGuiApplication,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from core.qt.QtWidgets import QPushButton

RGB = tuple[int, int, int]
_ACCENTS = {  # on dark, on light
    "cyan": (0x3FD0EC, 0x006D85),
    "blue": (0x7DB2FF, 0x1F5FBF),
    "violet": (0xB9A2FF, 0x6B45C6),
    "green": (0x5FD38D, 0x1A7340),
    "orange": (0xFFAB5E, 0x9A4F00),
    "pink": (0xFF96BD, 0xAD2A62),
}
# surface, ink, soft, rule, warn, bad
_DARK = (0x1B1B1A, 0xEFEFEC, 0xA5A5A0, 0x333331, 0xF0B429, 0xFF8A80)
_LIGHT = (0xFFFFFF, 0x1A1A19, 0x5D5D59, 0xE2E2DF, 0xA86200, 0xB3261E)
_CONTRAST = (0x000000, 0xFFFFFF, 0xD8D8D8, 0x8A8A8A, 0xFFC83D, 0xFF9A91)


def _rgb(number: int) -> RGB:
    return number >> 16 & 255, number >> 8 & 255, number & 255


@dataclass(frozen=True)
class StageLook:
    surface: RGB
    ink: RGB
    soft: RGB
    rule: RGB
    warn: RGB
    bad: RGB
    live: RGB
    scale: float = 1.0

    @classmethod
    def now(cls) -> StageLook:
        """As the person has chosen it for the other windows."""
        from memory.config_manager import get_look

        look = get_look()
        dark = look["theme"] != "light"
        if look["theme"] == "system":
            scheme = QGuiApplication.styleHints().colorScheme()
            dark = scheme != Qt.ColorScheme.Light
        contrast = look["theme"] == "contrast"
        colours = _CONTRAST if contrast else _DARK if dark else _LIGHT
        live = _ACCENTS[look["accent"]][0 if dark else 1]
        return cls(*map(_rgb, (*colours, live)), scale=look["scale"] / 100)

    def mixed(self, colour: RGB, share: float) -> str:
        """A little of it on the surface, for a style sheet."""
        parts = zip(self.surface, colour)
        return "#%02x%02x%02x" % tuple(round(a + (b - a) * share) for a, b in parts)

    def px(self, length: float) -> int:
        return round(length * self.scale)

    def sheet(self) -> str:
        px, mixed = self.px, self.mixed
        ink, soft, live = (mixed(one, 1) for one in (self.ink, self.soft, self.live))
        rule, raised = mixed(self.rule, 1), mixed(self.ink, 0.06)
        return f"""
QWidget {{ background: {mixed(self.ink, 0)}; color: {ink}; font-size: {px(15)}px; }}
QLabel#soft {{ color: {soft}; font-size: {px(13)}px; }}
QLabel#title {{ font-weight: 600; }}
QLabel#question {{ font-size: {px(22)}px; font-weight: 600; }}
QPushButton {{ background: {raised}; border: 1px solid {rule};
    border-radius: {px(12)}px; padding: {px(11)}px {px(16)}px; text-align: left; }}
QPushButton:hover {{ background: {mixed(self.ink, 0.12)}; }}
QPushButton:focus {{ border-color: {live}; }}
QPushButton:disabled {{ color: {soft}; }}
QPushButton#tool {{ background: transparent; border: none; padding: {px(7)}px;
    border-radius: {px(9)}px; }}
QPushButton#tool:hover, QPushButton#tool:checked {{ background: {mixed(self.ink, 0.1)}; }}
QPushButton#tool:focus {{ background: {mixed(self.live, 0.2)}; }}
QPushButton#main {{ background: {live}; color: {mixed(self.ink, 0)}; border: none;
    font-weight: 600; }}
QPushButton#right:disabled {{ background: {mixed(self.live, 0.16)}; color: {ink};
    border-color: {live}; }}
QPushButton#wrong:disabled {{ background: {mixed(self.bad, 0.16)}; color: {ink};
    border-color: {mixed(self.bad, 1)}; }}
QLineEdit {{ background: {raised}; border: 1px solid {rule};
    border-radius: {px(12)}px; padding: {px(10)}px {px(14)}px; }}
QLineEdit:focus {{ border-color: {live}; }}
QSlider {{ min-height: {px(22)}px; background: transparent; }}
QSlider::groove:horizontal {{ height: {px(4)}px; background: {mixed(self.ink, 0.18)};
    border-radius: {px(2)}px; }}
QSlider::sub-page:horizontal {{ background: {live}; border-radius: {px(2)}px; }}
QSlider::handle:horizontal {{ width: {px(14)}px; margin: -{px(5)}px 0;
    border-radius: {px(7)}px; background: {live}; }}
QToolTip {{ background: {raised}; color: {ink}; border: 1px solid {rule}; }}
"""


# Drawn on 24 by 24, like the pictures of the new window: lines as x, y pairs.
_LINES: dict[str, list[list[tuple[float, float]]]] = {
    "close": [[(6, 6), (18, 18)], [(18, 6), (6, 18)]],
    "play": [[(7, 4), (19, 12), (7, 20), (7, 4)]],
    "pause": [[(8, 5), (8, 19)], [(16, 5), (16, 19)]],
    "back": [[(12, 6), (6, 12), (12, 18)], [(18, 6), (12, 12), (18, 18)]],
    "on": [[(12, 6), (18, 12), (12, 18)], [(6, 6), (12, 12), (6, 18)]],
    "sound": [[(4, 9), (8, 9), (13, 5), (13, 19), (8, 15), (4, 15), (4, 9)]],
    "silent": [
        [(4, 9), (8, 9), (13, 5), (13, 19), (8, 15), (4, 15), (4, 9)],
        [(17, 9), (22, 15)],
        [(22, 9), (17, 15)],
    ],
    "whole": [
        [(4, 9), (4, 4), (9, 4)],
        [(15, 4), (20, 4), (20, 9)],
        [(20, 15), (20, 20), (15, 20)],
        [(9, 20), (4, 20), (4, 15)],
    ],
    "pin": [
        [(12, 16), (12, 21)],
        [(6, 16), (18, 16), (15, 11), (15, 4), (9, 4), (9, 11), (6, 16)],
    ],
}
_ARCS = {"sound": [(12, 8, 8, 8, -55, 110)]}


def icon(name: str, colour: RGB, side: int) -> QIcon:
    ratio = 3  # sharp on every screen
    picture = QPixmap(side * ratio, side * ratio)
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(side * ratio / 24, side * ratio / 24)
    pen = QPen(QColor(*colour), 2)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    for line in _LINES[name]:
        path = QPainterPath(QPointF(*line[0]))
        for point in line[1:]:
            path.lineTo(QPointF(*point))
        painter.drawPath(path)
    for x, y, wide, high, start, span in _ARCS.get(name, ()):
        painter.drawArc(QRectF(x, y, wide, high), start * 16, span * 16)
    painter.end()
    picture.setDevicePixelRatio(ratio)
    return QIcon(picture)


class Tool(QPushButton):
    """A button that is a small picture and says what it does."""

    def __init__(self, name: str, says: str, look: StageLook):
        super().__init__()
        self.setObjectName("tool")
        self._look = look
        self.shows(name, says)

    def shows(self, name: str, says: str) -> None:
        self.name = name
        side = self._look.px(20)
        self.setIcon(icon(name, self._look.ink, side))
        self.setIconSize(QSize(side, side))
        self.setToolTip(says)
        self.setAccessibleName(says)

    def wears(self, look: StageLook) -> None:
        self._look = look
        self.shows(self.name, self.toolTip())
