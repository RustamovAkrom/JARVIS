import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QWidget
import memory.config_manager as config
from core.routines import runtime
from gui.settings.categories.automation import AutomationSettingsPage


class FakeEngine:
    def __init__(self):
        self.rows = [
            {
                "id": "r1",
                "name": "Morning",
                "kind": "say",
                "enabled": True,
                "trigger": {"type": "time"},
                "text": "Good morning",
            }
        ]
        self.quiet = ""

    def quiet_hours(self):
        return self.quiet

    def list(self):
        return [dict(x) for x in self.rows]

    def get(self, rid):
        return next((dict(x) for x in self.rows if x["id"] == rid), None)

    def update(self, rid, **fields):
        row = next(x for x in self.rows if x["id"] == rid)
        row.update(fields)
        return dict(row)

    def remove(self, rid):
        before = len(self.rows)
        self.rows = [x for x in self.rows if x["id"] != rid]
        return len(self.rows) < before

    def set_quiet_hours(self, value):
        self.quiet = value
        return value


def test_presence_settings_apply_and_persist(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "api_keys.json")
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path)
    applied = []
    page = AutomationSettingsPage(presence_changed=applied.append)
    enabled = page.findChild(QWidget, "presence_enabled")
    minutes = page.findChild(QWidget, "presence_away_minutes")
    greet = page.findChild(QWidget, "presence_greet")
    enabled.setChecked(False)
    minutes.setValue(15)
    greet.setChecked(False)
    cfg = config.get_presence_settings()
    assert cfg == {"enabled": False, "away_minutes": 15, "greet": False}
    assert applied[-1] == cfg


def test_routine_settings_list_toggle_remove_and_quiet(monkeypatch):
    app = QApplication.instance() or QApplication([])
    engine = FakeEngine()
    monkeypatch.setattr(runtime, "_engine", engine)
    page = AutomationSettingsPage()
    assert page.routine_list.count() == 1
    page.routine_list.setCurrentRow(0)
    page.toggle_selected()
    assert engine.rows[0]["enabled"] is False
    page.routine_list.setCurrentRow(0)
    page.remove_selected()
    assert engine.rows == []
    page.quiet_hours.setText("22:00-07:00")
    page.save_quiet_hours()
    assert engine.quiet == "22:00-07:00"


def test_integrated_listener_needs_no_companion_executable(monkeypatch):
    app = QApplication.instance() or QApplication([])
    import gui.settings.categories.automation as automation

    monkeypatch.setattr(automation, "listener_status", lambda: None)
    monkeypatch.setattr(automation, "autostart_enabled", lambda: False)
    page = AutomationSettingsPage()
    assert page.clap_enabled.isEnabled()
    assert not hasattr(page, "clap_download")
    assert not page.clap_enabled.isChecked()
    assert not page.clap_autostart.isChecked()


def test_listener_toggle_uses_shared_cli_lifecycle(monkeypatch):
    app = QApplication.instance() or QApplication([])
    import gui.settings.categories.automation as automation

    calls = []
    monkeypatch.setattr(
        automation,
        "start_listener",
        lambda: (calls.append("start") or (True, "Starting.")),
    )
    monkeypatch.setattr(
        automation,
        "stop_listener",
        lambda: (calls.append("stop") or (True, "Stopping.")),
    )
    monkeypatch.setattr(automation, "listener_status", lambda: None)
    monkeypatch.setattr(automation, "autostart_enabled", lambda: False)
    page = AutomationSettingsPage()
    page._toggle_clap_listener(True)
    assert calls == ["start"]
    assert page.clap_status.text() == "Starting."
    page._toggle_clap_listener(False)
    assert calls == ["start", "stop"]
    assert page.clap_status.text() == "Stopping."


def test_autostart_is_independent_of_current_listener_state(monkeypatch):
    app = QApplication.instance() or QApplication([])
    import gui.settings.categories.automation as automation

    configured = []
    monkeypatch.setattr(
        automation,
        "set_autostart_enabled",
        lambda enabled: (configured.append(enabled) or enabled),
    )
    monkeypatch.setattr(automation, "listener_status", lambda: None)
    monkeypatch.setattr(
        automation, "autostart_enabled", lambda: bool(configured and configured[-1])
    )
    page = AutomationSettingsPage()
    page._toggle_clap_autostart(True)
    assert configured == [True]
    assert page.clap_autostart.isChecked()
    page._toggle_clap_autostart(False)
    assert configured == [True, False]
    assert not page.clap_autostart.isChecked()
