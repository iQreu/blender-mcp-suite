"""E2E coverage for the vision category: turntable renders + visual critique.

Requires the vision handlers to be wired into COMMAND_REGISTRY.
"""

import base64

import pytest

pytestmark = pytest.mark.e2e

JPEG_MAGIC = b"\xff\xd8"
PNG_MAGIC = b"\x89PNG"


def test_render_turntable_default_cube(blender_connection):
    conn = blender_connection
    conn.send_command("object_create", {"type": "cube", "name": "VisionCube"})
    result = conn.send_command(
        "render_turntable",
        {"target": "VisionCube", "angles": 4, "elevation_deg": 25.0,
         "max_size": 320, "shading": "solid"},
        timeout=300.0,
    )
    assert result["format"] == "jpeg"
    assert result["framed"] == ["VisionCube"]
    assert len(result["shots"]) == 4
    assert [s["azimuth_deg"] for s in result["shots"]] == [0.0, 90.0, 180.0, 270.0]
    for shot in result["shots"]:
        data = base64.b64decode(shot["image_base64"])
        assert data[:2] == JPEG_MAGIC
        assert len(data) > 2000  # non-trivial image, not a blank stub
        assert shot["elevation_deg"] == 25.0
        assert shot["distance"] > 0


def test_render_turntable_restores_state(blender_connection):
    conn = blender_connection
    conn.send_command("object_create", {"type": "sphere", "name": "VisionSphere"})
    before = conn.send_command("render_inspect")
    conn.send_command(
        "render_turntable",
        {"target": "VisionSphere", "angles": 2, "max_size": 256,
         "shading": "material"},
        timeout=300.0,
    )
    after = conn.send_command("render_inspect")
    assert after["engine"] == before["engine"]
    assert after["resolution"] == before["resolution"]
    assert after["resolution_percentage"] == before["resolution_percentage"]
    assert after["film_transparent"] == before["film_transparent"]
    assert after["active_camera"] == before["active_camera"]
    names = conn.send_command("scene_info", {"mode": "overview"})["object_names"]
    assert not any("MCP_TurntableCam" in n for n in names)  # temp camera cleaned up


def test_render_turntable_transparent_png(blender_connection):
    conn = blender_connection
    conn.send_command("object_create", {"type": "cone", "name": "VisionCone"})
    result = conn.send_command(
        "render_turntable",
        {"target": "VisionCone", "angles": 1, "max_size": 256,
         "shading": "solid", "transparent_bg": True},
        timeout=300.0,
    )
    assert result["format"] == "png"
    data = base64.b64decode(result["shots"][0]["image_base64"])
    assert data[:4] == PNG_MAGIC


def test_inspect_visual_facts_list_the_cube(blender_connection):
    conn = blender_connection
    conn.send_command("object_create", {"type": "cube", "name": "CritiqueCube"})
    result = conn.send_command(
        "inspect_visual",
        {"target": "CritiqueCube", "angles": 2, "max_size": 256},
        timeout=300.0,
    )
    assert len(result["shots"]) == 2
    for shot in result["shots"]:
        data = base64.b64decode(shot["image_base64"])
        assert data[:2] == JPEG_MAGIC and len(data) > 1000

    facts = result["facts"]
    cube = next(o for o in facts["objects"] if o["name"] == "CritiqueCube")
    assert cube["dimensions"] == pytest.approx([2.0, 2.0, 2.0])
    assert cube["poly_count"] == 6
    assert "world_bounds" in cube and cube["world_bounds"]["min"][2] < 0
    # default cube straddles z=0, so the deterministic check must flag it
    assert any(e["name"] == "CritiqueCube" for e in facts["below_z0"])
    assert cube["name"] in facts["no_material"] or cube["materials"]
    assert isinstance(facts["bbox_overlaps"], list)
    assert facts["object_count"] >= 1


def test_inspect_visual_detects_interpenetration(blender_connection):
    conn = blender_connection
    conn.send_command(
        "object_create",
        {"type": "cube", "name": "OverlapA", "location": [50, 50, 1]},
    )
    conn.send_command(
        "object_create",
        {"type": "cube", "name": "OverlapB", "location": [50.5, 50, 1]},
    )
    result = conn.send_command(
        "inspect_visual", {"angles": 1, "max_size": 256}, timeout=300.0
    )
    pairs = {
        frozenset((o["a"], o["b"])) for o in result["facts"]["bbox_overlaps"]
    }
    assert frozenset(("OverlapA", "OverlapB")) in pairs
