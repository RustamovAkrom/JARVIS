import json
from pathlib import Path

from cli import app as cli_app
from plugins import obsidian_vault, shop_assistant


def test_cli_config_output_contains_only_public_settings(monkeypatch, capsys):
    from memory import config_manager

    settings = {
        "claps": 2,
        "password": "config-password",
        "nested": [{"apiKey": "nested-api-key", "theme": "dark"}],
    }
    monkeypatch.setattr(config_manager, "get_clap_listener", lambda: settings)
    monkeypatch.setattr(cli_app, "_attach_parent_console", lambda: None)
    monkeypatch.setattr("core.runtime_paths.initialize_user_data", lambda: None)

    assert cli_app.dispatch(["clap", "config", "show"]) == 0
    output = capsys.readouterr().out
    assert "config-password" not in output
    assert "nested-api-key" not in output
    assert '"claps": 2' in output
    assert '"theme": "dark"' not in output
    assert '"password"' not in output
    assert '"nested"' not in output
    assert settings["password"] == "config-password"


def test_obsidian_create_and_append_redact_markdown_and_undo(monkeypatch, tmp_path):
    undo_callbacks = []
    monkeypatch.setattr(
        obsidian_vault, "push_undo", lambda _label, fn, **_kw: undo_callbacks.append(fn)
    )
    monkeypatch.setattr(obsidian_vault, "get_assistant_name", lambda: "JARVIS")
    vault = tmp_path / "vault"
    vault.mkdir()
    note = "# Existing\nordinary note\npassword: old-secret\n"
    path = vault / "Existing.md"
    path.write_text(note, encoding="utf-8")

    result = obsidian_vault._do_append(
        vault, "Existing", "Please keep password: dont-save-this-password", None
    )
    written = path.read_text(encoding="utf-8")
    assert "old-secret" not in written
    assert "dont-save-this-password" not in written
    assert "ordinary note" in written
    assert "password: [REDACTED]" in written
    assert len(undo_callbacks) == 1
    undo_callbacks.pop()()
    restored = path.read_text(encoding="utf-8")
    assert "ordinary note" in restored
    assert "old-secret" not in restored
    assert "password: [REDACTED]" in restored
    assert "dont-save-this-password" not in restored
    assert "Added it" in result

    result = obsidian_vault._do_create(
        vault, "New", "Notes stay readable.\napi_key: create-secret", None
    )
    created = (vault / "New.md").read_text(encoding="utf-8")
    assert "create-secret" not in created
    assert "Notes stay readable." in created
    assert "Created" in result


def test_shop_state_file_redacts_nested_secrets_and_preserves_shopping_data(
    monkeypatch, tmp_path
):
    state_file = tmp_path / "shop" / "state.json"
    monkeypatch.setattr(shop_assistant, "STATE_FILE", state_file)
    state = {
        "query": "blue mug",
        "currency": "USD",
        "items": [
            {
                "name": "Blue mug",
                "price": 12.5,
                "auth": {"bearerToken": "shopping-secret"},
            }
        ],
    }

    shop_assistant._save_state(state)

    saved = state_file.read_text(encoding="utf-8")
    assert "shopping-secret" not in saved
    assert "blue mug" in saved
    assert '"price": 12.5' in saved
    assert '"currency": "USD"' in saved
    assert state["items"][0]["auth"]["bearerToken"] == "shopping-secret"


def test_shop_state_write_error_does_not_echo_sensitive_exception(
    monkeypatch, tmp_path, capsys
):
    monkeypatch.setattr(shop_assistant, "STATE_FILE", tmp_path / "state.json")

    def fail_write(**_kwargs):
        raise OSError("failed with password=write-secret")

    monkeypatch.setattr("tempfile.NamedTemporaryFile", fail_write)
    shop_assistant._save_state({"password": "state-secret"})

    output = capsys.readouterr().out
    assert "write-secret" not in output
    assert "state-secret" not in output
    assert "unable to write" in output
