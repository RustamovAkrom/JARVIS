"""A file from the network, read as it plays, fetched in pieces ahead of it.

YouTube slows one long connection down to about the speed of the video itself
(measured: 3.7 Mbit/s, in pieces 17.3), so at the start the picture ran out of
data again and again. Pieces are fetched side by side and kept in memory; what
lies far behind is forgotten. No Qt here, see gui.stage_video for that.
"""

from __future__ import annotations

import re
import secrets
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import requests

PIECE = 1024 * 1024
AHEAD = 16  # pieces: about a minute of a 720p video
KEPT = 32
WORKERS = 3
SLOW = 3.0  # seconds for a quarter of a piece, longer with every attempt
TRIES = 8  # with growing pauses, about ten seconds together
REFUSED = 2  # so many times: this address will not work again
LIVES = 5  # new addresses for one stream

# Address: how to get a new one for the same stream. YouTube refuses an address
# that is used too early, and now and then one that worked a minute ago.
_renewals: dict[str, Callable[[], str]] = {}


def renew_with(url: str, renew: Callable[[], str]) -> None:
    if len(_renewals) > 20:
        _renewals.clear()
    _renewals[url] = renew


class Streamed:
    def __init__(self, url: str, size: int, get=None):
        self.url, self.size = url, size
        self._get = get or requests.Session().get
        self._pieces: dict[int, bytes] = {}
        self._coming: set[int] = set()
        self._readers = 0  # that wait for a piece
        self._at = 0  # the piece that was read last
        self._last = (size - 1) // PIECE
        self._change = threading.Condition()
        self._closed = threading.Event()
        self.error = ""
        self._renew = _renewals.get(url)
        self._lives, self._renewing = LIVES, threading.Lock()
        for number in range(WORKERS):
            threading.Thread(
                target=self._work, name=f"video-pieces-{number}", daemon=True
            ).start()

    def _next(self) -> int | None:
        end = min(self._at + AHEAD, self._last + 1)
        for piece in range(self._at, end):
            if piece not in self._pieces and piece not in self._coming:
                return piece
        return None

    def _work(self) -> None:
        while True:
            with self._change:
                while (piece := self._next()) is None or self.error:
                    if self._closed.is_set():
                        return
                    self._change.wait()
                if self._closed.is_set():
                    return
                self._coming.add(piece)
            data = self._fetch(piece)
            with self._change:
                self._coming.discard(piece)
                if data:
                    self._pieces[piece] = data
                    self._forget()
                self._change.notify_all()

    def _fetch(self, piece: int) -> bytes:
        start = piece * PIECE
        end = min(start + PIECE, self.size) - 1
        why, refused = "", 0
        for attempt in range(TRIES):
            if self._closed.wait(0.4 * attempt):
                return b""
            url = self.url
            try:
                with self._get(
                    url,
                    headers={"Range": f"bytes={start}-{end}"},
                    timeout=5,
                    stream=True,
                ) as answer:
                    if answer.status_code == 206:
                        data = self._take(answer, piece, SLOW * (attempt + 1))
                        if data is None:  # not wanted any more
                            return b""
                        if len(data) == end - start + 1:
                            return data
                        why = "too slow"
                    else:
                        why = f"HTTP {answer.status_code}"
                        refused += 1
            except requests.RequestException as exc:
                why = type(exc).__name__
            if refused >= REFUSED:
                refused = 0
                self._new_address(url)
        with self._change:
            self.error = self.error or why
            self._change.notify_all()
        return b""

    def _take(self, answer, piece: int, patience: float) -> bytes | None:
        """What comes, unless it only trickles: another connection is faster.
        None when the player has jumped elsewhere meanwhile."""
        data, late = bytearray(), time.monotonic() + patience
        for part in answer.iter_content(64 * 1024):
            data += part
            if self._closed.is_set() or not self._at <= piece < self._at + AHEAD:
                return None
            if len(data) < PIECE // 4 and time.monotonic() > late:
                break
        return bytes(data)

    def _new_address(self, old: str) -> None:
        with self._renewing:
            # The other worker may have been here already.
            if self.url != old or not self._renew or self._lives <= 0:
                return
            self._lives -= 1
            try:
                new = self._renew()
            except Exception as exc:  # noqa: BLE001 - the old one is tried on
                print(f"[Video] no new address: {type(exc).__name__}")
                return
            if length_of(new) == self.size:
                print("[Video] the address stopped working, a new one is used")
                self.url = new

    def _forget(self) -> None:
        """The start stays: it holds the table of contents."""
        far = sorted(self._pieces, key=lambda one: -abs(one - self._at))
        for piece in far[: max(0, len(self._pieces) - KEPT)]:
            if piece:
                del self._pieces[piece]

    def read(self, position: int, most: int) -> bytes:
        """Waits for the data. Empty at the end, after `close` and on failure."""
        if not 0 <= position < self.size or most <= 0:
            return b""
        piece, offset = divmod(position, PIECE)
        with self._change:
            if piece != self._at:
                self._at = piece
                self._change.notify_all()
            self._readers += 1
            try:
                while piece not in self._pieces:
                    if self._closed.is_set() or self.error:
                        return b""
                    self._change.wait()
            finally:
                self._readers -= 1
            return self._pieces[piece][offset : offset + most]

    def ready(self) -> bool:
        """Nobody waits, and the next piece is here too."""
        with self._change:
            following = min(self._at + 1, self._last)
            return not self._readers and following in self._pieces

    def close(self) -> None:
        self._closed.set()
        with self._change:
            self._change.notify_all()


def length_of(url: str) -> int:
    """How long it is, when it is a stream of YouTube; 0 for everything else."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host.endswith(".googlevideo.com"):
        return 0
    length = parse_qs(parts.query).get("clen", [""])[0]
    return int(length) if length.isascii() and length.isdecimal() else 0


def opens(url: str) -> bool:
    """Whether YouTube gives all of it. About one address in three gives the
    start and refuses the rest, which shows at once when one asks."""
    size = length_of(url)
    if not size:
        return True
    for place in (size // 4, size // 2, size - 1024):
        start = max(0, place)
        span = {"Range": f"bytes={start}-{min(start + 1023, size - 1)}"}
        try:
            with requests.get(url, headers=span, timeout=5) as answer:
                if answer.status_code != 206:
                    return False
        except requests.RequestException:
            return True  # not refused; the fetching itself tries again
    return True


class _Answer(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 60  # a player that went away without a word

    def do_GET(self) -> None:
        stream = self.server.streams.get(self.path.strip("/"))
        if stream is None:
            return self.send_error(404)
        asked = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        start = int(asked[1]) if asked else 0
        end = stream.size
        if asked and asked[2]:
            end = min(int(asked[2]) + 1, stream.size)
        if start >= end:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{stream.size}")
            self.send_header("Content-Length", "0")
            return self.end_headers()
        self.send_response(206 if asked else 200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start))
        if asked:
            self.send_header("Content-Range", f"bytes {start}-{end - 1}/{stream.size}")
        self.end_headers()
        while start < end:
            data = stream.read(start, min(end - start, 64 * 1024))
            if not data:  # closed or failed: the player sees a broken connection
                self.close_connection = True
                return
            try:
                self.wfile.write(data)
            except OSError:  # it jumped elsewhere
                self.close_connection = True
                return
            start += len(data)

    def log_message(self, *_args) -> None:
        pass  # the address is a secret


class Here:
    """Streams under an address of this computer that nobody can guess."""

    def __init__(self) -> None:
        self._server: ThreadingHTTPServer | None = None
        self._lock = threading.Lock()

    def give(self, url: str) -> str:
        """The address to play; `url` itself when it needs no help."""
        if not (size := length_of(url)):
            return url
        with self._lock:
            if self._server is None:
                self._server = ThreadingHTTPServer(("127.0.0.1", 0), _Answer)
                self._server.daemon_threads = True
                self._server.streams = {}
                threading.Thread(
                    target=self._server.serve_forever, name="video-here", daemon=True
                ).start()
            name = secrets.token_urlsafe(24)
            self._server.streams[name] = Streamed(url, size)
            return f"http://127.0.0.1:{self._server.server_port}/{name}"

    def ready(self) -> bool:
        with self._lock:
            streams = list(self._server.streams.values()) if self._server else []
        return all(stream.ready() for stream in streams)

    def close(self) -> None:
        """Nothing plays: nothing is fetched and no port is open."""
        with self._lock:
            server, self._server = self._server, None
        if server is not None:
            for stream in server.streams.values():
                stream.close()
            server.shutdown()
            server.server_close()
