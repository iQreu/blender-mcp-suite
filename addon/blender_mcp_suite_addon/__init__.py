"""blender-mcp-suite Blender addon.

Runs a local TCP server that the blender-mcp-suite MCP server connects to.
Start/stop it from the 3D viewport sidebar (N-panel, "MCP" tab).
"""

bl_info = {
    "name": "Blender MCP Suite",
    "author": "iQreu",
    "version": (0, 2, 0),
    "blender": (4, 2, 0),
    "location": "View3D > Sidebar > MCP",
    "description": "MCP bridge: control Blender from AI assistants (Claude, Cursor, ...)",
    "category": "Interface",
}

import bpy

from .socket_server import MCPSocketServer

_server = MCPSocketServer()


class MCPSUITE_OT_start(bpy.types.Operator):
    bl_idname = "mcpsuite.start_server"
    bl_label = "Start Server"
    bl_description = "Start the MCP bridge server"

    def execute(self, context):
        _server.port = context.scene.mcpsuite_port
        try:
            _server.start()
        except OSError as exc:
            self.report({"ERROR"}, f"Cannot start server: {exc}")
            return {"CANCELLED"}
        self.report({"INFO"}, f"MCP server listening on port {_server.port}")
        return {"FINISHED"}


class MCPSUITE_OT_stop(bpy.types.Operator):
    bl_idname = "mcpsuite.stop_server"
    bl_label = "Stop Server"
    bl_description = "Stop the MCP bridge server"

    def execute(self, context):
        _server.stop()
        self.report({"INFO"}, "MCP server stopped")
        return {"FINISHED"}


class MCPSUITE_PT_panel(bpy.types.Panel):
    bl_label = "Blender MCP Suite"
    bl_idname = "MCPSUITE_PT_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "MCP"

    def draw(self, context):
        layout = self.layout
        layout.prop(context.scene, "mcpsuite_port")
        if _server.running:
            layout.label(text=f"Running on port {_server.port}", icon="CHECKMARK")
            layout.operator("mcpsuite.stop_server", icon="PAUSE")
        else:
            layout.label(text="Stopped", icon="X")
            layout.operator("mcpsuite.start_server", icon="PLAY")


_CLASSES = (MCPSUITE_OT_start, MCPSUITE_OT_stop, MCPSUITE_PT_panel)


def register():
    bpy.types.Scene.mcpsuite_port = bpy.props.IntProperty(
        name="Port", default=9876, min=1024, max=65535
    )
    for cls in _CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    _server.stop()
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
    del bpy.types.Scene.mcpsuite_port


def start_server(port: int = 9876):
    """Convenience entry point for headless use:
    blender --background --python-expr "import blender_mcp_suite_addon as a; a.start_server()"
    """
    _server.port = port
    _server.start()
