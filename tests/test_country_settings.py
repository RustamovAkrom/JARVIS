"""Country/region and Gemini credential configuration regressions."""

import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from gui.components.country_options import country_options
from memory import config_manager


def test_country_options_have_unique_two_letter_codes_and_uzbekistan():
    options = country_options()
    codes = [code for code, _name in options]
    assert options
    assert len(codes) == len(set(codes))
    assert all(len(code) == 2 and code.isalpha() for code in codes)
    assert "UZ" in codes


def test_country_and_gemini_key_updates_preserve_unrelated_settings():
    with tempfile.TemporaryDirectory() as directory:
        config_dir = Path(directory)
        config_file = config_dir / "api_keys.json"
        config_file.write_text(
            json.dumps({"assistant_name": "JARVIS", "ui_language": "ru"}),
            encoding="utf-8",
        )
        with (
            patch.object(config_manager, "CONFIG_DIR", config_dir),
            patch.object(config_manager, "CONFIG_FILE", config_file),
        ):
            config_manager.save_country_code("uz")
            config_manager.save_gemini_key("AIza-test-key-123456789")
            saved = config_manager.load_api_keys()
            assert saved["country_code"] == "UZ"
            assert saved["gemini_api_key"] == "AIza-test-key-123456789"
            assert saved["assistant_name"] == "JARVIS"
            assert saved["ui_language"] == "ru"

            config_manager.clear_gemini_key()
            saved = config_manager.load_api_keys()
            assert "gemini_api_key" not in saved
            assert saved["country_code"] == "UZ"
            assert saved["assistant_name"] == "JARVIS"


def test_load_api_keys_does_not_log_sensitive_exception_details(tmp_path, capsys):
    config_file = tmp_path / "api_keys.json"
    config_file.write_text("{}", encoding="utf-8")
    secret = "sensitive-api-key-marker"

    with (
        patch.object(config_manager, "CONFIG_FILE", config_file),
        patch.object(Path, "read_text", side_effect=OSError(secret)),
    ):
        assert config_manager.load_api_keys() == {}

    output = capsys.readouterr().out
    assert "Failed to load api_keys.json" in output
    assert secret not in output


def test_country_code_rejects_invalid_values():
    try:
        config_manager.save_country_code("USA")
    except ValueError:
        pass
    else:
        raise AssertionError("Country codes must be two letters")
