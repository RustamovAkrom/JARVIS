"""Several actions from one request: what may go together, and when it stops."""

import json
from dataclasses import replace

import pytest
from PIL import Image

from core import screenact, screenview
from core.screenview import Element, View
from plugins import _screen_eyes as eyes
from plugins import _screen_loop as loop


def control(role, name, top, **more):
    return Element(0, role, name, more.pop("value", ""), 100, top, 300, 30, **more)


def fill(number, text, **more):
    return {"action": "type", "target": {"what": "f", "id": number}, "text": text, **more}


def click(number, **more):
    return {"action": "click", "target": {"what": "c", "id": number}, **more}


NAME, EMAIL, AGREE, VOLUME, SEND = 1, 2, 3, 4, 5


class World:
    """A window with a form, a stand-in for the model, and a record of both."""

    def __init__(self, monkeypatch, *replies):
        self.controls = [
            control("edit", "Name", 100),
            control("edit", "Email", 200),
            control("checkbox", "Agree", 300, checked=False),
            control("slider", "Volume", 400),
            control("button", "Send", 500),
        ]
        self.rect, self.pid = (0, 0, 1920, 1080), 7
        self.replies = list(replies)
        self.done, self.asked, self.prompts = [], [], []
        self.verdicts = [True] * 9
        self.after = {}  # after how many actions something happens
        self.settled = eyes.Settled(0.01, None, 0.5, True)
        patch = monkeypatch.setattr
        patch(screenview, "look", self.look)
        patch(screenview, "pid_at", lambda *_: self.pid)
        patch(screenview, "foreground_pid", lambda: self.pid)
        patch(screenview, "outranks_us", lambda _pid: False)
        patch(screenview, "focused_editable", lambda: False)
        patch(screenact, "step_aside", lambda: False)
        patch(eyes, "capture", self.capture)
        patch(eyes, "named_controls", lambda view, _frame: list(view.elements))
        patch(eyes, "snapshot", self.no_picture)
        patch(eyes, "settle", lambda *_a, **_k: self.settled)
        patch(loop, "_act", self.act)
        patch(loop.time, "sleep", lambda _s: None)

    def no_picture(self, _monitor):
        raise OSError

    def look(self):
        return View(
            os_name="windows",
            source="uia",
            app="form.exe",
            title="Form",
            pid=self.pid,
            bounds=(0, 0, 1920, 1080),
            window_rect=self.rect,
            elements=list(self.controls),
        )

    def capture(self, _view):
        screen = {"left": 0, "top": 0, "width": 1920, "height": 1080}
        return eyes.Frame(
            image=Image.new("RGB", (192, 108)),
            monitor=screen,
            px=0.1,
            own=[],
            jpeg=b"",
            grid=b"",
        )

    def act(self, step, target, *_rest):
        self.done.append((step.action, target.name))
        at = self.controls.index(target)
        if step.action == "click" and target.checked is not None:
            self.controls[at] = replace(target, checked=not target.checked)
        if step.action == "type":
            self.controls[at] = replace(target, value=step.text)
        happens = self.after.get(len(self.done))
        detail = happens() if happens else ""
        if isinstance(detail, screenact.Act):
            return detail
        return screenact.Act(ok=True, action=step.action, detail=detail or "")

    def ask(self, system, prompt, _pictures):
        if system == loop.GATE_SYSTEM:
            return '{"needs_user": false}'
        if system == loop.DESCRIBE_SYSTEM:
            return "{}"
        if system == loop.JUDGE_SYSTEM:
            self.asked.append("check")
            return json.dumps({"done": self.verdicts.pop(0), "missing": "the email"})
        self.asked.append("decide")
        self.prompts.append(prompt)
        done = {"action": "none", "status": "DONE", "evidence": "all of it"}
        return json.dumps(self.replies.pop(0) if self.replies else done)

    def run(self, **more):
        approve = more.pop("approve", lambda *_: True)
        hooks = loop.Hooks(ask=self.ask, approve=approve)
        return loop.run("fill in the form", hooks, os_name="windows", **more)

    @property
    def names(self):
        return [name for _action, name in self.done]


FORM = fill(NAME, "Anna", then=[fill(EMAIL, "anna at example"), click(AGREE)])


def test_a_form_is_filled_in_with_one_decision(monkeypatch):
    world = World(monkeypatch, {**FORM, "finishes": True})
    result = world.run()
    assert result.status == loop.DONE
    assert world.names == ["Name", "Email", "Agree"]
    assert world.asked == ["decide", "check"]


def test_a_button_is_never_pressed_without_a_look(monkeypatch):
    world = World(
        monkeypatch, fill(NAME, "Anna", then=[click(SEND), fill(EMAIL, "x")], finishes=True)
    )
    world.run()
    assert world.names == ["Name"]
    assert world.asked[:2] == ["decide", "decide"]  # and it is not called finished


@pytest.mark.parametrize(
    "item",
    [
        fill(EMAIL, "x", submit=True),
        fill(EMAIL, "x\n"),
        fill(EMAIL, "ctrl+w"),  # keys sent as text are pressed
        fill(EMAIL, "x", risk="irreversible"),
        fill(NAME, "again"),
        fill(99, "x"),
        {"action": "type", "text": "x", "target": {"what": "f", "x": 200, "y": 200}},
        click(AGREE, hold=["ctrl"]),
        {"action": "press", "keys": "enter"},
        {"action": "open", "app": "Mail"},
        {"action": "nonsense"},
        "text",
    ],
)
def test_what_does_not_go_together(monkeypatch, item):
    world = World(monkeypatch, fill(NAME, "Anna", then=[item]))
    world.run()
    assert world.names == ["Name"]


def test_a_secret_or_disabled_field_is_left_to_the_next_look(monkeypatch):
    for change in ({"protected": True}, {"enabled": False}):
        world = World(monkeypatch, FORM)
        world.controls[1] = replace(world.controls[1], **change)
        world.run()
        assert world.names == ["Name"]


def test_nothing_goes_along_with_a_button(monkeypatch):
    world = World(monkeypatch, click(SEND, then=[fill(NAME, "Anna")]))
    world.run()
    assert world.names == ["Send"]


def spoil(world, what):
    def happens():
        if what == "another window":
            world.pid = 8
        elif what == "moved":
            world.rect = (50, 0, 1920, 1080)
        elif what == "field gone":
            del world.controls[1]
        elif what == "two of that name":
            world.controls[1:2] = [control("edit", "Email", 210), control("edit", "Email", 240)]
        elif what == "now secret":
            world.controls[1] = replace(world.controls[1], protected=True)
        elif what == "not read back":
            return loop.UNREAD
        elif what == "failed":
            return screenact.Act(ok=False, action="type", error="no")
        elif what == "still loading":
            world.settled = eyes.Settled(0.01, None, 4.0, False)
        elif what == "new screen":
            world.settled = eyes.Settled(0.6, None, 0.5, True)
        return ""

    return happens


@pytest.mark.parametrize(
    "what",
    ["another window", "moved", "field gone", "two of that name", "now secret",
     "not read back", "failed", "still loading", "new screen"],
)
def test_the_rest_is_dropped_when_something_differs(monkeypatch, what):
    world = World(monkeypatch, {**FORM, "finishes": True})
    world.after = {1: spoil(world, what)}
    world.run()
    assert world.names == ["Name"]
    assert world.asked[:2] == ["decide", "decide"]
    assert "NOT done after it, look again: type 'anna at example'" in world.prompts[1]


def test_a_box_that_did_not_flip_ends_it(monkeypatch):
    world = World(monkeypatch, click(AGREE, then=[fill(NAME, "Anna")]))

    def unflip():
        world.controls[2] = replace(world.controls[2], checked=False)

    world.after = {1: unflip}
    world.run()
    assert world.names == ["Agree"]


def test_a_field_that_moved_in_the_list_is_still_found(monkeypatch):
    world = World(monkeypatch, FORM)
    world.after = {1: lambda: world.controls.insert(0, control("text", "Hint", 50))}
    world.run()
    assert world.names == ["Name", "Email", "Agree"]


def test_step_by_step_when_every_step_is_asked_about(monkeypatch):
    for more in ({"confirm_every_step": True}, {"show_me": True}):
        world = World(monkeypatch, FORM)
        world.run(**more)
        assert world.names == ["Name"]


def test_the_check_decides_whether_it_is_finished(monkeypatch):
    world = World(
        monkeypatch,
        fill(NAME, "Anna", finishes=True),
        fill(EMAIL, "anna at example", finishes=True),
    )
    world.verdicts = [False, True]
    result = world.run()
    assert result.status == loop.DONE
    assert "the email" in world.prompts[1]
    # After a wrong "finishes" the model says itself when it is done.
    assert world.asked == ["decide", "check", "decide", "decide", "check"]


def test_no_answer_from_the_check_is_not_a_yes(monkeypatch):
    world = World(monkeypatch, fill(NAME, "Anna", finishes=True))
    world.verdicts = [None, True]
    world.run()
    assert world.asked == ["decide", "check", "decide", "check"]


def test_a_risky_button_is_still_asked_about(monkeypatch):
    world = World(monkeypatch, FORM, click(SEND, risk="irreversible", finishes=True))
    questions = []
    monkeypatch.setattr(loop, "permitted", lambda *_a: ("irreversible", False))
    result = world.run(approve=lambda *a: questions.append(a) or False)
    assert result.status == loop.STOPPED and len(questions) == 1
    assert "Send" not in world.names
