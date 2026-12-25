"""A question about the battery gets a number, and an answer that is spoken."""

import ast
from pathlib import Path
from types import SimpleNamespace

import psutil
import pytest

from actions import system_monitor
from plugins import battery_dashboard

ROOT = Path(__file__).parent.parent


def put(monkeypatch, battery):
    monkeypatch.setattr(psutil, "sensors_battery", lambda: battery, raising=False)


@pytest.mark.parametrize(
    ("plugged", "seconds", "words"),
    [(False, 5400, "running on battery. About 1 h 30 min"), (True, -2, "plugged in.")],
)
def test_the_charge_is_in_the_answer(monkeypatch, plugged, seconds, words):
    battery = SimpleNamespace(percent=63.4, power_plugged=plugged, secsleft=seconds)
    put(monkeypatch, battery)
    player = SimpleNamespace(show_panel=lambda _: True, hide_panel=lambda _: None)
    told = battery_dashboard.run({"action": "status"}, player)
    assert "63%" in told and words in told
    status = system_monitor.get_system_status()
    assert (status["battery_percent"], status["battery_charging"]) == (63, plugged)


def test_a_computer_without_a_battery_says_so(monkeypatch):
    put(monkeypatch, None)
    player = SimpleNamespace(show_panel=lambda _: True, hide_panel=lambda _: None)
    assert "no battery" in battery_dashboard.run({"action": "status"}, player)
    assert system_monitor.get_system_status()["battery_percent"] is None


def test_no_plugin_of_ours_tells_the_model_to_keep_silent():
    # The model heard the answer, was told not to speak, and the person waited.
    for file in (ROOT / "plugins").glob("*.py"):
        for node in ast.walk(ast.parse(file.read_text("utf-8"))):
            if isinstance(node, ast.Dict):
                for key, value in zip(node.keys, node.values):
                    if getattr(key, "value", None) == "scheduling":
                        assert value.value != "SILENT", file.name
