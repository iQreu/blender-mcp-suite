"""Ground-truth verification tools (always available).

Deterministic measurement and assertion beat guessing from renders: use these
after mutating the scene to confirm the result.
"""

import json

from ..connection import BlenderConnection


def register(mcp, conn: BlenderConnection) -> None:
    @mcp.tool()
    def scene_measure(
        what: str,
        object_a: str = "",
        object_b: str = "",
        point: list[float] | None = None,
    ) -> str:
        """Measure ground truth in the scene.

        what:
        - 'distance': center-to-center distance between object_a and object_b
          (or object_a and point)
        - 'gap': shortest mesh-surface distance between object_a and object_b
        - 'bounding_box': world-space bounds of object_a (min, max, center)
        - 'dimensions': world dimensions of object_a
        - 'vertex_count' / 'face_count': mesh stats of object_a
        - 'world_position': evaluated world location of object_a
        """
        result = conn.send_command(
            "scene_measure",
            {"what": what, "object_a": object_a, "object_b": object_b, "point": point},
        )
        return json.dumps(result)

    @mcp.tool()
    def scene_assert(
        check: str,
        object_name: str = "",
        expected: dict | None = None,
        tolerance: float = 0.001,
    ) -> str:
        """Assert a fact about the scene; returns pass/fail plus actual values.

        check:
        - 'object_exists': object_name exists
        - 'count_equals': expected={'type': 'MESH', 'count': 5}
        - 'transform_near': expected={'location': [..], 'rotation': [..],
          'scale': [..]} (any subset) within tolerance
        - 'inside_bounds': expected={'min': [..], 'max': [..]} — object's
          bounding box fully inside the region
        - 'has_material': expected={'material': 'Name'} (or any material if omitted)
        - 'has_modifier': expected={'type': 'BEVEL'} or {'name': '...'}
        """
        result = conn.send_command(
            "scene_assert",
            {
                "check": check,
                "object_name": object_name,
                "expected": expected or {},
                "tolerance": tolerance,
            },
        )
        return json.dumps(result)
