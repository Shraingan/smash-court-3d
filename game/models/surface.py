"""Smooth parametric surfaces for the characters: lofts, patches, tubes, sculpted head."""
import math
import bisect as _bisect
from panda3d.core import NodePath, Vec3, GeomVertexFormat, GeomVertexData, GeomVertexWriter, Geom, GeomTriangles, GeomNode
from ..anim.skeleton import _norm


SKIN = (0.93, 0.76, 0.62, 1)
HAIR = (0.08, 0.06, 0.05, 1)
SHORTS = (0.10, 0.11, 0.14, 1)
SOCK = (0.96, 0.96, 0.96, 1)
SOLE = (0.90, 0.90, 0.90, 1)
SHOE = (0.97, 0.97, 0.97, 1)
GUM_SOLE = (0.74, 0.54, 0.28, 1)


def _scale_col(c, k):
    return (max(0.0, min(1.0, c[0] * k)),
            max(0.0, min(1.0, c[1] * k)),
            max(0.0, min(1.0, c[2] * k)),
            c[3] if len(c) > 3 else 1.0)


def _mix_col(a, b, t):
    return (a[0] + (b[0] - a[0]) * t,
            a[1] + (b[1] - a[1]) * t,
            a[2] + (b[2] - a[2]) * t,
            1.0)


def _lum(c):
    return 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]


def _cdist(a, b):
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def _eval_sec(sections, z):
    """Linearly interpolate (rx, ry, cx, cy) along sorted z sections."""
    s0, s1 = sections[0], sections[-1]
    asc = s1[0] >= s0[0]
    if (asc and z <= s0[0]) or (not asc and z >= s0[0]):
        s = s0
        return s[1], s[2], (s[3] if len(s) > 3 else 0.0), (s[4] if len(s) > 4 else 0.0)
    if (asc and z >= s1[0]) or (not asc and z <= s1[0]):
        s = s1
        return s[1], s[2], (s[3] if len(s) > 3 else 0.0), (s[4] if len(s) > 4 else 0.0)
    for i in range(len(sections) - 1):
        a, b = sections[i], sections[i + 1]
        if (asc and a[0] <= z <= b[0]) or (not asc and b[0] <= z <= a[0]):
            dz = b[0] - a[0]
            t = (z - a[0]) / dz if abs(dz) > 1e-8 else 0.0
            acx = a[3] if len(a) > 3 else 0.0
            acy = a[4] if len(a) > 4 else 0.0
            bcx = b[3] if len(b) > 3 else 0.0
            bcy = b[4] if len(b) > 4 else 0.0
            return (a[1] + (b[1] - a[1]) * t,
                    a[2] + (b[2] - a[2]) * t,
                    acx + (bcx - acx) * t,
                    acy + (bcy - acy) * t)
    s = s1
    return s[1], s[2], (s[3] if len(s) > 3 else 0.0), (s[4] if len(s) > 4 else 0.0)


def _surf_pt(sections, z, a, power=2.0, deform=None, offset=0.0):
    """Point on a sculpted superellipse loft surface, optionally displaced outward by `offset`."""
    rx, ry, cx, cy = _eval_sec(sections, z)
    ca, sa = math.cos(a), math.sin(a)
    e = 2.0 / power
    p = Vec3(cx + rx * math.copysign(abs(ca) ** e, ca),
             cy + ry * math.copysign(abs(sa) ** e, sa),
             z)
    if deform is not None:
        p = deform(z, a, p)
    if offset != 0.0:
        d = Vec3(p.x - cx, p.y - cy, 0.0)
        if d.lengthSquared() > 1e-10:
            d.normalize()
            p = p + d * offset
    return p


def _sculpt_loft(sections, segs=26, color=(1, 1, 1, 1), name="sloft", power=2.0, close=True, deform=None):
    """High-resolution superellipse loft with optional anatomical surface deformation."""
    rings = []
    centers = []
    e = 2.0 / power
    for s in sections:
        z, rx, ry = s[0], s[1], s[2]
        cx = s[3] if len(s) > 3 else 0.0
        cy = s[4] if len(s) > 4 else 0.0
        ring = []
        for j in range(segs):
            a = 2.0 * math.pi * j / segs
            ca, sa = math.cos(a), math.sin(a)
            p = Vec3(cx + rx * math.copysign(abs(ca) ** e, ca),
                     cy + ry * math.copysign(abs(sa) ** e, sa),
                     z)
            if deform is not None:
                p = deform(z, a, p)
            ring.append(p)
        rings.append(ring)
        centers.append(Vec3(sum(q.x for q in ring) / segs, sum(q.y for q in ring) / segs,
                            sum(q.z for q in ring) / segs))
    nr = len(rings)

    def P(i, j):
        i = max(0, min(nr - 1, i))
        return rings[i][j % segs]

    total = nr * segs + (2 if close else 0)
    vdata = GeomVertexData(name, GeomVertexFormat.getV3n3c4t2(), Geom.UHStatic)
    vdata.setNumRows(total)
    vw = GeomVertexWriter(vdata, "vertex")
    nw = GeomVertexWriter(vdata, "normal")
    cw = GeomVertexWriter(vdata, "color")
    tw = GeomVertexWriter(vdata, "texcoord")
    up = 1.0 if sections[-1][0] > sections[0][0] else -1.0
    col_fn = callable(color)
    for i in range(nr):
        fi = i / max(1, nr - 1)
        for j in range(segs):
            p = rings[i][j]
            tu = P(i, j + 1) - P(i, j - 1)
            tv = P(i + 1, j) - P(i - 1, j)
            n = tu.cross(tv)
            out = p - centers[i]
            if n.lengthSquared() < 1e-12:
                n = out
            if out.lengthSquared() > 1e-12 and n.dot(out) < 0:
                n = -n
            if n.lengthSquared() < 1e-12:
                n = Vec3(0, 0, up if i == nr - 1 else -up)
            n.normalize()
            c = color(fi, 2.0 * math.pi * j / segs, p) if col_fn else color
            vw.addData3(p); nw.addData3(n); cw.addData4(*c); tw.addData2(j / segs, fi)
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
        c0 = color(0.0, 0.0, centers[0]) if col_fn else color
        c1 = color(1.0, 0.0, centers[-1]) if col_fn else color
        vw.addData3(centers[0]); nw.addData3(Vec3(0, 0, -up)); cw.addData4(*c0); tw.addData2(0.5, 0)
        vw.addData3(centers[-1]); nw.addData3(Vec3(0, 0, up)); cw.addData4(*c1); tw.addData2(0.5, 1)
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
    geom = Geom(vdata)
    geom.addPrimitive(tris)
    node = GeomNode(name)
    node.addGeom(geom)
    return NodePath(node)


def _surf_patch(sections, z_fn, a_fn, nu=12, nv=6, color=(1, 1, 1, 1), name="patch",
                power=2.0, deform=None, offset=0.0024):
    """Build a curved panel conforming to `sections`/`deform` with radial clearance `offset`.
    z_fn(u, v) and a_fn(u, v) map (u, v) in [0, 1]^2 to (z, angle)."""
    grid = []
    centers = []
    for iv in range(nv + 1):
        v = iv / nv
        row = []
        crow = []
        for iu in range(nu + 1):
            u = iu / nu
            z = z_fn(u, v)
            a = a_fn(u, v)
            _, _, cx, cy = _eval_sec(sections, z)
            p = _surf_pt(sections, z, a, power=power, deform=deform, offset=offset)
            row.append(p)
            crow.append(Vec3(cx, cy, z))
        grid.append(row)
        centers.append(crow)
    # determine consistent outward winding from center cell
    ci, cj = nv // 2, nu // 2
    du_c = grid[ci][min(nu, cj + 1)] - grid[ci][max(0, cj - 1)]
    dv_c = grid[min(nv, ci + 1)][cj] - grid[max(0, ci - 1)][cj]
    n_c = du_c.cross(dv_c)
    out_c = grid[ci][cj] - centers[ci][cj]
    flip = n_c.dot(out_c) < 0

    total = (nv + 1) * (nu + 1)
    vdata = GeomVertexData(name, GeomVertexFormat.getV3n3c4t2(), Geom.UHStatic)
    vdata.setNumRows(total)
    vw = GeomVertexWriter(vdata, "vertex")
    nw = GeomVertexWriter(vdata, "normal")
    cw = GeomVertexWriter(vdata, "color")
    tw = GeomVertexWriter(vdata, "texcoord")
    for iv in range(nv + 1):
        for iu in range(nu + 1):
            p = grid[iv][iu]
            du = grid[iv][min(nu, iu + 1)] - grid[iv][max(0, iu - 1)]
            dv = grid[min(nv, iv + 1)][iu] - grid[max(0, iv - 1)][iu]
            n = du.cross(dv)
            if flip:
                n = -n
            out = p - centers[iv][iu]
            if n.lengthSquared() < 1e-12:
                n = out
            if out.lengthSquared() > 1e-12 and n.dot(out) < 0:
                n = -n
            if n.lengthSquared() < 1e-12:
                n = Vec3(0, 1, 0)
            n.normalize()
            vw.addData3(p); nw.addData3(n); cw.addData4(*color); tw.addData2(iu / nu, iv / nv)
    tris = GeomTriangles(Geom.UHStatic)
    stride = nu + 1
    for iv in range(nv):
        for iu in range(nu):
            a = iv * stride + iu
            b = a + 1
            c = a + stride
            d = c + 1
            if not flip:
                tris.addVertices(a, b, d)
                tris.addVertices(a, d, c)
            else:
                tris.addVertices(a, d, b)
                tris.addVertices(a, c, d)
    geom = Geom(vdata)
    geom.addPrimitive(tris)
    node = GeomNode(name)
    node.addGeom(geom)
    return NodePath(node)


def _hair_lock(points, rx_list, ry_list, segs=10, color=HAIR, name="lock"):
    """Sculpted tapered elliptical lock/ribbon along a 3D curve (for bangs, quiff, headband ties)."""
    n = len(points)
    rings = []
    prev_u = None
    for i, p in enumerate(points):
        t = points[min(i + 1, n - 1)] - points[max(i - 1, 0)]
        if t.lengthSquared() < 1e-10:
            t = Vec3(0, 0, -1)
        t.normalize()
        if prev_u is None:
            ref = Vec3(0, 1, 0) if abs(t.y) < 0.85 else Vec3(1, 0, 0)
            u = t.cross(ref)
        else:
            u = prev_u - t * prev_u.dot(t)
            if u.lengthSquared() < 1e-8:
                ref = Vec3(0, 1, 0) if abs(t.y) < 0.85 else Vec3(1, 0, 0)
                u = t.cross(ref)
        u.normalize()
        v = t.cross(u); v.normalize()
        prev_u = u
        rx, ry = rx_list[i], ry_list[i]
        ring = []
        for j in range(segs):
            a = 2.0 * math.pi * j / segs
            ring.append(p + u * (rx * math.cos(a)) + v * (ry * math.sin(a)))
        rings.append(ring)

    def P(i, j):
        i = max(0, min(n - 1, i))
        return rings[i][j % segs]

    total = n * segs + 2
    vdata = GeomVertexData(name, GeomVertexFormat.getV3n3c4t2(), Geom.UHStatic)
    vdata.setNumRows(total)
    vw = GeomVertexWriter(vdata, "vertex")
    nw = GeomVertexWriter(vdata, "normal")
    cw = GeomVertexWriter(vdata, "color")
    tw = GeomVertexWriter(vdata, "texcoord")
    for i in range(n):
        for j in range(segs):
            p = rings[i][j]
            tu = P(i, j + 1) - P(i, j - 1)
            tv = P(i + 1, j) - P(i - 1, j)
            nrm = tu.cross(tv)
            out = p - points[i]
            if nrm.lengthSquared() < 1e-12:
                nrm = out
            if out.lengthSquared() > 1e-12 and nrm.dot(out) < 0:
                nrm = -nrm
            if nrm.lengthSquared() < 1e-12:
                nrm = Vec3(0, 1, 0)
            nrm.normalize()
            vw.addData3(p); nw.addData3(nrm); cw.addData4(*color); tw.addData2(j / segs, i / max(1, n - 1))
    bi = n * segs
    ti = bi + 1
    t0 = _norm(points[1] - points[0])
    t1 = _norm(points[-1] - points[-2])
    vw.addData3(points[0]); nw.addData3(-t0); cw.addData4(*color); tw.addData2(0.5, 0)
    vw.addData3(points[-1]); nw.addData3(t1); cw.addData4(*color); tw.addData2(0.5, 1)
    # determine consistent side winding from middle ring
    mid = n // 2
    tu0 = rings[mid][1] - rings[mid][0]
    tv0 = rings[min(n - 1, mid + 1)][0] - rings[max(0, mid - 1)][0]
    flip = tu0.cross(tv0).dot(rings[mid][0] - points[mid]) < 0
    tris = GeomTriangles(Geom.UHStatic)
    for i in range(n - 1):
        for j in range(segs):
            a = i * segs + j
            b = i * segs + (j + 1) % segs
            c = (i + 1) * segs + j
            d = (i + 1) * segs + (j + 1) % segs
            if not flip:
                tris.addVertices(a, b, d)
                tris.addVertices(a, d, c)
            else:
                tris.addVertices(a, d, b)
                tris.addVertices(a, c, d)
    for j in range(segs):
        a = j
        b = (j + 1) % segs
        c = (n - 1) * segs + j
        d = (n - 1) * segs + (j + 1) % segs
        if not flip:
            tris.addVertices(bi, b, a)
            tris.addVertices(ti, c, d)
        else:
            tris.addVertices(bi, a, b)
            tris.addVertices(ti, d, c)
    geom = Geom(vdata)
    geom.addPrimitive(tris)
    node = GeomNode(name)
    node.addGeom(geom)
    return NodePath(node)

# material groups -> (gloss, spec) for the game's GLSL shader
_MATS = {
    "skin": (16.0, 0.10), "jersey": (30.0, 0.22), "shorts": (26.0, 0.20), "sock": (8.0, 0.05),
    "hair": (38.0, 0.26), "shoe": (64.0, 0.46), "sole": (22.0, 0.16), "eye": (120.0, 0.90),
    "terry": (6.0, 0.04), "band": (10.0, 0.08),
}


def _sst(a, b, x):
    if b == a:
        return 1.0 if x >= b else 0.0
    t = max(0.0, min(1.0, (x - a) / (b - a)))
    return t * t * (3.0 - 2.0 * t)


def _g(x, s):
    return math.exp(-(x / s) ** 2)


def _lerp(a, b, t):
    return a + (b - a) * t


def _col(c, k=1.0):
    return (max(0.0, min(1.0, c[0] * k)), max(0.0, min(1.0, c[1] * k)), max(0.0, min(1.0, c[2] * k)), 1.0)


def _mixc(a, b, t):
    t = max(0.0, min(1.0, t))
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t, 1.0)


def _mulc(a, m):
    return (min(1.0, a[0] * m[0]), min(1.0, a[1] * m[1]), min(1.0, a[2] * m[2]), 1.0)


class _Curve:
    """Monotone cubic (Fritsch-Carlson PCHIP) interpolation of tuples over sorted knots."""

    def __init__(self, knots):
        knots = sorted(knots, key=lambda k: k[0])
        self.xs = [k[0] for k in knots]
        self.ys = [tuple(k[1:]) for k in knots]
        n, m = len(self.xs), len(self.ys[0])
        self.n, self.m = n, m
        h = [self.xs[i + 1] - self.xs[i] for i in range(n - 1)]
        self.h = h
        self.d = []
        for c in range(m):
            dl = [(self.ys[i + 1][c] - self.ys[i][c]) / h[i] for i in range(n - 1)]
            d = [0.0] * n
            if n == 2:
                d = [dl[0], dl[0]]
            else:
                d[0] = dl[0]
                d[-1] = dl[-1]
                for i in range(1, n - 1):
                    if dl[i - 1] * dl[i] <= 0.0:
                        d[i] = 0.0
                    else:
                        w1 = 2.0 * h[i] + h[i - 1]
                        w2 = h[i] + 2.0 * h[i - 1]
                        d[i] = (w1 + w2) / (w1 / dl[i - 1] + w2 / dl[i])
            self.d.append(d)

    def __call__(self, x):
        xs = self.xs
        if x <= xs[0]:
            return self.ys[0]
        if x >= xs[-1]:
            return self.ys[-1]
        i = _bisect.bisect_right(xs, x) - 1
        h = self.h[i]
        t = (x - xs[i]) / h
        t2, t3 = t * t, t * t * t
        h00, h10, h01, h11 = 2 * t3 - 3 * t2 + 1, t3 - 2 * t2 + t, -2 * t3 + 3 * t2, t3 - t2
        y0, y1 = self.ys[i], self.ys[i + 1]
        return tuple(h00 * y0[c] + h10 * h * self.d[c][i] + h01 * y1[c] + h11 * h * self.d[c][i + 1]
                     for c in range(self.m))


def _curve1(knots):
    c = _Curve(knots)
    return lambda x: c(x)[0]


class _Prof:
    """Superellipse cross-sections (z, rx, ry[, cx, cy[, power]]) smoothly interpolated along z.
    Surface parameters: s = angle (0 = +X, pi/2 = +Y), t = z."""

    def __init__(self, secs, power=2.0, deform=None):
        ks = []
        for s in secs:
            ks.append((s[0], s[1], s[2], s[3] if len(s) > 3 else 0.0, s[4] if len(s) > 4 else 0.0,
                       s[5] if len(s) > 5 else power))
        self.c = _Curve(ks)
        self.z0, self.z1 = min(k[0] for k in ks), max(k[0] for k in ks)
        self.deform = deform

    def __call__(self, a, z):
        rx, ry, cx, cy, pw = self.c(z)
        ca, sa = math.cos(a), math.sin(a)
        e = 2.0 / pw
        p = Vec3(cx + rx * math.copysign(abs(ca) ** e, ca), cy + ry * math.copysign(abs(sa) ** e, sa), z)
        if self.deform is not None:
            p = self.deform(p, a, z)
        return p

    def axis(self, z):
        rx, ry, cx, cy, pw = self.c(z)
        return Vec3(cx, cy, z)

    def surf(self, off=None):
        """_PSurf over this profile; `off(a, z)` optional extra normal offset baked into the surface."""
        if off is None:
            return _PSurf(self, lambda s, t, p: p - self.axis(t), 1e-4, 1e-5)

        def fn(s, t):
            p = self(s, t)
            rx, ry, cx, cy, pw = self.c(t)
            d = Vec3(p.x - cx, p.y - cy, 0.0)
            if d.lengthSquared() > 1e-14:
                d.normalize()
            return p + d * off(s, t)
        return _PSurf(fn, lambda s, t, p: p - self.axis(t), 1e-4, 1e-5)


class _PSurf:
    """Parametric surface fn(s, t) -> Vec3 with outward hint(s, t, p) -> Vec3."""

    def __init__(self, fn, hint, es=1e-4, et=1e-4):
        self.fn, self.hint, self.es, self.et = fn, hint, es, et

    def pn(self, s, t):
        fn = self.fn
        p = fn(s, t)
        ds = fn(s + self.es, t) - p
        dt = fn(s, t + self.et) - p
        n = ds.cross(dt)
        if n.lengthSquared() < 1e-22:
            for k in (30.0, -30.0, 300.0, -300.0):
                q = fn(s, t + self.et * k)
                ds = fn(s + self.es, t + self.et * k) - q
                dt = fn(s, t + self.et * (k + 1)) - q
                n = ds.cross(dt)
                if n.lengthSquared() > 1e-22:
                    break
        h = self.hint(s, t, p)
        if n.dot(h) < 0.0:
            n = -n
        if n.lengthSquared() < 1e-22:
            n = Vec3(h) if h.lengthSquared() > 1e-12 else Vec3(0, 0, 1)
        n.normalize()
        return p, n

    def mesh(self, pmap, nu, nv, color, name, off=0.0, wrap=False):
        """pmap(u, v) -> (s, t) for u, v in [0, 1].  `off` and `color` may be callables:
        off(u, v), color(s, t, p, u, v)."""
        cols = nu if wrap else nu + 1
        P, N, C = [], [], []
        cf, of = callable(color), callable(off)
        for j in range(nv + 1):
            v = j / nv
            pr, nr, cr = [], [], []
            for i in range(cols):
                u = i / nu
                s, t = pmap(u, v)
                p, n = self.pn(s, t)
                o = off(u, v) if of else off
                if o:
                    p = p + n * o
                pr.append(p); nr.append(n)
                cr.append(color(s, t, p, u, v) if cf else color)
            P.append(pr); N.append(nr); C.append(cr)
        return _grid_np(P, N, C, wrap, name)

    def lip(self, smap, t_edge, tdir, r, off, nu, c_out, c_in, name, inner=0.012, wrap=True, nth=2):
        """Rolled fabric edge: continues the surface past t_edge (direction tdir = +1/-1 in t),
        curls inward with radius r and runs back `inner` (in t units) as an inner lining."""
        cols = nu if wrap else nu + 1
        P, N, C = [], [], []
        rows = []
        for k in range(nth + 1):
            rows.append(("roll", math.pi * k / nth))
        rows.append(("in", 1.0))
        for kind, val in rows:
            pr, nr, cr = [], [], []
            for i in range(cols):
                u = i / nu
                s = smap(u)
                if kind == "roll":
                    p, n = self.pn(s, t_edge)
                    q = self.fn(s, t_edge + tdir * self.et * 10.0)
                    d = q - p
                    d = d - n * d.dot(n)
                    if d.lengthSquared() < 1e-18:
                        d = Vec3(0, 0, -tdir)
                    d.normalize()
                    c = p + n * (off - r)
                    ct, st = math.cos(val), math.sin(val)
                    pp = c + n * (r * ct) + d * (r * st)
                    nn = n * ct + d * st
                    cc = c_out if val < math.pi * 0.5 else c_in
                else:
                    tt = t_edge - tdir * inner * val
                    p, n = self.pn(s, tt)
                    pp = p + n * (off - 2.0 * r)
                    nn = -n
                    cc = c_in
                nn = Vec3(nn); nn.normalize()
                pr.append(pp); nr.append(nn); cr.append(cc)
            P.append(pr); N.append(nr); C.append(cr)
        return _grid_np(P, N, C, wrap, name, ref_normals=True)


def _grid_np(P, N, C, wrap, name, ref_normals=True):
    nv1 = len(P)
    cols = len(P[0])
    vdata = GeomVertexData(name, GeomVertexFormat.getV3n3c4t2(), Geom.UHStatic)
    vdata.setNumRows(nv1 * cols)
    vw = GeomVertexWriter(vdata, "vertex")
    nw = GeomVertexWriter(vdata, "normal")
    cw = GeomVertexWriter(vdata, "color")
    tw = GeomVertexWriter(vdata, "texcoord")
    for j in range(nv1):
        for i in range(cols):
            vw.addData3(P[j][i]); nw.addData3(N[j][i]); cw.addData4(*C[j][i])
            tw.addData2(i / max(1, cols - 1), j / max(1, nv1 - 1))
    # winding: compare cell geometric normals with vertex normals (majority vote)
    vote = 0.0
    ncell = cols if wrap else cols - 1
    for j in range(0, nv1 - 1, max(1, (nv1 - 1) // 4)):
        for i in range(0, ncell, max(1, ncell // 6)):
            i2 = (i + 1) % cols
            g = (P[j][i2] - P[j][i]).cross(P[j + 1][i] - P[j][i])
            vote += g.dot(N[j][i] + N[j + 1][i2])
    flip = vote < 0
    tris = GeomTriangles(Geom.UHStatic)
    for j in range(nv1 - 1):
        for i in range(ncell):
            i2 = (i + 1) % cols
            a = j * cols + i
            b = j * cols + i2
            c = (j + 1) * cols + i
            d = (j + 1) * cols + i2
            if not flip:
                tris.addVertices(a, b, d)
                tris.addVertices(a, d, c)
            else:
                tris.addVertices(a, d, b)
                tris.addVertices(a, c, d)
    geom = Geom(vdata)
    geom.addPrimitive(tris)
    node = GeomNode(name)
    node.addGeom(geom)
    return NodePath(node)


def _tube(points, radii, segs=8, color=(1, 1, 1, 1), name="tube", flat=1.0, up=None, cap=True, capn=2):
    """Smooth tapered tube along a polyline with rounded (hemispherical) end caps.
    radii: per point radius; flat: cross-section aspect (ry = r * flat); up: preferred 'flat' axis."""
    n = len(points)
    # parallel-transport frames
    frames = []
    prev = None
    for i in range(n):
        t = points[min(i + 1, n - 1)] - points[max(i - 1, 0)]
        if t.lengthSquared() < 1e-14:
            t = Vec3(0, 0, 1)
        t.normalize()
        if prev is None:
            ref = Vec3(up) if up is not None else (Vec3(0, 0, 1) if abs(t.z) < 0.9 else Vec3(1, 0, 0))
            b = ref - t * ref.dot(t)
            if b.lengthSquared() < 1e-10:
                b = Vec3(1, 0, 0) - t * t.x
        else:
            b = prev - t * prev.dot(t)
        b.normalize()
        prev = b
        a = b.cross(t); a.normalize()
        frames.append((t, a, b))
    rows_p, rows_n = [], []
    capn = capn if cap else 0
    # start cap
    t0, a0, b0 = frames[0]
    for k in range(capn, 0, -1):
        ang = math.pi * 0.5 * k / capn
        rr = radii[0] * math.cos(ang)
        c = points[0] - t0 * (radii[0] * math.sin(ang) * 0.85)
        rp, rn = [], []
        for j in range(segs):
            th = 2 * math.pi * j / segs
            dvec = a0 * math.cos(th) + b0 * (math.sin(th) * flat)
            nvec = a0 * (math.cos(th) * math.cos(ang)) + b0 * (math.sin(th) * math.cos(ang) / max(flat, 0.2)) - t0 * math.sin(ang)
            nvec.normalize()
            rp.append(c + dvec * max(rr, 1e-5)); rn.append(nvec)
        rows_p.append(rp); rows_n.append(rn)
    for i in range(n):
        t, a, b = frames[i]
        r = radii[i]
        rp, rn = [], []
        for j in range(segs):
            th = 2 * math.pi * j / segs
            dvec = a * math.cos(th) + b * (math.sin(th) * flat)
            nvec = a * math.cos(th) + b * (math.sin(th) / max(flat, 0.2))
            nvec.normalize()
            rp.append(points[i] + dvec * r); rn.append(nvec)
        rows_p.append(rp); rows_n.append(rn)
    t1, a1, b1 = frames[-1]
    for k in range(1, capn + 1):
        ang = math.pi * 0.5 * k / capn
        rr = radii[-1] * math.cos(ang)
        c = points[-1] + t1 * (radii[-1] * math.sin(ang) * 0.85)
        rp, rn = [], []
        for j in range(segs):
            th = 2 * math.pi * j / segs
            dvec = a1 * math.cos(th) + b1 * (math.sin(th) * flat)
            nvec = a1 * (math.cos(th) * math.cos(ang)) + b1 * (math.sin(th) * math.cos(ang) / max(flat, 0.2)) + t1 * math.sin(ang)
            nvec.normalize()
            rp.append(c + dvec * max(rr, 1e-5)); rn.append(nvec)
        rows_p.append(rp); rows_n.append(rn)
    cf = callable(color)
    C = [[(color(ri / max(1, len(rows_p) - 1)) if cf else color) for _ in range(segs)] for ri in range(len(rows_p))]
    return _grid_np(rows_p, rows_n, C, True, name)


def _ell(rx, ry, rz, segs, rings, color, name, zmin=-1.0, zmax=1.0):
    """Smooth ellipsoid (or latitude band) with exact normals."""
    a0 = math.asin(max(-1.0, min(1.0, zmin)))
    a1 = math.asin(max(-1.0, min(1.0, zmax)))
    P, N, C = [], [], []
    for j in range(rings + 1):
        la = a0 + (a1 - a0) * j / rings
        cl, sl = math.cos(la), math.sin(la)
        pr, nr, cr = [], [], []
        for i in range(segs):
            lo = 2 * math.pi * i / segs
            d = Vec3(cl * math.cos(lo), cl * math.sin(lo), sl)
            p = Vec3(rx * d.x, ry * d.y, rz * d.z)
            n = Vec3(d.x / rx, d.y / ry, d.z / rz); n.normalize()
            pr.append(p); nr.append(n)
            cr.append(color(p) if callable(color) else color)
        P.append(pr); N.append(nr); C.append(cr)
    return _grid_np(P, N, C, True, name)


class _Head:
    """Star-shaped head: superellipse z-slices ray-cast from an interior centre, plus sculpted
    facial displacement.  Surface params: s = longitude (pi/2 = face), t = latitude."""
    C = Vec3(0.0, 0.004, 0.112)

    def __init__(self, secs, face=None):
        cv = _Curve(secs)
        self.z0, self.z1 = secs[0][0], secs[-1][0]
        self.nz = 240
        self.tab = [cv(self.z0 + (self.z1 - self.z0) * k / self.nz) for k in range(self.nz + 1)]
        self.face = face
        self._memo = {}

    def _slice(self, z):
        f = (z - self.z0) / (self.z1 - self.z0) * self.nz
        if f < 0.0 or f > self.nz:
            return None
        k = min(self.nz - 1, int(f))
        t = f - k
        a, b = self.tab[k], self.tab[k + 1]
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t, a[3] + (b[3] - a[3]) * t)

    def _inside(self, x, y, z):
        s = self._slice(z)
        if s is None:
            return False
        rx, ry, cy, pw = s
        return (abs(x) / rx) ** pw + (abs(y - cy) / ry) ** pw <= 1.0

    def base_dir(self, d):
        C = self.C
        cx, cy, cz = C.x, C.y, C.z
        dx, dy, dz = d.x, d.y, d.z
        z0, nz, tab = self.z0, self.nz, self.tab
        sc = nz / (self.z1 - self.z0)

        def F(m):
            z = cz + dz * m
            f = (z - z0) * sc
            if f < 0.0 or f > nz:
                return 1.0
            k = min(nz - 1, int(f))
            t = f - k
            a, b = tab[k], tab[k + 1]
            rx = a[0] + (b[0] - a[0]) * t
            ry = a[1] + (b[1] - a[1]) * t
            ccy = a[2] + (b[2] - a[2]) * t
            pw = a[3] + (b[3] - a[3]) * t
            return (abs(dx * m) / rx) ** pw + (abs(cy + dy * m - ccy) / ry) ** pw - 1.0

        lo, hi = 0.035, 0.17
        flo, fhi = F(lo), F(hi)
        for _ in range(11):
            m = 0.5 * (lo + hi)
            fm = F(m)
            if fm <= 0.0:
                lo, flo = m, fm
            else:
                hi, fhi = m, fm
        # Illinois regula falsi polish (F is continuous inside the slice table)
        side = 0
        for _ in range(6):
            if fhi == flo:
                break
            m = (lo * fhi - hi * flo) / (fhi - flo)
            fm = F(m)
            if fm <= 0.0:
                lo, flo = m, fm
                if side == -1:
                    fhi *= 0.5
                side = -1
            else:
                hi, fhi = m, fm
                if side == 1:
                    flo *= 0.5
                side = 1
            if abs(fm) < 1e-9:
                break
        m = lo if abs(flo) < abs(fhi) else hi
        return Vec3(cx + dx * m, cy + dy * m, cz + dz * m)

    @staticmethod
    def dir(lon, lat):
        cl = math.cos(lat)
        return Vec3(cl * math.cos(lon), cl * math.sin(lon), math.sin(lat))

    def base(self, lon, lat):
        key = (lon, lat)
        r = self._memo.get(key)
        if r is None:
            r = self.base_dir(self.dir(lon, lat))
            if len(self._memo) < 200000:
                self._memo[key] = r
        return Vec3(r)

    def full(self, lon, lat):
        p = self.base(lon, lat)
        if self.face is not None:
            p = self.face(p)
        return p

    def surf(self, face=True, off=None):
        fn = self.full if face else self.base
        hint = lambda s, t, p: p - self.C
        if off is None:
            return _PSurf(fn, hint, 1e-4, 1e-4)
        b = _PSurf(fn, hint, 1e-4, 1e-4)

        def f2(s, t):
            p, n = b.pn(s, t)
            return p + n * off(s, t)
        return _PSurf(f2, hint, 1e-4, 1e-4)


def _wrap_pi(a):
    return math.atan2(math.sin(a), math.cos(a))


def _dir_to_ll(d):
    d = Vec3(d); d.normalize()
    return math.atan2(d.y, d.x), math.asin(max(-1.0, min(1.0, d.z)))


def _slerp(a, b, t):
    a = Vec3(a); b = Vec3(b); a.normalize(); b.normalize()
    dot = max(-1.0, min(1.0, a.dot(b)))
    om = math.acos(dot)
    if om < 1e-5:
        return a
    so = math.sin(om)
    return a * (math.sin((1 - t) * om) / so) + b * (math.sin(t * om) / so)


class _Rng:
    """Tiny deterministic LCG so hair styling is identical every run."""

    def __init__(self, seed):
        self.s = seed & 0x7FFFFFFF

    def __call__(self, a=0.0, b=1.0):
        self.s = (1103515245 * self.s + 12345) & 0x7FFFFFFF
        return a + (b - a) * (self.s / 0x7FFFFFFF)
