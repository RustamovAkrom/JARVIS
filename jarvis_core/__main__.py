"""Run the assistant core in a terminal, without Qt."""

from __future__ import annotations

import asyncio
import sys
import threading
import traceback


def main() -> int:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    from core.instance_lock import InstanceLock
    from core.runtime_paths import PATHS, initialize_user_data

    initialize_user_data()
    lock = InstanceLock()
    if not lock.owned:
        print("JARVIS is already running with this profile.", file=sys.stderr)
        return 3
    try:
        return _run(PATHS)
    finally:
        lock.release()


def _run(paths) -> int:
    from jarvis_core.console import HELP, ConsoleUi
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

    ui = ConsoleUi(sys.stdout, paths.config_dir / "ui_chats.json", ready_to_start)
    jarvis = JarvisLive(ui)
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
    try:
        asyncio.run(jarvis.run())
    except KeyboardInterrupt:
        pass
    finally:
        jarvis.shutdown_tasks()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
