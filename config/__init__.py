# config/__init__.py
import json, os, platform
from pathlib import Path
from core.runtime_paths import PATHS

_CONFIG_PATH = PATHS.api_config_file


def _platform_os() -> str:
    """Auto-detect OS when config file is absent."""
    return {"Windows": "windows", "Darwin": "mac", "Linux": "linux"}.get(
        platform.system(), "linux"
    )


def get_config() -> dict:
    from core import config_secrets

    try:
        with open(_CONFIG_PATH, "r", encoding="utf-8") as f:
            return config_secrets.revealed(json.load(f))
    except Exception:
        return {}


def get_os() -> str:
    """Returns: 'windows' | 'mac' | 'linux'"""
    return get_config().get("os_system", _platform_os()).lower()


def is_windows() -> bool:
    return get_os() == "windows"


def is_mac() -> bool:
    return get_os() == "mac"


def is_linux() -> bool:
    return get_os() == "linux"
