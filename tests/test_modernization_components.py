from core.plugin_isolation import PluginProcessPolicy, run_plugin_in_process
from core.plugin_loader import discover_plugins


def test_user_plugin_discovery_does_not_execute_plugin_code(monkeypatch, tmp_path):
    import core.plugin_loader as loader

    marker = tmp_path / "imported"
    plugin_dir = tmp_path / "user-plugins"
    plugin_dir.mkdir()
    (plugin_dir / "safe_plugin.py").write_text(
        "from pathlib import Path\n"
        f"Path({str(marker)!r}).write_text('executed', encoding='utf-8')\n"
        "PLUGIN={'name':'safe_plugin','description':'isolated'}\n"
        "def run(parameters):\n"
        "    return parameters['message']\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(loader, "get_plugin_enabled", lambda _name: True)

    registry = discover_plugins(
        plugins_dir=tmp_path / "bundled",
        user_plugins_dir=plugin_dir,
        core_tool_names=set(),
        logger=lambda _message: None,
    )
    assert not marker.exists()
    assert registry.list_for_ui()[0]["isolated"] is True
    assert registry.run("safe_plugin", {"message": "worker result"}) == "worker result"
    assert marker.read_text(encoding="utf-8") == "executed"


def test_shared_plugin_directory_keeps_bundled_plugins_in_process(monkeypatch, tmp_path):
    import core.plugin_loader as loader

    plugin_dir = tmp_path / "plugins"
    plugin_dir.mkdir()
    (plugin_dir / "hud_plugin.py").write_text(
        "_NAME = 'hud_plugin'\n"
        "PLUGIN={'name':_NAME,'description':'needs the host UI'}\n"
        "def run(parameters, player=None):\n"
        "    return 'host player available' if player is not None else 'missing player'\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(loader, "get_plugin_enabled", lambda _name: True)

    registry = discover_plugins(
        plugins_dir=plugin_dir,
        user_plugins_dir=plugin_dir,
        core_tool_names=set(),
        logger=lambda _message: None,
    )

    assert registry.list_for_ui()[0]["isolated"] is False
    assert registry.run("hud_plugin", {}, player=object()) == "host player available"


def test_user_plugin_dynamic_metadata_fails_closed(tmp_path):
    plugin_dir = tmp_path / "user-plugins"
    plugin_dir.mkdir()
    (plugin_dir / "dynamic_plugin.py").write_text(
        "PLUGIN = build_metadata()\n"
        "def run(parameters): return 'must not run'\n",
        encoding="utf-8",
    )
    registry = discover_plugins(
        plugins_dir=tmp_path / "bundled",
        user_plugins_dir=plugin_dir,
        core_tool_names=set(),
        logger=lambda _message: None,
    )
    row = registry.list_for_ui()[0]
    assert row["valid"] is False
    assert "static literal metadata" in row["error"]


def test_isolated_plugin_crash_and_timeout(tmp_path):
    crash = tmp_path / "crash_plugin.py"
    crash.write_text(
        "PLUGIN={'name':'crash','description':'crash'}\n"
        "def run(parameters):\n"
        "    raise RuntimeError('boom')\n",
        encoding="utf-8",
    )
    result = run_plugin_in_process(
        str(crash),
        "crash",
        {},
        PluginProcessPolicy(timeout_seconds=3),
    )
    assert "boom" in result

    slow = tmp_path / "slow_plugin.py"
    slow.write_text(
        "import time\n"
        "def run(parameters):\n"
        "    time.sleep(5)\n"
        "    return 'late'\n",
        encoding="utf-8",
    )
    result = run_plugin_in_process(
        str(slow),
        "slow",
        {},
        PluginProcessPolicy(timeout_seconds=0.5),
    )
    assert "execution timeout" in result
