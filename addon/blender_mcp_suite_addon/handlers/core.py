"""Core handlers: ping, scene info, object CRUD, selection, history, execute_code."""

import contextlib
import io
import json
import math

import bpy
from mathutils import Vector


def _vec(v):
    return [round(float(c), 6) for c in v]


def _object_summary(obj):
    return {
        "name": obj.name,
        "type": obj.type,
        "location": _vec(obj.location),
        "rotation_euler": _vec(obj.rotation_euler),
        "scale": _vec(obj.scale),
        "dimensions": _vec(obj.dimensions),
        "visible": not obj.hide_viewport,
        "parent": obj.parent.name if obj.parent else None,
    }


def ping(params):
    from .. import bl_info
    from ..compat import PROTOCOL_VERSION

    return {
        "blender_version": bpy.app.version_string,
        "addon_version": ".".join(map(str, bl_info["version"])),
        "protocol_version": PROTOCOL_VERSION,
        "background": bpy.app.background,
    }


def scene_info(params):
    scene = bpy.context.scene
    mode = params.get("mode", "overview")
    if mode == "objects":
        return {"objects": [_object_summary(o) for o in scene.objects]}
    if mode == "hierarchy":
        def children_of(parent):
            return {
                o.name: children_of(o)
                for o in scene.objects
                if o.parent == parent
            }
        return {"hierarchy": children_of(None)}
    if mode == "stats":
        verts = sum(len(o.data.vertices) for o in scene.objects if o.type == "MESH")
        faces = sum(len(o.data.polygons) for o in scene.objects if o.type == "MESH")
        return {
            "total_vertices": verts,
            "total_faces": faces,
            "materials": len(bpy.data.materials),
            "objects_by_type": _count_by_type(scene),
        }
    counts = _count_by_type(scene)
    return {
        "scene_name": scene.name,
        "object_count": len(scene.objects),
        "objects_by_type": counts,
        "object_names": [o.name for o in scene.objects][:100],
        "active_object": bpy.context.view_layer.objects.active.name
        if bpy.context.view_layer.objects.active
        else None,
        "frame_range": [scene.frame_start, scene.frame_end],
        "current_frame": scene.frame_current,
        "render_engine": scene.render.engine,
    }


def _count_by_type(scene):
    counts = {}
    for obj in scene.objects:
        counts[obj.type] = counts.get(obj.type, 0) + 1
    return counts


def object_inspect(params):
    obj = _get_object(params["name"])
    info = _object_summary(obj)
    info["materials"] = [s.material.name for s in obj.material_slots if s.material]
    info["modifiers"] = [{"name": m.name, "type": m.type} for m in obj.modifiers]
    info["constraints"] = [{"name": c.name, "type": c.type} for c in obj.constraints]
    info["children"] = [c.name for c in obj.children]
    if obj.type == "MESH":
        info["mesh"] = {
            "vertices": len(obj.data.vertices),
            "edges": len(obj.data.edges),
            "faces": len(obj.data.polygons),
            "uv_layers": [uv.name for uv in obj.data.uv_layers],
        }
    world_bbox = _world_bbox(obj)
    if world_bbox:
        info["world_bounds"] = world_bbox
    return info


def _world_bbox(obj):
    if not obj.bound_box:
        return None
    corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    return {
        "min": _vec([min(c[i] for c in corners) for i in range(3)]),
        "max": _vec([max(c[i] for c in corners) for i in range(3)]),
        "center": _vec([
            (min(c[i] for c in corners) + max(c[i] for c in corners)) / 2 for i in range(3)
        ]),
    }


def _get_object(name):
    obj = bpy.data.objects.get(name)
    if obj is None:
        raise KeyError(f"object '{name}' not found; scene has: "
                       f"{[o.name for o in bpy.context.scene.objects][:30]}")
    return obj


_PRIMITIVE_OPS = {
    "cube": lambda p: bpy.ops.mesh.primitive_cube_add(size=p.get("size", 2.0)),
    "sphere": lambda p: bpy.ops.mesh.primitive_uv_sphere_add(
        radius=p.get("radius", 1.0),
        segments=p.get("segments", 32),
        ring_count=p.get("rings", 16),
    ),
    "cylinder": lambda p: bpy.ops.mesh.primitive_cylinder_add(
        radius=p.get("radius", 1.0), depth=p.get("depth", 2.0),
        vertices=p.get("vertices", 32),
    ),
    "plane": lambda p: bpy.ops.mesh.primitive_plane_add(size=p.get("size", 2.0)),
    "cone": lambda p: bpy.ops.mesh.primitive_cone_add(
        radius1=p.get("radius", 1.0), depth=p.get("depth", 2.0),
        vertices=p.get("vertices", 32),
    ),
    "torus": lambda p: bpy.ops.mesh.primitive_torus_add(
        major_radius=p.get("major_radius", 1.0),
        minor_radius=p.get("minor_radius", 0.25),
    ),
}


def object_create(params):
    obj_type = params["type"].lower()
    extra = params.get("params") or {}
    if obj_type in _PRIMITIVE_OPS:
        _PRIMITIVE_OPS[obj_type](extra)
        obj = bpy.context.view_layer.objects.active
    elif obj_type == "empty":
        obj = bpy.data.objects.new(params.get("name") or "Empty", None)
        bpy.context.scene.collection.objects.link(obj)
    elif obj_type == "text":
        curve = bpy.data.curves.new("Text", type="FONT")
        curve.body = extra.get("text", "Text")
        obj = bpy.data.objects.new(params.get("name") or "Text", curve)
        bpy.context.scene.collection.objects.link(obj)
    elif obj_type == "curve":
        curve = bpy.data.curves.new("Curve", type="CURVE")
        curve.dimensions = "3D"
        spline = curve.splines.new("BEZIER")
        points = extra.get("points", [[0, 0, 0], [1, 0, 0]])
        spline.bezier_points.add(len(points) - 1)
        for bp, coord in zip(spline.bezier_points, points):
            bp.co = coord
            bp.handle_left_type = bp.handle_right_type = "AUTO"
        obj = bpy.data.objects.new(params.get("name") or "Curve", curve)
        bpy.context.scene.collection.objects.link(obj)
    else:
        raise ValueError(f"unknown object type '{obj_type}'")

    if params.get("name"):
        obj.name = params["name"]
    if params.get("location"):
        obj.location = params["location"]
    if params.get("rotation"):
        obj.rotation_euler = params["rotation"]
    if params.get("scale"):
        obj.scale = params["scale"]
    bpy.context.view_layer.update()
    return _object_summary(obj)


def object_modify(params):
    modified = []
    for name in params["names"]:
        obj = _get_object(name)
        if params.get("location") is not None:
            obj.location = params["location"]
        if params.get("rotation") is not None:
            obj.rotation_euler = params["rotation"]
        if params.get("scale") is not None:
            obj.scale = params["scale"]
        if params.get("visible") is not None:
            obj.hide_viewport = not params["visible"]
            obj.hide_render = not params["visible"]
        parent = params.get("parent", "")
        if parent == "NONE":
            obj.parent = None
        elif parent:
            obj.parent = _get_object(parent)
        if params.get("set_origin"):
            _set_origin(obj, params["set_origin"])
        if params.get("rename"):
            if len(params["names"]) > 1:
                raise ValueError("rename requires exactly one object")
            obj.name = params["rename"]
        modified.append(_object_summary(obj))
    bpy.context.view_layer.update()
    return {"modified": modified}


def _set_origin(obj, mode):
    modes = {
        "geometry": "ORIGIN_GEOMETRY",
        "cursor": "ORIGIN_CURSOR",
        "center_of_mass": "ORIGIN_CENTER_OF_MASS",
    }
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.origin_set(type=modes.get(mode, "ORIGIN_GEOMETRY"))


def object_delete(params):
    deleted = []
    for name in params["names"]:
        obj = _get_object(name)
        bpy.data.objects.remove(obj, do_unlink=True)
        deleted.append(name)
    return {"deleted": deleted}


def object_duplicate(params):
    obj = _get_object(params["name"])
    copy = obj.copy()
    if obj.data is not None and not params.get("linked"):
        copy.data = obj.data.copy()
    bpy.context.scene.collection.objects.link(copy)
    if params.get("new_name"):
        copy.name = params["new_name"]
    if params.get("offset"):
        for i, delta in enumerate(params["offset"]):
            copy.location[i] += delta
    bpy.context.view_layer.update()
    return _object_summary(copy)


def select_objects(params):
    bpy.ops.object.select_all(action="DESELECT")
    for name in params["names"]:
        _get_object(name).select_set(True)
    active = params.get("active") or (params["names"][-1] if params["names"] else "")
    if active:
        bpy.context.view_layer.objects.active = _get_object(active)
    return {
        "selected": params["names"],
        "active": bpy.context.view_layer.objects.active.name
        if bpy.context.view_layer.objects.active
        else None,
    }


def history(params):
    op = params.get("op", "checkpoint")
    if op == "checkpoint":
        bpy.ops.ed.undo_push(message="mcp checkpoint")
        return {"ok": True, "op": op}
    if op == "undo":
        bpy.ops.ed.undo()
        return {"ok": True, "op": op}
    if op == "redo":
        bpy.ops.ed.redo()
        return {"ok": True, "op": op}
    raise ValueError(f"unknown history op '{op}'")


def execute_code(params):
    code = params["code"]
    stdout = io.StringIO()
    namespace = {"bpy": bpy, "math": math}
    with contextlib.redirect_stdout(stdout):
        exec(code, namespace)  # noqa: S102 - explicit, documented tool
    result = namespace.get("result")
    payload = {"stdout": stdout.getvalue()[:20000]}
    if result is not None:
        try:
            json.dumps(result)
            payload["result"] = result
        except (TypeError, ValueError):
            payload["result"] = repr(result)[:20000]
    return payload
