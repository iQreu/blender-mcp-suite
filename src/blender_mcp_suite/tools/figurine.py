"""Personalized vinyl-style figurine tools (lazy category 'figurine').

Photo/visualization -> FigureSpec -> parametric build -> likeness loop ->
studio render or 3D-print prep. The image understanding is done by the
driving (multimodal) model itself, so no paid vision API is involved: the
server only supplies the schema, validates the spec, and the addon builds
deterministic geometry from it.
"""

import base64
import json
import os

from mcp.server.fastmcp import Image

from .. import figurespec
from ..registry import Category

TOOLS = [
    "figurine_spec",
    "figurine_build",
    "figurine_compare",
    "figurine_attach",
    "figurine_studio",
    "figurine_print_prep",
]

VIEWS = ("front", "three_quarter", "side", "back", "face")
ANCHORS = ("hand_r", "hand_l", "head_top", "chest", "back")
_REFERENCE_FORMATS = {".jpg": "jpeg", ".jpeg": "jpeg", ".png": "png", ".webp": "webp"}
_MAX_REFERENCE_BYTES = 10 * 1024 * 1024


def _load_reference(path: str) -> Image:
    full = os.path.abspath(os.path.expanduser(path))
    if not os.path.isfile(full):
        raise FileNotFoundError(f"reference image not found: {full}")
    fmt = _REFERENCE_FORMATS.get(os.path.splitext(full)[1].lower())
    if fmt is None:
        raise ValueError(
            f"unsupported reference format '{os.path.splitext(full)[1]}' "
            f"(use {sorted(_REFERENCE_FORMATS)})"
        )
    size = os.path.getsize(full)
    if size > _MAX_REFERENCE_BYTES:
        raise ValueError(
            f"reference image is {size // (1024 * 1024)} MiB; "
            f"downscale it below {_MAX_REFERENCE_BYTES // (1024 * 1024)} MiB"
        )
    with open(full, "rb") as fh:
        return Image(data=fh.read(), format=fmt)


def register(mcp, conn) -> None:
    @mcp.tool()
    def figurine_spec(op: str = "schema", spec: dict | None = None, name: str = "Fig") -> str:
        """FigureSpec helper. op='schema': every field with options, ranges,
        defaults and instructions for filling it from a photo or concept
        image (call this first). op='validate': check a (partial) spec and
        return it completed with defaults plus warnings, without touching
        Blender. op='get': read back the spec stored on figurine `name`."""
        if op == "schema":
            return json.dumps(
                {
                    "schema": figurespec.describe_schema(),
                    "instructions": figurespec.FILL_INSTRUCTIONS,
                    "orientation": "the figurine stands at the origin facing -Y, up is +Z",
                }
            )
        if op == "validate":
            full, warnings = figurespec.normalize(spec)
            return json.dumps({"spec": full, "warnings": warnings})
        if op == "get":
            result = conn.send_command("figurine_get_spec", {"name": name})
            return json.dumps(result)
        raise ValueError(f"unknown op '{op}' (use schema|validate|get)")

    @mcp.tool()
    def figurine_build(spec: dict | None = None, update: bool = False, height: float = 1.0) -> str:
        """Build (or rebuild) a figurine from a FigureSpec. Omitted fields
        take defaults. update=True merges `spec` over the spec stored on the
        existing figurine spec['name'] (default 'Fig'), so likeness fixes
        only need the changed fields. Rebuilding replaces the generated
        parts but keeps objects you mounted with figurine_attach. height is
        the figure height in Blender units. Returns part names, anchors and
        measured dimensions."""
        patch = spec or {}
        if update:
            target = patch.get("name") or figurespec.SCHEMA["name"]["default"]
            stored = conn.send_command("figurine_get_spec", {"name": target})
            patch = figurespec.deep_merge(stored["spec"], patch)
        full, warnings = figurespec.normalize(patch)
        result = conn.send_command(
            "figurine_build",
            {
                "spec": figurespec.resolve(full),
                "source_spec": full,
                "height": max(0.01, float(height)),
            },
            timeout=180.0,
        )
        result["warnings"] = warnings
        return json.dumps(result)

    @mcp.tool()
    def figurine_compare(
        name: str = "Fig",
        reference_path: str = "",
        views: list[str] | None = None,
        max_size: int = 768,
        ortho: bool = True,
        shading: str = "solid",
    ):
        """Likeness check: render the figurine from named views (front,
        three_quarter, side, back, face = head close-up) and return them
        after the reference image (reference_path: local jpg/png/webp;
        leave empty if the reference is already in the conversation) with a
        likeness checklist. ortho=True matches flat front/side concept art;
        shading 'solid' is lighting-independent, 'rendered' uses the scene
        lights (see figurine_studio)."""
        views = views or ["front"]
        unknown = [v for v in views if v not in VIEWS]
        if unknown:
            raise ValueError(f"unknown views {unknown} (use {list(VIEWS)})")
        if shading not in ("solid", "rendered"):
            raise ValueError(f"unknown shading '{shading}' (use solid|rendered)")
        content = []
        if reference_path:
            content.append(_load_reference(reference_path))
        result = conn.send_command(
            "figurine_render_views",
            {
                "name": name,
                "views": views,
                "max_size": max(64, min(2048, int(max_size))),
                "ortho": ortho,
                "shading": shading,
            },
            timeout=600.0,
        )
        fmt = result.get("format", "jpeg")
        for shot in result.get("shots", []):
            content.append(Image(data=base64.b64decode(shot["image_base64"]), format=fmt))
        order = (["reference"] if reference_path else []) + [
            s["view"] for s in result.get("shots", [])
        ]
        sheet = {
            "image_order": order,
            "spec": result.get("spec"),
            "checklist": figurespec.LIKENESS_CHECKLIST,
            "instructions": figurespec.LIKENESS_INSTRUCTIONS,
        }
        return content + [json.dumps(sheet)]

    @mcp.tool()
    def figurine_attach(
        name: str,
        object_name: str,
        anchor: str = "hand_r",
        fit_size: float = 0.0,
        align: str = "center",
        offset: list[float] | None = None,
    ) -> str:
        """Mount any object (modeled, imported, or an image-to-3D result) on
        a figurine anchor: hand_r, hand_l, head_top, chest, back. fit_size
        > 0 rescales the object so its largest dimension equals that
        fraction of the figure height (e.g. 0.3). align: 'center' or
        'bottom' (rest the object on the anchor). offset is in figure
        units. Attached objects survive figurine_build rebuilds."""
        if anchor not in ANCHORS:
            raise ValueError(f"unknown anchor '{anchor}' (use {list(ANCHORS)})")
        if align not in ("center", "bottom"):
            raise ValueError(f"unknown align '{align}' (use center|bottom)")
        result = conn.send_command(
            "figurine_attach",
            {
                "name": name,
                "object_name": object_name,
                "anchor": anchor,
                "fit_size": max(0.0, float(fit_size)),
                "align": align,
                "offset": offset or [0.0, 0.0, 0.0],
            },
        )
        return json.dumps(result)

    @mcp.tool()
    def figurine_studio(
        name: str = "Fig", backdrop_color: str = "#d9dde3", camera_view: str = "three_quarter"
    ) -> str:
        """Product-shot setup around a figurine: seamless curved backdrop,
        three-point area lighting scaled to the figure, and an 85 mm camera
        (camera_view: front | three_quarter) set as the active scene
        camera. Re-running replaces the previous studio. Follow with
        render_image (render category) for the hero shot."""
        if camera_view not in ("front", "three_quarter"):
            raise ValueError(f"unknown camera_view '{camera_view}' (use front|three_quarter)")
        color = figurespec.srgb_hex_to_linear(figurespec.parse_color(backdrop_color))
        result = conn.send_command(
            "figurine_studio",
            {"name": name, "backdrop_color": color, "camera_view": camera_view},
        )
        return json.dumps(result)

    @mcp.tool()
    def figurine_print_prep(
        name: str = "Fig",
        height_mm: float = 100.0,
        split_head: bool = True,
        voxel_mm: float = 0.5,
        peg_clearance_mm: float = 0.2,
        export_dir: str = "",
    ) -> str:
        """Make 3D-printable solids from a figurine. All parts are fused by
        voxel remeshing (voxel_mm = detail size at print scale) into
        watertight shells; split_head=True yields separate head and body
        pieces with a peg/socket joint (easier printing and painting).
        export_dir (optional) receives binary STL files in millimetres.
        Returns measured facts per piece - watertightness, non-manifold
        edge count, loose shells, volume, dimensions - so trust those
        numbers, not the look. Print solids land in collection
        '<name>_Print'."""
        if height_mm <= 0:
            raise ValueError("height_mm must be > 0")
        result = conn.send_command(
            "figurine_print_prep",
            {
                "name": name,
                "height_mm": float(height_mm),
                "split_head": split_head,
                "voxel_mm": max(0.1, float(voxel_mm)),
                "peg_clearance_mm": max(0.0, float(peg_clearance_mm)),
                "export_dir": os.path.abspath(os.path.expanduser(export_dir)) if export_dir else "",
            },
            timeout=900.0,
        )
        return json.dumps(result)


def category() -> Category:
    return Category(
        name="figurine",
        description=(
            "Personalized vinyl-style figurines from a photo or concept image: "
            "FigureSpec schema, parametric build, likeness compare, attach "
            "custom parts, studio setup, 3D-print prep"
        ),
        tool_names=TOOLS,
        register=register,
    )
