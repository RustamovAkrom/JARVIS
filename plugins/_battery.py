"""The battery for live_panels.py: the numbers, and the panel that follows them."""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Optional

import psutil


def _data():
    try:
        from plugins import _live_panels_data as data
    except ImportError:  # loaded outside the package
        import _live_panels_data as data  # type: ignore
    return data


def _boards():
    """The panels of the Qt window. Only asked for there: it needs Qt."""
    try:
        from plugins import _live_panels_core as boards
    except ImportError:
        import _live_panels_core as boards  # type: ignore
    return boards


class _BatterySampler:
    def __init__(self):
        self.lock = threading.Lock()
        self.data: dict = {}
        self.hist = deque([None] * 60, maxlen=60)
        self.stop = threading.Event()
        self.thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if self.thread and self.thread.is_alive():
            return
        self.stop = threading.Event()
        self.thread = threading.Thread(
            target=self._run, name="battery-sampler", daemon=True
        )
        self.thread.start()

    def _run(self) -> None:
        tick = 0
        while not self.stop.is_set():
            try:
                b = psutil.sensors_battery()
                if b is None:
                    d = {"present": False}
                else:
                    secs = b.secsleft
                    if secs in (getattr(psutil, "POWER_TIME_UNLIMITED", -1), -1, -2):
                        remaining = None
                    else:
                        remaining = max(0, int(secs))

                    d = {
                        "present": True,
                        "percent": float(b.percent),
                        "plugged": bool(b.power_plugged),
                        "secsleft": remaining,
                    }

                    try:
                        extra = self._windows_extra()
                        d.update(extra)
                    except Exception:
                        pass

                with self.lock:
                    self.data = d
                    if d.get("present"):
                        pct = d["percent"]
                        if tick == 0:
                            # fill history with current value so graph is not empty
                            self.hist = deque([pct] * 60, maxlen=60)
                        else:
                            self.hist.append(pct)

            except Exception as exc:
                _data()._once("battery sampler", exc)

            tick += 1
            self.stop.wait(5.0)

    def _windows_extra(self) -> dict:
        extra = {}
        try:
            import wmi  # type: ignore

            c = wmi.WMI()
            for bat in c.Win32_Battery():
                if getattr(bat, "EstimatedRunTime", None) not in (None, 71582788):
                    extra["wmi_minutes"] = int(bat.EstimatedRunTime)
                if getattr(bat, "DesignCapacity", None):
                    extra["design_capacity"] = int(bat.DesignCapacity)
                if getattr(bat, "FullChargeCapacity", None):
                    extra["full_capacity"] = int(bat.FullChargeCapacity)
                break
        except Exception:
            pass

        design = extra.get("design_capacity")
        full = extra.get("full_capacity")
        if design and full and design > 0:
            extra["health"] = round(full / design * 100, 1)
        return extra

    def snapshot(self) -> tuple[dict, list]:
        with self.lock:
            return dict(self.data), list(self.hist)


def _numbers() -> str:
    """The charge in words for the model, which says it to the person."""
    battery = psutil.sensors_battery()
    if battery is None:
        return "This computer has no battery, or the system does not report one."
    text = f"Battery: {battery.percent:.0f}%, " + (
        "plugged in." if battery.power_plugged else "running on battery."
    )
    seconds = battery.secsleft
    if not battery.power_plugged and isinstance(seconds, (int, float)):
        if 0 < seconds < 7 * 24 * 3600:
            hours, minutes = divmod(int(seconds) // 60, 60)
            text += f" About {hours} h {minutes} min left."
    return text


def _show_panel(player) -> bool:
    from core import panels

    sampler = _BatterySampler()
    sampler.start()
    deadline = time.monotonic() + 2.0
    while not sampler.snapshot()[0] and time.monotonic() < deadline:
        time.sleep(0.05)
    return panels.show(
        player,
        lambda: _data().battery_panel(sampler.snapshot()[0]),
        every=5.0,
        ended=sampler.stop.set,
    )


def show(player) -> str:
    """Open the panel, and what it shows in words."""
    from core import panels

    if player is None:
        shown = False
    elif panels.can_show(player):
        shown = _show_panel(player)
    else:
        from plugins._battery_board import BatteryBoard

        shown = _boards().open_panel(player, "battery", BatteryBoard)
    where = "A battery panel is now on the screen. " if shown else ""
    return where + _numbers()
