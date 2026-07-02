"""Zip the addon into dist/blender_mcp_suite_addon.zip for installation."""

import os
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON_DIR = os.path.join(ROOT, "addon", "blender_mcp_suite_addon")
DIST = os.path.join(ROOT, "dist")


def build() -> str:
    os.makedirs(DIST, exist_ok=True)
    zip_path = os.path.join(DIST, "blender_mcp_suite_addon.zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for dirpath, dirnames, filenames in os.walk(ADDON_DIR):
            dirnames[:] = [d for d in dirnames if d != "__pycache__"]
            for filename in filenames:
                if filename.endswith(".pyc"):
                    continue
                full = os.path.join(dirpath, filename)
                arcname = os.path.join(
                    "blender_mcp_suite_addon", os.path.relpath(full, ADDON_DIR)
                )
                zf.write(full, arcname)
    print(f"built {zip_path}")
    return zip_path


if __name__ == "__main__":
    build()
