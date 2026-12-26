"""Procedural mesh primitives (pure Panda3D, no external assets)."""
import math
from panda3d.core import GeomVertexFormat, GeomVertexData, GeomVertexWriter, Geom, GeomTriangles, GeomNode, NodePath, Vec3

from ..boot import tick


def _new_vdata(name, n):
    vdata = GeomVertexData(name, GeomVertexFormat.getV3n3c4t2(), Geom.UHStatic)
    vdata.setNumRows(n)
    return vdata


def _finish(name, vdata, tris):
    tick()
    geom = Geom(vdata)
    geom.addPrimitive(tris)
    node = GeomNode(name)
    node.addGeom(geom)
    return NodePath(node)


def loft(sections, segs=20, color=(1, 1, 1, 1), name="loft", power=2.0, close=True):
    """Build a smooth closed surface from elliptical cross-sections stacked along z.

    sections: list of (z, rx, ry[, cx, cy]).  power: superellipse exponent (2 = ellipse).
    """
    rings = []
    for s in sections:
        z, rx, ry = s[0], s[1], s[2]
        cx = s[3] if len(s) > 3 else 0.0
        cy = s[4] if len(s) > 4 else 0.0
        ring = []
        for j in range(segs):
            a = 2 * math.pi * j / segs
            ca, sa = math.cos(a), math.sin(a)
            e = 2.0 / power
            x = cx + rx * math.copysign(abs(ca) ** e, ca)
            y = cy + ry * math.copysign(abs(sa) ** e, sa)
            ring.append(Vec3(x, y, z))
        rings.append(ring)
    nr = len(rings)
    centers = [Vec3(sum(p.x for p in r) / segs, sum(p.y for p in r) / segs, r[0].z) for r in rings]

    def P(i, j):
        i = max(0, min(nr - 1, i))
        return rings[i][j % segs]

    total = nr * segs + (2 if close else 0)
    vdata = _new_vdata(name, total)
    vw = GeomVertexWriter(vdata, "vertex")
    nw = GeomVertexWriter(vdata, "normal")
    cw = GeomVertexWriter(vdata, "color")
    tw = GeomVertexWriter(vdata, "texcoord")
    up = 1.0 if sections[-1][0] > sections[0][0] else -1.0
    for i in range(nr):
        for j in range(segs):
            p = rings[i][j]
            tu = P(i, j + 1) - P(i, j - 1)
            tv = P(i + 1, j) - P(i - 1, j)
            n = tu.cross(tv)
            if n.lengthSquared() < 1e-12:
                n = p - centers[i]
            out = p - centers[i]
            if out.lengthSquared() > 1e-12 and n.dot(out) < 0:
                n = -n
            if n.lengthSquared() < 1e-12:
                n = Vec3(0, 0, up if i == nr - 1 else -up)
            n.normalize()
            vw.addData3(p)
            nw.addData3(n)
            cw.addData4(*color)
            tw.addData2(j / segs, i / max(1, nr - 1))
    tris = GeomTriangles(Geom.UHStatic)
    for i in range(nr - 1):
        for j in range(segs):
            a = i * segs + j
            b = i * segs + (j + 1) % segs
            c = (i + 1) * segs + j
            d = (i + 1) * segs + (j + 1) % segs
            if up > 0:
                tris.addVertices(a, b, d)
                tris.addVertices(a, d, c)
            else:
                tris.addVertices(a, d, b)
                tris.addVertices(a, c, d)
    if close:
        bi = nr * segs
        ti = bi + 1
        vw.addData3(centers[0]); nw.addData3(Vec3(0, 0, -up)); cw.addData4(*color); tw.addData2(0.5, 0)
        vw.addData3(centers[-1]); nw.addData3(Vec3(0, 0, up)); cw.addData4(*color); tw.addData2(0.5, 1)
        for j in range(segs):
            a = j
            b = (j + 1) % segs
            c = (nr - 1) * segs + j
            d = (nr - 1) * segs + (j + 1) % segs
            if up > 0:
                tris.addVertices(bi, b, a)
                tris.addVertices(ti, c, d)
            else:
                tris.addVertices(bi, a, b)
                tris.addVertices(ti, d, c)
    return _finish(name, vdata, tris)


def ellipsoid(rx, ry, rz, segs=20, rings=12, color=(1, 1, 1, 1), name="ellipsoid", zmin=-1.0, zmax=1.0, power=2.0):
    secs = []
    a0 = math.asin(max(-1, min(1, zmin)))
    a1 = math.asin(max(-1, min(1, zmax)))
    for i in range(rings + 1):
        a = a0 + (a1 - a0) * i / rings
        c = max(math.cos(a), 0.02)
        secs.append((rz * math.sin(a), rx * c, ry * c))
    return loft(secs, segs, color, name, power=power)


def capsule(length, r0, r1, segs=16, color=(1, 1, 1, 1), name="capsule", mid=None, cy_bulge=0.0):
    """Tapered limb from z=0 down to z=-length with rounded ends.
    mid: optional (frac, radius) bulge (e.g. calf/biceps)."""
    secs = []
    cap = 4
    for i in range(cap + 1):
        a = math.pi / 2 * (1 - i / cap)
        secs.append((r0 * 0.6 * math.sin(a), r0 * max(math.cos(a), 0.05), r0 * max(math.cos(a), 0.05)))
    steps = 6
    for i in range(1, steps):
        f = i / steps
        r = r0 + (r1 - r0) * f
        b = 0.0
        if mid:
            mf, mr = mid
            w = math.exp(-((f - mf) / 0.22) ** 2)
            r = r + (mr - r) * w
            b = cy_bulge * w
        secs.append((-length * f, r, r, 0.0, b))
    for i in range(cap + 1):
        a = math.pi / 2 * i / cap
        secs.append((-length - r1 * 0.6 * math.sin(a), r1 * max(math.cos(a), 0.05), r1 * max(math.cos(a), 0.05)))
    return loft(secs, segs, color, name)


def box(sx, sy, sz, color=(1, 1, 1, 1), name="box"):
    """Axis-aligned box centred at origin with flat normals."""
    hx, hy, hz = sx / 2, sy / 2, sz / 2
    faces = [
        (Vec3(1, 0, 0), [(hx, -hy, -hz), (hx, hy, -hz), (hx, hy, hz), (hx, -hy, hz)]),
        (Vec3(-1, 0, 0), [(-hx, hy, -hz), (-hx, -hy, -hz), (-hx, -hy, hz), (-hx, hy, hz)]),
        (Vec3(0, 1, 0), [(hx, hy, -hz), (-hx, hy, -hz), (-hx, hy, hz), (hx, hy, hz)]),
        (Vec3(0, -1, 0), [(-hx, -hy, -hz), (hx, -hy, -hz), (hx, -hy, hz), (-hx, -hy, hz)]),
        (Vec3(0, 0, 1), [(-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)]),
        (Vec3(0, 0, -1), [(-hx, hy, -hz), (hx, hy, -hz), (hx, -hy, -hz), (-hx, -hy, -hz)]),
    ]
    vdata = _new_vdata(name, 24)
    vw = GeomVertexWriter(vdata, "vertex")
    nw = GeomVertexWriter(vdata, "normal")
    cw = GeomVertexWriter(vdata, "color")
    tw = GeomVertexWriter(vdata, "texcoord")
    tris = GeomTriangles(Geom.UHStatic)
    uv = [(0, 0), (1, 0), (1, 1), (0, 1)]
    for k, (n, vs) in enumerate(faces):
        for i, v in enumerate(vs):
            vw.addData3(*v); nw.addData3(n); cw.addData4(*color); tw.addData2(*uv[i])
        b = k * 4
        tris.addVertices(b, b + 1, b + 2)
        tris.addVertices(b, b + 2, b + 3)
    return _finish(name, vdata, tris)


def quad(w, h, color=(1, 1, 1, 1), name="quad", uv=(1, 1)):
    """Flat rectangle in the XY plane (normal +Z), centred at origin."""
    vdata = _new_vdata(name, 4)
    vw = GeomVertexWriter(vdata, "vertex")
    nw = GeomVertexWriter(vdata, "normal")
    cw = GeomVertexWriter(vdata, "color")
    tw = GeomVertexWriter(vdata, "texcoord")
    pts = [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]
    tc = [(0, 0), (uv[0], 0), (uv[0], uv[1]), (0, uv[1])]
    for (x, y), t in zip(pts, tc):
        vw.addData3(x, y, 0); nw.addData3(0, 0, 1); cw.addData4(*color); tw.addData2(*t)
    tris = GeomTriangles(Geom.UHStatic)
    tris.addVertices(0, 1, 2)
    tris.addVertices(0, 2, 3)
    return _finish(name, vdata, tris)


def sprite(w, h, color=(1, 1, 1, 1), name="sprite"):
    """Upright rectangle in the XZ plane facing -Y: use this (not quad) for billboards."""
    np = quad(w, h, color, name)
    np.setP(90)
    np.flattenLight()
    return np


def tube_path(points, radius, segs=8, color=(1, 1, 1, 1), name="tube", closed=False):
    """Tube following a polyline."""
    n = len(points)
    vdata = _new_vdata(name, n * segs)
    vw = GeomVertexWriter(vdata, "vertex")
    nw = GeomVertexWriter(vdata, "normal")
    cw = GeomVertexWriter(vdata, "color")
    tw = GeomVertexWriter(vdata, "texcoord")
    for i, p in enumerate(points):
        if closed:
            t = points[(i + 1) % n] - points[(i - 1) % n]
        else:
            t = points[min(i + 1, n - 1)] - points[max(i - 1, 0)]
        t.normalize()
        ref = Vec3(0, 0, 1) if abs(t.z) < 0.9 else Vec3(1, 0, 0)
        u = t.cross(ref); u.normalize()
        v = t.cross(u); v.normalize()
        for j in range(segs):
            a = 2 * math.pi * j / segs
            d = u * math.cos(a) + v * math.sin(a)
            vw.addData3(p + d * radius); nw.addData3(d); cw.addData4(*color); tw.addData2(j / segs, i / n)
    tris = GeomTriangles(Geom.UHStatic)
    last = n if closed else n - 1
    for i in range(last):
        i2 = (i + 1) % n
        for j in range(segs):
            a = i * segs + j
            b = i * segs + (j + 1) % segs
            c = i2 * segs + j
            d = i2 * segs + (j + 1) % segs
            tris.addVertices(a, b, d)
            tris.addVertices(a, d, c)
    return _finish(name, vdata, tris)


def cylinder(r, h, segs=16, color=(1, 1, 1, 1), name="cyl"):
    """Vertical cylinder from z=0 to z=h, capped."""
    return loft([(0, r * 0.999, r * 0.999), (0.0001, r, r), (h - 0.0001, r, r), (h, r * 0.999, r * 0.999)],
                segs, color, name)


class MeshBuilder:
    """Collects many vertex-coloured surfaces into ONE Geom (one draw call per material)."""

    def __init__(self, name):
        self.name = name
        self.v = []          # (position, normal, rgba, uv)
        self.t = []          # vertex index triples

    def grid(self, rows, cols, centres=None, wrap_u=True, wrap_v=False, uv=None):
        """Smooth surface through rows[i][j].  cols[i][j]: rgba.  centres[i]: point the surface looks
        away from (None keeps its natural side).  Repeating a row or column gives a sharp colour edge."""
        nr, nc, base = len(rows), len(rows[0]), len(self.v)
        eps = 1e-14

        def around(i, j, di, dj):
            """Tangent through (i, j) along one grid direction, stepping over repeated points."""
            ends = []
            for sgn in (1, -1):
                p, a, b = rows[i][j], i, j
                for _ in range(3):
                    a2, b2 = a + sgn * di, b + sgn * dj
                    if not wrap_v and not 0 <= a2 < nr or not wrap_u and not 0 <= b2 < nc:
                        break
                    a, b = a2 % nr, b2 % nc
                    if (rows[a][b] - rows[i][j]).lengthSquared() > eps:
                        p = rows[a][b]
                        break
                ends.append(p)
            return ends[0] - ends[1]

        nrm = [[around(i, j, 0, 1).cross(around(i, j, 1, 0)) for j in range(nc)] for i in range(nr)]
        votes = 0
        for i, row in enumerate(nrm):
            for j, n in enumerate(row):
                n.normalize()
                if centres is not None:
                    votes += 1 if n.dot(rows[i][j] - centres[i]) >= 0 else -1
        for i in range(nr):
            for j in range(nc):
                n = nrm[i][j]
                if n.lengthSquared() < 0.5:                 # closed pole: mean of the ring next to it
                    n = sum(nrm[i + 1 if i == 0 else i - 1], Vec3(0, 0, 0))
                    n.normalize()
                self.v.append((rows[i][j], n if votes >= 0 else -n, cols[i][j], uv[i][j] if uv else (0.5, 0.5)))
        for i in range(nr if wrap_v else nr - 1):
            for j in range(nc if wrap_u else nc - 1):
                i2, j2 = (i + 1) % nr, (j + 1) % nc
                a, b, c, d = (base + i * nc + j, base + i * nc + j2, base + i2 * nc + j2, base + i2 * nc + j)
                self.tri(a, b, c)
                self.tri(a, c, d)

    def tri(self, a, b, c):
        """Add a triangle wound to match its vertex normals; degenerate ones are dropped."""
        pa, pb, pc = self.v[a][0], self.v[b][0], self.v[c][0]
        n = (pb - pa).cross(pc - pa)
        if n.lengthSquared() < 1e-20:
            return
        same = n.dot(self.v[a][1] + self.v[b][1] + self.v[c][1]) >= 0
        self.t.append((a, b, c) if same else (a, c, b))

    def lathe(self, profile, shape):
        """Body along z.  profile: (z, radius, rgba); a colour change makes a sharp edge.
        shape: outline of the cross-section as unit (x, y) pairs."""
        rows, cols, last = [], [], None
        for z, r, c in profile:
            ring = [Vec3(x * r, y * r, z) for x, y in shape]
            if last is not None and c != last:
                rows.append(ring)
                cols.append([last] * len(shape))
            rows.append(ring)
            cols.append([c] * len(shape))
            last = c
        self.grid(rows, cols, [Vec3(0, 0, r[0].z) for r in rows])

    def fan(self, centre, ring, normal, colour, uv=None):
        """Flat polygon around a centre point; uv(point) -> texture coordinate."""
        uv = uv or (lambda p: (0.5, 0.5))
        base = len(self.v)
        for p in [centre] + list(ring):
            self.v.append((p, normal, colour, uv(p)))
        for i in range(len(ring)):
            self.tri(base, base + 1 + i, base + 1 + (i + 1) % len(ring))

    def build(self):
        vdata = _new_vdata(self.name, len(self.v))
        vw = GeomVertexWriter(vdata, "vertex"); nw = GeomVertexWriter(vdata, "normal")
        cw = GeomVertexWriter(vdata, "color"); tw = GeomVertexWriter(vdata, "texcoord")
        for p, n, c, uv in self.v:
            vw.addData3(p); nw.addData3(n); cw.addData4(*c); tw.addData2(*uv)
        tris = GeomTriangles(Geom.UHStatic)
        for t in self.t:
            tris.addVertices(*t)
        return _finish(self.name, vdata, tris)
