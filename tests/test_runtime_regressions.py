"""Regression tests for monitor-centre and pointer-verification behavior."""

from unittest.mock import Mock, patch

from actions import computer_control
from plugins import shop_assistant


def test_primary_monitor_center_uses_primary_monitor_not_model_coordinates():
    monitors = [
        {"left": -1920, "top": 0, "width": 5360, "height": 1440},
        {"left": 0, "top": 0, "width": 3440, "height": 1440},
        {"left": -1920, "top": 0, "width": 1920, "height": 1080},
    ]
    with (
        patch("core.screenview.ensure_per_monitor_dpi") as dpi,
        patch("core.screenview.monitors", return_value=monitors),
    ):
        assert computer_control._primary_monitor_center() == (1720, 720)
    dpi.assert_called_once()


def test_primary_monitor_center_uses_origin_for_non_primary_position():
    monitors = [
        {"left": -2560, "top": 0, "width": 6000, "height": 1440},
        {"left": -2560, "top": 0, "width": 2560, "height": 1440},
    ]
    with (
        patch("core.screenview.ensure_per_monitor_dpi"),
        patch("core.screenview.monitors", return_value=monitors),
    ):
        assert computer_control._primary_monitor_center() == (-1280, 720)


def test_pointer_verification_fails_closed_when_position_cannot_be_read():
    mouse = Mock()
    mouse.position.side_effect = OSError("input backend unavailable")
    with patch.object(computer_control, "pyautogui", mouse):
        try:
            computer_control._verify_pointer_position(1720, 720)
        except RuntimeError as exc:
            assert "Could not verify" in str(exc)
        else:
            raise AssertionError("Pointer verification must fail closed")


def test_shop_assistant_uses_structured_web_search_api():
    rows = [{"url": "https://shop.example/item", "title": "Example item"}]
    with patch("actions.web_search.search_results", return_value=rows) as search:
        found = shop_assistant._search("example item buy", "uz-en", 4)
    search.assert_called_once_with("example item buy", max_results=4, region="uz-en")
    assert found == [{"url": "https://shop.example/item", "title": "Example item"}]


def test_shop_assistant_search_returns_empty_when_provider_fails():
    with patch("actions.web_search.search_results", side_effect=ImportError("ddgs missing")):
        assert shop_assistant._search("example", "wt-wt", 4) == []
