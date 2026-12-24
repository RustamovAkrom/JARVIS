"""The terminal interface: complete, and unable to approve anything."""

import io
from types import SimpleNamespace

import pytest

from core import confirm, plugin_loader, ui_port
from core.chat_store import ChatStore
from core.instance_lock import InstanceLock
from jarvis_core.console import ConsoleUi


@pytest.fixture
def ui(tmp_path):
    return ConsoleUi(io.StringIO(), tmp_path / "chats.json", lambda: True)


def test_provides_every_member_the_core_may_use(ui):
    assert not {name for name in ui_port.all_members() if not hasattr(ui, name)}


def test_a_question_is_refused_and_leaves_nothing_waiting(ui, monkeypatch):
    for name in ("_show_cb", "_hide_cb", "_log_cb", "_local", "_pending"):
        monkeypatch.setattr(confirm, name, None)
    ui.set_confirm_approver(
        confirm.bind(show=ui.show_confirm, hide=ui.hide_confirm, log=ui.write_log)
    )
    ran = []
    reply = confirm.request(
        key="k", title="Delete files", detail="all", run=lambda: ran.append(1)
    )
    assert "Nothing was done" in reply
    assert confirm._pending is None and ran == []
    assert "Refused" in ui._out.getvalue()


def test_a_requested_lock_holds_because_identity_cannot_be_checked(ui):
    locked = []
    ui.on_auth_lock = lambda: locked.append(True)
    ui.show_auth_lock(verifier=lambda *_: True)
    assert ui.auth_locked and locked == [True]


def test_typed_lines_and_commands(ui):
    calls = []
    ui.handle_line("hello")  # still starting: nothing to send it to
    ui.on_text_command = lambda text, chat: calls.append((text, chat))
    ui.on_interrupt = lambda: calls.append("stop")
    ui.on_chat_switch = lambda chat: calls.append(("switch", chat))
    first = ui.active_chat_id
    assert ui.handle_line("  open the door \n") and ui.handle_line("/stop")
    assert ui.handle_line("\n") and ui.handle_line("/new")
    assert calls == [("open the door", first), "stop", ("switch", ui.active_chat_id)]
    assert ui.active_chat_id != first
    assert ui.handle_line("/quit") is False


def test_the_window_can_open_a_console_conversation(ui, tmp_path):
    ui.on_text_command = lambda *_: None
    ui.handle_line("what time is it")
    ui.write_chat_log("JARVIS: Noon.")
    chat = ChatStore(tmp_path / "chats.json").get_chat(ui.active_chat_id)
    assert chat["title"] == "what time is it"
    assert [(t["request"], t["result"], t["status"]) for t in chat["turns"]] == [
        ("what time is it", "Noon.", "complete")
    ]
    assert [item["role"] for item in chat["context"]] == ["user", "model"]


@pytest.mark.parametrize(
    ("line", "from_conversation", "status"),
    [
        ("ERR: quota", True, "error"),
        ("The request timed out", True, "error"),
        ("ERR: quota", False, "pending"),
        ("SYS: Reconnected", True, "pending"),
        ("Friday: Done.", True, "complete"),
    ],
)
def test_which_lines_end_a_turn(tmp_path, line, from_conversation, status):
    store = ChatStore(tmp_path / "chats.json")
    chat_id = store.get_active_chat()["id"]
    store.record_line("You: hi", chat_id)
    assert store.record_line("You: hi", chat_id) is None, "the same line twice"
    store.record_line(
        line, chat_id, assistant_name="Friday", from_conversation=from_conversation
    )
    assert store.get_chat(chat_id)["turns"][0]["status"] == status


def test_one_owner_per_profile_until_released(tmp_path):
    first = InstanceLock("jarvis-lock-test", tmp_path / "a")
    second = InstanceLock("jarvis-lock-test", tmp_path / "a")
    other = InstanceLock("jarvis-lock-test", tmp_path / "b")
    assert (first.owned, second.owned, other.owned) == (True, False, True)
    second.release()
    assert not InstanceLock("jarvis-lock-test", tmp_path / "a").owned
    first.release()
    third = InstanceLock("jarvis-lock-test", tmp_path / "a")
    assert third.owned
    third.release()
    other.release()


def test_a_plugin_that_draws_says_it_needs_the_window(tmp_path, capsys):
    (tmp_path / "panel.py").write_text(
        "try:\n    raise ModuleNotFoundError('x', name='PyQt6')\n"
        "except ImportError:\n    import _no_such_helper_module\n"
    )
    (tmp_path / "broken.py").write_text("import _no_such_helper_module\n")
    registry = plugin_loader.discover_plugins(
        plugins_dir=tmp_path, core_tool_names=set(), logger=lambda _m: None
    )
    errors = {r.file: r.error for r in registry._all_records}
    assert errors["panel.py"] == plugin_loader._NEEDS_WINDOW
    assert errors["broken.py"] != plugin_loader._NEEDS_WINDOW
    assert capsys.readouterr().err.count("Traceback") == 1


def test_shutdown_request_ends_a_core_that_never_connected():
    import asyncio

    from core.engine_choice import EngineChoice
    from core.live_session import LiveSession, Shutdown
    from tests.ui_fakes import RecordingUi

    ui = RecordingUi()
    live = LiveSession(
        None, ui, EngineChoice(ui.write_log), api_key=None, auto_turn=None
    )
    live.request_shutdown()
    with pytest.raises(Shutdown):
        asyncio.run(asyncio.wait_for(live.watch_answers(), 10))
