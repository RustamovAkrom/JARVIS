"""Safe settings reset and provider auto-recovery preferences."""

import json

from memory import config_manager


def test_reset_backs_up_configuration_and_preserves_non_settings_data(tmp_path, monkeypatch):
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    config_file = config_dir / "api_keys.json"
    clap_file = config_dir / "clap_listener.json"
    obsidian_file = config_dir / "obsidian_vault.json"
    config_file.write_text(
        json.dumps({"gemini_api_key": "secret", "providers": {"mode": "pipeline"}}),
        encoding="utf-8",
    )
    clap_file.write_text('{"enabled":true}', encoding="utf-8")
    obsidian_file.write_text('{"vault_path":"notes"}', encoding="utf-8")
    monkeypatch.setattr(config_manager, "CONFIG_DIR", config_dir)
    monkeypatch.setattr(config_manager, "CONFIG_FILE", config_file)
    monkeypatch.setattr(config_manager, "CLAP_LISTENER_FILE", clap_file)
    monkeypatch.setattr(config_manager, "OBSIDIAN_CONFIG_FILE", obsidian_file)

    backup = config_manager.backup_and_reset_settings()

    assert json.loads((backup / "api_keys.json").read_text(encoding="utf-8"))["gemini_api_key"] == "secret"
    assert (backup / "clap_listener.json").is_file()
    assert (backup / "obsidian_vault.json").is_file()
    reset = json.loads(config_file.read_text(encoding="utf-8"))
    assert reset["config_schema_version"] == config_manager.CONFIG_SCHEMA_VERSION
    assert "gemini_api_key" not in reset
    assert not clap_file.exists()
    assert not obsidian_file.exists()


def test_provider_auto_recovery_setting_defaults_on_and_is_persisted(monkeypatch):
    saved = {}
    monkeypatch.setattr(
        config_manager,
        "load_api_keys",
        lambda: saved,
    )
    monkeypatch.setattr(
        config_manager,
        "_patch_config",
        lambda **values: saved.update(values),
    )

    assert config_manager.get_auto_repair_enabled() is True
    assert config_manager.save_auto_repair_enabled(False) is False
    assert config_manager.get_auto_repair_enabled() is False
