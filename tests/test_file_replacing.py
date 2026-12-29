"""The file tool never loses a file that was already there."""

import time

import pytest

from actions import file_controller as files
from core import confirm, tool_policy, undo
from tests.test_approval_policy import gate  # noqa: F401


@pytest.fixture
def home(tmp_path, monkeypatch, gate):  # noqa: F811
    monkeypatch.setattr(files, "_SAFE_ROOTS", [tmp_path])
    monkeypatch.setattr(undo, "_stack", [])
    trash = tmp_path / "trash"
    trash.mkdir()

    def throw(target):
        target.replace(trash / target.name)
        return f"Moved to Trash: {target.name}"

    def back(original):
        (trash / original.name).replace(original)
        return "restored"

    monkeypatch.setattr(files, "_safe_trash", throw)
    monkeypatch.setattr(files, "_restore_from_trash", back)
    (tmp_path / "a.txt").write_text("new")
    (tmp_path / "b.txt").write_text("old")
    return tmp_path


@pytest.mark.parametrize("change", [files.move_file, files.copy_file])
def test_a_file_in_the_way_is_asked_about_and_comes_back(
    home, gate, change
):  # noqa: F811
    a, b = home / "a.txt", home / "b.txt"
    change(str(a), destination=str(b))
    assert b.read_text() == "old" and a.exists(), "nothing before the answer"
    title, detail, question = gate.shown[-1]
    assert "b.txt" in title and str(b) in detail
    assert gate.local(question).ok
    until = time.monotonic() + 5
    while not undo.can_undo() and time.monotonic() < until:
        time.sleep(0.01)  # it is done on a thread of its own
    assert b.read_text() == "new"
    undo.undo_last()
    assert (a.read_text(), b.read_text()) == ("new", "old")


@pytest.mark.parametrize("name", ["move_file", "copy_file"])
def test_the_old_file_comes_back_when_replacing_fails(
    home, gate, monkeypatch, name
):  # noqa: F811
    a, b = home / "a.txt", home / "b.txt"

    def half(_from, to):
        files.Path(to).write_text("ha")
        raise PermissionError("in use")

    monkeypatch.setattr(files.shutil, "copy2", half)
    monkeypatch.setattr(files.shutil, "move", half)
    told = []
    confirm._tell_cb = lambda _name, result: told.append(result)
    getattr(files, name)(str(a), destination=str(b))
    assert gate.local(gate.shown[-1][2]).ok
    until = time.monotonic() + 5
    while not told and time.monotonic() < until:
        time.sleep(0.01)
    assert "in use" in told[0] and "restored" in told[0]
    assert (a.read_text(), b.read_text()) == ("new", "old")
    assert not undo.can_undo()


@pytest.mark.parametrize("change", [files.move_file, files.copy_file])
def test_refused_nothing_changes(home, gate, change):  # noqa: F811
    change(str(home / "a.txt"), destination=str(home / "b.txt"))
    confirm.cancel(gate.shown[-1][2])
    assert (home / "a.txt").read_text() == "new"
    assert (home / "b.txt").read_text() == "old"


@pytest.mark.parametrize("change", [files.move_file, files.copy_file])
def test_folders_and_the_file_itself_are_left_alone(home, gate, change):  # noqa: F811
    (home / "one").mkdir()
    (home / "two" / "one").mkdir(parents=True)
    assert "already" in change(str(home / "one"), destination=str(home / "two"))
    assert "already" in change(str(home / "a.txt"), destination=str(home))
    assert "itself" in change(str(home / "two"), destination=str(home / "two" / "one"))
    assert gate.shown == [] and (home / "one").is_dir()


@pytest.mark.parametrize("change", [files.write_file, files.create_file])
def test_undo_brings_back_every_byte(home, change):
    old = "Привет".encode("cp1251") + b"\x00\xff\r\n"
    (home / "b.txt").write_bytes(old)
    change(str(home / "b.txt"), content="x")
    assert (home / "b.txt").read_text() == "x"
    undo.undo_last()
    assert (home / "b.txt").read_bytes() == old


def test_a_large_file_is_asked_about_also_when_it_is_created(home, gate):  # noqa: F811
    (home / "b.txt").write_text("z" * (files._UNDO_CONTENT_LIMIT + 1))
    files.create_file(str(home / "b.txt"), content="x")
    assert gate.shown and (home / "b.txt").stat().st_size > 1


def test_the_search_goes_past_many_folders_and_takes_an_ending(home):
    for n in range(620):
        (home / "many" / f"d{n:03}").mkdir(parents=True)
    (home / "many" / "d619" / "report.pdf").write_text("x")
    assert "report.pdf" in files.find_files("report", path=str(home))
    assert "report.pdf" in files.find_files(extension="pdf", path=str(home))
    assert "No nothing found in" in files.find_files("nothing", path=str(home))


def test_an_unfinished_search_says_so(home, monkeypatch):
    monkeypatch.setattr(files, "_SEARCH_SECONDS", -1.0)
    assert "did not reach every folder" in files.find_files("b", path=str(home))


def test_sorting_the_desktop_is_asked_about(monkeypatch):
    monkeypatch.setattr(
        tool_policy,
        "_settings",
        lambda: (
            {"mode": "agent", "access_level": "full"},
            dict.fromkeys(
                (
                    "observe_screen",
                    "find_elements",
                    "move_mouse",
                    "click",
                    "type",
                    "clipboard",
                ),
                True,
            ),
        ),
    )
    decision = tool_policy.evaluate("file_controller", {"action": "organize_desktop"})
    assert decision.outcome == tool_policy.ASK
