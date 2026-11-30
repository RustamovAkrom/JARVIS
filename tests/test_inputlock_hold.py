"""Tests for the shared input lock API."""

from core import inputlock


def setup_function():
    inputlock._reset_for_tests()


def teardown_function():
    inputlock._reset_for_tests()


def test_hold_returns_true_when_lock_is_acquired():
    assert inputlock.hold("test-owner", fallback=False) is True
    assert inputlock.held()
    assert inputlock.holds("test-owner")


def test_hold_accepts_screen_action_tone_and_stores_it():
    assert (
        inputlock.hold(
            "computer-screen-action",
            title="SCREEN ACTION",
            line="Microphone input is paused while JARVIS controls the screen.",
            fallback=False,
            tone="busy",
        )
        is True
    )

    state = inputlock._state()
    assert state is not None
    assert state["tone"] == "busy"


def test_hold_accepts_supported_tone():
    assert inputlock.hold("screen", tone="busy") is True
    assert inputlock._state()["tone"] == "busy"


def test_release_clears_successfully_acquired_hold():
    assert inputlock.hold("test-owner") is True
    assert inputlock.release("test-owner") is True
    assert not inputlock.held()
