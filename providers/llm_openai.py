"""
One file, every OpenAI-compatible endpoint — local servers and hosted APIs alike.

WHY ONE FILE COVERS SO MANY
    Ollama, LM Studio, llama.cpp's server, vLLM, LocalAI, KoboldCpp, Jan and
    text-generation-webui all serve `/v1/chat/completions`, and so do OpenAI,
    Groq, DeepSeek, Mistral, xAI, OpenRouter, Together, Fireworks, Perplexity,
    Cerebras and DashScope. The difference between "a local model" and "somebody
    else's API" is a base URL and whether a key is sent.

    That is the single reason this folder is a handful of files rather than
    twenty, and why "run it on my own machine" and "use a different vendor" —
    two requests that sound unrelated — are answered by the same code.

NO NEW DEPENDENCY
    `httpx` is a hard dependency of `google-genai`, which this app cannot run
    without. So it is present on every machine that already runs the assistant,
    on every operating system, and nothing has to be installed to use this file.
    It is still checked with `find_spec` rather than assumed, because a provider
    that raises ImportError during discovery would take the panel down with it.

WHAT IS DELIBERATELY NOT HERE
    No language handling of any kind. Not a greeting, not a keyword, not a
    locale test. What language the assistant speaks is decided by the system
    prompt and the model, exactly as it is with Gemini today, and this file
    passes text through without inspecting it. A provider that recognised words
    would work in the languages its author happened to speak and quietly fail in
    every other one.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator
from importlib.util import find_spec
from typing import Any
from urllib.parse import urlsplit

from core import faults
from core.i18n import t

from .base import DEFAULT_CAPS, Field, FunctionCall
from .dialects import Dialect, Stream, for_chat, message_of

# ─────────────────────────────────────────────────────────────────────────────
#  Known endpoints — so nobody has to remember a port number
# ─────────────────────────────────────────────────────────────────────────────
# Local ones are written as 127.0.0.1 and NOT as localhost. That is not a style
# choice and it is the single most common way this feature fails on Windows:
# `localhost` resolves to ::1 before 127.0.0.1 there, Ollama and llama.cpp bind
# to the IPv4 loopback only, and the connection is refused or waits out the
# resolver before falling back. macOS and most Linux distributions happen to
# order it the other way, which is exactly why it gets shipped broken — it works
# on the developer's machine.
PRESETS: dict[str, str] = {
    "Ollama": "http://127.0.0.1:11434/v1",
    "LM Studio": "http://127.0.0.1:1234/v1",
    "llama.cpp server": "http://127.0.0.1:8080/v1",
    "vLLM": "http://127.0.0.1:8000/v1",
    "Jan": "http://127.0.0.1:1337/v1",
    "Google Gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "OpenAI": "https://api.openai.com/v1",
    "Anthropic": "https://api.anthropic.com/v1",
    "Groq": "https://api.groq.com/openai/v1",
    "DeepSeek": "https://api.deepseek.com/v1",
    "Mistral": "https://api.mistral.ai/v1",
    "xAI": "https://api.x.ai/v1",
    "OpenRouter": "https://openrouter.ai/api/v1",
    "Together": "https://api.together.xyz/v1",
    "Cerebras": "https://api.cerebras.ai/v1",
}

# ─────────────────────────────────────────────────────────────────────────────
#  The same list again, shaped for a person rather than for the code
# ─────────────────────────────────────────────────────────────────────────────
# WHY THIS EXISTS, AND IT IS NOT A DUPLICATE
#     One provider covering thirteen services is the right shape for the code —
#     it is why this file is 400 lines instead of five files of 400. It is the
#     WRONG shape for the panel, and that was found by watching somebody use it:
#     they wanted to run a model on their own machine, opened the dropdown, saw
#     one entry reading "OpenAI-compatible", and concluded the feature was not
#     there. Nobody looking for Ollama searches for the name of a protocol.
#
#     So the panel expands this list instead of showing the provider once.
#     `local` decides the wording the interface puts next to it, because "on
#     this computer" and "someone else's server" is the distinction people
#     actually care about — and the one with privacy consequences.
#
#     Everything here is a shortcut for filling in the address. Anybody with an
#     endpoint that is not on this list picks the last entry and types it.
# A budget applied to LOCAL entries only, and it comes from a measurement.
#
# This install declares 20 tools and 18,039 characters with no plugins enabled,
# and more with them. Reported from a real session on qwen3:8b over Ollama, on
# the CPU:
#
#     think  13.02s   first word 11.92s   275 chars
#     think   4.84s   first word  4.56s    50 chars
#
# Between 89 and 94 percent of the model's time was spent before the first word
# — that is prompt processing, not generation, and the tool declarations are the
# largest part of the prompt. Cutting to 14 tools / 12,000 characters keeps
# every tool that makes this assistant itself (schema.CORE_TOOLS decides the
# order) and removes a third of the prompt from every turn.
#
# Cloud entries get none of this: they process prompts on hardware where it does
# not show, and taking tools away from a capable model would be a loss for no
# gain. Anybody can change or clear it under MORE.
_LOCAL_BUDGET = {"max_tools": "14", "max_tool_chars": "12000"}

CATALOG = (
    {
        "id": "ollama",
        "label": "Ollama",
        "note": "on this computer · free",
        "local": True,
        "values": {"base_url": PRESETS["Ollama"], **_LOCAL_BUDGET},
    },
    {
        "id": "lmstudio",
        "label": "LM Studio",
        "note": "on this computer · free",
        "local": True,
        "values": {"base_url": PRESETS["LM Studio"], **_LOCAL_BUDGET},
    },
    {
        "id": "llamacpp",
        "label": "llama.cpp",
        "note": "on this computer · free",
        "local": True,
        "values": {"base_url": PRESETS["llama.cpp server"], **_LOCAL_BUDGET},
    },
    {
        "id": "vllm",
        "label": "vLLM",
        "note": "on this computer · free",
        "local": True,
        "values": {"base_url": PRESETS["vLLM"], **_LOCAL_BUDGET},
    },
    {
        "id": "jan",
        "label": "Jan",
        "note": "on this computer · free",
        "local": True,
        "values": {"base_url": PRESETS["Jan"], **_LOCAL_BUDGET},
    },
    {
        "id": "atomic_chat",
        "label": "Atomic Chat (Qwen 3.5)",
        "note": "OpenAI-compatible · local · Bearer token may be required",
        "local": True,
        "custom_endpoint": True,
        "values": {
            "base_url": "http://127.0.0.1:1337/v1",
            "model": "ggml-org/Qwen3_5-4B-Q4_K_M",
            **_LOCAL_BUDGET,
        },
    },
    {
        "id": "custom_local",
        "label": "Custom local endpoint",
        "note": "OpenAI-compatible · your computer · manual model or REFRESH",
        "local": True,
        "custom_endpoint": True,
        "values": {
            "base_url": "http://127.0.0.1:1337/v1",
            "model": "",
            **_LOCAL_BUDGET,
        },
    },
    {
        # As a model that only thinks. By voice, all in one, it is Gemini Live.
        "id": "gemini",
        "label": "Google Gemini",
        "note": "cloud · free tier · uses the Gemini key you already have",
        "local": False,
        "values": {"base_url": PRESETS["Google Gemini"]},
    },
    {
        "id": "groq",
        "label": "Groq",
        "note": "cloud · very fast · free tier",
        "local": False,
        "values": {"base_url": PRESETS["Groq"]},
    },
    {
        "id": "openai",
        "label": "OpenAI",
        "note": "cloud · needs a key",
        "local": False,
        "values": {"base_url": PRESETS["OpenAI"]},
    },
    {
        "id": "anthropic",
        "label": "Anthropic (Claude)",
        "note": "cloud · needs a key",
        "local": False,
        "values": {"base_url": PRESETS["Anthropic"]},
    },
    {
        "id": "deepseek",
        "label": "DeepSeek",
        "note": "cloud · needs a key",
        "local": False,
        "values": {"base_url": PRESETS["DeepSeek"]},
    },
    {
        "id": "mistral",
        "label": "Mistral",
        "note": "cloud · needs a key",
        "local": False,
        "values": {"base_url": PRESETS["Mistral"]},
    },
    {
        "id": "xai",
        "label": "xAI (Grok)",
        "note": "cloud · needs a key",
        "local": False,
        "values": {"base_url": PRESETS["xAI"]},
    },
    {
        "id": "openrouter",
        "label": "OpenRouter",
        "note": "cloud · many models behind one key",
        "local": False,
        "values": {"base_url": PRESETS["OpenRouter"]},
    },
    {
        "id": "together",
        "label": "Together",
        "note": "cloud · needs a key",
        "local": False,
        "values": {"base_url": PRESETS["Together"]},
    },
    {
        "id": "cerebras",
        "label": "Cerebras",
        "note": "cloud · needs a key",
        "local": False,
        "values": {"base_url": PRESETS["Cerebras"]},
    },
    {
        "id": "custom",
        "label": "Something else",
        "note": "type the address yourself",
        "local": False,
        "values": {},
    },
)


def _normalise(url: str) -> str:
    """Whatever the user pasted, turned into a base URL that works.

    Three things get fixed, all of them things people actually type:
      * `localhost` -> `127.0.0.1`, for the Windows resolver reason above.
      * A missing scheme, because "192.168.1.40:11434" is what a person writes.
      * A missing or duplicated `/v1`, because half the setup guides include it
        and half do not, and `.../v1/v1/chat/completions` is a 404 that reads
        like the server is down.
    """
    url = (url or "").strip().rstrip("/")
    if not url:
        return ""
    if "://" not in url:
        url = "http://" + url
    scheme, _, rest = url.partition("://")
    host, slash, path = rest.partition("/")
    if host.split(":")[0].lower() == "localhost":
        port = host.partition(":")[2]
        host = "127.0.0.1" + (f":{port}" if port else "")
    url = f"{scheme}://{host}{slash}{path}".rstrip("/")
    # Only append /v1 when there is no path at all. An endpoint served under a
    # prefix (a reverse proxy, OpenRouter's /api/v1) must be left alone.
    if not path:
        url += "/v1"
    return url


def validate_endpoint(url: str, *, require_local: bool = False) -> str:
    """Return a normalized OpenAI-compatible endpoint or raise ValueError."""
    raw = (url or "").strip()
    if "://" in raw and raw.split("://", 1)[0].lower() not in ("http", "https"):
        raise ValueError("Use an http:// or https:// endpoint with a host name.")
    normalized = _normalise(url)
    if not normalized:
        raise ValueError("Enter an endpoint address.")
    try:
        parts = urlsplit(normalized)
        _ = parts.port  # Force validation of malformed/out-of-range ports.
    except ValueError as exc:
        raise ValueError("The endpoint address or port is invalid.") from exc
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("Use an http:// or https:// endpoint with a host name.")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError(
            "Do not include credentials, query strings, or fragments in the endpoint."
        )
    if require_local and not _is_own_hardware(normalized):
        raise ValueError(
            "Offline custom endpoints must use localhost, a private IP, or a .local/.lan host."
        )
    return normalized


def _int_or(value, default):
    """A number out of a settings field, where "" and "0" both mean "not set".

    The panel writes 0 into a numeric field nobody filled in, so an explicit
    zero and an untouched box look the same in the stored settings. Reading both
    as "decide for me" is the useful interpretation: somebody who genuinely
    wants every tool offered to a local model types a large number, which is a
    thing they can see they did."""
    try:
        n = int(str(value).strip())
    except (TypeError, ValueError):
        return default
    return n if n > 0 else default


def _is_own_hardware(url: str) -> bool:
    """Is this model running on a machine the user owns?

    Loopback, and also the private address ranges — because "my own model" very
    often means Ollama on the desktop in the next room, reached from a laptop.
    That machine has the same CPU-bound prompt processing as this one, so it
    wants the same budget; a hosted endpoint does not.
    """
    host = url.partition("://")[2].partition("/")[0].partition(":")[0].lower()
    if host in ("localhost", "::1") or host.startswith("127."):
        return True
    if host.endswith(".local") or host.endswith(".lan"):
        return True
    parts = host.split(".")
    if len(parts) == 4 and all(p.isdigit() for p in parts):
        a, b = int(parts[0]), int(parts[1])
        return a == 10 or (a == 192 and b == 168) or (a == 172 and 16 <= b <= 31)
    return False


def _is_loopback(url: str) -> bool:
    host = url.partition("://")[2].partition("/")[0].partition(":")[0].lower()
    return host in ("127.0.0.1", "::1", "localhost") or host.startswith("127.")


# ─────────────────────────────────────────────────────────────────────────────
#  Message and tool-call plumbing
# ─────────────────────────────────────────────────────────────────────────────
def parts_to_openai(parts: list) -> Any:
    """Gemini `parts` -> an OpenAI message `content`.

    The app builds image payloads as `{"inline_data": {"mime_type", "data"}}`,
    with the data already base64 — see `_flush_pending_vision` in main.py and
    `_to_live_parts` in core/gemini.py. OpenAI wants the same bytes as a data
    URI, so this is a reshape rather than a re-encode.

    Text-only content is returned as a bare string, not a one-element list.
    Several local servers accept only the string form for plain text, and every
    server accepts it, so it is the safer of the two shapes.
    """
    out: list[dict] = []
    texts: list[str] = []
    for p in parts or []:
        if isinstance(p, str):
            texts.append(p)
            out.append({"type": "text", "text": p})
            continue
        if not isinstance(p, dict):
            # An SDK Part object.
            blob = getattr(p, "inline_data", None)
            if blob is not None:
                data = getattr(blob, "data", None)
                mime = getattr(blob, "mime_type", None) or "image/png"
                if isinstance(data, bytes):
                    import base64

                    data = base64.b64encode(data).decode("ascii")
                out.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime};base64,{data}"},
                    }
                )
                continue
            txt = getattr(p, "text", None)
            if txt:
                texts.append(txt)
                out.append({"type": "text", "text": txt})
            continue
        if "text" in p:
            texts.append(p["text"])
            out.append({"type": "text", "text": p["text"]})
        elif "inline_data" in p:
            blob = p["inline_data"]
            data = blob.get("data")
            mime = blob.get("mime_type") or "image/png"
            if isinstance(data, bytes):
                import base64

                data = base64.b64encode(data).decode("ascii")
            out.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime};base64,{data}"},
                }
            )

    if len(out) == len(texts):
        return "\n".join(texts)
    return out


class _ToolCallBuffer:
    """Reassembles tool calls that arrive in fragments.

    A streamed tool call does not come as one object. The name arrives in one
    delta, the arguments in a dozen more, each tagged with an `index`, and a
    burst can carry two calls interleaved. Concatenating without honouring the
    index produces one call with two names welded together — which then fails to
    match any tool and looks like the model hallucinated.
    """

    def __init__(self) -> None:
        self._slots: dict[int, dict] = {}

    def feed(self, deltas: list) -> None:
        for d in deltas or []:
            idx = d.get("index") or 0
            # Some number every call 0 and tell them apart only by the id.
            have = self._slots.get(idx)
            if have and have["id"] and d.get("id") and d["id"] != have["id"]:
                same = [i for i, one in self._slots.items() if one["id"] == d["id"]]
                idx = same[0] if same else max(self._slots) + 1
            slot = self._slots.setdefault(
                idx, {"id": "", "name": "", "args": "", "extra": {}}
            )
            if d.get("extra_content"):
                slot["extra"] = d["extra_content"]
            if d.get("id"):
                slot["id"] = d["id"]
            fn = d.get("function") or {}
            if fn.get("name"):
                slot["name"] += fn["name"]
            if fn.get("arguments"):
                slot["args"] += fn["arguments"]

    def drain(self) -> list[FunctionCall]:
        calls = []
        for idx in sorted(self._slots):
            slot = self._slots[idx]
            if not slot["name"]:
                continue
            raw = slot["args"].strip() or "{}"
            try:
                args = json.loads(raw)
            except Exception:
                # A model that emits invalid JSON is common enough that dropping
                # the call is the wrong answer: the tool name is usually right
                # and the arguments usually salvageable. Try the largest object
                # in the string before giving up on the call entirely.
                args = {}
                if "{" in raw and "}" in raw:
                    try:
                        args = json.loads(raw[raw.find("{") : raw.rfind("}") + 1])
                    except Exception:
                        args = {}
            if not isinstance(args, dict):
                args = {"value": args}
            calls.append(
                FunctionCall(
                    id=slot["id"] or f"call_{idx}",
                    name=slot["name"],
                    args=args,
                    extra=slot["extra"],
                )
            )
        self._slots.clear()
        return calls


# ─────────────────────────────────────────────────────────────────────────────
#  The provider
# ─────────────────────────────────────────────────────────────────────────────
class OpenAICompatLLM:
    """Speaks to anything that serves /v1/chat/completions."""

    def __init__(self, cfg: dict):
        import httpx  # inside the factory path — never at module scope

        self._httpx = httpx
        self.base = _normalise(cfg.get("base_url") or "")
        self.model = (cfg.get("model") or "").strip()
        self.key = (cfg.get("api_key") or "").strip()
        # An own computer may read a long request for minutes before it answers.
        own = _is_own_hardware(self.base)
        self.timeout = float(cfg.get("timeout") or (180.0 if own else 60.0))
        self.dialect = Dialect(
            self.base, own, thinks=str(cfg.get("think") or "") in ("1", "True", "true")
        )

        # A budget on a model running on your own hardware, unless the user
        # chose one themselves.
        #
        # It used to live only in the catalog's preset values, which are applied
        # when a service is PICKED in the panel. Anybody who had already set up
        # Ollama before the budget existed never received it — measured on this
        # install, 20 tools and 18,039 characters instead of 14 and 11,871, on
        # every turn, which is most of a fourteen-second wait for the first word.
        # A default that only reaches new installs is not a default.
        #
        # Hosted endpoints get none of it: they process prompts on hardware
        # where this does not show, and taking tools away from a capable model
        # is a loss for no gain.
        max_tools = _int_or(cfg.get("max_tools"), None)
        max_chars = _int_or(cfg.get("max_tool_chars"), None)
        if _is_own_hardware(self.base) and max_tools is None and max_chars is None:
            max_tools = int(_LOCAL_BUDGET["max_tools"])
            max_chars = int(_LOCAL_BUDGET["max_tool_chars"])

        self.caps = dict(DEFAULT_CAPS)
        self.caps.update(
            {
                "tools": bool(cfg.get("tools", True)),
                "tool_format": "openai",
                "vision": bool(cfg.get("vision", False)),
                "max_tools": max_tools,
                "max_tool_chars": max_chars,
            }
        )

        # A proxy configured for the whole machine must not be used to reach a
        # server on that same machine. On a corporate Windows or macOS setup
        # HTTP_PROXY is often set globally, and httpx honours it by default, so
        # a request to 127.0.0.1 is handed to a proxy that refuses it. The
        # symptom is a timeout that looks exactly like "Ollama is not running",
        # which sends people to reinstall a server that was working the whole
        # time.
        self._trust_env = not _is_loopback(self.base)
        # Which model the stored vision answer was measured on. A cached "no"
        # from qwen3 must not silently disable a llava the user switched to.
        self._vision_known = (
            str(cfg.get("vision_model") or "").strip()
            if cfg.get("vision_model")
            else ""
        )
        if self._vision_known and self._vision_known != self.model:
            self._vision_known = ""

    # -- headers ------------------------------------------------------------
    def _headers(self) -> dict:
        h = {"Content-Type": "application/json", **self.dialect.headers()}
        if self.key:
            h["Authorization"] = f"Bearer {self.key}"
        return h

    def _body(
        self,
        messages: list[dict],
        tools: list[dict] | None,
        stream: bool,
        temperature: float | None,
    ) -> dict:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": stream,
        }
        if tools and self.caps["tools"]:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        if temperature is not None:
            body["temperature"] = temperature
        return self.dialect.shape(body)

    def _next_try(self, r, detail: str, body: dict, tries: int) -> float | None:
        """How long to wait before sending it once more; None gives up."""
        if tries < 5 and self.dialect.learn(r.status_code, detail, body):
            if self.dialect.no_tools:
                self.caps["tools"] = False
            return 0.0
        busy = r.status_code in (429, 500, 502, 503, 529) and not _unpaid(detail)
        if busy and tries == 0:
            try:
                wait = float(r.headers.get("retry-after") or 1.0)
            except ValueError:
                wait = 1.0
            return wait if wait <= 3.0 else None
        return None

    # -- one-shot, synchronous: this is what core/gemini.py's ladder uses ----
    def complete(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        *,
        timeout: float | None = None,
        temperature: float | None = None,
    ) -> tuple[str, list[FunctionCall]]:
        """Text and any tool calls. Raises on failure so the ladder can read the
        error, classify it and rest this rung exactly as it rests a Gemini one."""
        try:
            with self._httpx.Client(
                timeout=timeout or self.timeout, trust_env=self._trust_env
            ) as cl:
                for tries in range(7):
                    body = self._body(messages, tools, False, temperature)
                    r = cl.post(
                        f"{self.base}/{self.dialect.path(body)}",
                        headers=self._headers(),
                        json=body,
                    )
                    if r.status_code < 400:
                        break
                    # A busy service is the affair of the ladder above.
                    if not self.dialect.learn(r.status_code, r.text, body):
                        raise RuntimeError(f"{r.status_code} {_terse(r.text)}")
                self.caps["tools"] = self.caps["tools"] and not self.dialect.no_tools
                data = r.json()
        except Exception as e:
            raise _with_address(e, self.base) from None

        msg = message_of(data)
        text = msg.get("content") or ""
        buf = _ToolCallBuffer()
        buf.feed(
            [{"index": i, **tc} for i, tc in enumerate(msg.get("tool_calls") or [])]
        )
        return text, buf.drain()

    # -- streaming, async: this is what the pipeline engine will use ---------
    async def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        *,
        stream: bool = True,
        temperature: float | None = None,
    ) -> AsyncIterator[dict]:
        """Yields {"text": ...} as it arrives and one {"tool_calls": [...]} at
        the end. Streaming is what lets speech start before the sentence is
        finished; a server that cannot stream still works, it just answers all
        at once."""
        # Not wrapped with the address here: the streaming path is only used by
        # the pipeline engine, which names the provider and its target itself —
        # see providers/engine_pipeline._report. `complete()` IS wrapped, because
        # its caller is core/gemini.py's ladder, which has no such context.
        async with self._httpx.AsyncClient(
            timeout=self.timeout, trust_env=self._trust_env
        ) as cl:
            for tries in range(7):
                body = self._body(messages, tools, stream, temperature)
                async with cl.stream(
                    "POST",
                    f"{self.base}/{self.dialect.path(body)}",
                    headers=self._headers(),
                    json=body,
                ) as r:
                    if r.status_code < 400:
                        async for event in self._answer(r, stream):
                            yield event
                        return
                    detail = (await r.aread()).decode("utf-8", "replace")
                    wait = self._next_try(r, detail, body, tries)
                    if wait is None:
                        raise RuntimeError(f"{r.status_code} {_terse(detail)}")
                await asyncio.sleep(wait)
        raise RuntimeError("the service refused every form of the request")

    async def _answer(self, r, stream: bool) -> AsyncIterator[dict]:
        buf, thoughts = _ToolCallBuffer(), []
        # A server that does not stream sends one plain document.
        if not stream or "json" in r.headers.get("content-type", ""):
            deltas = [message_of(json.loads(await r.aread()))]
            for i, call in enumerate(deltas[0].get("tool_calls") or ()):
                call.setdefault("index", i)
        else:
            deltas = None
        reader = Stream()

        async def parts():
            if deltas is not None:
                yield deltas[0]
                return
            async for line in r.aiter_lines():
                if line.startswith("data:"):
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        return
                    yield reader.read(payload)

        async for delta in parts():
            if delta.get("reasoning_content"):
                thoughts.append(delta["reasoning_content"])
            if delta.get("content"):
                yield {"text": delta["content"]}
            if delta.get("tool_calls"):
                buf.feed(delta["tool_calls"])
        if thoughts and self.dialect.returns_thoughts:
            yield {"thoughts": "".join(thoughts)}
        calls = buf.drain()
        if calls:
            yield {"tool_calls": calls}

    # -- for the settings panel ---------------------------------------------
    def models(self, timeout: float = 8.0) -> list[str]:
        """What this endpoint offers, so the panel can present a list instead of
        asking someone to type a model name exactly right."""
        with self._httpx.Client(timeout=timeout, trust_env=self._trust_env) as cl:
            r = cl.get(
                f"{self.base}/models",
                headers=self._headers(),
                params=self.dialect.list_query,
            )
            r.raise_for_status()
            data = r.json()
        rows = data.get("data") if isinstance(data, dict) else data
        return for_chat(sorted({str(m.get("id")) for m in (rows or []) if m.get("id")}))

    # A 1x1 transparent PNG — 68 bytes, the smallest thing that is a real image.
    _PIXEL = (
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk"
        "YPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
    )

    def can_see(self, timeout: float = 25.0) -> bool:
        """Whether this model accepts an image. ASKED, not guessed.

        The first version of the panel put the question to the user — a
        checkbox reading "This model can see images" — which is the wrong person
        to ask. Somebody who has just installed a model does not necessarily
        know whether it is multimodal, the answer is different for every tag of
        the same family, and getting it wrong is not harmless: say yes and the
        screen tool is offered to a model that will reject the request; say no
        and the assistant is told it has no eyes when it does.

        Guessing from the name was the other option and it is worse than it
        looks — `llava`, `-vl`, `vision`, `moondream`, `minicpm-v`, `pixtral`,
        `gemma3`, `internvl` and a dozen more, each with exceptions, and a list
        that is wrong the week after it is written.

        So the endpoint is asked. One tiny image, one word back. A model that
        cannot take one says so, in an error, immediately.
        """
        try:
            self.complete(
                [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": "Reply with one word: ok"},
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/png;base64,{self._PIXEL}"
                                },
                            },
                        ],
                    }
                ],
                timeout=timeout,
            )
            return True
        except Exception:
            return False

    def ensure_vision_known(self, save=None) -> bool:
        """Find out whether this model can see, once, and remember the answer.

        WHY THIS IS NOT LEFT TO THE TEST BUTTON
            Pressing TEST answers it, and most people will never press TEST. They
            will pick Ollama, pick a model, and start talking — and a model that
            CAN see would spend the whole session being told it has no eyes,
            with the screen and camera tools withheld and no sign anything was
            wrong. A capability the assistant guesses conservatively about is a
            capability it does not have.

            So it is measured on the first connect instead, in about a second,
            and written back to the settings. Every later session reads the
            stored answer and costs nothing.

        The answer is stored WITH the model it was measured on. Changing the
        model in Ollama from qwen3 to llava changes the answer, and a cached
        "no" would quietly disable vision for a model that has it.
        """
        if self._vision_known == self.model:
            return bool(self.caps.get("vision"))
        seen = self.can_see()
        self.caps["vision"] = seen
        self._vision_known = self.model
        if save is not None:
            try:
                save({"vision": "1" if seen else "", "vision_model": self.model})
            except Exception:
                pass
        return seen

    def probe(self, check_vision: bool = True) -> tuple[bool, str]:
        """Reachable and usable? Returns (ok, one line to show the user).

        The message says what to do, not what went wrong in protocol terms: the
        person reading it is trying to get a model working, not debug HTTP.
        """
        if not self.base:
            return False, t("No address set.")
        if not self.model:
            return False, t("No model chosen.")
        import time

        t0 = time.monotonic()
        try:
            text, _ = self.complete(
                [{"role": "user", "content": "Reply with the single word: ok"}],
                timeout=20.0,
            )
        except Exception as e:
            return False, faults.of("llm", e, self).text

        took = time.monotonic() - t0
        note = ""
        if check_vision:
            self._vision_known = ""  # TEST always re-measures
            seen = self.ensure_vision_known()
            note = " " + (t("It sees pictures.") if seen else t("It reads text only."))
        return True, t("Answered in {seconds} s.", seconds=f"{took:.1f}") + note


def _unpaid(text: str) -> bool:
    """No credit is not "try again later", though both are often a 429."""
    return bool(
        re.search(r"insufficient|billing|credit|payment|quota", text, re.IGNORECASE)
    )


def _with_address(exc: Exception, base: str) -> Exception:
    """The same failure, carrying the address it happened at.

    httpx says "All connection attempts failed" and names no host, which in a
    pipeline with three services in it is not enough to act on — it reads the
    same whether a local model server is down or a hosted voice is unreachable.
    The exception type is preserved so anything classifying it still can."""
    text = " ".join(str(exc).split())
    if base and base not in text:
        text = f"{text} (at {base})" if text else f"could not reach {base}"
    try:
        return type(exc)(text)
    except Exception:
        # Some exception types will not take a plain message.
        return RuntimeError(f"{type(exc).__name__}: {text}")


def _terse(text: str, limit: int = 160) -> str:
    """A server's error body, reduced to something a person can read.

    Local servers return HTML error pages and hosted ones return nested JSON;
    both are hundreds of characters of nothing when they reach a log line.
    """
    text = " ".join((text or "").split())
    try:
        obj = json.loads(text)
        if isinstance(obj, list) and obj:  # Google sends a list of one
            obj = obj[0]
        if isinstance(obj, dict):
            err = obj.get("error", obj)
            if isinstance(err, dict):
                text = str(err.get("message") or err)
            else:
                text = str(err)
    except Exception:
        pass
    return text[:limit] + ("..." if len(text) > limit else "")


def _make(cfg: dict) -> OpenAICompatLLM:
    return OpenAICompatLLM(cfg)


PROVIDER = {
    "id": "openai_compat",
    "kind": "llm",
    "label": "OpenAI-compatible",
    "hint": "Ollama · LM Studio · llama.cpp · vLLM · Groq · DeepSeek · OpenRouter · OpenAI",
    # httpx ships with google-genai, so this is always true — checked anyway,
    # because a provider must never raise during discovery.
    "requires": ("httpx",),
    "install": "httpx",
    # What the panel lists instead of this provider's own name. See CATALOG.
    "catalog": CATALOG,
    "needs": (
        Field(
            "base_url",
            "Address",
            kind="choice",
            choices=tuple(PRESETS.values()),
            default=PRESETS["Ollama"],
            hint="A preset, or any address serving /v1/chat/completions",
        ),
        # A choice rather than free text, even though the list starts empty:
        # LIST fills it from the endpoint itself, and the panel keeps a choice
        # field typeable so an unlisted model can still be entered. Declared as
        # plain text it rendered as a box LIST had nothing to populate.
        Field(
            "model",
            "Model",
            kind="choice",
            choices=(),
            hint="Select REFRESH to load models from this server",
        ),
        Field(
            "api_key",
            "API key",
            kind="secret",
            required=False,
            hint="If this local server requires a token, enter it here.",
        ),
        # Filled in by TEST, not asked. The user is the wrong person to ask
        # whether a model is multimodal — see OpenAICompatLLM.can_see. Kept as a
        # field so the answer is stored and so somebody who knows better can
        # override it under MORE.
        Field(
            "vision",
            "Can see images",
            kind="bool",
            default=False,
            required=False,
            advanced=True,
            hint="Set automatically when you press TEST",
        ),
        Field(
            "think",
            "Think before answering",
            kind="bool",
            default=False,
            required=False,
            advanced=True,
            hint="Better for hard questions, but every answer comes later",
        ),
        Field(
            "max_tools",
            "Tool limit",
            kind="number",
            default=0,
            required=False,
            advanced=True,
            hint="0 = no limit. Small models choose badly past about 12",
        ),
        Field(
            "max_tool_chars",
            "Tool prompt limit",
            kind="number",
            default=0,
            required=False,
            advanced=True,
            hint="0 = no limit. Characters of tool descriptions sent each  turn",
        ),
    ),
    "caps": {"tools": True, "tool_format": "openai"},
    "factory": _make,
}


def available() -> bool:
    """True when this provider can be built. Uses find_spec, which answers
    'is it installed' without executing the module."""
    return all(find_spec(m) is not None for m in PROVIDER["requires"])
