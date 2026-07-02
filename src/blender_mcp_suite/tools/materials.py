"""Material and shader-node tools (lazy category 'materials')."""

import json

from ..registry import Category

TOOLS = [
    "material_create",
    "material_assign",
    "material_inspect",
    "shader_node_add",
    "shader_node_connect",
    "shader_node_set_value",
    "material_texture_setup",
]


def register(mcp, conn) -> None:
    @mcp.tool()
    def material_create(
        name: str,
        base_color: list[float] | None = None,
        metallic: float = 0.0,
        roughness: float = 0.5,
        emission_color: list[float] | None = None,
        emission_strength: float = 0.0,
        alpha: float = 1.0,
        extra: dict | None = None,
    ) -> str:
        """Create a Principled BSDF material. base_color is RGBA 0-1.
        extra maps additional Principled input names to values,
        e.g. {'Transmission Weight': 1.0, 'IOR': 1.45} for glass."""
        result = conn.send_command(
            "material_create",
            {
                "name": name,
                "base_color": base_color,
                "metallic": metallic,
                "roughness": roughness,
                "emission_color": emission_color,
                "emission_strength": emission_strength,
                "alpha": alpha,
                "extra": extra or {},
            },
        )
        return json.dumps(result)

    @mcp.tool()
    def material_assign(material_name: str, object_names: list[str], slot: int = -1) -> str:
        """Assign a material to objects. slot=-1 appends/replaces the first slot."""
        result = conn.send_command(
            "material_assign",
            {"material_name": material_name, "object_names": object_names, "slot": slot},
        )
        return json.dumps(result)

    @mcp.tool()
    def material_inspect(material_name: str) -> str:
        """Inspect a material's node graph: nodes, key input values, links."""
        result = conn.send_command("material_inspect", {"material_name": material_name})
        return json.dumps(result)

    @mcp.tool()
    def shader_node_add(
        material_name: str,
        node_type: str,
        node_name: str = "",
        location: list[float] | None = None,
        inputs: dict | None = None,
    ) -> str:
        """Add a shader node, e.g. node_type 'ShaderNodeTexNoise',
        'ShaderNodeMixRGB', 'ShaderNodeBump', 'ShaderNodeTexImage' (with
        inputs={'image_path': '...'}). inputs sets default input values by name."""
        result = conn.send_command(
            "shader_node_add",
            {
                "material_name": material_name,
                "node_type": node_type,
                "node_name": node_name,
                "location": location,
                "inputs": inputs or {},
            },
        )
        return json.dumps(result)

    @mcp.tool()
    def shader_node_connect(
        material_name: str,
        from_node: str,
        from_socket: str,
        to_node: str,
        to_socket: str,
    ) -> str:
        """Connect two shader nodes by node name and socket name."""
        result = conn.send_command(
            "shader_node_connect",
            {
                "material_name": material_name,
                "from_node": from_node,
                "from_socket": from_socket,
                "to_node": to_node,
                "to_socket": to_socket,
            },
        )
        return json.dumps(result)

    @mcp.tool()
    def shader_node_set_value(
        material_name: str, node_name: str, input_name: str, value
    ) -> str:
        """Set a default value on a shader node input (number, list for
        color/vector, or string for enums)."""
        result = conn.send_command(
            "shader_node_set_value",
            {
                "material_name": material_name,
                "node_name": node_name,
                "input_name": input_name,
                "value": value,
            },
        )
        return json.dumps(result)

    @mcp.tool()
    def material_texture_setup(
        material_name: str,
        diffuse_path: str = "",
        normal_path: str = "",
        roughness_path: str = "",
        metallic_path: str = "",
        displacement_path: str = "",
        scale: float = 1.0,
    ) -> str:
        """Build a full PBR texture setup in one call: loads the given image
        maps, wires them into the Principled BSDF (with normal map and
        displacement nodes as needed) and adds a mapping node with scale."""
        result = conn.send_command(
            "material_texture_setup",
            {
                "material_name": material_name,
                "diffuse_path": diffuse_path,
                "normal_path": normal_path,
                "roughness_path": roughness_path,
                "metallic_path": metallic_path,
                "displacement_path": displacement_path,
                "scale": scale,
            },
        )
        return json.dumps(result)


def category() -> Category:
    return Category(
        name="materials",
        description="Materials and shader nodes: Principled BSDF creation, node graph editing, PBR texture setups",
        tool_names=TOOLS,
        register=register,
    )
