"""Runtime configuration resolved from environment variables and CLI flags."""

import os
from dataclasses import dataclass, field


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


@dataclass
class Config:
    host: str = field(default_factory=lambda: os.environ.get("BLENDER_MCP_HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: int(os.environ.get("BLENDER_MCP_PORT", "9876")))
    eager: bool = field(default_factory=lambda: _env_bool("BLENDER_MCP_EAGER"))
    disable_execute_code: bool = field(
        default_factory=lambda: _env_bool("BLENDER_MCP_DISABLE_EXECUTE_CODE")
    )
    # Default timeout for a single Blender command, seconds.
    command_timeout: float = field(
        default_factory=lambda: float(os.environ.get("BLENDER_MCP_TIMEOUT", "30"))
    )
    download_dir: str = field(
        default_factory=lambda: os.environ.get(
            "BLENDER_MCP_DOWNLOAD_DIR",
            os.path.join(os.path.expanduser("~"), ".blender-mcp-suite", "downloads"),
        )
    )


CONFIG = Config()
