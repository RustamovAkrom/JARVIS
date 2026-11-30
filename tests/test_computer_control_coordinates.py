"""Regression tests for legacy computer_control pointer coordinates."""

import unittest
from unittest.mock import Mock, patch

from actions import computer_control as module


class PointerCoordinateTests(unittest.TestCase):
    def test_prepare_pointer_coordinates_enables_per_monitor_dpi(self):
        with (
            patch("core.screenview.ensure_per_monitor_dpi", return_value=True) as dpi,
            patch(
                "core.screenview.virtual_rect",
                return_value={
                    "left": 0,
                    "top": 0,
                    "width": 3440,
                    "height": 1440,
                },
            ),
        ):
            self.assertEqual(
                module._prepare_pointer_coordinates(1720, 720), (1720, 720)
            )
        dpi.assert_called_once()

    def test_primary_monitor_center_uses_primary_monitor_rectangle(self):
        with (
            patch("core.screenview.ensure_per_monitor_dpi", return_value=True),
            patch(
                "core.screenview.primary_monitor_rect",
                return_value={
                    "left": 0,
                    "top": 0,
                    "width": 3440,
                    "height": 1440,
                },
            ),
        ):
            self.assertEqual(module._primary_monitor_center(), (1720, 720))

    def test_prepare_pointer_coordinates_refuses_when_dpi_context_is_unavailable(self):
        with (
            patch("core.screenview.ensure_per_monitor_dpi", return_value=False),
            patch("core.screenview.virtual_rect") as virtual_rect,
        ):
            with self.assertRaisesRegex(RuntimeError, "per-monitor DPI awareness"):
                module._prepare_pointer_coordinates(1720, 720)
        virtual_rect.assert_not_called()

    def test_prepare_pointer_coordinates_rejects_out_of_desktop_coordinates(self):
        with (
            patch("core.screenview.ensure_per_monitor_dpi", return_value=True),
            patch(
                "core.screenview.virtual_rect",
                return_value={
                    "left": 0,
                    "top": 0,
                    "width": 3440,
                    "height": 1440,
                },
            ),
        ):
            with self.assertRaisesRegex(ValueError, "outside the virtual desktop"):
                module._prepare_pointer_coordinates(960, 1500)

    def test_prepare_pointer_coordinates_respects_negative_virtual_origin(self):
        with (
            patch("core.screenview.ensure_per_monitor_dpi", return_value=True),
            patch(
                "core.screenview.virtual_rect",
                return_value={
                    "left": -1920,
                    "top": 0,
                    "width": 5360,
                    "height": 1440,
                },
            ),
        ):
            self.assertEqual(
                module._prepare_pointer_coordinates(-960, 720), (-960, 720)
            )

    def test_move_verifies_requested_landing(self):
        fake_mouse = Mock()
        fake_mouse.position.return_value = (1720, 720)
        with (
            patch.object(module, "pyautogui", fake_mouse),
            patch.object(module, "_require_pyautogui"),
            patch.object(
                module, "_prepare_pointer_coordinates", return_value=(1720, 720)
            ),
            patch("core.screenview.ensure_per_monitor_dpi", return_value=True),
        ):
            result = module._move(1720, 720)
        self.assertIn("position verified", result)
        fake_mouse.moveTo.assert_called_once_with(1720, 720, duration=0.3)

    def test_move_does_not_claim_success_when_pointer_lands_elsewhere(self):
        fake_mouse = Mock()
        fake_mouse.position.return_value = (960, 540)
        with (
            patch.object(module, "pyautogui", fake_mouse),
            patch.object(module, "_require_pyautogui"),
            patch.object(
                module, "_prepare_pointer_coordinates", return_value=(1720, 720)
            ),
            patch("core.screenview.ensure_per_monitor_dpi", return_value=True),
        ):
            with self.assertRaisesRegex(RuntimeError, "Pointer position mismatch"):
                module._move(1720, 720)

    def test_click_refuses_mismatch_before_sending_click(self):
        fake_mouse = Mock()
        fake_mouse.position.return_value = (960, 540)
        with (
            patch.object(module, "pyautogui", fake_mouse),
            patch.object(module, "_require_pyautogui"),
            patch.object(
                module, "_prepare_pointer_coordinates", return_value=(1720, 720)
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "Pointer position mismatch"):
                module._click(1720, 720)
        fake_mouse.click.assert_not_called()

    def test_click_moves_to_and_verifies_explicit_coordinates(self):
        fake_mouse = Mock()
        fake_mouse.position.return_value = (1720, 720)
        with (
            patch.object(module, "pyautogui", fake_mouse),
            patch.object(module, "_require_pyautogui"),
            patch.object(
                module, "_prepare_pointer_coordinates", return_value=(1720, 720)
            ),
        ):
            result = module._click(1720, 720)
        self.assertIn("Clicked", result)
        fake_mouse.moveTo.assert_called_once_with(1720, 720, duration=0)
        fake_mouse.click.assert_called_once_with(button="left", clicks=1)

    def test_screen_find_scales_image_pixels_to_virtual_desktop(self):
        image = Mock()
        image.size = (1920, 1080)
        image.save = Mock()
        fake_response = Mock()
        fake_response.text = "960,540"
        fake_part = Mock()
        with (
            patch.object(module, "_require_pyautogui"),
            patch.object(module, "pyautogui"),
            patch("core.screenview.ensure_per_monitor_dpi", return_value=True),
            patch(
                "core.screenview.virtual_rect",
                return_value={
                    "left": 0,
                    "top": 0,
                    "width": 3440,
                    "height": 1440,
                },
            ),
            patch(
                "core.screenview.capture",
                return_value=(
                    image,
                    {"left": 0, "top": 0, "width": 3440, "height": 1440},
                    1.0,
                ),
            ),
            patch("google.genai.types.Part.from_bytes", return_value=fake_part),
            patch("core.gemini.call", return_value=fake_response),
        ):
            with patch.object(module, "_get_api_key", return_value="test-key"):
                result = module._screen_find("center target")
        self.assertEqual(result, (1720, 720))


if __name__ == "__main__":
    unittest.main()
