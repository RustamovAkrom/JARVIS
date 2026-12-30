"""The quick way to a decision of the screen agent: a Live session that is open
already when the question comes.

Measured with the owner's free key on 2026-12-29, the same six made-up screens:
0.95 s and 18 of 18 right, where the usual request took 1.4 to 3.9 s with the
light model and the default one was overloaded (ADR-056). The Live models have
a limit of their own, so the one for ordinary requests is saved as well.

Every question gets a session of its own, opened while the action before it is
still being done: nothing of an earlier screen is left in it. No answer means
None, and the caller asks the usual way.
"""

from __future__ import annotations

import asyncio
import json
import threading
from typing import Optional

ANSWER_S = 6.0
CONNECT_S = 6.0
MAX_FAILURES = 2  # after that the rest of the task goes the usual way


def _kind(name: str, **more) -> dict:
    return {"type": name, **more}


_TARGET = _kind(
    "OBJECT",
    properties={
        "what": _kind("STRING"),
        "x": _kind("NUMBER"),
        "y": _kind("NUMBER"),
        "id": _kind("INTEGER"),
    },
)
_TEXTS = _kind("ARRAY", items=_kind("STRING"))
ACT = {
    "name": "act",
    "description": "Your one answer to every screen: the next action.",
    "parameters": _kind(
        "OBJECT",
        properties={
            "now": _kind("STRING", description="the step you are on, at most 8 words"),
            "last_step": _kind(
                "OBJECT",
                description="Did your last action work? Leave out when there was none.",
                properties={"ok": _kind("BOOLEAN"), "why": _kind("STRING")},
            ),
            "plan": _kind(
                "ARRAY",
                items=_kind("STRING"),
                description="Only on the first look and when it changes: the steps left",
            ),
            "notes": _TEXTS,
            "reason": _kind("STRING", description="at most 10 words"),
            "action": _kind("STRING"),
            "target": _TARGET,
            "to": _TARGET,
            "text": _kind("STRING"),
            "clear": _kind("BOOLEAN"),
            "submit": _kind("BOOLEAN"),
            "keys": _kind("STRING"),
            "direction": _kind("STRING"),
            "amount": _kind("INTEGER"),
            "app": _kind("STRING"),
            "seconds": _kind("NUMBER"),
            "value": _kind("NUMBER"),
            "hold": _TEXTS,
            "board": _kind(
                "OBJECT",
                properties={
                    "what": _kind("STRING"),
                    **{
                        side: _kind("NUMBER")
                        for side in ("left", "top", "right", "bottom")
                    },
                    "columns": _kind("INTEGER"),
                    "rows": _kind("INTEGER"),
                },
            ),
            "cells": _kind("ARRAY", items=_kind("ARRAY", items=_kind("INTEGER"))),
            "answer_s": _kind("NUMBER"),
            "then": _kind(
                "ARRAY",
                items=_kind(
                    "OBJECT",
                    properties={
                        "action": _kind("STRING"),
                        "target": _TARGET,
                        "text": _kind("STRING"),
                        "value": _kind("NUMBER"),
                    },
                ),
            ),
            "finishes": _kind("BOOLEAN"),
            "risk": _kind(
                "STRING",
                description="money: pays or orders. irreversible: sends, posts, deletes "
                "for good, empties a trash, uninstalls, closes, signs out - also when "
                "the task asks for it. Everything else: safe",
            ),
            "expect": _kind("STRING"),
            "status": _kind(
                "STRING",
                description="Leave out while there is an action to do. DONE only when "
                "the whole task is already finished on this screen, with action "
                "none; or FAILED, NEED_USER",
            ),
            "evidence": _kind("STRING", description="with DONE: what proves each part"),
            "say": _kind("STRING"),
        },
        required=["now", "action", "risk"],
    ),
}


class Decider:
    """`ask` from the agent's thread; the sessions live on a loop of their own."""

    def __init__(self, instructions: str, connect=None):
        self._instructions = instructions
        self._connect = connect or _connect
        self._failures = 0
        self._next: Optional[asyncio.Task] = None
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(
            target=self._loop.run_forever, name="screen-decider", daemon=True
        )
        self._thread.start()
        self._loop.call_soon_threadsafe(self._warm)

    def ask(self, prompt: str, pictures: list) -> Optional[str]:
        if self._failures >= MAX_FAILURES or self._loop.is_closed():
            return None
        future = asyncio.run_coroutine_threadsafe(
            self._decide(prompt, pictures), self._loop
        )
        try:
            answer = future.result(CONNECT_S + ANSWER_S + 1)
        except Exception as exc:
            future.cancel()
            answer = None
            print(f"[ScreenAgent] the quick way failed ({type(exc).__name__})")
        self._failures = 0 if answer else self._failures + 1
        return answer

    def close(self) -> None:
        if self._loop.is_closed():
            return
        try:
            asyncio.run_coroutine_threadsafe(self._drop(), self._loop).result(3)
        except Exception:
            pass
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(3)
        if not self._thread.is_alive():
            self._loop.close()

    # -- on the loop ---------------------------------------------------------

    def _warm(self) -> None:
        self._next = self._loop.create_task(self._open())
        # A session that could not be opened is reported by the question.
        self._next.add_done_callback(lambda t: t.cancelled() or t.exception())

    async def _open(self):
        way = self._connect(self._instructions)
        return way, await asyncio.wait_for(way.__aenter__(), CONNECT_S)

    async def _drop(self) -> None:
        task, self._next = self._next, None
        if task is None:
            return
        if not task.done():
            task.cancel()
        try:
            way, _session = await task
            await asyncio.wait_for(way.__aexit__(None, None, None), 2)
        except (Exception, asyncio.CancelledError):
            pass

    async def _decide(self, prompt: str, pictures: list) -> Optional[str]:
        try:
            for last in (False, True):
                if self._next is None:
                    self._warm()
                try:
                    _way, session = await self._next
                    return await asyncio.wait_for(
                        _answer(session, prompt, pictures), ANSWER_S
                    )
                except asyncio.TimeoutError:
                    raise
                except Exception:
                    # It may have been closed while it waited for a person.
                    await self._drop()
                    if last:
                        raise
        finally:
            await self._replace()

    async def _replace(self) -> None:
        used, self._next = self._next, None
        if used is not None and used.done() and not used.cancelled():
            if used.exception() is None:
                way, _session = used.result()
                self._loop.create_task(_leave(way))
        self._warm()


async def _leave(way) -> None:
    try:
        await asyncio.wait_for(way.__aexit__(None, None, None), 2)
    except Exception:
        pass


async def _answer(session, prompt: str, pictures: list) -> Optional[str]:
    from google.genai import types

    parts = [
        types.Part.from_bytes(data=one, mime_type="image/jpeg") for one in pictures
    ]
    await session.send_client_content(
        turns=types.Content(role="user", parts=[*parts, types.Part(text=prompt)]),
        turn_complete=True,
    )
    async for said in session.receive():
        if said.tool_call and said.tool_call.function_calls:
            return json.dumps(dict(said.tool_call.function_calls[0].args or {}))
    return None  # it spoke instead of answering


def _connect(instructions: str):
    from google.genai import types

    from core import gemini

    config = types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        system_instruction=instructions,
        tools=[{"function_declarations": [ACT]}],
        temperature=0.0,
    )
    return gemini.client().aio.live.connect(model=gemini.LIVE_MODELS[0], config=config)
