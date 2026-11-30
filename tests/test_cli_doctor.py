from __future__ import annotations

import pytest

from cli.app import build_parser, dispatch


def test_cli_exposes_cross_platform_doctor_command():
    args = build_parser().parse_args(["doctor", "--json"])
    assert args.command == "doctor"
    assert args.json is True


def test_unknown_cli_commands_fail_instead_of_opening_gui():
    with pytest.raises(SystemExit) as exc:
        dispatch(["not-a-command"])
    assert exc.value.code == 2


def test_cli_install_command_is_exposed():
    args = build_parser().parse_args(["cli", "install"])
    assert args.command == "cli"
    assert args.cli_action == "install"
