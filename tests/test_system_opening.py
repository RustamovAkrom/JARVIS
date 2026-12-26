"""Opening files and addresses: what each system is asked to do."""

import subprocess
import sys

import pytest

from core.system import opening


@pytest.fixture
def asked(monkeypatch):
    calls = []
    monkeypatch.setattr(
        opening.os, "startfile", lambda t: calls.append(["startfile", t]), raising=False
    )
    monkeypatch.setattr(opening.subprocess, "run", lambda c, **k: calls.append(c))
    monkeypatch.setattr(opening.subprocess, "Popen", lambda c, **k: calls.append(c))
    return calls


@pytest.mark.parametrize(
    ("system", "program"),
    [("win32", "startfile"), ("darwin", "open"), ("linux", "xdg-open")],
)
def test_each_system_uses_its_own_opener(monkeypatch, asked, system, program):
    monkeypatch.setattr(sys, "platform", system)
    opening.open_target("https://example.com/?a=1&b=2")
    assert asked == [[program, "https://example.com/?a=1&b=2"]]


def test_a_file_is_selected_or_its_folder_opened(monkeypatch, asked, tmp_path):
    file = tmp_path / "a report, final.txt"
    file.write_text("x", encoding="utf-8")
    for system in ("win32", "darwin", "linux"):
        monkeypatch.setattr(sys, "platform", system)
        opening.show_in_folder(file)
    assert asked == [
        f'explorer /select,"{file}"',
        ["open", "-R", str(file)],
        ["xdg-open", str(tmp_path)],
    ]


def test_a_folder_is_opened_itself(monkeypatch, asked, tmp_path):
    monkeypatch.setattr(sys, "platform", "linux")
    opening.show_in_folder(tmp_path)
    assert asked == [["xdg-open", str(tmp_path)]]


@pytest.mark.parametrize("target", ["", "-a Calculator", "--args"])
def test_an_option_is_never_passed_on(asked, target):
    with pytest.raises(ValueError):
        opening.open_target(target)
    assert asked == []


def test_a_refusal_reaches_the_caller(monkeypatch):
    def refuse(command, **_):
        raise subprocess.CalledProcessError(1, command)

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(opening.subprocess, "run", refuse)
    with pytest.raises(subprocess.CalledProcessError):
        opening.open_target("missing.txt")
