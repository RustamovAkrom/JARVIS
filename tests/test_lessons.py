"""Visual lessons: the drawing, the order of voice and picture, the sources."""

import io
import threading
import time
from dataclasses import replace
from types import SimpleNamespace

import pytest

from core import lessons
from core.lessons import pictures, voice, writer
from core.lessons.drawing import KINDS, draw
from core.lessons.model import (
    HEIGHT,
    WIDTH,
    Lesson,
    Mark,
    Picture,
    Step,
    View,
    Wanted,
)
from core.lessons.player import Player

PARTS = [{"id": str(i), "name": f"Part {i}", "parent": "0"} for i in range(9)]


@pytest.mark.parametrize("kind", KINDS[:-1])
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
    # What it draws freely looks bad; a real picture shows it instead.
    assert draw({"kind": "drawing", "shapes": [{"kind": "box"}]}) == ()


def test_parts_that_are_their_own_parents_end():
    parts = [{"id": "a", "name": "A", "parent": "b"}]
    parts.append({"id": "b", "name": "B", "parent": "a"})
    assert {shape.id for shape in draw({"kind": "tree", "parts": parts})} >= {"a", "b"}


ANSWER = {
    "title": "Engine",
    "pictures": {
        "p1": {
            "query": "engine cutaway",
            "shows": "an engine cut open",
            "parts": [{"name": "Поршень", "is": "piston"}, {"name": ""}, "x"],
        },
        "p2": {"shows": "no query"},
    },
    "drawings": {"d1": {"kind": "flow", "parts": PARTS[:3]}},
    "steps": [
        {
            "title": "One",
            "say": "First.",
            "picture": "p1",
            "focus": ["Поршень", "gone"],
            "points": ["short", "", 5, "more", "too many"],
        },
        {"title": "Two", "say": "Second.", "picture": "p2", "focus": "1"},
        {"title": "Three", "say": "Third.", "drawing": "d1", "focus": ["1"]},
        {"title": "Nothing to say", "say": ""},
    ],
    "quiz": [
        {"question": "Why?", "options": ["a", "b"], "right": 1, "why": "So."},
        {"question": "Out?", "options": ["a", "b"], "right": 2},
        {"question": "Same?", "options": ["a", "a"], "right": 0},
        {"question": "Yes?", "options": ["a", "b"], "right": True},
    ],
}


def test_only_what_fits_is_taken_from_the_model(monkeypatch):
    lesson = writer.read(ANSWER, "engine", "English")
    one, two, three = lesson.steps
    engine = Wanted("engine cutaway", "an engine cut open", (("Поршень", "piston"),))
    assert one.picture == two.picture == engine, "what was there stays"
    assert (one.focus, one.points) == (("Поршень",), ("short", "5", "more"))
    assert three.picture is None and three.shapes and three.focus == ("1",)
    assert [(q.text, q.right) for q in lesson.quiz] == [("Why?", 1)]
    for wrong in (None, [], {}, {"steps": "x"}, {"steps": ANSWER["steps"][:1]}):
        with pytest.raises(writer.LessonError):
            writer.read(wrong, "engine", "English")
    answers = [{"steps": []}, ANSWER]
    monkeypatch.setattr(writer, "_request", lambda *_: answers.pop(0))
    assert writer.write("engine", "English").title == "Engine"


def test_a_step_is_told_in_other_words(monkeypatch):
    lesson = writer.read(ANSWER, "engine", "English")
    asked = []
    answer = {"say": "Like a pump.", "points": ["pump"]}
    monkeypatch.setattr(
        "core.gemini.as_json", lambda prompt, **_: asked.append(prompt) or answer
    )
    told = writer.retell(lesson, lesson.steps[0], "simpler")
    assert (told.title, told.say, told.points) == ("One", "Like a pump.", ("pump",))
    assert told.picture == lesson.steps[0].picture
    assert "First." in asked[0] and "child of ten" in asked[0]
    monkeypatch.setattr("core.gemini.as_json", lambda *_, **__: None)
    with pytest.raises(writer.LessonError):
        writer.retell(lesson, lesson.steps[0], "deeper")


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

    def start(steps=steps, find=lambda *_: None, retell=None, quiz=()):
        views, reader = [], Reader()
        show = lambda view: views.append(view) or True  # noqa: E731
        player = Player(Lesson("L", "en", steps, quiz), show, reader, find, retell)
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


PISTON, VALVE = Wanted("piston"), Wanted("valve")
SHOWN = Picture("a.png", "Piston", "Anna", "CC0", "https://x")


def test_the_words_wait_for_their_picture_but_not_the_first(play):
    arrived = threading.Event()

    def find(wanted, give, going):
        assert wanted == [PISTON, VALVE] and going()
        arrived.wait(5)
        give(PISTON, (SHOWN,))
        give(VALVE, (SHOWN,))

    steps = [Step("1", "one", picture=PISTON), Step("2", "two", picture=VALVE)]
    on = play((*steps, Step("3", "three", picture=PISTON)), find)
    wait(lambda: on.reader.read == ["one"])
    assert on.views[-1].searching and not on.views[-1].pictures
    on.reader.end()
    wait(lambda: on.views[-1].number == 2)
    time.sleep(0.05)
    assert on.reader.read == ["one"], "it speaks about its picture"
    arrived.set()
    wait(lambda: on.reader.read == ["one", "two"])
    assert on.views[-1].pictures == (SHOWN,) and not on.views[-1].searching


def test_a_step_without_its_picture_shows_another_or_its_drawing(play):
    marked = replace(SHOWN, marks=(Mark("Head", (1, 2, 30, 40)),))

    def find(_, give, __):
        give(PISTON, (marked,))
        give(VALVE, ())

    shapes = draw({"kind": "flow", "parts": PARTS[:2]})
    steps = (
        Step("1", "one", picture=PISTON),
        Step("2", "two", picture=VALVE),
        Step("3", "three", shapes=shapes),
    )
    on = play(steps, find)
    wait(lambda: on.views and on.views[-1].pictures == (marked,))
    on.player.control("next")
    # Somebody else's marks would point at the wrong things.
    assert on.views[-1].pictures == (SHOWN,)
    on.player.control("next")
    assert on.views[-1].shapes == shapes and not on.views[-1].pictures


def test_one_goes_to_any_step_and_the_questions_come_at_the_end(play):
    on = play(quiz=("question",))
    assert on.player.go(3) and on.views[-1].number == 3 and not on.views[-1].quiz
    assert not on.player.go(0) and not on.player.go(4)
    on.player.control("next")
    assert on.views[-1].playing == "finished" and on.views[-1].quiz == ("question",)


def test_a_step_is_told_simpler_or_deeper(play):
    answers = {"simpler": Step("a", "easy"), "deeper": Step("b", "more")}
    on = play(retell=lambda _lesson, _step, how: answers[how])
    wait(lambda: on.reader.read == ["words 0"])
    on.player.control("simpler")
    wait(lambda: on.reader.read[-1] == "easy")
    assert (on.views[-1].number, on.views[-1].count) == (1, 3)
    on.player.control("deeper")
    wait(lambda: on.reader.read[-1] == "more")
    assert (on.views[-1].number, on.views[-1].count) == (2, 4)
    answers.clear()
    on.player.control("deeper")
    wait(lambda: on.views[-1].playing == "paused")
    assert on.views[-1].text == "more", "nothing is lost when nobody answers"


def test_who_goes_on_does_not_wait_for_other_words(play):
    ready = threading.Event()
    on = play(retell=lambda *_: ready.wait(5) and Step("a", "easy"))
    on.player.control("simpler")
    assert on.views[-1].playing == "preparing"
    on.player.control("pause")
    ready.set()
    time.sleep(0.1)
    assert on.views[-1].playing == "paused" and on.views[-1].text == "words 0"


def test_a_window_that_is_gone_ends_it():
    find = lambda *_: None  # noqa: E731
    reader = Reader()
    player = Player(
        Lesson("L", "en", (Step("1", "one"),)), lambda _: False, reader, find, None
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
    monkeypatch.setattr(
        pictures, "find", lambda wanted, give, _: [give(one, ()) for one in wanted]
    )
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
    assert "no such step" in tool({"action": "go", "steps": 9}, screen)
    assert "Done" in tool({"action": "go", "steps": "1"}, screen)
    assert screen.views[-1].number == 1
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
    picture, source = pictures._described(page())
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
    assert pictures._described(wrong) is None


def picture_of(size=(40, 30), color=(0, 0, 0, 0)):
    from PIL import Image

    data = io.BytesIO()
    Image.new("RGBA", size, color).save(data, "PNG")
    return data.getvalue()


@pytest.fixture
def commons(monkeypatch, tmp_path):
    """Four pictures of a piston; `answers` is what the models say in turn."""
    place = "https://upload.wikimedia.org/960px-{}.png"
    link = "https://commons.wikimedia.org/wiki/File:{}.png"
    pages = []
    for name in "abcd":
        one = page(thumburl=place.format(name), descriptionurl=link.format(name))
        pages.append(one | {"title": f"File:Piston {name}.png"})
    at = SimpleNamespace(pages=pages, answers=[], asked=[], files={}, folder=tmp_path)
    monkeypatch.setattr(pictures, "_of_openverse", lambda _: ["File:Piston a.png"])
    monkeypatch.setattr(pictures, "_of_articles", lambda _: ["File:Piston_a.png"])
    monkeypatch.setattr(pictures, "_ask", lambda *_, **__: at.pages)

    def fetch(source):
        name = source.rsplit("/", 1)[1]
        at.asked.append(name)
        return at.files.get(name[6], picture_of() + b"<script>" + name[6].encode())

    def answer(parts, **_):
        at.prompt = parts[-1]
        return at.answers.pop(0) if at.answers else None

    monkeypatch.setattr(pictures, "_fetch", fetch)
    monkeypatch.setattr("core.gemini.as_json", answer)

    def find(*wanted):
        given = []
        give = lambda one, found: given.append((one.query, found))  # noqa: E731
        pictures.find(list(wanted), give, folder=tmp_path)
        return given

    at.find = find
    return at


def test_a_picture_is_written_anew_and_a_bad_one_is_left_out(commons):
    from PIL import Image

    commons.files["a"] = b"not a picture"
    commons.answers = [{"sheets": [{"sheet": 1, "best": [1, 3, 9, 2, 4]}]}]
    given = commons.find(Wanted("engine piston", "the piston"))
    assert sorted(commons.asked[:4]) == [f"330px-{name}.png" for name in "abcd"]
    assert [[one.title for one in found] for _, found in given] == [
        ["Piston c"],
        ["Piston c", "Piston b", "Piston d"],
    ]
    kept = open(given[0][1][0].path, "rb").read()
    assert kept.startswith(b"\x89PNG") and b"<script>" not in kept
    with Image.open(given[0][1][0].path) as image:
        assert image.getpixel((0, 0)) == (255, 255, 255)
    assert (given[0][1][0].width, given[0][1][0].height) == (40, 30)


@pytest.mark.parametrize("best", [[], [0], [7], ["1"], 1, None])
def test_a_picture_of_something_else_is_not_shown(best, commons):
    commons.answers = [{"sheets": [{"sheet": 1, "best": best}]}]
    assert commons.find(Wanted("engine piston")) == [("engine piston", ())]


def test_nobody_could_look(commons):
    # Only a name that says exactly this will do.
    assert commons.find(Wanted("engine piston")) == [("engine piston", ())]
    ((_, found),) = commons.find(Wanted("piston"))
    assert found[0].title == "Piston a"


def test_one_question_is_enough_for_all_and_one_for_the_parts(commons):
    parts = (("Поршень", "piston"), ("Кольцо", "ring"), ("Палец", "pin"))
    commons.answers = [
        {"sheets": [{"sheet": 2, "best": [2]}, {"sheet": 1, "best": [1]}]},
        {
            "parts": [
                {"picture": 1, "part": 1, "box_2d": [100, 200, 300, 400]},
                {"picture": 1, "part": 2, "box_2d": [0, 0, 1000, 1000]},
                {"picture": 1, "part": 3, "box_2d": [5, 5, 4, 400]},
                {"picture": 2, "part": 1, "box_2d": [1, 2, 300, 400]},
                {"picture": 1, "part": 9, "box_2d": [100, 200, 300, 400]},
                "x",
            ]
        },
    ]
    given = commons.find(Wanted("one", "", parts), Wanted("two"))
    assert commons.answers == [] and len(given) == 3
    assert "1 = piston; 2 = ring" in commons.prompt
    assert given[2][1][0].marks == (Mark("Поршень", (200, 100, 400, 300)),)
    assert given[2][1][0].title == "Piston a" and given[1][1][0].title == "Piston b"


def test_a_series_of_the_same_does_not_take_every_place(commons):
    commons.pages = [
        one | {"title": f"File:Piston in a museum of cars, {n}.jpg"}
        for n, one in enumerate(commons.pages)
    ] + [page(thumburl="https://upload.wikimedia.org/960px-e.png")]
    names = [one.title for one, _ in pictures._candidates("piston")]
    assert names == ["Piston in a museum of cars, 0", "Piston"]


def test_no_connection_is_no_picture_and_everybody_gets_an_answer(monkeypatch):
    def broken(_):
        raise ConnectionError

    given = []
    monkeypatch.setattr(pictures, "_candidates", broken)
    wanted = [Wanted("engine"), Wanted("piston")]
    pictures.find(wanted, lambda *one: given.append(one))
    assert given == [(wanted[0], ()), (wanted[1], ())]


def test_a_busy_place_is_left_alone(monkeypatch):
    import requests

    asked = []

    def get(url, **_):
        asked.append(url)
        busy = SimpleNamespace(status_code=429, headers={"Retry-After": "30"})
        busy.close = lambda: None
        return busy

    monkeypatch.setattr(pictures, "_next", {})
    monkeypatch.setattr(requests, "get", get)
    started = time.monotonic()
    for _ in range(2):
        with pytest.raises(requests.HTTPError):
            pictures._get("https://en.wikipedia.org/w/api.php")
    assert len(asked) == 1 and time.monotonic() - started < 2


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
