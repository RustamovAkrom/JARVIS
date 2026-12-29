"""What is said while an answer is being made comes after that answer."""

import asyncio

from providers.engine_pipeline import PipelineEngine


def _said(text):
    return {"role": "user", "parts": [{"text": text}]}


def test_a_request_made_during_an_answer_is_not_taken_for_answered():
    asked = []

    class Slow:
        caps = {"tools": False, "tool_format": None}
        model = "m"

        def __init__(self):
            self.started, self.go_on = asyncio.Event(), asyncio.Event()

        async def chat(self, messages, _tools=None, **_kwargs):
            asked.append([(m["role"], m["content"]) for m in messages])
            self.started.set()
            await self.go_on.wait()
            yield {"text": f"Answer {len(asked)}."}

    async def run():
        model = Slow()
        engine = PipelineEngine(model)
        await engine.send_client_content(turns=_said("first"))
        await model.started.wait()
        await engine.send_client_content(turns=_said("second"))
        await engine.send_client_content(turns=_said("third"))
        model.go_on.set()
        ended = 0
        async for message in engine.receive():
            content = message.server_content
            ended += bool(content and content.turn_complete)
            if ended == 2:
                break
        await engine.close()

    asyncio.run(asyncio.wait_for(run(), 10))
    assert len(asked) == 2, "both are answered together, once"
    assert [turn for turn in asked[1] if turn[0] != "system"] == [
        ("user", "first"),
        ("assistant", "Answer 1."),
        ("user", "second"),
        ("user", "third"),
    ]
