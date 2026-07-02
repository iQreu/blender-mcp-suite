"""End-to-end smoke test over the real wire protocol against headless Blender."""

import base64

import pytest

pytestmark = pytest.mark.e2e


def test_ping(blender_connection):
    result = blender_connection.send_command("ping")
    assert result["blender_version"].startswith("4.")
    assert result["background"] is True


def test_scene_info(blender_connection):
    result = blender_connection.send_command("scene_info", {"mode": "overview"})
    assert "object_count" in result


def test_object_lifecycle_and_verification(blender_connection):
    conn = blender_connection
    created = conn.send_command(
        "object_create",
        {"type": "cube", "name": "SmokeCube", "location": [1, 2, 3], "params": {}},
    )
    assert created["name"] == "SmokeCube"

    conn.send_command("object_modify", {"names": ["SmokeCube"], "scale": [2, 2, 2]})
    assertion = conn.send_command(
        "scene_assert",
        {
            "check": "transform_near",
            "object_name": "SmokeCube",
            "expected": {"location": [1, 2, 3], "scale": [2, 2, 2]},
            "tolerance": 0.001,
        },
    )
    assert assertion["passed"], assertion

    measure = conn.send_command(
        "scene_measure", {"what": "dimensions", "object_a": "SmokeCube"}
    )
    assert measure["dimensions"] == pytest.approx([4, 4, 4], abs=0.01)

    conn.send_command(
        "object_create", {"type": "sphere", "name": "SmokeSphere", "location": [10, 2, 3]}
    )
    distance = conn.send_command(
        "scene_measure",
        {"what": "distance", "object_a": "SmokeCube", "object_b": "SmokeSphere"},
    )
    assert distance["distance"] == pytest.approx(9.0, abs=0.01)


def test_material_and_modifier(blender_connection):
    conn = blender_connection
    conn.send_command("object_create", {"type": "cube", "name": "MatCube"})
    conn.send_command(
        "material_create",
        {"name": "SmokeRed", "base_color": [1, 0, 0, 1], "roughness": 0.3},
    )
    conn.send_command(
        "material_assign", {"material_name": "SmokeRed", "object_names": ["MatCube"]}
    )
    result = conn.send_command(
        "scene_assert",
        {"check": "has_material", "object_name": "MatCube",
         "expected": {"material": "SmokeRed"}},
    )
    assert result["passed"]

    conn.send_command(
        "modifier_add",
        {"object_name": "MatCube", "type": "SUBSURF", "settings": {"levels": 2}},
    )
    result = conn.send_command(
        "scene_assert",
        {"check": "has_modifier", "object_name": "MatCube", "expected": {"type": "SUBSURF"}},
    )
    assert result["passed"]


def test_mesh_boolean(blender_connection):
    conn = blender_connection
    conn.send_command("object_create", {"type": "cube", "name": "BoolBase"})
    conn.send_command(
        "object_create", {"type": "cylinder", "name": "BoolCutter", "location": [0, 0, 1]}
    )
    result = conn.send_command(
        "mesh_boolean",
        {"object_name": "BoolBase", "cutter_name": "BoolCutter", "operation": "difference"},
    )
    assert result["faces"] > 6  # cube gained faces from the cut
    exists = conn.send_command(
        "scene_assert", {"check": "object_exists", "object_name": "BoolCutter"}
    )
    assert not exists["passed"]  # cutter deleted


def test_screenshot_fallback(blender_connection):
    result = blender_connection.send_command("viewport_screenshot", {"max_size": 512})
    assert result["mode"] == "render_fallback"  # headless
    data = base64.b64decode(result["image_base64"])
    assert data[:2] == b"\xff\xd8"  # JPEG magic


def test_error_reporting(blender_connection):
    from blender_mcp_suite.connection import BlenderCommandError

    with pytest.raises(BlenderCommandError, match="not found"):
        blender_connection.send_command("object_inspect", {"name": "DoesNotExist"})


def test_execute_code(blender_connection):
    result = blender_connection.send_command(
        "execute_code", {"code": "result = len(bpy.data.objects)"}
    )
    assert isinstance(result["result"], int)
