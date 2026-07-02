"""E2E coverage for animation, geometry nodes, lighting/camera and render."""

import base64

import pytest

pytestmark = pytest.mark.e2e


def test_animation_turntable(blender_connection):
    conn = blender_connection
    conn.send_command("object_create", {"type": "cone", "name": "AnimCone"})
    result = conn.send_command(
        "anim_animate_transform",
        {
            "object_name": "AnimCone",
            "keyframes": [
                {"frame": 1, "rotation": [0, 0, 0]},
                {"frame": 60, "rotation": [0, 0, 6.2832]},
            ],
        },
    )
    assert result["keyframes_inserted"] == 2
    conn.send_command(
        "anim_fcurve_edit", {"object_name": "AnimCone", "interpolation": "LINEAR"}
    )
    preview = conn.send_command("anim_playback_preview", {"frame": 30})
    cone = next(o for o in preview["animated_objects"] if o["name"] == "AnimCone")
    # linear interpolation, frame 30 in range 1..60 -> fraction 29/59
    assert cone["rotation_euler"][2] == pytest.approx(6.2832 * 29 / 59, abs=0.01)


def test_constraint(blender_connection):
    conn = blender_connection
    conn.send_command("object_create", {"type": "empty", "name": "Target"})
    conn.send_command("object_create", {"type": "cube", "name": "Tracker"})
    result = conn.send_command(
        "constraint_manage",
        {"object_name": "Tracker", "op": "add", "type": "TRACK_TO", "target": "Target"},
    )
    assert result["type"] == "TRACK_TO"


def test_geonodes_scatter_template(blender_connection):
    conn = blender_connection
    conn.send_command("object_create", {"type": "plane", "name": "ScatterGround",
                                        "params": {"size": 10}})
    conn.send_command(
        "object_create",
        {"type": "sphere", "name": "ScatterPebble", "params": {"radius": 0.2}},
    )
    result = conn.send_command(
        "geonodes_template",
        {
            "template": "scatter",
            "object_name": "ScatterGround",
            "instance_object": "ScatterPebble",
            "params": {"density": 5.0, "seed": 42},
        },
    )
    assert "modifier" in result
    counts = conn.send_command(
        "scene_measure", {"what": "vertex_count", "object_a": "ScatterGround"}
    )
    assert counts["vertex_count"] > 4  # plane gained scattered geometry


def test_lighting_camera_render(blender_connection):
    conn = blender_connection
    conn.send_command("object_create", {"type": "torus", "name": "Hero"})
    conn.send_command(
        "light_manage",
        {"op": "create", "name": "Key", "type": "AREA",
         "location": [4, -4, 6], "energy": 500},
    )
    conn.send_command(
        "camera_manage", {"op": "create", "name": "MainCam", "location": [6, -6, 4]}
    )
    framed = conn.send_command(
        "camera_frame_objects", {"camera": "MainCam", "object_names": ["Hero"]}
    )
    assert framed["framed"] == ["Hero"]
    conn.send_command(
        "world_environment", {"color": [0.05, 0.05, 0.08], "strength": 1.0}
    )
    conn.send_command(
        "render_settings",
        {"engine": "BLENDER_EEVEE_NEXT", "resolution_x": 640, "resolution_y": 480,
         "samples": 8},
    )
    result = conn.send_command(
        "render_image", {"camera": "MainCam", "max_size": 512, "return_image": True},
        timeout=300.0,
    )
    data = base64.b64decode(result["image_base64"])
    assert data[:2] == b"\xff\xd8" and len(data) > 5000


def test_mesh_edit_extrude_bevel(blender_connection):
    conn = blender_connection
    conn.send_command("object_create", {"type": "cube", "name": "EditCube"})
    before = conn.send_command(
        "scene_measure", {"what": "face_count", "object_a": "EditCube"}
    )
    conn.send_command(
        "mesh_select_elements",
        {"object_name": "EditCube", "mode": "face", "select": "index", "indices": [5]},
    )
    conn.send_command("mesh_extrude", {"object_name": "EditCube", "offset": [0, 0, 1]})
    after = conn.send_command(
        "scene_measure", {"what": "face_count", "object_a": "EditCube"}
    )
    assert after["face_count"] > before["face_count"]

    conn.send_command(
        "mesh_select_elements", {"object_name": "EditCube", "mode": "edge", "select": "all"}
    )
    result = conn.send_command(
        "mesh_inset_bevel",
        {"object_name": "EditCube", "op": "bevel", "amount": 0.05, "segments": 2},
    )
    assert result["bevel_new_faces"] > 0


def test_export_import_roundtrip(blender_connection, tmp_path):
    conn = blender_connection
    conn.send_command("object_create", {"type": "cylinder", "name": "IoCyl"})
    path = str(tmp_path / "roundtrip.obj")
    exported = conn.send_command(
        "export_scene", {"path": path, "object_names": ["IoCyl"]}
    )
    assert exported["format"] == "obj"
    conn.send_command("object_delete", {"names": ["IoCyl"]})
    imported = conn.send_command("import_asset", {"path": path})
    assert imported["imported"], imported
