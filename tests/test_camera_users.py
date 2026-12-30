"""Everybody who films does it through the real `Camera`, with a device of paper."""

import threading
from types import SimpleNamespace

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")

from core import cameras  # noqa: E402


@pytest.fixture
def device(monkeypatch):
    class Device:
        released = False

        def read(self):
            return True, np.random.default_rng().integers(0, 255, (48, 64, 3), np.uint8)

        def release(self):
            self.released = True

    device, asked = Device(), []
    monkeypatch.setattr(cameras, "open_index", lambda i: asked.append(i) or device)
    monkeypatch.setattr(cameras, "films", lambda *_a, **_k: True)
    monkeypatch.setattr(cameras, "chosen", lambda *_: 2)
    device.asked = asked
    return device


def test_the_build_guide_takes_a_picture(device, monkeypatch):
    guide = pytest.importorskip("plugins.build_guide")
    monkeypatch.setattr(guide, "_setting_float", lambda *_: 1.0)
    shown = []
    view = SimpleNamespace(start=lambda: None, frame=shown.append)
    picture, problem = guide._grab_camera(None, view)
    assert problem == "" and picture.shape == (48, 64, 3)
    assert shown and device.asked == [2] and device.released


@pytest.mark.parametrize("which", ["window", "stage"])
def test_the_live_camera_shows_pictures(device, which):
    pytest.importorskip("PyQt6.QtWidgets")
    if which == "window":
        from gui.app.main_window import MainWindow

        film = MainWindow._cam_loop
    else:
        from gui import stage

        film = next(
            kind._film for kind in vars(stage).values() if hasattr(kind, "_film")
        )
    stop, pictures = threading.Event(), []

    def shown(data):
        pictures.append(data)
        stop.set()

    window = SimpleNamespace(
        _cam_stop=stop,
        _cam_frame_sig=SimpleNamespace(emit=shown),
        _cam_stream_sig=SimpleNamespace(emit=lambda _on: None),
    )
    film(window)
    assert len(pictures) == 1 and device.asked == [2] and device.released
