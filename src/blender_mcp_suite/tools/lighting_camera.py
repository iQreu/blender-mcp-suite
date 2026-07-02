"""Lighting and camera tools (lazy category 'lighting_camera')."""

import json

from ..registry import Category

TOOLS = [
    "light_manage",
    "camera_manage",
    "camera_frame_objects",
    "world_environment",
    "depth_of_field",
]


def register(mcp, conn) -> None:
    @mcp.tool()
    def light_manage(
        op: str = "create",
        name: str = "",
        type: str = "POINT",
        location: list[float] | None = None,
        rotation: list[float] | None = None,
        energy: float = 1000.0,
        color: list[float] | None = None,
        size: float = 0.25,
    ) -> str:
        """Create or edit lights. op: 'create' | 'edit' | 'list'.
        type: POINT | SUN | SPOT | AREA. energy in watts (SUN uses irradiance,
        try 3-5). color is RGB 0-1. size = radius / area size / spot blend."""
        result = conn.send_command(
            "light_manage",
            {
                "op": op,
                "name": name,
                "type": type,
                "location": location,
                "rotation": rotation,
                "energy": energy,
                "color": color,
                "size": size,
            },
        )
        return json.dumps(result)

    @mcp.tool()
    def camera_manage(
        op: str = "create",
        name: str = "",
        location: list[float] | None = None,
        rotation: list[float] | None = None,
        focal_length: float = 50.0,
        set_active: bool = True,
    ) -> str:
        """Create or edit cameras. op: 'create' | 'edit' | 'list'.
        set_active makes it the scene's render camera."""
        result = conn.send_command(
            "camera_manage",
            {
                "op": op,
                "name": name,
                "location": location,
                "rotation": rotation,
                "focal_length": focal_length,
                "set_active": set_active,
            },
        )
        return json.dumps(result)

    @mcp.tool()
    def camera_frame_objects(
        camera: str = "",
        object_names: list[str] | None = None,
        margin: float = 1.1,
    ) -> str:
        """Aim the camera at the given objects (or everything visible) and
        move it back so they fit in frame with the given margin."""
        result = conn.send_command(
            "camera_frame_objects",
            {"camera": camera, "object_names": object_names, "margin": margin},
        )
        return json.dumps(result)

    @mcp.tool()
    def world_environment(
        color: list[float] | None = None,
        strength: float = 1.0,
        hdri_path: str = "",
        rotation_z: float = 0.0,
    ) -> str:
        """Set the world background: flat color (RGB 0-1) or an HDRI image
        from hdri_path, with strength and Z rotation in radians."""
        result = conn.send_command(
            "world_environment",
            {
                "color": color,
                "strength": strength,
                "hdri_path": hdri_path,
                "rotation_z": rotation_z,
            },
        )
        return json.dumps(result)

    @mcp.tool()
    def depth_of_field(
        camera: str = "",
        enabled: bool = True,
        focus_object: str = "",
        focus_distance: float = 10.0,
        f_stop: float = 2.8,
    ) -> str:
        """Configure camera depth of field. focus_object takes precedence
        over focus_distance."""
        result = conn.send_command(
            "depth_of_field",
            {
                "camera": camera,
                "enabled": enabled,
                "focus_object": focus_object,
                "focus_distance": focus_distance,
                "f_stop": f_stop,
            },
        )
        return json.dumps(result)


def category() -> Category:
    return Category(
        name="lighting_camera",
        description="Lights (point/sun/spot/area), cameras, auto-framing, world background/HDRI, depth of field",
        tool_names=TOOLS,
        register=register,
    )
