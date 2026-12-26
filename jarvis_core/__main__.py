"""Run the assistant core without Qt.

    python -m jarvis_core             talk to it in the terminal
    python -m jarvis_core --connect   serve an interface in another process

With --connect the parent writes one line to stdin, see remote.read_invitation,
and keeps stdin open: the core ends when it closes, so it never outlives the
interface that started it.

Exit codes: 0 ended, 2 not set up, 3 already running, 4 ended because the person
asked JARVIS to go (the interface then closes too), 64 wrong call.
"""

from __future__ import annotations

import asyncio
import os
import sys
import threading
import traceback
from typing import TextIO


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    given = _take_stdin()
    connect = sys.argv[1:] == ["--connect"]
    if sys.argv[1:] and not connect:
        print("Usage: python -m jarvis_core [--connect]", file=sys.stderr)
        return 64
    invitation = None
    if connect:
        from jarvis_core.remote import read_invitation

        try:
            invitation = read_invitation(given.readline())
        except (ValueError, KeyError, TypeError):
            print("--connect needs an invitation on stdin.", file=sys.stderr)
            return 64

    from core.instance_lock import InstanceLock
    from core.runtime_paths import PATHS, initialize_user_data

    initialize_user_data()
    lock = InstanceLock()
    if not lock.owned:
        print("JARVIS is already running with this profile.", file=sys.stderr)
        return 3
    try:
        return _run(PATHS, invitation, given)
    finally:
        lock.release()


def _take_stdin() -> TextIO:
    """Our input, kept from the programs we start. On Windows one of them that
    inherits a pipe we are reading from waits for that read before it begins."""
    mine = os.dup(0)
    nothing = os.open(os.devnull, os.O_RDONLY)
    os.dup2(nothing, 0)
    os.close(nothing)
    return open(mine, encoding="utf-8", errors="replace")


def _run(paths, invitation, given: TextIO) -> int:
    from memory.config_manager import (
        migrate_computer_control,
        protect_stored_secrets,
        ready_to_start,
    )

    # An interface leads through the setup, see _connected.
    if invitation is None and not ready_to_start():
        print(
            "JARVIS is not set up yet. Start the desktop application once and "
            "choose a model or enter an API key.",
            file=sys.stderr,
        )
        return 2
    try:
        protect_stored_secrets()
    except Exception as exc:
        print(f"[Config] Stored key protection failed: {type(exc).__name__}")
    try:
        migrate_computer_control()
    except Exception as exc:
        print(f"[Config] Computer control not converted: {type(exc).__name__}")

    chat_file = paths.config_dir / "ui_chats.json"
    if invitation is None:
        from main import JarvisLive

        return _in_terminal(JarvisLive, chat_file, ready_to_start, given)
    return _connected(chat_file, ready_to_start, invitation, given)


def _connected(chat_file, ready, invitation, given: TextIO) -> int:
    from core import appidentity, guithread
    from jarvis_core.remote import RemoteUi

    guithread.prepare()
    # JARVIS must not press the buttons of its own window.
    appidentity.interface_pid = invitation.interface_pid
    ui = RemoteUi(
        chat_file, ready, endpoint=invitation.endpoint, secret=invitation.secret
    )

    def watch_parent() -> None:
        while given.readline():
            pass
        ui.closed.set()

    threading.Thread(target=watch_parent, daemon=True, name="parent").start()
    if getattr(sys, "frozen", False):
        threading.Thread(target=_settle_in, daemon=True, name="settling").start()
    try:
        ui.wait_for_api_key()
        if ui.closed.is_set():
            return 0
        from main import JarvisLive

        jarvis = JarvisLive(ui)
        ui.core_started()
        jarvis.listen_for_stop_shortcut()

        def end_when_asked() -> None:
            ui.closed.wait()
            jarvis.request_shutdown()

        threading.Thread(target=end_when_asked, daemon=True, name="closing").start()
        _beside_qt(jarvis)
    finally:
        ui.close()
    return 4 if jarvis.left_on_request else 0


def _settle_in() -> None:
    """What the installed program puts outside its own folder."""
    from cli.app import migrate_legacy_autostart
    from cli.command_install import install_cli_command
    from core.runtime_paths import PATHS

    if PATHS.isolated:
        return
    try:
        install_cli_command(
            app_root=PATHS.app_root, python_executable=sys.executable, frozen=True
        )
        migrate_legacy_autostart()
    except Exception as exc:
        print(f"[CLI] The jarvis command was not installed: {type(exc).__name__}: {exc}")


def _beside_qt(jarvis) -> None:
    """The conversation on a thread of its own: Qt must have the main one."""
    from core import guithread

    failed: list[BaseException] = []

    def live() -> None:
        try:
            _until_done(jarvis)
        except BaseException as exc:
            failed.append(exc)
        finally:
            guithread.end()

    thread = threading.Thread(target=live, name="jarvis-live", daemon=True)
    thread.start()
    guithread.serve()
    thread.join()
    if failed:
        raise failed[0]


def _in_terminal(core, chat_file, ready, given: TextIO) -> int:
    from jarvis_core.console import HELP, ConsoleUi

    ui = ConsoleUi(sys.stdout, chat_file, ready)
    jarvis = core(ui)
    ui.write_log(HELP)
    jarvis.listen_for_stop_shortcut()

    def read_input() -> None:
        try:
            for line in given:
                try:
                    if not ui.handle_line(line):
                        break
                except Exception:
                    traceback.print_exc()
        finally:
            jarvis.request_shutdown()

    threading.Thread(target=read_input, daemon=True, name="console-input").start()
    _until_done(jarvis)
    return 0


def _until_done(jarvis) -> None:
    try:
        asyncio.run(jarvis.run())
    except KeyboardInterrupt:
        pass
    finally:
        jarvis.shutdown_tasks()


if __name__ == "__main__":
    raise SystemExit(main())
