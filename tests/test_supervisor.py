"""A background job may fail. The conversation may not end because of it."""

import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import main
from core import supervisor
from core.monitors import Monitors


@pytest.fixture
def waits(monkeypatch):
    """Do not really wait between attempts; remember how long it would be."""
    seen, real = [], asyncio.sleep

    async def sleep(seconds):
        seen.append(seconds)
        await real(0)

    monkeypatch.setattr(supervisor.asyncio, "sleep", sleep)
    return seen


def failing(times, then=None):
    calls = []

    async def job():
        calls.append(1)
        if len(calls) <= times:
            raise ValueError("broken monitor")
        if then:
            await then()

    job.calls = calls
    return job


def test_a_failed_job_starts_again_more_and_more_rarely(waits):
    job, report = failing(6), Mock()
    asyncio.run(supervisor.keep_running("Monitor", job, report))
    assert len(job.calls) == 7
    assert waits == [5, 15, 60, 300, 300, 300]
    report.assert_called_once()  # not one message for each attempt


def test_a_failure_after_a_good_while_counts_as_new(waits, monkeypatch):
    clock = iter([0, 1, 2, 1000, 1001])
    fake = SimpleNamespace(monotonic=lambda: next(clock))
    monkeypatch.setattr(supervisor, "time", fake)
    report = Mock()
    asyncio.run(supervisor.keep_running("Monitor", failing(2), report))
    assert waits == [5, 5]
    assert report.call_count == 2


def test_the_conversation_goes_on_when_monitors_break(waits):
    said = []

    async def talk():
        for n in range(20):
            said.append(n)
            await asyncio.sleep(0)

    async def session():
        async with asyncio.TaskGroup() as group:
            group.create_task(talk())
            group.create_task(supervisor.keep_running("A", failing(3), Mock()))
            group.create_task(supervisor.once("B", failing(1), Mock()))

    asyncio.run(session())
    assert len(said) == 20


def test_a_report_that_fails_does_not_matter(waits):
    report = Mock(side_effect=RuntimeError("window is gone"))
    asyncio.run(supervisor.keep_running("Monitor", failing(1), report))
    asyncio.run(supervisor.once("Greeting", failing(1), report))


@pytest.mark.parametrize("signal", [main._ReconnectSignal(), main._ShutdownSignal()])
def test_the_conversation_can_still_be_ended_on_purpose(waits, signal):
    """Only the direct members of the group may end it, and they still can."""
    stopped = []

    async def endless():
        try:
            await asyncio.Event().wait()
        finally:
            stopped.append(1)

    async def leave():
        await asyncio.sleep(0)
        raise signal

    async def session():
        async with asyncio.TaskGroup() as group:
            group.create_task(supervisor.keep_running("Monitor", endless, Mock()))
            group.create_task(leave())

    with pytest.raises(ExceptionGroup):
        asyncio.run(session())
    assert stopped == [1]


def test_a_real_monitor_broken_on_purpose(waits):
    """Reading the computer's state fails; before, this ended the conversation."""
    checks, report = [], Mock()

    def check():
        checks.append(1)
        raise OSError("sensor is gone")

    monitors = Monitors(
        Mock(),
        presence=Mock(),
        system=SimpleNamespace(check=check),
        topics=Mock(),
        proactive=Mock(),
        routines=Mock(),
    )

    async def session():
        async with asyncio.TaskGroup() as group:
            job = group.create_task(
                supervisor.keep_running("Computer monitoring", monitors.system, report)
            )
            while len(checks) < 3:
                await asyncio.sleep(0)
            job.cancel()
        return "still talking"

    assert asyncio.run(session()) == "still talking"
    report.assert_called_once()
