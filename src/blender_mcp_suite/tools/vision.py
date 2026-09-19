"""Visual understanding tools (lazy category 'vision').

Multi-angle turntable renders paired with deterministic ground-truth facts:
this repo's philosophy is that measurements beat guessing, so inspect_visual
returns a critique sheet telling the model to judge images AND numbers, and
to trust the numbers when they disagree.
"""

import base64
import json

from mcp.server.fastmcp import Image

from ..registry import Category

TOOLS = ["render_turntable", "inspect_visual"]

CRITIQUE_CHECKLIST = [
    "scale_plausibility",
    "interpenetration",
    "floating_or_sunken",
    "lighting_readability",
    "material_coverage",
    "silhouette_quality",
]

CRITIQUE_INSTRUCTIONS = (
    "Judge each checklist item against BOTH the renders and facts. "
    "The facts are measured ground truth: when pixels and numbers conflict, "
    "trust the numbers. Map: interpenetration -> bbox_overlaps, "
    "floating_or_sunken -> below_z0 and world_bounds min z, "
    "material_coverage -> no_material, scale_plausibility -> dimensions. "
    "Judge lighting_readability and silhouette_quality from the images."
)


def _clamp_angles(angles: int) -> int:
    return max(1, min(12, int(angles)))


def _clamp_size(max_size: int) -> int:
    return max(64, min(2048, int(max_size)))


def _image_content(result: dict) -> list:
    """Decode base64 shots into mcp Image objects (one content block each)."""
    fmt = result.get("format", "jpeg")
    return [
        Image(data=base64.b64decode(shot["image_base64"]), format=fmt)
        for shot in result.get("shots", [])
    ]


def _shot_metadata(result: dict) -> dict:
    return {
        "shots": [
            {k: v for k, v in shot.items() if k != "image_base64"}
            for shot in result.get("shots", [])
        ],
        "format": result.get("format"),
        "shading": result.get("shading"),
        "framed": result.get("framed"),
        "center": result.get("center"),
        "radius": result.get("radius"),
    }


def register(mcp, conn) -> None:
    @mcp.tool()
    def render_turntable(
        target: str = "",
        angles: int = 4,
        elevation_deg: float = 20.0,
        max_size: int = 768,
        shading: str = "material",
        transparent_bg: bool = False,
    ):
        """See the scene from multiple angles: renders `angles` evenly spaced
        orbit views around `target` (object name; empty = all visible meshes)
        using a temporary auto-framed camera, then restores all state.
        shading: 'solid' (fast Workbench) | 'material' | 'rendered' (EEVEE).
        Returns the images plus a JSON text block with per-shot camera
        azimuth/elevation/distance."""
        if shading not in ("solid", "material", "rendered"):
            raise ValueError(
                f"unknown shading '{shading}' (use solid|material|rendered)"
            )
        result = conn.send_command(
            "render_turntable",
            {
                "target": target,
                "angles": _clamp_angles(angles),
                "elevation_deg": elevation_deg,
                "max_size": _clamp_size(max_size),
                "shading": shading,
                "transparent_bg": transparent_bg,
            },
            timeout=600.0,
        )
        return _image_content(result) + [json.dumps(_shot_metadata(result))]

    @mcp.tool()
    def inspect_visual(target: str = "", angles: int = 4, max_size: int = 768):
        """Render-and-critique: turntable views of `target` (empty = whole
        scene) plus a critique_sheet of measured facts (dimensions, locations,
        poly counts, bbox overlaps, below-ground objects, missing materials)
        and a checklist. Judge the checklist against both images and facts;
        the numbers are ground truth. Use after visual changes to verify the
        scene actually looks right."""
        result = conn.send_command(
            "inspect_visual",
            {
                "target": target,
                "angles": _clamp_angles(angles),
                "max_size": _clamp_size(max_size),
            },
            timeout=600.0,
        )
        critique_sheet = {
            "facts": result.get("facts", {}),
            "checklist": CRITIQUE_CHECKLIST,
            "instructions": CRITIQUE_INSTRUCTIONS,
        }
        metadata = _shot_metadata(result)
        metadata["critique_sheet"] = critique_sheet
        return _image_content(result) + [json.dumps(metadata)]


def category() -> Category:
    return Category(
        name="vision",
        description="Multi-angle turntable renders and render-and-critique visual inspection",
        tool_names=TOOLS,
        register=register,
    )
