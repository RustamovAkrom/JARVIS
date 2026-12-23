"""Single-instance IPC for the JARVIS desktop application.

The primary process owns a per-user local socket for its entire lifetime.
Secondary launches request that the primary window be restored and then exit.
A failed listen is not proof of a stale socket: probe the endpoint before
removing it, otherwise a secondary launch can unlink the live primary endpoint.

A successful listen is not proof of ownership either. Windows lets two servers
listen on the same named pipe at once, so there a named mutex, which the kernel
grants to exactly one process and releases if that process dies, decides who is
primary. The pipe only carries the restore request.
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtNetwork import QLocalServer, QLocalSocket

from core.runtime_paths import PATHS

_ERROR_ALREADY_EXISTS = 183
_SHOW_REQUEST = b"SHOW\n"


def _claim_mutex(name: str) -> tuple[bool, int | None]:
    """(is this process the owner, handle to keep open). Windows only."""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    handle = kernel32.CreateMutexW(None, False, f"Local\\{name}")
    error = ctypes.get_last_error()
    if not handle:
        # Access denied means somebody else already holds the name.
        return False, None
    if error == _ERROR_ALREADY_EXISTS:
        _release_mutex(handle)
        return False, None
    return True, handle


def _release_mutex(handle: int) -> None:
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle(handle)


def _allow_primary_to_take_focus() -> None:
    """Let the running window come to the front.

    Windows refuses focus changes from background processes. The process the
    user has just launched holds that right and can pass it on.
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.user32.AllowSetForegroundWindow(-1)  # ASFW_ANY
    except (AttributeError, OSError):
        pass


class SingleInstance(QObject):
    show_requested = pyqtSignal()

    def __init__(
        self, app_id: str = "jarvis-desktop", profile_root: Path | None = None
    ) -> None:
        super().__init__()
        # The profile is what two copies would fight over. The interpreter and
        # the working directory are not: python.exe, pythonw.exe and a shortcut
        # with another start folder all open the same settings and chats.
        root = Path(profile_root or PATHS.user_data_root).resolve()
        identity = f"{app_id}:{root}"
        digest = hashlib.sha256(identity.casefold().encode("utf-8")).hexdigest()[:24]
        self.server_name = f"jarvis-{digest}"
        self._mutex: int | None = None
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.server.newConnection.connect(self._accept_connections)

        if sys.platform == "win32":
            self.is_primary, self._mutex = _claim_mutex(self.server_name)
            if self.is_primary and not self.server.listen(self.server_name):
                # Still the only instance; it just cannot be asked to restore.
                print(
                    "[SingleInstance] Restore endpoint unavailable: "
                    f"{self.server.errorString()}"
                )
            return

        self.is_primary = self.server.listen(self.server_name)
        if self.is_primary:
            return

        # Another process may already own this endpoint. Never remove it until
        # a client probe confirms that no server is listening there.
        if self._primary_is_reachable(timeout_ms=500):
            return

        # The endpoint is stale (for example, after a forced process kill).
        QLocalServer.removeServer(self.server_name)
        self.is_primary = self.server.listen(self.server_name)

        # Close the race where another process claims the endpoint between
        # the probe/removal and our second listen attempt.
        if not self.is_primary and self._primary_is_reachable(timeout_ms=500):
            return

    def _primary_is_reachable(self, timeout_ms: int) -> bool:
        probe = QLocalSocket()
        probe.connectToServer(self.server_name)
        connected = probe.waitForConnected(timeout_ms)
        probe.abort()
        return connected

    def notify_primary(self, timeout_ms: int = 1200) -> bool:
        socket = QLocalSocket()
        socket.connectToServer(self.server_name)
        if not socket.waitForConnected(timeout_ms):
            socket.abort()
            return False
        _allow_primary_to_take_focus()
        socket.write(_SHOW_REQUEST)
        if not socket.waitForBytesWritten(timeout_ms):
            socket.abort()
            return False
        socket.disconnectFromServer()
        return True

    def _accept_connections(self) -> None:
        while self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            if socket is None:
                continue
            socket.readyRead.connect(lambda s=socket: self._read_request(s))
            socket.disconnected.connect(socket.deleteLater)
            if socket.bytesAvailable():
                self._read_request(socket)

    def _read_request(self, socket: QLocalSocket) -> None:
        payload = bytes(socket.readAll()).decode("utf-8", errors="ignore")
        if payload.strip() == "SHOW":
            self.show_requested.emit()
        socket.disconnectFromServer()

    def close(self) -> None:
        self.server.close()
        if self.is_primary:
            QLocalServer.removeServer(self.server_name)
        if self._mutex is not None:
            handle, self._mutex = self._mutex, None
            _release_mutex(handle)
