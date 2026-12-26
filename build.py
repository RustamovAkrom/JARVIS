"""Makes the pages from src/: python build.py"""

import html
import json
import sys
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT / "src"))
from more import MORE  # noqa: E402
from texts import LANGUAGES, TEXTS  # noqa: E402

HOME = "https://rustamovakrom.github.io/JARVIS/"
REPO = "https://github.com/RustamovAkrom/JARVIS"
NAMES = {"en": "English", "ru": "Русский", "uz": "Oʻzbekcha"}
ASKS = ("theme", "computer", "engine", "screen", "remind", "language")
PLUGINS = (
    "Live Panels, Weather Dashboard, Disk Map, Planet Watch, God's Eye View, Network Radar, Holo Desk, "
    "Gmail Control, Google Calendar, Telegram Remote, WhatsApp Call, Notification Reader, GitHub Sentinel, "
    "Screen Agent, Code Helper, Project Builder, Excel Writer, Document Review, Obsidian Vault, "
    "Pomodoro, Spaced Repetition, Shopping List, Water Reminder, Posture Guard, Push-up Counter, Gesture Control, "
    "Video Summarizer, Media Downloader, YouTube Controller, Flight Finder, Shop Assistant, Smart Light, Printer Control"
).split(", ")
PATHS = {"en": "", "ru": "ru/", "uz": "uz/"}
# Who comes for the first time gets the language of the browser.
FIRST = (
    "try{const w={ru:'ru/',uz:'uz/'}[localStorage.lang||navigator.language.slice(0,2)];"
    "if(w&&!location.hash)location.replace(w)}catch{}"
)


def page(at: int) -> str:
    language = LANGUAGES[at]
    t = {key: html.escape(value[at]) for key, value in {**TEXTS, **MORE}.items()}
    up = "../" if PATHS[language] else ""
    many = lambda form, items: "".join(form(i) for i in items)  # noqa: E731
    words = {
        k: v[at]
        for k, v in {**TEXTS, **MORE}.items()
        if k.startswith(("say_", "pc_", "st1", "st2", "st3", "st4", "ask_"))
        or k in "gb copy go_on off_p ask_p on_p yes asks no copied listening thinking speaking sleeping nav_try nav_can nav_safe nav_models nav_faq get_h".split()
    }
    t |= {
        "lang": language,
        "up": up,
        "home": HOME,
        "path": PATHS[language],
        "repo": REPO,
        "first": FIRST if language == "en" else "",
        "alternates": many(
            lambda l: f'<link rel="alternate" hreflang="{l}" href="{HOME}{PATHS[l]}">', LANGUAGES
        )
        + f'<link rel="alternate" hreflang="x-default" href="{HOME}">',
        "langs": many(
            lambda l: f'<a href="{up}{PATHS[l] or "./"}" hreflang="{l}" lang="{l}" data-lang="{l}" title="{NAMES[l]}"'
            + (' aria-current="true"' if l == language else "")
            + f">{l.upper()}</a>",
            LANGUAGES,
        ),
        "asks_buttons": many(lambda a: f'<button data-ask="{a}">{t["ask_" + a]}</button>', ASKS),
        "can": many(
            lambda i: f'<article><h3>{t[f"c{i}_h"]}</h3><p>{t[f"c{i}_p"]}</p><q>{t[f"c{i}_q"]}</q></article>',
            range(1, 6),
        ),
        "plugins": many(lambda p: f"<span>{html.escape(p)}</span> ", PLUGINS),
        "rights": many(
            lambda i: f'<li><span>{t[f"r{i}"]}</span><b data-right="{i}" class="{"yes" if i < 4 else "asks"}">{t["yes" if i < 4 else "asks"]}</b></li>',
            range(1, 6),
        ),
        "models": many(
            lambda i: f'<article><p class="note">{t[f"m{i}_n"]}</p><h3>{t[f"m{i}"]}</h3><p>{t[f"m{i}_p"]}</p></article>',
            range(1, 4),
        ),
        "steps": many(lambda i: f'<li><h3>{t[f"g{i}_h"]}</h3><p>{t[f"g{i}_p"]}</p></li>', range(1, 4)),
        "faq": many(
            lambda i: f'<details{" open" if i == 1 else ""}><summary>{t[f"q{i}"]}</summary><p>{t[f"a{i}"]}</p></details>',
            range(1, 6),
        ),
        "words": json.dumps(words, ensure_ascii=False).replace("<", "\\u003c"),
    }
    text = (ROOT / "src/page.html").read_text("utf-8")
    for key, value in t.items():
        text = text.replace("{{" + key + "}}", value)
    assert "{{" not in text, text[text.index("{{") :][:40]
    return text


for at, language in enumerate(LANGUAGES):
    target = ROOT / PATHS[language] / "index.html"
    target.parent.mkdir(exist_ok=True)
    target.write_text(page(at), "utf-8", newline="\n")
lost = " / ".join(MORE["lost"])
(ROOT / "404.html").write_text(
    f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>JARVIS</title>'
    f'<link rel="stylesheet" href="/JARVIS/assets/site.css"><main class="lost"><img src="/JARVIS/assets/drop.webp" alt="" width="240"><p>{lost}</p><a class="go" href="/JARVIS/">JARVIS</a></main>\n',
    "utf-8",
    newline="\n",
)
