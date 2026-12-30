"""How services that all speak "OpenAI" differ from each other.

Every one of these differences ends a conversation with an HTTP 400 when it is
not known. What a service documents is prepared here; what it only says in its
refusal is learned by `Dialect.learn`, and the request is sent again without it.
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlsplit

# Fields that some model refuses and none needs.
_SPARE = ("temperature", "tool_choice", "thinking", "reasoning_effort")
_GEMINI = "generativelanguage.googleapis.com"
_NOT_CHAT = re.compile(
    r"embed|whisper|tts|audio|realtime|transcri|speech|moderation|dall-e|image"
    r"|imagine|sora|video|rerank|guard|babbage|davinci|-instruct-0914|computer-use"
    r"|deep-research|search-api|search-preview|ocr|codex|multi-agent"
    r"|\blive\b|\bveo\b|lyria|robotics|\baqa\b|nano-banana",
    re.IGNORECASE,
)
# The first pattern that fits decides, and in it the newest version. Everyday
# models: a voice assistant is judged by how soon it answers.
_PREFERRED = {
    _GEMINI: (r"gemini-[\d.]+-flash$", r"gemini-flash-latest$", r"gemini-.*flash"),
    "api.openai.com": (r"^gpt-[\d.]+-terra$", r"^gpt-[\d.]+-luna$", r"^gpt-.*-mini$"),
    "api.anthropic.com": (r"^claude-sonnet-", r"^claude-haiku-"),
    "api.x.ai": (r"^grok-[\d.]+$", r"^grok-.*non-reasoning", r"^grok-"),
    "api.deepseek.com": (r"flash$", r"chat$"),
    "api.groq.com": (r"gpt-oss-120b$", r"llama.*versatile$"),
    "api.mistral.ai": (r"^mistral-medium-latest$", r"^mistral-small-latest$"),
    "openrouter.ai": (r"^openrouter/auto$",),
}
# On an own computer: families that can call tools.
_LOCAL_PREFERRED = (
    r"qwen\d",
    r"gpt-oss",
    r"llama-?[34]",
    r"mistral|ministral",
    r"gemma",
)


def host_of(base: str) -> str:
    try:
        return (urlsplit(base).hostname or "").lower()
    except ValueError:
        return ""


def for_chat(models: list[str]) -> list[str]:
    """Without those that only draw, listen or speak; all, if none is left."""
    return [one for one in models if not _NOT_CHAT.search(one)] or models


def _newest(name: str) -> tuple:
    # 4.20 is older than 4.7, and 4-20 is not a fraction.
    # Of two alike the one that JARVIS gave more room, see core/local_models.py.
    mine = name.startswith("jarvis-")
    numbers = tuple(float(n) for n in re.findall(r"\d+(?:\.\d+)?", name))
    return numbers, mine, -len(name)


def recommended(base: str, models: list[str]) -> str:
    """The model to begin with, or "" when there is none."""
    found = for_chat(models)
    for pattern in _PREFERRED.get(host_of(base), _LOCAL_PREFERRED):
        if fitting := [one for one in found if re.search(pattern, one, re.IGNORECASE)]:
            return max(fitting, key=_newest)
    return found[0] if found else ""


class Dialect:
    def __init__(self, base: str, own_hardware: bool, thinks: bool = False) -> None:
        self.host = host_of(base)
        self._thinks = thinks
        self._ollama = own_hardware and ":11434" in base
        self.responses = False  # tools only through /responses
        self.no_tools = False
        self._refused: set[str] = set()
        # DeepSeek refuses a conversation in which its own thoughts are missing.
        # On an own computer they would only fill the memory of the model.
        self.returns_thoughts = not own_hardware

    def headers(self) -> dict[str, str]:
        # Its list of models is not of the OpenAI kind and wants the version.
        if self.host == "api.anthropic.com":
            return {"anthropic-version": "2023-06-01"}
        return {}

    @property
    def list_query(self) -> dict[str, int]:
        return {"limit": 1000} if self.host == "api.anthropic.com" else {}

    def shape(self, body: dict) -> dict:
        # It thinks before every answer, unless it is told not to.
        if self.host == "api.deepseek.com" and not self._thinks:
            body["thinking"] = {"type": "disabled"}
        # The models of Ollama think for half a minute before a greeting, and
        # those of Google cannot be told to leave it, only to keep it short.
        if self._ollama and not self._thinks:
            body["reasoning_effort"] = "none"
        if self.host == _GEMINI and not self._thinks:
            body["reasoning_effort"] = "low"
        if self.no_tools:
            body.pop("tools", None)
            body.pop("tool_choice", None)
        for name in self._refused:
            body.pop(name, None)
        return to_responses(body) if self.responses and body.get("tools") else body

    def path(self, body: dict) -> str:
        return "responses" if "input" in body else "chat/completions"

    def learn(self, status: int, answer: str, body: dict) -> bool:
        """Whether the same request can be sent again, in another form."""
        if status not in (400, 404, 422):
            return False
        said = answer.lower()
        if (
            not self.responses
            and body.get("tools")
            and ("/responses" in said or "responses api" in said)
        ):
            self.responses = True
            return True
        for name in _SPARE:
            words = "reasoning|think" if name == "reasoning_effort" else rf"\b{name}\b"
            if name in body and re.search(words, said):
                self._refused.add(name)
                return True
        if (
            body.get("tools")
            and re.search(r"\btools?\b|function.call", said)
            and re.search(r"not support|unsupported|not available|no endpoints", said)
        ):
            self.no_tools = True
            return True
        return False


# ── the Responses form ───────────────────────────────────────────────────────


def to_responses(body: dict) -> dict:
    """A Chat Completions request in the form of the Responses API."""
    told, items = [], []
    for message in body["messages"]:
        role, content = message["role"], message.get("content")
        if role == "system":
            told.append(content or "")
        elif role == "tool":
            items.append(
                {
                    "type": "function_call_output",
                    "call_id": message["tool_call_id"],
                    "output": content or "",
                }
            )
        else:
            if content:
                items.append({"role": role, "content": _content(content)})
            for call in message.get("tool_calls") or ():
                items.append(
                    {
                        "type": "function_call",
                        "call_id": call["id"],
                        "name": call["function"]["name"],
                        "arguments": call["function"]["arguments"],
                    }
                )
    new: dict[str, Any] = {
        "model": body["model"],
        "input": items,
        "stream": body.get("stream", False),
        "store": False,  # nothing of the conversation is kept there
        "tools": [
            {"type": "function", "strict": False, **tool["function"]}
            for tool in body["tools"]
        ],
    }
    if told:
        new["instructions"] = "\n\n".join(told)
    if "temperature" in body:
        new["temperature"] = body["temperature"]
    return new


def _content(content: Any) -> Any:
    if isinstance(content, str):
        return content
    return [
        {"type": "input_image", "image_url": part["image_url"]["url"]}
        if part["type"] == "image_url"
        else {"type": "input_text", "text": part["text"]}
        for part in content
    ]


def _call(item: dict) -> dict:
    return {
        "id": item.get("call_id") or item.get("id") or "",
        "function": {
            "name": item.get("name") or "",
            "arguments": item.get("arguments") or "",
        },
    }


def message_of(data: dict) -> dict:
    """The answer of either form as a Chat Completions message."""
    if "output" not in data:
        return ((data.get("choices") or [{}])[0]).get("message") or {}
    said, calls = [], []
    for item in data["output"] or ():
        if item.get("type") == "function_call":
            calls.append(_call(item))
        for part in item.get("content") or ():
            if part.get("type") == "output_text":
                said.append(part.get("text") or "")
    return {"content": "".join(said), "tool_calls": calls}


class Stream:
    """Turns the lines of either form into Chat Completions deltas."""

    def __init__(self) -> None:
        self._calls = 0

    def read(self, payload: str) -> dict:
        try:
            event = json.loads(payload)
        except ValueError:
            return {}  # a sign of life that is not JSON must not end the answer
        if not isinstance(event, dict):
            return {}
        kind = event.get("type") or ""
        if event.get("error") or kind in ("error", "response.failed"):
            # It can come after a 200, in the middle of an answer.
            wrong = event.get("error") or (event.get("response") or {}).get("error")
            text = wrong.get("message") if isinstance(wrong, dict) else wrong
            raise RuntimeError(
                str(text or event.get("message") or "the answer broke off")
            )
        if kind == "response.output_text.delta":
            return {"content": event.get("delta") or ""}
        if kind == "response.output_item.done":
            item = event.get("item") or {}
            if item.get("type") == "function_call":
                self._calls += 1
                return {"tool_calls": [{"index": self._calls - 1, **_call(item)}]}
            return {}
        return ((event.get("choices") or [{}])[0]).get("delta") or {}
