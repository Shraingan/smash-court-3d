"""Procedural mesh helpers (pure Panda3D, no external assets)."""
import math
from panda3d.core import (GeomVertexFormat, GeomVertexData, GeomVertexWriter, Geom,
                          GeomTriangles, GeomNode, NodePath, Vec3, Vec4, LineSegs,
                          TransparencyAttrib)


def _new_vdata(name, n):
    vdata = GeomVertexData(name, GeomVertexFormat.getV3n3c4t2(), Geom.UHStatic)
    vdata.setNumRows(n)
    return vdata


def _finish(name, vdata, tris):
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


# ---------------------------------------------------------------- original racket ("藏青金" pro model)
NAVY = (0.05, 0.08, 0.20, 1.0)
NAVY_DEEP = (0.025, 0.035, 0.09, 1.0)
GOLD = (0.86, 0.68, 0.30, 1.0)
GOLD_PALE = (0.95, 0.84, 0.55, 1.0)
BUMPER = (0.07, 0.07, 0.08, 1.0)


def _head_point(t, a, b, cz):
    """Rounded-square oval head contour in the XZ plane. t=0 at the top of the head (-Z end)."""
    p = 2.45
    e = 2.0 / p
    st, ct = math.sin(t), math.cos(t)
    x = a * math.copysign(abs(st) ** e, st)
    z = cz - b * math.copysign(abs(ct) ** e, ct)
    return Vec3(x, 0, z)


def _sweep_closed(points, centre, w, d, colour_fn, name, segs=14):
    """Sweep a rounded-rectangle profile (w radial x d along Y) around a closed XZ curve.
    colour_fn(i_fraction, face_angle) -> RGBA."""
    n = len(points)
    vdata = _new_vdata(name, n * segs)
    vw = GeomVertexWriter(vdata, "vertex"); nw = GeomVertexWriter(vdata, "normal")
    cw = GeomVertexWriter(vdata, "color"); tw = GeomVertexWriter(vdata, "texcoord")
    pw = 3.2  # superellipse exponent of the box-section
    for i, P in enumerate(points):
        T = points[(i + 1) % n] - points[(i - 1) % n]
        T.normalize()
        Y = Vec3(0, 1, 0)
        N = T.cross(Y)
        if N.dot(P - centre) < 0:
            N = -N
        N.normalize()
        for j in range(segs):
            ang = 2 * math.pi * j / segs
            ca, sa = math.cos(ang), math.sin(ang)
            e = 2.0 / pw
            u = math.copysign(abs(ca) ** e, ca)
            v = math.copysign(abs(sa) ** e, sa)
            pos = P + N * (u * w) + Y * (v * d)
            # superellipse normal
            nu = math.copysign(abs(ca) ** (2 - e), ca) / w
            nv = math.copysign(abs(sa) ** (2 - e), sa) / d
            nn = N * nu + Y * nv
            nn.normalize()
            vw.addData3(pos); nw.addData3(nn); cw.addData4(*colour_fn(i / n, ang)); tw.addData2(j / segs, i / n)
    tris = GeomTriangles(Geom.UHStatic)
    for i in range(n):
        i2 = (i + 1) % n
        for j in range(segs):
            a0, b0 = i * segs + j, i * segs + (j + 1) % segs
            c0, d0 = i2 * segs + j, i2 * segs + (j + 1) % segs
            tris.addVertices(a0, c0, d0); tris.addVertices(a0, d0, b0)
    return _finish(name, vdata, tris)


def _spiral_grip(s, base, seam, length=0.165, r=0.0142, turns=11):
    """Overgrip: octagon-ish handle with a raised spiral wrap seam."""
    root = NodePath("grip")
    secs = []
    for i in range(13):
        z = -0.012 * s - length * s * i / 12
        rr = r * s * (1.0 + 0.04 * math.sin(math.pi * i / 12))
        secs.append((z, rr, rr * 0.93))
    g = loft(secs, 16, base, "gripcore", power=2.6)
    g.reparentTo(root)
    g.setShaderInput("u_gloss", 10.0); g.setShaderInput("u_spec", 0.05)
    pts = []
    m = turns * 16
    for k in range(m + 1):
        f = k / m
        ang = 2 * math.pi * turns * f
        z = -0.014 * s - (length - 0.006) * s * f
        rr = r * s * 1.035
        pts.append(Vec3(rr * math.cos(ang), rr * 0.93 * math.sin(ang), z))
    sp = tube_path(pts, 0.0011 * s, 5, seam, "gripseam")
    sp.reparentTo(root)
    return root


def _wordmark(text, colour, scale):
    from panda3d.core import TextNode
    tn = TextNode("wordmark")
    tn.setText(text)
    tn.setAlign(TextNode.ACenter)
    tn.setTextColor(*colour)
    np_ = NodePath(tn)
    np_.setScale(scale)
    np_.setShaderOff(1); np_.setLightOff(1)
    np_.setTwoSided(True)
    return np_


def _chevron_stencil(cz, s, colour):
    """Original string-bed mark: two nested chevrons (double arrow pointing up the head)."""
    root = NodePath("stencil")
    tris = GeomTriangles(Geom.UHStatic)
    verts = []

    def chevron(zc, size, thick):
        pts = [(-size, zc + size * 0.55), (0.0, zc - size * 0.35), (size, zc + size * 0.55),
               (size, zc + size * 0.55 + thick), (0.0, zc - size * 0.35 + thick), (-size, zc + size * 0.55 + thick)]
        base = len(verts)
        verts.extend(pts)
        tris.addVertices(base + 0, base + 1, base + 4); tris.addVertices(base + 0, base + 4, base + 5)
        tris.addVertices(base + 1, base + 2, base + 3); tris.addVertices(base + 1, base + 3, base + 4)

    chevron(cz - 0.004 * s, 0.040 * s, 0.011 * s)
    chevron(cz + 0.024 * s, 0.040 * s, 0.011 * s)
    for side, y in (("f", 0.0009), ("b", -0.0009)):
        vdata = _new_vdata("stencil_" + side, len(verts))
        vw = GeomVertexWriter(vdata, "vertex"); nw = GeomVertexWriter(vdata, "normal")
        cw = GeomVertexWriter(vdata, "color"); tw = GeomVertexWriter(vdata, "texcoord")
        for (x, z) in verts:
            vw.addData3(x, y, z); nw.addData3(0, 1 if y > 0 else -1, 0); cw.addData4(*colour); tw.addData2(0, 0)
        g = Geom(vdata); g.addPrimitive(tris)
        node = GeomNode("stencil_" + side); node.addGeom(g)
        sn = root.attachNewNode(node)
        sn.setTwoSided(True)
    root.setShaderOff(1); root.setLightOff(1)
    return root


def make_racket(frame_color=NAVY, accent=GOLD, grip=(0.93, 0.92, 0.88, 1), scale=1.15, variant="navy"):
    """Original pro attacking racket (navy + gold), built along -Z: butt at z=0, head toward -Z.
    String plane = XZ (face normal +/-Y). Returns (root, sweet) with sweet at the head centre."""
    root = NodePath("racket")
    s = scale
    navy, gold = NAVY, GOLD
    # butt cap: navy dome with gold ring
    cap = loft([(0.006 * s, 0.010 * s, 0.0095 * s), (0.0035 * s, 0.0158 * s, 0.0150 * s),
                (-0.006 * s, 0.0156 * s, 0.0148 * s), (-0.010 * s, 0.0150 * s, 0.0142 * s)], 18, navy, "buttcap", power=2.6)
    cap.reparentTo(root); cap.setShaderInput("u_gloss", 70.0); cap.setShaderInput("u_spec", 0.55)
    ring = loft([(-0.0095 * s, 0.0153 * s, 0.0146 * s), (-0.0125 * s, 0.0152 * s, 0.0145 * s)], 18, gold,
                "buttring", power=2.6, close=False)
    ring.reparentTo(root); ring.setShaderInput("u_gloss", 90.0); ring.setShaderInput("u_spec", 0.9)
    # grip with spiral overwrap (cream with navy seam) + finishing tape
    _spiral_grip(s, grip, NAVY_DEEP).reparentTo(root)
    tape = loft([(-0.176 * s, 0.0140 * s, 0.0131 * s), (-0.186 * s, 0.0136 * s, 0.0128 * s)], 18, NAVY_DEEP,
                "griptape", power=2.4, close=False)
    tape.reparentTo(root)
    # handle-to-shaft cone: navy gloss, gold pinstripe
    cone = loft([(-0.186 * s, 0.0128 * s, 0.0122 * s), (-0.196 * s, 0.0110 * s, 0.0106 * s),
                 (-0.212 * s, 0.0068 * s, 0.0066 * s), (-0.222 * s, 0.0044 * s, 0.0044 * s)], 16, navy, "cone")
    cone.reparentTo(root); cone.setShaderInput("u_gloss", 80.0); cone.setShaderInput("u_spec", 0.6)
    pin = loft([(-0.1985 * s, 0.0105 * s, 0.0101 * s), (-0.2010 * s, 0.0099 * s, 0.0096 * s)], 16, gold, "pin",
               close=False)
    pin.reparentTo(root)
    # slim shaft with gold pinstripes and a small wordmark
    z0, z1 = -0.222 * s, -0.440 * s
    shaft = loft([(z0, 0.0040 * s, 0.0040 * s), (z0 - 0.02 * s, 0.0037 * s, 0.0037 * s),
                  (z1 + 0.02 * s, 0.0034 * s, 0.0034 * s), (z1, 0.0035 * s, 0.0035 * s)], 14, navy, "shaft")
    shaft.reparentTo(root); shaft.setShaderInput("u_gloss", 90.0); shaft.setShaderInput("u_spec", 0.7)
    for zc, col in ((-0.262, gold), (-0.268, GOLD_PALE), (-0.395, gold)):
        band = loft([(zc * s, 0.0039 * s, 0.0039 * s), ((zc - 0.0035) * s, 0.0039 * s, 0.0039 * s)], 14, col,
                    "sband", close=False)
        band.reparentTo(root)
    for side in (1, -1):
        wm = _wordmark("SMASH COURT", GOLD_PALE, 0.0075 * s)
        wm.reparentTo(root)
        wm.setPos(0, side * 0.0042 * s, -0.33 * s)
        wm.setHpr(180 if side > 0 else 0, 0, 90)
    # head geometry (kept compatible with the animation contact points)
    a, b = 0.104 * s, 0.133 * s
    cz = -0.585 * s
    centre = Vec3(0, 0, cz)
    n_hoop = 96
    pts = [_head_point(2 * math.pi * i / n_hoop, a, b, cz) for i in range(n_hoop)]

    hoop = _sweep_closed(pts, centre, 0.0050 * s, 0.0068 * s, lambda f, ang: navy, "frame", segs=16)
    hoop.reparentTo(root); hoop.setShaderInput("u_gloss", 85.0); hoop.setShaderInput("u_spec", 0.65)

    def arc(c0, c1, out, y=0.0, step=1):
        """Points of the outer edge between clock positions c0..c1 (0/12 = head top), pushed outward."""
        res = []
        for i in range(0, n_hoop + 1, step):
            c = 12.0 * i / n_hoop
            cc = c if c0 <= c1 else (c if c >= c0 else c + 12.0)
            hi = c1 if c0 <= c1 else c1 + 12.0
            if c0 <= cc <= hi:
                p = pts[i % n_hoop]
                d = p - centre
                d.normalize()
                res.append((cc, Vec3(p.x + d.x * out, y, p.z + d.z * out)))
        res.sort(key=lambda t: t[0])
        return [p for _, p in res]
    # black bumper guard over the crown
    bump = tube_path(arc(10.5, 1.5, 0.0042 * s), 0.0040 * s, 10, BUMPER, "bumper")
    bump.reparentTo(root); bump.setShaderInput("u_gloss", 20.0); bump.setShaderInput("u_spec", 0.15)
    # gold shoulder strips on both faces + gold edge flash at the 3 and 9 o'clock positions
    for y in (0.0064 * s, -0.0064 * s):
        for c0, c1 in ((1.7, 3.6), (8.4, 10.3)):
            g1 = tube_path(arc(c0, c1, 0.0028 * s, y), 0.0013 * s, 6, gold, "goldstrip")
            g1.reparentTo(root); g1.setShaderInput("u_gloss", 90.0); g1.setShaderInput("u_spec", 0.9)
    for c0, c1 in ((2.7, 3.3), (8.7, 9.3)):
        g2 = tube_path(arc(c0, c1, 0.0036 * s), 0.0019 * s, 8, GOLD_PALE, "goldedge")
        g2.reparentTo(root); g2.setShaderInput("u_gloss", 90.0); g2.setShaderInput("u_spec", 0.9)
    # gold inner pinline on both faces
    inner = [centre + (p - centre) * 0.955 for p in pts]
    for y in (0.0069 * s, -0.0069 * s):
        pl = tube_path([Vec3(p.x, y, p.z) for p in inner], 0.00075 * s, 4, gold, "pinline", closed=True)
        pl.reparentTo(root)
    # T-joint + throat arms
    tj = loft([(-0.436 * s, 0.0040 * s, 0.0040 * s), (-0.446 * s, 0.0080 * s, 0.0058 * s),
               (-0.454 * s, 0.0125 * s, 0.0062 * s), (-0.459 * s, 0.0105 * s, 0.0058 * s)], 16, navy, "tjoint", power=2.6)
    tj.reparentTo(root); tj.setShaderInput("u_gloss", 85.0); tj.setShaderInput("u_spec", 0.65)
    tjg = loft([(-0.447 * s, 0.0083 * s, 0.0061 * s), (-0.451 * s, 0.0098 * s, 0.0063 * s)], 16, gold, "tjgold",
               close=False)
    tjg.reparentTo(root)
    bottom = _head_point(math.pi, a, b, cz)
    for side in (-1, 1):
        t_meet = math.pi - side * 0.42
        q = _head_point(t_meet, a, b, cz)
        arm = []
        for k in range(9):
            f = k / 8
            # gentle curve from the T-joint into the hoop
            x = q.x * (f ** 1.25)
            z = -0.455 * s + (q.z + 0.455 * s) * f
            arm.append(Vec3(x, 0, z))
        th = tube_path(arm, 0.0040 * s, 8, navy, "throat")
        th.reparentTo(root)
    # strings: 22 mains x 22 crosses, champagne colour, clipped to the head
    inner_r = 0.93
    ls = LineSegs("strings")
    ls.setThickness(1.1)
    ls.setColor(0.97, 0.93, 0.80, 0.95)
    ai, bi = a * inner_r, b * inner_r
    e = 2.0 / 2.45
    for k in range(-11, 11):
        x = (k + 0.5) / 11.3 * ai
        u = abs(x) / ai
        h = bi * max(0.0, 1 - u ** 2.45) ** (1 / 2.45)
        ls.moveTo(x, 0, cz - h); ls.drawTo(x, 0, cz + h)
    for k in range(22):
        z = -bi + (k + 0.5) / 22 * 2 * bi
        u = abs(z) / bi
        w = ai * max(0.0, 1 - u ** 2.45) ** (1 / 2.45)
        ls.moveTo(-w, 0, cz + z); ls.drawTo(w, 0, cz + z)
    st = root.attachNewNode(ls.create())
    st.setLightOff(1); st.setShaderOff(1)
    # translucent string bed exactly inside the frame
    ring = [centre + (p - centre) * 0.952 for p in pts]
    vdata = _new_vdata("bed", len(ring) + 1)
    vw = GeomVertexWriter(vdata, "vertex"); nw = GeomVertexWriter(vdata, "normal")
    cw = GeomVertexWriter(vdata, "color"); tw = GeomVertexWriter(vdata, "texcoord")
    vw.addData3(centre); nw.addData3(0, -1, 0); cw.addData4(1, 0.97, 0.88, 0.14); tw.addData2(0.5, 0.5)
    for p in ring:
        vw.addData3(p); nw.addData3(0, -1, 0); cw.addData4(1, 0.97, 0.88, 0.14); tw.addData2(0, 0)
    tris = GeomTriangles(Geom.UHStatic)
    for i in range(len(ring)):
        tris.addVertices(0, 1 + i, 1 + (i + 1) % len(ring))
    bed = _finish("bed", vdata, tris)
    bed.reparentTo(root)
    bed.setTransparency(1); bed.setTwoSided(True); bed.setDepthWrite(False)
    bed.setShaderOff(1); bed.setLightOff(1)
    _chevron_stencil(cz, s, GOLD).reparentTo(root)
    sweet = root.attachNewNode("sweet")
    sweet.setZ(cz)
    return root, sweet


def make_shuttle(scale=2.0):
    """Shuttlecock along +Y: cork at origin, skirt toward -Y. (scaled up for readability)"""
    root = NodePath("shuttle")
    s = scale
    cork = ellipsoid(0.0135 * s, 0.014 * s, 0.0135 * s, 14, 8, (0.98, 0.98, 0.98, 1), "cork", zmin=-0.2)
    cork.reparentTo(root); cork.setP(-90)
    band = loft([(0, 0.0137 * s, 0.0137 * s), (0.006 * s, 0.0137 * s, 0.0137 * s)], 14, (0.85, 0.12, 0.15, 1), "band")
    band.reparentTo(root); band.setP(90); band.setY(-0.002 * s)
    # feather skirt: open cone
    secs = []
    for i in range(7):
        f = i / 6
        r = 0.0125 * s + (0.032 * s - 0.0125 * s) * f
        secs.append((f * 0.062 * s, r, r))
    skirt = loft(secs, 16, (1, 1, 1, 0.92), "skirt", close=False)
    skirt.reparentTo(root); skirt.setP(90); skirt.setY(-0.004 * s)
    skirt.setTwoSided(True)
    rim = []
    for i in range(16):
        t = 2 * math.pi * i / 16
        rim.append(Vec3(0.032 * s * math.cos(t), -0.066 * s, 0.032 * s * math.sin(t)))
    r = tube_path(rim, 0.0012 * s, 4, (0.9, 0.9, 0.9, 1), "rim", closed=True)
    r.reparentTo(root)
    return root
