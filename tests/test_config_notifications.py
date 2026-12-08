import json

from memory import config_manager as config


def test_successful_config_write_publishes_only_changed_key_names(
    monkeypatch, tmp_path
):
    path = tmp_path / "api_keys.json"
    path.write_text(
        json.dumps({"config_schema_version": 1, "ui_language": "en"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "CONFIG_FILE", path)
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path)
    events = []
    unsubscribe = config.subscribe_config_changes(events.append)
    try:
        config.save_ui_language("ru")
    finally:
        unsubscribe()

    assert len(events) == 1
    assert events[0].changed_keys == frozenset({"ui_language"})
    assert not hasattr(events[0], "values")
    assert json.loads(path.read_text(encoding="utf-8"))["ui_language"] == "ru"


def test_unsubscribed_observer_receives_no_future_changes(monkeypatch, tmp_path):
    path = tmp_path / "api_keys.json"
    path.write_text(
        json.dumps({"config_schema_version": 1, "ui_language": "en"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "CONFIG_FILE", path)
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path)
    events = []
    unsubscribe = config.subscribe_config_changes(events.append)

    config.save_ui_language("ru")
    unsubscribe()
    config.save_ui_language("uz")

    assert len(events) == 1


def test_observer_errors_do_not_abort_persisted_writes(monkeypatch, tmp_path):
    path = tmp_path / "api_keys.json"
    path.write_text(
        json.dumps({"config_schema_version": 1, "ui_language": "en"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "CONFIG_FILE", path)
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path)

    def broken(_event):
        raise RuntimeError("observer failure")

    observed = []
    remove_broken = config.subscribe_config_changes(broken)
    remove_observed = config.subscribe_config_changes(observed.append)
    try:
        config.save_ui_language("ru")
    finally:
        remove_broken()
        remove_observed()

    assert observed[0].changed_keys == frozenset({"ui_language"})
    assert json.loads(path.read_text(encoding="utf-8"))["ui_language"] == "ru"


def test_failed_config_write_does_not_notify_observers(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(
        config,
        "update_json",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("write failed")),
    )
    events = []
    unsubscribe = config.subscribe_config_changes(events.append)
    try:
        try:
            config.save_ui_language("ru")
        except OSError:
            pass
        else:
            raise AssertionError("failed config writes must propagate")
    finally:
        unsubscribe()

    assert events == []
