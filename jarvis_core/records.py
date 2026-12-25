"""Chats, tasks, reminders and activity as lists that a window can draw.

A record says which buttons it has, and only those can be pressed: `act` looks
the button up again in a list made at that moment. Removing something carries a
text that the window asks first.
"""

from __future__ import annotations

import math
import queue
import re
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal, get_args

from jarvis_core.setting import Refused, _t

Page = Literal["chats", "tasks", "reminders", "activity"]
Mark = Literal["none", "running", "waiting", "done", "warning", "failed"]
PAGES: tuple[Page, ...] = get_args(Page)
# How often an open page is looked at again, in seconds.
_AGAIN: dict[Page, float] = {
    "chats": 5.0,
    "tasks": 1.5,
    "reminders": 15.0,
    "activity": 1.0,
}
_MOST = 200
_KEPT_ACTIVITY = 500
_LONGEST_NOTE = 300
_LONGEST_PART = 40_000
_LONGEST_SHEET = 400_000  # letters; the connection takes no endless message


@dataclass(frozen=True)
class Button:
    act: str
    label: str
    confirm: str = ""  # asked before it does anything
    takes: str = ""  # what to write for it, when it needs words
    when: str = ""  # how to write the time, when it needs one


@dataclass(frozen=True)
class Record:
    id: str
    title: str
    note: str = ""
    mark: Mark = "none"
    buttons: tuple[Button, ...] = ()
    opens: bool = False  # there is more to read


@dataclass(frozen=True)
class Part:
    label: str
    text: str


@dataclass(frozen=True)
class Sheet:
    """Everything a window shows of one page."""

    page: Page
    records: tuple[Record, ...]
    buttons: tuple[Button, ...] = ()
    opened: Record | None = None
    parts: tuple[Part, ...] = ()


_TIME = re.compile(
    r"(?:(\d{4})-(\d\d?)-(\d\d?)|(\d\d?)\.(\d\d?)(?:\.(\d{4}))?)?\s*(.*)"
)


def parse_when(text: str, now: datetime | None = None) -> datetime:
    """`18:30`, `25.12 18:30`, `25.12.2027 18:30`, `2027-12-25 18:30`, or `+10` for
    minutes from now. Without a day it is the next time the clock shows that."""
    now = now or datetime.now()
    text = " ".join(text.split())
    unclear = Refused(_t("Write the time like 18:30 or 25.12 18:30."))
    if later := re.fullmatch(r"\+(\d{1,6})", text):
        return now + timedelta(minutes=max(1, int(later[1])))
    found = _TIME.fullmatch(text)
    clock = re.fullmatch(r"(\d\d?):(\d\d)", found[7]) if found else None
    if found is None or clock is None:
        raise unclear
    hour, minute = int(clock[1]), int(clock[2])
    day, month = int(found[3] or found[4] or 0), int(found[2] or found[5] or 0)
    year = int(found[1] or found[6] or 0)
    try:
        if not day:
            when = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            return when if when > now else when + timedelta(days=1)
        when = datetime(year or now.year, month, day, hour, minute)
        if when <= now and not year:
            when = when.replace(year=now.year + 1)
    except ValueError:
        raise unclear from None
    if when <= now:
        raise Refused(_t("This time has already passed."))
    return when


def _stamp(seconds: Any) -> str:
    try:
        value = float(seconds or 0)
        if value > 0 and math.isfinite(value):
            return datetime.fromtimestamp(value).strftime("%d.%m.%Y %H:%M")
    except (TypeError, ValueError, OverflowError, OSError):
        pass
    return ""


def _short(text: Any) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= _LONGEST_NOTE else text[: _LONGEST_NOTE - 1] + "…"


def _joined(*parts: str) -> str:
    return " · ".join(part for part in parts if part)


_STATUS: dict[str, tuple[str, Mark]] = {
    "queued": ("Waiting for its turn", "waiting"),
    "scheduled": ("Planned", "waiting"),
    "running": ("Running", "running"),
    "waiting_quota": ("Waiting for the model", "waiting"),
    "done": ("Done", "done"),
    "failed": ("Failed", "failed"),
    "cancelled": ("Cancelled", "none"),
}


class Records:
    """What the lists hold. `ui` is the interface in jarvis_core/remote.py. All calls but `note` come
    from one thread."""

    def __init__(self, ui: Any) -> None:
        self._ui = ui
        self._lock = threading.Lock()
        self._activity: deque[tuple[int, float, str, str]] = deque(
            maxlen=_KEPT_ACTIVITY
        )
        self._count = 0

    def note(self, prefix: str, text: str) -> None:
        """Something happened. Kept until JARVIS ends, never written to a file."""
        # The first is a measurement, the second repeats a "[Tasks]" line.
        if text and not text.startswith(("replied in ", "JARVIS · TASK:")):
            ended = _TOOL.fullmatch(text)
            with self._lock:
                if ended and ended[1] != "START":
                    # One line for one tool: its end takes the place of its start.
                    start = f"[TOOL START] {ended[2]}"
                    row = next((r for r in self._activity if r[3] == start), None)
                    if row:
                        self._activity.remove(row)
                self._count += 1
                self._activity.append((self._count, time.time(), prefix, text))

    @staticmethod
    def again(page: Page) -> float:
        return _AGAIN[page]

    # ── what there is ────────────────────────────────────────────────────────

    def sheet(self, page: Page, opened: str = "") -> Sheet:
        records, buttons = getattr(self, f"_{page}_list")()
        one = next((r for r in records if r.id == opened and r.opens), None)
        parts = getattr(self, f"_{page}_parts")(opened) if one else ()
        return Sheet(page, records, buttons, one, _within(parts))

    def _chats_list(self) -> tuple[tuple[Record, ...], tuple[Button, ...]]:
        active = self._ui.active_chat_id
        delete = Button(
            "delete",
            _t("Delete"),
            _t("Delete this chat? This cannot be undone."),
        )
        found = []
        for chat in self._ui.saved_chats():
            if not (chat.get("turns") or chat.get("context")):
                continue
            is_open = chat["id"] == active
            go_on = Button("continue", _t("Continue this chat"))
            found.append(
                Record(
                    chat["id"],
                    _short(chat.get("title")) or _t("Chat"),
                    _joined(
                        _day(chat.get("updated_at")),
                        _t("Open now") if is_open else "",
                    ),
                    "running" if is_open else "none",
                    (delete,) if is_open else (go_on, delete),
                    opens=True,
                )
            )
        buttons = [Button("new", _t("New chat"))]
        if found:
            question = _t("Delete all chats? What JARVIS remembers about you stays.")
            buttons.append(Button("clear", _t("Delete all"), question))
        return tuple(found[:_MOST]), tuple(buttons)

    def _chats_parts(self, id: str) -> tuple[Part, ...]:
        chat = next((c for c in self._ui.saved_chats() if c["id"] == id), None)
        name = self._ui.assistant_name
        parts = []
        for turn in (chat or {}).get("turns", []):
            for who, key in ((_t("You"), "request"), (name, "result")):
                if text := str(turn.get(key) or "").strip():
                    parts.append(Part(who, text[:_LONGEST_PART]))
        if not parts and chat:
            for row in chat.get("context", []):
                who = _t("You") if row.get("role") == "user" else name
                parts.append(Part(who, str(row.get("text") or "")[:_LONGEST_PART]))
        return tuple(parts)

    def _engines(self) -> list[Any]:
        """The one of the assistant, then the one of the `background_tasks` tool.
        Both keep tasks of the person, so both are shown."""
        from core.tasks import desktop

        found = (self._ui.task_engine, desktop.engine())
        return [engine for engine in found if engine is not None]

    def _task(self, id: str) -> tuple[Any, dict]:
        for engine in self._engines():
            if task := engine.get(id):
                return engine, task
        raise Refused(_gone())

    def _tasks_list(self) -> tuple[tuple[Record, ...], tuple[Button, ...]]:
        from core.tasks.engine import ACTIVE

        found, finished = [], False
        tasks = [
            (engine, task)
            for engine in self._engines()
            for task in engine.list(limit=_MOST)
        ]
        # What still runs is never pushed out by what is long over.
        tasks.sort(
            key=lambda one: (one[1].get("status") in ACTIVE, one[1].get("created", 0)),
            reverse=True,
        )
        for engine, task in tasks[:_MOST]:
            status = str(task.get("status") or "")
            word, mark = _STATUS.get(status, (status, "none"))
            planned = _stamp(task.get("not_before")) if status == "scheduled" else ""
            when = planned or _stamp(task.get("finished") or task.get("created"))
            if status in ACTIVE:
                last = next(
                    (
                        str(event.get("text") or "")
                        for event in reversed(task.get("events") or [])
                        if event.get("kind") != "state"
                    ),
                    "",
                )
                buttons = (
                    Button("steer", _t("Add a note"), takes=_t("What should change?")),
                    Button("finish", _t("Finish with what there is")),
                    Button("stop", _t("Stop")),
                )
            else:
                finished = True
                last = str(task.get("error") or "")
                question = _t("Delete this task and its report? This cannot be undone.")
                report = _report(engine, task) is not None
                buttons = (
                    *([Button("report", _t("Open the report"))] if report else []),
                    Button("folder", _t("Open its folder")),
                    Button("retry", _t("Do it again")),
                    Button("delete", _t("Delete"), question),
                )
            found.append(
                Record(
                    str(task["id"]),
                    _short(task.get("title") or task.get("task")),
                    _short(_joined(_t(word), when, last)),
                    mark,
                    buttons,
                    opens=True,
                )
            )
        above = []
        if self._engines():
            above.append(
                Button("add", _t("New task"), takes=_t("What should JARVIS do?"))
            )
        if finished:
            question = _t("Delete all finished tasks and their reports?")
            above.append(Button("clear", _t("Delete the finished"), question))
        return tuple(found), tuple(above)

    def _tasks_parts(self, id: str) -> tuple[Part, ...]:
        _, task = self._task(id)
        steps = [
            _joined(_stamp(event.get("t")), str(event.get("text") or ""))
            for event in (task.get("events") or [])[-40:]
        ]
        parts = (
            Part(_t("Task"), str(task.get("task") or "")),
            Part(_t("Result"), str(task.get("result") or "")),
            Part(_t("What went wrong"), str(task.get("error") or "")),
            Part(_t("Steps"), "\n".join(steps)),
        )
        return tuple(
            Part(part.label, part.text[:_LONGEST_PART]) for part in parts if part.text
        )

    def _reminders_list(self) -> tuple[tuple[Record, ...], tuple[Button, ...]]:
        from actions.reminder import list_reminders

        found, now = [], time.time()
        for row in list_reminders():
            try:
                due = float(row.get("due") or 0)
            except (TypeError, ValueError):
                continue
            id = str(row.get("id") or "")
            if not id or due <= now or not _stamp(due):
                continue
            question = _t("Remove this reminder?")
            found.append(
                Record(
                    id,
                    _short(row.get("message")) or _t("Reminder"),
                    _stamp(due),
                    "waiting",
                    (Button("delete", _t("Remove"), question),),
                )
            )
        add = Button(
            "add",
            _t("New reminder"),
            takes=_t("What to remind you about"),
            when=_t("18:30, 25.12 18:30 or +10 for ten minutes from now"),
        )
        return tuple(found[:_MOST]), (add,)

    def _activity_list(self) -> tuple[tuple[Record, ...], tuple[Button, ...]]:
        from core import undo

        with self._lock:
            rows = list(self._activity)[-_MOST:]
        found = []
        if last := undo.latest():
            button = Button("undo", _t("Undo"))
            note = _t("The last change that can be undone")
            found.append(Record(last[0], _short(last[1]), note, buttons=(button,)))
        for number, at, prefix, text in reversed(rows):
            title, note, mark = _told(prefix, text)
            clock = datetime.fromtimestamp(at).strftime("%H:%M")
            note = _joined(clock, _t(note) if note else "")
            found.append(Record(str(number), _short(title), note, mark))
        clear = (Button("clear", _t("Empty the list")),)
        return tuple(found), clear if rows else ()

    # ── what the buttons do ──────────────────────────────────────────────────

    def act(self, page: Page, act: str, id: str, text: str = "", when: str = "") -> str:
        """Press a button. Returns a remark for the person, or "".

        Raises Refused when it is not there any more, or cannot be done.
        """
        sheet = self.sheet(page)
        buttons = sheet.buttons
        if id:
            one = next((r for r in sheet.records if r.id == id), None)
            buttons = one.buttons if one else ()
        button = next((b for b in buttons if b.act == act), None)
        if button is None:
            raise Refused(_gone())
        text = " ".join(text.split()) if page == "reminders" else text.strip()
        if button.takes and not text:
            raise Refused(_t("Write something first."))
        whole = "page" if not id else "one"
        return getattr(self, f"_{page}_{whole}_{act}")(*_given(id, button, text, when))

    def _chats_page_new(self) -> str:
        self._ui.begin_chat()
        return ""

    def _chats_page_clear(self) -> str:
        self._ui.forget_chats()
        return _t("All chats are deleted.")

    def _chats_one_continue(self, id: str) -> str:
        if not self._ui.choose_chat(id):
            raise Refused(_gone())
        return ""

    def _chats_one_delete(self, id: str) -> str:
        if not self._ui.forget_chat(id):
            raise Refused(_gone())
        return ""

    def _tasks_page_add(self, text: str) -> str:
        engines = self._engines()
        if not engines:
            raise Refused(_t("Tasks are not available right now."))
        engines[0].start(text, deliver="panel", origin="desk")
        return ""

    def _tasks_page_clear(self) -> str:
        count = sum(engine.delete_history() for engine in self._engines())
        return _t("Deleted: {count}.", count=count)

    def _tasks_one_steer(self, id: str, text: str) -> str:
        engine, _ = self._task(id)
        if not engine.steer(id, text):
            raise Refused(_t("This task is already over."))
        return _t("The task will take this into account.")

    def _tasks_one_finish(self, id: str) -> str:
        engine, _ = self._task(id)
        if not engine.cancel(id, finish=True):
            raise Refused(_t("This task is already over."))
        return _t("It will write up what it has.")

    def _tasks_one_stop(self, id: str) -> str:
        engine, _ = self._task(id)
        if not engine.cancel(id):
            raise Refused(_t("This task is already over."))
        return ""

    def _tasks_one_delete(self, id: str) -> str:
        engine, _ = self._task(id)
        if not engine.delete_task(id):
            raise Refused(_t("This could not be deleted."))
        return ""

    def _tasks_one_retry(self, id: str) -> str:
        engine, task = self._task(id)
        budget = task.get("budget") if isinstance(task.get("budget"), dict) else {}
        files = (engine.store.workdir(id) / name for name in task.get("files") or [])
        engine.start(
            task.get("task", ""),
            agent=task.get("agent", "general"),
            minutes=budget.get("minutes"),
            rounds=budget.get("rounds"),
            deliver=task.get("deliver", "panel"),
            origin=task.get("origin", "desk"),
            files=[str(file) for file in files if file.is_file()],
            title=task.get("title", ""),
        )
        return ""

    def _tasks_one_report(self, id: str) -> str:
        from core.system.opening import open_target

        report = _report(*self._task(id))
        if report is None:
            raise Refused(_t("The report is not there any more."))
        open_target(report)
        return ""

    def _tasks_one_folder(self, id: str) -> str:
        from core.system.opening import open_target

        engine, _ = self._task(id)
        folder = Path(engine.store.workdir(id))
        if not folder.is_dir():
            raise Refused(_t("This task left no files."))
        open_target(folder)
        return ""

    def _reminders_page_add(self, text: str, when: str) -> str:
        from actions.reminder import reminder

        if len(text) > 200:
            raise Refused(_t("Please make it shorter: 200 letters at most."))
        due = parse_when(when)
        told = reminder(
            {"message": text, "date": f"{due:%Y-%m-%d}", "time": f"{due:%H:%M}"}
        )
        if not told.startswith("Reminder set"):
            print(f"[Reminders] {told}")
            raise Refused(_t("The reminder could not be set. See the log."))
        return _t("I will remind you on {when}.", when=f"{due:%d.%m.%Y %H:%M}")

    def _reminders_one_delete(self, id: str) -> str:
        from actions.reminder import cancel_reminder

        ok, told = cancel_reminder(id)
        if not ok:
            print(f"[Reminders] {told}")
            raise Refused(_t("The reminder is still there: the system kept it."))
        return ""

    def _activity_one_undo(self, _id: str) -> str:
        from core import undo

        # What removes a file is asked in the JARVIS window first.
        told = undo.request_undo()
        if told.startswith("Undone:"):
            return _t("Undone.")
        if told.startswith("[CONFIRMATION_PENDING]"):
            return _t("JARVIS asks you first, beside the orb.")
        print(f"[Undo] {told}")
        raise Refused(_t("This could not be undone. See the log."))

    def _activity_page_clear(self) -> str:
        with self._lock:
            self._activity.clear()
        return ""


def _given(id: str, button: Button, text: str, when: str) -> list[str]:
    given = [id] if id else []
    given += [text] if button.takes else []
    return given + ([when] if button.when else [])


def _gone() -> str:
    return _t("This is not there any more.")


def _day(stamp: Any) -> str:
    try:
        when = datetime.strptime(str(stamp), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return ""
    return f"{when:%d.%m.%Y %H:%M}"


def _within(parts: tuple[Part, ...]) -> tuple[Part, ...]:
    """The newest that fit."""
    left, kept = _LONGEST_SHEET, []
    for part in reversed(parts[-_MOST * 2 :]):
        left -= len(part.text)
        if left < 0:
            break
        kept.append(part)
    return tuple(reversed(kept))


def _report(engine: Any, task: dict) -> Path | None:
    """Only a report that the engine wrote, whatever the record says."""
    text = str(task.get("report_path") or task.get("report") or "")
    if not text:
        return None
    try:
        path = Path(text).resolve()
        folder = Path(engine.reports_dir).resolve()
        inside = path.suffix == ".md" and path.is_relative_to(folder)
        return path if inside and path.is_file() else None
    except (OSError, ValueError):
        return None


_TOOL = re.compile(
    r"\[TOOL (START|COMPLETE|FAILED|BLOCKED|AWAITING USER)\] (\S+)(.*)", re.S
)
_TASK = re.compile(r"\[Tasks\] (.+): (\w+)", re.S)
_TOOL_ENDS: dict[str, tuple[str, Mark]] = {
    "START": ("Started", "running"),
    "COMPLETE": ("Done", "done"),
    "FAILED": ("Failed", "failed"),
    "BLOCKED": ("Not allowed", "warning"),
    "AWAITING USER": ("Needs your answer", "waiting"),
}
_PREFIX_MARKS: dict[str, Mark] = {"ERR": "failed", "WARN": "warning"}


def _told(prefix: str, text: str) -> tuple[str, str, Mark]:
    """What to show of one line that the core wrote: title, note, mark."""
    if found := _TOOL.fullmatch(text):
        note, mark = _TOOL_ENDS[found[1]]
        name = found[2].replace("_", " ")
        return name[:1].upper() + name[1:] + found[3], note, mark
    if (found := _TASK.fullmatch(text)) and found[2] in _STATUS:
        return found[1], *_STATUS[found[2]]
    return text, "", _PREFIX_MARKS.get(prefix, "none")


class Watch:
    """Keeps the page that a window shows up to date, and presses its buttons,
    all on one thread of its own: the system's scheduler may take seconds."""

    def __init__(
        self,
        records: Records,
        locked: Callable[[], bool],
        show: Callable[[Sheet], Any],
        tell: Callable[[bool, str], Any],
    ) -> None:
        self._records = records
        self._locked, self._show, self._tell = locked, show, tell
        self._jobs: queue.SimpleQueue[tuple | None] = queue.SimpleQueue()
        self._thread: threading.Thread | None = None
        self._ended = False

    def open(self, page: Page, id: str) -> None:
        self._do(("open", page, id))

    def act(self, page: Page, id: str, act: str, text: str, when: str) -> None:
        self._do(("act", page, id, act, text, when))

    def leave(self) -> None:
        if self._thread is not None:
            self._do(("leave",))

    def end(self) -> None:
        self._ended = True
        self._jobs.put(None)

    def _do(self, job: tuple) -> None:
        self._jobs.put(job)
        if self._thread is None and not self._ended:
            self._thread = threading.Thread(target=self._run, name="records")
            self._thread.daemon = True
            self._thread.start()

    def _run(self) -> None:
        page: Page | None = None
        opened, shown = "", None
        while True:
            try:
                wait = self._records.again(page) if page else None
                job = self._jobs.get(timeout=wait)
            except queue.Empty:
                job = ("look",)
            if job is None:
                return
            # Locking takes effect at once, also for what was asked before it.
            if job[0] == "leave" or self._locked():
                page = None
                continue
            told = None
            if job[0] == "open":
                (page, opened), shown = job[1:], None
            elif job[0] == "act":
                told = self._press(*job[1:])
            if page:
                try:
                    sheet = self._records.sheet(page, opened)
                except Exception as exc:
                    print(f"[Records] {page}: {type(exc).__name__}: {exc}")
                    told = False, _t("The list could not be read. See the log.")
                    page = None
                else:
                    if sheet != shown or told:
                        shown = sheet
                        self._show(sheet)
            if told:
                self._tell(*told)

    def _press(
        self, page: Page, id: str, act: str, text: str, when: str
    ) -> tuple[bool, str]:
        try:
            return True, self._records.act(page, act, id, text, when)
        except Refused as exc:
            return False, str(exc)
        except Exception as exc:
            # Without its text, which may repeat what was typed.
            print(f"[Records] {page} {act}: {type(exc).__name__}")
            return False, _t("This could not be done. See the log.")
