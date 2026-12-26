"""One entry that starts JARVIS with the computer. Never the real one."""

import sys

import pytest

from core.system import autostart


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(autostart.Path, "home", lambda: tmp_path)
    return tmp_path


@pytest.mark.parametrize("system", ["linux", "darwin"])
def test_the_file_is_written_once_and_removed(home, monkeypatch, system):
    monkeypatch.setattr(autostart.sys, "platform", system)
    assert autostart.entry() == ""
    command = ["/opt/My Apps/jarvis & co", "main.py"]
    autostart.turn_on(["/old/python"])
    autostart.turn_on(command, "Friday")
    assert autostart.entry() == autostart.written(command, "Friday")
    assert "/old/python" not in autostart.entry()
    assert len([one for one in home.rglob("*") if one.is_file()]) == 1
    autostart.turn_off()
    autostart.turn_off()
    assert autostart.entry() == ""


def test_the_property_list_is_valid(home, monkeypatch):
    import plistlib

    monkeypatch.setattr(autostart.sys, "platform", "darwin")
    command = ["/opt/a & b/<jarvis>"]
    made = plistlib.loads(autostart.written(command).encode())
    assert made["ProgramArguments"] == command and made["RunAtLoad"] is True


@pytest.mark.skipif(sys.platform != "win32", reason="the registry of Windows")
def test_the_registry_entry_has_its_path_in_quotes(monkeypatch):
    import winreg

    key = r"Software\JARVIS tests autostart"
    monkeypatch.setattr(autostart, "_KEY", key)
    try:
        autostart.turn_on([r"C:\Program Files\jarvis.exe"])
        assert autostart.entry() == r'"C:\Program Files\jarvis.exe"'
        autostart.turn_off()
        autostart.turn_off()
        assert autostart.entry() == ""
    finally:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
