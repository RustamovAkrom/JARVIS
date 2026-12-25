"""What the core draws itself, for the new window: gui.stage and its door."""

import os
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("PyQt6.QtWidgets")

from core import guithread
from core.qt.QtWidgets import QApplication, QWidget
from gui.stage_quiz import report
from jarvis_core.console import ConsoleUi
from jarvis_core.display import Door

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def qt():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def door(qt):
    door = Door(
        lambda heard: door.heard.append(heard), lambda text: door.told.append(text)
    )
    door.heard, door.told = [], []
    yield door
    if door.opened:
        door.run(lambda stage: (stage.clear(), stage.deleteLater()))


def _settle(qt):
    for _ in range(3):
        qt.processEvents()


def test_a_board_of_a_plugin_brings_the_window_and_takes_it_away(qt, door):
    assert not door.opened, "nothing is made before it is needed"
    host = door._hud_cam_stack
    window = door.run(lambda stage: stage)
    board = QWidget(host)
    _settle(qt)
    assert not window.isVisible()
    board.show()
    _settle(qt)
    assert window.isVisible()
    board.hide()
    _settle(qt)
    assert not window.isVisible()


def test_closing_the_window_closes_everything_in_it(qt, door):
    board = QWidget(door._hud_cam_stack)
    board.show()
    _settle(qt)
    window = door.run(lambda stage: stage)
    window.close()
    _settle(qt)
    assert not window.isVisible() and board.isHidden()
    assert window._cam_stop.is_set()


def test_a_picture_is_shown_and_something_else_is_not(qt, door):
    from core.qt.QtCore import QBuffer, QByteArray, QIODevice
    from core.qt.QtGui import QPixmap

    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    pixmap = QPixmap(40, 20)
    pixmap.fill()
    pixmap.save(buffer, "PNG")
    assert not door.run(lambda stage: stage.show_picture(b"no picture", ""))
    assert door.run(lambda stage: stage.show_picture(bytes(data), "Engine"))
    _settle(qt)
    assert door.run(lambda stage: (stage.isVisible(), stage.windowTitle())) == (
        True,
        "Engine",
    )


def test_a_quiz_is_marked_and_told(qt, door):
    questions = [
        {"question": "2+2?", "options": ["3", "4"], "answer": "4", "type": "choice"},
        {"question": "Capital of Japan?", "answer": "Tokyo", "type": "open"},
    ]
    door.run(
        lambda stage: stage.show_quiz(
            "Mix", questions, lambda q, given: given == "4" if "options" in q else None
        )
    )
    quiz = door.run(lambda stage: stage.quiz)
    quiz.answer("4")
    quiz._ask()
    quiz.answer("tokio")
    quiz._finish()
    (text,) = door.told
    assert "auto-marked 1/2 correct, 1 still need your marking" in text
    assert "they answered: tokio" in text and "NEEDS MARKING" in text


def test_unknown_names_do_not_start_anything(door):
    assert getattr(door, "_log_sig", None) is None
    assert not door.opened


def test_without_qt_the_caller_is_told(monkeypatch, tmp_path):
    monkeypatch.setattr(guithread, "app", lambda timeout=0: None)
    door = Door(lambda heard: None, lambda text: None)
    with pytest.raises(RuntimeError):
        door.run(lambda stage: None)
    assert getattr(door, "_hud_cam_stack", None) is None
    ui = ConsoleUi(sys.stdout, tmp_path / "chats.json", lambda: True)
    # The video tool then opens the browser instead of claiming it plays.
    with pytest.raises(RuntimeError):
        ui.show_video("a.mp4")
    with pytest.raises(RuntimeError):
        ui.show_quiz("t", [])


def test_a_report_counts_what_is_right():
    assert report("", [])[:40].startswith("[QUIZ_DONE] topic=general")


def test_qt_starts_on_the_main_thread_when_first_asked():
    code = """
import faulthandler, threading
faulthandler.dump_traceback_later(40, exit=True)
from core import guithread
from jarvis_core.display import Door

def work():
    try:
        door = Door(lambda heard: None, lambda text: None)
        print("before", guithread._running() is None)
        on = door.run(lambda stage: threading.current_thread() is threading.main_thread())
        print("on main", on)
    finally:
        guithread.end()

guithread.prepare()
threading.Thread(target=work, daemon=True).start()
guithread.serve()
print("ended")
"""
    done = subprocess.run(
        [sys.executable, "-c", code],
        cwd=ROOT,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "before True" in done.stdout and "on main True" in done.stdout, done
    assert "ended" in done.stdout and done.returncode == 0, done


def test_the_core_ends_without_ever_starting_qt(monkeypatch):
    for name in ("_wanted", "_ready", "_over"):
        monkeypatch.setattr(guithread, name, threading.Event())
    guithread.end()
    guithread.serve()
    assert not guithread._ready.is_set()
    monkeypatch.setattr(guithread, "_serving", False)


@pytest.fixture
def chosen(monkeypatch):
    """What the person has chosen for the look."""
    from memory import config_manager

    look = dict(config_manager.LOOK_DEFAULTS, theme="dark")
    monkeypatch.setattr(config_manager, "get_look", lambda: look)
    return look


def test_the_window_looks_like_the_other_ones(chosen):
    import re

    from gui.stage_look import _ACCENTS, _DARK, _LIGHT

    source = Path(__file__).parents[1] / "desktop/crates/app/src/look.rs"
    numbers = {
        int(one, 16) for one in re.findall(r"0x([0-9a-f]{6})", source.read_text())
    }
    assert {*_DARK, *_LIGHT, *(one for both in _ACCENTS.values() for one in both)} <= (
        numbers
    )


def test_the_frame_moves_with_what_the_person_chose(qt, chosen):
    from core.qt.QtCore import QPointF, Qt
    from gui.stage import Stage

    stage = Stage(lambda _: None, lambda _: None)
    stage.setWindowTitle("A film")
    assert stage.bar.title.text() == "A film"
    dark = stage.styleSheet()
    chosen.update(theme="light", accent="pink", scale=130)
    stage._wear()
    assert stage.styleSheet() != dark and "#ad2a62" in stage.styleSheet()
    edges = Qt.Edge
    assert stage._sides(QPointF(1, 100)) == edges.LeftEdge
    corner = QPointF(stage.width() - 1, stage.height() - 1)
    assert stage._sides(corner) == edges.RightEdge | edges.BottomEdge
    assert not stage._sides(QPointF(100, 100))
    stage.bar.pin.click()
    above = Qt.WindowType.WindowStaysOnTopHint
    assert stage.windowHandle().flags() & above
    stage.show()
    stage.turn_whole()
    assert stage.isFullScreen() and not stage._sides(QPointF(1, 100))
    stage.clear()
    assert not stage.isFullScreen() and not stage.isVisible()
    stage.deleteLater()


def test_a_board_wears_the_window_and_the_old_window_stays_as_it_was(qt, chosen):
    from core.qt.QtWidgets import QStackedWidget
    from gui.stage import Stage
    from plugins import _electricity_cost_panel as power
    from plugins import _live_panels_core as boards

    old = QStackedWidget()
    old.addWidget(QWidget())
    stage = Stage(lambda _: None, lambda _: None)

    def open_in(place):
        window = SimpleNamespace(_hud_cam_stack=place)
        player = SimpleNamespace(_win=window, stop_video=lambda: None)
        assert boards._open(player, "test", power.PowerCostBoard)
        return boards._boards["test"]

    try:
        board = open_in(stage._hud_cam_stack)
        assert boards.PLAIN and board.acc == stage.look.live
        assert boards.BG == power.BG == stage.look.surface
        board.resize(800, 500)
        assert not board.grab().isNull()
        assert open_in(stage._hud_cam_stack) is board
        chosen.update(theme="light")
        stage._wear()
        assert open_in(stage._hud_cam_stack) is not board
        boards._boards.pop("test").deleteLater()
        first = open_in(old)
        assert not boards.PLAIN and boards.BG == power.BG == (6, 10, 16)
        assert first.acc == boards.accent()
    finally:
        boards.wear(None)
        boards._boards.pop("test", None)
        stage.deleteLater()
        old.deleteLater()
