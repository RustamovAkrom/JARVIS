"""What the face of JARVIS shows: the work he does, and how words sound.

Both are read from what is there anyway, the name of the tool and the words that
were said, so a face costs no request and no time. It is a hint for the eye and
nothing more: no decision may be taken from it.
"""

from __future__ import annotations

import re
from typing import Literal

# The interface draws one movement for each, see desktop/crates/app/src/orb.rs.
Doing = Literal[
    "nothing", "searching", "reading", "writing", "remembering", "watching", "working"
]
Mood = Literal[
    "happy",
    "laughing",
    "loving",
    "sad",
    "surprised",
    "curious",
    "greeting",
    "nod",
    "shake",
]

_DOING: dict[Doing, tuple[str, ...]] = {
    "searching": (
        "web_search",
        "weather_report",
        "flight_finder",
        "shop_assistant",
        "browser_control",
        "youtube_control",
        "network_radar",
        "planet_watch",
    ),
    "reading": (
        "file_processor",
        "document_review",
        "notification_reader",
        "gmail_control",
        "video_summarizer",
        "github_sentinel",
        "disk_map",
    ),
    "writing": (
        "file_controller",
        "workspace_files",
        "send_message",
        "code_helper",
        "dev_agent",
        "excel_writer",
        "obsidian_vault",
        "shopping_list",
        "draw_on_screen",
        "explain_visually",
        "chat_takeover",
        "build_guide",
    ),
    "remembering": (
        "save_memory",
        "recall_conversation",
        "reminder",
        "routines",
        "calendar_control",
        "event_countdown",
        "spaced_repetition",
    ),
    "watching": (
        "screen_processor",
        "screen_process",
        "screen_agent",
        "computer_control",
        "window_control",
        "gesture_control",
        "system_monitor",
        "background_monitor",
    ),
}
_OF_TOOL = {name: doing for doing, names in _DOING.items() for name in names}


def doing_of(tool: str) -> Doing:
    return _OF_TOOL.get(tool, "working")


def _words(*stems: str) -> re.Pattern[str]:
    return re.compile(r"(?<!\w)(?:" + "|".join(stems) + ")")


# Beginnings of words, for all three languages change the ends of them. A stem
# that is a word of its own in another sense is closed with \b.
_LAUGH = re.compile(
    r"[😂🤣😆😹]|(?<!\w)(?:(?:ha){2,}|(?:ха){2,}|lol\b|kulgili|hazil|шутк|шучу|joke|funny)"
)
_LOVE = re.compile("[❤💙💜💚🧡💛💖😍🥰😘🤗]")
_SAD_SIGN = re.compile("[😢😭😞😔🙁☹😟]")
_HAPPY_SIGN = re.compile("[😀😃😄😁😊🙂🎉🥳👍✨😎]")
_WOW_SIGN = re.compile("[😮😲😱🤯]")

_THANKS = _words(
    r"thank", r"spasibo", r"спасиб", r"благодар", r"rahmat", r"raxmat", r"tashakkur"
)
_PRAISE = _words(
    r"good job",
    r"well done",
    r"молодец",
    r"умниц",
    r"barakalla",
    r"yashavor",
    r"ofarin",
    r"zo'rsan",
    r"yaxshi ko'raman",
    r"love you",
    r"люблю тебя",
)
_HELLO = _words(
    r"hello\b",
    r"hi\b",
    r"hey\b",
    r"good (?:morning|evening|afternoon)",
    r"привет",
    r"здравствуй",
    r"добр(?:ый день|ое утро|ый вечер)",
    r"salom",
    r"assalom",
    r"xayrli (?:tong|kun|kech)",
)
_SORRY = _words(
    r"sorry\b",
    r"unfortunately",
    r"i (?:can't|cannot|couldn't)",
    r"к сожалению",
    r"извини",
    r"простите",
    r"не (?:смог|удалось|получилось)",
    r"afsus",
    r"uzr\b",
    r"kechir",
    r"bajara olmad",
    r"iloji bo'lmad",
)
_TROUBLE = _words(
    r"i'm (?:sad|tired|upset)",
    r"мне (?:груст|плохо|тяжело)",
    r"я устал",
    r"charchadim",
    r"xafaman",
    r"yomon kayfiyat",
    r"stupid\b",
    r"useless\b",
    r"тупой\b",
    r"ahmoq",
)
_WOW = _words(r"wow\b", r"incredible", r"ого\b", r"вот это да", r"voy\b", r"nahotki")
_GLAD = _words(
    r"great\b",
    r"done\b",
    r"excellent",
    r"awesome",
    r"congratulat",
    r"отлично",
    r"готово",
    r"прекрасно",
    r"поздравля",
    r"ajoyib",
    r"a'lo\b",
    r"zo'r\b",
    r"tayyor\b",
    r"tabrikl",
)


def _plain(text: str) -> str:
    # The beginning gives the tone, and a long answer is not searched in whole.
    return re.sub("[ʻʼ‘’`´]", "'", text[:600]).casefold().strip()


def mood_of_request(text: str) -> Mood | None:
    """How he takes what the person said."""
    said = _plain(text)
    if _TROUBLE.search(said) or _SAD_SIGN.search(said):
        return "sad"
    if _THANKS.search(said) or _PRAISE.search(said) or _LOVE.search(said):
        return "loving"
    if _LAUGH.search(said):
        return "laughing"
    if _HELLO.match(said) or _HELLO.match(re.sub(r"^[^\s,]+[\s,]+", "", said)):
        return "greeting"
    if _WOW.search(said) or _WOW_SIGN.search(said):
        return "surprised"
    return "curious" if said.endswith("?") else None


def mood_of_answer(text: str) -> Mood | None:
    """How he says what the model answered."""
    said = _plain(text)
    if _SORRY.search(said) or _SAD_SIGN.search(said):
        return "sad"
    if _LAUGH.search(said):
        return "laughing"
    if _LOVE.search(said):
        return "loving"
    if _WOW.search(said) or _WOW_SIGN.search(said):
        return "surprised"
    if _GLAD.search(said) or _HAPPY_SIGN.search(said):
        return "happy"
    if _HELLO.match(said):
        return "greeting"
    return "curious" if text.rstrip().endswith("?") else None


_TOOL_LINE = re.compile(r"\[TOOL ([A-Z ]+)\] (\S+)(?: · (\d+(?:\.\d+)?)s)?")
_LONG = 1.0  # seconds; a nod after every small step would be a tic


def of_tool_line(line: str) -> tuple[Doing, Mood | None] | None:
    """From the lines that the core writes when a tool begins and ends."""
    found = _TOOL_LINE.match(line)
    if found is None:
        return None
    what, tool, seconds = found.groups()
    if what == "START":
        return doing_of(tool), None
    if what in ("FAILED", "BLOCKED"):
        return "nothing", "shake"
    if what in ("COMPLETE", "STARTED") and float(seconds or 0) >= _LONG:
        return "nothing", "nod"
    return "nothing", None
