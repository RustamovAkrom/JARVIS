"""The connection to the model: open it, notice that it died, bring it back.

`LiveSession.run` keeps one session open until shutdown. It decides what each
failure means: resume, start fresh, use another model, drop an option the
server refuses, wait for the person, or wait and try again. What JARVIS does
inside a session belongs to the host, which is told when one opens and closes.
"""

from __future__ import annotations

import asyncio
import threading
import time
import traceback
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, Protocol

from core import gemini
from core.engine_choice import EngineChoice
from core.i18n import t
from core.lazyimport import LazyModule
from core.live_session_errors import policy_close_reason
from core.ui_port import UiPort

genai = LazyModule("google.genai")

# Seconds a sent message may stay unanswered before the session is rebuilt.
#
# A session can die without closing: sending still succeeds, `receive` waits for
# ever and nothing raises. Silence alone proves nothing, because an idle session
# receives no frames at all. An answered turn is fast: first sound after 1.2 s,
# complete after 3.6 s when measured, so 30 s leaves room for a slow tool.
STALL_LIMIT = 30.0
_CHECK_EVERY = 2
# Seconds the goodbye may take after a shutdown request.
_GOODBYE_LIMIT = 20
_ANSWER_FIRST_LIMIT = 15  # s, for the words and again for their sound
_QUEUE_LIMIT = 20
_ABORTED_AGAIN = 60  # s; a second abort within it waits before the next try

_NETWORK_ERRORS = (
    "TimeoutError",
    "timed out",
    "getaddrinfo",
    "CancelledError",
    "ConnectionRefusedError",
    "OSError",
    "Cannot connect",
)


class Reconnect(Exception):
    """Ends the session on purpose, to open another one at once.

    `keep_context` False starts a clean conversation instead of resuming, in
    `reset_chat_id` when given (the person may have switched chats since).
    """

    def __init__(self, keep_context: bool = True, *, reset_chat_id: str | None = None):
        super().__init__()
        self.keep_context = keep_context
        self.reset_chat_id = reset_chat_id


class Shutdown(Exception):
    """Ends the session for good, after the goodbye was spoken."""


def find[E: BaseException](error: BaseException, kind: type[E]) -> E | None:
    """The first `kind` in an error; a TaskGroup wraps what its tasks raise."""
    if isinstance(error, kind):
        return error
    if isinstance(error, BaseExceptionGroup):
        for inner in error.exceptions:
            found = find(inner, kind)
            if found is not None:
                return found
    return None


class Host(Protocol):
    """What the connection needs from the assistant."""

    def build_config(self, chat_id: str, resume_handle: str | None) -> Any: ...
    def model_chosen(self, model: str) -> None: ...
    def input_paused(self) -> bool:
        """Nobody can speak now: muted, asleep, or the talk key is up."""

    def sound_waiting(self) -> bool:
        """An answer is being read aloud, or waits for the speakers."""

    def session_opening(self) -> None:
        """Before the first message: reset what belongs to one session."""

    async def session_opened(self, tasks: asyncio.TaskGroup, resumed: bool) -> None:
        """Start the session's tasks. The session ends when one of them raises."""

    async def session_closed(self) -> None: ...
    async def waiting_to_reconnect(self) -> None: ...


class LiveSession:
    def __init__(
        self, host: Host, ui: UiPort, engine: EngineChoice, *, api_key, auto_turn
    ) -> None:
        self._host = host
        self._ui = ui
        self.engine = engine
        self._api_key = api_key
        self._auto_turn = auto_turn  # () -> bool: the pipeline finds the end of speech
        self.current: Any = None
        self.pipeline: Any = None  # set only while a local engine is running
        self.loop: asyncio.AbstractEventLoop | None = None
        self.chat_id = str(ui.active_chat_id or "")  # selected by the person
        self.open_chat_id = self.chat_id  # the one the open session belongs to
        # Each chat owns its own handle, so choosing an older chat restores
        # that conversation on the server too.
        self.resume_handle = ui.get_chat_resume_handle(self.chat_id)
        self.shutdown_requested = False
        self._shutdown_at: float | None = None
        self._reconnect_event: asyncio.Event | None = None
        self._reconnect = Reconnect()
        self._reconnect_reason = ""
        # Set while an answer is to be heard before a reconnect cuts it off.
        self._answer_first: float | None = None
        # Set while a sent message waits for the first sign of an answer.
        self._answer_due: float | None = None
        self._queued: list[tuple[str, str]] = []
        self._queued_lock = threading.Lock()
        self._backoff = 3
        self._aborted_at = float("-inf")
        self._resumed = False  # this connection was opened with a handle
        self.proactive = True  # needs the preview API; dropped if refused
        self.tuned = True  # turn-taking, media and thinking; dropped if refused

    # ── asked for from any thread ────────────────────────────────────────────

    def request_shutdown(self, *, after_goodbye: bool = False) -> None:
        self._shutdown_at = time.monotonic() if after_goodbye else float("-inf")
        self.shutdown_requested = True

    def request_reconnect(
        self,
        keep_context: bool = True,
        reason: str = "",
        *,
        reset_chat_id: str | None = None,
    ) -> None:
        """A reset names its chat, so that a quick switch afterwards cannot
        clear the wrong one."""
        self._reconnect = Reconnect(
            keep_context, reset_chat_id=str(reset_chat_id or "").strip() or None
        )
        self._reconnect_reason = reason
        if self.loop and self._reconnect_event is not None:
            self.loop.call_soon_threadsafe(self._reconnect_event.set)

    def switch_chat(
        self, chat_id: str, resume_handle: str | None = None, *, reset: bool = False
    ) -> bool:
        """Select a chat, or start the selected one over. False: no change.

        `open_chat_id` stays until the old session has ended, so its last words
        still go to the right conversation.
        """
        target = str(chat_id or "").strip()
        if not target or (target == self.chat_id and not reset):
            return False
        self.chat_id = target
        # A reset invalidates the server's transcript and a local history.
        self.resume_handle = None if reset else str(resume_handle or "").strip() or None
        self.request_reconnect(
            keep_context=not reset,
            reason="chat reset" if reset else "chat switched",
            reset_chat_id=target if reset else None,
        )
        return True

    def handle_received(self, handle: str) -> None:
        """The server names the point from which this conversation can go on."""
        try:
            self._ui.save_chat_resume_handle(handle, self.open_chat_id)
        except Exception as exc:
            print(f"[Chat] Could not persist session handle: {exc}")
        # An old session may still report while a switch is under way.
        if self.open_chat_id == self.chat_id:
            self.resume_handle = handle

    # ── messages for a chat that is not connected yet ────────────────────────

    def ready_for(self, chat_id: str) -> bool:
        return self.current is not None and (
            self.open_chat_id == chat_id == self.chat_id
        )

    def queue_message(self, chat_id: str, text: str) -> bool:
        """Keep a message until its chat is connected. False: too many wait."""
        with self._queued_lock:
            if len(self._queued) >= _QUEUE_LIMIT:
                return False
            self._queued.append((chat_id, text))
            return True

    def queued(self) -> list[tuple[str, str]]:
        with self._queued_lock:
            return list(self._queued)

    async def _send_queued(self) -> None:
        with self._queued_lock:
            ready = [text for chat, text in self._queued if chat == self.open_chat_id]
            self._queued = [row for row in self._queued if row[0] != self.open_chat_id]
        while ready:
            try:
                await self.current.send_client_content(
                    turns={"role": "user", "parts": [{"text": ready[0]}]},
                    turn_complete=True,
                )
            except Exception:
                # Put this one and the later ones back, ahead of newer ones.
                with self._queued_lock:
                    self._queued[0:0] = [(self.open_chat_id, text) for text in ready]
                raise
            ready.pop(0)

    # ── is the server still answering? ───────────────────────────────────────

    @property
    def awaiting_answer(self) -> bool:
        return self._answer_due is not None

    def message_sent(self) -> None:
        """Start the clock, unless it runs already: a burst of messages into a
        dead connection must not keep pushing the deadline away."""
        if self.engine.caps is not None:
            # A local pipeline has timeouts of its own and may think for long.
            self._answer_due = None
        elif self._answer_due is None:
            self._answer_due = time.monotonic() + STALL_LIMIT

    def server_spoke(self) -> None:
        self._answer_due = None

    def turn_ended(self) -> None:
        self._answer_due = self._answer_first = None

    def answer_before_reconnect(self) -> None:
        """A tool is about to change what only a new session takes over. What
        the model says about it comes first: a reconnect now would swallow it,
        and the person would hear nothing at all."""
        self._answer_first = time.monotonic() + _ANSWER_FIRST_LIMIT

    async def watch_answers(self) -> None:
        """Rebuild the session when a message goes unanswered for too long."""
        while True:
            await asyncio.sleep(_CHECK_EVERY)
            if self.shutdown_requested:
                asked = self._shutdown_at or time.monotonic()
                if time.monotonic() - asked >= _GOODBYE_LIMIT:
                    # A silent model must not keep JARVIS from ending.
                    raise Shutdown
                continue
            if self.engine.caps is not None:
                self._answer_due = None
            if self._answer_due is None or time.monotonic() < self._answer_due:
                continue
            self._answer_due = None
            print(
                f"[LiveDiag][NO_RESPONSE][WARNING] No server reply for "
                f"{STALL_LIMIT:.0f}s after a user turn; model/session may be "
                "stalled or rate-limited. Rebuilding session."
            )
            self._ui.write_log("SYS: The model stopped answering — reconnecting.")
            self.request_reconnect(reason="no response")
            return  # the next session gets its own watcher

    async def watch_requests(self) -> None:
        """End the session when a reconnect was asked for."""
        assert self._reconnect_event is not None
        while True:
            await self._reconnect_event.wait()
            self._reconnect_event.clear()
            request, reason = self._reconnect, self._reconnect_reason or "settings"
            # A switch asked for while connecting may already be in effect.
            if reason != "chat switched" or self.open_chat_id != self.chat_id:
                break
        if reason in ("new voice", "settings"):
            while time.monotonic() < (self._answer_first or 0):
                await asyncio.sleep(0.1)
            end = time.monotonic() + _ANSWER_FIRST_LIMIT
            while self._host.sound_waiting() and time.monotonic() < end:
                await asyncio.sleep(0.1)
        self._answer_first = None
        self._ui.write_log(
            f"SYS: Applying {reason} — reconnecting"
            + ("..." if request.keep_context else " (starting a fresh conversation)...")
        )
        raise request

    # ── opening ──────────────────────────────────────────────────────────────

    @asynccontextmanager
    async def _open(self, model: str, config: Any, chat_id: str) -> AsyncIterator[Any]:
        """Gemini Live or a local pipeline; both have the same four methods and
        the same events (see providers/base.py)."""
        if self.engine.caps is None:
            # A new client every time: an old one keeps stale HTTP state.
            client = genai.Client(
                api_key=self._api_key(),
                http_options={"api_version": "v1alpha" if self.proactive else "v1beta"},
            )
            async with client.aio.live.connect(model=model, config=config) as session:
                yield session
            return

        from memory.config_manager import get_pipeline, get_provider_config
        from providers import registry
        from providers.engine_pipeline import PipelineEngine

        chosen = get_pipeline()

        def part(slot):
            pid = str(chosen.get(slot) or "").strip()
            if not pid:
                return None
            # With `log` a provider can say that it is downloading a voice.
            try:
                return registry.build(
                    pid, {**get_provider_config(pid), "log": self._ui.write_log}
                )
            except Exception as exc:
                if slot == "llm":
                    raise
                # Without a voice or ears it still answers in writing. Trying
                # again and again would leave the person with nothing at all.
                print(f"[Pipeline] no {slot}: {type(exc).__name__}: {exc}")
                text = (
                    "The voice could not be started, so I answer in writing: {reason}"
                    if slot == "tts"
                    else "I cannot hear for now, please write to me: {reason}"
                )
                self._ui.write_log("WARN: " + t(text, reason=exc))
                return None

        pipeline = PipelineEngine(
            part("llm"),
            part("stt"),
            part("tts"),
            config=config,
            log=self._ui.write_log,
            history=self._ui.get_chat_context(chat_id, limit=40),
        )
        # With push-to-talk the released key ends the sentence instead.
        pipeline.auto_turn = self._auto_turn()
        self.pipeline = pipeline
        try:
            yield pipeline
        finally:
            self.pipeline = None
            await pipeline.close()

    def _watch_sends(self, session: Any, model: str) -> None:
        """Every message starts the answer clock, wherever it is sent from, and
        none leaves while JARVIS is locked."""
        send = session.send_client_content

        async def send_and_wait(*args, **kwargs):
            if self._ui.auth_locked:
                return None
            try:
                result = await send(*args, **kwargs)
            except Exception as exc:
                print(
                    f"[LiveDiag][CLIENT_SEND_ERROR] model={model} "
                    f"type={type(exc).__name__}: {exc}"
                )
                raise
            self.message_sent()
            return result

        session.send_client_content = send_and_wait

    async def _hold_one_session(self, model: str, chat_id: str) -> None:
        # A local pipeline keeps its own history and cannot resume a server's.
        handle = None
        if self.engine.caps is None:
            handle = self._ui.get_chat_resume_handle(chat_id)
        self.resume_handle = handle
        self._resumed = handle is not None
        config = self._host.build_config(chat_id, handle)
        async with (
            self._open(model, config, chat_id) as session,
            asyncio.TaskGroup() as tasks,
        ):
            # Switched while connecting: say nothing into the wrong chat.
            if self.chat_id != chat_id:
                raise Reconnect
            self._watch_sends(session, model)
            self.current = session
            self.open_chat_id = chat_id
            self._answer_due = None
            self._host.session_opening()
            await self._send_queued()
            print("[JARVIS] Connected.")
            self._backoff = 3
            await self._host.session_opened(tasks, self._resumed)

    # ── keeping it open ──────────────────────────────────────────────────────

    async def run(self) -> None:
        """Hold a session until shutdown."""
        self.loop = asyncio.get_running_loop()
        self._reconnect_event = asyncio.Event()
        while not self.shutdown_requested:
            model = ""
            chat_id = str(self.chat_id or "")
            at_once = False
            try:
                print("[JARVIS] Connecting...")
                self._ui.set_state("THINKING")
                self._resumed = False
                model = gemini.live_model()
                self._host.model_chosen(model)
                # Before the config: the tools offered depend on the engine.
                self._describe_engine(self.engine.choose(), model)
                await self._hold_one_session(model, chat_id)
            except (KeyboardInterrupt, SystemExit):
                raise
            except BaseException as error:
                # Also BaseExceptionGroup, which TaskGroup raises when its tasks
                # are cancelled from outside. The session is gone: from here on
                # a message waits for the next one.
                self.current = None
                at_once = await self._recover(error, model, chat_id)
            finally:
                self.current = None
                await self._host.session_closed()
            if at_once:
                continue
            await self._host.waiting_to_reconnect()
            print(f"[JARVIS] Reconnecting in {self._backoff}s...")
            await self._pause(self._backoff)

    async def _pause(self, seconds: float) -> None:
        until = time.monotonic() + seconds
        while time.monotonic() < until and not self.shutdown_requested:
            await asyncio.sleep(min(1, seconds))

    @staticmethod
    def _describe_engine(caps: dict | None, model: str) -> None:
        if caps is None:
            print(f"[JARVIS] Live model: {model}")
            return

        print("[JARVIS] Local pipeline active.")

    def _forget_handle(self, chat_id: str) -> None:
        """Start clean on the server. The saved transcript of the chat stays."""
        self.resume_handle = None
        try:
            self._ui.save_chat_resume_handle(None, chat_id)
        except Exception as exc:
            print(f"[Chat] Could not clear the session handle: {exc}")

    async def _recover(self, error: BaseException, model: str, chat_id: str) -> bool:
        """Deal with the end of a session. True: open the next one at once."""
        if find(error, Shutdown):
            self.shutdown_requested = True
            return True
        if self.engine.setup_error:
            await self._wait_for_setup()
            return True
        if request := find(error, Reconnect):
            print("[JARVIS] Voluntary reconnect requested.")
            if not request.keep_context:
                self._forget_handle(request.reset_chat_id or self.open_chat_id)
            self._backoff = 0
            return True
        # Gemini closes sessions that are idle or old. The first kind can be
        # resumed, the second cannot.
        closed = policy_close_reason(error)
        if closed == "inactivity":
            await self._wait_for_input()
            return True
        if closed == "aborted":
            print("[JARVIS] Gemini Live aborted this session (1008).")
            self._ui.write_log(
                "NET: Gemini Live ended the session (1008) — reconnecting."
            )
            self._forget_handle(chat_id)
            self._backoff = 3
            # Once is a hiccup. Again so soon, and it would go on without a pause.
            before, self._aborted_at = self._aborted_at, time.monotonic()
            return self._aborted_at - before > _ABORTED_AGAIN

        text = str(error)
        lower = text.lower()
        # An expired handle would be refused on every attempt, for ever.
        if self._resumed and (
            "resum" in lower
            or "handle" in lower
            or "INVALID_ARGUMENT" in text
            or "NOT_FOUND" in text
        ):
            print("[JARVIS] Resumption handle rejected — starting a fresh session")
            self._ui.write_log(
                "SYS: Could not restore the conversation — starting fresh."
            )
            self._forget_handle(chat_id)
            self._backoff = 0
            return True

        if self.engine.caps is not None:
            self._reset_providers()
        no_network = any(part in text for part in _NETWORK_ERRORS)
        print(
            f"[LiveDiag][SESSION_ERROR] model={model} "
            f"type={type(error).__name__}: {text}"
        )
        if not no_network:
            traceback.print_exception(error)

        # Out of quota, or not available to this key: use the next model.
        if gemini.note_live_failure(model, text):
            await self._use_next_model(model)
            return True
        # Options of a preview API may be refused after a change on the server.
        # Give up the newest first.
        refused = (
            "INVALID_ARGUMENT" in text
            or "Unknown name" in text
            or "unexpected keyword" in text
        )
        if self.tuned and (
            refused
            or "realtime_input" in lower
            or "media_resolution" in lower
            or "thinking" in lower
        ):
            self.tuned = False
            print("[JARVIS] Live tuning rejected — reconnecting without it.")
            return True
        if self.proactive and (refused or "proactiv" in lower):
            self.proactive = False
            self._ui.write_log(
                "SYS: Proactive audio unavailable — reconnecting without it."
            )
            return True
        if "API key not valid" in text or "API_KEY_INVALID" in text:
            await self._wait_for_key()
            return True
        if no_network:
            from core.reconnect import next_backoff

            self._backoff = next_backoff(self._backoff)
            self._ui.write_log(
                f"NET: Connection failed — retrying in {self._backoff}s. "
                "Check the internet connection or configured network route."
            )
        else:
            self._backoff = 3
        return False

    async def _wait_for_setup(self) -> None:
        message = (
            "Offline setup is incomplete. Choose an AI model and fill "
            "its required fields in AI Providers, then select Save & Apply. "
            "JARVIS will wait here and will not switch to Cloud."
        )
        print(f"[JARVIS] {message}")
        self._ui.write_log(f"ERR: {message}")
        self._ui.set_state("SLEEPING")
        assert self._reconnect_event is not None
        while not self.shutdown_requested and not self._reconnect_event.is_set():
            await asyncio.sleep(1)
        self._reconnect_event.clear()
        self._backoff = 0

    async def _wait_for_input(self) -> None:
        self._backoff = 3
        if not self._host.input_paused():
            print("[JARVIS] Gemini Live session ended after inactivity.")
            self._ui.write_log(
                "NET: Gemini Live session expired after inactivity — reconnecting."
            )
            return
        print("[JARVIS] Live session expired while input was paused; waiting.")
        self._ui.write_log(
            "NET: Live session expired while input was paused. "
            "Reconnect will resume when the microphone or phone is active."
        )
        while (
            self._host.input_paused()
            and not self.shutdown_requested
            and not any(chat == self.chat_id for chat, _text in self.queued())
        ):
            await asyncio.sleep(0.5)
        self._backoff = 0

    def _key(self) -> str:
        try:
            return str(self._api_key() or "")
        except Exception:
            return ""  # none is stored, or the settings are being written

    async def _wait_for_key(self) -> None:
        self._ui.write_log("ERR: API key invalid — please re-enter your key.")
        self._ui.set_state("SLEEPING")
        refused, had_one = self._key(), self._ui.configured
        assert self._reconnect_event is not None
        self._reconnect_event.clear()
        self._ui.prompt_reconfig()
        # The refused key is still stored, so "configured" alone says nothing.
        while not self.shutdown_requested and not self._reconnect_event.is_set():
            if not self._ui.configured:
                had_one = False
            elif not had_one or self._key() != refused:
                break
            await asyncio.sleep(1)
        self._reconnect_event.clear()
        if self.shutdown_requested:
            return
        print("[JARVIS] New API key saved — reconnecting...")

    async def _use_next_model(self, model: str) -> None:
        following = gemini.live_model()
        print(
            f"[LiveDiag][LIMIT][WARNING] quota/rate-limit confirmed "
            f"for {model}; next_model={following}"
        )
        if following != model:
            self._ui.write_log(
                f"SYS: Switching to {following.split('/')[-1]} — the previous "
                "model is out of quota."
            )
            self._backoff = 0
            return
        self._ui.write_log("SYS: Every live model is rate-limited — retrying.")
        self._backoff = 15
        await self._pause(self._backoff)

    def _reset_providers(self) -> None:
        try:
            from memory.config_manager import get_auto_repair_enabled

            if get_auto_repair_enabled():
                from providers import registry

                registry.reset()
                self._ui.write_log(
                    "SYS: Automatic recovery cleared the provider runtime and "
                    "will retry the selected profile."
                )
        except Exception as exc:
            print(
                "[JARVIS] Automatic provider recovery failed: "
                f"{type(exc).__name__}: {exc}"
            )
