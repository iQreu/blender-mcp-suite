"""Wire-command registry: maps protocol command names to handler functions.

Every handler takes a params dict and returns a JSON-serializable dict.
All handlers run on Blender's main thread via the executor.
"""

from . import (
    animation,
    core,
    figurine,
    figurine_print,
    geonodes,
    io,
    lighting,
    materials,
    mesh,
    modifiers,
    render,
    screenshot,
    transaction,
    verify,
    vision,
)

COMMAND_REGISTRY = {
    # core
    "ping": core.ping,
    "scene_info": core.scene_info,
    "object_inspect": core.object_inspect,
    "object_create": core.object_create,
    "object_modify": core.object_modify,
    "object_delete": core.object_delete,
    "object_duplicate": core.object_duplicate,
    "select_objects": core.select_objects,
    "history": core.history,
    "execute_code": core.execute_code,
    # verification
    "scene_measure": verify.scene_measure,
    "scene_assert": verify.scene_assert,
    # screenshot
    "viewport_screenshot": screenshot.viewport_screenshot,
    # mesh edit
    "mesh_select_elements": mesh.mesh_select_elements,
    "mesh_extrude": mesh.mesh_extrude,
    "mesh_inset_bevel": mesh.mesh_inset_bevel,
    "mesh_subdivide_loopcut": mesh.mesh_subdivide_loopcut,
    "mesh_transform_selected": mesh.mesh_transform_selected,
    "mesh_merge_weld": mesh.mesh_merge_weld,
    "mesh_boolean": mesh.mesh_boolean,
    "mesh_cleanup": mesh.mesh_cleanup,
    # materials
    "material_create": materials.material_create,
    "material_assign": materials.material_assign,
    "material_inspect": materials.material_inspect,
    "shader_node_add": materials.shader_node_add,
    "shader_node_connect": materials.shader_node_connect,
    "shader_node_set_value": materials.shader_node_set_value,
    "material_texture_setup": materials.material_texture_setup,
    # modifiers
    "modifier_add": modifiers.modifier_add,
    "modifier_edit": modifiers.modifier_edit,
    "modifier_apply_or_remove": modifiers.modifier_apply_or_remove,
    "modifier_list": modifiers.modifier_list,
    # animation
    "anim_keyframe": animation.anim_keyframe,
    "anim_animate_transform": animation.anim_animate_transform,
    "anim_timeline": animation.anim_timeline,
    "anim_fcurve_edit": animation.anim_fcurve_edit,
    "anim_playback_preview": animation.anim_playback_preview,
    "constraint_manage": animation.constraint_manage,
    # geometry nodes
    "geonodes_group": geonodes.geonodes_group,
    "geonodes_add_node": geonodes.geonodes_add_node,
    "geonodes_connect": geonodes.geonodes_connect,
    "geonodes_set_input": geonodes.geonodes_set_input,
    "geonodes_template": geonodes.geonodes_template,
    # render
    "render_settings": render.render_settings,
    "render_image": render.render_image,
    "render_animation": render.render_animation,
    "render_inspect": render.render_inspect,
    # lighting & camera
    "light_manage": lighting.light_manage,
    "camera_manage": lighting.camera_manage,
    "camera_frame_objects": lighting.camera_frame_objects,
    "world_environment": lighting.world_environment,
    "depth_of_field": lighting.depth_of_field,
    # import/export
    "import_asset": io.import_asset,
    "export_scene": io.export_scene,
    "append_from_blend": io.append_from_blend,
    # vision
    "render_turntable": vision.render_turntable,
    "inspect_visual": vision.inspect_visual,
    # transactions
    "transaction_begin": transaction.transaction_begin,
    "transaction_state": transaction.transaction_state,
    "transaction_commit": transaction.transaction_commit,
    "transaction_rollback": transaction.transaction_rollback,
    # figurine
    "figurine_build": figurine.figurine_build,
    "figurine_get_spec": figurine.figurine_get_spec,
    "figurine_render_views": figurine.figurine_render_views,
    "figurine_attach": figurine.figurine_attach,
    "figurine_studio": figurine.figurine_studio,
    "figurine_print_prep": figurine_print.figurine_print_prep,
}
