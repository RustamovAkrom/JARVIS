"""The wake word: its models, the person's own words, and the thread that listens.

The real models are not fetched here; `FakeEar` makes numbers out of the sound."""

import threading
import time

import numpy as np
import pytest

from core import wake_word
from core.wake_word import OwnWords, Problem, WakeWordDetector

STEP = wake_word.STEP


class FakeEar:
    """Each loudness is a sound of its own, and 9000 is "Hey Jarvis"."""

    def __init__(self, hey=True):
        self._hey = hey

    def clear(self):
        pass

    def hear(self, block):
        level = int(np.abs(np.asarray(block, np.int32)).max())
        likeness = np.random.default_rng(level // 100).normal(size=96)
        return likeness.astype(np.float32), 0.9 if self._hey and level == 9000 else 0.0


@pytest.fixture(autouse=True)
def own_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(wake_word, "_folder", lambda: tmp_path)
    monkeypatch.setattr(wake_word, "Ear", FakeEar)
    return tmp_path


def sound(*levels):
    return [np.full(STEP, level, np.int16) for level in levels]


QUIET = [5] * 7
WORDS = [3000, 4000, 5000, 6000]
OTHERS = [2000, 2500, 3500, 4500]


# ── the models ───────────────────────────────────────────────────────────────


def test_the_models_are_checked_before_they_are_kept(own_folder, monkeypatch):
    monkeypatch.setattr(wake_word, "_fetch", lambda name: b"something else")
    ok, message = wake_word.install_and_download(logger=lambda _: None)
    assert not ok and "damaged" in message
    assert not wake_word.is_ready() and not list(own_folder.iterdir())


def test_only_missing_models_are_fetched(own_folder, monkeypatch):
    import hashlib

    asked = []
    monkeypatch.setattr(
        wake_word, "_fetch", lambda name: asked.append(name) or name.encode()
    )
    monkeypatch.setattr(
        wake_word,
        "_MODELS",
        {n: hashlib.sha256(n.encode()).hexdigest() for n in wake_word._MODELS},
    )
    first = next(iter(wake_word._MODELS))
    (own_folder / first).write_bytes(b"here")
    assert wake_word.install_and_download(logger=lambda _: None)[0]
    assert wake_word.is_ready() and first not in asked and len(asked) == 2


def test_no_internet_is_told_and_does_not_raise(monkeypatch):
    def offline(name):
        raise OSError("no route")

    monkeypatch.setattr(wake_word, "_fetch", offline)
    ok, message = wake_word.install_and_download(logger=lambda _: None)
    assert not ok and "internet" in message


# ── words of the person ──────────────────────────────────────────────────────


def recorded():
    return wake_word.record_own_words(sound(*(QUIET + WORDS) * 3, *QUIET))


def test_own_words_are_kept_and_heard():
    recorded()
    assert OwnWords.recorded()
    assert not wake_word.trying.is_set(), "JARVIS listens again"
    heard = wake_word.try_words("own", 0.5, sound(*QUIET, *WORDS, *QUIET))
    other = wake_word.try_words("own", 0.5, sound(*QUIET, *OTHERS, *QUIET))
    assert (heard, other) == ("heard", "missed")


def test_both_hear_either():
    recorded()
    hey = sound(*QUIET, 9000, 9000, 9000, *QUIET)
    assert wake_word.try_words("both", 0.5, hey) == "heard"
    assert wake_word.try_words("own", 0.5, hey) == "missed"
    own = sound(*QUIET, *WORDS, *QUIET)
    assert wake_word.try_words("both", 0.5, own) == "heard"


@pytest.mark.parametrize(
    "levels, why",
    [
        ([0] * 30, wake_word.NO_SOUND),
        ([5] * 30, wake_word.NO_WORDS),
        ((QUIET + WORDS) * 2 + QUIET, wake_word.FEWER),
        ([*QUIET, *WORDS, *QUIET, *OTHERS, *QUIET, 8000, 7000, 8500, *QUIET], wake_word.DIFFERENT),
    ],
)
def test_a_bad_recording_is_explained_and_not_kept(levels, why):
    with pytest.raises(Problem, match=why.split(".")[0]):
        wake_word.record_own_words(sound(*levels))
    assert not OwnWords.recorded() and not wake_word.trying.is_set()


def test_a_damaged_recording_falls_back_to_hey_jarvis(own_folder):
    (own_folder / "own_words.npz").write_bytes(b"broken")
    assert OwnWords.load() is None
    hey = sound(*QUIET, 9000, *QUIET)
    assert wake_word.try_words("own", 0.5, hey) == "heard"


def test_a_higher_sensitivity_hears_more():
    own = recorded()
    assert own.limit(0.3) > own.limit(0.5) > own.limit(0.7)


def test_speech_that_is_not_the_word_is_told_from_silence():
    assert wake_word.try_words("hey", 0.5, sound(*QUIET, *WORDS, *QUIET)) == "missed"
    with pytest.raises(Problem, match="no speech"):
        wake_word.try_words("hey", 0.5, sound(*QUIET))


# ── the thread ───────────────────────────────────────────────────────────────


def test_threshold_validation():
    detector = WakeWordDetector(lambda: None)
    detector.set_threshold(0.72)
    assert detector.threshold == 0.72
    with pytest.raises(ValueError):
        detector.set_threshold(1.0)


def test_feed_keeps_fresh_frames_when_queue_full():
    detector = WakeWordDetector(lambda: None)
    detector._running = True
    for value in range(51):
        detector.feed(np.array([value], dtype=np.int16))
    assert detector._queue.qsize() == 50
    assert detector._queue.get_nowait()[0] == 1


def test_it_hears_once_whatever_the_size_of_the_blocks_and_starts_again():
    heard, calls = threading.Event(), []
    detector = WakeWordDetector(
        lambda: (calls.append(1), heard.set()), logger=lambda _: None
    )
    for turn in (1, 2):
        heard.clear()
        assert detector.start() and detector.ready
        for _ in range(4):
            detector.feed(np.full((1024, 1), 9000, np.int16))
        assert heard.wait(2)
        time.sleep(0.05)
        assert len(calls) == turn, "one call for one utterance"
        detector.stop()
        assert not detector.ready and detector._thread is None
        detector._last_detection = 0.0


def test_without_models_it_says_that_it_does_not_listen(monkeypatch):
    def missing(hey=True):
        raise FileNotFoundError("no model")

    monkeypatch.setattr(wake_word, "Ear", missing)
    detector = WakeWordDetector(lambda: None, logger=lambda _: None)
    assert not detector.start() and not detector.ready


def test_a_model_that_fails_stops_the_thread_and_tells(monkeypatch):
    class Broken(FakeEar):
        def hear(self, block):
            raise RuntimeError("broken")

    monkeypatch.setattr(wake_word, "Ear", Broken)
    told = threading.Event()
    detector = WakeWordDetector(
        lambda: None, logger=lambda _: None, notify=lambda _: told.set()
    )
    detector.start()
    detector.feed(np.zeros(STEP, np.int16))
    assert told.wait(2) and not detector.ready
