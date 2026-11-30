"""Windows DPI-awareness regression tests for screen coordinate handling."""

import unittest
from unittest.mock import Mock, patch

from core import screenview


class PerMonitorDpiTests(unittest.TestCase):
    def setUp(self):
        for name in ("done", "success"):
            if hasattr(screenview._dpi_thread, name):
                delattr(screenview._dpi_thread, name)

    def tearDown(self):
        for name in ("done", "success"):
            if hasattr(screenview._dpi_thread, name):
                delattr(screenview._dpi_thread, name)

    def test_non_windows_is_a_safe_noop(self):
        with patch.object(screenview, "_OS", "linux"):
            self.assertTrue(screenview.ensure_per_monitor_dpi())

    def test_thread_per_monitor_v1_fallback_is_supported_and_cached(self):
        user32 = Mock()
        user32.SetThreadDpiAwarenessContext.side_effect = [None, 123]
        with (
            patch.object(screenview, "_OS", "windows"),
            patch("ctypes.WinDLL", return_value=user32, create=True),
        ):
            self.assertTrue(screenview.ensure_per_monitor_dpi())
            self.assertTrue(screenview.ensure_per_monitor_dpi())
        self.assertEqual(user32.SetThreadDpiAwarenessContext.call_count, 2)

    def test_windows_logical_screen_uses_virtual_desktop_bounds(self):
        with (
            patch.object(screenview, "_OS", "windows"),
            patch.object(screenview, "_HAS_MSS", True),
            patch.object(
                screenview,
                "virtual_rect",
                return_value={
                    "left": -1920,
                    "top": -120,
                    "width": 5360,
                    "height": 1560,
                },
            ),
        ):
            self.assertEqual(
                screenview._logical_screen(), (-1920, -120, 5360, 1560)
            )

    def test_screen_agent_refuses_pointer_move_without_dpi_context(self):
        from core import screenact

        mouse = Mock()
        with (
            patch.object(screenview, "ensure_per_monitor_dpi", return_value=False),
            patch.object(screenact, "pyautogui", mouse),
            self.assertRaisesRegex(RuntimeError, "DPI awareness"),
        ):
            screenact._place(1720, 720)
        mouse.moveTo.assert_not_called()

    def test_failed_thread_context_does_not_report_success(self):
        user32 = Mock()
        user32.SetThreadDpiAwarenessContext.return_value = None
        shcore = Mock()
        shcore.GetProcessDpiAwareness.return_value = 0

        def load_library(name, **_kwargs):
            return user32 if name == "user32" else shcore

        with (
            patch.object(screenview, "_OS", "windows"),
            patch("ctypes.WinDLL", side_effect=load_library, create=True),
        ):
            self.assertFalse(screenview.ensure_per_monitor_dpi())
            self.assertFalse(screenview.ensure_per_monitor_dpi())

        self.assertEqual(user32.SetThreadDpiAwarenessContext.call_count, 2)


if __name__ == "__main__":
    unittest.main()
