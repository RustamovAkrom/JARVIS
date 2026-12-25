"""The first start as a message to the interface, in one language."""

from __future__ import annotations

from collections.abc import Callable

from core import agreement
from core.ipc import messages as m
from core.region import home_country
from jarvis_core.model_guides import GUIDES, Guide
from jarvis_core.setup import SYSTEMS, running, this_system
from memory.translations import LANGUAGES

# What each choice means, row by row. tests/test_first_setup.py holds every row
# against core/tool_policy, so that nothing is promised here that is not so.
# Icon, title, text, and the access with "off", "ask" and "on".
RIGHTS = (
    (
        "eye",
        "Look and find out",
        "Search the internet, read files you name, look at the screen when you ask.",
        ("yes", "yes", "yes"),
    ),
    (
        "monitor",
        "Open programs and sites",
        "Also volume, brightness, play and pause.",
        ("no", "yes", "yes"),
    ),
    (
        "file",
        "Create and change files",
        "Write documents, rename and move files. The last change can be undone.",
        ("no", "yes", "yes"),
    ),
    (
        "hand",
        "Mouse, keyboard and clipboard",
        "Click, type and paste in your programs, as if you did it.",
        ("no", "asks", "yes"),
    ),
    (
        "shield",
        "Send, delete, close, shut down",
        "Messages to people, deleting files, closing programs, turning the computer off.",
        ("no", "asks", "asks"),
    ),
)
_CONTROLS = (
    (
        "ask",
        "Ask first",
        "JARVIS works for you, and asks before it takes the mouse and keyboard.",
        "",
    ),
    (
        "on",
        "Allow everything",
        "JARVIS does not ask for the mouse and keyboard, for one hour. Then it asks first again. You can allow another hour in the settings.",
        "I understand: for an hour JARVIS clicks, types and pastes in my programs without asking.",
    ),
    ("off", "Off", "JARVIS answers and reads, and changes nothing.", ""),
)
_ORDER = ("off", "ask", "on")


def _control(t: Callable[..., str], one: tuple[str, str, str, str]) -> m.SetupControl:
    value, label, help, confirm = one
    return m.SetupControl(
        value=value,
        label=t(label),
        help=t(help),
        rights=[
            m.SetupRight(
                icon=icon,
                title=t(title),
                text=t(text),
                access=access[_ORDER.index(value)],
            )
            for icon, title, text, access in RIGHTS
        ],
        confirm=t(confirm) if confirm else "",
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
        controls=[_control(t, one) for one in _CONTROLS],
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
