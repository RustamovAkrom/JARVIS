"""Regression tests for independent Online and Offline AI provider profiles."""

import unittest
from unittest.mock import patch

from memory import config_manager


class ProviderEnvironmentTests(unittest.TestCase):
    def test_custom_local_endpoint_is_offline_catalog_entry(self):
        from providers.llm_openai import CATALOG

        custom = next(item for item in CATALOG if item["id"] == "custom_local")
        self.assertIs(custom["local"], True)
        self.assertEqual(
            custom["values"]["base_url"], "http://127.0.0.1:1337/v1"
        )
        self.assertEqual(custom["values"]["model"], "")

    def test_custom_local_endpoint_is_validated_and_cannot_be_cloud(self):
        from providers.llm_openai import validate_endpoint

        self.assertEqual(
            validate_endpoint("127.0.0.1:1337/v1", require_local=True),
            "http://127.0.0.1:1337/v1",
        )
        with self.assertRaisesRegex(ValueError, "Offline custom endpoints"):
            validate_endpoint("https://api.example.com/v1", require_local=True)
        with self.assertRaisesRegex(ValueError, "http:// or https://"):
            validate_endpoint("file:///tmp/model", require_local=True)

    def test_legacy_local_pipeline_is_detected_as_offline(self):
        legacy = {
            "mode": "pipeline",
            "pipeline": {"stt": "whisper", "llm": "openai", "tts": "piper"},
            "creds": {
                "whisper": {"backend": "local", "catalog": "local"},
                "openai": {"catalog": "ollama"},
                "piper": {"catalog": "piper"},
            },
        }
        with patch.object(
            config_manager, "load_api_keys", return_value={"providers": legacy}
        ):
            self.assertEqual(config_manager.get_provider_environment(), "offline")
            self.assertEqual(config_manager.get_provider_mode(), "pipeline")
            self.assertEqual(
                config_manager.get_pipeline("offline"),
                {"stt": "whisper", "llm": "openai", "tts": "piper"},
            )
            self.assertEqual(config_manager.get_pipeline("online"), {})

    def test_legacy_cloud_pipeline_is_detected_as_online(self):
        legacy = {
            "mode": "pipeline",
            "pipeline": {"stt": "whisper", "llm": "openai", "tts": "elevenlabs"},
            "creds": {
                "whisper": {"backend": "api", "catalog": "groq"},
                "openai": {"catalog": "groq"},
                "elevenlabs": {"catalog": "elevenlabs"},
            },
        }
        with patch.object(
            config_manager, "load_api_keys", return_value={"providers": legacy}
        ):
            self.assertEqual(config_manager.get_provider_environment(), "online")
            self.assertEqual(config_manager.get_provider_mode(), "pipeline")
            self.assertEqual(config_manager.get_pipeline("online"), legacy["pipeline"])

    def test_online_and_offline_profiles_are_read_independently(self):
        providers = {
            "environment": "offline",
            "mode": "pipeline",
            "online_mode": "pipeline",
            "pipeline": {"llm": "ollama"},
            "pipeline_online": {"stt": "groq", "llm": "openai", "tts": "elevenlabs"},
            "pipeline_offline": {"stt": "whisper", "llm": "ollama", "tts": "piper"},
        }
        with patch.object(
            config_manager, "load_api_keys", return_value={"providers": providers}
        ):
            self.assertEqual(config_manager.get_pipeline("online")["llm"], "openai")
            self.assertEqual(config_manager.get_pipeline("offline")["llm"], "ollama")
            self.assertEqual(config_manager.get_provider_environment(), "offline")
            self.assertEqual(config_manager.get_provider_mode(), "pipeline")

    def test_saving_offline_profile_does_not_overwrite_online_profile(self):
        data = {
            "providers": {
                "environment": "online",
                "mode": "pipeline",
                "online_mode": "pipeline",
                "pipeline": {"llm": "groq"},
                "pipeline_online": {"stt": "groq", "llm": "groq", "tts": "elevenlabs"},
                "pipeline_offline": {"stt": "whisper", "llm": "ollama", "tts": "piper"},
            }
        }

        def apply_update(update):
            update(data)

        with patch.object(config_manager, "_update_config", side_effect=apply_update):
            config_manager.save_providers(
                environment="offline",
                mode="pipeline",
                pipeline={"stt": "whisper", "llm": "ollama", "tts": "piper"},
                pipelines={
                    "online": {"stt": "groq", "llm": "groq", "tts": "elevenlabs"},
                    "offline": {"stt": "whisper", "llm": "ollama", "tts": "piper"},
                },
                online_mode="pipeline",
            )

        providers = data["providers"]
        self.assertEqual(providers["pipeline_online"]["llm"], "groq")
        self.assertEqual(providers["pipeline_offline"]["llm"], "ollama")
        self.assertEqual(providers["pipeline"]["llm"], "ollama")
        self.assertEqual(providers["environment"], "offline")
        self.assertEqual(providers["online_mode"], "pipeline")

    def test_custom_local_endpoint_settings_switch_without_online_leakage(self):
        data = {"providers": {"environment": "offline", "creds": {}}}

        def apply_update(**changes):
            data.update(changes)

        with (
            patch.object(
                config_manager,
                "get_providers",
                side_effect=lambda: data["providers"],
            ),
            patch.object(config_manager, "_patch_config", side_effect=apply_update),
        ):
            config_manager.save_provider_config(
                "openai",
                {
                    "catalog": "custom_local",
                    "base_url": "http://127.0.0.1:1337/v1",
                    "model": "qwen3.5",
                },
                environment="offline",
            )
            config_manager.save_provider_config(
                "openai",
                {
                    "catalog": "groq",
                    "base_url": "https://api.groq.com/openai/v1",
                    "model": "llama-3.3-70b-versatile",
                    "api_key": "online-secret",
                },
                environment="online",
            )

        offline = data["providers"]["creds_offline"]["openai"]
        online = data["providers"]["creds_online"]["openai"]
        self.assertEqual(offline["base_url"], "http://127.0.0.1:1337/v1")
        self.assertEqual(offline["model"], "qwen3.5")
        self.assertNotEqual(offline.get("api_key"), "online-secret")
        self.assertEqual(online["catalog"], "groq")
        self.assertEqual(online["api_key"], "online-secret")

    def test_provider_credentials_are_isolated_by_environment(self):
        data = {
            "providers": {
                "environment": "online",
                "creds": {
                    "whisper": {
                        "model": "legacy-model",
                        "base_url": "https://legacy.example/v1",
                    }
                },
            }
        }

        def update_config(**changes):
            data.update(changes)

        with (
            patch.object(
                config_manager,
                "get_providers",
                side_effect=lambda: data["providers"],
            ),
            patch.object(config_manager, "_patch_config", side_effect=update_config),
        ):
            config_manager.save_provider_config(
                "whisper",
                {"model": "local-whisper", "base_url": "http://127.0.0.1:11434"},
                environment="offline",
            )
            self.assertEqual(
                config_manager.get_provider_config("whisper", "online")["model"],
                "legacy-model",
            )
            self.assertEqual(
                config_manager.get_provider_config("whisper", "offline")["model"],
                "local-whisper",
            )

            config_manager.save_provider_config(
                "whisper",
                {"model": "groq-whisper", "base_url": "https://api.groq.com/openai/v1"},
                environment="online",
            )

            self.assertEqual(
                config_manager.get_provider_config("whisper", "online")["model"],
                "groq-whisper",
            )
            self.assertEqual(
                config_manager.get_provider_config("whisper", "offline")["model"],
                "local-whisper",
            )
            self.assertEqual(
                data["providers"]["creds"]["whisper"]["model"],
                "legacy-model",
            )

    def test_provider_catalog_defaults_never_overwrite_existing_values(self):
        merged = config_manager.merge_provider_catalog_defaults(
            {
                "model": "user-selected-model",
                "max_tools": "37",
                "api_key": "user-key",
            },
            {
                "model": "preset-model",
                "max_tools": "8",
                "base_url": "https://preset.example/v1",
            },
            "groq",
        )
        self.assertEqual(merged["model"], "user-selected-model")
        self.assertEqual(merged["max_tools"], "37")
        self.assertEqual(merged["api_key"], "user-key")
        self.assertEqual(merged["base_url"], "https://preset.example/v1")
        self.assertEqual(merged["catalog"], "groq")

    def test_save_providers_writes_credentials_to_active_environment(self):
        data = {
            "providers": {
                "environment": "online",
                "creds": {"shared": {"model": "legacy"}},
                "creds_online": {"shared": {"model": "cloud-model"}},
            }
        }

        def apply_update(update):
            update(data)

        with patch.object(config_manager, "_update_config", side_effect=apply_update):
            config_manager.save_providers(
                environment="offline",
                mode="pipeline",
                pipeline={"llm": "shared"},
                creds={"shared": {"model": "local-model", "max_tools": "12"}},
            )

        providers = data["providers"]
        self.assertEqual(providers["creds_online"]["shared"]["model"], "cloud-model")
        self.assertEqual(providers["creds_offline"]["shared"]["model"], "local-model")
        self.assertEqual(providers["creds_offline"]["shared"]["max_tools"], "12")
        self.assertEqual(providers["creds"]["shared"]["model"], "legacy")

    def test_switching_back_to_online_keeps_online_engine_choice(self):
        data = {
            "providers": {
                "environment": "offline",
                "mode": "pipeline",
                "online_mode": "gemini",
                "pipeline_online": {"llm": "openai"},
                "pipeline_offline": {"llm": "ollama"},
                "pipeline": {"llm": "ollama"},
            }
        }

        def apply_update(update):
            update(data)

        with patch.object(config_manager, "_update_config", side_effect=apply_update):
            config_manager.save_providers(
                environment="online",
                mode="gemini",
                online_mode="gemini",
                pipeline={"stt": "", "llm": "", "tts": ""},
            )

        providers = data["providers"]
        self.assertEqual(providers["online_mode"], "gemini")
        self.assertEqual(providers["pipeline_online"]["llm"], "")
        self.assertEqual(providers["pipeline_offline"]["llm"], "ollama")
        self.assertEqual(providers["pipeline"]["llm"], "")

    def test_auto_selection_resolves_based_on_network_and_offline_readiness(self):
        self.assertEqual(
            config_manager.resolve_provider_environment(
                "auto", online_available=True, offline_ready=True
            ),
            "online",
        )
        self.assertEqual(
            config_manager.resolve_provider_environment(
                "auto", online_available=False, offline_ready=True
            ),
            "offline",
        )
        # No configured offline LLM: Auto must not select an unusable profile.
        self.assertEqual(
            config_manager.resolve_provider_environment(
                "auto", online_available=False, offline_ready=False
            ),
            "online",
        )

    def test_forced_selection_ignores_other_availability(self):
        self.assertEqual(
            config_manager.resolve_provider_environment(
                "offline", online_available=True, offline_ready=True
            ),
            "offline",
        )
        self.assertEqual(
            config_manager.resolve_provider_environment(
                "online", online_available=False, offline_ready=True
            ),
            "online",
        )

    def test_get_provider_selection_migrates_legacy_two_state_config(self):
        for block, expected in (
            ({"environment": "offline"}, "offline"),
            (
                {
                    "mode": "pipeline",
                    "pipeline": {"llm": "ollama"},
                    "creds": {"ollama": {"catalog": "ollama"}},
                },
                "offline",
            ),
            ({"environment": "online"}, "online"),
        ):
            with (
                self.subTest(block=block),
                patch.object(
                    config_manager, "load_api_keys", return_value={"providers": block}
                ),
            ):
                self.assertEqual(config_manager.get_provider_selection(), expected)

    def test_auto_policy_keeps_last_resolved_runtime_environment(self):
        providers = {"selection": "auto", "environment": "offline"}
        with patch.object(
            config_manager, "load_api_keys", return_value={"providers": providers}
        ):
            self.assertEqual(config_manager.get_provider_selection(), "auto")
            self.assertEqual(config_manager.get_provider_environment(), "offline")

    def test_saving_auto_selection_preserves_both_provider_profiles(self):
        data = {
            "providers": {
                "selection": "online",
                "environment": "online",
                "pipeline_online": {"llm": "groq"},
                "pipeline_offline": {"llm": "ollama"},
            }
        }

        def apply_update(update):
            update(data)

        with patch.object(config_manager, "_update_config", side_effect=apply_update):
            config_manager.save_providers(
                environment="online",
                selection="auto",
                pipeline={"llm": "groq"},
            )

        providers = data["providers"]
        self.assertEqual(providers["selection"], "auto")
        self.assertEqual(providers["pipeline_online"]["llm"], "groq")
        self.assertEqual(providers["pipeline_offline"]["llm"], "ollama")


if __name__ == "__main__":
    unittest.main()
