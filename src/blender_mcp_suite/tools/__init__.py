"""Tool category wiring.

CATEGORIES lists factories producing lazy Category definitions; register_core
installs the always-available tool set.
"""

from ..registry import Category
from . import (
    ambientcg,
    animation,
    core,
    figurine,
    geometry_nodes,
    import_export,
    lighting_camera,
    materials,
    mesh_edit,
    modifiers,
    polyhaven,
    render,
    transactions,
    vision,
)

CATEGORIES = [
    mesh_edit.category,
    materials.category,
    modifiers.category,
    animation.category,
    geometry_nodes.category,
    render.category,
    lighting_camera.category,
    import_export.category,
    polyhaven.category,
    ambientcg.category,
    vision.category,
    transactions.category,
    figurine.category,
]

register_core = core.register_core


def all_categories() -> list[Category]:
    return [factory() for factory in CATEGORIES]
