"""Build and package JARVIS for Windows: one installer with the window and the core.

JARVIS.exe is the window (desktop/), and what people start and what Velopack
calls and replaces. jarvis-core.exe beside it is the frozen Python part.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"


def run(command: list[str], *, cwd: Path = ROOT, **env: str) -> None:
    print("+", " ".join(command), flush=True)
    subprocess.run(command, cwd=cwd, check=True, env={**os.environ, **env})


def remove_path(path: Path) -> None:
    """Remove a stale build output without assuming it is a file or directory."""
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    elif path.exists() or path.is_symlink():
        path.unlink()


def build_core(app: Path, version: str) -> None:
    run([sys.executable, "-m", "PyInstaller", "--noconfirm", "JARVIS.spec"])
    core = app / "jarvis-core.exe"
    if not core.is_file():
        raise SystemExit(f"The core was not built: {core}")
    # The version of a release may be higher than the one in the repository.
    project = app / "_internal" / "pyproject.toml"
    text, changed = re.subn(
        r'(?m)^version = "[^"]*"$',
        f'version = "{version}"',
        project.read_text("utf-8"),
        count=1,
    )
    if not changed:
        raise SystemExit(f"There is no version in {project}")
    project.write_text(text, "utf-8")


def build_window(app: Path, version: str, trial: Path | None) -> None:
    env = {"JARVIS_VERSION": version}
    if trial:
        env["JARVIS_UPDATE_FOLDER"] = str(trial.resolve())
    run(
        ["cargo", "build", "--release", "--locked", "-p", "jarvis-desktop"],
        cwd=ROOT / "desktop",
        **env,
    )
    shutil.copy2(ROOT / "desktop/target/release/jarvis-desktop.exe", app / "JARVIS.exe")


def try_together(app: Path) -> None:
    """The packed window must start the packed core and hear from it."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        env = {"JARVIS_PROFILE_DIR": profile, "JARVIS_PROFILE": ""}
        env["JARVIS_CORE_LOG"] = str(Path(profile) / "core.txt")
        run([str(app / "jarvis-core.exe"), "--smoke-test"], **env)
        problem = Path(profile) / "problem.txt"
        try:
            run([str(app / "JARVIS.exe"), "--try-core", str(problem)], **env)
        except subprocess.CalledProcessError:
            for file in (problem, Path(env["JARVIS_CORE_LOG"])):
                if file.is_file():
                    print(file.read_text("utf-8", errors="replace")[-8000:])
            raise SystemExit("The window and the core do not work together.") from None
        # What is imported by name is easily left out, and only complained about.
        said = Path(env["JARVIS_CORE_LOG"]).read_text("utf-8", errors="replace")
        if "ModuleNotFoundError" in said:
            print(said[-8000:])
            raise SystemExit("A module is missing in the packed core.")


def keep_only_new(output: Path, channel: str) -> None:
    """Drop the previous version, which was there to make the difference from."""
    assets = json.loads((output / f"assets.{channel}.json").read_text("utf-8-sig"))
    new = {asset["RelativeFileName"] for asset in assets}
    for package in output.glob("*.nupkg"):
        if package.name not in new:
            package.unlink()
    feed = output / f"releases.{channel}.json"
    known = json.loads(feed.read_text("utf-8-sig"))
    known["Assets"] = [one for one in known["Assets"] if one["FileName"] in new]
    feed.write_text(json.dumps(known), "utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "release")
    parser.add_argument("--repo-url", default="https://github.com/RustamovAkrom/JARVIS")
    parser.add_argument("--channel", default="stable")
    parser.add_argument("--version", help="instead of the one in pyproject.toml")
    parser.add_argument(
        "--trial",
        type=Path,
        metavar="FOLDER",
        help="a copy that looks for updates in this folder instead of on GitHub",
    )
    parser.add_argument("--id", default="JARVIS", help="another one only for a trial")
    args = parser.parse_args()

    if sys.platform != "win32":
        raise SystemExit("The production Windows installer must be built on Windows.")
    if args.id != "JARVIS" and not args.trial:
        raise SystemExit("Only a trial may have another id.")
    project = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
    version = args.version or project["project"]["version"]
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

    build_core(app_dist, version)
    build_window(app_dist, version, args.trial)
    try_together(app_dist)

    if not args.trial:
        # With the last release at hand an update is a small difference. The
        # first release of a channel has none.
        latest = ["vpk", "download", "github", "--repoUrl", args.repo_url]
        latest += ["--channel", args.channel, "--outputDir", str(output)]
        if token := os.environ.get("GH_TOKEN"):
            latest += ["--token", token]
        if subprocess.run(latest, cwd=ROOT, check=False).returncode:
            print(
                "No earlier release was found; this one is complete, not a difference."
            )

    run(
        [
            "vpk",
            "pack",
            "--packId",
            args.id,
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
            # A trial must not replace the shortcuts of the real one.
            *(["--shortcuts", "None"] if args.trial else []),
        ]
    )
    keep_only_new(output, args.channel)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
