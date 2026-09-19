"""BlenderConnection behavior against an in-process fake addon server."""

import json
import socket
import struct
import threading

import pytest

from blender_mcp_suite.connection import (
    PROTOCOL_VERSION,
    BlenderCommandError,
    BlenderConnection,
    BlenderConnectionError,
    encode_frame,
)

_HEADER = struct.Struct(">I")


class FakeAddon:
    """Minimal stand-in for the Blender-side socket server.

    Answers the first "ping" on each connection itself (the client's
    protocol handshake) and delegates every later request to `responder`.
    """

    def __init__(self, responder):
        self.responder = responder
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._loop, daemon=True).start()

    def _handshake_response(self, request):
        return {
            "id": request["id"],
            "status": "ok",
            "result": {"protocol_version": PROTOCOL_VERSION, "addon_version": "0.1.0"},
        }

    def _loop(self):
        while True:
            try:
                client, _ = self.sock.accept()
            except OSError:
                return
            with client:
                try:
                    first = True
                    while True:
                        header = client.recv(4)
                        if len(header) < 4:
                            break
                        (length,) = _HEADER.unpack(header)
                        request = json.loads(client.recv(length).decode())
                        if first and request["command"] == "ping":
                            first = False
                            client.sendall(encode_frame(self._handshake_response(request)))
                            continue
                        first = False
                        response = self.responder(request)
                        if response is None:
                            break  # close without replying -> client sees a reset
                        client.sendall(encode_frame(response))
                except OSError:
                    pass

    def close(self):
        self.sock.close()


def test_ok_roundtrip():
    addon = FakeAddon(
        lambda req: {"id": req["id"], "status": "ok", "result": {"echo": req["command"]}}
    )
    conn = BlenderConnection(port=addon.port)
    assert conn.send_command("ping") == {"echo": "ping"}
    conn.close()
    addon.close()


def test_error_response_raises_command_error():
    addon = FakeAddon(
        lambda req: {
            "id": req["id"],
            "status": "error",
            "error": {"type": "KeyError", "message": "object 'X' not found"},
        }
    )
    conn = BlenderConnection(port=addon.port)
    with pytest.raises(BlenderCommandError, match="not found"):
        conn.send_command("object_inspect", {"name": "X"})
    conn.close()
    addon.close()


def test_unreachable_raises_connection_error():
    conn = BlenderConnection(port=1)  # nothing listens on port 1
    with pytest.raises(BlenderConnectionError, match="Make sure Blender is running"):
        conn.send_command("ping")


def test_reconnects_after_drop():
    """First connection dies mid-command; retry on a fresh connection succeeds."""
    state = {"calls": 0}

    def responder(request):
        state["calls"] += 1
        if state["calls"] == 1:
            return None  # close without replying -> client sees a reset
        return {"id": request["id"], "status": "ok", "result": {"attempt": state["calls"]}}

    addon = FakeAddon(responder)
    conn = BlenderConnection(port=addon.port)
    assert conn.send_command("ping") == {"attempt": 2}
    conn.close()
    addon.close()
