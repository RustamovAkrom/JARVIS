"""Runtime diagnostics for supported JARVIS integrations."""

from __future__ import annotations

import importlib.util
import json
import platform
import shutil
import sys
from pathlib import Path


def collect_diagnostics() -> dict:
    from core.platform_support import detect

    support = detect()
    checks = {}
    for module in ("PyQt6", "sounddevice", "google.genai", "playwright", "mcp"):
        try:
            checks[module] = importlib.util.find_spec(module) is not None
        except (ImportError, ModuleNotFoundError, ValueError):
            checks[module] = False

    audio = {
        "available": False,
        "device": None,
        "native_sample_rate": None,
        "supports_16000_hz": False,
        "fallback_sample_rate": None,
        "error": None,
    }
    try:
        import sounddevice as sd

        default_device = sd.default.device[0]
        device = (
            int(default_device)
            if default_device is not None and int(default_device) >= 0
            else None
        )
        info = sd.query_devices(device, "input")
        audio["device"] = str(info.get("name") or "system default")
        audio["native_sample_rate"] = int(
            round(float(info.get("default_samplerate") or 0))
        )
        audio["available"] = int(info.get("max_input_channels", 0)) > 0
        try:
            sd.check_input_settings(
                device=device, channels=1, dtype="float32", samplerate=16000
            )
            audio["supports_16000_hz"] = True
        except Exception:
            audio["supports_16000_hz"] = False
            audio["fallback_sample_rate"] = audio["native_sample_rate"]
    except Exception as exc:
        audio["error"] = f"{type(exc).__name__}: {exc}"

    home = Path.home()
    if sys.platform == "win32":
        import os

        bin_dir = (
            Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
            / "Programs"
            / "JARVIS"
            / "bin"
        )
        command_path = bin_dir / "jarvis.cmd"
    else:
        command_path = home / ".local" / "bin" / "jarvis"

    command_available = shutil.which("jarvis") is not None
    return {
        "system": platform.system(),
        "release": platform.release(),
        "python": platform.python_version(),
        "python_executable": sys.executable,
        "runtime_modules": checks,
        "audio_input": audio,
        "desktop_capabilities": {
            "can_control_input": support.can_control_input,
            "can_capture_screen": support.can_capture_screen,
            "can_focus_windows": support.can_focus_windows,
            "notes": support.notes,
        },
        "cli": {
            "launcher_exists": command_path.is_file(),
            "launcher_path": str(command_path),
            "available_in_current_path": command_available,
        },
    }


def run_doctor(*, as_json: bool = False) -> int:
    result = collect_diagnostics()
    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    print(f"JARVIS diagnostics — {result['system']} {result['release']}")
    print(f"Python: {result['python']} ({result['python_executable']})")
    print("\nRuntime modules:")
    for name, available in result["runtime_modules"].items():
        print(f"  {'OK' if available else 'MISSING'}  {name}")

    audio = result["audio_input"]
    print("\nMicrophone:")
    if audio["available"]:
        print(f"  Device: {audio['device']}")
        print(f"  Native sample rate: {audio['native_sample_rate']} Hz")
        print(
            "  16 kHz input: "
            + (
                "supported"
                if audio["supports_16000_hz"]
                else "not supported; native-rate resampling will be used"
            )
        )
    else:
        print(f"  Unavailable: {audio['error'] or 'no default input device'}")

    caps = result["desktop_capabilities"]
    print("\nDesktop integration:")
    print(
        f"  Input control: {'available' if caps['can_control_input'] else 'restricted'}"
    )
    print(
        f"  Screen capture: {'available' if caps['can_capture_screen'] else 'restricted'}"
    )
    print(
        f"  Window focus: {'available' if caps['can_focus_windows'] else 'restricted'}"
    )
    for note in caps["notes"]:
        print(f"  Note: {note}")

    cli = result["cli"]
    print("\nCLI:")
    print(f"  Launcher: {cli['launcher_path']}")
    print(
        f"  Found on current PATH: {'yes' if cli['available_in_current_path'] else 'no (open a new terminal after setup)'}"
    )
    return 0
