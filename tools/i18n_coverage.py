"""Report literal GUI strings passed through the localization helpers.

Run with `python -m tools.i18n_coverage`; pass `--strict` to return a failing
exit code while untranslated call sites remain.
"""

from __future__ import annotations

import argparse
import ast
from pathlib import Path

from memory.translations import LANGUAGES, _TRANSLATIONS, locale_diagnostics

_HELPERS = {
    "_tr",
    "_t",
    "_translate",
    "_set_feedback",
    "_set_status",
    "tr",
    "translate",
    "in_language",
}
_TRANSLATABLE_SETTINGS = {"SettingRow", "SettingsSection"}
_TRANSLATABLE_HELPERS = _TRANSLATABLE_SETTINGS | {"_add_toggle"}


def scan_gui(root: Path) -> tuple[dict[str, list[str]], int]:
    """Map literal helper phrases to call sites and count all such call sites."""
    found: dict[str, list[str]] = {}
    callsite_count = 0
    for path in sorted((root / "gui").rglob("*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (OSError, UnicodeError, SyntaxError):
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            name = (
                node.func.attr
                if isinstance(node.func, ast.Attribute)
                else node.func.id
                if isinstance(node.func, ast.Name)
                else ""
            )
            if name in _HELPERS:
                argument = node.args[0]
                literal_values = []
                if isinstance(argument, ast.Constant) and isinstance(
                    argument.value, str
                ):
                    literal_values.append(argument.value)
                elif isinstance(argument, ast.IfExp):
                    literal_values.extend(
                        branch.value
                        for branch in (argument.body, argument.orelse)
                        if isinstance(branch, ast.Constant)
                        and isinstance(branch.value, str)
                    )
                for value in literal_values:
                    callsite_count += 1
                    found.setdefault(value, []).append(
                        f"{path.as_posix()}:{node.lineno}"
                    )
            elif (
                (
                    name in _TRANSLATABLE_SETTINGS
                    and any(keyword.arg == "translator" for keyword in node.keywords)
                )
                or name == "_add_toggle"
            ):
                for argument in node.args[:2]:
                    if (
                        isinstance(argument, ast.Constant)
                        and isinstance(argument.value, str)
                        and argument.value
                    ):
                        callsite_count += 1
                        found.setdefault(argument.value, []).append(
                            f"{path.as_posix()}:{node.lineno}"
                        )
    return found, callsite_count


def has_locale_errors(report: dict[str, dict[str, object]]) -> bool:
    """Return whether catalogs are incomplete, inconsistent, or failed to load."""
    return any(
        bool(details.get(key))
        for details in report.values()
        for key in ("missing", "extra", "placeholder_mismatch", "load_error")
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()

    root = Path(__file__).resolve().parents[1]
    found, callsite_count = scan_gui(root)
    source = set(_TRANSLATIONS.get("en", {}))
    missing = sorted(set(found) - source)
    locale_report = locale_diagnostics()

    print(f"Supported UI locales: {', '.join(LANGUAGES)}")
    print(
        f"Literal helper call sites: {callsite_count}; "
        f"unique phrases: {len(found)}; untranslated: {len(missing)}"
    )
    for code, details in locale_report.items():
        print(
            f"{code}: missing={len(details['missing'])}, "
            f"extra={len(details['extra'])}, "
            f"placeholder_mismatch={len(details['placeholder_mismatch'])}, "
            f"load_error={details['load_error'] or 'none'}"
        )
    for phrase in missing:
        print(f"MISSING {phrase!r}: {', '.join(found[phrase])}")
    return int(bool(args.strict and (missing or has_locale_errors(locale_report))))


if __name__ == "__main__":
    raise SystemExit(main())
