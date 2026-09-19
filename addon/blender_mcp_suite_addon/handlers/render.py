"""Render handlers."""

import base64
import os
import tempfile

import bpy

from ..compat import normalize_engine
from .core import _get_object


def render_settings(params):
    scene = bpy.context.scene
    r = scene.render
    if params.get("engine"):
        r.engine = normalize_engine(params["engine"])
    if params.get("resolution_x"):
        r.resolution_x = params["resolution_x"]
    if params.get("resolution_y"):
        r.resolution_y = params["resolution_y"]
    if params.get("samples"):
        if r.engine == "CYCLES":
            scene.cycles.samples = params["samples"]
        elif hasattr(scene, "eevee"):
            scene.eevee.taa_render_samples = params["samples"]
    if params.get("output_path"):
        r.filepath = params["output_path"]
    if params.get("file_format"):
        r.image_settings.file_format = params["file_format"]
    if params.get("transparent_background") is not None:
        r.film_transparent = params["transparent_background"]
    return render_inspect(params)


def render_inspect(params):
    scene = bpy.context.scene
    r = scene.render
    samples = None
    if r.engine == "CYCLES":
        samples = scene.cycles.samples
    elif hasattr(scene, "eevee"):
        samples = scene.eevee.taa_render_samples
    return {
        "engine": r.engine,
        "resolution": [r.resolution_x, r.resolution_y],
        "resolution_percentage": r.resolution_percentage,
        "samples": samples,
        "output_path": r.filepath,
        "file_format": r.image_settings.file_format,
        "film_transparent": r.film_transparent,
        "active_camera": scene.camera.name if scene.camera else None,
        "frame_range": [scene.frame_start, scene.frame_end],
    }


def render_image(params):
    scene = bpy.context.scene
    if params.get("camera"):
        scene.camera = _get_object(params["camera"])
    if scene.camera is None:
        raise ValueError("no active camera; create one with camera_manage")

    save_path = params.get("save_path", "")
    r = scene.render
    saved = (r.filepath, r.image_settings.file_format, r.resolution_percentage)
    result = {}
    try:
        if save_path:
            r.filepath = save_path
            bpy.ops.render.render(write_still=True)
            result["saved_to"] = save_path
        if params.get("return_image", True):
            preview_path = os.path.join(tempfile.gettempdir(), "blender_mcp_render.jpg")
            max_size = int(params.get("max_size", 1024))
            base = max(r.resolution_x, r.resolution_y)
            r.resolution_percentage = max(1, min(100, int(100 * max_size / base)))
            r.filepath = preview_path
            r.image_settings.file_format = "JPEG"
            bpy.ops.render.render(write_still=True)
            with open(preview_path, "rb") as fh:
                data = fh.read()
            result["image_base64"] = base64.b64encode(data).decode("ascii")
            result["format"] = "jpeg"
    finally:
        r.filepath, r.image_settings.file_format, r.resolution_percentage = saved
    return result


def render_animation(params):
    scene = bpy.context.scene
    r = scene.render
    saved = (r.filepath, r.image_settings.file_format, scene.frame_start, scene.frame_end)
    try:
        r.filepath = params["output_path"]
        file_format = params.get("file_format", "FFMPEG")
        r.image_settings.file_format = file_format
        if file_format == "FFMPEG":
            r.ffmpeg.format = "MPEG4"
            r.ffmpeg.codec = "H264"
        if params.get("frame_start"):
            scene.frame_start = params["frame_start"]
        if params.get("frame_end"):
            scene.frame_end = params["frame_end"]
        bpy.ops.render.render(animation=True)
        return {
            "output_path": params["output_path"],
            "frames": [scene.frame_start, scene.frame_end],
        }
    finally:
        r.filepath, r.image_settings.file_format, scene.frame_start, scene.frame_end = saved
