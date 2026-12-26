"""Tests for the stable release metadata and safe version comparisons."""

import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.update_service import (
    ReleaseInfo,
    UpdateService,
    is_newer_version,
    parse_release_metadata,
    verify_sha256,
)


def release(tag="v1.2.3", **overrides):
    payload = {
        "tag_name": tag,
        "draft": False,
        "prerelease": False,
        "published_at": "2026-11-12T12:00:00Z",
        "name": "JARVIS release",
        "body": "Release notes",
        "assets": [{"name": "setup.exe", "size": 100}],
        "html_url": "https://attacker.invalid/",
    }
    payload.update(overrides)
    return payload


class UpdateServiceTests(unittest.TestCase):
    def test_parse_stable_release_and_construct_trusted_url(self):
        result = parse_release_metadata(release())
        self.assertEqual(result.version, "1.2.3")
        self.assertEqual(result.size_bytes, 100)
        self.assertEqual(result.notes, "Release notes")
        self.assertEqual(
            result.url, "https://github.com/RustamovAkrom/JARVIS/releases/tag/v1.2.3"
        )

    def test_rejects_prerelease_draft_and_non_semver(self):
        for payload in (
            release(prerelease=True),
            release(draft=True),
            release("v1.2.3-rc.1"),
            release("latest"),
        ):
            with self.subTest(payload=payload):
                with self.assertRaises(ValueError):
                    parse_release_metadata(payload)

    def test_semantic_version_comparison(self):
        self.assertTrue(is_newer_version("1.9.9", "1.10.0"))
        self.assertFalse(is_newer_version("1.2.3", "1.2.3"))
        self.assertFalse(is_newer_version("2.0.0", "1.99.0"))

    def test_a_spent_limit_of_github_does_not_stop_the_check(self):
        import httpx

        from core import update_service as service

        spent = httpx.Response(403, request=httpx.Request("GET", "https://x"))

        def leads_to(place):
            answer = httpx.Response(
                302,
                headers={"location": place},
                request=httpx.Request("HEAD", "https://x"),
            )
            return patch.object(service.httpx, "head", return_value=answer)

        ours = f"{service.GITHUB_REPOSITORY}/releases/tag/"
        with patch.object(service.httpx, "get", return_value=spent):
            with leads_to(ours + "v2.1.0"):
                self.assertEqual(service.fetch_latest_release().version, "2.1.0")
            for wrong in ("https://attacker.invalid/v9.9.9", ours + "v3.0.0-rc.1"):
                with leads_to(wrong), self.assertRaises((ValueError, httpx.HTTPError)):
                    service.fetch_latest_release()

    def test_checksum_verification(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "package.bin"
            path.write_bytes(b"jarvis update")
            expected = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertTrue(verify_sha256(path, expected))
            self.assertFalse(verify_sha256(path, "0" * 64))
            self.assertFalse(verify_sha256(path, "not-a-hash"))

    def test_source_copy_never_offers_installer_update(self):
        service = UpdateService(lambda: ReleaseInfo("1.0.0", "", "", "", 0))
        with patch("core.update_service.PATHS") as paths:
            paths.mode = "source"
            self.assertFalse(service.install_supported)


class UpdatePreferenceTests(unittest.TestCase):
    def test_auto_update_toggles_all_automatic_steps_and_preserves_other_settings(self):
        from memory.config_manager import get_update_settings, save_update_settings

        stored = {"updates": {"custom_flag": "keep"}}

        def apply_update(callback):
            callback(stored)

        with patch("memory.config_manager._update_config", side_effect=apply_update):
            save_update_settings(auto_update=True)

        self.assertEqual(
            stored["updates"],
            {
                "custom_flag": "keep",
                "auto_update": True,
                "auto_check": True,
                "auto_download": True,
                "auto_install": True,
            },
        )
        with patch("memory.config_manager.load_api_keys", return_value=stored):
            settings = get_update_settings()
        self.assertTrue(settings["auto_update"])
        self.assertTrue(settings["auto_check"])
        self.assertTrue(settings["auto_download"])
        self.assertTrue(settings["auto_install"])

    def test_legacy_check_only_preference_does_not_enable_auto_install(self):
        from memory.config_manager import get_update_settings

        legacy = {
            "updates": {
                "auto_check": True,
                "auto_download": False,
                "auto_install": False,
            }
        }
        with patch("memory.config_manager.load_api_keys", return_value=legacy):
            settings = get_update_settings()

        self.assertFalse(settings["auto_update"])
        self.assertTrue(settings["auto_check"])
        self.assertFalse(settings["auto_download"])
        self.assertFalse(settings["auto_install"])

    def test_updates_are_automatic_until_somebody_chooses(self):
        from memory import config_manager as c

        stored = {}
        with (
            patch.object(c, "load_api_keys", side_effect=lambda: stored),
            patch.object(
                c, "_update_config", side_effect=lambda change: change(stored)
            ),
        ):
            self.assertEqual(c.updates_wanted(), "install")
            for wanted in ("tell", "off", "install"):
                c.save_updates_wanted(wanted)
                self.assertEqual(c.updates_wanted(), wanted)


if __name__ == "__main__":
    unittest.main()
