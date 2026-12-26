"""The Rust side of the connection against the real core, no part replaced."""

import json
import os
import shutil
import subprocess
import sys

import pytest

from tests.test_headless_core import _START, ROOT, model, profile  # noqa: F401


@pytest.mark.skipif(not shutil.which("cargo"), reason="Rust is not installed")
def test_the_rust_client_talks_to_the_core(profile, tmp_path):  # noqa: F811
    log = tmp_path / "core.log"
    done = subprocess.run(
        ["cargo", "test", "-p", "jarvis-protocol", "--test", "live_core"]
        + ["--", "--ignored", "--nocapture"],
        cwd=ROOT / "desktop",
        env={
            **os.environ,
            "JARVIS_PROFILE_DIR": str(profile),
            "JARVIS_TEST_PYTHON": sys.executable,
            "JARVIS_TEST_ARGUMENTS": json.dumps(["-c", _START, "--connect"]),
            "JARVIS_TEST_FOLDER": str(ROOT),
            "JARVIS_TEST_LOG": str(log),
        },
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=400,
    )
    printed = log.read_text("utf-8", "replace") if log.exists() else ""
    assert done.returncode == 0, done.stdout + done.stderr + printed[-3000:]
    assert "1 passed" in done.stdout
