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
    monkeypatch.setattr(listener.sys, "executable", str(executable))

    class CurrentProcess:
        pid = os.getpid()
        info = {"name": "JARVIS.exe"}

        @staticmethod
        def exe():
            return str(executable)

    monkeypatch.setattr(psutil, "process_iter", lambda *_: [CurrentProcess()])

    assert listener.jarvis_running() is False


def test_listener_detects_frozen_gui_on_extensionless_platforms(monkeypatch, tmp_path):
    import psutil
    import cli.commands.clap_listener as listener

    executable = tmp_path / "JARVIS"
    monkeypatch.setattr(listener, "FROZEN", True)
    monkeypatch.setattr(listener, "ROOT", tmp_path)
    monkeypatch.setattr(listener.sys, "executable", str(executable))

    class RunningJarvis:
        pid = os.getpid() + 1
        info = {"name": "JARVIS"}

        @staticmethod
        def exe():
            return str(executable)

    monkeypatch.setattr(psutil, "process_iter", lambda *_: [RunningJarvis()])

    assert listener.jarvis_running() is True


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


def test_main_window_clap_button_starts_the_current_listener(
    monkeypatch,
):
    from types import SimpleNamespace

    import core.clap_ipc as clap_ipc
    import cli.commands.clap as clap
    from gui.app.main_window import MainWindow

    monkeypatch.setattr(clap_ipc, "ask", lambda *_args, **_kwargs: None)
    calls = []

    def start_listener():
        calls.append(True)
        return True, "listener started"

    monkeypatch.setattr(clap, "start_listener", start_listener)
    logs = []

    MainWindow._open_clap_launcher(SimpleNamespace(write_log=logs.append))

    assert calls == [True]
    assert logs == ["SYS: listener started"]


def test_listener_and_cli_sources_compile():
    root = Path(__file__).resolve().parents[1]
    for relative in (
        "cli/app.py",
        "cli/commands/clap.py",
        "cli/commands/clap_listener.py",
    ):
        source = root / relative
        compile(source.read_text(encoding="utf-8"), str(source), "exec")


def test_listener_commands_use_the_shared_entrypoint_on_all_platforms(
    monkeypatch, tmp_path
):
    from types import SimpleNamespace

    import cli.commands.clap as service
    import cli.commands.clap_listener as listener

    root = tmp_path / "app"
    root.mkdir()
    python = tmp_path / "python.exe"
    pythonw = tmp_path / "pythonw.exe"
    pythonw.touch()

    for target_platform in ("win32", "darwin", "linux"):
        with monkeypatch.context() as patch:
            patch.setattr(listener.sys, "platform", target_platform)
            patch.setattr(listener.sys, "executable", str(python))
            patch.setattr(listener, "FROZEN", False)
            patch.setattr(listener, "ROOT", root)
            patch.setattr(service, "PATHS", SimpleNamespace(app_root=root))
            expected = [
                str(pythonw if target_platform == "win32" else python),
                str(root / "main.py"),
                "--clap-listener",
            ]
            assert listener.Autostart.command() == expected
            assert service._listener_command() == expected

    for target_platform, executable_name in (
        ("win32", "JARVIS.exe"),
        ("darwin", "JARVIS"),
        ("linux", "JARVIS"),
    ):
        with monkeypatch.context() as patch:
            executable = tmp_path / executable_name
            patch.setattr(listener.sys, "platform", target_platform)
            patch.setattr(listener.sys, "executable", str(executable))
            patch.setattr(listener.sys, "frozen", True, raising=False)
            patch.setattr(listener, "FROZEN", True)
            expected = [str(executable.resolve()), "--clap-listener"]
            assert listener.Autostart.command() == expected
            assert service._listener_command() == expected
