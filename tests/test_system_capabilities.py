"""What each system allows, and which tools the model is therefore offered."""

import ast
import subprocess
import sys
from pathlib import Path

import pytest

import main
from core import system
from core.system import capabilities, session

ROOT = Path(__file__).resolve().parents[1]
NAMES = {"input", "screen", "focus_windows", "media_key", "read_notifications"}
# system, XDG_SESSION_TYPE -> tools that cannot work there
MACHINES = {
    ("Windows", ""): set(),
    ("Darwin", ""): {"auto_pause_eyes", "notification_reader"},
    ("Linux", "x11"): {"auto_pause_eyes", "notification_reader"},
    ("Linux", "wayland"): set(capabilities.TOOL_NEEDS),
    ("Linux", ""): set(capabilities.TOOL_NEEDS),
}


@pytest.fixture(params=MACHINES, ids=lambda m: "-".join(filter(None, m)))
def machine(request, monkeypatch):
    name, kind = request.param
    monkeypatch.setattr(session.platform, "system", lambda: name)
    monkeypatch.setattr(session.shutil, "which", lambda _: "/usr/bin/tool")
    for variable in ("XDG_SESSION_TYPE", "WAYLAND_DISPLAY", "DISPLAY"):
        monkeypatch.delenv(variable, raising=False)
    if kind:
        monkeypatch.setenv("XDG_SESSION_TYPE", kind)
    return request.param


def test_every_system_answers_the_same_questions(machine):
    found = capabilities.detect()
    assert set(found.items) == NAMES
    for capability in found.items.values():
        assert capability.state in ("available", "needs_permission", "unavailable")
        assert capability.reason or capability.state == "available"


def test_only_tools_that_cannot_work_are_left_out(machine):
    found = capabilities.detect()
    names = sorted({*capabilities.TOOL_NEEDS, "computer_control", "web_search"})
    left = {d["name"] for d in found.offered([{"name": n} for n in names])}
    assert set(names) - left == MACHINES[machine]
    for tool in MACHINES[machine]:
        assert found.missing_for(tool).reason


def test_a_permission_that_can_be_granted_hides_nothing(monkeypatch):
    monkeypatch.setattr(session.platform, "system", lambda: "Darwin")
    found = capabilities.detect()
    assert found["input"].state == "needs_permission"
    assert found.missing_for("screen_agent") is None


def test_the_answer_is_kept_until_refreshed(monkeypatch):
    before = system.current()
    try:
        monkeypatch.setattr(session, "detect", lambda: session.Support("Other", False))
        assert system.current() is before
        assert system.refresh().system == "Other"
        assert not system.current()["input"].usable
    finally:
        monkeypatch.undo()
        system.refresh()


def test_the_table_names_real_tools():
    plugins = {
        ast.literal_eval(value)
        for path in (ROOT / "plugins").glob("*.py")
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig")))
        if isinstance(node, ast.Dict)
        for key, value in zip(node.keys, node.values)
        if isinstance(key, ast.Constant)
        and key.value == "name"
        and isinstance(value, ast.Constant)
    }
    assert set(capabilities.TOOL_NEEDS) <= plugins


def test_the_model_is_offered_what_works(monkeypatch):
    """The real configuration goes through the filter."""
    seen = []

    class Enough(Exception):
        """The rest of the configuration is not needed."""

    class Everything:
        def offered(self, declarations):
            seen.extend(d["name"] for d in declarations)
            raise Enough

    monkeypatch.setattr(main.system, "current", Everything)
    core = main.JarvisLive.__new__(main.JarvisLive)
    tool = {"name": "from_registry"}
    registry = type("R", (), {"get_tool_declarations": lambda self: [tool]})()
    core._live = type("L", (), {"chat_id": ""})()
    core._engine_choice = type("E", (), {"caps": None})()
    core._action_registry = core._plugin_registry = registry
    with pytest.raises(Enough):
        core._build_config()
    assert seen.count("from_registry") == 2 and "system_status" in seen


def test_scripts_in_core_still_find_pythons_platform():
    code = "import sys; sys.path.insert(0, 'core'); import platform; platform.system()"
    subprocess.run([sys.executable, "-c", code], cwd=ROOT, check=True, timeout=60)
