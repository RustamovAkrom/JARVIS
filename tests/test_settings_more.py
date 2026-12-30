"""The settings of the models, the connected apps, the schedules and the phone."""

import subprocess
import sys

import pytest

import core.connected_apps.service  # noqa: F401 - the module is taken below
from core.routines import runtime
from core.routines.engine import RoutineEngine
from core.system import autostart
from jarvis_core import settings_models
from jarvis_core.setting import Refused
from memory import config_manager as config
from memory import translations
from providers import registry
from tests.test_settings_list import (  # noqa: F401 - fixtures
    KEY,
    Assistant,
    assistant,
    change,
    everything,
    own_files,
    settings,
)

# ruff: noqa: F811

# The package has an attribute of the same name, which is not the module.
apps_module = sys.modules["core.connected_apps.service"]

OLLAMA = "openai_compat/ollama"
GROQ = "openai_compat/groq"


def refused(settings, id, value=""):
    with pytest.raises(Refused) as told:
        change(settings, id, value)
    return str(told.value)


# ── models ───────────────────────────────────────────────────────────────────


def test_a_local_model_is_chosen_and_used(settings, assistant):
    assert "AI model" in refused(settings, "engine", "offline")
    change(settings, "model:offline:llm", OLLAMA)
    assert "Model" in refused(settings, "engine", "offline")
    assert not assistant.told
    change(settings, "model:offline:llm:model", "qwen3")
    change(settings, "engine", "offline")
    assert config.get_provider_mode() == "pipeline"
    assert config.get_pipeline("offline")["llm"] == "openai_compat"
    assert config.get_provider_config("openai_compat")["model"] == "qwen3"
    assert assistant.told == [("devices",)]
    # In use now, so a change is taken up at once.
    change(settings, "model:offline:llm:model", "llama3")
    assert len(assistant.told) == 2


def test_choosing_for_one_place_leaves_the_other_as_it_is(settings):
    change(settings, "model:offline:llm", OLLAMA)
    change(settings, "model:offline:tts", "system_tts/system")
    change(settings, "model:online:llm", GROQ)
    assert config.get_pipeline("offline") == {
        "llm": "openai_compat",
        "tts": "system_tts",
    }
    assert settings.find("model:offline:llm").value == OLLAMA
    assert config.get_provider_selection() == "online"
    assert config.get_provider_mode() == "gemini"


def test_a_key_is_not_carried_to_another_service(settings):
    change(settings, "model:online:llm", GROQ)
    change(settings, "model:online:llm:api_key", KEY)
    assert settings.find("model:online:llm:api_key").filled
    change(settings, "model:online:llm", "openai_compat/openai")
    assert not settings.find("model:online:llm:api_key").filled
    assert not config.get_provider_config("openai_compat", "online")["api_key"]


def test_choosing_the_same_again_keeps_the_key(settings):
    change(settings, "model:online:llm", GROQ)
    change(settings, "model:online:llm:api_key", KEY)
    change(settings, "model:online:llm", GROQ)
    assert settings.find("model:online:llm:api_key").filled
    assert KEY not in repr(settings.pages())


def test_the_local_model_stays_in_the_own_network(settings):
    change(settings, "model:offline:llm", "openai_compat/custom_local")
    refused(settings, "model:offline:llm:base_url", "https://example.com/v1")
    change(settings, "model:offline:llm:base_url", "http://192.168.1.5:1234/v1")
    assert "192.168.1.5" in settings.find("model:offline:llm:base_url").value


class Server:
    def models(self, timeout):
        return ["small", "large"]

    def probe(self, check_vision=True):
        assert check_vision is False
        raise RuntimeError(f"refused {KEY}")


def test_the_models_of_a_server_are_offered(settings, monkeypatch):
    monkeypatch.setattr(registry, "build", lambda pid, cfg: Server())
    change(settings, "model:offline:llm", OLLAMA)
    model = "model:offline:llm:model"
    assert settings.find(model).kind == "text"
    assert "2" in change(settings, "model:offline:llm!list", "")
    assert [value for value, _ in settings.find(model).options] == [
        "",
        "small",
        "large",
    ]
    change(settings, model, "large")
    assert settings.find(model).value == "large"


def test_a_failed_test_does_not_repeat_the_key(settings, monkeypatch):
    monkeypatch.setattr(registry, "build", lambda pid, cfg: Server())
    change(settings, "model:online:llm", GROQ)
    change(settings, "model:online:llm:api_key", KEY)
    text = refused(settings, "model:online:llm!test")
    assert "refused" in text and KEY not in text


def test_what_is_missing_is_installed_after_a_question(settings, monkeypatch):
    ran = []

    def run(command, **_):
        # The system monitor of another test may still ask its own programs.
        if command[0] == sys.executable:
            ran.append(command)
        return subprocess.CompletedProcess(command, 0, b"")

    monkeypatch.setattr(settings_models, "find_spec", lambda name: None)
    monkeypatch.setattr(settings_models.subprocess, "run", run)
    change(settings, "model:offline:stt", "whisper/local")
    install = settings.find("model:offline:stt!install")
    assert install.confirm and install.slow
    install.write("")
    assert ran == [[sys.executable, "-m", "pip", "install", "faster-whisper"]]
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    with pytest.raises(Refused):
        install.write("")


def test_background_requests_use_the_one_model_of_the_services(settings):
    change(settings, "model:online:llm", GROQ)
    change(settings, "model:online:llm:model", "m")
    change(settings, "online_mode", "pipeline")
    assert config.get_provider_mode() == "pipeline"
    background = settings.find("model:online:sidecar")
    assert [value for value, _ in background.options] == ["", "openai_compat"]
    background.write("openai_compat")
    change(settings, "sidecar_first", "on")
    assert config.get_sidecar_provider() == "openai_compat"
    assert config.get_sidecar_first()


@pytest.mark.parametrize("ears", ["whisper/local", "whisper/groq"])
@pytest.mark.parametrize("model", [OLLAMA, GROQ, "openai_compat/gemini"])
@pytest.mark.parametrize("voice", ["piper/piper", "system_tts/system", "elevenlabs/"])
def test_any_combination_is_taken(settings, monkeypatch, ears, model, voice):
    from core.engine_choice import EngineChoice
    from providers.llm_openai import OpenAICompatLLM

    monkeypatch.setattr(OpenAICompatLLM, "can_see", lambda self: False)
    known = settings._models._entries("online", "tts")
    voice = next(name for name in known if name.startswith(voice))
    for slot, name in (("stt", ears), ("llm", model), ("tts", voice)):
        change(settings, f"model:online:{slot}", name)
    change(settings, "model:online:llm:model", "m")
    change(settings, "online_mode", "pipeline")
    log = []
    choice = EngineChoice(log.append)
    assert choice.resolve() is not None and not choice.setup_error, log
    chosen = config.get_pipeline("online")
    assert list(map(chosen.get, ("stt", "llm", "tts"))) == [
        name.partition("/")[0] for name in (ears, model, voice)
    ]
    entry = registry.build("whisper", config.get_provider_config("whisper"))
    assert entry.here == (ears == "whisper/local")


def test_offline_offers_only_what_is_here(settings):
    for slot in ("stt", "llm", "tts"):
        offered = settings._models._entries("offline", slot).values()
        assert offered and all(entry["local"] for entry, _ in offered)


def test_the_key_of_gemini_serves_the_text_model_at_google_only(settings):
    config.save_gemini_key(KEY)
    change(settings, "model:online:llm", "openai_compat/gemini")
    stored = config.get_providers()["creds_online"]["openai_compat"]
    assert not stored["api_key"], "it is not copied"
    assert config.get_provider_config("openai_compat", "online")["api_key"] == KEY
    config.save_provider_config(
        "openai_compat", {"base_url": "https://example.com/v1"}, "online"
    )
    assert not config.get_provider_config("openai_compat", "online")["api_key"]


def test_a_model_for_this_computer_step_by_step(settings, assistant, monkeypatch):
    from core import local_models

    page = "AI without internet"
    asked = []
    monkeypatch.setattr(
        local_models, "machine", lambda: local_models.Machine(15.3, 8, "RTX", 4)
    )
    monkeypatch.setattr(settings_models.webbrowser, "open", asked.append)
    change(settings, "ollama_page")
    assert asked == ["https://ollama.com/download"]
    assert "not found" in refused(settings, "ollama_again")
    monkeypatch.setattr(local_models, "program", lambda: "ollama")
    assert "found" in change(settings, "ollama_again")
    assert settings.find("ollama_start")
    monkeypatch.setattr(local_models, "installed", lambda *_: [])
    settings._models._ollama = (0.0, None)
    group = next(
        g for p in settings.pages() for g in p.groups if g.title.startswith(page)
    )
    assert "8 cores" in group.note and "qwen3.5:4b" in group.note
    assert "recommended" in dict(settings.find("ollama_model").options)["qwen3.5:4b"]
    use = settings.find("ollama_use")
    assert "4 GB" in use.confirm and use.slow
    change(settings, "ollama_model", "qwen3.5:2b")
    monkeypatch.setattr(local_models, "fetch", lambda tag, _: f"jarvis-{tag}")
    assert "qwen3.5:2b" in change(settings, "ollama_use")
    assert config.get_provider_selection() == "offline"
    assert set(config.get_pipeline("offline")) == {"llm", "stt", "tts"}
    llm = config.get_provider_config("openai_compat", "offline")
    assert llm["model"] == "jarvis-qwen3.5:2b" and "11434" in llm["base_url"]
    assert assistant.told

    def full(tag, _):
        raise OSError(28, "No space left")

    monkeypatch.setattr(local_models, "fetch", full)
    assert "no free space" in refused(settings, "ollama_use")


def test_everything_is_checked_and_each_part_named(settings, monkeypatch):
    change(settings, "model:offline:llm", OLLAMA)
    change(settings, "model:offline:llm:model", "m")
    change(settings, "model:offline:tts", "system_tts/system")
    change(settings, "engine", "offline")

    class Part:
        def __init__(self, ok):
            self.probe = lambda: (ok, "It works." if ok else "AI model: broken.")

    monkeypatch.setattr(registry, "build", lambda pid, _: Part(pid == "system_tts"))
    told = refused(settings, "model_check").splitlines()
    assert told == [
        "✗ Speech recognition: Not chosen.",
        "✗ AI model: broken.",
        "✓ Spoken voice: It works.",
    ]


@pytest.mark.parametrize("language", ["ru", "uz"])
def test_every_provider_is_translated(settings, monkeypatch, language):
    known, missing = translations._TRANSLATIONS[language], set()

    def translate(text, *_, **values):
        if text and text not in known:
            missing.add(text)
        return text.format(**values)

    monkeypatch.setattr(translations, "translate", translate)
    models = settings._models
    for env in ("offline", "online"):
        for slot in ("stt", "llm", "tts"):
            for name, (entry, provider) in models._entries(env, slot).items():
                translate(entry.get("note", ""))
                list(models._fields("x", env, slot, entry, provider))
                list(models._buttons("x", env, entry, provider))

    for app in apps_module.service.native_catalog():
        translate(app.description)
    assert not missing


# ── connected apps ───────────────────────────────────────────────────────────


@pytest.fixture
def github(monkeypatch):
    adapter = apps_module.service._native_adapters["github"]
    monkeypatch.setattr(adapter, "health_check", lambda cid: True)
    return adapter


def the_app(settings):
    row = apps_module.service.connections()[0]
    id = next(o.id for o in everything(settings) if o.id.startswith("app:"))
    return id, row


def test_an_app_is_connected_changed_and_removed(settings, assistant, github):
    assistant.on_connected_apps_changed = lambda: assistant.told.append("apps")
    change(settings, "new:github:token", KEY)
    id, row = the_app(settings)
    assert row["status"] == "connected" and assistant.told == ["apps"]
    assert settings.find("new:github:token") is None
    assert KEY not in repr(settings.pages())

    alone = settings.find(f"{id}:read")
    assert alone.value == "off" and alone.confirm and alone.confirm_value == "on"
    alone.write("on")
    tool = next(o for o in everything(settings) if o.id.startswith(f"{id}:tool:"))
    tool.write("off")
    _, row = the_app(settings)
    assert row["metadata"]["auto_approve_read_only"] is True
    assert row["metadata"]["blocked_tools"] == [github.tools[0].name]

    change(settings, id, "off")
    assert settings.find(id).value == "off"
    assert settings.find(f"{id}!remove").confirm
    change(settings, f"{id}!remove", "")
    assert not apps_module.service.connections()


def test_a_connection_that_fails_says_why(settings, github, monkeypatch):
    def fail(cid):
        raise RuntimeError(f"token={KEY} expired")

    monkeypatch.setattr(github, "health_check", fail)
    text = refused(settings, "new:github:token", KEY)
    assert "expired" in text and KEY not in text


def test_only_programs_of_the_list_can_be_started(settings, monkeypatch, tmp_path):
    started = []
    monkeypatch.setattr(
        apps_module.runtime,
        "connect_stdio",
        lambda cid, command, args, env: started.append([command, *args]) or [],
    )
    offered = [value for value, _ in settings.find("new:ready").options]
    assert "filesystem" in offered and "postgres" not in offered
    change(settings, "new:ready", "filesystem")
    refused(settings, "new:ready!")
    change(settings, "new:ready:allowed-path", "--anything")
    refused(settings, "new:ready!")
    assert not started
    change(settings, "new:ready:allowed-path", str(tmp_path))
    assert "npx" in settings.find("new:ready!").confirm
    change(settings, "new:ready!", "")
    package = "@modelcontextprotocol/server-filesystem"
    assert started == [["npx", "-y", package, str(tmp_path)]]
    # Nothing in the list takes a program or its arguments.
    ids = [one.id for one in everything(settings)]
    assert not [id for id in ids if "command" in id or "args" in id]


def test_a_server_is_added_by_its_address(settings, monkeypatch):
    asked = []
    monkeypatch.setattr(
        apps_module.runtime,
        "connect_http",
        lambda cid, url, headers: asked.append((url, headers)) or [],
    )
    change(settings, "new:address:name", "Notes")
    change(settings, "new:address:url", "file:///etc/passwd")
    refused(settings, "new:address!")
    change(settings, "new:address:url", "https://notes.test/mcp")
    change(settings, "new:address:token", KEY)
    assert KEY not in repr(settings.pages())
    change(settings, "new:address!", "")
    assert asked == [("https://notes.test/mcp", {"Authorization": f"Bearer {KEY}"})]
    assert not settings.find("new:address:token").filled


def test_telegram_is_signed_in_step_by_step(settings, monkeypatch):
    service = apps_module.service
    adapter = service._native_adapters["telegram_personal"]
    monkeypatch.setattr(adapter, "begin_login", lambda *given: {"sent": True})
    monkeypatch.setattr(adapter, "health_check", lambda cid: True)

    def finish(phone, code, password=None):
        if not password:
            return {"two_factor_required": True}
        return {"api_id": 1, "api_hash": "h", "session_string": KEY, "user": {}}

    monkeypatch.setattr(adapter, "finish_login", finish)
    chats = [{"chat_id": "77", "name": "Family", "type": "Chat"}]
    monkeypatch.setattr(adapter, "execute", lambda *_: chats)
    new = "new:telegram_personal"
    refused(settings, f"{new}!code")
    for part, value in (("api", "1"), ("hash", KEY), ("phone", "+998")):
        change(settings, f"{new}:{part}", value)
    assert settings.find(f"{new}:code") is None
    change(settings, f"{new}!code", "")
    change(settings, f"{new}:code", "12345")
    refused(settings, f"{new}!")
    change(settings, f"{new}:password", KEY)
    change(settings, f"{new}!", "")
    id, _ = the_app(settings)
    change(settings, f"{id}:may:read_history", "on")
    # The button itself is the permission; no other question follows.
    change(settings, f"{id}!chats", "")
    change(settings, f"{id}:chat:77", "on")
    _, row = the_app(settings)
    assert row["metadata"]["telegram_allowed_chats"] == ["77"]
    assert row["metadata"]["telegram_permissions"]["read_history"] is True
    assert row["metadata"]["telegram_permissions"]["ai_access"] is False
    assert KEY not in repr(settings.pages())


def test_a_tool_of_the_model_still_asks_for_the_chats(settings, github):
    """`asked_for` belongs to the settings; the ordinary way has no such thing."""
    import core.connected_apps.agent  # noqa: F401

    source = open(
        sys.modules["core.connected_apps.agent"].__file__, encoding="utf-8"
    ).read()
    assert "asked_for" not in source and "telegram_chats" not in source


# ── schedules, phone and program ─────────────────────────────────────────────


@pytest.fixture
def engine(tmp_path, monkeypatch):
    engine = RoutineEngine(tmp_path / "routines.json", host=None)
    monkeypatch.setattr(runtime, "_engine", engine)
    rule = {"type": "weekly", "time": "09:00", "days": []}
    engine.add("Water", "say", "Drink", {"type": "time", "rule": rule})
    return engine


def test_schedules_are_switched_and_deleted(settings, engine):
    (row,) = engine.list()
    id = f"schedule:{row['id']}"
    change(settings, id, "off")
    assert not engine.get(row["id"])["enabled"]
    delete = settings.find(f"{id}!")
    assert delete.confirm
    delete.write("")
    assert not engine.list()
    with pytest.raises(Refused):
        delete.write("")
    change(settings, "quiet_hours", "23:00-7:00")
    assert settings.find("quiet_hours").value == "23:00-07:00"
    refused(settings, "quiet_hours", "at night")


def test_the_code_for_the_phone_is_shown_and_ends(settings, assistant, monkeypatch):
    refused(settings, "phone")
    url = "http://192.168.1.2:8000"
    login = f"{url}/auto-login?key=abc"
    assistant.on_remote_clicked = lambda: (url, "abc", login, url, "")
    assert settings.find("phone_code") is None
    change(settings, "phone", "")
    rows = settings.find("phone_code").value.split("\n")
    assert len(rows) > 20 and all(len(row) == len(rows) for row in rows)
    assert set("".join(rows)) == {"0", "1"}
    settings._phone = (0.0, settings._phone[1])
    assert settings.find("phone_code") is None


def test_the_window_starts_with_the_computer(settings):
    assert settings.find("autostart").value == "off"
    change(settings, "autostart", "on")
    assert "/jarvis-desktop" in autostart.entry()
    assert settings.find("autostart").value == "on"
    change(settings, "autostart", "off")
    assert not autostart.entry()
    autostart.turn_on(["python", "main.py"])
    assert settings.find("autostart").value == "old"


def test_a_project_folder_is_remembered(settings, tmp_path):
    change(settings, "workspace", str(tmp_path))
    assert config.get_workspace_path() == str(tmp_path.resolve())
    change(settings, "workspace", "")
    assert config.get_workspace_path() == ""


def test_defaults_come_back_after_a_question(settings, tmp_path):
    change(settings, "country", "UZ")
    assert settings.find("defaults").confirm
    assert "backups" in change(settings, "defaults", "")
    assert config.get_country_code() == ""
    assert list((tmp_path / "backups").glob("*/api_keys.json"))


def test_updates_are_looked_for(settings, monkeypatch):
    from core import update_service

    def offline(self):
        raise OSError("no network")

    monkeypatch.setattr(update_service.UpdateService, "check_for_updates", offline)
    assert "network" not in refused(settings, "updates")


def test_an_installed_window_looks_itself(settings, monkeypatch, tmp_path):
    from types import SimpleNamespace

    from core import runtime_paths

    asked = []
    settings._ui.look_for_updates = lambda: asked.append(True)
    here = SimpleNamespace(
        mode="installed",
        logs_dir=tmp_path,
        plugins_dir=tmp_path / "plugins",
        user_data_root=tmp_path,
        isolated=True,
    )
    monkeypatch.setattr(runtime_paths, "PATHS", here)
    change(settings, "updates", "")
    assert asked == [True]


def test_about_shows_the_version_and_all_about_updates(settings, monkeypatch):
    from core.system import opening
    from core.version import APP_RELEASE_VERSION

    page = settings.pages()[-1]
    assert page.id == "about"
    assert APP_RELEASE_VERSION in page.groups[0].title
    updates = [one.id for one in page.groups[1].settings]
    assert updates == ["auto_updates", "updates", "news"]
    assert page.groups[1].note, "a copy from source cannot replace itself"
    opened = []
    monkeypatch.setattr(opening, "open_target", lambda target: opened.append(target))
    for id in ("project", "report", "news", "logs"):
        change(settings, id, "")
    assert [one.startswith("https://github.com/") for one in opened] == [True] * 3 + [
        False
    ]


def test_how_updates_come_is_chosen(settings):
    assert settings.find("auto_updates").value == "install"
    change(settings, "auto_updates", "tell")
    assert config.updates_wanted() == "tell"
