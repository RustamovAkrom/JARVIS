"""The core starts, converses and runs a tool with no Qt installed.

The model is a small HTTP server in this file, reached through the ordinary
local-model provider, so nothing in the core is replaced.
"""

import json
import os
import platform
import queue
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from core import secretstore
from memory.computer_control import CAPABILITIES

ROOT = Path(__file__).resolve().parents[1]

# Qt may be installed on a developer's computer; this start must not find it.
# The test must not listen to that computer's microphone either.
_START = """
import runpy, sys

class NoQt:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in ("PyQt6", "PySide6"):
            raise ModuleNotFoundError(f"No module named {name!r}", name=name)

sys.meta_path.insert(0, NoQt())

# A new profile starts with a copy of the project's own config and memory. The
# developer's key and conversations do not belong in a test.
import core.runtime_paths
core.runtime_paths.migrate_legacy_user_data = lambda *_args, **_kwargs: []

def no_device(*_args, **_kwargs):
    raise RuntimeError("no audio device")

try:
    import sounddevice
    sounddevice.InputStream = sounddevice.RawOutputStream = no_device
except OSError:
    pass  # PortAudio itself is missing, which must be survived as well

sys.argv = ["jarvis_core", *sys.argv[1:]]
runpy.run_module("jarvis_core", run_name="__main__")
"""


class _Model(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_GET(self):
        self._send(json.dumps({"data": [{"id": "fake"}]}), "application/json")

    def do_POST(self):
        length = int(self.headers["Content-Length"])
        body = json.loads(self.rfile.read(length))
        last = body["messages"][-1]
        delta = {"content": f"Heard {last.get('content')!r}"}
        if last["role"] == "tool":
            self.server.tool_results.append(last["content"])
            delta = {"content": "Tool finished."}
        elif last["role"] == "user" and "CALL " in str(last["content"]):
            name, _, args = str(last["content"]).split("CALL ", 1)[1].partition(" ")
            function = {"name": name, "arguments": args}
            delta = {"tool_calls": [{"index": 0, "id": "c1", "function": function}]}
        if not body.get("stream"):
            message = json.dumps({"choices": [{"message": delta}]})
            return self._send(message, "application/json")
        event = json.dumps({"choices": [{"delta": delta}]})
        self._send(f"data: {event}\n\ndata: [DONE]\n\n", "text/event-stream")

    def _send(self, text, kind):
        data = text.encode()
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class _Core:
    def __init__(self, profile, extra_env=(), args=()):
        env = {
            **os.environ,
            "JARVIS_PROFILE_DIR": str(profile),
            "PYTHONIOENCODING": "utf-8",
            **dict(extra_env),
        }
        self.process = subprocess.Popen(
            [sys.executable, "-u", "-c", _START, *args],
            cwd=ROOT,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        self.seen = []
        self._lines = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.process.stdout:
            self._lines.put(line.rstrip())
        self._lines.put(None)

    def say(self, text):
        self.process.stdin.write(text + "\n")
        self.process.stdin.flush()

    def everything(self):
        """All it printed. Only once it has ended."""
        while (line := self._lines.get(timeout=30)) is not None:
            self.seen.append(line)
        return "\n".join(self.seen)

    def wait_for(self, text, timeout=60):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                line = self._lines.get(timeout=max(0.1, deadline - time.monotonic()))
            except queue.Empty:
                break
            if line is None:
                break
            self.seen.append(line)
            if text in line:
                return line
            if "[LiveDiag][SESSION_ERROR]" in line:
                break  # it would only retry; say why now
        raise AssertionError(f"{text!r} not seen in:\n" + "\n".join(self.seen[-80:]))


@pytest.fixture
def model():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Model)
    server.tool_results = []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def profile(tmp_path, model):
    config = {
        "os_system": platform.system().lower(),
        "computer_mode": "agent",
        # As an older JARVIS left it: every switch on, which becomes "ask".
        "computer_permissions": dict.fromkeys(CAPABILITIES, True),
        "morning_brief_enabled": False,
        "providers": {
            "selection": "offline",
            "environment": "offline",
            "offline_mode": "pipeline",
            "pipeline_offline": {"llm": "openai_compat"},
            "creds_offline": {
                "openai_compat": {
                    "base_url": f"http://127.0.0.1:{model.server_port}/v1",
                    "model": "fake",
                    "vision": False,
                }
            },
        },
    }
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "api_keys.json").write_text(json.dumps(config))
    return tmp_path


def test_conversation_and_tools_without_qt(profile, model):
    core = _Core(profile)
    try:
        core.wait_for("JARVIS online")
        second = _Core(profile)
        assert second.process.wait(timeout=60) == 3, "one profile, one JARVIS"

        core.say("good morning")
        assert "good morning" in core.wait_for("JARVIS: Heard")

        core.say('CALL pomodoro {"action": "status"}')
        core.wait_for("JARVIS: Tool finished.")
        assert "pomodoro" in model.tool_results[0].lower()

        core.say('CALL computer_control {"action": "close_app", "app_name": "NoSuch"}')
        core.wait_for("Refused, because approval needs the window")
        core.wait_for("JARVIS: Tool finished.")
        assert "Nothing was done" in model.tool_results[1]

        saved = json.loads((profile / "config" / "api_keys.json").read_text())
        assert saved["computer_control"] == "ask", "converted at the start"
        assert (profile / "config/backups/computer-control-before.json").exists()

        core.say("/quit")
        assert core.process.wait(timeout=60) == 0
    finally:
        core.process.kill()

    assert "No microphone available" in "\n".join(core.seen)
    assert "PyQt6" not in "\n".join(core.seen), "a missing Qt is not an error"
    chats = json.loads((profile / "config" / "ui_chats.json").read_text("utf-8"))
    turns = chats["chats"][-1]["turns"]
    assert turns[0]["request"] == "good morning"
    assert [turn["status"] for turn in turns] == ["complete"] * 3, turns


def test_an_unconfigured_profile_is_explained(tmp_path):
    core = _Core(tmp_path)
    try:
        core.wait_for("JARVIS is not set up yet")
        assert core.process.wait(timeout=30) == 2
    finally:
        core.process.kill()


@pytest.mark.parametrize("hurried", [True, False])
def test_the_first_start_is_led_by_the_interface(tmp_path, model, hurried):
    """From an empty profile to an answer, in one process and without a restart."""
    from tests.test_ipc_gateway import SECRET, Peer

    endpoint = f"jarvis-{os.urandom(8).hex()}"
    quiet = {"HF_HUB_OFFLINE": "1"}  # no speech model is fetched for a test
    core = _Core(tmp_path, quiet.items(), args=["--connect"])
    try:
        core.say(json.dumps({"endpoint": endpoint, "secret": SECRET}))
        deadline = time.monotonic() + 60
        while True:
            try:
                peer = Peer(endpoint)
                break
            except OSError:
                assert time.monotonic() < deadline and core.process.poll() is None
                time.sleep(0.1)
        assert peer.event("snapshot")["payload"]["configured"] is False
        assert peer.ask("conversation.send", text="hi")["kind"] == "error"
        assert peer.ask("setup.open", language="ru")["kind"] == "ok"
        shown = peer.event("setup.shown", 30)["payload"]
        assert shown["language"] == "ru" and shown["only_model"] is False

        choice = {
            "model": "custom_local",
            "key": "dummy-key-0123456789",
            "address": f"127.0.0.1:{model.server_port}",
            "name": "",
        }
        assert peer.ask("setup.check", **choice)["kind"] == "ok"
        told = peer.event("setup.checked", 60)["payload"]
        assert told["ok"] and told["name"] == "fake", told
        rest = {
            "language": "uz",
            "country": "UZ",
            "system": shown["system"],
            "control": "off",
            "agreed": True,
            "consent": False,  # nothing leaves: there is nothing to consent to
        }
        choice["name"] = told["name"]
        assert peer.ask("setup.finish", **choice, **rest)["kind"] == "ok"
        assert peer.event("setup.kept", 30)["payload"] == {"ok": True, "text": ""}
        started = peer.event("snapshot", 60)["payload"]
        assert started["configured"] is True and started["language"] == "uz"

        def answer():
            while True:
                line = peer.event("said", 60)["payload"]["line"]
                if line["role"] == "assistant":
                    return line["text"]

        if not hurried:
            hello = answer()
            assert "very first conversation" in hello and "news" not in hello
        # Written before JARVIS is connected, it must not be lost to the hello.
        assert peer.ask("conversation.send", text="good morning")["kind"] == "ok"
        while "good morning" not in answer():
            assert hurried
        core.process.stdin.close()
        assert core.process.wait(timeout=60) == 0
    finally:
        core.process.kill()
    printed = core.everything()
    core.process.stdout.close()
    assert hurried or "First hello sent" in printed
    assert choice["key"] not in printed
    stored = (tmp_path / "config" / "api_keys.json").read_text("utf-8")
    assert "dummy-key" not in stored or not secretstore.available()


def test_a_setup_that_is_given_up_leaves_nothing_running(tmp_path):
    from tests.test_ipc_gateway import SECRET

    core = _Core(tmp_path, args=["--connect"])
    try:
        endpoint = f"jarvis-{os.urandom(8).hex()}"
        core.say(json.dumps({"endpoint": endpoint, "secret": SECRET}))
        core.process.stdin.close()
        assert core.process.wait(timeout=60) == 0
    finally:
        core.process.kill()
    core.process.stdout.close()


def _notice(peer, words, timeout):
    """Waits for a notice. A quick action reports before its approval has been
    answered; that event came first and is already read."""
    early = (event["payload"] for event in peer.events if event["type"] == "notice")
    if any(words in payload["text"] for payload in early):
        return
    while words not in peer.event("notice", timeout)["payload"]["text"]:
        pass


def test_an_interface_in_another_process(profile, model):
    from tests.test_ipc_gateway import SECRET, Peer

    settings = profile / "config" / "api_keys.json"
    config = {**json.loads(settings.read_text()), "computer_access_level": "ask"}
    settings.write_text(json.dumps(config))
    (profile / "plugins").mkdir()
    (profile / "plugins" / "my_lamp.py").write_text(
        "PLUGIN = {'name': 'my_lamp', 'description': 'A lamp'}\n"
        "def run(parameters): return 'lamp is on'\n"
    )
    endpoint = f"jarvis-{os.urandom(8).hex()}"
    core = _Core(profile, args=["--connect"])
    try:
        core.say(json.dumps({"endpoint": endpoint, "secret": SECRET}))
        deadline = time.monotonic() + 60
        while True:
            try:
                peer = Peer(endpoint)
                break
            except OSError:
                assert time.monotonic() < deadline and core.process.poll() is None
                time.sleep(0.1)
        assert peer.event("snapshot")["payload"]["lines"] == []
        # At once: what is said while the core still starts must not be lost.
        while peer.ask("conversation.send", text="good morning")["kind"] == "error":
            assert time.monotonic() < deadline
            time.sleep(0.02)
        answer = peer.event("said", 60)["payload"]["line"]
        if answer["role"] == "you":
            answer = peer.event("said", 60)["payload"]["line"]
        assert answer["role"] == "assistant" and "good morning" in answer["text"]

        call = 'CALL file_controller {"action": "disk_usage"}'
        assert peer.ask("conversation.send", text=call)["kind"] == "ok"
        question = peer.event("question", 60)["payload"]
        answer = {"id": question["id"], "nonce": question["nonce"], "lasting": False}
        assert peer.ask("question.approve", **answer)["kind"] == "ok"
        _notice(peer, "Confirmed", 60)
        while not model.tool_results:  # the model hears of it on its own thread
            assert time.monotonic() < deadline
            time.sleep(0.02)
        assert "CONFIRMATION_PENDING" in model.tool_results[0]

        # It runs in a process of its own, which must not wait for our input.
        assert peer.ask("conversation.send", text="CALL my_lamp {}")["kind"] == "ok"
        question = peer.event("question", 60)["payload"]
        answer = {"id": question["id"], "nonce": question["nonce"], "lasting": False}
        assert peer.ask("question.approve", **answer)["kind"] == "ok"
        _notice(peer, "lamp is on", 20)

        # The interface went away without a word: the core must not stay behind.
        core.process.stdin.close()
        assert core.process.wait(timeout=60) == 0
        assert peer.event("closing")
    finally:
        core.process.kill()
    printed = core.everything()
    core.process.stdout.close()
    assert SECRET not in printed

    # Told to go, it says so: the interface must not start it again.
    endpoint = f"jarvis-{os.urandom(8).hex()}"
    core = _Core(profile, args=["--connect"])
    try:
        core.say(json.dumps({"endpoint": endpoint, "secret": SECRET}))
        deadline = time.monotonic() + 60
        while True:
            try:
                peer = Peer(endpoint)
                break
            except OSError:
                assert time.monotonic() < deadline and core.process.poll() is None
                time.sleep(0.1)
        call = "CALL shutdown_jarvis {}"
        while peer.ask("conversation.send", text=call)["kind"] == "error":
            assert time.monotonic() < deadline
            time.sleep(0.02)
        assert core.process.wait(timeout=60) == 4
    finally:
        core.process.kill()
    core.process.stdout.close()


def test_connect_needs_an_invitation(tmp_path):
    core = _Core(tmp_path, args=["--connect"])
    try:
        core.say("hello")
        core.wait_for("needs an invitation")
        assert core.process.wait(timeout=30) == 64
    finally:
        core.process.kill()
