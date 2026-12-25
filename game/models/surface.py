"""Smooth parametric surfaces for the characters: lofts, patches, tubes, sculpted head, plus the soft
(skinned) meshes that bend across a joint without a seam."""
import json
import math
import bisect as _bisect
from panda3d.core import (
    BoundingSphere, Filename, Geom, GeomNode, GeomTriangles, GeomVertexAnimationSpec, GeomVertexArrayFormat,
    GeomVertexData, GeomVertexFormat, GeomVertexWriter, InternalName, LColor, Mat4, NodePath, PNMImage, PNMTextMaker,
    Point3, Quat, SamplerState, SparseArray, Texture, TransformBlend, TransformBlendTable, UserVertexTransform, Vec3)

from ..boot import tick
from ..view import shaders as _S


SKIN = (0.93, 0.76, 0.62, 1)
HAIR = (0.08, 0.06, 0.05, 1)
SHORTS = (0.10, 0.11, 0.14, 1)
SOCK = (0.96, 0.96, 0.96, 1)
GUM_SOLE = (0.74, 0.54, 0.28, 1)
TAU = 2.0 * math.pi


def _lum(c):
    return 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]


def _cdist(a, b):
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


# material groups -> (gloss, spec) for the game's GLSL shader
_MATS = {
    "skin": (16.0, 0.10), "jersey": (30.0, 0.22), "shorts": (26.0, 0.20), "sock": (8.0, 0.05),
    "hair": (38.0, 0.26), "shoe": (64.0, 0.46), "sole": (22.0, 0.16), "eye": (120.0, 0.90),
    "terry": (6.0, 0.04), "band": (10.0, 0.08), "face": (12.0, 0.03), "mane": (26.0, 0.08),
}
# Materials with their own ambient light.  Overhead sun and lamps would burn out the top of pale skin and leave the
# front dull, so skin gets its ambient light from below and no lamps: soft, almost even, like a drawn character.
_FAR = (0.0, 0.0, 400.0)
_LIGHTS = {
    "skin": dict(u_sky=(0.36, 0.34, 0.36), u_ground=(0.92, 0.85, 0.82), u_spot0=_FAR, u_spot1=_FAR),
    "face": dict(u_sky=(0.70, 0.67, 0.67), u_ground=(1.04, 0.97, 0.95), u_spot0=_FAR, u_spot1=_FAR, u_shadow_on=0.0),
    "mane": dict(u_sky=(0.60, 0.60, 0.66), u_ground=(0.50, 0.46, 0.48)),
    "band": dict(u_sky=(0.70, 0.70, 0.74), u_ground=(0.66, 0.64, 0.66)),
}


def _material(np, mat):
    """Shader inputs of a material group."""
    _S.glossy(np, *_MATS[mat])
    for name, val in _LIGHTS.get(mat, {}).items():
        np.setShaderInput(name, val)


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
        if pw > 2.001:          # scale the unit circle onto the superellipse: evenly spaced, no pinching
            k = (abs(ca) ** pw + abs(sa) ** pw) ** (-1.0 / pw)
            rx *= k; ry *= k
        p = Vec3(cx + rx * ca, cy + ry * sa, z)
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

    def mesh(self, pmap, nu, nv, color, name, off=0.0, wrap=False, uv=None, w=None, soft=None, shift=None,
             bend=None):
        """pmap(u, v) -> (s, t) for u, v in [0, 1].  `off` and `color` may be callables:
        off(u, v), color(s, t, p, u, v).  uv(s, t) -> texture coordinates.  With `soft` the mesh goes
        into that _Soft with bone weights w(s, t), moved by `shift`, instead of becoming a node.
        bend(s, t, p, n) -> normal can soften the shading where two surfaces meet."""
        cols = nu if wrap else nu + 1
        P, N, C, T, W = [], [], [], [], []
        cf, of = callable(color), callable(off)
        for j in range(nv + 1):
            v = j / nv
            pr, nr, cr, tr, wr = [], [], [], [], []
            for i in range(cols):
                u = i / nu
                s, t = pmap(u, v)
                p, n = self.pn(s, t)
                o = off(u, v) if of else off
                if o:
                    p = p + n * o
                pr.append(p); nr.append(n if bend is None else bend(s, t, p, n))
                cr.append(color(s, t, p, u, v) if cf else color)
                if uv is not None:
                    tr.append(uv(s, t))
                if soft is not None:
                    wr.append(w(s, t))
                    if shift is not None:
                        pr[-1] = p + shift
            P.append(pr); N.append(nr); C.append(cr); T.append(tr); W.append(wr)
        if soft is not None:
            return soft.add(P, N, C, wrap, T if uv is not None else None, W)
        return _grid_np(P, N, C, wrap, name, T if uv is not None else None)

    def lip(self, smap, t_edge, tdir, r, off, nu, c_out, c_in, name, inner=0.012, wrap=True, nth=2,
            uv=None, w=None, soft=None, shift=None):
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
            P.append([p + shift for p in pr] if shift is not None else pr); N.append(nr); C.append(cr)
        S = [smap(i / nu) for i in range(cols)]
        T = [[uv(s, t_edge) for s in S]] * len(P) if uv is not None else None
        if soft is not None:
            return soft.add(P, N, C, wrap, T, [[w(s, t_edge) for s in S]] * len(P))
        return _grid_np(P, N, C, wrap, name, T)


def _write(vdata, base, P, N, C, T):
    """Append one grid of vertices to vdata, starting at row `base`."""
    w = [GeomVertexWriter(vdata, n) for n in ("vertex", "normal", "color", "texcoord")]
    for x in w:
        x.setRow(base)
    vw, nw, cw, tw = w
    nv1, cols = len(P), len(P[0])
    for j in range(nv1):
        for i in range(cols):
            vw.addData3(P[j][i]); nw.addData3(N[j][i]); cw.addData4(*C[j][i])
            if T is not None:
                tw.addData2(*T[j][i])
            else:
                tw.addData2(i / max(1, cols - 1), j / max(1, nv1 - 1))


def _tris(tris, base, P, N, wrap):
    """Triangulate a grid; the winding follows the vertex normals (majority vote)."""
    nv1, cols = len(P), len(P[0])
    vote = 0.0
    ncell = cols if wrap else cols - 1
    for j in range(0, nv1 - 1, max(1, (nv1 - 1) // 4)):
        for i in range(0, ncell, max(1, ncell // 6)):
            i2 = (i + 1) % cols
            g = (P[j][i2] - P[j][i]).cross(P[j + 1][i] - P[j][i])
            vote += g.dot(N[j][i] + N[j + 1][i2])
    flip = vote < 0
    for j in range(nv1 - 1):
        for i in range(ncell):
            i2 = (i + 1) % cols
            a, b = base + j * cols + i, base + j * cols + i2
            c, d = a + cols, b + cols
            if not flip:
                tris.addVertices(a, b, d)
                tris.addVertices(a, d, c)
            else:
                tris.addVertices(a, d, b)
                tris.addVertices(a, c, d)


def _geom_np(vdata, tris, name):
    tick()
    geom = Geom(vdata)
    geom.addPrimitive(tris)
    node = GeomNode(name)
    node.addGeom(geom)
    return NodePath(node)


def _grid_np(P, N, C, wrap, name, T=None):
    vdata = GeomVertexData(name, GeomVertexFormat.getV3n3c4t2(), Geom.UHStatic)
    vdata.setNumRows(len(P) * len(P[0]))
    _write(vdata, 0, P, N, C, T)
    tris = GeomTriangles(Geom.UHStatic)
    _tris(tris, 0, P, N, wrap)
    return _geom_np(vdata, tris, name)


# ---------------------------------------------------------------------- soft (skinned) meshes
_SOFT_FORMAT = None


def _soft_format():
    global _SOFT_FORMAT
    if _SOFT_FORMAT is None:
        f = GeomVertexFormat(GeomVertexFormat.getV3n3c4t2())
        f.addArray(GeomVertexArrayFormat(InternalName.getTransformBlend(), 1, Geom.NTUint16, Geom.CIndex))
        spec = GeomVertexAnimationSpec()
        spec.setPanda()
        f.setAnimation(spec)
        _SOFT_FORMAT = GeomVertexFormat.registerFormat(f)
    return _SOFT_FORMAT


class _Soft:
    """Several grids in one Geom whose vertices follow a weighted mix of bones.  Built once; node()
    makes a copy bound to one player's bones (the vertex arrays are shared)."""

    def __init__(self):
        self.grids, self.n, self.blends, self.vdata = [], 0, {}, None
        self.moving = SparseArray()                            # rows that depend on more than the first (still) bone

    def store(self):
        """The finished mesh as a NodePath (for the disk cache); load() turns it back."""
        if self.vdata is None:
            self._finish()
        np = _geom_np(self.vdata, self.tris, "soft")
        m = self.moving
        np.setTag("soft", json.dumps([[list(k) for k in self.blends],
                                      [[m.getSubrangeBegin(i), m.getSubrangeEnd(i)] for i in range(m.getNumSubranges())]]))
        return np

    @classmethod
    def load(cls, np):
        s = cls()
        blends, moving = json.loads(np.getTag("soft"))
        s.blends = {tuple(k): i for i, k in enumerate(blends)}
        for a, b in moving:
            s.moving.setRange(a, b - a)
        geom = np.node().getGeom(0)
        s.vdata, s.tris, s.grids = GeomVertexData(geom.getVertexData()), geom.getPrimitive(0), None
        return s

    def add(self, P, N, C, wrap, T, W):
        tick()
        self.grids.append((P, N, C, wrap, T, W))
        self.n += len(P) * len(P[0])

    def _finish(self):
        vd = GeomVertexData("soft", _soft_format(), Geom.UHStatic)
        vd.setNumRows(self.n)
        self.tris = GeomTriangles(Geom.UHStatic)
        base = 0
        for P, N, C, wrap, T, W in self.grids:
            _write(vd, base, P, N, C, T)
            bw = GeomVertexWriter(vd, InternalName.getTransformBlend())
            bw.setRow(base)
            i = base
            for row in W:
                for w in row:
                    key = [round(x * 16.0) for x in w]
                    key[key.index(max(key))] += 16 - sum(key)              # weights always add up to 1
                    key = tuple(key)
                    bw.addData1i(self.blends.setdefault(key, len(self.blends)))
                    if key[0] < 16:
                        self.moving.setBit(i)
                    i += 1
            _tris(self.tris, base, P, N, wrap)
            base += len(P) * len(P[0])
        self.vdata, self.grids = vd, None

    def node(self, name, bones, reach=0.55):
        if self.vdata is None:
            self._finish()
        table = TransformBlendTable()
        for key in self.blends:
            b = TransformBlend()
            for t, k in zip(bones, key):
                if k:
                    b.addTransform(t, k / 16.0)
            table.addBlend(b)
        table.setRows(self.moving)
        vd = GeomVertexData(self.vdata)
        vd.setTransformBlendTable(table)
        np = _geom_np(vd, self.tris, name)
        lo, hi = np.getTightBounds()
        np.node().setBounds(BoundingSphere(Point3((lo + hi) * 0.5), reach))
        return np


class _Bend:
    """The extra bones around one joint: `half` turns half as far as the child (so knees, elbows and
    shoulders keep their volume), `full` equals the child, both in the parent's space for a mesh
    modelled in the bind pose; `back` is the same half-way bone seen from the child's space.
    With `aim` (the child's -Z in the bind pose) only the swing counts, not the twist about the bone;
    `turned` joints are bound half a turn about Z (thighs: their +Y faces back, so knees bend by +P)."""

    def __init__(self, child, pivot, aim=None, turned=False):
        self.child, self.pivot, self.turned = child, Vec3(pivot), turned
        self.aim = None if aim is None else Vec3(aim)
        self.half, self.full, self.back = (UserVertexTransform(n) for n in ("half", "full", "back"))
        self.update()

    def _set(self, bone, q, pivot):
        m = Mat4()
        q.extractToMatrix(m)
        if pivot is not None:
            m.setRow(3, pivot - q.xform(pivot))
        bone.setMatrix(m)

    def update(self):
        q = Quat(self.child.getQuat())
        if self.aim is not None:
            d = q.xform(Vec3(0, 0, -1))
            c = self.aim.cross(d)
            q = Quat(max(1.0 + self.aim.dot(d), 1e-3), c.x, c.y, c.z)
            q.normalize()
        elif self.turned:
            q = Quat(0.0, 0.0, 0.0, -1.0) * q
        if q.getR() < 0.0:
            q = -q
        h = Quat(1.0 + q.getR(), q.getI(), q.getJ(), q.getK())
        h.normalize()
        self._set(self.half, h, self.pivot)
        self._set(self.full, q, self.pivot)
        h.conjugateInPlace()
        self._set(self.back, h, None)


def _span(t, r0, r1):
    """Weights (parent, half, child) at distance t past a joint that bends over [-r0, r1]."""
    if t <= 0.0:
        k = max(0.0, 1.0 + t / r0)
        return 1.0 - k, k, 0.0
    k = min(1.0, t / r1)
    return 0.0, 1.0 - k, k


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


class _Skull:
    """Bare head seen from an interior centre: distance and normal tabulated over (longitude, latitude),
    longitude pi/2 = face.  Hair, headband and ears are placed on it."""
    C = Vec3(0.0, 0.004, 0.112)
    NL, NT, T0 = 96, 40, -0.80

    def __init__(self, prof):
        z0, n = prof.z0, 240
        dz = (prof.z1 - z0) / n
        tab = [prof.c(z0 + dz * k) for k in range(n + 1)]
        C = self.C

        def outside(d, m):
            f = (C.z + d.z * m - z0) / dz
            if f < 0.0 or f > n:
                return True
            rx, ry, cx, cy, pw = tab[int(f)]
            return (abs(d.x * m) / rx) ** pw + (abs(C.y + d.y * m - cy) / ry) ** pw > 1.0

        self.dt = (math.pi / 2 - self.T0) / self.NT
        self.r = []
        for j in range(self.NT + 1):
            row = []
            for i in range(self.NL):
                d = self.dir(TAU * i / self.NL, self.T0 + self.dt * j)
                lo, hi = 0.03, 0.17
                for _ in range(12):
                    m = 0.5 * (lo + hi)
                    if outside(d, m):
                        hi = m
                    else:
                        lo = m
                row.append(lo)
            self.r.append(row)
        for _ in range(2):                                     # smooth away the table steps
            self.r = [[(row[i - 1] + 2.0 * row[i] + row[(i + 1) % self.NL]) * 0.25 for i in range(self.NL)] for row in self.r]
            self.r = [self.r[0]] + [[(a + 2.0 * b + c) * 0.25 for a, b, c in zip(*self.r[j - 1:j + 2])]
                                    for j in range(1, self.NT)] + [[sum(self.r[-1]) / self.NL] * self.NL]

    @staticmethod
    def dir(lon, lat):
        cl = math.cos(lat)
        return Vec3(cl * math.cos(lon), cl * math.sin(lon), math.sin(lat))

    def dist(self, lon, lat):
        u = (lon / TAU % 1.0) * self.NL
        v = max(0.0, min(self.NT - 1e-6, (lat - self.T0) / self.dt))
        i, j = int(u) % self.NL, int(v)
        fu, fv = u - int(u), v - j
        i2 = (i + 1) % self.NL
        a, b = self.r[j], self.r[j + 1]
        return (a[i] * (1 - fu) + a[i2] * fu) * (1 - fv) + (b[i] * (1 - fu) + b[i2] * fu) * fv

    def pn(self, lon, lat, h=0.0):
        """Point h above the skin, and the normal there."""
        d, e = self.dir(lon, lat), 0.05
        m = self.dist(lon, lat)
        cl = max(0.05, math.cos(lat))
        gx = (self.dist(lon + e, lat) - self.dist(lon - e, lat)) / (2 * e * cl * m)
        gt = (self.dist(lon, min(math.pi / 2, lat + e)) - self.dist(lon, lat - e)) / (2 * e * m)
        east = Vec3(-math.sin(lon), math.cos(lon), 0.0)
        north = Vec3(-math.sin(lat) * math.cos(lon), -math.sin(lat) * math.sin(lon), math.cos(lat))
        n = d - east * gx - north * gt
        n.normalize()
        return self.C + d * m + n * h, n


def _normals(P, out, wrap):
    """Smooth normals of a point grid by central differences; out(i, j) gives the outward side."""
    nv, nc = len(P), len(P[0])
    N = []
    for j in range(nv):
        row = []
        for i in range(nc):
            i0, i1 = ((i - 1) % nc, (i + 1) % nc) if wrap else (max(0, i - 1), min(nc - 1, i + 1))
            n = (P[j][i1] - P[j][i0]).cross(P[min(nv - 1, j + 1)][i] - P[max(0, j - 1)][i])
            o = out(i, j)
            if n.lengthSquared() < 1e-18:
                n = Vec3(o)
            elif n.dot(o) < 0.0:
                n = -n
            n.normalize()
            row.append(n)
        N.append(row)
    return N


def _wrap_pi(a):
    return math.atan2(math.sin(a), math.cos(a))


class _Rng:
    """Tiny deterministic LCG so hair styling is identical every run."""

    def __init__(self, seed):
        self.s = seed & 0x7FFFFFFF

    def __call__(self, a=0.0, b=1.0):
        self.s = (1103515245 * self.s + 12345) & 0x7FFFFFFF
        return a + (b - a) * (self.s / 0x7FFFFFFF)


# ---------------------------------------------------------------------- printed kit (texture painting)
_L, _R, _T, _B, _M, _Q = 0.09, 0.51, 0.91, 0.09, 0.50, 0.12      # stroke centre lines of a 0.6 x 1 digit box
_OCT = [(_L, _B + _Q), (_L, _T - _Q), (_L + _Q, _T), (_R - _Q, _T), (_R, _T - _Q), (_R, _B + _Q), (_R - _Q, _B), (_L + _Q, _B)]
_DIGITS = {
    "0": [(_OCT, True)],
    "1": [([(0.10, 0.74), (0.31, 0.90)], False), ([(0.33, 1.0), (0.33, 0.0)], False)],
    "2": [([(_L, 0.70), (_L, _T - _Q), (_L + _Q, _T), (_R - _Q, _T), (_R, _T - _Q), (_R, 0.60), (_L, 0.27), (_L, _B),
            (0.60, _B)], False)],
    "3": [([(0.02, _T), (_R - _Q, _T), (_R, _T - _Q), (_R, _M + _Q), (_R - _Q, _M), (0.20, _M)], False),
          ([(_R - _Q, _M), (_R, _M - _Q), (_R, _B + _Q), (_R - _Q, _B), (0.02, _B)], False)],
    "4": [([(0.40, 0.0), (0.40, 1.0)], False), ([(0.33, _T), (_L, 0.36), (_L, 0.27), (0.60, 0.27)], False)],
    "5": [([(0.57, _T), (_L, _T), (_L, 0.56), (_R - _Q, 0.56), (_R, 0.56 - _Q), (_R, _B + _Q), (_R - _Q, _B),
            (_L + _Q, _B), (_L, _B + _Q), (_L, 0.27)], False)],
    "6": [([(_R, 0.74), (_R, _T - _Q), (_R - _Q, _T), (_L + _Q, _T), (_L, _T - _Q), (_L, _B + _Q), (_L + _Q, _B),
            (_R - _Q, _B), (_R, _B + _Q), (_R, 0.55 - _Q), (_R - _Q, 0.55), (_L, 0.55)], False)],
    "7": [([(0.02, _T), (_R, _T), (_R, 0.76), (0.22, 0.0)], False)],
    "8": [([(0.12 if x == _L else 0.48 if x == _R else x, 0.5 + 0.5 * y) for x, y in _OCT], True),
          ([(x, 0.04 + 0.55 * y) for x, y in _OCT], True)],
}
_DIGITS["9"] = [([(0.60 - x, 1.0 - y) for x, y in _DIGITS["6"][0][0]], False)]


class _Canvas:
    """Anti-aliased polygon painter on a PNMImage (x right, y down, in pixels)."""

    def __init__(self, w, h, color):
        self.w, self.h = w, h
        self.img = PNMImage(w, h, 3)
        self.img.fill(*color[:3])
        self._ink = {}

    def _solid(self, color):
        ink = self._ink.get(color[:3])
        if ink is None:
            ink = self._ink[color[:3]] = PNMImage(self.w, 1, 3)
            ink.fill(*color[:3])
        return ink

    def poly(self, loops, color, alpha=1.0):
        """Fill closed loops [(x, y) ...] together with the even-odd rule."""
        ink = self._solid(color)
        img, w = self.img, self.w
        edges = []
        for lp in loops:
            for (x0, y0), (x1, y1) in zip(lp, lp[1:] + lp[:1]):
                if y0 != y1:
                    edges.append((x0, y0, x1, y1) if y0 < y1 else (x1, y1, x0, y0))
        if not edges:
            return
        for y in range(max(0, int(min(e[1] for e in edges))), min(self.h, int(max(e[3] for e in edges)) + 1)):
            yc = y + 0.5
            xs = sorted(e[0] + (e[2] - e[0]) * (yc - e[1]) / (e[3] - e[1]) for e in edges if e[1] <= yc < e[3])
            for x0, x1 in zip(xs[::2], xs[1::2]):
                x0, x1 = max(0.0, x0), min(float(w), x1)
                i0, i1 = int(math.ceil(x0)), int(x1)
                if i1 > i0:
                    if alpha >= 1.0:
                        img.copySubImage(ink, i0, y, 0, 0, i1 - i0, 1)
                    else:
                        img.blendSubImage(ink, i0, y, 0, 0, i1 - i0, 1, alpha)
                if i0 - x0 > 0.02:
                    img.blend(i0 - 1, y, color[0], color[1], color[2], (i0 - x0) * alpha)
                if x1 - i1 > 0.02 and i1 < w and i1 >= i0:
                    img.blend(i1, y, color[0], color[1], color[2], (x1 - i1) * alpha)

    def shade(self, y0, y1, color, a0, a1, x0=0, x1=None):
        """Vertical gradient: `color` laid over the rows y0..y1 with opacity a0 -> a1."""
        x1 = self.w if x1 is None else x1
        ink = self._solid(color)
        for y in range(int(y0), int(y1)):
            a = a0 + (a1 - a0) * _sst(y0, y1, y)
            if a > 0.004:
                self.img.blendSubImage(ink, x0, y, 0, 0, x1 - x0, 1, a)

    def stroke(self, path, width, color, closed=False, alpha=1.0):
        """Thick polyline with mitred joints."""
        n = len(path)
        segs = [(path[i], path[(i + 1) % n]) for i in range(n if closed else n - 1)]
        dirs = []
        for (x0, y0), (x1, y1) in segs:
            l = math.hypot(x1 - x0, y1 - y0)
            dirs.append(((x1 - x0) / l, (y1 - y0) / l))
        h = width * 0.5
        side = [[], []]
        for i in range(n):
            a = dirs[i - 1] if (closed or i > 0) else dirs[0]
            b = dirs[i % len(dirs)] if (closed or i < n - 1) else dirs[-1]
            nx, ny = -(a[1] + b[1]), a[0] + b[0]
            k = h * 2.0 / max(0.3, nx * nx + ny * ny)
            for sd, sg in ((0, 1.0), (1, -1.0)):
                side[sd].append((path[i][0] + nx * k * sg, path[i][1] + ny * k * sg))
        if closed:
            self.poly([side[0], side[1]], color, alpha)
        else:
            self.poly([side[0] + side[1][::-1]], color, alpha)

    def number(self, text, cx, y0, h, color, rim=None, rim_w=0.0):
        """Block digits, h pixels tall, centred on cx, top at y0; optional rim colour behind them."""
        adv = 0.70 * h
        x = cx - (adv * len(text) - 0.10 * h) * 0.5
        for col, wd in ((rim, 0.175 * h + 2.0 * rim_w), (color, 0.175 * h)):
            if col is None:
                continue
            for i, c in enumerate(text):
                for path, closed in _DIGITS.get(c, ()):
                    self.stroke([(x + i * adv + px * h, y0 + (1.0 - py) * h) for px, py in path], wd, col, closed)

    def text(self, text, cx, base, size, color):
        """Plain text with the first bold system font found; silently skipped without one."""
        for path in ("C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/msyhbd.ttc",
                     "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
            path = Filename.fromOsSpecific(path)
            if not path.exists():
                continue
            m = PNMTextMaker(path, 0)
            if m.isValid():
                m.setPixelSize(size)
                m.setAlign(PNMTextMaker.ACenter)
                m.setFg(LColor(*color))
                m.generateInto(text, self.img, int(cx), int(base))
                return

    def texture(self, name):
        t = Texture(name)
        t.load(self.img)
        t.setMinfilter(SamplerState.FTLinearMipmapLinear)
        t.setAnisotropicDegree(8)
        return t
