"""The model that suits a computer, and Ollama, here imitated."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from core import local_models
from core.local_models import Machine, advise


@pytest.mark.parametrize(
    ("machine", "tag", "pace"),
    [
        (Machine(4, 2), "qwen3.5:0.8b", "slow"),
        (Machine(7.8, 4), "qwen3.5:2b", "slow"),
        (Machine(15.3, 8), "qwen3.5:4b", "slow"),
        (Machine(15.3, 8, "RTX 3050 Ti", 4), "qwen3.5:4b", "medium"),
        (Machine(16, 8, "RTX 4060", 8), "qwen3.5:4b", "fast"),
        (Machine(32, 8, "RTX 3060", 12), "qwen3.5:9b", "fast"),
        (Machine(64, 16, "RTX 4090", 24), "qwen3.5:35b", "fast"),
        (Machine(8, 8, "Apple", 4, True), "qwen3.5:2b", "slow"),
        (Machine(16, 8, "Apple", 8, True), "qwen3.5:4b", "fast"),
    ],
)
def test_the_model_suits_the_computer(machine, tag, pace):
    advice = advise(machine)
    assert (advice.model.tag, advice.pace) == (tag, pace)


@pytest.fixture
def ollama(monkeypatch):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            self.send([{"models": [{"name": one} for one in server.have]}])

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            server.asked.append((self.path, body))
            if self.path == "/api/pull":
                if server.broken:
                    return self.send([{"error": "file does not exist"}])
                server.have.append(body["model"])
                steps = [{"digest": "a", "total": 100, "completed": n} for n in (5, 60)]
                return self.send([{"status": "pulling manifest"}, *steps])
            server.have.append(body["model"])
            self.send([{"status": "success"}])

        def send(self, lines):
            data = "\n".join(json.dumps(one) for one in lines).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.have, server.asked, server.broken = [], [], False
    monkeypatch.setattr(local_models, "HOME", f"http://127.0.0.1:{server.server_port}")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def test_a_model_is_fetched_and_given_room(ollama):
    seen = []
    name = local_models.fetch("qwen3.5:4b", seen.append)
    assert name == "jarvis-qwen3.5:4b" and seen == [5, 60]
    assert ollama.asked[-1] == (
        "/api/create",
        {"model": name, "from": "qwen3.5:4b", "parameters": {"num_ctx": 16384}},
    )
    local_models.fetch("qwen3.5:4b")
    assert [path for path, _ in ollama.asked].count("/api/pull") == 1


def test_a_failed_download_is_an_error(ollama):
    ollama.broken = True
    with pytest.raises(RuntimeError, match="does not exist"):
        local_models.fetch("qwen3.5:4b")


def test_nothing_answers(monkeypatch):
    monkeypatch.setattr(local_models, "HOME", "http://127.0.0.1:9")
    assert local_models.installed() is None
