"""TCP connection to the Blender addon.

Wire protocol: 4-byte big-endian length prefix followed by a UTF-8 JSON
payload, in both directions. Requests carry a unique id, a command name and
params; responses echo the id with status "ok" or "error".
"""

import json
import logging
import socket
import struct
import time
import uuid

from .config import CONFIG

logger = logging.getLogger(__name__)

_HEADER = struct.Struct(">I")
MAX_FRAME = 64 * 1024 * 1024  # 64 MiB safety cap

# Version of the server<->addon wire protocol. Must match PROTOCOL_VERSION in
# addon/blender_mcp_suite_addon/compat.py. Bump both together.
PROTOCOL_VERSION = 2


class BlenderConnectionError(Exception):
    """Could not reach the Blender addon socket server."""


class BlenderCommandError(Exception):
    """The addon executed the command and reported a failure."""

    def __init__(self, message: str, error_type: str = "Error", traceback_text: str = ""):
        super().__init__(message)
        self.error_type = error_type
        self.traceback_text = traceback_text


def encode_frame(payload: dict) -> bytes:
    data = json.dumps(payload).encode("utf-8")
    return _HEADER.pack(len(data)) + data


def read_exact(sock: socket.socket, size: int) -> bytes:
    chunks = []
    remaining = size
    while remaining > 0:
        chunk = sock.recv(min(remaining, 65536))
        if not chunk:
            raise ConnectionResetError("socket closed while reading frame")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def read_frame(sock: socket.socket) -> dict:
    (length,) = _HEADER.unpack(read_exact(sock, _HEADER.size))
    if length > MAX_FRAME:
        raise ValueError(f"frame of {length} bytes exceeds {MAX_FRAME} byte cap")
    return json.loads(read_exact(sock, length).decode("utf-8"))


class BlenderConnection:
    """Lazily-connected client with one automatic reconnect per command."""

    def __init__(self, host: str | None = None, port: int | None = None):
        self.host = host or CONFIG.host
        self.port = port or CONFIG.port
        self._sock: socket.socket | None = None
        self._handshake_done = False

    def _connect(self) -> None:
        if self._sock is not None:
            return
        last_error: Exception | None = None
        for delay in (0.0, 0.5, 1.0, 2.0):
            if delay:
                time.sleep(delay)
            try:
                sock = socket.create_connection((self.host, self.port), timeout=5.0)
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                self._sock = sock
                return
            except OSError as exc:
                last_error = exc
        raise BlenderConnectionError(
            f"Cannot connect to Blender at {self.host}:{self.port}. "
            "Make sure Blender is running with the blender-mcp-suite addon enabled "
            "and the server started (sidebar N-panel -> MCP -> Start Server). "
            f"Last error: {last_error}"
        )

    def close(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        self._handshake_done = False

    def _handshake(self) -> None:
        """Verify protocol compatibility with the addon, once per connection.

        Sends one "ping" over the fresh socket and inspects the reported
        protocol_version. Socket-level failures propagate to the caller's
        retry loop; a protocol mismatch raises BlenderConnectionError.
        """
        assert self._sock is not None
        request = {
            "id": str(uuid.uuid4()),
            "command": "ping",
            "params": {},
            "timeout": 10.0,
        }
        self._sock.sendall(encode_frame(request))
        response = read_frame(self._sock)
        result = response.get("result") or {}
        addon_protocol = result.get("protocol_version")
        if addon_protocol is None:
            logger.warning(
                "Blender addon did not report a protocol version - the installed "
                "addon is older than this server (update the addon zip: run "
                "scripts/build_addon.py, then scripts/install_addon.py, and "
                "restart Blender)."
            )
        elif addon_protocol != PROTOCOL_VERSION:
            addon_version = result.get("addon_version", "unknown")
            self.close()
            raise BlenderConnectionError(
                f"Protocol version mismatch: server speaks protocol "
                f"{PROTOCOL_VERSION} but the Blender addon (version "
                f"{addon_version}) speaks protocol {addon_protocol}. "
                "Rebuild and reinstall the addon so both sides match: run "
                "scripts/build_addon.py, then scripts/install_addon.py, and "
                "restart Blender."
            )
        self._handshake_done = True

    def send_command(self, command: str, params: dict | None = None, timeout: float | None = None) -> dict:
        """Send one command and return its result dict.

        Raises BlenderConnectionError when Blender is unreachable and
        BlenderCommandError when the addon reports a failure.
        """
        timeout = timeout or CONFIG.command_timeout
        request = {
            "id": str(uuid.uuid4()),
            "command": command,
            "params": params or {},
            "timeout": timeout,
        }
        for attempt in (1, 2):
            self._connect()
            assert self._sock is not None
            try:
                # Socket read deadline slightly above the addon-side execution timeout.
                self._sock.settimeout(timeout + 10.0)
                if not self._handshake_done:
                    self._handshake()
                self._sock.sendall(encode_frame(request))
                response = read_frame(self._sock)
                break
            except (ConnectionResetError, BrokenPipeError, socket.timeout, OSError) as exc:
                self.close()
                if attempt == 2:
                    raise BlenderConnectionError(
                        f"Lost connection to Blender while running '{command}': {exc}"
                    ) from exc
        if response.get("status") == "ok":
            return response.get("result", {})
        error = response.get("error", {})
        raise BlenderCommandError(
            error.get("message", "unknown Blender error"),
            error_type=error.get("type", "Error"),
            traceback_text=error.get("traceback", ""),
        )
