from __future__ import annotations

from pathlib import Path


def test_frozen_build_collects_playwright_runtime_assets():
    root = Path(__file__).resolve().parents[1]
    spec = (root / "JARVIS.spec").read_text(encoding="utf-8")

    assert 'collect_all(\n    "playwright"' in spec
    assert "datas.extend(playwright_datas)" in spec
    assert "binaries = list(playwright_binaries)" in spec
    assert "playwright_hiddenimports" in spec
