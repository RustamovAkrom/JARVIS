"""Power, Wi-Fi and processes. Nothing here touches the real computer."""

import ctypes
import subprocess
import sys
import time
from types import SimpleNamespace

import psutil
import pytest

from actions import computer_settings
from core.system import network, power, process


@pytest.fixture
def ran(monkeypatch):
    """Record commands instead of running them; `answers` maps a program to a result."""
    calls, answers = [], {}

    def run(args, **_):
        calls.append(args)
        answer = answers.get(args[0], "")
        if isinstance(answer, Exception):
            raise answer
        code, text = answer if isinstance(answer, tuple) else (0, answer)
        return SimpleNamespace(
            returncode=code, stdout=text, stderr=text if code else ""
        )

    monkeypatch.setattr(process.subprocess, "run", run)
    return SimpleNamespace(calls=calls, answers=answers)


@pytest.mark.parametrize(
    ("system", "restart", "off"),
    [
        ("win32", ["shutdown", "/r", "/t", "10"], ["shutdown", "/s", "/t", "10"]),
        ("linux", ["systemctl", "reboot"], ["systemctl", "poweroff"]),
        (
            "darwin",
            ["osascript", "-e", 'tell application "System Events" to restart'],
            ["osascript", "-e", 'tell application "System Events" to shut down'],
        ),
    ],
)
def test_restart_and_shutdown(monkeypatch, ran, system, restart, off):
    monkeypatch.setattr(sys, "platform", system)
    power.restart()
    power.shut_down()
    assert ran.calls == [restart, off]


@pytest.mark.parametrize("system", ["win32", "darwin", "linux"])
@pytest.mark.parametrize(
    "action", [power.restart, power.shut_down, network.toggle_wifi]
)
def test_a_refusal_is_never_reported_as_done(monkeypatch, ran, system, action):
    monkeypatch.setattr(sys, "platform", system)
    for program in ("shutdown", "systemctl", "osascript", "powershell", "nmcli"):
        ran.answers[program] = (1, "Access is denied.")
    ran.answers["networksetup"] = (1, "Access is denied.")
    with pytest.raises(RuntimeError, match="Access is denied"):
        action()


@pytest.mark.parametrize(
    ("error", "words"),
    [
        (FileNotFoundError(), "not installed"),
        (subprocess.TimeoutExpired("x", 1), "did not answer"),
    ],
)
def test_a_missing_or_silent_program_is_named(ran, error, words):
    ran.answers["nmcli"] = error
    with pytest.raises(RuntimeError, match=f"nmcli {words}|nmcli is {words}"):
        process.command(["nmcli"])


def test_windows_lock_asks_windows_itself(monkeypatch):
    answers = [1, 0]
    fake = SimpleNamespace(
        user32=SimpleNamespace(LockWorkStation=lambda: answers.pop(0))
    )
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "windll", fake, raising=False)
    power.lock_screen()
    with pytest.raises(RuntimeError):
        power.lock_screen()


def test_linux_lock_tries_the_next_program(monkeypatch, ran):
    monkeypatch.setattr(sys, "platform", "linux")
    ran.answers["gnome-screensaver-command"] = FileNotFoundError()
    ran.answers["xdg-screensaver"] = (1, "no screensaver")
    power.lock_screen()
    assert ran.calls[-1] == ["loginctl", "lock-session"]
    ran.answers["loginctl"] = (1, "no session")
    with pytest.raises(RuntimeError, match="no session"):
        power.lock_screen()


@pytest.mark.parametrize(("now", "then"), [("enabled", "off"), ("disabled", "on")])
def test_linux_wifi_changes_state(monkeypatch, ran, now, then):
    monkeypatch.setattr(sys, "platform", "linux")
    ran.answers["nmcli"] = now
    network.toggle_wifi()
    assert ran.calls[-1] == ["nmcli", "radio", "wifi", then]


def test_mac_wifi_uses_the_interface_the_system_names(monkeypatch, ran):
    monkeypatch.setattr(sys, "platform", "darwin")
    ran.answers["networksetup"] = "Hardware Port: Wi-Fi\nDevice: en7\nPower: On"
    network.toggle_wifi()
    assert ran.calls[-1] == ["networksetup", "-setairportpower", "en7", "off"]


def test_the_tool_uses_the_adapters():
    actions = computer_settings.ACTION_MAP
    assert actions["shutdown"] is power.shut_down
    assert actions["restart"] is power.restart
    assert actions["lock_screen"] is power.lock_screen
    assert actions["toggle_wifi"] is network.toggle_wifi
    assert {"restart", "shutdown", "toggle_wifi"} <= set(
        computer_settings._IRREVERSIBLE
    )


def test_kill_tree_stops_a_program_and_its_child():
    code = (
        "import subprocess, sys, time;"
        "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']);"
        "print(p.pid, flush=True); time.sleep(60)"
    )
    parent = subprocess.Popen(
        [sys.executable, "-c", code], stdout=subprocess.PIPE, start_new_session=True
    )
    child = int(parent.stdout.readline())
    process.kill_tree(parent.pid, group=True)
    parent.wait(timeout=10)
    parent.stdout.close()
    end = time.monotonic() + 10
    while psutil.pid_exists(child) and time.monotonic() < end:
        if psutil.Process(child).status() == psutil.STATUS_ZOMBIE:
            break
        time.sleep(0.05)
    else:
        assert not psutil.pid_exists(child)
