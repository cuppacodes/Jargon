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


def test_restarted_daemon_can_reuse_the_port_at_once(server):
    srv, _ = server
    port = srv.server_address[1]
    ipc.send(port, "toggle")  # leaves a closed connection lingering on the port
    srv.shutdown()
    srv.server_close()
    ipc.Server(port, lambda c: "").server_close()


def test_second_daemon_is_refused_while_the_first_runs(server):
    srv, _ = server
    with pytest.raises(OSError):
        ipc.Server(srv.server_address[1], lambda c: "")
