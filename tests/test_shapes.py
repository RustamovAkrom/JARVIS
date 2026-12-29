"""3D models of simple shapes: what a language model writes must never break the
desk, and what was built can be changed, taken back and saved."""

import json

import pytest

np = pytest.importorskip("numpy")

from plugins import _shapes as S  # noqa: E402

ROBOT = {
    "name": "Robot",
    "parts": [
        {"name": "body", "shape": "box", "size": [1, 2, 1], "color": "#abc"},
        {"name": "head", "shape": "ball", "at": [0, 1.5, 0], "color": "red"},
        {"name": "left eye", "shape": "dome", "size": 0.2, "mirror": True},
        {"name": "arm", "shape": "tube", "at": [1, 0, 0], "turn": [0, 0, 20]},
        {"name": "hat", "shape": "cone", "sides": 4, "top": 0.3},
        {"name": "belt", "shape": "ring", "thick": 0.2},
        {"name": "vase", "shape": "turned", "points": [[0, 0], [1, 1], [0, 2]]},
        {"name": "mask", "shape": "turned", "points": [[1, 0], [1, 1]], "arc": 180},
        {
            "name": "arrow",
            "shape": "plate",
            "points": [[0, 0], [2, 0], [2, 2], [1, 0.5], [0, 2]],
        },
    ],
}


def test_only_what_can_be_drawn_is_taken():
    model = S.clean(ROBOT)
    assert [p["shape"] for p in model["parts"]] == [p["shape"] for p in ROBOT["parts"]]
    assert [p["color"] for p in model["parts"][:2]] == ["#aabbcc", S.COLOR]
    bad = [
        None,
        {"shape": "teapot"},
        {"shape": "plate", "points": [[0, 0], [1, 1]]},
        {"shape": "turned", "points": "no"},
        {"shape": "box", "size": [float("nan"), "x", 1e99], "at": {"x": 1}},
    ]
    left = S.clean({"parts": bad})["parts"]
    assert [p["size"] for p in left] == [[1.0, 1.0, 100.0]] and left[0]["at"] == [0] * 3
    assert len(S.clean({"parts": [{"shape": "box"}] * 500})["parts"]) == S.MAX_PARTS
    for nothing in (None, [], {}, {"parts": 3}, {"parts": []}):
        assert S.clean(nothing) == {}


@pytest.mark.parametrize("number", range(len(ROBOT["parts"])))
def test_a_closed_part_looks_outwards_and_has_no_holes(number):
    part = ROBOT["parts"][number]
    mesh = S.mesh(S.clean({"parts": [part]}))
    corners = mesh["verts"][mesh["faces"]]
    assert np.isfinite(corners).all()
    if part["name"] == "mask":
        assert not mesh["closed"].any()
        assert mesh["verts"][:, 2].min() > -1e-9, "the half that faces the viewer"
        return
    assert mesh["closed"].all()
    a, b, c, d = (corners[:, i] for i in range(4))
    volume = np.sum(np.cross(a, b) * c) + np.sum(np.cross(a, c) * d)
    # The surface of a closed thing adds up to nothing in every direction.
    around = np.cross(b - a, c - a) + np.cross(c - a, d - a)
    assert volume > 0 and np.abs(around.sum(axis=0)).max() < 1e-6


def test_the_faces_stay_few_and_small_ones_keep_the_surface():
    many = S.mesh(S.clean({"parts": [{"shape": "ball", "mirror": True}] * 80}))
    assert len(many["faces"]) < 4 * S.FACES
    box = S.mesh(S.clean({"parts": [{"shape": "box"}]}))
    fine = S.split(box, 0.1, 5000)

    def area(m):
        a, b, c, d = (m["verts"][m["faces"]][:, i] for i in range(4))
        one = np.linalg.norm(np.cross(b - a, c - a), axis=1)
        return float((one + np.linalg.norm(np.cross(c - a, d - a), axis=1)).sum() / 2)

    assert len(fine["faces"]) == 600 and area(fine) == pytest.approx(area(box)) == 6
    assert len(S.split(box, 0.001, 1000)["faces"]) <= 1000


def test_parts_are_found_and_changed():
    model = S.clean(ROBOT)
    assert S.find(model, "Head") == [1] and S.find(model, "eye") == [2]
    assert S.find(model, "wing") == S.find(model, "") == []
    new = S.change(model, [1], color="#ff0000", scale=2, move=[0, 1, 0])
    assert new["parts"][1]["color"] == "#ff0000"
    assert new["parts"][1]["size"] == [2, 2, 2] and new["parts"][1]["at"] == [0, 2.5, 0]
    assert model["parts"][1]["color"] == S.COLOR, "the old one can be taken back"
    assert len(S.change(model, [0, 1], remove=True)["parts"]) == 7
    assert S.change(model, list(range(9)), remove=True) == {}
    assert S.change(model, [1], color="red") == model


def test_a_saved_model_can_be_opened_again(tmp_path):
    model = S.clean(ROBOT)
    S.write_obj(model, tmp_path / "robot.obj")
    read, made = S.read_obj(tmp_path / "robot.obj"), S.mesh(model)
    assert np.allclose(read["verts"], made["verts"], atol=1e-4)
    assert "newmtl part9" in (tmp_path / "robot.mtl").read_text()
    (tmp_path / "bad.obj").write_text("v 0 0 0\nf 1 2 3\n")
    assert S.read_obj(tmp_path / "bad.obj") == {}


@pytest.fixture
def desk(monkeypatch, tmp_path):
    """The desk with its panel for models, and a text model that answers `says`."""
    pytest.importorskip("PyQt6")
    holo = pytest.importorskip("plugins.holo_desk")
    from types import SimpleNamespace

    from core import gemini

    panel = holo.D.ModelPanel(0, 0)
    window = SimpleNamespace(panels=[panel], focused=lambda: panel)
    says = {"answer": ROBOT, "asked": []}

    def as_json(contents, **_):
        says["asked"].append(contents)
        return says["answer"]

    monkeypatch.setitem(holo._desk, "window", window)
    monkeypatch.setattr(holo, "is_open", lambda: True)
    monkeypatch.setattr(holo.D, "on_gui", lambda job: job())
    monkeypatch.setattr(holo, "_folder", lambda: tmp_path)
    monkeypatch.setattr(holo.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(gemini, "as_json", as_json)
    return SimpleNamespace(run=holo.run, panel=panel, says=says, holo=holo)


def test_a_model_is_built_changed_and_taken_back(desk):
    told = desk.run({"action": "build", "object": "robot", "how": "friendly"})
    assert "Robot" in told and "belt" in told
    assert "friendly" in desk.says["asked"][0]
    assert desk.panel.title == "Robot" and desk.holo.saved_models() == ["robot"]
    # A simple change needs no request at all.
    red = {"action": "change", "part": "head", "color": "#ff0000"}
    assert "changed" in desk.run(red) and len(desk.says["asked"]) == 1
    assert desk.panel.model["parts"][1]["color"] == "#ff0000"
    assert "body" in desk.run({"action": "change", "part": "wing", "color": "#000000"})
    desk.run({"action": "undo"})
    assert desk.panel.model["parts"][1]["color"] == S.COLOR
    # Any other wish goes to the text model, with the part that was chosen.
    desk.panel.chosen = 1
    desk.run({"action": "change", "how": "give it wings"})
    assert "give it wings" in desk.says["asked"][1] and "head" in desk.says["asked"][1]


def test_a_useless_answer_leaves_the_desk_as_it_was(desk):
    desk.run({"action": "build", "object": "robot"})
    desk.says["answer"] = {"parts": "sorry"}
    told = desk.run({"action": "change", "how": "wings"})
    assert told.startswith("status=failed") and desk.panel.model["name"] == "Robot"
    assert desk.panel.trouble and not desk.panel.wish


def test_a_model_is_saved_beside_the_others(desk, tmp_path):
    assert desk.run({"action": "export"}).startswith("status=failed")
    desk.run({"action": "build", "object": "robot"})
    for name in ("Robot.obj", "Robot 2.obj"):
        assert name in desk.run({"action": "export"})
        assert (tmp_path / name).is_file()
    kept = json.loads((tmp_path / "models" / "robot.json").read_text("utf-8"))
    assert S.clean(kept) == kept


def test_the_mouse_turns_the_model_and_only_the_title_moves_it(tmp_path):
    pytest.importorskip("PyQt6")
    core = pytest.importorskip("plugins._holo_desk_core")
    from PyQt6.QtCore import QEvent, QPointF, Qt
    from PyQt6.QtGui import QMouseEvent
    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    # Let go of, it would take the settings of the theme with it.
    test_the_mouse_turns_the_model_and_only_the_title_moves_it.app = app
    desk = core.HoloDesk(
        tmp_path / "desk.json", on_close=lambda: None, sounds=False, teach=False
    )
    desk.resize(1500, 900)
    desk.panels.clear()
    panel = desk.add("model", 700, 430, model=json.dumps(ROBOT), sound=False)
    panel.data, panel.scale = panel.load(), 1.0
    panel.x, panel.y, panel.tx, panel.ty = 700.0, 430.0, None, None

    def drag(y):
        kinds = QEvent.Type
        left, none = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
        for kind, x, act in (
            (kinds.MouseButtonPress, 700, desk.mousePressEvent),
            (kinds.MouseMove, 760, desk.mouseMoveEvent),
            (kinds.MouseMove, 780, desk.mouseMoveEvent),
        ):
            act(QMouseEvent(kind, QPointF(x, y), QPointF(x, y), left, left, none))
            desk._step()
        at = panel.x
        up = kinds.MouseButtonRelease
        event = QMouseEvent(up, QPointF(780, y), QPointF(780, y), left, left, none)
        desk.mouseReleaseEvent(event)
        return at

    turned = panel.yaw
    assert drag(480) == 700 and panel.yaw - turned > 0.4
    # It follows smoothly, so after two pictures it is only on its way.
    assert drag(panel.header_rect().center().y()) > 701
    x, y, radius = desk.drop_on_screen()
    assert radius >= 27 and y >= 52 and x > 0
    desk.shutdown()
    app.processEvents()
