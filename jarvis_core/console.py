"""UiPort for a terminal.

It cannot answer the questions that core.confirm asks. Whoever types here may be
connected over SSH, and a program that controls the keyboard could type "yes",
so an action that needs an approval is refused and needs the window.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any, Callable, TextIO

from core.chat_store import ChatStore
from core.ui_port import UiEvents, members

HELP = (
    "Type a message and press Enter. "
    "/stop interrupts, /wake wakes, /new starts a chat, /quit ends."
)


class ConsoleUi:
    def __init__(
        self,
        out: TextIO,
        chat_file: Path,
        ready: Callable[[], bool],
        *,
        assistant_name: str = "JARVIS",
    ) -> None:
        self._out = out
        self._ready = ready
        self._name = assistant_name
        self._write_lock = threading.Lock()
        self._chats = ChatStore(
            chat_file,
            legacy_chat_path=chat_file.with_name("ui_chat.json"),
            legacy_history_path=chat_file.with_name("ui_history.json"),
        )
        self.active_chat_id = self._chats.start_new_chat()["id"]
        self.current_file: str | None = None
        self.muted = False
        self.auth_locked = False
        self.plan_mode = False
        self._engine: Any = None
        self.closed = threading.Event()
        for name in members(UiEvents):
            setattr(self, name, None)

    def _print(self, text: str) -> None:
        with self._write_lock:
            try:
                self._out.write(f"{text}\n")
                self._out.flush()
            except (OSError, ValueError):
                pass  # the terminal is gone; the core goes on

    def _needs_window(self, what: str) -> None:
        self._print(f"SYS: {what} needs the JARVIS window.")

    # -- what the person types ------------------------------------------------
    def handle_line(self, line: str) -> bool:
        """Act on one typed line. False means the person wants to quit."""
        text = line.strip()
        if not text:
            return True
        command = text.casefold()
        if command == "/quit":
            return False
        if command == "/help":
            self._print(HELP)
        elif command == "/stop":
            if self.on_interrupt:
                self.on_interrupt()
        elif command == "/wake":
            if self.on_wake_manual:
                self.on_wake_manual()
        elif command == "/new":
            self.active_chat_id = self._chats.start_new_chat()["id"]
            if self.on_chat_switch:
                self.on_chat_switch(self.active_chat_id)
        elif self.on_text_command is None:
            self._print("SYS: JARVIS is still starting.")
        else:
            self._record(f"You: {text}", self.active_chat_id)
            self.on_text_command(text, self.active_chat_id)
        return True

    # -- conversation ---------------------------------------------------------
    def _record(self, text: str, chat_id: str, *, conversation: bool = True) -> None:
        try:
            self._chats.record_line(
                text,
                chat_id,
                assistant_name=self._name,
                from_conversation=conversation,
            )
        except (OSError, RuntimeError) as exc:
            self._print(f"ERR: The conversation could not be saved: {exc}")

    def write_log(self, text: str) -> None:
        self._print(str(text or ""))

    def write_chat_log(self, text: str, chat_id: str | None = None) -> None:
        # Saved first: an answer already on screen may be replied to at once.
        self._record(str(text or ""), chat_id or self.active_chat_id)
        self._print(str(text or ""))

    def get_chat_context(self, chat_id: str | None = None, *, limit: int = 24):
        return self._chats.get_context(chat_id or self.active_chat_id, limit=limit)

    def get_chat_resume_handle(self, chat_id: str | None = None) -> str | None:
        return self._chats.get_resume_handle(chat_id or self.active_chat_id)

    def save_chat_resume_handle(
        self, handle: str | None, chat_id: str | None = None
    ) -> bool:
        return self._chats.save_resume_handle(handle, chat_id or self.active_chat_id)

    # -- status ---------------------------------------------------------------
    @property
    def configured(self) -> bool:
        return self._ready()

    def set_state(self, state: str) -> None: ...
    def set_audio_level(self, level: float, *, taken: bool = True) -> None: ...
    def push_visemes(self, frames: Any, hop: float, at: float) -> None: ...
    def overhear(self, role: str, words: str) -> None: ...

    def notify_phone_connected(self) -> None:
        self._print("SYS: Phone connected.")

    # -- questions ------------------------------------------------------------
    def set_confirm_approver(self, approver: Any) -> None:
        """Not kept: nothing here may approve."""

    def show_confirm(self, title: str, detail: str, request_id: str = "") -> None:
        self._print(f"SYS: Refused, because approval needs the window: {title}")
        # core.confirm withdraws the question and tells the model.
        raise RuntimeError("approval needs the JARVIS window")

    def hide_confirm(self) -> None: ...

    def show_auth_lock(self, verifier: Any, mode: str = "jarvis") -> None:
        """Locks, and stays locked: identity can only be checked in the window."""
        self.auth_locked = True
        if self.on_auth_lock:
            self.on_auth_lock()
        self._needs_window("JARVIS is locked. Unlocking")

    # -- panels ---------------------------------------------------------------
    def show_content(self, title: str, text: str, key: str = "") -> None:
        self._print(f"--- {title} ---\n{text}")

    def show_image(self, path: str, title: str = "") -> None:
        self._print(f"SYS: Image: {path}")

    def show_image_bytes(self, image_bytes: bytes, title: str = "") -> None:
        self._needs_window("Showing an image")

    def show_video(
        self, source: str, title: str = "", muted: bool = True, audio_source: str = ""
    ) -> None:
        # The caller has another way, such as the browser.
        raise RuntimeError("a video needs a display")

    def stop_video(self) -> None: ...
    def set_video_muted(self, muted: bool) -> None: ...

    def video_is_playing(self) -> bool:
        return False

    def video_state(self) -> dict:
        return {"kind": ""}

    def show_quiz(self, topic: str, questions: Any, grade: Any = None) -> None:
        raise RuntimeError("a quiz needs a display")  # it is read out instead

    def hide_quiz(self) -> None: ...

    def show_review(
        self, title: str, summary: str, findings: Any, unclear: Any = None
    ) -> None:
        lines = [
            f"- {item.get('heading', '')}: {item.get('detail', '')}"
            for item in findings or []
        ]
        self.show_content(title, "\n".join([summary, *lines]))

    def open_project(self, path: str, entry_file: str = "") -> None:
        from memory.config_manager import add_project_to_history

        add_project_to_history(path)
        self._print(f"SYS: Project: {path}")

    def start_camera_stream(self) -> None: ...
    def stop_camera_stream(self) -> None: ...

    # -- start and end --------------------------------------------------------
    def wait_for_api_key(self) -> None:
        while not self.configured and not self.closed.is_set():
            time.sleep(0.5)

    def prompt_reconfig(self) -> None:
        self._needs_window("Entering a new API key")

    def show_settings(self) -> None:
        self._needs_window("Changing the settings")

    def show_records(self, page: str) -> None:
        self._needs_window("Showing the lists")

    def arrange_windows(self, act: str) -> bool:
        return False  # there are none

    def change_own_setting(self, id: str, value: str) -> str:
        return "Not done here: the user changes it in the settings window."

    def restore_window(self) -> None: ...

    def bind_task_engine(self, engine: Any) -> None:
        self._engine = engine

    def task_engine_command(self, action: str, payload: dict | None = None) -> dict:
        if self._engine is None:
            return {"ok": False, "error": "Task Engine is unavailable"}
        from core.tasks.commands import TaskCommandService

        return TaskCommandService(
            self._engine, on_change=lambda _tasks: None, log=self.write_log
        ).execute(action, payload)

    def shutdown_services(self, timeout: float = 5.0) -> None:
        from core.plugin_runtime import shutdown_optional_plugin_services

        shutdown_optional_plugin_services()

    def request_assistant_shutdown(self) -> None:
        self.closed.set()
