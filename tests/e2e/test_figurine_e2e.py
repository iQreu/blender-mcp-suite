"""E2E coverage for the figurine category against real headless Blender."""

import base64
import os
import struct

import pytest

from blender_mcp_suite import figurespec
from blender_mcp_suite.connection import BlenderCommandError

pytestmark = pytest.mark.e2e

JPEG_MAGIC = b"\xff\xd8"


def _build(conn, spec, height=1.0):
    full, _ = figurespec.normalize(spec)
    return conn.send_command(
        "figurine_build",
        {"spec": figurespec.resolve(full), "source_spec": full, "height": height},
        timeout=300.0,
    )


def test_default_build_structure(blender_connection):
    conn = blender_connection
    result = _build(conn, {"name": "FigDefault"})
    assert result["figurine"] == "FigDefault"
    assert result["facing"] == "-Y"
    for role in ("head", "eyes", "brows", "hair", "torso", "arms", "legs", "shoes", "base"):
        assert role in result["parts"], role
    assert "glasses" not in result["parts"] and "headwear" not in result["parts"]
    assert sorted(result["anchors"]) == ["back", "chest", "hand_l", "hand_r", "head_top"]
    # ~1 unit tall figure on a base, standing on z=0, head roughly half of it
    assert result["world_bounds"]["min"][2] == pytest.approx(0.0, abs=1e-4)
    assert 1.0 < result["dimensions"][2] < 1.15
    head = conn.send_command("object_inspect", {"name": result["parts"]["head"]})
    assert 0.45 < head["dimensions"][2] < 0.55
    assert head["parent"] == "FigDefault"
    eyes = conn.send_command("object_inspect", {"name": result["parts"]["eyes"]})
    assert eyes["parent"] == result["parts"]["head"]
    assert eyes["world_bounds"]["min"][1] < head["world_bounds"]["min"][1] + 0.05  # on the -Y face
    assert conn.send_command("scene_assert", {
        "check": "has_material", "object_name": result["parts"]["head"],
        "expected": {"material": "FigDefault_Mat_Skin"},
    })["passed"]


def test_height_scales_the_figure(blender_connection):
    result = _build(blender_connection, {"name": "FigSmall", "base": {"enabled": False}}, 0.1)
    assert result["dimensions"][2] == pytest.approx(0.1, abs=0.01)
    assert "base" not in result["parts"]


HAIR_STYLES = figurespec.SCHEMA["hair"]["style"]["options"]
FACIAL = figurespec.SCHEMA["facial_hair"]["style"]["options"]
HATS = figurespec.SCHEMA["headwear"]["style"]["options"]
GLASSES = figurespec.SCHEMA["glasses"]["style"]["options"]
TOPS = figurespec.SCHEMA["outfit"]["top"]["style"]["options"]
BOTTOMS = figurespec.SCHEMA["outfit"]["bottom"]["style"]["options"]
SHAPES = figurespec.SCHEMA["head"]["shape"]["options"]
ARMS = figurespec.SCHEMA["pose"]["arm_left"]["options"]
BROWS = figurespec.SCHEMA["eyebrows"]["style"]["options"]


@pytest.mark.parametrize("index, hair", list(enumerate(HAIR_STYLES)))
def test_every_option_builds(blender_connection, index, hair):
    """Cycle every enum option through the hair-style matrix."""
    conn = blender_connection
    spec = {
        "name": "FigMatrix",
        "hair": {"style": hair},
        "facial_hair": {"style": FACIAL[index % len(FACIAL)]},
        "headwear": {"style": HATS[index % len(HATS)]},
        "glasses": {"style": GLASSES[index % len(GLASSES)]},
        "head": {"shape": SHAPES[index % len(SHAPES)], "blush": index % 2 == 0,
                 "nose": ["none", "small", "round"][index % 3]},
        "eyebrows": {"style": BROWS[index % len(BROWS)]},
        "mouth": {"style": ["none", "smile", "line"][index % 3]},
        "outfit": {"top": {"style": TOPS[index % len(TOPS)]},
                   "bottom": {"style": BOTTOMS[index % len(BOTTOMS)]}},
        "pose": {"arm_left": ARMS[index % len(ARMS)], "arm_right": ARMS[(index + 1) % len(ARMS)],
                 "head_turn_deg": 15.0},
        "proportions": {"build": ["slim", "average", "stocky"][index % 3],
                        "head_scale": 0.8 + 0.04 * index},
        "base": {"shape": ["round", "square"][index % 2], "label": f"NO {index}"},
    }
    result = _build(conn, spec)
    assert ("hair" in result["parts"]) == (hair != "bald")
    for role in ("hair", "facial_hair", "headwear", "glasses"):
        if role in result["parts"]:
            mesh = conn.send_command("object_inspect", {"name": result["parts"][role]})["mesh"]
            assert mesh["faces"] > 20, f"{role} is empty for {spec}"
    assert "label" in result["parts"]
    # rebuilding in place must not leak objects
    names = conn.send_command("scene_info", {"mode": "overview"})["object_names"]
    assert not any(n.startswith("MCP_Fig") for n in names)
    assert sum(1 for n in names if n == "FigMatrix_Head") == 1


def test_get_spec_round_trip_and_missing(blender_connection):
    conn = blender_connection
    _build(conn, {"name": "FigSpec", "hair": {"style": "bun", "color": "gray"}})
    stored = conn.send_command("figurine_get_spec", {"name": "FigSpec"})
    assert stored["spec"]["hair"] == {"style": "bun", "color": figurespec.HAIR_COLORS["gray"]}
    assert figurespec.normalize(stored["spec"])[0] == stored["spec"]
    with pytest.raises(BlenderCommandError, match="FigSpec"):
        conn.send_command("figurine_get_spec", {"name": "NoSuchFigure"})


def test_build_refuses_to_clobber_a_foreign_object(blender_connection):
    conn = blender_connection
    conn.send_command("object_create", {"type": "cube", "name": "Precious"})
    with pytest.raises(BlenderCommandError, match="not a figurine"):
        _build(conn, {"name": "Precious"})
    assert conn.send_command("scene_assert", {
        "check": "object_exists", "object_name": "Precious"})["passed"]


def test_attachment_and_placement_survive_rebuild(blender_connection):
    conn = blender_connection
    _build(conn, {"name": "FigKeep"})
    conn.send_command("object_modify", {"names": ["FigKeep"], "location": [20.0, 5.0, 0.0]})
    conn.send_command("object_create", {"type": "torus", "name": "KeepDonut",
                                        "location": [3.0, 3.0, 3.0]})
    attached = conn.send_command("figurine_attach", {
        "name": "FigKeep", "object_name": "KeepDonut", "anchor": "hand_r",
        "fit_size": 0.2, "align": "center", "offset": [0.0, 0.0, 0.0],
    })
    assert max(attached["world_dimensions"]) == pytest.approx(0.2, abs=0.01)
    before = conn.send_command("object_inspect", {"name": "KeepDonut"})["world_bounds"]["center"]
    assert before[0] == pytest.approx(20.0 - 0.245, abs=0.05)  # at the figure's right hand

    result = _build(conn, {"name": "FigKeep", "hair": {"style": "bob"}})
    assert result["kept_attachments"] == ["KeepDonut"]
    assert result["world_bounds"]["min"][0] > 19.0  # root placement preserved
    donut = conn.send_command("object_inspect", {"name": "KeepDonut"})
    assert donut["parent"] == result["anchors"]["hand_r"]
    assert donut["world_bounds"]["center"] == pytest.approx(before, abs=1e-3)

    with pytest.raises(BlenderCommandError, match="generated figurine part"):
        conn.send_command("figurine_attach", {
            "name": "FigKeep", "object_name": result["parts"]["hair"], "anchor": "back"})


def test_render_views_and_state_restore(blender_connection):
    conn = blender_connection
    _build(conn, {"name": "FigShot", "glasses": {"style": "round"}})
    before = conn.send_command("render_inspect")
    result = conn.send_command(
        "figurine_render_views",
        {"name": "FigShot", "views": ["front", "three_quarter", "face"], "max_size": 256,
         "ortho": True, "shading": "solid"},
        timeout=300.0,
    )
    assert [s["view"] for s in result["shots"]] == ["front", "three_quarter", "face"]
    sizes = []
    for shot in result["shots"]:
        data = base64.b64decode(shot["image_base64"])
        assert data[:2] == JPEG_MAGIC and len(data) > 1500
        sizes.append(len(data))
    assert len(set(sizes)) == 3  # three genuinely different images
    assert result["spec"]["glasses"]["style"] == "round"

    after = conn.send_command("render_inspect")
    for key in ("engine", "resolution", "resolution_percentage", "film_transparent",
                "active_camera"):
        assert after[key] == before[key], key
    names = conn.send_command("scene_info", {"mode": "overview"})["object_names"]
    assert "MCP_FigurineCam" not in names

    perspective = conn.send_command(
        "figurine_render_views",
        {"name": "FigShot", "views": ["side"], "max_size": 256, "ortho": False,
         "shading": "rendered"},
        timeout=300.0,
    )
    assert base64.b64decode(perspective["shots"][0]["image_base64"])[:2] == JPEG_MAGIC


def test_studio_is_idempotent(blender_connection):
    conn = blender_connection
    _build(conn, {"name": "FigStar"}, height=0.12)
    for _ in range(2):
        studio = conn.send_command("figurine_studio", {
            "name": "FigStar", "backdrop_color": [0.7, 0.7, 0.75],
            "camera_view": "three_quarter"})
    assert len(studio["lights"]) == 3
    assert conn.send_command("render_inspect")["active_camera"] == studio["camera"]
    objects = conn.send_command("scene_info", {"mode": "objects"})["objects"]
    studio_names = [o["name"] for o in objects if o["name"].startswith("FigStar_Studio")]
    assert len(studio_names) == 5  # backdrop + 3 lights + camera, no duplicates
    key = conn.send_command("object_inspect", {"name": studio["lights"][0]})
    assert key["location"][2] > 0.12  # key light above the figure, scaled to its size


@pytest.mark.parametrize("split_head", [True, False])
def test_print_prep_is_watertight_and_exports_mm(blender_connection, tmp_path, split_head):
    conn = blender_connection
    _build(conn, {
        "name": "FigPrint", "hair": {"style": "long"}, "glasses": {"style": "round"},
        "facial_hair": {"style": "mustache"}, "pose": {"arm_right": "up"},
        "base": {"label": "PRINT"},
    })
    result = conn.send_command(
        "figurine_print_prep",
        {"name": "FigPrint", "height_mm": 80.0, "split_head": split_head, "voxel_mm": 0.3,
         "peg_clearance_mm": 0.2, "export_dir": str(tmp_path)},
        timeout=900.0,
    )
    assert result["all_watertight"], result
    assert result["overall_dimensions_mm"][2] == pytest.approx(80.0, abs=0.01)
    assert [p["piece"] for p in result["pieces"]] == (["head", "body"] if split_head else ["full"])
    for piece in result["pieces"]:
        assert piece["non_manifold_edges"] == 0
        assert piece["shells"] == 1, result["notes"]
        assert piece["volume_cm3"] > 1.0
        assert max(piece["dimensions_mm"]) <= 80.0 * 1.2
        path = piece["stl_path"]
        with open(path, "rb") as fh:
            fh.seek(80)
            (count,) = struct.unpack("<I", fh.read(4))
        assert count == piece["triangles"]
        assert os.path.getsize(path) == 84 + 50 * count
    if split_head:
        assert "peg radius" in result["notes"][0]
        volumes = {p["piece"]: p["volume_cm3"] for p in result["pieces"]}
        assert volumes["head"] > volumes["body"]  # the big head is the vinyl look
    # the figurine itself is untouched and print solids are out of the render
    solid = conn.send_command("object_inspect", {"name": result["pieces"][0]["object"]})
    assert solid["visible"] is False
    assert conn.send_command("figurine_get_spec", {"name": "FigPrint"})["spec"]["name"] == "FigPrint"


def test_print_prep_warns_when_voxels_are_too_coarse(blender_connection):
    conn = blender_connection
    _build(conn, {"name": "FigCoarse", "glasses": {"style": "round"}})
    result = conn.send_command(
        "figurine_print_prep",
        {"name": "FigCoarse", "height_mm": 60.0, "split_head": False, "voxel_mm": 1.0,
         "peg_clearance_mm": 0.2, "export_dir": ""},
        timeout=900.0,
    )
    assert any("too coarse for the glasses" in note for note in result["notes"])
    assert "stl_path" not in result["pieces"][0]  # no export_dir, nothing written
