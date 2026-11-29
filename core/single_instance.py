"""Single-instance IPC for the JARVIS desktop application.

The primary process owns a per-user local socket for its entire lifetime.
Secondary launches request that the primary window be restored and then exit.
No PID files or stale-lock cleanup are needed: the OS releases the socket when
the owning process terminates.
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
        # Keep socket identifiers short and avoid user-controlled path chars.
        self.server_name = f"jarvis-{digest}"
        self.server = QLocalServer(self)
        self.server.newConnection.connect(self._accept_connections)
        self.is_primary = self.server.listen(self.server_name)
        if not self.is_primary:
            # A stale endpoint can remain after an abnormal termination.
            QLocalServer.removeServer(self.server_name)
            self.is_primary = self.server.listen(self.server_name)

    def notify_primary(self, timeout_ms: int = 1200) -> bool:
        socket = QLocalSocket()
        socket.connectToServer(self.server_name)
        if not socket.waitForConnected(timeout_ms):
            socket.abort()
            return False
        socket.write(b"SHOW\n")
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
