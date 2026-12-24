"""The one place that decides whether a tool call may run.

    decision = evaluate(name, args)      ALLOW, DENY or ASK, with the wording

core/tool_gateway asks before every call, and again at the moment a question is
approved: an approval does not outlive a mode or a permission that was changed
while the question was on screen. The class of an operation is written in this file; nothing the model sends can lower
it, and ``confirmed=true`` style arguments are ignored.

RISK (core/confirm.Risk)
    None          runs at once: a read, or a small, visible, reversible change
    LOW, MEDIUM   asks; the remote chat that asked for it may also approve
    HIGH          asks in the JARVIS window only
    DESTRUCTIVE   the same; loses something that cannot simply be put back
    PRIVILEGED    the same; changes the system or who may control it

Every question covers one call with exactly the arguments shown. The same call
again asks again, unless the person allowed that narrow thing until the computer
is locked (Decision.trust, core/trust). Full Access skips none of them.

A tool this file does not know (a plugin the user installed) is HIGH.

Some shipped tools ask by themselves, with better wording than this file could
give them: code_helper, gmail_control, printer_control (stop, home),
project_builder, whatsapp_call, whatsapp_guard, cloud_agent (delete),
connected_apps (execute), window_control, screen_agent (each step), and
computer_settings for restart, shutdown and Wi-Fi. They run at once here so the
user is not asked twice; core/confirm applies the same rules to their questions.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from core.confirm import Risk, clip, pending_title
from core.trust import Scope
from core.computer_permissions import (
    normalize_computer_action,
    required_permissions_for_action,
)

ALLOW, DENY, ASK = "allow", "deny", "ask"


@dataclass(frozen=True)
class Decision:
    outcome: str
    message: str = ""  # DENY: what the model is told
    title: str = ""  # ASK: the on-screen question
    detail: str = ""
    risk: Risk = Risk.DESTRUCTIVE  # ASK: who may approve it (core/confirm)
    action: str = ""  # ASK: "tool.action", for the approval log
    privilege: str = ""  # ASK: the OS right it needs (core/os_privileges)
    trust: Scope | None = None  # ASK: what may be allowed for longer (core/trust)

    @property
    def allowed(self) -> bool:
        return self.outcome == ALLOW


@dataclass(frozen=True)
class Rule:
    """Risk per action for one shipped tool; other actions use ``risk``."""

    risk: Risk | None = None
    actions: Mapping[str, Risk] | None = None
    param: str = "action"
    default: str = ""  # the action the tool assumes when none is given
    target: tuple[str, ...] = ()  # arguments that say what it acts on
    detail: str = ""


_PLAIN = Rule()

# Reviewed against each tool's implementation. A new shipped tool has to be
# added here (tests/test_tool_policy.py fails until it is).
RULES: dict[str, Rule] = {
    # -- built into main.py --------------------------------------------------
    "recall_memory": _PLAIN,
    "save_memory": _PLAIN,
    "undo": _PLAIN,  # core/undo asks when it would remove or replace a file
    "cancel_pending_action": _PLAIN,
    "screen_process": _PLAIN,
    "close_camera": _PLAIN,
    "system_status": _PLAIN,
    "manage_monitor": _PLAIN,
    "shutdown_jarvis": _PLAIN,
    # -- actions/ (the computer tools are in _computer_decision) --------------
    "background_tasks": _PLAIN,
    "task_engine": _PLAIN,
    "routines": _PLAIN,
    "presence": _PLAIN,
    "reminder": _PLAIN,
    "video_player": _PLAIN,
    "weather_report": _PLAIN,
    "web_search": _PLAIN,
    "desktop_control": Rule(
        actions={"organize": Risk.DESTRUCTIVE, "clean": Risk.DESTRUCTIVE},
        detail="JARVIS will move the files on your desktop into folders. "
        "This cannot be undone with one command.",
    ),
    "file_processor": Rule(
        actions={"run": Risk.HIGH},
        target=("file_path",),
        detail="JARVIS will run this file as a program, with your access rights.",
    ),
    "recall_conversation": Rule(
        actions={
            "forget": Risk.DESTRUCTIVE,
            "keep_days": Risk.DESTRUCTIVE,
            "on": Risk.HIGH,
        },
        detail="This changes what JARVIS keeps of your conversations. "
        "Deleted history cannot be recovered.",
    ),
    "window_control": _PLAIN,
    # -- plugins/ ------------------------------------------------------------
    "audio_ripper": _PLAIN,
    "auto_pause_eyes": _PLAIN,
    "battery_dashboard": _PLAIN,
    "build_guide": _PLAIN,
    "calendar_control": Rule(
        actions={"add": Risk.MEDIUM, "create": Risk.MEDIUM},
        target=("title",),
        detail="JARVIS will add events to your calendar.",
    ),
    "calorie_counter": _PLAIN,
    "chat_takeover": Rule(risk=Risk.HIGH, default="start"),
    "cloud_agent": _PLAIN,
    "code_helper": _PLAIN,
    "connected_apps": Rule(
        actions={
            "disconnect": Risk.HIGH,
            "remove": Risk.DESTRUCTIVE,
            "set_tool_permission": Risk.PRIVILEGED,
        },
        target=("tool", "connection_id"),
        detail="This changes what your connected apps allow.",
    ),
    "disk_map": _PLAIN,
    "document_review": _PLAIN,
    "ergonomic_guard": _PLAIN,
    "event_countdown": _PLAIN,
    "excel_writer": _PLAIN,
    "face_activation": _PLAIN,
    "flight_finder": _PLAIN,
    "game_updater": Rule(
        actions={
            "install": Risk.HIGH,
            "update": Risk.MEDIUM,
            "schedule": Risk.HIGH,
        },
        default="update",
        target=("game_name", "app_id"),
        detail="JARVIS will operate your game launcher. "
        "Installing and updating download data to this computer.",
    ),
    "gesture_control": _PLAIN,
    "github_sentinel": Rule(
        actions={"git_pull": Risk.HIGH},
        target=("target",),
        detail="JARVIS will bring remote changes into this local repository.",
    ),
    "gmail_control": _PLAIN,
    "gods_eye_view": _PLAIN,
    "holo_desk": _PLAIN,
    "home_assistant": _PLAIN,
    "live_panels": _PLAIN,
    "media_downloader": _PLAIN,
    "network_intelligence": Rule(
        actions=dict.fromkeys(
            ("start_capture", "capture_start", "start_monitor", "monitor_start"),
            Risk.PRIVILEGED,
        ),
        detail="JARVIS will record network traffic seen by this computer.",
    ),
    "network_radar": _PLAIN,
    "notification_reader": _PLAIN,
    "obsidian_vault": _PLAIN,
    "pc_electricity_cost": _PLAIN,
    "planet_watch": _PLAIN,
    "pomodoro": _PLAIN,
    "printer_control": Rule(
        actions={"set_nozzle_temp": Risk.HIGH, "set_bed_temp": Risk.HIGH},
        detail="JARVIS will change a heater on your 3D printer.",
    ),
    "project_builder": _PLAIN,
    "pushup_counter": _PLAIN,
    "quiz": _PLAIN,
    "screen_agent": Rule(default="start"),
    "shop_assistant": _PLAIN,
    "shopping_list": _PLAIN,
    "spaced_repetition": _PLAIN,
    "telegram_remote": Rule(
        actions={"pair": Risk.PRIVILEGED, "approve": Risk.PRIVILEGED},
        detail="This lets another device control JARVIS on this computer.",
    ),
    "trading_agent": _PLAIN,
    "video_summarizer": _PLAIN,
    "water_reminder": _PLAIN,
    "weather_dashboard": _PLAIN,
    "whatsapp_call": _PLAIN,
    "whatsapp_guard": _PLAIN,
    "youtube_controller": _PLAIN,
}

# Governed by the computer-access mode, level and capabilities.
_READ_ONLY: dict[str, frozenset[str]] = {
    "computer_control": frozenset(
        {"screenshot", "screen_find", "user_data", "random_data", "wait"}
    ),
    "computer_settings": frozenset(
        {"volume_get", "brightness_get", "screenshot", "find_on_page"}
    ),
    "file_controller": frozenset(
        {"list", "read", "find", "largest", "disk_usage", "info"}
    ),
    "workspace_files": frozenset({"list", "read", "read_current"}),
    "open_app": frozenset(),
    "browser_control": frozenset(),
    "send_message": frozenset(),
    # Creates files, installs dependencies and can execute generated code.
    "dev_agent": frozenset(),
}
COMPUTER_TOOLS = frozenset(_READ_ONLY)

# Tools that drive the keyboard and mouse by themselves once started.
AUTONOMOUS: dict[str, tuple[str, ...]] = {
    "screen_agent": (
        "observe_screen",
        "find_elements",
        "move_mouse",
        "click",
        "type",
    ),
    "chat_takeover": ("observe_screen", "type", "clipboard"),
}
# Tools that use another tool on the way (core/tool_gateway.nested), with the
# most that they do with it. What the other tool needs, these need as well, and
# a question about them covers it.
USES: dict[str, dict[str, dict]] = {
    "flight_finder": {"browser_control": {"action": "go_to"}},
    "cloud_agent": {"reminder": {}},
}
# Tools whose answer holds nothing that someone else may have written. After any
# other tool, what the person allowed for the session asks again (core/trust).
QUIET = frozenset(
    {
        "battery_dashboard",
        "cancel_pending_action",
        "close_camera",
        "manage_monitor",
        "open_app",
        "pomodoro",
        "presence",
        "reminder",
        "save_memory",
        "send_message",
        "shutdown_jarvis",
        "system_status",
        "undo",
        "water_reminder",
    }
)
# Messages to one chat may be allowed for the session. Mail may not: an address
# is easily a new recipient.
_CHATS = frozenset("whatsapp telegram signal discord instagram messenger".split())
# Words in the name of a connected tool that always asks, whatever its server
# says about it: money, mail, messages, code, losing something, access.
_ALWAYS_ASKS = re.compile(
    "pay|purchas|buy|order|checkout|transfer|refund|invoice|charge|subscri"
    "|mail|send|message|invite|share|publish|post|merge|deploy"
    "|run|exec|eval|shell|script|command|code|sql|query"
    "|delete|remove|drop|purge|clear|reset|revoke|overwrite|replace"
    "|grant|permission|role|member|token|secret|key|password"
)
# What an approved Telegram chat can ask for without a model in between.
_REMOTE = {
    "telegram.screenshot": True,  # True: it looks through the screen or camera
    "telegram.camera": True,
    "telegram.system_status": False,
    "telegram.get_file": False,  # only from the one folder named at the desk
    "telegram.pending": False,
    "telegram.undo": False,  # core/undo asks when a file would be lost
}
# Tools that look through the camera or at the screen.
_OBSERVERS = frozenset(
    {
        "screen_process",
        "auto_pause_eyes",
        "build_guide",
        "calorie_counter",
        "gesture_control",
        "pushup_counter",
    }
)
# Actions that never need a permission: stopping, declining, asking about it.
# Listed per tool and exactly, because most tools treat an action they do not
# know as "start"; a shared list would let one tool's "off" start another.
_HARMLESS: dict[str, frozenset[str]] = {
    "screen_agent": frozenset(
        [
            "stop",
            "cancel",
            "abort",
            "decline",
            "deny",
            "reject",
            "no",
            "confirm",
            "approve",
            "yes",
            "continue",
            "status",
        ]
    ),
    "chat_takeover": frozenset({"stop", "status"}),
    "auto_pause_eyes": frozenset({"stop", "disable", "off", "status", "check"}),
    "gesture_control": frozenset({"stop", "off", "disable", "status"}),
    "build_guide": frozenset({"ask", "reference", "show"}),
}


# ── decisions ────────────────────────────────────────────────────────────────


def _settings() -> tuple[dict, dict]:
    from memory.config_manager import (
        get_computer_access_settings,
        get_computer_permissions,
    )

    return get_computer_access_settings(), get_computer_permissions()


def _clip(value: object, limit: int) -> str:
    """One line of model-supplied text for a question the user reads.

    Line breaks are removed so an argument cannot imitate the dialog's own text.
    """
    return " ".join(str(value or "").split())[:limit]


def _arguments(args: Mapping) -> str:
    """What exactly is being approved, one argument to a line."""
    return clip(
        "\n".join(
            f"{_clip(key, 40)}: {_clip(value, 1000)}"
            for key, value in args.items()
            if key != "action" and value not in (None, "", [], {})
        ),
        2000,
    )


def _action(name: str, args: Mapping, rule: Rule | None = None) -> str:
    param = rule.param if rule else "action"
    action = normalize_computer_action(name, str(args.get(param) or ""))
    if name == "computer_settings" and not action and args.get("description"):
        # Resolve free text the way the handler will when it runs.
        try:
            from actions.computer_settings import _detect_action

            found = _detect_action(str(args["description"])).get("action", "")
            action = normalize_computer_action(name, str(found))
        except Exception:
            action = ""
    if name == "workspace_files" and not action:
        action = "list"
    return action or (rule.default if rule else "")


def _missing(required, grants: Mapping) -> list[str]:
    return [item for item in required if not grants.get(item, False)]


def _chat_scope(args: Mapping) -> Scope | None:
    """The one chat a message goes to, as actions/send_message reads it."""
    receiver = _clip(args.get("receiver"), 200)
    platform = _clip(args.get("platform") or "whatsapp", 40).casefold()
    if not receiver or len(receiver) > 80 or platform not in _CHATS:
        return None
    return Scope(
        f"chat:{platform}:{receiver.casefold()}",
        f"messages to {receiver} ({platform.title()})",
    )


def _computer_question(name: str, action: str, args: Mapping) -> tuple[str, str]:
    if name == "file_controller" and action == "delete":
        target = _clip(args.get("name") or args.get("path") or "selected file", 120)
        return (
            f"Move {target} to Trash?",
            "JARVIS will move the selected item to the system Trash. "
            "Full access cannot skip this confirmation.",
        )
    if name == "send_message":
        recipient = _clip(args.get("receiver") or "the selected recipient", 80)
        platform = _clip(args.get("platform") or "messaging app", 40)
        text = str(args.get("message_text") or "").strip()
        preview = " ".join(clip(text).split())
        return (
            f"Send message to {recipient}?",
            f"Platform: {platform}. Message: {preview}. "
            "This sends content outside JARVIS and always requires approval.",
        )
    if action == "close_app":
        target = _clip(
            args.get("app_name") or args.get("text") or "the requested application", 100
        )
        return (
            f"Close {target}?",
            "JARVIS will ask the application to close. "
            "Unsaved work may be affected; the app will not be force-killed.",
        )
    if name == "open_app":
        target = _clip(args.get("app_name") or "the requested application", 100)
        return (
            f"Open {target}?",
            "JARVIS will launch this application on your computer.",
        )
    if name == "browser_control":
        target = _clip(args.get("action") or "browser action", 60).replace("_", " ")
        address = _clip(args.get("url") or args.get("query"), 100)
        return (
            f"Allow browser action: {target}?",
            (
                f"JARVIS will control the browser. Target: {address}"
                if address
                else "JARVIS will control the browser for this request."
            ),
        )
    return (
        f"Allow computer action: {(action or name).replace('_', ' ')}?",
        "JARVIS will perform this requested computer action once you approve it.",
    )


# Asked only at the "ask" access level, and harmless enough to approve remotely.
_LOW_RISK = {
    "computer_settings": frozenset(
        "volume_up volume_down volume_set volume_get mute unmute toggle_mute "
        "brightness_up brightness_down brightness_set brightness_get pause_video "
        "play_pause".split()
    ),
    "workspace_files": frozenset({"open"}),
}
_MEDIUM_RISK = {
    "browser_control": frozenset(
        "go_to search scroll get_text get_url screenshot back forward reload "
        "new_tab switch list_browsers".split()
    ),
    "file_controller": frozenset(
        "list read find largest disk_usage info create_folder".split()
    ),
}


def _computer_risk(name: str, action: str) -> Risk:
    if name == "file_controller" and action == "delete":
        return Risk.DESTRUCTIVE
    if action in _LOW_RISK.get(name, ()):
        return Risk.LOW
    if name == "open_app" or action in _MEDIUM_RISK.get(name, ()):
        return Risk.MEDIUM
    return Risk.HIGH


def _computer_decision(name: str, args: Mapping) -> Decision:
    action = _action(name, args)
    if name == "computer_settings" and action == "close_app":
        return Decision(
            DENY,
            "The legacy close_app action is intentionally unavailable because it "
            "does not identify a target. Use computer_control with a specific app_name.",
        )
    policy, grants = _settings()
    if policy["mode"] == "chat" and action not in _READ_ONLY[name]:
        return Decision(
            DENY,
            "Computer actions are paused in Chat mode. Switch to Agent "
            "mode in Settings → Computer Permissions to allow this action.",
        )
    missing = _missing(required_permissions_for_action(name, action), grants)
    if (
        name in ("computer_control", "computer_settings")
        and action not in _READ_ONLY[name]
        and pending_title()
    ):
        # Otherwise JARVIS could press the button that a person has to press.
        return Decision(
            DENY,
            "A confirmation is waiting on screen. The user has to answer or "
            "cancel it before the mouse and keyboard may be used.",
        )
    if missing:
        return Decision(
            DENY,
            f"Permission denied: '{action}' requires "
            f"{', '.join(missing)} permission(s).",
        )
    if name == "computer_settings" and action in ("restart", "shutdown", "toggle_wifi"):
        return Decision(ALLOW)  # asks by itself
    high_impact = (
        name in ("send_message", "dev_agent")
        or (name == "computer_control" and action == "close_app")
        or (name == "file_controller" and action == "delete")
    )
    asked_at_this_level = policy["access_level"] == "ask" and (
        name not in ("workspace_files", "send_message")
        or (name == "workspace_files" and action == "open")
    )
    if high_impact or asked_at_this_level:
        title, detail = _computer_question(name, action, args)
        return Decision(
            ASK,
            title=title,
            detail=detail,
            risk=_computer_risk(name, action),
            action=f"{name}.{action}" if action else name,
            trust=_chat_scope(args) if name == "send_message" else None,
        )
    return Decision(ALLOW)


def _capability_denial(name: str, action: str, args: Mapping) -> str:
    """Why the computer settings forbid this tool; "" when they do not."""
    if name not in AUTONOMOUS and name not in _OBSERVERS:
        return ""
    if action in _HARMLESS.get(name, ()):
        return ""
    if name == "build_guide" and str(args.get("source") or "").strip().lower() in (
        "file",
        "none",
    ):
        return ""  # looks at a file the user named, not at the room
    policy, grants = _settings()
    if name in _OBSERVERS:
        if not grants.get("observe_screen", False):
            return "Screen and camera observation are disabled in Computer Permissions."
        return ""
    if policy["mode"] != "agent":
        return (
            f"'{name}' controls the computer and is paused in Chat mode. Ask the user "
            "to switch to Agent mode in Settings → Computer Permissions."
        )
    missing = _missing(AUTONOMOUS[name], grants)
    if missing:
        return (
            f"Permission denied: '{name}' requires {', '.join(missing)} "
            "permission(s). Ask the user to turn them on in Settings → "
            "Computer Permissions."
        )
    return ""


def _chat_takeover_question(args: Mapping) -> tuple[str, str]:
    try:
        minutes = float(args.get("duration_minutes") or 10)
    except (TypeError, ValueError):
        minutes = 10.0
    if not 1.0 <= minutes <= 120.0:
        minutes = 120.0 if minutes > 120.0 else 1.0
    wish = _clip(args.get("query"), 150)
    return (
        "Let JARVIS reply in your name?",
        f"For up to {minutes:.0f} minutes JARVIS will answer the chat that has the "
        "keyboard focus, without asking before each message."
        + (f" Request: {wish}" if wish else ""),
    )


def evaluate(name: str, args: Mapping | None, *, external: bool = False) -> Decision:
    """Decide one tool call. ``external``: the tool is a user-installed plugin,
    so a shipped tool's rule must not apply to it even if the names match."""
    args = args or {}
    try:
        if not external and name in COMPUTER_TOOLS:
            return _computer_decision(name, args)
        rule = None if external else RULES.get(name)
        if rule is None:
            return Decision(
                ASK,
                title=f"Run the '{_clip(name, 60)}' plugin?",
                detail="This plugin was added to JARVIS and is not part of it, so "
                "what it does has not been reviewed.\n" + _arguments(args),
                risk=Risk.HIGH,
                action=f"plugin.{_clip(name, 60)}",
                trust=Scope(f"plugin:{name}", f"the plugin '{_clip(name, 60)}'"),
            )
        action = _action(name, args, rule)
        denial = _capability_denial(name, action, args)
        if denial:
            return Decision(DENY, denial)
    except Exception as exc:
        return Decision(
            DENY,
            f"Permission settings are unavailable ({type(exc).__name__}); "
            "the action was not performed.",
        )

    risk = (rule.actions or {}).get(action, rule.risk)
    label = f"{name}.{action}" if action else name
    if name == "chat_takeover":
        if action in _HARMLESS[name]:
            return Decision(ALLOW)
        title, detail = _chat_takeover_question(args)
        return Decision(ASK, title=title, detail=detail, risk=Risk.HIGH, action=label)
    if name == "game_updater" and str(args.get("shutdown_when_done")).lower() in (
        "true",
        "1",
        "yes",
    ):
        return Decision(
            ASK,
            title="Update games and then shut down?",
            detail="When the downloads finish, JARVIS will turn this computer off. "
            "Unsaved work will be lost.",
            risk=Risk.PRIVILEGED,
            action=label,
            privilege="shutdown",
        )
    if risk is None:
        for other, most in USES.get(name, {}).items():
            needed = evaluate(other, most)
            if needed.outcome == DENY:
                return needed
            if needed.outcome == ASK:
                return Decision(
                    ASK,
                    title=f"Allow {label.replace('.', ': ').replace('_', ' ')}?",
                    detail=f"It uses {other.replace('_', ' ')}.\n{_arguments(args)}",
                    risk=needed.risk,
                    action=label,
                )
        return Decision(ALLOW)
    target = next((_clip(args[key], 120) for key in rule.target if args.get(key)), "")
    return Decision(
        ASK,
        title=f"Allow {label.replace('.', ': ').replace('_', ' ')}"
        + (f" — {target}?" if target else "?"),
        detail=f"{rule.detail}\n{_arguments(args)}".strip(),
        risk=risk,
        action=label,
    )


def decide(tool, args: Mapping) -> Decision:
    """The decision for a tool the conversation asked for (core/tool_gateway)."""
    if tool.source == "connected":
        # The service that holds the connection knows what the tool may do and
        # takes it through the gateway again, with connected_decision.
        return Decision(ALLOW)
    return evaluate(tool.name, args, external=tool.external)


def connected_decision(
    tool: str,
    args: Mapping,
    *,
    automatic: bool,
    destructive: bool,
    risk: Risk,
    connection: str = "",
) -> Decision:
    """A tool of a connected app. It asks unless the person has allowed reading
    tools of this connection to run by themselves and this is one."""
    if automatic and not destructive:
        return Decision(ALLOW, action=f"connected_apps.{tool}")
    return Decision(
        ASK,
        title=f"Connected App — {_clip(tool, 80)}",
        detail=f"Execute tool {_clip(tool, 80)} with arguments:\n\n"
        + clip(repr(args), 2000),
        risk=Risk.DESTRUCTIVE if destructive else risk,
        action=f"connected_apps.{tool}",
        trust=None
        if not connection or destructive or _ALWAYS_ASKS.search(tool.casefold())
        else Scope(f"connected:{connection}:{tool}", f"the tool {_clip(tool, 80)}"),
    )


def remote_decision(name: str) -> Decision:
    """A command of the Telegram bridge that runs without a model."""
    looks = _REMOTE.get(name)
    if looks is None:
        return Decision(DENY, "This is not something the bridge may do.")
    if looks and not _settings()[1].get("observe_screen", False):
        return Decision(
            DENY,
            "Screen and camera observation are disabled in Computer Permissions.",
        )
    return Decision(ALLOW)


def describe_call(name: str, args: Mapping | None) -> str:
    """A log line that names the arguments without repeating their contents."""
    args = args or {}
    action = _clip(args.get("action"), 30)
    keys = ", ".join(sorted(_clip(key, 30) for key in args if key != "action"))
    return f"{name}" + (f".{action}" if action else "") + f" ({keys})"
