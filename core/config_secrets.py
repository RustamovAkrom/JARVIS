"""Secrets inside config/api_keys.json: one way in, one way out.

The Gemini key is stored through core/secretstore (DPAPI on Windows, a key kept
by the operating system elsewhere). The file keeps its name, its layout and
every other value; only the text stored under ``gemini_api_key`` changes.

    seal(name, value)      the text to store
    open_value(name, raw)  the usable value, "" when it cannot be opened here
    revealed(config)       a copy of a config dict with its secrets opened

Never write the result of ``revealed`` back to the file: that would put the
plain key on disk again.
"""

from __future__ import annotations

from core import secretstore

GEMINI_KEY = "gemini_api_key"
PROTECTED_KEYS = (GEMINI_KEY,)
_ENTROPY = "config:{}"


def _name(key: str) -> str:
    return _ENTROPY.format(key)


def is_sealed(value: object) -> bool:
    return isinstance(value, str) and secretstore.is_protected(value)


def seal(key: str, value: str) -> str:
    """Protect ``value`` and prove it opens again before anyone stores it.

    Raises secretstore.SecretStoreError when protection exists but fails, so a
    secret is never quietly downgraded. A system with no key store at all (a
    Linux desktop whose keyring stays locked) stores the value as it did
    before, and says so.
    """
    if not value or is_sealed(value):
        return value
    if not secretstore.available():
        print(
            f"[Config] WARNING: this system offers no secret storage; {key} is "
            "kept in the settings file unprotected."
        )
        return value
    sealed = secretstore.protect(value, _name(key))
    if secretstore.reveal(sealed, _name(key), cache=False) != value:
        raise secretstore.SecretStoreError("Protected value could not be read back")
    return sealed


def open_value(key: str, stored: object) -> str:
    """The usable value. A plain value from an older version is accepted."""
    if not isinstance(stored, str) or not stored:
        return ""
    return secretstore.reveal(stored, _name(key)) or ""


def revealed(config: dict) -> dict:
    """``config`` with secrets opened, for reading only."""
    if not any(is_sealed(config.get(key)) for key in PROTECTED_KEYS):
        return config
    result = dict(config)
    for key in PROTECTED_KEYS:
        if is_sealed(result.get(key)):
            result[key] = open_value(key, result[key])
    return result
