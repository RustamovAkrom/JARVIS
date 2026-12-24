"""Focused tests for computer application rules (expiry: test_computer_setting.py)."""

import unittest
from unittest.mock import patch

from core.computer_permissions import application_rule_decision
from memory import config_manager


class ComputerSafetySettingsTests(unittest.TestCase):
    def test_microphone_gate_defaults_to_enabled(self):
        with patch.object(config_manager, "load_api_keys", return_value={}):
            settings = config_manager.get_computer_safety_settings()
        self.assertTrue(settings["microphone_during_screen_actions"])
        self.assertFalse(settings["application_rules_enabled"])

    def test_blocklist_matches_process_names_case_insensitively(self):
        allowed, reason = application_rule_decision(
            "chrome.exe",
            {
                "application_rules_enabled": True,
                "application_rule_mode": "blocklist",
                "applications": ["Chrome"],
            },
        )
        self.assertFalse(allowed)
        self.assertIn("blocked", reason)

    def test_allowlist_fails_closed_for_unknown_or_unlisted_apps(self):
        settings = {
            "application_rules_enabled": True,
            "application_rule_mode": "allowlist",
            "applications": ["code.exe", "discord"],
        }
        self.assertFalse(application_rule_decision("chrome.exe", settings)[0])
        self.assertFalse(application_rule_decision("", settings)[0])
        self.assertEqual(application_rule_decision("Code", settings), (True, ""))

    def test_disabled_rules_do_not_block_applications(self):
        self.assertEqual(
            application_rule_decision(
                "chrome.exe",
                {"application_rules_enabled": False, "applications": ["chrome"]},
            ),
            (True, ""),
        )


if __name__ == "__main__":
    unittest.main()
