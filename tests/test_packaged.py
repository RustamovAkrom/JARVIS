"""What the packaged core does differently, see cli/packaged.py."""

import sys
from types import SimpleNamespace

import pytest

from cli import packaged
from core import paths, runtime_paths
from core.system import window_program


@pytest.fixture
def release(tmp_path, monkeypatch):
    app = tmp_path / "current"
    app.mkdir()
    core = app / "jarvis-core.exe"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(core))
    monkeypatch.setattr(sys, "argv", [str(core)])
    places = SimpleNamespace(
        app_root=app,
        resource_root=app / "_internal",
        databases_dir=tmp_path / "data" / "databases",
        user_data_root=tmp_path / "data",
        isolated=False,
    )
    monkeypatch.setattr(runtime_paths, "PATHS", places)
    return places


def test_without_arguments_the_window_opens(release, monkeypatch):
    started = []
    monkeypatch.setattr(packaged.subprocess, "Popen", lambda c, **_: started.append(c))
    assert not packaged.open_window(), "this release has no window"
    window = release.app_root / window_program._RELEASED
    window.touch()
    assert packaged.open_window()
    assert started == [[str(window)]]
    # An old release, where this name is the core itself.
    monkeypatch.setattr(sys, "executable", str(window))
    assert window_program.find(release.app_root) is None


def test_scheduled_scripts_of_ours_run_and_no_others(release, tmp_path):
    folder = release.databases_dir / "reminders"
    folder.mkdir(parents=True)
    done = tmp_path / "done"
    code = f"import sys; open({str(done)!r}, 'w').write(' '.join(sys.argv[1:]))"
    (folder / "tea.py").write_text(code, "utf-8")
    # Scheduled when the data was still elsewhere.
    before = tmp_path / "JARVIS" / "databases" / "reminders" / "tea.py"
    assert packaged.run_script([str(before), "--scheduled"])
    assert done.read_text() == "--scheduled"
    stranger = tmp_path / "stranger.py"
    stranger.write_text(code, "utf-8")
    assert not packaged.run_script([str(stranger)])
    assert not packaged.run_script(["clap", "status"])
    assert not packaged.run_script([])


def test_a_packaged_program_keeps_nothing_beside_itself(release):
    assert paths.data_dir() == release.user_data_root


def test_a_release_has_every_file_that_is_no_module():
    """JARVIS.spec names folders; a new one is easily forgotten."""
    import subprocess
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    listed = subprocess.run(
        ["git", "ls-files"], cwd=root, capture_output=True, text=True, check=True
    ).stdout.split("\n")
    spec = (root / "JARVIS.spec").read_text("utf-8")
    not_shipped = {"desktop", "docs", "tests", "tools", "config", "memory"}
    # Only shown in the README.
    not_shipped |= {"assets/images"}
    folders = set()
    for name in listed:
        parts = name.split("/")
        if len(parts) < 2 or name.endswith(".py") or name.startswith("."):
            continue
        folders.add("/".join(parts[:2]) if parts[0] == "assets" else parts[0])
    missing = [folder for folder in folders - not_shipped if f'"{folder}"' not in spec]
    assert not missing


def test_from_source_nothing_of_it_applies(monkeypatch, tmp_path):
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert not packaged.open_window()
    assert not packaged.run_script([str(tmp_path / "reminders" / "tea.py")])
