import copy
import datetime
import json
import platform
import re
import shutil
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from pathlib import PurePosixPath, PureWindowsPath

from core import config_secrets
from core.runtime_paths import PATHS
from core.user_data import update_json
from memory import computer_control


def get_base_dir() -> Path:
    return PATHS.user_data_root


BASE_DIR = get_base_dir()
CONFIG_DIR = PATHS.config_dir
CONFIG_FILE = PATHS.api_config_file
CLAP_LISTENER_FILE = CONFIG_DIR / "clap_listener.json"
OBSIDIAN_CONFIG_FILE = CONFIG_DIR / "obsidian_vault.json"
CONFIG_SCHEMA_VERSION = 1
CONFIG_SCHEMA_VERSION_KEY = "config_schema_version"
TASK_MAX_PARALLEL_DEFAULT = 2
_CONFIG_LISTENER_LOCK = threading.RLock()
_CONFIG_LISTENERS: dict[int, Callable] = {}
OBSIDIAN_CONFIG_KEYS = frozenset(
    {"vault_path", "daily_folder", "daily_format", "new_note_folder"}
)


def ensure_config_dir() -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)


def backup_and_reset_settings() -> Path:
    """Back up JARVIS configuration files, then restore application defaults.

    The backup contains credentials and private settings; callers must explain
    this before invoking the operation. Conversation archives and memory data
    are stored elsewhere and are not touched.
    """
    ensure_config_dir()
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    backup_dir = CONFIG_DIR / "backups" / f"settings-reset-{stamp}"
    backup_dir.mkdir(parents=True, exist_ok=False)
    paths = (CONFIG_FILE, CLAP_LISTENER_FILE, OBSIDIAN_CONFIG_FILE)
    for path in paths:
        if path.exists():
            shutil.copy2(path, backup_dir / path.name)
    for path in paths:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
    # Write the minimum valid root document so migration and later settings
    # saves start from the same platform defaults as a fresh profile.
    update_json(
        CONFIG_FILE,
        lambda data: data.update(
            {
                "os_system": platform.system().lower(),
                CONFIG_SCHEMA_VERSION_KEY: CONFIG_SCHEMA_VERSION,
            }
        ),
    )
    return backup_dir


def config_exists() -> bool:
    return CONFIG_FILE.exists()


def save_api_keys(gemini_api_key: str) -> None:
    _patch_config(gemini_api_key=sealed_gemini_key(gemini_api_key))


def sealed_gemini_key(value: str) -> str:
    """The text to store for a Gemini key, protected by the operating system."""
    return config_secrets.seal(config_secrets.GEMINI_KEY, str(value or "").strip())


def protect_stored_secrets() -> bool:
    """Protect a key an older version stored in plain text. True if changed.

    Runs once at start-up. The new form is read back before it replaces the old
    one, under the config lock and through an atomic write, so a failure leaves
    the file exactly as it was. No plain-text backup is made: it would keep the
    exposure this removes. ``unprotect_stored_secrets`` is the way back.
    """
    stored = _read_raw_config()
    if not any(
        isinstance(stored.get(key), str)
        and stored[key]
        and not config_secrets.is_sealed(stored[key])
        for key in config_secrets.PROTECTED_KEYS
    ) and all(
        config_secrets.is_sealed(place[config_secrets.PROVIDER_FIELD])
        for place, _, _ in config_secrets.provider_keys(stored)
    ):
        return False
    changed = []

    def convert(data: dict) -> None:
        for key in config_secrets.PROTECTED_KEYS:
            value = data.get(key)
            if isinstance(value, str) and value:
                sealed = config_secrets.seal(key, value)
                if sealed != value:
                    data[key] = sealed
                    changed.append(key)
        changed.extend(_seal_provider_keys(data))

    _update_config(convert)
    return bool(changed)


def unprotect_stored_secrets() -> bool:
    """Undo ``protect_stored_secrets`` before returning to an older version.

    A key that does not open on this computer is left alone, not erased.
    """
    changed = []

    def convert(data: dict) -> None:
        for key in config_secrets.PROTECTED_KEYS:
            if config_secrets.is_sealed(data.get(key)):
                value = config_secrets.open_value(key, data[key])
                if value:
                    data[key] = value
                    changed.append(key)
        for place, name, _ in config_secrets.provider_keys(data):
            stored = place[config_secrets.PROVIDER_FIELD]
            value = config_secrets.open_value(name, stored)
            if value and value != stored:
                place[config_secrets.PROVIDER_FIELD] = value
                changed.append(name)

    _update_config(convert, protect=False)
    return bool(changed)


def _seal_provider_keys(data: dict, before: dict | None = None) -> list[str]:
    """Protect the keys of other models in `data`. With `before`, only those that
    changed: a failing key store must not stop the saving of something else."""
    field = config_secrets.PROVIDER_FIELD
    old = {
        where: place[field]
        for place, _, where in config_secrets.provider_keys(before or {})
    }
    changed = []
    for place, name, where in config_secrets.provider_keys(data):
        if old.get(where) == place[field]:
            continue
        sealed = config_secrets.seal(name, place[field])
        if sealed != place[field]:
            place[field] = sealed
            changed.append(name)
    return changed


def _read_raw_config() -> dict:
    """The file as stored, secrets still protected. {} when unreadable."""
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def load_api_keys() -> dict:
    """Every setting, with secrets opened. For reading: save through a setter,
    never by writing this dict back."""
    if not CONFIG_FILE.exists():
        return {}
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        print("❌ Failed to load api_keys.json")
        return {}
    if not isinstance(data, dict):
        print("Failed to load api_keys.json")
        return {}
    if _config_version(data) < CONFIG_SCHEMA_VERSION:
        try:
            return config_secrets.revealed(update_json(CONFIG_FILE, _migrate_config))
        except (OSError, RuntimeError, ValueError):
            # A read-only profile remains usable with accessor defaults. The
            # next successful config write will persist the migration.
            return config_secrets.revealed(data)
    return config_secrets.revealed(data)


def _config_version(data: dict) -> int:
    value = data.get(CONFIG_SCHEMA_VERSION_KEY, 0)
    return value if type(value) is int and value >= 0 else 0


def _migrate_config(data: dict) -> None:
    """Apply additive root-config migrations without dropping unknown keys."""
    version = _config_version(data)
    while version < CONFIG_SCHEMA_VERSION:
        if version == 0:
            data.setdefault("tasks_max_parallel", TASK_MAX_PARALLEL_DEFAULT)
            version = 1
            data[CONFIG_SCHEMA_VERSION_KEY] = version
        else:
            raise RuntimeError(f"No config migration is defined for version {version}")


@dataclass(frozen=True, slots=True)
class ConfigChange:
    """Key-only notification emitted after a successful config write."""

    changed_keys: frozenset[str]


def subscribe_config_changes(
    listener: Callable[["ConfigChange"], object],
) -> Callable[[], None]:
    """Subscribe to in-process config writes and return an unsubscribe callback.

    Notifications contain changed key names only, never configuration values.
    Callbacks run on the thread that performed the save and should queue UI
    work onto the appropriate application thread.
    """
    if not callable(listener):
        raise TypeError("listener must be callable")
    with _CONFIG_LISTENER_LOCK:
        _CONFIG_LISTENERS[id(listener)] = listener

    def unsubscribe() -> None:
        with _CONFIG_LISTENER_LOCK:
            _CONFIG_LISTENERS.pop(id(listener), None)

    return unsubscribe


def _notify_config_change(changed_keys: frozenset[str]) -> None:
    if not changed_keys:
        return
    event = ConfigChange(changed_keys)
    with _CONFIG_LISTENER_LOCK:
        listeners = tuple(_CONFIG_LISTENERS.values())
    for listener in listeners:
        try:
            listener(event)
        except Exception:
            # A settings observer must not make a persisted save fail.
            continue


def read_clap_launcher() -> dict:
    """Read non-secret clap-listener preferences from their dedicated file."""
    if not CLAP_LISTENER_FILE.exists():
        return {}
    try:
        data = json.loads(CLAP_LISTENER_FILE.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def write_clap_launcher(settings: dict) -> None:
    """Persist only normalized clap-listener preferences outside API secrets."""
    normalized = _normalize_clap_listener(settings)

    def replace(data: dict) -> None:
        data.clear()
        data.update(normalized)

    update_json(CLAP_LISTENER_FILE, replace)


def get_gemini_key() -> str | None:
    return load_api_keys().get("gemini_api_key")


def ready_to_start(path: Path | None = None) -> bool:
    """Is there enough configuration to hold a conversation?"""
    try:
        data = json.loads(
            Path(path or PATHS.api_config_file).read_text(encoding="utf-8")
        )
        if not isinstance(data, dict) or not data.get("os_system"):
            return False
        # A key copied from another computer does not open here; treat it as
        # missing so setup asks for it instead of failing to connect.
        if config_secrets.revealed(data).get("gemini_api_key"):
            return True
        # Gemini is not mandatory when another model pipeline is configured.
        return get_provider_mode() == "pipeline" and bool(
            get_pipeline(get_provider_environment()).get("llm")
        )
    except Exception:
        return False


def is_configured() -> bool:
    key = get_gemini_key()
    return bool(key and len(key) > 15)


def get_assistant_name() -> str:
    """Return the configured assistant name, or 'JARVIS' if not set."""
    return load_api_keys().get("assistant_name", "JARVIS") or "JARVIS"


def get_user_name() -> str:
    """Return the configured user name for addressing."""
    return load_api_keys().get("user_name", "")


def get_ui_opacity() -> int:
    """Return the main-window opacity percentage, clamped to a readable range."""
    value = load_api_keys().get("ui_opacity", 100)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 100
    try:
        value = round(value)
    except (OverflowError, ValueError):
        return 100
    return max(60, min(100, value))


def get_ui_language() -> str:
    """Return a supported interface language, defaulting to English."""
    from memory.translations import LANGUAGES

    value = load_api_keys().get("ui_language", "en")
    return value if isinstance(value, str) and value in LANGUAGES else "en"


# ── How the windows of the desktop interface look ────────────────────────────

LOOK_CHOICES = {
    "theme": ("system", "light", "dark", "contrast"),
    "accent": ("cyan", "blue", "violet", "green", "orange", "pink"),
    "scale": (90, 100, 115, 130, 150),
    "folds": (False, True),
    "surface": ("glass", "solid"),
    "density": (60, 72, 85),
    "corners": ("round", "soft", "square"),
    "tint": ("neutral", "accent", "warm", "cool"),
    "offers": (False, True),
    "sounds": (False, True),
}
LOOK_DEFAULTS = {
    "theme": "system",
    "accent": "cyan",
    "scale": 100,
    "folds": False,
    "surface": "glass",
    "density": 72,
    "corners": "round",
    "tint": "neutral",
    "offers": True,
    "sounds": True,
}


def get_look() -> dict:
    """Return a complete look; anything unusable is as it was at first."""
    stored = load_api_keys().get("look")
    stored = stored if isinstance(stored, dict) else {}
    look = {}
    for name, first in LOOK_DEFAULTS.items():
        value = stored.get(name, first)
        usable = type(value) is type(first) and value in LOOK_CHOICES[name]
        look[name] = value if usable else first
    return look


def save_look(**change) -> None:
    for name, value in change.items():
        if value not in LOOK_CHOICES[name]:
            raise ValueError(f"Unsupported {name} of the look.")

    def update(data: dict) -> None:
        stored = data.get("look")
        data["look"] = {**(stored if isinstance(stored, dict) else {}), **change}

    _update_config(update)


def get_country_code() -> str:
    """Return the configured ISO 3166-1 alpha-2 country code, if any."""
    value = load_api_keys().get("country_code", "")
    value = str(value or "").strip().upper()
    return value if len(value) == 2 and value.isalpha() else ""


def get_os_system() -> str:
    """Return a supported OS identifier from config or detect the host OS."""
    aliases = {
        "windows": "windows",
        "win32": "windows",
        "win": "windows",
        "mac": "mac",
        "macos": "mac",
        "darwin": "mac",
        "linux": "linux",
    }
    configured = load_api_keys().get("os_system", "")
    normalized = aliases.get(str(configured or "").strip().casefold())
    if normalized:
        return normalized
    return {
        "windows": "windows",
        "darwin": "mac",
        "linux": "linux",
    }.get(platform.system().casefold(), "linux")


def get_camera_index() -> int | None:
    """Return a valid persisted camera index, or None for automatic choice."""
    value = load_api_keys().get("camera_index")
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and value >= 0:
        return value
    return None


def save_camera_index(index: int) -> int:
    """Persist a non-negative camera index through the atomic config writer."""
    if isinstance(index, bool) or not isinstance(index, int) or index < 0:
        raise ValueError("camera_index must be a non-negative integer")
    _patch_config(camera_index=index)
    return index


def save_country_code(country_code: str) -> None:
    """Persist a validated two-letter country/territory code."""
    value = str(country_code or "").strip().upper()
    if value and (len(value) != 2 or not value.isalpha()):
        raise ValueError("Country code must be a two-letter ISO code.")
    _save_flag("country_code", value)


def save_gemini_key(api_key: str) -> None:
    """Replace the user's Gemini API key without disturbing other settings."""
    value = str(api_key or "").strip()
    if not value:
        raise ValueError("Gemini API key cannot be empty.")
    _patch_config(gemini_api_key=sealed_gemini_key(value))


def clear_gemini_key() -> None:
    """Remove the stored Gemini key while preserving every other setting."""
    _update_config(lambda data: data.pop("gemini_api_key", None))


def save_ui_language(language: str) -> None:
    """Save a supported language without disturbing other settings."""
    from memory.translations import LANGUAGES

    value = str(language or "").strip().lower()
    if value not in LANGUAGES:
        raise ValueError(f"Unsupported UI language: {language}")
    _save_flag("ui_language", value)


# ── Local conversation recall ───────────────────────────────────────────────

CONVERSATION_MEMORY_DEFAULTS = {"enabled": False, "days": 90}


def get_conversation_memory() -> dict:
    raw = load_api_keys().get("conversation_memory", {})
    raw = raw if isinstance(raw, dict) else {}
    try:
        days = int(raw.get("days", CONVERSATION_MEMORY_DEFAULTS["days"]))
    except (TypeError, ValueError):
        days = CONVERSATION_MEMORY_DEFAULTS["days"]
    return {"enabled": bool(raw.get("enabled", False)), "days": max(1, min(3650, days))}


def save_conversation_memory(*, enabled=None, days=None) -> dict:
    current = get_conversation_memory()
    updates = dict(current)
    if enabled is not None:
        updates["enabled"] = bool(enabled)
    if days is not None:
        try:
            value = int(days)
        except (TypeError, ValueError):
            raise ValueError("days must be an integer") from None
        if not 1 <= value <= 3650:
            raise ValueError("days must be between 1 and 3650")
        updates["days"] = value
    _patch_config(conversation_memory=updates)
    return updates


# ── Presence ────────────────────────────────────────────────────────────────

PRESENCE_DEFAULTS = {"enabled": True, "away_minutes": 10, "greet": True}


def get_presence_settings() -> dict:
    """Return validated presence settings without mutating stored config."""
    raw = load_api_keys().get("presence", {})
    raw = raw if isinstance(raw, dict) else {}
    try:
        away_minutes = int(raw.get("away_minutes", PRESENCE_DEFAULTS["away_minutes"]))
    except (TypeError, ValueError):
        away_minutes = PRESENCE_DEFAULTS["away_minutes"]
    return {
        "enabled": bool(raw.get("enabled", PRESENCE_DEFAULTS["enabled"])),
        "away_minutes": max(1, min(240, away_minutes)),
        "greet": bool(raw.get("greet", PRESENCE_DEFAULTS["greet"])),
    }


def save_presence_settings(*, enabled=None, away_minutes=None, greet=None) -> dict:
    """Persist validated presence settings while preserving unrelated config."""
    current = get_presence_settings()
    updates = dict(current)
    if enabled is not None:
        updates["enabled"] = bool(enabled)
    if away_minutes is not None:
        try:
            minutes = int(away_minutes)
        except (TypeError, ValueError):
            raise ValueError("away_minutes must be an integer") from None
        if not 1 <= minutes <= 240:
            raise ValueError("away_minutes must be between 1 and 240")
        updates["away_minutes"] = minutes
    if greet is not None:
        updates["greet"] = bool(greet)
    _patch_config(presence=updates)
    return updates


def get_workspace_path() -> str:
    """Return the configured project folder if it still exists."""
    value = load_api_keys().get("workspace_path", "")
    if not isinstance(value, str) or not value.strip():
        return ""
    try:
        path = Path(value).expanduser().resolve()
    except (OSError, RuntimeError):
        return ""
    return str(path) if path.is_dir() else ""


def save_workspace_path(path: str) -> None:
    """Save an existing project directory as the active workspace."""
    value = str(path or "").strip()
    if not value:
        _save_flag("workspace_path", "")
        return
    try:
        resolved = Path(value).expanduser().resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise ValueError(f"Workspace folder is unavailable: {value}") from exc
    if not resolved.is_dir():
        raise ValueError(f"Workspace path is not a folder: {resolved}")
    _save_flag("workspace_path", str(resolved))


PROJECT_HISTORY_LIMIT = 20


def get_project_history() -> list[dict]:
    """Recent project paths, including missing folders, newest first.

    Missing or moved folders remain in history so the UI can mark them
    unavailable and let the user remove the stale entry deliberately.
    """
    raw = load_api_keys().get("project_history", [])
    if not isinstance(raw, list):
        return []
    result = []
    seen = set()
    for item in raw:
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            continue
        raw_path = item["path"].strip()
        if not raw_path:
            continue
        try:
            path = Path(raw_path).expanduser().resolve()
            normalized = str(path)
            name = str(item.get("name") or path.name or raw_path)
            available = path.is_dir()
        except (OSError, RuntimeError, ValueError):
            normalized = raw_path
            name = str(item.get("name") or Path(raw_path).name or raw_path)
            available = False
        if normalized in seen:
            continue
        seen.add(normalized)
        try:
            last_opened = float(item.get("last_opened") or 0)
        except (TypeError, ValueError):
            last_opened = 0.0
        result.append(
            {
                "path": normalized,
                "name": name,
                "last_opened": last_opened,
                "available": available,
            }
        )
    return result[:PROJECT_HISTORY_LIMIT]


def add_project_to_history(path: str) -> list[dict]:
    """Persist an opened project and make it the active workspace."""
    resolved = Path(path).expanduser().resolve(strict=True)
    if not resolved.is_dir():
        raise ValueError("Project path is not a directory.")
    now = time.time()
    history = [
        entry for entry in get_project_history() if entry["path"] != str(resolved)
    ]
    history.insert(
        0, {"path": str(resolved), "name": resolved.name, "last_opened": now}
    )
    history = history[:PROJECT_HISTORY_LIMIT]
    _patch_config(
        workspace_path=str(resolved), project_history=history, active_project_file=""
    )
    return history


def remove_project_from_history(path: str) -> list[dict]:
    resolved = str(Path(path).expanduser().resolve())
    history = [entry for entry in get_project_history() if entry["path"] != resolved]
    _patch_config(project_history=history)
    return history


def get_project_open_mode() -> str:
    """Return whether project files open internally or in the OS default app."""
    value = load_api_keys().get("project_open_mode", "jarvis")
    return value if value in ("jarvis", "external") else "jarvis"


def save_project_open_mode(mode: str) -> None:
    """Save the project file opener preference."""
    value = str(mode or "").strip().lower()
    if value not in ("jarvis", "external"):
        raise ValueError(f"Unsupported project file opener: {mode}")
    _save_flag("project_open_mode", value)


def get_active_project_file() -> str:
    """Return the last opened project file as a workspace-relative path."""
    value = load_api_keys().get("active_project_file", "")
    return value if isinstance(value, str) else ""


def save_active_project_file(path: str) -> None:
    """Save a project-relative active file path without allowing absolute paths."""
    value = str(path or "").strip()
    if value:
        # Config values may be moved between operating systems. Check both
        # path syntaxes so a Windows absolute/traversal path cannot slip
        # through validation performed on POSIX (or vice versa).
        posix_path = PurePosixPath(value.replace("\\", "/"))
        windows_path = PureWindowsPath(value)
        if (
            posix_path.is_absolute()
            or windows_path.is_absolute()
            or windows_path.drive
            or ".." in posix_path.parts
            or ".." in windows_path.parts
        ):
            raise ValueError(
                "Active project file must be a relative path inside the project."
            )
    _save_flag("active_project_file", value)


def save_assistant_config(assistant_name: str, user_name: str) -> None:
    """Persist assistant name and user name to config."""
    _patch_config(
        assistant_name=assistant_name.strip() or "JARVIS",
        user_name=user_name.strip(),
    )


# What he is like until the person chooses otherwise.
DEFAULT_PERSONALITY = "friendly"
DEFAULT_RESPONSE_STYLE = "concise"
ASSISTANT_STYLE = {
    "assistant_personality": ("professional", "friendly", "technical", "minimal"),
    "assistant_response_style": ("concise", "balanced", "detailed"),
    "assistant_custom_instructions": None,
}


def save_assistant_style(key: str, value: str) -> None:
    """Persist one of the preferences about how the assistant answers."""
    allowed = ASSISTANT_STYLE[key]
    if allowed is not None and value not in allowed:
        raise ValueError(f"Unsupported {key}: {value}")
    _patch_config(**{key: str(value).strip()[:1500]})


# ── Assistant voice ──────────────────────────────────────────────────────────
# Gemini Live prebuilt voices. Names are proper nouns — identical in every
# language, so this list is safe to show verbatim in any locale.
AVAILABLE_VOICES = ["Charon", "Puck", "Kore", "Fenrir", "Aoede"]
DEFAULT_VOICE = "Charon"


def get_voice() -> str:
    """Return the configured Live voice, falling back to the default if unset
    or if the stored value is not a voice we recognise."""
    v = load_api_keys().get("voice_name", DEFAULT_VOICE) or DEFAULT_VOICE
    return v if v in AVAILABLE_VOICES else DEFAULT_VOICE


def save_voice(voice_name: str) -> None:
    """Persist the chosen Live voice. Unknown names collapse to the default so a
    bad value can never reach the API and break the session."""
    v = (voice_name or "").strip()
    _patch_config(voice_name=v if v in AVAILABLE_VOICES else DEFAULT_VOICE)


WAKE_WORD_THRESHOLD_DEFAULT = 0.5


def get_wake_word_threshold() -> float:
    value = load_api_keys().get("wake_word_threshold", WAKE_WORD_THRESHOLD_DEFAULT)
    try:
        value = float(value)
    except (TypeError, ValueError):
        return WAKE_WORD_THRESHOLD_DEFAULT
    if not 0.1 <= value <= 0.95:
        return WAKE_WORD_THRESHOLD_DEFAULT
    return round(value, 2)


def save_wake_word_threshold(threshold: float) -> float:
    try:
        value = float(threshold)
    except (TypeError, ValueError):
        raise ValueError("Wake word threshold must be a number") from None
    if not 0.1 <= value <= 0.95:
        raise ValueError("Wake word threshold must be between 0.10 and 0.95")
    value = round(value, 2)
    _patch_config(wake_word_threshold=value)
    return value


def save_dashboard_https(enabled: bool) -> None:
    """Whether the phone dashboard is encrypted. Read when it starts."""
    _save_flag("dashboard_https", bool(enabled))


def get_plugins_system_enabled() -> bool:
    """Global opt-in for the optional plugin subsystem."""
    return bool(load_api_keys().get("plugins_system_enabled", True))


def save_plugins_system_enabled(enabled: bool) -> None:
    _save_flag("plugins_system_enabled", bool(enabled))


def get_typed_language_detection_enabled() -> bool:
    """Whether confident offline detection annotates typed requests."""
    return bool(load_api_keys().get("typed_language_detection", True))


def save_typed_language_detection_enabled(enabled: bool) -> None:
    _save_flag("typed_language_detection", bool(enabled))


def get_wake_word_enabled() -> bool:
    """Whether local wake-word gating is on (assistant sleeps until 'Hey Jarvis')."""
    return load_api_keys().get("wake_word_enabled", False)


def save_wake_word_enabled(enabled: bool) -> None:
    _patch_config(wake_word_enabled=bool(enabled))


def get_wake_words() -> str:
    """What wakes JARVIS: "hey" (Hey Jarvis), "own" (recorded words) or "both"."""
    words = load_api_keys().get("wake_words", "hey")
    return words if words in ("hey", "own", "both") else "hey"


def save_wake_words(words: str) -> None:
    if words not in ("hey", "own", "both"):
        raise ValueError("Unknown wake words")
    _patch_config(wake_words=words)


def get_wake_sleep_seconds() -> int:
    """How long JARVIS stays awake without speech; 0 means until told to sleep."""
    value = load_api_keys().get("wake_sleep_seconds", 120)
    if isinstance(value, bool) or not isinstance(value, int):
        return 120
    return value if value == 0 or 15 <= value <= 3600 else 120


def save_wake_sleep_seconds(seconds: int) -> None:
    if seconds != 0 and not 15 <= seconds <= 3600:
        raise ValueError("Between 15 seconds and an hour, or 0")
    _patch_config(wake_sleep_seconds=int(seconds))


def get_push_to_talk_enabled() -> bool:
    """Hold-a-key-to-speak. When on, the mic is closed unless the chord is held."""
    return load_api_keys().get("push_to_talk_enabled", False)


def get_talk_over() -> bool:
    """Whether JARVIS gives way when somebody speaks while he does.

    Off until switched on: in a real room noise stopped him again and again."""
    return load_api_keys().get("talk_over") is True


def save_talk_over(enabled: bool) -> None:
    _save_flag("talk_over", enabled)


def save_push_to_talk_enabled(enabled: bool) -> None:
    _save_flag("push_to_talk_enabled", enabled)


HUD_STYLES = ("core", "orbital")


def get_hud_style() -> str:
    """Which non-face centrepiece the HUD draws."""
    v = str(load_api_keys().get("hud_style", "core")).strip().lower()
    return v if v in HUD_STYLES else "core"


def save_hud_style(style: str) -> None:
    s = str(style or "").strip().lower()
    _save_flag("hud_style", s if s in HUD_STYLES else "core")


# ── Live-session tuning ──────────────────────────────────────────────────────
# Everything here is optional and has a working default, so an untouched
# config behaves exactly like a configured one. Each value is also a way out:
# if a future model dislikes one of these, set it back and nothing else changes.


def get_thinking_enabled() -> bool:
    """Whether the Live model may spend tokens thinking before it answers.

    Off by default. A voice assistant is judged on how fast it starts talking,
    and the reasoning that actually needs deliberation in this app is delegated
    to the planning tools, which run on a separate non-Live model.
    """
    return bool(load_api_keys().get("thinking_enabled", False))


def save_thinking_enabled(enabled: bool) -> None:
    _save_flag("thinking_enabled", enabled)


def get_turn_tuning() -> dict:
    """How eagerly the server decides you have stopped speaking.

    OFF by default, and that default was earned. Cutting turns shorter looks
    like a free speed win and is not: proactive audio has to judge whether an
    utterance was even addressed to the assistant, and a turn clipped early
    gives it less to judge, so it stays quiet — and the reply to your first
    sentence only arrives once your second one has given it enough context.
    That reads as the assistant being a turn behind, which is far worse than
    the fraction of a second the tuning saves.

    Turn it on with "turn_tuning": {"enabled": true} if your own microphone and
    speaking pace suit it. `silence_ms` is the one that is felt: the pause the
    server sits through before accepting your turn is over.
    """
    cfg = load_api_keys().get("turn_tuning")
    cfg = cfg if isinstance(cfg, dict) else {}

    def _int(key, default, lo, hi):
        try:
            return max(lo, min(hi, int(cfg.get(key, default))))
        except (TypeError, ValueError):
            return default

    return {
        "enabled": bool(cfg.get("enabled", False)),
        "silence_ms": _int("silence_ms", 550, 200, 3000),
        "prefix_ms": _int("prefix_ms", 150, 0, 1000),
        # "high" = quicker to decide speech has ended.
        "end_sensitivity": str(cfg.get("end_sensitivity", "high")).lower(),
        "start_sensitivity": str(cfg.get("start_sensitivity", "default")).lower(),
    }


def save_turn_tuning(values: dict) -> None:
    def merge(data: dict) -> None:
        cur = data.get("turn_tuning")
        cur = dict(cur) if isinstance(cur, dict) else {}
        cur.update(values or {})
        data["turn_tuning"] = cur

    _update_config(merge)


def get_proactive_audio_enabled() -> bool:
    """Whether the model gets to decide an utterance was not aimed at it and
    stay quiet.

    On by default — it is what stops the assistant answering the room. But it
    is also the first thing to switch off if replies ever seem to arrive a turn
    late: what looks like lag is usually the model having judged your previous
    sentence as not addressed to it, and only changing its mind once the next
    one arrives.
    """
    return bool(load_api_keys().get("proactive_audio", True))


def save_proactive_audio_enabled(enabled: bool) -> None:
    _save_flag("proactive_audio", enabled)


MEDIA_RESOLUTIONS = ("default", "low", "medium", "high")


def get_live_model() -> str:
    """Which of the Gemini Live models holds the conversation: a key of
    core.gemini.LIVE_CHOICES."""
    from core.gemini import LIVE_CHOICES

    v = str(load_api_keys().get("live_model", ""))
    return v if v in LIVE_CHOICES else "gemini-4-live"


def save_live_model(value: str) -> None:
    from core.gemini import LIVE_CHOICES

    _patch_config(live_model=value if value in LIVE_CHOICES else "gemini-4-live")


def get_media_resolution() -> str:
    """How finely the model tokenises the screenshots and camera frames it is
    sent. 'medium' keeps on-screen text readable at a fraction of the tokens a
    full-resolution frame costs; 'low' is cheaper still but starts losing small
    text, which is most of what screen captures are for."""
    v = str(load_api_keys().get("media_resolution", "medium")).strip().lower()
    return v if v in MEDIA_RESOLUTIONS else "medium"


def save_media_resolution(value: str) -> None:
    v = str(value or "").strip().lower()
    _save_flag("media_resolution", v if v in MEDIA_RESOLUTIONS else "medium")


def _save_flag(key: str, value) -> None:
    """Read-modify-write one key without disturbing the rest of the config."""
    _patch_config(**{key: bool(value) if isinstance(value, bool) else value})


CURSOR_STYLES = ("halo", "orb", "reticle", "dot")
CURSOR_SIZES = (18, 24, 32, 40)
CURSOR_HOTKEYS = ("Ctrl+Shift+Space", "Ctrl+Alt+J", "Ctrl+Shift+J")
REGION_HOTKEYS = ("Ctrl+Alt+R", "Ctrl+Shift+R", "Ctrl+Shift+X")
CURSOR_MENU_ACTIONS = (
    "microphone",
    "ask",
    "attach",
    "summarize",
    "explain",
    "translate",
    "fix",
    "screen",
    "interrupt",
    "settings",
)
DEFAULT_CURSOR_MENU_ACTIONS = (
    "microphone",
    "ask",
    "attach",
    "summarize",
    "explain",
    "translate",
    "fix",
    "screen",
    "interrupt",
    "settings",
)


def get_computer_control() -> dict:
    """The person's choice, Off, Ask or On (memory/computer_control)."""
    return computer_control.read(load_api_keys())


def save_computer_control(choice: str, minutes: int | str = 15) -> None:
    _patch_config(**computer_control.chosen(choice, minutes))


def get_computer_access_settings() -> dict[str, str | int | float]:
    """The same choice in the words that the checks in the code use."""
    control = get_computer_control()
    level = {"on": "full"}.get(control["choice"], "approve")
    return {
        "mode": "chat" if control["choice"] == "off" else "agent",
        "access_level": "ask" if control["every_action"] else level,
        "always": control["always"],
        "expires_at": control["expires_at"],
        "remaining_seconds": control["remaining_seconds"],
    }


def _computer_control_backup() -> Path:
    return CONFIG_DIR / "backups" / "computer-control-before.json"


def migrate_computer_control() -> bool:
    """Write the one setting that replaces the old ones. True if changed.

    Runs once at start-up. The old values are copied first and also stay where
    they are. Until this has worked they are translated at every reading, so a
    failure changes nothing about what is allowed.
    """
    if not any(key in _read_raw_config() for key in computer_control.OLD_KEYS):
        return False
    changed = []

    def convert(data: dict) -> None:
        if "computer_control" not in data:
            computer_control.back_up(data, _computer_control_backup())
            data.update(computer_control.from_old(data, time.time()))
            changed.append(True)

    _update_config(convert)
    return bool(changed)


def restore_old_computer_control() -> bool:
    """The way back, before returning to an older JARVIS. True if restored."""
    file = _computer_control_backup()
    if not file.exists():
        return False
    _update_config(lambda data: computer_control.restore(data, file))
    return True


def get_cursor_assistant_settings() -> dict:
    cfg = load_api_keys().get("cursor_assistant")
    cfg = cfg if isinstance(cfg, dict) else {}
    style = str(cfg.get("style", "halo")).lower()
    try:
        size = int(cfg.get("size", 24))
    except (TypeError, ValueError):
        size = 24
    actions = cfg.get("menu_actions", DEFAULT_CURSOR_MENU_ACTIONS)
    if not isinstance(actions, list):
        actions = list(DEFAULT_CURSOR_MENU_ACTIONS)
    actions = list(
        dict.fromkeys(action for action in actions if action in CURSOR_MENU_ACTIONS)
    )
    return {
        "enabled": bool(cfg.get("enabled", True)),
        "cursor_visible": bool(cfg.get("cursor_visible", True)),
        "style": style if style in CURSOR_STYLES else "halo",
        "size": size if size in CURSOR_SIZES else 24,
        "hotkey": (
            cfg.get("hotkey", CURSOR_HOTKEYS[0])
            if cfg.get("hotkey", CURSOR_HOTKEYS[0]) in CURSOR_HOTKEYS
            else CURSOR_HOTKEYS[0]
        ),
        "region_hotkey": (
            cfg.get("region_hotkey", REGION_HOTKEYS[0])
            if cfg.get("region_hotkey", REGION_HOTKEYS[0]) in REGION_HOTKEYS
            else REGION_HOTKEYS[0]
        ),
        "menu_actions": actions,
    }


def save_cursor_assistant_settings(values: dict) -> None:
    values = values if isinstance(values, dict) else {}
    current = load_api_keys().get("cursor_assistant")
    current = dict(current) if isinstance(current, dict) else {}
    if "enabled" in values:
        current["enabled"] = bool(values["enabled"])
    if "cursor_visible" in values:
        current["cursor_visible"] = bool(values["cursor_visible"])
    if "style" in values:
        style = str(values["style"]).lower()
        current["style"] = style if style in CURSOR_STYLES else "halo"
    if "size" in values:
        try:
            size = int(values["size"])
        except (TypeError, ValueError):
            size = 24
        current["size"] = size if size in CURSOR_SIZES else 24
    if "hotkey" in values:
        hotkey = str(values["hotkey"])
        current["hotkey"] = hotkey if hotkey in CURSOR_HOTKEYS else CURSOR_HOTKEYS[0]
    if "region_hotkey" in values:
        hotkey = str(values["region_hotkey"])
        current["region_hotkey"] = (
            hotkey if hotkey in REGION_HOTKEYS else REGION_HOTKEYS[0]
        )
    if "menu_actions" in values:
        actions = values["menu_actions"]
        if not isinstance(actions, (list, tuple, set)):
            actions = DEFAULT_CURSOR_MENU_ACTIONS
        current["menu_actions"] = list(
            dict.fromkeys(action for action in actions if action in CURSOR_MENU_ACTIONS)
        )
    _patch_config(cursor_assistant=current)


def get_computer_permissions() -> dict[str, bool]:
    """What the code may do at the moment. Follows from the one choice."""
    return computer_control.capabilities(load_api_keys())


def get_computer_safety_settings() -> dict:
    """Read microphone gating and per-application scoping safeguards."""
    cfg = load_api_keys().get("computer_safety", {})
    cfg = cfg if isinstance(cfg, dict) else {}
    mode = str(cfg.get("application_rule_mode", "blocklist") or "blocklist").lower()
    if mode not in {"blocklist", "allowlist"}:
        mode = "blocklist"
    apps = cfg.get("applications", [])
    if isinstance(apps, str):
        apps = re.split(r"[,;\n]", apps)
    if not isinstance(apps, (list, tuple, set)):
        apps = []
    return {
        "microphone_during_screen_actions": bool(
            cfg.get("microphone_during_screen_actions", True)
        ),
        "application_rules_enabled": bool(cfg.get("application_rules_enabled", False)),
        "application_rule_mode": mode,
        "applications": list(
            dict.fromkeys(
                str(value).strip()[:120] for value in apps if str(value).strip()
            )
        )[:64],
    }


def save_computer_safety_settings(values: dict) -> None:
    """Persist only known safeguards, preserving unrelated settings."""
    values = values if isinstance(values, dict) else {}
    current = load_api_keys().get("computer_safety", {})
    current = dict(current) if isinstance(current, dict) else {}
    if "microphone_during_screen_actions" in values:
        current["microphone_during_screen_actions"] = bool(
            values["microphone_during_screen_actions"]
        )
    if "application_rules_enabled" in values:
        current["application_rules_enabled"] = bool(values["application_rules_enabled"])
    if "application_rule_mode" in values:
        mode = str(values["application_rule_mode"] or "").strip().lower()
        if mode in {"blocklist", "allowlist"}:
            current["application_rule_mode"] = mode
    if "applications" in values:
        apps = values["applications"]
        if isinstance(apps, str):
            apps = re.split(r"[,;\n]", apps)
        if not isinstance(apps, (list, tuple, set)):
            apps = []
        current["applications"] = list(
            dict.fromkeys(
                str(value).strip()[:120] for value in apps if str(value).strip()
            )
        )[:64]
    _patch_config(computer_safety=current)


def get_brief_enabled() -> bool:
    return load_api_keys().get("morning_brief_enabled", True)


def save_brief_enabled(enabled: bool) -> None:
    _patch_config(morning_brief_enabled=bool(enabled))


# ── Audio devices ────────────────────────────────────────────────────────────
# Stored as device NAMES, not sounddevice indices. Indices shift every time a
# USB device is plugged in or removed, so a saved index silently starts pointing
# at a different microphone. The empty string means "system default", which is
# both the factory setting and what an unresolvable saved device falls back to —
# so unplugging a headset degrades to the built-in speakers instead of crashing.


def _patch_config(**fields) -> None:
    """Read-modify-write one or more keys in api_keys.json.

    Every setter in this file open-coded this. Collapsing it here means a new
    setting is one line, and there is one place where a corrupt config file is
    handled instead of nine."""
    _update_config(lambda data: data.update(fields))


def update_settings(values: dict) -> None:
    """Several settings in one write, so that a reader never sees half of them."""
    _update_config(lambda data: data.update(values))


def _update_config(update, *, protect: bool = True) -> dict:
    ensure_config_dir()
    previous = {}

    def migrate_and_update(data: dict) -> None:
        previous.update(copy.deepcopy(data))
        _migrate_config(data)
        update(data)
        if protect:
            _seal_provider_keys(data, previous)
        _migrate_config(data)

    saved = update_json(CONFIG_FILE, migrate_and_update)
    missing = object()
    changed_keys = frozenset(
        key
        for key in previous.keys() | saved.keys()
        if previous.get(key, missing) != saved.get(key, missing)
    )
    _notify_config_change(changed_keys)
    return saved


def get_input_device() -> str:
    """Microphone device name, or '' for the system default."""
    return (load_api_keys().get("input_device", "") or "").strip()


def save_input_device(name: str) -> None:
    _patch_config(input_device=(name or "").strip())


def get_output_device() -> str:
    """Speaker device name, or '' for the system default."""
    return (load_api_keys().get("output_device", "") or "").strip()


def save_output_device(name: str) -> None:
    _patch_config(output_device=(name or "").strip())


def update_config(**fields) -> None:
    """Store the settings of another module, such as `core/cameras.py`."""
    _patch_config(**fields)


# ── Built-in clap listener ───────────────────────────────────────────────────
CLAP_LISTENER_DEFAULTS = {
    "claps": 2,
    "sensitivity": "normal",
    "level": None,
    "notify_heard": False,
    "greet": True,
}

# Previous public constant retained for third-party extensions.
CLAP_LAUNCHER_DEFAULTS = CLAP_LISTENER_DEFAULTS


def _normalize_clap_listener(raw: dict | None) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    settings = dict(CLAP_LISTENER_DEFAULTS)

    try:
        claps = int(raw.get("claps", settings["claps"]))
    except (TypeError, ValueError):
        claps = settings["claps"]
    settings["claps"] = claps if claps in (1, 2) else 2

    sensitivity = str(raw.get("sensitivity", settings["sensitivity"])).lower()
    settings["sensitivity"] = (
        sensitivity if sensitivity in ("low", "normal", "high") else "normal"
    )

    level = raw.get("level")
    try:
        level = float(level) if level is not None else None
    except (TypeError, ValueError):
        level = None
    settings["level"] = level if level is not None and 0.0 < level <= 1.0 else None
    settings["notify_heard"] = bool(raw.get("notify_heard", False))
    settings["greet"] = bool(raw.get("greet", True))
    return settings


def get_clap_listener() -> dict:
    """Read current listener settings from clap-listener storage."""
    raw = read_clap_launcher()
    return _normalize_clap_listener(raw)


def save_clap_listener(**updates) -> dict:
    """Persist current listener settings."""
    current = get_clap_listener()
    unknown = set(updates) - set(CLAP_LISTENER_DEFAULTS)
    if unknown:
        raise ValueError(
            f"Unknown clap-listener settings: {', '.join(sorted(unknown))}"
        )

    for key, value in updates.items():
        if key == "claps":
            try:
                value = int(value)
            except (TypeError, ValueError) as exc:
                raise ValueError("claps must be 1 or 2") from exc
            if value not in (1, 2):
                raise ValueError("claps must be 1 or 2")
        elif key == "sensitivity":
            value = str(value).lower()
            if value not in ("low", "normal", "high"):
                raise ValueError("sensitivity must be low, normal, or high")
        elif key == "level":
            if value is not None:
                value = float(value)
                if not 0.0 < value <= 1.0:
                    raise ValueError("level must be between 0 and 1")
        elif key in ("notify_heard", "greet"):
            value = bool(value)
        current[key] = value

    write_clap_launcher(current)
    return current


# Compatibility aliases for callers using the previous helper names.
def get_clap_launcher() -> dict:
    return get_clap_listener()


def save_clap_launcher(**updates) -> dict:
    return save_clap_listener(**updates)


def get_plugins_subsystem_enabled() -> bool:
    """Global optional-plugin switch. Built-in actions are unaffected."""
    value = load_api_keys().get("plugins_subsystem_enabled", True)
    return value if isinstance(value, bool) else True


def save_plugins_subsystem_enabled(enabled: bool) -> None:
    """Enable/disable plugin discovery and execution without affecting actions."""
    _patch_config(plugins_subsystem_enabled=bool(enabled))


def get_plugin_enabled(plugin_name: str) -> bool:
    """Plugins are enabled by default the moment they're discovered (opt-out model)."""
    return load_api_keys().get("plugins_enabled", {}).get(plugin_name, True)


# ── Per-plugin settings ("tokens" / connection details) ───────────────────────
# Generic store so a plugin can declare its own config fields (PLUGIN_SETTINGS)
# and the settings UI renders + persists them WITHOUT any core edit — keeping the
# drop-in model intact. Values live under plugin_config[<namespace>][<key>].
# A namespace defaults to the plugin name, but a suite of plugins (e.g. the
# several printer plugins) can share ONE namespace.
def get_plugin_config(namespace: str) -> dict:
    """All stored values for a namespace (empty dict if none set yet)."""
    if namespace == "obsidian_vault":
        if not OBSIDIAN_CONFIG_FILE.exists():
            return {}
        try:
            values = json.loads(OBSIDIAN_CONFIG_FILE.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            return {}
        if not isinstance(values, dict):
            return {}
        return {key: values[key] for key in OBSIDIAN_CONFIG_KEYS if key in values}
    cfg = load_api_keys().get("plugin_config")
    val = cfg.get(namespace) if isinstance(cfg, dict) else None
    return dict(val) if isinstance(val, dict) else {}


def get_plugin_setting(namespace: str, key: str, default=None):
    """A single value from a namespace, or `default` if unset."""
    return get_plugin_config(namespace).get(key, default)


def save_plugin_config(namespace: str, values: dict) -> None:
    """Merge `values` into a namespace's stored config (read-modify-write, like
    every other helper here). Only the provided keys are touched."""
    if namespace == "obsidian_vault":
        safe_values = {
            key: value for key, value in values.items() if key in OBSIDIAN_CONFIG_KEYS
        }

        def merge_obsidian(data: dict) -> None:
            data.update(safe_values)

        update_json(OBSIDIAN_CONFIG_FILE, merge_obsidian)
        return

    def merge(data: dict) -> None:
        pc = data.get("plugin_config")
        pc = dict(pc) if isinstance(pc, dict) else {}
        cur = pc.get(namespace)
        cur = dict(cur) if isinstance(cur, dict) else {}
        cur.update(values)
        pc[namespace] = cur
        data["plugin_config"] = pc

    _update_config(merge)


def save_plugin_enabled(plugin_name: str, enabled: bool) -> None:
    def merge(data: dict) -> None:
        plugins_cfg = data.get("plugins_enabled")
        plugins_cfg = dict(plugins_cfg) if isinstance(plugins_cfg, dict) else {}
        plugins_cfg[plugin_name] = bool(enabled)
        data["plugins_enabled"] = plugins_cfg

    _update_config(merge)


def save_skill_enabled(skill_id: str, enabled: bool) -> None:
    def merge(data: dict) -> None:
        chosen = data.get("skills_enabled")
        chosen = dict(chosen) if isinstance(chosen, dict) else {}
        chosen[skill_id] = bool(enabled)
        data["skills_enabled"] = chosen

    _update_config(merge)


# ── Providers: local STT/LLM/TTS and non-Gemini APIs ─────────────────────────
# Stored here rather than in a file of their own, for the same reason plugin
# settings are: one config to back up, one already in .gitignore, one place a
# user knows to look.
#
# The important property is what happens when nobody has configured anything.
# `get_provider_mode()` returns "gemini" on a config that has never heard of
# providers, and every caller checks that BEFORE importing the providers
# package — so an ordinary install never executes a line of it. This is the
# whole basis of the claim that the folder costs nothing when unused.
PROVIDER_MODE_GEMINI = "gemini"  # integrated online conversation
PROVIDER_MODE_PIPELINE = "pipeline"  # configurable voice/model/voice stack
PROVIDER_ENVIRONMENTS = ("online", "offline")
PROVIDER_SELECTIONS = ("online", "offline", "auto")
_LOCAL_CATALOG_IDS = frozenset(
    {
        "ollama",
        "lmstudio",
        "llamacpp",
        "vllm",
        "jan",
        "atomic_chat",
        "custom_local",
        "local",
        "piper",
        "system",
    }
)


GEMINI_TEXT_ADDRESS = "https://generativelanguage.googleapis.com/v1beta/openai"


def get_providers() -> dict:
    """The whole providers block, or an empty dict."""
    val = load_api_keys().get("providers")
    return dict(val) if isinstance(val, dict) else {}


def _legacy_provider_environment(block: dict) -> str:
    """Infer the environment used by legacy configs that stored one pipeline."""
    mode = str(block.get("mode", PROVIDER_MODE_GEMINI) or "").strip().lower()
    if mode != PROVIDER_MODE_PIPELINE:
        return "online"

    pipeline = block.get("pipeline")
    pipeline = pipeline if isinstance(pipeline, dict) else {}
    creds = block.get("creds")
    creds = creds if isinstance(creds, dict) else {}

    llm_id = str(pipeline.get("llm") or "").strip()
    llm_cfg = creds.get(llm_id)
    llm_cfg = llm_cfg if isinstance(llm_cfg, dict) else {}
    catalog_id = str(llm_cfg.get("catalog") or "").strip().lower()
    if catalog_id in _LOCAL_CATALOG_IDS:
        return "offline"

    stt_id = str(pipeline.get("stt") or "").strip()
    stt_cfg = creds.get(stt_id)
    stt_cfg = stt_cfg if isinstance(stt_cfg, dict) else {}
    if str(stt_cfg.get("backend") or "").strip().lower() == "local":
        return "offline"

    if str(pipeline.get("tts") or "").strip().lower() in {"piper", "system_tts"}:
        return "offline"
    return "online"


def get_provider_selection() -> str:
    """Return the requested runtime policy: online, offline or auto."""
    block = get_providers()
    value = str(block.get("selection") or "").strip().lower()
    if value in PROVIDER_SELECTIONS:
        return value
    # Migrate installations that only stored the former two-state environment.
    legacy = str(block.get("environment") or "").strip().lower()
    return (
        legacy
        if legacy in PROVIDER_ENVIRONMENTS
        else _legacy_provider_environment(block)
    )


def get_provider_environment() -> str:
    """Return the currently resolved runtime environment, not the Auto policy."""
    block = get_providers()
    selection = get_provider_selection()
    if selection in PROVIDER_ENVIRONMENTS:
        return selection
    value = str(block.get("environment") or "").strip().lower()
    if value in PROVIDER_ENVIRONMENTS:
        return value
    return _legacy_provider_environment(block)


def resolve_provider_environment(
    selection: str,
    *,
    online_available: bool,
    offline_ready: bool,
) -> str:
    """Resolve a user's Online/Offline/Auto choice without performing I/O."""
    value = str(selection or "").strip().lower()
    if value == "online":
        return "online"
    if value == "offline":
        return "offline"
    if value != "auto":
        raise ValueError(f"Unsupported AI environment selection: {selection}")
    if online_available or not offline_ready:
        return "online"
    return "offline"


def get_online_provider_mode() -> str:
    """Return the online engine: integrated Gemini Live or a configurable stack."""
    block = get_providers()
    mode = (
        str(
            block.get("online_mode")
            or (block.get("mode") if get_provider_environment() == "online" else "")
            or PROVIDER_MODE_GEMINI
        )
        .strip()
        .lower()
    )
    return (
        mode
        if mode in (PROVIDER_MODE_GEMINI, PROVIDER_MODE_PIPELINE)
        else PROVIDER_MODE_GEMINI
    )


def get_provider_mode() -> str:
    """Runtime engine for the currently selected Online/Offline environment."""
    if get_provider_environment() == "offline":
        return PROVIDER_MODE_PIPELINE
    return get_online_provider_mode()


def get_provider_config(
    provider_id: str,
    environment: str | None = None,
) -> dict:
    """Return settings from one environment, falling back to legacy shared data."""
    block = get_providers()
    target = str(environment or get_provider_environment()).strip().lower()
    if target not in PROVIDER_ENVIRONMENTS:
        target = get_provider_environment()

    scoped = block.get(f"creds_{target}")
    value = scoped.get(provider_id) if isinstance(scoped, dict) else None
    if isinstance(value, dict):
        return _opened(provider_id, value)

    # Read-only fallback for configurations created before profile separation.
    legacy = block.get("creds")
    value = legacy.get(provider_id) if isinstance(legacy, dict) else None
    return _opened(provider_id, value) if isinstance(value, dict) else {}


def _opened(provider_id: str, values: dict) -> dict:
    """A copy with the key usable. Whoever saves it back has it sealed again."""
    field = config_secrets.PROVIDER_FIELD
    if not values.get(field):
        # One key serves Gemini by voice and as a text model. It goes to the
        # address of Google only, whatever else is written there.
        if (
            values.get("catalog") == "gemini"
            and str(values.get("base_url") or "").rstrip("/") == GEMINI_TEXT_ADDRESS
            and (key := get_gemini_key())
        ):
            return {**values, field: key}
        return dict(values)
    key = config_secrets.open_value(
        config_secrets.provider_name(provider_id), values[field]
    )
    return {**values, field: key}


def merge_provider_catalog_defaults(
    current_values: dict,
    preset_values: dict,
    catalog_id: str,
) -> dict:
    """Fill missing catalog defaults without overwriting edited or stored values."""
    merged = dict(preset_values or {})
    merged.update(current_values or {})
    if catalog_id:
        merged["catalog"] = str(catalog_id)
    return merged


def get_pipeline(environment: str | None = None) -> dict:
    """Provider slots for one environment, without overwriting the other mode."""
    block = get_providers()
    target = str(environment or get_provider_environment()).strip().lower()
    if target not in PROVIDER_ENVIRONMENTS:
        target = get_provider_environment()

    value = block.get(f"pipeline_{target}")
    if isinstance(value, dict):
        return dict(value)

    # Compatibility path for installations created before Online and Offline
    # had separate provider selections.
    legacy = block.get("pipeline")
    if isinstance(legacy, dict) and target == _legacy_provider_environment(block):
        return dict(legacy)
    return {}


def get_sidecar_provider() -> str:
    """Optional cloud fallback for background requests while using Gemini Live."""
    return str(get_providers().get("sidecar", "") or "").strip()


def _patch_providers(**fields) -> None:
    p = get_providers()
    p.update(fields)
    _patch_config(providers=p)


def save_provider_environment(environment: str) -> None:
    """Persist an explicit runtime selection and its current active environment."""
    value = str(environment or "").strip().lower()
    if value not in PROVIDER_ENVIRONMENTS:
        raise ValueError(f"Unsupported AI environment: {environment}")
    _patch_providers(environment=value, selection=value)


def save_provider_selection(selection: str) -> None:
    """Persist Online, Offline or Auto. Auto resolves itself when it connects."""
    value = str(selection or "").strip().lower()
    if value == "auto":
        _patch_providers(selection=value)
    else:
        save_provider_environment(value)


def save_provider_runtime_environment(environment: str) -> None:
    """Update Auto's last resolved environment without changing the user's policy."""
    value = str(environment or "").strip().lower()
    if value not in PROVIDER_ENVIRONMENTS:
        raise ValueError(f"Unsupported runtime AI environment: {environment}")
    _patch_providers(environment=value)


def save_provider_mode(mode: str) -> None:
    """Legacy single-mode API: selecting an engine activates its Online profile.

    New UI code should use save_providers(environment=..., online_mode=...)
    when it needs to update profiles without changing the active environment.
    """
    value = str(mode or "").strip().lower()
    if value not in (PROVIDER_MODE_GEMINI, PROVIDER_MODE_PIPELINE):
        value = PROVIDER_MODE_GEMINI
    _patch_providers(
        environment="online",
        selection="online",
        mode=value,
        online_mode=value,
    )


def save_provider_config(
    provider_id: str,
    values: dict,
    environment: str | None = None,
) -> None:
    """Merge provider settings into the Online or Offline profile only."""
    target = str(environment or get_provider_environment()).strip().lower()
    if target not in PROVIDER_ENVIRONMENTS:
        target = get_provider_environment()

    p = get_providers()
    key = f"creds_{target}"
    creds = p.get(key)
    creds = dict(creds) if isinstance(creds, dict) else {}
    current = creds.get(provider_id)
    if not isinstance(current, dict):
        legacy = p.get("creds")
        legacy_value = legacy.get(provider_id) if isinstance(legacy, dict) else None
        current = dict(legacy_value) if isinstance(legacy_value, dict) else {}
    else:
        current = dict(current)

    current.update(values or {})
    creds[provider_id] = current
    p[key] = creds
    _patch_config(providers=p)


def save_pipeline(
    stt: str = None,
    llm: str = None,
    tts: str = None,
    environment: str | None = None,
) -> None:
    """Save provider slots for the selected environment only."""
    target = str(environment or get_provider_environment()).strip().lower()
    if target not in PROVIDER_ENVIRONMENTS:
        target = get_provider_environment()

    block = get_providers()
    key = f"pipeline_{target}"
    pipeline = block.get(key)
    if not isinstance(pipeline, dict):
        pipeline = get_pipeline(target)
    else:
        pipeline = dict(pipeline)
    for slot, value in (("stt", stt), ("llm", llm), ("tts", tts)):
        if value is not None:
            pipeline[slot] = str(value).strip()

    block[key] = pipeline
    block["pipeline"] = dict(pipeline)  # legacy readers see the active environment
    block["environment"] = target
    _patch_config(providers=block)


def save_sidecar_provider(provider_id: str) -> None:
    _patch_providers(sidecar=(provider_id or "").strip())


def get_sidecar_first() -> bool:
    return bool(get_providers().get("sidecar_first", False))


def save_sidecar_first(enabled: bool) -> None:
    _patch_providers(sidecar_first=bool(enabled))


def save_providers(
    mode: str = None,
    pipeline: dict = None,
    creds: dict = None,
    sidecar: str = None,
    sidecar_first: bool = None,
    environment: str = None,
    online_mode: str = None,
    pipelines: dict = None,
    selection: str = None,
) -> None:
    """Persist one environment's engine, slots and credentials in one write.

    The pipeline argument remains the active-environment alias for older
    callers. Explicit pipeline_online and pipeline_offline keys retain both
    selections.
    """

    def merge(data: dict) -> None:
        block = data.get("providers")
        block = dict(block) if isinstance(block, dict) else {}

        active_environment = (
            str(
                environment
                or block.get("environment")
                or _legacy_provider_environment(block)
            )
            .strip()
            .lower()
        )
        if active_environment not in PROVIDER_ENVIRONMENTS:
            active_environment = "online"
        block["environment"] = active_environment
        selected_mode = str(selection or block.get("selection") or "").strip().lower()
        if selected_mode in PROVIDER_SELECTIONS:
            block["selection"] = selected_mode
        elif not block.get("selection"):
            block["selection"] = active_environment

        if online_mode is not None:
            candidate = str(online_mode).strip().lower()
            block["online_mode"] = (
                candidate
                if candidate in (PROVIDER_MODE_GEMINI, PROVIDER_MODE_PIPELINE)
                else PROVIDER_MODE_GEMINI
            )
        elif mode is not None and active_environment == "online":
            candidate = str(mode).strip().lower()
            block["online_mode"] = (
                candidate
                if candidate in (PROVIDER_MODE_GEMINI, PROVIDER_MODE_PIPELINE)
                else PROVIDER_MODE_GEMINI
            )

        if mode is not None and active_environment == "online":
            block["mode"] = block.get("online_mode", PROVIDER_MODE_GEMINI)
        elif active_environment == "offline":
            block["mode"] = PROVIDER_MODE_PIPELINE

        if pipelines is not None:
            for target, values in (pipelines or {}).items():
                target = str(target or "").strip().lower()
                if target not in PROVIDER_ENVIRONMENTS or not isinstance(values, dict):
                    continue
                key = f"pipeline_{target}"
                current = block.get(key)
                current = dict(current) if isinstance(current, dict) else {}
                current.update({k: str(v or "").strip() for k, v in values.items()})
                block[key] = current

        if pipeline is not None:
            target_key = f"pipeline_{active_environment}"
            current = block.get(target_key)
            current = dict(current) if isinstance(current, dict) else {}
            current.update({k: str(v or "").strip() for k, v in pipeline.items()})
            block[target_key] = current

        active_pipeline = block.get(f"pipeline_{active_environment}")
        if isinstance(active_pipeline, dict):
            block["pipeline"] = dict(active_pipeline)

        if creds is not None:
            # Credentials follow the same Online/Offline boundary as pipelines.
            # The legacy shared map remains a read-only fallback for old configs.
            credentials_key = f"creds_{active_environment}"
            store = block.get(credentials_key)
            store = dict(store) if isinstance(store, dict) else {}
            legacy_store = block.get("creds")
            legacy_store = legacy_store if isinstance(legacy_store, dict) else {}
            for pid, values in (creds or {}).items():
                one = store.get(pid)
                if not isinstance(one, dict):
                    legacy_value = legacy_store.get(pid)
                    one = dict(legacy_value) if isinstance(legacy_value, dict) else {}
                else:
                    one = dict(one)
                one.update(values or {})
                store[pid] = one
            block[credentials_key] = store
        if sidecar is not None:
            block["sidecar"] = str(sidecar or "").strip()
        if sidecar_first is not None:
            block["sidecar_first"] = bool(sidecar_first)
        data["providers"] = block

    _update_config(merge)


def get_workspace_layout_settings() -> dict:
    """Return persisted workspace splitter sizes, normalized and validated."""
    raw = load_api_keys().get("workspace_layout", {})
    raw = raw if isinstance(raw, dict) else {}
    result = {}
    for key in ("main", "root", "workspace", "center"):
        value = raw.get(key)
        if isinstance(value, list) and len(value) in (2, 3):
            sizes = []
            for item in value:
                try:
                    sizes.append(max(0, min(100000, int(item))))
                except (TypeError, ValueError):
                    sizes.append(0)
            if any(sizes):
                result[key] = sizes
    return result


def save_workspace_layout_settings(**sizes: list[int]) -> None:
    """Persist only valid splitter size arrays; unrelated settings are preserved."""
    fields = {}
    for key, value in sizes.items():
        if key not in {"main", "root", "workspace", "center"}:
            continue
        if not isinstance(value, (list, tuple)) or len(value) not in (2, 3):
            continue
        try:
            fields[key] = [max(0, min(100000, int(item))) for item in value]
        except (TypeError, ValueError):
            continue
    if not fields:
        return

    def merge(data: dict) -> None:
        current = data.get("workspace_layout")
        current = dict(current) if isinstance(current, dict) else {}
        current.update(fields)
        data["workspace_layout"] = current

    _update_config(merge)


def get_update_settings() -> dict:
    """Return normalized update preferences, including the legacy granular flags."""
    raw = load_api_keys().get("updates", {})
    raw = raw if isinstance(raw, dict) else {}
    if not raw:  # nobody chose anything: JARVIS keeps itself up to date
        automatic = auto_check = auto_download = auto_install = True
    elif "auto_update" in raw:
        automatic = bool(raw.get("auto_update"))
        auto_check = bool(raw.get("auto_check", automatic))
        auto_download = bool(raw.get("auto_download", automatic))
        auto_install = bool(raw.get("auto_install", automatic))
    else:
        # Migrate the previous three-checkbox model without enabling unattended
        # downloads for users who only opted into background release checks.
        automatic = bool(
            raw.get("auto_check", True)
            and raw.get("auto_download", False)
            and raw.get("auto_install", False)
        )
        auto_check = bool(raw.get("auto_check", True))
        auto_download = bool(raw.get("auto_download", False))
        auto_install = bool(raw.get("auto_install", False))
    return {
        "auto_update": automatic,
        "auto_check": auto_check,
        "auto_download": auto_download,
        "auto_install": auto_install,
    }


def updates_wanted() -> str:
    """The same in one word: install them, only tell, or off."""
    chosen = get_update_settings()
    if chosen["auto_update"]:
        return "install"
    return "tell" if chosen["auto_check"] else "off"


def save_updates_wanted(wanted: str) -> None:
    automatic = wanted == "install"
    save_update_settings(
        auto_update=automatic,
        auto_check=wanted != "off",
        auto_download=automatic,
        auto_install=automatic,
    )


def save_update_settings(
    *,
    auto_update: bool | None = None,
    auto_check: bool | None = None,
    auto_download: bool | None = None,
    auto_install: bool | None = None,
) -> None:
    """Persist update preferences without changing unrelated configuration."""
    fields = {
        key: bool(value)
        for key, value in (
            ("auto_check", auto_check),
            ("auto_download", auto_download),
            ("auto_install", auto_install),
        )
        if value is not None
    }
    if auto_update is not None:
        enabled = bool(auto_update)
        # A part that was named has the last word: one may want to be told only.
        fields = {
            "auto_update": enabled,
            "auto_check": enabled,
            "auto_download": enabled,
            "auto_install": enabled,
            **fields,
        }

    def merge(data: dict) -> None:
        current = data.get("updates")
        current = dict(current) if isinstance(current, dict) else {}
        current.update(fields)
        data["updates"] = current

    _update_config(merge)


def get_auto_repair_enabled() -> bool:
    """Whether failed provider sessions clear their cached runtime before retry."""
    value = load_api_keys().get("auto_repair_enabled", True)
    return value if isinstance(value, bool) else True


def save_auto_repair_enabled(enabled: bool) -> bool:
    """Persist the safe, application-only provider recovery option."""
    value = bool(enabled)
    _patch_config(auto_repair_enabled=value)
    return value


TASK_MAX_PARALLEL_MIN = 1
TASK_MAX_PARALLEL_MAX = 4


def get_tasks_max_parallel() -> int:
    """Return the validated worker limit for background tasks.

    The default and bounds intentionally match the original desktop task
    runtime so existing user configuration keeps its behavior.
    """
    value = load_api_keys().get("tasks_max_parallel", TASK_MAX_PARALLEL_DEFAULT)
    if isinstance(value, bool):
        return TASK_MAX_PARALLEL_DEFAULT
    if isinstance(value, int):
        normalized = value
    elif isinstance(value, str):
        try:
            normalized = int(value.strip())
        except (TypeError, ValueError, OverflowError):
            return TASK_MAX_PARALLEL_DEFAULT
    else:
        return TASK_MAX_PARALLEL_DEFAULT
    return max(TASK_MAX_PARALLEL_MIN, min(TASK_MAX_PARALLEL_MAX, normalized))


def save_tasks_max_parallel(value: int) -> int:
    """Persist a valid background-task worker limit and return it."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("tasks_max_parallel must be an integer")
    if not TASK_MAX_PARALLEL_MIN <= value <= TASK_MAX_PARALLEL_MAX:
        raise ValueError(
            "tasks_max_parallel must be between "
            f"{TASK_MAX_PARALLEL_MIN} and {TASK_MAX_PARALLEL_MAX}"
        )
    _patch_config(tasks_max_parallel=value)
    return value
