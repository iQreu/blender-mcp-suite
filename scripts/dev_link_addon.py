"""Create a directory junction so Blender loads the addon straight from the
repo (edit -> Reload Scripts in Blender, no reinstall needed).

Usage: python scripts/dev_link_addon.py [blender_version]
"""

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON_SRC = os.path.join(ROOT, "addon", "blender_mcp_suite_addon")


def main() -> None:
    version = sys.argv[1] if len(sys.argv) > 1 else "4.5"
    addons_dir = os.path.expandvars(
        rf"%APPDATA%\Blender Foundation\Blender\{version}\scripts\addons"
    )
    os.makedirs(addons_dir, exist_ok=True)
    link = os.path.join(addons_dir, "blender_mcp_suite_addon")
    if os.path.exists(link):
        sys.exit(f"already exists: {link}")
    subprocess.run(["cmd", "/c", "mklink", "/J", link, ADDON_SRC], check=True)
    print(f"junction created: {link} -> {ADDON_SRC}")


if __name__ == "__main__":
    main()
