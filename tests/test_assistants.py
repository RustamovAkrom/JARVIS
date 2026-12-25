"""Work handed to another assistant goes through the screen agent and its rules."""

import threading
from types import SimpleNamespace

import pytest

from core import assistants, installed_apps, outcome, tool_policy
from core.installed_apps import App
from plugins import _screen_loop, screen_agent


@pytest.fixture
def programs(monkeypatch):
    here = []
    monkeypatch.setattr(installed_apps, "catalog", lambda refresh=False: here)
    return here


def app(name):
    fields = {f: "" for f in App.__dataclass_fields__} | {"name": name, "ids": ()}
    return App(**fields)


def test_its_program_first_else_its_page(programs):
    programs.append(app("Claude Code"))
    assert assistants.place("claude") == assistants.Place(
        "Claude", "", "https://claude.ai/new"
    )
    programs.append(app("ChatGPT"))
    for said in ("ChatGPT", "chat gpt", "ЧатГПТ"):
        assert assistants.place(said).program == "ChatGPT"
    assert assistants.place("Nobody") == assistants.Place("Nobody")


def test_known_pages_are_encrypted_and_names_are_not_shared():
    names = [n.casefold() for k in assistants.KNOWN for n in (k.name, *k.called)]
    assert len(names) == len(set(names))
    assert all(k.address.startswith("https://") for k in assistants.KNOWN)


def test_a_line_break_would_send_half_of_it():
    assert (
        assistants.one_line("Make slides\n- one\r\n- two ") == "Make slides - one - two"
    )


@pytest.fixture
def start(programs, monkeypatch):
    """Starts it with everything real but the screen, the browser and the model."""
    seen = SimpleNamespace(goals=[], pages=[], apps=[], over=threading.Event())

    def loop(goal, hooks, **_):
        seen.goals.append(goal)
        return SimpleNamespace(status="done", steps=1, message="sent", timing={})

    monkeypatch.setattr("core.screenview.missing_packages", list)
    monkeypatch.setattr("core.screenact.available", lambda: (True, ""))
    monkeypatch.setattr(_screen_loop, "run", loop)
    monkeypatch.setattr(screen_agent, "_sensors", None)
    lease = SimpleNamespace(step=None, end=lambda: None)  # what the gateway gives
    monkeypatch.setattr(screen_agent.tool_gateway, "lease", lambda: lease)
    monkeypatch.setattr(screen_agent, "_make_ask", lambda *_, **__: None)
    monkeypatch.setattr(screen_agent, "confirm_mode", lambda *_: "irreversible")
    monkeypatch.setattr(
        screen_agent,
        "_make_open_app",
        lambda _: lambda name: seen.apps.append(name) or outcome.done("open_app"),
    )
    monkeypatch.setattr("webbrowser.open", lambda url: seen.pages.append(url) or True)

    def go(**arguments):
        seen.said = screen_agent.run(arguments)
        if thread := screen_agent._state.get("thread"):
            thread.join(10)
        return seen

    screen_agent._state.update({"running": False, "thread": None})
    yield go
    screen_agent._state.update({"running": False, "thread": None})


def test_without_a_program_the_page_is_opened_once(start):
    seen = start(assistant="ChatGPT", prompt='Презентация на тему "Test Topic"')
    assert seen.pages == ["https://chatgpt.com/"] and seen.apps == []
    (goal,) = seen.goals
    assert 'Презентация на тему "Test Topic"' in goal
    assert "once" in goal and "Do not wait for the end" in goal
    assert "SCREEN_AGENT_STARTED" in seen.said


def test_with_its_program_no_page_is_opened(start, programs):
    programs.append(app("ChatGPT"))
    seen = start(assistant="chatgpt", prompt="Hello", wait_for_answer=True)
    assert seen.apps == ["ChatGPT"] and seen.pages == []
    assert "whole answer" in seen.goals[0]


def test_nothing_is_opened_unasked_when_every_step_is_asked(start, monkeypatch):
    monkeypatch.setattr(screen_agent, "confirm_mode", lambda *_: "every step")
    seen = start(assistant="ChatGPT", prompt="Hello")
    assert seen.pages == [] and "just been opened" not in seen.goals[0]


def test_an_errand_without_words_does_not_start(start):
    assert "Ask the user" in start(assistant="ChatGPT").said
    assert "Shorten" in start(assistant="ChatGPT", prompt="x" * 4000).said
    assert start().goals == []


def test_the_question_before_it_shows_whom_and_what(monkeypatch):
    monkeypatch.setattr(tool_policy, "_capability_denial", lambda *_: "")
    monkeypatch.setattr(tool_policy, "_asks_to_start", lambda *_: True)
    asked = tool_policy.evaluate(
        "screen_agent", {"assistant": "ChatGPT", "prompt": "Make slides"}
    )
    assert asked.outcome == tool_policy.ASK
    assert "ChatGPT" in asked.detail and "Make slides" in asked.detail
