"""Contract tests for custom OpenAI-compatible offline endpoints."""

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

from providers.llm_openai import CATALOG, OpenAICompatLLM


class _AtomicCompatibleServer(ThreadingHTTPServer):
    daemon_threads = True


class _Handler(BaseHTTPRequestHandler):
    post_calls = 0

    def log_message(self, *_args):
        pass

    def do_GET(self):
        if self.path != "/v1/models":
            self.send_error(404)
            return
        payload = json.dumps({"data": [{"id": "qwen3.5"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            self.send_error(404)
            return
        size = int(self.headers.get("Content-Length", "0"))
        request = json.loads(self.rfile.read(size))
        assert request["model"] == "qwen3.5"
        type(self).post_calls += 1
        if type(self).post_calls == 1:
            frames = [
                {"choices": [{"delta": {"content": "Ready. "}}]},
                {
                    "choices": [
                        {
                            "delta": {
                                "tool_calls": [
                                    {
                                        "index": 0,
                                        "id": "call-1",
                                        "type": "function",
                                        "function": {
                                            "name": "open_app",
                                            "arguments": '{"app_name":"calculator"}',
                                        },
                                    }
                                ]
                            }
                        }
                    ]
                },
            ]
        else:
            frames = [{"choices": [{"delta": {"content": "Calculator opened."}}]}]
        body = "".join(f"data: {json.dumps(frame)}\n\n" for frame in frames)
        body += "data: [DONE]\n\n"
        payload = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


class _TokenHandler(_Handler):
    def _authorized(self):
        if self.headers.get("Authorization") == "Bearer test-atomic-token":
            return True
        self.send_error(401, "Invalid authorization token")
        return False

    def do_GET(self):
        if self._authorized():
            super().do_GET()

    def do_POST(self):
        if self._authorized():
            super().do_POST()


def test_custom_endpoint_discovers_models_and_streams_tool_calls():
    server = _AtomicCompatibleServer(("127.0.0.1", 0), _Handler)
    _Handler.post_calls = 0
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        from providers import registry

        endpoint = f"http://127.0.0.1:{server.server_port}/v1"
        config = {"base_url": endpoint, "model": "qwen3.5"}
        llm = registry.build("openai_compat", config)
        assert isinstance(llm, OpenAICompatLLM)
        assert llm.models() == ["qwen3.5"]

        async def collect():
            return [
                item
                async for item in llm.chat(
                    [{"role": "user", "content": "open calculator"}],
                    tools=[{"type": "function"}],
                    stream=True,
                )
            ]

        result = asyncio.run(collect())
        assert result[0] == {"text": "Ready. "}
        assert result[1]["tool_calls"][0].name == "open_app"
        assert result[1]["tool_calls"][0].args == {"app_name": "calculator"}
    finally:
        server.shutdown()
        server.server_close()


def test_atomic_chat_catalog_and_bearer_token_for_discovery_and_chat():
    preset = next(item for item in CATALOG if item["id"] == "atomic_chat")
    assert preset["local"] is True
    assert preset["custom_endpoint"] is True
    assert preset["values"]["base_url"] == "http://127.0.0.1:1337/v1"
    assert preset["values"]["model"] == "ggml-org/Qwen3_5-4B-Q4_K_M"

    server = _AtomicCompatibleServer(("127.0.0.1", 0), _TokenHandler)
    _Handler.post_calls = 0
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        llm = OpenAICompatLLM(
            {
                "base_url": f"http://127.0.0.1:{server.server_port}/v1",
                "model": "qwen3.5",
                "api_key": "test-atomic-token",
            }
        )
        assert llm.models() == ["qwen3.5"]

        async def collect():
            return [
                item
                async for item in llm.chat(
                    [{"role": "user", "content": "hello"}], stream=True
                )
            ]

        result = asyncio.run(collect())
        assert result[0] == {"text": "Ready. "}
        assert result[1]["tool_calls"][0].name == "open_app"
    finally:
        server.shutdown()
        server.server_close()


def test_unauthorized_errors_explain_where_to_enter_the_token():
    from gui.app.main_window import ProvidersOverlay

    error = SimpleNamespace(response=SimpleNamespace(status_code=401))
    overlay = SimpleNamespace(_tr=lambda text, **values: text.format(**values))
    message = ProvidersOverlay._safe_provider_error(
        overlay, error, {"api_key": "do-not-show"}
    )
    assert "Authentication failed (HTTP 401)" in message
    assert "API key" in message
    assert "do-not-show" not in message


def test_custom_endpoint_runs_through_pipeline_action_tool_runtime():
    from providers.engine_pipeline import PipelineEngine
    from providers import registry

    server = _AtomicCompatibleServer(("127.0.0.1", 0), _Handler)
    _Handler.post_calls = 0
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        llm = registry.build(
            "openai_compat",
            {
                "base_url": f"http://127.0.0.1:{server.server_port}/v1",
                "model": "qwen3.5",
            },
        )
        declarations = [
            {
                "name": "open_app",
                "description": "Open an application.",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {"app_name": {"type": "STRING"}},
                    "required": ["app_name"],
                },
            },
            {
                "name": "plugin_example",
                "description": "A connected plugin action.",
                "parameters": {"type": "OBJECT", "properties": {}},
            },
        ]
        config = SimpleNamespace(
            system_instruction="Use tools when needed.",
            tools=[{"function_declarations": declarations}],
        )
        engine = PipelineEngine(llm, config=config)

        async def run_turn():
            output = []
            dispatched = []
            await engine.send_client_content(
                turns={"role": "user", "parts": [{"text": "open calculator"}]}
            )
            async for event in engine.receive():
                if event.server_content:
                    speech = event.server_content.output_transcription
                    if speech and speech.text:
                        output.append(speech.text)
                    if event.server_content.turn_complete:
                        break
                if event.tool_call:
                    for call in event.tool_call.function_calls:
                        dispatched.append((call.name, call.args))
                        await engine.send_tool_response(
                            function_responses=[
                                SimpleNamespace(
                                    id=call.id,
                                    name=call.name,
                                    response={"result": "Calculator opened."},
                                )
                            ]
                        )
            await engine.close()
            return output, dispatched

        output, dispatched = asyncio.run(run_turn())
        assert output == ["Ready.", "Calculator opened."]
        assert dispatched == [("open_app", {"app_name": "calculator"})]
        assert set(llm._body([], engine._tools, True, None)["tools"][i]["function"]["name"]
                   for i in range(len(engine._tools))) == {"open_app", "plugin_example"}
    finally:
        server.shutdown()
        server.server_close()
