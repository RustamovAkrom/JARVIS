"""Defects found by calling every tool through the running core (2026-12-25)."""

import re
import sys  # noqa: F401  (skipif)
from pathlib import Path

import pytest

from core import outcome

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "answer, failed",
    [
        ("Conversation memory disabled. No new exchanges will be stored.", False),
        ("Conversation memory is disabled and nothing has been stored.", True),
        ("Auto-pause disabled. Your webcam presence monitoring is stopped.", False),
        ("Could not read file: no such column", True),
        (outcome.untrusted("file", "AI processing failed: no model"), True),
        (outcome.untrusted("web", "1. **Bank failure: what now**\n   Error: 5"), False),
        ("CPU 5%\nLast error: none", False),
        ("", False),
    ],
)
def test_a_switch_turned_off_is_no_failure(answer, failed):
    assert outcome.reads_as_failure(answer) is failed


def test_questions_are_sentences_and_not_names_of_texts():
    """`t("confirm.run_code")` stood on the button as "confirm.run_code"."""
    for path in [*ROOT.glob("plugins/*.py"), *ROOT.glob("actions/*.py")]:
        text = path.read_text(encoding="utf-8")
        assert not re.search(r'\bt\(\s*f?"[a-z]+(\.[a-z_]+)+"', text), path.name


def test_the_tariff_is_kept(monkeypatch):
    electricity = pytest.importorskip("plugins.pc_electricity_cost")
    from memory import config_manager

    kept = {}
    monkeypatch.setattr(
        config_manager, "save_plugin_config", lambda name, v: kept.update({name: v})
    )
    said = electricity.run({"action": "set_rate", "rate": 600})
    assert "600.00" in said and kept == {
        "pc_electricity_cost": {"tariff_per_kwh": "600.00"}
    }


def test_a_table_with_a_broken_letter_is_read(tmp_path):
    pytest.importorskip("pandas")
    from actions.file_processor import _process_data

    table = tmp_path / "a.csv"
    table.write_bytes(b"name,price\nTea,3\nCaf\xe9,5\n")
    assert "Rows: 2, Columns: 2" in _process_data(table, "csv", "info", {})


def test_unknown_data_of_the_user_is_not_made_up(monkeypatch):
    from actions import computer_control

    monkeypatch.setattr(computer_control, "_user_profile", lambda: {})
    said = computer_control.computer_control({"action": "user_data", "field": "email"})
    assert "not known" in said and "@" not in said


def test_refresh_means_the_city_on_the_board(monkeypatch):
    pytest.importorskip("PyQt6")
    from plugins import weather_dashboard as weather

    asked = []

    def weather_for(city):
        asked.append(city)
        now = {"temperature_2m": 5, "weather_code": 0}
        return {"name": city}, {"current": now, "daily": {"time": ["2026-12-25"]}}

    monkeypatch.setattr(weather, "_last_city", "")
    monkeypatch.setattr(weather._data, "weather_for", weather_for)
    monkeypatch.setattr(weather._data, "show_weather", lambda *a: True)
    monkeypatch.setattr(weather.panels, "can_show", lambda player: True)
    player = type("Player", (), {})()
    assert "Which city" in weather.run({"action": "refresh"}, player)
    weather.run({"city": "Tashkent"}, player)
    assert "Tashkent" in weather.run({"action": "refresh"}, player)
    assert asked == ["Tashkent", "Tashkent"]


def test_a_project_opened_without_the_old_window_is_the_selected_one(
    monkeypatch, tmp_path
):
    import io

    from jarvis_core.console import ConsoleUi
    from memory import config_manager

    opened = []
    monkeypatch.setattr(config_manager, "add_project_to_history", opened.append)
    ui = ConsoleUi(io.StringIO(), tmp_path / "chat.json", lambda: True)
    ui.open_project(str(tmp_path))
    assert opened == [str(tmp_path)]


def _forecast(_city, _days=7):
    day = {"date": "2026-12-26", "symbol": "snow", "min_c": -8.4, "max_c": -2}
    return {
        "place": "Tashkent, Uzbekistan",
        "now": {"temp_c": -6, "symbol": "cloudy", "feels_c": -9, "wind_kmh": 4},
        "daily": [{**day, "rain_mm": 1.2, "rain_pct": None}],
    }


def test_the_weather_is_told_and_not_searched_for(monkeypatch):
    from actions import weather_report as weather

    monkeypatch.setattr(weather.weather_met, "forecast_days", _forecast)
    monkeypatch.setattr(weather.webbrowser, "open", lambda url: 1 / 0)
    monkeypatch.setattr(weather, "_asked", "")
    assert "status=ask" in weather.weather_action({})
    said = weather.weather_action({"city": "Tashkent", "time": "tomorrow"})
    assert "Now -6°C, cloudy" in said and "2026-12-26: -8 to -2°C, snow" in said
    assert "tomorrow" in said and weather.last_city() == "Tashkent"

    monkeypatch.setattr(weather.webbrowser, "open", lambda url: True)
    monkeypatch.setattr(weather.weather_met, "forecast_days", lambda c: 1 / 0)
    assert "status=failed" in weather.weather_action({"city": "Tashkent"})


def test_a_confirmed_deletion_of_all_history_happens(monkeypatch, tmp_path):
    from actions import recall_conversation as recall
    from memory import conversations

    monkeypatch.setattr(conversations, "DIR", tmp_path)
    monkeypatch.setattr(conversations, "flush", lambda: None)
    (tmp_path / "2026-12-25.jsonl").write_text("{}\n")
    handler = recall.TOOL["handler"]
    assert "not performed" in handler({"action": "forget"})
    assert "Deleted 1" in handler({"action": "forget", "everything": True})
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "usual, there, taken",
    [
        ("yandex", {"yandex", "edge"}, "yandex"),
        ("yandex", {"edge"}, "edge"),
        ("chrome", {"edge", "firefox"}, "edge"),
        ("chrome", set(), "chrome"),
    ],
)
def test_a_browser_that_is_there_is_controlled(monkeypatch, usual, there, taken):
    from actions import browser_control as browser

    monkeypatch.setattr(browser, "_detect_default_browser", lambda: usual)
    monkeypatch.setattr(browser, "_is_installed", there.__contains__)
    assert browser._browser_to_control() == taken


def test_a_page_opened_by_the_system_is_the_one_read_next(monkeypatch):
    from actions import browser_control as browser

    monkeypatch.setattr(browser, "open_target", lambda url: None)
    browser._registry.pop_native_url()
    said = browser.browser_control({"action": "go_to", "url": "example.com"})
    assert said.startswith("status=unverified")
    assert browser._registry.pop_native_url() == "https://example.com"


@pytest.mark.skipif("sys.platform != 'win32'")
def test_the_sound_switch_works_on_any_thread():
    """Reads only. "unmute" failed on a thread where COM had not started."""
    from concurrent.futures import ThreadPoolExecutor

    from core.system import volume

    if volume.volume_mute_get() is None:
        pytest.skip("this computer has no speakers")
    with ThreadPoolExecutor(1) as other:
        assert other.submit(volume.volume_mute_get).result() is not None


def test_unread_flights_are_not_said_to_be_missing(monkeypatch):
    from plugins import flight_finder as flights

    page = "Turkish Airlines 08:10 - 11:20 $312"
    monkeypatch.setattr(flights, "_reads_pages", lambda: True)
    monkeypatch.setattr(flights, "_search_flights_browser", lambda *a: (page, "u"))
    trip = {"origin": "TAS", "destination": "IST", "date": "tomorrow"}
    monkeypatch.setattr(flights, "_parse_flights_with_gemini", lambda *a: None)
    assert page in flights.flight_finder(trip)
    monkeypatch.setattr(flights, "_parse_flights_with_gemini", lambda *a: [])
    assert "couldn't find any flights" in flights.flight_finder(trip)


def test_a_camera_in_use_is_said_to_be_in_use(monkeypatch):
    """The reason was read from an attribute that did not exist."""
    from actions import screen_processor
    from core import cameras

    monkeypatch.setattr(cameras.Camera, "open", lambda self: False)
    monkeypatch.setattr(cameras, "in_use_by", lambda: "Zoom")
    monkeypatch.setattr(screen_processor, "_get_camera_index", lambda: 0)
    monkeypatch.setattr(screen_processor, "_CV2", True)
    with pytest.raises(RuntimeError, match="Zoom is using the camera"):
        screen_processor._capture_camera()


def test_questions_are_asked_in_the_language_of_the_person(monkeypatch):
    from core import i18n, tool_policy

    monkeypatch.setattr(i18n, "current", lambda: "ru")
    for name, args in (
        ("recall_conversation", {"action": "forget", "everything": True}),
        ("file_processor", {"action": "run", "file_path": "a.py"}),
        ("telegram_remote", {"action": "pair"}),
    ):
        title = tool_policy.evaluate(name, args).title
        assert re.search("[а-я]{4}", title), title
    said = tool_policy._computer_question("file_controller", "delete", {"path": "a"})
    assert said[0] == "Переместить в корзину: a?"
    for rule in tool_policy.RULES.values():
        if rule.detail:
            assert i18n.t(rule.detail) != rule.detail
    for asked in tool_policy._ASKED.values():
        assert i18n.t(asked) != asked


def test_code_without_a_file_is_not_asked_about(monkeypatch):
    """The question on the screen was empty: nobody could know what would run."""
    from core import confirm
    from plugins import code_helper

    asked = []
    monkeypatch.setattr(confirm, "request", lambda **k: asked.append(k) or "")
    said = code_helper.run({"action": "run", "code": "print(1)"})
    assert said.startswith("status=ask") and not asked
    code_helper.run({"action": "run", "file_path": "C:/x/a.py"})
    assert "C:/x/a.py" in asked[0]["detail"]


def test_a_song_can_be_fetched_by_its_name(monkeypatch):
    from plugins import _media_link as media

    monkeypatch.setattr(media, "copied", lambda: "https://a.b/c")
    assert media.wanted("") == "https://a.b/c"
    assert media.wanted(" https://youtu.be/x ") == "https://youtu.be/x"
    assert media.wanted("youtube.com/watch?v=x") == "https://youtube.com/watch?v=x"
    assert media.wanted("Yulduz Usmonova") == "ytsearch1:Yulduz Usmonova"
    assert media.found({"title": "a"}) == {"title": "a"}
    assert media.found({"entries": [None, {"title": "b"}]}) == {"title": "b"}
    with pytest.raises(ValueError, match="nothing was found"):
        media.found({"entries": []})
