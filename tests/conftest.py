"""Keep the tests away from real data; name failed tests on GitHub.

This file is imported before any test module, so the profile chosen here is the
one every JARVIS module resolves. Without it a local run would open the
checkout's own config/, which holds the developer's real keys and chats.
"""

import ipaddress
import os
import shutil
import socket
import tempfile

import pytest

_PROFILE = tempfile.mkdtemp(prefix="jarvis-tests-")
for _name in [
    name
    for name in os.environ
    if name.upper().startswith("JARVIS_PROFILE")
    or name.upper().endswith(("_API_KEY", "_TOKEN", "_SECRET", "_PASSWORD"))
]:
    del os.environ[_name]
os.environ["JARVIS_PROFILE_DIR"] = os.environ["JARVIS_DATA_DIR"] = _PROFILE

_resolve_host = socket.getaddrinfo


def _local_hosts_only(host, *args, **kwargs):
    """Answer for this computer only: no test may reach a real provider."""
    name = host.decode() if isinstance(host, bytes) else host
    try:
        local = name in (None, "", "localhost") or name == socket.gethostname()
        local = local or not ipaddress.ip_address(name).is_global
    except ValueError:
        pass
    if not local:
        raise socket.gaierror(f"Tests may not use the network: {name}")
    return _resolve_host(host, *args, **kwargs)


socket.getaddrinfo = _local_hosts_only


def pytest_unconfigure(config):
    shutil.rmtree(_PROFILE, ignore_errors=True)


_SHOWN = 10  # GitHub keeps no more than this from one step


def pytest_terminal_summary(terminalreporter):
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    stats = terminalreporter.stats
    failed = stats.get("failed", []) + stats.get("error", [])
    for report in failed[:_SHOWN]:
        text = f"{report.nodeid}\n{str(report.longrepr)[-1500:]}"
        for raw, escaped in (("%", "%25"), ("\r", "%0D"), ("\n", "%0A")):
            text = text.replace(raw, escaped)
        terminalreporter.write_line(f"::error title=Failed test::{text}")


@pytest.fixture(autouse=True)
def _own_audit_log(monkeypatch, tmp_path_factory):
    """No test writes into the real record of what was allowed and run."""
    from core import approval_log

    folder = tmp_path_factory.mktemp("audit", numbered=True)
    monkeypatch.setattr(approval_log, "path", lambda: folder / "approvals.jsonl")
