"""Modifier handlers."""

import bpy

from .core import _get_object


def _apply_settings(modifier, settings):
    applied = {}
    for key, value in settings.items():
        if not hasattr(modifier, key):
            raise KeyError(
                f"modifier '{modifier.name}' has no property '{key}'"
            )
        current = getattr(modifier, key)
        # Object-reference properties accept an object name string.
        if isinstance(value, str) and (current is None or isinstance(current, bpy.types.Object)):
            value = _get_object(value)
        setattr(modifier, key, value)
        applied[key] = value.name if isinstance(value, bpy.types.Object) else value
    return applied


def modifier_add(params):
    obj = _get_object(params["object_name"])
    modifier = obj.modifiers.new(
        name=params.get("name") or params["type"].title(), type=params["type"].upper()
    )
    applied = _apply_settings(modifier, params.get("settings") or {})
    return {"object": obj.name, "modifier": modifier.name, "type": modifier.type, "settings": applied}


def modifier_edit(params):
    obj = _get_object(params["object_name"])
    modifier = obj.modifiers.get(params["modifier_name"])
    if modifier is None:
        raise KeyError(
            f"modifier '{params['modifier_name']}' not on '{obj.name}'; has: "
            f"{[m.name for m in obj.modifiers]}"
        )
    applied = _apply_settings(modifier, params["settings"])
    return {"object": obj.name, "modifier": modifier.name, "settings": applied}


def modifier_apply_or_remove(params):
    obj = _get_object(params["object_name"])
    modifier = obj.modifiers.get(params["modifier_name"])
    if modifier is None:
        raise KeyError(f"modifier '{params['modifier_name']}' not on '{obj.name}'")
    op = params.get("op", "apply")
    if op == "apply":
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.modifier_apply(modifier=modifier.name)
    elif op == "remove":
        obj.modifiers.remove(modifier)
    else:
        raise ValueError(f"unknown op '{op}'")
    return {"object": obj.name, "op": op}


def modifier_list(params):
    obj = _get_object(params["object_name"])
    result = []
    for modifier in obj.modifiers:
        info = {"name": modifier.name, "type": modifier.type, "show_viewport": modifier.show_viewport}
        for prop in ("levels", "count", "width", "segments", "thickness", "operation", "ratio"):
            if hasattr(modifier, prop):
                value = getattr(modifier, prop)
                if isinstance(value, (int, float, str, bool)):
                    info[prop] = value
        if hasattr(modifier, "object") and modifier.object:
            info["object"] = modifier.object.name
        result.append(info)
    return {"object": obj.name, "modifiers": result}
