"""The connection for an interface in another process, over the real endpoint."""

import json
import secrets
import struct
import subprocess
import sys
import threading
import time
from dataclasses import replace

import pytest

from core.ipc import messages as m
from core.ipc import rust
from core.ipc.gateway import CommandError, Gateway
from core.system import endpoint as transport
from core.ui_port import all_members
from jarvis_core.remote import RemoteUi, read_invitation
from memory.config_manager import LOOK_DEFAULTS

SECRET = secrets.token_hex(32)


class Peer:
    """An interface, written against the frames and not against our classes."""

    def __init__(self, endpoint, secret=SECRET, major=m.MAJOR, greet=True):
        self.stream = transport.connect(endpoint)
        self.number = 0
        if greet:
            hello = {"major": major, "minor": 0, "secret": secret, "client": "test"}
            self.greeting = self.ask("hello", **hello)

    def send(self, type, **payload):
        self.number += 1
        body = {"kind": "command", "type": type, "id": self.number, "payload": payload}
        transport.write_frame(self.stream, json.dumps(body).encode())

    def read(self, timeout=5):
        watchdog = threading.Timer(timeout, self.stream.close)
        watchdog.start()
        try:
            return json.loads(transport.read_frame(self.stream))
        finally:
            watchdog.cancel()

    def ask(self, type, **payload):
        """The answer; events that arrive before it are kept in `events`."""
        self.events = []
        self.send(type, **payload)
        while (frame := self.read())["kind"] == "event":
            self.events.append(frame)
        return frame

    def event(self, type, timeout=5):
        while (frame := self.read(timeout))["type"] != type or frame["kind"] != "event":
            pass
        return frame

    def closed(self):
        try:
            while True:
                self.read(2)
        except transport.Closed:
            return True


class Handler:
    def __init__(self):
        self.seen = []
        self.left = 0

    def interface_left(self):
        self.left += 1

    def greeting(self):
        return []

    def snapshot(self):
        return m.Snapshot(
            name="J",
            language="en",
            state="listening",
            muted=False,
            configured=True,
            chat_id="c",
            lines=[],
            chats=[],
            look=m.Look(**LOOK_DEFAULTS),
        )

    def command(self, message):
        if isinstance(message, m.OpenChat):
            raise CommandError("not_found", "gone")
        if isinstance(message, m.NewChat):
            raise RuntimeError("private detail")
        self.seen.append(message)


@pytest.fixture
def endpoint():
    return f"jarvis-{secrets.token_hex(8)}"


@pytest.fixture
def gateway(endpoint):
    gateway = Gateway(endpoint, SECRET, Handler())
    gateway.handler = gateway._handler
    gateway.start()
    yield gateway
    gateway.close()


def test_the_state_comes_first_and_events_are_numbered_without_gaps(endpoint, gateway):
    peer = Peer(endpoint)
    assert peer.greeting["kind"] == "ok"
    first = peer.event("snapshot")
    for text in ("one", "two", "three"):
        gateway.emit(m.Notice(severity="info", text=text))
    frames = [peer.read() for _ in range(3)]
    assert [f["payload"]["text"] for f in frames] == ["one", "two", "three"]
    assert [f["seq"] - first["seq"] for f in frames] == [1, 2, 3]


@pytest.mark.parametrize("wrong", [{"secret": "x" * 64}, {"major": m.MAJOR + 1}])
def test_a_wrong_secret_or_version_is_refused(endpoint, gateway, wrong):
    peer = Peer(endpoint, **wrong)
    assert peer.greeting["kind"] == "error"
    assert SECRET not in json.dumps(peer.greeting)
    assert peer.closed()
    assert gateway.handler.seen == []


def test_nothing_is_accepted_before_the_greeting(endpoint, gateway):
    peer = Peer(endpoint, greet=False)
    assert peer.ask("assistant.interrupt")["kind"] == "error"
    assert peer.closed()
    assert gateway.handler.seen == []


def test_a_visitor_who_stays_silent_is_sent_away(endpoint, gateway, monkeypatch):
    monkeypatch.setattr("core.ipc.gateway.HANDSHAKE_SECONDS", 0.3)
    started = time.monotonic()
    assert Peer(endpoint, greet=False).closed()
    assert time.monotonic() - started < 1.8


def test_silent_visitors_cannot_keep_the_interface_out_for_long(
    endpoint, gateway, monkeypatch
):
    monkeypatch.setattr("core.ipc.gateway.HANDSHAKE_SECONDS", 0.3)
    silent = [Peer(endpoint, greet=False) for _ in range(6)]
    time.sleep(0.8)
    assert Peer(endpoint).greeting["kind"] == "ok"
    assert all(peer.closed() for peer in silent)


@pytest.mark.parametrize(
    "frame",
    [
        b"\xff\xfe",
        b"[]",
        b'{"kind": "command"',
        b'{"kind": "event", "type": "snapshot", "id": 1, "payload": {}}',
        b'{"kind": "command", "type": "conversation.send", "id": 1, "payload": {}}',
        b'{"kind": "command", "type": "assistant.mute", "id": 1, "payload": {"muted": "yes"}}',
        b'{"kind": "command", "type": "assistant.wake", "id": 1, "payload": {"extra": 1}}',
    ],
)
def test_a_broken_message_is_answered_and_the_connection_stays(
    endpoint, gateway, frame
):
    peer = Peer(endpoint)
    peer.event("snapshot")
    transport.write_frame(peer.stream, frame)
    assert peer.read()["payload"]["code"] == "bad_message"
    assert peer.ask("assistant.interrupt")["kind"] == "ok"
    assert gateway.handler.seen == [m.Interrupt()]


def test_an_oversized_message_ends_the_connection(endpoint, gateway):
    peer = Peer(endpoint)
    peer.stream.write(struct.pack("<I", transport.MAX_FRAME + 1))
    assert peer.closed()
    assert Peer(endpoint).greeting["kind"] == "ok"


@pytest.mark.parametrize(
    "name", ["execute", "run_tool", "tool.run", "confirm.resolve", "question.ask"]
)
def test_there_is_no_command_that_runs_a_tool(endpoint, gateway, name):
    answer = Peer(endpoint).ask(name, name="shell", id="x")
    assert answer["payload"]["code"] == "unknown_command"


def test_the_list_of_commands_is_closed():
    # A new entry is a decision about security, so it has to be made here too.
    assert {command.type for command in m.COMMANDS} == {
        "conversation.send",
        "conversation.new",
        "conversation.open",
        "setup.open",
        "setup.check",
        "setup.finish",
        "setup.microphone",  # listens for four seconds, keeps nothing
        "setup.voice",
        "assistant.interrupt",
        "assistant.stop_everything",
        "assistant.wake",
        "assistant.mute",
        "assistant.shutdown",
        "question.cancel",
        "question.approve",
        "trust.end",
        "panel.close",
        "lesson.control",
        "lesson.go",
        "settings.open",
        "settings.change",
        "records.open",
        "records.close",
        "records.act",  # only a button that the list has at that moment
        "files.give",  # the person chose them; read only when asked
        "copied.work",  # five fixed tasks for a model without tools
    }


def test_failures_have_a_code_and_no_internal_detail(endpoint, gateway):
    peer = Peer(endpoint)
    assert peer.ask("conversation.open", chat_id="x")["payload"]["code"] == "not_found"
    failed = peer.ask("conversation.new")
    assert failed["payload"]["code"] == "failed"
    assert "private" not in json.dumps(failed)


def test_an_interface_that_returns_gets_the_state_again(endpoint, gateway):
    first = Peer(endpoint)
    first.event("snapshot")
    first.stream.close()
    second = Peer(endpoint)
    assert second.event("snapshot")
    third = Peer(endpoint)  # the second one hangs and never closed
    assert third.event("snapshot")
    assert second.closed()
    # The connection ends a moment before the handler is told.
    until = time.monotonic() + 5
    while gateway.handler.left < 2 and time.monotonic() < until:
        time.sleep(0.01)
    assert gateway.handler.left == 2
    gateway.emit(m.Notice(severity="info", text="to the newest"))
    assert third.event("notice")["payload"]["text"] == "to the newest"


def test_an_interface_that_stops_reading_does_not_stop_the_core(endpoint, gateway):
    peer = Peer(endpoint)
    peer.event("snapshot")
    started = time.monotonic()
    for _ in range(5200):
        gateway.emit(m.Notice(severity="info", text="x" * 200))
    assert time.monotonic() - started < 5
    assert peer.closed()
    assert Peer(endpoint).greeting["kind"] == "ok"


def test_only_the_newest_voice_level_waits(endpoint, gateway):
    peer = Peer(endpoint)
    peer.event("snapshot")
    for _ in range(3000):
        gateway.emit(m.Notice(severity="info", text="x" * 500))
        gateway.emit(m.Level(value=0.1))
    gateway.emit(m.Level(value=0.9))
    levels, notices = [], 0
    while notices < 3000 or not levels or levels[-1] != 0.9:
        frame = peer.read()
        if frame["type"] == "level":
            levels.append(frame["payload"]["value"])
        else:
            notices += 1
    assert len(levels) < 3000


def test_a_name_that_is_taken_is_not_used(endpoint, gateway):
    with pytest.raises(OSError):
        transport.listen(endpoint)


def test_a_short_secret_is_not_accepted(endpoint):
    with pytest.raises(ValueError):
        Gateway(endpoint, "1234", Handler())


@pytest.mark.skipif(sys.platform != "win32", reason="Windows access rights")
def test_the_pipe_lets_in_this_account_only(endpoint, gateway):
    script = (
        "$p = New-Object IO.Pipes.NamedPipeClientStream('.', $env:PIPE, 'InOut');"
        "$p.Connect(3000);"
        "$p.GetAccessControl().GetAccessRules($true, $true, "
        "[Security.Principal.SecurityIdentifier]) | "
        '% { "$($_.IdentityReference) $($_.AccessControlType)" };'
        "[Security.Principal.WindowsIdentity]::GetCurrent().User.Value"
    )
    import os

    shell = ["powershell", "-NoProfile", "-Command", script]
    done = subprocess.run(
        shell,
        env={**os.environ, "PIPE": endpoint},
        capture_output=True,
        text=True,
        timeout=60,
    )
    *rules, own = done.stdout.split("\n")[:-1]
    assert rules == [f"{own} Allow"], done.stderr


@pytest.mark.skipif(sys.platform == "win32", reason="Unix access rights")
def test_the_socket_is_in_a_folder_of_this_account_only(endpoint, gateway):
    file = transport._path(endpoint)
    assert file.stat().st_mode & 0o077 == 0
    assert file.parent.stat().st_mode & 0o077 == 0
    file.parent.chmod(0o755)
    try:
        with pytest.raises(PermissionError):
            transport.listen(f"{endpoint}-b")
    finally:
        file.parent.chmod(0o700)


# ── the interface port behind it ─────────────────────────────────────────────


@pytest.fixture
def ui(endpoint, tmp_path):
    ui = RemoteUi(
        tmp_path / "chats.json",
        lambda: True,
        endpoint=endpoint,
        secret=SECRET,
        assistant_name="JARVIS",
    )
    yield ui
    ui.close()


def test_the_remote_interface_has_the_whole_port(ui):
    assert not [name for name in all_members() if not hasattr(ui, name)]


def test_a_conversation_reaches_the_core_and_comes_back(ui, endpoint):
    heard = []
    ui.on_text_command = lambda text, chat: heard.append((text, chat))
    ui.core_started()
    peer = Peer(endpoint)
    chat = peer.event("snapshot")["payload"]["chat_id"]
    assert peer.event("updates")["payload"] == {"wanted": "install", "now": False}
    assert peer.ask("conversation.send", text="привет")["kind"] == "ok"
    assert peer.events[0]["payload"]["line"] == {"role": "you", "text": "привет"}
    assert heard == [("привет", chat)]
    ui.set_state("THINKING")
    ui.write_chat_log("JARVIS: здравствуйте", chat)
    assert peer.event("state")["payload"] == {"state": "thinking"}
    assert peer.event("said")["payload"]["line"]["text"] == "здравствуйте"
    again = Peer(endpoint).event("snapshot")["payload"]
    assert [line["text"] for line in again["lines"]] == ["привет", "здравствуйте"]
    assert again["state"] == "thinking"


def test_a_panel_lives_as_long_as_the_window_shows_it(ui, endpoint):
    from core import panels
    from core.panels import Curve, Meter, Panel

    def draw():
        # A measurement can be anything; what is sent must be drawable.
        return Panel(
            "system",
            "ПК",
            meters=(Meter("CPU", 130.0, "130%"),),
            curves=(Curve("Net", "", (1.0, float("nan")), 0, 2),),
        )

    ui.core_started()
    assert not panels.show(ui, draw, every=0.01), "there is no window yet"
    peer = Peer(endpoint)
    peer.event("snapshot")
    assert panels.show(ui, draw, every=0.01)
    shown = peer.event("panel")["payload"]
    assert shown["meters"][0]["value"] == 100.0
    assert shown["curves"][0]["points"] == [1.0, 0.0]
    assert peer.ask("panel.close", key="system")["kind"] == "ok"
    assert not panels.is_open("system")
    assert peer.events[-1]["type"] == "panel.closed"
    assert panels.show(ui, draw)
    ui.stop_video()
    assert peer.event("panel.closed")["payload"] == {"key": "system"}
    assert panels.show(ui, draw)
    ui.interface_left()
    assert not panels.is_open("system")


def test_a_list_stays_up_to_date_until_it_is_closed(ui, endpoint, monkeypatch):
    from jarvis_core import records

    monkeypatch.setitem(records._AGAIN, "activity", 0.02)
    ui.core_started()
    peer = Peer(endpoint)
    peer.event("snapshot")
    peer.send("records.open", page="activity", id="")  # the list may come first
    assert peer.event("records")["payload"]["records"] == []
    ui.write_log("ERR: no connection")
    shown = peer.event("records")["payload"]
    assert [(one["title"], one["mark"]) for one in shown["records"]] == [
        ("no connection", "failed")
    ]
    press = {"page": "activity", "id": "", "text": "", "when": ""}
    peer.send("records.act", act="format the disk", **press)
    told = peer.event("records.told")["payload"]
    assert not told["ok"] and told["text"]
    peer.send("records.act", act="clear", **press)
    assert peer.event("records")["payload"]["records"] == []
    assert peer.event("records.told")["payload"] == {"ok": True, "text": ""}
    assert peer.ask("records.close")["kind"] == "ok"
    ui.write_log("ERR: again")
    time.sleep(0.2)
    peer.ask("assistant.interrupt")
    assert [one["type"] for one in peer.events] == ["notice"]


def test_a_chat_that_is_open_can_be_deleted_from_the_list(ui, endpoint):
    ui.core_started()
    peer = Peer(endpoint)
    chat = peer.event("snapshot")["payload"]["chat_id"]
    ui.write_chat_log("You: hello", chat)
    press = {"page": "chats", "id": chat, "act": "delete", "text": "", "when": ""}
    peer.send("records.act", **press)
    opened = peer.event("chat")["payload"]
    assert opened["chat_id"] != chat and opened["lines"] == []
    assert chat not in [one["id"] for one in opened["chats"]]
    # The end of an answer that was on its way does not bring it back.
    ui.write_chat_log("JARVIS: hello", chat)
    assert ui._chats.get_chat(chat) is None


def test_the_lists_are_closed_to_a_locked_jarvis(ui, endpoint):
    ui.core_started()
    peer = Peer(endpoint)
    peer.event("snapshot")
    peer.ask("records.open", page="chats", id="")
    ui.show_auth_lock(None)
    press = {"page": "chats", "id": "", "act": "clear", "text": "", "when": ""}
    for command, payload in (
        ("records.open", {"page": "chats", "id": ""}),
        ("records.act", press),
    ):
        assert peer.ask(command, **payload)["payload"]["code"] == "locked"
    ui.show_records("tasks")
    assert peer.event("records.asked")["payload"] == {"page": "tasks"}
    assert ui.arrange_windows("arrange")
    assert peer.event("windows.asked")["payload"] == {"act": "arrange"}
    assert ui.arrange_windows("tour")
    assert peer.event("windows.asked")["payload"] == {"act": "tour"}


def test_nothing_is_drawn_over_a_locked_screen(ui, endpoint):
    mark = {"kind": "text", "text": "Salom", "left": 1, "top": 2, "right": 3}
    mark |= {"bottom": 4, "color": "red", "size": "large"}
    ui.core_started()
    peer = Peer(endpoint)
    peer.event("snapshot")
    assert ui.draw_on_screen((0, 0, 1920, 1080), [mark], 12)
    shown = peer.event("screen.drawn")["payload"]
    assert shown["marks"] == [mark] and shown["seconds"] == 12
    ui.show_auth_lock(None)
    assert not ui.draw_on_screen((0, 0, 1920, 1080), [mark], 12)


def test_a_level_is_sent_only_when_the_window_can_show_it(ui, monkeypatch):
    sent = []
    monkeypatch.setattr(ui._gateway, "emit", lambda message: sent.append(message))
    ui._state = "listening"
    for level in (0.5, 0.01, 0.0, 0.015, 3.0, 0.001):
        ui.set_audio_level(level)
    assert [message.value for message in sent] == [0.5, 0.0, 1.0, 0.0]
    ui._state = "sleeping"
    ui.set_audio_level(0.8)
    assert len(sent) == 4


def test_the_microphone_is_closed_while_a_video_can_be_heard(ui, endpoint):
    ui._video_sound(True)
    assert ui.muted
    ui._video_sound(False)
    assert not ui.muted
    # Closed by the person: it stays closed.
    ui._set_muted(True)
    ui._video_sound(True)
    ui._video_sound(False)
    assert ui.muted


def test_nothing_is_shown_while_locked_and_stopping_starts_nothing(ui):
    ui.stop_video()
    assert not ui.video_is_playing() and not ui._win.opened
    ui.auth_locked = True
    with pytest.raises(RuntimeError):
        ui.show_video("a.mp4")
    assert not ui._win.opened


def test_a_failure_is_shown_even_when_nobody_was_connected(ui, endpoint):
    ui.write_log("ERR: no connection")
    peer = Peer(endpoint)
    assert peer.event("notice")["payload"] == {
        "severity": "error",
        "text": "no connection",
    }


def test_messages_are_refused_while_starting_and_while_locked(ui, endpoint):
    peer = Peer(endpoint)
    # The core has set this one but not yet what it needs to work.
    ui.on_text_command = lambda *_: pytest.fail("reached the core")
    for command, payload in (
        ("conversation.send", {"text": "hi"}),
        ("conversation.new", {}),
        ("assistant.interrupt", {}),
    ):
        assert peer.ask(command, **payload)["payload"]["code"] == "not_ready"
    ui.core_started()
    ui.show_auth_lock(None)
    assert peer.ask("conversation.send", text="hi")["payload"]["code"] == "locked"
    ui.set_state("LISTENING")
    assert Peer(endpoint).event("snapshot")["payload"]["state"] == "locked"


@pytest.fixture
def ask(ui, monkeypatch, tmp_path):
    """ask() puts a real question of core.confirm to the interface."""
    from core import approval_log, confirm, trust

    monkeypatch.setattr(trust, "_listeners", [])
    monkeypatch.setattr(approval_log, "path", lambda: tmp_path / "approvals.jsonl")
    ui.core_started()
    ui.set_confirm_approver(confirm.bind(ui.show_confirm, ui.hide_confirm))
    ran, done = [], threading.Event()

    def ask(title="Delete everything", **more):
        def run():
            ran.append(title)
            done.set()

        return confirm.request("delete", title, "C:/all of it", run, **more)

    ask.ran, ask.done = ran, done
    yield ask
    confirm.cancel()
    confirm.bind(None, None)


def test_a_question_is_shown_whole_and_runs_when_approved(ui, endpoint, ask):
    peer = Peer(endpoint)
    peer.event("snapshot")  # from now on it is the interface
    ask()
    question = peer.event("question")["payload"]
    assert question["title"] == "Delete everything"
    assert question["detail"] == "C:/all of it"
    assert question["danger"] == "destructive"
    answer = {"id": question["id"], "nonce": question["nonce"], "lasting": False}
    assert peer.ask("question.approve", **answer)["kind"] == "ok"
    assert [e["type"] for e in peer.events] == ["question.closed"]
    assert ask.done.wait(5) and ask.ran == ["Delete everything"]
    again = peer.ask("question.approve", **answer)
    assert again["payload"]["code"] == "not_found"
    time.sleep(0.1)
    assert len(ask.ran) == 1


def test_only_what_was_shown_can_be_approved(ui, endpoint, ask):
    peer = Peer(endpoint)
    peer.event("snapshot")  # from now on it is the interface
    ask("First")
    first = peer.event("question")["payload"]
    for wrong in (
        {"id": first["id"], "nonce": "", "lasting": False},
        {"id": first["id"], "nonce": "0" * 32, "lasting": True},
        {"id": "", "nonce": first["nonce"], "lasting": False},
    ):
        assert peer.ask("question.approve", **wrong)["payload"]["code"] == "not_found"
    assert peer.ask("question.approve", id=first["id"])["kind"] == "error"
    assert peer.ask("question.cancel", id=first["id"])["kind"] == "ok"
    ask("Second")
    second = peer.event("question")["payload"]
    assert second["nonce"] != first["nonce"]
    for wrong in (
        {"id": first["id"], "nonce": first["nonce"], "lasting": False},
        {"id": second["id"], "nonce": first["nonce"], "lasting": False},
    ):
        assert peer.ask("question.approve", **wrong)["payload"]["code"] == "not_found"
    assert ask.ran == []


def test_a_question_ends_with_the_window_that_showed_it(ui, endpoint, ask):
    from core import confirm

    first = Peer(endpoint)
    first.event("snapshot")  # from now on it is the interface
    ask()
    question = first.event("question")["payload"]
    second = Peer(endpoint)
    second.event("snapshot")
    assert first.closed()
    answer = {"id": question["id"], "nonce": question["nonce"], "lasting": False}
    assert second.ask("question.approve", **answer)["payload"]["code"] == "not_found"
    ask()
    second.event("question")
    second.stream.close()
    deadline = time.monotonic() + 5
    while confirm.pending_title():
        assert time.monotonic() < deadline
        time.sleep(0.01)
    assert ask.ran == []


def test_locking_or_expiry_closes_the_question(ui, endpoint, ask, monkeypatch):
    from core import confirm

    peer = Peer(endpoint)
    peer.event("snapshot")  # from now on it is the interface
    monkeypatch.setattr(confirm, "TIMEOUT_SECONDS", 0.2)
    ask()
    late = peer.event("question")["payload"]
    assert peer.event("question.closed")["payload"] == {"id": late["id"]}
    monkeypatch.setattr(confirm, "TIMEOUT_SECONDS", 90.0)
    ask()
    question = peer.event("question")["payload"]
    ui.on_auth_lock = lambda: confirm.cancel(reason="locked")
    ui.show_auth_lock(None)
    answer = {"id": question["id"], "nonce": question["nonce"], "lasting": False}
    assert peer.ask("question.approve", **answer)["payload"]["code"] == "locked"
    assert ask.ran == []


def test_hiding_an_answered_question_leaves_the_next_one(ui, endpoint, ask):
    from core import confirm

    peer = Peer(endpoint)
    peer.event("snapshot")  # from now on it is the interface
    ask("First")
    first = peer.event("question")["payload"]
    # Another thread asks between taking the first question and hiding it.
    assert confirm._take(first["id"])
    ask("Second")
    second = peer.event("question")["payload"]
    confirm._hide()
    answer = {"id": second["id"], "nonce": second["nonce"], "lasting": False}
    assert peer.ask("question.approve", **answer)["kind"] == "ok"
    assert ask.done.wait(5) and ask.ran == ["Second"]


def test_without_a_window_nothing_is_done_and_it_is_told_later(ui, endpoint, ask):
    from core import confirm

    assert "Nothing was done" in ask()
    assert confirm._pending is None and ask.ran == []
    peer = Peer(endpoint)
    assert peer.event("refused")["payload"] == {"title": "Delete everything"}


def test_the_right_to_approve_is_never_sent(ui, endpoint, ask):
    peer = Peer(endpoint)
    peer.event("snapshot")  # from now on it is the interface
    ask()
    question = peer.event("question")["payload"]
    assert set(question) == {"id", "nonce", "title", "detail", "danger", "trust"}


def test_the_window_can_allow_longer_and_end_it(ui, endpoint, ask, monkeypatch):
    from core import confirm, trust
    from core.system import lock

    monkeypatch.setattr(lock, "watch", lambda _ended: True)
    monkeypatch.setattr(lock, "locked", lambda: False)
    monkeypatch.setattr(trust, "_requests_since_outside", 2)
    peer = Peer(endpoint)
    peer.event("snapshot")  # from now on it is the interface
    ask(trust=trust.Scope("k", "Anna"), risk=confirm.Risk.HIGH)
    question = peer.event("question")["payload"]
    assert question["trust"] == "Anna"
    answer = {"id": question["id"], "nonce": question["nonce"], "lasting": True}
    peer.send("question.approve", **answer)
    assert peer.event("trust")["payload"] == {"labels": ["Anna"]}
    peer.send("trust.end")
    assert peer.event("trust")["payload"] == {"labels": []}
    trust.grant(trust.Scope("k", "Anna"))
    peer.stream.close()
    deadline = time.monotonic() + 5
    while trust.labels():
        assert time.monotonic() < deadline, "it ends with the window"
        time.sleep(0.01)


def test_the_window_in_the_other_process_is_our_own(monkeypatch):
    from core import appidentity, screenview

    monkeypatch.setattr(appidentity, "interface_pid", 4_000_000)
    assert screenview.is_own_pid(4_000_000)
    assert 4_000_000 in appidentity.own_pids()
    assert not screenview.is_own_pid(4_000_004)


def test_an_invitation_names_the_window():
    line = '{"endpoint": "a-1", "secret": "s", "pid": 7}'
    assert read_invitation(line) == ("a-1", "s", 7)
    assert read_invitation('{"endpoint": "a-1", "secret": "s"}').interface_pid == 0


@pytest.mark.parametrize(
    "line",
    ["", "[]", "{}", '{"endpoint": 1, "secret": "s"}']
    + [
        '{"endpoint": "../../x", "secret": "s"}',
        '{"endpoint": "a\\\\b", "secret": "s"}',
        '{"endpoint": "a", "secret": "s", "pid": "7"}',
        '{"endpoint": "a", "secret": "s", "pid": -1}',
    ],
)
def test_a_bad_invitation_is_refused(line):
    with pytest.raises((ValueError, KeyError, TypeError)):
        read_invitation(line)


def test_the_rust_types_are_up_to_date():
    for path, text in rust.files().items():
        assert path.read_text(encoding="utf-8") == text, "run python -m core.ipc.rust"


def test_a_lesson_reaches_the_window_and_its_buttons_the_core(
    ui, endpoint, monkeypatch
):
    from core import lessons
    from core.lessons.model import Mark, Picture, Question, Shape, View

    peer = Peer(endpoint)
    peer.event("snapshot")
    shape = Shape("a", "box", (1.0, 2.0, 3.0, 4.0), "Piston")
    picture = Picture("a.png", "Piston", "Anna", "CC0", "https://x", 40, 30)
    picture = replace(picture, marks=(Mark("Head", (1, 2, 30, 40)),))
    view = View("Engine", "playing", 1, 2, "One", "Words", (shape,), ("a",))
    quiz = (Question("Why?", ("a", "b"), 1, "So."),)
    view = replace(view, pictures=(picture,), points=("short",), quiz=quiz)
    assert ui.show_lesson(view)
    shown = peer.event("lesson")["payload"]
    assert shown["shapes"][0]["points"] == [1, 2, 3, 4] and shown["focus"] == ["a"]
    assert shown["pictures"][0]["author"] == "Anna"
    mark = {"name": "Head", "left": 1, "top": 2, "right": 30, "bottom": 40}
    assert shown["pictures"][0]["marks"] == [mark]
    assert shown["quiz"][0]["options"] == ["a", "b"] and shown["points"] == ["short"]
    ui.core_started()
    acts = []
    monkeypatch.setattr(lessons, "control", lambda act: acts.append(act) or True)
    peer.ask("lesson.control", act="next")
    assert acts == ["next"]
    assert peer.ask("lesson.control", act="run")["payload"]["code"] == "bad_message"
    monkeypatch.setattr(lessons, "go", lambda number: acts.append(number) or False)
    assert peer.ask("lesson.go", number=7)["payload"]["code"] == "not_found"
    assert acts[-1] == 7
    peer.ask("lesson.control", act="close")
    ui.auth_locked = True
    assert not ui.show_lesson(view)


def test_a_file_is_told_to_the_model_and_kept_for_the_tools(ui, endpoint, tmp_path):
    heard = []
    ui.on_text_command = lambda text, chat: heard.append(text)
    ui.core_started()
    peer = Peer(endpoint)
    file = tmp_path / "bill.pdf"
    file.write_bytes(b"x")
    paths = [str(tmp_path / "gone.pdf"), str(file)]
    assert peer.ask("files.give", paths=paths, text="total?")["kind"] == "ok"
    assert ui.current_file == str(file)
    assert str(file) in heard[0] and "total?" in heard[0] and "gone" not in heard[0]
    said = [one["payload"] for one in peer.events if one["type"] == "said"]
    assert said[0]["line"]["text"] == "total?\n📎 bill.pdf"
    gone = peer.ask("files.give", paths=paths[:1], text="")
    assert gone["payload"]["code"] == "not_found"
    ui.auth_locked = True
    assert peer.ask("files.give", paths=paths, text="")["payload"]["code"] == "locked"
    assert len(heard) == 1


def test_the_window_is_told_where_the_orb_on_the_desk_is(ui, endpoint, monkeypatch):
    from core import situation

    monkeypatch.setattr(situation, "_watchers", [])
    ui.core_started()
    peer = Peer(endpoint)
    peer.event("snapshot")
    situation.stage(True, 960, 52, 27)
    told = {"open": True, "x": 960, "y": 52, "radius": 27}
    assert peer.event("stage")["payload"] == told
    situation.stage(False)
    assert peer.event("stage")["payload"]["open"] is False
