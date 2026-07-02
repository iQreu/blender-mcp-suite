"""Viewport screenshot handler with headless fallback."""

import base64
import os
import tempfile

import bpy


def viewport_screenshot(params):
    max_size = int(params.get("max_size", 1024))
    path = os.path.join(tempfile.gettempdir(), "blender_mcp_screenshot.jpg")

    if not bpy.app.background and _find_view3d():
        _capture_viewport(path, max_size)
        mode = "viewport"
    else:
        _capture_workbench_render(path, max_size)
        mode = "render_fallback"

    with open(path, "rb") as fh:
        data = fh.read()
    return {
        "image_base64": base64.b64encode(data).decode("ascii"),
        "format": "jpeg",
        "mode": mode,
        "bytes": len(data),
    }


def _find_view3d():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                region = next((r for r in area.regions if r.type == "WINDOW"), None)
                if region:
                    return window, area, region
    return None


def _capture_viewport(path, max_size):
    window, area, region = _find_view3d()
    scene = bpy.context.scene
    saved = _save_render_settings(scene)
    try:
        _apply_jpeg_settings(
            scene, path, max_size,
            percentage_base=(scene.render.resolution_x, scene.render.resolution_y),
        )
        with bpy.context.temp_override(window=window, area=area, region=region):
            bpy.ops.render.opengl(write_still=True, view_context=True)
    finally:
        _restore_render_settings(scene, saved)


def _capture_workbench_render(path, max_size):
    """Headless fallback: quick Workbench render from the active camera."""
    scene = bpy.context.scene
    if scene.camera is None:
        camera_data = bpy.data.cameras.new("MCP_FallbackCamera")
        camera = bpy.data.objects.new("MCP_FallbackCamera", camera_data)
        scene.collection.objects.link(camera)
        scene.camera = camera
        camera.location = (7.36, -6.93, 4.96)
        camera.rotation_euler = (1.109, 0.0, 0.815)
    saved = _save_render_settings(scene)
    saved_engine = scene.render.engine
    try:
        scene.render.engine = "BLENDER_WORKBENCH"
        _apply_jpeg_settings(
            scene, path, max_size,
            percentage_base=(scene.render.resolution_x, scene.render.resolution_y),
        )
        bpy.ops.render.render(write_still=True)
    finally:
        scene.render.engine = saved_engine
        _restore_render_settings(scene, saved)


def _save_render_settings(scene):
    r = scene.render
    return (
        r.filepath, r.image_settings.file_format, r.image_settings.quality,
        r.resolution_percentage, r.resolution_x, r.resolution_y,
    )


def _apply_jpeg_settings(scene, path, max_size, percentage_base):
    r = scene.render
    r.filepath = path
    r.image_settings.file_format = "JPEG"
    r.image_settings.quality = 85
    base = max(percentage_base) if max(percentage_base) > 0 else max_size
    r.resolution_percentage = max(1, min(100, int(100 * max_size / base)))


def _restore_render_settings(scene, saved):
    r = scene.render
    (r.filepath, r.image_settings.file_format, r.image_settings.quality,
     r.resolution_percentage, r.resolution_x, r.resolution_y) = saved
