"""Every setting as data, so that a window can show and change it.

A window names a setting by its id. Only an id that is in the list built here
can be changed, and only to a value that its own `write` accepts, so the
connection cannot reach any other key of the settings file.

A secret is never read out: the window learns whether one is stored.
"""

from __future__ import annotations

import hashlib
import re
import secrets
import time
from dataclasses import replace
from typing import Any

from jarvis_core.setting import (
    OFF,
    Group,
    Option,
    Page,
    Refused,
    Setting,
    _choice,
    _first_sentence,
    _number,
    _t,
    _text,
    _toggle,
)
from jarvis_core.settings_apps import Apps, page_button
from jarvis_core.settings_models import Models
from jarvis_core.settings_skills import Skills
from jarvis_core.shelf import ADD, CONNECTOR, PAGES, PLUGIN, SHELF, SKILL, About

_SECRET = re.compile(r"password|passcode|passphrase|secret|token|api_?key", re.I)


def check_gemini_key(key: str) -> str:
    """Why Google does not accept the key, or ""."""
    import json
    import urllib.error
    import urllib.request

    request = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1",
        headers={"x-goog-api-key": key, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            answer = json.loads(response.read().decode("utf-8"))
        known = isinstance(answer, dict) and "models" in answer
        return "" if known else _t("The API returned an unexpected response.")
    except urllib.error.HTTPError as exc:
        return _t("Google did not accept the key (HTTP {code}).", code=exc.code)
    except (OSError, ValueError):
        return _t("Google could not be reached, so the key was not checked.")


def _about(plugin: dict) -> About:
    """What a plugin is called here. One of the person says it itself."""
    name = plugin["name"]
    if name in SHELF and not plugin.get("external"):
        return SHELF[name]
    return About(
        str(plugin.get("label") or name.replace("_", " ").capitalize())[:80],
        str(plugin.get("summary") or _first_sentence(plugin["description"]))[:300],
        "puzzle",
    )


class Settings:
    """Built from the settings file at every reading; keeps nothing but what a
    button needs once."""

    def __init__(self, ui: Any) -> None:
        self._ui = ui  # its callbacks tell the running assistant
        self._once: dict[tuple[str, str], str] = {}
        self._models = Models(
            self.engine_changed,
            getattr(ui, "show_setup", None),
            getattr(ui, "write_log", print),
            anew=lambda: self._tell("on_voice_change"),
        )
        self._apps = Apps(lambda: self._tell("on_connected_apps_changed"))
        self._skills = Skills(lambda: self._tell("on_connected_apps_changed"))
        self._phone: tuple[float, tuple] = (0.0, ())  # until when, what to show

    def pages(self) -> list[Page]:
        return [
            Page("general", _t("General"), self._general()),
            Page("assistant", _t("Assistant"), self._assistant()),
            Page("models", _t("AI Providers"), self._models.groups(self._key())),
            Page("voice", _t("Voice & Audio"), self._voice()),
            Page("control", _t("Security & Permissions"), self._control()),
            Page("schedules", _t("Schedules"), self._schedules()),
            Page("memory", _t("Memory"), self._memory()),
            self._shelves(),
            Page("about", _t("About JARVIS"), self._about()),
        ]

    def find(self, id: str) -> Setting | None:
        for page in self.pages():
            for group in page.groups:
                for setting in group.settings:
                    if setting.id == id:
                        return setting
        return None

    def _tell(self, callback: str, *values: Any) -> Any:
        call = getattr(self._ui, callback, None)
        return call(*values) if call is not None else None

    # ── pages ────────────────────────────────────────────────────────────────

    def _general(self) -> tuple[Group, ...]:
        from memory import config_manager as c
        from memory.translations import LANGUAGES

        presence = c.get_presence_settings()
        look = c.get_look()

        def country(value: str) -> None:
            code = value.upper()
            if code and not re.fullmatch(r"[A-Z]{2}", code):
                raise Refused(_t("Two letters, for example UZ."))
            c.save_country_code(code)

        def present(**change: Any) -> None:
            self._tell(
                "on_presence_settings_changed", c.save_presence_settings(**change)
            )

        return (
            Group(
                _t("Language & region"),
                (
                    _choice(
                        "language",
                        "Interface language",
                        c.get_ui_language(),
                        LANGUAGES.items(),
                        c.save_ui_language,
                        translated=False,
                    ),
                    _text(
                        "country",
                        "Country or region",
                        c.get_country_code(),
                        country,
                        "Two letters, for example UZ.",
                    ),
                    _toggle(
                        "typed_language",
                        "Typed language detection",
                        c.get_typed_language_detection_enabled(),
                        c.save_typed_language_detection_enabled,
                        "Detect typed requests offline and reply in the detected language.",
                    ),
                ),
            ),
            Group(
                _t("Appearance"),
                (
                    _choice(
                        "theme",
                        "Theme",
                        look["theme"],
                        (
                            ("system", "As the system"),
                            ("light", "Light"),
                            ("dark", "Dark"),
                            ("contrast", "High contrast"),
                        ),
                        lambda theme: c.save_look(theme=theme),
                    ),
                    _choice(
                        "accent",
                        "Accent colour",
                        look["accent"],
                        ((one, one.title()) for one in c.LOOK_CHOICES["accent"]),
                        lambda accent: c.save_look(accent=accent),
                        kind="swatches",
                    ),
                    _choice(
                        "surface",
                        "Windows",
                        look["surface"],
                        (("glass", "Frosted glass"), ("solid", "Opaque")),
                        lambda surface: c.save_look(surface=surface),
                        "Through glass you see what lies behind, blurred. High contrast is always solid.",
                    ),
                    _choice(
                        "density",
                        "Density of the glass",
                        look["density"],
                        ((60, "Airy"), (72, "Medium"), (85, "Dense")),
                        lambda density: c.save_look(density=int(density)),
                    ),
                    _choice(
                        "tint",
                        "Shade of the windows",
                        look["tint"],
                        (
                            ("neutral", "Neutral"),
                            ("accent", "As the accent"),
                            ("warm", "Warm"),
                            ("cool", "Cool"),
                        ),
                        lambda tint: c.save_look(tint=tint),
                    ),
                    _choice(
                        "corners",
                        "Corners",
                        look["corners"],
                        (("round", "Round"), ("soft", "Soft"), ("square", "Square")),
                        lambda corners: c.save_look(corners=corners),
                    ),
                    _choice(
                        "scale",
                        "Size of texts and windows",
                        look["scale"],
                        ((one, f"{one} %") for one in c.LOOK_CHOICES["scale"]),
                        lambda scale: c.save_look(scale=int(scale)),
                        translated=False,
                    ),
                    _toggle(
                        "folds",
                        "Fold into the orb when not in use",
                        look["folds"],
                        lambda on: c.save_look(folds=on),
                        "After 30 seconds, or two minutes while a text is open. A question or an answer opens it again.",
                    ),
                ),
            ),
            Group(
                _t("Everyday"),
                (
                    _toggle(
                        "offers",
                        "Quick actions for copied text",
                        look["offers"],
                        lambda on: c.save_look(offers=on),
                        "Copy a phrase, and small buttons appear at the pointer: fix, shorten, translate, explain, reply. The text goes to the model only when you press one. After three times unused they rest for ten minutes.",
                    ),
                    _toggle(
                        "sounds",
                        "Sounds of the interface",
                        look["sounds"],
                        lambda on: c.save_look(sounds=on),
                        "Short and quiet: the greeting, the steps of the setup, finished. Never while you or JARVIS are speaking.",
                    ),
                    _toggle(
                        "brief",
                        "Morning brief",
                        c.get_brief_enabled(),
                        c.save_brief_enabled,
                        "Enable the scheduled daily brief.",
                    ),
                    _toggle(
                        "presence",
                        "Notice when you are away",
                        presence["enabled"],
                        lambda on: present(enabled=on),
                    ),
                    _number(
                        "away_minutes",
                        "Minutes until you count as away",
                        presence["away_minutes"],
                        1,
                        240,
                        lambda n: present(away_minutes=n),
                    ),
                    _toggle(
                        "greet",
                        "Greet you when you return",
                        presence["greet"],
                        lambda on: present(greet=on),
                    ),
                    _choice(
                        "parallel_tasks",
                        "Background tasks at the same time",
                        c.get_tasks_max_parallel(),
                        [
                            (n, str(n))
                            for n in range(
                                c.TASK_MAX_PARALLEL_MIN, c.TASK_MAX_PARALLEL_MAX + 1
                            )
                        ],
                        lambda n: c.save_tasks_max_parallel(int(n)) and None,
                        "Applies after a restart.",
                        translated=False,
                    ),
                    Setting(
                        "workspace",
                        "folder",
                        _t("Project folder"),
                        _t("JARVIS works with the files in it."),
                        c.get_workspace_path(),
                        write=self._workspace,
                    ),
                ),
            ),
            self._program(),
            self._clap(),
        )

    @staticmethod
    def _clap() -> Group:
        """The listener is a program of its own: it has to hear the claps while
        JARVIS is closed."""
        from cli.commands import clap

        def listen(on: bool) -> None:
            done, _ = clap.start_listener() if on else clap.stop_listener()
            if not done or not clap.wait_until(on):
                raise Refused(_t("The clap listener does not answer."))

        def at_sign_in(on: bool) -> None:
            clap.set_autostart_enabled(on)

        return Group(
            _t("Open JARVIS with a double clap"),
            (
                _toggle(
                    "clap_listener",
                    "Listen for the clap while JARVIS is closed",
                    clap.listener_status() is not None,
                    listen,
                    "The sound is looked at on this computer only and never recorded.",
                    slow=True,
                ),
                _toggle(
                    "clap_autostart",
                    "Start listening when you sign in to the computer",
                    clap.autostart_enabled(),
                    at_sign_in,
                ),
            ),
        )

    @staticmethod
    def _workspace(path: str) -> None:
        from memory import config_manager as c

        if not path.strip():
            c.save_workspace_path("")
            return
        try:
            c.add_project_to_history(path.strip())
        except (OSError, RuntimeError, ValueError):
            raise Refused(_t("“{path}” was not found.", path=path.strip())) from None

    def _program(self) -> Group:
        from core.system import autostart

        settings = []
        if ours := self._window_program():
            now = autostart.entry()
            state = (
                "on" if now == autostart.written([ours]) else "old" if now else "off"
            )
            options = [("off", "No"), ("on", "Yes")]
            if state == "old":
                options.append(("old", "Yes, the previous window"))

            def start(choice: str) -> None:
                if choice == "on":
                    autostart.turn_on([ours])
                elif choice == "off":
                    autostart.turn_off()

            settings.append(
                _choice(
                    "autostart",
                    "Start when you sign in to the computer",
                    state,
                    options,
                    start,
                )
            )
        settings += [
            Setting(
                "defaults",
                "action",
                _t("Restore all defaults"),
                confirm=_t(
                    "This resets JARVIS settings and removes saved API keys and provider credentials. A private backup will be created first. Conversations and saved memory are not changed. Continue?"
                ),
                write=self._defaults,
            ),
        ]
        return Group(_t("Program"), tuple(settings))

    def _about(self) -> tuple[Group, ...]:
        import platform

        from core.runtime_paths import PATHS
        from core.system.name import system_and_version
        from core.system.opening import open_target
        from core.update_service import GITHUB_REPOSITORY as project
        from core.version import APP_RELEASE_VERSION as version
        from memory import config_manager as c

        source = PATHS.mode == "source"

        def page(id: str, label: str, target: str, help: str = "") -> Setting:
            def show(_: str) -> None:
                open_target(target)

            return Setting(id, "action", _t(label), _t(help), write=show)

        updates = (
            _choice(
                "auto_updates",
                "Automatic updates",
                c.updates_wanted(),
                [
                    ("install", "Install by itself"),
                    ("tell", "Only tell me"),
                    ("off", "Off"),
                ],
                c.save_updates_wanted,
                "A new version is downloaded while you work and installed when JARVIS starts again. Your keys, chats and memory stay.",
            ),
            Setting(
                "updates",
                "action",
                _t("Check for updates"),
                _t("Version {version}", version=version),
                write=self._updates,
                slow=True,
            ),
            # The version of a source copy may not have come out yet.
            page(
                "news",
                "What is new",
                f"{project}/releases" + ("" if source else f"/tag/v{version}"),
                "What changed in this version, on GitHub.",
            ),
        )
        return (
            Group(
                f"JARVIS {version}",
                (
                    page(
                        "project",
                        "Project page",
                        project,
                        "The code, the instructions and all versions, on GitHub.",
                    ),
                    page(
                        "report",
                        "Report a problem",
                        f"{project}/issues",
                        "Everybody can read what is written there.",
                    ),
                    page(
                        "logs",
                        "Open the folder with the logs",
                        str(PATHS.logs_dir),
                        "Look through a log before you send it: it may hold private things.",
                    ),
                ),
                _t(
                    "An open assistant for your computer. MIT licence, © 2026 Akrom Rustamov. {system}, Python {python}.",
                    system=system_and_version(),
                    python=platform.python_version(),
                ),
            ),
            Group(
                _t("Updates"),
                updates,
                (
                    _t(
                        "This copy runs from its source code: it tells you about a new version but cannot install it. An installed JARVIS updates itself."
                    )
                    if source
                    else ""
                ),
            ),
        )

    @staticmethod
    def _window_program() -> str:
        """The program of the window that started this core, or ""."""
        from core import appidentity

        if not (pid := appidentity.interface_pid):
            return ""
        try:
            import psutil

            return psutil.Process(pid).exe()
        except Exception:  # ended, or the system does not tell
            return ""

    def _updates(self, _: str) -> str:
        from core.runtime_paths import PATHS
        from core.update_service import UpdateService

        if PATHS.mode != "source":  # the window looks, and shows what it finds
            self._tell("look_for_updates")
            return _t("Checking for updates…")
        try:
            found = UpdateService().check_for_updates()
        except Exception as exc:
            print(f"[Settings] updates: {type(exc).__name__}: {exc}")
            raise Refused(_t("The updates could not be checked.")) from None
        if not found.update_available:
            return _t("No newer stable version is available.")
        return _t(
            "Version {version} is there: {url}",
            version=found.release.version,
            url=found.release.url,
        )

    def _defaults(self, _: str) -> str:
        from core import gemini
        from memory import config_manager as c

        backup = c.backup_and_reset_settings()
        gemini.api_key(refresh=True)
        self.engine_changed()
        return _t(
            "The settings are as they were at first. The old ones are in {path}. Restart JARVIS.",
            path=backup,
        )

    def _assistant(self) -> tuple[Group, ...]:
        from memory import config_manager as c

        stored = c.load_api_keys()
        style = {
            "assistant_personality": (
                "Personality",
                c.DEFAULT_PERSONALITY,
                ("Professional", "Friendly", "Technical", "Minimal"),
            ),
            "assistant_response_style": (
                "Response detail",
                c.DEFAULT_RESPONSE_STYLE,
                ("Concise", "Balanced", "Detailed"),
            ),
        }

        def voice(name: str) -> None:
            c.save_voice(name)
            self._tell("on_voice_change")

        return (
            Group(
                _t("Assistant profile"),
                (
                    _text(
                        "assistant_name",
                        "Assistant name",
                        c.get_assistant_name(),
                        lambda name: c.save_assistant_config(name, c.get_user_name()),
                    ),
                    _text(
                        "user_name",
                        "Your name",
                        c.get_user_name(),
                        lambda name: c.save_assistant_config(
                            c.get_assistant_name(), name
                        ),
                    ),
                    _choice(
                        "voice",
                        "Assistant voice",
                        c.get_voice(),
                        [(name, name) for name in c.AVAILABLE_VOICES],
                        voice,
                        "A new voice starts the conversation with the model anew.",
                        translated=False,
                    ),
                    *(
                        _choice(
                            key,
                            label,
                            stored.get(key) or default,
                            [(name.lower(), name) for name in names],
                            lambda value, key=key: c.save_assistant_style(key, value),
                            "Applies from the next conversation.",
                        )
                        for key, (label, default, names) in style.items()
                    ),
                    _text(
                        "assistant_custom_instructions",
                        "Custom instructions",
                        stored.get("assistant_custom_instructions"),
                        lambda text: c.save_assistant_style(
                            "assistant_custom_instructions", text
                        ),
                        "Applies from the next conversation.",
                        limit=1500,
                        kind="long",
                    ),
                ),
            ),
        )

    def _key(self) -> Setting:
        from memory.config_manager import get_gemini_key

        return Setting(
            "gemini_key",
            "secret",
            _t("Gemini API key"),
            _t("Google checks a new key before it is saved."),
            filled=bool(get_gemini_key()),
            write=self._gemini_key,
            slow=True,
        )

    def _gemini_key(self, key: str) -> str:
        from core import gemini
        from memory import config_manager as c

        if key.strip():
            if problem := check_gemini_key(key.strip()):
                raise Refused(problem)
            c.save_gemini_key(key)
        else:
            c.clear_gemini_key()
        gemini.api_key(refresh=True)
        self.engine_changed()
        return _t("Saved.") if key.strip() else _t("Removed.")

    def engine_changed(self) -> None:
        from providers import registry

        registry.reset()
        # It rebuilds the session and keeps the conversation.
        self._tell("on_audio_device_change")

    @staticmethod
    def _camera() -> Setting:
        from core import cameras
        from memory.config_manager import load_api_keys

        found = {one["name"]: one["index"] for one in cameras.list_cameras()}
        stored = str(load_api_keys().get("camera_name") or "")
        names = [*found, *([stored] if stored and stored not in found else [])]

        def write(name: str) -> None:
            if name and name not in found:
                raise Refused(_t("This camera is not connected."))
            cameras.save_choice(found.get(name), name)

        return _choice(
            "camera",
            "Camera",
            stored,
            [("", _t("Choose automatically")), *((name, name) for name in names)],
            write,
            translated=False,
        )

    def _voice(self) -> tuple[Group, ...]:
        from core import audio_devices
        from memory import config_manager as c

        def device(kind: str, stored: str, save) -> tuple[list[Option], Any]:
            names = audio_devices.list_devices(kind)
            if stored and stored not in names:
                names.append(stored)  # unplugged for now
            options = [("", _t(audio_devices.DEFAULT_LABEL))]

            def write(name: str) -> None:
                save(name)
                self._tell("on_audio_device_change")

            return options + [(name, name) for name in names], write

        microphones, listen = device("input", c.get_input_device(), c.save_input_device)
        speakers, play = device("output", c.get_output_device(), c.save_output_device)
        turn = c.get_turn_tuning()

        def saved(save, reason: str = "on_audio_device_change"):
            def write(value: Any) -> None:
                save(value)
                self._tell(reason)

            return write

        def turns(**change: Any) -> None:
            c.save_turn_tuning({**c.get_turn_tuning(), **change})
            self._tell("on_audio_device_change")

        return (
            Group(
                _t("Devices"),
                (
                    _choice(
                        "microphone",
                        "Microphone",
                        c.get_input_device(),
                        microphones,
                        listen,
                        translated=False,
                    ),
                    _choice(
                        "speaker",
                        "Speaker",
                        c.get_output_device(),
                        speakers,
                        play,
                        translated=False,
                    ),
                    self._camera(),
                ),
            ),
            Group(
                _t("How to start talking"),
                (
                    _toggle(
                        "wake_word",
                        "Wake word",
                        c.get_wake_word_enabled(),
                        self._wake_word,
                        "JARVIS sleeps until it hears its wake word. The first time, a listening model of 4 MB is downloaded.",
                        slow=True,
                    ),
                    *self._wake_details(),
                    _toggle(
                        "push_to_talk",
                        "Push to talk",
                        c.get_push_to_talk_enabled(),
                        self._push_to_talk,
                        "The microphone listens only while the keys are held.",
                    ),
                    _toggle(
                        "talk_over",
                        "Interrupt by voice",
                        c.get_talk_over(),
                        saved(c.save_talk_over),
                        "JARVIS falls silent when you speak while he is speaking. Works best with headphones: noise and other voices can stop him too.",
                    ),
                ),
            ),
            Group(
                _t("Advanced"),
                (
                    _toggle(
                        "thinking",
                        "Model thinking",
                        c.get_thinking_enabled(),
                        saved(c.save_thinking_enabled),
                        "Better answers, but they start later.",
                    ),
                    _toggle(
                        "proactive_audio",
                        "Ignore speech not meant for JARVIS",
                        c.get_proactive_audio_enabled(),
                        saved(c.save_proactive_audio_enabled),
                    ),
                    _choice(
                        "media_resolution",
                        "Screen and camera detail",
                        c.get_media_resolution(),
                        [(v, v.capitalize()) for v in c.MEDIA_RESOLUTIONS],
                        saved(c.save_media_resolution),
                    ),
                    _toggle(
                        "turn_tuning",
                        "Answer after a set pause",
                        turn["enabled"],
                        lambda on: turns(enabled=on),
                    ),
                    _number(
                        "turn_silence",
                        "Length of the pause in milliseconds",
                        turn["silence_ms"],
                        200,
                        3000,
                        lambda n: turns(silence_ms=n),
                    ),
                ),
                folded=True,
            ),
        )

    def _wake_details(self) -> list[Setting]:
        from core.wake_word import OwnWords
        from memory import config_manager as c

        recorded = OwnWords.recorded()
        sure = c.get_wake_word_threshold()
        levels = [(0.3, "High"), (0.5, "Medium"), (0.7, "Low")]
        if sure not in dict(levels):  # chosen in an older version
            levels.append((sure, f"{sure:.2f}"))
        pause = c.get_wake_sleep_seconds()
        pauses = [
            (30, "30 seconds"),
            (60, "1 minute"),
            (120, "2 minutes"),
            (300, "5 minutes"),
            (900, "15 minutes"),
            (0, "Never"),
        ]
        if pause not in dict(pauses):
            pauses.append((pause, str(pause)))

        def words(chosen: str) -> None:
            if chosen != "hey" and not recorded:
                raise Refused(_t("Record your own words first, with the button below."))
            c.save_wake_words(chosen)
            self._tell("on_wake_settings_changed")

        def forget(_: str) -> str:
            OwnWords.forget()
            c.save_wake_words("hey")
            self._tell("on_wake_settings_changed")
            return _t("Removed.")

        def sleep_after(seconds: str) -> None:
            c.save_wake_sleep_seconds(int(seconds))
            self._tell("on_wake_settings_changed")

        shown = [
            _choice(
                "wake_words",
                "What wakes JARVIS",
                c.get_wake_words() if recorded else "hey",
                [("hey", "“Hey Jarvis”"), ("own", "My own words"), ("both", "Both")],
                words,
                "“Hey Jarvis” is heard as it is said in English. For another language or another name record your own words.",
            ),
            Setting(
                "wake_record",
                "action",
                _t("Record my own words"),
                _t("Any words in any language. The recording stays on this computer."),
                confirm=_t(
                    "Choose two or three words, for example “Hello, Jarvis”. After you agree, say them three times with a short pause after each. Ready?"
                ),
                write=self._record_words,
                slow=True,
            ),
            Setting(
                "wake_try",
                "action",
                _t("Try the wake word"),
                _t("Press and say the wake word within 8 seconds."),
                write=self._try_words,
                slow=True,
            ),
            _choice(
                "wake_threshold",
                "Wake word sensitivity",
                sure,
                levels,
                self._wake_threshold,
                "High hears you from farther away, but may also wake by mistake.",
            ),
            _choice(
                "wake_sleep",
                "Fall asleep again after silence",
                pause,
                pauses,
                sleep_after,
            ),
        ]
        if recorded:
            shown.insert(
                2,
                Setting(
                    "wake_forget",
                    "action",
                    _t("Delete my recording"),
                    write=forget,
                ),
            )
        return shown

    @staticmethod
    def _wake_models() -> None:
        from core import wake_word

        ok, message = wake_word.install_and_download()
        if not ok:
            raise Refused(_t(message))

    def _record_words(self, _: str) -> str:
        from core import wake_word
        from memory import config_manager as c

        self._wake_models()
        try:
            wake_word.record_own_words()
        except wake_word.Problem as problem:
            raise Refused(_t(str(problem))) from None
        if c.get_wake_words() == "hey":
            c.save_wake_words("both")
        self._tell("on_wake_settings_changed")
        if c.get_wake_word_enabled():
            return _t("Recorded. JARVIS now wakes when you say it.")
        return _t("Recorded. Now switch on the wake word above.")

    def _try_words(self, _: str) -> str:
        from core import wake_word
        from memory import config_manager as c

        self._wake_models()
        try:
            heard = wake_word.try_words(c.get_wake_words(), c.get_wake_word_threshold())
        except wake_word.Problem as problem:
            raise Refused(_t(str(problem))) from None
        if heard != "heard":
            raise Refused(
                _t(
                    "I heard you speak, but not the wake word. Say it once more, choose a higher sensitivity or record your own words."
                )
            )
        return _t("Heard. The wake word works.")

    def _wake_threshold(self, value: str) -> None:
        from memory import config_manager as c

        if self._ui.on_wake_threshold_changed is not None:
            self._ui.on_wake_threshold_changed(float(value))
        else:
            c.save_wake_word_threshold(float(value))

    def _wake_word(self, on: bool) -> str:
        toggle = self._ui.on_wake_toggle
        if toggle is None:
            raise Refused(_t("JARVIS is still starting."))
        done = toggle(on)
        if done == "need_download":
            self._wake_models()
            done = toggle(on)
        if done == "failed":
            raise Refused(_t("The wake word could not be started. See the log."))
        return ""

    def _push_to_talk(self, on: bool) -> str:
        from memory import config_manager as c

        turn = self._ui.on_push_to_talk
        if turn is None:
            raise Refused(_t("JARVIS is still starting."))
        scope = turn(on)
        if on and scope != "global":
            # The keys would reach nobody, and the microphone would stay shut.
            turn(False)
            raise Refused(_t("These keys cannot be read on this system."))
        c.save_push_to_talk_enabled(on)
        return ""

    def _control(self) -> tuple[Group, ...]:
        from memory import config_manager as c

        control = c.get_computer_control()
        help = "Ask first: a question before JARVIS uses the mouse and keyboard. Only what is dangerous: it asks before it deletes, sends, pays, runs code or turns the computer off."
        if control["choice"] == "on" and not control["always"]:
            left = max(1, round(control["remaining_seconds"] / 60))
            shown = _t(
                "On for about {minutes} more minutes. Ctrl+Alt+F9 stops everything.",
                minutes=left,
            )
        else:
            shown = _t(help)
        computer = _choice(
            "computer_control",
            "Computer control",
            control["choice"],
            [
                ("off", "Off"),
                ("ask", "Ask first"),
                ("on", "Ask only about what is dangerous"),
            ],
            lambda choice: c.save_computer_control(choice, "always"),
            confirm=_t(
                "JARVIS will use the mouse, the keyboard and the clipboard and close "
                "programs without asking, until you change this. It still asks before "
                "it deletes, sends, pays, runs code or turns the computer off. Continue?"
            ),
            confirm_value="on",
        )
        computer = replace(computer, help=shown)
        if control["choice"] == "on":
            left = (
                "always"
                if control["always"]
                else min((5, 15, 30, 60), key=lambda m: abs(m - left))
            )
            minutes = _choice(
                "computer_minutes",
                "From now for",
                left,
                [("always", _t("Until I change it"))]
                + [(n, _t("{minutes} minutes", minutes=n)) for n in (5, 15, 30, 60)],
                self._computer_minutes,
                translated=False,
            )
            shown_now: tuple[Setting, ...] = (computer, minutes)
        else:
            shown_now = (computer,)
        note, picture = self._pairing()
        return (
            Group("", shown_now),
            self._safeguards(),
            Group(
                _t("Phone"),
                (
                    Setting(
                        "phone",
                        "action",
                        _t("Connect a phone"),
                        _t("The phone must be in the same network."),
                        write=self._connect_phone,
                        slow=True,
                    ),
                    *picture,
                    _toggle(
                        "dashboard_https",
                        "Phone dashboard HTTPS",
                        c.load_api_keys().get("dashboard_https", True) is not False,
                        c.save_dashboard_https,
                        "Applies after a restart.",
                        confirm=_t(
                            "Without HTTPS others in the same network can read what "
                            "you send from the phone. Continue?"
                        ),
                        confirm_value=OFF,
                    ),
                ),
                note,
            ),
        )

    def _connect_phone(self, _: str) -> str:
        made = self._tell("on_remote_clicked")
        if not made:
            raise Refused(_t("JARVIS cannot be reached from a phone at the moment."))
        problem = made[4] if len(made) > 4 else ""
        if problem:
            raise Refused(str(problem)[:300])
        self._phone = (time.monotonic() + 600, tuple(made))
        return ""

    def _pairing(self) -> tuple[str, tuple[Setting, ...]]:
        """What the phone needs, for as long as its key is good."""
        until, made = self._phone
        if time.monotonic() >= until:
            return "", ()
        import qrcode

        code = qrcode.QRCode(border=2)
        code.add_data(made[2])
        code.make()
        rows = ("".join("01"[dark] for dark in row) for row in code.get_matrix())
        note = _t(
            "Scan the picture with the phone, or open {url} there and enter {key}. This is good for 10 minutes and for one phone.",
            url=made[3],
            key=made[1],
        )
        if made[0].startswith("https://"):
            from dashboard.server import certificate_fingerprint

            if known := certificate_fingerprint():
                note += " " + _t(
                    "The phone warns about the certificate once. Accept it only if its SHA-256 is {print}.",
                    print=known,
                )
        picture = Setting(
            "phone_code", "squares", _t("Code for the phone"), value="\n".join(rows)
        )
        return note, (picture,)

    @staticmethod
    def _safeguards() -> Group:
        from memory import config_manager as c

        now = c.get_computer_safety_settings()

        def save(key: str):
            return lambda value: c.save_computer_safety_settings({key: value})

        return Group(
            _t("Safeguards"),
            (
                _toggle(
                    "quiet_microphone",
                    "Close the microphone during screen actions",
                    now["microphone_during_screen_actions"],
                    save("microphone_during_screen_actions"),
                ),
                _toggle(
                    "app_rules",
                    "Rules for single programs",
                    now["application_rules_enabled"],
                    save("application_rules_enabled"),
                    "Which programs JARVIS may look at and use.",
                ),
                _choice(
                    "app_rules_mode",
                    "What the list means",
                    now["application_rule_mode"],
                    [
                        ("blocklist", "All programs except these"),
                        ("allowlist", "Only these programs"),
                    ],
                    save("application_rule_mode"),
                ),
                _text(
                    "app_rules_list",
                    "Programs",
                    ", ".join(now["applications"]),
                    save("applications"),
                    "Separated by commas, for example chrome.exe, discord.",
                    limit=4000,
                ),
            ),
            folded=True,
        )

    # ── schedules ────────────────────────────────────────────────────────────

    def _schedules(self) -> tuple[Group, ...]:
        from core.routines import rules
        from core.routines.runtime import get_engine

        engine = get_engine()
        if engine is None:
            return (Group("", (), _t("JARVIS is still starting.")),)

        def quiet(text: str) -> None:
            try:
                engine.set_quiet_hours(text)
            except (ValueError, TypeError):
                raise Refused(_t("For example 23:00-07:00.")) from None

        def change(work, *values: Any, **fields: Any):
            def write(value: Any) -> str:
                if isinstance(value, bool):
                    fields["enabled"] = value
                try:
                    done = work(*values, **fields)
                except ValueError:  # gone, or its only time has passed
                    done = None
                if not done:
                    raise Refused(
                        _t("This is no longer there, or its time has passed.")
                    )
                return ""

            return write

        groups = [
            Group(
                "",
                (
                    _text(
                        "quiet_hours",
                        "Quiet hours",
                        engine.quiet_hours(),
                        quiet,
                        "Messages wait until they are over, for example 23:00-07:00.",
                    ),
                ),
                _t("To add a schedule, tell JARVIS what to do and when."),
            )
        ]
        for one in engine.list():
            id = f"schedule:{one['id']}"
            try:
                when = rules.describe_rule(one.get("trigger") or {})
            except (KeyError, TypeError, ValueError):
                when = ""
            settings = [
                _toggle(
                    id,
                    "Switched on",
                    one.get("enabled"),
                    change(engine.update, one["id"]),
                )
            ]
            if not one.get("system"):
                settings.append(
                    Setting(
                        f"{id}!",
                        "action",
                        _t("Delete"),
                        confirm=_t("Delete this schedule for good?"),
                        write=change(engine.remove, one["id"]),
                    )
                )
            text = str(one.get("text") or "")
            groups.append(
                Group(
                    str(one.get("name") or id),
                    tuple(settings),
                    " · ".join(part for part in (when, text) if part),
                    folded=True,
                    headed=True,
                )
            )
        return tuple(groups)

    @staticmethod
    def _computer_minutes(minutes: str) -> None:
        from memory import config_manager as c

        # It may have ended while the list was on the screen.
        if c.get_computer_control()["choice"] != "on":
            raise Refused(_t("The time is over. JARVIS asks again."))
        c.save_computer_control("on", minutes)

    def _memory(self) -> tuple[Group, ...]:
        from memory import config_manager as c
        from memory import conversations, memory_manager

        recall = c.get_conversation_memory()
        stats = conversations.stats()

        def keep(on: bool) -> None:
            c.save_conversation_memory(enabled=on)
            conversations.refresh_settings()

        def days(number: int) -> None:
            c.save_conversation_memory(days=number)
            conversations.refresh_settings()
            conversations.flush()
            conversations.prune(number)

        def delete(_: str) -> str:
            if not conversations.flush(timeout=10.0):
                raise Refused(
                    _t("Conversation writes are still pending. Please try again.")
                )
            conversations.forget(everything=True)
            # A file that is in use stays, and nothing else would say so.
            if conversations.stats()["days_with_conversations"]:
                raise Refused(_t("Not everything could be deleted. Please try again."))
            return _t("Deleted.")

        def forget(category: str, key: str):
            def write(_: str) -> str:
                if not memory_manager.forget(key, category).startswith("Forgotten"):
                    raise Refused(_t("This is no longer saved."))
                return ""

            return write

        facts = [
            Setting(
                "fact:"
                + hashlib.sha256(
                    f"{fact['category']}\0{fact['key']}".encode()
                ).hexdigest()[:24],
                "action",
                _t("Forget"),
                f"{fact['key'].replace('_', ' ')}: {fact['value']}",
                confirm=_t("Forget this for good?"),
                write=forget(fact["category"], fact["key"]),
            )
            for fact in memory_manager.all_entries_for_ui()
        ]
        return (
            Group(
                _t("Conversation memory"),
                (
                    _toggle(
                        "keep_conversations",
                        "Store new conversations locally",
                        recall["enabled"],
                        keep,
                    ),
                    _number(
                        "keep_days",
                        "Days to keep conversations",
                        recall["days"],
                        1,
                        3650,
                        days,
                        "Older conversation files are automatically deleted.",
                    ),
                    Setting(
                        "delete_conversations",
                        "action",
                        _t("Delete stored conversations"),
                        _t(
                            "Days with stored conversations: {days}",
                            days=stats["days_with_conversations"],
                        ),
                        confirm=_t(
                            "Delete all locally stored conversation-recall transcript files? Chat archive and saved memories will remain."
                        ),
                        write=delete,
                    ),
                ),
            ),
            Group(
                _t("Saved facts"),
                tuple(facts),
                "" if facts else _t("Nothing is saved yet."),
            ),
        )

    # ── plugins ──────────────────────────────────────────────────────────────

    def _shelves(self) -> Page:
        """Apps, skills and plugins: all that adds something to JARVIS."""
        return Page(
            "plugins",
            _t("Plugins"),
            (*self._apps.groups(), *self._skills.groups(), *self._plugins()),
            (
                (CONNECTOR, _t("Apps")),
                (SKILL, _t("Skills")),
                (PLUGIN, _t("Plugins")),
            ),
        )

    def _plugins(self) -> tuple[Group, ...]:
        from memory import config_manager as c

        def system(on: bool) -> None:
            c.save_plugins_system_enabled(on)
            if on:  # the other switch of older versions, which no window shows
                c.save_plugins_subsystem_enabled(True)

        groups = [
            self._own_plugins(),
            Group(
                "",
                (
                    _toggle(
                        "plugin_system",
                        "Use plugins",
                        c.get_plugins_system_enabled()
                        and c.get_plugins_subsystem_enabled(),
                        system,
                        "Applies after a restart.",
                    ),
                ),
            ),
        ]
        cards = []
        sections = {
            one["namespace"]: one for one in self._tell("get_plugin_settings") or []
        }
        for plugin in self._tell("get_plugins") or []:
            name = plugin["name"]
            about = _about(plugin)
            if not plugin["valid"]:
                note = f"{_t('It could not be loaded.')} {plugin['error']}"
                cards.append(
                    Group(
                        _t(about.label),
                        (),
                        note,
                        folded=True,
                        shelf=about.shelf,
                        state=_t("Does not work"),
                        mark="problem",
                        icon=about.icon,
                    )
                )
                continue
            # Only shown while it is off, for then the connected apps are idle.
            if name == "connected_apps" and plugin["enabled"]:
                continue
            switch = _toggle(
                f"plugin:{name}",
                "Switched on",
                plugin["enabled"],
                lambda on, name=name: c.save_plugin_enabled(name, on),
            )
            # Several plugins may share one form; it stands with the first.
            form = sections.pop(plugin["settings_namespace"], None)
            missing = about.needs and not all(
                (form or {}).get("values", {}).get(key) for key in about.needs
            )
            state, mark = "", "on" if plugin["enabled"] else "off"
            if plugin["enabled"] and missing:
                state, mark = _t("Has to be set up"), "none"
            steps = tuple(_t(one) for one in about.steps)
            if about.say:
                steps += (_t("Say: “{example}”", example=_t(about.say)),)
            page = PAGES.get(name)
            cards.append(
                Group(
                    _t(about.label),
                    (
                        switch,
                        *((page_button(f"plugin:{name}!page", page),) if page else ()),
                        *(self._form(form) if form else ()),
                    ),
                    _t(about.about),
                    folded=True,
                    headed=True,
                    shelf=about.shelf,
                    state=state,
                    mark=mark,
                    icon=about.icon,
                    steps=steps,
                )
            )
        cards.sort(key=lambda one: one.title.casefold())
        return (*cards, *groups)

    @staticmethod
    def _own_plugins() -> Group:
        """A plugin is a program, so a window may not bring one in: whoever speaks
        for the window could then run anything. The person puts it into the folder."""
        from core.runtime_paths import PATHS

        def show(_: str) -> None:
            from core.system.opening import open_target

            PATHS.plugins_dir.mkdir(parents=True, exist_ok=True)
            open_target(PATHS.plugins_dir)

        return Group(
            _t("Add a plugin of your own"),
            (
                Setting(
                    "new:plugin!",
                    "action",
                    _t("Open the folder"),
                    str(PATHS.plugins_dir),
                    write=show,
                ),
            ),
            _t("A plugin is a program in Python. Add only one that you trust."),
            folded=True,
            shelf=ADD,
            icon="puzzle",
            steps=(
                _t("Open the folder and put the file of the plugin into it."),
                _t("Start JARVIS again. The plugin then stands under Plugins."),
            ),
        )

    def _form(self, form: dict) -> list[Setting]:
        from memory import config_manager as c

        space, stored = form["namespace"], form["values"]
        declared = [one for one in form["fields"] if one.get("key")]
        settings = []
        for one in declared:
            key, kind = str(one["key"]), str(one.get("type") or "text").lower()
            id, label = f"plugin:{space}:{key}", str(one.get("label") or key)
            value = stored.get(key, one.get("default"))
            help = str(one.get("placeholder") or "")

            def save(value: Any, key: str = key) -> None:
                c.save_plugin_config(space, {key: value})

            if kind in ("toggle", "boolean"):
                settings.append(_toggle(id, label, value, save, help))
            elif kind == "choice":
                options = [(str(o), str(o)) for o in one.get("options", [])]
                settings.append(_choice(id, label, value, options, save, help))
            elif kind in ("password", "passcode") or _SECRET.search(key):
                once = (space, key) if one.get("transient") else None
                settings.append(
                    Setting(
                        id,
                        "secret",
                        _t(label),
                        _t(help),
                        filled=bool(self._once.get(once) if once else value),
                        write=self._secret(once, kind, save),
                    )
                )
            else:
                settings.append(_text(id, label, value, save, help, limit=10_000))
        action = form.get("action")
        if isinstance(action, dict) and callable(action.get("run")):
            settings.append(
                Setting(
                    f"plugin:{space}!",
                    "action",
                    _t(str(action.get("label") or "Test")),
                    write=lambda _: self._run(space, declared, action["run"]),
                    slow=True,
                )
            )
        return settings

    def _secret(self, once: tuple[str, str] | None, kind: str, save):
        def write(value: str) -> str:
            value = value.strip()
            if len(value) > 10_000:
                raise Refused(_t("At most {limit} characters.", limit=10_000))
            if once is not None:
                # Needed by the plugin's button only, never written down.
                self._once[once] = value
            elif kind == "passcode" and value:
                salt = secrets.token_bytes(16)
                digest = hashlib.pbkdf2_hmac("sha256", value.encode(), salt, 310_000)
                save(f"pbkdf2_sha256${salt.hex()}${digest.hex()}")
            else:
                save(value)
            return _t("Saved.") if value else _t("Removed.")

        return write

    def _run(self, space: str, declared: list[dict], run) -> str:
        from memory import config_manager as c

        stored = c.get_plugin_config(space)
        values = {
            one["key"]: stored.get(one["key"], one.get("default")) for one in declared
        }
        for place in [place for place in self._once if place[0] == space]:
            values[place[1]] = self._once.pop(place)
        for one in declared:
            if values[one["key"]] is None:
                kind = one.get("type")
                values[one["key"]] = False if kind == "toggle" else ""
        result = run(values)
        ok, message = result if isinstance(result, tuple) else (bool(result), result)
        if not ok:
            raise Refused(str(message))
        return str(message)
