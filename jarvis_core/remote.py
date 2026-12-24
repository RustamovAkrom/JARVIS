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
from pathlib import Path
from typing import Any, Callable, NamedTuple

from core.ipc import messages as m
from core.ipc.gateway import CommandError, Gateway
from core.panels import Panel
from jarvis_core.console import ConsoleUi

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
        # The core sets its callbacks one by one while it is being built, so
        # their presence does not mean that they can be called.
        self._started = False
        self._approver: Any = None  # proof of being the window (core/confirm)
        self._asked: m.Question | None = None  # the question on the screen
        self._gateway = Gateway(endpoint, secret, self)
        self._gateway.start()

    def core_started(self) -> None:
        from core import trust

        trust.listen(lambda labels, _: self._gateway.emit(m.Trusted(labels=labels)))
        self._started = True

    def close(self) -> None:
        self._gateway.emit(m.Closing())
        self._gateway.close()

    # ── commands ─────────────────────────────────────────────────────────────

    def command(self, message: m.Message) -> None:
        if not self._started and not isinstance(message, m.Shutdown):
            raise CommandError("not_ready", "JARVIS is still starting.")
        match message:
            case m.Send(text=text, chat_id=chat_id):
                self._send(text, chat_id or self.active_chat_id)
            case m.NewChat():
                self._open(self._chats.start_new_chat()["id"])
            case m.OpenChat(chat_id=chat_id):
                if self._chats.set_active(chat_id) is None:
                    raise CommandError("not_found", "This chat no longer exists.")
                self._open(chat_id)
            case m.Interrupt():
                self._call(self.on_interrupt)
            case m.StopEverything():
                self._call(self.on_stop_everything)
            case m.Wake():
                self._call(self.on_wake_manual)
            case m.SetMuted(muted=muted):
                with self._gateway.lock:
                    self.muted = muted
                    self._gateway.emit(m.MutedChanged(muted=muted))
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
        from memory.config_manager import get_ui_language

        return m.Snapshot(
            name=self._name,
            language=get_ui_language(),
            state="locked" if self.auth_locked else self._state,
            muted=self.muted,
            configured=self.configured,
            chat_id=self.active_chat_id,
            lines=self._lines(self.active_chat_id),
            chats=self._list(),
        )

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

    def set_audio_level(self, level: float) -> None:
        self._gateway.emit(m.Level(value=min(1.0, max(0.0, float(level)))))

    # ── what the core shows ──────────────────────────────────────────────────

    def _print(self, text: str) -> None:
        """Every line of the console that has no better form."""
        prefix, colon, rest = text.partition(":")
        known = bool(colon) and prefix in _PREFIXES
        self._gateway.emit(
            m.Notice(
                severity=_SEVERITIES.get(prefix, "info") if known else "info",
                text=(rest if known else text).strip()[:100_000],
            )
        )

    def write_chat_log(self, text: str, chat_id: str | None = None) -> None:
        line = str(text or "").strip()
        speaker, colon, said = line.partition(":")
        who = speaker.casefold()
        role: m.Role | None = None
        if colon and who == "you":
            role = "you"
        elif colon and who in (self._name.casefold(), "jarvis", "j.a.r.v.i.s"):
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

    def show_content(self, title: str, text: str, key: str = "") -> None:
        self._gateway.emit(
            m.Content(
                key=str(key)[:200],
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

    def hide_panel(self, key: str) -> None:
        self._gateway.emit(m.PanelHidden(key=key))

    def stop_video(self) -> None:
        # "Close it" is said of whatever is on the screen.
        from core import panels

        panels.hide_all()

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
        from core import confirm, panels, trust

        trust.end("the window went away")
        panels.all_closed()

        asked = self._asked
        if asked is not None:
            confirm.cancel(asked.id, reason="the window went away")

    def show_auth_lock(self, verifier: Any, mode: str = "jarvis") -> None:
        super().show_auth_lock(verifier, mode)
        self._gateway.emit(m.StateChanged(state="locked"))

    def prompt_reconfig(self) -> None:
        self._gateway.emit(m.SetupNeeded())
