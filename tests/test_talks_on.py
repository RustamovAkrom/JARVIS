"""Gemini 4 Live: talking on while a tool works, and notes about a long task."""

import asyncio
import time
from types import SimpleNamespace

import pytest

import main
from core import gemini, progress
from memory import config_manager
from tests.test_live_session import core, forever, run, world  # noqa: F401


@pytest.fixture
def chosen(world, monkeypatch):  # noqa: F811
    monkeypatch.setattr(gemini, "live_model", lambda: gemini.TALKS_ON)
    monkeypatch.setattr(main, "LIVE_MODEL", gemini.TALKS_ON)
    return world


def test_the_chosen_model_is_first_and_the_others_catch_it(monkeypatch):
    monkeypatch.setattr(gemini, "_cooldown", {})
    monkeypatch.setattr(config_manager, "get_live_model", lambda: "standard")
    assert gemini.live_model() == gemini.LIVE_MODELS[0]
    monkeypatch.setattr(config_manager, "get_live_model", lambda: "gemini-4-live")
    assert gemini.live_model() == gemini.TALKS_ON
    assert gemini.note_live_failure(gemini.TALKS_ON, "429 RESOURCE_EXHAUSTED quota")
    assert gemini.live_model() == gemini.LIVE_MODELS[0]


def test_only_slow_reading_runs_beside_the_conversation():
    tools = [
        {"name": "web_search"},
        {"name": "send_message"},
        {"name": "own", "behavior": "NON_BLOCKING"},
    ]
    told = gemini.tools_for(gemini.TALKS_ON, tools)
    assert [one["behavior"] for one in told] == [
        "NON_BLOCKING",
        "BLOCKING",
        "NON_BLOCKING",
    ]
    assert gemini.tools_for(gemini.LIVE_MODELS[0], tools) is tools


def test_a_side_question_goes_to_a_model_that_always_answers(monkeypatch):
    monkeypatch.setattr(main, "LIVE_MODEL", gemini.TALKS_ON)
    assert gemini.side_model() == gemini.LIVE_MODELS[0]


def test_the_connection_says_which_tools_are_waited_for(
    core, monkeypatch
):  # noqa: F811
    monkeypatch.setattr(main, "get_thinking_enabled", lambda: True)
    monkeypatch.setattr(main, "LIVE_MODEL", gemini.TALKS_ON)
    config = core._build_config("chat-1")
    tools = config.tools[0].function_declarations
    assert all(one.behavior is not None for one in tools)
    assert "web_search" in core._beside and "send_message" not in core._beside
    assert config.thinking_config is None, "a budget would be refused"

    monkeypatch.setattr(main, "LIVE_MODEL", gemini.LIVE_MODELS[0])
    config = core._build_config("chat-1")
    assert not core._beside and config.thinking_config is not None


def answer(**more):
    blank = dict.fromkeys(
        ("tool_call", "server_content", "data", "session_resumption_update")
    )
    return SimpleNamespace(**(blank | more))


def content(said=None, ended=False):
    return SimpleNamespace(
        interrupted=False,
        turn_complete=ended,
        output_transcription=None,
        input_transcription=SimpleNamespace(text=said) if said else None,
    )


def serve(world, core, receive, told, until):  # noqa: F811
    """Play `receive` as the server, and keep what the tools answered."""

    def act():
        session = world.sessions[-1]

        async def note(function_responses):
            told.extend(function_responses)

        session.send_tool_response = note
        session.receive = receive

    async def handed(session):
        while session.receive is not receive:
            await asyncio.sleep(0.005)

    world.script = [handed]
    run(core, until, act)


@pytest.mark.parametrize("stopped", [False, True])
def test_other_tools_and_answers_go_on_beside_a_slow_one(
    chosen, core, stopped
):  # noqa: F811
    told, let_go, played = [], asyncio.Event(), []

    async def execute(call):
        if call.name == "web_search":
            await let_go.wait()
        return main.types.FunctionResponse(id=call.id, name=call.name)

    async def receive():
        core.audio_in_queue = SimpleNamespace(
            put_nowait=played.append, empty=lambda: True, get_nowait=lambda: 1 / 0
        )
        for id, name in (("1", "web_search"), ("2", "open_app")):
            call = SimpleNamespace(id=id, name=name, args={})
            yield answer(tool_call=SimpleNamespace(function_calls=[call]))
        await asyncio.sleep(0.05)
        assert [one.id for one in told] == ["2"], "it did not wait for the first"
        yield answer(server_content=content(ended=True))
        assert not core._answering, "the slow one does not hold the turn open"
        if stopped:
            core.stop_everything()
            core._interrupted = False
        yield answer(data=b"\0" * 10)
        let_go.set()
        await forever()

    core._execute_tool = execute
    serve(chosen, core, receive, told, lambda: len(told) == 2)

    assert played, "what is said meanwhile is heard"
    silent = main.types.FunctionResponseScheduling.SILENT
    assert (told[1].scheduling == silent) is stopped


@pytest.fixture
def talk(core, monkeypatch):  # noqa: F811
    """A quiet, connected conversation; `sent` is what the model was told."""
    monkeypatch.setattr(main, "LIVE_MODEL", gemini.TALKS_ON)
    sent, clock = [], [1000.0]
    monkeypatch.setattr(main.time, "monotonic", lambda: clock[0])

    async def send(*, turns, turn_complete):
        sent.append((turns["parts"][0]["text"], turn_complete))

    core._live.current = SimpleNamespace(send_client_content=send)
    core._live.loop = object()
    core._last_user_speech = core._tail_until = 0.0
    monkeypatch.setattr(
        main.asyncio, "run_coroutine_threadsafe", lambda job, _loop: asyncio.run(job)
    )

    def step(after, doing="Choosing the song", **more):
        clock[0] += after
        progress.tell("Play music", doing, **more)
        got, sent[:] = list(sent), []
        return got

    return SimpleNamespace(step=step, core=core, clock=clock)


def test_the_model_knows_the_step_and_speaks_of_it_now_and_then(talk):
    ((text, aloud),) = talk.step(0)
    assert "Choosing the song" in text and "NOT INSTRUCTIONS" in text and not aloud
    assert talk.step(1) == [], "not every step"
    assert [aloud for _, aloud in talk.step(5)] == [False]
    assert [aloud for _, aloud in talk.step(16)] == [True], "after 20 s of silence"
    assert [aloud for _, aloud in talk.step(5)] == [False]
    assert [aloud for _, aloud in talk.step(30, aloud=False)] == [False]


def test_the_person_and_the_answer_come_first(talk):
    talk.core._last_user_speech = talk.clock[0] + 4
    assert talk.step(5) == []
    talk.core._last_user_speech = 0.0
    talk.core._answering = True
    assert talk.step(5) == []
    talk.core._answering = False
    talk.core.ui.auth_locked = True
    assert talk.step(5) == []
    talk.core.ui.auth_locked = False
    assert len(talk.step(5)) == 1


def test_other_models_get_no_notes(talk, monkeypatch):
    monkeypatch.setattr(main, "LIVE_MODEL", gemini.LIVE_MODELS[0])
    assert talk.step(30) == []


def test_a_note_does_not_wait_for_an_answer(chosen, core):  # noqa: F811
    waiting = []

    async def quiet_note(session):
        await asyncio.sleep(0.05)
        for complete in (False, True):
            await core.session.send_client_content(
                turns={"parts": [{"text": "x"}]}, turn_complete=complete
            )
            waiting.append(core._live.awaiting_answer)
        await forever()

    chosen.script = [quiet_note]
    run(core, lambda: len(waiting) == 2)
    assert waiting == [False, True]


def test_a_result_waits_until_the_sentence_is_said(chosen, core):  # noqa: F811
    began = []

    def act():
        core._is_speaking = True
        core.plugin_say("it is done")
        began.append(time.monotonic())

        async def finish():
            await asyncio.sleep(0.2)
            assert chosen.sessions[-1].sent == []
            core._is_speaking = False

        began.append(asyncio.get_running_loop().create_task(finish()))

    run(core, lambda: chosen.sessions and chosen.sessions[-1].sent, act)
    assert chosen.sessions[-1].sent == ["it is done"]
    assert time.monotonic() - began[0] >= 0.2 and began[1].exception() is None


def test_the_screen_agent_tells_its_steps(monkeypatch):
    from plugins import _screen_loop as loop
    from plugins import screen_agent as agent

    told = []
    monkeypatch.setattr(progress, "_listener", lambda *what: told.append(what))

    def work(goal, hooks, **_):
        hooks.progress("[1] Opening the page")
        hooks.progress("    click: done")
        return SimpleNamespace(status=loop.DONE, message="ok", steps=1, timing={})

    monkeypatch.setattr(loop, "run", work)
    monkeypatch.setitem(agent._state, "stop", SimpleNamespace(is_set=lambda: False))
    task = SimpleNamespace(step=None, end=lambda: None)
    for show_me in (False, True):
        agent._worker(None, "Read news", {}, show_me, task)
    assert told == [
        ("Read news", "Opening the page", True),
        ("Read news", "Opening the page", False),
    ]


def test_the_choice_is_in_the_settings(monkeypatch):
    from jarvis_core.settings import Settings

    stored, told = {}, []
    monkeypatch.setattr(config_manager, "load_api_keys", lambda: dict(stored))
    monkeypatch.setattr(config_manager, "_patch_config", lambda **kw: stored.update(kw))
    settings = Settings(SimpleNamespace(on_voice_change=lambda: told.append(1)))
    choice = settings.find("live_model")
    assert choice.value == "gemini-4-live", "the default since 2026-12-29"
    choice.write("standard")
    choice.write("standard")
    assert stored == {"live_model": "standard"} and told == [1]
    assert config_manager.get_live_model() == "standard", "a choice is kept"
    config_manager.save_live_model("something else")
    assert config_manager.get_live_model() == "gemini-4-live"


def test_the_person_s_languages_are_told_where_they_are_known(
    core,  # noqa: F811
    monkeypatch,
):
    from core import language, region

    assert language.spoken("UZ", "ru") == ["uz", "ru", "en"]
    assert language.spoken("UZ", "en", "Russian") == ["ru", "uz", "en"]
    assert language.spoken("UZ", "en", "Korean") == [], "a wrong hint is worse"
    assert language.spoken("DE", "en") == []

    monkeypatch.setattr(config_manager, "get_country_code", lambda: "")
    monkeypatch.setattr(main, "get_ui_language", lambda: "ru")
    monkeypatch.setattr(main, "load_memory", lambda: {})
    monkeypatch.setattr(region, "home_country", lambda: "UZ")
    config = core._build_config("chat-1")
    assert config.input_audio_transcription.language_codes == ["uz", "ru", "en"]
    assert "speaks Uzbek, Russian or English" in config.system_instruction

    monkeypatch.setattr(region, "home_country", lambda: "DE")
    config = core._build_config("chat-1")
    assert not config.input_audio_transcription.language_codes
    assert "LANGUAGE OF THE PERSON" not in config.system_instruction
