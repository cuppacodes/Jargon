import threading

import pytest

from jargon import ipc


@pytest.fixture
def server():
    received = []

    def handle(command):
        received.append(command)
        return "idle"

    srv = ipc.Server(0, handle)  # port 0: pick a free port
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv, received
    srv.shutdown()
    srv.server_close()


def test_round_trip(server):
    srv, received = server
    port = srv.server_address[1]
    assert ipc.send(port, "toggle") == "idle"
    assert received == ["toggle"]


def test_send_fails_when_no_daemon():
    srv = ipc.Server(0, lambda c: "")
    port = srv.server_address[1]
    srv.server_close()
    with pytest.raises(OSError):
        ipc.send(port, "toggle", timeout=0.5)
