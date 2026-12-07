import json

from memory import config_manager as config


def test_legacy_config_migrates_additively_and_preserves_credentials(
    monkeypatch, tmp_path
):
    path = tmp_path / "api_keys.json"
    original = {
        "gemini_api_key": "credential-marker",
        "assistant_name": "JARVIS",
        "third_party_extension": {"enabled": True},
    }
    path.write_text(json.dumps(original), encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_FILE", path)

    migrated = config.load_api_keys()
    persisted = json.loads(path.read_text(encoding="utf-8"))

    assert migrated["config_schema_version"] == config.CONFIG_SCHEMA_VERSION
    assert migrated["tasks_max_parallel"] == config.TASK_MAX_PARALLEL_DEFAULT
    assert migrated["gemini_api_key"] == "credential-marker"
    assert migrated["third_party_extension"] == {"enabled": True}
    assert persisted == migrated


def test_existing_task_limit_is_preserved_by_schema_migration(
    monkeypatch, tmp_path
):
    path = tmp_path / "api_keys.json"
    path.write_text('{"tasks_max_parallel": 9}', encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_FILE", path)

    migrated = config.load_api_keys()

    assert migrated["tasks_max_parallel"] == 9
    assert config.get_tasks_max_parallel() == 4


def test_future_schema_version_is_never_downgraded(monkeypatch, tmp_path):
    path = tmp_path / "api_keys.json"
    future = {"config_schema_version": 7, "future_setting": "preserve"}
    path.write_text(json.dumps(future), encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_FILE", path)

    assert config.load_api_keys() == future
    assert json.loads(path.read_text(encoding="utf-8")) == future


def test_read_only_legacy_config_uses_safe_read_fallback(monkeypatch, tmp_path):
    path = tmp_path / "api_keys.json"
    legacy = {"assistant_name": "JARVIS"}
    path.write_text(json.dumps(legacy), encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_FILE", path)
    monkeypatch.setattr(
        config,
        "update_json",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            PermissionError("profile is read-only")
        ),
    )

    assert config.load_api_keys() == legacy
    assert config.get_tasks_max_parallel() == config.TASK_MAX_PARALLEL_DEFAULT


def test_first_successful_save_migrates_legacy_config(monkeypatch, tmp_path):
    path = tmp_path / "api_keys.json"
    path.write_text('{"assistant_name": "JARVIS"}', encoding="utf-8")
    monkeypatch.setattr(config, "CONFIG_FILE", path)
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path)

    config.save_country_code("uz")

    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["config_schema_version"] == config.CONFIG_SCHEMA_VERSION
    assert saved["tasks_max_parallel"] == config.TASK_MAX_PARALLEL_DEFAULT
    assert saved["country_code"] == "UZ"
    assert saved["assistant_name"] == "JARVIS"
