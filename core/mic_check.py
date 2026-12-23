"""Notice a microphone that is switched off outside JARVIS.

A muted microphone still opens and still delivers blocks, all of them silent,
so JARVIS would show LISTENING and hear nothing.
"""

from __future__ import annotations

from core import audio_devices

# A muted input delivers zeros; one or two is rounding in the driver. An open
# microphone in a quiet room is well above this.
DEAD_PEAK = 2
# Some drivers also deliver zeros between words, so silence alone is weaker
# evidence than the system saying that the microphone is muted.
MUTED_AFTER = 5.0
SILENT_AFTER = 30.0

MUTED = (
    "The microphone is muted in the system. Turn it on in the sound settings, "
    "or type your messages."
)
SILENT = (
    "The microphone sends no sound at all. Check that it is switched on, "
    "or type your messages."
)


class MicWatch:
    """Decide when to tell the person, once for each time the sound is gone."""

    def __init__(self, now: float):
        self._sound_at = now
        self._asked = False
        self._told = False
        self._muted: bool | None = None

    def heard(self, peak: int, now: float) -> None:
        if peak > DEAD_PEAK:
            self._sound_at = now
            self._asked = self._told = False
            self._muted = None

    def pause(self, now: float) -> None:
        """No blocks are being judged, so the time does not count as silence."""
        if not self._told:
            self._sound_at = now

    def should_ask_system(self, now: float) -> bool:
        """True once, when it is worth asking the system about its mute switch."""
        if self._asked or now - self._sound_at < MUTED_AFTER:
            return False
        self._asked = True
        return True

    def system_says(self, muted: bool | None) -> None:
        if self._asked:  # otherwise sound came back while the system answered
            self._muted = muted

    def message(self, now: float) -> str | None:
        if self._told:
            return None
        if self._muted:
            text = MUTED
        elif now - self._sound_at >= SILENT_AFTER:
            text = SILENT
        else:
            return None
        self._told = True
        return text


def system_muted(name: str = "") -> bool | None:
    """The system's own mute switch for an input. None where it is not known."""
    return audio_devices.input_muted(name)
