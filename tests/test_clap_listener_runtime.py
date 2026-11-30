from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace


def test_listener_does_not_detect_its_own_pid_as_the_main_gui(monkeypatch, tmp_path):
    import psutil
    import cli.commands.clap_listener as listener

    executable = tmp_path / "JARVIS.exe"
    monkeypatch.setattr(listener, "FROZEN", True)
    monkeypatch.setattr(listener, "ROOT", tmp_path)

    class CurrentProcess:
        pid = os.getpid()
        info = {"name": "JARVIS.exe"}

        @staticmethod
        def exe():
            return str(executable)

    monkeypatch.setattr(psutil, "process_iter", lambda *_: [CurrentProcess()])

    assert listener.jarvis_running() is False


def test_listener_defaults_to_excluding_its_own_pid(monkeypatch, tmp_path):
    import psutil
    import cli.commands.clap_listener as listener

    monkeypatch.setattr(listener, "FROZEN", False)
    monkeypatch.setattr(listener, "ROOT", tmp_path)

    class CurrentProcess:
        pid = os.getpid()
        info = {"name": "python.exe"}

        @staticmethod
        def cmdline():
            return [str(tmp_path / "main.py"), "--clap-listener"]

        @staticmethod
        def cwd():
            return str(tmp_path)

    monkeypatch.setattr(psutil, "process_iter", lambda *_: [CurrentProcess()])

    assert listener.jarvis_running() is False


def test_listener_and_cli_sources_compile():
    root = Path(__file__).resolve().parents[1]
    for relative in (
        "cli/app.py",
        "cli/commands/clap.py",
        "cli/commands/clap_listener.py",
    ):
        source = root / relative
        compile(source.read_text(encoding="utf-8"), str(source), "exec")
