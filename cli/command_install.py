"""Install the per-user jarvis command without requiring administrator rights.

Source installs point the shim at the active Python environment and checkout.
Frozen installs point it at the packaged executable. PATH changes are scoped to
the current user and are written with platform-native mechanisms.
"""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

_BEGIN = "# >>> JARVIS CLI PATH >>>"
_END = "# <<< JARVIS CLI PATH <<<"
_MARKER = "JARVIS CLI MANAGED"


@dataclass(frozen=True)
class InstallResult:
    command_path: Path
    bin_dir: Path
    path_updated: bool
    shell_files: tuple[Path, ...] = ()


def _system_name(system: str | None = None) -> str:
    value = system or sys.platform
    if value in {"win32", "Windows"}:
        return "Windows"
    if value in {"darwin", "Darwin"}:
        return "Darwin"
    if value.startswith("linux") or value == "Linux":
        return "Linux"
    raise RuntimeError(f"Unsupported operating system: {value}")


def _merge_path(existing: str, entry: str, *, separator: str) -> tuple[str, bool]:
    """Prepend an entry unless an equivalent path is already present."""
    normalized = os.path.normcase(os.path.normpath(entry)).rstrip("\\/")
    for item in existing.split(separator):
        if (
            item
            and os.path.normcase(os.path.normpath(item)).rstrip("\\/") == normalized
        ):
            return existing, False
    return (f"{entry}{separator}{existing}" if existing else entry), True


def _write_atomic(path: Path, content: str, *, executable: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        temporary.write_text(content, encoding="utf-8", newline="")
        if executable:
            temporary.chmod(0o755)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _windows_launcher(command: list[str], cwd: Path) -> str:
    return (
        "@echo off\r\n"
        f"rem {_MARKER}\r\n"
        f"cd /d {subprocess.list2cmdline([str(cwd)])}\r\n"
        "if errorlevel 1 exit /b 1\r\n"
        f"{subprocess.list2cmdline(command)} %*\r\n"
        "exit /b %ERRORLEVEL%\r\n"
    )


def _posix_launcher(command: list[str], cwd: Path) -> str:
    return (
        "#!/bin/sh\n"
        f"# {_MARKER}\n"
        f"cd {shlex.quote(str(cwd))} || exit 1\n"
        f"exec {' '.join(shlex.quote(part) for part in command)} \"$@\"\n"
    )


def _shell_block(*, fish: bool = False) -> str:
    if fish:
        return (
            f"{_BEGIN}\n"
            'if test -d "$HOME/.local/bin"\n'
            '    fish_add_path --global --path "$HOME/.local/bin"\n'
            "end\n"
            f"{_END}"
        )
    return (
        f"{_BEGIN}\n"
        'case ":$PATH:" in\n'
        '  *":$HOME/.local/bin:"*) ;;\n'
        '  *) export PATH="$HOME/.local/bin:$PATH" ;;\n'
        "esac\n"
        f"{_END}"
    )


def _ensure_shell_block(path: Path, block: str) -> bool:
    previous = path.read_text(encoding="utf-8") if path.exists() else ""
    start = previous.find(_BEGIN)
    end = previous.find(_END, start + len(_BEGIN)) if start >= 0 else -1
    if start >= 0 and end >= 0:
        end += len(_END)
        updated = previous[:start] + block + previous[end:]
    else:
        updated = previous.rstrip()
        updated = f"{updated}\n\n{block}\n" if updated else f"{block}\n"
    if updated == previous:
        return False
    _write_atomic(path, updated)
    return True


def _register_windows_path(bin_dir: Path) -> bool:
    import winreg

    with winreg.CreateKeyEx(
        winreg.HKEY_CURRENT_USER,
        "Environment",
        0,
        winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE,
    ) as key:
        try:
            existing, value_type = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            existing, value_type = "", winreg.REG_EXPAND_SZ
        merged, changed = _merge_path(str(existing), str(bin_dir), separator=";")
        if changed:
            if value_type not in (winreg.REG_SZ, winreg.REG_EXPAND_SZ):
                value_type = winreg.REG_EXPAND_SZ
            winreg.SetValueEx(key, "Path", 0, value_type, merged)

    if changed:
        # Notify already-running applications that the user environment changed.
        try:
            import ctypes

            result = ctypes.c_ulong()
            ctypes.windll.user32.SendMessageTimeoutW(
                0xFFFF, 0x001A, 0, "Environment", 0x0002, 5000, ctypes.byref(result)
            )
        except Exception:
            # PATH is already written. A notification failure must not turn a
            # successful per-user registration into an installation failure.
            pass
    return changed


def install_cli_command(
    *,
    app_root: str | Path | None = None,
    python_executable: str | Path | None = None,
    frozen: bool | None = None,
    home: str | Path | None = None,
    env: dict[str, str] | None = None,
    system: str | None = None,
) -> InstallResult:
    """Create jarvis in a per-user bin directory and register that directory.

    Pass app_root and python_executable from setup.py for source installs.
    Frozen builds use the executable itself, so updates keep the shim independent
    from the Python runtime and its virtual environment.
    """
    platform = _system_name(system)
    environment = dict(os.environ if env is None else env)
    user_home = Path(home or Path.home()).expanduser().resolve()
    is_frozen = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
    default_root = (
        Path(sys.executable).resolve().parent
        if is_frozen
        else Path(__file__).resolve().parents[1]
    )
    root = Path(app_root or default_root).expanduser().resolve()
    interpreter = Path(python_executable or sys.executable).expanduser().resolve()

    if is_frozen:
        command = [str(interpreter)]
    else:
        main_script = root / "main.py"
        if not main_script.is_file():
            raise FileNotFoundError(f"JARVIS entrypoint not found: {main_script}")
        command = [str(interpreter), str(main_script)]

    if platform == "Windows":
        local_app_data = Path(
            environment.get("LOCALAPPDATA", user_home / "AppData" / "Local")
        )
        bin_dir = local_app_data / "Programs" / "JARVIS" / "bin"
        command_path = bin_dir / "jarvis.cmd"
        content = _windows_launcher(command, root)
        if command_path.exists() and _MARKER not in command_path.read_text(
            encoding="utf-8", errors="replace"
        ):
            raise FileExistsError(
                f"Refusing to overwrite an unrelated command: {command_path}"
            )
        _write_atomic(command_path, content)
        changed = _register_windows_path(bin_dir)
        return InstallResult(command_path, bin_dir, changed)

    bin_dir = user_home / ".local" / "bin"
    command_path = bin_dir / "jarvis"
    content = _posix_launcher(command, root)
    if command_path.exists() and _MARKER not in command_path.read_text(
        encoding="utf-8", errors="replace"
    ):
        raise FileExistsError(
            f"Refusing to overwrite an unrelated command: {command_path}"
        )
    _write_atomic(command_path, content, executable=True)

    shell = Path(environment.get("SHELL", "")).name
    if shell == "fish":
        shell_files = (user_home / ".config" / "fish" / "conf.d" / "jarvis.fish",)
        block = _shell_block(fish=True)
    elif shell == "zsh":
        shell_files = (user_home / ".zprofile", user_home / ".zshrc")
        block = _shell_block()
    elif shell == "bash":
        login_file = user_home / ".bash_profile"
        if not login_file.exists():
            login_file = user_home / ".profile"
        shell_files = (login_file, user_home / ".bashrc")
        block = _shell_block()
    else:
        shell_files = (user_home / ".profile", user_home / ".zprofile")
        block = _shell_block()

    changed_files = tuple(
        path for path in shell_files if _ensure_shell_block(path, block)
    )
    return InstallResult(command_path, bin_dir, bool(changed_files), changed_files)
