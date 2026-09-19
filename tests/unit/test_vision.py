"""Vision tool module: validation, wire params, multi-image content (no Blender)."""

import base64
import json
from unittest import mock

import pytest
from mcp.server.fastmcp import Image

from blender_mcp_suite.tools import vision

FAKE_JPEG_BYTES = b"\xff\xd8fake-jpeg-data"
FAKE_B64 = base64.b64encode(FAKE_JPEG_BYTES).decode("ascii")


class FakeMCP:
    """Captures @mcp.tool()-decorated functions without a real server."""

    def __init__(self):
        self.tools = {}

    def tool(self, *args, **kwargs):
        def decorator(fn):
            self.tools[fn.__name__] = fn
            return fn

        return decorator


def _wire_result(shots=4, facts=None):
    result = {
        "shots": [
            {
                "image_base64": FAKE_B64,
                "azimuth_deg": i * (360.0 / shots),
                "elevation_deg": 20.0,
                "distance": 5.5,
            }
            for i in range(shots)
        ],
        "format": "jpeg",
        "shading": "material",
        "framed": ["Cube"],
        "center": [0.0, 0.0, 0.0],
        "radius": 1.732051,
    }
    if facts is not None:
        result["facts"] = facts
    return result


def _register(wire_result):
    fake = FakeMCP()
    conn = mock.Mock()
    conn.send_command.return_value = wire_result
    vision.register(fake, conn)
    return fake.tools, conn


def test_category_shape():
    cat = vision.category()
    assert cat.name == "vision"
    assert cat.tool_names == ["render_turntable", "inspect_visual"]
    assert cat.register is vision.register
    assert not cat.enabled


def test_turntable_wire_command_and_params():
    tools, conn = _register(_wire_result())
    tools["render_turntable"](
        target="Cube", angles=6, elevation_deg=30.0, max_size=512,
        shading="solid", transparent_bg=True,
    )
    command, params = conn.send_command.call_args[0]
    assert command == "render_turntable"
    assert params == {
        "target": "Cube",
        "angles": 6,
        "elevation_deg": 30.0,
        "max_size": 512,
        "shading": "solid",
        "transparent_bg": True,
    }
    assert conn.send_command.call_args[1]["timeout"] == 600.0


@pytest.mark.parametrize(
    "angles_in,angles_out", [(0, 1), (-3, 1), (1, 1), (12, 12), (99, 12)]
)
def test_turntable_clamps_angles(angles_in, angles_out):
    tools, conn = _register(_wire_result())
    tools["render_turntable"](angles=angles_in)
    assert conn.send_command.call_args[0][1]["angles"] == angles_out


@pytest.mark.parametrize(
    "size_in,size_out", [(1, 64), (768, 768), (2048, 2048), (99999, 2048)]
)
def test_turntable_clamps_max_size(size_in, size_out):
    tools, conn = _register(_wire_result())
    tools["render_turntable"](max_size=size_in)
    assert conn.send_command.call_args[0][1]["max_size"] == size_out


def test_turntable_rejects_bad_shading_before_wire_call():
    tools, conn = _register(_wire_result())
    with pytest.raises(ValueError, match="shading"):
        tools["render_turntable"](shading="wireframe")
    conn.send_command.assert_not_called()


def test_turntable_returns_multiple_images_plus_text():
    tools, _conn = _register(_wire_result(shots=4))
    result = tools["render_turntable"]()
    assert isinstance(result, list) and len(result) == 5
    images, tail = result[:4], result[4]
    assert all(isinstance(img, Image) for img in images)
    assert images[0].data == FAKE_JPEG_BYTES
    # each Image serializes to its own image content block
    block = images[0].to_image_content()
    assert block.type == "image" and block.mimeType == "image/jpeg"
    metadata = json.loads(tail)
    assert [s["azimuth_deg"] for s in metadata["shots"]] == [0.0, 90.0, 180.0, 270.0]
    assert metadata["radius"] == pytest.approx(1.732051)
    assert "image_base64" not in tail  # no giant base64 duplicated in the text


def test_inspect_visual_wire_command_and_clamping():
    tools, conn = _register(_wire_result(facts={"objects": []}))
    tools["inspect_visual"](target="Cube", angles=50, max_size=5000)
    command, params = conn.send_command.call_args[0]
    assert command == "inspect_visual"
    assert params == {"target": "Cube", "angles": 12, "max_size": 2048}


def test_inspect_visual_critique_sheet_structure():
    facts = {
        "object_count": 2,
        "objects": [
            {"name": "Cube", "dimensions": [2, 2, 2], "location": [0, 0, 0],
             "poly_count": 6, "materials": [], "world_bounds": None},
        ],
        "bbox_overlaps": [{"a": "Cube", "b": "Sphere", "overlap_depth": [0.1, 0.1, 0.1]}],
        "below_z0": [],
        "no_material": ["Cube"],
    }
    tools, _conn = _register(_wire_result(shots=2, facts=facts))
    result = tools["inspect_visual"]()
    assert len(result) == 3  # 2 images + 1 text
    assert all(isinstance(img, Image) for img in result[:2])
    sheet = json.loads(result[2])["critique_sheet"]
    assert sheet["facts"] == facts
    assert sheet["checklist"] == [
        "scale_plausibility",
        "interpenetration",
        "floating_or_sunken",
        "lighting_readability",
        "material_coverage",
        "silhouette_quality",
    ]
    assert "trust the numbers" in sheet["instructions"]


def test_turntable_png_format_propagates():
    wire = _wire_result()
    wire["format"] = "png"
    tools, _conn = _register(wire)
    result = tools["render_turntable"](transparent_bg=True)
    assert result[0].to_image_content().mimeType == "image/png"
