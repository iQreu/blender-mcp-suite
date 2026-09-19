"""FastMCP application assembly."""

import logging

from mcp.server.fastmcp import FastMCP

from .config import CONFIG
from .connection import BlenderConnection
from .registry import CategoryRegistry
from .tools import CATEGORIES, register_core

logger = logging.getLogger(__name__)


def build_server(eager: bool | None = None) -> FastMCP:
    eager = CONFIG.eager if eager is None else eager
    mcp = FastMCP(
        "blender-mcp-suite",
        instructions=(
            "Control a running Blender instance. Core tools are available "
            "immediately; call list_tool_categories to see additional tool "
            "categories (mesh editing, materials, animation, geometry nodes, "
            "rendering, PolyHaven assets, photo-to-figurine generation, ...) and "
            "enable_tools to load them. "
            "Use scene_measure and scene_assert to verify results with ground "
            "truth instead of guessing from renders. Blender must be running "
            "with the blender-mcp-suite addon's server started."
        ),
    )
    conn = BlenderConnection()
    registry = CategoryRegistry()
    for factory in CATEGORIES:
        registry.add(factory())
    register_core(mcp, conn, registry)
    if eager:
        registry.enable_all(mcp, conn)
        logger.info("eager mode: all %d categories enabled", len(registry.categories))
    return mcp


def main(eager: bool | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")
    build_server(eager=eager).run()
