"""The person changes a screen task, makes it wait, or takes the mouse."""

import threading

import pytest

from core import screenact, tool_policy
from plugins import _screen_loop as loop
from plugins import screen_agent
from plugins._screen_person import STILL_S, Person
from tests.test_screen_batches import EMAIL, FORM, NAME, World, click, fill


def work(world, **hooks):
    approve = hooks.pop("approve", lambda *_: True)
    more = hooks.pop("more", {})
    return loop.run(
        "fill in the form",
        loop.Hooks(ask=world.ask, approve=approve, **hooks),
        os_name="windows",
        **more,
    )


def test_new_words_drop_what_was_decided_and_join_the_task(monkeypatch):
    world = World(monkeypatch, FORM, fill(EMAIL, "other"))
    said = []
    world.after[1] = lambda: said.append("no, leave the name, only the email") or ""
    assert work(world, news=lambda: [said.pop()] if said else []).status == loop.DONE
    assert world.names == ["Name", "Email"]  # not the box of the old decision
    assert "only the email" not in world.prompts[0]
    assert all("only the email" in prompt for prompt in world.prompts[1:])


def test_words_said_while_the_model_thinks_come_before_its_action(monkeypatch):
    world = World(monkeypatch, fill(NAME, "Anna"), fill(NAME, "Olga"))
    said, ask = [], world.ask

    def slow(system, prompt, pictures):
        if system not in (loop.GATE_SYSTEM, loop.JUDGE_SYSTEM) and not world.prompts:
            said.append("Olga, not Anna")
        return ask(system, prompt, pictures)

    world.ask = slow
    work(world, news=lambda: [said.pop()] if said else [])
    assert world.names == ["Name"] and world.controls[0].value == "Olga"


def test_a_finished_task_is_not_finished_when_it_has_changed(monkeypatch):
    world = World(monkeypatch, {**fill(NAME, "Anna"), "finishes": True}, fill(EMAIL, "x"))
    said, ask = [], world.ask

    def judging(system, prompt, pictures):
        if system == loop.JUDGE_SYSTEM and len(world.names) == 1:
            said.append("and the email too")
        return ask(system, prompt, pictures)

    world.ask = judging
    assert work(world, news=lambda: [said.pop()] if said else []).status == loop.DONE
    assert world.names == ["Name", "Email"]


def test_changing_the_task_is_never_a_yes(monkeypatch):
    world = World(monkeypatch, fill(NAME, "Anna"), fill(EMAIL, "x"))
    said, asked = [], []

    def approve(what, _final):
        asked.append(what)
        if len(asked) == 1:
            said.append("the email instead")
            return False
        return True

    result = work(
        world,
        approve=approve,
        news=lambda: [said.pop()] if said else [],
        more={"confirm_every_step": True},
    )
    assert result.status == loop.DONE and world.names == ["Email"]
    assert len(asked) == 2  # the new step was asked about anew


def test_it_waits_and_goes_on(monkeypatch):
    world = World(monkeypatch, fill(NAME, "Anna"))
    left = [3]

    def paused():
        left[0] -= 1
        return left[0] > 0

    assert work(world, paused=paused).status == loop.DONE
    assert "asked you to wait" in world.prompts[0]


def test_a_pause_can_be_ended_by_stop(monkeypatch):
    world = World(monkeypatch, fill(NAME, "Anna"))
    stop = threading.Event()

    def paused():
        stop.set()
        return True

    assert work(world, paused=paused, more={"stop": stop}).status == loop.STOPPED
    assert world.names == []


def test_the_mouse_of_the_person_comes_first(monkeypatch):
    world = World(monkeypatch, FORM, click(3))
    monkeypatch.setattr(screenact, "step_aside", lambda: False)

    class Hand:
        touched = False
        waited = 0

        def mark(self):
            pass

        def used(self):
            return self.touched

        def wait(self, _stopped):
            self.waited, self.touched = self.waited + 1, False

    hand = Hand()
    world.after[1] = lambda: setattr(hand, "touched", True) or ""
    assert work(world, person=hand).status == loop.DONE
    assert hand.waited == 1 and world.names[:2] == ["Name", "Agree"]
    assert "do not undo it" in world.prompts[1]


# ── noticing the person ──────────────────────────────────────────────────────


class Desk:
    def __init__(self):
        self.now, self.at, self.key = 100.0, (10, 10), 0.0
        self.plans = []

    def sleep(self, seconds):
        self.now += seconds
        if self.plans:
            self.plans.pop(0)()

    def person(self, idle=True):
        return Person(
            lambda: self.at,
            (lambda: self.now - self.key) if idle else (lambda: None),
            lambda: self.now,
            self.sleep,
        )


def test_a_trembling_mouse_is_nobody_and_a_moved_one_is():
    desk = Desk()
    person = desk.person()
    desk.now += 1
    assert not person.used()
    desk.at, desk.key = (12, 10), desk.now
    assert not person.used()
    desk.at = (60, 10)
    assert person.used()
    person.mark()
    assert not person.used()


def test_a_key_counts_where_the_system_tells():
    for idle in (True, False):
        desk = Desk()
        person = desk.person(idle)
        desk.now += 1
        desk.key = desk.now
        assert person.used() is idle


def test_it_waits_until_the_hand_is_still():
    desk = Desk()
    person = desk.person(idle=False)

    def move():
        desk.at = (desk.at[0] + 50, 10)

    desk.plans = [move] * 10
    started = desk.now
    person.wait(lambda: False)
    assert desk.now - started == pytest.approx(1.0 + STILL_S, abs=0.3)
    person.wait(lambda: True)  # stopped: at once


# ── the tool ─────────────────────────────────────────────────────────────────


@pytest.fixture
def running(monkeypatch):
    state = dict(
        screen_agent._state,
        running=True,
        news=[],
        paused=False,
        pending="",
        approved=False,
        phone_chat=None,
        goal="a",
        confirm=threading.Event(),
    )
    monkeypatch.setattr(screen_agent, "_state", state)
    monkeypatch.setattr(screen_agent, "_phone_chat", lambda: None)
    return state


def test_a_change_reaches_the_work(running):
    assert "Changed" in screen_agent.run({"action": "change", "goal": " the  blue one "})
    assert running["news"] == ["the blue one"]
    screen_agent.run({"action": "change"})
    assert len(running["news"]) == 1


def test_a_change_withdraws_an_open_question(running):
    running.update(pending="send it", approved=True)
    screen_agent.run({"action": "change", "goal": "not to Ali"})
    assert running["confirm"].is_set() and not running["approved"]


def test_a_task_of_the_computer_is_not_changed_from_the_phone(running, monkeypatch):
    monkeypatch.setattr(screen_agent, "_phone_chat", lambda: 5)
    assert "another place" in screen_agent.run({"action": "change", "goal": "x"})
    assert running["news"] == []


def test_waiting_and_going_on(running):
    screen_agent.run({"action": "pause"})
    assert running["paused"]
    screen_agent.run({"action": "continue"})
    assert not running["paused"]
    running["running"] = False
    for action in ("pause", "resume", "change"):
        said = screen_agent.run({"action": action, "goal": "x"})
        assert "not doing" in said or "Nothing" in said


def test_waiting_needs_no_permission_and_a_change_does():
    harmless = tool_policy._HARMLESS["screen_agent"]
    assert {"pause", "resume"} <= harmless and "change" not in harmless
