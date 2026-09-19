"""Figurine handlers: parametric vinyl-style figure built from a resolved
FigureSpec (see blender_mcp_suite.figurespec on the server side).

Conventions: the figure stands at its root empty, faces -Y, up is +Z, and is
1.0 unit tall before the root scale is applied. Every generated object
carries a 'figurine_part' role property; anything else parented into the
hierarchy is treated as a user attachment and survives rebuilds.
"""

import base64
import json
import math
import os
import tempfile

import bmesh
import bpy
from mathutils import Matrix, Quaternion, Vector

from . import vision
from .core import _get_object, _vec
from ..figurine_geo import (
    Superellipsoid,
    add_box,
    add_cone,
    add_superellipsoid,
    add_tube,
)

ROLE_KEY = "figurine_part"
SPEC_KEY = "figurine_spec"

_BUILD_WIDTH = {"slim": 0.88, "average": 1.0, "stocky": 1.15}
_HEAD_SHAPES = {
    # radii as (x, y, z) at head_scale 1, then north-south / east-west exponents
    "classic": ((0.29, 0.255, 0.25), 0.70, 0.75),
    "round": ((0.275, 0.26, 0.25), 1.0, 1.0),
    "square": ((0.285, 0.25, 0.245), 0.5, 0.55),
    "oval": ((0.25, 0.245, 0.27), 0.9, 0.95),
}
_NECK_Z = 0.50  # head pivot / head-body split height in figure units
_BASE_HEIGHT = 0.045
_BIG = 10.0

# Hair caps: shell scale, then the region that is cut away, in head-relative
# units of the head radii: everything in front of face_y below fringe within
# +-face_w is removed (the face opening), and everything below bottom.
_HAIR_CAPS = {
    "buzz": dict(scale=(1.03, 1.03, 1.03), fringe=0.55, face_y=0.05, face_w=2.0, bottom=-0.30),
    "short": dict(scale=(1.08, 1.08, 1.08), fringe=0.45, face_y=0.14, face_w=2.0, bottom=-0.45),
    "bob": dict(scale=(1.12, 1.12, 1.10), fringe=0.40, face_y=-0.30, face_w=0.80, bottom=-1.02),
    "long": dict(scale=(1.12, 1.14, 1.55), offset=(0.0, 0.0, -0.45), fringe=0.42,
                 face_y=-0.30, face_w=0.80, bottom=-2.5),
    "afro": dict(scale=(1.32, 1.38, 1.30), offset=(0.0, 0.05, 0.22), fringe=0.50,
                 face_y=-0.55, face_w=0.80, bottom=-0.45, round=True),
}
_EAR_COVERING_HAIR = {"bob", "long", "afro"}
_HAIR_BASE = {
    "side_part": "short", "spiky": "short", "curly": "short", "mohawk": "buzz",
    "ponytail": "short", "pigtails": "short", "bun": "short",
}

_MATERIAL_KINDS = {
    "vinyl": dict(roughness=0.38, coat=0.25),
    "matte": dict(roughness=0.6, coat=0.0),
    "gloss": dict(roughness=0.08, coat=1.0),
}

_VIEW_DIRECTIONS = {
    "front": (0.0, -1.0, 0.0),
    "three_quarter": (0.65, -1.0, 0.22),
    "side": (1.0, 0.0, 0.0),
    "back": (0.0, 1.0, 0.0),
    "face": (0.0, -1.0, 0.0),
}
_TEMP_CAMERA = "MCP_FigurineCam"


# --------------------------------------------------------------------------
# hierarchy helpers (shared with figurine_print)
# --------------------------------------------------------------------------

def _get_root(name):
    root = bpy.data.objects.get(name)
    if root is None or SPEC_KEY not in root.keys():
        figurines = [o.name for o in bpy.data.objects if SPEC_KEY in o.keys()]
        raise KeyError(f"figurine '{name}' not found; figurines in this file: {figurines}")
    return root


def _descendants(obj):
    out = []
    for child in obj.children:
        out.append(child)
        out.extend(_descendants(child))
    return out


def _part(root, role):
    return next((o for o in _descendants(root) if o.get(ROLE_KEY) == role), None)


def _world_bounds(objects):
    points = [o.matrix_world @ Vector(c) for o in objects if o.type == "MESH" for c in o.bound_box]
    if not points:
        raise ValueError("figurine has no mesh parts")
    lo = Vector([min(p[i] for p in points) for i in range(3)])
    hi = Vector([max(p[i] for p in points) for i in range(3)])
    return lo, hi, points


def _visible_meshes(objects):
    return [o for o in objects if o.type == "MESH" and not o.hide_render]


def _remove_object(obj):
    data = obj.data
    bpy.data.objects.remove(obj, do_unlink=True)
    if data is not None and data.users == 0:
        if isinstance(data, bpy.types.Mesh):
            bpy.data.meshes.remove(data)
        elif isinstance(data, bpy.types.Curve):
            bpy.data.curves.remove(data)
        elif isinstance(data, bpy.types.Camera):
            bpy.data.cameras.remove(data)
        elif isinstance(data, bpy.types.Light):
            bpy.data.lights.remove(data)


def _collection(name):
    collection = bpy.data.collections.get(name)
    if collection is None:
        collection = bpy.data.collections.new(name)
    scene_root = bpy.context.scene.collection
    if collection.name not in scene_root.children.keys():
        try:
            scene_root.children.link(collection)
        except RuntimeError:
            pass  # already linked deeper in the scene's collection tree
    return collection


def _mix(color_a, color_b, factor):
    return [a + (b - a) * factor for a, b in zip(color_a, color_b)]


# --------------------------------------------------------------------------
# builder
# --------------------------------------------------------------------------

class _Builder:
    def __init__(self, spec):
        self.spec = spec
        self.name = spec["name"]
        self.collection = _collection(self.name)
        self.parts = {}
        self.anchors = {}
        self.bw = _BUILD_WIDTH[spec["proportions"]["build"]]
        self.base_h = _BASE_HEIGHT if spec["base"]["enabled"] else 0.0

        radii, e_ns, e_ew = _HEAD_SHAPES[spec["head"]["shape"]]
        hs = spec["proportions"]["head_scale"]
        radii = tuple(r * hs for r in radii)
        self.head = Superellipsoid((0.0, 0.0, _NECK_Z + radii[2]), radii, e_ns, e_ew)
        self.pivot = Vector((0.0, 0.0, _NECK_Z))
        self.torso = Superellipsoid(
            (0.0, 0.0, 0.36), (0.175 * self.bw, 0.12 * self.bw, 0.17), 0.6, 0.8
        )
        self.eye_r = 0.155 * radii[2] * spec["eyes"]["size"]
        self.eye_x = 0.40 * radii[0] * spec["eyes"]["spacing"]
        self.eye_z = -0.05 * radii[2]

    # -- plumbing ----------------------------------------------------------

    def material(self, role, color, kind="vinyl"):
        mat_name = f"{self.name}_Mat_{role}"
        material = bpy.data.materials.get(mat_name) or bpy.data.materials.new(mat_name)
        material.use_nodes = True
        rgba = (color[0], color[1], color[2], 1.0)
        material.diffuse_color = rgba
        bsdf = next((n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is not None:
            settings = _MATERIAL_KINDS[kind]
            bsdf.inputs["Base Color"].default_value = rgba
            bsdf.inputs["Roughness"].default_value = settings["roughness"]
            coat = bsdf.inputs.get("Coat Weight") or bsdf.inputs.get("Clearcoat")
            if coat is not None:
                coat.default_value = settings["coat"]
        material.roughness = _MATERIAL_KINDS[kind]["roughness"]
        return material

    def emit(self, role, bm, materials, parent, in_head=False, sharp_deg=None):
        mesh = bpy.data.meshes.new(f"{self.name}_{role}")
        bm.to_mesh(mesh)
        bm.free()
        if in_head:
            mesh.transform(Matrix.Translation(-self.pivot))
        for material in materials:
            mesh.materials.append(material)
        if sharp_deg is not None and hasattr(mesh, "set_sharp_from_angle"):
            mesh.set_sharp_from_angle(angle=math.radians(sharp_deg))
        label = "".join(word.capitalize() for word in role.split("_"))
        obj = bpy.data.objects.new(f"{self.name}_{label}", mesh)
        obj[ROLE_KEY] = role
        self.collection.objects.link(obj)
        obj.parent = parent
        self.parts[role] = obj
        return obj

    def anchor(self, key, position, parent, in_head=False):
        obj = bpy.data.objects.new(f"{self.name}_Anchor_{key}", None)
        obj.empty_display_type = "PLAIN_AXES"
        obj.empty_display_size = 0.05
        obj[ROLE_KEY] = f"anchor_{key}"
        self.collection.objects.link(obj)
        obj.parent = parent
        obj.location = Vector(position) - (self.pivot if in_head else Vector())
        self.parts[f"anchor_{key}"] = obj
        self.anchors[key] = obj

    def _temp_object(self, build):
        bm = bmesh.new()
        build(bm)
        mesh = bpy.data.meshes.new("MCP_FigTmp")
        bm.to_mesh(mesh)
        bm.free()
        obj = bpy.data.objects.new("MCP_FigTmp", mesh)
        self.collection.objects.link(obj)
        return obj

    def boolean(self, build_target, cutters):
        """Build a shell and apply (operation, build_cutter) booleans to it.
        Returns a new Mesh datablock (caller merges it with merge_mesh)."""
        target = self._temp_object(build_target)
        for operation, build_cutter in cutters:
            cutter = self._temp_object(build_cutter)
            modifier = target.modifiers.new("MCP_FigBool", "BOOLEAN")
            modifier.operation = operation
            modifier.object = cutter
            modifier.solver = "EXACT"
            bpy.context.view_layer.update()
            depsgraph = bpy.context.evaluated_depsgraph_get()
            result = bpy.data.meshes.new_from_object(target.evaluated_get(depsgraph))
            target.modifiers.remove(modifier)
            old = target.data
            target.data = result
            bpy.data.meshes.remove(old)
            _remove_object(cutter)
        mesh = target.data
        bpy.data.objects.remove(target, do_unlink=True)
        return mesh

    @staticmethod
    def merge_mesh(bm, mesh, mat=0):
        known = set(bm.faces)
        bm.from_mesh(mesh)
        for face in bm.faces:
            if face not in known:
                face.material_index = mat
                face.smooth = True
        bpy.data.meshes.remove(mesh)

    # -- build -------------------------------------------------------------

    def build(self):
        spec = self.spec
        root = bpy.data.objects.new(self.name, None)
        root.empty_display_type = "ARROWS"
        root.empty_display_size = 0.15
        self.collection.objects.link(root)
        self.root = root
        self.parts["root"] = root

        skin = spec["head"]["skin_tone"]
        self.mat_skin = self.material("Skin", skin)

        self.build_body()
        self.build_head()
        self.build_face()
        self.build_hair()
        self.build_facial_hair()
        self.build_glasses()
        self.build_headwear()
        self.build_base()

        head_obj = self.parts["head"]
        pose = spec["pose"]
        head_obj.rotation_euler = (
            0.0, math.radians(pose["head_tilt_deg"]), math.radians(pose["head_turn_deg"])
        )
        return root

    def build_body(self):
        spec = self.spec
        bw = self.bw
        outfit = spec["outfit"]
        top_style = outfit["top"]["style"]
        bottom_style = "dress" if top_style == "dress" else outfit["bottom"]["style"]
        mat_top = self.material("Top", outfit["top"]["color"])
        mat_secondary = self.material("TopSecondary", outfit["top"]["secondary_color"])
        mat_accent = self.material("TopAccent", outfit["top"]["accent_color"])
        mat_bottom = self.material("Bottom", outfit["bottom"]["color"])
        mat_shoes = self.material("Shoes", outfit["shoes"]["color"])

        # torso (+ garment details)
        bm = bmesh.new()
        torso = self.torso
        add_superellipsoid(bm, torso.radii, torso.center, torso.e_ns, torso.e_ew,
                           segments=40, rings=20, mat=0)
        if top_style == "dress":
            squash = Matrix.Diagonal((1.0, 0.85, 1.0, 1.0))
            add_tube(bm, [(0, 0, 0.36), (0, 0, 0.22), (0, 0, 0.10)],
                     [0.16 * bw, 0.215 * bw, 0.27 * bw], segments=40, matrix=squash, mat=0)
        elif top_style == "suit":
            point, normal = torso.front(0.0, 0.075, lift=0.002)
            facing = (-normal).to_track_quat("Y", "Z")
            add_superellipsoid(bm, (0.05 * bw, 0.012, 0.075), point, rot=facing,
                               segments=20, rings=10, mat=1)
            point, normal = torso.front(0.0, 0.055, lift=0.012)
            add_superellipsoid(bm, (0.022, 0.01, 0.062), point, e_ns=2.0,
                               rot=(-normal).to_track_quat("Y", "Z"),
                               segments=12, rings=8, mat=2)
        elif top_style == "hoodie":
            add_superellipsoid(bm, (0.14 * bw, 0.085, 0.075), (0.0, 0.085, 0.50),
                               segments=24, rings=12, mat=0)
            for side in (-1, 1):
                points = [torso.front(side * 0.03, dz, lift=0.006)[0] for dz in (0.12, 0.08, 0.04)]
                add_tube(bm, points, 0.007, segments=8, round_caps=True, mat=1)
        torso_obj = self.emit("torso", bm, [mat_top, mat_secondary, mat_accent], self.root)
        torso_obj.location = (0.0, 0.0, self.base_h)

        # legs
        bm = bmesh.new()
        leg_x = 0.085 * bw
        for side in (-1, 1):
            x = side * leg_x
            if bottom_style == "pants":
                add_tube(bm, [(x, 0, 0.05), (x, 0, 0.25)], 0.066 * bw, segments=24, mat=0)
            elif bottom_style == "shorts":
                add_tube(bm, [(x, 0, 0.05), (x, 0, 0.25)], 0.060 * bw, segments=24, mat=1)
                add_tube(bm, [(x, 0, 0.135), (x, 0, 0.25)], 0.070 * bw, segments=24, mat=0)
            else:  # skirt / dress: bare legs
                add_tube(bm, [(x, 0, 0.05), (x, 0, 0.25)], 0.060 * bw, segments=24, mat=1)
        if bottom_style in ("pants", "shorts"):
            add_superellipsoid(bm, (0.166 * bw, 0.116 * bw, 0.07), (0, 0, 0.225),
                               e_ns=0.7, e_ew=0.8, segments=32, rings=12, mat=0)
        elif bottom_style == "skirt":
            squash = Matrix.Diagonal((1.0, 0.85, 1.0, 1.0))
            add_tube(bm, [(0, 0, 0.31), (0, 0, 0.16)], [0.168 * bw, 0.245 * bw],
                     segments=40, matrix=squash, mat=0)
        self.emit("legs", bm, [mat_bottom, self.mat_skin], torso_obj, sharp_deg=50)

        # shoes
        bm = bmesh.new()
        for side in (-1, 1):
            add_superellipsoid(bm, (0.072 * bw, 0.105, 0.042), (side * leg_x, -0.03, 0.042),
                               e_ns=0.7, e_ew=0.85, segments=24, rings=12, mat=0)
        self.emit("shoes", bm, [mat_shoes], torso_obj)

        # arms: side +1 is the figure's left (+X), -1 its right
        bm = bmesh.new()
        long_sleeves = top_style in ("longsleeve", "hoodie", "suit")
        for side, pose in ((1, spec["pose"]["arm_left"]), (-1, spec["pose"]["arm_right"])):
            shoulder, elbow, hand = self.arm_points(side, pose)
            add_tube(bm, [shoulder, elbow, hand], [0.05, 0.047, 0.044], segments=16,
                     round_caps=True, smooth=5, mat=0 if long_sleeves else 1)
            if not long_sleeves:
                add_tube(bm, [shoulder, shoulder.lerp(elbow, 0.75)], [0.058, 0.056],
                         segments=16, mat=0)
            add_superellipsoid(bm, (0.056, 0.056, 0.056), hand, segments=20, rings=10, mat=1)
            key = "hand_l" if side == 1 else "hand_r"
            self.anchor(key, hand + Vector((0.0, -0.03, 0.0)), torso_obj)
        self.emit("arms", bm, [mat_top, self.mat_skin], torso_obj, sharp_deg=50)

        self.anchor("chest", torso.front(0.0, 0.04, lift=0.01)[0], torso_obj)
        self.anchor("back", (0.0, torso.radii[1] + 0.01, 0.38), torso_obj)

    def arm_points(self, side, pose):
        bw = self.bw
        shoulder = Vector((side * 0.15 * bw, 0.0, 0.455))
        if pose == "hips":
            elbow = Vector((side * 0.30 * bw, 0.03, 0.375))
            hand = Vector((side * 0.185 * bw, -0.05, 0.30))
        elif pose == "up":
            hand_z = 0.61
            clear = self.head.side_x(hand_z - self.head.center.z) + 0.075
            elbow = Vector((side * max(0.29 * bw, clear - 0.04), 0.0, 0.47))
            hand = Vector((side * max(0.335 * bw, clear), -0.02, hand_z))
        elif pose == "forward":
            elbow = Vector((side * 0.20 * bw, -0.10, 0.40))
            hand = Vector((side * 0.17 * bw, -0.23, 0.41))
        else:  # down
            elbow = Vector((side * 0.215 * bw, 0.0, 0.37))
            hand = Vector((side * 0.245 * bw, -0.015, 0.275))
        return shoulder, elbow, hand

    def build_head(self):
        spec = self.spec
        head = self.head
        a, b, c = head.radii
        bm = bmesh.new()
        head.shell(bm, segments=64, rings=32)
        if spec["head"]["ears"] and spec["hair"]["style"] not in _EAR_COVERING_HAIR:
            ear_z = -0.08 * c
            for side in (-1, 1):
                add_superellipsoid(
                    bm, (0.028, 0.04, 0.055),
                    head.center + Vector((side * (head.side_x(ear_z) + 0.012), 0.0, ear_z)),
                    segments=16, rings=8,
                )
        nose = spec["head"]["nose"]
        if nose != "none":
            radius = 0.02 if nose == "small" else 0.032
            point, _ = head.front(0.0, -0.22 * c, lift=radius * 0.3)
            add_superellipsoid(bm, (radius, radius, radius), point, segments=16, rings=8)
        head_obj = self.emit("head", bm, [self.mat_skin], self.root, in_head=True)
        head_obj.location = (0.0, 0.0, self.base_h + _NECK_Z)
        self.anchor("head_top", head.center + Vector((0.0, 0.0, c)), head_obj, in_head=True)

    def build_face(self):
        spec = self.spec
        head = self.head
        a, b, c = head.radii
        head_obj = self.parts["head"]
        r = self.eye_r

        # eyes
        bm = bmesh.new()
        for side in (-1, 1):
            point, normal = head.front(side * self.eye_x, self.eye_z, lift=r * 0.05)
            facing = normal.to_track_quat("Z", "Y")
            add_superellipsoid(bm, (r, r, r * 0.3), point, rot=facing, segments=28, rings=12, mat=0)
            if spec["eyes"]["highlight"]:
                glint = point + normal * (r * 0.27) + Vector((-r * 0.32, 0.0, r * 0.36))
                add_superellipsoid(bm, (r * 0.2, r * 0.2, r * 0.2), glint,
                                   segments=10, rings=6, mat=1)
        mat_eyes = self.material("Eyes", spec["eyes"]["color"], "gloss")
        mat_white = self.material("White", (0.9, 0.9, 0.9), "gloss")
        self.emit("eyes", bm, [mat_eyes, mat_white], head_obj, in_head=True)

        # eyebrows
        style = spec["eyebrows"]["style"]
        if style != "none":
            offsets = {
                "straight": (0.0, 0.0, 0.0),
                "thick": (0.0, 0.0, 0.0),
                "arched": (-0.1, 0.45, -0.1),
                "angry": (-0.5, 0.0, 0.3),
                "sad": (0.4, 0.1, -0.35),
            }[style]
            radius = 0.02 if style == "thick" else 0.012
            base_z = self.eye_z + r * 2.0
            bm = bmesh.new()
            for side in (-1, 1):
                xs = (self.eye_x - 0.95 * r, self.eye_x, self.eye_x + 1.05 * r)
                points = [
                    head.front(side * x, base_z + dz * r, lift=radius * 0.4)[0]
                    for x, dz in zip(xs, offsets)
                ]
                add_tube(bm, points, radius, segments=10, round_caps=True, smooth=4)
            mat = self.material("Brows", spec["eyebrows"]["color"], "matte")
            self.emit("brows", bm, [mat], head_obj, in_head=True)

        # mouth
        mouth = spec["mouth"]["style"]
        if mouth != "none":
            bm = bmesh.new()
            width = 0.24 * a
            curve = 0.035 if mouth == "smile" else 0.0
            points = []
            for i in range(7):
                t = -1.0 + 2.0 * i / 6.0
                z = -0.45 * c - curve + curve * t * t
                points.append(head.front(t * width, z, lift=0.003)[0])
            add_tube(bm, points, 0.008, segments=8, round_caps=True)
            mat = self.material("Mouth", (0.06, 0.012, 0.012), "matte")
            self.emit("mouth", bm, [mat], head_obj, in_head=True)

        if spec["head"]["blush"]:
            bm = bmesh.new()
            for side in (-1, 1):
                point, normal = head.front(side * 0.62 * a, -0.30 * c, lift=0.001)
                add_superellipsoid(bm, (0.04, 0.04, 0.005), point,
                                   rot=normal.to_track_quat("Z", "Y"), segments=20, rings=8)
            mat = self.material("Blush", (0.85, 0.22, 0.27), "matte")
            self.emit("blush", bm, [mat], head_obj, in_head=True)

    # -- hair --------------------------------------------------------------

    def _cap_region(self, cap):
        a, b, c = self.head.radii

        def inside(rel):
            if rel.z < cap["bottom"] * c:
                return False
            in_face = (abs(rel.x) < cap["face_w"] * a and rel.y < cap["face_y"] * b
                       and rel.z < cap["fringe"] * c)
            return not in_face

        return inside

    def _cap_mesh(self, cap):
        head = self.head
        a, b, c = head.radii
        center = head.center
        offset = tuple(o * r for o, r in zip(cap.get("offset", (0, 0, 0)), head.radii))
        roundness = 1.0 if cap.get("round") else None

        def shell(bm):
            head.shell(bm, scale=cap["scale"], offset=offset, e_ns=roundness, e_ew=roundness)

        def face_box(bm):
            add_box(bm,
                    (center.x - cap["face_w"] * a, center.y - _BIG, center.z - _BIG),
                    (center.x + cap["face_w"] * a, center.y + cap["face_y"] * b,
                     center.z + cap["fringe"] * c))

        def bottom_box(bm):
            add_box(bm, (-_BIG, -_BIG, center.z - _BIG),
                    (_BIG, _BIG, center.z + cap["bottom"] * c))

        return self.boolean(shell, [("DIFFERENCE", face_box), ("DIFFERENCE", bottom_box)])

    def build_hair(self):
        style = self.spec["hair"]["style"]
        if style == "bald":
            return
        head = self.head
        a, b, c = head.radii
        center = head.center
        cap = _HAIR_CAPS[_HAIR_BASE.get(style, style)]
        bm = bmesh.new()
        self.merge_mesh(bm, self._cap_mesh(cap))
        inside = self._cap_region(cap)

        if style == "side_part":
            add_superellipsoid(
                bm, (0.62 * a, 0.28 * b, 0.17 * c),
                center + Vector((0.28 * a, -0.92 * b, 0.64 * c)),
                rot=Quaternion((0.0, 1.0, 0.0), math.radians(-12.0)), segments=24, rings=12,
            )
        elif style == "spiky":
            directions = [Vector((0.0, 0.0, 1.0))]
            for count, elevation in ((6, 58.0), (9, 28.0)):
                for i in range(count):
                    azimuth = 2.0 * math.pi * (i + 0.5) / count
                    ce = math.cos(math.radians(elevation))
                    directions.append(Vector((ce * math.cos(azimuth), ce * math.sin(azimuth),
                                              math.sin(math.radians(elevation)))))
            for direction in directions:
                rel = self._radial(direction, 1.0)
                if not inside(rel):
                    continue
                lean = (direction + Vector((0.0, 0.0, 0.6))).normalized()
                add_cone(bm, center + rel, center + rel + lean * 0.17, 0.075, segments=10)
        elif style == "curly":
            golden = math.pi * (3.0 - math.sqrt(5.0))
            count = 110
            for i in range(count):
                z = 1.0 - 2.0 * (i + 0.5) / count
                ring = math.sqrt(max(0.0, 1.0 - z * z))
                direction = Vector((ring * math.cos(golden * i), ring * math.sin(golden * i), z))
                rel = self._radial(direction, 1.07)
                if inside(rel):
                    add_superellipsoid(bm, (0.058, 0.058, 0.058), center + rel,
                                       segments=10, rings=6)
        elif style == "mohawk":
            for i in range(8):
                angle = math.radians(-48.0 + i * 17.0)
                direction = Vector((0.0, math.sin(angle), math.cos(angle)))
                rel = self._radial(direction, 1.0)
                add_cone(bm, center + rel, center + rel + direction * 0.21, 0.06, segments=10)
        elif style == "ponytail":
            points = [center + Vector((0.0, y * b, z * c)) for y, z in
                      ((0.95, 0.35), (1.45, 0.20), (1.52, -0.45), (1.32, -1.0))]
            add_tube(bm, points, [0.05, 0.078, 0.062, 0.02], segments=16, round_caps=True,
                     smooth=6)
        elif style == "pigtails":
            for side in (-1, 1):
                points = [center + Vector((side * x * a, 0.15 * b, z * c)) for x, z in
                          ((0.95, 0.15), (1.38, 0.05), (1.45, -0.55), (1.30, -1.0))]
                add_tube(bm, points, [0.045, 0.07, 0.058, 0.02], segments=16,
                         round_caps=True, smooth=6)
        elif style == "bun":
            radius = 0.40 * c
            add_superellipsoid(bm, (radius, radius, radius),
                               center + Vector((0.0, 0.45 * b, 1.02 * c)), segments=24, rings=12)

        mat = self.material("Hair", self.spec["hair"]["color"], "matte")
        self.emit("hair", bm, [mat], self.parts["head"], in_head=True, sharp_deg=55)

    def _radial(self, direction, scale):
        """Head-relative point where a ray from the head center along
        direction pierces the head surface, scaled outward."""
        head = self.head
        a, b, c = head.radii
        value = (
            (abs(direction.x / a) ** (2.0 / head.e_ew) + abs(direction.y / b) ** (2.0 / head.e_ew))
            ** (head.e_ew / head.e_ns)
            + abs(direction.z / c) ** (2.0 / head.e_ns)
        )
        return direction * (value ** (-head.e_ns / 2.0)) * scale

    def build_facial_hair(self):
        style = self.spec["facial_hair"]["style"]
        if style == "none":
            return
        head = self.head
        a, b, c = head.radii
        center = head.center
        color = self.spec["facial_hair"]["color"]
        bm = bmesh.new()

        def jaw_box(top):
            def build(box_bm):
                add_box(box_bm, (-_BIG, -_BIG, center.z - _BIG),
                        (_BIG, center.y + 0.30 * b, center.z + top * c))
            return build

        if style == "stubble":
            color = _mix(self.spec["head"]["skin_tone"], color, 0.45)
            mesh = self.boolean(lambda m: head.shell(m, scale=(1.015, 1.015, 1.015)),
                                [("INTERSECT", jaw_box(-0.28))])
            self.merge_mesh(bm, mesh)
        elif style == "full_beard":
            mesh = self.boolean(
                lambda m: head.shell(m, scale=(1.07, 1.10, 1.10), offset=(0.0, 0.0, -0.06 * c)),
                [("INTERSECT", jaw_box(-0.30))],
            )
            self.merge_mesh(bm, mesh)
        elif style == "goatee":
            point, _ = head.front(0.0, -0.74 * c)
            add_superellipsoid(bm, (0.075, 0.04, 0.07), point, segments=20, rings=10)
        if style in ("mustache", "full_beard"):
            for side in (-1, 1):
                points = [head.front(side * x, z * c, lift=0.008)[0] for x, z in
                          ((0.012, -0.335), (0.07, -0.33), (0.13, -0.45))]
                add_tube(bm, points, [0.02, 0.018, 0.006], segments=10, round_caps=True,
                         smooth=4)
        mat = self.material("FacialHair", color, "matte")
        self.emit("facial_hair", bm, [mat], self.parts["head"], in_head=True, sharp_deg=55)

    def build_glasses(self):
        style = self.spec["glasses"]["style"]
        if style == "none":
            return
        head = self.head
        center = head.center
        ring_r = self.eye_r * 1.6
        squareness = 0.5 if style == "square" else 1.0
        flatten = 0.85 if style == "square" else 1.0
        eye_point, _ = head.front(self.eye_x, self.eye_z)
        y = eye_point.y - 0.03
        z = eye_point.z
        bm = bmesh.new()
        for side in (-1, 1):
            cx = center.x + side * self.eye_x
            loop = []
            for i in range(32):
                t = 2.0 * math.pi * i / 32
                loop.append(Vector((
                    cx + ring_r * math.copysign(abs(math.cos(t)) ** squareness, math.cos(t)),
                    y,
                    z + ring_r * flatten
                    * math.copysign(abs(math.sin(t)) ** squareness, math.sin(t)),
                )))
            add_tube(bm, loop, 0.009, segments=8, closed=True, mat=0)
            if style == "sunglasses":
                add_superellipsoid(bm, (ring_r, ring_r * flatten, 0.004), (cx, y, z),
                                   rot=Quaternion((1.0, 0.0, 0.0), math.pi / 2.0),
                                   segments=28, rings=8, mat=1)
            ear_x = side * (head.side_x(self.eye_z) + 0.012)
            add_tube(bm, [(cx + side * ring_r, y, z), (ear_x, y + 0.03, z), (ear_x, center.y, z)],
                     0.007, segments=8, round_caps=True, mat=0, smooth=4)
        inner = self.eye_x - ring_r
        add_tube(bm, [(-inner, y, z + 0.2 * ring_r), (0.0, y - 0.004, z + 0.32 * ring_r),
                      (inner, y, z + 0.2 * ring_r)], 0.008, segments=8, mat=0, smooth=4)
        mat_frame = self.material("Glasses", self.spec["glasses"]["color"], "gloss")
        mat_lens = self.material("Lens", (0.01, 0.01, 0.012), "gloss")
        self.emit("glasses", bm, [mat_frame, mat_lens], self.parts["head"], in_head=True)

    def build_headwear(self):
        style = self.spec["headwear"]["style"]
        if style == "none":
            return
        head = self.head
        a, b, c = head.radii
        center = head.center
        top = center.z + c
        bm = bmesh.new()

        def slab(lo, hi):
            def build(box_bm):
                add_box(box_bm, (-_BIG, -_BIG, center.z + lo * c), (_BIG, _BIG, center.z + hi * c))
            return build

        if style == "cap":
            crown = self.boolean(lambda m: head.shell(m, scale=(1.14, 1.14, 1.14)),
                                 [("INTERSECT", slab(0.30, _BIG))])
            self.merge_mesh(bm, crown, mat=0)
            add_superellipsoid(bm, (0.8 * a, 0.75 * b, 0.02),
                               center + Vector((0.0, -1.0 * b, 0.32 * c)),
                               segments=32, rings=8, mat=0)
            add_superellipsoid(bm, (0.03, 0.03, 0.02), (0.0, 0.0, top * 1.0 + 0.14 * c),
                               segments=12, rings=6, mat=1)
        elif style == "beanie":
            crown = self.boolean(lambda m: head.shell(m, scale=(1.14, 1.14, 1.16)),
                                 [("INTERSECT", slab(0.20, _BIG))])
            self.merge_mesh(bm, crown, mat=0)
            cuff = self.boolean(lambda m: head.shell(m, scale=(1.19, 1.19, 1.19)),
                                [("INTERSECT", slab(0.20, 0.44))])
            self.merge_mesh(bm, cuff, mat=1)
            add_superellipsoid(bm, (0.07, 0.07, 0.07), (0.0, 0.0, top + 0.19 * c),
                               segments=16, rings=8, mat=1)
        elif style == "top_hat":
            add_tube(bm, [(0, 0, top - 0.05), (0, 0, top - 0.028)], 0.30, segments=48, mat=0)
            add_tube(bm, [(0, 0, top - 0.04), (0, 0, top + 0.24)], [0.19, 0.20],
                     segments=48, mat=0)
            add_tube(bm, [(0, 0, top - 0.028), (0, 0, top + 0.03)], 0.198, segments=48, mat=1)
        elif style == "party_hat":
            add_cone(bm, (0, 0, top - 0.05), (0, 0, top + 0.30), 0.14, segments=32, mat=0)
            add_superellipsoid(bm, (0.03, 0.03, 0.03), (0, 0, top + 0.30),
                               segments=12, rings=6, mat=1)
        mat_main = self.material("Hat", self.spec["headwear"]["color"])
        mat_second = self.material("HatSecondary", self.spec["headwear"]["secondary_color"])
        self.emit("headwear", bm, [mat_main, mat_second], self.parts["head"],
                  in_head=True, sharp_deg=50)

    def build_base(self):
        base = self.spec["base"]
        if not base["enabled"]:
            return
        h = self.base_h
        bm = bmesh.new()
        if base["shape"] == "square":
            radius = 0.36 * math.sqrt(2.0)
            turn = Matrix.Rotation(math.radians(45.0), 4, "Z")
            add_tube(bm, [(0, 0, 0), (0, 0, h)], radius, segments=4, matrix=turn)
        else:
            radius = 0.36
            add_tube(bm, [(0, 0, 0), (0, 0, 0.006), (0, 0, h - 0.006), (0, 0, h)],
                     [radius - 0.006, radius, radius, radius - 0.006], segments=72)
        mat = self.material("Base", base["color"])
        base_obj = self.emit("base", bm, [mat], self.root, sharp_deg=35)
        if base["label"]:
            self.build_label(base_obj, base)

    def build_label(self, base_obj, base):
        curve = bpy.data.curves.new("MCP_FigLabel", "FONT")
        curve.body = base["label"]
        curve.align_x = "CENTER"
        curve.align_y = "CENTER"
        curve.size = 0.085
        curve.extrude = 0.004
        text_obj = bpy.data.objects.new("MCP_FigLabel", curve)
        self.collection.objects.link(text_obj)
        bpy.context.view_layer.update()
        depsgraph = bpy.context.evaluated_depsgraph_get()
        mesh = bpy.data.meshes.new_from_object(text_obj.evaluated_get(depsgraph))
        _remove_object(text_obj)
        width = max((v.co.x for v in mesh.vertices), default=0.0) - min(
            (v.co.x for v in mesh.vertices), default=0.0)
        fit = min(1.0, 0.42 / width) if width > 0 else 1.0
        mesh.transform(Matrix.Translation((0.0, -0.255, self.base_h + 0.002))
                       @ Matrix.Diagonal((fit, fit, 1.0, 1.0)))
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bpy.data.meshes.remove(mesh)
        for face in bm.faces:
            face.smooth = False
        mat = self.material("Label", base["label_color"])
        self.emit("label", bm, [mat], base_obj)


# --------------------------------------------------------------------------
# commands
# --------------------------------------------------------------------------

def _clear_existing(name):
    """Remove the generated parts of figurine `name`, keeping user
    attachments. Returns (kept root transform or None, attachments)."""
    existing = bpy.data.objects.get(name)
    if existing is None:
        return None, []
    if SPEC_KEY not in existing.keys():
        raise ValueError(
            f"an object named '{name}' already exists and is not a figurine; "
            "pick another spec.name"
        )
    attachments = []
    doomed = []

    def visit(obj):
        for child in list(obj.children):
            if ROLE_KEY in child.keys():
                visit(child)
                doomed.append(child)
            else:
                attachments.append(
                    (child, obj.get(ROLE_KEY, "root"), child.matrix_parent_inverse.copy())
                )

    visit(existing)
    for child, _, _ in attachments:
        child.parent = None
    transform = (existing.location.copy(), existing.rotation_euler.copy())
    for obj in doomed:
        _remove_object(obj)
    _remove_object(existing)
    return transform, attachments


def figurine_build(params):
    spec = params["spec"]
    height = float(params.get("height", 1.0))
    transform, attachments = _clear_existing(spec["name"])

    builder = _Builder(spec)
    root = builder.build()
    root[SPEC_KEY] = json.dumps(params.get("source_spec") or spec)
    root.scale = (height, height, height)
    if transform is not None:
        root.location, root.rotation_euler = transform
    for obj, parent_role, parent_inverse in attachments:
        obj.parent = builder.parts.get(parent_role, root)
        obj.matrix_parent_inverse = parent_inverse
    bpy.context.view_layer.update()

    meshes = [o for o in builder.parts.values() if o.type == "MESH"]
    lo, hi, _ = _world_bounds(meshes)
    return {
        "figurine": root.name,
        "collection": builder.collection.name,
        "facing": "-Y",
        "parts": {role: obj.name for role, obj in builder.parts.items()
                  if not role.startswith("anchor_") and role != "root"},
        "anchors": {key: obj.name for key, obj in builder.anchors.items()},
        "kept_attachments": [obj.name for obj, _, _ in attachments],
        "dimensions": _vec(hi - lo),
        "world_bounds": {"min": _vec(lo), "max": _vec(hi)},
        "poly_count": sum(len(o.data.polygons) for o in meshes),
    }


def figurine_get_spec(params):
    root = _get_root(params.get("name") or "Fig")
    return {"name": root.name, "spec": json.loads(root[SPEC_KEY])}


def figurine_render_views(params):
    root = _get_root(params.get("name") or "Fig")
    views = params.get("views") or ["front"]
    max_size = max(64, min(2048, int(params.get("max_size", 768))))
    ortho = bool(params.get("ortho", True))
    shading = params.get("shading", "solid")

    everything = _visible_meshes(_descendants(root))
    head = _part(root, "head")
    face_set = _visible_meshes([head] + _descendants(head)) if head else everything

    scene = bpy.context.scene
    saved = vision._save_state(scene)
    display = scene.display.shading
    saved_display = (display.light, display.color_type)
    view_settings = scene.view_settings
    saved_view = (view_settings.view_transform, view_settings.look)
    temp_world = None
    saved_world_color = None
    cam_data = bpy.data.cameras.new(_TEMP_CAMERA)
    cam_obj = bpy.data.objects.new(_TEMP_CAMERA, cam_data)
    shots = []
    path = os.path.join(tempfile.gettempdir(), "blender_mcp_figurine.jpg")
    try:
        scene.collection.objects.link(cam_obj)
        scene.camera = cam_obj
        render = scene.render
        render.resolution_x = render.resolution_y = max_size
        render.resolution_percentage = 100
        render.film_transparent = False
        render.image_settings.file_format = "JPEG"
        render.image_settings.color_mode = "RGB"
        render.image_settings.quality = 88
        vision._apply_shading(scene, "solid" if shading == "solid" else "rendered")
        # likeness is judged on color: bypass the filmic/AgX tone curve
        view_settings.view_transform = "Standard"
        view_settings.look = "None"
        if shading == "solid":
            display.light = "STUDIO"
            display.color_type = "MATERIAL"
        if scene.world is None:
            temp_world = bpy.data.worlds.new("MCP_FigurineWorld")
            scene.world = temp_world
        if shading == "solid" or not scene.world.use_nodes:
            saved_world_color = tuple(scene.world.color)
            scene.world.color = (0.62, 0.64, 0.67)

        for view in views:
            if view not in _VIEW_DIRECTIONS:
                raise ValueError(f"unknown view '{view}' (use {list(_VIEW_DIRECTIONS)})")
            lo, hi, points = _world_bounds(face_set if view == "face" else everything)
            center = (lo + hi) / 2.0
            radius = max((p - center).length for p in points)
            direction = Vector(_VIEW_DIRECTIONS[view]).normalized()
            rotation = (-direction).to_track_quat("-Z", "Y")
            cam_obj.rotation_euler = rotation.to_euler()
            if ortho:
                right = rotation @ Vector((1.0, 0.0, 0.0))
                up = rotation @ Vector((0.0, 1.0, 0.0))
                span = max(
                    max(p.dot(axis) for p in points) - min(p.dot(axis) for p in points)
                    for axis in (right, up)
                )
                cam_data.type = "ORTHO"
                cam_data.ortho_scale = span * 1.12
                distance = radius * 3.0 + 1.0
            else:
                cam_data.type = "PERSP"
                cam_data.lens = 85.0
                distance = 1.08 * radius / math.sin(cam_data.angle / 2.0)
            cam_data.clip_start = max(0.001, distance - radius * 2.0) * 0.5
            cam_data.clip_end = distance + radius * 4.0
            cam_obj.location = center + direction * distance
            bpy.context.view_layer.update()
            render.filepath = path
            bpy.ops.render.render(write_still=True)
            with open(path, "rb") as fh:
                shots.append({
                    "view": view,
                    "image_base64": base64.b64encode(fh.read()).decode("ascii"),
                })
    finally:
        vision._restore_state(scene, saved)
        display.light, display.color_type = saved_display
        view_settings.view_transform, view_settings.look = saved_view
        if saved_world_color is not None and scene.world is not None:
            scene.world.color = saved_world_color
        if temp_world is not None:
            scene.world = None
            bpy.data.worlds.remove(temp_world)
        bpy.data.objects.remove(cam_obj, do_unlink=True)
        bpy.data.cameras.remove(cam_data)

    return {
        "shots": shots,
        "format": "jpeg",
        "ortho": ortho,
        "shading": shading,
        "spec": json.loads(root[SPEC_KEY]),
    }


def figurine_attach(params):
    root = _get_root(params["name"])
    obj = _get_object(params["object_name"])
    if obj == root or ROLE_KEY in obj.keys():
        raise ValueError(f"'{obj.name}' is a generated figurine part; attach a separate object")
    anchor = _part(root, f"anchor_{params.get('anchor', 'hand_r')}")
    if anchor is None:
        raise KeyError(f"anchor '{params.get('anchor')}' not found on figurine '{root.name}'")

    bpy.context.view_layer.update()
    figure_scale = root.matrix_world.to_scale().x
    location, rotation, scale = obj.matrix_world.decompose()
    fit_size = float(params.get("fit_size", 0.0))
    if fit_size > 0.0:
        corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
        largest = max(max(c[i] for c in corners) - min(c[i] for c in corners) for i in range(3))
        if largest <= 0.0:
            raise ValueError(f"'{obj.name}' has no size to fit")
        scale = scale * (fit_size * figure_scale / largest)

    obj.parent = anchor
    obj.matrix_parent_inverse = Matrix.Identity(4)
    target = anchor.matrix_world.translation + Vector(params.get("offset") or (0, 0, 0)) * figure_scale
    obj.matrix_world = Matrix.LocRotScale(target, rotation, scale)
    bpy.context.view_layer.update()

    if obj.type == "MESH" or obj.bound_box:
        corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
        lo = Vector([min(c[i] for c in corners) for i in range(3)])
        hi = Vector([max(c[i] for c in corners) for i in range(3)])
        pivot = (lo + hi) / 2.0
        if params.get("align") == "bottom":
            pivot.z = lo.z
        obj.matrix_world = Matrix.Translation(target - pivot) @ obj.matrix_world
        bpy.context.view_layer.update()

    lo, hi, _ = _world_bounds([obj]) if obj.type == "MESH" else (target, target, None)
    return {
        "attached": obj.name,
        "anchor": anchor.name,
        "location": _vec(obj.matrix_world.translation),
        "world_dimensions": _vec(hi - lo),
    }


def figurine_studio(params):
    root = _get_root(params.get("name") or "Fig")
    lo, hi, points = _world_bounds(_visible_meshes(_descendants(root)))
    center = (lo + hi) / 2.0
    size = max(hi.z - lo.z, 1e-6)
    radius = max((p - center).length for p in points)
    floor = Vector((center.x, center.y, lo.z))

    studio_name = f"{root.name}_Studio"
    collection = _collection(studio_name)
    for obj in list(collection.objects):
        _remove_object(obj)

    # seamless backdrop: floor -> quarter-circle sweep -> wall, extruded along X
    profile = [(-3.5 * size, 0.0), (2.2 * size, 0.0)]
    sweep = 0.9 * size
    for i in range(1, 13):
        angle = math.radians(90.0 * i / 12.0)
        profile.append((2.2 * size + sweep * math.sin(angle), sweep * (1.0 - math.cos(angle))))
    profile.append((2.2 * size + sweep, 4.5 * size))
    half_width = 5.0 * size
    bm = bmesh.new()
    rows = [
        (bm.verts.new(floor + Vector((-half_width, y, z))),
         bm.verts.new(floor + Vector((half_width, y, z))))
        for y, z in profile
    ]
    for (l0, r0), (l1, r1) in zip(rows, rows[1:]):
        face = bm.faces.new((l0, r0, r1, l1))
        face.smooth = True
    mesh = bpy.data.meshes.new(f"{studio_name}_Backdrop")
    bm.to_mesh(mesh)
    bm.free()
    backdrop = bpy.data.objects.new(f"{studio_name}_Backdrop", mesh)
    color = list(params.get("backdrop_color") or (0.7, 0.72, 0.76))
    material = bpy.data.materials.get(f"{studio_name}_Mat") or bpy.data.materials.new(
        f"{studio_name}_Mat")
    material.use_nodes = True
    material.diffuse_color = (*color, 1.0)
    bsdf = next((n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is not None:
        bsdf.inputs["Base Color"].default_value = (*color, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.9
    mesh.materials.append(material)
    collection.objects.link(backdrop)

    def aim(obj, target):
        obj.rotation_euler = (target - obj.location).to_track_quat("-Z", "Y").to_euler()

    lights = []
    for label, offset, watts, spread in (
        ("Key", (-1.7, -2.1, 1.9), 320.0, 1.6),
        ("Fill", (2.1, -1.6, 0.8), 90.0, 2.6),
        ("Rim", (1.1, 1.7, 2.2), 260.0, 1.2),
    ):
        data = bpy.data.lights.new(f"{studio_name}_{label}", "AREA")
        data.energy = watts * size * size
        data.size = spread * size
        light = bpy.data.objects.new(f"{studio_name}_{label}", data)
        light.location = center + Vector(offset) * size
        aim(light, center)
        collection.objects.link(light)
        lights.append(light.name)

    cam_data = bpy.data.cameras.new(f"{studio_name}_Camera")
    cam_data.lens = 85.0
    camera = bpy.data.objects.new(f"{studio_name}_Camera", cam_data)
    view = "front" if params.get("camera_view") == "front" else "three_quarter"
    direction = Vector(_VIEW_DIRECTIONS[view])
    direction.z = max(direction.z, 0.12)
    direction.normalize()
    render = bpy.context.scene.render
    aspect = (render.resolution_x * render.pixel_aspect_x) / max(
        1e-6, render.resolution_y * render.pixel_aspect_y)
    # cam_data.angle spans the longer image side; fit the shorter one too
    half_fov = math.atan(math.tan(cam_data.angle / 2.0) * min(aspect, 1.0 / aspect))
    distance = 1.12 * radius / math.sin(half_fov)
    camera.location = center + direction * distance
    aim(camera, center)
    cam_data.clip_start = max(0.001, distance * 0.05)
    cam_data.clip_end = distance * 10.0
    collection.objects.link(camera)
    previous = bpy.context.scene.camera.name if bpy.context.scene.camera else None
    bpy.context.scene.camera = camera
    bpy.context.view_layer.update()

    return {
        "collection": collection.name,
        "backdrop": backdrop.name,
        "lights": lights,
        "camera": camera.name,
        "previous_camera": previous,
        "next": "enable the 'render' category and call render_image for the hero shot",
    }
