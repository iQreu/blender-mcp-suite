"""Geometry Nodes handlers, including ready-made templates."""

import bpy

from ..compat import set_gn_modifier_input
from .core import _get_object


def _get_group(name):
    group = bpy.data.node_groups.get(name)
    if group is None:
        raise KeyError(f"node group '{name}' not found")
    return group


def _new_group(name):
    group = bpy.data.node_groups.new(name, "GeometryNodeTree")
    group.interface.new_socket(
        "Geometry", in_out="INPUT", socket_type="NodeSocketGeometry"
    )
    group.interface.new_socket(
        "Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry"
    )
    group_in = group.nodes.new("NodeGroupInput")
    group_in.location = (-400, 0)
    group_out = group.nodes.new("NodeGroupOutput")
    group_out.location = (400, 0)
    return group


def geonodes_group(params):
    op = params["op"]
    if op == "create":
        group = _new_group(params["group_name"])
        return {"group": group.name}
    if op == "assign":
        obj = _get_object(params["object_name"])
        group = _get_group(params["group_name"])
        modifier = obj.modifiers.new(name=group.name, type="NODES")
        modifier.node_group = group
        return {"object": obj.name, "modifier": modifier.name, "group": group.name}
    if op == "inspect":
        group = _get_group(params["group_name"])
        return {
            "group": group.name,
            "nodes": [{"name": n.name, "type": n.bl_idname} for n in group.nodes],
            "links": [
                {
                    "from": f"{l.from_node.name}.{l.from_socket.name}",
                    "to": f"{l.to_node.name}.{l.to_socket.name}",
                }
                for l in group.links
            ],
            "inputs": [
                s.name for s in group.interface.items_tree
                if getattr(s, "in_out", "") == "INPUT"
            ],
        }
    raise ValueError(f"unknown op '{op}'")


def geonodes_add_node(params):
    group = _get_group(params["group_name"])
    node = group.nodes.new(params["node_type"])
    if params.get("node_name"):
        node.name = node.label = params["node_name"]
    if params.get("location"):
        node.location = params["location"]
    for input_name, value in (params.get("inputs") or {}).items():
        socket = node.inputs.get(input_name)
        if socket is None:
            raise KeyError(
                f"input '{input_name}' not on node; has: {[s.name for s in node.inputs]}"
            )
        socket.default_value = value
    return {"node": node.name, "type": node.bl_idname}


def geonodes_connect(params):
    group = _get_group(params["group_name"])
    from_node = group.nodes.get(params["from_node"])
    to_node = group.nodes.get(params["to_node"])
    if from_node is None or to_node is None:
        raise KeyError(f"node not found; group has: {[n.name for n in group.nodes]}")
    from_socket = from_node.outputs.get(params["from_socket"])
    to_socket = to_node.inputs.get(params["to_socket"])
    if from_socket is None or to_socket is None:
        raise KeyError("socket not found")
    group.links.new(from_socket, to_socket)
    return {
        "connected": f"{from_node.name}.{from_socket.name} -> {to_node.name}.{to_socket.name}"
    }


def geonodes_set_input(params):
    obj = _get_object(params["object_name"])
    modifier = obj.modifiers.get(params["modifier_name"])
    if modifier is None or modifier.type != "NODES":
        raise KeyError(f"geometry nodes modifier '{params['modifier_name']}' not found")
    group = modifier.node_group
    socket = next(
        (
            s for s in group.interface.items_tree
            if getattr(s, "in_out", "") == "INPUT" and s.name == params["input_name"]
        ),
        None,
    )
    if socket is None:
        raise KeyError(f"group input '{params['input_name']}' not found")
    value = params["value"]
    if isinstance(value, str) and "Object" in socket.socket_type:
        value = _get_object(value)
    set_gn_modifier_input(modifier, socket.identifier, value)
    obj.update_tag()
    bpy.context.view_layer.update()
    return {"object": obj.name, "input": params["input_name"]}


def geonodes_template(params):
    template = params["template"]
    obj = _get_object(params["object_name"])
    p = params.get("params") or {}
    if template == "scatter":
        return _template_scatter(obj, params.get("instance_object", ""), p)
    if template == "array":
        return _template_array(obj, params.get("instance_object", ""), p)
    if template == "curve_to_mesh":
        return _template_curve_to_mesh(obj, p)
    if template == "boolean_grid":
        raise ValueError("boolean_grid was removed in v1; use scatter + mesh_boolean")
    raise ValueError(f"unknown template '{template}'")


def _template_scatter(obj, instance_name, p):
    group = _new_group(f"Scatter_{obj.name}")
    nodes, links = group.nodes, group.links
    group_in = next(n for n in nodes if n.bl_idname == "NodeGroupInput")
    group_out = next(n for n in nodes if n.bl_idname == "NodeGroupOutput")

    distribute = nodes.new("GeometryNodeDistributePointsOnFaces")
    distribute.location = (-150, 0)
    distribute.inputs["Density"].default_value = p.get("density", 10.0)
    distribute.inputs["Seed"].default_value = p.get("seed", 0)

    instance = nodes.new("GeometryNodeInstanceOnPoints")
    instance.location = (100, 0)

    object_info = nodes.new("GeometryNodeObjectInfo")
    object_info.location = (-150, -250)
    object_info.transform_space = "RELATIVE"
    if instance_name:
        object_info.inputs["Object"].default_value = _get_object(instance_name)

    random_scale = nodes.new("FunctionNodeRandomValue")
    random_scale.location = (-150, -450)
    random_scale.data_type = "FLOAT"
    random_scale.inputs[2].default_value = p.get("scale_min", 0.8)  # Min
    random_scale.inputs[3].default_value = p.get("scale_max", 1.2)  # Max

    join = nodes.new("GeometryNodeJoinGeometry")
    join.location = (250, 100)
    realize = nodes.new("GeometryNodeRealizeInstances")
    realize.location = (380, 0)
    group_out.location = (520, 0)

    links.new(group_in.outputs["Geometry"], distribute.inputs["Mesh"])
    links.new(distribute.outputs["Points"], instance.inputs["Points"])
    links.new(object_info.outputs["Geometry"], instance.inputs["Instance"])
    links.new(random_scale.outputs[1], instance.inputs["Scale"])
    if p.get("random_rotation", True):
        random_rot = nodes.new("FunctionNodeRandomValue")
        random_rot.location = (-150, -650)
        random_rot.data_type = "FLOAT_VECTOR"
        random_rot.inputs[1].default_value = (0, 0, 6.2832)  # Max vector
        links.new(random_rot.outputs[0], instance.inputs["Rotation"])
    links.new(group_in.outputs["Geometry"], join.inputs["Geometry"])
    links.new(instance.outputs["Instances"], join.inputs["Geometry"])
    links.new(join.outputs["Geometry"], realize.inputs["Geometry"])
    links.new(realize.outputs["Geometry"], group_out.inputs["Geometry"])

    modifier = obj.modifiers.new(name=group.name, type="NODES")
    modifier.node_group = group
    return {"object": obj.name, "group": group.name, "modifier": modifier.name}


def _template_array(obj, instance_name, p):
    group = _new_group(f"Array_{obj.name}")
    nodes, links = group.nodes, group.links
    group_in = next(n for n in nodes if n.bl_idname == "NodeGroupInput")
    group_out = next(n for n in nodes if n.bl_idname == "NodeGroupOutput")

    spacing = p.get("spacing", 2.0)
    counts = (p.get("count_x", 3), p.get("count_y", 3), p.get("count_z", 1))
    grid_points = nodes.new("GeometryNodeMeshGrid")
    grid_points.location = (-200, -200)
    grid_points.inputs["Size X"].default_value = spacing * max(counts[0] - 1, 1)
    grid_points.inputs["Size Y"].default_value = spacing * max(counts[1] - 1, 1)
    grid_points.inputs["Vertices X"].default_value = counts[0]
    grid_points.inputs["Vertices Y"].default_value = counts[1]

    to_points = nodes.new("GeometryNodeMeshToPoints")
    to_points.location = (0, -200)
    instance = nodes.new("GeometryNodeInstanceOnPoints")
    instance.location = (200, 0)
    realize = nodes.new("GeometryNodeRealizeInstances")
    realize.location = (400, 0)
    group_out.location = (560, 0)

    source = nodes.new("GeometryNodeObjectInfo")
    source.location = (0, -420)
    if instance_name:
        source.inputs["Object"].default_value = _get_object(instance_name)
        instance_input = source.outputs["Geometry"]
    else:
        instance_input = group_in.outputs["Geometry"]

    links.new(grid_points.outputs["Mesh"], to_points.inputs["Mesh"])
    links.new(to_points.outputs["Points"], instance.inputs["Points"])
    links.new(instance_input, instance.inputs["Instance"])
    links.new(instance.outputs["Instances"], realize.inputs["Geometry"])
    links.new(realize.outputs["Geometry"], group_out.inputs["Geometry"])

    modifier = obj.modifiers.new(name=group.name, type="NODES")
    modifier.node_group = group
    return {"object": obj.name, "group": group.name, "modifier": modifier.name}


def _template_curve_to_mesh(obj, p):
    if obj.type != "CURVE":
        raise ValueError(f"'{obj.name}' must be a curve for curve_to_mesh")
    group = _new_group(f"CurveTube_{obj.name}")
    nodes, links = group.nodes, group.links
    group_in = next(n for n in nodes if n.bl_idname == "NodeGroupInput")
    group_out = next(n for n in nodes if n.bl_idname == "NodeGroupOutput")

    circle = nodes.new("GeometryNodeCurvePrimitiveCircle")
    circle.location = (-200, -200)
    circle.inputs["Radius"].default_value = p.get("radius", 0.1)
    circle.inputs["Resolution"].default_value = p.get("resolution", 16)

    curve_to_mesh = nodes.new("GeometryNodeCurveToMesh")
    curve_to_mesh.location = (0, 0)
    curve_to_mesh.inputs["Fill Caps"].default_value = True

    links.new(group_in.outputs["Geometry"], curve_to_mesh.inputs["Curve"])
    links.new(circle.outputs["Curve"], curve_to_mesh.inputs["Profile Curve"])
    links.new(curve_to_mesh.outputs["Mesh"], group_out.inputs["Geometry"])

    modifier = obj.modifiers.new(name=group.name, type="NODES")
    modifier.node_group = group
    return {"object": obj.name, "group": group.name, "modifier": modifier.name}
