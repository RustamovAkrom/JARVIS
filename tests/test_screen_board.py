"""A move on a board of even cells: one decision, no closer look, and the other
side's answer is waited for without the model."""

import json
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw

from core import screenact, screenview
from plugins import _screen_eyes as eyes
from plugins import _screen_loop as loop
from tests.test_screen_batches import World

# On a screen of 1920 x 1080: 480..1440 across and 108..972 down.
BOARD = {"what": "chess board", "left": 250, "top": 100, "right": 750, "bottom": 900}
BOARD |= {"columns": 8, "rows": 8}
E4 = {"action": "cells", "board": BOARD, "cells": [[5, 7], [5, 5]], "answer_s": 20}


@pytest.fixture
def game(monkeypatch):
    def begin(*replies, answer="the other side has moved"):
        world = World(monkeypatch, *replies)
        world.clicked, world.waited = [], []

        def click(point, **_more):
            world.clicked.append((point.x, point.y))
            return screenact.Act(ok=True, action="click")

        def wait(_monitor, board, _before, last, seconds, _stopped):
            world.waited.append((board, last, seconds))
            return answer

        monkeypatch.setattr(screenact, "click", click)
        monkeypatch.setattr(eyes, "wait_for_answer", wait)
        monkeypatch.setattr(eyes, "snapshot", lambda _m: (Image.new("RGB", (9, 9)), 1))
        monkeypatch.setattr(loop, "_sleep", lambda *_: None)
        return world

    return begin


def test_a_whole_move_costs_one_request(game):
    world = game(E4)
    assert world.run().ok
    assert world.clicked == [(1020, 810), (1020, 594)]
    assert world.waited == [((480, 108, 1440, 972), (1020, 594), 20.0)]
    assert world.asked == ["decide", "decide", "check"], "no closer look, no waiting"
    assert "the other side has moved" in world.prompts[1]


def test_without_another_side_nothing_is_waited_for(game):
    world = game({**E4, "answer_s": None, "cells": [[1, 1]]})
    assert world.run().ok
    assert world.clicked == [(540, 162)] and world.waited == []


@pytest.mark.parametrize(
    "wrong",
    [
        {"cells": [[5, 7], [5, 9]]},
        {"cells": [[0, 1]]},
        {"cells": []},
        {"cells": [[1, 1]] * 7},
        {"cells": [5, 7]},
        {"board": None},
        {"board": {**BOARD, "columns": 0}},
        {"board": {**BOARD, "right": 200}},
        {"board": {**BOARD, "bottom": 1200}},
    ],
)
def test_half_a_move_is_no_move(wrong):
    with pytest.raises(ValueError, match="cells needs"):
        loop.parse_step(json.dumps({**E4, **wrong}))


def test_cells_that_are_too_small_are_not_guessed(game):
    world = game({**E4, "board": {**BOARD, "right": 255}})
    world.run()
    assert world.clicked == [] and "too small" in world.prompts[1]


def test_a_window_over_the_board_stops_the_move(game, monkeypatch):
    world = game(E4)
    monkeypatch.setattr(screenview, "pid_at", lambda _x, y: 7 if y > 700 else 8)
    world.run()
    assert world.clicked == [] and "another window" in world.prompts[1]


def test_a_click_that_fails_ends_the_move(game, monkeypatch):
    world = game(E4)
    failed = screenact.Act(ok=False, action="click", error="it moved away")
    monkeypatch.setattr(screenact, "click", lambda *_a, **_k: failed)
    world.run()
    assert "cell 1 of 2: it moved away" in world.prompts[1] and world.waited == []


def test_every_step_is_still_asked_about(game):
    world, asked = game(E4), []
    world.run(
        confirm_every_step=True, approve=lambda what, _final: asked.append(what) or False
    )
    assert len(asked) == 1 and world.clicked == []


# ── the other side ───────────────────────────────────────────────────────────


def board(*pieces):
    """Pieces at (column, row) on eight by eight; a clock that always runs."""
    picture = Image.new("RGB", (200, 160), "white")
    draw = ImageDraw.Draw(picture)
    for column, row in pieces:
        x, y = column * 20 - 10, row * 20 - 10
        draw.ellipse([x - 7, y - 7, x + 7, y + 7], fill="black")
    board.tick = not getattr(board, "tick", False)
    draw.rectangle([170, 0, 199, 20], fill="red" if board.tick else "blue")
    return picture, 1.0


@pytest.fixture
def watch(monkeypatch):
    now = [0.0]
    # A clock of its own: in the shared module, any other thread that sleeps
    # would move it too.
    clock = SimpleNamespace(
        monotonic=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s)
    )
    monkeypatch.setattr(eyes, "time", clock)

    def run(*scenes, seconds=20.0, stopped=lambda: False):
        """scenes: (from when, the pieces)"""

        def sample():
            return board(*[pieces for since, pieces in scenes if since <= now[0]][-1])

        screen = {"left": 0, "top": 0, "width": 200, "height": 160}
        said = eyes.wait_for_answer(
            screen, (0, 0, 160, 160), board((5, 7), (4, 2)), (90, 90), seconds, stopped,
            sample,
        )
        return said, now[0]

    return run


def test_the_answer_is_seen_and_a_clock_is_not_an_answer(watch):
    said, took = watch((0, [(5, 5), (4, 2)]), (1.5, [(5, 5), (4, 4)]))
    assert "has moved" in said and 1.8 < took < 2.4


def test_an_own_move_that_shows_late_is_not_the_answer(watch):
    said, took = watch(
        (0, [(5, 7), (4, 2)]), (0.9, [(5, 5), (4, 2)]), (3, [(5, 5), (4, 4)])
    )
    assert "has moved" in said and took > 3


def test_a_move_that_was_not_accepted_is_not_waited_for(watch):
    said, took = watch((0, [(5, 7), (4, 2)]))
    assert "not accepted" in said and took < 2.5


def test_no_answer_ends_in_time_and_stopping_at_once(watch):
    mine = (0, [(5, 5), (4, 2)])
    said, took = watch(mine, seconds=6)
    assert "not moved within 6 s" in said and took < 6.5
    assert watch(mine, stopped=lambda: True)[0] == ""
