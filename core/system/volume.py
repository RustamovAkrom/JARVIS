"""The sound volume of the whole system: read, set, mute."""

import platform
import re
import subprocess

_OS = platform.system()  # "Windows" | "Darwin" | "Linux"


def _press(key: str) -> None:
    import pyautogui  # slow to import, and needed on Windows only

    pyautogui.FAILSAFE = True
    pyautogui.PAUSE = 0.05
    pyautogui.press(key)


def volume_up():
    if _OS == "Windows":
        for _ in range(5):
            _press("volumeup")
    elif _OS == "Darwin":
        subprocess.run(
            [
                "osascript",
                "-e",
                "set volume output volume (output volume of (get volume settings) + 10)",
            ],
            capture_output=True,
        )
    else:
        subprocess.run(
            ["pactl", "set-sink-volume", "@DEFAULT_SINK@", "+10%"], capture_output=True
        )


def volume_down():
    if _OS == "Windows":
        for _ in range(5):
            _press("volumedown")
    elif _OS == "Darwin":
        subprocess.run(
            [
                "osascript",
                "-e",
                "set volume output volume (output volume of (get volume settings) - 10)",
            ],
            capture_output=True,
        )
    else:
        subprocess.run(
            ["pactl", "set-sink-volume", "@DEFAULT_SINK@", "-10%"], capture_output=True
        )


def volume_mute_get() -> bool | None:
    """Read the current output-mute state, or None when the OS cannot report it."""
    try:
        if _OS == "Windows":
            return bool(_win_endpoint_volume().GetMute())
        if _OS == "Darwin":
            result = subprocess.run(
                ["osascript", "-e", "output muted of (get volume settings)"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5,
            )
            value = result.stdout.strip().lower()
            return value == "true" if value in {"true", "false"} else None
        result = subprocess.run(
            ["pactl", "get-sink-mute", "@DEFAULT_SINK@"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        )
        value = result.stdout.strip().lower()
        if "yes" in value:
            return True
        if "no" in value:
            return False
    except Exception:
        pass
    return None


def volume_mute(muted: bool | None = None) -> None:
    """Set output mute explicitly; None means invert the current state.

    The former implementation mapped both mute and unmute to a toggle key.
    That made the semantic meaning depend on the previous state and could
    leave Windows muted after an "unmute" command. Use each platform's
    state-aware audio API so repeated mute/unmute commands are idempotent.
    """
    target = muted
    if target is None:
        current = volume_mute_get()
        if current is None:
            raise RuntimeError("The current output mute state could not be read.")
        target = not current

    if _OS == "Windows":
        _win_endpoint_volume().SetMute(bool(target), None)
    elif _OS == "Darwin":
        modifier = "with" if target else "without"
        result = subprocess.run(
            ["osascript", "-e", f"set volume {modifier} output muted"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        )
        if result.returncode:
            raise RuntimeError(
                result.stderr.strip() or "macOS rejected the mute change."
            )
    else:
        result = subprocess.run(
            [
                "pactl",
                "set-sink-mute",
                "@DEFAULT_SINK@",
                "1" if target else "0",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        )
        if result.returncode:
            raise RuntimeError(
                result.stderr.strip() or "PulseAudio/PipeWire rejected the mute change."
            )


def _win_endpoint_volume():
    """The Windows master-volume interface, across pycaw versions.

    TWO BUGS LIVED HERE, AND NEITHER ANNOUNCED ITSELF.

    1. `AudioUtilities.GetSpeakers()` used to return the raw COM device, and
       the code called `.Activate(...)` on it. Newer pycaw returns an
       `AudioDevice` WRAPPER instead, which has no `.Activate` — so every call
       raised AttributeError, was swallowed by the `except Exception: return
       None` around it, and `volume_get()` answered "this system does not
       report its volume" on a system that reports it fine. Undo for volume
       silently stopped registering, and so did every verification built on it.

    2. The percentage was computed as `10 ** (db / 20) * 100`, which converts
       decibels to an amplitude RATIO. That is not what the Windows slider
       shows: the slider is the scalar, and the two disagree by a lot —
       measured here, scalar 43% against a formula answering 0%.

    So: prefer the wrapper's own `EndpointVolume`, fall back to activating the
    inner device for older pycaw, and read the scalar rather than deriving a
    number from decibels.
    """
    from ctypes import POINTER, cast

    import comtypes
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

    # Tools run on worker threads, and COM starts separately on each of them:
    # "unmute" worked or not depending on which thread got it.
    try:
        comtypes.CoInitialize()
    except OSError:
        pass  # this thread has COM already, in its other mode
    speakers = AudioUtilities.GetSpeakers()
    endpoint = getattr(speakers, "EndpointVolume", None)
    if endpoint is not None:
        return endpoint
    dev = getattr(speakers, "_dev", speakers)
    return cast(
        dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None),
        POINTER(IAudioEndpointVolume),
    )


def volume_get() -> int | None:
    """Current master volume 0-100, or None if this platform will not say.

    Undo needs a "before" value, and reading one is cheap on every OS we
    support. Where it is not readable the action simply is not registered as
    undoable — a wrong undo is worse than no undo."""
    try:
        if _OS == "Windows":
            return max(
                0,
                min(
                    100,
                    round(_win_endpoint_volume().GetMasterVolumeLevelScalar() * 100),
                ),
            )
        if _OS == "Darwin":
            r = subprocess.run(
                ["osascript", "-e", "output volume of (get volume settings)"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5,
            )
            return max(0, min(100, int(r.stdout.strip())))
        r = subprocess.run(
            ["pactl", "get-sink-volume", "@DEFAULT_SINK@"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        )
        m = re.search(r"(\d+)%", r.stdout)
        return max(0, min(100, int(m.group(1)))) if m else None
    except Exception:
        return None


def volume_set(value: int):
    value = max(0, min(100, int(value)))
    if _OS == "Windows":
        try:
            # Scalar, not decibels: this is the number the Windows slider shows,
            # so "set the volume to 40" lands where the user expects rather than
            # wherever a dB conversion happens to put it.
            _win_endpoint_volume().SetMasterVolumeLevelScalar(value / 100.0, None)
            return
        except Exception as e:
            print(f"[Settings] pycaw failed, using keypress fallback: {e}")
            _press("volumemute")
            _press("volumemute")
    elif _OS == "Darwin":
        subprocess.run(
            ["osascript", "-e", f"set volume output volume {value}"],
            capture_output=True,
        )
        return
    else:
        subprocess.run(
            ["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{value}%"],
            capture_output=True,
        )
        return
