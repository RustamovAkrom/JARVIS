from unittest.mock import patch

from memory import memory_manager as memory


def test_memory_duplicate_and_expiration_helpers(tmp_path):
    data = {
        "identity": {},
        "preferences": {
            "theme": {"value": "dark", "updated": "2026-01-01"},
            "theme_copy": {"value": "dark", "updated": "2026-01-02"},
        },
        "projects": {
            "jarvis": {
                "value": "Python desktop assistant",
                "updated": "2026-01-03",
                "expires_on": "2000-01-01",
            },
            "malformed_expiration": {
                "value": "Keep this until its expiration is fixed",
                "expires_on": "not-a-date",
            },
            "future_expiration": {
                "value": "Keep this until 2099",
                "expires_on": "2099-01-01",
            },
        },
        "relationships": {},
        "wishes": {},
        "notes": {},
    }
    memory_path = tmp_path / "long_term.json"
    memory_path.write_text(memory.json.dumps(data), encoding="utf-8")

    with patch.object(memory, "MEMORY_PATH", memory_path):
        findings = memory.duplicate_entries()
        removed = memory.purge_expired()
        saved = memory.load_memory()

    assert any(finding["type"] == "duplicate" for finding in findings)
    assert removed == 1
    assert "jarvis" not in saved["projects"]
    assert "malformed_expiration" in saved["projects"]
    assert "future_expiration" in saved["projects"]
