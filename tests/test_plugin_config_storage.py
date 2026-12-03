from __future__ import annotations

import json

from memory import config_manager


def test_obsidian_settings_use_dedicated_allowlisted_file(monkeypatch, tmp_path):
    settings_file = tmp_path / "obsidian_vault.json"
    settings_file.write_text(
        json.dumps(
            {
                "vault_path": str(tmp_path / "vault"),
                "daily_format": "YYYY-MM-DD",
                "api_key": "must-not-be-returned",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(config_manager, "OBSIDIAN_CONFIG_FILE", settings_file)

    assert config_manager.get_plugin_config("obsidian_vault") == {
        "vault_path": str(tmp_path / "vault"),
        "daily_format": "YYYY-MM-DD",
    }


def test_obsidian_settings_save_outside_api_key_file(monkeypatch, tmp_path):
    api_file = tmp_path / "api_keys.json"
    original_api_config = '{"gemini_api_key":"secret"}'
    api_file.write_text(original_api_config, encoding="utf-8")
    settings_file = tmp_path / "obsidian_vault.json"
    monkeypatch.setattr(config_manager, "CONFIG_FILE", api_file)
    monkeypatch.setattr(config_manager, "OBSIDIAN_CONFIG_FILE", settings_file)

    config_manager.save_plugin_config(
        "obsidian_vault",
        {"vault_path": str(tmp_path / "vault"), "password": "not-an-obsidian-setting"},
    )

    assert api_file.read_text(encoding="utf-8") == original_api_config
    assert json.loads(settings_file.read_text(encoding="utf-8")) == {
        "vault_path": str(tmp_path / "vault")
    }
