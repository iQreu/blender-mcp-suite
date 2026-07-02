"""Rendering tools (lazy category 'render')."""

import base64
import json

from mcp.server.fastmcp import Image

from ..registry import Category

TOOLS = ["render_settings", "render_image", "render_animation", "render_inspect"]


def register(mcp, conn) -> None:
    @mcp.tool()
    def render_settings(
        engine: str = "",
        resolution_x: int = 0,
        resolution_y: int = 0,
        samples: int = 0,
        output_path: str = "",
        file_format: str = "",
        transparent_background: bool | None = None,
    ) -> str:
        """Change render settings; only provided fields change.
        engine: 'CYCLES' | 'BLENDER_EEVEE_NEXT' | 'BLENDER_WORKBENCH'.
        file_format: 'PNG' | 'JPEG' | 'OPEN_EXR' | 'FFMPEG' (for animation)."""
        result = conn.send_command(
            "render_settings",
            {
                "engine": engine,
                "resolution_x": resolution_x,
                "resolution_y": resolution_y,
                "samples": samples,
                "output_path": output_path,
                "file_format": file_format,
                "transparent_background": transparent_background,
            },
        )
        return json.dumps(result)

    @mcp.tool()
    def render_image(
        camera: str = "",
        max_size: int = 1024,
        return_image: bool = True,
        save_path: str = "",
    ):
        """Render a still from the active (or named) camera. Returns the image
        downscaled to max_size for viewing; save_path additionally writes the
        full-resolution render to disk. Can take a while on Cycles."""
        result = conn.send_command(
            "render_image",
            {
                "camera": camera,
                "max_size": max_size,
                "return_image": return_image,
                "save_path": save_path,
            },
            timeout=600.0,
        )
        if return_image and "image_base64" in result:
            return Image(
                data=base64.b64decode(result["image_base64"]),
                format=result.get("format", "jpeg"),
            )
        return json.dumps(result)

    @mcp.tool()
    def render_animation(
        output_path: str,
        frame_start: int = 0,
        frame_end: int = 0,
        file_format: str = "FFMPEG",
    ) -> str:
        """Render the animation range to output_path (video with FFMPEG or an
        image sequence). Long-running; frames default to the scene range."""
        result = conn.send_command(
            "render_animation",
            {
                "output_path": output_path,
                "frame_start": frame_start,
                "frame_end": frame_end,
                "file_format": file_format,
            },
            timeout=600.0,
        )
        return json.dumps(result)

    @mcp.tool()
    def render_inspect() -> str:
        """Report current render settings: engine, resolution, samples,
        output path/format, active camera."""
        result = conn.send_command("render_inspect")
        return json.dumps(result)


def category() -> Category:
    return Category(
        name="render",
        description="Render settings, still renders returned as images, animation renders",
        tool_names=TOOLS,
        register=register,
    )
