"""Watertight bmesh primitives for the figurine builder.

Everything is generated from math (no bpy.ops), so it works identically in
the UI and in --background, and every primitive is a closed manifold shell,
which keeps booleans and the print-prep voxel union reliable.
"""

import math

import bmesh
from mathutils import Matrix, Vector


def _spow(value, exponent):
    """Signed power: keeps the sign of value (superellipse parametrization)."""
    return math.copysign(abs(value) ** exponent, value)


def _finish(bm, faces, mat):
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    for face in faces:
        face.material_index = mat
        face.smooth = True
    return faces


def add_superellipsoid(bm, radii, center=(0.0, 0.0, 0.0), e_ns=1.0, e_ew=1.0,
                       segments=32, rings=16, rot=None, mat=0):
    """Superellipsoid shell. Exponents 1.0 give an ellipsoid, < 1 a rounded
    box, 2.0 a diamond. rot is an optional Quaternion applied before the
    translation to center."""
    a, b, c = radii
    xform = Matrix.Translation(Vector(center))
    if rot is not None:
        xform = xform @ rot.to_matrix().to_4x4()
    bottom = bm.verts.new(xform @ Vector((0.0, 0.0, -c)))
    top = bm.verts.new(xform @ Vector((0.0, 0.0, c)))
    ring_list = []
    for i in range(1, rings):
        phi = -math.pi / 2.0 + math.pi * i / rings
        cp = _spow(math.cos(phi), e_ns)
        sp = _spow(math.sin(phi), e_ns)
        ring = []
        for j in range(segments):
            theta = 2.0 * math.pi * j / segments
            ring.append(bm.verts.new(xform @ Vector((
                a * cp * _spow(math.cos(theta), e_ew),
                b * cp * _spow(math.sin(theta), e_ew),
                c * sp,
            ))))
        ring_list.append(ring)
    faces = []
    for j in range(segments):
        k = (j + 1) % segments
        faces.append(bm.faces.new((bottom, ring_list[0][k], ring_list[0][j])))
        faces.append(bm.faces.new((top, ring_list[-1][j], ring_list[-1][k])))
        for lower, upper in zip(ring_list, ring_list[1:]):
            faces.append(bm.faces.new((lower[j], lower[k], upper[k], upper[j])))
    return _finish(bm, faces, mat)


def _round_caps(points, radii):
    """Extend a polyline with shrinking rings so the tube ends are domed."""
    steps = ((0.5, 0.866), (0.866, 0.5), (1.0, 0.12))
    start_dir = (points[0] - points[1]).normalized()
    end_dir = (points[-1] - points[-2]).normalized()
    head = [(points[0] + start_dir * radii[0] * t, radii[0] * s) for t, s in reversed(steps)]
    tail = [(points[-1] + end_dir * radii[-1] * t, radii[-1] * s) for t, s in steps]
    new_points = [p for p, _ in head] + list(points) + [p for p, _ in tail]
    new_radii = [r for _, r in head] + list(radii) + [r for _, r in tail]
    return new_points, new_radii


def _resample(points, radii, steps):
    """Catmull-Rom subdivision of an open polyline (and its radii) so bends
    become smooth curves instead of creased joints."""
    def spline(p0, p1, p2, p3, t):
        return 0.5 * ((2.0 * p1) + (p2 - p0) * t
                      + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t * t
                      + (3.0 * p1 - p0 - 3.0 * p2 + p3) * t * t * t)

    out_points, out_radii = [], []
    last = len(points) - 1
    for i in range(last):
        i0, i3 = max(i - 1, 0), min(i + 2, last)
        for step in range(steps):
            t = step / steps
            out_points.append(spline(points[i0], points[i], points[i + 1], points[i3], t))
            out_radii.append(spline(radii[i0], radii[i], radii[i + 1], radii[i3], t))
    out_points.append(points[last])
    out_radii.append(radii[last])
    return out_points, out_radii


def add_tube(bm, points, radii, segments=12, closed=False, round_caps=False,
             matrix=None, mat=0, smooth=0):
    """Sweep a circle along a polyline (parallel-transport frames). With a
    straight polyline and varying radii this is a lathe. radii may be one
    number. smooth=N subdivides bends (Catmull-Rom). closed=True joins the
    last ring to the first (loops/rings); otherwise the ends are capped flat,
    or domed with round_caps."""
    points = [Vector(p) for p in points]
    if isinstance(radii, (int, float)):
        radii = [float(radii)] * len(points)
    radii = list(radii)
    if smooth > 1 and not closed and len(points) > 2:
        points, radii = _resample(points, radii, smooth)
    if round_caps and not closed:
        points, radii = _round_caps(points, radii)
    count = len(points)

    tangents = []
    for i in range(count):
        if closed:
            tangent = points[(i + 1) % count] - points[i - 1]
        else:
            tangent = points[min(i + 1, count - 1)] - points[max(i - 1, 0)]
        tangents.append(tangent.normalized())

    axis = min((Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))),
               key=lambda v: abs(v.dot(tangents[0])))
    normal = tangents[0].cross(axis).normalized()
    ring_list = []
    for i in range(count):
        if i > 0:
            normal = tangents[i - 1].rotation_difference(tangents[i]) @ normal
            normal = (normal - tangents[i] * normal.dot(tangents[i])).normalized()
        binormal = tangents[i].cross(normal)
        ring = []
        for j in range(segments):
            angle = 2.0 * math.pi * j / segments
            co = points[i] + (normal * math.cos(angle) + binormal * math.sin(angle)) * radii[i]
            ring.append(bm.verts.new(matrix @ co if matrix is not None else co))
        ring_list.append(ring)

    faces = []
    pairs = list(zip(ring_list, ring_list[1:]))
    if closed:
        pairs.append((ring_list[-1], ring_list[0]))
    for lower, upper in pairs:
        for j in range(segments):
            k = (j + 1) % segments
            faces.append(bm.faces.new((lower[j], lower[k], upper[k], upper[j])))
    if not closed:
        for ring, point in ((ring_list[0], points[0]), (ring_list[-1], points[-1])):
            hub = bm.verts.new(matrix @ point if matrix is not None else point)
            for j in range(segments):
                faces.append(bm.faces.new((hub, ring[j], ring[(j + 1) % segments])))
    return _finish(bm, faces, mat)


def add_cone(bm, base_center, tip, radius, segments=12, mat=0):
    base_center = Vector(base_center)
    tip = Vector(tip)
    direction = (tip - base_center).normalized()
    axis = min((Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))),
               key=lambda v: abs(v.dot(direction)))
    normal = direction.cross(axis).normalized()
    binormal = direction.cross(normal)
    ring = [
        bm.verts.new(base_center + (normal * math.cos(2.0 * math.pi * j / segments)
                                    + binormal * math.sin(2.0 * math.pi * j / segments)) * radius)
        for j in range(segments)
    ]
    apex = bm.verts.new(tip)
    hub = bm.verts.new(base_center)
    faces = []
    for j in range(segments):
        k = (j + 1) % segments
        faces.append(bm.faces.new((ring[j], ring[k], apex)))
        faces.append(bm.faces.new((hub, ring[k], ring[j])))
    return _finish(bm, faces, mat)


def add_box(bm, lo, hi, mat=0):
    (x0, y0, z0), (x1, y1, z1) = lo, hi
    v = [bm.verts.new(co) for co in (
        (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
        (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1),
    )]
    quads = ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7))
    faces = [bm.faces.new([v[i] for i in quad]) for quad in quads]
    faces = _finish(bm, faces, mat)
    for face in faces:
        face.smooth = False
    return faces


class Superellipsoid:
    """Analytic description of the head so face parts can sit on its surface."""

    def __init__(self, center, radii, e_ns, e_ew):
        self.center = Vector(center)
        self.radii = radii
        self.e_ns = e_ns
        self.e_ew = e_ew

    def front_y(self, x, z):
        """y (relative to center, negative = front) of the surface at x, z."""
        a, b, c = self.radii
        u = 1.0 - abs(z / c) ** (2.0 / self.e_ns)
        if u <= 0.0:
            return 0.0
        s = u ** (self.e_ns / self.e_ew) - abs(x / a) ** (2.0 / self.e_ew)
        if s <= 0.0:
            return 0.0
        return -b * s ** (self.e_ew / 2.0)

    def front(self, x, z, lift=0.0):
        """(world point, outward normal) on the front surface at head-relative
        x, z; lift moves the point along the normal."""
        h = 1e-3

        def point(px, pz):
            return Vector((px, self.front_y(px, pz), pz))

        normal = (point(x, z + h) - point(x, z - h)).cross(point(x + h, z) - point(x - h, z))
        if normal.length < 1e-12:
            normal = Vector((0.0, -1.0, 0.0))
        normal.normalize()
        if normal.y > 0:
            normal.negate()
        return self.center + point(x, z) + normal * lift, normal

    def side_x(self, z):
        """Half-width of the head at head-relative height z (at y = 0)."""
        a, _, c = self.radii
        u = 1.0 - abs(z / c) ** (2.0 / self.e_ns)
        return a * u ** (self.e_ns / 2.0) if u > 0.0 else 0.0

    def shell(self, bm, scale=(1.0, 1.0, 1.0), offset=(0.0, 0.0, 0.0), mat=0,
              segments=48, rings=24, e_ns=None, e_ew=None):
        """A scaled copy of the head surface (hair caps, beards, hats)."""
        radii = tuple(r * s for r, s in zip(self.radii, scale))
        return add_superellipsoid(
            bm, radii, self.center + Vector(offset),
            e_ns=self.e_ns if e_ns is None else e_ns,
            e_ew=self.e_ew if e_ew is None else e_ew,
            segments=segments, rings=rings, mat=mat,
        )
