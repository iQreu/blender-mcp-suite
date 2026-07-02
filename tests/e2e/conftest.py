import os
import socket
import subprocess
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from find_blender import find_blender  # noqa: E402

E2E_PORT = 9877


def _wait_for_port(port: int, timeout: float = 60.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1.0):
                return True
        except OSError:
            time.sleep(0.5)
    return False


@pytest.fixture(scope="session")
def blender_connection():
    blender = find_blender()
    if not blender:
        pytest.skip("Blender not installed (set BLENDER_EXE)")
    bootstrap = os.path.join(ROOT, "tests", "e2e", "bootstrap_blender.py")
    process = subprocess.Popen(
        [
            blender,
            "--background",
            "--factory-startup",
            "--python",
            bootstrap,
            "--",
            str(E2E_PORT),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    try:
        if not _wait_for_port(E2E_PORT):
            process.kill()
            output = process.stdout.read().decode(errors="replace") if process.stdout else ""
            pytest.fail(f"Blender bootstrap never opened port {E2E_PORT}:\n{output[-4000:]}")
        from blender_mcp_suite.connection import BlenderConnection

        conn = BlenderConnection(port=E2E_PORT)
        yield conn
        conn.close()
    finally:
        process.kill()
