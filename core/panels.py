"""Live panels as data: gauges, curves, rows and text, drawn by the interface.

An interface that draws panels itself has `show_panel(panel)` and
`hide_panel(key)`. The Qt window has neither: there the plugins paint their own
boards. `can_show` tells the two apart.

A panel stays live because `draw` is called again and again on a thread of its
own until the person, the assistant or a lost connection closes it.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

Level = Literal["normal", "warning", "critical"]


@dataclass(frozen=True)
class Meter:
    """A share of something, 0 to 100."""

    label: str
    value: float
    text: str
    level: Level = "normal"


@dataclass(frozen=True)
class Curve:
    """Values at equal distances, the newest or latest last."""

    label: str
    text: str
    points: tuple[float, ...]
    low: float
    high: float


@dataclass(frozen=True)
class Row:
    label: str
    text: str
    note: str = ""


@dataclass(frozen=True)
class Panel:
    key: str
    title: str
    subtitle: str = ""
    meters: tuple[Meter, ...] = ()
    curves: tuple[Curve, ...] = ()
    rows: tuple[Row, ...] = ()
    source: str = ""  # who the data comes from, when that must be said


@dataclass
class _Open:
    player: Any
    stop: threading.Event
    ended: Callable[[], None] | None


_open: dict[str, _Open] = {}
_lock = threading.Lock()


def level(value: float, warning: float = 75, critical: float = 90) -> Level:
    return (
        "critical" if value >= critical else "warning" if value >= warning else "normal"
    )


def can_show(player: Any) -> bool:
    return callable(getattr(player, "show_panel", None))


def show(
    player: Any,
    draw: Callable[[], Panel],
    *,
    every: float | None = None,
    ended: Callable[[], None] | None = None,
) -> bool:
    """Show what `draw` returns, again every `every` seconds. A panel with the
    same key is replaced. `ended` is called once when the panel is gone."""
    panel = draw()
    entry = _Open(player, threading.Event(), ended)
    with _lock:
        before = _open.pop(panel.key, None)
        _open[panel.key] = entry
    _finish(before)
    if not player.show_panel(panel):
        closed(panel.key, entry)
        return False
    if every is not None:
        threading.Thread(
            target=_keep_live,
            args=(panel.key, entry, draw, every),
            name=f"panel-{panel.key}",
            daemon=True,
        ).start()
    return True


def _keep_live(key: str, entry: _Open, draw: Callable[[], Panel], every: float) -> None:
    while not entry.stop.wait(every):
        try:
            panel = draw()
        except Exception as exc:
            # The last picture stays; the next try may work.
            print(f"[Panels] {key}: {type(exc).__name__}")
            continue
        # Under the lock, so nothing is shown after the panel was closed.
        with _lock:
            if entry.stop.is_set():
                return
            shown = entry.player.show_panel(panel)
        if not shown:
            closed(key, entry)
            return


def _finish(entry: _Open | None) -> None:
    if entry is None:
        return
    entry.stop.set()
    if entry.ended is not None:
        entry.ended()


def closed(key: str, only: _Open | None = None) -> bool:
    """The interface no longer shows it. False when it was not open."""
    with _lock:
        entry = _open.get(key)
        if entry is None or (only is not None and entry is not only):
            return False
        del _open[key]
        entry.stop.set()
    _finish(entry)
    return True


def is_open(key: str) -> bool:
    return key in _open


def hide(key: str) -> bool:
    """Close one panel from the core's side."""
    entry = _open.get(key)
    if entry is None or not closed(key, entry):
        return False
    entry.player.hide_panel(key)
    return True


def hide_all() -> int:
    return sum(hide(key) for key in list(_open))


def all_closed() -> None:
    """The interface went away, and every panel with it."""
    for key in list(_open):
        closed(key)
