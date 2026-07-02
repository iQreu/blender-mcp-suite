"""Locate blender.exe: BLENDER_EXE env var, then standard install paths."""

import glob
import os


def find_blender() -> str | None:
    env = os.environ.get("BLENDER_EXE")
    if env and os.path.exists(env):
        return env
    patterns = [
        r"C:\Program Files\Blender Foundation\Blender *\blender.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Blender Foundation\Blender *\blender.exe"),
    ]
    candidates: list[str] = []
    for pattern in patterns:
        candidates.extend(glob.glob(pattern))
    return max(candidates) if candidates else None  # highest version wins


if __name__ == "__main__":
    print(find_blender() or "NOT FOUND")
