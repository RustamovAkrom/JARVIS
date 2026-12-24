"""UiPort for an interface in another process, reached through core.ipc.

Like the console it cannot approve anything yet: a question is refused at once
and the interface is told. That changes with step 7 of the plan.
"""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any, Callable

from core.ipc import messages as m
from core.ipc.gateway import CommandError, Gateway
from jarvis_core.console import ConsoleUi

_STATES: dict[str, m.State] = {
    "SLEEPING": "sleeping",
    "LISTENING": "listening",
    "THINKING": "thinking",
    "SPEAKING": "speaking",
}
_SEVERITIES: dict[str, m.Severity] = {"ERR": "error", "WARN": "warning"}
_PREFIXES = {"ERR", "WARN", "SYS", "NET"}


def read_invitation(line: str) -> tuple[str, str]:
    """Endpoint and secret, which the parent writes to stdin as one line. Never
    a program argument: those can be read by every process of the account."""
    value = json.loads(line)
    endpoint, secret = value["endpoint"], value["secret"]
    if not isinstance(endpoint, str) or not isinstance(secret, str):
        raise ValueError("endpoint and secret must be text")
    if not endpoint.replace("-", "").isalnum() or len(endpoint) > 40:
        raise ValueError("unusable endpoint name")
    return endpoint, secret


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
        self._gateway = Gateway(endpoint, secret, self)
        self._gateway.start()

    def core_started(self) -> None:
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
            m.Content(title=str(title)[:100_000], text=str(text)[:100_000])
        )

    def show_confirm(self, title: str, detail: str, request_id: str = "") -> None:
        self._gateway.emit(m.Refused(title=str(title)[:100_000]))
        # core.confirm withdraws the question and tells the model.
        raise RuntimeError("this interface cannot approve yet")

    def show_auth_lock(self, verifier: Any, mode: str = "jarvis") -> None:
        super().show_auth_lock(verifier, mode)
        self._gateway.emit(m.StateChanged(state="locked"))

    def prompt_reconfig(self) -> None:
        self._gateway.emit(m.SetupNeeded())
