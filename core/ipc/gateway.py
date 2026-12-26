"""Serves one interface over the private endpoint.

An interface proves itself with a secret, receives the whole state, then events
in order. When it comes back after a crash it simply starts again; the newest
one that knows the secret is served. One that stops reading is disconnected
rather than fed a conversation with holes in it.
"""

from __future__ import annotations

import hmac
import json
import threading
from collections import deque
from typing import Protocol

from pydantic import ValidationError

from core.ipc import messages as m
from core.system import endpoint as transport

HANDSHAKE_SECONDS = 5.0
MAX_WAITING_EVENTS = 5000
_MAX_VISITORS = 4  # connections that have not proved themselves yet

_COMMANDS = {command.type: command for command in m.COMMANDS}
_EVENTS = frozenset(event.type for event in m.EVENTS)


class CommandError(Exception):
    def __init__(self, code: m.ErrorCode, message: str) -> None:
        super().__init__(message)
        self.code: m.ErrorCode = code


class Handler(Protocol):
    def snapshot(self) -> m.Snapshot: ...
    def greeting(self) -> list[m.Message]:
        """What follows the snapshot on every new connection."""

    def command(self, message: m.Message) -> None:
        """Do it, or raise CommandError. Called in the order of arrival."""

    def interface_left(self) -> None:
        """The interface went away, or a newer one took its place."""


def _pack(kind, *, type: str = "", id: int = 0, seq: int = 0, payload=None) -> bytes:
    body = {"kind": kind, "type": type, "id": id, "seq": seq, "payload": payload or {}}
    return json.dumps(body, ensure_ascii=False).encode("utf-8")


class _Client:
    """One accepted interface and the frames waiting for it."""

    def __init__(self, stream: transport.Stream) -> None:
        self.stream = stream
        self._frames: deque[bytes] = deque()
        self._level: bytes | None = None
        self._wake = threading.Condition()
        self._closed = False

    def put(self, frame: bytes) -> None:
        with self._wake:
            if self._closed:
                return
            if len(self._frames) < MAX_WAITING_EVENTS:
                self._frames.append(frame)
                self._wake.notify()
                return
        self.abort()

    def put_level(self, frame: bytes) -> None:
        with self._wake:
            self._level = frame
            self._wake.notify()

    def abort(self) -> None:
        with self._wake:
            self._closed = True
            self._frames.clear()
            self._level = None
            self._wake.notify()
        self.stream.close()

    def finish(self, timeout: float = 2.0) -> None:
        """Close once everything waiting was sent, or after the time."""
        with self._wake:
            self._closed = True
            self._wake.notify()
        self._writer.join(timeout)
        self.stream.close()

    def start(self) -> None:
        self._writer = threading.Thread(
            target=self._write, daemon=True, name="ipc-writer"
        )
        self._writer.start()

    def _write(self) -> None:
        try:
            while True:
                with self._wake:
                    while not (self._frames or self._level or self._closed):
                        self._wake.wait()
                    if self._frames:
                        frame = self._frames.popleft()
                    elif self._level is not None:
                        frame, self._level = self._level, None
                    else:
                        break
                transport.write_frame(self.stream, frame)
        except (transport.Closed, transport.FrameTooLarge, OSError):
            pass
        finally:
            self.abort()


class Gateway:
    def __init__(self, endpoint: str, secret: str, handler: Handler) -> None:
        if len(secret) < 32:
            raise ValueError("The secret is too short.")
        self._secret = secret.encode("utf-8")
        self._handler = handler
        self._listener = transport.listen(endpoint)
        # Held while the state changes and its event is queued, so a snapshot
        # and the events after it never overlap or leave a gap.
        self.lock = threading.RLock()
        self._client: _Client | None = None
        self._seq = 0
        # Shown to the next interface: a failure must not pass unseen because
        # nobody was connected. The conversation itself is in the snapshot.
        self._missed: deque[m.Message] = deque(maxlen=50)
        self._visitors = threading.BoundedSemaphore(_MAX_VISITORS)

    def start(self) -> None:
        threading.Thread(target=self._accept, daemon=True, name="ipc-accept").start()

    def close(self) -> None:
        self._listener.close()
        with self.lock:
            client, self._client = self._client, None
        if client is not None:
            client.finish()

    def emit(self, event: m.Message) -> bool:
        """Send to the interface. False when none is connected. Any thread."""
        if event.type not in _EVENTS:
            raise ValueError(f"{event.type} is not an event")
        with self.lock:
            if self._client is None:
                if isinstance(event, (m.Notice, m.Content, m.Refused, m.SetupNeeded)):
                    self._missed.append(event)
                return False
            if isinstance(event, m.Level):
                # Outside the numbering, because older ones are replaced.
                self._client.put_level(
                    _pack("event", type=event.type, payload=event.model_dump())
                )
            else:
                self._put(self._client, event)
            return True

    def _put(self, client: _Client, event: m.Message) -> None:
        self._seq += 1
        client.put(
            _pack("event", type=event.type, seq=self._seq, payload=event.model_dump())
        )

    def _accept(self) -> None:
        while True:
            try:
                stream = self._listener.accept()
            except transport.Closed:
                return
            if not self._visitors.acquire(blocking=False):
                stream.close()
                continue
            threading.Thread(
                target=self._serve, args=(stream,), daemon=True, name="ipc-client"
            ).start()

    def _serve(self, stream: transport.Stream) -> None:
        # Someone who connects and says nothing must not stay.
        deadline = threading.Timer(HANDSHAKE_SECONDS, stream.close)
        deadline.daemon = True
        deadline.start()
        client = None
        try:
            try:
                accepted = self._greet(stream)
            finally:
                deadline.cancel()
                self._visitors.release()
            if not accepted:
                return
            client = _Client(stream)
            client.start()
            with self.lock:
                previous, self._client = self._client, client
                self._put(client, self._handler.snapshot())
                for event in self._handler.greeting():
                    self._put(client, event)
                while self._missed:
                    self._put(client, self._missed.popleft())
            if previous is not None:
                previous.abort()
                self._handler.interface_left()
            while True:
                client.put(self._answer(transport.read_frame(stream)))
        except (transport.Closed, transport.FrameTooLarge, OSError):
            pass
        finally:
            with self.lock:
                left = client is not None and self._client is client
                if left:
                    self._client = None
            if left:
                self._handler.interface_left()
            if client is not None:
                client.abort()
            stream.close()

    def _greet(self, stream: transport.Stream) -> bool:
        def refuse(code: m.ErrorCode, message: str) -> bool:
            payload = m.Problem(code=code, message=message).model_dump()
            transport.write_frame(stream, _pack("error", id=1, payload=payload))
            return False

        try:
            envelope = m.Envelope.model_validate_json(transport.read_frame(stream))
            hello = m.Hello.model_validate(envelope.payload)
        except ValidationError:
            return refuse("bad_message", "The first message must be a hello.")
        if envelope.kind != "command" or envelope.type != m.Hello.type:
            return refuse("bad_message", "The first message must be a hello.")
        if not hmac.compare_digest(hello.secret.encode("utf-8"), self._secret):
            return refuse("bad_message", "The secret is wrong.")
        if hello.major != m.MAJOR:
            return refuse(
                "bad_message",
                f"The interface speaks version {hello.major}, the core "
                f"{m.MAJOR}. Update both to the same JARVIS version.",
            )
        transport.write_frame(
            stream,
            _pack(
                "ok",
                type=m.Hello.type,
                id=envelope.id,
                payload={"major": m.MAJOR, "minor": m.MINOR},
            ),
        )
        return True

    def _answer(self, frame: bytes) -> bytes:
        number, name = 0, ""

        def failed(code: m.ErrorCode, message: str) -> bytes:
            payload = m.Problem(code=code, message=message).model_dump()
            return _pack("error", type=name, id=number, payload=payload)

        try:
            envelope = m.Envelope.model_validate_json(frame)
            number, name = envelope.id, envelope.type
            if envelope.kind != "command":
                return failed("bad_message", "Only commands are accepted.")
            command = _COMMANDS.get(name)
            if command is None:
                return failed("unknown_command", "There is no such command.")
            message = command.model_validate(envelope.payload)
        except ValidationError:
            # Without the details: they would repeat what was sent.
            return failed("bad_message", "The message does not have the right form.")
        try:
            self._handler.command(message)
        except CommandError as exc:
            return failed(exc.code, str(exc))
        except Exception as exc:
            print(f"[IPC] {name} failed: {type(exc).__name__}: {exc}")
            return failed("failed", "The core could not do this. See the log.")
        return _pack("ok", type=name, id=number)
