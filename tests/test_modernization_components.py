import json
import multiprocessing
import sys
import types
from pathlib import Path
import threading
import time

import pytest

from core.plugin_isolation import (
    PluginProcessPolicy,
    _active_workers,
    _workers_lock,
    _validate_plugin_path,
    _decode_worker_response,
    run_plugin_in_process,
    shutdown_plugin_workers,
)
from core.plugin_loader import discover_plugins
from tests.through_gateway import run_tool


def test_user_plugin_discovery_does_not_execute_plugin_code(monkeypatch, tmp_path):
    import core.plugin_loader as loader

    marker = tmp_path / "imported"
    plugin_dir = tmp_path / "user-plugins"
    plugin_dir.mkdir()
    (plugin_dir / "safe_plugin.py").write_text(
        "from pathlib import Path\n"
        f"Path({str(marker)!r}).write_text('executed', encoding='utf-8')\n"
        "PLUGIN={'name':'safe_plugin','description':'isolated'}\n"
        "PLUGIN_SETTINGS={'namespace':'safe_plugin','title':'Safe plugin','fields':[]}\n"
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
    assert registry.settings_schemas()[0]["namespace"] == "safe_plugin"
    assert run_tool(
        "safe_plugin",
        lambda args: registry.run("safe_plugin", args),
        {"message": "worker result"},
    ) == ("worker result")
    assert marker.read_text(encoding="utf-8") == "executed"


def test_user_plugin_symlink_outside_plugin_directory_is_rejected(
    monkeypatch, tmp_path
):
    plugin_dir = tmp_path / "user-plugins"
    plugin_dir.mkdir()
    outside = tmp_path / "outside_plugin.py"
    marker = tmp_path / "outside-imported"
    outside.write_text(
        "from pathlib import Path\n"
        f"Path({str(marker)!r}).write_text('executed', encoding='utf-8')\n"
        "PLUGIN={'name':'outside_plugin','description':'outside'}\n"
        "def run(parameters): return 'must not run'\n",
        encoding="utf-8",
    )
    link = plugin_dir / "outside_plugin.py"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        link.write_text(outside.read_text(encoding="utf-8"), encoding="utf-8")
        original_is_symlink = Path.is_symlink
        monkeypatch.setattr(
            Path,
            "is_symlink",
            lambda path: original_is_symlink(path) or path == link,
        )

    registry = discover_plugins(
        plugins_dir=tmp_path / "bundled",
        user_plugins_dir=plugin_dir,
        core_tool_names=set(),
        logger=lambda _message: None,
    )

    row = registry.list_for_ui()[0]
    assert row["valid"] is False
    assert "symlink" in row["error"].lower()
    assert not marker.exists()


def test_user_plugin_canonical_path_must_stay_inside_its_root(tmp_path):
    plugin_dir = tmp_path / "user-plugins"
    plugin_dir.mkdir()
    outside = tmp_path / "outside_plugin.py"
    outside.write_text("def run(parameters): return 'outside'\n", encoding="utf-8")

    with pytest.raises(ValueError, match="outside its allowed directory"):
        _validate_plugin_path(str(outside), str(plugin_dir))


def test_user_plugin_directory_is_not_added_to_host_import_path(monkeypatch, tmp_path):
    plugin_dir = tmp_path / "user-plugins"
    plugin_dir.mkdir()
    (plugin_dir / "safe_plugin.py").write_text(
        "PLUGIN={'name':'safe_plugin','description':'isolated'}\n"
        "def run(parameters): return 'safe'\n",
        encoding="utf-8",
    )
    host_plugins = types.ModuleType("plugins")
    host_plugins.__path__ = []
    monkeypatch.setitem(sys.modules, "plugins", host_plugins)

    discover_plugins(
        plugins_dir=tmp_path / "bundled",
        user_plugins_dir=plugin_dir,
        core_tool_names=set(),
        logger=lambda _message: None,
    )

    assert str(plugin_dir) not in host_plugins.__path__


def test_shared_plugin_directory_keeps_bundled_plugins_in_process(
    monkeypatch, tmp_path
):
    import core.plugin_loader as loader

    plugin_dir = tmp_path / "plugins"
    plugin_dir.mkdir()
    (plugin_dir / "hud_plugin.py").write_text(
        "def build_metadata():\n"
        "    return {'name':'hud_plugin','description':'needs the host UI'}\n"
        "PLUGIN=build_metadata()\n"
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
    assert run_tool(
        "hud_plugin", lambda args: registry.run("hud_plugin", args, player=object())
    ) == ("host player available")


def test_user_plugin_dynamic_metadata_fails_closed(tmp_path):
    plugin_dir = tmp_path / "user-plugins"
    plugin_dir.mkdir()
    (plugin_dir / "dynamic_plugin.py").write_text(
        "PLUGIN = build_metadata()\ndef run(parameters): return 'must not run'\n",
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
    failure = json.loads(result)
    assert failure["status"] == "error"
    assert "boom" in failure["reason"]

    slow = tmp_path / "slow_plugin.py"
    slow.write_text(
        "import time\ndef run(parameters):\n    time.sleep(5)\n    return 'late'\n",
        encoding="utf-8",
    )
    existing_children = {child.pid for child in multiprocessing.active_children()}
    result = run_plugin_in_process(
        str(slow),
        "slow",
        {},
        PluginProcessPolicy(timeout_seconds=0.5),
    )
    failure = json.loads(result)
    assert failure["status"] == "error"
    assert "execution timeout" in failure["reason"]
    assert {
        child.pid for child in multiprocessing.active_children()
    } == existing_children


def test_worker_response_is_bounded_and_large_result_does_not_deadlock(tmp_path):
    large = tmp_path / "large_plugin.py"
    large.write_text(
        "PLUGIN={'name':'large','description':'large result'}\n"
        "def run(parameters): return 'x' * 250000\n",
        encoding="utf-8",
    )

    result = run_plugin_in_process(
        str(large), "large", {}, PluginProcessPolicy(timeout_seconds=5)
    )

    assert len(result.encode("utf-8")) == 100_000
    assert result.endswith("[plugin result truncated]")


def test_worker_malformed_response_is_reported_as_structured_error():
    invalid_json = json.loads(_decode_worker_response(b"{not-json", "malformed"))
    missing_message = json.loads(
        _decode_worker_response(b'{"status":"ok"}', "malformed")
    )

    assert invalid_json["status"] == "error"
    assert invalid_json["plugin"] == "malformed"
    assert "invalid worker response" in invalid_json["reason"]
    assert missing_message["status"] == "error"
    assert missing_message["reason"] == "malformed worker response"


def test_worker_rejects_oversized_requests_before_starting(tmp_path):
    plugin = tmp_path / "request_plugin.py"
    plugin.write_text(
        "PLUGIN={'name':'request','description':'request'}\n"
        "def run(parameters): return 'unexpected'\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="request exceeds"):
        run_plugin_in_process(str(plugin), "request", {"data": "x" * 1_000_001})


def test_worker_crash_returns_structured_error_and_reaps_process(tmp_path):
    crashed = tmp_path / "hard_crash_plugin.py"
    crashed.write_text(
        "import os\n"
        "PLUGIN={'name':'hard_crash','description':'hard crash'}\n"
        "def run(parameters): os._exit(23)\n",
        encoding="utf-8",
    )
    existing_children = {child.pid for child in multiprocessing.active_children()}

    result = run_plugin_in_process(
        str(crashed), "hard_crash", {}, PluginProcessPolicy(timeout_seconds=5)
    )

    failure = json.loads(result)
    assert failure["status"] == "error"
    assert "exit code 23" in failure["reason"]
    assert {
        child.pid for child in multiprocessing.active_children()
    } == existing_children


def test_repeated_plugin_runs_do_not_leave_active_workers(tmp_path):
    plugin = tmp_path / "repeat_plugin.py"
    plugin.write_text(
        "PLUGIN={'name':'repeat','description':'repeat'}\n"
        "def run(parameters): return 'ok'\n",
        encoding="utf-8",
    )
    existing_children = {child.pid for child in multiprocessing.active_children()}

    for _ in range(3):
        assert (
            run_plugin_in_process(
                str(plugin), "repeat", {}, PluginProcessPolicy(timeout_seconds=5)
            )
            == "ok"
        )

    assert {
        child.pid for child in multiprocessing.active_children()
    } == existing_children


def test_shutdown_waits_for_a_worker_that_another_thread_reaps(monkeypatch):
    class Reaped:
        """join() returns at once, but the end is seen only a little later."""

        looks = 0

        def is_alive(self):
            self.looks += 1
            return self.looks < 8

        def join(self, timeout=None):
            pass

        terminate = kill = join

    monkeypatch.setattr("core.plugin_isolation._active_workers", {Reaped()})
    assert shutdown_plugin_workers(timeout=2)


def test_shutdown_terminates_an_active_plugin_worker(tmp_path):
    plugin = tmp_path / "shutdown_plugin.py"
    plugin.write_text(
        "import time\n"
        "PLUGIN={'name':'shutdown','description':'shutdown'}\n"
        "def run(parameters):\n"
        "    time.sleep(20)\n"
        "    return 'late'\n",
        encoding="utf-8",
    )
    results = []
    runner = threading.Thread(
        target=lambda: results.append(
            run_plugin_in_process(
                str(plugin), "shutdown", {}, PluginProcessPolicy(timeout_seconds=30)
            )
        )
    )
    runner.start()
    # Long: a busy machine of the CI needed more than 5 seconds for it.
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        with _workers_lock:
            if _active_workers:
                break
        time.sleep(0.02)
    else:
        pytest.fail("plugin worker did not start")

    assert shutdown_plugin_workers(timeout=2)
    runner.join(timeout=3)

    assert not runner.is_alive()
    assert json.loads(results[0])["status"] == "error"
