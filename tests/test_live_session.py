"""The connection to the model: opening, resuming, failing and coming back.

Each test runs the real main loop. Only the network client is replaced, by one
that answers from a script: an exception refuses the connection, a function
plays the server for that connection.
"""

import asyncio
import contextlib
import time
from types import SimpleNamespace

import pytest

import main
from core import confirm, gemini, live_session
from memory import config_manager
from tests.ui_fakes import RecordingUi


async def forever(*_args):
    await asyncio.Event().wait()


async def quiet(session):
    await forever()


def dies_with(error):
    async def serve(session):
        raise error

    return serve


class Session:
    def __init__(self, world, serve):
        self.world = world
        self.serve = serve
        self.sent = []

    async def send_client_content(self, *, turns, turn_complete):
        text = turns["parts"][0]["text"]
        if text in self.world.unsendable:
            self.world.unsendable.discard(text)
            raise RuntimeError("socket is closing")
        self.sent.append(text)

    async def send_realtime_input(self, **_kwargs):
        pass

    async def send_tool_response(self, **_kwargs):
        pass

    async def receive(self):
        await self.serve(self)
        if False:
            yield


class World:
    """The server's side, and everything the loop did to it."""

    def __init__(self):
        self.script = []
        self.connects = []
        self.sessions = []
        self.unsendable = set()
        self.on_connect = lambda number: None

    def client(self, *, api_key, http_options):
        @contextlib.asynccontextmanager
        async def connect(*, model, config):
            self.connects.append(
                SimpleNamespace(
                    model=model,
                    api=http_options["api_version"],
                    handle=config.session_resumption.handle,
                    tuned=config.media_resolution is not None,
                )
            )
            number = len(self.connects)
            self.on_connect(number)
            step = self.script.pop(0) if self.script else quiet
            if isinstance(step, BaseException):
                raise step
            session = Session(self, step)
            self.sessions.append(session)
            yield session

        return SimpleNamespace(
            aio=SimpleNamespace(live=SimpleNamespace(connect=connect))
        )


class Ui(RecordingUi):
    """Keeps one resumption handle per chat, as the real chat store does."""

    def __init__(self):
        super().__init__()
        self.handles = {"chat-1": "handle-1"}

    def get_chat_resume_handle(self, chat_id=None):
        return self.handles.get(chat_id or self.active_chat_id)

    def save_chat_resume_handle(self, handle, chat_id=None):
        self.handles[chat_id or self.active_chat_id] = handle


@pytest.fixture
def world(monkeypatch):
    world = World()
    monkeypatch.setattr("google.genai.Client", world.client)
    monkeypatch.setattr(live_session, "_CHECK_EVERY", 0.02)
    monkeypatch.setattr("core.reconnect.next_backoff", lambda previous: 0)
    monkeypatch.setattr(gemini, "live_model", lambda: "models/first")
    monkeypatch.setattr(gemini, "note_live_failure", lambda model, error: False)
    monkeypatch.setattr(main, "_get_api_key", lambda: "dummy")
    monkeypatch.setattr(main, "get_plugins_subsystem_enabled", lambda: False)
    monkeypatch.setattr(main, "get_brief_enabled", lambda: False)
    monkeypatch.setattr(main, "get_media_resolution", lambda: "low")
    monkeypatch.setattr(main.audio_devices, "prefetch", lambda: None)

    def no_dashboard():
        raise RuntimeError("not in this test")

    monkeypatch.setattr("dashboard.server.DashboardServer", no_dashboard)
    # A core announces itself to the whole process; other tests come after this.
    monkeypatch.setattr("core.situation._sources", {})
    for name in ("_show_cb", "_hide_cb", "_log_cb", "_local", "_session_probe"):
        monkeypatch.setattr(confirm, name, getattr(confirm, name))
    return world


@pytest.fixture
def core(world):
    core = main.JarvisLive(Ui())
    core._listen_audio = core._play_audio = forever
    core._monitors.jobs = lambda: []
    core._attach_desktop_tasks_once = lambda: None
    return core


def run(core, until, act=None, timeout=20):
    """Run the loop until the condition holds, then shut it down."""

    async def go():
        task = asyncio.create_task(core.run())
        deadline = time.monotonic() + timeout
        acted = act is None
        while not until():
            if not acted and core.session is not None:
                acted = True
                act()
            assert not task.done(), task.exception()
            assert time.monotonic() < deadline, core.ui.logged()
            await asyncio.sleep(0.01)
        core.request_shutdown()
        await asyncio.wait_for(task, 10)

    asyncio.run(go())
    assert core.session is None
    assert core.ui.calls[-1][0] == "request_assistant_shutdown"


def test_connects_resumes_the_chat_and_shuts_down(world, core):
    run(core, lambda: core.session is not None and "online" in core.ui.logged())

    (connect,) = world.connects
    assert (connect.model, connect.api) == ("models/first", "v1alpha")
    assert (connect.handle, connect.tuned) == ("handle-1", True)
    assert "conversation restored" in core.ui.logged()


def test_a_requested_reconnect_keeps_the_conversation(world, core):
    run(
        core,
        lambda: len(world.sessions) == 2 and core.session,
        lambda: core._live.request_reconnect(reason="audio device"),
    )

    assert [c.handle for c in world.connects] == ["handle-1", "handle-1"]
    assert "Applying audio device" in core.ui.logged()


def test_a_new_voice_starts_a_fresh_conversation(world, core):
    run(core, lambda: len(world.sessions) == 2 and core.session, core._on_voice_change)

    assert [c.handle for c in world.connects] == ["handle-1", None]
    assert core.ui.handles["chat-1"] is None


def test_what_a_tool_changed_is_said_before_the_reconnect(world, core):
    """A changed voice needs a new session, which cut the answer off."""
    order = []

    def change(setting, value):
        core._on_voice_change()
        return "Changed"

    core.ui.change_own_setting = change

    async def says_it(session):
        core._tool_change_setting({"setting": "voice", "value": "Kore"})
        await asyncio.sleep(0.4)
        order.append(len(world.connects))
        core._live.turn_ended()
        await forever()

    world.script = [says_it]
    run(core, lambda: len(world.sessions) == 2 and core.session)
    assert order == [1]


def test_a_chat_reset_clears_that_chat_only(world, core):
    core.ui.handles["chat-2"] = "handle-2"

    def reset():
        core._on_chat_switch("chat-1", force_reconnect=True)

    run(core, lambda: len(world.sessions) == 2 and core.session, reset)

    assert core.ui.handles == {"chat-1": None, "chat-2": "handle-2"}


def test_switching_the_chat_resumes_the_other_one(world, core):
    core.ui.handles["chat-2"] = "handle-2"

    run(
        core,
        lambda: len(world.sessions) == 2 and core.session,
        lambda: core._on_chat_switch("chat-2", "handle-2"),
    )

    assert [c.handle for c in world.connects] == ["handle-1", "handle-2"]


def test_a_chat_switched_while_connecting_gets_no_foreign_message(world, core):
    core._live.queue_message("chat-1", "for one")
    core._live.queue_message("chat-2", "for two")

    def switch(number):
        if number == 1:
            core._on_chat_switch("chat-2")

    world.on_connect = switch
    run(core, lambda: len(world.sessions) == 2 and world.sessions[1].sent)

    assert [s.sent for s in world.sessions] == [[], ["for two"]]
    assert core._live.queued() == [("chat-1", "for one")]


def test_queued_messages_survive_a_failed_send_in_order(world, core):
    for text in ("one", "two", "three"):
        core._live.queue_message("chat-1", text)
    world.unsendable = {"two"}

    run(core, lambda: len(world.sessions) == 2 and len(world.sessions[1].sent) == 2)

    assert [s.sent for s in world.sessions] == [["one"], ["two", "three"]]


def test_no_network_is_said_and_tried_again(world, core):
    world.script = [OSError("getaddrinfo failed"), TimeoutError("timed out")]

    run(core, lambda: core.session is not None)

    assert len(world.connects) == 3
    assert core.ui.logged().count("NET: Connection failed") == 2
    assert core.ui.handles["chat-1"] == "handle-1"


def test_a_refused_handle_is_dropped_once(world, core):
    world.script = [RuntimeError("NOT_FOUND: session")]

    run(core, lambda: core.session is not None)

    assert [c.handle for c in world.connects] == ["handle-1", None]
    assert "Could not restore the conversation" in core.ui.logged()


def test_newest_options_are_given_up_one_at_a_time(world, core):
    core.ui.handles.clear()
    world.script = [RuntimeError("INVALID_ARGUMENT")] * 2

    run(core, lambda: core.session is not None)

    assert [(c.tuned, c.api) for c in world.connects] == [
        (True, "v1alpha"),
        (False, "v1alpha"),
        (False, "v1beta"),
    ]


def test_an_exhausted_model_is_replaced(world, core, monkeypatch):
    models = ["models/first"]
    monkeypatch.setattr(gemini, "live_model", lambda: models[-1])

    def note(model, error):
        models.append("models/second")
        return "quota" in error

    monkeypatch.setattr(gemini, "note_live_failure", note)
    world.script = [RuntimeError("quota exceeded")]

    run(core, lambda: core.session is not None)

    assert [c.model for c in world.connects] == ["models/first", "models/second"]
    assert "Switching to second" in core.ui.logged()


def test_a_bad_key_waits_for_a_new_one(world, core):
    world.script = [RuntimeError("API key not valid")]
    core.ui.configured = False
    asked = []

    def prompt():
        asked.append(len(world.connects))
        core.ui.configured = True

    core.ui.prompt_reconfig = prompt
    run(core, lambda: core.session is not None)

    assert asked == [1]
    assert len(world.connects) == 2


def test_an_aborted_session_starts_fresh(world, core):
    world.script = [dies_with(RuntimeError("1008 policy: operation was aborted"))]

    run(core, lambda: len(world.sessions) == 2 and core.session)

    assert [c.handle for c in world.connects] == ["handle-1", None]


def test_a_session_aborted_again_and_again_is_not_reopened_in_a_loop(
    world, core, monkeypatch
):
    waits = []

    async def pause(seconds):
        waits.append(seconds)

    monkeypatch.setattr(core._live, "_pause", pause)
    abort = dies_with(RuntimeError("1008 policy: operation was aborted"))
    world.script = [abort] * 4

    run(core, lambda: len(world.sessions) == 5 and core.session)

    assert waits == [3, 3, 3], "only the first time at once"


def test_a_refused_key_that_is_still_stored_is_not_tried_again(
    world, core, monkeypatch
):
    stored = ["refused"]
    monkeypatch.setattr(main, "_get_api_key", lambda: stored[0])
    world.script = [RuntimeError("1007 API key not valid. Please pass a valid one.")]
    asked = []

    def prompt():
        asked.append(1)
        asyncio.get_running_loop().call_later(
            1.5, lambda: (asked.append(len(world.connects)), stored.insert(0, "new"))
        )

    core.ui.prompt_reconfig = prompt
    run(core, lambda: core.session is not None)

    assert asked == [1, 1], "one attempt until the key was another one"
    assert len(world.connects) == 2


def test_a_quiet_reconnect_costs_no_summary(world, core):
    saved = []

    async def save():
        saved.append(1)

    core._save_session_summary = save
    old = [{"role": "user", "text": f"line {n}"} for n in range(6)]
    core.ui.get_chat_context = lambda *_a, **_k: old
    world.script = [dies_with(RuntimeError("1008 policy: aborted")), quiet]
    core._restore_chat_session_log()

    run(core, lambda: len(world.sessions) == 2 and core.session)

    assert saved == []


def test_a_word_is_heard_while_a_tool_works(world, core):
    order, let_go = [], asyncio.Event()

    async def slow(call):
        order.append("began")
        await let_go.wait()
        order.append("ended")
        return SimpleNamespace(id=call.id, name=call.name)

    def answer(**more):
        blank = dict.fromkeys(
            ("tool_call", "server_content", "data", "session_resumption_update")
        )
        return SimpleNamespace(**(blank | more))

    async def receive():
        call = SimpleNamespace(id="7", name="slow", args={})
        yield answer(tool_call=SimpleNamespace(function_calls=[call]))
        await asyncio.sleep(0.05)
        yield answer(
            server_content=SimpleNamespace(
                interrupted=False,
                turn_complete=False,
                output_transcription=None,
                input_transcription=SimpleNamespace(text="stop everything"),
            )
        )
        await asyncio.sleep(0.05)
        let_go.set()
        await forever()

    core._execute_tool = slow
    core.stop_everything = lambda **_: order.append("stop")
    told = []

    def act():
        session = world.sessions[-1]
        session.receive = receive

        async def note(function_responses):
            told.extend(one.id for one in function_responses)

        session.send_tool_response = note

    async def handed(session):
        while session.receive is not receive:
            await asyncio.sleep(0.005)

    world.script = [handed]
    run(core, lambda: bool(told), act)

    assert order == ["began", "stop", "ended"]
    assert told == ["7"]


def test_a_tool_the_server_no_longer_waits_for_is_not_answered(core):
    sent = []

    async def run_it(call):
        core._withdraw_calls(["1"])
        return SimpleNamespace(id=call.id)

    async def send(**answer):
        sent.append(answer)

    core._execute_tool = run_it
    core._live.current = SimpleNamespace(send_tool_response=send)
    core._open_calls, core._ended_early = {"1"}, True
    core._interrupted = True
    call = SimpleNamespace(id="1", name="slow")
    asyncio.run(core._answer_calls([call], asyncio.Lock()))

    assert sent == [] and not core._interrupted, "the next answer is heard"


@pytest.mark.parametrize("muted", [False, True])
def test_an_idle_session_comes_back_when_someone_can_speak(world, core, muted):
    world.script = [dies_with(RuntimeError("1008 closed for inactivity"))]
    core.ui.muted = muted
    if muted:

        def write_log(text):
            core.ui.calls.append(("write_log", (text,), {}))
            if "input was paused" in text:
                assert len(world.connects) == 1
                core.ui.muted = False

        core.ui.write_log = write_log

    run(core, lambda: len(world.sessions) == 2 and core.session)

    assert ("input was paused" in core.ui.logged()) is muted
    assert [c.handle for c in world.connects] == ["handle-1", "handle-1"]


def test_an_unanswered_message_rebuilds_the_session(world, core, monkeypatch):
    monkeypatch.setattr(live_session, "STALL_LIMIT", 0.01)

    run(
        core,
        lambda: len(world.sessions) == 2 and core.session,
        lambda: core.plugin_say("hello"),
    )

    assert "model stopped answering" in core.ui.logged()
    assert world.connects[1].handle == "handle-1"


def test_nothing_is_sent_while_locked(world, core):
    sent = []

    def lock():
        core.ui.auth_locked = True

        async def send():
            sent.append(
                await core.session.send_client_content(
                    turns={"parts": [{"text": "secret"}]}, turn_complete=True
                )
            )

        asyncio.get_running_loop().create_task(send())

    run(core, lambda: sent, lock)

    assert world.sessions[0].sent == []


def test_an_incomplete_offline_setup_never_uses_the_cloud(world, core, monkeypatch):
    monkeypatch.setattr(core._engine_choice, "mode", lambda: "pipeline")
    monkeypatch.setattr(config_manager, "get_pipeline", lambda: {})
    monkeypatch.setattr(config_manager, "get_provider_environment", lambda: "offline")

    run(core, lambda: "Offline setup is incomplete" in core.ui.logged())

    assert world.connects == []


def test_a_real_conversation_is_summarised_at_the_end(world, core):
    saved = []

    async def save():
        saved.append(list(core._session_log))

    core._save_session_summary = save

    def talk():
        core._session_log.extend(["User: a", "JARVIS: b", "User: c"])

    run(core, lambda: len(core._session_log) == 3, talk)

    assert saved == [["User: a", "JARVIS: b", "User: c"]]


def test_a_typed_message_ends_the_wait_of_an_idle_session(world, core):
    """It used to go into the closed session and was lost."""
    world.script = [dies_with(RuntimeError("1008 closed for inactivity"))]
    core.ui.muted = True
    typed = []

    def answered():
        if "input was paused" in core.ui.logged() and not typed:
            typed.append(1)
            core._on_text_command("are you there?")
        return len(world.sessions) == 2 and world.sessions[1].sent

    run(core, answered)

    assert "are you there?" in world.sessions[1].sent[0]


def test_shutdown_ends_the_wait_of_an_idle_session(world, core):
    """A muted JARVIS whose session had expired did not close."""
    world.script = [dies_with(RuntimeError("1008 closed for inactivity"))]
    core.ui.muted = True

    run(core, lambda: "input was paused" in core.ui.logged())

    assert len(world.sessions) == 1


def test_a_handle_received_during_a_fresh_session_is_not_blamed(world, core):
    """Only a connection opened with a handle can have it refused."""
    core.ui.handles.clear()

    async def serve(session):
        core._live.handle_received("new-handle")
        raise RuntimeError("INVALID_ARGUMENT")

    world.script = [serve]
    run(core, lambda: len(world.sessions) == 2 and core.session)

    assert [c.handle for c in world.connects] == [None, "new-handle"]
