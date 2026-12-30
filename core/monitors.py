"""What JARVIS does on its own while a conversation is open.

Each public method is one step of a job: routines, presence, computer health,
watched topics and remarks of its own. `jobs` says how often. The loop, the
retries and the messages about failures belong to `core.supervisor`: a step
raises when it cannot do its work and never waits to try again.
"""

import asyncio
import time
from typing import Any, Protocol

from core.presence import Presence, build_return_prompt, os_idle_seconds, screen_locked
from core.supervisor import Step
from core.ui_port import UiPort
from memory.config_manager import get_presence_settings
from memory.memory_manager import load_memory


class Host(Protocol):
    """The part of the assistant the monitors look at."""

    session: Any
    ui: UiPort
    awake: bool
    speaking: bool
    last_user_speech: float
    recent_turns: list[str]


class Monitors:
    def __init__(
        self, host: Host, *, presence: Presence, system, topics, proactive, routines
    ) -> None:
        self._host = host
        self._presence = presence
        self._system = system
        self._topics = topics
        self._proactive = proactive
        self._routines = routines
        self._routines_started = False
        self._polls = 0
        self._locked: bool | None = None

    def jobs(self):
        """Name, step, seconds between steps, seconds before the first one."""
        return [
            ("Routines", self.routines, 5, 0),
            ("Presence detection", self.presence, 2, 0),
            ("Computer monitoring", self.system, 10, 10),
            ("Watched topics", self.topics, 1800, 300),
            ("Proactive remarks", self.proactive, 60, 60),
        ]

    def _listening(self) -> bool:
        host = self._host
        return bool(host.session and host.awake and not host.ui.auth_locked)

    async def _speak(self, text: str) -> None:
        await self._host.session.send_client_content(
            turns={"role": "user", "parts": [{"text": text}]},
            turn_complete=True,
        )

    async def _alert(self, kind: str, text: str, message: str) -> None:
        """Say it now, or keep it when nobody is there or it does not get through.

        A session that takes no messages is about to be replaced, which is not a
        failure of the monitor. The message waits for the next one.
        """
        if self._presence.hold_if_away(kind, text):
            return
        try:
            await self._speak(message)
        except Exception as exc:
            print(f"[Monitor] Alert kept for later: {type(exc).__name__}: {exc}")
            self._presence.hold(kind, text)

    async def forget_old_conversations(self) -> None:
        """Remove conversations older than the person chose to keep."""
        from memory import conversations

        await asyncio.to_thread(conversations.prune)

    async def routines(self) -> None:
        """Start the routines that are due. One broken routine stays its own."""
        if not self._routines_started:
            self._routines.session_started(awake=self._host.awake)
            self._routines_started = True
        await asyncio.to_thread(self._routines.tick)

    async def presence(self) -> Step | None:
        """Notice that the person left or came back, and pass on what waited."""
        settings = await asyncio.to_thread(get_presence_settings)
        self._presence.apply(settings)
        if not settings.get("enabled", True):
            return Step.IDLE

        idle = await asyncio.to_thread(os_idle_seconds)
        if self._polls % 3 == 0:
            self._locked = await asyncio.to_thread(screen_locked)
        self._polls += 1

        change = self._presence.poll(idle, self._locked)
        if change:
            event, away_seconds = change
            if event == "away":
                message = f"User away ({self._presence.reason or 'unknown'})."
            else:
                message = f"User returned after {away_seconds / 60:.1f} min."
            print(f"[Presence] {message}")
            try:
                self._host.ui.write_log(f"SYS: Presence — {message}")
            except Exception as exc:
                print(f"[Presence] Not shown: {type(exc).__name__}")
            if event == "back":
                await self._deliver_held(returned=True)
        # Deliver queued items even if the return transition happened while the
        # UI was locked or Presence was disabled/re-enabled.
        if (
            not self._presence.away
            and self._presence.inbox_size()
            and self._listening()
        ):
            await self._deliver_held(returned=False)
        return None

    async def _deliver_held(self, *, returned: bool) -> None:
        """Deliver held notifications as one bounded, non-tool summary."""
        if not self._host.session or self._host.ui.auth_locked:
            return
        settings = await asyncio.to_thread(get_presence_settings)
        items = self._presence.take_inbox()
        if not returned and not items:
            return
        try:
            prompt = build_return_prompt(items, greet=settings.get("greet", True))
            if prompt is not None:
                await self._speak(prompt)
        except BaseException as exc:
            # Also when cancelled: what was taken out must not be lost.
            for item in items:
                self._presence.hold(
                    item.get("kind", "notification"),
                    item.get("text", ""),
                    item.get("label", ""),
                )
            if not isinstance(exc, Exception):
                raise
            print(f"[Presence] Messages kept for later: {type(exc).__name__}: {exc}")

    async def system(self) -> None:
        """Say when the processor, memory or disk is past its limit."""
        # Before the check: what it reports once counts as told.
        if not self._listening():
            return
        # Don't interrupt an active conversation
        quiet_for = time.monotonic() - self._host.last_user_speech
        if self._host.speaking or quiet_for < 10:
            return
        alert = await asyncio.to_thread(self._system.check)
        if alert:
            await self._alert("system_monitor", alert, alert)

    async def topics(self) -> Step | None:
        """Tell about new headlines. Each topic is looked up once a day."""
        quiet_for = time.monotonic() - self._host.last_user_speech
        if not self._listening() or self._host.speaking or quiet_for < 30:
            return Step.IDLE
        # First what may fail: a headline that was looked up counts as told.
        memory = await asyncio.to_thread(load_memory)
        alerts = await asyncio.to_thread(self._topics.check_all)
        language = memory.get("identity", {}).get("language", {})
        if isinstance(language, dict):
            language = language.get("value", "")
        language = str(language or "").strip() or "English"
        for number, alert in enumerate(alerts):
            if number:
                await asyncio.sleep(6)
            if self._host.ui.auth_locked:
                self._presence.hold("background_monitor", alert)
                continue
            await self._alert(
                "background_monitor",
                alert,
                f"{alert}\n\n"
                f"Inform the user about this development naturally in {language}. "
                "One brief sentence only. Do not call tools.",
            )
        return None

    async def proactive(self) -> Step | None:
        """After a long silence, give the model the time and what it knows, and
        let it decide what to say, if anything."""
        if not self._listening() or self._host.speaking or self._presence.away:
            return Step.IDLE
        if not self._proactive.should_trigger(self._host.last_user_speech):
            return Step.IDLE
        self._proactive.mark_triggered()
        prompt = self._proactive.build_prompt(
            memory=await asyncio.to_thread(load_memory),
            monitors=await asyncio.to_thread(self._topics.list_monitors) or None,
            recent_turns=self._host.recent_turns[-8:] or None,
        )
        if self._host.ui.auth_locked:
            return Step.IDLE
        try:
            await self._speak(prompt)
        except Exception as exc:
            # A remark is worth nothing later, so it is not kept.
            print(f"[Proactive] Not said: {type(exc).__name__}: {exc}")
        return None
