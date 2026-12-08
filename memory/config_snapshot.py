"""Validated snapshot reloads for the settings that support live apply.

The store reads file contents only after metadata changes. It deliberately
keeps a small allowlist instead of caching credentials or the full extension
configuration document.
"""

from __future__ import annotations

import errno
import json
import threading
from dataclasses import dataclass
from pathlib import Path

from memory.config_manager import (
    CONFIG_SCHEMA_VERSION,
    CONFIG_SCHEMA_VERSION_KEY,
    CONFIG_FILE,
    TASK_MAX_PARALLEL_DEFAULT,
    TASK_MAX_PARALLEL_MAX,
    TASK_MAX_PARALLEL_MIN,
)
from memory.translations import LANGUAGES


@dataclass(frozen=True, slots=True)
class ConfigSnapshot:
    """Validated non-secret settings with a defined reload path."""

    schema_version: int = CONFIG_SCHEMA_VERSION
    ui_language: str = "en"
    tasks_max_parallel: int = TASK_MAX_PARALLEL_DEFAULT


@dataclass(frozen=True, slots=True)
class ConfigReloadResult:
    """Outcome of checking a changed config file."""

    snapshot: ConfigSnapshot
    changed_keys: frozenset[str]
    error: str | None = None


def _fingerprint(path: Path) -> tuple[int, int, int, int] | None:
    try:
        stat = path.stat()
    except FileNotFoundError:
        return None
    except OSError as exc:
        return (-1, int(exc.errno or errno.EIO), -1, -1)
    return (
        getattr(stat, "st_ino", 0),
        stat.st_size,
        stat.st_mtime_ns,
        stat.st_ctime_ns,
    )


def _snapshot_from_data(data: object) -> ConfigSnapshot:
    if not isinstance(data, dict):
        raise ValueError("configuration root must be an object")
    version = data.get(CONFIG_SCHEMA_VERSION_KEY, 0)
    if type(version) is not int or version < 0:
        raise ValueError("configuration schema version is invalid")
    if version > CONFIG_SCHEMA_VERSION:
        raise ValueError("configuration schema is newer than this application")

    language = data.get("ui_language", "en")
    if not isinstance(language, str) or language not in LANGUAGES:
        raise ValueError("configured UI language is unsupported")

    raw_parallel = data.get("tasks_max_parallel", TASK_MAX_PARALLEL_DEFAULT)
    if isinstance(raw_parallel, bool):
        raise ValueError("task parallelism must be an integer")
    if isinstance(raw_parallel, str):
        try:
            raw_parallel = int(raw_parallel.strip())
        except (TypeError, ValueError, OverflowError):
            raise ValueError("task parallelism must be an integer") from None
    if not isinstance(raw_parallel, int):
        raise ValueError("task parallelism must be an integer")
    if not TASK_MAX_PARALLEL_MIN <= raw_parallel <= TASK_MAX_PARALLEL_MAX:
        raise ValueError("task parallelism is outside the supported range")

    return ConfigSnapshot(
        schema_version=version,
        ui_language=language,
        tasks_max_parallel=raw_parallel,
    )


class ConfigSnapshotStore:
    """Retain the last valid live-settings snapshot and reload on file change."""

    def __init__(self, path: Path = CONFIG_FILE) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()
        self._snapshot = ConfigSnapshot()
        self._fingerprint = _fingerprint(self.path)
        self._last_error: str | None = None
        try:
            if self._fingerprint is not None:
                self._snapshot = self._read_snapshot()
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
            self._last_error = type(exc).__name__

    @property
    def snapshot(self) -> ConfigSnapshot:
        with self._lock:
            return self._snapshot

    @property
    def last_error(self) -> str | None:
        with self._lock:
            return self._last_error

    def reload_if_changed(self) -> ConfigReloadResult | None:
        """Reload only after file metadata changes, retaining last good state."""
        with self._lock:
            fingerprint = _fingerprint(self.path)
            if fingerprint == self._fingerprint:
                return None
            self._fingerprint = fingerprint
            try:
                candidate = (
                    ConfigSnapshot()
                    if fingerprint is None
                    else self._read_snapshot()
                )
            except (
                OSError,
                UnicodeDecodeError,
                json.JSONDecodeError,
                ValueError,
            ) as exc:
                self._last_error = type(exc).__name__
                return ConfigReloadResult(
                    self._snapshot,
                    frozenset(),
                    error=self._last_error,
                )

            self._last_error = None
            previous = self._snapshot
            self._snapshot = candidate
            changed_keys = set()
            for key in ("ui_language", "tasks_max_parallel"):
                if getattr(previous, key) != getattr(candidate, key):
                    changed_keys.add(key)
            if previous.schema_version != candidate.schema_version:
                changed_keys.add(CONFIG_SCHEMA_VERSION_KEY)
            changed = frozenset(changed_keys)
            return ConfigReloadResult(candidate, changed)

    def _read_snapshot(self) -> ConfigSnapshot:
        data = json.loads(self.path.read_text(encoding="utf-8"))
        return _snapshot_from_data(data)
