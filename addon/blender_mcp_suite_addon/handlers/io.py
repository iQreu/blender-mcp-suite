"""Import/export handlers."""

import os

import bpy


def _infer_format(path, explicit=""):
    if explicit:
        return explicit.lower()
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    return {"glb": "gltf", "usdc": "usd", "usdz": "usd", "usda": "usd"}.get(ext, ext)


_IMPORTERS = {
    "obj": lambda p: bpy.ops.wm.obj_import(filepath=p),
    "fbx": lambda p: bpy.ops.import_scene.fbx(filepath=p),
    "gltf": lambda p: bpy.ops.import_scene.gltf(filepath=p),
    "stl": lambda p: bpy.ops.wm.stl_import(filepath=p),
    "usd": lambda p: bpy.ops.wm.usd_import(filepath=p),
    "ply": lambda p: bpy.ops.wm.ply_import(filepath=p),
}


def import_asset(params):
    path = os.path.abspath(params["path"])
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    fmt = _infer_format(path, params.get("format", ""))
    importer = _IMPORTERS.get(fmt)
    if importer is None:
        raise ValueError(f"unsupported import format '{fmt}'")
    before = set(bpy.data.objects)
    importer(path)
    imported = [o.name for o in bpy.data.objects if o not in before]
    return {"imported": imported, "format": fmt}


def export_scene(params):
    path = os.path.abspath(params["path"])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fmt = _infer_format(path, params.get("format", ""))
    selected_only = params.get("selected_only", False)

    if params.get("object_names"):
        bpy.ops.object.select_all(action="DESELECT")
        for name in params["object_names"]:
            obj = bpy.data.objects.get(name)
            if obj is None:
                raise KeyError(f"object '{name}' not found")
            obj.select_set(True)
        selected_only = True

    if fmt == "obj":
        bpy.ops.wm.obj_export(filepath=path, export_selected_objects=selected_only)
    elif fmt == "fbx":
        bpy.ops.export_scene.fbx(filepath=path, use_selection=selected_only)
    elif fmt == "gltf":
        bpy.ops.export_scene.gltf(filepath=path, use_selection=selected_only)
    elif fmt == "stl":
        bpy.ops.wm.stl_export(filepath=path, export_selected_objects=selected_only)
    elif fmt == "usd":
        bpy.ops.wm.usd_export(filepath=path, selected_objects_only=selected_only)
    elif fmt == "ply":
        bpy.ops.wm.ply_export(filepath=path, export_selected_objects=selected_only)
    else:
        raise ValueError(f"unsupported export format '{fmt}'")
    return {"exported_to": path, "format": fmt, "selected_only": selected_only}


def append_from_blend(params):
    path = os.path.abspath(params["path"])
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    data_type = params["data_type"]
    name = params["name"]
    directory = os.path.join(path, data_type)
    bpy.ops.wm.append(
        filepath=os.path.join(directory, name),
        directory=directory,
        filename=name,
    )
    return {"appended": name, "data_type": data_type, "from": path}
