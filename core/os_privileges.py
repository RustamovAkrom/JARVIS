"""Does this process hold the operating-system right an action needs?

Asked after a person approves and before the action runs. JARVIS never raises
its own rights here: without them the action is refused and the user is told.
"""

from __future__ import annotations

import sys

ADMIN, SHUTDOWN = "admin", "shutdown"


def missing(privilege: str) -> str:
    """Why the action cannot run, or "" when nothing is known to be missing."""
    if not privilege:
        return ""
    if privilege not in (ADMIN, SHUTDOWN):
        return f"Unknown operating-system privilege '{privilege}'."
    if sys.platform != "win32":
        return ""  # polkit, sudo or the system itself decides when it runs
    try:
        held = _is_admin() if privilege == ADMIN else _may_shut_down()
    except Exception as exc:
        return f"Windows did not report this account's rights ({type(exc).__name__})."
    if held:
        return ""
    if privilege == ADMIN:
        return (
            "Windows requires administrator rights for this, and JARVIS is not "
            "running as administrator."
        )
    return "This Windows account is not allowed to shut down the computer."


def _is_admin() -> bool:
    import ctypes

    return bool(ctypes.windll.shell32.IsUserAnAdmin())


def _may_shut_down() -> bool:
    import win32api
    import win32con
    import win32security

    token = win32security.OpenProcessToken(
        win32api.GetCurrentProcess(), win32con.TOKEN_QUERY
    )
    wanted = win32security.LookupPrivilegeValue(None, "SeShutdownPrivilege")
    held = win32security.GetTokenInformation(token, win32security.TokenPrivileges)
    return any(luid == wanted for luid, _attributes in held)
