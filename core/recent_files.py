"""core/recent_files.py - the files JARVIS saved, and which file a person means.

A song was saved to the user's Music folder and only "Saved to your Music
folder" was said about it. Asked to send it, the model made up a path inside
JARVIS's own folder (2026-12-26). So what saves a file notes its whole path
here; the model reads it in its situation, and ``find`` turns the name a
person says into the one file that is really there - or into none.
"""

from __future__ import annotations

import re
import threading
from collections import deque
from difflib import SequenceMatcher
from pathlib import Path

from core import user_dirs
from core.names import plain

MOST = 8
_FOLDERS = ("music", "videos", "downloads", "desktop", "documents", "pictures")
_ALIKE = 0.8  # how much of a said word must be in the name's word

_lock = threading.Lock()
_saved: deque[Path] = deque(maxlen=MOST)


def note(path) -> str:
    """Remember a file that was just saved. Its whole path, "" if not there."""
    path = Path(path)
    if not path.is_file():
        return ""
    path = path.resolve()
    with _lock:
        if path in _saved:
            _saved.remove(path)
        _saved.append(path)
    return str(path)


def saved() -> list[Path]:
    """The noted files that still exist, the newest first."""
    with _lock:
        paths = list(_saved)
    return [path for path in reversed(paths) if path.is_file()]


def situation() -> str:
    paths = saved()
    if not paths:
        return ""
    return (
        "Files you saved for the user, newest first (their real paths): "
        + "; ".join(str(path) for path in paths)
    )


_PATH = re.compile(r"[A-Za-z]:[\\/][^\"'<>|*?\r\n]+?\.\w{2,5}\b")


def correct(text: str) -> str:
    """The same text with made-up paths replaced by the real ones: a file in a
    folder that does not exist, when exactly one file fits its name."""

    def real(match: re.Match) -> str:
        path = Path(match.group(0))
        if path.parent.is_dir():
            return match.group(0)
        meant, _ = find(match.group(0))
        return str(meant) if meant else match.group(0)

    return _PATH.sub(real, text)


def forget() -> None:
    with _lock:
        _saved.clear()


def _words(text: str) -> list[str]:
    return plain(text).split()


def _likeness(said: list[str], path: Path) -> float:
    """1 when every said word is in the name; 0 when one of them is not."""
    names = _words(path.name)
    if not said or not names:
        return 0.0
    best = [max(SequenceMatcher(None, w, n).ratio() for n in names) for w in said]
    return sum(best) / len(best) if min(best) >= _ALIKE else 0.0


def _in_folders() -> list[Path]:
    found = []
    for name in _FOLDERS:
        folder = user_dirs.find(name)
        try:
            found += [p for p in folder.iterdir() if p.is_file()] if folder else []
        except OSError:
            continue
    return found


def find(said: str) -> tuple[Path | None, list[Path]]:
    """(the file meant, []) or (None, the files it could be).

    A path that is there is that file. Of a path that is not there the name
    still counts: the folder is what a model makes up. Nothing is guessed
    between two files that fit equally well.
    """
    said = str(said or "").strip().strip("\"'")
    if not said:
        return None, []
    try:
        path = Path(said).expanduser()
        if path.is_absolute() and path.is_file():
            return path.resolve(), []
    except (OSError, RuntimeError, ValueError):
        pass
    name = re.split(r"[\\/]", said)[-1]
    words = _words(name)
    for files in (saved(), _in_folders()):
        same = [p for p in files if p.name.casefold() == name.casefold()]
        if not same:
            rated = [(_likeness(words, p), p) for p in files]
            top = max((r for r, _ in rated), default=0)
            same = [p for r, p in rated if r and r >= top - 0.01]
        if len(same) == 1:
            return same[0].resolve(), []
        if same:
            return None, same[:5]
    return None, []
