"""YouTube in the browser in one step, and how JARVIS talks."""

import json
import sys
from types import SimpleNamespace

import pytest

import main
from actions import browser_control as browser
from core import tool_policy
from core.computer_permissions import required_permissions_for_action
from tests.test_live_session import core, world  # noqa: F401


@pytest.fixture
def web(monkeypatch):
    opened, asked = [], []

    class Search:
        def __init__(self, options):
            assert options["extract_flat"], "names only: that is what makes it quick"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def extract_info(self, what, download):
            asked.append(what)
            found = [{"id": f"id{n}", "title": f"Lo-fi {n}"} for n in (1, 2, 3)]
            return {"entries": found[: int(what[8 : what.index(":")])]}

    monkeypatch.setitem(sys.modules, "yt_dlp", SimpleNamespace(YoutubeDL=Search))
    monkeypatch.setattr(browser._registry, "has", lambda _b: False)
    monkeypatch.setattr(
        browser, "_open_native", lambda url, _b: opened.append(url) or f"Opened {url}"
    )
    return SimpleNamespace(opened=opened, asked=asked)


def play(**more):
    return browser.browser_control({"action": "play_youtube", **more})


def test_it_is_found_and_opened_in_one_step(web):
    assert "Lo-fi 1" in play(query="lofi musiqa")
    assert "Lo-fi 3" in play(query="lofi musiqa", number=3)
    assert web.asked == ["ytsearch1:lofi musiqa", "ytsearch3:lofi musiqa"]
    assert web.opened == [f"https://www.youtube.com/watch?v=id{n}" for n in (1, 3)]


def test_nothing_is_opened_when_nothing_is_found(web):
    assert play(query="lofi", number=9).startswith("status=failed")
    assert play(query=" ").startswith("status=failed")
    assert not web.opened


def test_it_needs_what_opening_a_page_needs():
    for name in ("play_youtube", "go_to"):
        assert tool_policy._computer_risk("browser_control", name) is (
            tool_policy.Risk.MEDIUM
        )
    assert required_permissions_for_action(
        "browser_control", "play_youtube"
    ) == required_permissions_for_action("browser_control", "go_to")


def test_nobody_is_called_sir(core, monkeypatch, tmp_path):  # noqa: F811
    settings = tmp_path / "settings.json"
    monkeypatch.setattr(main, "API_CONFIG_PATH", settings)
    for name in ("", "Akrom"):
        settings.write_text(json.dumps({"user_name": name}), encoding="utf-8")
        said = core._build_config("chat-1").system_instruction
        assert "No title or form of respect in any language" in said
        assert "for a superior" not in said and "butler" not in said
        assert ("The user is called 'Akrom'" in said) is bool(name)
