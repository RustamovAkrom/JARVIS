"""The core uses only what UiPort declares, and the Qt window provides all of it."""

import ast
import inspect
from pathlib import Path
from types import SimpleNamespace

import pytest

from core import ui_port
from tests.ui_fakes import RecordingUi

ROOT = Path(__file__).resolve().parents[1]
# Looked for by plugins, offered by other host programs, handled when absent.
ABSENT = {"run_tool", "tool_catalog", "last_user_words"}
EVENTS = sorted(ui_port.members(ui_port.UiEvents) - {"request_say"})


def _tree(path: Path) -> ast.AST:
    return ast.parse(path.read_text(encoding="utf-8-sig"))


# Asked for with core.panels.can_show, because the Qt window has none.
LIVE_PANELS = ui_port.members(ui_port.UiLivePanels)


def _used_on(tree: ast.AST, owner: str) -> set[str]:
    return {
        node.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and ast.unparse(node.value) == owner
    }


def test_main_uses_only_declared_members():
    used = _used_on(_tree(ROOT / "main.py"), "self.ui")
    assert len(used) > 30, "the scan found the uses"
    assert used <= ui_port.all_members(), used - ui_port.all_members()


def test_main_does_not_reach_into_the_window():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    assert "_win" not in {
        node.attr
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Attribute)
    }
    assert '"_win"' not in source


def test_actions_and_plugins_use_only_declared_members():
    for folder in ("actions", "plugins", "core"):
        for path in (ROOT / folder).rglob("*.py"):
            if "__pycache__" in path.parts:
                continue
            tree = _tree(path)
            used = _used_on(tree, "player") | _used_on(tree, "_player")
            unknown = {
                name
                for name in used - ui_port.all_members() - ABSENT - LIVE_PANELS
                if not name.startswith("_") and not _is_other_player(path, name)
            }
            assert not unknown, (path.relative_to(ROOT), unknown)


def _is_other_player(path: Path, name: str) -> bool:
    """Names that belong to a QMediaPlayer, or attributes a plugin adds itself."""
    return "QMediaPlayer" in path.read_text(encoding="utf-8-sig")


def test_no_interface_offers_a_way_around_the_tool_policy():
    from ui import JarvisUI

    for name in ABSENT:
        assert name not in ui_port.all_members() and not hasattr(JarvisUI, name)


def test_the_qt_window_provides_every_member():
    from ui import JarvisUI

    missing = {name for name in ui_port.all_members() if not hasattr(JarvisUI, name)}
    assert not missing


def test_the_qt_methods_accept_the_declared_arguments():
    from ui import JarvisUI

    for part in ui_port.PARTS:
        for name in ui_port.members(part):
            declared = vars(part).get(name)
            if not inspect.isfunction(declared):
                continue
            actual = inspect.signature(getattr(JarvisUI, name)).parameters
            for parameter in inspect.signature(declared).parameters.values():
                assert parameter.name in actual, (name, parameter.name)
                if parameter.default is not inspect.Parameter.empty:
                    assert actual[parameter.name].default == parameter.default, name


@pytest.mark.parametrize("name", EVENTS)
def test_callbacks_reach_the_window_that_calls_them(name):
    """`on_connected_apps_changed` used to stop at the facade, so the running
    conversation never learned about a newly connected application."""
    from ui import JarvisUI

    facade = object.__new__(JarvisUI)
    facade._win = SimpleNamespace()

    def callback():
        return None

    setattr(facade, name, callback)
    assert getattr(facade._win, name) is callback
    assert getattr(facade, name) is callback


def test_window_reports_connected_app_changes():
    from ui import MainWindow

    seen = []
    window = SimpleNamespace(on_connected_apps_changed=lambda: seen.append(1))
    MainWindow._connected_apps_changed(window)
    assert seen == [1]
    MainWindow._connected_apps_changed(SimpleNamespace(on_connected_apps_changed=None))


def test_recording_interface_satisfies_and_enforces_the_port():
    ui = RecordingUi()
    assert all(hasattr(ui, name) for name in ui_port.all_members())
    ui.write_log("hello")
    assert ui.calls == [("write_log", ("hello",), {})]
    with pytest.raises(AttributeError):
        ui.execute_tool


def test_the_core_starts_with_an_interface_that_has_no_window(monkeypatch):
    import main

    monkeypatch.setattr(main, "get_plugins_subsystem_enabled", lambda: False)
    ui = RecordingUi()
    live = main.JarvisLive(ui)
    connected = {name for name in EVENTS if getattr(ui, name) is not None}
    assert connected == set(EVENTS), set(EVENTS) - connected
    assert ui.request_say is not None
    ui.on_plan_mode_change(True)
    assert live._plan_mode_active is True
