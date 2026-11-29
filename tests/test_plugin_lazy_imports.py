"""Plugin discovery must not load large optional vision runtimes."""

from core.lazyimport import LazyModule


def test_auto_pause_does_not_import_opencv_during_discovery():
    from plugins import auto_pause_eyes

    assert isinstance(auto_pause_eyes.cv2, LazyModule)
    assert auto_pause_eyes.cv2._module is None


def test_calorie_counter_defers_opencv_and_numpy_until_camera_use():
    from plugins import calorie_counter

    assert isinstance(calorie_counter.cv2, LazyModule)
    assert isinstance(calorie_counter.np, LazyModule)
    assert calorie_counter.cv2._module is None
    assert calorie_counter.np._module is None
