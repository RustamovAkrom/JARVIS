"""Regressions for defects confirmed in the Phase 0 audit."""

import asyncio
import subprocess
import sys
from types import SimpleNamespace

import pytest

from core import presence


@pytest.mark.skipif(sys.platform != "win32", reason="Windows idle API")
def test_windows_idle_time_is_measured():
    """A later ``import ctypes.util`` made ``ctypes`` local: always None."""
    idle = presence.os_idle_seconds()
    assert isinstance(idle, float)
    assert idle >= 0


def test_linux_firewall_opens_every_requested_port(monkeypatch):
    from dashboard import server

    commands = []

    def run(command, **_kwargs):
        commands.append(command)
        return SimpleNamespace(returncode=0, stdout="Status: active")

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(subprocess, "run", run)
    server._ensure_network_access(8000, 8443)
    allowed = [c[-1] for c in commands if "allow" in c]
    assert allowed == ["8000/tcp", "8443/tcp"]


def test_browser_new_tab_failure_is_reported_not_raised(monkeypatch, capsys):
    """The handler used a name it never imported and raised NameError."""
    from actions import browser_control

    class Page:
        url = "about:blank"

        async def goto(self, *_args, **_kwargs):
            return None

    class Context:
        async def new_page(self):
            raise RuntimeError("tab refused")

    session_class = next(
        value
        for value in vars(browser_control).values()
        if isinstance(value, type) and hasattr(value, "go_to")
    )
    session = SimpleNamespace(_context=Context(), _page=None)

    async def get_page():
        return Page()

    async def no_sleep(_seconds):
        return None

    session._get_page = get_page
    monkeypatch.setattr(browser_control.asyncio, "sleep", no_sleep)
    result = asyncio.run(session_class.go_to(session, "https://example.com"))
    assert isinstance(result, str)
    assert "tab refused" in capsys.readouterr().out
