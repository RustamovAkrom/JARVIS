from __future__ import annotations

import os
from pathlib import Path

import pytest

from cli.command_install import (
    _merge_path,
    _windows_launcher,
    install_cli_command,
)


def _source_tree(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "JARVIS Source"
    root.mkdir()
    (root / "main.py").write_text("print('JARVIS')", encoding="utf-8")
    interpreter = tmp_path / "venv" / ("python.exe" if os.name == "nt" else "python")
    return root, interpreter


def test_linux_installs_executable_command_and_shell_path(tmp_path):
    root, python = _source_tree(tmp_path)
    result = install_cli_command(
        app_root=root,
        python_executable=python,
        frozen=False,
        home=tmp_path / "home",
        env={"SHELL": "/bin/bash", "PATH": ""},
        system="Linux",
    )

    assert result.command_path == tmp_path / "home" / ".local" / "bin" / "jarvis"
    assert result.command_path.is_file()
    if os.name != "nt":
        assert os.access(result.command_path, os.X_OK)
    script = result.command_path.read_text(encoding="utf-8")
    assert str(python.resolve()) in script
    assert str((root / "main.py").resolve()) in script
    assert "cd " in script
    assert result.path_updated is True
    assert (tmp_path / "home" / ".profile").is_file()
    assert (tmp_path / "home" / ".bashrc").is_file()


def test_installer_is_idempotent_and_does_not_duplicate_shell_block(tmp_path):
    root, python = _source_tree(tmp_path)
    home = tmp_path / "home"
    kwargs = {
        "app_root": root,
        "python_executable": python,
        "frozen": False,
        "home": home,
        "env": {"SHELL": "/bin/zsh", "PATH": ""},
        "system": "Darwin",
    }

    first = install_cli_command(**kwargs)
    second = install_cli_command(**kwargs)
    zprofile = (home / ".zprofile").read_text(encoding="utf-8")

    assert first.path_updated is True
    assert second.path_updated is False
    assert zprofile.count("# >>> JARVIS CLI PATH >>>") == 1
    assert zprofile.count("# <<< JARVIS CLI PATH <<<") == 1
    assert (home / ".zshrc").is_file()


def test_fish_installer_uses_fish_startup_directory(tmp_path):
    root, python = _source_tree(tmp_path)
    home = tmp_path / "home"
    result = install_cli_command(
        app_root=root,
        python_executable=python,
        frozen=False,
        home=home,
        env={"SHELL": "/usr/bin/fish", "PATH": ""},
        system="Linux",
    )
    fish_config = home / ".config" / "fish" / "conf.d" / "jarvis.fish"

    assert fish_config.is_file()
    assert "fish_add_path" in fish_config.read_text(encoding="utf-8")
    assert result.shell_files == (fish_config,)


def test_path_merge_is_idempotent():
    existing = "/usr/bin:/home/user/.local/bin"
    merged, changed = _merge_path(
        existing, "/home/user/.local/bin", separator=":"
    )
    assert merged == existing
    assert changed is False


def test_windows_launcher_forwards_arguments_and_changes_directory(tmp_path):
    command = _windows_launcher(
        [str(tmp_path / "venv" / "python.exe"), str(tmp_path / "main.py")],
        tmp_path / "JARVIS Source",
    )
    assert "JARVIS CLI MANAGED" in command
    assert "cd /d" in command
    assert "%*" in command
    assert "exit /b %ERRORLEVEL%" in command


def test_installer_refuses_to_overwrite_an_unrelated_command(tmp_path):
    root, python = _source_tree(tmp_path)
    home = tmp_path / "home"
    command_path = home / ".local" / "bin" / "jarvis"
    command_path.parent.mkdir(parents=True)
    command_path.write_text("not managed by JARVIS", encoding="utf-8")

    with pytest.raises(FileExistsError):
        install_cli_command(
            app_root=root,
            python_executable=python,
            frozen=False,
            home=home,
            env={"SHELL": "/bin/bash", "PATH": ""},
            system="Linux",
        )


def test_macos_installs_zsh_command_for_login_and_interactive_shells(tmp_path):
    root, python = _source_tree(tmp_path)
    home = tmp_path / "home"
    result = install_cli_command(
        app_root=root,
        python_executable=python,
        frozen=False,
        home=home,
        env={"SHELL": "/bin/zsh", "PATH": ""},
        system="Darwin",
    )

    assert result.command_path.is_file()
    assert (home / ".zprofile").is_file()
    assert (home / ".zshrc").is_file()
    assert result.path_updated is True


def test_bash_existing_profile_gets_managed_path_without_overwrite(tmp_path):
    root, python = _source_tree(tmp_path)
    home = tmp_path / "home"
    home.mkdir()
    profile = home / ".bash_profile"
    profile.write_text("# existing profile settings\n", encoding="utf-8")

    install_cli_command(
        app_root=root,
        python_executable=python,
        frozen=False,
        home=home,
        env={"SHELL": "/bin/bash", "PATH": ""},
        system="Linux",
    )

    content = profile.read_text(encoding="utf-8")
    assert content.startswith("# existing profile settings")
    assert content.count("# >>> JARVIS CLI PATH >>>") == 1
