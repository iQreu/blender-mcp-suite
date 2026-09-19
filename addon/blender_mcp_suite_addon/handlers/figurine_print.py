"""3D-print preparation for figurines: fuse all parts into watertight solids
by voxel remeshing, optionally split head/body with a peg-and-socket joint,
measure the result, and export binary STL in millimetres.

The returned facts (non-manifold edges, shells, volume) are measured on the
final meshes - they are the ground truth for "is this printable".
"""

import os
import struct

import bmesh
import bpy

from ..figurine_geo import add_tube
from .core import _vec
from .figurine import (
    _BASE_HEIGHT,
    _NECK_Z,
    _collection,
    _descendants,
    _get_root,
    _part,
    _remove_object,
    _visible_meshes,
    _world_bounds,
)

_PEG_RADIUS = 0.055
_PEG_BELOW = 0.07
_PEG_ABOVE = 0.09

# Thinnest generated feature per part role, as a diameter in figure units.
# Voxels must be a few times smaller or the feature breaks into fragments.
_THIN_FEATURES = {"glasses": 0.014, "mouth": 0.016, "brows": 0.024}
_VOXELS_PER_FEATURE = 3.0


def _evaluated_copy(obj):
    """Replace obj's mesh with its modifier-evaluated result."""
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    result = bpy.data.meshes.new_from_object(obj.evaluated_get(depsgraph))
    old = obj.data
    obj.modifiers.clear()
    obj.data = result
    bpy.data.meshes.remove(old)


def _solid_object(name, bm, collection):
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    return obj


def _fuse(name, sources, voxel_size, collection):
    """World-space union of the source objects via voxel remesh."""
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    bm = bmesh.new()
    for source in sources:
        temp = bpy.data.meshes.new_from_object(source.evaluated_get(depsgraph))
        temp.transform(source.matrix_world)
        bm.from_mesh(temp)
        bpy.data.meshes.remove(temp)
    obj = _solid_object(name, bm, collection)
    remesh = obj.modifiers.new("MCP_FigRemesh", "REMESH")
    remesh.mode = "VOXEL"
    remesh.voxel_size = voxel_size
    remesh.adaptivity = 0.0
    remesh.use_smooth_shade = True
    _evaluated_copy(obj)
    return obj


def _solvers():
    available = bpy.types.BooleanModifier.bl_rna.properties["solver"].enum_items.keys()
    return [s for s in ("MANIFOLD", "EXACT") if s in available]


def _boolean(obj, cutter, operation):
    """Apply a boolean, preferring the fast manifold solver and falling back
    to the exact one when it yields nothing."""
    original = obj.data.copy()
    for solver in _solvers():
        modifier = obj.modifiers.new("MCP_FigBool", "BOOLEAN")
        modifier.operation = operation
        modifier.object = cutter
        modifier.solver = solver
        _evaluated_copy(obj)
        if len(obj.data.polygons) > 0:
            bpy.data.meshes.remove(original)
            return solver
        old = obj.data
        obj.data = original.copy()
        bpy.data.meshes.remove(old)
    bpy.data.meshes.remove(original)
    raise RuntimeError(f"boolean {operation} on '{obj.name}' produced an empty mesh")


def _cylinder(name, root, z0, z1, radius, collection):
    bm = bmesh.new()
    add_tube(bm, [(0.0, 0.0, z0), (0.0, 0.0, z1)], radius, segments=48,
             matrix=root.matrix_world)
    return _solid_object(name, bm, collection)


def _shells(bm):
    """Connected components as lists of verts."""
    bm.verts.index_update()
    seen = set()
    shells = []
    for vert in bm.verts:
        if vert.index in seen:
            continue
        shell = []
        stack = [vert]
        seen.add(vert.index)
        while stack:
            current = stack.pop()
            shell.append(current)
            for edge in current.link_edges:
                other = edge.other_vert(current)
                if other.index not in seen:
                    seen.add(other.index)
                    stack.append(other)
        shells.append(shell)
    return shells


def _shell_volume(shell):
    volume = 0.0
    faces = {face for vert in shell for face in vert.link_faces}
    for face in faces:
        origin = face.verts[0].co
        for i in range(1, len(face.verts) - 1):
            volume += origin.dot(face.verts[i].co.cross(face.verts[i + 1].co))
    return abs(volume) / 6.0


def _drop_fragments(obj, min_fraction=0.01):
    """Delete shells smaller than min_fraction of the largest one (crumbs left
    by booleans and by voxelizing sub-voxel details). Returns how many."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    shells = _shells(bm)
    dropped = 0
    if len(shells) > 1:
        volumes = [_shell_volume(shell) for shell in shells]
        threshold = max(volumes) * min_fraction
        doomed = [v for shell, volume in zip(shells, volumes) if volume < threshold for v in shell]
        dropped = sum(1 for volume in volumes if volume < threshold)
        if doomed:
            bmesh.ops.delete(bm, geom=doomed, context="VERTS")
            bm.to_mesh(obj.data)
    bm.free()
    return dropped


def _facts(obj, mm_per_unit):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    non_manifold = sum(1 for edge in bm.edges if len(edge.link_faces) != 2)
    facts = {
        "object": obj.name,
        "watertight": non_manifold == 0 and len(bm.faces) > 0,
        "non_manifold_edges": non_manifold,
        "shells": len(_shells(bm)),
        "triangles": sum(len(face.verts) - 2 for face in bm.faces),
        "volume_cm3": round(abs(bm.calc_volume()) * mm_per_unit ** 3 / 1000.0, 3),
    }
    bm.free()
    lo, hi, _ = _world_bounds([obj])
    facts["dimensions_mm"] = [round(d * mm_per_unit, 2) for d in (hi - lo)]
    return facts


def _write_stl(mesh, path, mm_per_unit, origin):
    import numpy as np

    mesh.calc_loop_triangles()
    coords = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", coords)
    coords = (coords.reshape(-1, 3) - np.array(origin, dtype=np.float32)) * mm_per_unit
    indices = np.empty(len(mesh.loop_triangles) * 3, dtype=np.int32)
    mesh.loop_triangles.foreach_get("vertices", indices)
    triangles = coords[indices.reshape(-1, 3)]
    normals = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    lengths = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.divide(normals, lengths, out=np.zeros_like(normals), where=lengths > 0)
    records = np.zeros(len(triangles), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    records["n"] = normals
    records["v"] = triangles
    with open(path, "wb") as fh:
        fh.write(b"blender-mcp-suite figurine (mm)".ljust(80, b" "))
        fh.write(struct.pack("<I", len(triangles)))
        fh.write(records.tobytes())


def figurine_print_prep(params):
    root = _get_root(params.get("name") or "Fig")
    height_mm = float(params.get("height_mm", 100.0))
    split_head = bool(params.get("split_head", True))
    export_dir = params.get("export_dir") or ""

    bpy.context.view_layer.update()
    sources = _visible_meshes(_descendants(root))
    lo, hi, _ = _world_bounds(sources)
    total_height = hi.z - lo.z
    mm_per_unit = height_mm / total_height
    voxel_size = float(params.get("voxel_mm", 0.5)) / mm_per_unit
    clearance = float(params.get("peg_clearance_mm", 0.2)) / mm_per_unit
    figure_scale = root.matrix_world.to_scale().x

    print_name = f"{root.name}_Print"
    collection = _collection(print_name)
    for obj in list(collection.objects):
        _remove_object(obj)

    head = _part(root, "head")
    notes = []
    solids = []
    thin = {role: size for role, size in _THIN_FEATURES.items() if _part(root, role) is not None}
    if thin:
        role, size = min(thin.items(), key=lambda item: item[1])
        needed_mm = size * figure_scale * mm_per_unit / _VOXELS_PER_FEATURE
        if float(params.get("voxel_mm", 0.5)) > needed_mm:
            notes.append(
                f"voxel_mm is too coarse for the {role} ({round(size * figure_scale * mm_per_unit, 2)} "
                f"mm thick at this height): use voxel_mm <= {round(needed_mm, 2)} or a taller "
                "print, otherwise the part breaks into loose fragments"
            )
    if split_head and head is not None:
        head_set = set(_visible_meshes([head] + _descendants(head)))
        body_set = [o for o in sources if o not in head_set]
        head_solid = _fuse(f"{print_name}_Head", list(head_set), voxel_size, collection)
        body_solid = _fuse(f"{print_name}_Body", body_set, voxel_size, collection)

        base_h = _BASE_HEIGHT if _part(root, "base") is not None else 0.0
        neck = base_h + _NECK_Z
        local_clearance = clearance / figure_scale
        peg = _cylinder("MCP_FigPeg", root, neck - _PEG_BELOW, neck + _PEG_ABOVE,
                        _PEG_RADIUS, collection)
        socket = _cylinder("MCP_FigSocket", root, neck - _PEG_BELOW - 0.05,
                           neck + _PEG_ABOVE + 2.0 * local_clearance,
                           _PEG_RADIUS + local_clearance, collection)
        # the body wins every overlap: the head (and hair draped over the
        # shoulders) is carved to seat on it, then gets the peg socket
        solver = _boolean(head_solid, body_solid, "DIFFERENCE")
        _boolean(head_solid, socket, "DIFFERENCE")
        _boolean(body_solid, peg, "UNION")
        _remove_object(peg)
        _remove_object(socket)
        notes.append(
            f"head/body joint: peg radius {round(_PEG_RADIUS * figure_scale * mm_per_unit, 2)} mm "
            f"with {params.get('peg_clearance_mm', 0.2)} mm clearance (boolean solver: {solver}); "
            "the head is carved to seat on the body, so dry-fit before gluing"
        )
        hair = _part(root, "hair")
        if hair is not None:
            hair_lo, _, _ = _world_bounds([hair])
            if hair_lo.z < lo.z + (neck - 0.08) * figure_scale:
                notes.append(
                    "hair hangs below the neck and wraps the shoulders: check that the head "
                    "piece can slide onto the body, or print with split_head=false"
                )
        solids = [("head", head_solid), ("body", body_solid)]
    else:
        solids = [("full", _fuse(f"{print_name}_Full", sources, voxel_size, collection))]

    origin = ((lo.x + hi.x) / 2.0, (lo.y + hi.y) / 2.0, lo.z)
    pieces = []
    for key, solid in solids:
        dropped = _drop_fragments(solid)
        if dropped:
            notes.append(f"{key}: removed {dropped} tiny loose fragment(s) (< 1% of the piece)")
        facts = _facts(solid, mm_per_unit)
        facts["piece"] = key
        if facts["shells"] > 1:
            notes.append(
                f"{key}: {facts['shells']} separate shells - something is not fused to the "
                "rest (voxel_mm too coarse for a thin part, or a floating attachment)"
            )
        if export_dir:
            os.makedirs(export_dir, exist_ok=True)
            path = os.path.join(export_dir, f"{root.name}_{key}.stl")
            _write_stl(solid.data, path, mm_per_unit, origin)
            facts["stl_path"] = path
            facts["stl_bytes"] = os.path.getsize(path)
        pieces.append(facts)
        solid.hide_render = True
        solid.hide_viewport = True

    return {
        "figurine": root.name,
        "collection": collection.name,
        "height_mm": height_mm,
        "mm_per_unit": round(mm_per_unit, 4),
        "voxel_mm": float(params.get("voxel_mm", 0.5)),
        "overall_dimensions_mm": [round(d * mm_per_unit, 2) for d in (hi - lo)],
        "pieces": pieces,
        "all_watertight": all(p["watertight"] for p in pieces),
        "notes": notes,
        "hidden": "print solids are hidden in viewport/render; unhide to inspect",
        "bounds_used": {"min": _vec(lo), "max": _vec(hi)},
    }
