"""Run inside Blender: start the addon socket server and stay alive.

blender --background --factory-startup --python bootstrap_blender.py -- <port>

In background mode bpy.app.timers don't fire while this script sleeps, so we
pump the executor queue manually from the main thread.
"""

import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "addon"))

import blender_mcp_suite_addon as addon  # noqa: E402
from blender_mcp_suite_addon import executor  # noqa: E402

port = int(sys.argv[sys.argv.index("--") + 1]) if "--" in sys.argv else 9876
addon.start_server(port)
print(f"E2E BOOTSTRAP READY on port {port}", flush=True)

while True:
    executor.pump_once()
    time.sleep(0.02)
