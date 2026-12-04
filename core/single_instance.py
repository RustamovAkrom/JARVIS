"""Single-instance IPC for the JARVIS desktop application.

The primary process owns a per-user local socket for its entire lifetime.
Secondary launches request that the primary window be restored and then exit.
A failed listen is not proof of a stale socket: probe the endpoint before
removing it, otherwise a secondary launch can unlink the live primary endpoint.
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtNetwork import QLocalServer, QLocalSocket


class SingleInstance(QObject):
    show_requested = pyqtSignal()

    def __init__(self, app_id: str = "jarvis-desktop") -> None:
        super().__init__()
        identity = f"{app_id}:{Path(sys.executable).resolve()}:{Path.cwd().resolve()}"
        digest = hashlib.sha256(identity.casefold().encode("utf-8")).hexdigest()[:24]
        self.server_name = f"jarvis-{digest}"
        self.server = QLocalServer(self)
        self.server.newConnection.connect(self._accept_connections)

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
        socket.write(b"SHOW\\n")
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
