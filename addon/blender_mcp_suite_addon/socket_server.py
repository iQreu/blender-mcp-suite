"""TCP server accepting MCP-server connections.

Wire protocol (mirrors the MCP server side): 4-byte big-endian length prefix
followed by UTF-8 JSON. Runs entirely in daemon threads; every command is
handed to the executor for main-thread execution.
"""

import json
import socket
import struct
import threading

from . import executor
from .handlers import COMMAND_REGISTRY

_HEADER = struct.Struct(">I")
MAX_FRAME = 64 * 1024 * 1024


def _read_exact(sock: socket.socket, size: int) -> bytes:
    chunks = []
    remaining = size
    while remaining > 0:
        chunk = sock.recv(min(remaining, 65536))
        if not chunk:
            raise ConnectionResetError("client disconnected")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _send_frame(sock: socket.socket, payload: dict) -> None:
    data = json.dumps(payload).encode("utf-8")
    sock.sendall(_HEADER.pack(len(data)) + data)


class MCPSocketServer:
    def __init__(self, host: str = "127.0.0.1", port: int = 9876):
        self.host = host
        self.port = port
        self._server_sock: socket.socket | None = None
        self._running = False

    @property
    def running(self) -> bool:
        return self._running

    def start(self) -> None:
        if self._running:
            return
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.host, self.port))
        sock.listen(2)
        self._server_sock = sock
        self._running = True
        executor.start()
        threading.Thread(target=self._accept_loop, daemon=True, name="mcp-accept").start()
        print(f"[blender-mcp-suite] listening on {self.host}:{self.port}")

    def stop(self) -> None:
        self._running = False
        if self._server_sock is not None:
            try:
                self._server_sock.close()
            except OSError:
                pass
            self._server_sock = None
        executor.stop()
        print("[blender-mcp-suite] server stopped")

    def _accept_loop(self) -> None:
        while self._running and self._server_sock is not None:
            try:
                client, addr = self._server_sock.accept()
            except OSError:
                break  # socket closed during stop()
            client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            threading.Thread(
                target=self._client_loop, args=(client,), daemon=True, name="mcp-client"
            ).start()

    def _client_loop(self, client: socket.socket) -> None:
        with client:
            while self._running:
                try:
                    (length,) = _HEADER.unpack(_read_exact(client, _HEADER.size))
                    if length > MAX_FRAME:
                        break
                    request = json.loads(_read_exact(client, length).decode("utf-8"))
                except (ConnectionResetError, OSError, ValueError):
                    break
                response = self._handle(request)
                try:
                    _send_frame(client, response)
                except OSError:
                    break

    def _handle(self, request: dict) -> dict:
        request_id = request.get("id", "")
        command = request.get("command", "")
        params = request.get("params") or {}
        timeout = float(request.get("timeout", 30.0))
        handler = COMMAND_REGISTRY.get(command)
        if handler is None:
            return _error(request_id, "UnknownCommand", f"unknown command '{command}'")
        try:
            result = executor.run_on_main_thread(handler, params, timeout)
            return {"id": request_id, "status": "ok", "result": result or {}}
        except executor.TaskTimeout as exc:
            return _error(request_id, "Timeout", str(exc))
        except executor.TaskError as exc:
            return _error(request_id, exc.error_type, str(exc), exc.traceback_text)
        except Exception as exc:  # noqa: BLE001
            return _error(request_id, type(exc).__name__, str(exc))


def _error(request_id: str, error_type: str, message: str, tb: str = "") -> dict:
    return {
        "id": request_id,
        "status": "error",
        "error": {"type": error_type, "message": message, "traceback": tb},
    }
