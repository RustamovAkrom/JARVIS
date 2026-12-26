"""A saved file keeps its real path, and goes to the person that was meant."""

from __future__ import annotations

import pytest

from actions import _unigram, open_app, send_message
from core import messengers, recent_files, screenact, tool_policy


@pytest.fixture
def music(tmp_path, monkeypatch):
    folder = tmp_path / "Music"
    folder.mkdir()
    monkeypatch.setattr(
        recent_files.user_dirs, "find", lambda name: folder if name == "music" else None
    )
    recent_files.forget()
    yield folder
    recent_files.forget()


def _song(folder, name="Glukoza_МАЛЫШ.mp3"):
    path = folder / name
    path.write_bytes(b"x")
    return path


def test_a_made_up_folder_leads_to_the_file_that_is_there(music, tmp_path):
    song = _song(music)
    _song(music, "Tom Odell - Another Love.mp3")
    wrong = str(tmp_path / "New-Jarvis" / "music" / song.name)
    assert recent_files.find(wrong) == (song.resolve(), [])
    # The voice writes every word in one alphabet, the file does not.
    assert recent_files.find("глюкоза малыш")[0] == song.resolve()
    assert recent_files.find("малыш")[0] == song.resolve()
    assert recent_files.find("something else") == (None, [])


def test_two_files_that_fit_are_not_guessed_between(music):
    _song(music, "Малыш (remix).mp3")
    _song(music, "Малыш (live).mp3")
    meant, others = recent_files.find("малыш")
    assert meant is None and len(others) == 2


def test_the_model_reads_where_a_download_went(music):
    assert recent_files.situation() == ""
    song = _song(music)
    recent_files.note(song)
    assert str(song.resolve()) in recent_files.situation()
    song.unlink()
    assert recent_files.situation() == ""


def test_a_download_is_noted_under_its_final_name(music):
    from plugins._media_link import saved_as

    song = _song(music)
    said = saved_as({"requested_downloads": [{"filepath": str(song)}]}, None)
    assert str(song.resolve()) in said
    assert recent_files.saved() == [song.resolve()]


@pytest.mark.skipif("sys.platform != 'win32'", reason="Windows paths")
def test_a_task_for_the_screen_gets_the_real_path(music):
    song = _song(music)
    goal = rf'Send the file Z:\nowhere\music\{song.name} to "Камила"'
    assert str(song.resolve()) in recent_files.correct(goal)
    new = f"Save it as {music}\\new report.txt"
    assert recent_files.correct(new) == new


# -- who is meant -------------------------------------------------------------
def test_a_stranger_with_the_same_name_is_never_chosen():
    rows = [
        ("KAMILА", "был(а) недавно"),  # the way the user has it saved
        ("Камила, камила, Shop", "@somebody, 58 подписчиков"),
        ("Kamila shop", "@Kamila_Shop, 8 подписчиков"),
    ]
    assert _unigram.choose("Камила", rows) == 0
    with pytest.raises(_unigram.Refused, match="no chat or contact"):
        _unigram.choose("Камила", rows[1:])


def test_when_it_is_not_sure_who_is_meant_it_asks():
    with pytest.raises(_unigram.Refused, match="Ali Karimov; Ali Valiyev"):
        _unigram.choose("Али", [("Ali Karimov", "online"), ("Ali Valiyev", "online")])
    with pytest.raises(_unigram.Refused, match="not sure"):
        _unigram.choose("Кармен", [("Kamila", "online")])


# -- what is said when it cannot be done --------------------------------------
@pytest.fixture
def unigram(monkeypatch):
    sent = []
    monkeypatch.setattr(send_message, "uses_unigram", lambda: True)
    monkeypatch.setattr(messengers, "uses_unigram", lambda: True)
    monkeypatch.setattr(_unigram, "send", lambda *what: sent.append(what) or "")
    return sent


def test_telegram_goes_through_unigram_with_the_real_file(music, unigram):
    song = _song(music)
    send_message._send_and_report(None, "Telegram", "Камила", "", song)
    assert unigram == [("Камила", "", song)]


def test_the_question_shows_the_file_and_no_file_is_no_question(music, unigram):
    song = _song(music)
    args = {"receiver": "Камила", "platform": "Telegram", "file": f"Z:/x/{song.name}"}
    title, detail = tool_policy._computer_question("send_message", "", args)
    assert "Камила" in title and str(song.resolve()) in detail
    assert messengers.file_problem(args) == ""
    assert "no file" in messengers.file_problem({**args, "file": "Z:/x/other.mp3"})
    assert "cannot attach" in messengers.file_problem({**args, "platform": "Discord"})


def test_own_settings_are_never_sent(music, unigram):
    secret = messengers.PATHS.config_dir / "private.txt"
    secret.parent.mkdir(parents=True, exist_ok=True)
    secret.write_text("x")
    args = {"receiver": "A", "platform": "Telegram", "file": str(secret)}
    assert "own settings" in messengers.file_problem(args)
    secret.unlink()


def test_a_messenger_that_is_not_installed_opens_no_browser(monkeypatch):
    monkeypatch.setattr(send_message, "_get_os", lambda: "windows")
    monkeypatch.setattr(send_message.installed_apps, "catalog", lambda: ["one"])
    monkeypatch.setattr(send_message.installed_apps, "find", lambda _name: None)
    monkeypatch.setattr(send_message.appidentity, "running", lambda _name: [])
    monkeypatch.setattr(send_message, "_open_app", lambda _n: pytest.fail("opened"))
    answer = send_message._desktop_send("Signal", "A", "hi")
    assert "status=failed" in answer and "not installed" in answer


def test_a_file_is_opened_and_a_program_file_is_not(music, monkeypatch):
    opened = []
    monkeypatch.setattr(open_app, "open_target", opened.append)
    song = _song(music)
    assert "status=unverified" in open_app._open_file(None, song.name)
    assert opened == [song.resolve()]
    assert open_app._open_file(None, "setup.exe") == ""
    assert open_app._open_file(None, "Telegram") == ""


# -- the screen task ----------------------------------------------------------
def test_our_window_is_moved_away_but_that_click_is_not_done(monkeypatch):
    monkeypatch.setattr(screenact, "_lands_on_self", lambda *_: True)
    monkeypatch.setattr(screenact, "_move_behind", lambda *_: True)
    assert screenact._own_window_refusal(1, 1) == screenact.SELF_MOVED
    monkeypatch.setattr(screenact, "_move_behind", lambda *_: False)
    assert screenact._own_window_refusal(1, 1) == screenact.SELF_POINT
