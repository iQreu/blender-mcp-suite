"""Mesh editing tools (lazy category 'mesh_edit').

These operate on the active object (see select_objects) and use edit-mode
selections of vertices/edges/faces.
"""

import json

from ..registry import Category

TOOLS = [
    "mesh_select_elements",
    "mesh_extrude",
    "mesh_inset_bevel",
    "mesh_subdivide_loopcut",
    "mesh_transform_selected",
    "mesh_merge_weld",
    "mesh_boolean",
    "mesh_cleanup",
]


def register(mcp, conn) -> None:
    @mcp.tool()
    def mesh_select_elements(
        object_name: str,
        mode: str = "face",
        select: str = "all",
        indices: list[int] | None = None,
        box_min: list[float] | None = None,
        box_max: list[float] | None = None,
    ) -> str:
        """Select mesh elements in edit mode.

        mode: 'vertex' | 'edge' | 'face'.
        select: 'all', 'none', 'invert', 'index' (with indices),
        'box' (world-space box_min/box_max), or 'linked' (grow from current).
        """
        result = conn.send_command(
            "mesh_select_elements",
            {
                "object_name": object_name,
                "mode": mode,
                "select": select,
                "indices": indices,
                "box_min": box_min,
                "box_max": box_max,
            },
        )
        return json.dumps(result)

    @mcp.tool()
    def mesh_extrude(object_name: str, offset: list[float]) -> str:
        """Extrude the current edit-mode selection by a world-space offset vector."""
        result = conn.send_command(
            "mesh_extrude", {"object_name": object_name, "offset": offset}
        )
        return json.dumps(result)

    @mcp.tool()
    def mesh_inset_bevel(
        object_name: str,
        op: str = "bevel",
        amount: float = 0.1,
        segments: int = 2,
        depth: float = 0.0,
    ) -> str:
        """op='inset': inset selected faces by amount (depth pushes in/out).
        op='bevel': bevel selected edges/vertices with amount and segments."""
        result = conn.send_command(
            "mesh_inset_bevel",
            {
                "object_name": object_name,
                "op": op,
                "amount": amount,
                "segments": segments,
                "depth": depth,
            },
        )
        return json.dumps(result)

    @mcp.tool()
    def mesh_subdivide_loopcut(
        object_name: str,
        op: str = "subdivide",
        cuts: int = 1,
        smoothness: float = 0.0,
        edge_index: int = -1,
    ) -> str:
        """op='subdivide': subdivide the selection with N cuts.
        op='loopcut': add a loop cut across the edge with edge_index."""
        result = conn.send_command(
            "mesh_subdivide_loopcut",
            {
                "object_name": object_name,
                "op": op,
                "cuts": cuts,
                "smoothness": smoothness,
                "edge_index": edge_index,
            },
        )
        return json.dumps(result)

    @mcp.tool()
    def mesh_transform_selected(
        object_name: str,
        translate: list[float] | None = None,
        rotate: list[float] | None = None,
        scale: list[float] | None = None,
    ) -> str:
        """Move/rotate/scale the current edit-mode selection.
        rotate is Euler XYZ in radians around the selection's median point."""
        result = conn.send_command(
            "mesh_transform_selected",
            {
                "object_name": object_name,
                "translate": translate,
                "rotate": rotate,
                "scale": scale,
            },
        )
        return json.dumps(result)

    @mcp.tool()
    def mesh_merge_weld(
        object_name: str, op: str = "merge_center", distance: float = 0.001
    ) -> str:
        """op: 'merge_center' (collapse selection to its center) or
        'weld' (merge vertices closer than distance)."""
        result = conn.send_command(
            "mesh_merge_weld",
            {"object_name": object_name, "op": op, "distance": distance},
        )
        return json.dumps(result)

    @mcp.tool()
    def mesh_boolean(
        object_name: str,
        cutter_name: str,
        operation: str = "difference",
        delete_cutter: bool = True,
    ) -> str:
        """Apply a boolean (union | difference | intersect) of cutter_name
        onto object_name, applying the modifier immediately."""
        result = conn.send_command(
            "mesh_boolean",
            {
                "object_name": object_name,
                "cutter_name": cutter_name,
                "operation": operation,
                "delete_cutter": delete_cutter,
            },
        )
        return json.dumps(result)

    @mcp.tool()
    def mesh_cleanup(object_name: str, op: str = "remove_doubles", distance: float = 0.0001) -> str:
        """Mesh cleanup. op: 'remove_doubles', 'recalc_normals',
        'dissolve_degenerate', or 'triangulate'."""
        result = conn.send_command(
            "mesh_cleanup", {"object_name": object_name, "op": op, "distance": distance}
        )
        return json.dumps(result)


def category() -> Category:
    return Category(
        name="mesh_edit",
        description="Edit-mode mesh tools: select elements, extrude, bevel/inset, subdivide, boolean, cleanup",
        tool_names=TOOLS,
        register=register,
    )
