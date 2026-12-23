"""Central policy for computer-action aliases and capability requirements.

Keep action normalization and permissions in one place so the application
dispatcher and the action implementation cannot drift apart.
"""

from __future__ import annotations

import re


def _normalise_application_name(value: str) -> str:
    name = str(value or "").strip().casefold()
    name = re.sub(r"\.exe$", "", name)
    return re.sub(r"[^a-z0-9]+", "", name)


def application_rule_decision(
    application: str | None,
    settings: dict | None,
) -> tuple[bool, str]:
    """Apply an allowlist/blocklist; unknown targets fail closed."""
    settings = settings if isinstance(settings, dict) else {}
    if not settings.get("application_rules_enabled", False):
        return True, ""
    target = _normalise_application_name(application or "")
    if not target:
        return False, "Cannot identify the target application; the action is blocked."
    raw = settings.get("applications", [])
    if isinstance(raw, str):
        raw = re.split(r"[,;\n]", raw)
    if not isinstance(raw, (list, tuple, set)):
        raw = []
    rules = {_normalise_application_name(item) for item in raw}
    rules.discard("")
    matched = any(
        target == rule or target.endswith(rule) or rule.endswith(target)
        for rule in rules
    )
    mode = str(settings.get("application_rule_mode", "blocklist")).lower()
    if mode == "allowlist" and not matched:
        return False, f"'{application}' is not in the allowed applications list."
    if mode != "allowlist" and matched:
        return False, f"'{application}' is blocked by the application rules."
    return True, ""


QUESTION_WAITING = "A confirmation is waiting on screen for the user's answer."


def computer_use_refusal(*capabilities: str) -> str:
    """Why the computer may not be driven right now; "" when it may.

    Asked immediately before each action of a task that runs by itself, so
    turning a permission off, leaving Agent mode or the end of Full Access
    stops the task at its next step. Unreadable settings refuse.
    """
    try:
        from core.confirm import pending_title
        from memory.config_manager import (
            get_computer_access_settings,
            get_computer_permissions,
        )

        if pending_title():
            # Otherwise JARVIS could press the button a person has to press.
            return QUESTION_WAITING
        if get_computer_access_settings()["mode"] != "agent":
            return "Computer actions are paused in Chat mode."
        grants = get_computer_permissions()
    except Exception:
        return "The permission settings could not be read."
    missing = [item for item in capabilities if not grants.get(item, False)]
    if missing:
        return f"Turned off in Computer Permissions: {', '.join(missing)}."
    return ""


def application_refusal(application=None) -> str:
    """Why the application rules forbid acting on this program; "" if they do
    not. A callable is only asked for the name when rules are switched on."""
    try:
        from memory.config_manager import get_computer_safety_settings

        settings = get_computer_safety_settings()
        if not settings.get("application_rules_enabled", False):
            return ""
        name = application() if callable(application) else application
        allowed, reason = application_rule_decision(name, settings)
        return "" if allowed else reason
    except Exception:
        return "The application rules could not be read."


COMPUTER_CONTROL_ALIASES = {
    "quit_app": "close_app",
    "center_screen": "center",
    "screen_center": "center",
    "close_application": "close_app",
}

COMPUTER_CONTROL_PERMISSIONS: dict[str, tuple[str, ...]] = {
    "screenshot": ("observe_screen",),
    "screen_find": ("find_elements",),
    "focus_window": ("find_elements",),
    "move": ("move_mouse",),
    "center": ("move_mouse",),
    "scroll": ("move_mouse",),
    "drag": ("move_mouse", "click"),
    "click": ("click",),
    "left_click": ("click",),
    "double_click": ("click",),
    "right_click": ("click",),
    "screen_click": ("find_elements", "click"),
    "close_app": ("click",),
    "copy": ("clipboard",),
    "type": ("type",),
    "smart_type": ("type",),
    "paste": ("type", "clipboard"),
    "hotkey": ("type",),
    "press": ("type",),
    "clear_field": ("type",),
}

# Legacy computer_settings actions are retained for compatibility. Every
# keyboard-driven reload spelling must require the same explicit capability.
COMPUTER_SETTINGS_PERMISSIONS: dict[str, str | tuple[str, ...]] = {
    "type_text": ("type", "clipboard"),
    "write_on_screen": ("type", "clipboard"),
    "type": "type",
    "write": "type",
    "press_key": "type",
    "enter": "type",
    "escape": "type",
    "volume_up": "type",
    "volume_down": "type",
    "mute": "type",
    "unmute": "type",
    "toggle_mute": "type",
    "brightness_up": "type",
    "brightness_down": "type",
    "sleep_display": "type",
    "screen_off": "type",
    "pause_video": "type",
    "play_pause": "type",
    "full_screen": "type",
    "fullscreen": "type",
    "minimize": "type",
    "maximize": "type",
    "snap_left": "type",
    "snap_right": "type",
    "switch_window": "type",
    "show_desktop": "type",
    "task_manager": "type",
    "focus_search": "type",
    "refresh_page": "type",
    "reload": "type",
    "reload_n": "type",
    "refresh_n": "type",
    "reload_page_n": "type",
    "close_tab": "type",
    "new_tab": "type",
    "next_tab": "type",
    "prev_tab": "type",
    "go_back": "type",
    "go_forward": "type",
    "zoom_in": "type",
    "zoom_out": "type",
    "zoom_reset": "type",
    "find_on_page": "type",
    "undo": "type",
    "redo": "type",
    "select_all": "type",
    "save": "type",
    "lock_screen": "type",
    "open_settings": "type",
    "file_explorer": "type",
    "open_run": "type",
    "dark_mode": "type",
    "toggle_wifi": "type",
    "restart": "type",
    "shutdown": "type",
    "paste": ("type", "clipboard"),
    "cut": ("type", "clipboard"),
    "copy": "clipboard",
    "screenshot": "observe_screen",
    "scroll_up": "move_mouse",
    "scroll_down": "move_mouse",
    "scroll_top": "move_mouse",
    "scroll_bottom": "move_mouse",
    "page_up": "move_mouse",
    "page_down": "move_mouse",
    "close_app": "click",
    "close_application": "click",
    "close_window": "click",
}


def normalize_computer_action(tool_name: str, action: str) -> str:
    """Return the canonical action name before permissions and dispatch."""
    value = str(action or "").strip().lower().replace("-", "_").replace(" ", "_")
    if tool_name == "computer_control":
        return COMPUTER_CONTROL_ALIASES.get(value, value)
    if tool_name == "computer_settings":
        return {"close_application": "close_app"}.get(value, value)
    return value


def required_permissions_for_action(
    tool_name: str,
    action: str,
) -> tuple[str, ...]:
    """Return the capabilities required by one canonical action."""
    value = normalize_computer_action(tool_name, action)
    if tool_name == "computer_control":
        return COMPUTER_CONTROL_PERMISSIONS.get(value, ())
    if tool_name == "computer_settings":
        configured = COMPUTER_SETTINGS_PERMISSIONS.get(value, ())
        if isinstance(configured, tuple):
            return configured
        return (configured,) if configured else ()
    return ()
