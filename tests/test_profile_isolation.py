"""A separate profile never receives the user's real data. All data is made up."""

import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from core import lecture_recorder, runtime_paths
from core.runtime_paths import _resolve_paths, migrate_legacy_user_data

ROOT = Path(__file__).resolve().parents[1]
DUMMY = "dummy-secret-for-tests"

PRIVATE = (
    "config/api_keys.json",
    "config/connected_apps.json",
    "config/plugin_settings.json",
    "config/google_token.json",
    "config/ui_reminders.json",
    "config/ui_chat.json",
    "config/ui_chats.json",
    "config/ui_history.json",
    "config/obsidian_vault.json",
    "config/certs/jarvis.key",
    "config/whatsapp_web/Default/Cookies",
    "config/backups/settings-reset-1/api_keys.json",
    "config/a_file_added_later.json",
    "memory/long_term.json",
    "memory/conversations/2026-01-01.jsonl",
)
FROM_HOME = {
    ".jarvis/reminders/task.py": "databases/reminders/task.py",
    ".jarvis_profiles/chrome/Cookies": "cache/browser_profiles/chrome/Cookies",
    ".jarvis/background_tasks.json": "databases/background_tasks.json",
}

SEPARATE = [
    {"JARVIS_PROFILE_DIR": "{tmp}/chosen"},
    {"JARVIS_DATA_DIR": "{tmp}/chosen"},
    {"JARVIS_PROFILE": "test"},
]
# How the program runs, and the profile that run uses unless told otherwise.
RUNS = {
    "source": "local/JARVIS-data/profiles/development",
    "source-debug": "app",
    "portable": "local/JARVIS-data/profiles/portable",
    "installed": "local/JARVIS-data",
}


def fill(root, names):
    for name in names:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(DUMMY, encoding="utf-8")


def snapshot(root):
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file()
    }


@pytest.fixture
def machine(tmp_path, monkeypatch):
    """Legacy data in every place that the migration has ever read."""
    app = tmp_path / "app"
    local = tmp_path / "local"
    fill(app, PRIVATE)
    fill(tmp_path / "home", FROM_HOME)
    monkeypatch.setattr(runtime_paths, "_local_data_root", lambda *a: local)

    def paths(run, env):
        env = {key: value.format(tmp=tmp_path) for key, value in env.items()}
        env["LOCALAPPDATA"] = str(local)
        if run == "source-debug":
            env["DEBUG"] = "true"
        if run == "installed":
            app.mkdir(exist_ok=True)
        executable = app / "JARVIS.exe"
        if run == "installed":
            executable = app / "current" / "JARVIS.exe"
            fill(app / "current", PRIVATE)
            (app / "Update.exe").touch()
        return _resolve_paths(
            source_root=app,
            executable=executable,
            frozen=not run.startswith("source"),
            env=env,
            system="win32",
        )

    return paths


@pytest.mark.parametrize("env", SEPARATE, ids=lambda env: next(iter(env)))
@pytest.mark.parametrize("run", RUNS)
def test_separate_profile_receives_nothing(machine, tmp_path, run, env):
    # Data of the other profiles of this computer must stay theirs too.
    fill(tmp_path / "local" / "JARVIS", PRIVATE)
    fill(tmp_path / "local" / "JARVIS" / "profiles" / "development", PRIVATE)
    paths = machine(run, env)
    before = snapshot(tmp_path)

    assert paths.isolated
    assert paths.user_data_root != paths.app_root
    assert migrate_legacy_user_data(paths, home=tmp_path / "home") == []
    assert snapshot(tmp_path) == before
    assert not paths.user_data_root.exists()


@pytest.mark.parametrize("env", [{}, {"JARVIS_PROFILE": "shared"}])
@pytest.mark.parametrize("run", RUNS)
def test_default_and_shared_profiles_still_migrate(machine, tmp_path, run, env):
    paths = machine(run, env)
    originals = snapshot(paths.app_root)

    copied = migrate_legacy_user_data(paths, home=tmp_path / "home")

    expected = RUNS[run]
    if env and run != "source-debug":
        expected = "local/JARVIS-data"
    assert not paths.isolated
    assert paths.user_data_root == tmp_path / expected
    for name in (*PRIVATE, *FROM_HOME.values()):
        assert (paths.user_data_root / name).read_text("utf-8") == DUMMY, name
    # Everything was copied, nothing moved; a second start copies nothing.
    after = snapshot(paths.app_root)
    assert originals.items() <= after.items()
    assert copied
    assert migrate_legacy_user_data(paths, home=tmp_path / "home") == []


def test_debug_run_still_takes_over_the_older_profiles(machine, tmp_path):
    old = tmp_path / "local" / "JARVIS" / "profiles" / "development"
    fill(old, ["config/only_there.json"])
    paths = machine("source-debug", {})

    migrate_legacy_user_data(paths, home=tmp_path / "none")

    assert (paths.config_dir / "only_there.json").read_text("utf-8") == DUMMY


def child(tmp_path, code, **env):
    """Run code against a throwaway checkout that has its own .env file."""
    checkout = tmp_path / "checkout"
    (checkout / "core").mkdir(parents=True)
    for name in ("__init__.py", "runtime_paths.py", "paths.py", "security_logging.py"):
        source = ROOT / "core" / name
        if source.exists():
            (checkout / "core" / name).write_bytes(source.read_bytes())
    (checkout / ".env").write_text(
        f"DEBUG=true\nGOOGLE_API_KEY={DUMMY}\nGITHUB_TOKEN={DUMMY}\n", encoding="utf-8"
    )
    clean = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith("JARVIS_") and key.upper() != "DEBUG"
    }
    result = subprocess.run(
        [sys.executable, "-c", "import os, json\n" + code],
        cwd=checkout,
        env={**clean, "PYTHONPATH": str(checkout), "PYTHONUTF8": "1", **env},
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    return checkout, json.loads(result.stdout)


REPORT = """
from core import paths
from core.runtime_paths import PATHS
print(json.dumps({
    "keys": [os.environ.get("GOOGLE_API_KEY"), os.environ.get("GITHUB_TOKEN")],
    "debug": PATHS.debug,
    "root": str(PATHS.user_data_root),
    "plugins_read": str(paths.api_keys_file()),
}))
"""


def test_separate_profile_ignores_the_checkout_keys(tmp_path):
    chosen = tmp_path / "chosen"

    _, seen = child(tmp_path, REPORT, JARVIS_PROFILE_DIR=str(chosen))

    assert seen["keys"] == [None, None]
    assert seen["debug"] is True
    assert Path(seen["root"]) == chosen.resolve()
    # Plugins ask core.paths; it used to answer with the program folder.
    assert Path(seen["plugins_read"]) == chosen.resolve() / "config" / "api_keys.json"


def test_default_profile_still_uses_the_checkout(tmp_path):
    checkout, seen = child(tmp_path, REPORT)

    assert seen["keys"] == [DUMMY, DUMMY]
    assert Path(seen["root"]) == checkout.resolve()
    assert Path(seen["plugins_read"]) == checkout.resolve() / "config" / "api_keys.json"


def test_separate_profile_does_not_list_the_users_lectures(monkeypatch, tmp_path):
    chosen = _resolve_paths(
        source_root=tmp_path / "app",
        frozen=False,
        env={"JARVIS_PROFILE_DIR": str(tmp_path / "chosen")},
    )
    monkeypatch.setattr(lecture_recorder, "PATHS", chosen)

    assert lecture_recorder.recording_roots() == [chosen.lectures_dir]


@pytest.mark.parametrize("isolated", [True, False])
def test_separate_profile_does_not_open_the_users_browser(
    monkeypatch, tmp_path, isolated
):
    from actions import browser_control

    firefox = tmp_path / "Mozilla" / "Firefox"
    (firefox / "own").mkdir(parents=True)
    (firefox / "profiles.ini").write_text("[Profile0]\nPath=own\nDefault=1\n", "utf-8")
    chrome = tmp_path / "Google" / "Chrome" / "User Data"
    chrome.mkdir(parents=True)
    monkeypatch.setattr(browser_control, "_OS", "Windows")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path))
    paths = _resolve_paths(
        source_root=tmp_path / "app",
        frozen=False,
        env={"JARVIS_PROFILE_DIR": str(tmp_path / "chosen")} if isolated else {},
        system="win32",
    )
    monkeypatch.setattr(browser_control, "PATHS", paths)

    used = browser_control._real_profile_dir("chrome")

    assert (Path(used) == chrome) is not isolated
    assert (browser_control._firefox_profile_dir() is None) is isolated


def test_this_test_run_is_isolated_and_offline():
    paths = runtime_paths.PATHS

    assert paths.isolated
    assert ROOT not in (paths.user_data_root, *paths.user_data_root.parents)
    with pytest.raises(socket.gaierror):
        socket.create_connection(("generativelanguage.googleapis.com", 443), 1)


@pytest.mark.parametrize("isolated", [True, False])
def test_separate_profile_keeps_its_own_background_tasks(
    monkeypatch, tmp_path, isolated
):
    """The engine resumes unfinished tasks from this folder at start-up."""
    from core.tasks import desktop

    paths = _resolve_paths(
        source_root=tmp_path / "app",
        frozen=False,
        env={"JARVIS_PROFILE_DIR": str(tmp_path / "chosen")} if isolated else {},
    )
    monkeypatch.setattr(runtime_paths, "PATHS", paths)
    root = tmp_path / "chosen" if isolated else ROOT

    assert desktop.tasks_dir() == root / "memory" / "tasks"
    assert desktop.reports_dir() == root / "reports"
    assert desktop.agents_dir() == ROOT / "agents"
