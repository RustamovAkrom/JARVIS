"""ON without an end asks only about what is dangerous, and what came of a "yes"
is told (the owner's trial of 2026-12-29)."""

import threading
from types import SimpleNamespace as NS

import pytest

from actions import browser_control, computer_settings, window_control
from core import confirm, screenview, tool_policy
from core.system import target
from core.tool_policy import ALLOW, ASK, evaluate
from memory import computer_control as control
from tests.test_tool_policy import gate, jarvis, settings  # noqa: F401


@pytest.fixture
def on(settings, monkeypatch):  # noqa: F811
    settings.access.update(access_level="full", always=True)
    front = NS(name="notepad.exe")
    monkeypatch.setattr(target, "program", lambda: front.name)
    monkeypatch.setattr(target, "program_at", lambda *_: front.name)
    monkeypatch.setattr(target, "pointer", lambda: (1, 1))
    return front


def test_it_stays_until_it_is_changed():
    chosen = control.chosen("on", "always", 1000.0)
    late = control.read(chosen, 1e9)
    assert late["choice"] == "on" and late["always"]
    # An older JARVIS knows no words there: for it the time is over.
    assert control._time(chosen["computer_control_until"]) == 0.0
    assert not control.read(control.chosen("off", "always"), 5.0)["always"]


@pytest.mark.parametrize(
    "tool, args",
    [
        ("computer_control", {"action": "press", "key": "enter"}),
        ("computer_control", {"action": "click", "description": "Bluetooth"}),
        ("computer_control", {"action": "close_app", "app_name": "Notepad"}),
        ("computer_control", {"action": "type", "text": "hello"}),
        ("file_controller", {"action": "organize_desktop"}),
        ("screen_agent", {"goal": "open the settings"}),
        ("computer_control", {"action": "click", "description": "Отправленные"}),
        ("computer_control", {"action": "click", "description": "Удалённый доступ"}),
        ("computer_control", {"action": "click", "description": "Yuborilganlar"}),
        ("computer_control", {"action": "hotkey", "keys": "win+d"}),
        ("browser_control", {"action": "click", "text": "Read more"}),
        ("browser_control", {"action": "type", "text": "how to pay less"}),
    ],
)
def test_ordinary_work_is_not_asked_about(on, tool, args):
    assert evaluate(tool, args).outcome == ALLOW


@pytest.mark.parametrize(
    "tool, args",
    [
        ("send_message", {"receiver": "Ali", "message_text": "hi"}),
        ("file_controller", {"action": "delete", "name": "a"}),
        ("computer_control", {"action": "hotkey", "keys": "shift+delete"}),
        ("computer_control", {"action": "click", "description": "Pay now button"}),
        ("computer_control", {"action": "click", "description": "Delete account"}),
        ("computer_settings", {"action": "open_run"}),
        ("dev_agent", {}),
        ("computer_control", {"action": "hotkey", "keys": "win+r"}),
        ("computer_control", {"action": "hotkey", "keys": "winleft+x"}),
        ("computer_settings", {"action": "press_key", "value": "win+r"}),
        ("browser_control", {"action": "click", "text": "Buy now"}),
        ("browser_control", {"action": "click", "selector": "#place-order"}),
        ("browser_control", {"action": "smart_click", "description": "Оплатить"}),
    ],
)
def test_dangerous_work_still_is(on, tool, args):
    assert evaluate(tool, args).outcome == ASK


@pytest.mark.parametrize(
    "said",
    ["Оплатить", "кнопка Удалить", "Отправить", "Оформить заказ", "Yuborish tugmasi"]
    + ["To'lash", "To‘lash", "Toʻlov qilish", "O’chirish", "Sotib olish", "Юбориш"],
)
def test_danger_is_known_in_every_language(on, said):
    click = {"action": "screen_click", "description": said}
    assert evaluate("computer_control", click).outcome == ASK


def test_a_dangerous_click_in_the_browser_is_asked_about_with_ask_first(
    settings,
):  # noqa: F811
    settings.access.update(access_level="approve")
    asked = evaluate("browser_control", {"action": "click", "text": "Buy now"})
    assert asked.outcome == ASK and "Buy now" in asked.detail
    more = evaluate("browser_control", {"action": "click", "text": "Read more"})
    assert more.outcome == ALLOW


@pytest.mark.parametrize("place", ["explorer.exe", "SearchHost.exe"])
def test_a_command_is_asked_about_where_windows_runs_it(on, place):
    on.name = place

    def typed(text):
        return evaluate("computer_control", {"action": "type", "text": text}).outcome

    for text in ("powershell -c calc", "cmd /c del x", "C:\\a\\b.exe", "\\\\host\\x"):
        assert typed(text) == ASK, text
    for text in ("holiday photos", "Telegram", "D:\\Music"):
        assert typed(text) == ALLOW, text


@pytest.mark.parametrize("place", ["Telegram.exe", "WhatsApp.exe", "olk.exe"])
def test_enter_in_a_messenger_sends_and_is_asked_about(on, place):
    on.name = place

    def outcome(**args):
        return evaluate("computer_control", args).outcome

    assert outcome(action="type", text="hello") == ALLOW
    assert outcome(action="press", key="enter") == ASK
    assert outcome(action="hotkey", keys="ctrl+enter") == ASK
    assert outcome(action="type", text="hello\n") == ASK
    assert outcome(action="hotkey", keys="shift+enter") == ALLOW
    typed = {"action": "type_text", "value": "hi", "press_enter": True}
    assert evaluate("computer_settings", typed).outcome == ASK


def test_typing_where_it_runs_code_is_asked_about(on):
    on.name = "WindowsTerminal.exe"
    typed = evaluate("computer_control", {"action": "type", "text": "dir"})
    assert typed.outcome == ASK


def test_a_phone_is_asked_as_before(on, monkeypatch):
    monkeypatch.setattr(tool_policy, "current_session", lambda: "telegram:1")
    assert evaluate("computer_control", {"action": "press", "key": "a"}).outcome == ASK


def test_a_task_that_works_alone_needs_a_set_time(monkeypatch):
    from core.tasks import security

    source = open(security.__file__, encoding="utf-8").read()
    assert 'access.get("always")' in source


# ── closing the windows ──────────────────────────────────────────────────────

YANDEX = "Yandex with voice assistant Alice / Yandex"


@pytest.fixture
def desk(monkeypatch):
    rows = [
        {"hwnd": 1, "pid": 91, "process": "browser.exe", "product": YANDEX},
        {"hwnd": 2, "pid": 92, "process": "notepad.exe", "product": "Notes"},
    ]
    for row in rows:
        row["title"] = row["product"]
    stubborn, refusing = set(), set()

    def close(hwnd, message, *_):
        assert message == 0x0010, "politely, never a kill"
        if hwnd not in stubborn | refusing:
            rows[:] = [row for row in rows if row["hwnd"] != hwnd]
        return hwnd not in refusing

    monkeypatch.setattr(window_control, "_OS", "Windows")
    monkeypatch.setattr(window_control, "CLOSE_WAIT_S", 0.0)
    monkeypatch.setattr(
        window_control, "_user32", NS(PostMessageW=close), raising=False
    )
    monkeypatch.setattr(screenview, "taskbar_windows", lambda: list(rows))
    monkeypatch.setattr("core.appidentity.own_pids", set)
    monkeypatch.setattr(
        window_control, "_asks_something", stubborn.__contains__, raising=False
    )
    return NS(rows=rows, stubborn=stubborn, refusing=refusing)


def test_all_windows_close_at_once_whatever_they_are_called(on, desk):
    said = window_control.window_control({"action": "close_others"})
    assert said.startswith("status=done") and "Yandex" in said
    assert not desk.rows


def test_a_window_that_stays_is_told(on, desk):
    desk.stubborn.add(2)
    said = window_control.window_control({"action": "close_others"})
    assert said.startswith("status=failed")
    assert "waiting_for_an_answer_in_their_own_window=Notes" in said


def test_a_program_of_the_administrator_is_told_as_that(on, desk, monkeypatch):
    desk.refusing.add(2)
    monkeypatch.setattr(window_control, "CLOSE_WAIT_S", 60.0)  # not waited for
    said = window_control.window_control({"action": "close_others"})
    assert said.startswith("status=failed") and "Alice" in said
    assert "only_the_person_can_close_them=Notes" in said and "answer" not in said


def test_whether_a_program_is_open(monkeypatch):
    from core import appidentity

    class Found(NS):
        label = property(lambda self: self.name)

    found = [Found(name="Claude", titles=["Claude"]), Found(name="helper", titles=[])]
    monkeypatch.setattr(appidentity, "running", lambda _app: found)
    rows = [{"product": "Notes", "process": "notes.exe"}]
    monkeypatch.setattr(screenview, "taskbar_windows", lambda: rows)

    def ask():
        return window_control.window_control({"action": "list", "app": "Claude"})

    assert "state=open found=Claude" in ask()
    found.pop(0)
    assert "in the background" in ask()
    found.clear()
    assert "not running" in ask() and "open_now=Notes" in ask()
    # JARVIS was started from it, so it is not among the running ones.
    rows.append({"product": "Claude", "process": "claude.exe"})
    assert "state=open found=Claude" in ask()


def test_closing_everything_by_name_points_to_the_right_tool(monkeypatch):
    from actions import computer_control

    monkeypatch.setattr(computer_control.appidentity, "running", lambda *_a, **_k: [])
    assert "close_others" in computer_control._close_app("barcha ilovalar")


def test_an_opened_page_is_seen_in_the_window(monkeypatch):
    monkeypatch.setattr(screenview, "capabilities", lambda: {"os": "windows"})
    rows = [{"hwnd": 1, "title": "Old page", "process": "browser.exe"}]
    monkeypatch.setattr(screenview, "taskbar_windows", lambda: rows)
    before = browser_control._browser_windows()
    rows[0] = {**rows[0], "title": "New page"}
    said = browser_control._opened("status=unverified x", "https://a.b", before)
    assert said.startswith("status=done")
    ticks = iter(range(100))
    monkeypatch.setattr(
        browser_control,
        "time",
        NS(monotonic=lambda: next(ticks), sleep=lambda _s: None),
    )
    now = browser_control._browser_windows()
    said = browser_control._opened("status=unverified x", "https://a.b", now)
    assert said.startswith("status=started") and "confirm" not in said
    assert browser_control._opened("status=failed x", "", now) == "status=failed x"


def test_with_ask_it_is_asked_and_the_outcome_is_told(
    settings, gate, desk
):  # noqa: F811
    told, heard = [], threading.Event()
    confirm._tell_cb = lambda name, result: (told.append((name, result)), heard.set())
    first = window_control.window_control({"action": "close_others"})
    again = window_control.window_control({"action": "close_others"})
    assert first.startswith("[CONFIRMATION_PENDING]") and desk.rows
    assert "still on the screen" in again and len(gate.shown) == 1
    gate.press(True)
    assert heard.wait(3)
    assert told[0][0] == "window_control.close_others"
    assert told[0][1].startswith("status=done") and not desk.rows


# ── YouTube and the pages of the settings ────────────────────────────────────


def test_a_video_whose_tab_is_there_is_playing(monkeypatch):
    rows = [{"title": "Lo-fi for a rainy night - YouTube"}]
    monkeypatch.setattr(screenview, "capabilities", lambda: {"os": "windows"})
    monkeypatch.setattr(screenview, "taskbar_windows", lambda: rows)
    said = browser_control._playing("status=unverified x", "Lo-fi for a rainy night")
    assert said.startswith("status=done")
    ticks = iter(range(0, 100, 3))
    monkeypatch.setattr(browser_control, "time", NS(monotonic=lambda: next(ticks)))
    said = browser_control._playing("status=unverified x", "Something else")
    assert said.startswith("status=started") and "confirm" not in said
    assert browser_control._playing("status=failed x", "a") == "status=failed x"


def test_a_page_of_the_settings_opens_directly(monkeypatch):
    opened = []
    monkeypatch.setattr(computer_settings, "_OS", "Windows")
    monkeypatch.setattr(computer_settings.os, "startfile", opened.append, raising=False)
    assert computer_settings.open_settings_page("Bluetooth")
    assert not computer_settings.open_settings_page("ms-settings:evil")
    assert opened == ["ms-settings:bluetooth"]
