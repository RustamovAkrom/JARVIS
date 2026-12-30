"""The first start: which model, which system, what is agreed to, what is allowed.

An interface draws what `offer` says and sends back what the person chose. The
answer of `check` is needed before `finish`, so that nobody ends up with a model
that does not answer. A key is never logged and never sent back.
"""

from __future__ import annotations

import re
import socket
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

from core import agreement
from core.system.name import this_system
from jarvis_core.model_guides import GUIDES, Guide, guide
from jarvis_core.setting import Refused

LLM = "openai_compat"
SYSTEMS = (("windows", "Windows"), ("mac", "macOS"), ("linux", "Linux"))
_TRIES = 3  # models that are proposed one after another until one answers
_TOOL = {
    "type": "function",
    "function": {
        "name": "ready",
        "description": "Not needed now.",
        "parameters": {"type": "object", "properties": {}},
    },
}


@dataclass(frozen=True)
class Choice:
    """What the person typed about the model."""

    id: str
    key: str = field(default="", repr=False)
    address: str = ""
    name: str = ""


@dataclass(frozen=True)
class Checked:
    ok: bool
    text: str
    models: tuple[str, ...] = ()
    name: str = ""
    warning: str = ""


def running(guides: tuple[Guide, ...] = GUIDES) -> set[str]:
    """The programs with models that are open on this computer now."""

    def answers(one: Guide) -> bool:
        try:
            with socket.create_connection(("127.0.0.1", one.port), timeout=0.25):
                return True
        except OSError:
            return False

    asked = [one for one in guides if one.port]
    with ThreadPoolExecutor(len(asked) or 1) as pool:
        return {one.id for one, yes in zip(asked, pool.map(answers, asked)) if yes}


class Setup:
    def __init__(self, t: Callable[..., str], gemini: Callable[[str], str]) -> None:
        self.t = t
        self._gemini = gemini  # why Google does not accept a key, or ""
        self._good: Choice | None = None
        self._said: dict[tuple[str, str], bytes] = {}

    def speak(self, t: Callable[..., str]) -> None:
        self.t = t

    # ── is it a model that answers? ──────────────────────────────────────────

    def check(self, choice: Choice) -> Checked:
        self._good = None
        chosen = guide(choice.id)
        if chosen is None:
            return Checked(False, self.t("This model is not known."))
        if chosen.key == "needed" and not choice.key:
            return Checked(False, self.t("Paste the key first."))
        if re.search(r"\s", choice.key) or not choice.key.isascii():
            return Checked(
                False, self.t("This does not look like a key. Copy it again.")
            )
        try:
            answer = (
                self._check_gemini(choice)
                if choice.id == "gemini"
                else self._check_other(chosen, choice)
            )
        except Refused as exc:
            return Checked(False, str(exc))
        if answer.ok:
            self._good = Choice(choice.id, choice.key, choice.address, answer.name)
        return answer

    def _check_gemini(self, choice: Choice) -> Checked:
        if wrong := self._gemini(choice.key):
            raise Refused(wrong)
        return Checked(True, self.t("Google accepted the key."))

    def _check_other(self, chosen: Guide, choice: Choice) -> Checked:
        from providers.dialects import recommended

        model = self._model(chosen, choice, choice.name)
        try:
            models = tuple(model.models(timeout=10.0))
        except Exception as exc:
            code = getattr(getattr(exc, "response", None), "status_code", None)
            # Not every service has a list. Then the name has to be typed.
            if code not in (400, 404, 405, 501) and not (
                code is None and isinstance(exc, (ValueError, AttributeError))
            ):
                raise Refused(self._why(exc, chosen, choice.key)) from None
            models = ()
        names = [choice.name] if choice.name else []
        left = list(models)
        while not choice.name and left and len(names) < _TRIES:
            names.append(recommended(model.base, left))
            left.remove(names[-1])
        if not names:
            raise Refused(
                self.t(
                    "The program answers, but it has no model yet. Download one, as the steps say."
                )
                if chosen.local
                else self.t("Type the name of the model: the service has no list.")
            )
        for number, name in enumerate(names, 1):
            model = self._model(chosen, choice, name)
            started = time.monotonic()
            try:
                model.complete(
                    [{"role": "user", "content": "Reply with the single word: ok"}],
                    [_TOOL],
                    # A model on this computer is read from the disk first.
                    timeout=150.0 if chosen.local else 40.0,
                )
            except Exception as exc:
                text = str(exc)
                # A new account may not use every model of the list.
                closed = re.match(r"40[034]\b", text) and "model" in text.lower()
                if closed and number < len(names):
                    continue
                raise Refused(self._why(exc, chosen, choice.key)) from None
            seconds = f"{time.monotonic() - started:.1f}"
            return Checked(
                True,
                self.t(
                    "{model} answered in {seconds} s.", model=name, seconds=seconds
                ),
                models,
                name,
                ""
                if model.caps["tools"]
                else self.t(
                    "This model cannot use tools: it talks, but it cannot do anything on the computer. Another model can be chosen in the settings."
                ),
            )
        raise AssertionError("unreachable")

    def _model(self, chosen: Guide, choice: Choice, name: str) -> Any:
        from providers.llm_openai import OpenAICompatLLM

        return OpenAICompatLLM({**self._values(chosen, choice), "model": name})

    def _values(self, chosen: Guide, choice: Choice) -> dict[str, str]:
        """The fields of the provider for this choice, without the model."""
        from providers.llm_openai import CATALOG, _is_own_hardware, validate_endpoint

        entry = next(one for one in CATALOG if one["id"] == chosen.id)
        values = {**entry["values"], "catalog": chosen.id, "api_key": choice.key}
        if chosen.address:
            try:
                values["base_url"] = validate_endpoint(
                    choice.address, require_local=chosen.local
                )
            except ValueError as exc:
                raise Refused(self.t(str(exc))) from None
            own = _is_own_hardware(values["base_url"])
            if not own and not values["base_url"].startswith("https://"):
                raise Refused(
                    self.t(
                        "The address has to begin with https://. Otherwise your key and your words can be read on the way."
                    )
                )
        return values

    def _why(self, exc: Exception, chosen: Guide, key: str) -> str:
        from providers.llm_openai import _unpaid

        code = getattr(getattr(exc, "response", None), "status_code", None)
        text = " ".join(f"{code or ''} {exc}".split())
        kind = type(exc).__name__.lower()
        if "connect" in kind:
            return (
                self.t(
                    "{app} does not answer on this computer. Is it running, and is its server switched on?",
                    app=self.t(chosen.name),
                )
                if chosen.local
                else self.t("The service could not be reached. Is there a connection?")
            )
        if "timeout" in kind:
            return self.t(
                "There was no answer in time. A smaller model answers sooner."
            )
        if _unpaid(text) or text.startswith("402"):
            return self.t(
                "The key is right, but the account has no balance or its limit is reached."
            )
        if text.startswith(("401", "403")):
            return self.t("The key was not accepted (HTTP {code}).", code=text[:3])
        if text.startswith("429"):
            return self.t("Too many requests right now. Try again in a minute.")
        text = text.replace(key, "…") if key else text
        return self.t("The service refused: {reason}", reason=text[:200])

    # ── ears and voice ───────────────────────────────────────────────────────

    def try_microphone(
        self, name: str, on_level: Callable[[float], None]
    ) -> tuple[bool, str]:
        from core.audio_devices import measure_input

        heard = measure_input(name, 4.0, on_level)
        if heard["ok"]:
            return True, self.t("I hear you well.")
        if heard["device"] == "unknown":
            text = "This microphone cannot be opened. Choose another one."
        elif heard["level"] < 0.01:
            text = "I hear nothing. Is the microphone switched on, and is it this one?"
        else:
            text = "I hear you, but very quietly. Come closer or make the microphone louder in the sound settings of the system."
        return False, self.t(text)

    def hear_voice(self, voice: str) -> str:
        """Says a sentence with it. The first time it is one request to Google."""
        from core import audio_devices, gemini
        from memory.config_manager import AVAILABLE_VOICES, get_output_device

        chosen = self._good
        if chosen is None or chosen.id != "gemini" or voice not in AVAILABLE_VOICES:
            raise Refused(self.t("This voice cannot be tried now."))
        text = self.t("Hello! I am JARVIS. I am glad to meet you.")
        sound = self._said.get((voice, text))
        if not sound:
            try:
                sound = gemini.say(text, voice, chosen.key)
            except Exception as exc:  # the text could hold the key
                print(f"[Setup] voice: {type(exc).__name__}")
                sound = b""
            if not sound:
                raise Refused(
                    self.t("The voice did not answer. You can choose it all the same.")
                )
            self._said[voice, text] = sound
        try:
            audio_devices.play_sound(get_output_device(), sound, 24000)
        except Exception as exc:
            print(f"[Setup] voice: {type(exc).__name__}")
            raise Refused(self.t("No speaker could be opened.")) from None
        return text

    # ── keeping it ───────────────────────────────────────────────────────────

    def finish(
        self,
        choice: Choice,
        *,
        language: str,
        country: str,
        system: str,
        control: str,
        agreed: bool,
        consent: bool,
        confirmed: bool = False,
        microphone: str = "",
        voice: str = "",
        skills: list[str] | None = None,
    ) -> None:
        from jarvis_core.setup_view import SKILLS
        from memory import config_manager as c
        from memory.translations import LANGUAGES

        chosen = self._checked(choice)
        if not (agreed and (consent or chosen.local)):
            raise Refused(self.t("Agree to the terms first."))
        if control == "on" and not confirmed:
            raise Refused(self.t("Confirm first that JARVIS may work without asking."))
        if language not in LANGUAGES or system not in dict(SYSTEMS):
            raise Refused(self.t("This choice is not known."))
        if country and not re.fullmatch(r"[A-Z]{2}", country):
            raise Refused(self.t("Two letters, for example UZ."))
        more: dict[str, Any] = {"input_device": microphone.strip()}
        if voice in c.AVAILABLE_VOICES:
            more["voice_name"] = voice
        if skills is not None:
            more["plugins_enabled"] = {
                **(c.load_api_keys().get("plugins_enabled") or {}),
                **{one: one in skills for _, _, group in SKILLS for one in group},
            }
        self._keep(chosen, choice, language)
        # Last: this is what makes the profile complete, see ready_to_start.
        c.update_settings(
            more
            | agreement.accepted(
                system=system,
                language=language,
                country=country,
                control=control,
                voice_to=chosen.name if chosen.id == "gemini" else "",
                text_to="" if chosen.local else chosen.name,
            )
        )

    def change_model(self, choice: Choice) -> None:
        """Only another model, for somebody who agreed long ago."""
        from memory import config_manager as c

        chosen = self._checked(choice)
        self._keep(chosen, choice, c.get_ui_language())
        if not chosen.local:
            c.update_settings({"cloud_text_consent": chosen.name})

    def _checked(self, choice: Choice) -> Guide:
        chosen = guide(choice.id)
        if chosen is None or choice != self._good:
            raise Refused(self.t("Press Check first."))
        return chosen

    def _keep(self, chosen: Guide, choice: Choice, language: str) -> None:
        from memory import config_manager as c
        from providers import registry

        if chosen.id == "gemini":
            c.save_gemini_key(choice.key)
            c.save_providers(
                environment="online",
                selection="online",
                online_mode="gemini",
                mode="gemini",
                sidecar_first=False,
            )
            self._forget_gemini_key()
            return
        where = "offline" if chosen.local else "online"
        (ears, speech), voice = hearing(language), voice_for(language)
        have = c.get_pipeline(where)
        creds = {
            LLM: {
                **self._values(chosen, choice),
                "model": choice.name,
                "vision": "",
                "vision_model": "",
            }
        }
        # Whoever has chosen ears and a voice already keeps them.
        if not have.get("stt"):
            creds[ears] = speech
        if not have.get("tts"):
            creds[voice[0]] = voice[1]
        c.save_providers(
            environment=where,
            selection=where,
            online_mode="pipeline" if where == "online" else None,
            mode="pipeline",
            pipelines={
                where: {
                    "llm": LLM,
                    "stt": have.get("stt") or ears,
                    "tts": have.get("tts") or voice[0],
                }
            },
            creds=creds,
            # Reading a file or the screen has to work without Gemini too.
            sidecar=LLM,
            sidecar_first=True,
        )
        registry.reset()

    @staticmethod
    def _forget_gemini_key() -> None:
        from core import gemini

        gemini.api_key(refresh=True)


def hearing(language: str) -> tuple[str, dict[str, str]]:
    """Speech is recognised on this computer, whatever the model is: free, and
    the sound of the voice is sent to nobody."""
    return "whisper", {
        "catalog": "local",
        "backend": "local",
        # The smallest that understands more than English well.
        "model": "base" if language == "en" else "small",
    }


def voice_for(language: str) -> tuple[str, dict[str, str]]:
    # The voices of the system often speak only its first language.
    if language == "ru":
        return "piper", {"catalog": "piper", "voice": "ru_RU-dmitri-medium"}
    return "system_tts", {"catalog": "system"}
