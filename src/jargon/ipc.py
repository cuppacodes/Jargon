"""Tiny line-based protocol between `jargon toggle` and the daemon, over localhost TCP."""

from __future__ import annotations

import contextlib
import socket
import socketserver
from collections.abc import Callable

from jargon.config import IS_WINDOWS

HOST = "127.0.0.1"

Handler = Callable[[str], str]


class Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    # Let a restarted daemon reuse the port while old connections expire. A port with a live
    # daemon still refuses a second one, except on Windows, where this option would allow it.
    allow_reuse_address = not IS_WINDOWS

    def __init__(self, port: int, handle: Handler) -> None:
        self.handle_command = handle
        super().__init__((HOST, port), _RequestHandler)


class _RequestHandler(socketserver.StreamRequestHandler):
    server: Server

    def handle(self) -> None:
        command = self.rfile.readline(64).decode(errors="replace").strip()
        reply = self.server.handle_command(command)
        with contextlib.suppress(OSError):  # e.g. a shortcut that doesn't wait for replies
            self.wfile.write(reply.encode() + b"\n")


def send(port: int, command: str, timeout: float = 2.0) -> str:
    """Send one command to the daemon. Raises OSError if it is not running."""
    with socket.create_connection((HOST, port), timeout=timeout) as conn:
        conn.sendall(command.encode() + b"\n")
        return conn.makefile().readline().strip()
