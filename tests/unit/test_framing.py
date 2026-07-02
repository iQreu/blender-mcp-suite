"""Frame codec round-trips, including reads split across small chunks."""

import socket
import threading

from blender_mcp_suite.connection import encode_frame, read_frame


def _serve_bytes(data: bytes, chunk_size: int) -> socket.socket:
    """Return a client socket whose peer dribbles `data` in tiny chunks."""
    server, client = socket.socketpair()

    def writer():
        for i in range(0, len(data), chunk_size):
            server.sendall(data[i : i + chunk_size])
        server.close()

    threading.Thread(target=writer, daemon=True).start()
    return client


def test_roundtrip_simple():
    payload = {"id": "1", "command": "ping", "params": {}}
    client = _serve_bytes(encode_frame(payload), chunk_size=4096)
    assert read_frame(client) == payload


def test_roundtrip_split_reads():
    payload = {"id": "2", "data": "x" * 100_000}
    client = _serve_bytes(encode_frame(payload), chunk_size=7)
    assert read_frame(client) == payload


def test_roundtrip_unicode():
    payload = {"name": "Krzesło_żółte", "emoji": "🎨"}
    client = _serve_bytes(encode_frame(payload), chunk_size=3)
    assert read_frame(client) == payload


def test_two_frames_back_to_back():
    first = {"id": "a"}
    second = {"id": "b", "big": "y" * 5000}
    client = _serve_bytes(encode_frame(first) + encode_frame(second), chunk_size=11)
    assert read_frame(client) == first
    assert read_frame(client) == second
