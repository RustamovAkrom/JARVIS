"""Build and package the single Windows JARVIS application."""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"


def run(command: list[str], *, cwd: Path = ROOT) -> None:
    print("+", " ".join(command), flush=True)
    subprocess.run(command, cwd=cwd, check=True)


def remove_path(path: Path) -> None:
    """Remove a stale build output without assuming it is a file or directory."""
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    elif path.exists() or path.is_symlink():
        path.unlink()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "release")
    parser.add_argument("--repo-url", default="https://github.com/RustamovAkrom/JARVIS")
    parser.add_argument("--channel", default="stable")
    args = parser.parse_args()

    if sys.platform != "win32":
        raise SystemExit("The production Windows installer must be built on Windows.")
    version = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"][
        "version"
    ]
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise SystemExit(f"Release version must be MAJOR.MINOR.PATCH, got {version!r}")
    if not shutil.which("vpk"):
        raise SystemExit("Install Velopack CLI first: dotnet tool install -g vpk")

    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    app_dist = DIST / "JARVIS"
    # Remove stale companion artifacts produced by older release builders.
    for stale in (
        app_dist,
        DIST / "JARVISClapLauncher.exe",
        DIST / "JARVISClapLauncher",
        output / "JARVISClapLauncher.exe",
    ):
        remove_path(stale)

    run([sys.executable, "-m", "PyInstaller", "--noconfirm", "JARVIS.spec"])
    app_exe = app_dist / "JARVIS.exe"
    if not app_exe.is_file():
        raise SystemExit(f"Main application build did not produce {app_exe}")
    run([str(app_exe), "--smoke-test"])

    run(
        [
            "vpk",
            "pack",
            "--packId",
            "JARVIS",
            "--packVersion",
            version,
            "--packDir",
            str(app_dist),
            "--mainExe",
            "JARVIS.exe",
            "--packTitle",
            "JARVIS",
            "--channel",
            args.channel,
            "--runtime",
            "win-x64",
            "--icon",
            str(ROOT / "config" / "jarvis.ico"),
            "--outputDir",
            str(output),
            "--packAuthors",
            "JARVIS",
        ]
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
