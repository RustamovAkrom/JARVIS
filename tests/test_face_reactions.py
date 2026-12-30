"""The face: what is read from tools and words, and what the window is told."""

import re
import secrets
import time
from pathlib import Path
from typing import get_args

import pytest

from core import expression
from core.expression import mood_of_answer, mood_of_request
from core.ipc import messages as m
from jarvis_core.remote import RemoteUi

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "said, mood",
    [
        ("Rahmat, Jarvis!", "loving"),
        ("Спасибо большое", "loving"),
        ("Jarvis, salom", "greeting"),
        ("Привет, как дела?", "greeting"),
        ("haha good one", "laughing"),
        ("Bugun juda charchadim", "sad"),
        ("Soat nechchi bo‘ldi?", "curious"),
        ("Open the browser", None),
        ("Which history book?", "curious"),  # neither "hi" nor a laugh
        ("Xarita och", None),
        ("Покажи хлеб", None),
    ],
)
def test_how_he_takes_it(said, mood):
    assert mood_of_request(said) == mood


@pytest.mark.parametrize(
    "said, mood",
    [
        ("Afsuski, fayl topilmadi.", "sad"),
        ("К сожалению, не удалось открыть.", "sad"),
        ("Tayyor! Fayl saqlandi.", "happy"),
        ("Готово, сэр.", "happy"),
        ("Wow, that is large", "surprised"),
        ("Qaysi birini ochay?", "curious"),
        ("Soat uch.", None),
        ("Он сказал: гото́вка — это труд.", None),
    ],
)
def test_how_he_says_it(said, mood):
    assert mood_of_answer(said) == mood


def test_every_named_tool_exists():
    known = {path.stem for path in (ROOT / "actions").glob("*.py")}
    known |= {path.stem for path in (ROOT / "plugins").glob("*.py")}
    sources = [*(ROOT / "actions").glob("*.py"), *(ROOT / "plugins").glob("*.py")]
    text = "\n".join(path.read_text("utf-8") for path in [*sources, ROOT / "main.py"])
    known |= set(re.findall(r'"name": "(\w+)"', text))
    assert expression._OF_TOOL.keys() <= known


def test_a_tool_shows_its_kind_and_how_it_ended():
    of = expression.of_tool_line
    assert of("[TOOL START] web_search") == ("searching", None)
    assert of("[TOOL START] pomodoro") == ("working", None)
    assert of("[TOOL COMPLETE] web_search · 2.31s") == ("nothing", "nod")
    assert of("[TOOL COMPLETE] web_search · 0.20s") == ("nothing", None)
    assert of("[TOOL FAILED] web_search · 0.20s · no network") == ("nothing", "shake")
    assert of("[TOOL AWAITING USER] send_message") == ("nothing", None)
    assert of("SYS: Awake") is None


@pytest.fixture
def ui(tmp_path, monkeypatch):
    ui = RemoteUi(
        tmp_path / "chats.json",
        lambda: True,
        endpoint=f"jarvis-face-{secrets.token_hex(4)}",
        secret=secrets.token_hex(16),
    )
    ui.told = []
    monkeypatch.setattr(ui._gateway, "emit", lambda message: ui.told.append(message))
    yield ui
    ui._gateway.close()


def _faces(ui):
    return [one for one in ui.told if isinstance(one, (m.Felt, m.DoingChanged))]


def test_the_face_changes_once_for_words_that_come_in_pieces(ui):
    for words in ("Rah", "Rahmat", "Rahmat senga"):
        ui.overhear("you", words)
    ui.write_chat_log("You: Rahmat senga", ui.active_chat_id)
    assert _faces(ui) == [m.Felt(mood="loving")]
    ui.write_chat_log("You: Rahmat", ui.active_chat_id)  # said again
    assert len(_faces(ui)) == 2


def test_work_begins_and_ends_on_the_face(ui):
    ui.write_log("[TOOL START] web_search")
    ui.write_log("[TOOL COMPLETE] web_search · 1.50s")
    assert _faces(ui) == [
        m.DoingChanged(doing="searching"),
        m.DoingChanged(doing="nothing"),
        m.Felt(mood="nod"),
    ]


def test_his_own_voice_is_sent_ahead_with_its_moment(ui):
    ui.push_visemes([(0.5, 1, 2), (1.7, 0, 0)], 0.02, time.time() + 0.1)
    (voice,) = ui.told
    assert voice.levels == [0.5, 1.0] and voice.step == 20 and 50 < voice.wait <= 100


def test_it_never_looks_as_if_it_listened_while_it_does_not(ui):
    ui._state = "listening"
    ui.set_audio_level(0.5)
    ui.set_audio_level(0.5, taken=False)  # the key to talk is not held
    ui._state = "speaking"
    ui.set_audio_level(0.9)  # it is he who is heard
    assert [one.value for one in ui.told] == [0.5, 0.0]


def test_locked_the_face_tells_nothing(ui):
    ui.auth_locked = True
    ui.overhear("you", "rahmat")
    ui.push_visemes([(0.5,)], 0.02, time.time())
    assert ui.told == []


def test_the_window_can_draw_every_one():
    # Generated names, so a new one cannot be forgotten there.
    generated = (ROOT / "desktop/crates/protocol/src/generated.rs").read_text("utf-8")
    for one in (*get_args(expression.Doing), *get_args(expression.Mood)):
        assert f'#[serde(rename = "{one}")]' in generated
