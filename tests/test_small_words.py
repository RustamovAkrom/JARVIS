"""Names and words that are part of longer ones must not be taken for them."""

import time

import pytest

from actions import reminder, send_message
from actions.computer_settings import _detect_action


@pytest.mark.parametrize(
    ("said", "goes_to"),
    [
        ("signal", "_send_signal"),
        ("Signal Desktop", "_send_signal"),
        ("ig", "_send_instagram"),
        ("Instagram DM", "_send_instagram"),
        ("tg", "_send_telegram"),
        ("Telegram", "_send_telegram"),
        ("whatsapp", "_send_whatsapp"),
        ("WhatsApp Web", "_send_whatsapp"),
        ("fb messenger", "_send_messenger"),
        ("unigram", "_send_unigram"),
    ],
)
def test_the_messenger_that_was_named(said, goes_to):
    assert send_message._resolve_platform(said).__name__ == goes_to


@pytest.mark.parametrize(
    "said", ["volume 30", "ses 30", "sesi 30 yap", "громкость 30", "lautstärke 30"]
)
def test_a_number_beside_the_volume(said):
    assert _detect_action(said) == {"action": "volume_set", "value": 30}


@pytest.mark.parametrize("said", ["show running processes 5", "soundcloud 5"])
def test_a_number_beside_something_else(said):
    assert _detect_action(said)["action"] != "volume_set"


def test_a_reminder_still_to_come_never_leaves_the_list():
    now = time.time()
    first = {"id": "far", "due": now + 9e6}
    over = [{"id": f"o{n}", "due": now - 1000 + n} for n in range(130)]
    coming = [{"id": f"c{n}", "due": now + 100} for n in range(130)]
    kept = [row["id"] for row in reminder._worth_keeping([first, *over, *coming])]
    assert kept[0] == "far" and len(kept) == 1 + 100 + 130
    assert "o0" not in kept and "o129" in kept
