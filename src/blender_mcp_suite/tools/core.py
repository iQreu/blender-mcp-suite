"""Always-available core tools."""

import base64
import json

from mcp.server.fastmcp import Context, Image

from ..config import CONFIG
from ..connection import BlenderConnection
from ..registry import CategoryRegistry
from . import verification


def register_core(mcp, conn: BlenderConnection, registry: CategoryRegistry) -> None:
    @mcp.tool()
    def ping_blender() -> str:
        """Check the connection to Blender. Returns Blender and addon versions."""
        result = conn.send_command("ping")
        return json.dumps(result)

    @mcp.tool()
    def scene_info(mode: str = "overview") -> str:
        """Inspect the current scene.

        mode: 'overview' (name, counts, active object, frame range),
        'objects' (per-object type/location/dimensions), 'hierarchy'
        (parent/child tree), or 'stats' (total verts/faces/materials).
        """
        result = conn.send_command("scene_info", {"mode": mode})
        return json.dumps(result)

    @mcp.tool()
    def object_inspect(name: str) -> str:
        """Full detail for one object: transform, dimensions, materials,
        modifiers, mesh statistics, constraints, parent and children."""
        result = conn.send_command("object_inspect", {"name": name})
        return json.dumps(result)

    @mcp.tool()
    def object_create(
        type: str,
        name: str = "",
        location: list[float] | None = None,
        rotation: list[float] | None = None,
        scale: list[float] | None = None,
        params: dict | None = None,
    ) -> str:
        """Create an object. type: cube, sphere, cylinder, plane, cone, torus,
        empty, text, curve. Optional params per type, e.g. {'radius': 2,
        'segments': 64} for sphere, {'text': 'Hello'} for text.
        rotation is Euler XYZ in radians."""
        result = conn.send_command(
            "object_create",
            {
                "type": type,
                "name": name,
                "location": location,
                "rotation": rotation,
                "scale": scale,
                "params": params or {},
            },
        )
        return json.dumps(result)

    @mcp.tool()
    def object_modify(
        names: list[str],
        location: list[float] | None = None,
        rotation: list[float] | None = None,
        scale: list[float] | None = None,
        rename: str = "",
        parent: str = "",
        visible: bool | None = None,
        set_origin: str = "",
    ) -> str:
        """Modify one or more objects by name. Only provided fields change.
        rename applies to a single object. parent='' keeps, 'NONE' clears.
        set_origin: 'geometry', 'cursor' or 'center_of_mass'.
        rotation is Euler XYZ in radians."""
        result = conn.send_command(
            "object_modify",
            {
                "names": names,
                "location": location,
                "rotation": rotation,
                "scale": scale,
                "rename": rename,
                "parent": parent,
                "visible": visible,
                "set_origin": set_origin,
            },
        )
        return json.dumps(result)

    @mcp.tool()
    def object_delete(names: list[str]) -> str:
        """Delete objects by name."""
        result = conn.send_command("object_delete", {"names": names})
        return json.dumps(result)

    @mcp.tool()
    def object_duplicate(
        name: str,
        new_name: str = "",
        offset: list[float] | None = None,
        linked: bool = False,
    ) -> str:
        """Duplicate an object. linked=True shares mesh data between copies."""
        result = conn.send_command(
            "object_duplicate",
            {"name": name, "new_name": new_name, "offset": offset, "linked": linked},
        )
        return json.dumps(result)

    @mcp.tool()
    def select_objects(names: list[str], active: str = "") -> str:
        """Set the selection (and optionally the active object). Mesh-editing
        tools operate on the active object / current selection."""
        result = conn.send_command("select_objects", {"names": names, "active": active})
        return json.dumps(result)

    @mcp.tool()
    def viewport_screenshot(max_size: int = 1024):
        """Capture the 3D viewport as an image so you can see the scene.
        In headless Blender this falls back to a fast camera render."""
        result = conn.send_command(
            "viewport_screenshot", {"max_size": max_size}, timeout=120.0
        )
        return Image(
            data=base64.b64decode(result["image_base64"]),
            format=result.get("format", "jpeg"),
        )

    @mcp.tool()
    def history(op: str = "checkpoint") -> str:
        """Undo history control. op: 'checkpoint' (push an undo step),
        'undo', or 'redo'."""
        result = conn.send_command("history", {"op": op})
        return json.dumps(result)

    if not CONFIG.disable_execute_code:

        @mcp.tool()
        def execute_code(code: str, timeout: float = 30.0) -> str:
            """Execute arbitrary Python code inside Blender (bpy is available).
            Use only when no dedicated tool covers the task. The code runs on
            Blender's main thread; keep it short. timeout is capped at 120 s.
            Assign to a variable named `result` to return structured data."""
            timeout = min(timeout, 120.0)
            result = conn.send_command("execute_code", {"code": code}, timeout=timeout)
            return json.dumps(result)

    @mcp.tool()
    async def enable_tools(categories: list[str], ctx: Context) -> str:
        """Load additional tool categories. See list_tool_categories for
        available names. Newly loaded tools appear in the tool list."""
        newly_enabled, unknown = registry.enable(categories, mcp, conn)
        if newly_enabled:
            await ctx.session.send_tool_list_changed()
        return json.dumps(
            {
                "enabled": newly_enabled,
                "already_enabled": [
                    c for c in categories if c not in newly_enabled and c not in unknown
                ],
                "unknown": unknown,
            }
        )

    @mcp.tool()
    def list_tool_categories() -> str:
        """List lazy-loadable tool categories with their tools and status."""
        return json.dumps(registry.describe())

    verification.register(mcp, conn)
