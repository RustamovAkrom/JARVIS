"""Skills: instructions that JARVIS reads when a request fits them.

One skill is one folder with a `SKILL.md`: a head between two lines `---` with
`name` and `description`, and below it what to do. Skills made for Claude have
the same form and can be added as they are. The model is told only the name and
the description of each; `use_skill` gives it the rest when it is needed.

A skill is text and nothing else. A program in its folder is never started, and
what its text asks for goes through the same questions as every other request.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import threading
from dataclasses import dataclass
from pathlib import Path

from core.runtime_paths import PATHS

HEAD = "SKILL.md"
MOST_TEXT = 40_000  # characters given to the model at once
MOST_FILES = 200
MOST_BYTES = 5_000_000
_NAME, _ABOUT = 80, 1000
_lock = threading.RLock()


class SkillError(ValueError):
    """The text is for the person, in English; the settings translate it."""


@dataclass(frozen=True)
class Skill:
    id: str
    name: str
    about: str  # when to use it
    text: str  # what to do
    folder: Path
    own: bool  # added by the person, who may change and remove it
    on: bool


def shipped_dir() -> Path:
    return PATHS.resource_root / "skills"


def own_dir() -> Path:
    return PATHS.user_data_root / "skills"


def _parse(source: str) -> tuple[dict[str, str], str]:
    """The head and the text. Only `key: value` is understood, on one line, in
    quotation marks, or folded over the indented lines below it."""
    lines = source.lstrip("\ufeff").replace("\r\n", "\n").split("\n")
    if not lines or lines[0].strip() != "---":
        return {}, source.strip()
    end = next((i for i, one in enumerate(lines[1:], 1) if one.strip() == "---"), 0)
    if not end:
        return {}, source.strip()
    head: dict[str, str] = {}
    key = ""
    for line in lines[1:end]:
        found = re.match(r"([A-Za-z][\w-]*):\s*(.*)$", line)
        if found:
            key, value = found[1].lower(), found[2].strip()
            head[key] = "" if re.fullmatch(r"[>|][+-]?", value) else value
        elif key and line[:1] in (" ", "\t"):
            head[key] = f"{head[key]} {line.strip()}".strip()
    for key, value in head.items():
        if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
            head[key] = value[1:-1].replace('\\"', '"').replace("''", "'")
    return head, "\n".join(lines[end + 1 :]).strip()


def _off() -> dict:
    from memory.config_manager import load_api_keys

    chosen = load_api_keys().get("skills_enabled")
    return chosen if isinstance(chosen, dict) else {}


def _read(folder: Path, own: bool, chosen: dict) -> Skill | None:
    file = folder / HEAD
    try:
        if folder.is_symlink() or file.is_symlink() or not file.is_file():
            return None
        if file.stat().st_size > MOST_BYTES:
            return None
        head, text = _parse(file.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return None
    return Skill(
        folder.name,
        " ".join((head.get("name") or folder.name).split())[:_NAME],
        " ".join(head.get("description", "").split())[:_ABOUT],
        text,
        folder,
        own,
        chosen.get(folder.name, True) is not False,
    )


def every() -> list[Skill]:
    """All of them. One of the person stands in for a shipped one of that id."""
    chosen, found = _off(), {}
    for root, own in ((shipped_dir(), False), (own_dir(), True)):
        try:
            folders = sorted(one for one in root.iterdir() if one.is_dir())
        except OSError:
            continue
        for folder in folders:
            if skill := _read(folder, own, chosen):
                found[skill.id] = skill
    return list(found.values())


def get(id: str) -> Skill | None:
    return next((one for one in every() if one.id == id), None)


def switch(id: str, on: bool) -> None:
    from memory.config_manager import save_skill_enabled

    save_skill_enabled(id, on)


def for_prompt() -> str:
    """What the model is told of them in every conversation, or ""."""
    lines = [f"- {one.id}: {one.name}. {one.about[:300]}" for one in every() if one.on]
    if not lines:
        return ""
    return (
        "[SKILLS]\n"
        "Instructions kept for recurring work. When a request fits one of them, call "
        "use_skill with its id before you answer, and work as it says.\n"
        + "\n".join(lines[:60])
        + "\n\n"
    )


# ── adding, changing, removing ───────────────────────────────────────────────


def _id_for(name: str) -> str:
    plain = re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")[:48]
    # Of a name in another alphabet too little may be left to tell it by.
    if len(plain) < 3:
        plain = f"skill-{hashlib.sha256(name.encode()).hexdigest()[:8]}"
    return plain


def _free(name: str) -> str:
    taken = {one.id for one in every()}
    first = _id_for(name)
    return next(
        id
        for id in (first, *(f"{first}-{n}" for n in range(2, 1000)))
        if id not in taken and not (own_dir() / id).exists()
    )


def _checked(name: str, about: str, text: str) -> tuple[str, str, str]:
    name, about = " ".join(name.split()), " ".join(about.split())
    if not name or not about or not text.strip():
        raise SkillError("Fill in every field first.")
    if len(name) > _NAME or len(about) > _ABOUT or len(text) > MOST_TEXT:
        raise SkillError("The skill is too long.")
    return name, about, text.strip()


def _write(folder: Path, name: str, about: str, text: str) -> None:
    def quoted(value: str) -> str:
        return '"' + value.replace('"', "'") + '"'

    source = f"---\nname: {quoted(name)}\ndescription: {quoted(about)}\n---\n\n{text}\n"
    folder.mkdir(parents=True, exist_ok=True)
    new = folder / f"{HEAD}.new"
    new.write_text(source, encoding="utf-8")
    new.replace(folder / HEAD)


def create(name: str, about: str, text: str) -> Skill:
    name, about, text = _checked(name, about, text)
    with _lock:
        folder = own_dir() / _free(name)
        _write(folder, name, about, text)
    return _made(folder)


def change(id: str, **parts: str) -> None:
    """`name`, `about` or `text` of a skill of the person."""
    with _lock:
        skill = _own(id)
        now = {"name": skill.name, "about": skill.about, "text": skill.text}
        _write(skill.folder, *_checked(**(now | parts)))


def add_folder(path: str) -> Skill:
    """A copy of a skill in some folder, which stays as it is."""
    source = Path(path.strip().strip('"')).expanduser()
    if not source.is_absolute():
        raise SkillError("Give the whole path.")
    if source.name.casefold() == HEAD.casefold():
        source = source.parent
    if not (source / HEAD).is_file():
        raise SkillError("There is no SKILL.md in this folder.")
    files, size = [], 0
    for file in source.rglob("*"):
        # A link could bring in something from outside the folder.
        if file.is_symlink() or not file.is_file():
            continue
        if any(part.startswith(".") for part in file.relative_to(source).parts):
            continue
        size += file.stat().st_size
        files.append(file)
        if len(files) > MOST_FILES or size > MOST_BYTES:
            raise SkillError("This folder is too large for a skill.")
    head, text = _parse((source / HEAD).read_text(encoding="utf-8", errors="replace"))
    if not head.get("name") or not head.get("description") or not text:
        raise SkillError("SKILL.md needs a name, a description and a text.")
    root = source.resolve()
    with _lock:
        folder = own_dir() / _free(head["name"])
        try:
            for file in files:
                if not file.resolve().is_relative_to(root):
                    continue
                to = folder / file.relative_to(source)
                to.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(file, to)
        except OSError as exc:
            shutil.rmtree(folder, ignore_errors=True)
            raise SkillError("The folder could not be read.") from exc
    return _made(folder)


def remove(id: str) -> None:
    with _lock:
        shutil.rmtree(_own(id).folder)


def _own(id: str) -> Skill:
    skill = get(id)
    if skill is None or not skill.own:
        raise SkillError("This is no longer available.")
    return skill


def _made(folder: Path) -> Skill:
    if (skill := get(folder.name)) is None:
        raise SkillError("The skill could not be saved.")
    return skill


# ── for the model ────────────────────────────────────────────────────────────


def read(id: str, file: str = "") -> str:
    """The instructions, or one more text of the same folder."""
    skill = get(str(id or "").strip())
    if skill is None or not skill.on:
        known = ", ".join(one.id for one in every() if one.on) or "none"
        return f"status=failed reason=there is no such skill; there are: {known}"
    if not file:
        others = sorted(
            one.relative_to(skill.folder).as_posix()
            for one in skill.folder.rglob("*")
            if one.is_file() and not one.is_symlink() and one.name != HEAD
        )[:50]
        more = f"\n\nMore files, read with `file`: {', '.join(others)}" if others else ""
        cut = "\n[cut here]" if len(skill.text) > MOST_TEXT else ""
        return f"Skill “{skill.name}”:\n\n{skill.text[:MOST_TEXT]}{cut}{more}"
    root = skill.folder.resolve()
    try:
        path = (root / file).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            return "status=failed reason=this skill has no such file"
        text = path.read_bytes()[: MOST_TEXT * 4].decode("utf-8")
    except UnicodeDecodeError:
        return "status=failed reason=this file is not a text"
    except (OSError, ValueError):
        return "status=failed reason=this file could not be read"
    return text[:MOST_TEXT]
