"""The Gemini key never reaches the settings file in plain text."""

import json

import pytest

from core import config_secrets, secretstore
from memory import config_manager as config

KEY = "test-gemini-key-0123456789abcdef"


@pytest.fixture
def config_file(tmp_path, monkeypatch):
    path = tmp_path / "api_keys.json"
    monkeypatch.setattr(config, "CONFIG_FILE", path)
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path)
    if not secretstore.available():
        monkeypatch.setattr("core.oskey.key", lambda: b"k" * 32)
    return path


def _write(path, **values):
    path.write_text(json.dumps({"config_schema_version": 1, **values}), "utf-8")


@pytest.mark.parametrize("save", [config.save_gemini_key, config.save_api_keys])
def test_saved_key_is_protected_on_disk_and_readable(config_file, save):
    save(KEY)
    assert KEY not in config_file.read_text(encoding="utf-8")
    assert config.get_gemini_key() == KEY
    assert config.is_configured()


def test_plaintext_key_is_migrated_once_without_touching_the_rest(config_file):
    _write(config_file, gemini_api_key=KEY, ui_language="uz", extension={"a": [1]})
    assert config.get_gemini_key() == KEY, "an older file must keep working"
    assert config.protect_stored_secrets() is True
    raw = json.loads(config_file.read_text(encoding="utf-8"))
    assert config_secrets.is_sealed(raw["gemini_api_key"])
    assert raw["ui_language"] == "uz" and raw["extension"] == {"a": [1]}
    assert config.get_gemini_key() == KEY
    before = config_file.read_bytes()
    assert config.protect_stored_secrets() is False
    assert config_file.read_bytes() == before


def test_failed_protection_leaves_the_file_unchanged(config_file, monkeypatch):
    _write(config_file, gemini_api_key=KEY)
    before = config_file.read_bytes()
    monkeypatch.setattr(secretstore, "reveal", lambda *_a, **_k: "something else")
    with pytest.raises(secretstore.SecretStoreError):
        config.protect_stored_secrets()
    assert config_file.read_bytes() == before


def test_rollback_restores_the_plain_value(config_file):
    config.save_gemini_key(KEY)
    assert config.unprotect_stored_secrets() is True
    raw = json.loads(config_file.read_text(encoding="utf-8"))
    assert raw["gemini_api_key"] == KEY


def test_key_from_another_computer_reads_as_missing_and_is_kept(config_file):
    foreign = secretstore.protect(KEY, "another-setting")
    _write(config_file, gemini_api_key=foreign)
    assert not config.is_configured()
    config.save_country_code("UZ")
    config.unprotect_stored_secrets()
    raw = json.loads(config_file.read_text(encoding="utf-8"))
    assert raw["gemini_api_key"] == foreign


def test_unrelated_save_does_not_put_the_key_back_in_plain_text(config_file):
    config.save_gemini_key(KEY)
    config.save_country_code("UZ")
    assert KEY not in config_file.read_text(encoding="utf-8")


def test_every_direct_reader_opens_the_key(config_file, monkeypatch):
    from types import SimpleNamespace

    import config as config_package
    from actions import computer_control
    from core import gemini
    from dashboard import server
    from plugins import calorie_counter, chat_takeover

    config.save_gemini_key(KEY)
    paths = SimpleNamespace(api_config_file=config_file)
    monkeypatch.setattr(gemini, "_KEY_FILE", config_file)
    monkeypatch.setattr(gemini, "_cached_key", None)
    monkeypatch.setattr(computer_control, "_CONFIG_PATH", config_file)
    monkeypatch.setattr(config_package, "_CONFIG_PATH", config_file)
    for module in (server, calorie_counter, chat_takeover):
        monkeypatch.setattr(module, "PATHS", paths)
    assert gemini.api_key(refresh=True) == KEY
    assert computer_control._get_api_key() == KEY
    assert server._get_gemini_key() == KEY
    assert calorie_counter._config()["gemini_api_key"] == KEY
    assert chat_takeover._config()["gemini_api_key"] == KEY
    assert config_package.get_config()["gemini_api_key"] == KEY


def test_identity_settings_cannot_write_an_opened_key_back(config_file, monkeypatch):
    from gui.app import main_window

    config.save_gemini_key(KEY)
    monkeypatch.setattr(main_window, "API_FILE", config_file)
    assert config_secrets.is_sealed(main_window._read_full_config()["gemini_api_key"])


def test_the_keys_of_other_models_are_protected_too(config_file):
    config.save_provider_config(
        "openai_compat", {"api_key": KEY, "model": "m"}, "online"
    )
    config.save_providers(environment="offline", creds={"whisper": {"api_key": KEY}})
    assert KEY not in config_file.read_text(encoding="utf-8")
    stored = config.get_provider_config("openai_compat", "online")
    assert stored == {"api_key": KEY, "model": "m"}
    # Another field, or the whole form saved back, does not expose it again.
    config.save_provider_config("openai_compat", stored, "online")
    config.save_provider_config("openai_compat", {"model": "n"}, "online")
    assert KEY not in config_file.read_text(encoding="utf-8")
    assert config.get_provider_config("openai_compat", "online")["api_key"] == KEY
    assert config.get_provider_config("whisper", "offline")["api_key"] == KEY
    config.save_provider_config("openai_compat", {"api_key": ""}, "online")
    assert config.get_provider_config("openai_compat", "online")["api_key"] == ""


def test_the_plain_keys_of_other_models_are_migrated_and_can_go_back(config_file):
    creds = {"openai_compat": {"api_key": KEY, "model": "m"}, "elevenlabs": {}}
    _write(config_file, providers={"creds": creds, "creds_online": creds, "x": 1})
    assert config.get_provider_config("openai_compat", "online")["api_key"] == KEY
    assert config.protect_stored_secrets() is True
    assert KEY not in config_file.read_text(encoding="utf-8")
    assert config.get_provider_config("openai_compat", "online")["api_key"] == KEY
    assert config.protect_stored_secrets() is False
    assert config.unprotect_stored_secrets() is True
    raw = json.loads(config_file.read_text(encoding="utf-8"))
    assert raw["providers"] == {"creds": creds, "creds_online": creds, "x": 1}
