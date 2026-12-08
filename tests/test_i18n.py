from core import i18n
from memory import translations


def test_supported_languages_are_copy():
    languages = i18n.supported()
    languages.clear()
    assert i18n.supported()


def test_current_falls_back_to_english(monkeypatch):
    monkeypatch.setattr("memory.config_manager.get_ui_language", lambda: "invalid")
    assert i18n.current() == "en"


def test_translation_preserves_missing_placeholders(monkeypatch):
    monkeypatch.setattr(i18n, "current", lambda: "en")
    assert i18n.t("Missing {name}") == "Missing {name}"


def test_explicit_language_falls_back_to_english():
    assert i18n.in_language("Unknown phrase", "unsupported") == "Unknown phrase"


def test_non_string_is_returned_unchanged():
    assert i18n.t(None) is None


def test_external_ui_locales_are_complete_and_valid():
    assert set(i18n.supported()) == {"en", "ru", "uz"}
    report = translations.locale_diagnostics()
    for language, details in report.items():
        assert details["load_error"] == "", language
        assert details["missing"] == [], (language, details["missing"])
        assert details["extra"] == [], (language, details["extra"])
        assert details["placeholder_mismatch"] == [], (
            language,
            details["placeholder_mismatch"],
        )


def test_gui_coverage_scanner_finds_literal_call_sites():
    from pathlib import Path

    from tools.i18n_coverage import scan_gui

    root = Path(__file__).resolve().parents[1]
    found, callsites = scan_gui(root)
    assert found
    assert callsites >= len(found)
    assert "Close project" in found
    assert "Choose your country or region." in found


def test_strict_coverage_fails_for_catalog_diagnostics():
    from tools.i18n_coverage import has_locale_errors

    clean = {
        "en": {
            "missing": [],
            "extra": [],
            "placeholder_mismatch": [],
            "load_error": "",
        }
    }
    assert not has_locale_errors(clean)
    for key, issue in (
        ("missing", ["phrase"]),
        ("extra", ["phrase"]),
        ("placeholder_mismatch", ["phrase"]),
        ("load_error", "invalid json"),
    ):
        broken = {"en": {**clean["en"], key: issue}}
        assert has_locale_errors(broken), key


def test_external_translation_preserves_runtime_switching():
    source = "Settings"
    russian = translations.translate(source, "ru")
    uzbek = translations.translate(source, "uz")
    assert russian != source
    assert uzbek != source
    assert translations.translate_from(russian, "ru", "en") == source


def test_catalog_loader_rejects_duplicate_json_keys(tmp_path, monkeypatch):
    locale_dir = tmp_path / "locales"
    locale_dir.mkdir()
    (locale_dir / "en.json").write_text(
        '{"language":"en","language_name":"English",'
        '"translations":{"Settings":"Settings","Settings":"Preferences"}}',
        encoding="utf-8",
    )
    monkeypatch.setattr(translations, "_locale_dir", lambda: locale_dir)
    _name, _catalog, error = translations._load_catalog("en")
    assert "duplicate locale key: Settings" in error
