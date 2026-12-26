"""Extensible command-line interface for JARVIS.exe."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tomllib


def _version() -> str:
    from core.runtime_paths import PATHS

    for path in (
        PATHS.resource_root / "pyproject.toml",
        PATHS.app_root / "pyproject.toml",
    ):
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
            return str(data.get("project", {}).get("version", "unknown"))
        except (OSError, ValueError):
            continue
    return "unknown"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="jarvis",
        description="JARVIS desktop assistant and local automation CLI.",
    )
    parser.add_argument("--version", action="version", version=f"JARVIS {_version()}")
    parser.add_argument(
        "--clap-listener",
        dest="run_clap_listener",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--clap-smoke-test",
        dest="clap_smoke_test",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--smoke-test",
        dest="app_smoke_test",
        action="store_true",
        help=argparse.SUPPRESS,
    )

    commands = parser.add_subparsers(dest="command")

    doctor = commands.add_parser(
        "doctor",
        help="Check platform capabilities, runtime dependencies and microphone access.",
    )
    doctor.add_argument(
        "--json", action="store_true", help="Print machine-readable JSON."
    )

    cli = commands.add_parser(
        "cli",
        help="Install or repair the per-user jarvis command.",
    )
    cli_actions = cli.add_subparsers(dest="cli_action", required=True)
    cli_actions.add_parser(
        "install", help="Register the jarvis command in the user PATH."
    )

    commands.add_parser("classic", help="Open the previous window of JARVIS.")

    clap = commands.add_parser(
        "clap",
        help="Manage the built-in double-clap listener.",
        description="The start command runs detached by default and survives terminal closure.",
    )
    clap_actions = clap.add_subparsers(dest="clap_action", required=True)

    start = clap_actions.add_parser("start", help="Start the background listener.")
    start.add_argument(
        "--foreground",
        action="store_true",
        help="Keep the listener attached to this terminal (Ctrl+C stops it).",
    )
    clap_actions.add_parser("stop", help="Stop the listener.")
    clap_actions.add_parser("restart", help="Restart the listener.")

    status = clap_actions.add_parser("status", help="Show listener status.")
    status.add_argument("--json", action="store_true", help="Print JSON.")

    autostart = clap_actions.add_parser("autostart", help="Configure sign-in startup.")
    autostart.add_argument("action", choices=("enable", "disable", "status"))

    config = clap_actions.add_parser("config", help="Read or change listener settings.")
    config_actions = config.add_subparsers(dest="config_action", required=True)
    config_actions.add_parser("show", help="Show listener settings.")
    config_actions.add_parser("reset", help="Restore defaults.")
    set_config = config_actions.add_parser("set", help="Change listener settings.")
    set_config.add_argument("--claps", type=int, choices=(1, 2))
    set_config.add_argument("--sensitivity", choices=("low", "normal", "high"))
    set_config.add_argument("--level", type=float)
    set_config.add_argument("--reset-level", action="store_true")
    set_config.add_argument(
        "--notify-heard", action=argparse.BooleanOptionalAction, default=None
    )
    set_config.add_argument(
        "--greet", action=argparse.BooleanOptionalAction, default=None
    )

    return parser


def migrate_legacy_autostart() -> bool:
    from cli.commands.clap_listener import Autostart

    return Autostart.migrate_legacy()


def _attach_parent_console() -> None:
    """Attach a windowed Windows build to the terminal that invoked its CLI."""
    if sys.platform != "win32" or (sys.stdout is not None and sys.stderr is not None):
        return

    try:
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        # GUI-subsystem PyInstaller executables do not inherit console streams.
        # ATTACH_PARENT_PROCESS makes CLI output visible in PowerShell/CMD while
        # leaving Explorer launches and the background listener windowless.
        kernel32.AttachConsole(ctypes.c_uint32(0xFFFFFFFF))
    except (OSError, AttributeError):
        pass

    # If this was an Explorer/autostart invocation, keep argparse and background
    # modes safe even though there is no console to receive their output.
    for name, device, mode in (
        ("stdout", "CONOUT$", "w"),
        ("stderr", "CONOUT$", "w"),
        ("stdin", "CONIN$", "r"),
    ):
        if getattr(sys, name, None) is not None:
            continue
        try:
            stream = open(device, mode, encoding="utf-8", errors="replace")
        except OSError:
            stream = open(os.devnull, mode, encoding="utf-8", errors="replace")
        setattr(sys, name, stream)


def dispatch(argv: list[str] | None = None) -> int | None:
    """Dispatch recognized commands; None means start the normal GUI."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    if not arguments:
        return None

    _attach_parent_console()
    # Velopack owns its lifecycle arguments. Leave those invocations to the
    # packaged bootstrap below; all user-supplied arguments go through argparse.
    if arguments[0].startswith("--veloapp-"):
        return None

    parser = build_parser()
    args = parser.parse_args(arguments)

    # Reject invalid combinations before touching user data or creating folders.
    if (
        args.command == "clap"
        and args.clap_action == "config"
        and args.config_action == "set"
        and args.level is not None
        and args.reset_level
    ):
        parser.error("--level and --reset-level cannot be used together")

    # CLI modes need the same profile migration and directories as GUI mode,
    # but do not import the GUI or AI stack just to perform local operations.
    from core.runtime_paths import initialize_user_data

    initialize_user_data()

    if args.run_clap_listener:
        from cli.commands.clap_listener import run_listener

        return run_listener()

    if args.app_smoke_test:
        from core.runtime_paths import PATHS

        required = (
            PATHS.resource_root / "core" / "promt.txt",
            PATHS.resource_root / "actions",
            PATHS.resource_root / "plugins",
            PATHS.resource_root / "assets",
        )
        missing = [str(path) for path in required if not path.exists()]
        if missing:
            raise SystemExit("Packaged resources missing: " + ", ".join(missing))
        print(f"JARVIS smoke test passed ({PATHS.mode}, {PATHS.user_data_root}).")
        return 0

    if args.command == "classic":
        return None

    if args.command == "doctor":
        from cli.commands.doctor import run_doctor

        return run_doctor(as_json=args.json)

    if args.command == "cli":
        import shutil

        from cli.command_install import install_cli_command
        from core.runtime_paths import PATHS

        result = install_cli_command(
            app_root=PATHS.app_root,
            python_executable=sys.executable,
            frozen=bool(getattr(sys, "frozen", False)),
        )
        print(f"Installed jarvis command: {result.command_path}")

        if shutil.which("jarvis") is None:
            print(
                "The launcher directory is registered in your user PATH, "
                "but this process has not loaded the updated environment."
            )
            if sys.platform == "win32":
                print(
                    "For the current PowerShell session run:\n"
                    '$env:Path = "$env:LOCALAPPDATA\\Programs\\JARVIS\\bin;$env:Path"'
                )
            else:
                print(
                    'For the current terminal run: export PATH="$HOME/.local/bin:$PATH"'
                )
            print("New terminal sessions will load the persistent PATH entry.")
        elif result.path_updated:
            print("PATH updated. Open a new terminal to load the registered command.")
        else:
            print("The command is registered and available on PATH.")
        return 0

    if args.clap_smoke_test:
        from core.clap import ClapDetector
        from memory.config_manager import get_clap_listener

        settings = get_clap_listener()
        ClapDetector(claps=settings["claps"])
        print(f"JARVIS listener smoke test passed (claps={settings['claps']}).")
        return 0

    if args.command != "clap":
        parser.print_help()
        return 0

    from cli.commands import clap as service

    action = args.clap_action

    if action == "start":
        if args.foreground:
            return service.start_listener(foreground=True)
        ok, message = service.start_listener()
        print(message)
        return 0 if ok else 1

    if action == "stop":
        ok, message = service.stop_listener()
        print(message)
        return 0 if ok else 1

    if action == "restart":
        ok, message = service.restart_listener()
        print(message)
        return 0 if ok else 1

    if action == "status":
        result = service.listener_status()
        if args.json:
            print(
                json.dumps(
                    result or {"running": False, "text": "Stopped"}, ensure_ascii=False
                )
            )
        elif result is None:
            print("JARVIS listener: stopped")
        else:
            print("JARVIS listener: " + str(result.get("text") or "running"))
        return 0

    if action == "autostart":
        if args.action == "enable":
            enabled = service.set_autostart_enabled(True)
        elif args.action == "disable":
            enabled = service.set_autostart_enabled(False)
        else:
            enabled = service.autostart_enabled()
        print("Start at sign-in: " + ("enabled" if enabled else "disabled"))
        return 0

    if action == "config":
        from memory.config_manager import (
            CLAP_LISTENER_DEFAULTS,
            get_clap_listener,
            save_clap_listener,
        )

        if args.config_action == "show":
            settings = get_clap_listener()
        elif args.config_action == "reset":
            settings = save_clap_listener(**CLAP_LISTENER_DEFAULTS)
        else:
            if args.level is not None and args.reset_level:
                parser.error("--level and --reset-level cannot be used together")
            updates = {
                name: value
                for name, value in {
                    "claps": args.claps,
                    "sensitivity": args.sensitivity,
                    "notify_heard": args.notify_heard,
                    "greet": args.greet,
                }.items()
                if value is not None
            }
            if args.level is not None:
                updates["level"] = args.level
            elif args.reset_level:
                updates["level"] = None
            if not updates:
                parser.error("provide at least one setting to update")
            settings = save_clap_listener(**updates)
        # Emit only the public clap-listener fields. Avoid printing arbitrary
        # values returned by the config layer, which may contain credentials.
        # Never serialize the returned settings mapping directly.
        public_settings = {
            "claps": 1 if settings.get("claps") == 1 else 2,
            "sensitivity": (
                "low"
                if settings.get("sensitivity") == "low"
                else "high" if settings.get("sensitivity") == "high" else "normal"
            ),
            "notify_heard": settings.get("notify_heard") is True,
            "greet": settings.get("greet") is True,
        }
        print(json.dumps(public_settings, ensure_ascii=False, indent=2))
        return 0

    return 0
