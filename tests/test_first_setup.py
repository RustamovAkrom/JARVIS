"""The first start: a model that answers, agreement, and nothing half saved."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from core import secretstore
from jarvis_core import setup
from jarvis_core.model_guides import GUIDES
from jarvis_core.setup import Choice, Setup
from jarvis_core.setup_view import RIGHTS, offer
from memory import config_manager as config
from memory.translations import translate

KEY = "dummy-key-0123456789"
REST = {
    "language": "uz",
    "country": "UZ",
    "system": "windows",
    "control": "ask",
    "agreed": True,
    "consent": True,
}


@pytest.fixture
def profile(tmp_path, monkeypatch):
    path = tmp_path / "api_keys.json"
    monkeypatch.setattr(config, "CONFIG_FILE", path)
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr("core.gemini.api_key", lambda refresh=False: "")
    if not secretstore.available():
        monkeypatch.setattr("core.oskey.key", lambda: b"k" * 32)
    return path


@pytest.fixture
def service():
    """GET answers with `models`, POST with `answer(model)`."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            if self.headers.get("Authorization") != f"Bearer {KEY}" and server.wants:
                return self.send(401, {"error": {"message": f"bad key {KEY}"}})
            if server.models is None:
                return self.send(404, {})
            self.send(200, {"data": [{"id": one} for one in server.models]})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            server.asked.append(body["model"])
            self.send(*server.answer(body))

        def send(self, status, data):
            data = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.models, server.wants, server.asked = ["qwen3:8b", "nomic-embed"], False, []
    server.answer = lambda body: (200, {"choices": [{"message": {"content": "ok"}}]})
    server.address = f"127.0.0.1:{server.server_port}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def make(gemini=""):
    return Setup(translate_en, lambda key: gemini)


def translate_en(text, **values):
    return translate(text, "en", **values)


def test_a_local_model_is_found_checked_and_kept(profile, service):
    one = make()
    told = one.check(Choice("custom_local", address=service.address))
    assert told.ok and told.name == "qwen3:8b" and told.models == ("qwen3:8b",)
    assert not told.warning
    assert not config.ready_to_start(profile), "nothing is kept by a check"
    one.finish(Choice("custom_local", "", service.address, told.name), **REST)
    assert config.ready_to_start(profile)
    assert config.get_provider_mode() == "pipeline"
    assert config.get_provider_selection() == "offline"
    pipeline = config.get_pipeline()
    assert pipeline == {"llm": "openai_compat", "stt": "whisper", "tts": "system_tts"}
    llm = config.get_provider_config("openai_compat")
    assert llm["base_url"] == f"http://{service.address}/v1" and llm["max_tools"]
    # Reading a file or the screen works without Gemini as well.
    assert config.get_sidecar_provider() == "openai_compat"
    kept = json.loads(profile.read_text("utf-8"))
    assert kept["ui_language"] == "uz" and kept["country_code"] == "UZ"
    assert kept["computer_control"] == "ask" and kept["onboarding_completed"]
    assert kept["cloud_voice_consent"] is False and kept["cloud_text_consent"] == ""


def test_gemini_is_kept_as_the_old_window_kept_it(profile):
    one = make()
    assert one.check(Choice("gemini", KEY)).ok
    one.finish(Choice("gemini", KEY), **REST)
    assert config.ready_to_start(profile) and config.get_provider_mode() == "gemini"
    assert KEY not in profile.read_text("utf-8") and config.get_gemini_key() == KEY
    assert json.loads(profile.read_text("utf-8"))["cloud_voice_consent"] is True


def test_a_cloud_key_is_protected_and_the_next_model_is_tried(
    profile, service, monkeypatch
):
    from providers import dialects, llm_openai

    service.wants = True
    service.models = ["claude-sonnet-5-6", "claude-sonnet-5", "claude-haiku-5-5"]
    monkeypatch.setitem(
        dialects._PREFERRED, "127.0.0.1", dialects._PREFERRED["api.anthropic.com"]
    )
    entry = next(one for one in llm_openai.CATALOG if one["id"] == "anthropic")
    monkeypatch.setitem(entry["values"], "base_url", f"http://{service.address}/v1")
    good = service.answer
    service.answer = lambda body: (
        (404, {"error": {"message": "no access to this model"}})
        if body["model"] == "claude-sonnet-5-6"
        else good(body)
    )
    one = make()
    told = one.check(Choice("anthropic", KEY))
    assert told.ok and told.name == "claude-sonnet-5", told
    assert service.asked == ["claude-sonnet-5-6", "claude-sonnet-5"]
    one.finish(Choice("anthropic", KEY, "", told.name), **REST)
    text = profile.read_text("utf-8")
    assert KEY not in text and json.loads(text)["cloud_text_consent"] == "Claude"
    assert config.get_provider_config("openai_compat")["api_key"] == KEY
    assert config.get_provider_selection() == "online"
    assert config.get_online_provider_mode() == "pipeline"


@pytest.mark.parametrize(
    ("change", "words"),
    [
        ({"agreed": False}, "Agree"),
        ({"consent": False}, "Agree"),
        ({"control": "on"}, "without asking"),
        ({"system": "beos"}, "not known"),
        ({"country": "Uzbekistan"}, "Two letters"),
    ],
)
def test_nothing_is_kept_without_the_whole(profile, change, words):
    one = make()
    one.check(Choice("gemini", KEY))
    with pytest.raises(setup.Refused, match=words):
        one.finish(Choice("gemini", KEY), **{**REST, **change})
    assert not profile.exists()


def test_only_what_was_checked_can_be_kept(profile):
    one = make()
    with pytest.raises(setup.Refused, match="Check"):
        one.finish(Choice("gemini", KEY), **REST)
    one.check(Choice("gemini", KEY))
    with pytest.raises(setup.Refused, match="Check"):
        one.finish(Choice("gemini", KEY + "x"), **REST)
    refused = make("Google did not accept the key (HTTP 400).")
    assert not refused.check(Choice("gemini", KEY)).ok
    with pytest.raises(setup.Refused, match="Check"):
        refused.finish(Choice("gemini", KEY), **REST)


def test_what_goes_wrong_is_said_so_that_it_can_be_mended(service):
    one = make()

    def told(**typed):
        answer = one.check(Choice("custom_local", **typed))
        assert not answer.ok and KEY not in answer.text
        return answer.text

    here = service.address
    assert "Paste the key" in one.check(Choice("openai")).text
    assert "look like a key" in one.check(Choice("openai", "my key")).text
    assert "https://" in one.check(Choice("custom", KEY, "http://example.com/v1")).text
    assert "Offline custom endpoints" in told(address="https://example.com/v1")
    assert "does not answer" in told(address="127.0.0.1:9")
    service.wants = True
    assert "not accepted" in told(key="wrong", address=here)
    service.wants = False
    service.models = []
    assert "no model yet" in told(address=here)
    service.models = ["m"]
    error = {"error": {"message": f"Your credit balance is too low {KEY}"}}
    service.answer = lambda body: (400, error)
    assert "no balance" in told(key=KEY, address=here)
    service.answer = lambda body: (500, {"error": {"message": f"oops {KEY}"}})
    assert "refused" in told(key=KEY, address=here)
    service.answer = lambda body: (
        (400, {"error": {"message": "m does not support tools"}})
        if "tools" in body
        else (200, {"choices": [{"message": {"content": "ok"}}]})
    )
    answer = one.check(Choice("custom_local", address=here))
    assert answer.ok and "cannot use tools" in answer.warning


def test_a_service_without_a_list_needs_the_name(service):
    service.models = None
    one = make()
    assert not one.check(Choice("custom_local", address=service.address)).ok
    told = one.check(Choice("custom_local", "", service.address, "typed"))
    assert told.ok and told.name == "typed"


@pytest.mark.parametrize("language", ["en", "ru", "uz"])
def test_the_whole_setup_is_translated(language, monkeypatch):
    monkeypatch.setattr("jarvis_core.setup_view.running", lambda: {"ollama"})
    shown = offer(
        lambda text, **v: translate(text, language, **v), language, only_model=False
    )
    assert [one.id for one in shown.models][:5] == [
        "gemini",
        "openai",
        "anthropic",
        "xai",
        "deepseek",
    ]
    assert [one.id for one in shown.models if one.found] == ["ollama"]
    assert all(bool(one.consent) != one.local for one in shown.models)
    if language != "en":
        english = offer(translate_en, "en", only_model=False)
        for a, b in zip(shown.models, english.models, strict=True):
            assert a.note != b.note and set(a.steps).isdisjoint(b.steps), a.id
        for a, b in zip(shown.terms, english.terms, strict=True):
            assert a.text != b.text
        assert shown.agree != english.agree


def test_every_guide_leads_to_an_entry_of_the_catalogue():
    from providers.llm_openai import CATALOG

    entries = {one["id"]: one for one in CATALOG}
    for one in GUIDES:
        assert one.steps and (one.link.startswith("https://") or one.address)
        if one.id != "gemini":
            assert entries[one.id]["local"] == one.local
            assert one.address or entries[one.id]["values"]["base_url"]


def test_a_choice_does_not_show_its_key():
    from core.ipc import messages as m

    assert KEY not in repr(Choice("gemini", KEY))
    asked = m.CheckModel(model="gemini", key=KEY, address="", name="")
    assert KEY not in repr(asked)


# What stands in the setup beside each choice, and calls that belong to it.
PROMISED = {
    "Look and find out": [
        ("web_search", {"query": "news"}),
        ("file_controller", {"action": "read", "path": "a.txt"}),
        ("screen_process", {}),
    ],
    "Open programs and sites": [
        ("open_app", {"app_name": "notepad"}),
        ("browser_control", {"action": "go_to", "url": "https://example.com"}),
        ("computer_settings", {"action": "volume_up"}),
        ("computer_settings", {"action": "play_pause"}),
    ],
    "Create and change files": [
        ("file_controller", {"action": "write", "path": "a.txt", "content": "x"}),
        ("file_controller", {"action": "move", "path": "a.txt"}),
        ("workspace_files", {"action": "write"}),
    ],
    "Mouse, keyboard and clipboard": [
        ("computer_control", {"action": "click", "x": 1, "y": 1}),
        ("computer_control", {"action": "type", "text": "hi"}),
        ("computer_control", {"action": "paste", "text": "hi"}),
    ],
    "Send, delete, close, shut down": [
        ("send_message", {"receiver": "Dana", "message_text": "hi"}),
        ("file_controller", {"action": "delete", "path": "a.txt"}),
        ("computer_control", {"action": "close_app", "app_name": "notepad"}),
    ],
}


def test_the_setup_promises_what_the_rules_do(profile, monkeypatch):
    from core import tool_policy
    from core.system import target

    # In a terminal typing runs code, which is asked about whatever was chosen.
    monkeypatch.setattr(target, "program", lambda: "notepad.exe")
    monkeypatch.setattr(target, "program_at", lambda *_: "notepad.exe")
    outcome = {"yes": "allow", "asks": "ask", "no": "deny"}
    assert list(PROMISED) == [title for _, title, _, _ in RIGHTS]
    for number, control in enumerate(("off", "ask", "on")):
        config.save_computer_control(control)
        for _, title, _, access in RIGHTS:
            for name, args in PROMISED[title]:
                decision = tool_policy.evaluate(name, args)
                assert decision.outcome == outcome[access[number]], (
                    control,
                    name,
                    args,
                )
        # The tool itself asks before it turns the computer off (core/confirm).
        off = tool_policy.evaluate("computer_settings", {"action": "shutdown"})
        assert off.outcome == ("deny" if control == "off" else "allow")


def test_everything_is_allowed_for_an_hour_and_only_when_confirmed(profile):
    one = make()
    one.check(Choice("gemini", KEY))
    one.finish(Choice("gemini", KEY), **{**REST, "control": "on"}, confirmed=True)
    now = config.get_computer_control()
    assert now["choice"] == "on"
    assert 3500 < now["remaining_seconds"] <= 3600


def test_only_everything_has_to_be_confirmed():
    controls = offer(translate_en, "en", only_model=False).controls
    assert [one.value for one in controls] == ["ask", "on", "off"]
    assert [bool(one.confirm) for one in controls] == [False, True, False]


def test_microphone_voice_and_skills_are_kept_together(profile):
    one = make()
    one.check(Choice("gemini", KEY))
    config.save_plugin_enabled("my_own", False)
    one.finish(
        Choice("gemini", KEY),
        **REST,
        microphone="Headset",
        voice="Puck",
        skills=["quiz", "screen_agent"],
    )
    assert config.get_input_device() == "Headset" and config.get_voice() == "Puck"
    on = config.load_api_keys()["plugins_enabled"]
    assert {name for name, yes in on.items() if yes} == {"quiz", "screen_agent"}
    assert on["my_own"] is False and "gmail_control" not in on


def test_an_older_window_changes_none_of_it(profile):
    one = make()
    one.check(Choice("gemini", KEY))
    one.finish(Choice("gemini", KEY), **REST)
    kept = config.load_api_keys()
    assert "plugins_enabled" not in kept and config.get_voice() == "Charon"


def test_every_skill_of_the_setup_exists_and_needs_no_account():
    from jarvis_core.setup_view import SKILLS, VOICES
    from jarvis_core.shelf import PLUGIN, SHELF

    names = [name for _, _, group in SKILLS for name in group]
    assert len(names) == len(set(names))
    assert all(SHELF[name].shelf == PLUGIN and not SHELF[name].needs for name in names)
    assert list(VOICES) == config.AVAILABLE_VOICES


@pytest.mark.parametrize(
    ("heard", "ok", "words"),
    [
        ({"ok": True, "level": 0.5, "device": "x"}, True, "hear you well"),
        ({"ok": False, "level": 0.05, "device": "x"}, False, "quietly"),
        ({"ok": False, "level": 0.0, "device": "x"}, False, "hear nothing"),
        ({"ok": False, "level": 0.0, "device": "unknown"}, False, "cannot be opened"),
    ],
)
def test_a_microphone_is_tried(monkeypatch, heard, ok, words):
    monkeypatch.setattr("core.audio_devices.measure_input", lambda *_: heard)
    told = make().try_microphone("", lambda _level: None)
    assert told[0] is ok and words in told[1]


def test_a_voice_is_asked_for_once_and_only_with_a_good_key(monkeypatch, capsys):
    asked, played = [], []

    def say(text, voice, key):
        asked.append((voice, key))
        if voice == "Kore":
            raise RuntimeError(key)
        return b"sound"

    monkeypatch.setattr("core.gemini.say", say)
    monkeypatch.setattr("core.audio_devices.play_sound", lambda *a: played.append(a[1]))
    one = make()
    with pytest.raises(setup.Refused):
        one.hear_voice("Puck")
    one.check(Choice("gemini", KEY))
    one.hear_voice("Puck")
    one.hear_voice("Puck")
    assert asked == [("Puck", KEY)] and played == [b"sound"] * 2
    with pytest.raises(setup.Refused, match="did not answer"):
        one.hear_voice("Kore")
    with pytest.raises(setup.Refused):
        one.hear_voice("Somebody")
    assert KEY not in capsys.readouterr().out
