"""Visual lessons: the drawing, the order of voice and picture, the sources."""

import io
import threading
import time
from types import SimpleNamespace

import pytest

from core import lessons
from core.lessons import pictures, voice, writer
from core.lessons.drawing import KINDS, draw
from core.lessons.model import HEIGHT, WIDTH, Lesson, Picture, Step, View
from core.lessons.player import Player

PARTS = [{"id": str(i), "name": f"Part {i}", "parent": "0"} for i in range(9)]


@pytest.mark.parametrize("kind", KINDS[:-2])
@pytest.mark.parametrize("count", [1, 2, 3, 5, 9])
def test_every_drawing_stays_on_the_sheet_and_no_box_covers_another(kind, count):
    shapes = draw({"kind": kind, "parts": PARTS[:count]})
    assert {str(i) for i in range(min(count, 8))} <= {shape.id for shape in shapes}
    for shape in shapes:
        assert all(-1 <= x <= WIDTH + 1 for x in shape.points[::2]), shape
        assert all(-1 <= y <= HEIGHT + 1 for y in shape.points[1::2]), shape
    boxes = [shape.points for shape in shapes if shape.kind in ("box", "pill")]
    for i, a in enumerate(boxes):
        for b in boxes[i + 1 :]:
            apart = a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]
            assert apart, (kind, count, a, b)


def test_things_are_compared_by_the_same_questions():
    row = {"id": "r", "name": "Price", "cells": ["low", "high"], "icon": "coins"}
    columns = [{"id": "a", "name": "A"}, {"id": "b", "name": "B", "tone": "cool"}]
    short = {"id": "s", "name": "S", "cells": ["one"]}
    shapes = draw({"kind": "compare", "columns": columns, "rows": [row, short]})
    assert [s.text for s in shapes if s.id == "r"] == ["low", "high", "Price"]
    assert [s.tone for s in shapes if s.kind == "pill"] == ["accent", "cool"]
    assert not any(s.id == "s" for s in shapes)
    assert draw({"kind": "compare", "columns": columns[:1], "rows": [row]}) == ()


def test_bars_are_as_long_as_their_amounts():
    parts = [{"id": "a", "name": "A", "value": 50, "note": "50 km"}]
    parts.append({"id": "b", "name": "B", "value": 100})
    long = [s.points[2] - s.points[0] for s in draw({"kind": "bars", "parts": parts})]
    assert long[4] == 2 * long[1]
    parts[0]["value"] = "many"
    assert not any(s.kind == "text" for s in draw({"kind": "bars", "parts": parts}))


def test_only_known_icons_and_tones():
    part = {"id": "a", "name": "A", "icon": "../x", "tone": []}
    (shape,) = draw({"kind": "grid", "parts": [part]})
    assert (shape.icon, shape.tone) == ("", "plain")
    part |= {"icon": "flame", "tone": "warm"}
    (shape,) = draw({"kind": "grid", "parts": [part]})
    assert (shape.icon, shape.tone) == ("flame", "warm")


def test_a_drawing_that_makes_no_sense_is_left_out():
    for wrong in (None, [], {}, {"kind": "flow"}, {"kind": []}, {"kind": "3d"}):
        assert draw(wrong) == ()
    good = {"id": "a", "kind": "box", "points": [900, 10, 20, 9000], "tone": "loud"}
    bad = [
        {"kind": "box", "points": [1, 2, 3]},
        {"kind": "box", "points": [1, 2, 3, float("nan")]},
        {"kind": "box", "points": [1, 2, "3", 4]},
        {"kind": "script", "points": [1, 2, 3, 4]},
        {"kind": "text", "points": [1, 2, 300, 400]},
        "box",
    ]
    (shape,) = draw({"kind": "drawing", "shapes": [*bad, good]})
    assert shape.points == (20, 10, 900, 600) and shape.tone == "plain"


def test_parts_that_are_their_own_parents_end():
    parts = [{"id": "a", "name": "A", "parent": "b"}]
    parts.append({"id": "b", "name": "B", "parent": "a"})
    assert {shape.id for shape in draw({"kind": "tree", "parts": parts})} >= {"a", "b"}


ANSWER = {
    "title": "Engine",
    "drawings": {"d1": {"kind": "flow", "parts": PARTS[:3]}},
    "steps": [
        {"title": "One", "say": "First.", "drawing": "d1", "focus": ["1", "gone"]},
        {"title": "Two", "say": "Second.", "drawing": "missing", "focus": "1"},
        {"title": "Nothing to say", "say": ""},
    ],
}


def test_only_what_fits_is_taken_from_the_model(monkeypatch):
    lesson = writer.read(ANSWER, "engine", "English")
    assert [step.title for step in lesson.steps] == ["One", "Two"]
    assert (
        lesson.steps[0].focus == ("1",)
        and lesson.steps[1].shapes == lesson.steps[0].shapes
    )
    for wrong in (None, [], {}, {"steps": "x"}, {"steps": ANSWER["steps"][:1]}):
        with pytest.raises(writer.LessonError):
            writer.read(wrong, "engine", "English")
    answers = [{"steps": []}, ANSWER]
    monkeypatch.setattr(writer, "_request", lambda *_: answers.pop(0))
    assert writer.write("engine", "English").title == "Engine"


# ── playing ──────────────────────────────────────────────────────────────────


class Reader:
    """Speaks when it is told to."""

    def __init__(self):
        self.read, self.stops, self._results = [], 0, []
        self._change = threading.Condition()

    def say(self, text, language, going):
        with self._change:
            self.read.append(text)
            self._change.notify_all()
            while going() and not self._results:
                self._change.wait(0.02)
            return self._results.pop(0) if going() else "stopped"

    def stop(self):
        self.stops += 1

    def end(self, how="said"):
        with self._change:
            self._results.append(how)
            self._change.notify_all()


def wait(until):
    end = time.monotonic() + 5
    while not until():
        assert time.monotonic() < end, "it did not happen"
        time.sleep(0.01)


@pytest.fixture
def play():
    steps = tuple(Step(str(i), f"words {i}") for i in range(3))
    players = []

    def start(steps=steps, find=lambda *_: None):
        views, reader = [], Reader()
        show = lambda view: views.append(view) or True  # noqa: E731
        player = Player(Lesson("L", "en", steps), show, reader, find)
        players.append(player)
        player.start()
        return SimpleNamespace(player=player, views=views, reader=reader)

    yield start
    for player in players:
        player.close()


def test_the_next_step_comes_when_the_voice_has_ended(play):
    on = play()
    for i in range(3):
        wait(lambda i=i: len(on.reader.read) == i + 1)
        assert on.reader.read[-1] == on.views[-1].text == f"words {i}"
        assert on.views[-1].number == i + 1
        on.reader.end()
    wait(lambda: on.views[-1].playing == "finished")
    assert len(on.reader.read) == 3
    on.player.control("resume")
    wait(lambda: on.reader.read[-1] == "words 0")


def test_the_buttons(play):
    on = play()
    wait(lambda: on.reader.read)
    on.player.control("next")
    wait(lambda: on.reader.read[-1] == "words 1")
    on.player.control("pause")
    assert on.views[-1].playing == "paused" and on.views[-1].number == 2
    time.sleep(0.05)
    assert len(on.reader.read) == 2, "nothing is read while it waits"
    on.player.control("resume")
    wait(lambda: len(on.reader.read) == 3)
    on.player.control("repeat")
    wait(lambda: len(on.reader.read) == 4)
    assert set(on.reader.read[1:]) == {"words 1"}
    on.player.control("previous")
    on.player.control("previous")
    wait(lambda: on.reader.read[-1] == "words 0")
    assert on.reader.stops == 6


def test_a_question_or_a_lost_voice_waits_instead_of_running_on(play):
    for how in ("interrupted", "failed"):
        on = play()
        wait(lambda on=on: on.reader.read)
        on.reader.end(how)
        wait(lambda on=on: on.views[-1].playing == "paused")
        assert on.views[-1].number == 1


def test_the_words_wait_for_their_picture(play):
    arrived = threading.Event()
    picture = Picture("a.png", "Piston", "Anna", "CC0", "https://x")

    def find(query, _shows):
        assert query == "piston"
        arrived.wait(5)
        return picture

    on = play((Step("1", "one", picture="piston"), Step("2", "two")), find)
    wait(lambda: on.views)
    time.sleep(0.05)
    assert on.reader.read == []
    arrived.set()
    wait(lambda: on.reader.read)
    assert on.views[-1].picture == picture


def test_a_window_that_is_gone_ends_it():
    find = lambda *_: None  # noqa: E731
    reader = Reader()
    player = Player(
        Lesson("L", "en", (Step("1", "one"),)), lambda _: False, reader, find
    )
    player.start()
    wait(lambda: player._closed)
    assert reader.read == []


# ── the voice ────────────────────────────────────────────────────────────────


class Live:
    def __init__(self, script):
        """What happens after it was sent: seconds, name, value."""
        self.speaking = self.answering = False
        self.last_user_speech, self.cuts, self.sent = 0.0, 0, []
        self._script = script

    def read_aloud(self, text):
        self.sent.append(text)

        def happen():
            for seconds, name, value in self._script:
                time.sleep(seconds)
                setattr(self, name, value)

        threading.Thread(target=happen, daemon=True).start()
        return True

    def interrupt(self):
        self.cuts += 1
        self.speaking = self.answering = False


SPEAKS = [(0, "answering", True), (0.1, "speaking", True)]
ENDS = [(0.15, "speaking", False), (0, "answering", False)]


@pytest.mark.parametrize(
    "script, result",
    [
        (SPEAKS + ENDS, "said"),
        (SPEAKS + [(0.1, "last_user_speech", 5.0)], "interrupted"),
        (SPEAKS + [(0.1, "cuts", 1)], "interrupted"),
        # The server confirms something first, long before the sound.
        ([(0, "answering", True), (0.05, "answering", False), (0.1, "speaking", True)]
         + [(0, "answering", True)] + ENDS, "said"),
    ],
)  # fmt: skip
def test_the_voice_tells_how_it_ended(script, result):
    live = Live(script)
    assert voice.LiveVoice(live).say("Hello", "en", lambda: True) == result
    assert live.sent[0].endswith("\nHello")


def test_without_sound_there_is_time_to_read(monkeypatch):
    monkeypatch.setattr(voice, "_SILENT", 0.1)
    monkeypatch.setattr(voice, "_READING", 100.0)
    started = time.monotonic()
    assert voice.LiveVoice(Live([])).say("x" * 50, "en", lambda: True) == "said"
    assert 0.45 < time.monotonic() - started < 3


def test_what_is_said_between_two_steps_is_a_question(monkeypatch):
    live = Live(SPEAKS + ENDS)
    reader = voice.LiveVoice(live)
    assert reader.say("one", "en", lambda: True) == "said"
    live.last_user_speech = time.monotonic() + 1
    assert reader.say("two", "en", lambda: True) == "interrupted"
    assert len(live.sent) == 1


def test_stop_cuts_only_what_the_lesson_says():
    live = Live(SPEAKS)
    reader = voice.LiveVoice(live)
    live.answering = True
    reader.stop()
    assert live.cuts == 0, "that was an answer to the person"
    live.answering = False
    going, said = threading.Event(), []
    run = lambda: said.append(reader.say("x", "en", lambda: not going.is_set()))  # noqa: E731
    thread = threading.Thread(target=run)
    thread.start()
    wait(lambda: live.speaking)
    going.set()
    reader.stop()
    thread.join(5)
    assert live.cuts == 1 and said == ["stopped"]


# ── the whole ────────────────────────────────────────────────────────────────


@pytest.fixture
def screen(monkeypatch):
    views, log, hidden, reader = [], [], [], Reader()
    lessons.use_voice(reader)
    monkeypatch.setattr(writer, "_request", lambda *_: ANSWER)
    yield SimpleNamespace(
        show_lesson=lambda view: views.append(view) or True,
        hide_lesson=lambda: hidden.append(1),
        write_log=log.append,
        views=views,
        log=log,
        hidden=hidden,
        reader=reader,
    )
    lessons.close()
    lessons.use_voice(None)


def test_the_tool_starts_and_steers_a_lesson(screen):
    from actions.explain_visually import explain_visually as tool

    assert "no lesson is open" in tool({"action": "next"}, screen)
    assert "no topic" in tool({}, screen)
    assert "only the new JARVIS window" in tool({"topic": "x"}, SimpleNamespace())
    assert "started" in tool({"topic": "Engine", "language": "English"}, screen)
    assert screen.views[0] == View("Engine", "preparing")
    wait(lambda: screen.reader.read)
    tool({"action": "next"}, screen)
    wait(lambda: screen.reader.read[-1] == "Second.")
    lessons.question()
    assert screen.views[-1].playing == "paused" and not lessons.is_playing()
    tool({"action": "continue"}, screen)
    assert lessons.is_playing()
    assert "closed" in tool({"action": "close"}, screen)
    assert screen.hidden and lessons.open_lesson() is None


def test_a_lesson_that_cannot_be_written_is_said(screen, monkeypatch):
    monkeypatch.setattr(writer, "_request", lambda *_: None)
    assert lessons.start(screen, "Engine", "English")
    wait(lambda: screen.reader.read)
    assert "could not be prepared" in screen.reader.read[0]
    assert screen.hidden and screen.log[0].startswith("ERR:")


def test_one_closed_while_it_is_written_does_not_come_back(screen, monkeypatch):
    go = threading.Event()
    monkeypatch.setattr(writer, "_request", lambda *_: go.wait(5) and ANSWER)
    lessons.start(screen, "Engine", "English")
    lessons.close()
    go.set()
    time.sleep(0.1)
    assert lessons.open_lesson() is None and screen.reader.read == []


# ── pictures ─────────────────────────────────────────────────────────────────


def page(**changes):
    about = {
        "Artist": {"value": "<a href='x'>Anna &amp; Co</a>"},
        "LicenseShortName": {"value": "CC BY-SA 4.0"},
        "ImageDescription": {"value": "A piston of an engine"},
    }
    info = {
        "mime": "image/png",
        "thumburl": "https://upload.wikimedia.org/a.png",
        "descriptionurl": "https://commons.wikimedia.org/wiki/File:Piston.png",
        "extmetadata": about,
    }
    about |= changes.pop("about", {})
    return {"title": "File:Piston.png", "imageinfo": [info | changes]}


def test_a_picture_keeps_its_source():
    picture, source = pictures._described(page(), "engine piston")
    assert picture.author == "Anna & Co" and picture.license == "CC BY-SA 4.0"
    assert picture.link.endswith("File:Piston.png") and picture.title == "Piston"


@pytest.mark.parametrize(
    "wrong",
    [
        page(mime="text/html"),
        page(thumburl="https://upload.wikimedia.org.evil.test/a.png"),
        page(thumburl="http://upload.wikimedia.org/a.png"),
        page(descriptionurl="https://elsewhere.test/"),
        page(about={"LicenseShortName": {"value": "All rights reserved"}}),
        page(about={"LicenseShortName": {}}),
        page(about={"Artist": {"value": " "}}),
        page(about={"ImageDescription": {"value": "Piston of an autopsy"}}),
        {"title": "File:Piston.png"},
    ],
)
def test_a_picture_without_a_clear_source_is_not_shown(wrong):
    assert pictures._described(wrong, "engine piston") is None


def test_a_picture_is_written_anew_and_a_bad_one_is_left_out(tmp_path, monkeypatch):
    from PIL import Image

    data = io.BytesIO()
    Image.new("RGBA", (40, 30), (0, 0, 0, 0)).save(data, "PNG")
    good, asked = data.getvalue() + b"<script>", []
    place = "https://upload.wikimedia.org/960px-{}.png"
    pages = [page(thumburl=place.format(name)) for name in "abc"]
    monkeypatch.setattr(pictures, "_on_commons", lambda _: pages)
    monkeypatch.setattr(pictures, "_of_articles", lambda _: pages[:1])

    def fetch(source):
        asked.append(source.rsplit("/", 1)[1])
        return b"not a picture" if "-a" in source else good

    monkeypatch.setattr(pictures, "_fetch", fetch)
    monkeypatch.setattr(pictures, "_look", lambda *_: 3)
    found = pictures.find("engine piston", "the piston", tmp_path)
    assert asked == ["330px-a.png", "330px-b.png", "330px-c.png", "960px-c.png"]
    kept = open(found.path, "rb").read()
    assert kept.startswith(b"\x89PNG") and b"<script>" not in kept
    with Image.open(found.path) as image:
        assert image.getpixel((0, 0)) == (255, 255, 255)


@pytest.mark.parametrize("answer,shown", [(1, True), (0, False), (7, False)])
def test_a_picture_of_something_else_is_not_shown(answer, shown, tmp_path, monkeypatch):
    from PIL import Image

    data = io.BytesIO()
    Image.new("RGB", (40, 30)).save(data, "PNG")
    monkeypatch.setattr(pictures, "_on_commons", lambda _: [page()])
    monkeypatch.setattr(pictures, "_of_articles", lambda _: [])
    monkeypatch.setattr(pictures, "_fetch", lambda _: data.getvalue())
    monkeypatch.setattr("core.gemini.as_json", lambda *_, **__: {"best": answer})
    assert bool(pictures.find("engine piston", "", tmp_path)) is shown
    # Nobody could look: only a name that says exactly this will do.
    monkeypatch.setattr("core.gemini.as_json", lambda *_, **__: None)
    assert pictures.find("engine piston", "", tmp_path) is None
    assert pictures.find("piston", "", tmp_path)


def test_no_connection_is_no_picture(monkeypatch):
    def broken(_):
        raise ConnectionError

    monkeypatch.setattr(pictures, "_on_commons", broken)
    monkeypatch.setattr(pictures, "_of_articles", broken)
    assert pictures.find("engine") is None and pictures.find("") is None


def test_the_holo_desk_does_not_claim_a_model_it_has_not(tmp_path, monkeypatch):
    holo = pytest.importorskip("plugins.holo_desk")
    monkeypatch.setattr(holo, "show", lambda kind, **_: True)
    show = lambda path: holo.run({"action": "show", "panel": "model", "path": path})  # noqa: E731
    assert "status=failed" in show(str(tmp_path / "car.obj"))
    assert "always the same" in show(None)
    (tmp_path / "car.obj").write_text("v 0 0 0")
    assert "is on the Holo Desk" in show(str(tmp_path / "car.obj"))


def test_the_window_has_every_icon():
    from pathlib import Path

    from core.lessons.model import ICONS

    window = Path(__file__).parents[1] / "desktop/crates/app/src/main.rs"
    source = window.read_text(encoding="utf-8")
    assert [name for name in ICONS if f'"{name}"' not in source] == []
