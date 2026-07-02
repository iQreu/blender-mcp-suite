"""Ground-truth measurement and assertion handlers."""

import bpy
from mathutils import Vector

from .core import _get_object, _vec, _world_bbox


def scene_measure(params):
    what = params["what"]
    if what == "distance":
        a = _get_object(params["object_a"])
        if params.get("object_b"):
            b_pos = _get_object(params["object_b"]).matrix_world.translation
        elif params.get("point"):
            b_pos = Vector(params["point"])
        else:
            raise ValueError("distance needs object_b or point")
        return {"distance": round((a.matrix_world.translation - b_pos).length, 6)}
    if what == "gap":
        return {"gap": _surface_gap(params["object_a"], params["object_b"])}
    if what == "bounding_box":
        return _world_bbox(_get_object(params["object_a"])) or {}
    if what == "dimensions":
        return {"dimensions": _vec(_get_object(params["object_a"]).dimensions)}
    if what in ("vertex_count", "face_count"):
        obj = _get_object(params["object_a"])
        if obj.type != "MESH":
            raise ValueError(f"'{obj.name}' is not a mesh")
        mesh = _evaluated_mesh(obj)
        return {"vertex_count": len(mesh.vertices), "face_count": len(mesh.polygons)}
    if what == "world_position":
        return {"world_position": _vec(_get_object(params["object_a"]).matrix_world.translation)}
    raise ValueError(f"unknown measurement '{what}'")


def _evaluated_mesh(obj):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    return obj.evaluated_get(depsgraph).data


def _surface_gap(name_a, name_b):
    """Shortest mesh-surface distance (sampled at vertices, both directions)."""
    obj_a = _get_object(name_a)
    obj_b = _get_object(name_b)
    best = None
    for src, dst in ((obj_a, obj_b), (obj_b, obj_a)):
        if src.type != "MESH" or dst.type != "MESH":
            raise ValueError("gap requires two mesh objects")
        dst_inv = dst.matrix_world.inverted()
        src_mesh = _evaluated_mesh(src)
        for vertex in src_mesh.vertices:
            local_point = dst_inv @ (src.matrix_world @ vertex.co)
            found, closest, _normal, _index = dst.closest_point_on_mesh(local_point)
            if not found:
                continue
            distance = ((dst.matrix_world @ closest) - (src.matrix_world @ vertex.co)).length
            if best is None or distance < best:
                best = distance
    return round(best, 6) if best is not None else None


def scene_assert(params):
    check = params["check"]
    expected = params.get("expected") or {}
    tolerance = params.get("tolerance", 0.001)
    name = params.get("object_name", "")

    if check == "object_exists":
        exists = name in bpy.data.objects
        return {"passed": exists, "actual": {"exists": exists}}

    if check == "count_equals":
        obj_type = expected.get("type", "")
        objects = bpy.context.scene.objects
        actual = sum(1 for o in objects if not obj_type or o.type == obj_type)
        return {
            "passed": actual == expected.get("count", -1),
            "actual": {"count": actual, "type": obj_type or "ANY"},
        }

    obj = _get_object(name)

    if check == "transform_near":
        actual, failures = {}, []
        for field, attr in (
            ("location", "location"),
            ("rotation", "rotation_euler"),
            ("scale", "scale"),
        ):
            if field not in expected:
                continue
            current = list(getattr(obj, attr))
            actual[field] = _vec(current)
            for i, (want, have) in enumerate(zip(expected[field], current)):
                if abs(want - have) > tolerance:
                    failures.append(f"{field}[{i}]: expected {want}, got {round(have, 6)}")
        return {"passed": not failures, "actual": actual, "failures": failures}

    if check == "inside_bounds":
        bbox = _world_bbox(obj)
        low, high = expected["min"], expected["max"]
        inside = all(
            bbox["min"][i] >= low[i] - tolerance and bbox["max"][i] <= high[i] + tolerance
            for i in range(3)
        )
        return {"passed": inside, "actual": bbox}

    if check == "has_material":
        materials = [s.material.name for s in obj.material_slots if s.material]
        wanted = expected.get("material", "")
        passed = wanted in materials if wanted else bool(materials)
        return {"passed": passed, "actual": {"materials": materials}}

    if check == "has_modifier":
        mods = [{"name": m.name, "type": m.type} for m in obj.modifiers]
        if expected.get("name"):
            passed = any(m["name"] == expected["name"] for m in mods)
        elif expected.get("type"):
            passed = any(m["type"] == expected["type"] for m in mods)
        else:
            passed = bool(mods)
        return {"passed": passed, "actual": {"modifiers": mods}}

    raise ValueError(f"unknown assertion '{check}'")
