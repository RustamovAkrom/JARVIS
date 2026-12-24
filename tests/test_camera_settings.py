import json

import pytest

from memory import config_manager as config


def test_camera_index_uses_atomic_config_update_and_preserves_keys(
    monkeypatch, tmp_path
):
    path = tmp_path / "api_keys.json"
    path.write_text(
        json.dumps(
            {
                "config_schema_version": 1,
                "camera_index": 1,
                "gemini_api_key": "credential-marker",
                "extension_options": {"keep": True},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "CONFIG_FILE", path)
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path)

    assert config.get_camera_index() == 1
    assert config.save_camera_index(4) == 4
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert config.get_camera_index() == 4
    assert saved["gemini_api_key"] == "credential-marker"
    assert saved["extension_options"] == {"keep": True}


@pytest.mark.parametrize("value", (-1, True, 1.5, "2"))
def test_camera_index_rejects_invalid_saved_values(value):
    with pytest.raises(ValueError, match="non-negative integer"):
        config.save_camera_index(value)


def test_camera_index_reader_ignores_invalid_legacy_values(monkeypatch):
    for value in (-1, True, 1.5, "2"):
        monkeypatch.setattr(
            config,
            "load_api_keys",
            lambda value=value: {"camera_index": value},
        )
        assert config.get_camera_index() is None


def test_os_system_normalizes_config_and_detects_host_fallback(monkeypatch):
    monkeypatch.setattr(config, "load_api_keys", lambda: {"os_system": "Darwin"})
    assert config.get_os_system() == "mac"
    monkeypatch.setattr(config, "load_api_keys", lambda: {})
    monkeypatch.setattr(config.platform, "system", lambda: "Windows")
    assert config.get_os_system() == "windows"


def test_screen_processor_uses_central_camera_and_os_settings(monkeypatch):
    from actions import screen_processor

    monkeypatch.setattr(config, "get_camera_index", lambda: 3)
    monkeypatch.setattr(
        screen_processor,
        "_detect_camera_index",
        lambda: pytest.fail("a saved camera should not be reprobed"),
    )
    monkeypatch.setattr(config, "get_os_system", lambda: "mac")

    assert screen_processor._get_camera_index() == 3
    assert screen_processor._get_os() == "mac"


def test_camera_detection_continues_if_persisting_choice_fails(monkeypatch):
    from actions import screen_processor

    monkeypatch.setattr(screen_processor, "_cv2_backend", lambda: 0)
    monkeypatch.setattr(
        screen_processor,
        "_probe_camera",
        lambda index, _backend: index == 2,
    )

    def fail_save(_index):
        raise OSError("config is read-only")

    monkeypatch.setattr(config, "save_camera_index", fail_save)

    assert screen_processor._detect_camera_index() == 2


def test_a_chosen_camera_and_a_pin_are_really_stored(tmp_path, monkeypatch):
    """Both asked for a function of the settings that did not exist."""
    from core import cameras, inputlock

    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "api_keys.json")
    cameras.save_choice(2, "Desk")
    assert cameras.chosen([{"index": 2, "name": "Desk"}]) == 2
    inputlock.set_pin("2468")
    stored = config.CONFIG_FILE.read_text("utf-8")
    assert "lock_pin" in stored and "2468" not in stored
