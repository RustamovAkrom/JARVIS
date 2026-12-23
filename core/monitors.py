"""What JARVIS does on its own while a conversation is open.

Each method is one endless job: routines, presence, computer health, watched
topics and remarks of its own. They run under `core.supervisor`, so a failure in
one of them does not end the conversation.
"""

import asyncio
import time
from typing import Any, Protocol

from core.presence import Presence, build_return_prompt, os_idle_seconds, screen_locked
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

    async def routines(self) -> None:
        """Tick persisted routines without blocking the Live event loop."""
        try:
            from memory import conversations as _conversations

            await asyncio.to_thread(_conversations.prune)
        except Exception as exc:
            print(
                f"[ConversationRecall] retention cleanup failed: {type(exc).__name__}: {exc}"
            )
        while True:
            try:
                if not self._routines_started:
                    self._routines.session_started(awake=self._host.awake)
                    self._routines_started = True
                await asyncio.to_thread(self._routines.tick)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                print(f"[Routines] Scheduler tick failed: {type(exc).__name__}: {exc}")
            await asyncio.sleep(5)

    async def presence(self) -> None:
        """Poll OS presence and deliver queued notifications when the user returns."""
        poll_count = 0
        last_locked = None
        while True:
            try:
                settings = await asyncio.to_thread(get_presence_settings)
                self._presence.apply(settings)
                if not settings.get("enabled", True):
                    await asyncio.sleep(5)
                    continue

                idle = await asyncio.to_thread(os_idle_seconds)
                locked = last_locked
                if poll_count % 3 == 0:
                    locked = await asyncio.to_thread(screen_locked)
                    last_locked = locked

                change = self._presence.poll(idle, locked)
                if change:
                    event, away_seconds = change
                    if event == "away":
                        reason = self._presence.reason or "unknown"
                        message = f"User away ({reason})."
                    else:
                        message = f"User returned after {away_seconds / 60:.1f} min."
                    print(f"[Presence] {message}")
                    try:
                        self._host.ui.write_log(f"SYS: Presence — {message}")
                    except Exception:
                        pass
                if change and change[0] == "back":
                    try:
                        await self._deliver_held(returned=True)
                    except Exception as exc:
                        print(f"[Presence] Could not deliver return summary: {exc}")
                # Deliver queued items even if the return transition happened
                # while the UI was locked or Presence was disabled/re-enabled.
                if (
                    not self._presence.away
                    and self._presence.inbox_size()
                    and self._host.session
                    and self._host.awake
                    and not self._host.ui.auth_locked
                ):
                    try:
                        await self._deliver_held(returned=False)
                    except Exception as exc:
                        print(
                            f"[Presence] Could not deliver queued notifications: {exc}"
                        )
                poll_count += 1
                await asyncio.sleep(2)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                print(f"[Presence] Poll failed: {type(exc).__name__}: {exc}")
                await asyncio.sleep(5)

    async def _deliver_held(self, *, returned: bool = False) -> None:
        """Deliver held notifications as one bounded, non-tool summary."""
        if not self._host.session or self._host.ui.auth_locked:
            return
        settings = await asyncio.to_thread(get_presence_settings)
        items = self._presence.take_inbox()
        if not returned and not items:
            return
        prompt = build_return_prompt(items, greet=settings.get("greet", True))
        if prompt is None:
            return
        try:
            await self._host.session.send_client_content(
                turns={"role": "user", "parts": [{"text": prompt}]},
                turn_complete=True,
            )
        except Exception:
            for item in items:
                self._presence.hold(
                    item.get("kind", "notification"),
                    item.get("text", ""),
                    item.get("label", ""),
                )
            raise

    async def system(self) -> None:
        """Background task: voice alerts when metrics exceed thresholds."""
        while True:
            await asyncio.sleep(10)
            alert = await asyncio.to_thread(self._system.check)
            if (
                not alert
                or not self._host.session
                or not self._host.awake
                or self._host.ui.auth_locked
            ):
                continue
            # Don't interrupt an active conversation
            if (
                self._host.speaking
                or (time.monotonic() - self._host.last_user_speech) < 10
            ):
                continue
            if self._presence.hold_if_away("system_monitor", alert):
                continue
            try:
                await self._host.session.send_client_content(
                    turns={"role": "user", "parts": [{"text": alert}]},
                    turn_complete=True,
                )
            except Exception as e:
                print(f"[Monitor] ⚠️ Could not send alert: {e}")

    async def topics(self) -> None:
        """Check user-configured topics once per day; speak alerts when new headlines appear."""
        await asyncio.sleep(300)  # wait 5 min after startup before first check
        while True:
            if (
                self._host.session
                and self._host.awake
                and not self._host.ui.auth_locked
            ):
                # Don't interrupt if user spoke recently or JARVIS is mid-sentence
                recent_speech = (time.monotonic() - self._host.last_user_speech) < 30
                if not self._host.speaking and not recent_speech:
                    try:
                        alerts = await asyncio.to_thread(self._topics.check_all)
                        memory = load_memory()
                        lang_e = memory.get("identity", {}).get("language", {})
                        lang = (
                            lang_e.get("value", "")
                            if isinstance(lang_e, dict)
                            else str(lang_e)
                        ).strip() or "English"
                        for alert in alerts:
                            if self._host.ui.auth_locked:
                                break
                            if self._presence.hold_if_away("background_monitor", alert):
                                print(
                                    "[Presence] Monitor alert queued while user is away."
                                )
                                continue
                            msg = (
                                f"{alert}\n\n"
                                f"Inform the user about this development naturally in {lang}. "
                                "One brief sentence only. Do not call tools."
                            )
                            await self._host.session.send_client_content(
                                turns={"role": "user", "parts": [{"text": msg}]},
                                turn_complete=True,
                            )
                            print("[JARVIS] Monitor alert sent.")
                            await asyncio.sleep(6)
                    except Exception as e:
                        print(f"[Monitor] ⚠️ Background check error: {e}")
            await asyncio.sleep(1800)  # check every 30 minutes

    async def proactive(self) -> None:
        """
        Background task: periodically checks if the user has been silent long enough,
        then hands time + memory context to Gemini so it can decide what (if anything)
        to say proactively. No hardcoded rules — Gemini makes the call.
        """
        while True:
            await asyncio.sleep(60)  # evaluate once per minute

            if (
                not self._host.session
                or not self._host.awake
                or self._host.ui.auth_locked
            ):
                continue

            if self._host.speaking or self._presence.away:
                continue

            if not self._proactive.should_trigger(self._host.last_user_speech):
                continue

            self._proactive.mark_triggered()

            try:
                memory = await asyncio.to_thread(load_memory)
                monitors = await asyncio.to_thread(self._topics.list_monitors)
                recent_turns = self._host.recent_turns[-8:]
                prompt = self._proactive.build_prompt(
                    memory=memory,
                    monitors=monitors or None,
                    recent_turns=recent_turns or None,
                )
                if self._host.ui.auth_locked:
                    continue
                await self._host.session.send_client_content(
                    turns={"role": "user", "parts": [{"text": prompt}]},
                    turn_complete=True,
                )
                print("[JARVIS] Proactive check-in.")
            except Exception as e:
                print(f"[Proactive] ⚠️ {e}")
