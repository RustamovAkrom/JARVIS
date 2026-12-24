""" "Allow until I lock or quit" (core/trust): who gives it, for what, how it ends."""

import sys
import threading
import time
from types import SimpleNamespace

import pytest

from core import confirm, tool_policy, trust
from core.confirm import GestureApprover, RemoteApprover, Risk
from core.system import lock
from core.tool_gateway import PENDING, Caller, Permit, Tool, ToolGateway
from core.tool_policy import ASK, Decision
from tests.qt_app import qt_app
from tests.test_approval_policy import SESSION, gate  # noqa: F401

HERE = Caller("conversation")
SCOPE = trust.Scope("chat:whatsapp:anna", "messages to Anna")


@pytest.fixture(autouse=True)
def computer(monkeypatch):
    """An unlocked computer that says so, and nothing left from another test."""
    state = SimpleNamespace(locked=False, watched=True, ended=None)

    def watch(ended):
        state.ended = ended
        return state.watched

    monkeypatch.setattr(lock, "watch", watch)
    monkeypatch.setattr(lock, "locked", lambda: state.locked)
    monkeypatch.setattr(trust, "_grants", {})
    monkeypatch.setattr(trust, "_listeners", [])
    monkeypatch.setattr(trust, "_requests_since_outside", 2)
    return state


@pytest.fixture
def world(gate):  # noqa: F811
    """send(text) asks for a message through the real gateway and question."""
    ran = []
    risk = SimpleNamespace(value=Risk.HIGH)

    def find(name):
        return Tool(name, lambda args: ran.append(args["text"]) or "sent")

    def decide(_tool, _args):
        return Decision(
            ASK, title="Send?", detail="d", risk=risk.value, trust=risk.scope
        )

    risk.scope = SCOPE
    gateway = ToolGateway(find, decide)

    def send(text="hi", caller=HERE, name="send_message"):
        answer = gateway.authorise(name, {"text": text}, caller)
        if isinstance(answer, Permit):
            gateway.execute(answer)
            return "ran"
        return answer.status

    def allow(approver=None, session=None, **how):
        """Ask once and answer with "until I lock or quit"."""
        caller = Caller("conversation", session) if session else HERE
        assert send("first", caller) == PENDING
        request_id = gate.shown[-1][2]
        how.setdefault("lasting", True)
        answer = confirm.approve(request_id, approver or gate.window, **how)
        deadline = time.monotonic() + 5
        while answer.ok and "first" not in ran and time.monotonic() < deadline:
            time.sleep(0.005)
        ran.clear()
        return answer

    return SimpleNamespace(send=send, allow=allow, ran=ran, risk=risk, gate=gate)


def asks_again(world):
    asked = world.send("again") == PENDING
    confirm.cancel()
    return asked and world.ran == []


def test_what_was_allowed_runs_without_a_question_and_is_logged(world):
    assert asks_again(world)
    assert world.allow().ok
    assert trust.labels() == ["messages to Anna"]
    assert [world.send("two"), world.send("three")] == ["ran", "ran"]
    assert world.ran == ["two", "three"]
    log = world.gate.log
    calls = log.with_name("tool_calls.jsonl").read_text()
    assert calls.count('"trusted"') == 2
    assert "Anna" not in calls + log.read_text(), "a recipient is not logged"


def test_an_ordinary_approval_covers_one_run(world):
    assert world.allow(lasting=False).ok
    assert asks_again(world)


def test_it_covers_nothing_else(world):
    world.allow()
    world.risk.scope = trust.Scope("chat:whatsapp:boris", "messages to Boris")
    assert asks_again(world)
    world.risk.scope = None
    assert asks_again(world)


@pytest.mark.parametrize("risk", [Risk.DESTRUCTIVE, Risk.PRIVILEGED])
def test_destructive_and_privileged_actions_always_ask(world, risk):
    world.allow()
    world.risk.value = risk
    assert asks_again(world), "trust that was given for something milder"
    trust.end("test")
    assert world.send("x") == PENDING
    assert "trust" not in confirm.pending_for(world.gate.window)
    confirm.cancel()
    assert world.allow().ok, "the approval itself still counts, once"
    assert trust.labels() == [] and asks_again(world)


@pytest.mark.parametrize(
    "approver", [RemoteApprover(SESSION), GestureApprover(), "yes", True]
)
def test_only_the_window_can_give_it(world, approver):
    world.risk.value = Risk.LOW
    for session in (None, SESSION):
        world.allow(approver, session)
        assert trust.labels() == []
        confirm.cancel()


def test_a_request_from_telegram_neither_gets_nor_uses_it(world):
    phone = Caller("telegram", SESSION)
    assert world.allow(session=SESSION).ok
    assert trust.labels() == []
    world.allow()
    assert world.send("from the phone", phone) == PENDING
    confirm.cancel()
    assert world.send("from the phone", Caller("telegram")) == PENDING


def test_nobody_but_the_approval_gives_it():
    """The model has no way to it, and no other code uses one."""
    from pathlib import Path

    root = Path(confirm.__file__).parents[1]
    users = [
        path.relative_to(root).as_posix()
        for folder in ("core", "actions", "plugins", "gui", "jarvis_core", "dashboard")
        for path in (root / folder).rglob("*.py")
        if "trust.grant(" in path.read_text("utf-8", "replace")
    ]
    assert users == ["core/confirm.py"]
    assert "trust.grant(" not in (root / "main.py").read_text("utf-8")


# ── how it ends ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize("state", [True, None])
def test_a_locked_or_unknown_computer_ends_it(world, computer, state):
    world.allow()
    computer.locked = state
    assert asks_again(world)
    computer.locked = False
    assert trust.labels() == [] and asks_again(world), "unlocking does not return it"


def test_the_event_alone_ends_it(world, computer):
    world.allow()
    computer.ended("the computer was locked")
    assert trust.labels() == [] and asks_again(world)


def test_losing_the_events_ends_it(world, computer):
    world.allow()
    computer.watched = False
    assert asks_again(world) and trust.labels() == []


@pytest.mark.parametrize(
    "computer_state", [{"watched": False}, {"locked": None}, {"locked": True}]
)
def test_it_is_not_offered_where_a_lock_would_not_be_noticed(
    world, computer, computer_state
):
    vars(computer).update(computer_state)
    assert world.send("x") == PENDING
    assert "trust" not in confirm.pending_for(world.gate.window)
    confirm.cancel()
    assert world.allow().ok
    assert trust.labels() == []


@pytest.mark.parametrize("clock", ["time", "monotonic"])
def test_it_lasts_an_hour_by_either_clock(world, monkeypatch, clock):
    world.allow()
    real = getattr(time, clock)
    monkeypatch.setattr(trust.time, clock, lambda: real() + 3590)
    assert world.send("in time") == "ran"
    monkeypatch.setattr(trust.time, clock, lambda: real() + 3601)
    world.ran.clear()
    assert trust.labels() == [] and asks_again(world)


def test_setting_the_clock_back_does_not_prolong_it(world, monkeypatch):
    world.allow()
    real = time.time
    monkeypatch.setattr(trust.time, "time", lambda: real() - 60)
    assert asks_again(world)


def test_reading_something_from_outside_pauses_it(world):
    world.allow()
    assert world.send("page", name="web_search") == "ran"
    world.ran.clear()
    assert asks_again(world), "the page may have asked for it"
    trust.begin_request()
    assert asks_again(world), "what the model read is still before it"
    assert "trust" not in (confirm.pending_for(world.gate.window) or {})
    trust.begin_request()
    assert world.send("later") == "ran"


def test_changes_are_told(world):
    told = []
    trust.listen(lambda labels, message: told.append((labels, message)))
    world.allow()
    trust.end("you ended it")
    assert not trust.end("twice")
    assert [labels for labels, _ in told] == [["messages to Anna"], []]
    assert "Anna" in told[0][1] and "you ended it" in told[1][1]


# ── what it can cover ────────────────────────────────────────────────────────


@pytest.fixture
def allowed(monkeypatch):
    settings = {"mode": "agent", "access_level": "approve"}
    grants = dict.fromkeys(["observe_screen", "click", "type", "clipboard"], True)
    monkeypatch.setattr(tool_policy, "_settings", lambda: (settings, grants))


def test_one_chat(allowed):
    def scope(**args):
        return tool_policy.evaluate("send_message", {"message_text": "x", **args}).trust

    anna = scope(receiver="Anna", platform="WhatsApp")
    assert anna.key == scope(receiver=" anna ").key, "WhatsApp is the default"
    assert anna.key != scope(receiver="Anna", platform="telegram").key
    assert anna.key != scope(receiver="Anna K").key
    for other in ({"receiver": ""}, {"receiver": "a@b.c", "platform": "gmail"}):
        assert scope(**other) is None
    assert scope(receiver="x" * 81) is None, "two long names could look alike"


def test_one_plugin_but_no_tool_of_ours(allowed):
    assert tool_policy.evaluate("mine", {}, external=True).trust.key == "plugin:mine"
    for name, args in (
        ("dev_agent", {}),
        ("open_app", {"app_name": "x"}),
        ("chat_takeover", {}),
        ("file_controller", {"action": "delete", "path": "x"}),
        ("file_processor", {"action": "run", "file_path": "x"}),
        ("telegram_remote", {"action": "pair"}),
        ("network_intelligence", {"action": "start_capture"}),
    ):
        assert tool_policy.evaluate(name, args).trust is None, name


@pytest.mark.parametrize(
    "tool", "send_email create_payment run_query delete_file add_member".split()
)
def test_connected_tools_that_matter_always_ask(tool):
    facts = {"automatic": False, "risk": Risk.HIGH, "connection": "c1"}
    decide = tool_policy.connected_decision
    assert decide(tool, {}, destructive=False, **facts).trust is None
    assert decide("list_issues", {}, destructive=True, **facts).trust is None
    scope = decide("list_issues", {}, destructive=False, **facts).trust
    assert scope.key == "connected:c1:list_issues"


def test_the_quiet_tools_exist():
    known = {**tool_policy.RULES, **tool_policy._READ_ONLY}
    assert set(known) >= tool_policy.QUIET


# ── the windows and the system ───────────────────────────────────────────────


def test_the_qt_question_offers_it_only_when_it_is_possible(world, monkeypatch):
    qt_app()
    from PyQt6.QtWidgets import QPushButton

    from gui.app.main_window import ConfirmBanner

    monkeypatch.setattr(ConfirmBanner, "ARM_MS", 0)
    plain = ConfirmBanner("Send?", "d")
    assert plain.findChild(QPushButton, "allow_longer") is None
    banner = ConfirmBanner("Send?", "d", trust="messages to Anna")
    button = banner.findChild(QPushButton, "allow_longer")
    assert not button.isEnabled(), "not at once"
    pressed = []
    banner.allowed_longer.connect(lambda: pressed.append("longer"))
    banner.answered.connect(pressed.append)
    deadline = time.monotonic() + 5
    while not button.isEnabled() and time.monotonic() < deadline:
        qt_app().processEvents()
    button.click()
    assert pressed == ["longer"]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows events")
def test_windows_tells_when_the_computer_is_locked_or_sleeps(monkeypatch):
    import ctypes

    monkeypatch.undo()  # the real module
    heard = []
    arrived = threading.Event()
    before = lock._ended
    try:
        assert lock.watch(lambda reason: heard.append(reason) or arrived.set())
        assert lock.locked() in (True, False, None)
        send = ctypes.WinDLL("user32").SendMessageW
        send.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t]
        send.argtypes += [ctypes.c_ssize_t]
        for message, what in ((0x2B1, 8), (0x2B1, 7), (0x2B1, 2), (0x218, 4)):
            send(lock._window, message, what, 0)
        assert heard == ["the computer was locked"] * 2 + ["the computer went to sleep"]
    finally:
        lock._ended = before


@pytest.mark.skipif(sys.platform == "win32", reason="other systems")
def test_elsewhere_it_is_unknown(monkeypatch):
    monkeypatch.undo()
    assert lock.locked() is None and not lock.watch(print)
