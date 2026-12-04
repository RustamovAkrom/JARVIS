"""Startup readiness must respect the selected AI provider profile."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from gui.app.main_window import MainWindow


def _write_config(path: Path, *, key: str = "") -> None:
    path.write_text(
        json.dumps({"os_system": "windows", "gemini_api_key": key}),
        encoding="utf-8",
    )


def test_startup_allows_alternative_online_pipeline_without_gemini_key():
    with TemporaryDirectory() as directory:
        path = Path(directory) / "api_keys.json"
        _write_config(path)
        with (
            patch("gui.app.main_window.API_FILE", path),
            patch(
                "memory.config_manager.get_provider_environment", return_value="online"
            ),
            patch("memory.config_manager.get_provider_mode", return_value="pipeline"),
            patch(
                "memory.config_manager.get_pipeline",
                return_value={"llm": "openai_compatible"},
            ),
        ):
            assert MainWindow._check_config(None) is True


def test_startup_allows_offline_pipeline_without_gemini_key():
    with TemporaryDirectory() as directory:
        path = Path(directory) / "api_keys.json"
        _write_config(path)
        with (
            patch("gui.app.main_window.API_FILE", path),
            patch(
                "memory.config_manager.get_provider_environment", return_value="offline"
            ),
            patch("memory.config_manager.get_provider_mode", return_value="pipeline"),
            patch("memory.config_manager.get_pipeline", return_value={"llm": "ollama"}),
        ):
            assert MainWindow._check_config(None) is True


def test_startup_still_requires_gemini_key_when_gemini_is_selected():
    with TemporaryDirectory() as directory:
        path = Path(directory) / "api_keys.json"
        _write_config(path)
        with (
            patch("gui.app.main_window.API_FILE", path),
            patch(
                "memory.config_manager.get_provider_environment", return_value="online"
            ),
            patch("memory.config_manager.get_provider_mode", return_value="gemini"),
            patch("memory.config_manager.get_pipeline", return_value={}),
        ):
            assert MainWindow._check_config(None) is False


def test_startup_accepts_existing_gemini_key_without_pipeline():
    with TemporaryDirectory() as directory:
        path = Path(directory) / "api_keys.json"
        _write_config(path, key="AIza-valid-looking-key")
        with patch("gui.app.main_window.API_FILE", path):
            assert MainWindow._check_config(None) is True
