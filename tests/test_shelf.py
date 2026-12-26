"""The page of plugins speaks the language of the person."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import memory.translations as translations
from core.plugin_loader import discover_plugins
from jarvis_core.app_directory import DIRECTORY
from jarvis_core.settings import Settings
from jarvis_core.shelf import SHELF

ROOT = Path(__file__).parents[1]
# Names, codes and examples that are the same in every language.
SAME = {"label", "status", "jarvis", "bambu", "creality", "YYYY-MM-DD dddd"}


@pytest.fixture(scope="module")
def plugins():
    # Reading the folder loads every plugin anew. Tests that hold an earlier copy
    # must find that same copy afterwards.
    before = {
        name: module
        for name, module in sys.modules.items()
        if name.startswith("plugins.")
    }
    try:
        return discover_plugins(ROOT / "plugins", set(), lambda *_: None)
    finally:
        sys.modules.update(before)


def test_every_plugin_has_a_name_and_a_line_for_people(plugins):
    pytest.importorskip("cv2")
    assert {row["name"] for row in plugins.list_for_ui()} == set(SHELF)


def test_the_page_is_wholly_translated(plugins, monkeypatch):
    seen = []
    told = translations.translate

    def listen(text, language, **values):
        seen.append(text)
        return told(text, language, **values)

    monkeypatch.setattr(translations, "translate", listen)
    ui = SimpleNamespace(
        get_plugins=plugins.list_for_ui, get_plugin_settings=plugins.settings_schemas
    )
    page = Settings(ui)._shelves()
    assert len(page.groups) > 50
    texts = {text for text in seen if text}
    for one in SHELF.values():
        texts |= {one.label, one.about, one.say, *one.steps}
    texts = {text for text in texts if " " in text.strip() and text not in SAME}
    examples = {text for text in texts if "OAuth Client" in text or "Kadıköy" in text}
    for language in ("ru", "uz"):
        known = translations._TRANSLATIONS[language]
        assert sorted(texts - examples - set(known)) == [], language


def test_the_apps_to_connect_are_reached_safely():
    assert len(DIRECTORY) >= 10
    for app in DIRECTORY:
        assert app.url.startswith("https://"), app.name
