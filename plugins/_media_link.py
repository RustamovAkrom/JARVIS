"""What audio_ripper and media_downloader are to fetch: a link or a name."""

from __future__ import annotations

import re

from core import recent_files


def copied() -> str:
    """The link in the clipboard, or "". Any other text there is not read on."""
    try:
        import pyperclip

        text = str(pyperclip.paste() or "").strip()
    except Exception:
        return ""
    return text if is_link(text) else ""


def is_link(text: str) -> bool:
    return bool(re.fullmatch(r"https?://\S+", text))


def wanted(text: str) -> str:
    """For yt-dlp. People say the name of a song, not its address: such a name
    failed as "not a valid URL" after JARVIS had said that it was on its way."""
    text = str(text or "").strip()
    if not text:
        return copied()
    if is_link(text):
        return text
    if re.fullmatch(r"(www\.)?[\w-]+(\.[\w-]+)+/\S+", text):
        return f"https://{text}"
    return f"ytsearch1:{text}"


def found(info: dict | None) -> dict:
    """The one video of an answer; a search answers with a list."""
    entries = (info or {}).get("entries")
    if entries is None:
        return info or {}
    first = next((one for one in entries if one), None)
    if first is None:
        raise ValueError("nothing was found under this name")
    return first


def saved_as(info: dict, downloader) -> str:
    """Note the file for later ("send it to ..."); what to tell the model."""
    done = info.get("requested_downloads") or [{}]
    path = done[0].get("filepath") or downloader.prepare_filename(info)
    path = recent_files.note(path)
    if not path:
        return ""
    return f"(Its full path, for other tools and not to be read out: {path})"
