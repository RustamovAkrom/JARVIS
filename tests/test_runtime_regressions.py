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


def test_center_action_dispatches_using_live_primary_monitor_geometry():
    permissions = {"move_mouse": True}
    safety = {
        "microphone_during_screen_actions": False,
        "application_rules_enabled": False,
        "application_rule_mode": "blocklist",
        "applications": [],
    }
    with (
        patch(
            "memory.config_manager.get_computer_permissions", return_value=permissions
        ),
        patch(
            "memory.config_manager.get_computer_safety_settings", return_value=safety
        ),
        patch("core.screenview.ensure_per_monitor_dpi"),
        patch(
            "core.screenview.monitors",
            return_value=[
                {"left": 0, "top": 0, "width": 3440, "height": 1440},
                {"left": 0, "top": 0, "width": 3440, "height": 1440},
            ],
        ),
        patch.object(computer_control, "_move", return_value="centered") as move,
        patch("builtins.print"),
    ):
        assert computer_control.computer_control({"action": "center"}) == "centered"
    move.assert_called_once_with(1720, 720)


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


def test_web_search_falls_back_when_market_region_is_unsupported():
    class FakeDDGS:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def text(self, query, *, region, max_results):
            if region == "uz-en":
                raise ValueError("unsupported region")
            assert region == "wt-wt"
            return [
                {
                    "title": "Global result",
                    "body": "fallback",
                    "href": "https://example.test",
                }
            ]

    with patch("actions.web_search._get_ddgs", return_value=FakeDDGS):
        rows = __import__(
            "actions.web_search", fromlist=["search_results"]
        ).search_results("desk", max_results=2, region="uz-en")
    assert rows[0]["url"] == "https://example.test"


def test_shop_assistant_uses_structured_web_search_api():
    rows = [{"url": "https://shop.example/item", "title": "Example item"}]
    with patch("actions.web_search.search_results", return_value=rows) as search:
        found = shop_assistant._search("example item buy", "uz-en", 4)
    search.assert_called_once_with("example item buy", max_results=4, region="uz-en")
    assert found == [{"url": "https://shop.example/item", "title": "Example item"}]


def test_shop_assistant_search_returns_empty_when_provider_fails():
    with patch(
        "actions.web_search.search_results", side_effect=ImportError("ddgs missing")
    ):
        assert shop_assistant._search("example", "wt-wt", 4) == []


def test_web_search_structured_helper_returns_bounded_rows_and_region():
    class FakeDDGS:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def text(self, query, *, region, max_results):
            assert query == "desk chair"
            assert region == "uz-en"
            assert max_results == 3
            return [
                {
                    "title": "Chair",
                    "body": "A chair",
                    "href": "https://shop.example/chair",
                },
                {"title": "No URL", "body": "ignored", "href": ""},
            ]

    with patch("actions.web_search._get_ddgs", return_value=FakeDDGS):
        rows = __import__(
            "actions.web_search", fromlist=["search_results"]
        ).search_results("desk chair", max_results=3, region="uz-en")
    assert rows == [
        {
            "title": "Chair",
            "snippet": "A chair",
            "url": "https://shop.example/chair",
        }
    ]
