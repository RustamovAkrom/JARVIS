"""Chats, tasks, reminders and activity as the new window gets them."""

import ast
import importlib
import io
import json
import re
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from core import undo
from core.chat_store import ChatStore
from core.tasks import desktop
from core.tasks.engine import TaskEngine
from jarvis_core import records as r
from jarvis_core.console import ConsoleUi
from jarvis_core.setting import Refused
from memory import translations

NOW = datetime(2026, 12, 25, 18, 0, 30)


@pytest.fixture(autouse=True)
def english(monkeypatch):
    monkeypatch.setattr("memory.config_manager.get_ui_language", lambda: "en")
    undo.clear()
    yield
    undo.clear()


def engine(folder):
    return TaskEngine(folder / "tasks", folder / "reports", [], autostart=False)


@pytest.fixture
def ui(tmp_path, monkeypatch):
    """An interface with a made-up store and two engines that run nothing."""
    second = engine(tmp_path / "tool")
    monkeypatch.setattr(desktop, "_engine", second)
    store = ChatStore(tmp_path / "chats.json")
    ui = SimpleNamespace(
        store=store,
        second=second,
        task_engine=engine(tmp_path / "assistant"),
        assistant_name="JARVIS",
        saved_chats=store.list_chats,
    )
    ui.active_chat_id = store.get_active_chat_id()

    def begin():
        ui.active_chat_id = store.start_new_chat()["id"]

    ui.begin_chat = begin
    ui.forget_chat = store.delete_chat
    ui.choose_chat = lambda id: bool(store.set_active(id))
    return ui


@pytest.fixture
def records(ui):
    return r.Records(ui)


def button(sheet, id, act):
    one = next(one for one in sheet.records if one.id == id)
    return next(b for b in one.buttons if b.act == act)


@pytest.mark.parametrize(
    ("text", "when"),
    [
        ("18:30", datetime(2026, 12, 25, 18, 30)),
        ("9:05", datetime(2026, 12, 26, 9, 5)),
        ("18:00", datetime(2026, 12, 26, 18, 0)),
        (" 31.12  23:59 ", datetime(2026, 12, 31, 23, 59)),
        ("1.1 8:00", datetime(2027, 1, 1, 8, 0)),
        ("01.02.2028 08:00", datetime(2028, 2, 1, 8, 0)),
        ("2027-03-04 10:00", datetime(2027, 3, 4, 10, 0)),
        ("+10", datetime(2026, 12, 25, 18, 10, 30)),
    ],
)
def test_a_time_is_read_the_way_people_write_it(text, when):
    assert r.parse_when(text, NOW) == when


@pytest.mark.parametrize(
    "text",
    ["", "soon", "25:00", "18:60", "31.02 10:00", "29.2 10:00", "1.1.2020 10:00"]
    + ["18:30 tomorrow", "+", "-5", "25.12.27 18:30", "+99999999"],
)
def test_an_unclear_time_is_never_guessed(text):
    with pytest.raises(Refused):
        r.parse_when(text, NOW)


def test_a_chat_is_read_continued_and_deleted(ui, records):
    first = ui.active_chat_id
    ui.store.record_line("You: how far is the moon", first)
    ui.store.record_line("JARVIS: 384 400 km", first)
    ui.begin_chat()
    sheet = records.sheet("chats", first)
    assert [one.title for one in sheet.records] == ["how far is the moon"]
    assert [(p.label, p.text) for p in sheet.parts] == [
        ("You", "how far is the moon"),
        ("JARVIS", "384 400 km"),
    ]
    assert button(sheet, first, "delete").confirm, "deleting is asked first"
    assert records.act("chats", "continue", first) == ""
    assert ui.store.get_active_chat_id() == first
    records.act("chats", "delete", first)
    assert ui.store.get_chat(first) is None
    assert records.sheet("chats", first).opened is None
    with pytest.raises(Refused):
        records.act("chats", "delete", first)


def test_a_deleted_chat_leaves_no_copy_in_the_older_files(tmp_path):
    turns = [{"id": "a", "request": "secret", "result": "one"}]
    other = [{"id": "b", "request": "other", "result": "two"}, {"request": "old"}]
    chat, history = tmp_path / "ui_chat.json", tmp_path / "ui_history.json"
    chat.write_text(json.dumps({"turns": turns, "more": 1}), "utf-8")
    history.write_text(json.dumps({"turns": turns + other}), "utf-8")
    store = ChatStore(
        tmp_path / "chats.json", legacy_chat_path=chat, legacy_history_path=history
    )
    gone = next(c for c in store.list_chats() if c["turns"][0]["request"] == "secret")
    assert store.delete_chat(gone["id"]) and not store.delete_chat(gone["id"])
    assert "secret" not in "".join(
        f.read_text("utf-8") for f in tmp_path.glob("*.json")
    )
    assert json.loads(chat.read_text("utf-8")) == {"turns": [], "more": 1}
    assert json.loads(history.read_text("utf-8"))["turns"] == other
    store.clear_all()
    assert json.loads(history.read_text("utf-8"))["turns"] == []


def test_the_older_chat_files_are_taken_over(tmp_path):
    turns = [{"id": "a", "request": "hello", "result": "hi"}]
    (tmp_path / "ui_chat.json").write_text(json.dumps({"turns": turns}), "utf-8")
    ui = ConsoleUi(io.StringIO(), tmp_path / "ui_chats.json", lambda: True)
    assert "hello" in [chat["title"] for chat in ui._chats.list_chats()]


def test_tasks_of_both_engines_are_shown_and_steered(ui, records):
    mine = ui.task_engine.start("write a plan")["id"]
    tool = ui.second.start("look for flights")["id"]
    ui.second._event(tool, "tool", "searching")
    sheet = records.sheet("tasks", tool)
    assert {one.id for one in sheet.records} == {mine, tool}
    assert sheet.opened.note.endswith("searching")
    assert [b.act for b in sheet.opened.buttons] == ["steer", "finish", "stop"]
    with pytest.raises(Refused):
        records.act("tasks", "steer", tool, "  ")
    records.act("tasks", "steer", tool, "only direct ones")
    assert ui.second.get(tool)["notes_in"] == ["only direct ones"]
    # A running task has no such button, so nothing can press it.
    with pytest.raises(Refused):
        records.act("tasks", "delete", tool)
    records.act("tasks", "stop", tool)
    assert ui.second.get(tool)["status"] == "cancelled"
    assert records.sheet("tasks").records[0].id == mine, "what runs stands first"
    records.act("tasks", "retry", tool)
    assert len(ui.second.list()) == 2
    records.act("tasks", "clear", "")
    assert ui.second.get(tool) is None and ui.task_engine.get(mine)


def test_a_new_task_goes_to_the_engine_of_the_assistant(ui, records):
    records.act("tasks", "add", "", "compare two laptops")
    assert [t["task"] for t in ui.task_engine.list()] == ["compare two laptops"]
    ui.task_engine = None
    desktop._engine = None
    assert records.sheet("tasks") == r.Sheet("tasks", ())


def test_only_a_report_of_the_engine_is_opened(ui, records, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr("core.system.opening.open_target", opened.append)
    id = ui.task_engine.start("x")["id"]
    ui.task_engine._complete(id, "the result")
    records.act("tasks", "report", id)
    assert opened[0].read_text("utf-8").count("the result") == 1
    other = tmp_path / "other.md"
    other.write_text("x")
    ui.task_engine.store.update(id, report=str(other), report_path=str(other))
    with pytest.raises(Refused):
        records.act("tasks", "report", id)
    assert len(opened) == 1


def test_reminders_are_listed_set_and_removed(records, monkeypatch):
    later = time.time() + 3600
    rows = [
        {"id": "past", "due": 5, "message": "gone"},
        {"id": "a", "due": later, "message": "tea"},
        {"id": "b", "due": "x"},
    ]
    asked = []
    # Not by its path: another test may have loaded the module anew.
    reminder = importlib.import_module("actions.reminder")
    monkeypatch.setattr(reminder, "list_reminders", lambda: rows)
    monkeypatch.setattr(
        reminder,
        "reminder",
        lambda given: asked.append(given) or "Reminder set for later.",
    )
    monkeypatch.setattr(reminder, "cancel_reminder", lambda id: (False, "still there"))
    assert [one.title for one in records.sheet("reminders").records] == ["tea"]
    told = records.act("reminders", "add", "", "call\n mum", "31.12.2099 08:05")
    assert asked == [{"message": "call mum", "date": "2099-12-31", "time": "08:05"}]
    assert "31.12.2099 08:05" in told
    for text, when in (("", "18:30"), ("x" * 201, "18:30"), ("tea", "soon")):
        with pytest.raises(Refused):
            records.act("reminders", "add", "", text, when)
    # What the system kept is never called removed.
    with pytest.raises(Refused):
        records.act("reminders", "delete", "a")
    with pytest.raises(Refused):
        records.act("reminders", "delete", "past")
    assert len(asked) == 1


def test_activity_says_in_words_what_happened(records):
    records.note("SYS", "JARVIS online.")
    records.note("", "[TOOL START] web_search")
    assert records.sheet("activity").records[0].mark == "running"
    records.note("", "replied in 1.2s")
    records.note("", "[TOOL COMPLETE] web_search · 1.20s")
    records.note("", "[Tasks] Translate: failed")
    records.note("ERR", "no connection")
    rows = records.sheet("activity").records
    assert [(one.title, one.mark) for one in rows] == [
        ("no connection", "failed"),
        ("Translate", "failed"),
        ("Web search · 1.20s", "done"),
        ("JARVIS online.", "none"),
    ]
    assert rows[2].note.endswith("Done")
    records.act("activity", "clear", "")
    assert records.sheet("activity") == r.Sheet("activity", ())


def test_undo_takes_back_only_the_change_that_was_shown(records):
    done = []
    undo.push_undo("moved a file", lambda: done.append(1) or "")
    seen = records.sheet("activity").records[0]
    assert seen.title == "moved a file"
    undo.push_undo("wrote a note", lambda: done.append(2) or "")
    with pytest.raises(Refused):
        records.act("activity", "undo", seen.id)
    assert not done
    records.act("activity", "undo", records.sheet("activity").records[0].id)
    assert done == [2]


def test_a_long_chat_fits_into_one_message():
    parts = tuple(r.Part(str(i), "x" * 30_000) for i in range(30))
    kept = r._within(parts)
    assert kept[-1] == parts[-1] and 10 < len(kept) < 14


@pytest.mark.parametrize("language", ["ru", "uz"])
def test_every_text_is_translated(language):
    known = translations._TRANSLATIONS[language]
    texts = [word for word, _ in [*r._STATUS.values(), *r._TOOL_ENDS.values()]]
    for node in ast.walk(ast.parse(Path(r.__file__).read_text("utf-8"))):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "_t":
            if isinstance(node.args[0], ast.Constant):
                texts.append(node.args[0].value)
    assert len(texts) > 50
    for text in texts:
        assert text in known, text
        given = re.findall(r"{(\w+)}", text)
        assert re.findall(r"{(\w+)}", known[text]) == given
