"""Figurine tool module: validation, spec merging, wire params (mock conn)."""

import base64
import json

import pytest
from mcp.server.fastmcp import Image

from blender_mcp_suite import figurespec
from blender_mcp_suite.tools import figurine

FAKE_JPEG = b"\xff\xd8fake-jpeg"
FAKE_B64 = base64.b64encode(FAKE_JPEG).decode("ascii")


class FakeMCP:
    def __init__(self):
        self.tools = {}

    def tool(self, *args, **kwargs):
        def decorator(fn):
            self.tools[fn.__name__] = fn
            return fn

        return decorator


class FakeConn:
    def __init__(self, responses=None):
        self.responses = responses or {}
        self.calls = []

    def send_command(self, command, params=None, timeout=None):
        self.calls.append((command, params))
        return dict(self.responses.get(command, {}))


def _tools(responses=None):
    mcp = FakeMCP()
    conn = FakeConn(responses)
    figurine.register(mcp, conn)
    return mcp.tools, conn


def test_category_shape():
    category = figurine.category()
    assert category.name == "figurine"
    tools, _ = _tools()
    assert sorted(tools) == sorted(category.tool_names)


def test_spec_schema_needs_no_blender():
    tools, conn = _tools()
    payload = json.loads(tools["figurine_spec"]())
    assert "afro" in payload["schema"]["hair"]["style"]["options"]
    assert "photo" in payload["instructions"]
    assert conn.calls == []


def test_spec_validate_completes_and_warns():
    tools, conn = _tools()
    payload = json.loads(
        tools["figurine_spec"](op="validate", spec={"proportions": {"head_scale": 9}})
    )
    assert payload["spec"]["proportions"]["head_scale"] == 1.3
    assert payload["warnings"] and conn.calls == []


def test_spec_validate_surfaces_errors():
    tools, _ = _tools()
    with pytest.raises(figurespec.SpecError, match="hair.style"):
        tools["figurine_spec"](op="validate", spec={"hair": {"style": "nope"}})


def test_spec_unknown_op():
    tools, _ = _tools()
    with pytest.raises(ValueError, match="unknown op"):
        tools["figurine_spec"](op="delete")


def test_build_sends_resolved_and_source_spec():
    tools, conn = _tools({"figurine_build": {"figurine": "Anna"}})
    result = json.loads(
        tools["figurine_build"](spec={"name": "Anna", "hair": {"color": "#ffffff"}}, height=0.1)
    )
    assert result["figurine"] == "Anna" and result["warnings"] == []
    (command, params), = conn.calls
    assert command == "figurine_build"
    assert params["height"] == 0.1
    assert params["spec"]["hair"]["color"] == [1.0, 1.0, 1.0]  # linear floats on the wire
    assert params["source_spec"]["hair"]["color"] == "#ffffff"  # canonical spec is stored
    assert params["source_spec"]["outfit"]["top"]["style"] == "tshirt"


def test_build_rejects_bad_spec_before_touching_blender():
    tools, conn = _tools()
    with pytest.raises(figurespec.SpecError):
        tools["figurine_build"](spec={"hair": {"style": "nope"}})
    assert conn.calls == []


def test_build_update_merges_over_stored_spec():
    stored, _ = figurespec.normalize(
        {"name": "Anna", "hair": {"style": "long", "color": "auburn"}, "glasses": {"style": "round"}}
    )
    tools, conn = _tools({
        "figurine_get_spec": {"name": "Anna", "spec": stored},
        "figurine_build": {"figurine": "Anna"},
    })
    tools["figurine_build"](spec={"name": "Anna", "hair": {"style": "bob"}}, update=True)
    assert conn.calls[0] == ("figurine_get_spec", {"name": "Anna"})
    sent = conn.calls[1][1]["source_spec"]
    assert sent["hair"] == {"style": "bob", "color": figurespec.HAIR_COLORS["auburn"]}
    assert sent["glasses"]["style"] == "round"  # untouched field survives


def test_build_update_defaults_to_fig():
    stored, _ = figurespec.normalize({})
    tools, conn = _tools({
        "figurine_get_spec": {"name": "Fig", "spec": stored},
        "figurine_build": {},
    })
    tools["figurine_build"](spec={"mouth": {"style": "smile"}}, update=True)
    assert conn.calls[0] == ("figurine_get_spec", {"name": "Fig"})


def _render_response(views):
    return {
        "figurine_render_views": {
            "shots": [{"view": v, "image_base64": FAKE_B64} for v in views],
            "format": "jpeg",
            "spec": {"name": "Fig"},
        }
    }


def test_compare_puts_reference_first(tmp_path):
    reference = tmp_path / "photo.png"
    reference.write_bytes(b"\x89PNGfake")
    tools, conn = _tools(_render_response(["front", "face"]))
    content = tools["figurine_compare"](reference_path=str(reference), views=["front", "face"])
    assert [type(c) for c in content] == [Image, Image, Image, str]
    assert content[0].data == b"\x89PNGfake"
    assert content[1].data == FAKE_JPEG
    sheet = json.loads(content[-1])
    assert sheet["image_order"] == ["reference", "front", "face"]
    assert "hair_silhouette" in sheet["checklist"]
    params = conn.calls[0][1]
    assert params["views"] == ["front", "face"] and params["ortho"] is True


def test_compare_without_reference():
    tools, _ = _tools(_render_response(["front"]))
    content = tools["figurine_compare"]()
    assert [type(c) for c in content] == [Image, str]
    assert json.loads(content[-1])["image_order"] == ["front"]


def test_compare_validates_inputs(tmp_path):
    tools, conn = _tools(_render_response(["front"]))
    with pytest.raises(ValueError, match="unknown views"):
        tools["figurine_compare"](views=["top"])
    with pytest.raises(ValueError, match="unknown shading"):
        tools["figurine_compare"](shading="cycles")
    with pytest.raises(FileNotFoundError):
        tools["figurine_compare"](reference_path=str(tmp_path / "missing.jpg"))
    bad = tmp_path / "photo.gif"
    bad.write_bytes(b"GIF89a")
    with pytest.raises(ValueError, match="unsupported reference format"):
        tools["figurine_compare"](reference_path=str(bad))
    assert conn.calls == []  # nothing rendered for invalid requests


def test_compare_clamps_size():
    tools, conn = _tools(_render_response(["front"]))
    tools["figurine_compare"](max_size=99999)
    assert conn.calls[0][1]["max_size"] == 2048


def test_attach_validates_anchor_and_align():
    tools, conn = _tools({"figurine_attach": {"attached": "Guitar"}})
    with pytest.raises(ValueError, match="unknown anchor"):
        tools["figurine_attach"](name="Fig", object_name="Guitar", anchor="foot")
    with pytest.raises(ValueError, match="unknown align"):
        tools["figurine_attach"](name="Fig", object_name="Guitar", align="top")
    tools["figurine_attach"](name="Fig", object_name="Guitar", anchor="back", fit_size=0.4)
    assert conn.calls == [(
        "figurine_attach",
        {"name": "Fig", "object_name": "Guitar", "anchor": "back", "fit_size": 0.4,
         "align": "center", "offset": [0.0, 0.0, 0.0]},
    )]


def test_studio_resolves_backdrop_color():
    tools, conn = _tools({"figurine_studio": {}})
    tools["figurine_studio"](name="Anna", backdrop_color="white", camera_view="front")
    params = conn.calls[0][1]
    assert params["name"] == "Anna" and params["camera_view"] == "front"
    assert params["backdrop_color"] == figurespec.srgb_hex_to_linear("#f2f2f2")
    with pytest.raises(ValueError, match="camera_view"):
        tools["figurine_studio"](camera_view="top")


def test_print_prep_params():
    tools, conn = _tools({"figurine_print_prep": {"all_watertight": True}})
    with pytest.raises(ValueError, match="height_mm"):
        tools["figurine_print_prep"](height_mm=0)
    tools["figurine_print_prep"](name="Anna", height_mm=120, voxel_mm=0.01, split_head=False)
    params = conn.calls[0][1]
    assert params["height_mm"] == 120.0
    assert params["voxel_mm"] == 0.1  # clamped: finer voxels explode memory
    assert params["split_head"] is False and params["export_dir"] == ""
