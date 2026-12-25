"""A name that nobody defined fails only when its line runs, perhaps for a user."""

import builtins
import dis
from pathlib import Path
from types import CodeType

ROOT = Path(__file__).resolve().parents[1]
GIVEN = {*dir(builtins), "__file__", "__path__", "__annotations__"}
GIVEN |= {"__conditional_annotations__", "__classdict__"}


def _codes(code: CodeType):
    yield code
    for part in code.co_consts:
        if isinstance(part, CodeType):
            yield from _codes(part)


def _unknown(source: str, name: str) -> set[str]:
    defined, used = set(GIVEN), set()
    module = compile(source, name, "exec", dont_inherit=True)
    for code in _codes(module):
        for step in dis.get_instructions(code):
            if step.opname == "STORE_GLOBAL" or (
                code is module and step.opname == "STORE_NAME"
            ):
                defined.add(step.argval)
            elif step.opname == "LOAD_GLOBAL":
                used.add(step.argval)
    return used - defined


def test_an_unknown_name_is_found():
    assert _unknown("import os\ndef f():\n    return os, translate(1)", "x") == {
        "translate"
    }


def test_every_name_is_defined():
    folders = ("actions", "core", "jarvis_core", "memory", "plugins")
    files = [ROOT / "main.py", ROOT / "ui.py"]
    for folder in folders:
        files.extend(sorted((ROOT / folder).rglob("*.py")))
    wrong = {}
    for file in files:
        if not file.exists() or "__pycache__" in file.parts:
            continue
        source = file.read_text(encoding="utf-8-sig")
        if "import *" in source:
            continue
        if missing := _unknown(source, str(file)):
            wrong[str(file.relative_to(ROOT))] = sorted(missing)
    assert not wrong
