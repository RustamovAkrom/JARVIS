"""Which model suits this computer, and getting it with Ollama.

Ollama is a separate program that the person installs. JARVIS only talks to it
at its address on this computer, and downloads a model when that is confirmed.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from core.system.name import this_system

HOME = "http://127.0.0.1:11434"
PAGE = "https://ollama.com/download"
# With less than this the model forgets the beginning of a request of JARVIS.
# Ollama gives 4096 on most computers, and its OpenAI address cannot ask for more.
CONTEXT = 16384
PREFIX = "jarvis-"


@dataclass(frozen=True)
class Model:
    tag: str
    size: float  # GB to download, as ollama.com says (December 2026)


# One family that calls tools and sees pictures, from small to large.
MODELS = (
    Model("qwen3.5:0.8b", 1.3),
    Model("qwen3.5:2b", 3.1),
    Model("qwen3.5:4b", 4.0),
    Model("qwen3.5:9b", 7.6),
    Model("qwen3.5:35b", 22.0),
)
_ROOM = 1.0  # GB for the conversation, beside the model itself


@dataclass(frozen=True)
class Machine:
    memory: float  # GB
    cores: int
    graphics: str = ""
    graphics_memory: float = 0.0  # GB, 0 without a card that Ollama uses well
    shared: bool = False  # Apple: one memory for both


@dataclass(frozen=True)
class Advice:
    model: Model
    pace: str  # "fast", "medium" or "slow"


@lru_cache(maxsize=1)
def machine() -> Machine:
    import psutil

    memory = psutil.virtual_memory().total / 2**30
    cores = psutil.cpu_count(logical=False) or os.cpu_count() or 1
    if this_system() == "mac" and os.uname().machine == "arm64":
        return Machine(memory, cores, "Apple", memory / 2, True)
    try:
        import pynvml

        pynvml.nvmlInit()
        try:
            card = pynvml.nvmlDeviceGetHandleByIndex(0)
            name = pynvml.nvmlDeviceGetName(card)
            name = name.decode() if isinstance(name, bytes) else str(name)
            size = pynvml.nvmlDeviceGetMemoryInfo(card).total / 2**30
        finally:
            pynvml.nvmlShutdown()
        return Machine(memory, cores, name, size)
    except Exception:  # no such card, or no driver
        return Machine(memory, cores)


def advise(one: Machine) -> Advice:
    """The best model that still answers soon enough to talk with."""
    card = one.graphics_memory
    whole = [m for m in MODELS if card and m.size + _ROOM <= card]
    best = whole[-1] if whole else None
    if best is not None and best.size >= 4:
        return Advice(best, "fast")
    # A little too large for the card is still far quicker than the processor,
    # and below 4b the tools are often called wrongly.
    middle = MODELS[2]
    if card and middle.size + _ROOM <= card * 1.3 and one.memory >= 12:
        return Advice(middle, "medium")
    if best is not None and best.size >= 3:
        return Advice(best, "fast")
    if one.memory >= 15 and one.cores >= 6:
        return Advice(middle, "slow")
    return Advice(MODELS[1] if one.memory >= 7 else MODELS[0], "slow")


# ── Ollama ───────────────────────────────────────────────────────────────────


def program() -> str:
    """Where Ollama is installed, or ""."""
    if found := shutil.which("ollama"):
        return found
    places = {
        "windows": (Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Ollama",),
        "mac": (Path("/Applications/Ollama.app/Contents/Resources"),),
    }.get(this_system(), (Path("/usr/local/bin"),))
    name = "ollama.exe" if this_system() == "windows" else "ollama"
    return next((str(p / name) for p in places if (p / name).is_file()), "")


def installed(timeout: float = 0.4) -> list[str] | None:
    """The models that Ollama has; None when it does not answer."""
    import httpx

    try:
        # The machine's proxy must not be asked for this computer.
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            answer = client.get(f"{HOME}/api/tags")
            answer.raise_for_status()
            return [str(one["name"]) for one in answer.json().get("models") or ()]
    except Exception:
        return None


def start(wait: float = 20.0) -> bool:
    """Start Ollama and wait until it answers."""
    where = program()
    if not where:
        return False
    hidden = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen(
        [where, "serve"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=hidden,
        start_new_session=this_system() != "windows",
    )
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if installed() is not None:
            return True
        time.sleep(0.5)
    return False


def _steps(path: str, body: dict, said: Callable[[dict], None]) -> None:
    import httpx

    limits = httpx.Timeout(120.0, connect=5.0)
    with (
        httpx.Client(timeout=limits, trust_env=False) as client,
        client.stream("POST", f"{HOME}{path}", json=body) as answer,
    ):
        if answer.status_code >= 400:
            text = answer.read().decode("utf-8", "replace")[:200]
            raise RuntimeError(f"{answer.status_code} {text}")
        for line in answer.iter_lines():
            step = json.loads(line) if line.strip() else {}
            if step.get("error"):
                raise RuntimeError(str(step["error"])[:200])
            said(step)


def fetch(tag: str, progress: Callable[[int], None] = lambda percent: None) -> str:
    """Download the model and give it room for a conversation.

    Returns the name to use. A download that broke off goes on where it was."""
    sizes: dict[str, tuple[int, int]] = {}
    last = -1

    def step(one: dict) -> None:
        nonlocal last
        if one.get("total"):
            sizes[one.get("digest", "")] = one.get("completed", 0), one["total"]
            done = sum(a for a, _ in sizes.values()) * 100
            percent = int(done / sum(b for _, b in sizes.values()))
            if percent // 10 > last // 10:
                last = percent
                progress(percent)

    here = installed(3.0) or []
    if tag not in here:
        _steps("/api/pull", {"model": tag}, step)
    name = PREFIX + tag
    _steps(
        "/api/create",
        {"model": name, "from": tag, "parameters": {"num_ctx": CONTEXT}},
        lambda _: None,
    )
    return name
