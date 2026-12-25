"""One question to a program of this user that listens on a Qt local socket."""

from __future__ import annotations

import os
import queue
import socket
import tempfile
import threading


def _talk(name: str, line: bytes, answers: queue.SimpleQueue) -> None:
    reply = b""
    try:
        if os.name == "nt":
            with open(rf"\\.\pipe\{name}", "r+b", buffering=0) as pipe:
                pipe.write(line)
                while not reply.endswith(b"\n") and (part := pipe.read(4096)):
                    reply += part
        else:
            # Where Qt puts a socket that has only a name.
            with socket.socket(socket.AF_UNIX) as there:
                there.connect(os.path.join(tempfile.gettempdir(), name))
                there.sendall(line)
                while not reply.endswith(b"\n") and (part := there.recv(4096)):
                    reply += part
    except OSError:
        pass  # nobody is there, or it left in the middle
    answers.put(reply)


def ask(name: str, question: str, seconds: float) -> str | None:
    """The line it answers, or None when nobody did in time."""
    answers: queue.SimpleQueue = queue.SimpleQueue()
    line = (question.strip() + "\n").encode("utf-8")
    threading.Thread(target=_talk, args=(name, line, answers), daemon=True).start()
    try:
        reply = answers.get(timeout=seconds)
    except queue.Empty:
        return None
    return reply.decode("utf-8", "replace").strip() or None
