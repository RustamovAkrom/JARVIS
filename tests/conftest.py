"""Keep the tests away from real data; name failed tests on GitHub.

This file is imported before any test module, so the profile chosen here is the
one every JARVIS module resolves. Without it a local run would open the
checkout's own config/, which holds the developer's real keys and chats.
"""

import faulthandler
import ipaddress
import os
import shutil
import socket
import tempfile
import threading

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


_STUCK = float(os.environ.get("JARVIS_TEST_STUCK", 300))  # seconds for one test


def _annotation(text):
    for raw, escaped in (("%", "%25"), ("\r", "%0D"), ("\n", "%0A")):
        text = text.replace(raw, escaped)
    return f"::error title=Failed test::{text}"


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item):
    """A test that hangs would use up the time of the job without a name."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return (yield)

    def give_up():
        with tempfile.TemporaryFile("w+") as stacks:
            faulthandler.dump_traceback(stacks)
            stacks.seek(0)
            text = f"{item.nodeid}\nhangs for {_STUCK:.0f} s\n{stacks.read()[-3000:]}"
        capture = item.config.pluginmanager.getplugin("capturemanager")
        capture.suspend_global_capture()
        writer = item.config.get_terminal_writer()
        writer.line("\n" + _annotation(text))
        writer.flush()
        os._exit(1)

    timer = threading.Timer(_STUCK, give_up)
    timer.daemon = True
    timer.start()
    try:
        return (yield)
    finally:
        timer.cancel()


def pytest_terminal_summary(terminalreporter):
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    stats = terminalreporter.stats
    failed = stats.get("failed", []) + stats.get("error", [])
    for report in failed[:_SHOWN]:
        text = f"{report.nodeid}\n{str(report.longrepr)[-1500:]}"
        terminalreporter.write_line(_annotation(text))


@pytest.fixture(autouse=True)
def _own_audit_log(monkeypatch, tmp_path_factory):
    """No test writes into the real record of what was allowed and run."""
    from core import approval_log

    folder = tmp_path_factory.mktemp("audit", numbered=True)
    monkeypatch.setattr(approval_log, "path", lambda: folder / "approvals.jsonl")


@pytest.fixture(autouse=True)
def _nobody_asked_from_a_phone(monkeypatch):
    """A request of one test does not make the next one a phone's."""
    from core import confirm

    monkeypatch.setattr(confirm, "_served", "")
