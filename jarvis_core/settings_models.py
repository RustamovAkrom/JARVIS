"""The settings page of the models: Gemini, separate services, this computer.

A provider names the fields it needs (`providers/base.py`), so one more provider
needs nothing here.
"""

from __future__ import annotations

import inspect
import subprocess
import sys
import webbrowser
from collections.abc import Callable
from dataclasses import replace
from importlib import import_module
from importlib.util import find_spec
from typing import Any

from core import faults, local_models
from jarvis_core.setting import (
    Group,
    Option,
    Refused,
    Setting,
    _choice,
    _t,
    _text,
    _toggle,
)

_SLOTS = (("stt", "Speech recognition"), ("llm", "AI model"), ("tts", "Spoken voice"))
# Which field the list from the provider is for.
_LISTED = {"llm": ("model",), "tts": ("voice", "voice_id")}


def _install(package: str) -> None:
    if getattr(sys, "frozen", False):
        raise Refused(
            _t("This build cannot install {package} by itself.", package=package)
        )
    done = subprocess.run(
        [sys.executable, "-m", "pip", "install", package],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        timeout=900,
    )
    if done.returncode:
        lines = done.stdout.decode("utf-8", "replace").strip().splitlines()
        raise Refused((lines or ["pip"])[-1][:200])


class Models:
    def __init__(
        self,
        changed: Callable[[], Any],
        guide: Callable[[], Any] | None = None,
        say: Callable[[str], Any] = print,
        *,
        anew: Callable[[], Any] = lambda: None,
    ) -> None:
        self._anew = anew  # the conversation begins again, with another model
        self._say = say  # a line for the person while something takes long
        self._guide = guide  # opens the choice of a model step by step
        self._changed = changed  # the running conversation takes the new model
        # What a provider said it has, by the place it was asked at.
        self._lists: dict[tuple[str, str], list[Option]] = {}
        self._wanted = ""  # the model of Ollama that is picked, not yet taken
        self._fetching = 0  # percent, while a model is downloaded
        self._ollama: tuple[float, list[str] | None] = (0.0, None)

    def groups(self, key: Setting) -> tuple[Group, ...]:
        from memory import config_manager as c

        groups = [
            Group(
                "",
                (
                    _choice(
                        "engine",
                        "Where the model runs",
                        c.get_provider_selection(),
                        [
                            ("online", "Online"),
                            ("offline", "On this computer"),
                            ("auto", "Choose automatically"),
                        ],
                        self._engine,
                        "Automatically: online while there is a connection, otherwise the model on this computer.",
                    ),
                    _choice(
                        "online_mode",
                        "Online JARVIS uses",
                        c.get_online_provider_mode(),
                        [("gemini", "Gemini Live"), ("pipeline", "My own combination")],
                        self._online_mode,
                        "Gemini Live hears, thinks and speaks by itself and answers soonest. In your own combination you choose the hearing, the model and the voice below, each from the internet or on this computer.",
                    ),
                    _choice(
                        "live_model",
                        "Model of Gemini Live",
                        c.get_live_model(),
                        [
                            ("gemini-4-live", "Gemini 4 Live"),
                            ("standard", "Previous (Gemini 3.1)"),
                        ],
                        self._live_model,
                        "Gemini 4 Live answers sooner, hears better in noise, talks on while it searches, and tells how a task on the screen is going. Both are free with the same key. If Google refuses it, JARVIS goes on with the previous one. The conversation with the model starts anew.",
                    ),
                    key,
                    Setting(
                        "model_check",
                        "action",
                        _t("Check everything"),
                        _t(
                            "Tries the hearing, the model and the voice that are in use, and says what to do if something does not work."
                        ),
                        write=lambda _: self._check(),
                        slow=True,
                    ),
                    *self._guided(),
                    _toggle(
                        "auto_repair",
                        "Automatic recovery",
                        c.get_auto_repair_enabled(),
                        lambda on: c.save_auto_repair_enabled(on) and None,
                        "After a failure JARVIS starts the model anew and tries again.",
                    ),
                ),
            )
        ]
        groups.append(self._advice())
        for env, title, note in (
            (
                "offline",
                "Everything on this computer",
                "Works without internet, and nothing leaves the computer. 1. Choose what hears you. 2. Choose the program with the model, for example Ollama. 3. Choose a voice. 4. Press Test at each. 5. Above, at “Where the model runs”, choose “On this computer”.",
            ),
            (
                "online",
                "My own combination",
                "For example hearing and voice on this computer and Gemini as the model, or the other way round. 1. Choose all three and press Test at each. 2. Above, at “Online JARVIS uses”, choose “My own combination”.",
            ),
        ):
            settings: list[Setting] = []
            fine: list[Setting] = []
            for slot, label in _SLOTS:
                settings += self._service(env, slot, label, fine)
            groups.append(Group(_t(title), tuple(settings), _t(note), folded=True))
            if fine:
                name = f"{_t(title)}: {_t('fine tuning')}"
                groups.append(Group(name, tuple(fine), folded=True))
        groups.append(
            Group(
                _t("Background requests"),
                tuple(self._sidecar()),
                _t("Reading files, looking at the screen and writing code."),
                folded=True,
            )
        )
        return tuple(groups)

    def _guided(self) -> tuple[Setting, ...]:
        if self._guide is None:
            return ()
        return (
            Setting(
                "model_guide",
                "action",
                _t("Choose another model step by step"),
                _t(
                    "ChatGPT, Claude, Grok, DeepSeek, Ollama and others, with instructions and a check."
                ),
                write=lambda _: self._guide() and None,
            ),
        )

    # ── which engine ─────────────────────────────────────────────────────────

    def _engine(self, choice: str) -> None:
        from memory import config_manager as c

        if choice != "online":
            self._must_be_ready("offline")
        if c.get_online_provider_mode() == "pipeline":
            if choice == "online":
                self._must_be_ready("online")
        elif choice != "offline":
            self._gemini_must_be_ready()
        c.save_provider_selection(choice)
        self._changed()

    def _live_model(self, name: str) -> None:
        from memory import config_manager as c

        if name != c.get_live_model():
            c.save_live_model(name)
            self._anew()

    def _online_mode(self, mode: str) -> None:
        from memory import config_manager as c

        if mode == "pipeline":
            self._must_be_ready("online")
        active = c.get_provider_environment()
        if mode != "pipeline" and active == "online":
            self._gemini_must_be_ready()
        c.save_providers(
            environment=active,
            online_mode=mode,
            mode=mode if active == "online" else None,
        )
        if active == "online":
            self._changed()

    def _missing(self, env: str) -> list[str]:
        from memory import config_manager as c
        from providers import registry

        pid = str(c.get_pipeline(env).get("llm") or "")
        if not pid:
            return [_t("AI model")]
        cfg = c.get_provider_config(pid, env)
        return [_t(name) for name in registry.missing_fields(pid, cfg)]

    @staticmethod
    def _gemini_must_be_ready() -> None:
        from memory.config_manager import get_gemini_key

        if not get_gemini_key():
            raise Refused(_t("Enter a new Gemini API key first."))

    def _must_be_ready(self, env: str) -> None:
        if missing := self._missing(env):
            title = (
                "Everything on this computer"
                if env == "offline"
                else "My own combination"
            )
            raise Refused(
                _t(
                    "First fill in below, under “{group}”: {fields}.",
                    group=_t(title),
                    fields=", ".join(missing),
                )
            )

    # ── does it all work? ────────────────────────────────────────────────────

    def _check(self) -> str:
        from memory import config_manager as c

        if c.get_provider_mode() != "pipeline":
            from jarvis_core.settings import check_gemini_key

            if wrong := check_gemini_key(c.get_gemini_key() or ""):
                raise Refused(f"Gemini Live: {wrong}")
            return "Gemini Live: " + _t("Google accepted the key.")
        env = c.get_provider_environment()
        lines, failed = [], False
        for slot, label in _SLOTS:
            pid = str(c.get_pipeline(env).get(slot) or "")
            try:
                if not pid:
                    raise Refused(_t("Not chosen") + ".")
                lines.append(f"✓ {_t(label)}: {self._test(pid, env)}")
            except Refused as exc:
                failed = True
                said = str(exc)
                # An explained fault begins with the name of its part.
                lines.append(
                    f"✗ {said if said.startswith(_t(label)) else f'{_t(label)}: {said}'}"
                )
        text = "\n".join(lines)
        if failed:
            raise Refused(text)
        return text

    # ── what suits this computer ─────────────────────────────────────────────

    def _ollama_has(self) -> list[str] | None:
        """Asked again after a few seconds: a page is drawn after every change."""
        import time

        asked, found = self._ollama
        if not asked or time.monotonic() - asked > 5:
            found = local_models.installed()
            self._ollama = time.monotonic(), found
        return found

    def _advice(self) -> Group:
        one = local_models.machine()
        best = local_models.advise(one)
        card = (
            f", {one.graphics} {one.graphics_memory:.0f} GB"
            if one.graphics and not one.shared
            else ""
        )
        pace = {
            "fast": "It fits the graphics card and answers quickly.",
            "medium": "It uses the graphics card and the processor and answers in a few seconds.",
            "slow": "It runs on the processor, so answers take several seconds. For quicker ones choose Gemini Live.",
        }[best.pace]
        note = " ".join(
            (
                _t(
                    "This computer: {cores} cores, {memory} GB of memory{card}.",
                    cores=one.cores,
                    memory=f"{one.memory:.0f}",
                    card=card,
                ),
                _t("Recommended: {model}.", model=best.model.tag),
                _t(pace),
            )
        )
        return Group(
            _t("AI without internet: recommended for this computer"),
            tuple(self._ollama_steps(best.model)),
            note,
        )

    def _ollama_steps(self, best: local_models.Model):
        have = self._ollama_has()
        if have is None and not local_models.program():
            yield Setting(
                "ollama_page",
                "action",
                _t("Step 1: get Ollama"),
                _t(
                    "A free program that runs AI models on this computer. The button opens its page. Install it, then press the button below."
                ),
                write=lambda _: webbrowser.open(local_models.PAGE) and None,
            )
            yield self._again("I have installed it")
            return
        if have is None:
            yield Setting(
                "ollama_start",
                "action",
                _t("Start Ollama"),
                _t("It is installed, but it does not run now."),
                write=lambda _: self._start_ollama(),
                slow=True,
            )
            yield self._again("Look again")
            return
        tag = self._wanted or best.tag
        labels = [
            (
                m.tag,
                f"{m.tag} · {m.size:g} GB"
                + (f" · {_t('recommended')}" if m == best else "")
                + (f" · {_t('is here')}" if m.tag in have else ""),
            )
            for m in local_models.MODELS
        ]
        yield _choice(
            "ollama_model",
            "Step 2: choose a model",
            tag,
            labels,
            self._want,
            _t("A larger one is cleverer and slower."),
            translated=False,
        )
        size = next(m.size for m in local_models.MODELS if m.tag == tag)
        here = tag in have
        yield Setting(
            "ollama_use",
            "action",
            (
                _t("Step 3: use {model}", model=tag)
                if here
                else _t("Step 3: download and use {model}", model=tag)
            ),
            (
                _t("Downloading: {percent}%.", percent=self._fetching)
                if self._fetching
                else _t(
                    "JARVIS then answers with it, also without internet. Hearing and voice are taken from this computer too."
                )
            ),
            confirm=(
                ""
                if here
                else _t(
                    "{model} ({size} GB) will be downloaded from ollama.com. Then JARVIS answers with it. Continue?",
                    model=tag,
                    size=f"{size:g}",
                )
            ),
            write=lambda _: self._use_ollama(tag, size),
            slow=True,
        )
        yield self._again("Look again")

    def _again(self, label: str) -> Setting:
        # At every step: it is pressed on a page drawn before Ollama was there.
        return Setting(
            "ollama_again",
            "action",
            _t(label),
            _t("Looks for Ollama again and shows the next step."),
            write=lambda _: self._look_again(),
            slow=True,
        )

    def _look_again(self) -> str:
        self._ollama = (0.0, None)
        if self._ollama_has() is None and not local_models.program():
            raise Refused(_t("Ollama was not found. Install and open it first."))
        return _t("Ollama was found. The next step is shown now.")

    def _want(self, tag: str) -> None:
        self._wanted = tag

    def _start_ollama(self) -> str:
        self._ollama = (0.0, None)
        if not local_models.start():
            raise Refused(_t("Ollama did not start. Open it yourself, then try again."))
        return _t("Ollama is running.")

    def _use_ollama(self, tag: str, size: float) -> str:
        import shutil
        from pathlib import Path

        self._ollama = (0.0, None)
        have = local_models.installed(3.0) or []
        if tag not in have and shutil.disk_usage(Path.home()).free < (size + 2) * 1e9:
            raise Refused(
                _t(
                    "There is not enough free space: {size} GB are needed.",
                    size=f"{size + 2:.0f}",
                )
            )

        def progress(percent: int) -> None:
            self._fetching = percent
            self._say(f"SYS: {tag}: " + _t("Downloading: {percent}%.", percent=percent))

        try:
            name = local_models.fetch(tag, progress)
        except Exception as exc:
            faults.note("llm", exc, name="Ollama", model=tag)
            told = faults.explain("llm", exc, name="Ollama", model=tag, local=True)
            raise Refused(told.text) from None
        finally:
            self._fetching = 0
            self._ollama = (0.0, None)
        self._take(name)
        return _t("Ready. JARVIS now answers with {model}.", model=tag)

    def _take(self, model: str) -> None:
        """Offline with this model; ears and a voice stay if there are any."""
        from jarvis_core.setup import LLM, hearing, voice_for
        from memory import config_manager as c
        from providers import registry
        from providers.llm_openai import CATALOG

        entry = next(one for one in CATALOG if one["id"] == "ollama")
        have = c.get_pipeline("offline")
        language = c.get_ui_language()
        ears, voice = hearing(language), voice_for(language)
        values = {"api_key": "", "vision": "", "vision_model": ""}
        c.save_provider_config(
            LLM,
            {**entry["values"], **values, "catalog": "ollama", "model": model},
            environment="offline",
        )
        for slot, (pid, fields) in (("stt", ears), ("tts", voice)):
            if not have.get(slot):
                c.save_provider_config(pid, fields, environment="offline")
                have[slot] = pid
        c.save_providers(
            environment="offline",
            selection="offline",
            pipelines={"offline": {**have, "llm": LLM}},
        )
        registry.reset()
        self._changed()

    # ── one service ──────────────────────────────────────────────────────────

    @staticmethod
    def _entries(env: str, slot: str) -> dict[str, tuple[dict, dict]]:
        """What can be chosen: "provider/entry" with the entry and provider."""
        from providers import registry

        found = {}
        for provider in registry.discover("llm" if slot == "sidecar" else slot):
            for entry in provider.get("catalog") or ():
                here = entry.get("local") is True
                # The own combination takes everything; offline only what is here.
                # Background requests have Gemini already.
                if slot == "sidecar":
                    fits = not here and entry["id"] != "gemini"
                else:
                    fits = here or env == "online"
                if fits:
                    found[f"{provider['id']}/{entry['id']}"] = (entry, provider)
        return found

    @staticmethod
    def _provider(env: str, slot: str) -> str:
        from memory import config_manager as c

        if slot == "sidecar":
            return c.get_sidecar_provider()
        return str(c.get_pipeline(env).get(slot) or "")

    def _chosen(self, env: str, slot: str) -> str:
        from memory import config_manager as c

        pid = self._provider(env, slot)
        entries = self._entries(env, slot)
        cfg = c.get_provider_config(pid, env) if pid else {}
        if (named := f"{pid}/{cfg.get('catalog')}") in entries:
            return named
        # Stored before the entry was: found by its address.
        of_provider = [name for name in entries if name.startswith(f"{pid}/")]
        for name in of_provider:
            values = entries[name][0].get("values") or {}
            told = [key for key in ("base_url", "backend") if key in values]
            if told and all(
                str(cfg.get(key) or "").rstrip("/") == str(values[key]).rstrip("/")
                for key in told
            ):
                return name
        plain = [name for name in of_provider if not entries[name][0].get("values")]
        return (plain or of_provider or [""])[0] if pid else ""

    def _choose(self, env: str, slot: str, name: str) -> None:
        from memory import config_manager as c

        if name == self._chosen(env, slot):
            return
        pid = name.partition("/")[0]
        if name:
            entry, _ = self._entries(env, slot)[name]
            values = {**(entry.get("values") or {}), "catalog": entry["id"]}
            stored = c.get_provider_config(pid, env)
            if stored.get("catalog") != entry["id"] or stored.get(
                "base_url"
            ) != values.get("base_url", stored.get("base_url")):
                # A key and a model belong to the place they were typed for.
                values.setdefault("model", "")
                values["api_key"] = ""
            c.save_provider_config(pid, values, environment=env)
        if slot == "sidecar":
            c.save_sidecar_provider(pid)
        else:
            c.save_providers(
                environment=c.get_provider_environment(),
                pipelines={env: {**c.get_pipeline(env), slot: pid}},
            )
        self._apply(env)

    def _apply(self, env: str) -> None:
        from memory import config_manager as c
        from providers import registry

        registry.reset()
        speaks = c.get_provider_environment() == env and (
            env == "offline" or c.get_online_provider_mode() == "pipeline"
        )
        # Half filled in it could not answer.
        if speaks and not self._missing(env):
            self._changed()

    def _service(
        self, env: str, slot: str, label: str, fine: list[Setting]
    ) -> list[Setting]:
        entries = self._entries(env, slot)
        name = self._chosen(env, slot)
        options = [(key, _t(one[0]["label"])) for key, one in entries.items()]
        if slot == "sidecar":
            options.insert(0, ("", _t("Gemini only")))
        elif not name:
            options.insert(0, ("", _t("Not chosen")))
        id = f"model:{env}:{slot}"
        choice = _choice(
            id,
            label,
            name,
            options,
            lambda value: self._choose(env, slot, value),
            _t(entries[name][0].get("note", "")) if name else "",
            translated=False,
        )
        if not name:
            return [choice]
        entry, provider = entries[name]
        settings = [choice]
        for field, setting in self._fields(id, env, slot, entry, provider):
            if field.advanced:
                fine.append(replace(setting, label=f"{_t(label)}: {setting.label}"))
            else:
                settings.append(setting)
        return settings + list(self._buttons(id, env, entry, provider))

    def _fields(self, id: str, env: str, slot: str, entry: dict, provider: dict):
        from memory import config_manager as c
        from providers.base import Field

        pid = provider["id"]
        cfg = c.get_provider_config(pid, env)
        preset = entry.get("values") or {}
        # The entry has answered what it names, also with "nothing".
        custom = bool(entry.get("custom_endpoint", "base_url" not in preset))
        place = (pid, str(cfg.get("base_url") or ""))

        def save(key: str):
            def write(value: Any) -> None:
                value = ("1" if value else "") if isinstance(value, bool) else value
                if key == "base_url":
                    from providers.llm_openai import validate_endpoint

                    try:
                        value = validate_endpoint(value, require_local=env == "offline")
                    except ValueError as exc:
                        raise Refused(_t(str(exc))) from None
                c.save_provider_config(pid, {key: value}, environment=env)
                self._apply(env)

            return write

        for one in provider.get("needs", ()):
            if not isinstance(one, Field) or one.key == "backend":
                continue
            if one.key == "base_url" and not custom:
                continue
            if one.key == "api_key" and entry.get("local") is True and not custom:
                continue
            name, label = f"{id}:{one.key}", _t(one.label)
            value = cfg.get(one.key, one.default)
            if value == "" and one.required:
                value = one.default
            help = "" if one.key in ("base_url", "model") else _t(one.hint)
            if one.kind == "secret":
                yield (
                    one,
                    Setting(
                        name,
                        "secret",
                        label,
                        filled=bool(value),
                        write=self._secret(save(one.key)),
                    ),
                )
                continue
            if one.kind == "bool":
                on = value is True or str(value) in ("1", "True", "true")
                yield one, _toggle(name, one.label, on, save(one.key), help)
                continue
            known = [(str(v), str(v)) for v in one.choices]
            if one.key in _LISTED.get("llm" if slot == "sidecar" else slot, ()):
                known = self._lists.get(place) or known
                if not known:
                    known = [(v, v) for v in self._ready_values(provider, one.key)]
            if known and one.key != "base_url":
                value = str(value or "")
                if value not in {v for v, _ in known}:
                    known = [(value, value or _t("Not chosen")), *known]
                write = save(one.key)
                yield (
                    one,
                    _choice(name, label, value, known, write, help, translated=False),
                )
            else:
                yield one, _text(name, label, value, save(one.key), help, limit=500)

    def _buttons(self, id: str, env: str, entry: dict, provider: dict):
        from memory import config_manager as c

        pid, kind = provider["id"], provider["kind"]
        place = (pid, str(c.get_provider_config(pid, env).get("base_url") or ""))
        if (package := provider.get("install")) and (
            not provider.get("_available", True)
            or (
                entry.get("local") is True
                and provider.get("install_module")
                and find_spec(provider["install_module"]) is None
            )
        ):
            yield Setting(
                f"{id}!install",
                "action",
                _t("Install {package}", package=package),
                _t("It is needed for this and is not installed yet."),
                confirm=_t(
                    "{package} will be downloaded and installed for JARVIS. It may take a few minutes. Continue?",
                    package=package,
                ),
                write=lambda _: self._installed(pid, package),
                slow=True,
            )
            return
        if kind in _LISTED:
            yield Setting(
                f"{id}!list",
                "action",
                _t("Load the list"),
                _t("Asks what can be chosen there."),
                write=lambda _: self._load(place, pid, provider, env),
                slow=True,
            )
        yield Setting(
            f"{id}!test",
            "action",
            _t("Test"),
            _t("A voice that is missing is downloaded.") if kind == "tts" else "",
            write=lambda _: self._test(pid, env),
            slow=True,
        )

    @staticmethod
    def _secret(save):
        def write(value: str) -> str:
            if len(value) > 10_000:
                raise Refused(_t("At most {limit} characters.", limit=10_000))
            save(value.strip())
            return _t("Saved.") if value.strip() else _t("Removed.")

        return write

    @staticmethod
    def _ready_values(provider: dict, key: str) -> tuple[str, ...]:
        """Voices that are on this computer already. Asks no network."""
        module = import_module(f"providers.{provider['_module']}")
        if provider["id"] == "piper":
            return tuple(module.installed())
        found = getattr(module, "choices_for", None)
        return tuple(found(key)) if found else ()

    def _build(self, pid: str, env: str) -> tuple[Any, dict]:
        from memory import config_manager as c
        from providers import registry

        cfg = c.get_provider_config(pid, env)
        return registry.build(pid, cfg), cfg

    def _load(self, place, pid: str, provider: dict, env: str) -> str:
        found: list[Option] = []
        try:
            running, cfg = self._build(pid, env)
            if hasattr(running, "models") and provider["kind"] == "llm":
                found = [(str(m), str(m)) for m in running.models(timeout=8.0)]
            elif hasattr(running, "voices"):
                found = [(str(v), str(label)) for v, label in running.voices()]
        except Exception as exc:
            raise Refused(self._problem(exc, pid, env)) from None
        if not found:
            raise Refused(_t("Nothing was found there."))
        self._lists[place] = found
        return _t("Found: {count}. Choose above.", count=len(found))

    def _test(self, pid: str, env: str) -> str:
        from memory import config_manager as c

        try:
            running, cfg = self._build(pid, env)
            probe = getattr(running, "probe", None)
            if probe is None:
                return _t("There is nothing to test here.")
            looks = "check_vision" in inspect.signature(probe).parameters
            ok, text = probe(**({"check_vision": False} if looks else {}))
        except Exception as exc:
            raise Refused(self._problem(exc, pid, env)) from None
        if not ok:
            raise Refused(self._clean(str(text), pid, env))
        sees = (getattr(running, "caps", None) or {}).get("vision")
        if sees is not None and not looks:
            c.save_provider_config(
                pid,
                {"vision": "1" if sees else "", "vision_model": cfg.get("model", "")},
                environment=env,
            )
        return self._clean(str(text), pid, env)

    def _problem(self, exc: Exception, pid: str, env: str) -> str:
        from memory import config_manager as c
        from providers import registry

        decl = registry.get_declaration(pid) or {}
        cfg = c.get_provider_config(pid, env)
        entry = registry.entry_of(decl, cfg) or {}
        part = decl.get("kind") if decl.get("kind") in faults.PARTS else "llm"
        name, model = _t(str(entry.get("label") or "")), str(cfg.get("model") or "")
        faults.note(part, exc, name=name, model=model)
        here = entry.get("local") is True
        told = faults.explain(part, exc, name=name, model=model, local=here)
        return self._clean(told.text, pid, env)

    @staticmethod
    def _clean(text: str, pid: str, env: str) -> str:
        from memory import config_manager as c

        key = str(c.get_provider_config(pid, env).get("api_key") or "")
        text = " ".join(text.split())
        return (text.replace(key, "…") if key else text)[:300]

    def _installed(self, pid: str, package: str) -> str:
        from memory import config_manager as c
        from providers import registry

        _install(package)
        registry.refresh(pid)
        # A conversation that waits for it can begin now.
        if c.get_provider_mode() == "pipeline" and pid in c.get_pipeline().values():
            self._changed()
        return _t("Installed.")

    # ── background requests ──────────────────────────────────────────────────

    def _sidecar(self):
        from memory import config_manager as c

        pid = c.get_sidecar_provider()
        model = str(c.get_pipeline("online").get("llm") or "")
        label = "Which model answers them"
        if c.get_online_provider_mode() == "pipeline" and model:
            # One provider has one set of fields, and it stands above.
            options = [("", "Gemini only"), (model, "The AI model chosen above")]
            yield _choice(
                "model:online:sidecar",
                label,
                model if pid else "",
                options,
                c.save_sidecar_provider,
            )
        else:
            fine: list[Setting] = []
            yield from self._service("online", "sidecar", label, fine)
            yield from fine
        if pid:
            yield _toggle(
                "sidecar_first",
                "Ask it before Gemini",
                c.get_sidecar_first(),
                c.save_sidecar_first,
                "Otherwise it is asked only when Gemini does not answer.",
            )
