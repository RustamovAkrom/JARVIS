"""UiPort for an interface in another process, reached through core.ipc.

A question of core.confirm is shown there and answered with the id and the nonce
of what was shown. The right to approve, core.confirm's token, stays in here.
"""

from __future__ import annotations

import hmac
import io
import json
import math
import secrets
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, NamedTuple

from core import expression
from core.ipc import messages as m
from core.ipc.gateway import CommandError, Gateway
from core.lessons.model import Picture, View
from core.panels import Panel
from jarvis_core import own
from jarvis_core.console import ConsoleUi
from jarvis_core.copied import Copied
from jarvis_core.display import Door
from jarvis_core.records import Button, Record, Records, Sheet, Watch
from jarvis_core.settings import (
    Page,
    Refused,
    Setting,
    Settings,
    _t,
    check_gemini_key,
)

# The orb does not move for less; see desktop/crates/app/src/orb.rs.
_SILENCE = 0.02
_STATES: dict[str, m.State] = {
    "SLEEPING": "sleeping",
    "LISTENING": "listening",
    "THINKING": "thinking",
    "SPEAKING": "speaking",
}
_SEVERITIES: dict[str, m.Severity] = {"ERR": "error", "WARN": "warning"}
_PREFIXES = {"ERR", "WARN", "SYS", "NET"}


class Invitation(NamedTuple):
    endpoint: str
    secret: str
    interface_pid: int  # 0 when the parent did not say


def read_invitation(line: str) -> Invitation:
    """How to serve the parent, which the parent writes to stdin as one line. Never
    a program argument: those can be read by every process of the account."""
    value = json.loads(line)
    endpoint, secret = value["endpoint"], value["secret"]
    if not isinstance(endpoint, str) or not isinstance(secret, str):
        raise ValueError("endpoint and secret must be text")
    if not endpoint.replace("-", "").isalnum() or len(endpoint) > 40:
        raise ValueError("unusable endpoint name")
    pid = value.get("pid", 0)
    if type(pid) is not int or pid < 0:
        raise ValueError("unusable process number")
    return Invitation(endpoint, secret, pid)


def _page(page: Page) -> m.SettingPage:
    def message(one: Setting) -> m.Setting:
        # A plugin may have stored anything, and written any text.
        return m.Setting(
            id=one.id[:200],
            kind=one.kind,
            label=one.label[:1000],
            help=one.help[:5000],
            value="" if one.kind == "secret" else one.value[:100_000],
            options=[m.Choice(value=v, label=label) for v, label in one.options],
            filled=one.filled,
            confirm=one.confirm,
            confirm_value=one.confirm_value,
        )

    return m.SettingPage(
        id=page.id,
        title=page.title,
        groups=[
            m.SettingGroup(
                title=group.title[:1000],
                note=group.note[:5000],
                folded=group.folded,
                headed=group.headed,
                settings=[message(one) for one in group.settings],
                shelf=group.shelf,
                state=group.state[:1000],
                mark=group.mark,
                icon=group.icon[:200],
                steps=[step[:5000] for step in group.steps],
            )
            for group in page.groups
        ],
        shelves=[m.Choice(value=v, label=label) for v, label in page.shelves],
    )


def _record(one: Record) -> m.Record:
    return m.Record(**vars(one) | {"buttons": _buttons(one.buttons)})


def _buttons(buttons: tuple[Button, ...]) -> list[m.RecordButton]:
    return [m.RecordButton(**vars(button)) for button in buttons]


def _tell_failure(done: Future) -> None:
    """Without this nobody would know why nothing happens."""
    if not done.cancelled() and (problem := done.exception()):
        print(f"[Setup] not shown: {type(problem).__name__}: {problem}", flush=True)


class RemoteUi(ConsoleUi):
    def __init__(
        self,
        chat_file: Path,
        ready: Callable[[], bool],
        *,
        endpoint: str,
        secret: str,
        assistant_name: str = "JARVIS",
    ) -> None:
        super().__init__(io.StringIO(), chat_file, ready, assistant_name=assistant_name)
        self._state: m.State = "sleeping"
        self._silent = False  # the window was told so last
        self._doing: m.Doing = "nothing"
        self._felt: tuple[str, m.Mood] | None = None
        # The core sets its callbacks one by one while it is being built, so
        # their presence does not mean that they can be called.
        self._started = False
        self._approver: Any = None  # proof of being the window (core/confirm)
        self._asked: m.Question | None = None  # the question on the screen
        self._names = {assistant_name.casefold(), "jarvis", "j.a.r.v.i.s"}
        self._settings = Settings(self)
        # In the order they were made, and never in the way of Stop.
        self._changes = ThreadPoolExecutor(1, "settings")
        self._slow_changes: set[str] = set()
        self._look: m.Look | None = None
        self._setup: Any = None
        self._new = not ready()  # the window begins with the first start
        self._checking = threading.Lock()
        self._trying = threading.Lock()
        self._records = Records(self)
        self._copied = Copied(self.show_content, lambda: self.auth_locked)
        self._watch = Watch(
            self._records,
            lambda: self.auth_locked,
            self._show_sheet,
            lambda ok, text: self._gateway.emit(
                m.RecordTold(ok=ok, text=text[:10_000])
            ),
        )
        # What the core draws itself. Plugins look for the window under `_win`.
        self._win = Door(self._video_sound, self._quiz_done)
        self._muted_for_video = False
        self._gateway = Gateway(endpoint, secret, self)
        self._gateway.start()

    @property
    def first_meeting(self) -> bool:
        """The setup was done just now, and the window shows what JARVIS can do."""
        return self._new

    def core_started(self) -> None:
        from core import situation, trust

        trust.listen(lambda labels, _: self._gateway.emit(m.Trusted(labels=labels)))
        situation.watch_stage(self._show_stage)
        self._started = True
        if self._new:  # what the window was told is from before the setup
            with self._gateway.lock:
                self._gateway.emit(self.snapshot())

    def close(self) -> None:
        self._gateway.emit(m.Closing())
        self._changes.shutdown(wait=False, cancel_futures=True)
        self._watch.end()
        self._gateway.close()

    # ── commands ─────────────────────────────────────────────────────────────

    def command(self, message: m.Message) -> None:
        before = (
            m.Shutdown,
            m.OpenSetup,
            m.CheckModel,
            m.FinishSetup,
            m.TryMicrophone,
            m.HearVoice,
        )
        if not self._started and not isinstance(message, before):
            raise CommandError("not_ready", "JARVIS is still starting.")
        match message:
            case m.Send(text=text, chat_id=chat_id):
                self._send(text, chat_id or self.active_chat_id)
            case m.NewChat():
                self.begin_chat()
            case m.OpenChat(chat_id=chat_id):
                if not self.choose_chat(chat_id):
                    raise CommandError("not_found", "This chat no longer exists.")
            case m.Interrupt():
                self._call(self.on_interrupt)
            case m.StopEverything():
                self._call(self.on_stop_everything)
            case m.Wake():
                self._call(self.on_wake_manual)
            case m.SetMuted(muted=muted):
                self._muted_for_video = False  # the person decides
                self._set_muted(muted)
            case m.Shutdown():
                self.closed.set()
            case m.CancelQuestion(id=question):
                from core import confirm

                confirm.cancel(question, reason="refused in the window")
            case m.ApproveQuestion():
                self._approve(message)
            case m.EndTrust():
                from core import trust

                trust.end("you ended it")
            case m.ClosePanel(key=key):
                from core import panels

                panels.closed(key)
                # Tells the window that no older picture is still on its way.
                self.hide_panel(key)

            case m.ControlLesson(act=act):
                from core import lessons

                if act == "close":
                    lessons.close()
                    # Tells the window that no older step is still on its way.
                    self.hide_lesson()
                elif not lessons.control(act):
                    raise CommandError("not_found", "This lesson is over.")
            case m.GoToStep(number=number):
                from core import lessons

                if not lessons.go(number):
                    raise CommandError("not_found", "There is no such step.")
            case m.OpenSettings():
                self._not_locked()
                self._changes.submit(self._show_settings)
            case m.ChangeSetting(id=setting, value=value):
                self._not_locked()
                self._changes.submit(self._change_setting, setting, value)
            case m.OpenSetup(language=language):
                self._not_locked()
                self._changes.submit(self._show_setup, language).add_done_callback(
                    _tell_failure
                )
            case m.CheckModel():
                self._not_locked()
                self._beside(self._check_model, message)
            case m.FinishSetup():
                self._not_locked()
                self._beside(self._finish_setup, message)
            case m.TryMicrophone(name=name):
                self._not_locked()
                self._beside(self._try_in_setup, ("microphone", name), self._trying)
            case m.HearVoice(voice=voice):
                self._not_locked()
                self._beside(self._try_in_setup, ("voice", voice), self._trying)
            case m.OpenRecords(page=page, id=record):
                self._not_locked()
                self._watch.open(page, record)
            case m.CloseRecords():
                self._watch.leave()
            case m.ActOnRecord():
                self._not_locked()
                self._watch.act(
                    message.page, message.id, message.act, message.text, message.when
                )

            case m.WorkOnCopied(act=act, text=text):
                self._not_locked()
                if not self._copied.work(act, text):
                    raise CommandError("failed", _t("Three texts are being worked on."))

            case m.GiveFiles(paths=paths, text=text):
                self._not_locked()
                self._take_files(paths, text)

    def _take_files(self, paths: list[str], text: str) -> None:
        """From now on "the file" is the first of these. The model is told where
        they are; nothing in them is read before the person asks for it."""
        given = [path for path in map(Path, paths) if path.exists()]
        if not given:
            raise CommandError("not_found", _t("The file is no longer there."))
        self.current_file = next((str(p) for p in given if p.is_file()), None)
        names = ", ".join(path.name for path in given)
        listed = "\n".join(f"- {path}" for path in given)
        text = text.strip()
        wish = (
            f"The user says about them: {text}"
            if text
            else "In one short sentence, say that you have them and ask what to do."
        )
        self.write_chat_log(f"You: {f'{text}\n' if text else ''}📎 {names}")
        self.on_text_command(
            f"[FILES] The user gave you:\n{listed}\n{wish}", self.active_chat_id
        )

    def _not_locked(self) -> None:
        if self.auth_locked:
            raise CommandError("locked", "JARVIS is locked.")

    # ── chats, tasks, reminders, activity: what jarvis_core.records needs ────

    @property
    def assistant_name(self) -> str:
        return self._name

    @property
    def task_engine(self) -> Any:
        return self._engine

    def saved_chats(self) -> list[dict]:
        return self._chats.list_chats()

    def begin_chat(self) -> None:
        self._open(self._chats.start_new_chat()["id"])

    def choose_chat(self, chat_id: str) -> bool:
        if self._chats.set_active(chat_id) is None:
            return False
        self._open(chat_id)
        return True

    def forget_chat(self, chat_id: str) -> bool:
        if not self._chats.delete_chat(chat_id):
            return False
        if chat_id == self.active_chat_id:
            self.begin_chat()
        return True

    def forget_chats(self) -> None:
        self._open(self._chats.clear_all()["id"])

    def show_records(self, page: str) -> None:
        self._gateway.emit(m.RecordsAsked(page=page))

    def arrange_windows(self, act: str) -> bool:
        return self._gateway.emit(m.WindowsAsked(act=act))

    def draw_on_screen(self, screen: tuple, marks: list[dict], seconds: int) -> bool:
        """Over all windows, see actions/draw_on_screen. False without a window."""
        if self.auth_locked:
            return False
        left, top, right, bottom = screen
        return self._gateway.emit(
            m.ScreenDrawn(
                left=left,
                top=top,
                right=right,
                bottom=bottom,
                marks=[m.ScreenMark(**mark) for mark in marks],
                seconds=seconds,
            )
        )

    def _show_stage(self, open_: bool, x: int, y: int, radius: int) -> None:
        self._gateway.emit(m.StageShown(open=open_, x=x, y=y, radius=radius))

    def restore_window(self) -> None:
        self._gateway.emit(m.WindowsAsked(act="show"))

    def _show_sheet(self, sheet: Sheet) -> None:
        from memory.config_manager import get_ui_language

        self._gateway.emit(
            m.RecordsShown(
                language=get_ui_language(),
                page=sheet.page,
                records=[_record(one) for one in sheet.records],
                buttons=_buttons(sheet.buttons),
                opened=[_record(sheet.opened)] if sheet.opened else [],
                parts=[m.RecordPart(**vars(part)) for part in sheet.parts],
            )
        )

    # ── settings ─────────────────────────────────────────────────────────────

    def _show_settings(self) -> None:
        from memory.config_manager import get_assistant_name, get_ui_language

        # Locking takes effect at once, also for what was asked before it.
        if self.auth_locked:
            return
        try:
            pages = [_page(page) for page in self._settings.pages()]
        except Exception as exc:
            print(f"[Settings] could not be read: {type(exc).__name__}: {exc}")
            self.write_log("ERR: The settings could not be read. See the log.")
            return
        # The running conversation takes a new name when it next connects.
        self._names.add(get_assistant_name().casefold())
        self._gateway.emit(m.SettingsShown(language=get_ui_language(), pages=pages))

    # ── the first start ──────────────────────────────────────────────────────

    def _beside(
        self,
        work: Callable[[Any], None],
        message: Any,
        only: threading.Lock | None = None,
    ) -> None:
        """A model on this computer may need minutes for its first answer. A
        microphone or a voice that is tried does not hold up the rest."""
        one = only or self._checking
        t = self._setup.t if self._setup else _t

        def run() -> None:
            try:
                work(message)
            finally:
                one.release()

        if not one.acquire(blocking=False):
            raise CommandError("failed", t("One moment, something is still being checked."))
        threading.Thread(target=run, daemon=True, name="setup").start()

    def _in(self, language: str) -> Callable[..., str]:
        """The words of a language that is not stored yet."""
        from memory.translations import translate

        return lambda text, **values: translate(text, language, **values)

    def _show_setup(self, language: str) -> None:
        from jarvis_core import setup
        from jarvis_core.setup_view import microphones, offer
        from memory.config_manager import get_ui_language
        from memory.translations import LANGUAGES

        began = time.monotonic()
        if language not in LANGUAGES:
            language = get_ui_language()
        t = self._in(language)
        if self._setup is None:
            self._setup = setup.Setup(t, check_gemini_key)
        self._setup.speak(t)
        shown = offer(t, language, only_model=self._started)
        self._gateway.emit(shown)
        if not shown.only_model:
            found = microphones(t)
            self._gateway.emit(shown.model_copy(update={"microphones": found}))
        print(f"[Setup] shown after {time.monotonic() - began:.1f} s", flush=True)

    def show_setup(self) -> None:
        """From the settings, whose thread is not the one that asks."""
        from memory.config_manager import get_ui_language

        self._show_setup(get_ui_language())

    def _check_model(self, asked: m.CheckModel) -> None:
        from jarvis_core.setup import Checked, Choice

        try:
            choice = Choice(asked.model, asked.key, asked.address, asked.name)
            if self._setup is None:
                raise CommandError("not_ready", "The setup is not open.")
            told = self._setup.check(choice)
        except Exception as exc:  # the text could hold the key
            print(f"[Setup] check of {asked.model[:40]}: {type(exc).__name__}")
            told = Checked(False, _t("The check failed. See the log."))
        self._gateway.emit(
            m.SetupChecked(
                ok=told.ok,
                text=told.text,
                models=list(told.models[:2000]),
                name=told.name[:200],
                warning=told.warning,
            )
        )

    def _try_in_setup(self, asked: tuple[m.Trial, str]) -> None:
        what, name = asked
        ok, text = True, ""
        try:
            if self._setup is None or self._started:
                raise CommandError("not_ready", "The setup is not open.")
            if what == "voice":
                text = self._setup.hear_voice(name)
            else:
                ok, text = self._setup.try_microphone(
                    name, lambda level: self._gateway.emit(m.Level(value=level))
                )
        except Refused as exc:
            ok, text = False, str(exc)
        except Exception as exc:
            print(f"[Setup] {what} not tried: {type(exc).__name__}")
            t = self._setup.t if self._setup else _t
            ok, text = False, t("The check failed. See the log.")
        if what == "microphone":
            self._gateway.emit(m.Level(value=0.0))
        self._gateway.emit(m.SetupTold(what=what, ok=ok, text=text))

    def _finish_setup(self, asked: m.FinishSetup) -> None:
        from jarvis_core.setup import Choice

        text = ""
        try:
            choice = Choice(asked.model, asked.key, asked.address, asked.name)
            if self._setup is None:
                raise CommandError("not_ready", "The setup is not open.")
            if self._started:
                self._setup.change_model(choice)
                self._settings.engine_changed()
            else:
                self._setup.finish(
                    choice,
                    language=asked.language,
                    country=asked.country,
                    system=asked.system,
                    control=asked.control,
                    agreed=asked.agreed,
                    consent=asked.consent,
                    confirmed=asked.confirmed,
                    microphone=asked.microphone,
                    voice=asked.voice,
                    skills=asked.skills,
                )
            self._setup = None  # it held the key
        except Refused as exc:
            text = str(exc)
        except Exception as exc:
            print(f"[Setup] not kept: {type(exc).__name__}")
            text = _t("It could not be saved. See the log.")
        self._gateway.emit(m.SetupKept(ok=not text, text=text))

    def _change_setting(self, id: str, value: str) -> None:
        if self.auth_locked:
            return
        setting = self._settings.find(id)
        if setting is None or setting.write is None:
            self._told(id, False, _t("This setting no longer exists."))
        elif not setting.slow:
            self._write_setting(setting, value)
        elif id not in self._slow_changes:
            self._slow_changes.add(id)
            threading.Thread(
                target=self._write_setting,
                args=(setting, value),
                daemon=True,
                name="settings-slow",
            ).start()

    def change_own_setting(self, id: str, value: str) -> str:
        """Asked by the person in words; only what jarvis_core.own lists."""
        if self.auth_locked:
            return "Not done: JARVIS is locked."

        def run() -> str:
            changed, text = own.change(self._settings, id, value)
            if changed:
                self._told(id, True, "")
            return text

        try:
            return self._changes.submit(run).result(timeout=15)
        except Exception as exc:
            print(f"[Settings] {id[:40]} failed: {type(exc).__name__}")
            return "Not done: it could not be changed."

    def _write_setting(self, setting: Setting, value: str) -> None:
        ok, text = True, ""
        try:
            text = setting.write(value) or ""
        except Refused as exc:
            ok, text = False, str(exc)
        except Exception as exc:
            # Without its text, which may repeat what was typed.
            print(f"[Settings] {setting.id} failed: {type(exc).__name__}")
            ok, text = False, _t("This could not be done. See the log.")
        self._slow_changes.discard(setting.id)
        try:
            self._changes.submit(self._told, setting.id, ok, text)
        except RuntimeError:
            pass  # JARVIS was closed meanwhile

    def _told(self, id: str, ok: bool, text: str) -> None:
        from memory.config_manager import get_look

        look = m.Look(**get_look())
        if look != self._look:
            self._look = look
            self._gateway.emit(m.LookChanged(look=look))
        if id == "auto_updates":
            self._gateway.emit(self._updates())
        self._show_settings()
        self._gateway.emit(m.SettingTold(id=id[:200], ok=ok, text=text[:10_000]))

    def _approve(self, answer: m.ApproveQuestion) -> None:
        from core import confirm

        if self.auth_locked:
            raise CommandError("locked", "JARVIS is locked.")
        with self._gateway.lock:
            asked = self._asked
            if (
                asked is None
                or asked.id != answer.id
                or not hmac.compare_digest(asked.nonce.encode(), answer.nonce.encode())
            ):
                raise CommandError("not_found", "This question is no longer waiting.")
        result = confirm.approve(asked.id, self._approver, lasting=answer.lasting)
        if not result.ok:
            raise CommandError("failed", result.message)

    @staticmethod
    def _call(action: Callable[[], Any] | None) -> None:
        if action is not None:
            action()

    def _send(self, text: str, chat_id: str) -> None:
        if self.auth_locked:
            raise CommandError("locked", "JARVIS is locked.")
        if self._chats.get_chat(chat_id) is None:
            raise CommandError("not_found", "This chat no longer exists.")
        self.write_chat_log(f"You: {text}", chat_id)
        self.on_text_command(text, chat_id)

    def _open(self, chat_id: str) -> None:
        with self._gateway.lock:
            self.active_chat_id = chat_id
            self._gateway.emit(
                m.ChatOpened(
                    chat_id=chat_id, lines=self._lines(chat_id), chats=self._list()
                )
            )
        if self.on_chat_switch:
            self.on_chat_switch(chat_id, self.get_chat_resume_handle(chat_id))

    # ── state ────────────────────────────────────────────────────────────────

    def snapshot(self) -> m.Snapshot:
        from memory.config_manager import get_look, get_ui_language

        self._look = m.Look(**get_look())
        return m.Snapshot(
            name=self._name,
            language=get_ui_language(),
            state="locked" if self.auth_locked else self._state,
            muted=self.muted,
            configured=self.configured,
            chat_id=self.active_chat_id,
            lines=self._lines(self.active_chat_id),
            chats=self._list(),
            look=self._look,
        )

    def greeting(self) -> list[m.Message]:
        return [self._updates()]

    @staticmethod
    def _updates(now: bool = False) -> m.UpdatesWanted:
        from memory.config_manager import updates_wanted

        return m.UpdatesWanted(wanted=updates_wanted(), now=now)

    def look_for_updates(self) -> None:
        self._gateway.emit(self._updates(now=True))

    def _lines(self, chat_id: str) -> list[m.Line]:
        return [
            m.Line(
                role="you" if row.get("role") == "user" else "assistant",
                text=str(row.get("text") or ""),
            )
            for row in self._chats.get_context(chat_id, limit=80)
        ]

    def _list(self) -> list[m.ChatInfo]:
        return [
            m.ChatInfo(
                id=str(chat["id"]),
                title=str(chat.get("title") or ""),
                updated=str(chat.get("updated_at") or ""),
            )
            for chat in self._chats.list_chats()
        ]

    def set_state(self, state: str) -> None:
        known = _STATES.get(str(state).upper())
        if known is None:
            return
        with self._gateway.lock:
            if known != self._state:
                self._state = known
                if not self.auth_locked:
                    self._gateway.emit(m.StateChanged(state=known))

    def set_audio_level(self, level: float, *, taken: bool = True) -> None:
        """Many times a second, so only what the window can show is sent: it
        has no use for silence after silence, and must not look as if it
        listened while it does not. While JARVIS speaks the microphone hears
        mostly him, see push_visemes."""
        level = min(1.0, max(0.0, float(level)))
        deaf = not taken or self._state in ("sleeping", "speaking")
        silent = level < _SILENCE or deaf
        if not (silent and self._silent):
            self._silent = silent
            self._gateway.emit(m.Level(value=0.0 if silent else level))

    def push_visemes(self, frames: Any, hop: float, at: float) -> None:
        if self.auth_locked:
            return
        self._gateway.emit(
            m.Voice(
                levels=[
                    round(min(1.0, max(0.0, float(frame[0]))), 3)
                    for frame in frames[:200]
                ],
                step=min(1000, max(1, round(hop * 1000))),
                wait=min(10_000, max(0, round((at - time.time()) * 1000))),
            )
        )

    def write_log(self, text: str) -> None:
        super().write_log(text)
        face = expression.of_tool_line(str(text or ""))
        if face is not None:
            doing, mood = face
            if doing != self._doing:
                self._doing = doing
                self._gateway.emit(m.DoingChanged(doing=doing))
            self._feel(mood)

    def overhear(self, role: str, words: str) -> None:
        mine = role == "assistant"
        mood = (expression.mood_of_answer if mine else expression.mood_of_request)(words)
        # Words come piece by piece, and the face changes once.
        if mood is not None and (role, mood) != self._felt:
            self._felt = (role, mood)
            self._feel(mood)

    def _feel(self, mood: m.Mood | None) -> None:
        if mood is not None and not self.auth_locked:
            self._gateway.emit(m.Felt(mood=mood))

    # ── what the core shows ──────────────────────────────────────────────────

    def _print(self, text: str) -> None:
        """Every line of the console that has no better form."""
        prefix, colon, rest = text.partition(":")
        known = bool(colon) and prefix in _PREFIXES
        said = (rest if known else text).strip()
        self._records.note(prefix if known else "", said)
        self._gateway.emit(
            m.Notice(
                severity=_SEVERITIES.get(prefix, "info") if known else "info",
                text=said[:100_000],
            )
        )

    def write_chat_log(self, text: str, chat_id: str | None = None) -> None:
        line = str(text or "").strip()
        speaker, colon, said = line.partition(":")
        who = speaker.casefold()
        role: m.Role | None = None
        if colon and who == "you":
            role = "you"
        elif colon and who in self._names:
            role = "assistant"
        if role is None:
            super().write_chat_log(line, chat_id)
            return
        chat_id = chat_id or self.active_chat_id
        with self._gateway.lock:
            self._record(line, chat_id)
            self._gateway.emit(
                m.Said(
                    chat_id=chat_id,
                    line=m.Line(role=role, text=said.strip()[:100_000]),
                )
            )
        self.overhear(role, said)
        self._felt = None

    def show_content(self, title: str, text: str, key: str = "") -> None:
        self._gateway.emit(
            m.Content(
                # Another subject is another window; the same one is renewed.
                key=(str(key) or f"title {title}")[:200],
                title=str(title)[:100_000],
                text=str(text)[:100_000],
            )
        )

    def show_panel(self, panel: Panel) -> bool:
        """Drawn by the window, see core.panels. False when there is none."""

        def finite(value: float) -> float:
            return float(value) if math.isfinite(value) else 0.0

        return self._gateway.emit(
            m.PanelShown(
                key=panel.key,
                title=panel.title,
                subtitle=panel.subtitle,
                meters=[
                    m.Meter(
                        label=one.label,
                        value=min(100.0, max(0.0, finite(one.value))),
                        text=one.text,
                        level=one.level,
                    )
                    for one in panel.meters
                ],
                curves=[
                    m.Curve(
                        label=one.label,
                        text=one.text,
                        points=[finite(value) for value in one.points],
                        low=finite(one.low),
                        high=finite(one.high),
                    )
                    for one in panel.curves
                ],
                rows=[
                    m.Row(label=one.label, text=one.text, note=one.note)
                    for one in panel.rows
                ],
                source=panel.source,
            )
        )

    # ── the stage: what this process draws itself, see gui.stage ─────────────

    def _set_muted(self, muted: bool) -> None:
        with self._gateway.lock:
            self.muted = muted
            self._gateway.emit(m.MutedChanged(muted=muted))

    def _video_sound(self, heard: bool) -> None:
        """The microphone is closed while a video can be heard: JARVIS cannot
        tell a voice in a film from the person's."""
        if heard and not self.muted:
            self._muted_for_video = True
            self._set_muted(True)
        elif not heard and self._muted_for_video:
            self._muted_for_video = False
            self._set_muted(False)

    def _quiz_done(self, report: str) -> None:
        if self.on_text_command is not None:
            threading.Thread(
                target=self.on_text_command, args=(report,), daemon=True
            ).start()

    def _on_stage(self, job: Callable[[Any], Any]) -> None:
        """Changes the stage if there is one; never makes one."""
        if self._win.opened:
            try:
                self._win.run(job, timeout=5.0)
            except RuntimeError as exc:
                print(f"[Display] {exc}")

    def _may_show(self) -> None:
        if self.auth_locked:
            raise RuntimeError("JARVIS is locked")

    def show_image(self, path: str, title: str = "") -> None:
        self.show_image_bytes(Path(path).read_bytes(), title)

    def show_image_bytes(self, image_bytes: bytes, title: str = "") -> None:
        self._may_show()
        data = bytes(image_bytes)
        if not self._win.run(lambda stage: stage.show_picture(data, title)):
            raise RuntimeError("this is not a picture")

    def show_video(
        self, source: str, title: str = "", muted: bool = True, audio_source: str = ""
    ) -> None:
        self._may_show()
        self._win.run(
            lambda stage: stage.show_video(source, title, muted, audio_source)
        )

    def stop_video(self) -> None:
        # "Close it" is said of whatever is on the screen.
        from core import panels

        panels.hide_all()
        self._on_stage(lambda stage: stage.take_away())

    def set_video_muted(self, muted: bool) -> None:
        self._on_stage(lambda stage: stage.video and stage.video.mute(muted))

    def video_is_playing(self) -> bool:
        return self._win.opened and bool(
            self._win.run(lambda stage: stage.video and stage.video.on)
        )

    def video_state(self) -> dict:
        shown = self._win.opened and self._win.run(lambda s: s.showing_picture())
        return {"kind": "image" if shown else ""}

    def show_quiz(self, topic: str, questions: Any, grade: Any = None) -> None:
        self._may_show()
        self._win.run(lambda stage: stage.show_quiz(topic, questions, grade))

    def hide_quiz(self) -> None:
        self._on_stage(lambda stage: stage.hide_quiz())

    def start_camera_stream(self) -> None:
        self._may_show()
        self._win.run(lambda stage: stage.start_camera_stream())

    def stop_camera_stream(self) -> None:
        self._on_stage(lambda stage: stage._cam_stop.set())

    def hide_panel(self, key: str) -> None:
        self._gateway.emit(m.PanelHidden(key=key))

    def show_lesson(self, view: View) -> bool:
        """Drawn by the window, see core.lessons. False when there is none."""
        if self.auth_locked:
            return False
        return self._gateway.emit(
            m.LessonShown(
                title=view.title,
                playing=view.playing,
                number=view.number,
                count=view.count,
                heading=view.heading,
                text=view.text,
                shapes=[
                    m.Shape(**vars(one) | {"points": list(one.points)})
                    for one in view.shapes
                ],
                focus=list(view.focus),
                pictures=[self._picture(one) for one in view.pictures],
                searching=view.searching,
                points=list(view.points),
                quiz=[
                    m.QuizQuestion(**vars(one) | {"options": list(one.options)})
                    for one in view.quiz
                ],
            )
        )

    @staticmethod
    def _picture(one: Picture) -> m.Picture:
        sides = ("left", "top", "right", "bottom")
        marks = [
            m.Mark(name=mark.name, **dict(zip(sides, mark.box))) for mark in one.marks
        ]
        return m.Picture(**vars(one) | {"marks": marks})

    def hide_lesson(self) -> None:
        self._gateway.emit(m.LessonHidden())

    def set_confirm_approver(self, approver: Any) -> None:
        self._approver = approver

    def show_confirm(self, title: str, detail: str, request_id: str = "") -> None:
        from core import confirm

        waiting = confirm.pending_for(self._approver) or {}
        if request_id and waiting.get("id") == request_id:
            question = m.Question(
                id=request_id,
                nonce=secrets.token_hex(16),
                title=confirm.clip(title, 160),
                detail=confirm.clip(detail),
                danger=waiting["risk"],
                trust=waiting.get("trust", ""),
            )
            with self._gateway.lock:
                if self._gateway.emit(question):
                    self._asked = question
                    return
        self._gateway.emit(m.Refused(title=confirm.clip(title, 160)))
        # core.confirm withdraws the question and tells the model.
        raise RuntimeError("the JARVIS window is not connected")

    def hide_confirm(self) -> None:
        from core import confirm

        waiting = (confirm.pending_for(self._approver) or {}).get("id")
        with self._gateway.lock:
            asked = self._asked
            # The next question may be on the screen before this one is hidden.
            if asked is not None and asked.id != waiting:
                self._asked = None
                self._gateway.emit(m.QuestionClosed(id=asked.id))

    def interface_left(self) -> None:
        # Nobody is looking at the question any more.
        from core import confirm, lessons, panels, trust

        trust.end("the window went away")
        self._watch.leave()
        panels.all_closed()
        lessons.close()
        self._on_stage(lambda stage: stage.clear())

        asked = self._asked
        if asked is not None:
            confirm.cancel(asked.id, reason="the window went away")

    def show_auth_lock(self, verifier: Any, mode: str = "jarvis") -> None:
        super().show_auth_lock(verifier, mode)
        self._on_stage(lambda stage: stage.clear())
        self._gateway.emit(m.StateChanged(state="locked"))

    def prompt_reconfig(self) -> None:
        self._gateway.emit(m.SetupNeeded())
        self._changes.submit(self.show_setup)

    def show_settings(self) -> None:
        self._gateway.emit(m.SettingsAsked())
