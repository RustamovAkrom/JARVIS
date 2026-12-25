"""The first start as a message to the interface, in one language."""

from __future__ import annotations

from collections.abc import Callable

from core import agreement
from core.ipc import messages as m
from core.region import home_country
from jarvis_core.model_guides import GUIDES, Guide
from jarvis_core.setup import SYSTEMS, running, this_system
from memory.translations import LANGUAGES

_CONTROLS = (
    (
        "ask",
        "Ask first",
        "JARVIS may control the computer and asks before it uses the mouse and keyboard.",
    ),
    ("off", "Off", "JARVIS answers and reads, and changes nothing."),
)


def fitting_model() -> str:
    """The largest everyday model that the memory of this computer holds."""
    import psutil

    memory = psutil.virtual_memory().total / 2**30
    return "qwen3:8b" if memory > 15 else "qwen3:4b" if memory > 7 else "qwen3:1.7b"


def offer(t: Callable[..., str], language: str, *, only_model: bool) -> m.SetupShown:
    found = running()
    return m.SetupShown(
        only_model=only_model,
        language=language,
        languages=[m.Choice(value=v, label=label) for v, label in LANGUAGES.items()],
        country=home_country(),
        system=this_system(),
        systems=[m.Choice(value=v, label=label) for v, label in SYSTEMS],
        models=[_model(t, one, one.id in found) for one in GUIDES],
        terms=[
            m.SetupTerm(title=t(title), text=t(text))
            for title, text in agreement.SECTIONS
        ],
        agree=t("I have read and agree to these terms."),
        controls=[
            m.SetupControl(value=value, label=t(label), help=t(help))
            for value, label, help in _CONTROLS
        ],
    )


def _model(t: Callable[..., str], one: Guide, found: bool) -> m.SetupModel:
    if one.local:
        consent = ""
    elif one.id == "gemini":
        consent = t("I consent to sending voice audio to Google Gemini.")
    else:
        consent = t(
            "I agree that the text of my requests, and what JARVIS reads for them, is sent to {name}.",
            name=t(one.name),
        )
    return m.SetupModel(
        id=one.id,
        name=t(one.name),
        note=t(one.note),
        local=one.local,
        found=found,
        key=one.key,
        link=one.link,
        link_name=t(one.link_name),
        address=one.address,
        steps=[t(step, model=fitting_model()) for step in one.steps],
        copy_text=f"ollama pull {fitting_model()}" if one.id == "ollama" else "",
        consent=consent,
    )
