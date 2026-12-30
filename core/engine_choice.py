"""Which engine holds the conversation: Gemini Live, or a pipeline of providers.

`resolve` answers before every connection. It also keeps the promise that an
explicit Offline choice never reaches the cloud: when the local engine cannot
start it raises instead of falling back.
"""

from __future__ import annotations

from collections.abc import Callable

from core import faults
from core.i18n import t


class EngineChoice:
    def __init__(self, log: Callable[[str], None]) -> None:
        self._log = log
        # What the chosen engine can do; None means Gemini Live, the default,
        # and every reader treats None as "everything is available".
        self.caps: dict | None = None
        # Why the chosen profile cannot start, in words for the person, who is
        # the only one that can fix it.
        self.setup_error = ""
        # The environment the open session really uses.
        self.environment = "online"

    def choose(self) -> dict | None:
        """Decide for the next connection and remember what it will use."""
        from memory.config_manager import get_provider_environment

        self.caps = None
        self.caps = self.resolve()
        self.environment = get_provider_environment()
        # `resolve` falls back to Gemini when the selected pipeline cannot
        # start. Remember the engine actually used, otherwise Auto would
        # believe that Offline is active.
        if self.caps is None and self.environment == "offline":
            self.environment = "online"
        return self.caps

    def online_available(self) -> bool:
        """Check the configured Online route without blocking the UI/session loop."""
        import socket

        try:
            from memory.config_manager import (
                get_gemini_key,
                get_online_provider_mode,
                get_pipeline,
                get_provider_config,
            )

            if get_online_provider_mode() == "gemini":
                if not get_gemini_key():
                    return False
                host, port = "generativelanguage.googleapis.com", 443
            else:
                from urllib.parse import urlsplit
                from providers import registry

                pid = str(get_pipeline("online").get("llm") or "").strip()
                if not pid:
                    return False
                cfg = get_provider_config(pid, "online")
                if registry.missing_fields(pid, cfg):
                    return False
                endpoint = urlsplit(str(cfg.get("base_url") or ""))
                if not endpoint.hostname:
                    return False
                host = endpoint.hostname
                port = endpoint.port or (443 if endpoint.scheme == "https" else 80)
            with socket.create_connection((host, port), timeout=1.5):
                pass
            return True
        except Exception:
            return False

    def offline_ready(self) -> bool:
        """Require a usable local LLM and every configured local speech component."""
        try:
            from memory.config_manager import get_pipeline, get_provider_config
            from providers import registry

            pipeline = get_pipeline("offline")
            if not str(pipeline.get("llm") or "").strip():
                return False

            for slot in ("llm", "stt", "tts"):
                pid = str(pipeline.get(slot) or "").strip()
                if not pid:
                    if slot == "llm":
                        return False
                    continue
                declaration = registry.get_declaration(pid)
                if not declaration or not declaration.get("_available", True):
                    return False
                cfg = get_provider_config(pid, "offline")
                catalog_id = str(cfg.get("catalog") or "").strip()
                catalog = declaration.get("catalog") or ()
                selected = next(
                    (entry for entry in catalog if entry.get("id") == catalog_id),
                    None,
                )
                if selected is not None and selected.get("local") is not True:
                    return False
                if registry.missing_fields(pid, cfg):
                    return False
                # Readiness checks must not warm or download models. In
                # particular Piper.probe() downloads and loads a voice, which
                # is too expensive and surprising for a periodic Auto check.
                if slot == "llm":
                    provider = registry.build(pid, cfg)
                    list_models = getattr(provider, "models", None)
                    if list_models is None:
                        return False
                    available_models = list_models(timeout=3.0)
                    selected_model = str(cfg.get("model") or "").strip()
                    if not selected_model or selected_model not in available_models:
                        return False
                elif not registry.ready(pid, cfg):
                    return False
            return True
        except Exception as exc:
            print(f"[JARVIS] Offline readiness check failed: {exc}")
            return False

    def resolve_auto(self) -> str:
        from memory.config_manager import (
            get_provider_selection,
            resolve_provider_environment,
            save_provider_runtime_environment,
        )

        if get_provider_selection() != "auto":
            from memory.config_manager import get_provider_environment

            return get_provider_environment()

        resolved = resolve_provider_environment(
            "auto",
            online_available=self.online_available(),
            offline_ready=self.offline_ready(),
        )
        save_provider_runtime_environment(resolved)
        return resolved

    def mode(self) -> str:
        try:
            from memory.config_manager import (
                get_provider_mode,
                get_provider_selection,
            )

            if get_provider_selection() == "auto":
                self.resolve_auto()
            return get_provider_mode()
        except Exception as exc:
            print(f"[JARVIS] Could not resolve AI provider mode: {exc}")
            return "gemini"

    def resolve(self):
        """What the chosen engine can do — or None for Gemini Live.

        Called BEFORE `_build_config()`, because the tool declarations depend on
        the answer. Building the providers here rather than later is deliberate:
        the registry caches them by configuration, so the objects made now are
        the same ones the engine gets a moment later, and a misconfiguration is
        reported while there is still a Gemini session to fall back to.
        """
        self.setup_error = ""
        if self.mode() != "pipeline":
            return None
        try:
            from memory.config_manager import get_pipeline, get_provider_config
            from providers import registry

            pipe = get_pipeline()
            llm_id = str(pipe.get("llm") or "").strip()
            if not llm_id:
                raise faults.Missing(t("AI model"))
            missing = registry.missing_fields(llm_id, get_provider_config(llm_id))
            if missing:
                raise faults.Missing(", ".join(t(name) for name in missing))
            llm = registry.build(llm_id, get_provider_config(llm_id))

            # Ask the model whether it can see, once, and remember the answer.
            #
            # This decides whether `screen_process` is declared at all, so it
            # has to be settled BEFORE the config is built. Leaving it to the
            # panel's TEST button meant that anybody who never pressed it ran a
            # vision model with its eyes switched off — silently, and for every
            # session. Measured once per model, in about a second, then read
            # from the settings for ever after.
            from memory.config_manager import save_provider_config

            ensure = getattr(llm, "ensure_vision_known", None)
            if ensure is not None:
                try:
                    seen = ensure(lambda v, _id=llm_id: save_provider_config(_id, v))
                    self._log(
                        f"SYS: {llm_id} "
                        + ("can see images." if seen else "is text only.")
                    )
                except Exception as e:
                    print(f"[JARVIS] vision check skipped: {e}")

            caps = dict(getattr(llm, "caps", {}) or {})
            caps["audio_out"] = bool(str(pipe.get("tts") or "").strip())
            return caps
        except Exception as e:
            # An explicit Offline choice is a privacy boundary: never send its
            # conversation to Gemini when local configuration or connectivity
            # fails. Auto can resolve to Online before reaching here.
            from memory.config_manager import (
                get_gemini_key,
                get_provider_environment,
            )

            faults.note("llm", e)
            fault = faults.explain("llm", e)
            if get_provider_environment() == "offline" or self._ears_stay_here():
                self.setup_error = f"{fault.text} " + t(
                    "Nothing was sent to the cloud instead."
                )
            elif not get_gemini_key():
                self.setup_error = fault.text
            if self.setup_error:
                raise RuntimeError(self.setup_error) from e

            # For Online/Auto, preserve the existing safety net and say so.
            self._log(
                "WARN: "
                + fault.text
                + " "
                + t("Until then I answer with Gemini Live.")
            )
            return None

    @staticmethod
    def _ears_stay_here() -> bool:
        """Whoever chose to be heard on this computer must not find the
        microphone streamed to a service because another part failed."""
        try:
            from memory.config_manager import get_pipeline, get_provider_config
            from providers import registry

            pid = str(get_pipeline("online").get("stt") or "").strip()
            decl = registry.get_declaration(pid) if pid else None
            if decl is None:
                return False
            entry = registry.entry_of(decl, get_provider_config(pid, "online"))
            return entry is not None and entry.get("local") is True
        except Exception as exc:
            print(f"[JARVIS] ears: {type(exc).__name__}: {exc}")
            return True
