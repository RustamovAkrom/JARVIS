"""Only `core/system/` may ask which system is running.

The older checks are counted below. A number may go down, never up: put a new
question into `core/system/` instead.
"""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLDERS = (
    "actions",
    "cli",
    "core",
    "dashboard",
    "gui",
    "jarvis_core",
    "memory",
    "plugins",
    "providers",
)

KNOWN = {
    "actions/browser_control.py": 1,
    "actions/computer_control.py": 2,
    "actions/computer_settings.py": 1,
    "actions/desktop.py": 1,
    "actions/dev_agent.py": 2,
    "actions/file_controller.py": 1,
    "actions/open_app.py": 1,
    "actions/reminder.py": 3,
    "actions/system_monitor.py": 1,
    "actions/window_control.py": 1,
    "cli/app.py": 2,
    "cli/command_install.py": 1,
    "cli/commands/clap.py": 2,
    "cli/commands/clap_listener.py": 10,
    "cli/commands/doctor.py": 2,
    "core/appidentity.py": 1,
    "core/audio_devices.py": 3,
    "core/cameras.py": 7,
    "core/cloud.py": 3,
    "core/hotkey.py": 1,
    "core/installed_apps.py": 1,
    "core/instance_lock.py": 2,
    "core/llm_client.py": 1,
    "core/openpages.py": 2,
    "core/os_privileges.py": 1,
    "core/oskey.py": 1,
    "core/plugin_isolation.py": 1,
    "core/presence.py": 1,
    "core/region.py": 2,
    "core/runtime_paths.py": 2,
    "core/screenact.py": 1,
    "core/screenview.py": 1,
    "core/secretstore.py": 3,
    "core/single_instance.py": 2,
    "core/startup_compat.py": 1,
    "core/user_data.py": 1,
    "core/user_dirs.py": 3,
    "dashboard/server.py": 4,
    "gui/app/main_window.py": 20,
    "gui/panels/system_monitor/metrics.py": 1,
    "gui/panels/tasks.py": 6,
    "gui/settings/settings_center.py": 1,
    "gui/themes/typography.py": 1,
    "main.py": 1,
    "memory/config_manager.py": 2,
    "plugins/_disk_map_core.py": 6,
    "plugins/_electricity_cost_panel.py": 1,
    "plugins/_live_panels_core.py": 2,
    "plugins/_network_radar_core.py": 1,
    "plugins/_screen_loop.py": 2,
    "plugins/_whatsapp_core.py": 1,
    "plugins/_wireshark_engine.py": 4,
    "plugins/calorie_counter.py": 1,
    "plugins/ergonomic_guard.py": 1,
    "plugins/face_activation.py": 2,
    "plugins/game_updater.py": 2,
    "plugins/notification_reader.py": 1,
    "plugins/obsidian_vault.py": 2,
    "plugins/pc_electricity_cost.py": 1,
    "plugins/pushup_counter.py": 1,
    "providers/tts_piper.py": 1,
    "providers/tts_system.py": 1,
    "setup.py": 1,
}


def _asks(node: ast.AST) -> bool:
    if not (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)):
        return False
    module = node.value.id.strip("_")
    return (module, node.attr) in {("sys", "platform"), ("os", "name")} or (
        module.startswith("platform") and node.attr == "system"
    )


def _count() -> dict[str, int]:
    files = [p for f in FOLDERS for p in (ROOT / f).rglob("*.py")]
    found = {}
    for path in [*files, *ROOT.glob("*.py")]:
        name = path.relative_to(ROOT).as_posix()
        if name.startswith("core/system/"):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        number = sum(_asks(node) for node in ast.walk(tree))
        if number:
            found[name] = number
    return found


def test_no_new_system_checks():
    found = _count()
    more = {n: c for n, c in found.items() if c > KNOWN.get(n, 0)}
    assert not more, f"ask core.system instead: {more}"
    fewer = {n: c for n, c in KNOWN.items() if c > found.get(n, 0)}
    assert not fewer, f"good; now lower the numbers for: {fewer}"


def test_the_counter_sees_every_form():
    code = "sys.platform; _platform.system(); os.name; platform.release(); x.name"
    assert sum(_asks(node) for node in ast.walk(ast.parse(code))) == 3
