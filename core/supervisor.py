"""Keeping a background job from ending the conversation.

The conversation runs in one task group, and a task group ends when any member
fails. Only what the conversation cannot do without belongs there directly.
Everything else goes through here.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable

# Waits before each new attempt. The last one repeats.
DELAYS = (5.0, 15.0, 60.0, 300.0)

Report = Callable[[str], None]


async def keep_running(name: str, job: Callable[[], Awaitable], report: Report) -> None:
    """Run `job` and start it again after a failure, more and more rarely.

    The person is told about the first failure in a row, not about each. A job
    that returns is finished and stays finished.
    """
    failures = 0
    while True:
        started = time.monotonic()
        try:
            await job()
            return
        except Exception as error:  # noqa: BLE001 - any failure, that is the point
            if time.monotonic() - started > DELAYS[-1]:
                failures = 0  # it worked for a while, so this is a new problem
            _tell(report, name, error, "It will be tried again.", quiet=failures > 0)
        await asyncio.sleep(DELAYS[min(failures, len(DELAYS) - 1)])
        failures += 1


async def once(name: str, job: Callable[[], Awaitable], report: Report) -> None:
    """Run `job` once. A failure is reported and goes no further."""
    try:
        await job()
    except Exception as error:  # noqa: BLE001
        _tell(report, name, error, "The conversation goes on without it.")


def _tell(
    report: Report, name: str, error: Exception, what: str, quiet: bool = False
) -> None:
    print(f"[Background] {name} failed: {type(error).__name__}: {error}")
    if quiet:
        return
    try:
        report(f"ERR: {name} stopped working. {what}")
    except Exception as problem:  # noqa: BLE001 - the window may be closing
        print(f"[Background] could not report it: {type(problem).__name__}")
