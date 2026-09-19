"""Vision handlers: multi-angle turntable renders + deterministic scene facts.

render_turntable orbits a temporary camera around the target's bounding
sphere and renders each azimuth offscreen (Workbench or EEVEE, low samples).
inspect_visual adds measured ground-truth facts so the driving model can
judge renders against numbers instead of guessing from pixels.
All prior render/camera state is restored in a try/finally.
"""

import base64
import math
import os
import tempfile

import bpy
from mathutils import Vector

from ..compat import eevee_engine_id
from .core import _get_object, _vec, _world_bbox

_TEMP_CAMERA = "MCP_TurntableCam"
_PAIRWISE_CAP = 40  # bbox-overlap checks are O(n^2); cap object count


def render_turntable(params):
    angles = max(1, min(12, int(params.get("angles", 4))))
    elevation_deg = max(-89.0, min(89.0, float(params.get("elevation_deg", 20.0))))
    max_size = max(64, min(2048, int(params.get("max_size", 768))))
    shading = params.get("shading", "material")
    if shading not in ("solid", "material", "rendered"):
        raise ValueError(f"unknown shading '{shading}' (solid|material|rendered)")
    transparent = bool(params.get("transparent_bg", False))

    center, radius, framed = _bounding_sphere(params.get("target", ""))
    scene = bpy.context.scene
    saved = _save_state(scene)
    cam_obj = None
    cam_data = None
    shots = []
    fmt = "png" if transparent else "jpeg"
    try:
        cam_data = bpy.data.cameras.new(_TEMP_CAMERA)
        cam_obj = bpy.data.objects.new(_TEMP_CAMERA, cam_data)
        scene.collection.objects.link(cam_obj)
        scene.camera = cam_obj

        r = scene.render
        r.resolution_x = max_size
        r.resolution_y = max_size
        r.resolution_percentage = 100
        r.film_transparent = transparent
        if transparent:
            r.image_settings.file_format = "PNG"
            r.image_settings.color_mode = "RGBA"
        else:
            r.image_settings.file_format = "JPEG"
            r.image_settings.quality = 85
        _apply_shading(scene, shading)

        fov = cam_data.angle or math.radians(50)
        distance = 1.15 * radius / math.tan(fov / 2.0)
        elevation = math.radians(elevation_deg)
        path = os.path.join(
            tempfile.gettempdir(),
            "blender_mcp_turntable." + ("png" if transparent else "jpg"),
        )
        for i in range(angles):
            azimuth = 2.0 * math.pi * i / angles
            offset = Vector((
                math.cos(elevation) * math.cos(azimuth),
                math.cos(elevation) * math.sin(azimuth),
                math.sin(elevation),
            ))
            cam_obj.location = center + offset * distance
            view = center - cam_obj.location
            cam_obj.rotation_euler = view.to_track_quat("-Z", "Y").to_euler()
            bpy.context.view_layer.update()
            r.filepath = path
            bpy.ops.render.render(write_still=True)
            with open(path, "rb") as fh:
                data = fh.read()
            shots.append({
                "image_base64": base64.b64encode(data).decode("ascii"),
                "azimuth_deg": round(math.degrees(azimuth), 2),
                "elevation_deg": round(elevation_deg, 2),
                "distance": round(distance, 4),
            })
    finally:
        _restore_state(scene, saved)
        if cam_obj is not None:
            bpy.data.objects.remove(cam_obj, do_unlink=True)
        if cam_data is not None:
            bpy.data.cameras.remove(cam_data)

    return {
        "shots": shots,
        "format": fmt,
        "shading": shading,
        "framed": framed,
        "center": _vec(center),
        "radius": round(radius, 6),
    }


def inspect_visual(params):
    result = render_turntable({
        "target": params.get("target", ""),
        "angles": params.get("angles", 4),
        "max_size": params.get("max_size", 768),
        "shading": "material",
    })
    result["facts"] = _gather_facts()
    return result


def _bounding_sphere(target):
    """World-space bounding sphere of the target object (or all visible meshes)."""
    scene = bpy.context.scene
    if target:
        objects = [_get_object(target)]
    else:
        objects = [
            o for o in scene.objects
            if o.type == "MESH" and not o.hide_viewport and not o.hide_render
        ]
        if not objects:
            raise ValueError("no visible mesh objects to frame")
    points = []
    for obj in objects:
        if obj.bound_box:
            points.extend(obj.matrix_world @ Vector(c) for c in obj.bound_box)
        else:
            points.append(obj.matrix_world.translation.copy())
    center = sum(points, Vector()) / len(points)
    radius = max((p - center).length for p in points) or 1.0
    return center, radius, [o.name for o in objects]


def _apply_shading(scene, shading):
    if shading == "solid":
        scene.render.engine = "BLENDER_WORKBENCH"
        return
    scene.render.engine = eevee_engine_id()
    if hasattr(scene, "eevee"):
        # keep it fast: turntables are for looking, not final output
        scene.eevee.taa_render_samples = 8 if shading == "material" else 32


def _save_state(scene):
    r = scene.render
    return {
        "camera": scene.camera,
        "engine": r.engine,
        "filepath": r.filepath,
        "file_format": r.image_settings.file_format,
        "color_mode": r.image_settings.color_mode,
        "quality": r.image_settings.quality,
        "resolution_x": r.resolution_x,
        "resolution_y": r.resolution_y,
        "resolution_percentage": r.resolution_percentage,
        "film_transparent": r.film_transparent,
        "eevee_samples": scene.eevee.taa_render_samples if hasattr(scene, "eevee") else None,
    }


def _restore_state(scene, saved):
    r = scene.render
    scene.camera = saved["camera"]
    r.engine = saved["engine"]
    r.filepath = saved["filepath"]
    r.image_settings.file_format = saved["file_format"]
    r.image_settings.color_mode = saved["color_mode"]
    r.image_settings.quality = saved["quality"]
    r.resolution_x = saved["resolution_x"]
    r.resolution_y = saved["resolution_y"]
    r.resolution_percentage = saved["resolution_percentage"]
    r.film_transparent = saved["film_transparent"]
    if saved["eevee_samples"] is not None and hasattr(scene, "eevee"):
        scene.eevee.taa_render_samples = saved["eevee_samples"]


def _gather_facts():
    """Deterministic ground truth for critique: per-object stats, bbox
    overlaps between distinct objects, below-z0 objects, missing materials."""
    scene = bpy.context.scene
    visible = [o for o in scene.objects if o.type == "MESH" and not o.hide_viewport]
    objects = []
    no_material = []
    below_z0 = []
    bboxes = {}
    for obj in visible:
        bbox = _world_bbox(obj)
        bboxes[obj.name] = bbox
        materials = [s.material.name for s in obj.material_slots if s.material]
        objects.append({
            "name": obj.name,
            "dimensions": _vec(obj.dimensions),
            "location": _vec(obj.matrix_world.translation),
            "poly_count": len(obj.data.polygons),
            "materials": materials,
            "world_bounds": bbox,
        })
        if not materials:
            no_material.append(obj.name)
        if bbox and bbox["min"][2] < -1e-4:
            below_z0.append({"name": obj.name, "min_z": bbox["min"][2]})

    overlaps = []
    names = [o.name for o in visible][:_PAIRWISE_CAP]
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, b = bboxes[names[i]], bboxes[names[j]]
            if not a or not b:
                continue
            depth = [
                min(a["max"][k], b["max"][k]) - max(a["min"][k], b["min"][k])
                for k in range(3)
            ]
            if all(d > 1e-6 for d in depth):
                overlaps.append({
                    "a": names[i],
                    "b": names[j],
                    "overlap_depth": [round(d, 6) for d in depth],
                })

    return {
        "object_count": len(visible),
        "objects": objects,
        "bbox_overlaps": overlaps,
        "below_z0": below_z0,
        "no_material": no_material,
        "pairwise_capped": len(visible) > _PAIRWISE_CAP,
    }
