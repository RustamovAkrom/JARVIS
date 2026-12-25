"""The models that a person can choose at the first start, and how to get there.

`id` is the entry of the same name in providers/llm_openai.py; "gemini" is not
there, it is JARVIS' own conversation with Gemini Live.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

_KEY_PAGE = "Open the page with the button below and sign in."
_NEW_KEY = "Create a new key there and copy it. It is shown only once."
_PASTE = "Paste it here and press Check. JARVIS picks a suitable model by itself."
_BALANCE = "A paid chat subscription does not include this access. Put a small balance on the account of the key page, and set a limit there."
_CHECK_LOCAL = "Press Check. JARVIS finds the model by itself."
_CONTEXT = "In the settings of the program set the context length to 16384 or more. With less, the model forgets the beginning of the request and does not find its tools."


@dataclass(frozen=True)
class Guide:
    id: str
    name: str
    note: str
    local: bool = False
    key: Literal["needed", "optional", "none"] = "needed"
    link: str = ""
    link_name: str = "Open the key page"
    address: str = ""  # shown, and can be changed, unless ""
    port: int = 0  # where its program answers on this computer
    steps: tuple[str, ...] = ()


GUIDES = (
    Guide(
        "gemini",
        "Google Gemini",
        "Hears and speaks by itself and answers soonest. Has a free plan.",
        link="https://aistudio.google.com/apikey",
        steps=(_KEY_PAGE, _NEW_KEY, "Paste it here and press Check."),
    ),
    Guide(
        "openai",
        "ChatGPT",
        "The models of OpenAI. Paid by use.",
        link="https://platform.openai.com/api-keys",
        steps=(_KEY_PAGE, _BALANCE, _NEW_KEY, _PASTE),
    ),
    Guide(
        "anthropic",
        "Claude",
        "The models of Anthropic. Paid by use.",
        link="https://platform.claude.com/settings/keys",
        steps=(_KEY_PAGE, _BALANCE, _NEW_KEY, _PASTE),
    ),
    Guide(
        "xai",
        "Grok",
        "The models of xAI. Paid by use.",
        link="https://console.x.ai/",
        steps=(_KEY_PAGE, _BALANCE, _NEW_KEY, _PASTE),
    ),
    Guide(
        "deepseek",
        "DeepSeek",
        "Inexpensive. Paid by use.",
        link="https://platform.deepseek.com/api_keys",
        steps=(_KEY_PAGE, _BALANCE, _NEW_KEY, _PASTE),
    ),
    Guide(
        "groq",
        "Groq",
        "Open models, very fast. Has a free plan.",
        link="https://console.groq.com/keys",
        steps=(_KEY_PAGE, _NEW_KEY, _PASTE),
    ),
    Guide(
        "openrouter",
        "OpenRouter",
        "Hundreds of models behind one key.",
        link="https://openrouter.ai/settings/keys",
        steps=(_KEY_PAGE, _NEW_KEY, _PASTE),
    ),
    Guide(
        "mistral",
        "Mistral",
        "European models. Paid by use.",
        link="https://console.mistral.ai/api-keys",
        steps=(_KEY_PAGE, _NEW_KEY, _PASTE),
    ),
    Guide(
        "custom",
        "Another service",
        "Any service that speaks the OpenAI format.",
        key="optional",
        address="https://",
        steps=(
            "Find the “base URL” in the documentation of the service. It often ends in /v1.",
            "Type it here, and the key, if the service wants one.",
            "Press Check. If the service has no list of models, type the name of the model too.",
        ),
    ),
    Guide(
        "ollama",
        "Ollama",
        "A model on this computer. Free, private, works without internet.",
        local=True,
        key="none",
        link="https://ollama.com/download",
        link_name="Download the program",
        port=11434,
        steps=(
            "Install Ollama and start it.",
            "Get a model that suits the memory of this computer: type “ollama pull {model}” in a terminal and wait until it is there. It is a few gigabytes.",
            _CONTEXT,
            _CHECK_LOCAL,
        ),
    ),
    Guide(
        "lmstudio",
        "LM Studio",
        "A model on this computer, chosen in a window. Free and private.",
        local=True,
        key="none",
        link="https://lmstudio.ai/download",
        link_name="Download the program",
        port=1234,
        steps=(
            "Install LM Studio, start it and download a model in it, for example Qwen3 8B.",
            _CONTEXT,
            "Open the Developer page and switch the server on.",
            _CHECK_LOCAL,
        ),
    ),
    Guide(
        "custom_local",
        "Another program",
        "llama.cpp, vLLM, Jan, or a computer in your home network.",
        local=True,
        key="optional",
        address="http://127.0.0.1:1337/v1",
        steps=(
            "Start the program with a model and switch its server on.",
            _CONTEXT,
            "Type its address here, and its key, if it wants one.",
            _CHECK_LOCAL,
        ),
    ),
)


def guide(id: str) -> Guide | None:
    return next((one for one in GUIDES if one.id == id), None)
