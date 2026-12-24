"""The connection for an interface in another process, over the real endpoint."""

import json
import secrets
import struct
import subprocess
import sys
import threading
import time

import pytest

from core.ipc import messages as m
from core.ipc import rust
from core.ipc.gateway import CommandError, Gateway
from core.system import endpoint as transport
from core.ui_port import all_members
from jarvis_core.remote import RemoteUi, read_invitation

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
    "name", ["execute", "run_tool", "tool.run", "confirm.resolve", "question.approve"]
)
def test_there_is_no_command_that_runs_a_tool_or_approves(endpoint, gateway, name):
    answer = Peer(endpoint).ask(name, name="shell", id="x")
    assert answer["payload"]["code"] == "unknown_command"


def test_the_list_of_commands_is_closed():
    # A new entry is a decision about security, so it has to be made here too.
    assert {command.type for command in m.COMMANDS} == {
        "conversation.send",
        "conversation.new",
        "conversation.open",
        "assistant.interrupt",
        "assistant.wake",
        "assistant.mute",
        "assistant.shutdown",
        "question.cancel",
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


def test_an_action_that_needs_approval_is_refused_and_shown(ui, endpoint):
    from core import confirm

    peer = Peer(endpoint)
    peer.event("snapshot")
    confirm.bind(ui.show_confirm, ui.hide_confirm)
    try:
        ran = []
        confirm.request("delete", "Delete everything", "", lambda: ran.append(1))
        assert peer.event("refused")["payload"] == {"title": "Delete everything"}
        assert ran == [] and confirm._pending is None
    finally:
        confirm.bind(None, None)


@pytest.mark.parametrize(
    "line",
    ["", "[]", "{}", '{"endpoint": 1, "secret": "s"}']
    + [
        '{"endpoint": "../../x", "secret": "s"}',
        '{"endpoint": "a\\\\b", "secret": "s"}',
    ],
)
def test_a_bad_invitation_is_refused(line):
    with pytest.raises((ValueError, KeyError, TypeError)):
        read_invitation(line)


def test_the_rust_types_are_up_to_date():
    for path, text in rust.files().items():
        assert path.read_text(encoding="utf-8") == text, "run python -m core.ipc.rust"
