"""A microphone switched off in the system is named instead of ignored."""

import asyncio
from types import SimpleNamespace

import numpy as np
import pytest

import main
from core import audio_devices, mic_check
from memory.translations import translate


def test_a_muted_microphone_is_reported_once():
    watch = mic_check.MicWatch(0)
    watch.heard(1, 4)
    assert not watch.should_ask_system(4)
    assert watch.should_ask_system(5)
    assert not watch.should_ask_system(5.1), "the system is asked once"
    watch.system_says(True)
    assert watch.message(5.2) == mic_check.MUTED
    assert watch.message(100) is None


def test_silence_alone_needs_longer():
    for answer in (False, None):
        watch = mic_check.MicWatch(0)
        assert watch.should_ask_system(5)
        watch.system_says(answer)
        assert watch.message(29) is None
        assert watch.message(30) == mic_check.SILENT


def test_sound_clears_the_old_answer():
    watch = mic_check.MicWatch(0)
    watch.should_ask_system(5)
    watch.system_says(True)
    assert watch.message(5)
    watch.heard(40, 6)  # switched on
    assert watch.message(7) is None
    assert not watch.should_ask_system(10)
    assert watch.should_ask_system(11), "a second time is noticed too"

    watch.heard(40, 12)
    watch.system_says(True)  # an answer to the question asked before the sound
    assert watch.message(13) is None


def test_time_without_listening_is_not_silence():
    watch = mic_check.MicWatch(0)
    watch.pause(100)
    assert not watch.should_ask_system(104)


def test_peak():
    assert main._pcm_peak(np.zeros((160, 1), dtype=np.int16)) == 0
    assert main._pcm_peak(np.array([[-32768], [5]], dtype=np.int16)) == 32768
    assert main._pcm_peak(None) > mic_check.DEAD_PEAK
    assert main._pcm_peak(np.zeros((0, 1), dtype=np.int16)) > mic_check.DEAD_PEAK


@pytest.mark.parametrize("muted_in_jarvis", [False, True])
def test_the_running_assistant_says_it(monkeypatch, muted_in_jarvis):
    asked, lines = [], []
    monkeypatch.setattr(mic_check, "MUTED_AFTER", 0.2)
    monkeypatch.setattr(
        mic_check, "system_muted", lambda name: asked.append(name) or True
    )
    monkeypatch.setattr(main.i18n, "current", lambda: "ru")
    core = SimpleNamespace(
        ui=SimpleNamespace(muted=muted_in_jarvis, write_log=lines.append)
    )

    async def run():
        watch = mic_check.MicWatch(main.time.monotonic())
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(
                main.JarvisLive._watch_microphone(core, watch, "Headset"), 1
            )

    asyncio.run(run())
    if muted_in_jarvis:
        assert not asked and not lines
    else:
        assert asked == ["Headset"]
        assert lines == ["SYS: " + translate(mic_check.MUTED, "ru")]


@pytest.mark.parametrize("text", [mic_check.MUTED, mic_check.SILENT])
def test_messages_are_translated(text):
    for language in ("ru", "uz"):
        assert translate(text, language) not in (text, "")
        assert "??" not in translate(text, language)


def test_other_systems_do_not_guess(monkeypatch):
    monkeypatch.setattr(audio_devices, "_platform_is", lambda: "Linux")
    assert audio_devices.input_muted("Any") is None
