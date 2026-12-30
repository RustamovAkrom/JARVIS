"""Waiting for the window that is worked in, and what is said about a scroll."""

import itertools
import threading

import pytest
from PIL import Image, ImageDraw

from core import screenview
from core.screenview import Element
from plugins import _screen_eyes as eyes

MONITOR = {"left": 0, "top": 0, "width": 1920, "height": 1080}
COLS, ROWS = eyes.GRID_SIZE
BLANK = bytes(COLS * ROWS)
RIGHT_HALF = (960, 0, 960, 1080)
# Something that always moves, in the left half of the screen.
VIDEO = [r * COLS + c for r in range(2, 8) for c in range(2, 10)]
DIALOG = [r * COLS + c for r in range(10, 16) for c in range(30, 40)]


def screen(*parts):
    cells = bytearray(BLANK)
    for places, value in parts:
        for i in places:
            cells[i] = value
    return bytes(cells)


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """Time that passes only by sleeping."""
    now = [0.0]
    monkeypatch.setattr(eyes.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(
        eyes.time, "sleep", lambda seconds: now.__setitem__(0, now[0] + seconds)
    )


def flicker():
    values = itertools.cycle([200, 0])
    return lambda: screen((VIDEO, next(values)))


def test_a_video_beside_the_window_is_not_waited_for():
    settled = eyes.settle(
        MONITOR, BLANK, sample=flicker(), window=lambda: RIGHT_HALF, point=(1400, 500)
    )
    assert settled.still and settled.seconds < 1.0
    assert settled.changed == settled.near == 0


def test_without_a_known_window_the_whole_screen_counts():
    def broken():
        raise OSError

    for window in (None, lambda: (0, 0, 0, 0), broken):
        settled = eyes.settle(MONITOR, BLANK, sample=flicker(), window=window)
        assert not settled.still and settled.seconds >= 4.0


def test_movement_in_the_window_is_waited_for():
    settled = eyes.settle(
        MONITOR, BLANK, sample=flicker(), window=lambda: (0, 0, 960, 1080)
    )
    assert not settled.still


def test_the_place_of_the_action_counts_even_outside_the_window():
    settled = eyes.settle(
        MONITOR,
        BLANK,
        sample=flicker(),
        window=lambda: RIGHT_HALF,
        point=(5.5 * 40, 4.5 * 40),
    )
    assert not settled.still


def test_a_dialog_that_opens_in_front_is_waited_for():
    """It is outside the first window, and is still being drawn at first."""
    frames = [BLANK] + [screen((DIALOG, v)) for v in (60, 120, 180, 240)]
    seen = []

    def sample():
        seen.append(1)
        return frames[min(len(seen), len(frames)) - 1]

    def window():
        return (0, 0, 480, 270) if len(seen) < 2 else (1100, 300, 600, 400)

    settled = eyes.settle(MONITOR, BLANK, sample=sample, window=window)
    assert settled.still and len(seen) >= 8
    assert settled.changed == pytest.approx(len(DIALOG) / len(BLANK))


def test_a_change_elsewhere_that_happens_once_is_still_reported():
    frames = iter([BLANK, screen((DIALOG, 200))])
    last = [BLANK]

    def sample():
        last[0] = next(frames, last[0])
        return last[0]

    settled = eyes.settle(MONITOR, BLANK, sample=sample, window=lambda: (0, 0, 480, 270))
    assert settled.changed > 0


def test_stop_ends_the_wait():
    stop = threading.Event()
    stop.set()
    settled = eyes.settle(
        MONITOR, BLANK, sample=flicker(), window=lambda: RIGHT_HALF, stop=stop
    )
    assert settled.seconds == 0


def rows(first, lit=None):
    """A window with a list of plain rows, one of them lit up."""
    image = Image.new("RGB", (1920, 1080), "white")
    draw = ImageDraw.Draw(image)
    for n in range(14):
        top = 230 + n * 37
        if n == lit:
            draw.rectangle([16, top, 1888, top + 36], fill=(150, 180, 255))
        draw.text((20, top + 8), f"Row {first + n}", fill="black")
    return image, 1.0


def test_a_list_of_short_names_that_scrolled_has_moved():
    window = (0, 0, 1920, 1080)
    before = rows(11)
    area = eyes.change_area(before, rows(25), MONITOR)
    assert eyes.moved_page(area, window, MONITOR)
    # Too little for the coarse grid, which is why it is looked at here.
    grids = [eyes._grid_of(image) for image, _px in (before, rows(25))]
    assert eyes._changed_share(*grids) < 0.005


def test_a_row_lit_up_under_the_mouse_has_not_moved_the_list():
    window = (0, 0, 1920, 1080)
    area = eyes.change_area(rows(11), rows(11, lit=5), MONITOR)
    assert area is not None and not eyes.moved_page(area, window, MONITOR)
    assert not eyes.moved_page(None, window, MONITOR)


def test_a_change_in_another_window_has_not_moved_the_list():
    area = eyes.change_area(rows(11), rows(25), MONITOR)
    assert not eyes.moved_page(area, (960, 0, 960, 1080), MONITOR)


def element(eid, role, name, top, height, left=16, width=1872):
    return Element(eid, role, name, "", left, top, width, height)


def test_a_row_over_the_edge_of_its_list_does_not_hide_its_neighbour():
    view = [
        element(0, "slider", "Volume", 200, 20),
        element(1, "list", "Rows", 229, 527),
        element(2, "listitem", "Row 46", 192, 37),
        element(3, "listitem", "Row 47", 215, 37),
        element(4, "listitem", "Row 48", 252, 37),
    ]
    kept = screenview._shown_in_lists(view, [None, None, 1, 1, 1])
    assert [el.name for el in kept] == ["Volume", "Rows", "Row 47", "Row 48"]
    assert [el.eid for el in kept] == [0, 1, 2, 3]
    half = kept[2]
    assert (half.top, half.height) == (229, 23)  # a click lands on what is shown


def test_a_list_that_reports_its_place_wrongly_keeps_its_rows():
    view = [
        element(0, "list", "Rows", 0, 10),
        element(1, "listitem", "a", 300, 30),
        element(2, "listitem", "b", 330, 30),
    ]
    assert screenview._shown_in_lists(view, [None, 0, 0]) == view
