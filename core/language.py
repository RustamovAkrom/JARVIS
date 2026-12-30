"""Offline, confidence-gated language detection for typed requests."""

from __future__ import annotations
import re
import threading

_MIN_PROBABILITY = 0.30
_MARGIN = 1.30
_LINKS = re.compile(r"(?:https?://|www\.)\S+|\S+@\S+")
_lock = threading.Lock()
_identifier = None
_failed = False


def _get_identifier():
    global _identifier, _failed
    if _identifier is None and not _failed:
        with _lock:
            if _identifier is None and not _failed:
                try:
                    from py3langid.langid import MODEL_FILE, LanguageIdentifier

                    _identifier = LanguageIdentifier.from_model_file(
                        MODEL_FILE, norm_probs=True
                    )
                except Exception as exc:
                    _failed = True
                    print(
                        f"[Language] typed language detection unavailable: {type(exc).__name__}"
                    )
    return _identifier


def warm() -> None:
    """Load the model on a background thread, never on the Qt/audio thread."""
    _get_identifier()


def ready() -> bool:
    """True once the model is loaded or the optional detector failed."""
    return _identifier is not None or _failed


def written(text: str) -> str:
    """Return a confident ISO language code, or empty string when uncertain."""
    words = _LINKS.sub(" ", str(text or ""))
    if not re.search(r"[^\W\d_]", words):
        return ""
    identifier = _get_identifier()
    if identifier is None:
        return ""
    try:
        ranked = identifier.rank(words)[:2]
    except Exception:
        return ""
    if not ranked:
        return ""
    (code, probability), runner = ranked[0], ranked[1][1] if len(ranked) > 1 else 0.0
    return (
        str(code)
        if probability >= _MIN_PROBABILITY and probability >= _MARGIN * runner
        else ""
    )


# Where people often speak another language than their windows are in. Elsewhere
# nothing is said: a wrong hint is worse than none.
_SPOKEN_IN = {
    "UZ": ("uz", "ru"),
    "KZ": ("kk", "ru"),
    "KG": ("ky", "ru"),
    "TJ": ("tg", "ru"),
    "RU": ("ru",),
    "TR": ("tr",),
}
_NAMES = {
    "uz": "Uzbek",
    "ru": "Russian",
    "en": "English",
    "kk": "Kazakh",
    "ky": "Kyrgyz",
    "tg": "Tajik",
    "tr": "Turkish",
}


def spoken(country: str, interface: str, remembered: str = "") -> list[str]:
    """Codes of the languages the person probably speaks, the likeliest first.
    [] when that is not known well enough to say it."""
    here = _SPOKEN_IN.get(country)
    if not here or interface not in _NAMES:
        return []
    codes = [*here, interface, "en"]
    if known := remembered.strip().casefold():
        said = [code for code, name in _NAMES.items() if name.casefold() in known]
        if not said:
            return []  # a language these do not cover
        codes = said + codes
    return list(dict.fromkeys(codes))


def spoken_instruction(codes: list[str]) -> str:
    """Said to a model that hears by itself: without it, short words in Uzbek
    were taken for Hindi and Korean (2026-12-29)."""
    if not codes:
        return ""
    names = [_NAMES[code] for code in codes]
    listed = " or ".join(filter(None, [", ".join(names[:-1]), names[-1]]))
    return (
        "[LANGUAGE OF THE PERSON]\n"
        f"The person speaks {listed}. Take short or unclear speech for one of "
        "these, not for another language that sounds alike. Answer in the one "
        f"they spoke; when unsure, in {names[0]}. Another language only when they "
        "clearly speak it or ask for it."
    )


def instruction(text: str) -> str:
    """A concise language hint for a typed user turn, if detection is confident."""
    code = written(text)
    if not code:
        return ""
    label = ""
    try:
        from core.i18n import supported

        label = supported().get(code, "")
    except Exception:
        pass
    named = f" ({label})" if label else ""
    return (
        f"[LANGUAGE ROUTING: The user's typed message is in language code '{code}'{named}. "
        f"Respond in that language unless the user explicitly requests another language.]"
    )
