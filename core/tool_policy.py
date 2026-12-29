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
whatsapp_call, whatsapp_guard, cloud_agent (delete),
connected_apps (execute), window_control, screen_agent (each step), and
computer_settings for restart, shutdown and Wi-Fi. They run at once here so the
user is not asked twice; core/confirm applies the same rules to their questions.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from core.confirm import DESKTOP, Risk, clip, current_session, pending_title
from core.i18n import t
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
    place: str = ""  # ASK: the program named; the answer is good only for that one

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

# What a question of the table below is called; without a line here it names the
# tool and its action.
_ASKED = {
    "desktop_control.organize": "Sort the files on the desktop into folders",
    "desktop_control.clean": "Sort the files on the desktop into folders",
    "file_processor.run": "Run this file",
    "recall_conversation.forget": "Delete saved conversations",
    "recall_conversation.keep_days": "Change how long conversations are kept",
    "recall_conversation.on": "Start keeping conversations",
    "calendar_control.add": "Add an event to the calendar",
    "calendar_control.create": "Add an event to the calendar",
    "connected_apps.disconnect": "Disconnect this app",
    "connected_apps.remove": "Remove this app",
    "connected_apps.set_tool_permission": "Change what this app may do",
    "game_updater.install": "Install this game",
    "game_updater.update": "Update games",
    "game_updater.schedule": "Update games on a schedule",
    "github_sentinel.git_pull": "Bring remote changes into this repository",
    "printer_control.set_nozzle_temp": "Change the nozzle temperature",
    "printer_control.set_bed_temp": "Change the bed temperature",
    "telegram_remote.pair": "Let a phone control JARVIS through Telegram",
    "telegram_remote.approve": "Let a phone control JARVIS through Telegram",
}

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
    "show_jarvis_settings": _PLAIN,
    "arrange_my_windows": _PLAIN,
    "change_my_settings": _PLAIN,  # a closed list, see jarvis_core/own.py
    # -- actions/ (the computer tools are in _computer_decision) --------------
    "background_tasks": _PLAIN,
    "task_engine": _PLAIN,
    "routines": _PLAIN,
    "presence": _PLAIN,
    "reminder": _PLAIN,
    "video_player": _PLAIN,
    "weather_report": _PLAIN,
    "use_skill": _PLAIN,  # reads a text that the person has added
    "web_search": _PLAIN,
    "draw_on_screen": _PLAIN,  # a picture over the screen; looking asks the setting
    "explain_visually": _PLAIN,  # draws, reads aloud, looks for pictures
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
    "auto_pause_eyes": _PLAIN,
    "build_guide": _PLAIN,
    "calendar_control": Rule(
        actions={"add": Risk.MEDIUM, "create": Risk.MEDIUM},
        target=("title",),
        detail="JARVIS will add events to your calendar.",
    ),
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
    "whatsapp_call": _PLAIN,
    "whatsapp_guard": _PLAIN,
    "youtube_controller": _PLAIN,
}

# Governed by the one setting for the computer (memory/computer_control).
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
        "cancel_pending_action",
        "close_camera",
        "draw_on_screen",
        "manage_monitor",
        "open_app",
        "pomodoro",
        "presence",
        "reminder",
        "save_memory",
        "send_message",
        "arrange_my_windows",
        "change_my_settings",
        "show_jarvis_settings",
        "shutdown_jarvis",
        "system_status",
        "undo",
    }
)
# Actions of the tools below whose answer repeats something from the computer.
_TELLS = {
    "computer_control": frozenset({"screenshot", "screen_find", "copy", "user_data"}),
    "computer_settings": frozenset({"screenshot", "copy"}),
}


def is_quiet(name: str, args: Mapping) -> bool:
    if name in _TELLS:
        action = _action(name, args)
        return bool(action) and action not in _TELLS[name]
    return name in QUIET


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
        "gesture_control",
    }
)
# Actions that never need a permission: stopping, declining, asking about it.
# Listed per tool and exactly, because most tools treat an action they do not
# know as "start"; a shared list would let one tool's "off" start another.
_HARMLESS: dict[str, frozenset[str]] = {
    "screen_agent": frozenset(
        [
            "stop",
            "pause",
            "resume",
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


_TURN_ON = (
    "Only the user can change that: Settings → Security & Permissions → "
    "Computer control, anything but Off."
)
_NO_LOOKING = f"Looking at the screen and through the camera is disabled. {_TURN_ON}"


# ── decisions ────────────────────────────────────────────────────────────────


def _settings() -> tuple[dict, dict]:
    from memory.config_manager import (
        get_computer_access_settings,
        get_computer_permissions,
    )

    policy = get_computer_access_settings()
    if policy.get("always") and current_session() != DESKTOP:
        policy = {**policy, "access_level": "approve"}
    return policy, get_computer_permissions()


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
        t("messages to {who} ({app})", who=receiver, app=platform.title()),
    )


def _file_to_send(args: Mapping) -> str:
    """The file send_message will send, as it finds it itself."""
    said = str(args.get("file") or "").strip()
    if not said:
        return ""
    from core import recent_files

    meant, _ = recent_files.find(said)
    return str(meant or said)


def _computer_question(name: str, action: str, args: Mapping) -> tuple[str, str]:
    if name == "file_controller" and action == "delete":
        target = _clip(args.get("name") or args.get("path") or "selected file", 120)
        return (
            t("Move {target} to Trash?", target=target),
            t("JARVIS asks this every time, also with full access."),
        )
    if name == "file_controller" and action == "organize_desktop":
        return (
            t("Sort the files on the desktop into folders") + "?",
            t("They can be put back by asking JARVIS to undo it."),
        )
    if name == "send_message":
        recipient = _clip(args.get("receiver") or "the selected recipient", 80)
        platform = _clip(args.get("platform") or "messaging app", 40)
        text = str(args.get("message_text") or "").strip()
        preview = " ".join(clip(text).split())
        if file := _file_to_send(args):
            detail = t("In {app}, the file {path}", app=platform, path=file)
            return (
                t("Send a file to {who}?", who=recipient),
                f"{detail}. {preview}" if preview else detail,
            )
        return (
            t("Send a message to {who}?", who=recipient),
            t("In {app}: {text}", app=platform, text=preview),
        )
    if action == "close_app":
        target = _clip(
            args.get("app_name") or args.get("text") or "the requested application", 100
        )
        return (
            t("Close {target}?", target=target),
            t("JARVIS asks the program to close. Unsaved work may be lost."),
        )
    if name == "open_app":
        target = _clip(args.get("app_name") or "the requested application", 100)
        return (
            t("Open {target}?", target=target),
            t("JARVIS will start this program on your computer."),
        )
    if name == "browser_control":
        target = _clip(args.get("action") or "browser action", 60).replace("_", " ")
        address = _clip(args.get("url") or args.get("query"), 100) or _clip(
            args.get("description") or args.get("text") or args.get("selector"), 100
        )
        return (
            t("Allow in the browser: {target}?", target=target),
            address or t("JARVIS will control the browser for this request."),
        )
    return (
        t("Allow on this computer: {what}?", what=(action or name).replace("_", " ")),
        "",
    )


# With "Ask", everything of these two tools uses the mouse and keyboard in some
# program and is asked about, except looking and what is here: small, visible,
# and put back with one word.
_NO_HANDS = {
    "computer_control": frozenset({"move", "center", "scroll", "focus_window"}),
    "computer_settings": frozenset(
        "volume_up volume_down volume_set mute unmute toggle_mute brightness_up "
        "brightness_down brightness_set pause_video play_pause sleep_display "
        "screen_off lock_screen dark_mode minimize maximize snap_left snap_right "
        "switch_window show_desktop full_screen fullscreen open_settings "
        "file_explorer task_manager scroll_up scroll_down scroll_top scroll_bottom "
        "page_up page_down zoom_in zoom_out zoom_reset next_tab prev_tab new_tab "
        "go_back go_forward".split()
    ),
}
# Programs in which a key can run code, delete files or change the system. There
# every single step is asked about.
_NO_TRUST_IN = re.compile(
    "term|console|conhost|cmd|powershell|pwsh|bash|zsh|mintty|putty|alacritty|kitty"
    "|explorer|finder|nautilus|dolphin|regedit|mmc|taskmgr|services|settings"
    "|control|credential|keepass|1password|bitwarden|code|cursor|studio|idea"
    "|pycharm|python|searchhost|spotlight|consent|applicationframehost"
)
_LEAVES = ({"alt", "tab"}, {"alt", "f4"}, {"shift", "delete"}, {"ctrl", "alt"})
_LEAVES += ({"ctrl", "esc"}, {"command", "space"}, {"command", "tab"})
_CLOSES = ({"ctrl", "w"}, {"ctrl", "q"}, {"command", "w"}, {"command", "q"})
_SYSTEM_KEYS = {"win", "winleft", "winright", "windows", "super", "meta"}


def uses_hands(name: str, action: str) -> bool:
    """Whether the action reaches into some program with keys or clicks."""
    return action not in _READ_ONLY[name] | _NO_HANDS[name]


def asks_for_hands() -> bool:
    """Whether the answer to a question was for one program only."""
    return _settings()[0]["access_level"] != "full"


def asks_to_close() -> bool:
    """Whether closing programs is put to the person first."""
    policy = _settings()[0]
    return not (policy["access_level"] == "full" and policy.get("always"))


def _keys(args: Mapping) -> set[str]:
    raw = args.get("keys") or args.get("key") or args.get("value") or ""
    keys = raw if isinstance(raw, list) else re.split(r"[+\s]+", str(raw))
    names = {str(key).strip().casefold() for key in keys}
    same = {"control": "ctrl", "cmd": "command", "escape": "esc", "del": "delete"}
    plain = {re.sub("(left|right)$", "", key) or key for key in names}
    return {same.get(key, key) for key in plain}


def _place(name: str, action: str, args: Mapping) -> str:
    """The program that this action would reach."""
    from core.system import target

    x, y = args.get("x"), args.get("y")
    if action == "drag":
        x, y = args.get("x1"), args.get("y1")
    # screen_click looks for its place later and checks it then.
    if action in ("click", "left_click", "double_click", "right_click", "drag"):
        if x is None or y is None:
            x, y = target.pointer()
        return target.program_at(int(float(x)), int(float(y)))
    return target.program()


def _hands_scope(place: str, action: str, args: Mapping) -> Scope | None:
    """The mouse and keyboard in one program, when that is a narrow thing."""
    if not place or _NO_TRUST_IN.search(place.casefold()):
        return None
    if action in ("copy", "cut", "close_tab", "close_window", "drag"):
        return None  # reads the clipboard, closes, or may end in another program
    if action in ("hotkey", "press", "press_key"):
        keys = _keys(args)
        if keys & _SYSTEM_KEYS or any(keys >= set(k) for k in _LEAVES + _CLOSES):
            return None
    if _ALWAYS_ASKS.search(str(args.get("description") or "").casefold()):
        return None
    if action in _TOUCHES and _says_danger(args):
        return None
    return Scope(
        f"hands:{place.casefold()}",
        t("the mouse and keyboard in {program}", program=_program(place)),
        whole_request=True,
    )


def _program(place: str) -> str:
    return re.sub(r"\.(exe|app)$", "", _clip(place, 60), flags=re.IGNORECASE)


# With ON these are asked about still: where a key can run code or gives away a
# secret, and words that pay, send or delete.
_RUNS_CODE = re.compile(
    "term|console|conhost|cmd|powershell|pwsh|bash|zsh|mintty|putty|alacritty|kitty"
    "|regedit|mmc|credential|keepass|1password|bitwarden|consent"
)
_SAID_DANGER = re.compile(
    r"\b(?:(?:pay|payment|purchase|buy|order now|place (?:\w+ )?order|checkout|transfer"
    r"|subscribe|send|post|publish|delete|remove|erase|format|uninstall|empty|sign out"
    r"|log ?out)\b"
    # Beginnings of words: Russian and Uzbek change the ends of them.
    r"|оплат|заплат|плат[её]ж|купить|купи\b|покупк|приобрести|заказать|оформить заказ"
    r"|перевести деньги|перечислить|подписаться|отправ(?:[ьия]|ка|ляй)|послать|пошли\b|переслать"
    r"|опубликовать|выложить|удал(?:[ия]|ени)|стереть|сотри|очистить|форматир|деинсталл"
    r"|выйти из (?:аккаунт|уч[её]тн|систем)"
    r"|to'?la(?:sh|ng|y)|to'?lov|sotib ol|xarid qil|buyurtma ber|pul o'?tkaz"
    r"|obuna bo'?l|yubor(?!ilgan)|jo'?nat|e'?lon qil|chop et|o'?chir|uchir|olib tashla|tozala"
    r"|formatla|hisobdan chiq"
    r"|тўла(?:ш|нг|й)|тўлов|сотиб ол|буюртма бер|юбор(?!илган)|жўнат|эълон қил|ўчир"
    r"|олиб ташла|тозала)"
)
_TOUCHES = {"click", "left_click", "double_click", "right_click", "screen_click"}
_BROWSER_TOUCHES = {"click", "smart_click"}
# Where Windows runs what is typed: the Run window, the Start search and the
# address line of a folder. A name of a file or a program is typed there as well.
_RUNS_TYPED = re.compile("^(explorer|search|startmenu|shellexperience)")
_COMMAND = re.compile(
    r"\b(?:cmd|powershell|pwsh|[wc]script|mshta|rundll32|regsvr32|msiexec|regedit"
    r"|schtasks|bash|wsl|curl|certutil|bitsadmin|wmic|python\w*|javascript)\b"
    r"|\b(?:reg|net|sc|node|start|shutdown|format|del|rd|rmdir) +\S"
    r"|\.(?:exe|bat|cmd|ps1|vbs|js|msi|hta|scr|lnk)\b|^\W*\\\\"
)
_MESSENGERS = re.compile(
    "telegram|unigram|whatsapp|signal|discord|viber|skype|slack|teams|messenger"
    "|wechat|outlook|olk|thunderbird|hxmail|mailspring|^mail"
)


def _says_danger(args: Mapping) -> bool:
    """Whether what is to be clicked is described as paying, sending, deleting."""
    said = " ".join(
        str(args.get(key) or "") for key in ("description", "text", "selector")
    )
    return bool(
        _SAID_DANGER.search(
            re.sub("[ʻʼ‘’`´]", "'", re.sub("[-_]", " ", said)).casefold()
        )
    )


def _sends(action: str, args: Mapping, typed: str) -> bool:
    """Whether this presses what sends a message off in a messenger."""
    if action == "enter" or str(args.get("press_enter")).casefold() in ("true", "1"):
        return True
    if action in ("hotkey", "press", "press_key"):
        keys = _keys(args)
        return (bool(keys & {"enter", "return"}) and "shift" not in keys) or keys >= {
            "alt",
            "s",
        }
    return "\n" in typed.strip(" ")


def _dangerous(name: str, action: str, args: Mapping) -> bool:
    if action in ("copy", "screenshot", "wait"):
        return False
    if action in ("hotkey", "press", "press_key"):
        keys = _keys(args)
        # Win+R and Win+X lead to where every command can be run.
        if keys >= {"shift", "delete"} or keys & _SYSTEM_KEYS and keys & {"r", "x"}:
            return True
    if action == "open_run":
        return True
    if action in _TOUCHES and _says_danger(args):
        return True
    place = _place(name, action, args).casefold()
    if _RUNS_CODE.search(place):
        return True
    typed = str(args.get("text") or args.get("value") or "")
    if action not in _TOUCHES and _RUNS_TYPED.search(place):
        return bool(_COMMAND.search(typed.casefold()))
    return bool(_MESSENGERS.search(place)) and _sends(action, args, typed)


def _hands_decision(name: str, action: str, args: Mapping) -> Decision:
    place = _place(name, action, args)
    title = (
        t("Use the mouse and keyboard in {program}?", program=_program(place))
        if place
        else t("Use the mouse and keyboard in a program JARVIS cannot name?")
    )
    scope = _hands_scope(place, action, args)
    # With a scope, core/confirm adds how far the answer goes.
    limit = "" if scope else "\n" + t("This allows only this one step.")
    first = t("First: {step}", step=action.replace("_", " "))
    return Decision(
        ASK,
        title=title,
        detail=f"{first}\n{_arguments(args)}".strip() + limit,
        risk=Risk.HIGH,
        action=f"{name}.{action}",
        trust=scope,
        place=place,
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
        "go_to search play_youtube scroll get_text get_url screenshot back forward reload "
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
            f"Computer control is Off. {_TURN_ON}",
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
    if name == "send_message" and str(args.get("file") or "").strip():
        # A question about a file nobody can send would only waste a click.
        from core.messengers import file_problem

        if problem := file_problem(args):
            return Decision(DENY, problem)
    if missing:
        return Decision(
            DENY,
            f"Permission denied: '{action}' requires "
            f"{', '.join(missing)} permission(s).",
        )
    if name == "computer_settings" and action in ("restart", "shutdown", "toggle_wifi"):
        return Decision(ALLOW)  # asks by itself
    # A closed program asks about unsaved work itself, and a sorted desktop is
    # put back with one word: not dangerous enough for a person who chose ON
    # without an end. ON for a time was promised to ask (jarvis_core/setup_view).
    on = policy["access_level"] == "full"
    high_impact = (
        name in ("send_message", "dev_agent")
        or (name == "file_controller" and action == "delete")
        or not (on and policy.get("always"))
        and (
            (name == "computer_control" and action == "close_app")
            or (name == "file_controller" and action == "organize_desktop")
        )
    )
    asked_at_this_level = policy["access_level"] == "ask" and (
        name not in ("workspace_files", "send_message")
        or (name == "workspace_files" and action == "open")
    )
    asked_in_browser = (
        name == "browser_control" and action in _BROWSER_TOUCHES and _says_danger(args)
    )
    if high_impact or asked_at_this_level or asked_in_browser:
        title, detail = _computer_question(name, action, args)
        return Decision(
            ASK,
            title=title,
            detail=detail,
            risk=_computer_risk(name, action),
            action=f"{name}.{action}" if action else name,
            # Allowed for longer are words to a chat, never a file.
            trust=(
                _chat_scope(args)
                if name == "send_message" and not args.get("file")
                else None
            ),
            place=_file_to_send(args) if name == "send_message" else "",
        )
    if (
        name in _NO_HANDS
        and uses_hands(name, action)
        and (
            policy["access_level"] == "approve" or on and _dangerous(name, action, args)
        )
    ):
        return _hands_decision(name, action, args)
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
            return _NO_LOOKING
        return ""
    if policy["mode"] != "agent":
        return (
            f"'{name}' controls the computer, and computer control is Off. {_TURN_ON}"
        )
    missing = _missing(AUTONOMOUS[name], grants)
    if missing:
        return (
            f"Permission denied: '{name}' requires {', '.join(missing)} "
            f"permission(s). {_TURN_ON}"
        )
    return ""


def _asks_to_start(name: str, action: str) -> bool:
    """With "Ask", the screen agent is asked about once for the whole task, and
    for a phone always. With a question before every action it asks at each step."""
    return (
        name == "screen_agent"
        and action not in _HARMLESS[name]
        and _settings()[0]["access_level"] == "approve"
    )


def _chat_takeover_question(args: Mapping) -> tuple[str, str]:
    try:
        minutes = float(args.get("duration_minutes") or 10)
    except (TypeError, ValueError):
        minutes = 10.0
    if not 1.0 <= minutes <= 120.0:
        minutes = 120.0 if minutes > 120.0 else 1.0
    wish = _clip(args.get("query"), 150)
    return (
        t("Let JARVIS reply in your name?"),
        t(
            "For up to {minutes} minutes JARVIS will answer the chat that has the "
            "keyboard focus, without asking before each message.",
            minutes=f"{minutes:.0f}",
        )
        + (f"\n{wish}" if wish else ""),
    )


def _spoken(label: str) -> str:
    return label.replace(".", ": ").replace("_", " ")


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
                title=t("Run the plugin {name}?", name=_clip(name, 60)),
                detail=t(
                    "This plugin was added to JARVIS and is not part of it, so "
                    "what it does has not been reviewed."
                )
                + f"\n{_arguments(args)}",
                risk=Risk.HIGH,
                action=f"plugin.{_clip(name, 60)}",
                trust=Scope(
                    f"plugin:{name}", t("the plugin {name}", name=_clip(name, 60))
                ),
            )
        action = _action(name, args, rule)
        denial = _capability_denial(name, action, args)
        if denial:
            return Decision(DENY, denial)
        if _asks_to_start(name, action):
            return Decision(
                ASK,
                title=t("Let JARVIS work on the screen for this task?"),
                detail=t(
                    "It will use the mouse and keyboard in the programs the task "
                    "needs. It asks again before a step that cannot be undone, and "
                    "any stop ends it."
                )
                + f"\n{_arguments(args)}",
                risk=Risk.HIGH,
                action=f"{name}.{action}",
            )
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
            title=t("Update games and then shut down?"),
            detail=t(
                "When the downloads finish, JARVIS will turn this computer off. "
                "Unsaved work will be lost."
            ),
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
                    title=t("Allow {what}?", what=_spoken(label)),
                    detail=t("It uses {tool}.", tool=other.replace("_", " "))
                    + f"\n{_arguments(args)}",
                    risk=needed.risk,
                    action=label,
                )
        return Decision(ALLOW)
    target = next((_clip(args[key], 120) for key in rule.target if args.get(key)), "")
    return Decision(
        ASK,
        title=(
            t(_ASKED[label])
            if label in _ASKED
            else t("Allow {what}", what=_spoken(label))
        )
        + (f" — {target}?" if target else "?"),
        detail=f"{t(rule.detail)}\n{_arguments(args)}".strip(),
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
        title=t("Connected app: {tool}", tool=_clip(tool, 80)),
        detail=clip(repr(args), 2000),
        risk=Risk.DESTRUCTIVE if destructive else risk,
        action=f"connected_apps.{tool}",
        trust=(
            None
            if not connection or destructive or _ALWAYS_ASKS.search(tool.casefold())
            else Scope(
                f"connected:{connection}:{tool}",
                t("the tool {name}", name=_clip(tool, 80)),
            )
        ),
    )


def remote_decision(name: str) -> Decision:
    """A command of the Telegram bridge that runs without a model."""
    looks = _REMOTE.get(name)
    if looks is None:
        return Decision(DENY, "This is not something the bridge may do.")
    if looks and not _settings()[1].get("observe_screen", False):
        return Decision(
            DENY,
            _NO_LOOKING,
        )
    return Decision(ALLOW)


def describe_call(name: str, args: Mapping | None) -> str:
    """A log line that names the arguments without repeating their contents."""
    args = args or {}
    action = _clip(args.get("action"), 30)
    keys = ", ".join(sorted(_clip(key, 30) for key in args if key != "action"))
    return f"{name}" + (f".{action}" if action else "") + f" ({keys})"
