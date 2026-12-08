from __future__ import annotations

import os
import subprocess
from types import SimpleNamespace

from cli.app import build_parser, dispatch


def test_cli_preserves_gui_as_default():
    assert dispatch([]) is None


def test_hidden_listener_entrypoint_is_parseable():
    assert build_parser().parse_args(["--clap-listener"]).run_clap_listener


def test_release_smoke_test_entrypoint_is_preserved():
    assert build_parser().parse_args(["--smoke-test"]).app_smoke_test


def test_listener_start_defaults_to_detached_background():
    args = build_parser().parse_args(["clap", "start"])
    assert args.clap_action == "start"
    assert args.foreground is False


def test_listener_can_be_attached_to_terminal():
    assert build_parser().parse_args(["clap", "start", "--foreground"]).foreground


def test_status_supports_json_output():
    assert build_parser().parse_args(["clap", "status", "--json"]).json


def test_config_supports_boolean_switches():
    args = build_parser().parse_args(
        ["clap", "config", "set", "--claps", "1", "--sensitivity", "high", "--no-greet"]
    )
    assert args.claps == 1
    assert args.sensitivity == "high"
    assert args.greet is False


def test_cli_rejects_conflicting_level_options():
    import pytest

    with pytest.raises(SystemExit):
        dispatch(["clap", "config", "set", "--level", "0.5", "--reset-level"])


def test_background_listener_process_is_detached(monkeypatch, tmp_path):
    import cli.commands.clap as clap

    monkeypatch.setattr(clap, "listener_status", lambda: None)
    monkeypatch.setattr(
        clap, "_listener_command", lambda: ["JARVIS.exe", "--clap-listener"]
    )
    monkeypatch.setattr(
        clap, "PATHS", SimpleNamespace(logs_dir=tmp_path, app_root=tmp_path)
    )
    created = []

    class FakeProcess:
        pid = 4321

    def fake_popen(command, **kwargs):
        created.append((command, kwargs))
        return FakeProcess()

    monkeypatch.setattr(clap.subprocess, "Popen", fake_popen)
    ok, message = clap.start_listener()

    assert ok
    assert "4321" in message
    assert created[0][0] == ["JARVIS.exe", "--clap-listener"]
    assert created[0][1]["stdin"] == subprocess.DEVNULL
    if os.name == "nt":
        assert created[0][1]["creationflags"] & subprocess.DETACHED_PROCESS
    else:
        assert created[0][1]["start_new_session"] is True
