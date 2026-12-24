"""Run the assistant core without Qt.

    python -m jarvis_core             talk to it in the terminal
    python -m jarvis_core --connect   serve an interface in another process

With --connect the parent writes one line to stdin, see remote.read_invitation,
and keeps stdin open: the core ends when it closes, so it never outlives the
interface that started it.
"""

from __future__ import annotations

import asyncio
import sys
import threading
import traceback


def main() -> int:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    connect = sys.argv[1:] == ["--connect"]
    if sys.argv[1:] and not connect:
        print("Usage: python -m jarvis_core [--connect]", file=sys.stderr)
        return 64
    invitation = None
    if connect:
        from jarvis_core.remote import read_invitation

        try:
            invitation = read_invitation(sys.stdin.readline())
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
        return _run(PATHS, invitation)
    finally:
        lock.release()


def _run(paths, invitation) -> int:
    from memory.config_manager import protect_stored_secrets, ready_to_start

    if not ready_to_start():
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

    from main import JarvisLive

    chat_file = paths.config_dir / "ui_chats.json"
    if invitation is None:
        return _in_terminal(JarvisLive, chat_file, ready_to_start)
    return _connected(JarvisLive, chat_file, ready_to_start, invitation)


def _connected(core, chat_file, ready, invitation) -> int:
    from core import appidentity
    from jarvis_core.remote import RemoteUi

    # JARVIS must not press the buttons of its own window.
    appidentity.interface_pid = invitation.interface_pid
    ui = RemoteUi(
        chat_file, ready, endpoint=invitation.endpoint, secret=invitation.secret
    )
    try:
        jarvis = core(ui)
        ui.core_started()

        def watch_parent() -> None:
            while sys.stdin.readline():
                pass
            ui.closed.set()

        def end_when_asked() -> None:
            ui.closed.wait()
            jarvis.request_shutdown()

        threading.Thread(target=watch_parent, daemon=True, name="parent").start()
        threading.Thread(target=end_when_asked, daemon=True, name="closing").start()
        _until_done(jarvis)
    finally:
        ui.close()
    return 0


def _in_terminal(core, chat_file, ready) -> int:
    from jarvis_core.console import HELP, ConsoleUi

    ui = ConsoleUi(sys.stdout, chat_file, ready)
    jarvis = core(ui)
    ui.write_log(HELP)

    def read_input() -> None:
        try:
            for line in sys.stdin:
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
