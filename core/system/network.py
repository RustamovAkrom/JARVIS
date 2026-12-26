"""Turning Wi-Fi on and off."""

import sys

from core.system.process import command

# Stop: without it PowerShell reports success after an error.
_WINDOWS = (
    "$ErrorActionPreference = 'Stop';"
    "$adapter = Get-NetAdapter | Where-Object {$_.PhysicalMediaType -eq 'Native 802.11'}"
    " | Select-Object -First 1;"
    "if (-not $adapter) { throw 'No Wi-Fi adapter was found' }"
    "if ($adapter.Status -eq 'Up') { Disable-NetAdapter -Name $adapter.Name -Confirm:$false }"
    "else { Enable-NetAdapter -Name $adapter.Name -Confirm:$false }"
)


def toggle_wifi() -> None:
    """Switch Wi-Fi to the other state. Raises when the system refuses."""
    if sys.platform == "win32":
        command(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", _WINDOWS], 20
        )
    elif sys.platform == "darwin":
        name = _mac_interface()
        now = command(["networksetup", "-getairportpower", name])
        command(
            ["networksetup", "-setairportpower", name, "off" if "On" in now else "on"]
        )
    else:
        now = command(["nmcli", "radio", "wifi"])
        command(["nmcli", "radio", "wifi", "off" if "enabled" in now else "on"])


def _mac_interface() -> str:
    try:
        lines = command(["networksetup", "-listallhardwareports"]).splitlines()
    except RuntimeError:
        return "en0"
    for i, line in enumerate(lines):
        if "Wi-Fi" in line or "AirPort" in line:
            for near in lines[i : i + 4]:
                if near.startswith("Device:"):
                    return near.split(":", 1)[1].strip()
    return "en0"
