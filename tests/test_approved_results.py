"""What came of a call that had to be confirmed reaches whoever asked for it.

A connected app asks from within the tool that the model called. Its result once
went only to the activity log, so JARVIS fell silent after the button was
pressed (B102)."""

import threading

import pytest

from core import confirm, tool_policy
from tests.test_approval_policy import gate  # noqa: F401
from tests.test_tool_policy import jarvis, settings  # noqa: F401

CID = "github-test"


@pytest.fixture
def github(jarvis, tmp_path, monkeypatch):  # noqa: F811
    from core.connected_apps.agent import agent
    from core.connected_apps.service import ConnectedAppsService
    from core.connected_apps.store import ConnectedAppsStore

    store = ConnectedAppsStore(tmp_path / "apps.json")
    store.upsert_connection(
        {
            "id": CID,
            "app_id": "github",
            "display_name": "GitHub",
            "status": "connected",
            "enabled": True,
            "metadata": {"native": True, "native_adapter": "github"},
            "last_error": "",
            "updated_at": 0,
        }
    )
    service = ConnectedAppsService(store=store)
    monkeypatch.setattr(agent, "_service", service)
    live, spoken = jarvis.live, jarvis.spoken
    live._connected_app_tool_map = {"mcp_github": (CID, "github_get_profile")}
    told = threading.Event()
    live.speak = lambda text: (spoken.append(text), told.set())

    def answer(run):
        monkeypatch.setattr(service._native_adapters["github"], "execute", run)

    jarvis.told, jarvis.answer = told, answer
    return jarvis


def test_the_profile_is_told_after_the_button(github, gate):  # noqa: F811
    spoken = github.spoken
    github.answer(lambda *_: {"login": "octocat"})
    asked = github.call("mcp_github")
    assert "octocat" not in str(asked) and spoken == []
    assert confirm.approve(confirm._pending.id, gate.window).ok
    assert github.told.wait(5)
    assert len(spoken) == 1 and "octocat" in spoken[0] and "mcp_github" in spoken[0]


def test_a_failure_after_the_button_is_told_too(github, gate):  # noqa: F811
    spoken = github.spoken

    def refuse(*_):
        raise PermissionError("GitHub authorization failed (401)")

    github.answer(refuse)
    github.call("mcp_github")
    assert confirm.approve(confirm._pending.id, gate.window).ok
    assert github.told.wait(5)
    assert "It was not done" in spoken[0] and "401" in spoken[0]


def test_what_is_seen_on_the_screen_is_told_only_when_it_failed(jarvis):  # noqa: F811
    live, spoken = jarvis.live, jarvis.spoken
    name = next(iter(tool_policy.COMPUTER_TOOLS))
    live._tell_approved_result(name, "clicked")
    assert spoken == []
    live._tell_approved_result(name, "It was not done: the window is gone")
    assert len(spoken) == 1
