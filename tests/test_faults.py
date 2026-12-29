"""Whatever fails, the person is told which part it is and what to do."""

import asyncio
import errno
import logging

import httpx
import pytest

from core import faults
from core.i18n import t
from memory import translations
from providers import registry
from providers.engine_pipeline import PipelineEngine

KEY = "AIza" + "x" * 35


def status(code):
    request = httpx.Request("GET", "http://127.0.0.1")
    answer = httpx.Response(code, request=request)
    return httpx.HTTPStatusError("no", request=request, response=answer)


@pytest.mark.parametrize(
    ("part", "exc", "local", "kind"),
    [
        ("llm", httpx.ConnectError("refused"), True, "off"),
        ("llm", httpx.ConnectError("refused"), False, "unreachable"),
        ("stt", httpx.ConnectError("no network"), True, "download"),
        ("tts", httpx.ConnectError("no network"), False, "unreachable"),
        ("llm", httpx.ReadTimeout("late"), True, "slow"),
        ("llm", RuntimeError("401 no"), False, "key"),
        ("llm", status(403), False, "key"),
        ("llm", RuntimeError("402 pay"), False, "credit"),
        ("llm", RuntimeError("429 quota, see billing"), False, "credit"),
        ("llm", RuntimeError("429 slow down"), False, "busy"),
        ("llm", RuntimeError("503 overloaded"), False, "broken"),
        ("llm", RuntimeError("404 not found"), True, "no_model"),
        ("llm", RuntimeError("500 requires more system memory"), True, "memory"),
        ("stt", ModuleNotFoundError("faster_whisper"), True, "not_installed"),
        ("tts", OSError(errno.ENOSPC, "full"), True, "disk"),
        ("llm", faults.Missing("Model"), True, "not_chosen"),
        ("tts", ValueError("?"), True, "unknown"),
    ],
)
def test_the_trouble_is_known(part, exc, local, kind):
    assert faults.kind_of(exc, part=part, local=local) == kind


@pytest.mark.parametrize("language", ["ru", "uz"])
def test_every_explanation_is_translated(language):
    known = translations._TRANSLATIONS[language]
    for wrong, help in faults._SAID.values():
        for text in (wrong, help):
            assert known.get(text) and known[text] != text


def test_it_is_told_in_the_language_of_the_interface(monkeypatch):
    monkeypatch.setattr("memory.config_manager.get_ui_language", lambda: "uz")
    told = faults.explain("stt", httpx.ConnectError("x"), name="Whisper", local=True)
    assert told.text.startswith("Nutqni tanish (Whisper): ")
    assert "internetga ulaning" in told.text


def test_the_log_names_only_what_jarvis_knows_itself(caplog):
    with caplog.at_level("ERROR", logger="jarvis.faults"):
        faults.note("llm", OSError("x"), name="Ollama", model="qwen3.5:4b")
        faults.note("llm", OSError("x"), name="my.host", model="typed-by-mistake")
        faults.note("tts", OSError("x"), name="piper")
    assert "service=Ollama model=qwen3.5:4b" in caplog.text
    assert "service=(own) model=(own)" in caplog.text
    assert "service=piper model=- " in caplog.text
    assert "my.host" not in caplog.text and "by-mistake" not in caplog.text


def test_a_key_is_neither_told_nor_logged(caplog):
    logger = logging.getLogger("jarvis")
    before, logger.propagate = logger.propagate, True
    try:
        exc = RuntimeError(f"wrong: {KEY}")
        faults.note("llm", exc)
        assert KEY not in faults.explain("llm", exc).text + caplog.text
        assert "part=llm" in caplog.text
    finally:
        logger.propagate = before


# ── in a conversation ────────────────────────────────────────────────────────


class Model:
    caps = {"tools": False}
    model = "m"

    async def chat(self, messages, tools=None, **_):
        yield {"text": "Hello."}


class Voice:
    def __init__(self):
        self.said = []

    async def speak(self, text):
        self.said.append(text)
        yield b"\0\0"


class Deaf:
    async def transcribe(self, *_):
        raise httpx.ConnectError("no network")


def answers(engine, turn):
    said = []

    async def run():
        await turn(engine)
        await engine.close()
        async for event in engine.receive():
            content = event.server_content
            if content and content.output_transcription:
                said.append(content.output_transcription.text)

    asyncio.run(asyncio.wait_for(run(), 20))
    return said


def test_ears_that_fail_are_not_met_with_silence():
    voice, log = Voice(), []
    engine = PipelineEngine(Model(), Deaf(), voice, log=log.append)

    async def speak_twice(engine):
        for _ in range(2):
            await engine.send_realtime_input(audio={"data": b"\0" * 32000})
            await engine.flush_microphone()

    answers(engine, speak_twice)
    assert len(voice.said) == 1 and "Speech recognition" in voice.said[0]
    assert len(log) == 1 and log[0].startswith("ERR: "), "noise does not repeat it"


@pytest.mark.parametrize(
    ("found", "told"), [(["m:latest"], 0), (["m"], 0), (["other"], 1), ([], 0)]
)
def test_a_missing_model_is_noticed_before_the_first_question(found, told):
    class Local(Model):
        here, title = True, "Ollama"

        def models(self):
            return found

    log = []
    asyncio.run(PipelineEngine(Local(), log=log.append).warmup())
    assert len(log) == told
    assert not told or ("“m”" in log[0] and "Ollama" in log[0])


def test_a_service_without_a_list_is_no_fault():
    class NoList(Model):
        def models(self):
            raise status(404)

    log = []
    asyncio.run(PipelineEngine(NoList(), log=log.append).warmup())
    assert not log


# ── any combination ──────────────────────────────────────────────────────────


def test_parts_carry_their_name_and_place():
    here = registry.build("openai_compat", {"catalog": "ollama", "model": "a"})
    away = registry.build(
        "openai_compat", {"base_url": "https://api.groq.com/openai/v1", "model": "b"}
    )
    assert (here.title, here.here) == ("Ollama", True)
    assert (away.title, away.here) == ("Groq", False)


@pytest.fixture
def chosen(monkeypatch):
    """The online combination, with a Gemini key that must not be a way out."""
    from core.engine_choice import EngineChoice

    def make(stt, environment="online"):
        config = "memory.config_manager."
        pipeline = {"stt": stt, "tts": "system_tts"}
        monkeypatch.setattr(config + "get_pipeline", lambda *_: pipeline)
        monkeypatch.setattr(
            config + "get_provider_config",
            lambda pid, *_: {"catalog": "local" if pid == "whisper" else ""},
        )
        monkeypatch.setattr(config + "get_provider_environment", lambda: environment)
        monkeypatch.setattr(config + "get_gemini_key", lambda: "dummy")
        choice = EngineChoice(log.append)
        monkeypatch.setattr(choice, "mode", lambda: "pipeline")
        return choice

    log = []
    make.log = log
    return make


def test_a_microphone_heard_here_is_never_streamed_away(chosen):
    choice = chosen("whisper")
    with pytest.raises(RuntimeError):
        choice.resolve()
    assert t("Nothing was sent to the cloud instead.") in choice.setup_error


def test_without_own_ears_gemini_steps_in_and_says_so(chosen):
    choice = chosen("")
    assert choice.resolve() is None and not choice.setup_error
    assert "Gemini Live" in chosen.log[0]
