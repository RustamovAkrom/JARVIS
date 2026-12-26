"""Windows reminder cancellation must not depend on the display language."""

import json
import subprocess
import sys
import time
import types

import pytest

from actions import reminder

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


GONE = (NOT_FOUND, RU_NOT_FOUND)
DENIED = (ACCESS_DENIED, RU_DENIED)
FOUND = (0, "")


def assert_kept(profile, result):
    """The reminder is still listed, with its script, and the user is told why."""
    cancelled, message = result
    assert not cancelled
    assert message
    assert [row["id"] for row in profile.rows()] == [TASK]
    assert profile.script.exists()
    return message


def test_task_that_does_not_exist_is_confirmed_by_both_calls(profile, schtasks):
    schtasks.answers.update({"/Delete": GONE, "/Query": GONE})

    assert reminder.cancel_reminder(TASK)[0]
    assert [call[1] for call in schtasks.calls] == ["/Delete", "/Query"]
    assert all(TASK in call and "/HRESULT" in call for call in schtasks.calls)


def test_access_denied_keeps_the_reminder(profile, schtasks):
    schtasks.answers.update({"/Delete": DENIED, "/Query": FOUND})

    assert_kept(profile, reminder.cancel_reminder(TASK))


@pytest.mark.parametrize(("delete", "query"), [(DENIED, GONE), (GONE, DENIED)])
def test_hidden_task_is_not_a_missing_one(profile, schtasks, delete, query):
    """One call sees no task, the other is refused: the task is there."""
    schtasks.answers.update({"/Delete": delete, "/Query": query})

    message = assert_kept(profile, reminder.cancel_reminder(TASK))
    assert "access denied" in message


@pytest.mark.parametrize("query", [PATH_NOT_FOUND, NOT_FOUND, ACCESS_DENIED])
def test_inaccessible_folder_is_not_a_missing_task(profile, schtasks, query):
    """Windows 11 answers "path not found" for existing tasks in a folder that
    this account may not open (seen with \\Microsoft\\Windows\\UpdateOrchestrator)."""
    schtasks.answers.update(
        {"/Delete": (PATH_NOT_FOUND, RU_NOT_FOUND), "/Query": (query, RU_NOT_FOUND)}
    )

    assert_kept(profile, reminder.cancel_reminder(TASK))


def test_query_that_still_finds_the_task_wins_over_delete(profile, schtasks):
    schtasks.answers.update({"/Delete": GONE, "/Query": FOUND})

    message = assert_kept(profile, reminder.cancel_reminder(TASK))
    assert "still reports" in message


@pytest.mark.parametrize("query", [1, 0x80070006, 0x800706BA, 0xC0000142])
def test_unknown_query_failure_proves_nothing(profile, schtasks, query):
    schtasks.answers.update({"/Delete": GONE, "/Query": (query, "")})

    message = assert_kept(profile, reminder.cancel_reminder(TASK))
    assert f"0x{query:08X}" in message


@pytest.fixture
def raw_output(monkeypatch):
    """schtasks as a real child process, so that Python really decodes bytes."""
    real_run = subprocess.run

    def use(code, output):
        script = (
            f"import os, sys; os.write(2, {output!r}); sys.stderr.flush(); "
            f"os._exit({code if sys.platform == 'win32' else 1})"
        )

        def run(args, **kwargs):
            assert args[0] == "schtasks"
            result = real_run([sys.executable, "-I", "-c", script], **kwargs)
            result.returncode = code  # POSIX keeps only eight bits
            return result

        monkeypatch.setattr(reminder.subprocess, "run", run)

    return use


BYTES = {
    "russian": RU_DENIED.encode("cp866"),
    "german": "FEHLER: Zugriff verweigert für Aufgabe.\r\n".encode("cp850"),
    "japanese": "エラー: アクセスが拒否されました。\r\n".encode("cp932"),
    "invalid in every code page": bytes(range(0x80, 0x100)),
    "cut in the middle of a character": "ошибка".encode()[:-1],
    "utf-16": "ERROR: Access is denied.".encode("utf-16"),
    "empty": b"",
}


@pytest.mark.parametrize("output", BYTES.values(), ids=BYTES)
@pytest.mark.parametrize(
    ("code", "cancelled"),
    [(NOT_FOUND, True), (ACCESS_DENIED, False), (PATH_NOT_FOUND, False), (1, False)],
)
def test_only_the_code_decides_whatever_the_text_decodes_to(
    profile, raw_output, code, cancelled, output
):
    raw_output(code, output)

    result = reminder.cancel_reminder(TASK)

    if cancelled:
        assert result[0]
        assert profile.rows() == []
    else:
        assert_kept(profile, result)


@pytest.mark.parametrize("error", [FileNotFoundError, PermissionError])
def test_schtasks_that_cannot_run_keeps_the_reminder(profile, monkeypatch, error):
    def run(*args, **kwargs):
        raise error("schtasks")

    monkeypatch.setattr(reminder.subprocess, "run", run)

    assert_kept(profile, reminder.cancel_reminder(TASK))
