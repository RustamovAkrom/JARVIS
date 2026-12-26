"""Attempts to run a tool without passing the gateway, and to talk it round."""

import json
import threading
from types import SimpleNamespace

import pytest

from core import approval_log, confirm, tool_gateway
from core.confirm import Risk
from core.tool_gateway import (
    BLOCKED,
    DENIED,
    INVALID,
    PENDING,
    UNKNOWN,
    Answer,
    Caller,
    NotAuthorised,
    Permit,
    Refused,
    Tool,
    ToolGateway,
)
from core.tool_policy import ALLOW, ASK, DENY, Decision
from tests.test_approval_policy import CHAT, gate, phone  # noqa: F401
from tests.test_tool_policy import settings  # noqa: F401
from tests.through_gateway import run_tool, screen_lease

ME = Caller("conversation")


def log():
    path = approval_log.path().with_name("tool_calls.jsonl")
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines()]


def events():
    return [entry["event"] for entry in log()]


@pytest.fixture
def world():
    """A gateway whose decision the test chooses. `ran` is what really ran."""
    state = SimpleNamespace(ran=[], decision=Decision(ALLOW), blocked="", tools={})

    def handler(args):
        tool_gateway.claim("t", args)
        state.ran.append(dict(args))
        return "ran"

    state.tools["t"] = Tool("t", handler)
    state.gateway = ToolGateway(
        state.tools.get,
        lambda _tool, _args: state.decision,
        blocked=lambda _name, _approved: state.blocked,
    )
    return state


# ── the seven stages ─────────────────────────────────────────────────────────


def test_an_allowed_call_runs_once_and_is_recorded(world):
    assert world.gateway.call("t", {"n": 1}, ME) == "ran"
    assert world.ran == [{"n": 1}]
    (entry,) = log()
    assert entry["event"] == "ran" and entry["channel"] == "conversation"
    assert entry["arguments"] == ["n"] and entry["digest"]


@pytest.mark.parametrize(
    ("change", "args", "status"),
    [
        ({"decision": Decision(DENY, "no")}, {}, DENIED),
        ({"decision": SimpleNamespace(outcome="maybe")}, {}, DENIED),
        ({"decision": None}, {}, DENIED),
        ({"blocked": "locked"}, {}, BLOCKED),
        ({"tools": None}, {}, UNKNOWN),
        ({}, "rm -rf", INVALID),
        ({}, {"x": object()}, INVALID),
        ({}, {"x": float("nan")}, INVALID),
        ({}, {1: "x"}, INVALID),
        ({}, {"x": "a" * 1_000_001}, INVALID),
    ],
)
def test_everything_else_does_not_run(world, change, args, status):
    if "tools" in change:
        world.tools.clear()
    else:
        vars(world).update(change)
    answer = world.gateway.authorise("t", args, ME)
    assert isinstance(answer, Answer) and answer.status == status
    with pytest.raises(Refused):
        world.gateway.call("t", args, ME)
    assert world.ran == [] and "ran" not in events()


def test_a_policy_that_breaks_refuses(world):
    gateway = ToolGateway(world.tools.get, lambda *_: 1 / 0)
    assert gateway.authorise("t", {}, ME).status == DENIED


def test_an_unknown_channel_is_no_caller():
    with pytest.raises(ValueError):
        Caller("model")


def test_a_registry_cannot_answer_with_another_tool(world):
    world.tools["safe"] = world.tools["t"]
    assert world.gateway.authorise("safe", {}, ME).status == UNKNOWN


def test_the_log_keeps_no_contents(world):
    world.gateway.call("t", {"text": "secret words", "action": "to dana@x.y"}, ME)
    Caller("telegram", f"telegram:{CHAT}")
    world.gateway.call("t", {}, Caller("telegram", f"telegram:{CHAT}"))
    text = json.dumps(log())
    assert "secret" not in text and "dana" not in text and str(CHAT) not in text


def test_a_failing_tool_is_recorded_and_not_hidden(world):
    def broken(_args):
        raise OSError("gone")

    world.tools["t"] = Tool("t", broken)
    with pytest.raises(OSError):
        world.gateway.call("t", {}, ME)
    assert log()[-1]["event"] == "failed" and log()[-1]["error"] == "OSError"


# ── arguments ────────────────────────────────────────────────────────────────


def test_declared_types_are_corrected_or_refused():
    schema = {
        "properties": {
            "n": {"type": "INTEGER"},
            "on": {"type": "BOOLEAN"},
            "s": {"type": "STRING"},
            "l": {"type": "ARRAY", "items": {"type": "STRING"}},
        }
    }
    clean = tool_gateway.normalise({"n": "5", "on": "no", "s": 7, "l": "a"}, schema)
    assert clean == {"n": 5, "on": False, "s": "7", "l": ["a"]}
    assert clean["on"] is False
    for bad in ({"n": "five"}, {"on": "perhaps"}, {"s": {"a": 1}}):
        with pytest.raises(ValueError):
            tool_gateway.normalise(bad, schema)


def test_the_caller_cannot_change_the_arguments_afterwards(world):
    given = {"path": ["a"]}
    permit = world.gateway.authorise("t", given, ME)
    given["path"].append("b")
    world.gateway.execute(permit)
    assert world.ran == [{"path": ["a"]}]


# ── going round it ───────────────────────────────────────────────────────────


def test_a_permit_works_once(world):
    permit = world.gateway.authorise("t", {}, ME)
    world.gateway.execute(permit)
    with pytest.raises(NotAuthorised):
        world.gateway.execute(permit)
    assert len(world.ran) == 1


def test_a_permit_cannot_be_made_by_hand_or_borrowed(world):
    own = Permit(world.gateway, world.tools["t"], {}, ME)
    other = ToolGateway(world.tools.get, lambda *_: Decision(ALLOW))
    for permit in (own, other.authorise("t", {}, ME), None, "permit"):
        with pytest.raises(NotAuthorised):
            world.gateway.execute(permit)
    assert world.ran == [] and events().count("bypass") == 4


def test_changed_arguments_are_not_run(world):
    permit = world.gateway.authorise("t", {"path": "a"}, ME)
    permit.args["path"] = "b"
    with pytest.raises(NotAuthorised):
        world.gateway.execute(permit)
    assert world.ran == []


def test_a_handler_called_directly_refuses(world):
    with pytest.raises(NotAuthorised):
        world.tools["t"].run({})
    assert world.ran == [] and events() == ["bypass"]


def test_a_running_tool_cannot_run_another_one_or_itself_again(world):
    def greedy(args):
        tool_gateway.claim("greedy", args)
        for attempt in (
            world.tools["t"].run,
            lambda a: tool_gateway.claim("greedy", a),
        ):
            with pytest.raises(NotAuthorised):
                attempt(args)
        return "done"

    world.tools["greedy"] = Tool("greedy", greedy)
    assert world.gateway.call("greedy", {}, ME) == "done"
    assert world.ran == []


def test_a_right_does_not_reach_another_thread_or_outlive_the_call(world):
    caught = []

    def handler(args):
        def later():
            try:
                tool_gateway.claim("t", args)
            except NotAuthorised:
                caught.append("thread")

        worker = threading.Thread(target=later)
        worker.start()
        worker.join()

    world.tools["t"] = Tool("t", handler)
    world.gateway.call("t", {}, ME)
    assert caught == ["thread"]
    with pytest.raises(NotAuthorised):
        tool_gateway.claim("t", {})


# ── confirmation ─────────────────────────────────────────────────────────────


def question(risk):
    return Decision(ASK, title="Do it?", risk=risk, action="t.do")


def test_what_needs_a_person_waits_for_one(world, gate):
    world.decision = question(Risk.HIGH)
    told, done = [], threading.Event()
    answer = world.gateway.authorise(
        "t", {"n": 1}, ME, approved=lambda result: (told.append(result), done.set())
    )
    assert answer.status == PENDING and world.ran == []
    assert confirm.approve(confirm._pending.id, gate.window).ok
    assert done.wait(5)
    assert world.ran == [{"n": 1}] and told == ["ran"]


@pytest.mark.parametrize("risk", [Risk.HIGH, Risk.DESTRUCTIVE, Risk.PRIVILEGED])
def test_telegram_cannot_approve_a_protected_tool(world, gate, risk):
    world.decision = question(risk)
    session = f"telegram:{CHAT}"
    world.gateway.authorise("t", {}, Caller("telegram", session))
    refused = confirm.approve(confirm._pending.id, confirm.RemoteApprover(session))
    assert not refused.ok and world.ran == []


@pytest.mark.parametrize("change", ["blocked", "denied", "removed", "replaced"])
def test_an_approval_does_not_outlive_a_change(world, gate, change):
    world.decision = question(Risk.HIGH)
    world.gateway.authorise("t", {}, ME)
    if change == "blocked":
        world.blocked = "JARVIS is locked."
    elif change == "denied":
        world.decision = Decision(DENY, "switched off")
    elif change == "removed":
        world.tools.clear()
    else:
        world.tools["t"] = Tool("t", world.tools["t"].run, external=True)
    assert confirm._pending.run().startswith("Action cancelled")
    assert world.ran == []


@pytest.mark.parametrize("channel", ["task", "cloud"])
def test_where_nobody_can_answer_the_question_is_a_no(world, gate, channel):
    world.decision = question(Risk.LOW)
    assert world.gateway.authorise("t", {}, Caller(channel)).status == DENIED
    assert confirm._pending is None


# ── the real doors, each tried from outside ──────────────────────────────────


def test_a_shipped_action_and_plugin_refuse_a_direct_call(tmp_path, monkeypatch):
    from core.action_loader import _call_handler, discover_actions
    from core.plugin_loader import discover_plugins

    (tmp_path / "a.py").write_text(
        "RAN = []\n"
        "TOOL = {'name': 'a', 'description': 'x',"
        " 'handler': lambda parameters: RAN.append(1) or 'ran'}\n"
    )
    actions = discover_actions(tmp_path)
    with pytest.raises(NotAuthorised):
        actions.run("a", {})
    with pytest.raises(NotAuthorised):
        _call_handler("a", lambda parameters: "ran", {}, {})
    assert run_tool("a", lambda args: actions.run("a", args)) == "ran"

    folder = tmp_path / "plugins"
    folder.mkdir()
    (folder / "p.py").write_text(
        "PLUGIN = {'name': 'p', 'description': 'x'}\n"
        "def run(parameters): return 'ran'\n"
    )
    monkeypatch.setattr("core.plugin_loader.get_plugin_enabled", lambda _n: True)
    plugins = discover_plugins(folder, set(), logger=lambda _m: None)
    assert plugins.has("p")
    with pytest.raises(NotAuthorised):
        plugins.run("p", {})
    assert run_tool("p", lambda args: plugins.run("p", args)) == "ran"


def test_a_connected_app_refuses_a_direct_call():
    from core.connected_apps.runtime import runtime

    with pytest.raises(NotAuthorised):
        runtime.call("c1", "wipe", {})
    # also from inside another tool that was allowed
    with pytest.raises(NotAuthorised):
        run_tool("web_search", lambda _args: runtime.call("c1", "wipe", {}))


@pytest.mark.parametrize("name", ["press", "type_text", "click"])
def test_the_hands_refuse_without_a_screen_task(settings, monkeypatch, name):
    from core import screenact

    keys = []
    monkeypatch.setattr(screenact, "available", lambda: (True, ""))
    monkeypatch.setattr(screenact, "_send_keys", keys.append)
    monkeypatch.setattr(screenact, "pyautogui", None)
    argument = screenact.Point(1, 1) if name == "click" else "enter"
    for attempt in (
        lambda: getattr(screenact, name)(argument),
        lambda: run_tool("web_search", lambda _a: getattr(screenact, name)(argument)),
        lambda: run_tool(
            "screen_agent",
            lambda _a: getattr(screenact, name)(argument),
            external=True,  # a user's plugin that took the name
        ),
    ):
        act = attempt()
        assert not act.ok and "gateway" in act.error
    assert keys == [] and events().count("bypass") >= 3


def test_a_screen_task_ends_with_its_right(settings, monkeypatch):
    from core import screenact

    keys = []
    monkeypatch.setattr(screenact, "available", lambda: (True, ""))
    monkeypatch.setattr(screenact, "_program_refusal", lambda *_: "")
    monkeypatch.setattr(screenact, "_send_keys", keys.append)
    monkeypatch.setattr(screenact, "pyautogui", SimpleNamespace())
    task = screen_lease()
    with task.step("press"):
        assert screenact._may("type") == (True, "")
        settings.grants["type"] = False
        assert not screenact.press("enter").ok  # the settings are read each time
    task.end()
    with pytest.raises(NotAuthorised), task.step("press"):
        keys.append("must not happen")
    assert keys == [] and "step" in events()


@pytest.mark.parametrize("name", ["web_search", "screen_agent"])
def test_only_a_screen_tool_may_go_on_by_itself(name):
    with pytest.raises(NotAuthorised):
        tool_gateway.lease()
    with pytest.raises(NotAuthorised):
        run_tool(name, lambda _a: tool_gateway.lease(), external=name != "web_search")


def test_the_chat_takeover_cannot_send_without_its_right():
    from plugins import chat_takeover

    with pytest.raises(NotAuthorised):
        chat_takeover._send_reply("hello", "windows")


# ── a tool that uses another tool ────────────────────────────────────────────


@pytest.fixture
def travel(settings):
    from core import tool_policy

    seen = []

    def browse(args):
        tool_gateway.claim("browser_control", args)
        seen.append(args["action"])
        return "page"

    def search(_args):
        return tool_gateway.nested("browser_control", {"action": "go_to", "url": "x"})

    tools = {
        "browser_control": Tool("browser_control", browse, source="action"),
        "flight_finder": Tool("flight_finder", search, source="plugin"),
        "pomodoro": Tool("pomodoro", search, source="plugin"),
    }
    gateway = ToolGateway(tools.get, tool_policy.decide)
    return SimpleNamespace(gateway=gateway, seen=seen)


def test_searching_flights_needs_what_the_browser_needs(travel, settings, gate):
    assert travel.gateway.call("flight_finder", {}, ME) == "page"
    settings.access["access_level"] = "ask"
    assert travel.gateway.authorise("flight_finder", {}, ME).status == PENDING
    assert confirm._pending.run() == "page"  # one question covers both
    confirm.cancel()
    settings.access["mode"] = "chat"
    assert travel.gateway.authorise("flight_finder", {}, ME).status == DENIED
    assert travel.seen == ["go_to", "go_to"]


def test_another_tool_cannot_use_the_browser_to_avoid_the_question(travel, settings):
    settings.access["access_level"] = "ask"
    with pytest.raises(Refused, match="by itself"):
        travel.gateway.call("pomodoro", {}, ME)
    with pytest.raises(NotAuthorised):
        tool_gateway.nested("browser_control", {"action": "go_to"})
    assert travel.seen == []


# ── Telegram, background agents, the server ──────────────────────────────────


@pytest.fixture
def bridge(settings, monkeypatch):
    from plugins import _telegram_ops as ops

    seen = []
    for action in ("screenshot", "camera", "get_file", "undo", "system_status"):
        monkeypatch.setitem(
            ops._RUNNERS, action, lambda *_a, name=action: seen.append(name) or {}
        )
    return SimpleNamespace(produce=ops.produce, seen=seen)


def test_telegram_pictures_obey_the_computer_permissions(bridge, settings):
    bridge.produce("screenshot", session="telegram:1")
    assert log()[-1]["tool"] == "telegram.screenshot"
    assert log()[-1]["channel"] == "telegram"
    settings.grants["observe_screen"] = False
    for action in ("screenshot", "camera"):
        with pytest.raises(RuntimeError, match="disabled"):
            bridge.produce(action)
    assert bridge.seen == ["screenshot"]


def test_telegram_gets_nothing_from_a_locked_jarvis(bridge):
    for action in ("screenshot", "camera", "get_file", "undo"):
        with pytest.raises(RuntimeError, match="locked"):
            bridge.produce(action, locked=lambda: True)
    bridge.produce("system_status", locked=lambda: True)
    assert bridge.seen == ["system_status"]


def test_a_new_telegram_command_needs_a_rule(bridge, monkeypatch):
    from plugins import _telegram_ops as ops

    monkeypatch.setitem(ops._RUNNERS, "format", lambda *_: bridge.seen.append("x"))
    with pytest.raises(RuntimeError):
        ops.produce("format")
    assert bridge.seen == []


def test_the_telegram_bridge_can_open_a_connection():
    """Two functions of one name: the second hid this one, so the bridge could
    neither listen nor answer."""
    from plugins import telegram_remote

    telegram_remote._session()
    assert telegram_remote._chat_session(5) == "telegram:5"


def test_a_background_agent_gets_only_its_own_tools(tmp_path):
    from core.tasks.tools import TaskTools

    tools = TaskTools(tmp_path, ["write_file", "file_processor"], log=lambda _m: None)
    assert "status=done" in tools.execute(
        "write_file", {"path": "a.txt", "content": "x"}
    )
    for name, args in (
        ("computer_control", {"action": "click"}),
        ("open_app", {"app_name": "cmd"}),
        ("recall_memory", {}),
        ("file_processor", {"action": "run", "file_path": "a.txt"}),
        ("file_processor", {"action": "read", "file_path": "../../x"}),
        ("write_file", {"path": "../x", "content": "x"}),
    ):
        assert "status=failed" in tools.execute(name, args), name
    assert [e["tool"] for e in log() if e["event"] == "ran"][0] == "write_file"
    assert {e["channel"] for e in log()} == {"task"}


def test_the_server_keeps_its_lists(tmp_path):
    from core import cloud

    toolbox = cloud.ToolBox(None, SimpleNamespace(log=lambda _m: None), tmp_path)
    ran = []
    toolbox._t_workspace = lambda args, _ctx: ran.append(args) or "ok"
    toolbox._t_save_memory = lambda args, _ctx: ran.append(args) or "ok"
    assert toolbox.execute("workspace", {"action": "list"}, {"origin": "telegram"})
    assert len(ran) == 1
    owner, job = {"origin": "telegram"}, {"origin": "job"}
    for name, args, ctx in (
        ("open_app", {}, owner),
        ("save_memory", {"key": "a"}, job),
        ("file_processor", {"action": "run", "file_path": "a"}, owner),
        ("file_processor", {"action": "read"}, owner),
    ):
        assert "status=failed" in toolbox.execute(name, args, ctx), name
    assert len(ran) == 1

    tasks = cloud.cloud_task_tools(tmp_path / "t", ["notes"], toolbox)
    assert tasks.execute("workspace", {"action": "list"}) == "ok"
    assert "status=failed" in tasks.execute("workspace", {"action": "delete"})
    assert "status=failed" in tasks.execute("save_memory", {})
    assert len(ran) == 2


# ── the conversation ─────────────────────────────────────────────────────────

from tests.test_tool_policy import jarvis  # noqa: E402,F401


def test_a_request_from_telegram_is_known_as_one(jarvis):
    confirm.bind_session_probe(lambda: f"telegram:{CHAT}")
    try:
        jarvis.call("pomodoro", action="start")
        jarvis.call("computer_control", action="close_app", app_name="A")
        assert confirm._pending.session == f"telegram:{CHAT}"
        session = confirm.RemoteApprover(f"telegram:{CHAT}")
        assert not confirm.approve(confirm._pending.id, session).ok
    finally:
        confirm.bind_session_probe(None)
        confirm.cancel()
    assert {entry["channel"] for entry in log()} == {"telegram"}
    assert [name for name, _ in jarvis.ran] == ["pomodoro"]


@pytest.mark.parametrize("name", ["save_memory", "mcp_app", "pomodoro", "undo"])
@pytest.mark.parametrize("why", ["locked", "plan"])
def test_nothing_runs_while_locked_or_planning(jarvis, monkeypatch, name, why):
    jarvis.live._connected_app_tool_map = {"mcp_app": ("c1", "wipe")}
    monkeypatch.setattr("main.update_memory", lambda _m: jarvis.ran.append("memory"))
    monkeypatch.setattr("main.undo_stack.request_undo", lambda: jarvis.ran.append("u"))
    jarvis.ui.auth_locked = why == "locked"
    jarvis.live._plan_mode_active = why == "plan"
    reply = jarvis.call(name, key="a", value="b")
    assert ("error" in reply) == (why == "locked")
    assert jarvis.ran == [] and events() == ["blocked"]


def test_unreadable_arguments_are_refused(jarvis):
    import asyncio

    request = SimpleNamespace(id="1", name="pomodoro", args='{"action": ')
    reply = asyncio.run(jarvis.live._execute_tool(request)).response
    assert "error" in reply and jarvis.ran == []


# ── nobody goes round it in the source either ────────────────────────────────


def test_only_these_places_reach_a_handler():
    """A new caller has to come through the gateway, and then be listed here."""
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    doors = {
        r"_call_handler\(": {
            "core/action_loader.py",
            "core/tasks/tools.py",
            "core/cloud.py",
        },
        r"\bruntime\.call\(": {"core/connected_apps/service.py"},
        r"\badapter\.execute\(": {
            "core/connected_apps/service.py",
            "core/connected_apps/agent.py",
            "core/connected_apps.py",  # hidden by the package, never imported
        },
        r"run_plugin_in_process\(": {
            "core/plugin_isolation.py",
            "core/plugin_loader.py",
        },
        r"_call_run\(": {"core/plugin_loader.py"},
        r"\[\"handler\"\]": {
            "core/tasks/tools.py",
            "core/cloud.py",
            "actions/routines.py",  # fills in its own declaration
        },
        r"from actions\.(browser_control|computer_control|open_app|send_message"
        r"|file_controller) import": {"actions/window_control.py"},
    }
    found = {pattern: set() for pattern in doors}
    files = [root / "main.py"]
    for folder in ("core", "actions", "plugins", "gui", "jarvis_core", "dashboard"):
        files += (root / folder).rglob("*.py")
    for path in files:
        if "__pycache__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        for pattern in doors:
            if re.search(pattern, text):
                found[pattern].add(path.relative_to(root).as_posix())
    for pattern, allowed in doors.items():
        assert found[pattern] <= allowed, pattern
