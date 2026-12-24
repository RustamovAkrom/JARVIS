"""The battery board of the Qt window, opened by battery_dashboard.py."""

from __future__ import annotations

import math
import time
from typing import Optional

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush,
    QPainter,
    QPen,
    QRadialGradient,
)
from PyQt6.QtWidgets import QWidget

from plugins import _live_panels_core as _live_panels
from plugins.battery_dashboard import _BatterySampler


class BatteryBoard(_live_panels.Board):
    def __init__(self, acc, parent: Optional[QWidget] = None):
        super().__init__(acc, parent)
        self.sampler = _BatterySampler()
        self.shown_pct = 0.0
        self._moving = True

    def on_open(self) -> None:
        self.sampler.start()

    def on_close(self) -> None:
        self.sampler.stop.set()

    def animating(self) -> bool:
        return getattr(self, "_moving", True)

    def title(self):
        d, _ = self.sampler.snapshot()
        if not d.get("present"):
            return ("Battery", "No battery detected")
        status = "Charging" if d.get("plugged") else "On battery"
        return ("Battery Status", f"{status}  ·  {time.strftime('%H:%M:%S')}")

    def _format_time(self, secs: Optional[int], plugged: bool, pct: float) -> str:
        if plugged and pct >= 99.5:
            return "Full"
        if secs is None:
            return "—"
        h = secs // 3600
        m = (secs % 3600) // 60
        if h > 0:
            return f"{h}h {m:02d}m"
        return f"{m} min"

    def _battery_color(self, pct: float, plugged: bool):
        """Battery colour logic (opposite of CPU): high = good."""
        if pct <= 15 and not plugged:
            return _live_panels.HOT
        if pct <= 30 and not plugged:
            return _live_panels.WARN
        return self.acc

    def _draw_battery_ring(self, p: QPainter, cx, cy, r, pct, label, value, sub, col):
        """Custom ring that uses the correct battery colour (not the CPU _level)."""
        wdt = max(10.0, r / 7)
        box = QRectF(cx - r, cy - r, 2 * r, 2 * r)

        # glow when high
        gr = QRadialGradient(QPointF(cx, cy), r * 1.45)
        gr.setColorAt(0.55, _live_panels._q(col, 40))
        gr.setColorAt(1.0, _live_panels._q(col, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(gr))
        p.drawEllipse(QPointF(cx, cy), r * 1.45, r * 1.45)

        # background track
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(
            QPen(
                _live_panels._q(_live_panels._mix(_live_panels.BG, self.acc, 0.18)), wdt
            )
        )
        p.drawEllipse(box)

        # ticks
        lit = int(round(min(pct, 100) / 100 * 60))
        groups = {"on": [], "major": [], "minor": []}
        for i in range(60):
            a = math.radians(i * 6 - 90)
            r0, r1 = r + 10, r + (20 if i % 5 == 0 else 14)
            g = "on" if i < lit else ("major" if i % 5 == 0 else "minor")
            groups[g].append(
                QPointF(cx + r0 * math.cos(a), cy + r0 * math.sin(a)),
            )
            # we need lines, so rebuild properly
        # redraw ticks properly
        from PyQt6.QtCore import QLineF

        groups = {"on": [], "major": [], "minor": []}
        for i in range(60):
            a = math.radians(i * 6 - 90)
            r0, r1 = r + 10, r + (20 if i % 5 == 0 else 14)
            g = "on" if i < lit else ("major" if i % 5 == 0 else "minor")
            groups[g].append(
                QLineF(
                    cx + r0 * math.cos(a),
                    cy + r0 * math.sin(a),
                    cx + r1 * math.cos(a),
                    cy + r1 * math.sin(a),
                )
            )
        for g, c in (
            ("on", _live_panels._q(col, 200)),
            (
                "major",
                _live_panels._q(_live_panels._mix(_live_panels.BG, self.acc, 0.5)),
            ),
            (
                "minor",
                _live_panels._q(_live_panels._mix(_live_panels.BG, self.acc, 0.25)),
            ),
        ):
            if groups[g]:
                p.setPen(QPen(c, 2))
                p.drawLines(groups[g])

        # arc
        if pct > 0.3:
            span = -int(min(pct, 100) * 3.6 * 16)
            self.stroke(
                p,
                lambda: p.drawArc(box, 90 * 16, span),
                col,
                wdt,
                cap=Qt.PenCapStyle.FlatCap,
            )

        # inner circle
        ri = r - wdt - 14
        p.setPen(
            QPen(_live_panels._q(_live_panels._mix(_live_panels.BG, self.acc, 0.3)), 1)
        )
        p.drawEllipse(QPointF(cx, cy), ri, ri)

        # text
        self.text(
            p,
            cx,
            cy - 8,
            value,
            self.font("display", r / 2.1),
            _live_panels.TEXT,
            align="c",
            valign="mid",
            glow=True,
        )
        self.text(
            p,
            cx,
            cy + r / 3 + 4,
            label,
            self.font("mono", max(16, r / 7)),
            col,
            align="c",
            valign="mid",
        )
        if sub:
            self.text(
                p,
                cx,
                cy + r + 44,
                sub,
                self.font("mono", 20),
                _live_panels.DIM,
                align="c",
                valign="mid",
            )

    def draw(self, p: QPainter, dt: float, now: float) -> None:
        d, hist = self.sampler.snapshot()

        if not d.get("present"):
            self.text(
                p,
                800,
                420,
                "NO BATTERY DETECTED",
                self.font("display", 42),
                _live_panels.DIM,
                align="c",
                glow=True,
            )
            self.text(
                p,
                800,
                490,
                "This PC does not report a battery (desktop or virtual machine).",
                self.font("mono", 22),
                _live_panels.DIM,
                align="c",
            )
            return

        pct = float(d.get("percent") or 0)
        self.shown_pct = _live_panels._approach(self.shown_pct, pct, dt, rate=6.0)
        self._moving = abs(self.shown_pct - pct) > 0.15

        plugged = bool(d.get("plugged"))
        secsleft = d.get("secsleft")
        col = self._battery_color(pct, plugged)

        # ── custom battery ring (correct colours) ──────────────────────────
        self._draw_battery_ring(
            p,
            420,
            380,
            210,
            self.shown_pct,
            "CHARGE",
            f"{self.shown_pct:.0f}%",
            "Charging" if plugged else "Discharging",
            col,
        )

        # ── right cards ────────────────────────────────────────────────────
        cards = []

        cards.append(
            (
                "STATUS",
                "CHARGING" if plugged else "ON BATTERY",
                self.acc if plugged else _live_panels.WARN,
            )
        )

        time_label = "TIME TO FULL" if plugged else "REMAINING"
        time_val = self._format_time(secsleft, plugged, pct)
        cards.append((time_label, time_val, _live_panels.TEXT))

        health = d.get("health")
        if health is not None:
            hcol = (
                _live_panels.HOT
                if health < 70
                else self.acc
                if health >= 85
                else _live_panels.WARN
            )
            cards.append(("HEALTH", f"{health:.0f}%", hcol))
        else:
            cards.append(("HEALTH", "—", _live_panels.DIM))

        cards.append(
            ("POWER", "AC Adapter" if plugged else "Battery", _live_panels.TEXT)
        )

        for i, (label, value, c) in enumerate(cards):
            y = 200 + i * 110
            box = QRectF(780, y, 700, 95)
            self.panel(p, box, 0.11)
            self.text(p, 810, y + 22, label, self.font("mono", 18), _live_panels.DIM)
            self.text(
                p, 810, y + 58, str(value), self.font("display", 36), c, glow=True
            )

        # ── history ────────────────────────────────────────────────────────
        L = QRectF(70, 680, 1460, 250)
        self.panel(p, L)
        self.text(
            p, 100, 705, "CHARGE HISTORY (last ~5 min)", self.font("mono", 20), self.acc
        )

        clean = [v if v is not None else pct for v in hist]
        if len(clean) >= 2:
            lo = max(0, min(clean) - 2)
            hi = min(100, max(clean) + 2)
            if hi - lo < 5:  # avoid flat line looking broken
                lo, hi = max(0, pct - 5), min(100, pct + 5)
            self.graph(
                p,
                QRectF(100, 745, 1400, 150),
                clean,
                lo,
                hi,
                col,
                lambda v: f"{v:.0f}%",
            )

        if pct <= 20 and not plugged:
            self.text(
                p,
                800,
                640,
                "⚠ LOW BATTERY — consider plugging in",
                self.font("mono", 22),
                _live_panels.HOT,
                align="c",
                glow=True,
            )
