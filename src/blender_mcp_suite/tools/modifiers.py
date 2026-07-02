"""Modifier tools (lazy category 'modifiers')."""

import json

from ..registry import Category

TOOLS = ["modifier_add", "modifier_edit", "modifier_apply_or_remove", "modifier_list"]


def register(mcp, conn) -> None:
    @mcp.tool()
    def modifier_add(
        object_name: str,
        type: str,
        name: str = "",
        settings: dict | None = None,
    ) -> str:
        """Add a modifier. type is Blender's enum, e.g. SUBSURF, BEVEL, ARRAY,
        MIRROR, SOLIDIFY, BOOLEAN, DECIMATE, SHRINKWRAP, CURVE, SCREW.
        settings maps property names to values, e.g. {'levels': 2} for SUBSURF,
        {'count': 5, 'relative_offset_displace': [1.5, 0, 0]} for ARRAY.
        Object references (e.g. BOOLEAN's 'object') may be passed by name."""
        result = conn.send_command(
            "modifier_add",
            {
                "object_name": object_name,
                "type": type,
                "name": name,
                "settings": settings or {},
            },
        )
        return json.dumps(result)

    @mcp.tool()
    def modifier_edit(object_name: str, modifier_name: str, settings: dict) -> str:
        """Change properties of an existing modifier."""
        result = conn.send_command(
            "modifier_edit",
            {
                "object_name": object_name,
                "modifier_name": modifier_name,
                "settings": settings,
            },
        )
        return json.dumps(result)

    @mcp.tool()
    def modifier_apply_or_remove(
        object_name: str, modifier_name: str, op: str = "apply"
    ) -> str:
        """op='apply' bakes the modifier into the mesh; op='remove' deletes it."""
        result = conn.send_command(
            "modifier_apply_or_remove",
            {"object_name": object_name, "modifier_name": modifier_name, "op": op},
        )
        return json.dumps(result)

    @mcp.tool()
    def modifier_list(object_name: str) -> str:
        """List an object's modifiers with their key settings."""
        result = conn.send_command("modifier_list", {"object_name": object_name})
        return json.dumps(result)


def category() -> Category:
    return Category(
        name="modifiers",
        description="Object modifiers: add, edit, apply/remove, list (SUBSURF, BEVEL, ARRAY, MIRROR, ...)",
        tool_names=TOOLS,
        register=register,
    )
