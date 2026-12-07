import json
from types import SimpleNamespace

from gui.app.main_window import MainWindow
from memory.config_snapshot import ConfigSnapshot, ConfigSnapshotStore


def _replace_contents(path, content):
    replacement = path.with_suffix(".next")
    replacement.write_text(content, encoding="utf-8")
    replacement.replace(path)


def test_store_reloads_changed_valid_settings_only(tmp_path):
    path = tmp_path / "api_keys.json"
    _replace_contents(
        path,
        json.dumps(
            {
                "config_schema_version": 1,
                "ui_language": "en",
                "tasks_max_parallel": 2,
                "gemini_api_key": "never-cached",
            }
        ),
    )
    store = ConfigSnapshotStore(path)

    assert store.snapshot == ConfigSnapshot(1, "en", 2)
    assert store.reload_if_changed() is None

    _replace_contents(
        path,
        json.dumps(
            {
                "config_schema_version": 1,
                "ui_language": "ru",
                "tasks_max_parallel": 3,
                "gemini_api_key": "rotated-secret",
            }
        ),
    )
    result = store.reload_if_changed()

    assert result is not None
    assert result.changed_keys == frozenset({"ui_language", "tasks_max_parallel"})
    assert result.snapshot == ConfigSnapshot(1, "ru", 3)
    assert not hasattr(result.snapshot, "gemini_api_key")


def test_invalid_external_change_retains_last_valid_snapshot(tmp_path):
    path = tmp_path / "api_keys.json"
    path.write_text(
        '{"config_schema_version": 1, "ui_language": "en"}', encoding="utf-8"
    )
    store = ConfigSnapshotStore(path)
    valid = store.snapshot

    _replace_contents(path, '{"config_schema_version": 1, "ui_language": "xx"}')
    result = store.reload_if_changed()

    assert result is not None
    assert result.error == "ValueError"
    assert result.changed_keys == frozenset()
    assert result.snapshot == valid
    assert store.snapshot == valid
    assert store.last_error == "ValueError"


def test_new_valid_change_recovers_after_rejected_config(tmp_path):
    path = tmp_path / "api_keys.json"
    path.write_text(
        '{"config_schema_version": 1, "ui_language": "en"}', encoding="utf-8"
    )
    store = ConfigSnapshotStore(path)
    _replace_contents(path, "{invalid")
    assert store.reload_if_changed().error == "JSONDecodeError"

    _replace_contents(path, '{"config_schema_version": 1, "ui_language": "uz"}')
    result = store.reload_if_changed()

    assert result.error is None
    assert result.snapshot.ui_language == "uz"
    assert store.last_error is None


def test_future_schema_and_invalid_task_ranges_are_rejected(tmp_path):
    path = tmp_path / "api_keys.json"
    path.write_text(
        '{"config_schema_version": 1, "ui_language": "ru"}', encoding="utf-8"
    )
    store = ConfigSnapshotStore(path)
    good = store.snapshot

    for values in (
        {"config_schema_version": 99, "ui_language": "en"},
        {"config_schema_version": 1, "ui_language": "en", "tasks_max_parallel": 9},
        {"config_schema_version": 1, "ui_language": "en", "tasks_max_parallel": True},
    ):
        _replace_contents(path, json.dumps(values))
        result = store.reload_if_changed()
        assert result.error == "ValueError"
        assert store.snapshot == good


def test_deleting_config_resets_only_supported_settings_to_defaults(tmp_path):
    path = tmp_path / "api_keys.json"
    path.write_text(
        '{"config_schema_version": 1, "ui_language": "uz"}', encoding="utf-8"
    )
    store = ConfigSnapshotStore(path)
    path.unlink()

    result = store.reload_if_changed()

    assert result.changed_keys == frozenset({"ui_language"})
    assert result.snapshot == ConfigSnapshot()


def test_main_window_applies_external_language_change(tmp_path):
    path = tmp_path / "api_keys.json"
    path.write_text(
        '{"config_schema_version": 1, "ui_language": "en"}', encoding="utf-8"
    )
    logs = []
    window = SimpleNamespace(
        _config_snapshot_store=ConfigSnapshotStore(path),
        _ui_language="en",
        _settings_center=None,
        _log_sig=SimpleNamespace(emit=logs.append),
    )
    _replace_contents(path, '{"config_schema_version": 1, "ui_language": "ru"}')

    MainWindow._reload_external_config(window)

    assert window._ui_language == "ru"
    assert logs == []


def test_main_window_reports_external_task_limit_restart_boundary(tmp_path):
    path = tmp_path / "api_keys.json"
    path.write_text(
        '{"config_schema_version": 1, "tasks_max_parallel": 2}',
        encoding="utf-8",
    )
    logs = []
    window = SimpleNamespace(
        _config_snapshot_store=ConfigSnapshotStore(path),
        _settings_center=None,
        _log_sig=SimpleNamespace(emit=logs.append),
    )
    _replace_contents(
        path, '{"config_schema_version": 1, "tasks_max_parallel": 4}'
    )

    MainWindow._reload_external_config(window)

    assert len(logs) == 1
    assert "engine is recreated" in logs[0]
