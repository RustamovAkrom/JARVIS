"""Hands on the Holo Desk: what counts as taking hold and letting go, the
lesson that learns a hand, and the desk's own words. No camera and no model:
hands are given as points."""

import json
import math
import time
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("cv2")
H = pytest.importorskip("plugins._hands")

FOLDED, OUT = 0.5, 1.9  # fingertip from the wrist, in hand sizes


def points(gap=1.1, tips=(OUT,) * 4, at=(0.5, 0.6), size=0.12, aspect=9 / 16):
    """A hand upright in the picture; `gap`: thumb to index tip, hand sizes."""
    p = np.zeros((21, 3))
    for i, mcp in enumerate((5, 9, 13, 17)):
        x = -0.3 + 0.22 * i
        for joint, up in ((0, 1.0), (1, 1.4), (2, 1.6)):
            p[mcp + joint, :2] = x, -up
        p[mcp + 3, :2] = x, -tips[i]
    p[9, 0] = 0
    p[1, :2], p[2, :2], p[3, :2] = (-0.2, -0.2), (-0.4, -0.5), (-0.5, -0.7)
    p[4, :2] = p[8, :2] + np.array([-gap, 0.0])
    p[:, :2] *= size
    p[:, 1] /= aspect
    p[:, :2] += at
    return p


def feed(grip, gaps, tips=(OUT,) * 4, t=0.0):
    """Frames at 30 a second; what the hand held after each."""
    out = []
    for i, gap in enumerate(gaps):
        sq = H.square(points(gap, tips), 9 / 16)
        size = H._hand_size(sq)
        real = H._dist(sq[4], sq[8]) / size
        grip.update(sq, size, real, (H.PINCH_ON, H.PINCH_OFF), t + i / 30)
        out.append(grip.pinching or grip.fist)
    return out


def test_a_sideways_gap_is_as_wide_in_a_wide_picture():
    for aspect in (3 / 4, 9 / 16):
        hand = H.Hand(
            1, "right", points(0.8, aspect=aspect), np.zeros(2), False, 0.8, 1, aspect
        )
        sq = H.square(hand.pts, aspect)
        assert H._dist(sq[4], sq[8]) / hand.size == pytest.approx(0.8, abs=0.02)
        assert hand.pose != "pinch"


def test_a_pinch_that_drifts_is_kept_and_parted_fingers_let_go():
    grip = H.Grip()
    closing = feed(grip, [1.1] * 5 + [0.8, 0.5, 0.25, 0.25])
    assert not any(closing[:6]) and closing[-1]
    # carried about, the measured gap creeps past where a pinch would end
    drift = feed(grip, np.linspace(0.25, 0.62, 40), t=1.0)
    assert all(drift)
    assert feed(grip, [0.95, 1.1, 1.1, 1.1, 1.1], t=2.4)[-1] is False
    assert grip.let_go_at == pytest.approx(2.4, abs=0.01)


def test_one_blurred_frame_drops_nothing():
    grip = H.Grip()
    feed(grip, [1.1] * 4 + [0.2] * 4)
    assert all(feed(grip, [0.2, 1.4, 0.2, 0.2], t=0.4))


def test_fingers_near_each_other_are_no_pinch():
    assert not any(feed(H.Grip(), [1.1] * 5 + [0.9, 0.7, 0.55] + [0.55] * 20))


def test_a_hand_closed_from_open_holds_and_a_resting_fist_does_not():
    fist = (FOLDED,) * 4
    grip = H.Grip()
    feed(grip, [1.1] * 6)
    assert feed(grip, [0.2] * 4, fist, t=0.2)[-1] and grip.fist
    # one finger misread lets nothing go
    assert all(feed(grip, [0.2] * 5, (FOLDED, OUT, FOLDED, FOLDED), t=0.4))
    assert not any(feed(H.Grip(), [0.2] * 30, fist))


def test_the_levels_come_from_what_the_hand_showed(tmp_path, monkeypatch):
    monkeypatch.setattr(H, "_levels", {})
    assert H.levels_from(1.2, []) is None
    assert H.levels_from(1.0, [0.6, 0.62]) is None  # open and pinch look alike
    on, off = H.levels_from(1.2, [0.36, 0.38, 0.4])
    assert 0.4 < on < off <= 0.96
    file = tmp_path / "hands.json"
    H.teach("right", (on, off), file)
    assert H.levels("right") == H.levels("left") == (on, off)
    H.teach("left", (0.3, 0.45), file)
    H.teach("right", (0.4, 0.55), file)
    H._levels.clear()
    assert H.load_taught(file)
    assert H.levels("left") == (0.3, 0.45)  # its own lesson is not lost
    file.write_text('{"left": {"on": 7, "off": "x"}, "right": 3}')
    H._levels.clear()
    assert not H.load_taught(file)


def test_only_a_dim_picture_is_brightened():
    bright = np.full((90, 160, 3), 120, np.uint8)
    assert H.Brighten()(bright) is bright
    lifted = H.Brighten()(np.full((90, 160, 3), 25, np.uint8))
    assert 70 < lifted.mean() < 130


# ── the desk ─────────────────────────────────────────────────────────────────


@pytest.fixture
def desk(tmp_path, monkeypatch):
    core = pytest.importorskip("plugins._holo_desk_core")
    from core.qt.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(H, "_levels", {})
    monkeypatch.setattr(H, "_taught_file", lambda: tmp_path / "hands.json")
    window = core.HoloDesk(
        tmp_path / "layout.json", on_close=lambda: None, sounds=False
    )
    window.resize(1600, 900)
    window._frame_hw, window._map = (9, 16), (1600.0, 0.0, 0.0)
    yield SimpleNamespace(core=core, window=window, app=app)
    window._timer.stop()
    monkeypatch.setattr(H.SERVICE, "_latest", ([], None, 0.0))
    window.deleteLater()


def show(desk, now, holding=False, gap=1.1, at=(0.5, 0.6), side="right"):
    pts = points(gap, at=at)
    hand = H.Hand(1, side, pts, np.zeros(2), holding, gap, 1.0, 9 / 16)
    hand.frame_t = now
    H.SERVICE._latest = ([hand], None, now)
    desk.window._update_hands(now, 1 / 60)
    return hand


def put(desk, kind, x, y, **options):
    pn = desk.window.add(kind, x, y, sound=False, **options)
    pn.x, pn.y, pn.tx, pn.ty, pn.scale = x, y, None, None, 1.0
    return pn


def test_one_camera_frame_drawn_twice_is_not_a_grab(desk):
    now = time.monotonic()
    show(desk, now)
    show(desk, now + 0.033, holding=True, gap=0.2)
    desk.window._update_hands(now + 0.05, 1 / 60)  # the same frame again
    assert not desk.window.grips
    show(desk, now + 0.066, holding=True, gap=0.2)
    assert desk.window.grips


def test_a_closing_hand_takes_what_it_was_aimed_at(desk):
    now = time.monotonic()
    hand = show(desk, now)
    x, y = desk.window._to_screen(*hand.aim)
    aimed = put(desk, "text", x, y + 150, text="a")
    for i in range(1, 5):
        show(desk, now + i * 0.033)
    # closing, the hand seems to slip down onto a neighbour in front
    other = put(desk, "text", x, y + 150 + 220, text="b")
    for i in range(5, 20):
        show(desk, now + i * 0.033, True, 0.2, at=(0.5, 0.6 + 0.09))
        if desk.window.grips:
            break
    assert aimed.held_by and not other.held_by


def test_the_lesson_learns_the_hand_and_holds_nothing_meanwhile(desk):
    now = time.monotonic()
    lesson = put(desk, "teach", 1300, 200)
    hand = show(desk, now)
    x, y = desk.window._to_screen(*hand.aim)
    under = put(desk, "text", x, y + 150, text="a")
    n = 0
    for gap in (1.1, 0.42, 1.1, 0.42, 1.1, 0.42, 1.1):
        for _ in range(32):
            n += 1
            show(desk, now + n * 0.033, holding=gap < 1, gap=gap)
            assert not under.held_by
    assert lesson.stage == "done"
    # this hand's pinch looks wide to the camera: the usual level misses it
    assert H.PINCH_ON < 0.42 < H.levels("right")[0]
    assert set(json.loads((H._taught_file()).read_text())) == {"left", "right"}


def test_the_timer_goes_by_the_clock_and_survives_the_desk(desk):
    pn = put(desk, "timer", 400, 400, minutes=10, start=True)
    assert 598 < pn.remaining() <= 600
    again = desk.core.TimerPanel(0, 0, **json.loads(json.dumps(pn.state())))
    assert again.remaining() == pytest.approx(pn.remaining(), abs=1)
    again.ends_at = time.time() - 1
    assert again.ringing() and "up" in again.describe()
    again.tap(again.body().center())
    assert not again.ringing() and again.remaining() == again.total
    for bad in ("x", float("nan"), -4, 1e12):
        assert 60 <= desk.core.TimerPanel(0, 0, minutes=bad).total <= 86400


def test_every_panel_and_button_can_be_drawn(desk):
    from core.qt.QtGui import QImage

    kinds = [
        k for k in desk.core.KINDS if k not in ("video", "weather", "news", "notes")
    ]
    for i, kind in enumerate(kinds):
        pn = put(desk, kind, 300 + 90 * i, 400)
        pn.alpha = 1.0
        pn.tick = lambda _now: None
    for mode in ("camera", "overlay"):
        desk.window.mode = mode
        desk.window._compose(np.full((90, 160, 3), 90, np.uint8))
        shot = QImage(1600, 900, QImage.Format.Format_ARGB32)
        desk.window.render(shot)
        colors = {shot.pixel(x, 760) for x in range(0, 1600, 7)}
        assert len(colors) > 10
    look = desk.core.L
    for key, *_ in desk.core.DOCK_EXTRA:
        assert key in look.ICONS


def test_the_desk_speaks_the_interface_language(monkeypatch):
    core = pytest.importorskip("plugins._holo_desk_core")
    holo = pytest.importorskip("plugins.holo_desk")
    from core import i18n

    monkeypatch.setattr(i18n, "current", lambda: "ru")
    core._translated.cache_clear()
    assert core._say("Weather") == "Погода"
    assert (
        core._say("Camera: {n} frames a second", n=30) == "Камера: 30 кадров в секунду"
    )
    core._translated.cache_clear()
    said = [line for _icon, line in core.GUIDE]
    said += [spec["label"] for spec in core.KINDS.values()]
    said += [label for _k, _i, label in core.DOCK_EXTRA]
    lesson = core.TeachPanel(0, 0)
    for stage in ("open", "pinch", "apart", "done", "again"):
        lesson.stage = stage
        said.append(lesson.said())
    for phrase in {*said, *holo.PLUGIN["phrases"]}:
        for language in ("ru", "uz"):
            if phrase in ("Video", "3D model"):
                continue
            assert i18n.in_language(phrase, language) != phrase, (language, phrase)


def test_a_timer_is_started_only_with_its_minutes():
    holo = pytest.importorskip("plugins.holo_desk")
    assert holo._timer({"minutes": "7"}) == {"minutes": 7.0, "start": True}
    assert holo._timer({}) == holo._timer({"minutes": "soon"}) == {}
    assert math.isfinite(holo._timer({"minutes": 1})["minutes"])
