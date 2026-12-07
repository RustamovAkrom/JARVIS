from __future__ import annotations

import subprocess
from types import SimpleNamespace

from core import startup_compat


def test_probe_runs_imports_outside_parent_process():
    calls = []

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    result = startup_compat.run_native_probe(executable="python", run=fake_run)

    assert result.ok
    assert calls[0][0][1] == "-c"
    assert all(name in calls[0][0][2] for name in startup_compat.NATIVE_IMPORTS)


def test_probe_recognizes_windows_illegal_instruction():
    def fake_run(*args, **kwargs):
        return SimpleNamespace(returncode=-1073741795, stdout="", stderr="")

    result = startup_compat.run_native_probe(run=fake_run)

    assert not result.ok
    assert "0xC000001D" in result.detail


def test_probe_attributes_illegal_instruction_to_native_module():
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        if len(calls) == 1:
            return SimpleNamespace(returncode=-1073741795, stdout="", stderr="")
        source = command[-1] if len(command) > 2 else ""
        code = (
            -1073741795
            if len(calls) > 1 and "import_module('cv2')" in source
            else 0
        )
        return SimpleNamespace(returncode=code, stdout="", stderr="")

    result = startup_compat.run_native_probe(run=fake_run)

    assert not result.ok
    assert "cv2 executed" in result.detail
    assert len(calls) == 4  # grouped probe, then numpy, QtCore, and cv2


def test_probe_reports_missing_dependencies():
    def fake_run(*args, **kwargs):
        return SimpleNamespace(returncode=1, stdout="", stderr="ModuleNotFoundError: cv2")

    result = startup_compat.run_native_probe(run=fake_run)

    assert not result.ok
    assert "ModuleNotFoundError" in result.detail


def test_probe_reports_timeout():
    def fake_run(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], kwargs["timeout"])

    result = startup_compat.run_native_probe(run=fake_run)

    assert not result.ok
    assert "timed out" in result.detail


def test_compatibility_error_is_actionable():
    result = startup_compat.ProbeResult(False, "CPU instruction unsupported")

    message = startup_compat.compatibility_message(result)

    assert "supported x86-64 CPU" in message
    assert "CPU instruction unsupported" in message
