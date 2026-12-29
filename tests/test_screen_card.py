"""The small window of a task on the screen."""

import json
import threading
import time
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

from core import panels
from plugins import _screen_card as card
from plugins import _screen_loop as loop
from plugins import screen_agent as agent
from tests.test_panels import Window, until

LONG = "Play chess on chess.com as white. " * 6


@pytest.fixture
def window(monkeypatch):
    monkeypatch.setattr(card, "STAYS", {"done": 0.05, "stopped": 0.05})
    monkeypatch.setattr(card, "STAYS_ELSE", 0.05)
    monkeypatch.setattr(card, "EVERY", 0.01)
    window = Window()
    window.texts = []
    window.show_content = lambda *text: window.texts.append(text)
    before = dict(agent._state)
    yield window
    panels.all_closed()
    agent._state.update(before)


def work(window, run, monkeypatch, name="Shaxmat o‘ynash"):
    monkeypatch.setattr(loop, "run", run)
    agent._state.update(
        running=True, goal=LONG, lines=[], step=0, calls=0, stop=threading.Event()
    )
    agent._state["card"] = card.Card(window, name)
    task = SimpleNamespace(step=lambda _action: nullcontext(), end=lambda: None)
    agent._worker(window, LONG, {}, False, task)


def test_it_says_what_is_done_now_and_nothing_else(window, monkeypatch):
    seen = []

    def see(expected):
        until(lambda: window.shown[-1].subtitle == expected)
        seen.append(window.shown[-1])

    def run(_goal, hooks, **_):
        hooks.spent()
        see("Thinking what to do next")
        hooks.progress("[1] My previous attempt was aimed at g1-f3, but the screen")
        hooks.progress("    plan: Analyze the current position again")
        with hooks.step("click"):
            see("Clicking")
        for line, said in (
            (loop.PERSON, "You have the mouse, I am waiting"),
            (loop.PAUSED, "Paused"),
            (loop.ANSWER, "Waiting for the other side"),
        ):
            hooks.progress(line)
            see(said)
        return SimpleNamespace(status=loop.DONE, message="ok", steps=1, timing={})

    work(window, run, monkeypatch)
    until(lambda: window.hidden == [card.KEY])

    assert window.shown[-1].subtitle == "Done"
    for panel in window.shown:
        assert panel.title == "Shaxmat o‘ynash"
        assert len(panel.rows) == 1 and panel.rows[0].label == "Step 1"
        assert "plan" not in repr(panel) and "g1-f3" not in repr(panel)
    assert not window.texts, "the long list is not shown as well"
    assert "Clicking" in [one.subtitle for one in seen]


def test_closed_by_the_person_it_stays_closed(window, monkeypatch):
    def run(_goal, hooks, **_):
        panels.closed(card.KEY)
        shown = len(window.shown)
        hooks.spent()
        time.sleep(0.05)
        assert len(window.shown) == shown
        return SimpleNamespace(status=loop.FAILED, message="no", steps=1, timing={})

    work(window, run, monkeypatch)
    newer = card.Card(window, "next")
    time.sleep(0.15)
    assert panels.is_open(card.KEY), "the end of the old task leaves the new window"
    assert window.shown[-1].title == newer._name


def test_a_window_without_panels_keeps_the_list(window, monkeypatch):
    agent._state.update(goal="Read news", lines=[], calls=0, card=None)
    qt = SimpleNamespace(show_content=window.show_content)
    agent._panel(qt, "[1] Opening the page")
    assert "Opening the page" in window.texts[-1][1]


def test_every_word_is_translated():
    words = {*card.DOING.values(), "Working", "Task on the screen", "Step {number}"}
    for language in ("ru", "uz"):
        file = Path(__file__).parents[1] / "locales" / "ui" / f"{language}.json"
        texts = file.read_text(encoding="utf-8")
        known = next(
            v for v in json.loads(texts).values() if isinstance(v, dict) and len(v) > 50
        )
        assert words <= known.keys()
        assert all(known[word] != word for word in words)
