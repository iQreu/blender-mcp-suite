"""Edit-mode mesh handlers built on bmesh."""

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

from .core import _get_object


class _EditMesh:
    """Context manager: enter edit mode on an object, yield its bmesh, and
    write the result back on exit."""

    def __init__(self, object_name):
        self.obj = _get_object(object_name)
        if self.obj.type != "MESH":
            raise ValueError(f"'{object_name}' is not a mesh")

    def __enter__(self):
        bpy.ops.object.select_all(action="DESELECT")
        self.obj.select_set(True)
        bpy.context.view_layer.objects.active = self.obj
        bpy.ops.object.mode_set(mode="EDIT")
        self.bm = bmesh.from_edit_mesh(self.obj.data)
        return self.bm

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            bmesh.update_edit_mesh(self.obj.data)
        bpy.ops.object.mode_set(mode="OBJECT")
        return False


def _elements(bm, mode):
    return {"vertex": bm.verts, "edge": bm.edges, "face": bm.faces}[mode]


def _selection_stats(bm):
    return {
        "selected_verts": sum(1 for v in bm.verts if v.select),
        "selected_edges": sum(1 for e in bm.edges if e.select),
        "selected_faces": sum(1 for f in bm.faces if f.select),
    }


def mesh_select_elements(params):
    mode = params.get("mode", "face")
    select = params.get("select", "all")
    with _EditMesh(params["object_name"]) as bm:
        bm.select_mode = {mode.upper() if mode != "vertex" else "VERT"}
        elements = _elements(bm, mode)
        elements.ensure_lookup_table()
        if select == "all":
            for el in elements:
                el.select = True
        elif select == "none":
            for el in elements:
                el.select = False
        elif select == "invert":
            for el in elements:
                el.select = not el.select
        elif select == "index":
            for el in elements:
                el.select = False
            for i in params.get("indices") or []:
                elements[i].select = True
        elif select == "box":
            low = Vector(params["box_min"])
            high = Vector(params["box_max"])
            obj = bpy.context.view_layer.objects.active
            for el in elements:
                center = _element_center(el)
                world = obj.matrix_world @ center
                el.select = all(low[i] <= world[i] <= high[i] for i in range(3))
        elif select == "linked":
            bpy.ops.mesh.select_linked()
        else:
            raise ValueError(f"unknown select mode '{select}'")
        bm.select_flush_mode()
        return _selection_stats(bm)


def _element_center(el):
    if hasattr(el, "co"):
        return el.co
    if hasattr(el, "verts"):
        verts = list(el.verts)
        return sum((v.co for v in verts), Vector()) / len(verts)
    raise TypeError("unsupported element")


def mesh_extrude(params):
    offset = Vector(params["offset"])
    with _EditMesh(params["object_name"]) as bm:
        geom = [f for f in bm.faces if f.select] or [e for e in bm.edges if e.select] \
            or [v for v in bm.verts if v.select]
        if not geom:
            raise ValueError("nothing selected to extrude")
        result = bmesh.ops.extrude_face_region(bm, geom=geom)
        new_verts = [g for g in result["geom"] if isinstance(g, bmesh.types.BMVert)]
        bmesh.ops.translate(bm, verts=new_verts, vec=offset)
        return {"extruded_verts": len(new_verts)}


def mesh_inset_bevel(params):
    op = params.get("op", "bevel")
    amount = params.get("amount", 0.1)
    with _EditMesh(params["object_name"]) as bm:
        if op == "inset":
            faces = [f for f in bm.faces if f.select]
            if not faces:
                raise ValueError("no faces selected for inset")
            bmesh.ops.inset_region(
                bm, faces=faces, thickness=amount, depth=params.get("depth", 0.0)
            )
            return {"inset_faces": len(faces)}
        if op == "bevel":
            geom = [e for e in bm.edges if e.select] + [v for v in bm.verts if v.select]
            if not geom:
                raise ValueError("no edges/vertices selected for bevel")
            result = bmesh.ops.bevel(
                bm,
                geom=geom,
                offset=amount,
                segments=params.get("segments", 2),
                profile=0.5,
                affect="EDGES",
            )
            return {"bevel_new_faces": len(result["faces"])}
        raise ValueError(f"unknown op '{op}'")


def mesh_subdivide_loopcut(params):
    op = params.get("op", "subdivide")
    with _EditMesh(params["object_name"]) as bm:
        if op == "subdivide":
            edges = [e for e in bm.edges if e.select] or list(bm.edges)
            bmesh.ops.subdivide_edges(
                bm,
                edges=edges,
                cuts=params.get("cuts", 1),
                smooth=params.get("smoothness", 0.0),
                use_grid_fill=True,
            )
            return {"subdivided_edges": len(edges)}
        if op == "loopcut":
            bm.edges.ensure_lookup_table()
            index = params.get("edge_index", -1)
            if index < 0 or index >= len(bm.edges):
                raise ValueError("loopcut requires a valid edge_index")
            # Walk the perpendicular edge ring and subdivide it — a loop cut.
            ring = _edge_ring(bm, bm.edges[index])
            bmesh.ops.subdivide_edgering(
                bm, edges=ring, cuts=params.get("cuts", 1),
                interp_mode="LINEAR", smooth=0.0, profile_shape="LINEAR",
                profile_shape_factor=0.0,
            )
            return {"ring_edges": len(ring)}
        raise ValueError(f"unknown op '{op}'")


def _edge_ring(bm, start_edge):
    ring = {start_edge}
    frontier = [start_edge]
    while frontier:
        edge = frontier.pop()
        for face in edge.link_faces:
            if len(face.verts) != 4:
                continue
            opposite = next(
                (e for e in face.edges if not set(e.verts) & set(edge.verts)), None
            )
            if opposite and opposite not in ring:
                ring.add(opposite)
                frontier.append(opposite)
    return list(ring)


def mesh_transform_selected(params):
    with _EditMesh(params["object_name"]) as bm:
        verts = [v for v in bm.verts if v.select]
        if not verts:
            raise ValueError("nothing selected")
        if params.get("translate"):
            bmesh.ops.translate(bm, verts=verts, vec=Vector(params["translate"]))
        center = sum((v.co for v in verts), Vector()) / len(verts)
        if params.get("rotate"):
            matrix = Euler(params["rotate"], "XYZ").to_matrix().to_4x4()
            bmesh.ops.rotate(bm, verts=verts, cent=center, matrix=matrix)
        if params.get("scale"):
            bmesh.ops.scale(
                bm, verts=verts, vec=Vector(params["scale"]),
                space=Matrix.Translation(-center),
            )
        return {"transformed_verts": len(verts)}


def mesh_merge_weld(params):
    op = params.get("op", "merge_center")
    with _EditMesh(params["object_name"]) as bm:
        if op == "merge_center":
            verts = [v for v in bm.verts if v.select]
            if not verts:
                raise ValueError("nothing selected")
            center = sum((v.co for v in verts), Vector()) / len(verts)
            bmesh.ops.pointmerge(bm, verts=verts, merge_co=center)
            return {"merged_verts": len(verts)}
        if op == "weld":
            before = len(bm.verts)
            bmesh.ops.remove_doubles(
                bm, verts=list(bm.verts), dist=params.get("distance", 0.001)
            )
            return {"removed_verts": before - len(bm.verts)}
        raise ValueError(f"unknown op '{op}'")


def mesh_boolean(params):
    obj = _get_object(params["object_name"])
    cutter = _get_object(params["cutter_name"])
    operations = {"union": "UNION", "difference": "DIFFERENCE", "intersect": "INTERSECT"}
    operation = operations.get(params.get("operation", "difference"))
    if operation is None:
        raise ValueError(f"unknown boolean operation '{params.get('operation')}'")
    modifier = obj.modifiers.new(name="MCP_Boolean", type="BOOLEAN")
    modifier.operation = operation
    modifier.object = cutter
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.modifier_apply(modifier=modifier.name)
    if params.get("delete_cutter", True):
        bpy.data.objects.remove(cutter, do_unlink=True)
    return {
        "object": obj.name,
        "operation": operation,
        "faces": len(obj.data.polygons),
    }


def mesh_cleanup(params):
    op = params.get("op", "remove_doubles")
    obj_name = params["object_name"]
    if op == "remove_doubles":
        return mesh_merge_weld(
            {"object_name": obj_name, "op": "weld", "distance": params.get("distance", 0.0001)}
        )
    with _EditMesh(obj_name) as bm:
        if op == "recalc_normals":
            bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
            return {"faces": len(bm.faces)}
        if op == "dissolve_degenerate":
            before = len(bm.verts)
            bmesh.ops.dissolve_degenerate(
                bm, edges=list(bm.edges), dist=params.get("distance", 0.0001)
            )
            return {"removed_verts": before - len(bm.verts)}
        if op == "triangulate":
            result = bmesh.ops.triangulate(bm, faces=list(bm.faces))
            return {"faces": len(result["faces"])}
        raise ValueError(f"unknown cleanup op '{op}'")
