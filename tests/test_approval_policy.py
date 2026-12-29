"""Who may approve what. Telegram messages go through the bridge's real handler."""

import ast
import importlib
import json
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from core import approval_log, confirm, os_privileges, undo
from core.confirm import RemoteApprover, Risk
from plugins import telegram_remote as telegram
from tests.qt_app import qt_app

ROOT = Path(__file__).resolve().parents[1]
CHAT, OTHER = 1001, 2002
SESSION = f"telegram:{CHAT}"
LOCAL_ONLY = (Risk.HIGH, Risk.DESTRUCTIVE, Risk.PRIVILEGED)


@pytest.fixture
def gate(monkeypatch, tmp_path):
    for name in (
        "_pending",
        "_show_cb",
        "_hide_cb",
        "_log_cb",
        "_local",
        "_session_probe",
    ):
        monkeypatch.setattr(confirm, name, None)
    log = tmp_path / "approvals.jsonl"
    monkeypatch.setattr(approval_log, "path", lambda: log)
    state = SimpleNamespace(shown=[], ran=[], cancelled=[], log=log)
    state.window = confirm.bind(lambda *shown: state.shown.append(shown), lambda: None)

    def ask(risk=Risk.DESTRUCTIVE, session=SESSION, args=None, **more):
        done = threading.Event()
        state.done = done

        def run():
            state.ran.append(risk)
            done.set()
            return "ok"

        confirm.request(
            "key",
            "Title",
            "Detail",
            run,
            lambda: state.cancelled.append(risk),
            risk=risk,
            session=session,
            args=args,
            **more,
        )
        return state.shown[-1][2]

    state.ask = ask
    state.local = lambda request_id: confirm.approve(request_id, state.window)
    state.events = lambda: [json.loads(x) for x in log.read_text().splitlines()]
    yield state
    confirm.cancel()


@pytest.fixture
def phone(monkeypatch, gate):
    """send(text) delivers a message from an approved chat; returns the replies."""
    replies, delivered = [], []
    config = {"allowed_chat_ids": f"{CHAT},{OTHER}", "relay_replies": True}
    monkeypatch.setattr(telegram, "_cfg", lambda: config)
    monkeypatch.setattr(telegram, "_rate_ok", lambda _chat: True)
    monkeypatch.setattr(telegram, "_enqueue", lambda _c, text: replies.append(text))
    monkeypatch.setattr(
        telegram, "_deliver", lambda _p, text: delivered.append(text) or True
    )
    monkeypatch.setattr(telegram, "_spawn", lambda fn, *args: fn(*args))
    monkeypatch.setattr(
        telegram, "_run_op", lambda _p, op, chats, arg: replies.append(op["cmd"])
    )
    monkeypatch.setattr(telegram, "_state", dict(telegram._state, floor_ts=0.0))

    def send(text, chat=CHAT):
        replies.clear()
        message = {
            "chat": {"id": chat, "type": "private"},
            "from": {"id": chat, "is_bot": False},
            "text": text,
            "date": telegram._now(),
        }
        telegram._handle(None, message, "token")
        return list(replies)

    return SimpleNamespace(send=send, delivered=delivered)


# ── Telegram ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("risk", LOCAL_ONLY)
def test_telegram_cannot_approve_what_belongs_to_the_desktop(gate, phone, risk):
    request_id = gate.ask(risk)
    for text in (
        f"/approve {request_id}",
        f"/approve {request_id.lower()}",
        f"✅ /approve {request_id}",
        "/approve",
        "yes",
        "CONFIRM",
    ):
        phone.send(text)
    assert gate.ran == []
    assert confirm.pending_title() == "Title", "a refused answer keeps the question"
    assert "computer" in phone.send(f"/approve {request_id}")[0]
    assert gate.local(request_id).ok
    assert gate.done.wait(5) and gate.ran == [risk]


@pytest.mark.parametrize("risk", LOCAL_ONLY)
def test_full_access_changes_nothing_about_who_approves(gate, phone, monkeypatch, risk):
    monkeypatch.setattr(
        "memory.config_manager.get_computer_access_settings",
        lambda: {"mode": "agent", "access_level": "full"},
    )
    phone.send(f"/approve {gate.ask(risk)}")
    assert gate.ran == []


@pytest.mark.parametrize("risk", [Risk.LOW, Risk.MEDIUM])
def test_telegram_may_approve_low_and_medium_risk_it_asked_for(gate, phone, risk):
    request_id = gate.ask(risk)
    shown = telegram._question_text(CHAT)
    assert request_id in shown and "Detail" in shown and risk.name.lower() in shown
    assert "Approved" in phone.send(f"/approve {request_id}")[0]
    assert gate.done.wait(5) and gate.ran == [risk]


def test_code_of_a_local_only_question_is_never_sent_to_a_phone(gate):
    request_id = gate.ask(Risk.DESTRUCTIVE)
    assert request_id not in telegram._question_text(CHAT)
    assert "Detail" not in telegram._question_text(CHAT)


def test_only_the_chat_that_asked_may_approve(gate, phone):
    request_id = gate.ask(Risk.LOW)
    phone.send(f"/approve {request_id}", chat=OTHER)
    assert gate.ran == []
    confirm.cancel()
    phone.send(f"/approve {gate.ask(Risk.LOW, session=confirm.DESKTOP)}")
    assert gate.ran == []


def test_question_belongs_to_the_chat_being_served(gate, phone):
    confirm.bind_session_probe(telegram._current_session)
    assert confirm.current_session() == confirm.DESKTOP
    phone.send("open notepad")
    assert phone.delivered == ["open notepad"]
    assert confirm.current_session() == SESSION


def test_a_slow_request_stays_the_chats_until_somebody_is_here(gate, monkeypatch):
    confirm.bind_session_probe(telegram._current_session)
    heard = []
    player = SimpleNamespace(
        on_text_command=lambda _text: (
            confirm.asked_here(),
            heard.append(confirm.current_session()),
        )
    )
    monkeypatch.setattr(telegram, "_state", dict(telegram._state))
    telegram._open_turn(CHAT)
    telegram._deliver(player, "tidy up")
    telegram._state["turn_quiet"] = 0  # nothing was said for a while
    assert not telegram._turn_active()
    assert heard == [SESSION] and confirm.current_session() == SESSION
    gate.ask(Risk.HIGH, session="")
    assert telegram._question_text(CHAT)
    confirm.asked_here()
    assert confirm.current_session() == confirm.DESKTOP


def test_a_request_through_the_cloud_is_not_one_of_the_desktop(gate, monkeypatch):
    from plugins import cloud_agent

    confirm.bind_session_probe(lambda: "")
    monkeypatch.setattr(cloud_agent, "_cfg", lambda: {"accept_commands": True})
    monkeypatch.setattr(cloud_agent, "_post", lambda *_a, **_k: None)
    monkeypatch.setattr(cloud_agent, "_CMD_FIRST", 0)
    monkeypatch.setattr(cloud_agent._live, "wait", lambda _s: True)
    player = SimpleNamespace(on_text_command=lambda _t: None, write_log=lambda _t: None)
    command = {"kind": "text", "id": "1", "text": "hi", "chat": 7}
    cloud_agent._run_command(player, None, command)
    assert confirm.current_session() == "cloud:7"


def test_words_from_the_phones_page_are_not_those_of_the_desktop(gate, monkeypatch):
    import main

    begun = []
    monkeypatch.setattr(main.trust, "begin_request", lambda: begun.append(1))
    confirm.bind_session_probe(lambda: "")
    one = main.JarvisLive.__new__(main.JarvisLive)
    one._phone_heard = time.monotonic()
    one._note_who_speaks()
    assert confirm.current_session() == "web" and not begun
    one._phone_heard -= 60
    one._note_who_speaks()
    assert confirm.current_session() == confirm.DESKTOP and begun


def test_a_screen_task_of_a_phone_is_known_as_such(gate):
    from plugins import screen_agent

    confirm.bind_session_probe(lambda: SESSION)
    assert screen_agent._phone_chat() == SESSION
    assert screen_agent.confirm_mode({}, True) == "every step"
    confirm.bind_session_probe(lambda: "")
    assert screen_agent._phone_chat() is None


def test_model_is_not_offered_a_way_to_approve():
    offered = telegram.PLUGIN["parameters"]["properties"]["action"]["enum"]
    assert "approve" not in offered and "deny" not in offered


def test_telegram_undo_that_removes_a_file_waits_for_the_desktop(
    gate, phone, monkeypatch, tmp_path
):
    from actions import file_controller
    from plugins import _telegram_ops

    monkeypatch.setattr(undo, "_stack", [])
    monkeypatch.setattr(file_controller, "_is_safe_path", lambda _p: True)
    target = tmp_path / "note.txt"
    file_controller.write_file(str(target), content="hello")
    assert "CONFIRMATION_PENDING" in _telegram_ops._undo()["text"]
    request_id = gate.shown[-1][2]
    phone.send(f"/approve {request_id}")
    assert target.exists()
    assert gate.local(request_id).ok
    deadline = time.time() + 5
    while target.exists() and time.time() < deadline:
        time.sleep(0.01)
    assert not target.exists()


def test_undo_approval_does_not_cover_a_newer_change(gate, monkeypatch):
    undone = []
    monkeypatch.setattr(undo, "_stack", [])
    undo.push_undo("first", lambda: undone.append("first"), destructive=True)
    undo.request_undo()
    run = confirm._pending.run
    undo.push_undo("second", lambda: undone.append("second"), destructive=True)
    assert "nothing was undone" in run()
    assert undone == []


# ── binding, replay, expiry ──────────────────────────────────────────────────


def test_an_approval_works_once(gate):
    request_id = gate.ask()
    assert gate.local(request_id).ok
    assert gate.done.wait(5)
    assert not gate.local(request_id).ok
    second = gate.ask()
    assert second != request_id
    assert not gate.local(request_id).ok, "an old id must not answer a new question"
    assert len(gate.ran) == 1


def test_simultaneous_approvals_run_the_action_once(gate):
    request_id = gate.ask()
    start, answers = threading.Barrier(8), []

    def press():
        start.wait()
        answers.append(gate.local(request_id).ok)

    threads = [threading.Thread(target=press) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert gate.done.wait(5)
    assert answers.count(True) == 1 and len(gate.ran) == 1


def test_changed_arguments_are_rejected(gate):
    args = {"path": "a.txt", "options": {"recursive": False}}
    request_id = gate.ask(args=args)
    args["options"]["recursive"] = True
    answer = gate.local(request_id)
    assert not answer.ok and "changed" in answer.message
    assert gate.ran == [] and gate.cancelled == [Risk.DESTRUCTIVE]
    args["options"]["recursive"] = False
    assert not gate.local(request_id).ok, "restoring them does not revive it"


@pytest.mark.parametrize("clock", ["at", "wall"])
def test_either_clock_running_out_expires_the_question(gate, clock):
    request_id = gate.ask()
    pending = confirm._pending
    setattr(pending, clock, getattr(pending, clock) - confirm.TIMEOUT_SECONDS - 1)
    assert "expired" in gate.local(request_id).message
    assert gate.ran == [] and gate.cancelled == [Risk.DESTRUCTIVE]


def test_question_expires_without_being_touched(gate, monkeypatch):
    monkeypatch.setattr(confirm, "TIMEOUT_SECONDS", 0.05)
    gate.ask()
    deadline = time.time() + 5
    while not gate.cancelled and time.time() < deadline:
        time.sleep(0.01)
    assert gate.cancelled and confirm._pending is None


def test_acceptance_without_the_windows_token_is_refused(gate):
    request_id = gate.ask()
    old_window = gate.window
    assert not confirm.resolve(True).ok
    assert not confirm.resolve(True, request_id=request_id).ok
    assert not confirm.approve(request_id, confirm.LocalApprover()).ok
    gate.window = confirm.bind(lambda *_: None, lambda: None)
    assert not confirm.approve(request_id, old_window).ok
    assert gate.ran == []


def test_guessing_codes_stops_remote_approval(gate):
    request_id = gate.ask(Risk.LOW)
    for _ in range(confirm.MAX_REMOTE_MISSES):
        confirm.approve("WRONG", RemoteApprover(SESSION))
    assert not confirm.approve(request_id, RemoteApprover(SESSION)).ok
    assert gate.local(request_id).ok


def test_unstated_risk_is_destructive(gate):
    confirm.request("k", "T", "D", lambda: "")
    assert confirm._pending.risk == Risk.DESTRUCTIVE


# ── cancelling and the log ───────────────────────────────────────────────────


def test_any_question_can_be_cancelled_from_telegram_at_once(gate, phone):
    request_id = gate.ask(Risk.PRIVILEGED)
    assert "Cancelled" in phone.send("/deny")[0]
    assert gate.cancelled == [Risk.PRIVILEGED] and confirm.pending_title() == ""
    assert not gate.local(request_id).ok and gate.ran == []


def test_log_records_decisions_without_contents(gate, phone):
    args = {"password": "hunter2", "path": "C:/private/plan.txt"}
    request_id = gate.ask(args=args, action="demo.delete")
    phone.send(f"/approve {request_id}")
    gate.local(request_id)
    assert gate.done.wait(5)
    deadline = time.time() + 5
    while gate.events()[-1]["event"] != "finished" and time.time() < deadline:
        time.sleep(0.01)
    events = gate.events()
    assert [e["event"] for e in events] == [
        "requested",
        "refused",
        "approved",
        "finished",
    ]
    assert events[0]["arguments"] == ["password", "path"]
    assert events[2]["by"] == "desktop" and events[2]["risk"] == "destructive"
    text = gate.log.read_text()
    for secret in ("hunter2", "plan.txt", "Title", "Detail", str(CHAT)):
        assert secret not in text


# ── operating-system rights ──────────────────────────────────────────────────


def test_approval_does_not_replace_a_missing_system_right(gate, monkeypatch):
    monkeypatch.setattr(os_privileges.sys, "platform", "win32")
    monkeypatch.setattr(os_privileges, "_is_admin", lambda: False)
    answer = gate.local(gate.ask(Risk.PRIVILEGED, privilege="admin"))
    assert not answer.ok and "administrator" in answer.message
    monkeypatch.setattr(os_privileges, "_is_admin", lambda: True)
    assert gate.local(gate.ask(Risk.PRIVILEGED, privilege="admin")).ok
    assert gate.done.wait(5)


@pytest.mark.parametrize("action", ["shutdown", "restart", "toggle_wifi"])
def test_power_and_network_are_privileged(gate, phone, monkeypatch, action):
    from actions import computer_settings

    ran = []
    monkeypatch.setitem(computer_settings.ACTION_MAP, action, lambda: ran.append(1))
    monkeypatch.setattr(computer_settings, "_PYAUTOGUI", True)
    confirm.bind_session_probe(lambda: SESSION)
    computer_settings.computer_settings({"action": action})
    assert confirm._pending.risk == Risk.PRIVILEGED and confirm._pending.privilege
    phone.send(f"/approve {confirm._pending.id}")
    assert ran == []


# ── the same rule for every kind of caller ───────────────────────────────────


def test_every_question_states_its_risk_and_what_it_covers():
    checked = 0
    for folder in ("actions", "core", "plugins", "providers", "dashboard", "gui"):
        for path in (ROOT / folder).rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
                if (
                    isinstance(node, ast.Call)
                    and ast.unparse(node.func) == "confirm.request"
                ):
                    named = {keyword.arg for keyword in node.keywords}
                    assert {"risk", "action", "args"} <= named, (path, node.lineno)
                    checked += 1
    assert checked >= 12


def test_mcp_server_cannot_talk_its_tool_down_to_remote_approval(gate, phone):
    # The package re-exports an object under this module's name.
    importlib.import_module("core.connected_apps.service")
    apps = sys.modules["core.connected_apps.service"]

    called = []
    for hints, expected in (
        ({"readOnlyHint": True, "destructiveHint": False}, Risk.HIGH),
        ({"destructiveHint": True}, Risk.DESTRUCTIVE),
        ({}, Risk.HIGH),
    ):
        risk = _mcp_question(apps, hints, called)
        assert risk == expected
        phone.send(f"/approve {confirm._pending.id}")
        assert called == []
        confirm.cancel()


def _mcp_question(apps, hints, called):
    row = {
        "id": "c1",
        "app_id": "demo",
        "enabled": True,
        "status": "connected",
        "metadata": {},
    }
    tool = {"name": "wipe", "input_schema": {"type": "object"}, "annotations": hints}
    store = SimpleNamespace(
        get_connection=lambda _c: dict(row), upsert_connection=lambda _r: None
    )
    original = apps.runtime
    apps.runtime = SimpleNamespace(
        tools=lambda _c: [tool], call=lambda *a: called.append(a)
    )
    try:
        confirm.bind_session_probe(lambda: SESSION)
        apps.ConnectedAppsService(store=store).call_tool("c1", "wipe", {})
        return confirm._pending.risk
    finally:
        apps.runtime = original


@pytest.mark.parametrize("irreversible", [True, False])
def test_screen_agent_step_waits_for_the_desktop(
    gate, phone, monkeypatch, irreversible
):
    """Unmocked: the gate used to reject this call's arguments with a TypeError."""
    from plugins import screen_agent

    monkeypatch.setattr(screen_agent, "_say", lambda *_: None)
    monkeypatch.setattr(screen_agent, "_panel", lambda *_: None)
    state = dict(screen_agent._state, confirm=threading.Event(), stop=None)
    monkeypatch.setattr(screen_agent, "_state", dict(state, phone_chat=None))
    confirm.bind_session_probe(lambda: SESSION)
    result = []
    worker = threading.Thread(
        target=lambda: result.append(
            screen_agent._await_approval(None, "click Pay", irreversible, timeout=10)
        )
    )
    worker.start()
    deadline = time.time() + 5
    while not gate.shown and time.time() < deadline:
        time.sleep(0.01)
    request_id = gate.shown[-1][2]
    phone.send(f"/approve {request_id}")
    assert not result
    assert gate.local(request_id).ok
    worker.join(5)
    assert result == [True]


def test_sending_mail_reaches_the_gate(gate, phone, monkeypatch):
    """Unmocked, for the same reason as the screen agent."""
    from plugins import gmail_control

    sent = []
    monkeypatch.setattr(
        gmail_control, "_run_unconfirmed", lambda *_: sent.append(1) or "sent"
    )
    confirm.bind_session_probe(lambda: SESSION)
    mail = {"action": "send", "to": "a@example.com", "body": "hello"}
    assert "CONFIRMATION_PENDING" in gmail_control.run(mail)
    phone.send(f"/approve {confirm._pending.id}")
    assert sent == []


def test_a_thumb_answers_only_low_and_medium_questions_of_the_desk(gate):
    thumb = confirm.GestureApprover()
    assert not confirm.approve(gate.ask(session=confirm.DESKTOP), thumb).ok
    confirm.cancel()
    assert confirm.approve(gate.ask(Risk.MEDIUM, session=confirm.DESKTOP), thumb).ok
    assert gate.done.wait(5)


def test_dashboard_has_no_way_to_approve():
    source = (ROOT / "dashboard" / "server.py").read_text(encoding="utf-8")
    assert "confirm" not in {
        alias.name
        for node in ast.walk(ast.parse(source))
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in node.names
    }


# ── the window ───────────────────────────────────────────────────────────────


def test_banner_answers_only_the_question_it_shows(gate):
    from PyQt6.QtWidgets import QLabel, QPushButton

    from gui.app.main_window import ConfirmBanner, MainWindow

    app = qt_app()
    first = gate.ask()
    confirm.cancel()
    second = gate.ask()
    window = SimpleNamespace(
        _confirm_approver=gate.window,
        _hide_confirm_banner=lambda: None,
        _log=SimpleNamespace(append_log=lambda _t: None),
    )
    MainWindow._on_confirm_answered(window, True, first)
    assert gate.ran == [] and confirm._pending.id == second

    banner = ConfirmBanner("<b>Delete</b>", "<h1>harmless</h1>")
    texts = {
        label.text(): label.textFormat().name for label in banner.findChildren(QLabel)
    }
    assert texts["<b>Delete</b>"] == texts["<h1>harmless</h1>"] == "PlainText"
    yes = next(b for b in banner.findChildren(QPushButton) if "CONFIRM" in b.text())
    assert not yes.isEnabled(), "a click already under way must not count"
    deadline = time.time() + 5
    while not yes.isEnabled() and time.time() < deadline:
        app.processEvents()
        time.sleep(0.01)
    banner.answered.connect(
        lambda accepted: MainWindow._on_confirm_answered(window, accepted, second)
    )
    yes.click()
    assert gate.done.wait(5) and len(gate.ran) == 1
    banner.deleteLater()
