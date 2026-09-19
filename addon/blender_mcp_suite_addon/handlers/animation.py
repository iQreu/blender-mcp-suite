"""Animation and constraint handlers."""

import bpy

from ..compat import get_action_fcurves
from .core import _get_object, _vec

_CHANNELS = ("location", "rotation_euler", "scale")


def anim_keyframe(params):
    obj = _get_object(params["object_name"])
    frame = params.get("frame", 1)
    channels = params.get("channels") or list(_CHANNELS)
    channels = [c if c != "rotation" else "rotation_euler" for c in channels]
    op = params.get("op", "insert")
    for channel in channels:
        if channel not in _CHANNELS:
            raise ValueError(f"unknown channel '{channel}'")
        if op == "insert":
            obj.keyframe_insert(data_path=channel, frame=frame)
        elif op == "delete":
            try:
                obj.keyframe_delete(data_path=channel, frame=frame)
            except RuntimeError:
                pass  # no keyframe on that channel/frame
        else:
            raise ValueError(f"unknown op '{op}'")
    return {"object": obj.name, "op": op, "frame": frame, "channels": channels}


def anim_animate_transform(params):
    obj = _get_object(params["object_name"])
    inserted = 0
    for key in params["keyframes"]:
        frame = key["frame"]
        if key.get("location") is not None:
            obj.location = key["location"]
            obj.keyframe_insert(data_path="location", frame=frame)
            inserted += 1
        if key.get("rotation") is not None:
            obj.rotation_euler = key["rotation"]
            obj.keyframe_insert(data_path="rotation_euler", frame=frame)
            inserted += 1
        if key.get("scale") is not None:
            obj.scale = key["scale"]
            obj.keyframe_insert(data_path="scale", frame=frame)
            inserted += 1
    return {"object": obj.name, "keyframes_inserted": inserted}


def anim_timeline(params):
    scene = bpy.context.scene
    if params.get("frame_start") is not None:
        scene.frame_start = params["frame_start"]
    if params.get("frame_end") is not None:
        scene.frame_end = params["frame_end"]
    if params.get("fps") is not None:
        scene.render.fps = params["fps"]
    if params.get("current_frame") is not None:
        scene.frame_set(params["current_frame"])
    return {
        "frame_start": scene.frame_start,
        "frame_end": scene.frame_end,
        "fps": scene.render.fps,
        "current_frame": scene.frame_current,
    }


def anim_fcurve_edit(params):
    obj = _get_object(params["object_name"])
    if obj.animation_data is None or obj.animation_data.action is None:
        raise ValueError(f"'{obj.name}' has no animation")
    data_path = params.get("data_path", "")
    interpolation = params.get("interpolation", "BEZIER")
    easing = params.get("easing", "AUTO")
    edited = 0
    fcurves = get_action_fcurves(
        obj.animation_data.action,
        slot=getattr(obj.animation_data, "action_slot", None),
    )
    for fcurve in fcurves:
        if data_path and fcurve.data_path != data_path:
            continue
        for keyframe in fcurve.keyframe_points:
            keyframe.interpolation = interpolation
            keyframe.easing = easing
        edited += 1
    return {"object": obj.name, "fcurves_edited": edited}


def anim_playback_preview(params):
    scene = bpy.context.scene
    scene.frame_set(params["frame"])
    objects = []
    for obj in scene.objects:
        if obj.animation_data and obj.animation_data.action:
            objects.append(
                {
                    "name": obj.name,
                    "location": _vec(obj.matrix_world.translation),
                    "rotation_euler": _vec(obj.rotation_euler),
                    "scale": _vec(obj.scale),
                }
            )
    return {"frame": scene.frame_current, "animated_objects": objects}


def constraint_manage(params):
    obj = _get_object(params["object_name"])
    op = params.get("op", "add")
    if op == "list":
        return {
            "object": obj.name,
            "constraints": [{"name": c.name, "type": c.type} for c in obj.constraints],
        }
    if op == "add":
        constraint = obj.constraints.new(type=params["type"].upper())
        if params.get("constraint_name"):
            constraint.name = params["constraint_name"]
        if params.get("target"):
            constraint.target = _get_object(params["target"])
        for key, value in (params.get("settings") or {}).items():
            setattr(constraint, key, value)
        return {"object": obj.name, "constraint": constraint.name, "type": constraint.type}
    constraint = obj.constraints.get(params.get("constraint_name", ""))
    if constraint is None:
        raise KeyError(
            f"constraint '{params.get('constraint_name')}' not on '{obj.name}'"
        )
    if op == "edit":
        if params.get("target"):
            constraint.target = _get_object(params["target"])
        for key, value in (params.get("settings") or {}).items():
            setattr(constraint, key, value)
        return {"object": obj.name, "constraint": constraint.name}
    if op == "remove":
        obj.constraints.remove(constraint)
        return {"object": obj.name, "removed": params["constraint_name"]}
    raise ValueError(f"unknown op '{op}'")
