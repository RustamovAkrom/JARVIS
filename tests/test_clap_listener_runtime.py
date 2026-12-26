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


def test_a_clap_opens_the_new_window_where_it_is_built(monkeypatch, tmp_path):
    import cli.commands.clap_listener as listener
    from core.system import window_program

    monkeypatch.setattr(listener, "ROOT", tmp_path)
    monkeypatch.setattr(listener, "FROZEN", False)
    assert listener.start_command()[-1] == str(tmp_path / "main.py")
    program = tmp_path / "desktop/target/release" / window_program._NAME
    program.parent.mkdir(parents=True)
    program.touch()
    assert listener.start_command() == [str(program)]


def test_the_microphone_stays_free_while_the_new_window_runs(monkeypatch, tmp_path):
    import psutil

    import cli.commands.clap_listener as listener
    from core.system import window_program

    program = tmp_path / window_program._NAME
    program.touch()
    monkeypatch.setattr(listener, "ROOT", tmp_path)
    monkeypatch.setattr(listener, "FROZEN", False)
    window = SimpleNamespace(
        pid=os.getpid() + 1,
        info={"name": program.name},
        exe=lambda: str(program),
        cmdline=lambda: [str(program)],
        cwd=lambda: str(tmp_path),
    )
    monkeypatch.setattr(psutil, "process_iter", lambda *_: [window])
    assert listener.jarvis_running()
    window.exe = lambda: str(tmp_path / "other" / program.name)
    assert not listener.jarvis_running(), "that is another copy"
    # The core alone, while its window starts again.
    window.info = {"name": "python.exe"}
    window.cmdline = lambda: ["python.exe", "-m", "jarvis_core", "--connect"]
    assert listener.jarvis_running()


def test_the_listener_is_asked_without_qt(monkeypatch):
    import pytest

    pytest.importorskip("PyQt6.QtNetwork")
    import threading

    from PyQt6.QtNetwork import QLocalServer
    from PyQt6.QtWidgets import QApplication

    from core import clap_ipc

    monkeypatch.setattr(clap_ipc, "server_name", lambda: f"jarvis-test-{os.getpid()}")
    assert clap_ipc.ask("ping", 500) is None
    global _app  # for the other tests too; Qt has only one
    app = _app = QApplication.instance() or QApplication([])
    server = QLocalServer()
    assert server.listen(clap_ipc.server_name())

    def connected():
        line = server.nextPendingConnection()

        def answer():
            asked = bytes(line.readAll()).decode().strip()
            line.write(b'{"listening": true}\n' if asked == "status" else b"?\n")
            line.flush()
            line.disconnectFromServer()

        line.readyRead.connect(answer)

    server.newConnection.connect(connected)
    got = []
    asking = threading.Thread(target=lambda: got.append(clap_ipc.status()))
    asking.start()
    while asking.is_alive():
        app.processEvents()
    server.close()
    assert got == [{"listening": True}]


def test_listener_does_not_take_its_own_launcher_for_jarvis(monkeypatch, tmp_path):
    """The Python of a virtual environment on Windows starts a second one with
    the same command. The listener waited for ever for the first to close."""
    import psutil

    import cli.commands.clap_listener as listener

    monkeypatch.setattr(listener, "FROZEN", False)
    monkeypatch.setattr(listener, "ROOT", tmp_path)
    monkeypatch.setattr(listener.window_program, "is_running", lambda _: False)
    main = str(tmp_path / "main.py")

    def process(*arguments):
        return SimpleNamespace(
            pid=os.getpid() + 1,
            info={"name": "pythonw.exe"},
            cmdline=lambda: ["pythonw.exe", main, *arguments],
            cwd=lambda: str(tmp_path),
        )

    monkeypatch.setattr(psutil, "process_iter", lambda *_: [process("--clap-listener")])
    assert listener.jarvis_running() is False
    monkeypatch.setattr(psutil, "process_iter", lambda *_: [process()])
    assert listener.jarvis_running() is True
