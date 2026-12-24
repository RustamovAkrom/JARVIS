"""One setting for the computer: Off, Ask, On (memory/computer_control)."""

import itertools
import json
import time
from types import SimpleNamespace

import pytest

from core import confirm, trust
from core.confirm import Risk
from core.system import target
from core.tool_policy import ALLOW, ASK, DENY, evaluate, is_quiet
from memory import computer_control as control
from memory import config_manager
from tests.test_tool_policy import gate, jarvis, settings  # noqa: F401
from tests.test_trust import computer  # noqa: F401

NOW = 1_000_000.0
ALL = dict.fromkeys(control.CAPABILITIES, True)


# ── the change from the old settings ─────────────────────────────────────────


def old_rights(s: dict) -> tuple[bool, bool, bool]:
    """What the older JARVIS did: may it act, without asking, every action?"""
    switches = {"observe_screen": True, **s.get("computer_permissions", {})}
    level = s.get("computer_access_level", "approve")
    if level == "full" and not s.get("computer_access_expires_at", 0) > NOW:
        level = "approve"
    agent = s.get("computer_mode", "chat") == "agent"
    may = level == "full" or all(switches.get(c, False) for c in ALL)
    return agent and may, agent and may and level != "ask", level == "ask"


def test_no_old_setting_gives_more_than_before():
    modes = ({}, {"computer_mode": "chat"}, {"computer_mode": "agent"})
    levels = [
        {"computer_access_level": level, "computer_access_expires_at": until}
        for level in ("ask", "approve", "full")
        for until in (0, NOW - 1, NOW + 600)
    ]
    switches = [{}, {"computer_permissions": ALL}] + [
        {"computer_permissions": {**ALL, name: False}} for name in ALL
    ]
    seen = set()
    for parts in itertools.product(modes, [{}, *levels], switches):
        old = {key: value for part in parts for key, value in part.items()}
        new = {**old, **control.from_old(old, NOW)}
        for now in (NOW, NOW + 700):
            state = control.read(new, now)
            assert state == control.read(old, now), "written or not, the same"
        state = control.read(new, NOW)
        acts, silently, every = old_rights(old)
        if state["choice"] != "off":
            assert acts, old
            assert state["every_action"] == every, old
        if state["choice"] == "on":
            assert silently and old["computer_access_level"] == "full"
            assert state["expires_at"] == old["computer_access_expires_at"]
        looked = old.get("computer_permissions", {}).get("observe_screen", True)
        assert control.capabilities(new, NOW)["observe_screen"] <= looked or acts
        seen.add((state["choice"], state["every_action"]))
    assert seen == {("off", False), ("ask", False), ("ask", True), ("on", False)}


def test_on_ends_by_itself_and_never_lasts_longer_than_an_hour():
    on = control.chosen("on", 999, NOW)
    assert control.read(on, NOW + 3599)["choice"] == "on"
    assert control.read(on, NOW + 3600)["choice"] == "ask"
    assert control.read(on, NOW - 60)["choice"] == "ask", "a clock set back"
    forever = {"computer_control": "on", "computer_control_until": 9e99}
    assert control.read(forever, NOW)["choice"] == "ask"
    assert control.read({"computer_control": "on"}, NOW)["choice"] == "ask"


@pytest.mark.parametrize("value", ["", "ON", True, 1, None, ["on"], {}])
def test_an_unreadable_choice_is_off(value):
    broken = {"computer_control": value, "computer_control_until": NOW + 60}
    assert control.read(broken, NOW)["choice"] == "off"
    assert not control.capabilities(broken, NOW)["click"]


@pytest.fixture
def file(tmp_path, monkeypatch):
    path = tmp_path / "api_keys.json"
    monkeypatch.setattr(config_manager, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config_manager, "CONFIG_FILE", path)

    def write(**values):
        path.write_text(json.dumps(values), encoding="utf-8")

    def read():
        return json.loads(path.read_text(encoding="utf-8"))

    return SimpleNamespace(write=write, read=read, folder=tmp_path / "backups")


OLD = {
    "computer_mode": "agent",
    "computer_access_level": "ask",
    "computer_access_expires_at": 0.0,
    "computer_permissions": ALL,
}


def test_there_and_back(file):
    file.write(gemini_api_key="made-up", config_schema_version=1, **OLD)
    before = file.read()
    assert config_manager.migrate_computer_control()
    after = file.read()
    assert after["computer_control"] == "ask"
    assert {key: after[key] for key in before} == before, "nothing old is touched"
    copy = file.folder / "computer-control-before.json"
    assert json.loads(copy.read_text(encoding="utf-8")) == OLD, "and no key in it"
    assert not config_manager.migrate_computer_control(), "once"

    config_manager.save_computer_control("off")
    file.write(**{**file.read(), "ui_language": "uz", "computer_mode": "chat"})
    assert config_manager.restore_old_computer_control()
    assert file.read() == {**before, "ui_language": "uz"}


def test_a_failed_copy_changes_nothing(file, monkeypatch):
    file.write(config_schema_version=1, **OLD)
    before = file.read()

    def full(*_):
        raise OSError("no space")

    monkeypatch.setattr(control, "back_up", full)
    with pytest.raises(OSError):
        config_manager.migrate_computer_control()
    assert file.read() == before
    assert config_manager.get_computer_control()["every_action"], "still translated"


def test_a_damaged_copy_is_not_restored(file):
    file.write(config_schema_version=1, computer_control="off")
    assert not config_manager.restore_old_computer_control()
    file.folder.mkdir()
    copy = file.folder / "computer-control-before.json"
    copy.write_text('{"gemini_api_key": "x"}')
    with pytest.raises(ValueError):
        config_manager.restore_old_computer_control()
    assert file.read() == {"config_schema_version": 1, "computer_control": "off"}


def test_a_new_profile_is_left_alone(file):
    assert not config_manager.migrate_computer_control()
    assert config_manager.get_computer_control()["choice"] == "off"


# ── what each choice allows ──────────────────────────────────────────────────


@pytest.fixture
def hands(settings, computer, monkeypatch):  # noqa: F811
    """Ask is chosen, and a made-up program is in front."""
    front = SimpleNamespace(name="notepad.exe", at={})
    monkeypatch.setattr(target, "program", lambda: front.name)
    monkeypatch.setattr(
        target, "program_at", lambda x, y: front.at.get((x, y), front.name)
    )
    monkeypatch.setattr(target, "pointer", lambda: (1, 1))
    return front


TYPE = {"action": "type", "text": "hello"}


def test_ask_names_the_program_and_what_comes_first(hands):
    decision = evaluate("computer_control", TYPE)
    assert decision.outcome == ASK and decision.risk == Risk.HIGH
    assert "notepad" in decision.title and "text: hello" in decision.detail
    assert decision.trust.key == "hands:notepad.exe"
    hands.at[5, 5] = "paint.exe"
    click = evaluate("computer_control", {"action": "click", "x": 5, "y": "5"})
    assert click.place == "paint.exe", "the window under the point, not in front"


@pytest.mark.parametrize(
    "tool,args",
    [
        ("computer_control", {"action": "hotkey", "keys": "ctrl+s"}),
        ("computer_control", {"action": "paste", "text": "x"}),
        ("computer_control", {"action": "something_new"}),
        ("computer_settings", {"action": "type_text", "value": "x"}),
        ("computer_settings", {"action": "open_run"}),
        ("computer_settings", {"action": "something_new"}),
    ],
)
def test_everything_that_uses_the_hands_asks(hands, tool, args):
    assert evaluate(tool, args).outcome == ASK


@pytest.mark.parametrize(
    "tool,args",
    [
        ("computer_control", {"action": "screen_find", "description": "OK"}),
        ("computer_control", {"action": "scroll"}),
        ("computer_settings", {"action": "volume_up"}),
        ("computer_settings", {"action": "minimize"}),
        ("open_app", {"app_name": "A"}),
        ("file_controller", {"action": "create_folder"}),
        ("browser_control", {"action": "go_to", "url": "x"}),
    ],
)
def test_small_things_run_in_ask_but_not_in_the_strict_kind(
    hands,
    settings,  # noqa: F811
    tool,
    args,
):
    assert evaluate(tool, args).outcome == ALLOW
    settings.access["access_level"] = "ask"
    assert evaluate(tool, args).outcome == ASK
    settings.access["mode"] = "chat"
    if "find" not in args["action" if "action" in args else "app_name"]:
        assert evaluate(tool, args).outcome == DENY


@pytest.mark.parametrize("name", ["screen_agent", "computer_control"])
def test_on_does_not_ask_about_the_hands(hands, settings, name):  # noqa: F811
    settings.access["access_level"] = "full"
    assert evaluate(name, {"action": "click", "goal": "x"}).outcome == ALLOW


def test_the_screen_agent_asks_once_at_the_start(hands, monkeypatch):
    assert "goal: tidy" in evaluate("screen_agent", {"goal": "tidy"}).detail
    assert evaluate("screen_agent", {"action": "stop"}).outcome == ALLOW
    # The phone confirms each step instead, as before.
    monkeypatch.setattr(confirm, "_session_probe", lambda: "telegram:1")
    assert evaluate("screen_agent", {"goal": "tidy"}).outcome == ALLOW


@pytest.mark.parametrize(
    "program",
    ["cmd.exe", "WindowsTerminal.exe", "powershell.exe", "explorer.exe"]
    + ["Code.exe", "regedit.exe", "ApplicationFrameHost.exe", "KeePassXC.exe", ""],
)
def test_programs_that_can_do_anything_ask_at_every_step(hands, program):
    hands.name = program
    decision = evaluate("computer_control", TYPE)
    assert decision.outcome == ASK and decision.trust is None
    assert "only this one step" in decision.detail


@pytest.mark.parametrize(
    "args",
    [
        {"action": "hotkey", "keys": keys}
        for keys in ("win+r", "winleft+r", "alt+tab", "alt + F4", "ctrl+w")
        + ("shift+del", ["altleft", "tab"], "ctrl+alt+delete")
    ]
    + [
        {"action": "press", "key": "win"},
        {"action": "copy"},
        {"action": "drag", "x1": 1, "y1": 1, "x2": 9, "y2": 9},
        {"action": "screen_click", "description": "Pay now"},
        {"action": "screen_click", "description": "Delete account"},
    ],
)
def test_steps_that_leave_the_program_or_weigh_more_ask_every_time(hands, args):
    decision = evaluate("computer_control", args)
    assert decision.outcome == ASK and decision.trust is None


@pytest.mark.parametrize("keys", ["ctrl+s", "left", "enter", "shift+a", "alt+f"])
def test_ordinary_keys_stay_inside(hands, keys):
    args = {"action": "hotkey", "keys": keys}
    assert evaluate("computer_control", args).trust


# ── one question for one request ─────────────────────────────────────────────


@pytest.fixture
def ask(hands, jarvis, gate):  # noqa: F811
    """Call the tool through the real dispatcher: "ran" or "asked"."""

    def call(**args):
        reply = jarvis.call("computer_control", **args)["result"]
        return "asked" if "CONFIRMATION_PENDING" in reply else reply

    call.press, call.ran, call.shown = gate.press, jarvis.ran, gate.shown
    return call


def test_one_answer_covers_the_request_in_that_program(ask, hands):
    assert ask(**TYPE) == "asked"
    detail = confirm._pending.detail
    assert "until your next request" in detail
    assert ask.press(True) == "ran"
    assert ask(action="press", key="enter") == "ran"
    hands.name = "paint.exe"
    assert ask(**TYPE) == "asked", "another program"
    ask.press(False)
    hands.name = "notepad.exe"
    trust.begin_request()
    assert ask(**TYPE) == "asked", "another request"


def test_allowing_it_for_longer_survives_the_next_request(ask):
    trust.grant(trust.Scope("hands:notepad.exe", "x"), lasting=True)
    trust.begin_request()
    assert ask(**TYPE) == "ran"
    trust.end("stop")
    assert ask(**TYPE) == "asked"


def test_reading_the_screen_makes_it_ask_again(ask):
    ask(**TYPE)
    ask.press(True)
    assert ask(action="screenshot") == "ran"
    assert ask(**TYPE) == "asked"
    assert "only this one step" in confirm._pending.detail
    assert ask.press(True) == "ran"
    assert ask(**TYPE) == "asked", "and that answer was for one step"


def test_no_lock_detection_means_a_question_for_each_step(ask, computer):  # noqa: F811
    computer.locked = None
    ask(**TYPE)
    ask.press(True)
    assert ask(**TYPE) == "asked"


def test_the_answer_is_not_used_in_another_program(ask, hands):
    ask(**TYPE)
    hands.name = "bank.exe"
    assert "another program is in front" in ask.press(True)
    assert ask.ran == []


def test_what_tells_something_is_not_quiet():
    assert is_quiet("computer_control", TYPE)
    for action in ("screenshot", "copy", "user_data", ""):
        assert not is_quiet("computer_control", {"action": action})


# ── the last step ────────────────────────────────────────────────────────────


@pytest.fixture
def tool(hands, settings, monkeypatch):  # noqa: F811
    from actions import computer_control as module

    done = []
    settings.safety["microphone_during_screen_actions"] = False
    monkeypatch.setattr(target, "step_aside", lambda: "")
    monkeypatch.setattr(module, "_type", lambda text: done.append(text) or "typed")
    monkeypatch.setattr(module, "_click", lambda **at: done.append(at) or "clicked")
    monkeypatch.setattr(module, "_screen_find", lambda _d: (7, 7))
    return SimpleNamespace(run=module.computer_control, done=done, module=module)


def test_nothing_is_typed_into_jarvis_itself(tool, monkeypatch):
    monkeypatch.setattr(target, "step_aside", lambda: "JARVIS itself is in front.")
    assert "not done" in tool.run(TYPE)
    assert tool.done == []


def test_a_found_button_in_another_program_is_not_clicked(tool, hands, settings):  # noqa: F811
    click = {"action": "screen_click", "description": "OK"}
    assert "Clicked" in tool.run(click)
    tool.done.clear()
    hands.at[7, 7] = "bank.exe"
    assert "Nothing was clicked" in tool.run(click) and tool.done == []
    settings.access["access_level"] = "full"
    assert "Clicked" in tool.run(click)


@pytest.mark.parametrize("system", ["windows", "mac"])
def test_a_window_title_is_never_part_of_a_command(tool, monkeypatch, system):
    title = '"); Start-Process calc; ("'
    calls = []
    monkeypatch.setattr(tool.module, "_get_os", lambda: system)
    monkeypatch.setattr(
        tool.module.subprocess, "run", lambda args, **how: calls.append((args, how))
    )
    monkeypatch.setattr(time, "sleep", lambda _s: None)
    tool.module._focus_window(title)
    (args, how), *_ = calls
    script = args[args.index("-Command" if system == "windows" else "-e") + 1]
    assert "calc" not in script
    assert title in (how.get("env", {}).get("JARVIS_WINDOW_TITLE"), args[-1])


# ── the window ───────────────────────────────────────────────────────────────


@pytest.fixture
def window(file, monkeypatch):
    from PyQt6.QtWidgets import QComboBox, QLabel

    from gui.app.main_window import MainWindow
    from tests.qt_app import qt_app

    qt_app()
    said = []

    class Window:
        _chat_plan_mode = False
        _computer_control_combo = QComboBox()
        _computer_control_minutes = QComboBox()
        _computer_control_note = QLabel()
        _append_activity = said.append
        yes = True

        def _tr(self, text, **values):
            return text.format(**values)

        def _confirm_computer_on(self):
            return self.yes

        def _refresh_access_status(self):
            pass

        def _refresh_composer_context(self):
            pass

        for name in (
            "_show_computer_control",
            "_save_computer_control_choice",
            "_save_computer_control_minutes",
            "_choose_computer_control",
            "_show_chat_mode",
            "_set_chat_interaction_mode",
            "_set_chat_plan_mode",
        ):
            locals()[name] = getattr(MainWindow, name)

    made = Window()
    made.combo, made.said = made._computer_control_combo, said
    for choice in control.CHOICES:
        made.combo.addItem(choice, choice)
    for minutes in (5, 60):
        made._computer_control_minutes.addItem(str(minutes), minutes)

    def pick(choice):
        made.combo.setCurrentIndex(made.combo.findData(choice))
        made._save_computer_control_choice()
        shown, saved = made.combo.currentData(), config_manager.get_computer_control()
        assert shown == saved["choice"], "what is shown is what is in force"
        return saved

    made.pick = pick
    return made


def test_on_needs_a_yes_and_runs_for_the_chosen_time(window):
    window.yes = False
    assert window.pick("on")["choice"] == "off", "Cancel leaves it as it was"
    window.yes = True
    assert 290 <= window.pick("on")["remaining_seconds"] <= 300
    assert "Ctrl+Alt+F9" in window._computer_control_note.text()
    window._computer_control_minutes.setCurrentIndex(1)
    window._save_computer_control_minutes()
    assert config_manager.get_computer_control()["remaining_seconds"] > 3500
    window.pick("ask")
    window._save_computer_control_minutes()
    assert config_manager.get_computer_control()["choice"] == "ask"


def test_picking_ask_again_ends_the_strict_kind(window, file):
    file.write(config_schema_version=1, **OLD)
    window._show_computer_control()
    assert "every action" in window._computer_control_note.text()
    assert not window.pick("ask")["every_action"]
    assert window._computer_control_note.text() == ""


def test_the_menu_beside_the_message_changes_the_same_setting(window):
    window._set_chat_interaction_mode("ask")
    assert window.combo.currentData() == "ask"
    window._set_chat_interaction_mode("plan")
    assert window._chat_plan_mode and window._chat_interaction_mode == "plan"
    window.yes = False
    window._set_chat_interaction_mode("on")
    assert window._chat_plan_mode, "Cancel goes back to planning"
    window._set_chat_interaction_mode("off")
    assert not window._chat_plan_mode
    assert config_manager.get_computer_control()["choice"] == "off"


def test_a_setting_that_cannot_be_saved_is_not_shown_as_saved(window, monkeypatch):
    def broken(*_):
        raise OSError("disk")

    monkeypatch.setattr(config_manager, "save_computer_control", broken)
    assert window.pick("ask")["choice"] == "off"
    assert window.said[0].startswith("ERR:")
