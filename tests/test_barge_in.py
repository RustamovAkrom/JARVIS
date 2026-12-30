"""Speaking over JARVIS: his own echo is not a person, a person is heard."""

import asyncio
import threading
from types import SimpleNamespace

import numpy as np
import pytest

from core import barge_in
from core.barge_in import BLOCK, RATE, Listener, TalkingOver


def babble(seconds, seed, level=2500):
    """Sound with the bands and the rhythm of speech, never twice the same."""
    rng = np.random.default_rng(seed)
    count = int(seconds * RATE)
    spectrum = np.fft.rfft(rng.standard_normal(count))
    at = np.fft.rfftfreq(count, 1 / RATE)
    spectrum *= np.exp(-(((at - 700) / 900) ** 2))
    sound = np.fft.irfft(spectrum, count)
    loud = np.repeat(rng.uniform(0.2, 1, count // 1600 + 1), 1600)[:count]
    sound *= loud
    return sound / np.sqrt(np.mean(sound**2)) * level


class Loudness:
    """Stands in for the voice detector: every sound is a voice to it."""

    def clear(self):
        pass

    def __call__(self, block):
        return 1.0 if np.sqrt(np.mean(np.square(block))) > 60 else 0.0


def room(listener, echo=0.6, person=(), seconds=9.0, late=0.15):
    """JARVIS speaks for `seconds`; what the listener said, and when."""
    rng = np.random.default_rng(1)
    count = int((seconds + 1) * RATE)
    spoken = babble(seconds, 2)
    walls = rng.standard_normal(1600) * np.exp(-np.arange(1600) / 260) * 0.08
    walls[0] = 1
    mic = rng.standard_normal(count) * 20
    heard = np.convolve(spoken, walls)[: count - int(late * RATE)] * echo
    mic[int(late * RATE) :][: len(heard)] += heard
    for start, sound in person:
        mic[int(start * RATE) :][: len(sound)] += sound
    said, held, played, shift = [], False, 0, 0
    for at in range(0, count - BLOCK, BLOCK):
        if not held and played < len(spoken):
            listener.play(spoken[played : played + BLOCK].astype(np.int16), RATE)
            played += BLOCK
        answer = listener.hear(np.clip(mic[at : at + BLOCK], -32768, 32767))
        if answer:
            said.append((answer, round(at / RATE, 1)))
            held = answer == "hold"
            if answer == "hold":  # in the room it falls silent as well
                quiet = at + int(late * RATE) + BLOCK
                mic[quiet:] = rng.standard_normal(count - quiet) * 20
                for start, sound in person:
                    left = np.zeros(count)
                    left[int(start * RATE) :][: len(sound)] = sound
                    mic[quiet:] += left[quiet:]
            if answer == "cut":
                break
    return said


@pytest.mark.parametrize("echo", [0.0, 0.3, 1.0, 1.5])
def test_his_own_voice_does_not_stop_him(echo):
    assert room(Listener(Loudness()), echo) == []


@pytest.mark.parametrize("echo", [0.0, 0.3, 1.0])
def test_a_person_stops_him_within_half_a_second(echo):
    said = room(Listener(Loudness()), echo, [(6.0, babble(2, 5, 3000))])
    assert [answer for answer, _at in said] == ["hold", "cut"]
    assert 6.0 <= said[0][1] <= said[1][1] <= 6.6


def test_one_short_word_is_enough():
    said = room(Listener(Loudness()), 0.3, [(6.0, babble(0.3, 5, 3000))])
    assert [answer for answer, _at in said] == ["hold", "cut"]


def test_a_click_is_not():
    assert room(Listener(Loudness()), 0.3, [(6.0, babble(0.05, 5, 5000))]) == []


def test_the_first_words_are_handed_on_without_the_time_before():
    listener = Listener(Loudness())
    words = babble(2, 5, 3000)
    room(listener, 0.0, [(6.0, words)])
    before = np.frombuffer(listener.before(), np.int16)
    assert 0.4 * RATE <= len(before) <= 1.0 * RATE
    start = np.correlate(before.astype(float), words[:1600], "valid").argmax()
    assert start <= 0.3 * RATE  # they are there from the first one


def test_the_detector_that_is_shipped_takes_silence_for_silence():
    pytest.importorskip("onnxruntime")
    detector = barge_in.VoiceDetector()
    assert detector(np.zeros(BLOCK)) < 0.3


def test_it_runs_beside_the_microphone_and_survives_an_error():
    heard, done = [], threading.Event()

    class Ears:
        deciding = False

        def hear(self, block):
            if len(heard) == 0:
                heard.append("broken")
                raise ValueError
            return "cut"

        def before(self):
            return b"words"

    def told(*what):
        heard.append(what)
        done.set()

    over = TalkingOver(told, Ears)
    over.feed(np.zeros((4, 1), np.int16))
    over.feed(np.zeros((4, 1), np.int16))
    assert done.wait(5)
    over.close()
    assert heard[:2] == ["broken", ("cut", b"words")]


# ── in the voice session ─────────────────────────────────────────────────────


@pytest.fixture
def live(monkeypatch):
    import main

    monkeypatch.setattr(main, "get_talk_over", lambda: True)
    live = object.__new__(main.JarvisLive)
    live.ui = SimpleNamespace(auth_locked=False, muted=False)
    live._phone_active = live._ptt_enabled = live._ptt_held = False
    live._is_speaking, live._speaking_lock = True, threading.Lock()
    live._voice_hold, live.cuts = False, 0
    return live


def test_who_may_be_heard_over_him(live, monkeypatch):
    import main

    assert live._may_talk_over()
    for where, name in ((live.ui, "muted"), (live.ui, "auth_locked"), (live, "_phone_active")):
        setattr(where, name, True)
        assert not live._may_talk_over()
        setattr(where, name, False)
    live._ptt_enabled = True
    assert not live._may_talk_over()
    live._ptt_held = True
    assert live._may_talk_over()
    monkeypatch.setattr(main, "get_talk_over", lambda: False)
    assert not live._may_talk_over()
    live._is_speaking = False  # an answer right after his last word always counts
    assert live._may_talk_over()


def test_the_sound_waits_while_a_voice_is_judged(live):
    async def go(ends_with_cut):
        live._voice_hold = True
        waiting = asyncio.create_task(live._still_wanted(live.cuts))
        await asyncio.sleep(0.03)
        assert not waiting.done()
        if ends_with_cut:
            live.cuts += 1
        else:
            live._voice_hold = False
        return await waiting

    assert asyncio.run(go(False)) is True
    assert asyncio.run(go(True)) is False


def test_a_pause_that_is_never_judged_does_not_hold_the_next_sounds(live, monkeypatch):
    import main

    now = [0.0]
    monkeypatch.setattr(main.time, "monotonic", lambda: now.__setitem__(0, now[0] + 1) or now[0])
    live._voice_hold = True
    assert asyncio.run(live._still_wanted(0)) is True
    assert live._voice_hold is False


@pytest.mark.parametrize("before_the_end", [0.2, 0.0, -0.1])
def test_an_answer_into_his_last_word_is_not_lost(before_the_end):
    listener = Listener(Loudness())
    said = room(listener, 0.0, [(6.0 - before_the_end, babble(0.8, 5, 3000))], seconds=6.0)
    assert "cut" in [answer for answer, _at in said]


def test_from_the_microphone_to_the_model(monkeypatch):
    """The real microphone and speaker code, with devices that only take notes."""
    import main
    from tests.test_live_session import Ui

    class Over:
        def __init__(self, told):
            self.told, self.heard, self.played, self.deciding = told, 0, 0, False

        def feed(self, _pcm):
            self.heard += 1

        def play(self, pcm, _rate):
            self.played += len(pcm)

    class Speaker:
        latency = 0.05
        written = 0

        def __init__(self, **_):
            pass

        def start(self):
            pass

        stop = close = start

        def write(self, pcm):
            Speaker.written += len(pcm)

    class Mic:
        def __init__(self, callback, **_):
            Mic.callback = staticmethod(callback)

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

    monkeypatch.setattr(main, "TalkingOver", Over)
    monkeypatch.setattr(main, "get_talk_over", lambda: True)
    # Without PortAudio the real library cannot even be loaded, and loading the
    # plugins anew would leave other tests with an old copy of them.
    devices = SimpleNamespace(RawOutputStream=Speaker, InputStream=Mic)
    monkeypatch.setattr(main, "sd", devices)
    monkeypatch.setattr(main, "get_plugins_subsystem_enabled", lambda: False)
    monkeypatch.setattr(main.audio_devices, "resolve", lambda *_: None)
    monkeypatch.setattr("core.situation._sources", {})
    core = main.JarvisLive(Ui())
    core.ui.muted = core.ui.auth_locked = False
    core._wake_enabled = core._ptt_enabled = False
    block = np.full((1024, 1), 500, np.int16)

    async def until(done):
        for _ in range(300):
            if done():
                return
            await asyncio.sleep(0.01)
        raise AssertionError("it did not happen")

    async def go():
        core.audio_in_queue, core.out_queue = asyncio.Queue(), asyncio.Queue(200)
        core._turn_done_event = asyncio.Event()
        jobs = [asyncio.create_task(core._listen_audio()), asyncio.create_task(core._play_audio())]
        await until(lambda: hasattr(Mic, "callback") and core._over)
        over = core._over

        def speak():  # the microphone, in a thread as it is in life
            return asyncio.to_thread(Mic.callback, block, 1024, None, None)

        await speak()
        await until(lambda: core.out_queue.qsize() == 1)

        core.audio_in_queue.put_nowait(b"\1\0" * 4800)
        await until(lambda: Speaker.written == 9600)
        assert core.speaking and over.played == 4800
        await speak()
        await asyncio.sleep(0.03)
        assert core.out_queue.qsize() == 1, "his own voice does not reach the model"

        over.told("hold", b"")
        await until(lambda: core._voice_hold)
        core.audio_in_queue.put_nowait(b"\1\0" * 4800)
        await asyncio.sleep(0.1)
        assert Speaker.written == 9600, "he waits"
        over.told("resume", b"")
        await until(lambda: Speaker.written == 19200)

        over.told("hold", b"")
        await until(lambda: core._voice_hold)
        core.audio_in_queue.put_nowait(b"\1\0" * 4800)
        await asyncio.sleep(0.05)
        over.told("cut", b"words")
        await until(lambda: core.out_queue.qsize() == 2)
        await asyncio.sleep(0.15)
        assert Speaker.written == 19200 and not core.speaking
        core.out_queue.get_nowait()
        assert core.out_queue.get_nowait()["data"] == b"words"
        await speak()
        await until(lambda: core.out_queue.qsize() == 1)

        over.told("cut", b"late")  # nothing to talk over any more
        await asyncio.sleep(0.03)
        assert core.out_queue.qsize() == 1
        for job in jobs:
            job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)

    asyncio.run(go())


def test_a_piece_of_a_single_sample_does_no_harm():
    listener = Listener(Loudness())
    listener.play(np.ones(1, np.int16), 24000)
    listener.play(np.ones(4800, np.int16), 24000)
    assert listener.playback._end == 3200


def test_a_failure_of_the_listener_does_not_reach_the_playback():
    def broken(*_):
        raise ValueError

    over = TalkingOver(lambda *_: None, lambda: SimpleNamespace(play=broken))
    over.play(b"", 24000)
    over.close()


def test_it_is_off_until_it_is_switched_on(monkeypatch):
    from memory import config_manager

    kept = {}
    monkeypatch.setattr(config_manager, "load_api_keys", lambda: kept)
    assert config_manager.get_talk_over() is False
    kept["talk_over"] = True
    assert config_manager.get_talk_over() is True
