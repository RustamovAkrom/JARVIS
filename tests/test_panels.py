"""Live panels as data, for an interface that draws them itself."""

import subprocess
import sys
import time
from pathlib import Path

import pytest

from core import panels
from core.ipc import messages as m
from core.panels import Panel
from plugins import _live_panels_data as data

ROOT = Path(__file__).resolve().parents[1]


class Window:
    def __init__(self):
        self.shown, self.hidden, self.there = [], [], True

    def show_panel(self, panel):
        self.shown.append(panel)
        return self.there

    def hide_panel(self, key):
        self.hidden.append(key)


@pytest.fixture
def window():
    yield Window()
    panels.all_closed()


def until(true, seconds=3.0):
    end = time.monotonic() + seconds
    while not true() and time.monotonic() < end:
        time.sleep(0.01)
    assert true()


def test_a_panel_is_drawn_again_until_it_is_closed(window):
    ended = []
    drawn = iter(range(1000))
    assert panels.show(
        window,
        lambda: Panel("a", str(next(drawn))),
        every=0.01,
        ended=lambda: ended.append(1),
    )
    until(lambda: len(window.shown) > 3)
    assert panels.hide("a") and window.hidden == ["a"] and ended == [1]
    count = len(window.shown)
    time.sleep(0.1)
    assert len(window.shown) == count
    assert not panels.hide("a") and ended == [1]


def test_the_same_key_replaces_and_others_stay(window):
    ended = []
    panels.show(window, lambda: Panel("a", "1"), ended=lambda: ended.append("first"))
    panels.show(window, lambda: Panel("b", "other"))
    panels.show(window, lambda: Panel("a", "2"), ended=lambda: ended.append("second"))
    assert ended == ["first"] and panels.is_open("a") and panels.is_open("b")
    assert panels.hide_all() == 2 and ended == ["first", "second"]


def test_without_a_window_nothing_keeps_running(window):
    ended = []
    window.there = False
    assert not panels.show(
        window, lambda: Panel("a", ""), every=0.01, ended=lambda: ended.append(1)
    )
    assert ended == [1] and not panels.is_open("a")


def test_a_failed_reading_keeps_the_panel(window):
    readings = iter([Panel("a", "1"), OSError(), Panel("a", "2")])

    def draw():
        reading = next(readings, Panel("a", "3"))
        if isinstance(reading, Exception):
            raise reading
        return reading

    panels.show(window, draw, every=0.01)
    until(lambda: len(window.shown) > 2)
    assert [panel.title for panel in window.shown[:3]] == ["1", "2", "3"]


def test_every_language_has_every_word():
    english = data._WORDS["en"]
    for words in data._WORDS.values():
        assert words.keys() == english.keys() and len(words["days"]) == 7
        assert all(words.values())


@pytest.fixture(params=["en", "ru", "uz"])
def language(request, monkeypatch):
    monkeypatch.setattr("memory.config_manager.get_ui_language", lambda: request.param)
    return request.param


class Measured:
    """What a sampler returns, on a computer with no graphics card to ask."""

    def snapshot(self):
        now = {
            "cpu": 93.0,
            "ram": 78.0,
            "ram_used": 12.5,
            "ram_total": 16.0,
            "gpu": None,
            "disk": 40.0,
            "disk_free": 300.0,
            "down": 5.0,
            "up": 0.1,
            "uptime": 7500.0,
            "top": [{"pid": 1, "name": "a.exe", "cpu": None, "mb": 50.0}],
        }
        return now, {key: [0.0, 5.0] for key in ("cpu", "down", "up")}


def test_the_computer(language):
    panel = data.system_panel(Measured())
    assert [meter.level for meter in panel.meters] == ["critical", "warning", "normal"]
    assert "2" in panel.subtitle and "5" in panel.subtitle
    assert panel.curves[1].high == 5.0
    assert panel.rows[-1].label == "a.exe" and panel.rows[-1].text == ""


def test_the_battery(language):
    low = {"present": True, "percent": 8.0, "plugged": False, "secsleft": 3900}
    panel = data.battery_panel(low)
    assert panel.meters[0].level == "critical" and len(panel.rows) == 1
    assert data.battery_panel({**low, "plugged": True}).meters[0].level == "normal"
    assert not data.battery_panel({"present": False}).meters


def forecast():
    hours = [f"2026-12-{day}T{hour:02}:00" for day in (24, 25) for hour in range(24)]
    return {
        "current": {
            "time": "2026-12-24T13:20",
            "temperature_2m": 3.4,
            "apparent_temperature": -1.0,
            "relative_humidity_2m": 80,
            "weather_code": 71,
            "wind_speed_10m": 12.0,
        },
        "hourly": {"time": hours, "temperature_2m": [float(i) for i in range(48)]},
        "daily": {
            "time": ["2026-12-24", "2026-12-25"],
            "weather_code": [0, 61],
            "temperature_2m_max": [5.0, None],
            "temperature_2m_min": [-2.0, None],
            "precipitation_probability_max": [None, 40],
            "precipitation_sum": [0.0, 1.0],
        },
    }


def test_the_weather(language):
    panel = data.weather_panel(
        {"name": "Tashkent", "country": "Uzbekistan"}, forecast()
    )
    assert panel.title == "Tashkent, Uzbekistan"
    # From this hour on, 24 of them.
    assert panel.curves[0].points == tuple(float(i) for i in range(13, 37))
    # A day without temperatures is left out rather than guessed.
    assert len(panel.rows) == 4 and "24.12" in panel.rows[-1].label
    assert data._words()["sun"] in panel.rows[-1].note
    assert panel.source == data.WEATHER_CREDIT


def test_the_plugins_open_and_close_them(window, monkeypatch):
    from plugins import live_panels, weather_dashboard

    monkeypatch.setattr(
        data,
        "weather_for",
        lambda city: ({"name": city, "country": "", "query": city}, forecast()),
    )
    said = live_panels.run({"action": "weather", "city": "Tashkent"}, window)
    assert "now on the screen" in said and window.shown[-1].title == "Tashkent"
    # The model has to be able to say it as well.
    assert "Now 3°C, light snow" in said and "2026-12-24: -2 to 5°C" in said
    assert "opened" in weather_dashboard.run({"city": "Samarkand"}, window)
    assert window.shown[-1].title == "Samarkand"
    live_panels.run({"action": "close"}, window)
    assert window.hidden == ["weather"] and not panels.is_open("weather")


def test_the_dashboards_load_without_qt():
    code = (
        "import sys; sys.modules['PyQt6'] = None\n"
        "import plugins.live_panels, plugins.battery_dashboard, plugins.weather_dashboard"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True
    )
    assert done.returncode == 0, done.stderr


def test_every_part_of_a_panel_can_be_sent():
    """The message and the panel are written down twice, so compare them."""
    for part, message in (
        (panels.Panel, m.PanelShown),
        (panels.Meter, m.Meter),
        (panels.Curve, m.Curve),
        (panels.Row, m.Row),
    ):
        assert set(part.__dataclass_fields__) == set(message.model_fields)
