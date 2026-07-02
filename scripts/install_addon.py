"""Install and enable the addon in Blender, headless.

Usage: python scripts/install_addon.py
Builds the zip, then runs blender --background to install + enable it.
"""

import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_addon import build  # noqa: E402
from find_blender import find_blender  # noqa: E402

INSTALL_SNIPPET = """
import bpy
bpy.ops.preferences.addon_install(filepath=r"{zip_path}", overwrite=True)
bpy.ops.preferences.addon_enable(module="blender_mcp_suite_addon")
bpy.ops.wm.save_userpref()
print("ADDON INSTALLED AND ENABLED")
"""


def main() -> None:
    blender = find_blender()
    if not blender:
        sys.exit("blender.exe not found — set BLENDER_EXE or install Blender")
    zip_path = build()
    result = subprocess.run(
        [
            blender,
            "--background",
            "--factory-startup",
            "--python-expr",
            INSTALL_SNIPPET.format(zip_path=zip_path),
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    print(result.stdout)
    if "ADDON INSTALLED AND ENABLED" not in result.stdout:
        print(result.stderr, file=sys.stderr)
        sys.exit("addon installation failed")


if __name__ == "__main__":
    main()
