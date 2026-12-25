"""A visual, live battery dashboard for the JARVIS HUD."""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Optional

import psutil


PLUGIN = {
    "name": "battery_dashboard",
    "description": (
        "Open a live battery dashboard in the JARVIS HUD. "
        "Use this when the user asks to see, show, open or visualize "
        "battery level, charge, remaining time, power status, "
        "laptop battery or charging status. The answer has the numbers. For a "
        "plain question such as how much charge is left use action status, "
        "which opens nothing, and say the number."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["open", "close", "status"],
                "description": "open (default), close, or status (numbers only).",
            },
        },
        "required": [],
    },
}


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


def run(parameters: dict, player=None, session_memory=None) -> str:
    params = parameters if isinstance(parameters, dict) else {}
    action = str(params.get("action") or "open").strip().lower()

    from core import panels

    if action == "status":
        try:
            open_now = (
                panels.is_open("battery")
                if panels.can_show(player)
                else _boards().panel_status("battery")
            )
        except Exception as exc:
            return f"I couldn't check the battery dashboard: {exc}"
        window = "open" if open_now else "closed"
        return f"{_numbers()} The dashboard window is {window}."

    if action == "close":
        try:
            closed = (
                panels.hide("battery")
                if panels.can_show(player)
                else _boards().close_panel("battery")
            )
        except Exception as exc:
            return f"I couldn't close the battery dashboard: {exc}"
        return (
            "Battery dashboard closed."
            if closed
            else "The battery dashboard is not open."
        )

    if action not in {"open", "refresh"}:
        return "Battery dashboard action must be open, close, or status."

    if player is None:
        return "The battery dashboard needs the JARVIS HUD to be running."

    compact_state = getattr(
        player, "is_compact_mode", getattr(player, "is_mini", False)
    )
    is_compact = compact_state() if callable(compact_state) else bool(compact_state)
    if is_compact:
        return (
            "Battery dashboard is unavailable in Mini Orb or Top Dock mode. "
            "Expand JARVIS with F9 or the FULL button first."
        )

    try:
        if panels.can_show(player):
            ok = _show_panel(player)
        else:
            from plugins._battery_board import BatteryBoard

            ok = _boards().open_panel(player, "battery", BatteryBoard)
        if not ok:
            return "I couldn't open the battery dashboard."
        return f"Battery dashboard opened. {_numbers()}"
    except Exception as exc:
        return f"I couldn't open the battery dashboard: {exc}"
