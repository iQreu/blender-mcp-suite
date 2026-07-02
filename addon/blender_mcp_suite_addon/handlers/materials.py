"""Material and shader-node handlers."""

import os

import bpy

from .core import _get_object


def _get_material(name):
    material = bpy.data.materials.get(name)
    if material is None:
        raise KeyError(f"material '{name}' not found")
    return material


def _principled(material):
    node = next(
        (n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None
    )
    if node is None:
        raise ValueError(f"material '{material.name}' has no Principled BSDF")
    return node


def _set_input(node, input_name, value):
    socket = node.inputs.get(input_name)
    if socket is None:
        available = [s.name for s in node.inputs]
        raise KeyError(f"input '{input_name}' not on node '{node.name}'; has: {available}")
    if socket.type == "RGBA" and len(value) == 3:
        value = list(value) + [1.0]
    socket.default_value = value


def material_create(params):
    material = bpy.data.materials.new(name=params["name"])
    material.use_nodes = True
    bsdf = _principled(material)
    if params.get("base_color"):
        _set_input(bsdf, "Base Color", params["base_color"])
    _set_input(bsdf, "Metallic", params.get("metallic", 0.0))
    _set_input(bsdf, "Roughness", params.get("roughness", 0.5))
    _set_input(bsdf, "Alpha", params.get("alpha", 1.0))
    if params.get("emission_strength", 0.0) > 0:
        if params.get("emission_color"):
            _set_input(bsdf, "Emission Color", params["emission_color"])
        _set_input(bsdf, "Emission Strength", params["emission_strength"])
    for input_name, value in (params.get("extra") or {}).items():
        _set_input(bsdf, input_name, value)
    if params.get("alpha", 1.0) < 1.0:
        material.blend_method = "BLEND"
    return {"material": material.name}


def material_assign(params):
    material = _get_material(params["material_name"])
    slot = params.get("slot", -1)
    assigned = []
    for name in params["object_names"]:
        obj = _get_object(name)
        if not hasattr(obj.data, "materials"):
            raise ValueError(f"'{name}' cannot take materials")
        if slot >= 0 and slot < len(obj.data.materials):
            obj.data.materials[slot] = material
        elif obj.data.materials:
            obj.data.materials[0] = material
        else:
            obj.data.materials.append(material)
        assigned.append(name)
    return {"material": material.name, "assigned_to": assigned}


def material_inspect(params):
    material = _get_material(params["material_name"])
    if not material.use_nodes:
        return {"material": material.name, "use_nodes": False}
    nodes = []
    for node in material.node_tree.nodes:
        inputs = {}
        for socket in node.inputs:
            if socket.is_linked or not hasattr(socket, "default_value"):
                continue
            value = socket.default_value
            try:
                inputs[socket.name] = list(value)
            except TypeError:
                inputs[socket.name] = value if isinstance(value, (int, float, str, bool)) else str(value)
        nodes.append({"name": node.name, "type": node.type, "inputs": inputs})
    links = [
        {
            "from": f"{l.from_node.name}.{l.from_socket.name}",
            "to": f"{l.to_node.name}.{l.to_socket.name}",
        }
        for l in material.node_tree.links
    ]
    return {"material": material.name, "nodes": nodes, "links": links}


def shader_node_add(params):
    material = _get_material(params["material_name"])
    material.use_nodes = True
    inputs = dict(params.get("inputs") or {})
    node = material.node_tree.nodes.new(type=params["node_type"])
    if params.get("node_name"):
        node.name = node.label = params["node_name"]
    if params.get("location"):
        node.location = params["location"]
    image_path = inputs.pop("image_path", None)
    if image_path and node.type == "TEX_IMAGE":
        node.image = bpy.data.images.load(os.path.abspath(image_path), check_existing=True)
    for input_name, value in inputs.items():
        _set_input(node, input_name, value)
    return {"node": node.name, "type": node.type}


def shader_node_connect(params):
    material = _get_material(params["material_name"])
    tree = material.node_tree
    from_node = tree.nodes.get(params["from_node"])
    to_node = tree.nodes.get(params["to_node"])
    if from_node is None or to_node is None:
        raise KeyError(
            f"node not found; material has: {[n.name for n in tree.nodes]}"
        )
    from_socket = from_node.outputs.get(params["from_socket"])
    to_socket = to_node.inputs.get(params["to_socket"])
    if from_socket is None:
        raise KeyError(f"output '{params['from_socket']}' not on '{from_node.name}': "
                       f"{[s.name for s in from_node.outputs]}")
    if to_socket is None:
        raise KeyError(f"input '{params['to_socket']}' not on '{to_node.name}': "
                       f"{[s.name for s in to_node.inputs]}")
    tree.links.new(from_socket, to_socket)
    return {"connected": f"{from_node.name}.{from_socket.name} -> {to_node.name}.{to_socket.name}"}


def shader_node_set_value(params):
    material = _get_material(params["material_name"])
    node = material.node_tree.nodes.get(params["node_name"])
    if node is None:
        raise KeyError(f"node '{params['node_name']}' not found")
    _set_input(node, params["input_name"], params["value"])
    return {"node": node.name, "input": params["input_name"]}


def material_texture_setup(params):
    """Wire a complete PBR texture set into a (new or existing) material."""
    name = params["material_name"]
    material = bpy.data.materials.get(name)
    if material is None:
        material = bpy.data.materials.new(name=name)
    material.use_nodes = True
    tree = material.node_tree
    bsdf = _principled(material)

    coord = tree.nodes.new("ShaderNodeTexCoord")
    coord.location = (-1000, 0)
    mapping = tree.nodes.new("ShaderNodeMapping")
    mapping.location = (-800, 0)
    scale = params.get("scale", 1.0)
    mapping.inputs["Scale"].default_value = (scale, scale, scale)
    tree.links.new(coord.outputs["UV"], mapping.inputs["Vector"])

    def image_node(path, y, non_color=False):
        node = tree.nodes.new("ShaderNodeTexImage")
        node.location = (-500, y)
        node.image = bpy.data.images.load(os.path.abspath(path), check_existing=True)
        if non_color:
            node.image.colorspace_settings.name = "Non-Color"
        tree.links.new(mapping.outputs["Vector"], node.inputs["Vector"])
        return node

    wired = []
    if params.get("diffuse_path"):
        node = image_node(params["diffuse_path"], 300)
        tree.links.new(node.outputs["Color"], bsdf.inputs["Base Color"])
        wired.append("diffuse")
    if params.get("roughness_path"):
        node = image_node(params["roughness_path"], 0, non_color=True)
        tree.links.new(node.outputs["Color"], bsdf.inputs["Roughness"])
        wired.append("roughness")
    if params.get("metallic_path"):
        node = image_node(params["metallic_path"], -300, non_color=True)
        tree.links.new(node.outputs["Color"], bsdf.inputs["Metallic"])
        wired.append("metallic")
    if params.get("normal_path"):
        node = image_node(params["normal_path"], -600, non_color=True)
        normal_map = tree.nodes.new("ShaderNodeNormalMap")
        normal_map.location = (-200, -600)
        tree.links.new(node.outputs["Color"], normal_map.inputs["Color"])
        tree.links.new(normal_map.outputs["Normal"], bsdf.inputs["Normal"])
        wired.append("normal")
    if params.get("displacement_path"):
        node = image_node(params["displacement_path"], -900, non_color=True)
        displacement = tree.nodes.new("ShaderNodeDisplacement")
        displacement.location = (0, -900)
        output = next(n for n in tree.nodes if n.type == "OUTPUT_MATERIAL")
        tree.links.new(node.outputs["Color"], displacement.inputs["Height"])
        tree.links.new(displacement.outputs["Displacement"], output.inputs["Displacement"])
        wired.append("displacement")
    return {"material": material.name, "wired_maps": wired}
