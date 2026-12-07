import os
import subprocess
import sys
from pathlib import Path


def test_main_import_defers_optional_screen_capture_module(tmp_path):
    root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["JARVIS_PROFILE_DIR"] = str(tmp_path / "profile")
    script = (
        "import sys; import main; "
        "assert 'actions.screen_processor' not in sys.modules"
    )

    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 0, result.stdout + result.stderr
