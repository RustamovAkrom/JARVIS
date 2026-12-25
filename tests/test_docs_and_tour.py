"""What the documentation and the introduction promise must exist."""

import ast
import re
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
TOUR = ROOT / "desktop" / "crates" / "app" / "src" / "tour.rs"


def _pages() -> list[Path]:
    return [ROOT / "README.md", *sorted((ROOT / "docs").rglob("*.md"))]


def test_every_link_to_a_file_leads_somewhere():
    dead = []
    for page in _pages():
        text = re.sub(r"```.*?```", "", page.read_text(encoding="utf-8"), flags=re.S)
        for target in re.findall(r"\]\(([^)\s]+)\)", text):
            if re.match(r"[a-z]+:|#", target):
                continue
            if not (page.parent / unquote(target.split("#")[0])).exists():
                dead.append(f"{page.relative_to(ROOT)}: {target}")
    assert dead == []


def _plugins() -> dict[str, str]:
    """The name of every plugin by its file, read without running any."""
    names = {}
    for file in (ROOT / "plugins").glob("[!_]*.py"):
        for node in ast.parse(file.read_text(encoding="utf-8")).body:
            targets = getattr(node, "targets", None) or [getattr(node, "target", None)]
            if any(getattr(one, "id", "") == "PLUGIN" for one in targets):
                given = zip(node.value.keys, node.value.values, strict=True)
                names[file.stem] = next(v.value for k, v in given if k.value == "name")
    return names


def test_the_catalogue_lists_the_plugins_that_exist():
    text = (ROOT / "docs" / "plugins.md").read_text(encoding="utf-8")
    listed = re.findall(r"^\|.*\]\(\.\./plugins/(\w+)\.py\) \(`(\w+)`\)", text, re.M)
    assert dict(listed) == _plugins()
    assert len(listed) == len(dict(listed))
    assert f"Catalogue size: {len(listed)} plugin modules" in text


def test_the_introduction_promises_only_tools_that_exist():
    text = TOUR.read_text(encoding="utf-8")
    needed = re.findall(r"// needs:(.*)\n    Page \{", text)
    assert len(needed) == text.count("\n    Page {")
    named = {name.strip() for line in needed for name in line.split(",")} - {""}
    assert len(named) > 10
    sources = [ROOT / "main.py", *(ROOT / "actions").glob("[!_]*.py")]
    declared = {
        name
        for file in sources
        for name in re.findall(
            r'^(?: {4}| {8})"name": "(\w+)",$', file.read_text(encoding="utf-8"), re.M
        )
    }
    assert named - declared - set(_plugins().values()) == set()
