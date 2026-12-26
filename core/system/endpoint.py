"""A private local endpoint: a named pipe on Windows, a Unix socket elsewhere.

Only the account that runs JARVIS can open it, never another computer, and
there is no network port. Whoever creates the endpoint must be the first to use
the name, so a program that took it earlier is noticed and not talked to.

Frames are a 4-byte little-endian length followed by that many bytes.
"""

from __future__ import annotations

import os
import struct
import sys
import threading
from typing import Protocol

MAX_FRAME = 4 * 1024 * 1024
_LENGTH = struct.Struct("<I")


class Closed(ConnectionError):
    """The other side is gone, or this side was closed."""


class FrameTooLarge(ValueError):
    """A frame longer than MAX_FRAME. The connection cannot be used further."""


class Stream(Protocol):
    def read(self, size: int) -> bytes:
        """Up to `size` bytes; raises Closed at the end."""

    def write(self, data: bytes) -> None: ...
    def close(self) -> None: ...


class Listener(Protocol):
    def accept(self) -> Stream:
        """Wait for the next client; raises Closed after close()."""

    def close(self) -> None: ...


def read_frame(stream: Stream) -> bytes:
    (size,) = _LENGTH.unpack(_exactly(stream, _LENGTH.size))
    if size > MAX_FRAME:
        raise FrameTooLarge(f"{size} bytes")
    return _exactly(stream, size)


def write_frame(stream: Stream, body: bytes) -> None:
    if len(body) > MAX_FRAME:
        raise FrameTooLarge(f"{len(body)} bytes")
    stream.write(_LENGTH.pack(len(body)) + body)


def _exactly(stream: Stream, size: int) -> bytes:
    parts = []
    while size:
        part = stream.read(size)
        parts.append(part)
        size -= len(part)
    return b"".join(parts)


if sys.platform == "win32":
    import _winapi
    import ctypes
    from ctypes import wintypes

    _FIRST_INSTANCE = 0x00080000
    _REJECT_REMOTE = 0x00000008
    _GONE = {109, 232, 233, 995, 6}  # broken, closing, not connected, aborted
    _BUFFER = 64 * 1024

    class _SecurityAttributes(ctypes.Structure):
        _fields_ = [
            ("nLength", wintypes.DWORD),
            ("lpSecurityDescriptor", wintypes.LPVOID),
            ("bInheritHandle", wintypes.BOOL),
        ]

    def _own_sid() -> str:
        advapi = ctypes.WinDLL("advapi32", use_last_error=True)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        token = wintypes.HANDLE()
        advapi.OpenProcessToken.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.HANDLE),
        ]
        if not advapi.OpenProcessToken(
            kernel.GetCurrentProcess(), 0x0008, ctypes.byref(token)
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            data = ctypes.create_string_buffer(256)
            used = wintypes.DWORD()
            # 1 = TokenUser: a structure that starts with a pointer to the SID.
            if not advapi.GetTokenInformation(
                token, 1, data, len(data), ctypes.byref(used)
            ):
                raise ctypes.WinError(ctypes.get_last_error())
            sid = ctypes.cast(data, ctypes.POINTER(ctypes.c_void_p))[0]
            text = wintypes.LPWSTR()
            if not advapi.ConvertSidToStringSidW(
                ctypes.c_void_p(sid), ctypes.byref(text)
            ):
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                return str(text.value)
            finally:
                kernel.LocalFree(ctypes.cast(text, ctypes.c_void_p))
        finally:
            _winapi.CloseHandle(token.value)

    class _PrivateAccess:
        """Security attributes that let in this account and nobody else.

        The default of a named pipe lets everyone read. Made once per listener
        and kept, because the pipe refers to it."""

        def __init__(self) -> None:
            advapi = ctypes.WinDLL("advapi32", use_last_error=True)
            self._descriptor = ctypes.c_void_p()
            if not advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW(
                ctypes.c_wchar_p(f"D:P(A;;GA;;;{_own_sid()})"),
                1,
                ctypes.byref(self._descriptor),
                None,
            ):
                raise ctypes.WinError(ctypes.get_last_error())
            self._attributes = _SecurityAttributes(
                ctypes.sizeof(_SecurityAttributes), self._descriptor, False
            )
            self.pointer = ctypes.addressof(self._attributes)

    def _finish(operation) -> int:
        """Bytes moved by an overlapped operation, once it is done."""
        try:
            moved, error = operation.GetOverlappedResult(True)
        except OSError as exc:
            if exc.winerror in _GONE:
                raise Closed from exc
            raise
        if error:
            raise Closed
        return moved

    class _Pipe:
        # Overlapped, because a pipe opened otherwise cannot be written to
        # while another thread waits for something to read.
        def __init__(self, handle: int) -> None:
            self._handle: int | None = handle
            self._lock = threading.Lock()
            self._running: set = set()

        def _start(self, begin):
            with self._lock:
                if self._handle is None:
                    raise Closed
                try:
                    operation, _error = begin(self._handle)
                except OSError as exc:
                    if exc.winerror in _GONE:
                        raise Closed from exc
                    raise
                self._running.add(operation)
                return operation

        def _wait(self, operation) -> int:
            try:
                return _finish(operation)
            finally:
                with self._lock:
                    self._running.discard(operation)

        def read(self, size: int) -> bytes:
            operation = self._start(
                lambda h: _winapi.ReadFile(h, min(size, _BUFFER), overlapped=True)
            )
            moved = self._wait(operation)
            if not moved:
                raise Closed
            return bytes(operation.getbuffer()[:moved])

        def write(self, data: bytes) -> None:
            while data:
                part = data[:_BUFFER]
                moved = self._wait(
                    self._start(lambda h, p=part: _winapi.WriteFile(h, p, True))
                )
                data = data[moved:]

        def close(self) -> None:
            with self._lock:
                handle, self._handle = self._handle, None
                if handle is None:
                    return
                for operation in self._running:
                    operation.cancel()
            _winapi.CloseHandle(handle)

    class _PipeListener:
        def __init__(self, name: str) -> None:
            self._address = f"\\\\.\\pipe\\{name}"
            self._access = _PrivateAccess()
            self._lock = threading.Lock()
            self._closed = False
            self._waiting: _Pipe | None = self._instance(first=True)

        def _instance(self, *, first: bool = False) -> _Pipe:
            mode = _winapi.PIPE_ACCESS_DUPLEX | _winapi.FILE_FLAG_OVERLAPPED
            handle = _winapi.CreateNamedPipe(
                self._address,
                mode | (_FIRST_INSTANCE if first else 0),
                _REJECT_REMOTE,  # and byte mode, blocking: both are 0
                _winapi.PIPE_UNLIMITED_INSTANCES,
                _BUFFER,
                _BUFFER,
                0,
                self._access.pointer,
            )
            return _Pipe(handle)

        def accept(self) -> Stream:
            with self._lock:
                if self._closed:
                    raise Closed
                pipe = self._waiting or self._instance()
                self._waiting = pipe

            def connect(handle):
                return _winapi.ConnectNamedPipe(handle, overlapped=True), 0

            try:
                pipe._wait(pipe._start(connect))
            except Closed:
                with self._lock:
                    if self._closed:
                        raise
                    self._waiting = None
                pipe.close()
                return self.accept()
            with self._lock:
                if self._closed:
                    pipe.close()
                    raise Closed
                # The next instance exists before this client is served, so the
                # name never becomes free for another program.
                self._waiting = self._instance()
            return pipe

        def close(self) -> None:
            with self._lock:
                self._closed = True
                waiting, self._waiting = self._waiting, None
            if waiting is not None:
                waiting.close()

    def listen(name: str) -> Listener:
        return _PipeListener(name)

    def connect(name: str) -> Stream:
        """Used by tests and tools; the interface has its own client."""
        address = f"\\\\.\\pipe\\{name}"
        while True:
            try:
                handle = _winapi.CreateFile(
                    address,
                    _winapi.GENERIC_READ | _winapi.GENERIC_WRITE,
                    0,
                    0,
                    _winapi.OPEN_EXISTING,
                    _winapi.FILE_FLAG_OVERLAPPED,
                    0,
                )
                return _Pipe(handle)
            except OSError as exc:
                if exc.winerror != _winapi.ERROR_PIPE_BUSY:
                    raise
            # The next instance is not ready yet; raises when it takes too long.
            _winapi.WaitNamedPipe(address, 2000)

else:
    import socket
    import tempfile
    from pathlib import Path

    def _path(name: str) -> Path:
        """In a folder only this account can enter: some systems ignore the
        rights of the socket file itself. The path must stay short."""
        base = Path(os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir())
        folder = base / f"jarvis-{os.getuid()}"
        folder.mkdir(mode=0o700, exist_ok=True)
        found = folder.lstat()
        if found.st_uid != os.getuid() or found.st_mode & 0o077 or folder.is_symlink():
            raise PermissionError(f"{folder} is not private")
        return folder / f"{name[:40]}.sock"

    class _Socket:
        def __init__(self, sock: socket.socket) -> None:
            self._sock = sock

        def read(self, size: int) -> bytes:
            try:
                data = self._sock.recv(size)
            except OSError as exc:
                raise Closed from exc
            if not data:
                raise Closed
            return data

        def write(self, data: bytes) -> None:
            try:
                self._sock.sendall(data)
            except OSError as exc:
                raise Closed from exc

        def close(self) -> None:
            try:
                self._sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self._sock.close()

    class _SocketListener:
        def __init__(self, name: str) -> None:
            self._file = _path(name)
            self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            # Names are random, so one that exists was made by someone else.
            self._sock.bind(str(self._file))
            os.chmod(self._file, 0o600)
            self._sock.listen(16)  # who may stay is decided in core/ipc
            self._closed = threading.Event()

        def accept(self) -> Stream:
            try:
                sock, _ = self._sock.accept()
            except OSError as exc:
                raise Closed from exc
            if self._closed.is_set():
                sock.close()
                raise Closed
            return _Socket(sock)

        def close(self) -> None:
            if self._closed.is_set():
                return
            self._closed.set()
            # Closing alone does not wake accept() everywhere; a visitor does.
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as visitor:
                    visitor.connect(str(self._file))
            except OSError:
                pass
            self._sock.close()
            self._file.unlink(missing_ok=True)

    def listen(name: str) -> Listener:
        return _SocketListener(name)

    def connect(name: str) -> Stream:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            sock.connect(str(_path(name)))
        except OSError:
            sock.close()
            raise
        return _Socket(sock)
