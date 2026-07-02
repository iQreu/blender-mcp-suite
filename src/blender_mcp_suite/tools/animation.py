"""Animation tools (lazy category 'animation')."""

import json

from ..registry import Category

TOOLS = [
    "anim_keyframe",
    "anim_animate_transform",
    "anim_timeline",
    "anim_fcurve_edit",
    "anim_playback_preview",
    "constraint_manage",
]


def register(mcp, conn) -> None:
    @mcp.tool()
    def anim_keyframe(
        object_name: str,
        op: str = "insert",
        frame: int = 1,
        channels: list[str] | None = None,
    ) -> str:
        """Insert or delete keyframes. op: 'insert' | 'delete'.
        channels subset of ['location', 'rotation_euler', 'scale'];
        omitted = all three."""
        result = conn.send_command(
            "anim_keyframe",
            {"object_name": object_name, "op": op, "frame": frame, "channels": channels},
        )
        return json.dumps(result)

    @mcp.tool()
    def anim_animate_transform(
        object_name: str,
        keyframes: list[dict],
    ) -> str:
        """Keyframe a transform sequence in one call. keyframes is a list of
        {'frame': 1, 'location': [..], 'rotation': [..], 'scale': [..]}
        (each transform field optional). Example turntable:
        [{'frame': 1, 'rotation': [0,0,0]}, {'frame': 120, 'rotation': [0,0,6.283]}]"""
        result = conn.send_command(
            "anim_animate_transform",
            {"object_name": object_name, "keyframes": keyframes},
        )
        return json.dumps(result)

    @mcp.tool()
    def anim_timeline(
        frame_start: int | None = None,
        frame_end: int | None = None,
        fps: int | None = None,
        current_frame: int | None = None,
    ) -> str:
        """Get or set timeline settings. With no arguments, returns current
        frame range, fps and frame."""
        result = conn.send_command(
            "anim_timeline",
            {
                "frame_start": frame_start,
                "frame_end": frame_end,
                "fps": fps,
                "current_frame": current_frame,
            },
        )
        return json.dumps(result)

    @mcp.tool()
    def anim_fcurve_edit(
        object_name: str,
        interpolation: str = "BEZIER",
        easing: str = "AUTO",
        data_path: str = "",
    ) -> str:
        """Set interpolation (CONSTANT | LINEAR | BEZIER | BOUNCE | ELASTIC...)
        and easing (AUTO | EASE_IN | EASE_OUT | EASE_IN_OUT) on the object's
        f-curves; data_path filters e.g. 'location', empty = all curves."""
        result = conn.send_command(
            "anim_fcurve_edit",
            {
                "object_name": object_name,
                "interpolation": interpolation,
                "easing": easing,
                "data_path": data_path,
            },
        )
        return json.dumps(result)

    @mcp.tool()
    def anim_playback_preview(frame: int, max_size: int = 1024) -> str:
        """Jump to a frame and return scene state at that frame (object
        transforms after animation evaluation). Use viewport_screenshot
        afterwards to see it."""
        result = conn.send_command(
            "anim_playback_preview", {"frame": frame, "max_size": max_size}
        )
        return json.dumps(result)

    @mcp.tool()
    def constraint_manage(
        object_name: str,
        op: str = "add",
        type: str = "TRACK_TO",
        constraint_name: str = "",
        target: str = "",
        settings: dict | None = None,
    ) -> str:
        """Manage object constraints. op: 'add' | 'edit' | 'remove' | 'list'.
        type e.g. TRACK_TO, FOLLOW_PATH, COPY_LOCATION, COPY_ROTATION,
        LIMIT_DISTANCE. target is another object's name."""
        result = conn.send_command(
            "constraint_manage",
            {
                "object_name": object_name,
                "op": op,
                "type": type,
                "constraint_name": constraint_name,
                "target": target,
                "settings": settings or {},
            },
        )
        return json.dumps(result)


def category() -> Category:
    return Category(
        name="animation",
        description="Keyframes, transform animation helpers, timeline, f-curve easing, constraints",
        tool_names=TOOLS,
        register=register,
    )
