"""A video is fetched in pieces ahead of the player, whatever the address does."""

import contextlib
import threading
import time
from types import SimpleNamespace

import pytest
import requests

from core import streamed

DATA = bytes(range(256)) * 4 * 1024 * 5 + b"end"  # five pieces and a bit
GOOD = f"https://rr1.googlevideo.com/videoplayback?clen={len(DATA)}&n="


@pytest.fixture
def net(monkeypatch):
    """The store of the videos: which address is refused, and what was asked."""
    store = SimpleNamespace(refused=set(), slow=set(), asked=[])

    @contextlib.contextmanager
    def get(url, headers, timeout, stream):
        store.asked.append((url, headers["Range"]))
        start, end = map(int, headers["Range"][6:].split("-"))
        if url in store.refused:
            yield SimpleNamespace(status_code=403)
        else:
            whole = DATA[start : end + 1]
            slow = headers["Range"] in store.slow

            def parts(size):
                store.slow.discard(headers["Range"])
                for at in range(0, len(whole), size):
                    time.sleep(0.05 if slow else 0)
                    yield whole[at : at + size]

            yield SimpleNamespace(status_code=206, iter_content=parts)

    store.open = lambda url: streamed.Streamed(url, len(DATA), get)
    monkeypatch.setattr(streamed, "_renewals", {})
    return store


def test_it_is_read_whole_and_from_anywhere(net):
    stream = net.open(GOOD)
    whole, at = b"", 0
    while part := stream.read(at, 300_000):
        whole, at = whole + part, at + len(part)
    assert whole == DATA
    assert stream.read(len(DATA) - 3, 100) == b"end"
    assert stream.read(len(DATA), 10) == b""
    stream.close()


def test_a_refused_address_is_replaced_and_it_goes_on(net):
    net.refused.add(GOOD)
    asked = []
    streamed.renew_with(GOOD, lambda: asked.append(1) or GOOD + "2")
    stream = net.open(GOOD)
    assert stream.read(0, 5) == DATA[:5]
    assert len(asked) == 1 and not stream.error
    stream.close()


def test_a_connection_that_only_trickles_is_given_up(net, monkeypatch):
    monkeypatch.setattr(streamed, "SLOW", 0.06)
    first = f"bytes=0-{streamed.PIECE - 1}"
    net.slow.add(first)
    stream = net.open(GOOD)
    assert stream.read(0, 5) == DATA[:5]
    assert [asked for _, asked in net.asked].count(first) == 2
    stream.close()


def test_after_a_jump_the_old_place_is_not_fetched_on(net, monkeypatch):
    monkeypatch.setattr(streamed, "AHEAD", 2)
    net.slow.add(f"bytes=0-{streamed.PIECE - 1}")
    stream = net.open(GOOD)
    time.sleep(0.1)
    assert stream.read(len(DATA) - 3, 5) == b"end"
    time.sleep(0.2)
    assert 0 not in stream._pieces and not stream.error
    assert stream.read(0, 5) == DATA[:5]
    stream.close()


def test_a_new_address_of_something_else_is_not_taken(net, monkeypatch):
    monkeypatch.setattr(streamed, "TRIES", 4)
    net.refused.add(GOOD)
    streamed.renew_with(GOOD, lambda: "https://rr1.googlevideo.com/x?clen=7")
    stream = net.open(GOOD)
    assert stream.read(0, 5) == b"" and stream.error == "HTTP 403"
    stream.close()


def test_closing_lets_a_waiting_player_go(net, monkeypatch):
    monkeypatch.setattr(streamed.Streamed, "_fetch", lambda self, _: b"")
    stream = net.open(GOOD)
    done = threading.Event()
    threading.Thread(target=lambda: (stream.read(0, 5), done.set())).start()
    time.sleep(0.05)
    assert not done.is_set() and not stream.ready()
    stream.close()
    assert done.wait(2)


@pytest.mark.parametrize(
    "other",
    [
        "http://rr1.googlevideo.com/x?clen=5",
        "https://googlevideo.com.evil.test/x?clen=5",
        "https://rr1.googlevideo.com/x?clen=-5",
        "https://rr1.googlevideo.com/x",
        "C:/film.mp4",
    ],
)
def test_other_sources_are_played_as_they_are(other):
    here = streamed.Here()
    assert here.give(other) == other
    assert here._server is None


def test_the_player_gets_it_here_and_nobody_else_can_guess_where(net, monkeypatch):
    opened = net.open(GOOD)
    monkeypatch.setattr(streamed, "Streamed", lambda *_: opened)
    here = streamed.Here()
    try:
        address = here.give(GOOD)
        assert address.startswith("http://127.0.0.1:") and len(address) > 50
        assert requests.get(address, timeout=5).content == DATA
        part = requests.get(address, headers={"Range": "bytes=7-9"}, timeout=5)
        assert (part.status_code, part.content) == (206, DATA[7:10])
        assert part.headers["Content-Range"] == f"bytes 7-9/{len(DATA)}"
        rest = {"Range": f"bytes={len(DATA) - 3}-"}
        assert requests.get(address, headers=rest, timeout=5).content == b"end"
        past = {"Range": f"bytes={len(DATA)}-"}
        assert requests.get(address, headers=past, timeout=5).status_code == 416
        root = address.rsplit("/", 1)[0]
        assert requests.get(root + "/other", timeout=5).status_code == 404
    finally:
        here.close()
    with pytest.raises(requests.ConnectionError):
        requests.get(address, timeout=5)


def test_an_address_that_gives_only_the_start_is_seen_before_it_is_played(monkeypatch):
    refused_from = len(DATA) // 3

    def get(_url, headers, timeout):
        start = int(headers["Range"][6:].split("-")[0])
        code = 403 if start > refused_from else 206
        return contextlib.nullcontext(SimpleNamespace(status_code=code))

    monkeypatch.setattr(requests, "get", get)
    assert not streamed.opens(GOOD)
    refused_from = len(DATA)
    assert streamed.opens(GOOD)
    assert streamed.opens("C:/film.mp4")


def test_a_bad_address_is_replaced_before_the_video_is_shown(monkeypatch):
    import yt_dlp

    from actions import video_player

    def info(number):
        address = f"{GOOD}{number}"
        video = {"format_id": "136", "vcodec": "avc1", "acodec": "none", "ext": "mp4"}
        audio = {"format_id": "140", "vcodec": "none", "acodec": "mp4a", "ext": "m4a"}
        formats = [
            one | {"url": address + one["format_id"], "protocol": "https"}
            for one in (video, audio)
        ]
        return {"title": "T", "webpage_url": "https://youtu.be/x", "formats": formats}

    asked = []

    class Finder:
        def __init__(self, _):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def extract_info(self, *_, **__):
            asked.append(1)
            return info(len(asked))

    monkeypatch.setattr(yt_dlp, "YoutubeDL", Finder)
    monkeypatch.setattr(streamed, "opens", lambda url: url != f"{GOOD}1136")
    monkeypatch.setattr(streamed, "_renewals", {})
    video, audio, title, error = video_player._resolve_youtube("https://youtu.be/x")
    assert (video, audio) == (f"{GOOD}2136", f"{GOOD}1140")
    assert (title, error) == ("T", "") and set(streamed._renewals) == {video, audio}
