"""Central paths for source, installed, and portable JARVIS runtimes.

Application resources are read from the source tree or PyInstaller bundle.
Source checkouts use the repository for mutable data when DEBUG=true; packaged
builds and DEBUG=false source runs keep mutable data in the user profile.
"""

from __future__ import annotations

import os
import logging
import re
from logging.handlers import RotatingFileHandler
import shutil
import sys
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from core.security_logging import redact_sensitive_text
from pathlib import Path

APP_ID = "JARVIS"
# On Windows the installer owns %LOCALAPPDATA%\\JARVIS: installing again and
# uninstalling delete all of it. What belongs to the person is beside it. The
# window moves what older versions kept inside, see desktop/crates/app/src/home.rs.
DATA_ID = "JARVIS-data"
_KEPT_INSIDE = ("config", "memory", "databases", "profiles")


class _LoggingStream:
    """Mirror console output to the app logger while preserving the terminal."""

    def __init__(self, stream, logger: logging.Logger, level: int) -> None:
        self._stream = stream
        self._logger = logger
        self._level = level
        self._pending = ""
        self._lock = threading.RLock()

    def write(self, value) -> int:
        text = str(value)
        written = self._stream.write(text)
        with self._lock:
            self._pending += text
            while "\n" in self._pending:
                line, self._pending = self._pending.split("\n", 1)
                if line.strip():
                    self._logger.log(
                        self._level, "%s", redact_sensitive_text(line.rstrip())
                    )
        return written if written is not None else len(text)

    def flush(self) -> None:
        self._stream.flush()
        with self._lock:
            if self._pending.strip():
                self._logger.log(
                    self._level,
                    "%s",
                    redact_sensitive_text(self._pending.rstrip()),
                )
            self._pending = ""

    def __getattr__(self, name):
        return getattr(self._stream, name)


def _mirror_console_to_log(logger: logging.Logger) -> None:
    for name, level in (("stdout", logging.INFO), ("stderr", logging.ERROR)):
        stream = getattr(sys, name, None)
        if stream is not None and not isinstance(stream, _LoggingStream):
            setattr(sys, name, _LoggingStream(stream, logger, level))


# The only names a separate profile accepts from the checkout's .env file.
_PROFILE_SETTINGS = frozenset(
    {"DEBUG", "JARVIS_PROFILE", "JARVIS_PROFILE_DIR", "JARVIS_DATA_DIR"}
)


def _is_separate_profile(env: Mapping[str, str]) -> bool:
    """True when `env` selects a profile other than the default or shared one."""
    if env.get("JARVIS_PROFILE_DIR") or env.get("JARVIS_DATA_DIR"):
        return True
    return env.get("JARVIS_PROFILE", "").strip().casefold() not in ("", "shared")


def _load_dotenv(source_root: Path) -> None:
    """Load local development settings without overriding process environment.

    Source checkouts create a git-ignored DEBUG=true file on first run. Frozen
    builds deliberately ignore .env and always use external user-data storage.
    A separate profile takes no other name from .env: the file belongs to the
    default profile and may hold its real keys.
    """
    if getattr(sys, "frozen", False):
        return

    env_file = source_root / ".env"
    try:
        if not env_file.exists():
            env_file.write_text(
                "# Local JARVIS development settings. This file is git-ignored.\n"
                "# true: store config/ and memory/ in this source checkout.\n"
                "# false: store mutable data in the OS user-data directory.\n"
                "DEBUG=true\n",
                encoding="utf-8",
            )
        else:
            existing_lines = env_file.read_text(encoding="utf-8").splitlines()
            has_debug_setting = any(
                line.strip().partition("=")[0].strip().casefold() == "debug"
                for line in existing_lines
                if "=" in line and not line.strip().startswith("#")
            )
            if not has_debug_setting and "DEBUG" not in os.environ:
                with env_file.open("a", encoding="utf-8") as stream:
                    stream.write("\nDEBUG=true\n")
    except OSError:
        pass

    try:
        lines = env_file.read_text(encoding="utf-8").splitlines()
    except OSError:
        return

    settings: dict[str, str] = {}
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if not key or not key.replace("_", "").isalnum():
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        settings.setdefault(key, value)

    # Windows treats environment names as case-insensitive.
    chosen = {key.upper(): value for key, value in settings.items()}
    separate = _is_separate_profile({**chosen, **os.environ})
    for key, value in settings.items():
        if separate and key.upper() not in _PROFILE_SETTINGS:
            continue
        if key.casefold() == "debug":
            # DEBUG is a boolean. Stale launcher values such as "release" are
            # invalid and must not mask the source checkout's .env setting.
            inherited = os.environ.get(key)
            valid_boolean = {"1", "0", "true", "false", "yes", "no", "on", "off"}
            if inherited is None or inherited.strip().casefold() not in valid_boolean:
                if value.strip().casefold() in valid_boolean:
                    os.environ[key] = value
            continue
        os.environ.setdefault(key, value)


def _env_bool(value: object, *, default: bool = False) -> bool:
    if value is None:
        return default
    return str(value).strip().casefold() in {"1", "true", "yes", "on"}


def _source_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _local_data_root(
    env: dict[str, str] | None = None, system: str | None = None
) -> Path:
    env = os.environ if env is None else env
    system = sys.platform if system is None else system
    if system == "win32":
        value = env.get("LOCALAPPDATA")
        if value:
            return Path(value).expanduser()
        return Path.home() / "AppData" / "Local"
    if system == "darwin":
        return Path.home() / "Library" / "Application Support"
    return Path(env.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))


def _data_base(env: Mapping[str, str], system: str) -> Path:
    """The folder of all profiles. The old one until its content was moved."""
    local = _local_data_root(env, system)
    old = local / APP_ID
    if system != "win32":
        return old
    new = local / DATA_ID
    if not new.is_dir() and any((old / name).is_dir() for name in _KEPT_INSIDE):
        return old
    return new


@dataclass(frozen=True)
class RuntimePaths:
    mode: str
    app_root: Path
    resource_root: Path
    user_data_root: Path
    debug: bool = False
    # True when the user picked a separate profile (JARVIS_PROFILE_DIR,
    # JARVIS_DATA_DIR or a named JARVIS_PROFILE) instead of the default one.
    isolated: bool = False

    @property
    def tasks_dir(self) -> Path:
        return self.user_data_root / "tasks"

    @property
    def task_database_dir(self) -> Path:
        return self.tasks_dir / "database"

    @property
    def task_workspaces_dir(self) -> Path:
        return self.tasks_dir / "workspaces"

    @property
    def task_reports_dir(self) -> Path:
        return self.tasks_dir / "reports"

    @property
    def config_dir(self) -> Path:
        return self.user_data_root / "config"

    @property
    def memory_dir(self) -> Path:
        return self.user_data_root / "memory"

    @property
    def databases_dir(self) -> Path:
        return self.user_data_root / "databases"

    @property
    def logs_dir(self) -> Path:
        return self.user_data_root / "logs"

    @property
    def plugins_dir(self) -> Path:
        return self.user_data_root / "plugins"

    @property
    def cache_dir(self) -> Path:
        return self.user_data_root / "cache"

    @property
    def lectures_dir(self) -> Path:
        return self.user_data_root / "lectures"

    @property
    def temp_update_dir(self) -> Path:
        return self.user_data_root / "updates" / "tmp"

    @property
    def api_config_file(self) -> Path:
        return self.config_dir / "api_keys.json"

    @property
    def long_term_memory_file(self) -> Path:
        return self.memory_dir / "long_term.json"

    def ensure_user_dirs(self) -> None:
        for path in (
            self.config_dir,
            self.memory_dir,
            self.databases_dir,
            self.logs_dir,
            self.plugins_dir,
            self.cache_dir,
            self.lectures_dir,
            self.temp_update_dir,
            self.tasks_dir,
            self.task_database_dir,
            self.task_workspaces_dir,
            self.task_reports_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)


def _resolve_paths(
    *,
    source_root: Path | None = None,
    executable: Path | None = None,
    frozen: bool | None = None,
    env: dict[str, str] | None = None,
    system: str | None = None,
) -> RuntimePaths:
    """Resolve paths; keyword overrides keep platform behavior unit-testable."""
    env = os.environ if env is None else env
    source_root = Path(source_root or _source_root()).resolve()
    executable = Path(executable or sys.executable).resolve()
    frozen = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
    system = sys.platform if system is None else system
    # Debug source runs are writable in the checkout. Frozen builds must
    # never write into a replaceable installation or PyInstaller bundle.
    debug = _env_bool(env.get("DEBUG"), default=False) and not frozen

    if not frozen:
        mode = "source"
        app_root = source_root
        resource_root = source_root
    else:
        app_root = executable.parent
        resource_root = Path(getattr(sys, "_MEIPASS", app_root)).resolve()
        # Velopack's installed layout keeps the mutable execution stub beside
        # Update.exe and runs the versioned application from a `current` folder.
        if (
            app_root.name.casefold() == "current"
            and (app_root.parent / "Update.exe").exists()
        ):
            mode = "installed"
        else:
            mode = "portable"

    explicit = env.get("JARVIS_PROFILE_DIR") or env.get("JARVIS_DATA_DIR")
    isolated = _is_separate_profile(env)
    if explicit:
        user_data_root = Path(explicit).expanduser().resolve()
    elif mode == "source" and debug and not isolated:
        user_data_root = app_root
    else:
        base = _data_base(env, system)
        profile = env.get("JARVIS_PROFILE", "").strip()
        if (
            profile
            and profile.casefold() != "shared"
            and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", profile)
        ):
            raise ValueError("JARVIS_PROFILE must be a simple profile name.")
        if profile.casefold() == "shared":
            user_data_root = base
        elif profile:
            user_data_root = base / "profiles" / profile
        elif mode == "source":
            user_data_root = base / "profiles" / "development"
        elif mode == "portable":
            user_data_root = base / "profiles" / "portable"
        else:
            user_data_root = base
    return RuntimePaths(
        mode,
        app_root,
        resource_root,
        user_data_root.resolve(),
        debug=debug,
        isolated=isolated,
    )


_SOURCE_ROOT = _source_root()
_load_dotenv(_SOURCE_ROOT)
PATHS = _resolve_paths(source_root=_SOURCE_ROOT)

# Keep model and browser caches out of the source tree and replaceable bundle.
os.environ.setdefault("HF_HOME", str(PATHS.cache_dir / "huggingface"))
os.environ.setdefault("TORCH_HOME", str(PATHS.cache_dir / "torch"))
os.environ.setdefault("XDG_CACHE_HOME", str(PATHS.cache_dir / "xdg"))


def configure_logging(paths: RuntimePaths = PATHS) -> logging.Logger:
    """Configure a small rotating application log in persistent user data."""
    paths.logs_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("jarvis")
    fallback_message = None
    if not any(
        getattr(handler, "baseFilename", "").casefold()
        == str(paths.logs_dir / "jarvis.log").casefold()
        for handler in logger.handlers
    ):
        try:
            handler = RotatingFileHandler(
                paths.logs_dir / "jarvis.log",
                maxBytes=4 * 1024 * 1024,
                backupCount=5,
                encoding="utf-8",
            )
        except OSError as exc:
            # Logging is helpful, but a stale read-only/locked profile log must
            # not prevent the application window from starting.
            handler = logging.StreamHandler(sys.stderr)
            fallback_message = f"Could not open profile log; using stderr: {exc}"
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
        )
        logger.addHandler(handler)
    logger.setLevel(logging.DEBUG if paths.debug else logging.INFO)
    logger.propagate = False
    _mirror_console_to_log(logger)
    if fallback_message:
        logger.warning(fallback_message)
    return logger


def migrate_legacy_user_data(
    paths: RuntimePaths = PATHS, *, home: Path | None = None
) -> list[Path]:
    """Copy legacy config/memory files into the profile, without overwriting.

    The originals are deliberately retained. Existing destination files always
    win, which protects newer settings and credentials from older app copies.

    A separate profile (`paths.isolated`) receives nothing and starts empty.
    No legacy file is safe to hand over: api_keys.json mixes settings with
    credentials, ui_reminders.json names jobs in the machine-wide scheduler,
    and the rest are conversations, memory, app connections and browser logins.
    """
    if paths.isolated:
        return []
    copied: list[Path] = []
    candidates = []
    if paths.debug and paths.mode == "source":
        # Previous source builds stored mutable files in AppData. Copy only
        # missing files into the checkout and retain the original profile.
        local = _local_data_root()
        for app_data_root in (local / DATA_ID, local / APP_ID):
            candidates.extend(
                (
                    app_data_root / "profiles" / "development",
                    app_data_root,  # compatibility with releases before profiles
                )
            )
    if paths.mode == "source":
        candidates.append(paths.app_root)
    else:
        candidates.append(paths.app_root)
        if paths.resource_root != paths.app_root:
            candidates.append(paths.resource_root)

    for root in candidates:
        for directory in ("config", "memory"):
            origin = root / directory
            if not origin.is_dir():
                continue
            target_root = paths.user_data_root / directory
            try:
                for source in origin.rglob("*"):
                    if not source.is_file() or source.is_symlink():
                        continue
                    relative = source.relative_to(origin)
                    target = target_root / relative
                    if target.exists():
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    temporary = target.with_name(
                        f".{target.name}.{os.getpid()}.migration"
                    )
                    try:
                        shutil.copy2(source, temporary)
                        # Link creation is atomic and fails if another process
                        # already created the destination; never overwrite it.
                        os.link(temporary, target)
                        copied.append(target)
                    except FileExistsError:
                        pass
                    except OSError:
                        # Filesystems without hard-link support still get a
                        # race-safe exclusive create and a complete byte copy.
                        try:
                            with source.open("rb") as src, target.open("xb") as dst:
                                shutil.copyfileobj(src, dst)
                            shutil.copystat(source, target)
                            copied.append(target)
                        except FileExistsError:
                            pass
                    finally:
                        try:
                            temporary.unlink(missing_ok=True)
                        except OSError:
                            pass
            except OSError as exc:
                print(f"[Paths] Could not migrate legacy {directory} data: {exc}")

    # Older releases stored these outside the repository. Copy only missing
    # files, keep originals for rollback, and avoid importing symlinks.
    home = Path(home or Path.home())
    legacy_trees = (
        (home / ".jarvis" / "reminders", paths.databases_dir / "reminders"),
        (home / ".jarvis_profiles", paths.cache_dir / "browser_profiles"),
    )
    for source_root, target_root in legacy_trees:
        if not source_root.is_dir():
            continue
        try:
            for source in source_root.rglob("*"):
                if not source.is_file() or source.is_symlink():
                    continue
                target = target_root / source.relative_to(source_root)
                if target.exists():
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                try:
                    with source.open("rb") as src, target.open("xb") as dst:
                        shutil.copyfileobj(src, dst)
                    shutil.copystat(source, target)
                    copied.append(target)
                except FileExistsError:
                    continue
        except OSError as exc:
            print(f"[Paths] Could not migrate legacy data from {source_root}: {exc}")

    legacy_tasks = home / ".jarvis" / "background_tasks.json"
    task_target = paths.databases_dir / "background_tasks.json"
    if legacy_tasks.is_file() and not task_target.exists():
        task_target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with legacy_tasks.open("rb") as src, task_target.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            shutil.copystat(legacy_tasks, task_target)
            copied.append(task_target)
        except FileExistsError:
            pass
        except OSError as exc:
            print(f"[Paths] Could not migrate legacy task history: {exc}")
    return copied


def initialize_user_data(paths: RuntimePaths = PATHS) -> None:
    """Create the user profile and perform safe first-run legacy copying."""
    paths.ensure_user_dirs()
    logger = configure_logging(paths)
    logger.info(
        "Logging initialized (mode=%s, debug=%s, file=%s)",
        paths.mode,
        paths.debug,
        paths.logs_dir / "jarvis.log",
    )
    migrated = migrate_legacy_user_data(paths)
    if migrated:
        logger.info(
            "Copied %d legacy user-data file(s) to %s",
            len(migrated),
            paths.user_data_root,
        )
