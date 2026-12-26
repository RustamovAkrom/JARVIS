"""Which version a build of this commit is, and whether it still has to come out.

Every change on main becomes a version of its own: the number of pyproject.toml
if it is higher than all released ones, else the last released one plus a patch.

    python tools/release_version.py      prints version=…, tag=…, new=…
"""

from __future__ import annotations

import re
import subprocess
import tomllib
from collections.abc import Iterable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_STABLE = re.compile(r"v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)")


def _number(tag: str) -> tuple[int, int, int] | None:
    found = _STABLE.fullmatch(tag.strip())
    return tuple(map(int, found.groups())) if found else None  # type: ignore[return-value]


def decide(project: str, tags: Iterable[str], here: Iterable[str]) -> tuple[str, bool]:
    """`here` are the tags of this very commit. A second run of the same build
    must not bring out the same thing under a new number."""
    wanted = _number(f"v{project}")
    if wanted is None:
        raise ValueError(f"Expected MAJOR.MINOR.PATCH, got {project!r}.")
    released = [number for tag in here if (number := _number(tag))]
    if released:
        return ".".join(map(str, max(released))), False
    major, minor, patch = max(filter(None, map(_number, tags)), default=(0, 0, 0))
    if wanted <= (major, minor, patch):
        wanted = (major, minor, patch + 1)
    return ".".join(map(str, wanted)), True


def _git(*arguments: str) -> list[str]:
    command = ["git", *arguments]
    done = subprocess.run(command, cwd=ROOT, check=True, capture_output=True, text=True)
    return done.stdout.split()


def main() -> int:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
    # Asked of GitHub itself: a release may have come out since the checkout.
    remote = _git("ls-remote", "--tags", "--refs", "origin", "v*")
    refs = dict(zip(remote[1::2], remote[::2]))
    tags = [ref.removeprefix("refs/tags/") for ref in refs]
    here = [
        tag for ref, tag in zip(refs, tags) if refs[ref] == _git("rev-parse", "HEAD")[0]
    ]
    version, new = decide(project["project"]["version"], tags, here)
    print(f"version={version}\ntag=v{version}\nnew={str(new).lower()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
