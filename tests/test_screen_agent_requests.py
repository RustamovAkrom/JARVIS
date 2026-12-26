"""The screen agent's requests reach the model through the real core.gemini.call.

Every request used to fail before it was sent: the agent passed arguments that
`gemini.call` does not take, and the task ended as FAILED after one look.
"""

import types

import pytest

from core import gemini
from plugins import screen_agent


@pytest.fixture
def sent(monkeypatch):
    """A made-up Gemini: records each request, answers what `replies` says."""
    requests, replies = [], []

    class Models:
        def generate_content(self, **request):
            requests.append(request)
            answer = replies.pop(0) if replies else '{"status": "DONE"}'
            return types.SimpleNamespace(text=answer)

    monkeypatch.setattr(
        gemini, "client", lambda **_: types.SimpleNamespace(models=Models())
    )
    monkeypatch.setattr(gemini, "api_key", lambda: "made-up")
    monkeypatch.setattr(gemini, "_provider_rungs", lambda tier: ())
    monkeypatch.setattr(gemini, "_cooling", lambda model: False)
    return types.SimpleNamespace(requests=requests, replies=replies)


@pytest.mark.parametrize("think", [False, True, "light"])
def test_a_request_with_a_picture_reaches_the_model(sent, think):
    ask = screen_agent._make_ask(gemini.VISION_FAST)

    assert ask("rules", "what now?", [b"jpeg"], think=think) == '{"status": "DONE"}'

    (request,) = sent.requests
    assert request["contents"][0].inline_data.data == b"jpeg"
    assert request["contents"][1] == "what now?"
    assert request["config"].system_instruction == "rules"
    budget = request["config"].thinking_config
    assert (budget is None) if think is False else (budget.thinking_budget > 0)


def test_no_answer_from_thinking_is_asked_again_without_it(sent):
    sent.replies.append("")
    ask = screen_agent._make_ask(gemini.VISION_FAST)

    assert ask("rules", "what now?", [], think=True) == '{"status": "DONE"}'

    assert [r["config"].thinking_config is None for r in sent.requests] == [False, True]


def test_thinking_can_be_switched_off(sent):
    screen_agent._make_ask(gemini.VISION_FAST, thinking=False)("r", "p", [], think=True)

    assert sent.requests[0]["config"].thinking_config is None
