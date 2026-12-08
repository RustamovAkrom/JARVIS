from __future__ import annotations

import json
from pathlib import Path
import pytest

from memory import config_manager as config


def test_listener_defaults(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "CLAP_LISTENER_FILE", tmp_path / "clap_listener.json")
    assert config.get_clap_listener() == config.CLAP_LISTENER_DEFAULTS


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (
            {"claps": 1, "sensitivity": "high", "level": 0.42, "greet": False},
            {
                "claps": 1,
                "sensitivity": "high",
                "level": 0.42,
                "notify_heard": False,
                "greet": False,
            },
        ),
        (
            {"claps": 99, "sensitivity": "invalid", "level": 2.0},
            {
                "claps": 2,
                "sensitivity": "normal",
                "level": None,
                "notify_heard": False,
                "greet": True,
            },
        ),
    ],
)
def test_listener_settings_validation(monkeypatch, tmp_path, raw, expected):
    settings_file = tmp_path / "clap_listener.json"
    settings_file.write_text(json.dumps(raw), encoding="utf-8")
    monkeypatch.setattr(config, "CLAP_LISTENER_FILE", settings_file)
    assert config.get_clap_listener() == expected


def test_save_uses_dedicated_file_and_drops_unknown_values(monkeypatch, tmp_path):
    settings_file = tmp_path / "clap_listener.json"
    settings_file.write_text(
        '{"clap_launcher":{"claps":1},"password":"should-not-be-kept"}',
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "CLAP_LISTENER_FILE", settings_file)
    saved = config.save_clap_listener(notify_heard=True)

    assert saved == {
        "claps": 2,
        "sensitivity": "normal",
        "level": None,
        "notify_heard": True,
        "greet": True,
    }
    persisted = json.loads(settings_file.read_text(encoding="utf-8"))
    assert persisted == saved
    assert "password" not in persisted
    assert "clap_launcher" not in persisted


def test_save_does_not_modify_api_key_config(monkeypatch, tmp_path):
    api_config = tmp_path / "api_keys.json"
    original = '{"other_setting":"preserve","gemini_api_key":"secret"}'
    api_config.write_text(original, encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_FILE", api_config)
    monkeypatch.setattr(config, "CLAP_LISTENER_FILE", tmp_path / "clap_listener.json")
    saved = config.save_clap_listener(
        claps=1, sensitivity="high", level=0.35, greet=False
    )

    assert saved["claps"] == 1
    assert api_config.read_text(encoding="utf-8") == original


@pytest.mark.parametrize(
    "updates",
    [
        {"claps": 3},
        {"sensitivity": "extreme"},
        {"level": 0.0},
        {"level": 1.5},
        {"unknown": True},
    ],
)
def test_save_rejects_invalid_values(monkeypatch, tmp_path, updates):
    monkeypatch.setattr(config, "CLAP_LISTENER_FILE", tmp_path / "clap_listener.json")
    with pytest.raises(ValueError):
        config.save_clap_listener(**updates)


def test_cli_modules_compile():
    root = Path(__file__).resolve().parents[1]
    for relative in (
        "cli/app.py",
        "cli/commands/clap.py",
        "cli/commands/clap_listener.py",
    ):
        path = root / relative
        compile(path.read_text(encoding="utf-8"), str(path), "exec")
