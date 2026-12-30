"""Stop everything (core/stop): what it ends, and how it can be reached."""

import asyncio
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from core import confirm, stop, trust
from core.confirm import Risk
from core.system import shortcut
from tests.qt_app import qt_app
from tests.test_approval_policy import CHAT, gate, phone  # noqa: F401
from tests.test_tool_policy import jarvis, settings  # noqa: F401


@pytest.fixture(autouse=True)
def stoppers(monkeypatch):
    monkeypatch.setattr(stop, "_stoppers", {})
    return stop._stoppers


@pytest.fixture
def core(jarvis, monkeypatch):  # noqa: F811
    """The real methods of the assistant, with a session that only takes notes."""
    live, log = jarvis.live, []
    jarvis.ui.write_log = log.append
    jarvis.ui.overhear = lambda _role, _words: None
    live._live = SimpleNamespace(
        awaiting_answer=False,
        pipeline=None,
        chat_id="c",
        open_chat_id="c",
        message_sent=lambda: None,
        server_spoke=lambda: None,
    )
    tasks = [
        {"id": state, "status": state}
        for state in ("queued", "running", "waiting_quota", "scheduled", "done")
    ]
    cancelled = []
    engine = SimpleNamespace(
        store=SimpleNamespace(all=lambda: tasks), cancel=cancelled.append
    )
    live._task_runtime = SimpleNamespace(engine=engine)
    live._speaking_lock = threading.Lock()
    live._is_speaking = False
    interrupted = []
    monkeypatch.setattr(live, "interrupt", lambda: interrupted.append(1))
    live._register_stoppers()
    return SimpleNamespace(
        live=live,
        log=log,
        cancelled=cancelled,
        interrupted=interrupted,
        call=jarvis.call,
        ran=jarvis.ran,
    )


def test_it_ends_the_question_the_trust_and_the_tasks(core, gate, monkeypatch):  # noqa: F811
    monkeypatch.setattr(trust, "_listeners", [])
    trust.grant(trust.Scope("k", "Anna"))
    gate.ask(Risk.HIGH)
    core.live._is_speaking = True
    assert core.live.stop_everything() == "Stopped everything."
    assert confirm.pending_title() == "" and gate.ran == []
    assert trust.labels() == []
    assert core.cancelled == ["queued", "running", "waiting_quota"], "not the planned"
    assert core.interrupted == [1]


def test_it_ends_what_was_asked_for_in_the_conversation(core, monkeypatch):
    from core.tasks import desktop

    cancelled = []
    engine = SimpleNamespace(
        store=SimpleNamespace(all=lambda: [{"id": "research", "status": "running"}]),
        cancel=cancelled.append,
    )
    monkeypatch.setattr(desktop, "_engine", engine)
    core.live.stop_everything()
    assert cancelled == ["research"] and core.cancelled


def test_one_that_fails_does_not_keep_the_others_running(core, stoppers):
    def broken():
        raise RuntimeError("no")

    stopped = []
    stoppers.clear()
    stop.register("first", broken)
    stop.register("second", lambda: stopped.append(1))
    assert "first" in core.live.stop_everything()
    assert stopped == [1]
    assert core.log[-1].startswith("ERR:"), "it is not called a success"


def test_the_answer_that_was_cut_off_cannot_go_on_with_tools(core):
    core.live._answering = True
    core.live.stop_everything()
    assert "stopped everything" in str(core.call("pomodoro", action="start"))
    assert core.ran == []
    core.live._stopped = False
    core.call("pomodoro", action="start")
    assert len(core.ran) == 1


def test_when_idle_the_next_answer_is_not_swallowed(core):
    core.live.stop_everything()
    assert core.interrupted == [] and not core.live._stopped
    core.call("pomodoro", action="start")
    assert len(core.ran) == 1


def hear(core, *responses):
    """Feed the real receive loop."""

    class Session:
        async def receive(self):
            for response in responses:
                yield response
            while live._open_calls:  # the server waits for the tools
                await asyncio.sleep(0.01)
            raise asyncio.CancelledError

        async def send_tool_response(self, function_responses):
            pass

    live = core.live
    live._live.current = Session()
    live._interrupted = live._discard_response_until_turn_complete = False
    live._presence = SimpleNamespace(note_activity=lambda **_: None)
    live._visemes = SimpleNamespace(feed_text=lambda _t: None, reset=lambda: None)
    live._turn_done_event = live._dashboard = None
    live._vision_close_pending = False

    async def no_picture():
        return False

    live._flush_pending_vision = no_picture
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(live._receive_audio())


def response(said="", tool="", complete=False, interrupted=False, sound=None):
    call = SimpleNamespace(id="1", name=tool, args={"action": "start"})
    content = SimpleNamespace(
        output_transcription=None,
        input_transcription=SimpleNamespace(text=said) if said else None,
        turn_complete=complete,
        interrupted=interrupted,
    )
    return SimpleNamespace(
        session_resumption_update=None,
        data=sound,
        server_content=content if said or complete or interrupted else None,
        tool_call=SimpleNamespace(function_calls=[call]) if tool else None,
    )


def test_it_can_be_said_without_the_model(core):
    hear(core, response("Джарвис, останови"), response("всё!"), response(tool="undo"))
    assert core.cancelled and core.interrupted == [1]
    assert core.log.count("SYS: Stopped everything.") == 1
    assert core.live._stopped, "until this answer is over"


def test_a_new_request_works_again(core):
    core.live._answering = True
    core.live.stop_everything()
    hear(core, response(tool="pomodoro"))
    assert core.ran == []
    hear(core, response("start the timer"), response(tool="pomodoro"))
    assert len(core.ran) == 1


def test_it_can_be_typed_or_sent_from_telegram(core):
    answers = []
    core.live._asst_name = "JARVIS"
    core.live.ui.write_chat_log = lambda text, _chat: answers.append(text)
    core.live._on_text_command("Stop everything", "c")
    assert answers == ["JARVIS: Stopped everything."]
    assert core.cancelled
    assert not hasattr(core.live._live, "current"), "nothing was sent to the model"


@pytest.mark.parametrize(
    "text",
    ["Stop everything!", "jarvis, stop everything please", "Останови всё."]
    + [
        "ОСТАНОВИТЬ ВСЕ",
        "Стоп всё, пожалуйста",
        "Hammasini to‘xtat",
        "аварийная остановка",
    ],
)
def test_the_words(text):
    assert stop.asked_for(text)


@pytest.mark.parametrize(
    "text", ["", "stop", "don't stop everything", "what does stop everything do"]
)
def test_other_words_are_for_the_model(text):
    assert not stop.asked_for(text)


def test_telegram_has_a_command_for_it(gate, phone, monkeypatch):  # noqa: F811
    from plugins import telegram_remote as telegram

    told = []
    monkeypatch.setattr(telegram, "_enqueue", lambda _c, text: told.append(text))
    op = next(op for op in telegram._OPS if op["cmd"] == "stopall")
    assert op["action"] is None, "the model is not offered it"
    player = SimpleNamespace(on_stop_everything=lambda: "Stopped everything.")
    telegram._handle(
        player,
        {
            "chat": {"id": CHAT, "type": "private"},
            "from": {"id": CHAT, "is_bot": False},
            "text": "/stopall",
            "date": telegram._now(),
        },
        "token",
    )
    assert told[-1] == "Stopped everything."


def test_the_screen_tools_can_be_stopped(stoppers, monkeypatch):
    import importlib

    from plugins import chat_takeover, screen_agent

    for plugin, name in (
        (screen_agent, "screen agent"),
        (chat_takeover, "chat takeover"),
    ):
        importlib.reload(plugin)
        running = threading.Event()
        monkeypatch.setitem(plugin._state, "stop", running)
        if "running" in plugin._state:
            monkeypatch.setitem(plugin._state, "running", True)
        stoppers[name]()
        assert running.is_set(), name


def test_the_qt_window_offers_it_in_the_tray_and_beside_the_input():
    qt_app()
    from gui.app.main_window import MainWindow

    pressed = []
    window = SimpleNamespace(on_stop_everything=lambda: pressed.append(1))
    MainWindow._do_stop_everything(window)
    window.on_stop_everything = None
    MainWindow._do_stop_everything(window)
    assert pressed == [1]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows shortcut")
def test_a_combination_that_is_taken_is_reported():
    keys = "Ctrl+Alt+Shift+F11"  # not the real one: JARVIS may be running
    if shortcut.listen(keys, lambda: None):
        assert not shortcut.listen(keys, lambda: None)


def test_other_shortcuts_are_refused():
    assert not shortcut.listen("Ctrl+Space", lambda: None)


@pytest.mark.parametrize("answering", [True, False])
def test_stopping_the_sound_does_not_swallow_the_next_answer(core, answering):
    """When the server has already ended the answer, only the sound is left."""
    from main import JarvisLive

    live = core.live
    live._answering, live.audio_in_queue = answering, None
    live._visemes = SimpleNamespace(reset=lambda: None)
    live._turn_done_event, live._out_latency = None, 0.0
    before = live.cuts
    JarvisLive.interrupt(live)
    assert live._interrupted is answering and live.cuts == before + 1


def test_goodbye_heard_in_the_room_is_asked_about(core):
    live, ended = core.live, []
    live._live.request_shutdown = lambda after_goodbye: ended.append(after_goodbye)
    live._last_user_speech = time.monotonic()
    assert "Not shut down yet" in live._tool_shutdown({})
    assert "Not shut down yet" in live._tool_shutdown({}), "nobody said yes"
    assert ended == []
    time.sleep(0.02)
    live._last_user_speech = time.monotonic()
    live._tool_shutdown({})
    assert ended == [True]


def test_told_to_switch_off_he_does_it_without_a_question(core):
    live, ended = core.live, []
    live._live.request_shutdown = lambda after_goodbye: ended.append(after_goodbye)
    live._last_user_speech, live._heard = time.monotonic(), "выключись"
    assert "goodbye" in live._tool_shutdown({"told_to": True})
    assert ended == [True]


def test_a_goodbye_by_name_is_not_asked_about(core):
    live, ended = core.live, []
    live._live.request_shutdown = lambda after_goodbye: ended.append(after_goodbye)
    live._last_user_speech = time.monotonic()
    live._heard = "Хватит, Джарвис, на сегодня, закройся."
    assert not live.left_on_request
    live._tool_shutdown({})
    assert ended == [True] and live.left_on_request, "the window closes with it"


@pytest.mark.parametrize(
    ("text", "name", "named"),
    [
        ("Okay, Jarvis, that is all", "", True),
        ("скажи Джарвису спокойной ночи", "", True),
        ("Пятница, выключайся", "Пятница", True),
        ("всем спасибо, до свидания", "", False),
        ("", "", False),
    ],
)
def test_who_is_spoken_to(text, name, named):
    assert stop.names_jarvis(text, name) is named


def test_a_written_goodbye_needs_no_second_word(core):
    ended = []
    core.live._live.request_shutdown = lambda after_goodbye: ended.append(1)
    core.live._last_user_speech = time.monotonic()
    time.sleep(0.02)
    core.live._wrote = time.monotonic()
    core.live._tool_shutdown({})
    assert ended == [1]


@pytest.mark.parametrize("announced", [True, False])
def test_words_said_over_an_answer_are_the_next_question(core, monkeypatch, announced):
    live, chat = core.live, []
    monkeypatch.setattr(live.ui, "write_chat_log", lambda t, *_: chat.append(t), raising=False)
    monkeypatch.setattr(live, "interrupt", lambda: setattr(live, "_interrupted", True))
    live._is_speaking = True
    live.audio_in_queue = asyncio.Queue()
    live._session_log = []
    live._live.turn_ended = lambda: None
    live._live.shutdown_requested = False
    end = [response(complete=True)] if announced else []
    hear(
        core,
        response("how high is it"),
        response(interrupted=True),
        response("no, how old"),
        *end,
        response(sound=b"\0\0"),
        response(complete=True),
    )
    text = "\n".join(chat + core.log)
    assert text.index("how high is it") < text.index("no, how old")
    assert not live._interrupted
    assert live.audio_in_queue.qsize() == 1, "the new answer is heard"
