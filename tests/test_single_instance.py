"""Only one JARVIS per profile, and a second launch restores the first."""

import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest

pytest.importorskip("PyQt6.QtNetwork")

from PyQt6.QtCore import QCoreApplication

from core.single_instance import SingleInstance

ROOT = Path(__file__).resolve().parent.parent
_CHILD = """
import sys
from pathlib import Path
from PyQt6.QtCore import QCoreApplication
from core.single_instance import SingleInstance
app = QCoreApplication([])
instance = SingleInstance(sys.argv[1], Path(sys.argv[2]))
print("primary" if instance.is_primary else f"notified={instance.notify_primary()}")
instance.close()
"""


@pytest.fixture
def app():
    yield QCoreApplication.instance() or QCoreApplication([])


def _launch(app, app_id, profile, cwd):
    env = {**os.environ, "PYTHONPATH": str(ROOT), "JARVIS_PROFILE_DIR": str(profile)}
    process = subprocess.Popen(
        [sys.executable, "-c", _CHILD, app_id, str(profile)],
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        text=True,
    )
    deadline = time.monotonic() + 30
    while process.poll() is None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    for _ in range(30):
        app.processEvents()
        time.sleep(0.01)
    assert process.poll() == 0
    return process.stdout.read().strip()


def test_second_process_is_secondary_and_restores_the_first(app, tmp_path):
    app_id = f"jarvis-test-{uuid.uuid4().hex}"
    first = SingleInstance(app_id, tmp_path)
    restored = []
    first.show_requested.connect(lambda: restored.append(True))
    try:
        assert first.is_primary
        # A shortcut may start in another folder; it is still the same JARVIS.
        for cwd in (ROOT, tmp_path):
            restored.clear()
            assert _launch(app, app_id, tmp_path, cwd) == "notified=True"
            assert restored == [True]
    finally:
        first.close()


def test_ownership_is_released_and_profiles_are_independent(app, tmp_path):
    app_id = f"jarvis-test-{uuid.uuid4().hex}"
    first = SingleInstance(app_id, tmp_path / "a")
    other = SingleInstance(app_id, tmp_path / "b")
    assert first.is_primary and other.is_primary
    first.close()
    other.close()
    assert _launch(app, app_id, tmp_path / "a", ROOT) == "primary"


@pytest.mark.parametrize("maximized", [True, False])
def test_restore_keeps_a_maximized_window_maximized(maximized):
    from types import SimpleNamespace

    from PyQt6.QtCore import Qt

    from gui.app.main_window import MainWindow

    states = Qt.WindowState.WindowMinimized
    if maximized:
        states |= Qt.WindowState.WindowMaximized
    calls = []
    window = SimpleNamespace(
        windowState=lambda: states,
        setWindowState=lambda value: calls.append(value),
        show=lambda: None,
        raise_=lambda: None,
        activateWindow=lambda: None,
        _resume_background_ui=lambda: None,
    )
    MainWindow._restore_from_tray(window)
    assert not calls[0] & Qt.WindowState.WindowMinimized
    assert bool(calls[0] & Qt.WindowState.WindowMaximized) is maximized
