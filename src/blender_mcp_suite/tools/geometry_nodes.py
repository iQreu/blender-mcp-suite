"""Geometry Nodes tools (lazy category 'geometry_nodes')."""

import json

from ..registry import Category

TOOLS = [
    "geonodes_group",
    "geonodes_add_node",
    "geonodes_connect",
    "geonodes_set_input",
    "geonodes_template",
]


def register(mcp, conn) -> None:
    @mcp.tool()
    def geonodes_group(
        op: str,
        group_name: str = "",
        object_name: str = "",
    ) -> str:
        """Manage geometry node groups. op:
        - 'create': new empty group (with Group Input/Output) named group_name
        - 'assign': add a Geometry Nodes modifier with group_name to object_name
        - 'inspect': list the group's nodes, links and interface sockets"""
        result = conn.send_command(
            "geonodes_group",
            {"op": op, "group_name": group_name, "object_name": object_name},
        )
        return json.dumps(result)

    @mcp.tool()
    def geonodes_add_node(
        group_name: str,
        node_type: str,
        node_name: str = "",
        location: list[float] | None = None,
        inputs: dict | None = None,
    ) -> str:
        """Add a node to a geometry node group. node_type e.g.
        'GeometryNodeDistributePointsOnFaces', 'GeometryNodeInstanceOnPoints',
        'GeometryNodeMeshCube', 'GeometryNodeSetPosition'. inputs sets
        default values by input name."""
        result = conn.send_command(
            "geonodes_add_node",
            {
                "group_name": group_name,
                "node_type": node_type,
                "node_name": node_name,
                "location": location,
                "inputs": inputs or {},
            },
        )
        return json.dumps(result)

    @mcp.tool()
    def geonodes_connect(
        group_name: str,
        from_node: str,
        from_socket: str,
        to_node: str,
        to_socket: str,
    ) -> str:
        """Connect two nodes in a geometry node group by node and socket names.
        Use 'Group Input' / 'Group Output' as node names for the interface."""
        result = conn.send_command(
            "geonodes_connect",
            {
                "group_name": group_name,
                "from_node": from_node,
                "from_socket": from_socket,
                "to_node": to_node,
                "to_socket": to_socket,
            },
        )
        return json.dumps(result)

    @mcp.tool()
    def geonodes_set_input(
        object_name: str,
        modifier_name: str,
        input_name: str,
        value,
    ) -> str:
        """Set a group interface input value on an object's Geometry Nodes
        modifier (numbers, vectors as lists, object references by name)."""
        result = conn.send_command(
            "geonodes_set_input",
            {
                "object_name": object_name,
                "modifier_name": modifier_name,
                "input_name": input_name,
                "value": value,
            },
        )
        return json.dumps(result)

    @mcp.tool()
    def geonodes_template(
        template: str,
        object_name: str,
        instance_object: str = "",
        params: dict | None = None,
    ) -> str:
        """Build a ready-made geometry nodes setup on object_name. template:
        - 'scatter': distribute instance_object over the surface
          (params: density, seed, scale_min, scale_max, random_rotation)
        - 'array': grid of instances (params: count_x/y/z, spacing)
        - 'curve_to_mesh': turn a curve into a tube (params: radius, resolution)"""
        result = conn.send_command(
            "geonodes_template",
            {
                "template": template,
                "object_name": object_name,
                "instance_object": instance_object,
                "params": params or {},
            },
        )
        return json.dumps(result)


def category() -> Category:
    return Category(
        name="geometry_nodes",
        description="Geometry Nodes: create/assign groups, edit node graphs, ready templates (scatter, array, curve_to_mesh)",
        tool_names=TOOLS,
        register=register,
    )
