"""A memory file that cannot be read is never written over."""

import pytest

from memory import memory_manager as memory


@pytest.fixture
def file(tmp_path, monkeypatch):
    path = tmp_path / "long_term.json"
    monkeypatch.setattr(memory, "MEMORY_PATH", path)
    monkeypatch.setattr(memory, "_unread", False)
    monkeypatch.setattr(memory, "_trim_notifier", None)
    return path


@pytest.mark.parametrize("damage", [b'{"identity": {"na', b"\xff\xfe\x00", b"[1]"])
def test_a_damaged_file_is_kept_and_said(file, monkeypatch, damage):
    told = []
    monkeypatch.setattr(memory, "_trim_notifier", told.append)
    file.write_bytes(damage)
    memory.remember("colour", "blue", "preferences")
    [kept] = file.parent.glob("long_term.damaged-*.json")
    assert kept.read_bytes() == damage and kept.name in told[0]
    assert memory.load_memory()["preferences"]["colour"]["value"] == "blue"


def test_a_file_that_is_busy_is_left_alone(file, monkeypatch):
    memory.remember("sister", "Ali", "relationships")
    before = file.read_bytes()
    with monkeypatch.context() as busy:
        busy.setattr(type(file), "read_text", lambda *_a, **_k: _busy())
        with pytest.raises(OSError):
            memory.remember("colour", "blue", "preferences")
    assert file.read_bytes() == before
    memory.remember("colour", "blue", "preferences")
    assert memory.load_memory()["relationships"]["sister"]["value"] == "Ali"


def _busy():
    raise PermissionError("in use by another program")
