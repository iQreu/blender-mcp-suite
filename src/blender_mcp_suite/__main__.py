"""CLI entry point: python -m blender_mcp_suite"""

import argparse

from .config import CONFIG
from .server import main


def cli() -> None:
    parser = argparse.ArgumentParser(
        prog="blender-mcp-suite",
        description="MCP server for Blender (stdio transport)",
    )
    parser.add_argument("--host", default=None, help="Blender addon host (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help="Blender addon port (default 9876)")
    parser.add_argument(
        "--eager",
        action="store_true",
        help="register every tool category at startup (for clients without tools/list_changed support)",
    )
    args = parser.parse_args()
    if args.host:
        CONFIG.host = args.host
    if args.port:
        CONFIG.port = args.port
    main(eager=args.eager or None)


if __name__ == "__main__":
    cli()
