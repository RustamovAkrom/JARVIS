"""
JARVIS plugin — 1-Click Video & Reel Downloader (media_downloader.py).

Downloads high-quality video (MP4) from YouTube, Instagram Reels, TikTok, Twitter/X,
Facebook, Reddit, and other supported video sites into the user's Videos folder.
If no URL is given in the command, it automatically detects any video URL copied
to the Windows clipboard.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from plugins._media_link import found, saved_as, wanted

try:
    from core.user_dirs import folder as _user_folder

    _VIDEOS_DIR = Path(_user_folder("Videos") or (Path.home() / "Videos"))
except Exception:
    _VIDEOS_DIR = Path.home() / "Videos"

_VIDEOS_DIR.mkdir(parents=True, exist_ok=True)


PLUGIN = {
    "name": "media_downloader",
    "description": (
        "Downloads video (MP4) from YouTube, Instagram Reels, TikTok, Twitter/X, Facebook, "
        "Reddit, and other video sites directly into the Videos folder. If the user doesn't specify "
        "a link, it automatically downloads the URL currently copied to the clipboard. Use for: "
        "'download this video', 'download this reel', 'download video from link X', or 'save this reel'."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "url": {
                "type": "STRING",
                "description": "Video link, or the name of the video. Of the video that is playing: its link or title. If omitted, the link in the clipboard.",
            },
            "quality": {
                "type": "STRING",
                "enum": ["best", "1080p", "720p", "480p"],
                "description": "Desired video resolution/quality. Default is 'best'.",
            },
        },
        "required": [],
    },
}


def _download_task(url: str, quality: str, out_dir: Path, player=None) -> None:
    try:
        import yt_dlp
    except ImportError:
        if player and hasattr(player, "request_say"):
            player.request_say(
                "yt-dlp is not installed. Please run pip install yt-dlp."
            )
        return

    fmt = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best"
    if quality == "1080p":
        fmt = "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080]"
    elif quality == "720p":
        fmt = "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720]"
    elif quality == "480p":
        fmt = "bestvideo[height<=480][ext=mp4]+bestaudio[ext=m4a]/best[height<=480]"

    ydl_opts = {
        "format": fmt,
        "outtmpl": str(out_dir / "%(title).100s [%(id)s].%(ext)s"),
        "merge_output_format": "mp4",
        "noplaylist": True,  # only this one, not the list it is in
        "noprogress": True,
        "quiet": True,
        "no_warnings": True,
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = found(ydl.extract_info(url, download=True))
            title = info.get("title", "Video")
            path = saved_as(info, ydl)
            if player and hasattr(player, "request_say"):
                player.request_say(
                    f"Download complete: {title}. Saved to your Videos folder. {path}"
                )
            if player and hasattr(player, "write_log"):
                player.write_log(f"Media Downloader: Saved '{title}' to {out_dir}")
    except Exception as e:
        if player and hasattr(player, "write_log"):
            player.write_log(f"ERR: media_downloader: {str(e)[:200]}")
        if player and hasattr(player, "request_say"):
            player.request_say(f"Sorry, video download failed: {str(e)[:100]}")


def run(parameters: dict[str, Any], player=None) -> str:
    url = wanted(parameters.get("url") or "")
    quality = (parameters.get("quality") or "best").strip().lower()

    if not url:
        return (
            "status=ask question=which video or song (a link or its name; "
            "for the one that is playing, pass its title)"
        )

    # Launch download in background thread so JARVIS UI stays responsive
    t = threading.Thread(
        target=_download_task, args=(url, quality, _VIDEOS_DIR, player), daemon=True
    )
    t.start()

    return f"status=started Fetching {url.removeprefix('ytsearch1:')} in {quality} quality to your Videos folder. I will notify you when it's done."
