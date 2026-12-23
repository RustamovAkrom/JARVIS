"""Windows reminder cancellation must not depend on the display language."""

import json
import time
import types

import pytest

from actions import reminder
from core.runtime_paths import _resolve_paths, migrate_legacy_user_data

NOT_FOUND = 0x80070002
PATH_NOT_FOUND = 0x80070003
ACCESS_DENIED = 0x80070005
SERVICE_NOT_RUNNING = 0x80041315

RU_NOT_FOUND = "ОШИБКА: Не удается найти указанный файл.\r\n"
RU_DENIED = "ОШИБКА: Отказано в доступе.\r\n"
RU_OTHER = "ОШИБКА: Служба планировщика заданий не запущена.\r\n"
EN_NOT_FOUND = "ERROR: The system cannot find the file specified.\r\n"

TASK = "JARVISReminder_20260101_090000_test"


@pytest.fixture
def profile(tmp_path, monkeypatch):
    paths = types.SimpleNamespace(
        config_dir=tmp_path / "config", databases_dir=tmp_path / "databases"
    )
    paths.config_dir.mkdir()
    paths.index = paths.config_dir / "ui_reminders.json"
    paths.script = paths.databases_dir / "reminders" / f"{TASK}.py"
    paths.script.parent.mkdir(parents=True)
    paths.script.write_text("pass", encoding="utf-8")
    monkeypatch.setattr(reminder, "PATHS", paths)

    def write(due):
        row = {"id": TASK, "job_id": TASK, "due": due, "platform": "windows"}
        paths.index.write_text(json.dumps({"reminders": [row]}), encoding="utf-8")

    paths.write = write
    paths.rows = lambda: json.loads(paths.index.read_text("utf-8"))["reminders"]
    write(time.time() + 3600)
    return paths


@pytest.fixture
def schtasks(monkeypatch):
    """Fake schtasks: raw cp866 bytes, decoded the way the caller requested."""
    calls = []
    answers = {}

    def run(args, **kwargs):
        assert args[0] == "schtasks"
        calls.append(args)
        code, text = answers[args[1]]
        # Without /HRESULT the real tool exits with 1 for every failure.
        if code and "/HRESULT" not in args:
            code = 1
        # An unset encoding is what crashed the subprocess reader threads.
        stderr = text.encode("cp866").decode(kwargs["encoding"], kwargs["errors"])
        return types.SimpleNamespace(returncode=code, stdout="", stderr=stderr)

    monkeypatch.setattr(reminder.subprocess, "run", run)
    return types.SimpleNamespace(calls=calls, answers=answers)


@pytest.mark.parametrize("text", [RU_NOT_FOUND, EN_NOT_FOUND])
@pytest.mark.parametrize("code", [NOT_FOUND, NOT_FOUND - 2**32])
def test_missing_task_is_removed_in_any_language(profile, schtasks, text, code):
    schtasks.answers.update({"/Delete": (code, text), "/Query": (code, text)})

    assert reminder.cancel_reminder(TASK) == (True, "Reminder cancelled.")
    assert profile.rows() == []
    assert not profile.script.exists()


@pytest.mark.parametrize(
    ("delete", "query"),
    [
        ((ACCESS_DENIED, RU_DENIED), (0, "")),
        ((ACCESS_DENIED, RU_DENIED), (ACCESS_DENIED, RU_DENIED)),
        # A task hidden from this user must not be mistaken for a missing one.
        ((ACCESS_DENIED, RU_DENIED), (NOT_FOUND, RU_NOT_FOUND)),
        ((NOT_FOUND, RU_NOT_FOUND), (ACCESS_DENIED, RU_DENIED)),
        ((NOT_FOUND, RU_NOT_FOUND), (0, "")),
        ((PATH_NOT_FOUND, RU_NOT_FOUND), (PATH_NOT_FOUND, RU_NOT_FOUND)),
        ((SERVICE_NOT_RUNNING, RU_OTHER), (SERVICE_NOT_RUNNING, RU_OTHER)),
        # The text alone proves nothing.
        ((1, EN_NOT_FOUND), (1, EN_NOT_FOUND)),
    ],
)
def test_task_that_may_exist_is_never_reported_cancelled(
    profile, schtasks, delete, query
):
    schtasks.answers.update({"/Delete": delete, "/Query": query})

    cancelled, message = reminder.cancel_reminder(TASK)

    assert not cancelled
    assert message
    assert [row["id"] for row in profile.rows()] == [TASK]
    assert profile.script.exists()


def test_access_denied_is_named_in_the_message(profile, schtasks):
    denied = (ACCESS_DENIED, RU_DENIED)
    schtasks.answers.update({"/Delete": denied, "/Query": denied})

    assert "access denied" in reminder.cancel_reminder(TASK)[1]


def test_successful_delete_needs_no_query(profile, schtasks):
    schtasks.answers["/Delete"] = (0, "")

    assert reminder.cancel_reminder(TASK)[0]
    assert len(schtasks.calls) == 1


def test_expired_reminder_is_not_retried_on_next_start(profile, schtasks):
    profile.write(time.time() - 31 * 24 * 60 * 60)
    missing = (NOT_FOUND, RU_NOT_FOUND)
    schtasks.answers.update({"/Delete": missing, "/Query": missing})

    assert reminder.list_reminders() == []
    first_start = len(schtasks.calls)
    assert reminder.list_reminders() == []
    assert len(schtasks.calls) == first_start


@pytest.mark.parametrize(
    ("env", "inherits"),
    [
        ({"JARVIS_PROFILE_DIR": "{tmp}/other"}, False),
        ({"JARVIS_DATA_DIR": "{tmp}/other"}, False),
        ({"JARVIS_PROFILE": "test"}, False),
        # Default and shared profiles still take over the user's reminders.
        ({"JARVIS_PROFILE": "shared"}, True),
        ({}, True),
    ],
)
def test_separate_profile_does_not_inherit_real_reminders(tmp_path, env, inherits):
    source = tmp_path / "source"
    (source / "config").mkdir(parents=True)
    index = source / "config" / "ui_reminders.json"
    index.write_text('{"reminders": []}', encoding="utf-8")
    (source / "config" / "other.json").write_text("{}", encoding="utf-8")
    env = {key: value.format(tmp=tmp_path) for key, value in env.items()}
    paths = _resolve_paths(
        source_root=source,
        frozen=False,
        env={"LOCALAPPDATA": str(tmp_path / "local"), **env},
        system="win32",
    )

    migrate_legacy_user_data(paths, home=tmp_path / "home")

    assert (paths.config_dir / "ui_reminders.json").exists() is inherits
    assert (paths.config_dir / "other.json").exists()
    assert index.exists()
