"""Falling asleep and waking: JARVIS must never be deaf without a word."""

import asyncio
import types

import pytest

import main


class Detector:
    def __init__(self, ready=True):
        self.ready = ready

    def stop(self):
        self.ready = False


@pytest.fixture
def jarvis(monkeypatch):
    one = main.JarvisLive.__new__(main.JarvisLive)
    one.log, one.states = [], []
    one.ui = types.SimpleNamespace(
        auth_locked=False,
        muted=False,
        write_log=one.log.append,
        set_state=one.states.append,
        restore_window=lambda: None,
    )
    one._wake_enabled, one._awake = True, False
    one._wake_arming = one._came_up = one._clap_launch = False
    one._wake_detector, one._wake_sleep_timeout = Detector(), 120.0
    one._last_user_speech = 0.0
    one._speaking_lock, one._is_speaking = __import__("threading").Lock(), False
    one._live = types.SimpleNamespace(open_chat_id="", chat_id="")
    one.set_speaking = lambda on: None
    monkeypatch.setattr(main, "wake_is_ready", lambda: True)
    monkeypatch.setattr(main, "save_wake_word_enabled", lambda on: None)
    one._ensure_clap_detector = lambda: True
    return one


def watch(jarvis):
    return asyncio.run(jarvis._run_sleep_watch())


def test_a_detector_that_stopped_wakes_jarvis(jarvis):
    watch(jarvis)
    assert not jarvis._awake
    jarvis._wake_detector.ready = False
    watch(jarvis)
    assert jarvis._awake


def test_changing_the_settings_does_not_wake_it(jarvis, monkeypatch):
    monkeypatch.setattr(main, "get_wake_sleep_seconds", lambda: 60)
    seen = []

    def load():
        watch(jarvis)  # it looks just while there is none
        seen.append(jarvis._awake)
        jarvis._wake_detector = Detector()
        return True

    jarvis._ensure_wake_detector = load
    jarvis._apply_wake_settings()
    watch(jarvis)
    assert seen == [False] and not jarvis._awake and not jarvis._wake_arming


def test_it_sleeps_after_the_chosen_silence_or_never(jarvis):
    jarvis._awake, jarvis._wake_sleep_timeout = True, 0.0
    watch(jarvis)
    assert jarvis._awake
    jarvis._wake_sleep_timeout = 30.0
    jarvis._last_user_speech = main.time.monotonic() - 31
    watch(jarvis)
    assert not jarvis._awake


def test_at_the_start_it_stays_awake_when_nothing_can_wake_it(jarvis, monkeypatch):
    monkeypatch.setattr(main, "wake_is_ready", lambda: False)
    monkeypatch.setattr(main, "fetch_wake_models", lambda: (False, "No internet."))
    jarvis._wake_arming = True
    jarvis._arm_wake_word()
    assert jarvis._awake and not jarvis._wake_arming
    assert "No internet." in jarvis.log[-1]


def test_at_the_start_it_fetches_what_is_missing_and_sleeps(jarvis, monkeypatch):
    monkeypatch.setattr(main, "wake_is_ready", lambda: False)
    monkeypatch.setattr(main, "fetch_wake_models", lambda: (True, ""))
    jarvis._awake = True
    jarvis._arm_wake_word()
    assert not jarvis._awake


def test_switching_on_fails_openly(jarvis):
    jarvis._wake_enabled, jarvis._awake = False, True
    jarvis._ensure_wake_detector = lambda: False
    assert jarvis._ui_wake_toggle(True) == "failed"
    assert jarvis._awake and not jarvis._wake_enabled


def test_a_new_connection_does_not_end_the_talk(jarvis, monkeypatch):
    monkeypatch.setattr(jarvis, "_arm_wake_word", lambda: None)
    for name in ("_attach_desktop_tasks_once",):
        monkeypatch.setattr(jarvis, name, lambda: (_ for _ in ()).throw(StopIteration))

    def opened():
        with pytest.raises((StopIteration, RuntimeError)):
            asyncio.run(jarvis.session_opened(None, False))

    opened()
    assert not jarvis._awake, "it starts asleep"
    jarvis.wake()
    opened()
    assert jarvis._awake
