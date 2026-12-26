"""
JARVIS plugin — saves a video, or only its sound (media_downloader.py).

Downloads high-quality video (MP4) from YouTube, Instagram Reels, TikTok, Twitter/X,
Facebook, Reddit, and other supported video sites into the user's Videos folder,
or the sound of it as MP3 into the Music folder.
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
    _MUSIC_DIR = Path(_user_folder("Music") or (Path.home() / "Music"))
except Exception:
    _VIDEOS_DIR = Path.home() / "Videos"
    _MUSIC_DIR = Path.home() / "Music"


PLUGIN = {
    "name": "media_downloader",
    "description": (
        "Downloads video (MP4) from YouTube, Instagram Reels, TikTok, Twitter/X, Facebook, "
        "Reddit, and other video sites into the Videos folder, or with only='audio' just its "
        "sound (MP3) into the Music folder. If the user doesn't specify a link, it takes the URL "
        "copied to the clipboard. Use for: 'download this video', 'save this reel', 'download "
        "this song', 'convert this video to mp3', 'get the sound of this link'."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "url": {
                "type": "STRING",
                "description": "Link, or the name of the video or song. Of the video that is playing: its link or title. If omitted, the link in the clipboard.",
            },
            "quality": {
                "type": "STRING",
                "enum": ["best", "1080p", "720p", "480p"],
                "description": "Desired video resolution/quality. Default is 'best'.",
            },
            "only": {
                "type": "STRING",
                "enum": ["video", "audio"],
                "description": "'audio' for a song or for the sound alone. Default is 'video'.",
            },
            "bitrate": {
                "type": "STRING",
                "enum": ["192", "256", "320"],
                "description": "For audio, in kbps. Default is 320.",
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


def _sound_task(url: str, bitrate: str, out_dir: Path, player=None) -> None:
    def say(text: str) -> None:
        if player and hasattr(player, "request_say"):
            player.request_say(text)

    try:
        import yt_dlp
    except ImportError:
        say("yt-dlp is not installed. Please run pip install yt-dlp.")
        return
    options = {
        "format": "bestaudio/best",
        "outtmpl": str(out_dir / "%(title).100s.%(ext)s"),
        "noplaylist": True,  # only this one, not the list it is in
        "noprogress": True,
        "quiet": True,
        "no_warnings": True,
    }
    to_mp3 = {
        "key": "FFmpegExtractAudio",
        "preferredcodec": "mp3",
        "preferredquality": bitrate,
    }
    # Without FFmpeg there is no MP3, but the sound as it came is still of use.
    for more in ({"postprocessors": [to_mp3]}, {}):
        try:
            with yt_dlp.YoutubeDL(options | more) as ydl:
                info = found(ydl.extract_info(url, download=True))
                path = saved_as(info, ydl)
            title = info.get("title", "Audio")
            say(f"Audio saved: {title}. It is in your Music folder. {path}")
            return
        except Exception as e:
            problem = str(e)
    if player and hasattr(player, "write_log"):
        player.write_log(f"ERR: media_downloader: {problem[:200]}")
    say(f"The sound could not be downloaded: {problem[:100]}")


def run(parameters: dict[str, Any], player=None) -> str:
    url = wanted(parameters.get("url") or "")
    quality = (parameters.get("quality") or "best").strip().lower()

    if not url:
        return (
            "status=ask question=which video or song (a link or its name; "
            "for the one that is playing, pass its title)"
        )

    if str(parameters.get("only") or "").strip().lower() == "audio":
        bitrate = str(parameters.get("bitrate") or "320").strip()
        bitrate = bitrate if bitrate in ("192", "256", "320") else "320"
        _MUSIC_DIR.mkdir(parents=True, exist_ok=True)
        threading.Thread(
            target=_sound_task, args=(url, bitrate, _MUSIC_DIR, player), daemon=True
        ).start()
        return f"status=started Fetching the sound of {url.removeprefix('ytsearch1:')} to your Music folder. I will tell you when it's ready."

    _VIDEOS_DIR.mkdir(parents=True, exist_ok=True)
    # Launch download in background thread so JARVIS UI stays responsive
    t = threading.Thread(
        target=_download_task, args=(url, quality, _VIDEOS_DIR, player), daemon=True
    )
    t.start()

    return f"status=started Fetching {url.removeprefix('ytsearch1:')} in {quality} quality to your Videos folder. I will notify you when it's done."
