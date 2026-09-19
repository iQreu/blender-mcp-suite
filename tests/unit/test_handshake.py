"""Protocol handshake behavior of BlenderConnection against fake addons."""

import json
import logging
import socket
import struct
import threading

import pytest

from blender_mcp_suite.connection import (
    PROTOCOL_VERSION,
    BlenderConnection,
    BlenderConnectionError,
    encode_frame,
)

_HEADER = struct.Struct(">I")


class HandshakeFakeAddon:
    """Fake addon server whose ping result is configurable.

    Records every request it receives (across all connections) so tests can
    assert how many handshake pings the client actually sent.
    """

    def __init__(self, ping_result):
        self.ping_result = ping_result
        self.requests = []
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._loop, daemon=True).start()

    def _respond(self, request):
        if request["command"] == "ping":
            return {"id": request["id"], "status": "ok", "result": self.ping_result}
        return {
            "id": request["id"],
            "status": "ok",
            "result": {"echo": request["command"]},
        }

    def _loop(self):
        while True:
            try:
                client, _ = self.sock.accept()
            except OSError:
                return
            with client:
                try:
                    while True:
                        header = client.recv(4)
                        if len(header) < 4:
                            break
                        (length,) = _HEADER.unpack(header)
                        request = json.loads(client.recv(length).decode())
                        self.requests.append(request)
                        client.sendall(encode_frame(self._respond(request)))
                except OSError:
                    pass

    def close(self):
        self.sock.close()


def test_matching_protocol_passes_silently(caplog):
    addon = HandshakeFakeAddon(
        {"protocol_version": PROTOCOL_VERSION, "addon_version": "0.1.0"}
    )
    conn = BlenderConnection(port=addon.port)
    with caplog.at_level(logging.WARNING, logger="blender_mcp_suite.connection"):
        assert conn.send_command("scene_info") == {"echo": "scene_info"}
    assert caplog.records == []
    conn.close()
    addon.close()


def test_missing_protocol_version_warns_but_works(caplog):
    # Old addon: ping result has no protocol_version at all.
    addon = HandshakeFakeAddon({"blender_version": "4.5.3", "addon_version": "0.0.9"})
    conn = BlenderConnection(port=addon.port)
    with caplog.at_level(logging.WARNING, logger="blender_mcp_suite.connection"):
        assert conn.send_command("scene_info") == {"echo": "scene_info"}
    assert any(
        "older than this server" in record.message for record in caplog.records
    )
    conn.close()
    addon.close()


def test_protocol_mismatch_raises_actionable_error():
    addon = HandshakeFakeAddon({"protocol_version": 1, "addon_version": "0.0.5"})
    conn = BlenderConnection(port=addon.port)
    with pytest.raises(BlenderConnectionError) as excinfo:
        conn.send_command("scene_info")
    message = str(excinfo.value)
    assert f"protocol {PROTOCOL_VERSION}" in message  # server side
    assert "protocol 1" in message  # addon side
    assert "0.0.5" in message  # addon version named
    assert "build_addon.py" in message and "install_addon.py" in message
    addon.close()


def test_handshake_runs_once_per_connection():
    addon = HandshakeFakeAddon(
        {"protocol_version": PROTOCOL_VERSION, "addon_version": "0.1.0"}
    )
    conn = BlenderConnection(port=addon.port)
    assert conn.send_command("a") == {"echo": "a"}
    assert conn.send_command("b") == {"echo": "b"}
    pings = [r for r in addon.requests if r["command"] == "ping"]
    assert len(pings) == 1  # a single handshake ping for both commands
    assert [r["command"] for r in addon.requests] == ["ping", "a", "b"]
    conn.close()
    addon.close()


def test_handshake_reruns_after_reconnect():
    addon = HandshakeFakeAddon(
        {"protocol_version": PROTOCOL_VERSION, "addon_version": "0.1.0"}
    )
    conn = BlenderConnection(port=addon.port)
    assert conn.send_command("a") == {"echo": "a"}
    conn.close()  # drop the connection; next command reconnects
    assert conn.send_command("b") == {"echo": "b"}
    pings = [r for r in addon.requests if r["command"] == "ping"]
    assert len(pings) == 2  # one handshake per connection
    conn.close()
    addon.close()
