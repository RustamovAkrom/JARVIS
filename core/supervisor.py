"""Keeping background work from ending the conversation.

The conversation runs in one task group, and a task group ends when any member
fails. Only what the conversation cannot do without belongs there directly.
Everything else goes through here, and this file alone decides what a failure
means.

HANDLED WHERE IT HAPPENS
    Only what has a real answer on the spot, and always narrowly: a message the
    session did not take is kept for later, one routine or one topic of several
    does not stop the others, a line that cannot be written to the window is
    dropped. Such code never sleeps and tries again by itself.

COMES HERE
    Every other failure. A periodic job is written as one step; a step that
    raises has failed as a whole.

WHEN IT IS TRIED AGAIN
    After 5, 15, 60 and then every 300 seconds, but never sooner than the step's
    normal interval. So the waits grow only for jobs that run more often than
    every five minutes; a job that runs every half hour is simply tried again in
    half an hour. One success starts the count from zero.

WHAT THE PERSON SEES
    One line when a job fails and one when it works again. The same job is not
    mentioned twice within an hour, also when the session has been opened anew
    in between. Every failure is printed to the console.

CANCELLING
    Ending the session cancels the job at once: no retry, no message. A thread
    that is already working finishes on its own and its result is dropped.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable
from enum import Enum

# Waits after the first, second... failure in a row. The last one repeats.
DELAYS = (5.0, 15.0, 60.0, 300.0)
NOTICE_GAP = 3600.0


class Step(Enum):
    """What a step may answer. Anything else, also None, means it worked."""

    IDLE = "there was nothing to do, which says nothing about its health"
    FINISHED = "do not call it again"


Work = Callable[[], Awaitable]


class Supervisor:
    """Made once for the program, so that it remembers what it has reported."""

    def __init__(self, report: Callable[[str], None]) -> None:
        self._report = report
        self._told: dict[str, float] = {}
        self._broken: set[str] = set()  # told about, and not working since

    async def repeat(
        self, name: str, step: Work, every: float, first: float = 0.0
    ) -> None:
        """Do `step` every so many seconds, beginning after `first`."""
        failures = 0
        await asyncio.sleep(first)
        while True:
            started = time.monotonic()
            error, answer = await _attempt(step)
            if error is not None:
                if time.monotonic() - started > DELAYS[-1]:
                    failures = 0  # it worked for a while, so this is a new problem
                failures += 1
                self._failed(name, error, "It will be tried again.")
            elif answer is Step.FINISHED:
                return
            elif answer is not Step.IDLE:
                failures = 0
                self._works(name)
            wait = DELAYS[min(failures, len(DELAYS)) - 1] if failures else 0.0
            await asyncio.sleep(max(every, wait))

    async def keep_running(self, name: str, job: Work) -> None:
        """For a job with a loop of its own. When it returns, it is finished."""

        async def run() -> Step:
            await job()
            return Step.FINISHED

        await self.repeat(name, run, every=0.0)

    async def once(self, name: str, job: Work) -> None:
        """One attempt. A failure is reported and goes no further."""
        error, _ = await _attempt(job)
        if error is not None:
            self._failed(name, error, "The conversation goes on without it.")

    def _failed(self, name: str, error: BaseException, what: str) -> None:
        print(f"[Background] {name} failed: {type(error).__name__}: {error}")
        now, told = time.monotonic(), self._told.get(name)
        if told is None or now - told >= NOTICE_GAP:
            self._told[name] = now
            self._broken.add(name)
            self._say(f"ERR: {name} stopped working. {what}")

    def _works(self, name: str) -> None:
        if name in self._broken:
            self._broken.discard(name)
            self._say(f"SYS: {name} works again.")

    def _say(self, text: str) -> None:
        try:
            self._report(text)
        except Exception as problem:  # noqa: BLE001 - the window may be closing
            print(f"[Background] could not report it: {type(problem).__name__}")


async def _attempt(work: Work) -> tuple[BaseException | None, object]:
    try:
        return None, await work()
    except asyncio.CancelledError as error:
        task = asyncio.current_task()
        if task is None or task.cancelling():
            raise
        # Nobody cancelled this job: something it waited for was cancelled. The
        # task group would take it for a normal end and the job would be gone.
        return error, None
    except Exception as error:  # noqa: BLE001 - any failure, that is the point
        return error, None
