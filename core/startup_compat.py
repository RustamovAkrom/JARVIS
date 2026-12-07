"""Small, standard-library-only native dependency startup probe.

Keep this module free of imports from NumPy, Qt, OpenCV and other native
packages. The child process contains illegal-instruction faults before they
can take down the desktop process.
"""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass

NATIVE_PROBE_ARG = "--jarvis-native-probe"
NATIVE_IMPORTS = ("numpy", "PyQt6.QtCore", "cv2", "av", "ctranslate2")
ILLEGAL_INSTRUCTION = 0xC000001D


@dataclass(frozen=True)
class ProbeResult:
    ok: bool
    detail: str = ""
    exit_code: int = 0


def run_native_probe(*, executable=None, timeout=90, run=subprocess.run):
    """Import startup-critical native packages in a disposable interpreter."""
    executable = executable or sys.executable

    def command_for(modules):
        if getattr(sys, "frozen", False):
            return [executable, NATIVE_PROBE_ARG, *modules]
        source = "import importlib; " + "; ".join(
            f"importlib.import_module({name!r})" for name in modules
        )
        return [executable, "-c", source]

    try:
        result = run(
            command_for(NATIVE_IMPORTS), capture_output=True, text=True, timeout=timeout,
            env={**os.environ, "PYTHONNOUSERSITE": "1"}, check=False,
        )
    except FileNotFoundError as exc:
        return ProbeResult(False, f"Could not start the Python runtime: {exc}")
    except subprocess.TimeoutExpired:
        return ProbeResult(False, "Native dependency check timed out.")
    code = int(result.returncode)
    if code == 0:
        return ProbeResult(True)
    unsigned = code & 0xFFFFFFFF
    detail = (getattr(result, "stderr", "") or getattr(result, "stdout", "") or "").strip()
    if unsigned == ILLEGAL_INSTRUCTION:
        detail = "A native dependency executed an unsupported CPU instruction (Windows 0xC000001D)."
        # Keep the successful startup path to one child process. If the group
        # crashes, isolate imports to name the extension that reproduces it.
        for module in NATIVE_IMPORTS:
            try:
                isolated = run(
                    command_for((module,)), capture_output=True, text=True,
                    timeout=timeout,
                    env={**os.environ, "PYTHONNOUSERSITE": "1"}, check=False,
                )
            except (FileNotFoundError, subprocess.TimeoutExpired):
                continue
            if (int(isolated.returncode) & 0xFFFFFFFF) == ILLEGAL_INSTRUCTION:
                detail = (
                    f"{module} executed an unsupported CPU instruction "
                    "(Windows 0xC000001D)."
                )
                break
    elif not detail:
        detail = f"Native dependency probe exited with status 0x{unsigned:08X}."
    return ProbeResult(False, detail, code)


def compatibility_message(result):
    return (
        "JARVIS cannot safely start because a required native component failed "
        "its compatibility check. Update the affected component or use a PC "
        "with a supported x86-64 CPU.\n\n"
        f"Details: {result.detail}\n\n"
        "If you contact support, include this diagnostic and the CPU model."
    )


def show_compatibility_error(message):
    """Report a startup failure without importing the Qt binding."""
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, message, "JARVIS compatibility error", 0x10)
    else:
        print(message, file=sys.stderr)


def native_probe_child(modules=()):
    """Run only in a disposable process, before importing application code."""
    import importlib
    selected = tuple(modules) or NATIVE_IMPORTS
    unknown = set(selected) - set(NATIVE_IMPORTS)
    if unknown:
        raise ValueError(f"Unknown native probe modules: {sorted(unknown)}")
    for module in selected:
        importlib.import_module(module)
