"""The quick way to a decision (plugins/_screen_live) and what stands behind it."""

import json
import time
from types import SimpleNamespace as NS

import pytest

from core import gemini
from plugins import _screen_live as live
from plugins import _screen_loop as loop
from plugins import screen_agent
from tests.test_screen_batches import SEND, World


class Session:
    """A made-up Live session: one answer, then it is spent."""

    def __init__(self, world):
        self.world, self.number = world, world.opened

    async def __aenter__(self):
        if self.world.offline:
            raise OSError("no network")
        return self

    async def __aexit__(self, *_):
        self.world.closed += 1

    async def send_client_content(self, turns, turn_complete):
        if self.number in self.world.dead:
            raise ConnectionError("closed while it waited")
        self.world.asked.append((self.number, turns.parts))

    async def receive(self):
        yield NS(tool_call=None)
        if not self.world.speaks:
            call = NS(args={"now": "open it", "action": "click"})
            yield NS(tool_call=NS(function_calls=[call]))


@pytest.fixture
def world():
    state = NS(opened=0, closed=0, asked=[], dead=(), offline=False, speaks=False)

    def connect(instructions):
        assert instructions == "rules"
        state.opened += 1
        return Session(state)

    state.decider = live.Decider("rules", connect=connect)
    yield state
    state.decider.close()


def until(true):
    end = time.monotonic() + 3
    while not true() and time.monotonic() < end:
        time.sleep(0.01)
    assert true()


def test_the_next_session_is_open_before_it_is_needed(world):
    until(lambda: world.opened == 1)
    assert json.loads(world.decider.ask("what now?", [b"jpeg"]))["action"] == "click"
    until(lambda: world.opened == 2 and world.closed == 1)
    world.decider.ask("and now?", [])

    # Each question is alone in its session: nothing of an older screen in it.
    assert [number for number, _parts in world.asked] == [1, 2]
    assert world.asked[0][1][0].inline_data.data == b"jpeg"


def test_a_session_that_died_while_waiting_is_replaced(world):
    world.dead = (1,)
    assert world.decider.ask("what now?", [])
    assert world.asked[0][0] == 2


def test_after_two_failures_it_is_left_alone(world):
    world.speaks = True
    assert world.decider.ask("a", []) is None
    assert world.decider.ask("b", []) is None
    asked = len(world.asked)
    assert world.decider.ask("c", []) is None
    assert len(world.asked) == asked


def test_everything_is_closed_at_the_end(world):
    world.decider.ask("a", [])
    world.decider.close()
    assert world.closed == world.opened
    assert not world.decider._thread.is_alive()
    assert world.decider.ask("b", []) is None


def test_the_rules_stay_and_only_the_form_changes():
    rules = loop.quick_system("Windows")
    assert "SAFETY - only a step marked risky" in rules
    assert "Passwords, PINs, card numbers" in rules and "A TARGET is" in rules
    assert "REPLY WITH ONLY ONE JSON" not in rules and "@OS@" not in rules
    # Every action the loop knows can be told by the tool.
    fields = live.ACT["parameters"]["properties"]
    assert {"risk", "then", "cells", "board", "hold", "value", "status"} <= set(fields)
    assert "risk" in live.ACT["parameters"]["required"]


def test_what_the_tool_says_is_an_ordinary_step():
    step = loop.parse_step(
        json.dumps(
            {"now": "pay", "action": "click", "risk": "money", "target": {"id": 3}}
        )
    )
    assert (step.action, step.target.id, step.now) == ("click", 3, "pay")
    assert step.risk == "money"


def test_which_model_answers_which_question(monkeypatch):
    asked = []
    monkeypatch.setattr(
        gemini, "call", lambda _c, tier, **_: asked.append(tier) or NS(text="{}")
    )
    ask = screen_agent._make_ask(screen_agent._QUICK)
    ask(loop.LOCATE_SYSTEM, "p", [b"x"])
    ask(loop.PERMIT_SYSTEM, "p", [])
    ask(loop.JUDGE_SYSTEM, "p", [b"x"], think="light")
    screen_agent._make_ask("gemini-3.6-flash")(loop.LOCATE_SYSTEM, "p", [b"x"])

    careful = screen_agent._CAREFUL
    # Whether the task's words allow a payment is never the light model's matter.
    assert asked == [gemini.VISION_FAST, careful, careful, "gemini-3.6-flash"]


@pytest.mark.parametrize(
    "key, first, allowed", [("k", False, True), ("", False, False), ("k", True, False)]
)
def test_only_with_a_key_and_when_gemini_comes_first(monkeypatch, key, first, allowed):
    monkeypatch.setattr(gemini, "api_key", lambda: key)
    monkeypatch.setattr(gemini, "_provider_first", lambda: first)
    assert screen_agent._quick_allowed() is allowed


@pytest.mark.parametrize(
    "said, needs_check",
    [
        ('{"kind": "none"}', False),
        ('{"kind": "irreversible"}', True),
        ('{"kind": "money"}', True),
        (None, True),
    ],
)
def test_a_press_called_safe_is_read_again(said, needs_check):
    hooks = loop.Hooks(ask=lambda *_, **__: said)
    assert loop.presses_for_good(hooks, "t", "click", lambda: None) is needs_check


def test_what_counts_as_pressing():
    def step(**data):
        return loop.parse_step(json.dumps(data))

    button, box = NS(role="button"), NS(role="checkbox")
    assert loop._presses(step(action="click", target={"id": 1}), button)
    assert not loop._presses(step(action="click", target={"id": 1}), box)
    assert loop._presses(step(action="press", keys="enter"), None)
    assert not loop._presses(step(action="press", keys="tab"), None)
    assert loop._presses(step(action="type", text="ok", submit=True), box)
    assert not loop._presses(step(action="type", text="ok"), box)


class Quick:
    """The whole loop with a quick answer, the light reading and the full check."""

    def __init__(self, monkeypatch, answers, kind="none", allowed=False):
        self.world = World(monkeypatch)
        self.answers, self.kind, self.allowed = answers, kind, allowed
        self.approvals = []

    def ask(self, system, prompt, pictures):
        if system == loop.PRESS_SYSTEM:
            return json.dumps({"kind": self.kind}) if self.kind else None
        if system == loop.PERMIT_SYSTEM:
            return json.dumps({"kind": self.kind, "allowed": self.allowed})
        return self.world.ask(system, prompt, pictures)

    def run(self):
        def approve(asked, _irreversible):
            self.approvals.append(asked)
            return False

        return loop.run(
            "do it",
            loop.Hooks(
                ask=self.ask,
                approve=approve,
                decide=lambda _p, _i: self.answers.pop(0) if self.answers else None,
            ),
            os_name="windows",
            max_steps=3,
        )


SEND_IT = json.dumps(
    {
        "now": "send",
        "action": "click",
        "risk": "safe",
        "target": {"what": "c", "id": SEND},
    }
)


def test_a_quick_step_is_done_without_the_usual_request(monkeypatch):
    quick = Quick(monkeypatch, [SEND_IT])
    assert quick.run().status == loop.DONE
    assert quick.world.done == [("click", "Send")]
    assert quick.world.asked[0] == "decide" and quick.world.asked.count("decide") == 1
    assert not quick.approvals


def test_a_press_wrongly_called_safe_is_put_to_the_person(monkeypatch):
    quick = Quick(monkeypatch, [SEND_IT], kind="irreversible")
    quick.run()
    assert quick.approvals and not quick.world.done


def test_without_a_quick_answer_it_goes_the_usual_way(monkeypatch):
    for answers in ([None], ["not an object"]):
        quick = Quick(monkeypatch, answers)
        assert quick.run().status == loop.DONE
        assert quick.world.asked[0] == "decide"
