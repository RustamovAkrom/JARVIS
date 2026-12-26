"""An append-only record of what was asked, who answered, and what happened.

One JSON object per line in ``approvals.jsonl`` beside the program log. It holds
argument NAMES and a digest, never values, titles or results: a message text, a
file path or a recipient must not end up in a log. A remote chat appears as a
short hash, enough to tell two chats apart.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path

MAX_BYTES = 1_000_000
_lock = threading.Lock()


def path() -> Path:
    from core.runtime_paths import PATHS

    return PATHS.logs_dir / "approvals.jsonl"


def session_label(session: str) -> str:
    kind, separator, identity = str(session or "").partition(":")
    if not separator:
        return kind
    return f"{kind}:{hashlib.sha256(identity.encode()).hexdigest()[:8]}"


def record(event: str, *, log: str = "", **fields) -> None:
    """Never raises: a full disk must not decide whether an action runs.

    ``log`` names a second file beside it: tool calls are many, and would push
    the decisions out of this one.
    """
    entry = {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "event": event, **fields}
    try:
        target = path()
        if log:
            target = target.with_name(f"{log}.jsonl")
        with _lock:
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists() and target.stat().st_size > MAX_BYTES:
                target.replace(target.with_suffix(".jsonl.1"))
            with target.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(entry, ensure_ascii=True) + "\n")
    except Exception as exc:
        print(f"[Approval] The decision could not be logged: {type(exc).__name__}")
