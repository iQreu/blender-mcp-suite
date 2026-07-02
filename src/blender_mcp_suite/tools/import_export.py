"""Import/export tools (lazy category 'import_export')."""

import json

from ..registry import Category

TOOLS = ["import_asset", "export_scene", "append_from_blend"]


def register(mcp, conn) -> None:
    @mcp.tool()
    def import_asset(path: str, format: str = "") -> str:
        """Import a 3D file. format inferred from the extension when omitted:
        obj, fbx, gltf/glb, stl, usd/usdc/usdz, ply. Returns imported object names."""
        result = conn.send_command(
            "import_asset", {"path": path, "format": format}, timeout=300.0
        )
        return json.dumps(result)

    @mcp.tool()
    def export_scene(
        path: str,
        format: str = "",
        selected_only: bool = False,
        object_names: list[str] | None = None,
    ) -> str:
        """Export the scene (or the named/selected objects) to path.
        format inferred from extension: obj, fbx, gltf/glb, stl, usd, ply."""
        result = conn.send_command(
            "export_scene",
            {
                "path": path,
                "format": format,
                "selected_only": selected_only,
                "object_names": object_names,
            },
            timeout=300.0,
        )
        return json.dumps(result)

    @mcp.tool()
    def append_from_blend(path: str, data_type: str, name: str) -> str:
        """Append a datablock from another .blend file.
        data_type: 'Object' | 'Material' | 'Collection' | 'NodeTree' | 'Mesh'."""
        result = conn.send_command(
            "append_from_blend",
            {"path": path, "data_type": data_type, "name": name},
            timeout=120.0,
        )
        return json.dumps(result)


def category() -> Category:
    return Category(
        name="import_export",
        description="Import (obj/fbx/gltf/stl/usd/ply), export, append from .blend files",
        tool_names=TOOLS,
        register=register,
    )
