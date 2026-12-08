"""UI translations loaded from packaged locale resources.

The phrase-based API is retained for existing callers while locale data moves
out of Python modules. Unknown phrases fall back to their English source text.
"""

from __future__ import annotations

import json
import string
import sys
from pathlib import Path

_LANGUAGE_NAMES = {"en": "English", "ru": "Русский", "uz": "O‘zbekcha"}
_LOCALE_CODES = tuple(_LANGUAGE_NAMES)


class _DuplicateLocaleKey(ValueError):
    """Raised when a JSON object repeats a key that would otherwise be lost."""


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateLocaleKey(f"duplicate locale key: {key}")
        result[key] = value
    return result


def _locale_dir() -> Path:
    """Resolve locale assets in source checkouts and PyInstaller builds."""
    bundle_root = getattr(sys, "_MEIPASS", None)
    if bundle_root:
        return Path(bundle_root) / "locales" / "ui"
    return Path(__file__).resolve().parents[1] / "locales" / "ui"


def _load_catalog(code: str) -> tuple[str, dict[str, str], str]:
    path = _locale_dir() / f"{code}.json"
    try:
        payload = json.loads(
            path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object
        )
    except (OSError, UnicodeError, json.JSONDecodeError, _DuplicateLocaleKey) as exc:
        return _LANGUAGE_NAMES[code], {}, f"{type(exc).__name__}: {exc}"
    if not isinstance(payload, dict) or payload.get("language") != code:
        return _LANGUAGE_NAMES[code], {}, "invalid locale document"
    name = payload.get("language_name")
    translations = payload.get("translations")
    if not isinstance(name, str) or not name.strip() or not isinstance(translations, dict):
        return _LANGUAGE_NAMES[code], {}, "locale requires a name and translations object"
    if any(not isinstance(key, str) or not isinstance(value, str) for key, value in translations.items()):
        return _LANGUAGE_NAMES[code], {}, "translation keys and values must be strings"
    return name, dict(translations), ""


_LOADED = {code: _load_catalog(code) for code in _LOCALE_CODES}
LANGUAGES = {code: _LOADED[code][0] for code in _LOCALE_CODES}
_TRANSLATIONS = {code: _LOADED[code][1] for code in _LOCALE_CODES}
_LOAD_ERRORS = {code: _LOADED[code][2] for code in _LOCALE_CODES if _LOADED[code][2]}


def locale_diagnostics() -> dict[str, dict[str, list[str] | str]]:
    """Report missing/extra keys and placeholder mismatches per locale."""
    source = set(_TRANSLATIONS.get("en", {}))
    report = {}
    for code in _LOCALE_CODES:
        messages = _TRANSLATIONS.get(code, {})
        mismatched = []
        for key in source & set(messages):
            try:
                source_fields = {field for _, field, _, _ in string.Formatter().parse(key) if field}
                translated_fields = {
                    field
                    for _, field, _, _ in string.Formatter().parse(messages[key])
                    if field
                }
            except ValueError:
                mismatched.append(key)
                continue
            if source_fields != translated_fields:
                mismatched.append(key)
        report[code] = {
            "load_error": _LOAD_ERRORS.get(code, ""),
            "missing": sorted(source - set(messages)),
            "extra": sorted(set(messages) - source),
            "placeholder_mismatch": sorted(mismatched),
        }
    return report


def translate(text: str, language: str = "en", **values) -> str:
    """Translate a known interface phrase and leave unknown content unchanged."""
    language = language if language in LANGUAGES else "en"
    result = _TRANSLATIONS.get(language, {}).get(text, text)
    return result.format(**values) if values else result


def translate_from(text: str, source_language: str, target_language: str) -> str:
    """Translate already-rendered UI text when the user changes language in-place."""
    if not isinstance(text, str) or not text:
        return text
    source_language = source_language if source_language in LANGUAGES else "en"
    reverse = {}
    for source, translated in _TRANSLATIONS.get(source_language, {}).items():
        reverse.setdefault(translated, source)
    source_text = reverse.get(text, text)
    return translate(source_text, target_language)
