"""Light, camera and world-environment handlers."""

import math
import os

import bpy
from mathutils import Vector

from .core import _get_object, _vec


def light_manage(params):
    op = params.get("op", "create")
    if op == "list":
        return {
            "lights": [
                {
                    "name": o.name,
                    "type": o.data.type,
                    "location": _vec(o.location),
                    "energy": o.data.energy,
                }
                for o in bpy.context.scene.objects
                if o.type == "LIGHT"
            ]
        }
    if op == "create":
        light_data = bpy.data.lights.new(
            name=params.get("name") or "Light", type=params.get("type", "POINT").upper()
        )
        obj = bpy.data.objects.new(light_data.name, light_data)
        bpy.context.scene.collection.objects.link(obj)
    elif op == "edit":
        obj = _get_object(params["name"])
        if obj.type != "LIGHT":
            raise ValueError(f"'{obj.name}' is not a light")
        light_data = obj.data
    else:
        raise ValueError(f"unknown op '{op}'")

    if params.get("location"):
        obj.location = params["location"]
    if params.get("rotation"):
        obj.rotation_euler = params["rotation"]
    if params.get("energy") is not None:
        light_data.energy = params["energy"]
    if params.get("color"):
        light_data.color = params["color"][:3]
    size = params.get("size")
    if size is not None:
        if light_data.type == "AREA":
            light_data.size = size
        elif light_data.type == "SPOT":
            light_data.spot_blend = min(size, 1.0)
        elif hasattr(light_data, "shadow_soft_size"):
            light_data.shadow_soft_size = size
    return {"light": obj.name, "type": light_data.type, "energy": light_data.energy}


def camera_manage(params):
    op = params.get("op", "create")
    scene = bpy.context.scene
    if op == "list":
        return {
            "cameras": [
                {"name": o.name, "location": _vec(o.location), "focal_length": o.data.lens}
                for o in scene.objects
                if o.type == "CAMERA"
            ],
            "active": scene.camera.name if scene.camera else None,
        }
    if op == "create":
        camera_data = bpy.data.cameras.new(name=params.get("name") or "Camera")
        obj = bpy.data.objects.new(camera_data.name, camera_data)
        scene.collection.objects.link(obj)
    elif op == "edit":
        obj = _get_object(params["name"])
        if obj.type != "CAMERA":
            raise ValueError(f"'{obj.name}' is not a camera")
    else:
        raise ValueError(f"unknown op '{op}'")

    if params.get("location"):
        obj.location = params["location"]
    if params.get("rotation"):
        obj.rotation_euler = params["rotation"]
    if params.get("focal_length"):
        obj.data.lens = params["focal_length"]
    if params.get("set_active", True):
        scene.camera = obj
    return {"camera": obj.name, "active": scene.camera.name if scene.camera else None}


def camera_frame_objects(params):
    scene = bpy.context.scene
    camera = _get_object(params["camera"]) if params.get("camera") else scene.camera
    if camera is None:
        raise ValueError("no camera; create one with camera_manage")

    names = params.get("object_names") or [
        o.name for o in scene.objects if o.type == "MESH" and not o.hide_viewport
    ]
    if not names:
        raise ValueError("no objects to frame")
    points = []
    for name in names:
        obj = _get_object(name)
        points.extend(obj.matrix_world @ Vector(c) for c in obj.bound_box)
    center = sum(points, Vector()) / len(points)
    radius = max((p - center).length for p in points) or 1.0

    direction = camera.location - center
    if direction.length < 1e-6:
        direction = Vector((1.0, -1.0, 0.8))
    direction.normalize()
    fov = camera.data.angle or math.radians(50)
    distance = params.get("margin", 1.1) * radius / math.tan(fov / 2)
    camera.location = center + direction * distance
    camera.rotation_euler = (-direction).to_track_quat("-Z", "Y").to_euler()
    scene.camera = camera
    bpy.context.view_layer.update()
    return {
        "camera": camera.name,
        "location": _vec(camera.location),
        "framed": names,
        "target_center": _vec(center),
    }


def world_environment(params):
    scene = bpy.context.scene
    if scene.world is None:
        scene.world = bpy.data.worlds.new("World")
    world = scene.world
    world.use_nodes = True
    tree = world.node_tree
    background = next((n for n in tree.nodes if n.type == "BACKGROUND"), None)
    output = next((n for n in tree.nodes if n.type == "OUTPUT_WORLD"), None)
    if background is None:
        background = tree.nodes.new("ShaderNodeBackground")
        tree.links.new(background.outputs["Background"], output.inputs["Surface"])

    background.inputs["Strength"].default_value = params.get("strength", 1.0)

    if params.get("hdri_path"):
        env = next((n for n in tree.nodes if n.type == "TEX_ENVIRONMENT"), None)
        if env is None:
            env = tree.nodes.new("ShaderNodeTexEnvironment")
            env.location = (-300, 0)
        env.image = bpy.data.images.load(
            os.path.abspath(params["hdri_path"]), check_existing=True
        )
        tree.links.new(env.outputs["Color"], background.inputs["Color"])
        if params.get("rotation_z"):
            mapping = next((n for n in tree.nodes if n.type == "MAPPING"), None)
            if mapping is None:
                coord = tree.nodes.new("ShaderNodeTexCoord")
                coord.location = (-700, 0)
                mapping = tree.nodes.new("ShaderNodeMapping")
                mapping.location = (-500, 0)
                tree.links.new(coord.outputs["Generated"], mapping.inputs["Vector"])
                tree.links.new(mapping.outputs["Vector"], env.inputs["Vector"])
            mapping.inputs["Rotation"].default_value[2] = params["rotation_z"]
        return {"world": "hdri", "path": params["hdri_path"]}

    if params.get("color"):
        color = list(params["color"][:3]) + [1.0]
        background.inputs["Color"].default_value = color
        return {"world": "color", "color": color[:3]}
    return {"world": "unchanged"}


def depth_of_field(params):
    scene = bpy.context.scene
    camera = _get_object(params["camera"]) if params.get("camera") else scene.camera
    if camera is None or camera.type != "CAMERA":
        raise ValueError("no camera")
    dof = camera.data.dof
    dof.use_dof = params.get("enabled", True)
    if params.get("focus_object"):
        dof.focus_object = _get_object(params["focus_object"])
    else:
        dof.focus_object = None
        dof.focus_distance = params.get("focus_distance", 10.0)
    dof.aperture_fstop = params.get("f_stop", 2.8)
    return {
        "camera": camera.name,
        "dof_enabled": dof.use_dof,
        "f_stop": dof.aperture_fstop,
    }
