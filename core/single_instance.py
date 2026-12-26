"""Asking the running JARVIS window to come to the front.

core.instance_lock decides which process owns the profile. The owner listens on
a per-user local socket; a second launch sends it one request and exits.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtNetwork import QLocalServer, QLocalSocket

from core.instance_lock import InstanceLock

_SHOW_REQUEST = b"SHOW\n"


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
        self._lock = InstanceLock(app_id, profile_root)
        self.server_name = self._lock.name
        self.is_primary = self._lock.owned
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.server.newConnection.connect(self._accept_connections)
        if not self.is_primary or self.server.listen(self.server_name):
            return
        if sys.platform != "win32":
            # A socket file can be left behind by a killed process. Probe before
            # removing it: an older version does not take the lock, and its
            # endpoint must not be unlinked while it runs.
            if self._primary_is_reachable(timeout_ms=500):
                self.is_primary = False
                self._lock.release()
                return
            QLocalServer.removeServer(self.server_name)
            if self.server.listen(self.server_name):
                return
        # Still the only instance; it just cannot be asked to restore.
        print(
            "[SingleInstance] Restore endpoint unavailable: "
            f"{self.server.errorString()}"
        )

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
        self._lock.release()
