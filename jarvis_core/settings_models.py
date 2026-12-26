"""The settings page of the models: Gemini, separate services, this computer.

A provider names the fields it needs (`providers/base.py`), so one more provider
needs nothing here.
"""

from __future__ import annotations

import inspect
import subprocess
import sys
from collections.abc import Callable
from dataclasses import replace
from importlib import import_module
from importlib.util import find_spec
from typing import Any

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
        self, changed: Callable[[], Any], guide: Callable[[], Any] | None = None
    ) -> None:
        self._guide = guide  # opens the choice of a model step by step
        self._changed = changed  # the running conversation takes the new model
        # What a provider said it has, by the place it was asked at.
        self._lists: dict[tuple[str, str], list[Option]] = {}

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
                        [("gemini", "Gemini Live"), ("pipeline", "Separate services")],
                        self._online_mode,
                        "Gemini hears and speaks by itself and answers sooner.",
                    ),
                    key,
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
        for env, title, note in (
            (
                "offline",
                "Model on this computer",
                "Start the program with the model, for example Ollama, and choose it here.",
            ),
            ("online", "Separate online services", ""),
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
                "Model on this computer"
                if env == "offline"
                else "Separate online services"
            )
            raise Refused(
                _t(
                    "First fill in below, under “{group}”: {fields}.",
                    group=_t(title),
                    fields=", ".join(missing),
                )
            )

    # ── one service ──────────────────────────────────────────────────────────

    @staticmethod
    def _entries(env: str, slot: str) -> dict[str, tuple[dict, dict]]:
        """What can be chosen: "provider/entry" with the entry and provider."""
        from providers import registry

        found = {}
        for provider in registry.discover("llm" if slot == "sidecar" else slot):
            for entry in provider.get("catalog") or ():
                here = entry.get("local") is True
                # Ears and a voice of this computer go with a cloud model too.
                if here == (env == "offline") or (here and slot in ("stt", "tts")):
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
        code = getattr(getattr(exc, "response", None), "status_code", None)
        if code in (401, 403):
            return _t("The key was not accepted (HTTP {code}).", code=code)
        return self._clean(f"{type(exc).__name__}: {exc}", pid, env)

    @staticmethod
    def _clean(text: str, pid: str, env: str) -> str:
        from memory import config_manager as c

        key = str(c.get_provider_config(pid, env).get("api_key") or "")
        text = " ".join(text.split())
        return (text.replace(key, "…") if key else text)[:300]

    @staticmethod
    def _installed(pid: str, package: str) -> str:
        from providers import registry

        _install(package)
        registry.refresh(pid)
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
