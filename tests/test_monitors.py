"""What the background monitors may say, and when they must keep quiet."""

import asyncio
import time
from functools import partial
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core import monitors as module
from core.presence import Presence
from core.supervisor import Step


class Session:
    def __init__(self):
        self.sent = []

    async def send_client_content(self, turns, turn_complete):
        self.sent.append(turns["parts"][0]["text"])


class Fake:
    """A quiet, awake JARVIS that nobody has talked to for a while."""

    def __init__(self):
        self.session = Session()
        self.ui = SimpleNamespace(auth_locked=False, write_log=Mock())
        self.presence = SimpleNamespace(
            away=False,
            reason="idle",
            apply=Mock(),
            poll=Mock(return_value=None),
            inbox=[],
            hold=Mock(),
        )
        self.presence.inbox_size = lambda: len(self.presence.inbox)
        self.presence.take_inbox = self._take
        self.system = SimpleNamespace(check=Mock(return_value="CPU is hot"))
        self.proactive = SimpleNamespace(
            should_trigger=Mock(return_value=True),
            mark_triggered=Mock(),
            build_prompt=Mock(return_value="say hello"),
        )
        self.topics = SimpleNamespace(
            check_all=lambda: ["New headline"], list_monitors=list
        )
        self.routines = SimpleNamespace(session_started=Mock(), tick=Mock())
        self.awake, self.speaking, self.last_speech = True, False, -1000.0

    def _take(self):
        items, self.presence.inbox = self.presence.inbox, []
        return items

    def build(self):
        host = SimpleNamespace(
            session=self.session,
            ui=self.ui,
            awake=self.awake,
            speaking=self.speaking,
            last_user_speech=time.monotonic() + self.last_speech,
            recent_turns=[],
        )
        self.presence.hold_if_away = partial(Presence.hold_if_away, self.presence)
        return module.Monitors(
            host,
            presence=self.presence,
            system=self.system,
            topics=self.topics,
            proactive=self.proactive,
            routines=self.routines,
        )


@pytest.fixture
def jarvis(monkeypatch):
    fake = Fake()
    monkeypatch.setattr(module, "load_memory", dict)
    monkeypatch.setattr(module, "get_presence_settings", lambda: {"enabled": True})
    monkeypatch.setattr(module, "os_idle_seconds", lambda: 1.0)
    monkeypatch.setattr(module, "screen_locked", lambda: False)
    monkeypatch.setattr("memory.conversations.prune", lambda: None)

    async def sleep(_seconds):
        pass

    def turn(name):
        """One step of one monitor."""
        with monkeypatch.context() as patch:
            patch.setattr(module.asyncio, "sleep", sleep)
            fake.answer = asyncio.run(getattr(fake.build(), name)())
        return fake.session.sent if fake.session else []

    fake.turn = turn
    return fake


def test_a_system_alert_is_spoken(jarvis):
    assert jarvis.turn("system") == ["CPU is hot"]


@pytest.mark.parametrize("name", ["system", "topics", "proactive"])
@pytest.mark.parametrize("why", ["asleep", "locked", "speaking"])
def test_monitors_keep_quiet(jarvis, name, why):
    jarvis.awake = why != "asleep"
    jarvis.ui.auth_locked = why == "locked"
    jarvis.speaking = why == "speaking"
    assert jarvis.turn(name) == []


@pytest.mark.parametrize("name", ["system", "topics"])
def test_monitors_do_not_cut_into_a_conversation(jarvis, name):
    jarvis.last_speech = -3.0
    assert jarvis.turn(name) == []


def test_an_alert_nobody_could_hear_is_not_used_up(jarvis):
    jarvis.awake = False
    assert jarvis.turn("system") == []
    jarvis.system.check.assert_not_called()


def test_nothing_is_sent_without_a_session(jarvis):
    jarvis.session = None
    for name in ("system", "topics", "proactive", "presence"):
        jarvis.turn(name)


@pytest.mark.parametrize(
    ("name", "kind", "text"),
    [
        ("system", "system_monitor", "CPU is hot"),
        ("topics", "background_monitor", "New headline"),
    ],
)
def test_alerts_wait_for_a_person_who_is_away(jarvis, name, kind, text):
    jarvis.presence.away = True
    assert jarvis.turn(name) == []
    jarvis.presence.hold.assert_called_once_with(kind, text, "")


def test_a_watched_topic_is_reported_without_tools(jarvis):
    (sent,) = jarvis.turn("topics")
    assert sent.startswith("New headline") and "Do not call tools" in sent


def test_a_proactive_remark_needs_a_reason_and_a_person(jarvis):
    assert jarvis.turn("proactive") == ["say hello"]
    jarvis.session.sent.clear()
    jarvis.presence.away = True
    assert jarvis.turn("proactive") == []
    jarvis.presence.away = False
    jarvis.proactive.should_trigger.return_value = False
    assert jarvis.turn("proactive") == []


def test_held_messages_are_delivered_on_return(jarvis):
    jarvis.presence.inbox = [{"kind": "system_monitor", "text": "Disk is full"}]
    jarvis.presence.poll.return_value = ("back", 600.0)
    sent = jarvis.turn("presence")
    assert len(sent) == 1 and "Disk is full" in sent[0]


def test_held_messages_survive_a_failed_delivery(jarvis):
    jarvis.presence.inbox = [
        {"kind": "system_monitor", "text": "Disk is full", "label": "x"}
    ]

    async def broken(**_):
        raise ConnectionError

    jarvis.session.send_client_content = broken
    jarvis.turn("presence")
    jarvis.presence.hold.assert_called_with("system_monitor", "Disk is full", "x")


def test_an_alert_the_session_did_not_take_is_kept(jarvis):
    """The headline is already marked as told, so losing it would be for good."""

    async def broken(**_):
        raise ConnectionError

    jarvis.session.send_client_content = broken
    jarvis.topics.check_all = lambda: ["One", "Two"]
    jarvis.turn("topics")
    jarvis.turn("system")
    kept = [call.args[:2] for call in jarvis.presence.hold.call_args_list]
    assert kept == [
        ("background_monitor", "One"),
        ("background_monitor", "Two"),
        ("system_monitor", "CPU is hot"),
    ]


def test_startup_routines_are_announced_once(jarvis):
    monitors = jarvis.build()
    for _ in range(3):
        asyncio.run(monitors.routines())
    assert jarvis.routines.tick.call_count == 3
    jarvis.routines.session_started.assert_called_once_with(awake=True)


@pytest.mark.parametrize(
    ("name", "breaks"),
    [
        ("routines", "routines.tick"),
        ("presence", "presence.apply"),
        ("presence", "presence.poll"),
        ("system", "system.check"),
        ("topics", "topics.check_all"),
        ("proactive", "proactive.should_trigger"),
        ("proactive", "proactive.build_prompt"),
    ],
)
def test_a_step_that_cannot_do_its_work_says_so(jarvis, name, breaks):
    """It neither hides the failure nor waits: that is the supervisor's part."""
    part, method = breaks.split(".")
    setattr(getattr(jarvis, part), method, Mock(side_effect=OSError("gone")))
    with pytest.raises(OSError, match="gone"):
        jarvis.turn(name)


def test_waiting_for_a_quiet_moment_is_not_a_success(jarvis):
    """Otherwise a broken monitor would be called healthy when nobody looks."""
    jarvis.speaking = True
    for name in ("topics", "proactive"):
        jarvis.turn(name)
        assert jarvis.answer is Step.IDLE


def test_how_often_each_monitor_runs(jarvis):
    jobs = {name: (every, first) for name, _, every, first in jarvis.build().jobs()}
    assert jobs == {
        "Routines": (5, 0),
        "Presence detection": (2, 0),
        "Computer monitoring": (10, 10),
        "Watched topics": (1800, 300),
        "Proactive remarks": (60, 60),
    }
