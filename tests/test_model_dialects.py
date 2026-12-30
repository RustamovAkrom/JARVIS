"""Services that speak "OpenAI" and refuse what another one accepts.

Each imitation refuses with the words that its documentation or its answers use,
and the same conversation with one tool has to come to its end with all of them.
"""

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from providers.dialects import for_chat, recommended
from providers.engine_pipeline import PipelineEngine
from providers.llm_openai import OpenAICompatLLM

CALL = {"name": "open_app", "arguments": '{"app_name":"calculator"}'}
DECLARED = {
    "name": "open_app",
    "description": "Open an application.",
    "parameters": {"type": "OBJECT", "properties": {"app_name": {"type": "STRING"}}},
}


class Service:
    """Answers with a tool call, and with words once the result is there."""

    def __init__(self):
        self.asked = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                size = int(self.headers["Content-Length"])
                body = json.loads(self.rfile.read(size))
                outer.asked.append((self.path, body))
                refusal = outer.refuses(self.path, body)
                if refusal:
                    status, text = refusal
                    data, kind = json.dumps({"error": {"message": text}}), "json"
                else:
                    frames = outer.frames(self.path, body)
                    data = "".join(f"data: {json.dumps(f)}\n\n" for f in frames)
                    status, kind = 200, "event-stream"
                data = data.encode()
                self.send_response(status)
                self.send_header("Content-Type", f"text/{kind}")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_port}/v1"

    def refuses(self, path, body):
        return None

    def frames(self, path, body):
        if any(one["role"] == "tool" for one in body["messages"]):
            return [{"choices": [{"delta": {"content": "Opened."}}]}]
        call = {"index": 0, "id": "c1", "type": "function", "function": CALL}
        return [
            {"choices": [{"delta": {"reasoning_content": "Hm. "}}]},
            {"choices": [{"delta": {"tool_calls": [call]}}]},
        ]


class OnlyResponses(Service):
    """The newest models of OpenAI: tools only in the other API."""

    def refuses(self, path, body):
        if path == "/v1/chat/completions" and body.get("tools"):
            return 400, "Function tools are not supported here. Use /v1/responses."

    def frames(self, path, body):
        assert path == "/v1/responses" and body["store"] is False
        assert body["instructions"] == "Be useful."
        assert body["tools"][0]["name"] == "open_app"
        if any(one.get("type") == "function_call_output" for one in body["input"]):
            kinds = [one.get("type", one.get("role")) for one in body["input"]]
            assert kinds == ["user", "function_call", "function_call_output"]
            return [{"type": "response.output_text.delta", "delta": "Opened."}]
        item = {"type": "function_call", "id": "x", "call_id": "c1", **CALL}
        return [{"type": "response.output_item.done", "item": item}]


class WantsThoughts(Service):
    """DeepSeek, had it not been told to answer without thinking first."""

    def refuses(self, path, body):
        if "thinking" in body:
            return 400, "unknown field thinking"
        for one in body["messages"]:
            if one["role"] == "assistant" and one.get("reasoning_content") != "Hm. ":
                return 400, "The reasoning_content must be passed back."


class NoToolChoice(Service):
    def refuses(self, path, body):
        if "tool_choice" in body:
            return 422, "Extra inputs are not permitted: tool_choice"


class Busy(Service):
    def refuses(self, path, body):
        if len(self.asked) == 1:
            return 503, "overloaded"


def talk(service, host="", **settings):
    llm = OpenAICompatLLM({"base_url": service.base, "model": "m", **settings})
    if host:
        llm.dialect.host, llm.dialect.returns_thoughts = host, True
    log, said, done = [], [], []
    engine = PipelineEngine(
        llm,
        config=SimpleNamespace(
            system_instruction="Be useful.",
            tools=[{"function_declarations": [DECLARED]}],
        ),
        log=log.append,
    )

    async def turn():
        await engine.send_client_content(
            turns={"role": "user", "parts": [{"text": "open the calculator"}]}
        )
        async for event in engine.receive():
            content = event.server_content
            if content and content.output_transcription:
                said.append(content.output_transcription.text)
            if content and content.turn_complete:
                break
            for call in event.tool_call.function_calls if event.tool_call else ():
                done.append((call.name, call.args))
                await engine.send_tool_response(
                    function_responses=[
                        SimpleNamespace(
                            id=call.id, name=call.name, response={"result": "ok"}
                        )
                    ]
                )
        await engine.close()

    asyncio.run(asyncio.wait_for(turn(), 20))
    return said, done, log


@pytest.mark.parametrize(
    ("service", "host", "requests"),
    [
        (Service, "", 2),
        (OnlyResponses, "api.openai.com", 3),  # refused once, and remembered
        (WantsThoughts, "api.deepseek.com", 3),
        (NoToolChoice, "api.mistral.ai", 3),
        (Busy, "", 3),
    ],
)
def test_a_tool_is_used_with_every_service(service, host, requests):
    service = service()
    said, done, _ = talk(service, host)
    assert said == ["Opened."]
    assert done == [("open_app", {"app_name": "calculator"})]
    assert len(service.asked) == requests


def test_deepseek_is_asked_to_answer_at_once():
    service = Service()
    talk(service, "api.deepseek.com")
    assert all(b["thinking"] == {"type": "disabled"} for _, b in service.asked)


def test_gemini_gets_its_signature_back_with_each_of_two_calls():
    signed = {"google": {"thought_signature": "abc"}}

    class Google(Service):
        def frames(self, path, body):
            assert body["reasoning_effort"] == "low"
            if any(one["role"] == "tool" for one in body["messages"]):
                sent = next(m for m in body["messages"] if m.get("tool_calls"))
                assert sent["tool_calls"][0]["extra_content"] == signed
                assert "extra_content" not in sent["tool_calls"][1]
                return [{"choices": [{"delta": {"content": "Opened."}}]}]
            other = {"name": "open_app", "arguments": '{"app_name": "notepad"}'}
            # Both carry the number 0.
            calls = [
                {"index": 0, "id": "c1", "function": CALL, "extra_content": signed},
                {"index": 0, "id": "c2", "function": other},
            ]
            return [{"choices": [{"delta": {"tool_calls": [one]}}]} for one in calls]

    said, done, _ = talk(Google(), "generativelanguage.googleapis.com")
    assert said == ["Opened."]
    assert [args["app_name"] for _, args in done] == ["calculator", "notepad"]


def test_an_own_model_is_not_filled_with_its_thoughts():
    service = Service()
    talk(service)
    assert "reasoning_content" not in json.dumps(service.asked[-1][1])


def test_a_model_without_tools_still_talks_and_says_so():
    class Talker(Service):
        def refuses(self, path, body):
            if "tools" in body:
                return 400, "registry/tiny does not support tools"

        def frames(self, path, body):
            return [{"choices": [{"delta": {"content": "Hello."}}]}]

    said, done, log = talk(Talker())
    assert said == ["Hello."] and not done
    assert any("cannot use tools" in line for line in log)


def test_no_credit_is_not_asked_again():
    class Unpaid(Service):
        def refuses(self, path, body):
            return 429, "You exceeded your current quota, check your billing details."

    service = Unpaid()
    said, _, _ = talk(service)
    assert len(service.asked) == 1 and "balance" in said[0]


def test_an_error_in_the_middle_of_an_answer_is_not_silence():
    class Breaks(Service):
        def frames(self, path, body):
            return [
                {"choices": [{"delta": {"content": "Let me"}}]},
                {"error": {"message": "upstream went away"}},
            ]

    said, _, log = talk(Breaks())
    assert "does not work" in said[-1]
    assert any("upstream went away" in line for line in log)


def test_one_answer_without_streaming_takes_the_same_way():
    class Plain(OnlyResponses):
        def frames(self, path, body):
            raise AssertionError("not asked to stream")

    service = Plain()
    answer = {"output": [{"type": "function_call", "call_id": "c1", **CALL}]}
    service.frames = lambda path, body: []
    llm = OpenAICompatLLM({"base_url": service.base, "model": "m"})
    real = llm._httpx.Client.post

    def post(self, url, **kw):
        reply = real(self, url, **kw)
        return SimpleNamespace(
            status_code=reply.status_code, text=reply.text, json=lambda: answer
        )

    client = type("Client", (llm._httpx.Client,), {"post": post})
    llm._httpx = SimpleNamespace(Client=client)
    tools = [{"type": "function", "function": DECLARED}]
    _, calls = llm.complete([{"role": "user", "content": "go"}], tools)
    assert [(c.name, c.args) for c in calls] == [
        ("open_app", {"app_name": "calculator"})
    ]


@pytest.mark.parametrize(
    ("base", "models", "chosen"),
    [
        (
            "https://api.openai.com/v1",
            "gpt-5.6-terra gpt-6.1-terra gpt-6-luna gpt-6.3-astra whisper-1 gpt-image-2",
            "gpt-6.1-terra",
        ),
        (
            "https://api.anthropic.com/v1",
            "claude-opus-5-6 claude-sonnet-4-6 claude-sonnet-5 claude-sonnet-5-6 claude-haiku-5-5",
            "claude-sonnet-5-6",
        ),
        (
            "https://api.x.ai/v1",
            "grok-4.20-multi-agent-0309 grok-4.20 grok-4.7 grok-4.6 grok-imagine-image",
            "grok-4.7",
        ),
        (
            "https://api.deepseek.com/v1",
            "deepseek-v4-pro deepseek-flash",
            "deepseek-flash",
        ),
        (
            "http://127.0.0.1:11434/v1",
            "nomic-embed-text gemma4:4b qwen3:8b",
            "qwen3:8b",
        ),
        ("https://somewhere.example/v1", "only-one", "only-one"),
        ("https://somewhere.example/v1", "", ""),
    ],
)
def test_a_sensible_model_is_proposed(base, models, chosen):
    assert recommended(base, models.split()) == chosen


def test_what_cannot_hold_a_conversation_is_not_offered():
    assert for_chat(["gpt-6-luna", "tts-1", "text-embedding-4"]) == ["gpt-6-luna"]
    assert for_chat(["my-embedder"]) == ["my-embedder"], "never an empty list"
