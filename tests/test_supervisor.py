"""A background job may fail. The conversation may not end because of it.

The rules are written at the top of core/supervisor.py; each has a test here.
"""

import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core import live_session
from core import supervisor
from core.monitors import Monitors
from core.presence import Presence
from core.supervisor import Step, Supervisor


@pytest.fixture
def clock(monkeypatch):
    """Time that passes only while something waits. `waits` is what was asked."""
    now = SimpleNamespace(t=0.0, waits=[])
    real = asyncio.sleep

    async def sleep(seconds):
        now.waits.append(seconds)
        now.t += seconds
        await real(0)

    monkeypatch.setattr(supervisor, "time", SimpleNamespace(monotonic=lambda: now.t))
    monkeypatch.setattr(supervisor.asyncio, "sleep", sleep)
    return now


def script(*answers):
    """A step that does this, one after another, and is then finished."""
    left = list(answers)

    async def step():
        if not left:
            return Step.FINISHED
        answer = left.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    return step


BAD = ValueError("broken")


def run(step, every=1, first=0.0, report=None):
    report = report or Mock()
    asyncio.run(Supervisor(report).repeat("Monitor", step, every, first))
    return [call.args[0] for call in report.call_args_list]


# ── trying again ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("every", "waits"),
    [
        (2, [5, 15, 60, 300, 300]),  # presence
        (5, [5, 15, 60, 300, 300]),  # routines
        (10, [10, 15, 60, 300, 300]),  # computer
        (60, [60, 60, 60, 300, 300]),  # remarks
        (1800, [1800] * 5),  # topics: no growing waits, only the usual one
    ],
)
def test_waits_grow_but_are_never_shorter_than_usual(clock, every, waits):
    run(script(*[BAD] * 5), every)
    assert clock.waits == [0, *waits]


def test_one_success_starts_the_count_again(clock):
    run(script(BAD, BAD, None, BAD, None))
    assert clock.waits == [0, 5, 15, 1, 5, 1]


def test_having_nothing_to_do_is_not_a_success(clock):
    said = run(script(BAD, Step.IDLE, BAD, None))
    assert clock.waits == [0, 5, 5, 15, 1]
    assert said == [
        "ERR: Monitor stopped working. It will be tried again.",
        "SYS: Monitor works again.",
    ]


def test_a_job_with_its_own_loop_is_restarted_too(clock):
    calls = []

    async def job():
        calls.append(1)
        if len(calls) == 3:
            clock.t += 1000  # this time it held for a good while
        if len(calls) <= 4:
            raise BAD

    asyncio.run(Supervisor(Mock()).keep_running("Phone sound", job))
    assert len(calls) == 5
    assert clock.waits == [0, 5, 15, 5, 15]


# ── what the person sees ─────────────────────────────────────────────────────


def test_many_failures_make_one_message_an_hour(clock):
    said = run(script(*[BAD] * 30))  # about two hours
    assert 7200 < clock.t < 10800
    assert len(said) == 3


def test_a_job_that_comes_and_goes_does_not_chatter(clock):
    said = run(script(*[BAD, None] * 50))
    assert len(said) == 2


def test_a_new_session_does_not_repeat_the_message(clock):
    report = Mock()
    jobs = Supervisor(report)
    for _ in range(3):
        asyncio.run(jobs.repeat("Monitor", script(BAD), 1))
        asyncio.run(jobs.once("Greeting", script(BAD)))
    assert [call.args[0] for call in report.call_args_list] == [
        "ERR: Monitor stopped working. It will be tried again.",
        "ERR: Greeting stopped working. The conversation goes on without it.",
    ]


def test_a_healthy_job_says_nothing(clock):
    assert run(script(None, Step.IDLE, None)) == []


def test_every_failure_reaches_the_console(clock, capsys):
    run(script(BAD, BAD, BAD))
    assert capsys.readouterr().out.count("Monitor failed: ValueError: broken") == 3


def test_a_report_that_fails_does_not_matter(clock):
    run(script(BAD, None), report=Mock(side_effect=RuntimeError("window is gone")))
    assert clock.waits == [0, 5, 1]


# ── ending ───────────────────────────────────────────────────────────────────


def test_a_finished_job_stays_finished(clock):
    step = Mock(side_effect=script(None))
    assert run(step) == []
    assert step.call_count == 2


@pytest.mark.parametrize("when", ["working", "waiting", "waiting to try again"])
def test_cancelling_ends_it_at_once_and_quietly(when):
    calls, report = [], Mock()

    async def step():
        calls.append(1)
        if when == "working":
            await asyncio.Event().wait()
        if when == "waiting to try again":
            raise BAD

    async def session():
        task = asyncio.create_task(Supervisor(report).repeat("Monitor", step, 30))
        while not calls:
            await asyncio.sleep(0)
        await asyncio.sleep(0)
        said = report.call_count
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 1)
        assert len(calls) == 1
        assert report.call_count == said == (when == "waiting to try again")

    asyncio.run(session())


def test_a_cancelled_answer_is_a_failure_and_not_the_end(clock):
    """A task group takes a member that ended this way for a finished one."""
    said = run(script(asyncio.CancelledError(), None))
    assert clock.waits == [0, 5, 1]
    assert len(said) == 2


@pytest.mark.parametrize("signal", [live_session.Reconnect(), live_session.Shutdown()])
def test_the_conversation_can_still_be_ended_on_purpose(clock, signal):
    """Only the direct members of the group may end it, and they still can."""
    stopped, report = [], Mock()

    async def endless():
        try:
            await asyncio.Event().wait()
        finally:
            stopped.append(1)

    async def leave():
        for _ in range(5):
            await asyncio.sleep(0)
        raise signal

    async def session():
        jobs = Supervisor(report)
        async with asyncio.TaskGroup() as group:
            group.create_task(jobs.repeat("A", endless, 1))
            group.create_task(jobs.keep_running("B", endless))
            group.create_task(leave())

    with pytest.raises(ExceptionGroup):
        asyncio.run(session())
    assert stopped == [1, 1]
    report.assert_not_called()


# ── the conversation goes on ─────────────────────────────────────────────────


def test_the_conversation_goes_on_with_every_monitor_broken(clock):
    """The real monitors, each failing at the first thing it touches."""
    broken = Mock(side_effect=OSError("gone"))
    said, report = [], Mock()
    monitors = Monitors(
        SimpleNamespace(
            session=Mock(),
            ui=SimpleNamespace(auth_locked=False),
            awake=True,
            speaking=False,
            last_user_speech=-1e9,
            recent_turns=[],
        ),
        presence=Mock(spec=Presence, apply=broken, away=False),
        system=SimpleNamespace(check=broken),
        topics=SimpleNamespace(check_all=broken, list_monitors=broken),
        proactive=Mock(should_trigger=broken),
        routines=Mock(tick=broken),
    )

    async def talk():
        while report.call_count < 5:
            said.append("word")
            await asyncio.sleep(0)
        raise live_session.Shutdown

    async def session():
        jobs = Supervisor(report)
        async with asyncio.TaskGroup() as group:
            for name, step, every, first in monitors.jobs():
                group.create_task(jobs.repeat(name, step, every, first))
            group.create_task(jobs.once("Greeting", script(BAD)))
            group.create_task(talk())

    with pytest.raises(ExceptionGroup) as ended:
        asyncio.run(asyncio.wait_for(session(), 20))
    assert ended.group_contains(live_session.Shutdown)
    assert said
