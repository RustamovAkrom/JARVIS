from __future__ import annotations

from pathlib import Path
import pytest

from memory import config_manager as config


def test_listener_defaults(monkeypatch):
    monkeypatch.setattr(config, "load_api_keys", lambda: {})
    assert config.get_clap_listener() == config.CLAP_LISTENER_DEFAULTS


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (
            {"claps": 1, "sensitivity": "high", "level": 0.42, "greet": False},
            {"claps": 1, "sensitivity": "high", "level": 0.42, "notify_heard": False, "greet": False},
        ),
        (
            {"claps": 99, "sensitivity": "invalid", "level": 2.0},
            {"claps": 2, "sensitivity": "normal", "level": None, "notify_heard": False, "greet": True},
        ),
    ],
)
def test_listener_settings_validation(monkeypatch, raw, expected):
    monkeypatch.setattr(config, "load_api_keys", lambda: {"clap_listener": raw})
    assert config.get_clap_listener() == expected


def test_legacy_settings_are_read_and_migrated_on_save(monkeypatch):
    data = {
        "clap_launcher": {
            "claps": 1,
            "sensitivity": "high",
            "level": 0.4,
            "greet": False,
            "preload": True,
        }
    }
    monkeypatch.setattr(config, "load_api_keys", lambda: data)
    monkeypatch.setattr(config, "_update_config", lambda update: update(data))
    saved = config.save_clap_listener(notify_heard=True)

    assert saved == {
        "claps": 1,
        "sensitivity": "high",
        "level": 0.4,
        "notify_heard": True,
        "greet": False,
    }
    assert data["clap_listener"] == saved
    assert "clap_launcher" not in data


def test_save_preserves_unrelated_config(monkeypatch):
    data = {"other_setting": "preserve"}
    monkeypatch.setattr(config, "load_api_keys", lambda: data)
    monkeypatch.setattr(config, "_update_config", lambda update: update(data))
    saved = config.save_clap_listener(claps=1, sensitivity="high", level=0.35, greet=False)

    assert saved["claps"] == 1
    assert data["clap_listener"] == saved
    assert data["other_setting"] == "preserve"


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
def test_save_rejects_invalid_values(monkeypatch, updates):
    monkeypatch.setattr(config, "load_api_keys", lambda: {})
    monkeypatch.setattr(config, "_update_config", lambda update: update({}))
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
