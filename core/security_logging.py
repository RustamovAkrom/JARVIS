"""Redaction helpers for security-sensitive diagnostics.

These helpers are for logs and error messages only. They never mutate or
replace values returned to the caller or persisted as application data.
"""

from __future__ import annotations

import re
from typing import Any

_SECRET_NAMES = (
    "password",
    "passwd",
    "pwd",
    "secret",
    "client_secret",
    "api_key",
    "access_key",
    "private_key",
    "access_token",
    "refresh_token",
    "auth_token",
    "bot_token",
    "pair_code",
    "pairing_code",
    "recovery_code",
    "authorization",
    "cookie",
    "token",
    "credential",
    "api_secret",
    "session_id",
    "session_key",
)
_SECRET_KEY_PARTS = tuple(
    re.sub(r"[^a-z0-9]", "", name.lower()) for name in _SECRET_NAMES
)
_SECRET_KEY = re.compile(
    r"(?i)(?:^|[_-])(?:"
    + "|".join(re.escape(name) for name in _SECRET_NAMES)
    + r")$"
)
_SECRET_ASSIGNMENT = re.compile(
    r"""(?ix)
    (?P<prefix>
        ["']?
        (?:"""
    + "|".join(re.escape(name) for name in _SECRET_NAMES)
    + r""")
        ["']?
        (?:\s*(?:(?:is|was)\s*)?[:=]\s*|\s+(?:is|was)\s+)
    )
    (?P<value>
        "(?:\\.|[^"\\])*"
        |
        '(?:\\.|[^'\\])*'
        |
        (?:Bearer|Basic)\s+[^\s,;]+
        |
        [^\s,;\}\]]+
    )
    """
)
_AUTH_HEADER = re.compile(
    r"(?i)(\b(?:authorization|proxy-authorization)\s*[:=]\s*)"
    r"(?:bearer|basic)\s+[^\s,;]+"
)
_COMMON_SECRET = re.compile(
    r"(?<![A-Za-z0-9])(?:"
    r"(?:sk|pk)-(?:live|test)-[A-Za-z0-9_-]{12,}|"
    r"sk-[A-Za-z0-9_-]{20,}|"
    r"gh[pousr]_[A-Za-z0-9_]{20,}|"
    r"github_pat_[A-Za-z0-9_]{20,}|"
    r"AIza[0-9A-Za-z_-]{30,}|"
    r"AKIA[0-9A-Z]{16}|"
    r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"
    r")(?![A-Za-z0-9])"
)


def redact_sensitive_text(value: Any, *, replacement: str = "[REDACTED]") -> str:
    """Mask known credential assignments in text while preserving other text."""
    text = _SECRET_ASSIGNMENT.sub(
        lambda match: match.group("prefix") + replacement,
        str(value),
    )
    text = _AUTH_HEADER.sub(lambda match: match.group(1) + replacement, text)
    return _COMMON_SECRET.sub(replacement, text)


def redact_sensitive_mapping(value: Any) -> Any:
    """Return a recursively redacted copy of mappings and sequences."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            normalized_key = re.sub(r"[^a-z0-9]", "", str(key).lower())
            if _SECRET_KEY.search(str(key)) or any(
                part in normalized_key for part in _SECRET_KEY_PARTS
            ):
                result[key] = "[REDACTED]" if item not in (None, "") else item
            else:
                result[key] = redact_sensitive_mapping(item)
        return result
    if isinstance(value, list):
        return [redact_sensitive_mapping(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_sensitive_mapping(item) for item in value)
    if isinstance(value, (set, frozenset)):
        return type(value)(redact_sensitive_mapping(item) for item in value)
    if isinstance(value, str):
        return redact_sensitive_text(value)
    return value
