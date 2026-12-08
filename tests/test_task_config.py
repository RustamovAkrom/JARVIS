from memory import config_manager as config


def test_task_parallel_default_and_bounds(monkeypatch):
    monkeypatch.setattr(config, "load_api_keys", lambda: {})
    assert config.get_tasks_max_parallel() == 2

    for raw, expected in (
        (0, 1),
        (-3, 1),
        (9, 4),
        (True, 2),
        (2.5, 2),
        ("3", 3),
        ("bad", 2),
    ):
        monkeypatch.setattr(
            config, "load_api_keys", lambda raw=raw: {"tasks_max_parallel": raw}
        )
        assert config.get_tasks_max_parallel() == expected


def test_save_task_parallel_validates_and_patches(monkeypatch):
    captured = {}
    monkeypatch.setattr(config, "_patch_config", lambda **values: captured.update(values))

    assert config.save_tasks_max_parallel(3) == 3
    assert captured == {"tasks_max_parallel": 3}

    for invalid in (0, 5, True, "3", 2.5, "many"):
        try:
            config.save_tasks_max_parallel(invalid)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Expected invalid worker limit to be rejected: {invalid!r}")
