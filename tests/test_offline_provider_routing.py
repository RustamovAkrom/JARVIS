"""An explicit Offline profile must never fall through to Gemini Live."""

import asyncio
from types import SimpleNamespace
from unittest.mock import Mock, patch

from core.engine_choice import EngineChoice
from core.live_session import LiveSession
from main import JarvisLive


class _UI:
    def __init__(self):
        self.messages = []

    def write_log(self, message):
        self.messages.append(message)


def _unconfigured_runtime():
    ui = _UI()
    runtime = EngineChoice(ui.write_log)
    runtime.ui = ui
    runtime.mode = lambda: "pipeline"
    return runtime


def test_explicit_offline_pipeline_failure_raises_without_cloud_fallback():
    runtime = _unconfigured_runtime()
    with (
        patch("memory.config_manager.get_pipeline", return_value={"llm": "openai"}),
        patch("memory.config_manager.get_provider_config", return_value={}),
        patch("memory.config_manager.get_provider_selection", return_value="offline"),
        patch("providers.registry.missing_fields", side_effect=RuntimeError("bad endpoint")),
    ):
        try:
            runtime.resolve()
        except RuntimeError as exc:
            assert "Offline provider could not start" in str(exc)
        else:
            raise AssertionError("Offline failure silently selected Gemini")
    assert any("No cloud fallback was used" in line for line in runtime.ui.messages)


def test_auto_resolved_offline_failure_does_not_switch_to_cloud():
    runtime = _unconfigured_runtime()
    with (
        patch("memory.config_manager.get_pipeline", return_value={"llm": "openai"}),
        patch("memory.config_manager.get_provider_config", return_value={}),
        patch("memory.config_manager.get_provider_selection", return_value="auto"),
        patch("memory.config_manager.get_provider_environment", return_value="offline"),
        patch("providers.registry.missing_fields", side_effect=RuntimeError("model missing")),
    ):
        try:
            runtime.resolve()
        except RuntimeError as exc:
            assert "Offline provider could not start" in str(exc)
        else:
            raise AssertionError("Auto silently switched a failed Offline profile to Gemini")
    assert any("No cloud fallback was used" in line for line in runtime.ui.messages)


def test_missing_offline_model_is_marked_as_setup_error():
    runtime = _unconfigured_runtime()
    with (
        patch("memory.config_manager.get_pipeline", return_value={}),
        patch("memory.config_manager.get_provider_selection", return_value="offline"),
        patch("memory.config_manager.get_provider_environment", return_value="offline"),
    ):
        try:
            runtime.resolve()
        except RuntimeError as exc:
            assert "no language model is chosen" in str(exc)
        else:
            raise AssertionError("An empty Offline profile should not start")
    assert runtime.setup_error == "no language model is chosen"


def test_online_pipeline_failure_keeps_existing_gemini_fallback():
    runtime = _unconfigured_runtime()
    with (
        patch("memory.config_manager.get_pipeline", return_value={"llm": "openai"}),
        patch("memory.config_manager.get_provider_config", return_value={}),
        patch("memory.config_manager.get_provider_selection", return_value="online"),
        patch("providers.registry.missing_fields", side_effect=RuntimeError("bad endpoint")),
    ):
        assert runtime.resolve() is None
    assert any("using Gemini Live" in line for line in runtime.ui.messages)


def test_desktop_background_task_engine_attaches_once_across_reconnects():
    runtime = JarvisLive.__new__(JarvisLive)
    runtime._desktop_tasks_attached = False
    runtime.ui = SimpleNamespace(write_log=lambda _message: None)
    with patch("core.tasks.desktop.attach") as attach:
        runtime._attach_desktop_tasks_once()
        runtime._attach_desktop_tasks_once()
    attach.assert_called_once_with(runtime.ui)


def test_offline_reconnect_restores_only_selected_chat_history():
    history = [{"role": "user", "text": "Remember this local conversation."}]
    ui = SimpleNamespace(
        active_chat_id="chat-1",
        get_chat_resume_handle=lambda _chat_id: None,
        get_chat_context=Mock(return_value=history),
        write_log=lambda _message: None,
    )
    choice = EngineChoice(ui.write_log)
    choice.caps = {"tools": True}
    runtime = LiveSession(None, ui, choice, api_key=None, auto_turn=lambda: True)

    class Engine:
        def __init__(self, _llm, _stt=None, _tts=None, **kwargs):
            self.kwargs = kwargs

        async def close(self):
            pass

    async def open_session():
        with (
            patch("memory.config_manager.get_pipeline", return_value={"llm": "openai"}),
            patch("memory.config_manager.get_provider_config", return_value={}),
            patch("providers.registry.build", return_value=object()),
            patch(
                "providers.engine_pipeline.PipelineEngine", side_effect=Engine
            ) as pipeline_engine,
        ):
            async with runtime._open("unused", None, chat_id="chat-1"):
                pass
            return pipeline_engine.call_args.kwargs

    kwargs = asyncio.run(open_session())
    ui.get_chat_context.assert_called_once_with("chat-1", limit=40)
    assert kwargs["history"] == history
