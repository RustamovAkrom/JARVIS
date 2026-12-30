"""Transport and session rules of the phone dashboard, on a real listener."""

import asyncio
import json
import socket
import ssl
import threading
import time
from types import SimpleNamespace

import httpx
import pytest

from dashboard import server


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture
def profile(tmp_path, monkeypatch):
    paths = SimpleNamespace(
        config_dir=tmp_path, api_config_file=tmp_path / "api_keys.json"
    )
    monkeypatch.setattr(server, "PATHS", paths)
    monkeypatch.setattr(server, "UPLOADS_DIR", tmp_path)
    monkeypatch.setattr(server, "_local_ip", lambda: "127.0.0.1")
    monkeypatch.setattr(server, "report_network_access", lambda *_: True)
    monkeypatch.setattr(server, "PORT", _free_port())
    monkeypatch.setattr(server, "SECURE_PORT", _free_port())
    return tmp_path


@pytest.fixture
def loop():
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()
    yield loop
    loop.call_soon_threadsafe(loop.stop)
    thread.join(5)
    loop.close()


@pytest.fixture
def dashboard(profile, loop):
    dash = server.DashboardServer()
    yield dash
    dash.request_shutdown()
    if dash._start_future is not None:
        dash._start_future.result(10)
    if dash._redirect_task is not None:
        asyncio.run_coroutine_threadsafe(
            asyncio.wait([dash._redirect_task], timeout=5), loop
        ).result(10)


def _client(dash):
    return httpx.Client(base_url=dash.get_url(), verify=False, trust_env=False)


def _login(client, dash):
    reply = client.post("/login", json={"pin": dash.new_key()})
    assert reply.status_code == 200
    return {"Authorization": f"Bearer {reply.json()['token']}"}


def _listening(port: int) -> bool:
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def test_nothing_listens_until_remote_control_is_opened(dashboard, loop):
    assert not _listening(server.PORT) and not _listening(server.SECURE_PORT)
    assert dashboard.start(loop) == ""
    assert _listening(server.SECURE_PORT)
    first = dashboard._start_future
    assert dashboard.start(loop) == ""
    assert dashboard._start_future is first


def test_https_is_the_default_and_http_only_redirects(dashboard, loop):
    assert dashboard.start(loop) == ""
    assert dashboard.get_url() == f"https://127.0.0.1:{server.SECURE_PORT}"
    with _client(dashboard) as client:
        page = client.get("/login")
        assert page.status_code == 200
        assert page.headers["cache-control"] == "no-store"
        assert page.headers["referrer-policy"] == "no-referrer"
        assert client.get("/openapi.json").status_code == 404
    deadline = time.time() + 5
    while not _listening(server.PORT) and time.time() < deadline:
        time.sleep(0.05)
    plain = httpx.get(f"http://127.0.0.1:{server.PORT}/", trust_env=False)
    assert plain.status_code == 307
    assert plain.headers["location"].startswith("https://")


def test_missing_certificate_never_falls_back_to_plain_http(
    dashboard, loop, monkeypatch
):
    monkeypatch.setattr(server, "_ensure_certs", lambda: False)
    assert "certificate" in dashboard.start(loop)
    assert not _listening(server.PORT) and not _listening(server.SECURE_PORT)


def test_plain_http_needs_an_explicit_choice(profile):
    chosen = server.DashboardServer._plain_http_chosen
    settings = profile / "api_keys.json"
    assert chosen() is False
    for text, expected in (
        ("{broken", False),
        ("{}", False),
        (json.dumps({"dashboard_https": None}), False),
        (json.dumps({"dashboard_https": True}), False),
        (json.dumps({"dashboard_https": False}), True),
    ):
        settings.write_text(text, encoding="utf-8")
        assert chosen() is expected, text


def test_busy_port_is_reported_and_can_be_retried(dashboard, loop):
    with socket.socket() as other:
        other.bind(("127.0.0.1", server.SECURE_PORT))
        other.listen()
        assert "already in use" in dashboard.start(loop)
    # macOS gives a port back a moment after its socket is closed.
    until = time.monotonic() + 10
    while (problem := dashboard.start(loop)) and time.monotonic() < until:
        time.sleep(0.1)
    assert problem == ""


def test_certificate_is_replaced_when_the_address_changes(profile, monkeypatch):
    assert server._ensure_certs()
    first = server.certificate_fingerprint()
    assert server._ensure_certs()
    assert server.certificate_fingerprint() == first != ""
    monkeypatch.setattr(server, "_local_ip", lambda: "192.168.77.5")
    assert server._ensure_certs()
    assert server.certificate_fingerprint() != first


def test_pairing_link_works_once_and_guessing_it_is_limited(dashboard, loop):
    dashboard.start(loop)
    with _client(dashboard) as client:
        key = dashboard.new_key()
        assert "jarvis_token" in client.get("/auto-login", params={"key": key}).text
        assert client.get("/auto-login", params={"key": key}).status_code == 401
        for _ in range(server._LOGIN_MAX_TRIES):
            client.get("/auto-login", params={"key": "WRONGKEY"})
        live = dashboard.new_key()
        assert client.get("/auto-login", params={"key": live}).status_code == 429
        assert client.post("/login", json={"pin": live}).status_code == 429


def test_requests_without_a_token_are_refused(dashboard, loop):
    dashboard.start(loop)
    with _client(dashboard) as client:
        assert client.post("/api/command", json={"text": "hi"}).status_code == 401
        assert client.post("/api/wake").status_code == 401
        assert client.get("/api/files").status_code == 401
        assert client.post("/login", content=b"not json").status_code == 400
    assert dashboard._command_queue.empty()


def test_revoking_devices_closes_their_open_sockets(dashboard, loop):
    from websockets.exceptions import ConnectionClosed
    from websockets.sync.client import connect

    dashboard.start(loop)
    trust = ssl._create_unverified_context()
    with _client(dashboard) as client:
        owner, revoked = _login(client, dashboard), _login(client, dashboard)
        token = revoked["Authorization"].removeprefix("Bearer ")
        url = f"wss://127.0.0.1:{server.SECURE_PORT}/ws?token={token}"
        with connect(url, ssl=trust, proxy=None) as socket_:
            assert client.post("/api/revoke-devices", headers=owner).status_code == 200
            with pytest.raises(ConnectionClosed) as closed:
                for _ in range(20):
                    socket_.recv(timeout=5)
            assert closed.value.rcvd.code == 4001
        assert client.get("/api/files", headers=revoked).status_code == 401
        assert client.get("/api/files", headers=owner).status_code == 200


def test_open_socket_stops_accepting_commands_when_its_token_expires(dashboard, loop):
    from websockets.exceptions import ConnectionClosed
    from websockets.sync.client import connect

    dashboard.start(loop)
    trust = ssl._create_unverified_context()
    with _client(dashboard) as client:
        token = _login(client, dashboard)["Authorization"].removeprefix("Bearer ")
    # Use the interface actually selected by the dashboard on this platform.
    url = f"wss://{dashboard._ip}:{server.SECURE_PORT}/ws?token={token}"
    with connect(url, ssl=trust, proxy=None) as socket_:
        dashboard._tokens[token] -= server._TOKEN_TTL_SECONDS + 1
        socket_.send(json.dumps({"type": "command", "text": "open calculator"}))
        with pytest.raises(ConnectionClosed):
            for _ in range(20):
                socket_.recv(timeout=5)
    assert dashboard._command_queue.empty()


def test_firewall_script_is_literal_and_limited_to_the_dashboard():
    script = server._firewall_script(
        {8001: "JARVIS Dashboard Port 8001"},
        ["python'; Remove-Item C:\\ #"],
        "JARVIS Dashboard Python",
        ["C:\\Program Files\\py\\python.exe"],
        (8000, 8001),
    )
    assert "'name=python''; Remove-Item C:\\ #'" in script
    for line in script.splitlines():
        if " add rule " in line:
            assert "localport=" in line and "profile=private,domain" in line
