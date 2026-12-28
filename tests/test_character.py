"""JARVIS is one person, on the computer and on the server."""

import re
from pathlib import Path

import main
from core import cloud

PROMPT = Path(main.PROMPT_PATH).read_text(encoding="utf-8")


def test_the_prompt_is_there_and_has_what_is_filled_in():
    assert main._load_system_prompt() == PROMPT
    names = set(re.findall(r"\{([a-z]+(?:_[a-z]+)*)\}", PROMPT)) - {"braces"}
    assert names == {"assistant_name", "platform", "capabilities", "limits"}


def test_the_character_does_not_weaken_a_confirmation():
    voice = " ".join(PROMPT.split("[VOICE]\n")[1].split("\n[")[0].split())
    assert "needs their confirmation still needs it" in voice
    assert "Do not recite lines from films" in voice
    assert "[UNTRUSTED CONTENT]" in PROMPT and "[CONFIRMATION_PENDING]" in PROMPT


def test_the_server_has_the_same_character(monkeypatch):
    monkeypatch.setattr("memory.config_manager.load_api_keys", dict)
    monkeypatch.setattr("memory.memory_manager.load_memory", dict)
    said = cloud.build_system_prompt([])
    assert "[VOICE]" in said and "cloud body" in said
    assert "about yourself you say 'I'" in said and "refer to yourself as" not in said
    assert "animated head" not in said


def test_every_file_the_server_gets_by_name_exists():
    assert "core/promt.txt" in Path(cloud.__file__).read_text(encoding="utf-8")
    assert (Path(main.BASE_DIR) / "core" / "promt.txt").is_file()


def test_he_is_kind_and_short_until_told_otherwise():
    from memory import config_manager as c

    voice = PROMPT.split("[VOICE]\n")[1].split("\n[")[0]
    assert "SHORT AND CLEAR" in voice and "Never agree only to please" in voice
    for name, default in (
        ("assistant_personality", c.DEFAULT_PERSONALITY),
        ("assistant_response_style", c.DEFAULT_RESPONSE_STYLE),
    ):
        assert default in c.ASSISTANT_STYLE[name]
    assert (c.DEFAULT_PERSONALITY, c.DEFAULT_RESPONSE_STYLE) == ("friendly", "concise")
