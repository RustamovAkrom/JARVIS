"""Words and arrows over all windows: what is drawn, where, and when nothing is."""

from types import SimpleNamespace

import pytest

from actions import draw_on_screen as tool
from core import screenview, stop, tool_policy

SCREEN = {"left": -1920, "top": 0, "width": 1920, "height": 1000}


@pytest.fixture
def screen(monkeypatch):
    drawn = []
    monkeypatch.setattr(tool.beneath, "can_be_drawn_over", lambda: True)
    monkeypatch.setattr(screenview, "ensure_per_monitor_dpi", lambda: True)
    monkeypatch.setattr(screenview, "primary_monitor_rect", lambda: dict(SCREEN))
    monkeypatch.setattr(screenview, "monitor_rect", lambda *_: dict(SCREEN))
    monkeypatch.setattr("core.computer_permissions.computer_use_refusal", lambda *_: "")
    monkeypatch.setattr(tool, "_see", lambda *_: None)
    button = screenview.Element(1, "button", "Save as", "", -1820, 100, 80, 30)
    view = screenview.View(elements=[button])
    monkeypatch.setattr(screenview, "look", lambda **_: view)

    def draw(*what):
        drawn.append(what)
        return True

    yield SimpleNamespace(
        drawn=drawn,
        call=lambda **args: tool.draw_on_screen(
            args, player=SimpleNamespace(draw_on_screen=draw)
        ),
    )
    tool._forget()
    tool._shown["draw"] = None


def test_words_are_written_in_the_middle_of_the_screen(screen):
    assert "done" in screen.call(action="write", text="Salom")
    ((place, (mark,), seconds),) = screen.drawn
    assert place == (-1920, 0, 0, 1000) and seconds == tool.SECONDS
    assert (mark["kind"], mark["text"]) == ("text", "Salom")
    assert (mark["size"], mark["color"]) == ("normal", "white"), "calm unless asked"
    assert (mark["left"] + mark["right"], mark["top"] + mark["bottom"]) == (1920, 1000)


def test_a_control_is_pointed_at_where_it_is(screen):
    screen.call(action="outline", target="save", text="here", color="Green", seconds=900)
    _, (mark,), seconds = screen.drawn[0]
    edges = [mark[side] for side in ("left", "top", "right", "bottom")]
    assert edges == [100, 100, 180, 130] and mark["color"] == "green"
    assert seconds == tool.MOST_SECONDS


def test_what_is_not_there_is_not_pointed_at(screen):
    # "Save as" is in the words, but it is not what was asked for.
    assert "failed" in screen.call(action="circle", target="the Save as Picture menu")
    assert "failed" in screen.call(action="arrow")
    assert "failed" in screen.call(action="write", text=" ")
    assert "failed" in screen.call(action="click", target="save")
    assert screen.drawn == []


def test_a_picture_is_asked_only_when_the_list_does_not_know_it(screen, monkeypatch):
    asked = []
    monkeypatch.setattr(
        tool, "_see", lambda target, _: asked.append(target) or (-1000, 10, -900, 60)
    )
    screen.call(action="circle", target="Save as")
    assert asked == []
    screen.call(action="circle", target="the red bird")
    assert asked == ["the red bird"] and screen.drawn[-1][1][-1]["left"] == 920


def test_without_the_permission_nothing_is_looked_at(screen, monkeypatch):
    refuse = lambda *_: "Computer control is Off."  # noqa: E731
    monkeypatch.setattr("core.computer_permissions.computer_use_refusal", refuse)
    monkeypatch.setattr(screenview, "look", lambda **_: pytest.fail("looked"))
    assert "Off" in screen.call(action="arrow", target="Save as")
    assert "done" in screen.call(action="write", text="Salom"), "it looks at nothing"


def test_it_adds_up_until_it_is_cleared_or_over(screen, monkeypatch):
    now = [100.0]
    monkeypatch.setattr(tool.time, "monotonic", lambda: now[0])
    screen.call(action="write", text="one", place="top")
    screen.call(action="write", text="two", place="top")
    screen.call(action="outline", target="Save as")
    assert [mark["text"] for mark in screen.drawn[-1][1]] == ["two", ""]
    now[0] += 60
    screen.call(action="write", text="three")
    assert [mark["text"] for mark in screen.drawn[-1][1]] == ["three"]
    screen.call(action="clear")
    assert screen.drawn[-1][1] == []


def test_stopping_everything_takes_it_away(screen):
    screen.call(action="write", text="Salom")
    stop._stoppers["drawing on the screen"]()
    assert screen.drawn[-1][1] == []


def test_a_window_that_cannot_draw_is_said(screen, monkeypatch):
    assert "failed" in tool.draw_on_screen({"action": "write", "text": "a"}, player=object())
    monkeypatch.setattr(tool.beneath, "can_be_drawn_over", lambda: False)
    assert "failed" in screen.call(action="write", text="a")


@pytest.mark.parametrize(
    ("answer", "edges"),
    [
        ("[100, 200, 300, 400]", (-1536, 100, -1152, 300)),
        ("NONE", None),
        ("[300, 200, 100, 400]", None),
        ("[1, 2]", None),
        (None, None),
    ],
)
def test_the_box_of_the_model_is_checked(monkeypatch, answer, edges):
    from core import gemini

    picture = SimpleNamespace(save=lambda data, format: data.write(b"x"))
    monkeypatch.setattr(screenview, "capture", lambda screen: (picture, screen, 1.0))
    said = answer and SimpleNamespace(text=answer)
    monkeypatch.setattr(gemini, "call", lambda *_a, **_k: said)
    assert tool._see("the bird", dict(SCREEN)) == edges


def test_it_runs_at_once():
    args = {"action": "write", "text": "Salom"}
    assert tool_policy.evaluate("draw_on_screen", args).outcome == tool_policy.ALLOW
