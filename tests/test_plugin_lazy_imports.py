"""Plugin discovery must not load large optional vision runtimes."""

from core.lazyimport import LazyModule


def test_auto_pause_does_not_import_opencv_during_discovery():
    from plugins import auto_pause_eyes

    assert isinstance(auto_pause_eyes.cv2, LazyModule)
    assert auto_pause_eyes.cv2._module is None
