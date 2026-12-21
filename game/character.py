"""Procedurally modelled badminton player with a joint skeleton, two-bone IK for
arms/legs and key-framed stroke animations.

Animation model
---------------
A *pose* is a dict of channels (see BASE).  Arm/racket channels live in CHEST space
(chest origin, +Y = chest forward, +X = right shoulder side, Z = up the spine), leg
channels live in ROOT space (+Y = facing direction).  Clips are lists of (time, pose)
keys which are interpolated with a monotone (overshoot-free) cubic Hermite spline using
time-scaled tangents, so key spacing never produces velocity pops.  Feet automatically
lift while they travel between keys (steps instead of sliding), and a leg that cannot
reach its foot target rises onto the toes instead of snapping straight.

Panda HPR conventions used below: H>0 turns left, P<0 leans an upright torso forward,
R<0 tilts an upright torso to the left (right shoulder up).
"""
import math
from panda3d.core import (NodePath, Vec3, Point3, Quat, Mat3, TextNode,
                          GeomVertexFormat, GeomVertexData, GeomVertexWriter,
                          Geom, GeomTriangles, GeomNode)
from . import meshes as M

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

THIGH, SHIN = 0.425, 0.415
UPPER, FORE = 0.29, 0.25
HIP_H = 0.95
ANKLE_H = 0.085
SHOULDER = Vec3(0.178, 0, 0.20)      # right shoulder in chest space (left = mirrored)


def V(*a):
    return Vec3(*a)


def _norm(v):
    v = Vec3(v)
    if v.lengthSquared() < 1e-9:
        return Vec3(0, 0, 1)
    v.normalize()
    return v


def basis_quat(x, y, z):
    m = Mat3(x.x, x.y, x.z, y.x, y.y, y.z, z.x, z.y, z.z)
    q = Quat()
    q.setFromMatrix(m)
    return q


def two_bone(start, target, pole, l1, l2):
    """Return (upper_quat, lower_pitch_deg, elbow_pos) in the parent space of `start`.
    The bone hangs along local -Z; the lower bone bends about local X (positive P)."""
    d = target - start
    dist = d.length()
    dist = max(0.02, min(dist, (l1 + l2) * 0.999))
    dh = _norm(d)
    a = (l1 * l1 - l2 * l2 + dist * dist) / (2 * dist)
    h = math.sqrt(max(l1 * l1 - a * a, 0.0))
    pp = pole - dh * pole.dot(dh)
    if pp.lengthSquared() < 1e-8:
        pp = Vec3(0, 1, 0) - dh * dh.y
    pp = _norm(pp)
    elbow = start + dh * a + pp * h
    tgt = start + dh * dist
    z = _norm(-(elbow - start))
    w = tgt - elbow
    y = w - z * w.dot(z)
    if y.lengthSquared() < 1e-8:
        y = -pp
    y = _norm(y)
    x = _norm(y.cross(z))
    y = z.cross(x)
    q = basis_quat(x, y, z)
    lower_dir = _norm(tgt - elbow)
    cosang = max(-1.0, min(1.0, (-z).dot(lower_dir)))
    ang = math.degrees(math.acos(cosang))
    return q, ang, elbow


# ====================================================================== poses
# Channels
#   pelvis/spine/chest/head : (H, P, R) degrees, each relative to its parent
#   hR / hL : wrist target in chest space        eR / eL : elbow pole (direction the elbow points)
#   rD : racket direction (handle -> head) in chest space;  rU : racket face normal
#   fR / fL : foot offsets in root space (from the neutral +-0.15 m stance)
#   yR / yL : foot yaw in degrees (root space, + = toes turned left)
#   hp : pelvis translation in root space (weight shift), drop = hip lowering, jump = lift
#
# Key poses are authored with the arm/racket targets in ROOT space (where the contact
# point matters) via W(...), which converts them to chest space for the pose's torso.

def pose(_base=None, **kw):
    p = dict(_base if _base is not None else BASE)
    p.update(kw)
    return p


_PR = NodePath("pose_probe")
_PH = _PR.attachNewNode("hips")
_PS = _PH.attachNewNode("spine"); _PS.setZ(0.09)
_PC = _PS.attachNewNode("chest"); _PC.setZ(0.22)


def _probe(p):
    hp = Vec3(*p["hp"])
    _PH.setPos(hp.x, hp.y, HIP_H - p["drop"])
    _PH.setHpr(*tuple(p["pelvis"]))
    _PS.setHpr(*tuple(p["spine"]))
    _PC.setHpr(*tuple(p["chest"]))
    return _PC


def W(_base=None, **kw):
    """Like pose(), but hR/hL (points) and eR/eL/rD/rU (directions) are given in ROOT space."""
    root_keys = {k: kw.pop(k) for k in ("hR", "hL", "eR", "eL", "rD", "rU") if k in kw}
    p = pose(_base, **kw)
    ch = _probe(p)
    for k, v in root_keys.items():
        if k in ("hR", "hL"):
            p[k] = Vec3(ch.getRelativePoint(_PR, Point3(*v)))
        else:
            p[k] = Vec3(ch.getRelativeVector(_PR, Vec3(*v)))
    return p


def root_of(p, k):
    """Inverse of W for inspection: channel k of pose p expressed in root space."""
    ch = _probe(p)
    if k in ("hR", "hL"):
        return Vec3(_PR.getRelativePoint(ch, Point3(*p[k])))
    return Vec3(_PR.getRelativeVector(ch, Vec3(*p[k])))


_BASE0 = dict(pelvis=(0, -10, 0), spine=(0, -4, 0), chest=(0, -4, 0), head=(0, 10, 0),
              hR=V(0, 0, 0), eR=V(0, 0, 0), rD=V(0, 0, 1), rU=V(0, 1, 0), hL=V(0, 0, 0), eL=V(0, 0, 0),
              fR=V(0.08, -0.06, 0), fL=V(-0.08, 0.06, 0), yR=-14.0, yL=10.0,
              hp=V(0, 0, 0), drop=0.15, jump=0.0)
BASE = _BASE0
# athletic ready stance: knees bent, racket up in front of the chest
BASE = W(_BASE0, hR=V(0.30, 0.36, 1.18), eR=V(1, -0.2, -0.9), rD=V(0.10, 0.25, 1), rU=V(0, 1, 0),
         hL=V(-0.27, 0.30, 1.10), eL=V(-1, -0.3, -1))

READY = pose()
RELAX = W(pelvis=(0, -3, 0), spine=(0, -1, 0), chest=(0, 0, 0), head=(0, 2, 0),
          hR=V(0.25, 0.14, 0.95), eR=V(1, -0.6, -0.4), rD=V(0.25, 0.85, -0.35), rU=V(0, 0, 1),
          hL=V(-0.24, 0.06, 0.92), eL=V(-1, -0.6, -0.3), fR=V(0.0, 0.0, 0), fL=V(0.0, 0.0, 0),
          drop=0.03)

# ---------------------------------------------------------------- overhead forehand
# side-on stance: right foot back, left shoulder pointing at the net
_SIDE = dict(fR=V(-0.06, -0.34, 0), fL=V(0.04, 0.20, 0), yR=-80.0, yL=-35.0)
OH_PREP = W(pelvis=(-45, -4, 0), spine=(-12, -2, 0), chest=(-16, 0, -4), head=(48, 6, 0),
            hR=V(0.30, -0.05, 1.55), eR=V(0.6, -0.6, -0.5), rD=V(0.20, -0.05, 1), rU=V(1, 0, 0),
            hL=V(-0.10, 0.36, 1.68), eL=V(-1, 0.2, -0.6), hp=V(0.0, -0.08, 0), drop=0.13, **_SIDE)
# trophy: racket arm like a waiter (elbow at shoulder height), free arm pointing at the shuttle,
# weight on the back foot, slight backward arch
OH_TROPHY = W(OH_PREP, pelvis=(-58, 2, 2), spine=(-14, 2, 0), chest=(-14, 6, -8), head=(66, 10, 6),
              hR=V(0.18, -0.42, 1.72), eR=V(1, -0.6, -0.2), rD=V(0.15, -0.35, 1), rU=V(1, 0, 0),
              hL=V(-0.05, 0.42, 1.98), eL=V(-1, 0.3, -0.4), hp=V(0.03, -0.14, 0), drop=0.11)
# racket falls back behind the head (pointing backward) on its way into the drop
OH_FALL = W(OH_TROPHY, pelvis=(-50, 1, 2), spine=(-12, 2, 0), chest=(-12, 7, -10), head=(58, 11, 7),
            hR=V(0.16, -0.46, 1.60), eR=V(1, 0.1, -0.2), rD=V(0.20, -0.95, 0.05), rU=V(1, 0, 0),
            hL=V(-0.08, 0.42, 1.86), drop=0.10)
# racket drop ("back scratch"): hips open ahead of chest (x-factor kinetic chain), elbow leads high
OH_LOAD = W(OH_TROPHY, pelvis=(-36, 0, 2), spine=(-10, 2, 0), chest=(-12, 8, -12), head=(46, 12, 8),
            hR=V(0.14, -0.42, 1.50), eR=V(0.5, 0.6, 0.9), rD=V(0.05, -0.35, -1), rU=V(1, 0, 0),
            hL=V(-0.12, 0.40, 1.70), eL=V(-1, 0.2, -0.5), hp=V(0.03, -0.12, 0), drop=0.08)
# racket head whips up behind the shoulder, edge first, chest lagging hips for elastic whip
OH_WHIP = W(OH_LOAD, pelvis=(-22, -2, 0), spine=(-6, 0, 0), chest=(-6, 4, -12), head=(30, 12, 6),
            hR=V(0.20, -0.04, 1.92), eR=V(0.5, 0.5, 1), rD=V(0.35, -0.85, 0.35), rU=V(1, 0, 0),
            hL=V(-0.22, 0.30, 1.30), eL=V(-1, 0.0, -0.6), hp=V(0.02, -0.06, 0), drop=0.04)
# contact: full extension, racket above and slightly in front of the right shoulder
OH_CLEAR = W(OH_LOAD, pelvis=(-16, -4, 0), spine=(-4, -2, 0), chest=(0, -2, -12), head=(14, 16, 4),
             hR=V(0.19, 0.10, 2.06), eR=V(1, 0.3, 0.1), rD=V(0.03, 0.33, 1), rU=V(0, 1, -0.3),
             hL=V(-0.30, 0.18, 1.08), eL=V(-1, -0.4, -0.6), hp=V(0.02, -0.02, 0), drop=0.0)
OH_DROP = W(OH_CLEAR, hR=V(0.19, 0.16, 2.05), rD=V(0.02, 0.58, 1), rU=V(0, 1, -0.6))
OH_SMASH = W(OH_CLEAR, pelvis=(-10, -10, 0), spine=(-2, -4, 0), chest=(2, -4, -10), head=(8, 6, 2),
             hR=V(0.19, 0.26, 2.00), eR=V(1, 0.3, 0.1), rD=V(0.0, 0.95, 0.75), rU=V(0, 0.8, -1),
             hL=V(-0.30, 0.14, 1.00))
# follow-through with pronation: racket travels forward then down across the body
OH_F1 = W(pelvis=(4, -10, 0), spine=(2, -4, 0), chest=(8, -6, -4), head=(0, 10, 0),
          hR=V(0.10, 0.50, 1.55), eR=V(1, 0.0, -0.3), rD=V(-0.15, 0.95, -0.15), rU=V(0.7, 0.5, -0.3),
          hL=V(-0.32, 0.0, 1.00), eL=V(-1, -0.3, -0.5),
          fR=V(0.02, -0.10, 0), fL=V(-0.02, 0.02, 0), yR=-40.0, yL=-15.0, hp=V(0.0, 0.04, 0), drop=0.10)
OH_FOLLOW = W(OH_F1, pelvis=(16, -14, 0), spine=(6, -6, 0), chest=(14, -10, 4), head=(-8, 8, 0),
              hR=V(-0.16, 0.42, 1.08), eR=V(1, -0.2, -0.4), rD=V(-0.55, 0.35, -0.75), rU=V(0.3, 0.3, 1),
              hL=V(-0.36, -0.10, 0.98),
              fR=V(0.04, 0.12, 0), fL=V(-0.04, -0.12, 0), yR=-20.0, yL=-5.0, hp=V(0.0, 0.08, 0), drop=0.16)
OH_FOLLOW2 = W(OH_FOLLOW, pelvis=(8, -10, 0), chest=(6, -6, 2), head=(-2, 8, 0),
               hR=V(-0.02, 0.38, 1.02), rD=V(-0.30, 0.85, -0.35), rU=V(0, 0, 1), drop=0.15)
SM_F1 = W(OH_F1, pelvis=(4, -16, 0), spine=(2, -8, 0), chest=(8, -12, -4), head=(0, 14, 0),
          hR=V(0.10, 0.55, 1.35), rD=V(-0.10, 0.80, -0.60), rU=V(0.7, 0.3, -0.6), drop=0.14)
SM_FOLLOW = W(OH_FOLLOW, pelvis=(18, -24, 0), spine=(6, -10, 0), chest=(16, -18, 4), head=(-6, 16, 0),
              hR=V(-0.14, 0.42, 0.86), rD=V(-0.40, 0.30, -0.88), drop=0.21)
SM_FOLLOW2 = W(SM_FOLLOW, pelvis=(8, -16, 0), chest=(8, -10, 2), hR=V(-0.02, 0.40, 0.95),
               rD=V(-0.30, 0.85, -0.40), rU=V(0, 0, 1), drop=0.18)
DROP_FOLLOW = W(OH_F1, pelvis=(0, -10, 0), spine=(0, -4, 0), chest=(4, -6, -4), head=(0, 10, 0),
                hR=V(0.14, 0.48, 1.62), eR=V(1, -0.1, -0.4), rD=V(0.0, 0.95, 0.05), rU=V(0.4, 0, -1),
                drop=0.12)
DROP_FOLLOW2 = W(DROP_FOLLOW, hR=V(0.18, 0.44, 1.40), rD=V(0.05, 0.85, 0.45), rU=V(1, 0, -0.2), drop=0.14)
# jump smash: grounded deep explosive coil -> continuous airborne bow-arch -> scissor-kick smash -> cushioned land
JS_COIL = W(pelvis=(-50, -14, 2), spine=(-10, -6, 0), chest=(-14, -4, -4), head=(58, 22, 2),
            hR=V(0.28, -0.14, 1.32), eR=V(0.8, -0.6, -0.4), rD=V(0.22, -0.25, 0.95), rU=V(1, 0, 0),
            hL=V(-0.22, 0.44, 1.24), eL=V(-1.0, -0.2, -0.8),
            fR=V(-0.04, -0.30, 0.0), fL=V(0.05, 0.18, 0.0), yR=-72.0, yL=-30.0,
            hp=V(0.02, -0.06, 0.0), drop=0.32)
JS_LAUNCH = W(pelvis=(-54, -4, 2), spine=(-12, 2, 0), chest=(-14, 4, -6), head=(60, 14, 4),
              hR=V(0.22, -0.34, 1.68), eR=V(1.0, -0.5, -0.2), rD=V(0.18, -0.32, 0.95), rU=V(1, 0, 0),
              hL=V(-0.04, 0.42, 1.88), eL=V(-1, 0.3, -0.4),
              fR=V(-0.04, -0.26, 0.01), fL=V(0.04, 0.16, 0.01), yR=-68.0, yL=-28.0,
              hp=V(0.02, -0.06, 0.0), drop=0.09)
JS_ARCH = W(pelvis=(-58, 8, 4), spine=(-14, 8, 0), chest=(-14, 14, -10), head=(64, 6, 8),
            hR=V(0.16, -0.46, 1.72), eR=V(1.0, -0.2, 0.0), rD=V(0.18, -0.88, 0.30), rU=V(1, 0, 0),
            hL=V(-0.04, 0.44, 2.04), eL=V(-1, 0.3, -0.3),
            fR=V(-0.04, -0.38, 0.24), fL=V(0.04, -0.14, 0.18), yR=-76.0, yL=-36.0,
            hp=V(0.03, -0.12, 0.0), drop=0.05)
JS_LOAD = W(pelvis=(-42, 4, 2), spine=(-10, 4, 0), chest=(-10, 10, -12), head=(48, 10, 8),
            hR=V(0.14, -0.42, 1.54), eR=V(0.5, 0.6, 0.9), rD=V(0.06, -0.38, -0.98), rU=V(1, 0, 0),
            hL=V(-0.14, 0.38, 1.72), eL=V(-1, 0.2, -0.5),
            fR=V(-0.04, -0.36, 0.34), fL=V(0.04, 0.14, 0.22), yR=-68.0, yL=-30.0,
            hp=V(0.02, -0.10, 0.0), drop=0.04)
JS_WHIP = W(pelvis=(-22, -4, 0), spine=(-4, -2, 0), chest=(-4, 0, -12), head=(26, 12, 6),
            hR=V(0.20, -0.02, 1.94), eR=V(0.5, 0.5, 1.0), rD=V(0.32, -0.82, 0.40), rU=V(1, 0, 0),
            hL=V(-0.24, 0.24, 1.26), eL=V(-1, 0.0, -0.6),
            fR=V(-0.01, -0.20, 0.32), fL=V(0.01, 0.14, 0.24), yR=-48.0, yL=-24.0,
            hp=V(0.02, -0.04, 0.0), drop=0.02)
JS_HIT = W(pelvis=(-6, -12, 0), spine=(0, -6, 0), chest=(4, -6, -10), head=(4, 8, 2),
           hR=V(0.19, 0.28, 2.02), eR=V(1.0, 0.3, 0.1), rD=V(0.0, 0.92, 0.78), rU=V(0, 0.8, -1),
           hL=V(-0.32, 0.10, 0.98), eL=V(-1, -0.4, -0.6),
           fR=V(0.02, -0.02, 0.26), fL=V(-0.02, 0.04, 0.24), yR=-32.0, yL=-16.0,
           hp=V(0.01, 0.02, 0.0), drop=0.0)
JS_F1 = W(pelvis=(12, -16, 0), spine=(4, -8, 0), chest=(10, -12, -4), head=(-4, 14, 0),
          hR=V(0.08, 0.54, 1.36), eR=V(1.0, 0.0, -0.3), rD=V(-0.14, 0.78, -0.62), rU=V(0.7, 0.3, -0.6),
          hL=V(-0.34, -0.06, 0.98), eL=V(-1, -0.3, -0.5),
          fR=V(0.04, 0.22, 0.22), fL=V(-0.04, -0.24, 0.20), yR=-18.0, yL=-8.0,
          hp=V(0.0, 0.06, 0.0), drop=0.06)
JS_FOLLOW = W(pelvis=(16, -20, 0), spine=(6, -8, 0), chest=(14, -14, 4), head=(-6, 14, 0),
              hR=V(-0.14, 0.42, 0.92), eR=V(1.0, -0.2, -0.4), rD=V(-0.38, 0.34, -0.86), rU=V(0.3, 0.3, 1),
              hL=V(-0.36, -0.10, 0.98), eL=V(-1, -0.3, -0.5),
              fR=V(0.06, 0.20, 0.12), fL=V(-0.06, -0.18, 0.02), yR=-14.0, yL=4.0,
              hp=V(0.0, 0.08, 0.0), drop=0.14)
JS_LAND = W(pelvis=(6, -18, 0), spine=(2, -6, 0), chest=(6, -10, 2), head=(-2, 16, 0),
            hR=V(0.04, 0.40, 1.00), eR=V(1.0, -0.2, -0.5), rD=V(-0.18, 0.80, -0.25), rU=V(0, 0, 1),
            hL=V(-0.30, 0.10, 0.98), eL=V(-1, -0.3, -0.7),
            fR=V(0.08, 0.14, 0.0), fL=V(-0.08, -0.14, 0.0), yR=-16.0, yL=8.0,
            hp=V(0.0, 0.04, 0.0), drop=0.28)
JS_PREP = JS_COIL

# ---------------------------------------------------------------- overhead backhand (back to the net)
_BH_FEET = dict(fR=V(-0.42, -0.40, 0), fL=V(0.08, 0.10, 0), yR=120.0, yL=55.0, hp=V(-0.12, -0.14, 0))
# pivot: racket comes across in front of the chest to the backhand side
BH_PIVOT = W(pelvis=(45, -8, 0), spine=(8, -4, 0), chest=(10, -6, 0), head=(-30, 8, 0),
             hR=V(-0.12, 0.30, 1.24), eR=V(0.4, 0.4, -0.8), rD=V(-0.85, 0.20, 0.45), rU=V(0, 1, 0.2),
             hL=V(-0.20, 0.10, 1.02), eL=V(-1, -0.6, -0.4),
             fR=V(-0.18, -0.16, 0.0), fL=V(0.03, 0.08, 0), yR=55.0, yL=25.0, hp=V(-0.06, -0.06, 0), drop=0.15)
BH_TURN = W(pelvis=(85, -6, 0), spine=(16, -4, 0), chest=(20, -6, 0), head=(-60, 10, 0),
            hR=V(-0.30, -0.22, 1.22), eR=V(-0.5, -0.4, 0.5), rD=V(-0.50, 0.10, -0.85), rU=V(-0.8, -0.6, 0),
            hL=V(0.02, -0.10, 1.05), eL=V(0.3, -1, -0.4), drop=0.16, **_BH_FEET)
BH_LOAD = W(BH_TURN, pelvis=(100, -6, 0), spine=(18, -4, 0), chest=(22, -4, 6), head=(-78, 16, 0),
            hR=V(-0.30, -0.30, 1.40), eR=V(-0.5, -0.3, 1), rD=V(-0.20, 0.0, -1), rU=V(-0.8, -0.6, 0),
            drop=0.10)
BH_WHIP = W(BH_LOAD, pelvis=(100, -4, 0), chest=(22, 0, 8),
            hR=V(-0.30, -0.06, 1.86), eR=V(-0.4, 0.2, 1), rD=V(-0.80, -0.40, 0.10), rU=V(-0.5, 0.3, 0.8),
            drop=0.06)
BH_HIGH = W(BH_LOAD, pelvis=(98, -2, 0), spine=(14, -2, 0), chest=(20, 4, 10), head=(-76, 26, 0),
            hR=V(-0.36, 0.08, 1.98), eR=V(-0.3, 0.5, 0.6), rD=V(-0.25, 0.30, 1), rU=V(0, 1, -0.3),
            hL=V(0.06, -0.06, 1.00), drop=0.04)
BH_HIGH_F = W(BH_HIGH, hR=V(-0.36, 0.14, 1.96), rD=V(-0.20, 0.90, 0.40), rU=V(0, 0.4, -1), drop=0.08)
# elbow poles of the backhand windup, given in chest space (elbow leads forward, then up)
BH_PIVOT["eR"] = V(0.3, 1, -0.6)
BH_TURN["eR"] = V(0.0, 1, 0.3)
BH_LOAD["eR"] = V(-0.1, 0.7, 0.8)
BH_WHIP["eR"] = V(-0.2, 0.4, 1)
BH_DOWN = W(BH_HIGH_F, pelvis=(80, -6, 0), chest=(16, -2, 4), head=(-56, 14, 0),
            hR=V(-0.30, 0.20, 1.50), eR=V(-0.2, 0.8, -0.2), rD=V(-0.30, 0.80, 0.50), rU=V(0, 0.5, -1),
            fR=V(-0.36, -0.34, 0), yR=105.0, drop=0.12)
BH_RECOVER = W(READY, pelvis=(40, -8, 0), chest=(10, -4, 0), head=(-20, 8, 0),
               hR=V(-0.05, 0.40, 1.30), eR=V(0.8, 0.3, -0.6), rD=V(-0.2, 0.6, 1), rU=V(0, 1, 0),
               fR=V(-0.20, -0.20, 0), fL=V(0.02, 0.08, 0), yR=60.0, yL=20.0, hp=V(-0.06, -0.08, 0),
               drop=0.15)

# ---------------------------------------------------------------- forehand lunge family (front right)
LUNGE = dict(pelvis=(-24, -24, 4), spine=(-4, -10, 0), chest=(-6, -10, 0), head=(20, 30, 0),
             fR=V(0.12, 0.80, 0), fL=V(-0.03, -0.42, 0), yR=-22.0, yL=-60.0,
             hp=V(0.06, 0.26, 0), drop=0.36)
LUNGE_STEP = dict(pelvis=(-20, -18, 2), spine=(-4, -6, 0), chest=(-6, -6, 0), head=(16, 20, 0),
                  fR=V(0.10, 0.50, 0.0), fL=V(-0.03, -0.30, 0), yR=-20.0, yL=-45.0,
                  hp=V(0.04, 0.16, 0), drop=0.24)
_LH = dict(hL=V(-0.42, 0.0, 0.88), eL=V(-1, -0.2, -0.6))
UF_PREP = W(READY, hR=V(0.46, 0.36, 1.12), eR=V(1, -0.6, -0.5), rD=V(0.45, -0.45, 0.80), rU=V(0, -0.3, 1),
            **dict(LUNGE_STEP, hL=V(-0.40, 0.10, 0.98), eL=V(-1, -0.2, -0.6)))
UF_LOAD = W(READY, hR=V(0.44, 0.56, 0.84), eR=V(1, -0.5, -0.6), rD=V(0.97, -0.10, -0.20), rU=V(0, -0.2, 1),
            **dict(LUNGE, **_LH))
UF_LIFT = W(READY, hR=V(0.34, 0.74, 0.72), eR=V(1, -0.2, -0.8), rD=V(0.25, 0.80, -0.50), rU=V(0, 0.5, 1),
            **dict(LUNGE, **_LH))
UF_LIFT_F = W(READY, hR=V(0.26, 0.76, 1.08), eR=V(1, -0.3, -0.6), rD=V(0.0, 0.65, 0.75), rU=V(0, 1, -0.3),
              **dict(LUNGE, **dict(_LH, drop=0.33, chest=(2, -8, 0))))
UF_RECOVER = W(UF_LIFT_F, hR=V(0.30, 0.55, 1.15), rD=V(0.1, 0.4, 1), **dict(LUNGE_STEP, hL=V(-0.36, 0.10, 1.0)))
UF_NET_P = W(READY, hR=V(0.40, 0.55, 1.02), eR=V(1, -0.3, -0.7), rD=V(0.30, 0.70, 0.65), rU=V(0, -0.4, 1),
             **dict(LUNGE_STEP, hL=V(-0.40, 0.10, 0.98), eL=V(-1, -0.2, -0.6)))
UF_NET_L = W(READY, hR=V(0.36, 0.62, 0.82), eR=V(1, -0.3, -0.8), rD=V(0.25, 0.95, 0.10), rU=V(0, -0.2, 1),
             **dict(LUNGE, **_LH))
UF_NET = W(UF_NET_L, hR=V(0.35, 0.66, 0.82), rD=V(0.22, 0.97, 0.0), rU=V(0, -0.1, 1))
UF_NET_F = W(UF_NET_L, hR=V(0.34, 0.70, 0.86), rD=V(0.15, 0.90, 0.35), rU=V(0, -0.2, 1), drop=0.35)
UF_NET_R = W(UF_NET_F, hR=V(0.32, 0.55, 1.10), rD=V(0.1, 0.5, 1), **dict(LUNGE_STEP, hL=V(-0.36, 0.10, 1.0)))

# ---------------------------------------------------------------- backhand lunge (front left)
LUNGE_B = dict(pelvis=(34, -22, -4), spine=(8, -10, 0), chest=(14, -10, 0), head=(-26, 28, 0),
               fR=V(-0.44, 0.70, 0), fL=V(0.10, -0.38, 0), yR=32.0, yL=-10.0,
               hp=V(-0.14, 0.22, 0), drop=0.34)
LUNGE_B_STEP = dict(pelvis=(28, -16, -2), spine=(6, -6, 0), chest=(12, -6, 0), head=(-20, 18, 0),
                    fR=V(-0.30, 0.44, 0.0), fL=V(0.08, -0.26, 0), yR=28.0, yL=-10.0,
                    hp=V(-0.10, 0.14, 0), drop=0.22)
_LHB = dict(hL=V(-0.10, -0.25, 0.92), eL=V(-0.6, -0.6, -0.6))
UB_PREP = W(READY, hR=V(-0.16, 0.42, 1.08), eR=V(0.2, 0.7, 0.5), rD=V(-0.82, 0.05, 0.58), rU=V(0, 0.3, 1),
            **dict(LUNGE_B_STEP, hL=V(-0.20, -0.10, 1.0), eL=V(-1, -0.4, -0.6)))
UB_LOAD = W(READY, hR=V(-0.28, 0.54, 0.90), eR=V(-0.2, 0.7, 0.5), rD=V(-0.95, -0.15, -0.25), rU=V(0, 0.3, 1),
            **dict(LUNGE_B, **_LHB))
UB_HIT = W(READY, hR=V(-0.30, 0.70, 0.72), eR=V(-0.1, 0.6, 0.6), rD=V(-0.30, 0.80, -0.50), rU=V(-0.2, 0.5, 1),
           **dict(LUNGE_B, **_LHB))
UB_FOLLOW = W(READY, hR=V(-0.24, 0.74, 1.04), eR=V(-0.2, 0.5, 0.6), rD=V(-0.10, 0.60, 0.80), rU=V(0, 1, -0.2),
              **dict(LUNGE_B, **dict(_LHB, drop=0.31)))
UB_RECOVER = W(UB_FOLLOW, hR=V(-0.10, 0.50, 1.15), rD=V(0.0, 0.4, 1), eR=V(0.4, 0.8, -0.2), **dict(LUNGE_B_STEP, hL=V(-0.25, 0.0, 1.0)))

# ---------------------------------------------------------------- drives (flat, chest height)
_FD = dict(fR=V(0.24, 0.06, 0), fL=V(-0.04, 0.02, 0), yR=-55.0, yL=-10.0, hp=V(0.08, 0, 0), drop=0.18)
FD_PREP = W(pelvis=(-40, -8, 0), spine=(-8, -2, 0), chest=(-20, -4, 0), head=(50, 8, 0),
            hR=V(0.46, 0.06, 1.32), eR=V(0.6, -0.6, -0.6), rD=V(0.35, -0.85, 0.35), rU=V(0, 0, 1),
            hL=V(-0.20, 0.40, 1.15), eL=V(-1, -0.3, -0.6), **_FD)
FD_LOAD = W(FD_PREP, pelvis=(-34, -8, 0), chest=(-16, -4, 0),
            hR=V(0.48, 0.10, 1.26), rD=V(0.55, -0.80, -0.15), rU=V(0, 0, 1))
FD_WHIP = W(FD_PREP, pelvis=(-20, -8, 0), chest=(-8, -4, 0),
            hR=V(0.48, 0.22, 1.23), rD=V(0.97, 0.05, -0.05), rU=V(0, 1, 0))
FD_HIT = W(FD_PREP, pelvis=(-8, -8, 0), spine=(-2, -2, 0), chest=(0, -4, 0), head=(24, 8, 0),
           hR=V(0.44, 0.30, 1.22), eR=V(1, -0.3, -0.7), rD=V(0.62, 0.78, 0.08), rU=V(-0.6, 1, 0),
           hL=V(-0.30, 0.20, 1.02))
FD_FOLLOW = W(FD_HIT, pelvis=(10, -8, 0), chest=(14, -4, 0), head=(4, 8, 0),
              hR=V(0.02, 0.46, 1.24), eR=V(1, -0.2, -0.6), rD=V(-0.60, 0.78, 0.15), rU=V(0, 0.2, 1))
FD_RECOVER = W(FD_FOLLOW, pelvis=(4, -9, 0), chest=(4, -4, 0), head=(2, 9, 0),
               hR=V(0.18, 0.42, 1.20), rD=V(-0.18, 0.65, 0.72), rU=V(0, 0.8, 0.6), drop=0.16)
_BD = dict(fR=V(-0.32, 0.26, 0), fL=V(0.04, -0.06, 0), yR=40.0, yL=0.0, hp=V(-0.08, 0.06, 0), drop=0.18)
BD_PREP = W(pelvis=(34, -8, 0), spine=(8, -2, 0), chest=(22, -4, 0), head=(-50, 8, 0),
            hR=V(-0.22, 0.32, 1.30), eR=V(0.2, 0.8, 0.4), rD=V(-0.72, -0.55, 0.42), rU=V(0, 0, 1),
            hL=V(-0.30, -0.04, 1.0), eL=V(-1, -0.4, -0.5), **_BD)
BD_LOAD = W(BD_PREP, hR=V(-0.22, 0.28, 1.27), rD=V(-0.62, -0.78, 0.0))
BD_WHIP = W(BD_PREP, pelvis=(24, -8, 0), chest=(12, -4, 0),
            hR=V(-0.28, 0.32, 1.24), rD=V(-0.97, 0.10, 0.0), rU=V(0, 1, 0))
BD_HIT = W(BD_PREP, pelvis=(12, -8, 0), spine=(2, -2, 0), chest=(0, -4, 0), head=(-20, 8, 0),
           hR=V(-0.30, 0.38, 1.22), eR=V(0.0, 0.8, 0.3), rD=V(-0.72, 0.68, 0.10), rU=V(0.6, 1, 0))
BD_FOLLOW = W(BD_HIT, pelvis=(0, -8, 0), chest=(-12, -4, 0), head=(-6, 8, 0),
              hR=V(0.0, 0.50, 1.28), eR=V(0.4, 0.6, -0.2), rD=V(0.30, 0.90, 0.25), rU=V(0, 0, 1))
BD_RECOVER = W(BD_FOLLOW, pelvis=(0, -9, 0), chest=(-4, -4, 0), head=(-2, 9, 0),
               hR=V(0.18, 0.42, 1.22), eR=V(0.8, 0.1, -0.6), rD=V(0.18, 0.60, 0.78), rU=V(0, 0.8, 0.4), drop=0.16)

# ---------------------------------------------------------------- serves
# forehand high serve: side-on, left hand holds the shuttle out in front, racket cocked behind
_SV = dict(fR=V(0.02, -0.26, 0), fL=V(-0.04, 0.22, 0), yR=-60.0, yL=-20.0)
SV_SET = W(pelvis=(-32, -8, 0), spine=(-6, -2, 0), chest=(-10, -6, 0), head=(36, 8, 0),
           hR=V(0.42, -0.12, 1.20), eR=V(1, -0.5, -0.6), rD=V(0.30, -0.35, 0.90), rU=V(0, 1, 0),
           hL=V(0.14, 0.44, 1.18), eL=V(-1, -0.3, -0.7), hp=V(0, -0.04, 0), drop=0.12, **_SV)
SV_BACK = W(SV_SET, pelvis=(-40, -6, 0), chest=(-14, -4, 0),
            hR=V(0.42, -0.30, 1.24), eR=V(1, -0.6, -0.3), rD=V(0.30, -0.85, 0.40), rU=V(0, 0, 1),
            hL=V(0.16, 0.46, 1.16), hp=V(0, -0.08, 0))
SV_LOAD = W(SV_BACK, pelvis=(-30, -8, 0), chest=(-8, -6, 0),
            hR=V(0.38, -0.12, 0.96), rD=V(0.30, -0.60, -0.75), rU=V(0, 0, 1),
            hL=V(0.22, 0.56, 1.04), hp=V(0, -0.02, 0))
SV_WHIP = W(SV_LOAD, pelvis=(-20, -9, 0), chest=(-4, -7, 0),
            hR=V(0.32, 0.0, 0.98), rD=V(0.30, -0.25, -0.92), rU=V(0, 1, 0),
            hL=V(0.22, 0.62, 1.02), hp=V(0, 0.02, 0))
SV_HIT = W(SV_SET, pelvis=(-10, -10, 0), spine=(-2, -4, 0), chest=(0, -8, 0), head=(16, 12, 0),
           hR=V(0.28, 0.12, 0.97), eR=V(1, -0.1, -0.6), rD=V(0.10, 0.95, -0.15), rU=V(0, 0.4, 1),
           hL=V(0.18, 0.64, 1.02), hp=V(0, 0.06, 0))
SV_F1 = W(SV_HIT, pelvis=(0, -9, 0), chest=(8, -6, 0), head=(6, 10, 0),
          hR=V(0.20, 0.45, 1.18), rD=V(0.0, 0.75, 0.65), rU=V(0, 1, 0),
          hL=V(-0.20, 0.30, 1.00), hp=V(0, 0.08, 0))
SV_FOLLOW = W(SV_HIT, pelvis=(10, -8, 0), spine=(2, -2, 0), chest=(16, -4, 0), head=(0, 8, 0),
              hR=V(-0.12, 0.34, 1.62), eR=V(1, -0.3, -0.3), rD=V(-0.30, 0.10, 0.95), rU=V(0, 1, 0),
              hL=V(-0.32, 0.0, 1.0), hp=V(0, 0.10, 0), fR=V(0.02, -0.14, 0))
# backhand short serve: square stance, right foot forward, racket head down in front of the waist,
# shuttle held by its feathers in front of the racket face
_SS = dict(fR=V(0.0, 0.20, 0), fL=V(-0.02, -0.14, 0), yR=-5.0, yL=25.0, hp=V(0, 0.04, 0), drop=0.14)
SS_SET = W(pelvis=(0, -16, 0), spine=(0, -6, 0), chest=(4, -8, 0), head=(0, 18, 0),
           hR=V(0.06, 0.26, 1.24), eR=V(1, 0.4, 0.3), rD=V(-0.45, 0.40, -0.80), rU=V(0, 1, 0.3),
           hL=V(-0.24, 0.54, 0.92), eL=V(-1, -0.3, -0.6), **_SS)
SS_LOAD = W(SS_SET, hR=V(0.06, 0.22, 1.24), rD=V(-0.50, 0.30, -0.82))
SS_HIT = W(SS_SET, hR=V(0.06, 0.32, 1.25), rD=V(-0.40, 0.52, -0.76), hL=V(-0.30, 0.46, 0.90))
SS_UP = W(SS_SET, hR=V(0.14, 0.40, 1.24), eR=V(1, 0.0, -0.6), rD=V(-0.10, 0.90, 0.40), rU=V(0, 0, 1),
          hL=V(-0.30, 0.12, 1.0), drop=0.15)
SS_FOLLOW = W(SS_SET, hR=V(0.06, 0.38, 1.27), rD=V(-0.32, 0.70, -0.62), hL=V(-0.34, 0.22, 0.98))

# ---------------------------------------------------------------- celebrations
CHEER = W(pelvis=(0, -2, 0), spine=(0, 2, 0), chest=(0, 6, 0), head=(0, 20, 0),
          hR=V(0.30, 0.10, 2.00), eR=V(1, 0, -0.3), rD=V(0.2, 0.1, 1), rU=V(0, 1, 0),
          hL=V(-0.28, 0.24, 1.22), eL=V(-1, -0.3, -1),
          fR=V(0.02, 0.0, 0), fL=V(-0.02, 0.0, 0), drop=0.05)
CHEER_PUMP = W(CHEER, hR=V(0.30, 0.14, 1.92), hL=V(-0.24, 0.30, 1.30), eL=V(-1, -0.6, -0.6), drop=0.12,
               chest=(0, 2, 0), head=(0, 14, 0))
SAD_0 = W(pelvis=(0, -8, 0), spine=(0, -3, 0), chest=(0, -6, 0), head=(0, -6, 0),
          hR=V(0.28, 0.34, 1.00), eR=V(1, -0.4, -0.6), rD=V(0.20, 1, 0.10), rU=V(0, 0, 1),
          hL=V(-0.22, 0.24, 1.15), eL=V(-1, -0.3, -0.8), fR=V(0.04, 0.0, 0), fL=V(-0.04, 0.0, 0), drop=0.08)
SAD = W(pelvis=(0, -6, 0), spine=(0, -4, 0), chest=(0, -12, 0), head=(0, -28, 0),
        hR=V(0.26, 0.20, 0.86), eR=V(1, -0.4, -0.6), rD=V(0.15, 0.55, -0.82), rU=V(0, 0, 1),
        hL=V(-0.04, 0.30, 1.56), eL=V(-1, 0.2, -1),
        fR=V(0.0, 0.0, 0), fL=V(0.0, 0.0, 0), drop=0.04)

# ---------------------------------------------------------------- diving saves (Ctrl)
# Forehand dive to right / front-right: explosive push-off -> full-stretch airborne scoop ->
# chest/left-hand slide -> push-up recovery back to ready stance.
DR_PUSH = W(pelvis=(-42, -32, 6), spine=(-6, -8, 0), chest=(-8, -6, 4), head=(34, 34, 0),
            hR=V(0.55, 0.36, 0.78), eR=V(0.8, -0.4, -0.6), rD=V(0.75, 0.45, -0.35), rU=V(0, 0, 1),
            hL=V(-0.32, 0.14, 0.74), eL=V(-1, -0.4, -0.4),
            fR=V(0.20, 0.30, 0), fL=V(-0.22, -0.26, 0), yR=-55.0, yL=-40.0,
            hp=V(0.12, 0.10, 0), drop=0.40)
DR_FLY = W(pelvis=(-58, -68, 8), spine=(0, 8, 0), chest=(-4, 12, 4), head=(30, 44, -6),
           hR=V(0.88, 0.56, 0.40), eR=V(0.4, -0.2, -0.9), rD=V(0.80, 0.50, -0.18), rU=V(0, 0.2, 1),
           hL=V(0.28, 0.80, 0.28), eL=V(-0.3, 0.9, 0.55),
           fR=V(-0.62, -0.44, 0.20), fL=V(-0.56, -0.56, 0.14), yR=-62.0, yL=-58.0,
           hp=V(0.18, 0.14, 0), drop=0.70)
DR_HIT = W(pelvis=(-56, -70, 8), spine=(0, 10, 0), chest=(-2, 14, 4), head=(28, 44, -6),
           hR=V(0.94, 0.64, 0.40), eR=V(0.4, -0.2, -0.9), rD=V(0.75, 0.58, 0.12), rU=V(-0.2, 0.3, 1),
           hL=V(0.34, 0.84, 0.18), eL=V(-0.3, 0.9, 0.55),
           fR=V(-0.68, -0.46, 0.16), fL=V(-0.60, -0.58, 0.10), yR=-62.0, yL=-58.0,
           hp=V(0.22, 0.16, 0), drop=0.72)
DR_SLIDE = W(pelvis=(-52, -74, 10), spine=(0, 12, 0), chest=(0, 14, 6), head=(24, 44, -6),
             hR=V(0.78, 0.64, 0.52), eR=V(0.5, 0.0, -0.8), rD=V(0.35, 0.50, 0.78), rU=V(0, 1, 0),
             hL=V(0.38, 0.82, 0.10), eL=V(-0.3, 0.9, 0.55),
             fR=V(-0.66, -0.44, 0.04), fL=V(-0.56, -0.52, 0.03), yR=-60.0, yL=-55.0,
             hp=V(0.20, 0.14, 0), drop=0.80)
DR_RISE = W(pelvis=(-30, -40, 4), spine=(0, 4, 0), chest=(-4, 4, 2), head=(18, 28, 0),
            hR=V(0.48, 0.48, 0.90), eR=V(0.9, -0.3, -0.5), rD=V(0.25, 0.55, 0.80), rU=V(0, 1, 0),
            hL=V(-0.18, 0.24, 0.50), eL=V(-1, -0.3, 0.2),
            fR=V(0.16, 0.26, 0), fL=V(-0.20, -0.22, 0), yR=-35.0, yL=-28.0,
            hp=V(0.08, 0.06, 0), drop=0.40)

# Backhand dive to left / front-left: turn left shoulder back, right arm stretches across to -X/+Y
DL_PUSH = W(pelvis=(44, -32, -6), spine=(6, -8, 0), chest=(10, -6, -4), head=(-36, 34, 0),
            hR=V(-0.42, 0.42, 0.82), eR=V(-0.2, 0.7, 0.4), rD=V(-0.78, 0.42, -0.30), rU=V(0, 0.2, 1),
            hL=V(-0.34, -0.14, 0.76), eL=V(-0.6, -0.8, -0.2),
            fR=V(-0.30, 0.26, 0), fL=V(0.18, -0.24, 0), yR=52.0, yL=32.0,
            hp=V(-0.12, 0.10, 0), drop=0.38)
DL_FLY = W(pelvis=(58, -68, -8), spine=(0, 8, 0), chest=(6, 12, -4), head=(-32, 44, 6),
           hR=V(-0.80, 0.66, 0.40), eR=V(-0.2, 0.85, -0.25), rD=V(-0.80, 0.48, -0.18), rU=V(0, 0.2, 1),
           hL=V(-0.88, -0.18, 0.28), eL=V(-0.7, -0.65, 0.55),
           fR=V(0.56, -0.46, 0.18), fL=V(0.60, -0.58, 0.14), yR=60.0, yL=55.0,
           hp=V(-0.18, 0.14, 0), drop=0.70)
DL_HIT = W(pelvis=(56, -70, -8), spine=(0, 10, 0), chest=(4, 14, -4), head=(-30, 44, 6),
           hR=V(-0.86, 0.72, 0.40), eR=V(-0.2, 0.85, -0.25), rD=V(-0.75, 0.58, 0.12), rU=V(0.2, 0.3, 1),
           hL=V(-0.92, -0.10, 0.18), eL=V(-0.7, -0.65, 0.55),
           fR=V(0.62, -0.48, 0.14), fL=V(0.64, -0.60, 0.12), yR=60.0, yL=55.0,
           hp=V(-0.22, 0.16, 0), drop=0.72)
DL_SLIDE = W(pelvis=(52, -74, -10), spine=(0, 12, 0), chest=(2, 14, -6), head=(-26, 44, 6),
             hR=V(-0.82, 0.76, 0.52), eR=V(-0.2, 0.90, -0.15), rD=V(-0.35, 0.50, 0.78), rU=V(0, 1, 0),
             hL=V(-0.86, 0.02, 0.10), eL=V(-0.7, -0.65, 0.55),
             fR=V(0.60, -0.46, 0.04), fL=V(0.66, -0.56, 0.04), yR=58.0, yL=52.0,
             hp=V(-0.20, 0.14, 0), drop=0.80)
DL_RISE = W(pelvis=(30, -40, -4), spine=(0, 4, 0), chest=(6, 4, -2), head=(-18, 28, 0),
            hR=V(-0.26, 0.52, 0.90), eR=V(0.4, 0.4, -0.6), rD=V(-0.20, 0.55, 0.80), rU=V(0, 1, 0),
            hL=V(-0.12, 0.24, 0.50), eL=V(-0.8, -0.4, 0.2),
            fR=V(-0.20, 0.26, 0), fL=V(0.14, -0.20, 0), yR=32.0, yL=22.0,
            hp=V(-0.08, 0.06, 0), drop=0.40)

# Forward dive (toward a tight net drop)
DF_PUSH = W(pelvis=(-14, -34, 2), spine=(-2, -8, 0), chest=(-4, -6, 0), head=(10, 34, 0),
            hR=V(0.32, 0.62, 0.78), eR=V(0.9, -0.3, -0.6), rD=V(0.18, 0.90, -0.25), rU=V(0, 0.2, 1),
            hL=V(-0.32, 0.18, 0.74), eL=V(-1, -0.4, -0.4),
            fR=V(0.12, 0.44, 0), fL=V(-0.10, -0.32, 0), yR=-16.0, yL=-12.0,
            hp=V(0.04, 0.16, 0), drop=0.38)
DF_FLY = W(pelvis=(-16, -68, 4), spine=(0, 8, 0), chest=(-2, 12, 2), head=(10, 46, 0),
           hR=V(0.36, 1.02, 0.40), eR=V(0.8, -0.2, -0.7), rD=V(0.15, 0.96, -0.15), rU=V(0, 0.2, 1),
           hL=V(-0.36, 0.78, 0.28), eL=V(-0.9, 0.1, 0.55),
           fR=V(0.04, -0.78, 0.18), fL=V(-0.12, -0.82, 0.14), yR=-18.0, yL=-10.0,
           hp=V(0.06, 0.22, 0), drop=0.70)
DF_HIT = W(pelvis=(-14, -70, 4), spine=(0, 10, 0), chest=(0, 14, 2), head=(8, 46, 0),
           hR=V(0.36, 1.08, 0.40), eR=V(0.8, -0.2, -0.7), rD=V(0.12, 0.96, 0.14), rU=V(0, 0.3, 1),
           hL=V(-0.38, 0.82, 0.18), eL=V(-0.9, 0.1, 0.55),
           fR=V(0.04, -0.82, 0.14), fL=V(-0.12, -0.86, 0.10), yR=-18.0, yL=-10.0,
           hp=V(0.06, 0.26, 0), drop=0.72)
DF_SLIDE = W(pelvis=(-12, -74, 4), spine=(0, 12, 0), chest=(0, 14, 2), head=(6, 46, 0),
             hR=V(0.32, 0.96, 0.52), eR=V(0.8, 0.0, -0.6), rD=V(0.08, 0.58, 0.80), rU=V(0, 1, 0),
             hL=V(-0.36, 0.82, 0.10), eL=V(-0.9, 0.1, 0.55),
             fR=V(0.04, -0.78, 0.04), fL=V(-0.12, -0.80, 0.03), yR=-16.0, yL=-10.0,
             hp=V(0.04, 0.24, 0), drop=0.80)
DF_RISE = W(pelvis=(-8, -40, 2), spine=(0, 4, 0), chest=(0, 4, 0), head=(4, 28, 0),
            hR=V(0.32, 0.60, 0.90), eR=V(0.9, -0.2, -0.5), rD=V(0.10, 0.55, 0.82), rU=V(0, 1, 0),
            hL=V(-0.26, 0.28, 0.50), eL=V(-1, -0.3, 0.2),
            fR=V(0.10, 0.36, 0), fL=V(-0.08, -0.26, 0), yR=-16.0, yL=6.0,
            hp=V(0.02, 0.10, 0), drop=0.40)

# ====================================================================== clips
VEC_CH = ("hR", "eR", "rD", "rU", "hL", "eL", "fR", "fL", "hp")
TUP_CH = ("pelvis", "spine", "chest", "head")
NUM_CH = ("drop", "jump", "yR", "yL")
_LAYOUT = []
for _c in VEC_CH + TUP_CH:
    _LAYOUT.append((_c, 3))
for _c in NUM_CH:
    _LAYOUT.append((_c, 1))


def _flatten(p):
    out = []
    for ch, n in _LAYOUT:
        v = p.get(ch, BASE[ch])
        if n == 3:
            out.extend((float(v[0]), float(v[1]), float(v[2])))
        else:
            out.append(float(v))
    return out


def _unflatten(f):
    out = {}
    i = 0
    for ch, n in _LAYOUT:
        if n == 3:
            out[ch] = Vec3(f[i], f[i + 1], f[i + 2])
            i += 3
        else:
            out[ch] = f[i]
            i += 1
    return out


_FOOT_IDX = {}
_i = 0
for _c, _n in _LAYOUT:
    if _c in ("fR", "fL"):
        _FOOT_IDX[_c] = _i
    if _c == "rU":
        _RU_IDX = _i
    _i += _n


class Clip:
    """Key-framed clip.  keys: list of (time, pose).  contact: time the racket meets the shuttle.
    jump: optional (t0, t1, height) parabola.  hold_at: where a held swing (play(..., hold=True))
    pauses until release(); defaults to just before contact."""

    def __init__(self, name, keys, contact, jump=None, hold_at=None, blend_in=0.08, no_loco=False):
        self.name = name
        self.blend_in = blend_in   # cross-fade time from whatever pose the character was in
        self.no_loco = no_loco
        self.keys = keys
        self.contact = contact
        self.length = keys[-1][0]
        self.jump = jump
        self.hold_at = hold_at if hold_at is not None else contact - 0.05
        self.times = [k[0] for k in keys]
        self.flat = [_flatten(k[1]) for k in keys]
        # the racket is two-sided, so the face normal's sign is free: align it key to key so the
        # racket never spins about its own axis between keys
        u = _RU_IDX
        for i in range(1, len(self.flat)):
            a, b = self.flat[i - 1], self.flat[i]
            if a[u] * b[u] + a[u + 1] * b[u + 1] + a[u + 2] * b[u + 2] < 0:
                b[u], b[u + 1], b[u + 2] = -b[u], -b[u + 1], -b[u + 2]
        n = len(keys)
        dim = len(self.flat[0])
        # monotone cubic tangents (Fritsch-Carlson style), time scaled
        self.tan = []
        for i in range(n):
            m = [0.0] * dim
            if 0 < i < n - 1:
                t0, t1, t2 = self.times[i - 1], self.times[i], self.times[i + 1]
                for c in range(dim):
                    d0 = (self.flat[i][c] - self.flat[i - 1][c]) / max(1e-6, t1 - t0)
                    d1 = (self.flat[i + 1][c] - self.flat[i][c]) / max(1e-6, t2 - t1)
                    if d0 * d1 <= 0:
                        continue
                    s = (self.flat[i + 1][c] - self.flat[i - 1][c]) / max(1e-6, t2 - t0)
                    lim = 3.0 * min(abs(d0), abs(d1))
                    m[c] = max(-lim, min(lim, s))
            self.tan.append(m)


def _mk(name, seq, contact, jump=None, hold_at=None, blend_in=0.08, no_loco=False):
    return Clip(name, seq, contact, jump, hold_at, blend_in, no_loco)


CLIPS = {
    "clear": _mk("clear", [(0, READY), (0.08, OH_PREP), (0.14, OH_TROPHY), (0.18, OH_FALL), (0.215, OH_LOAD),
                           (0.245, OH_WHIP), (0.27, OH_CLEAR), (0.31, OH_F1), (0.39, OH_FOLLOW), (0.50, OH_FOLLOW2),
                           (0.74, READY)], 0.27, blend_in=0.10),
    "smash": _mk("smash", [(0, READY), (0.08, OH_PREP), (0.13, OH_TROPHY), (0.17, OH_FALL), (0.205, OH_LOAD),
                           (0.235, OH_WHIP),
                           (0.26, OH_SMASH), (0.295, SM_F1), (0.37, SM_FOLLOW), (0.52, SM_FOLLOW2),
                           (0.78, READY)], 0.26, blend_in=0.10),
    "jump_smash": _mk("jump_smash", [
                          (0.00, READY), (0.095, JS_COIL), (0.135, JS_LAUNCH), (0.21, JS_ARCH),
                          (0.29, JS_LOAD), (0.325, JS_WHIP), (0.35, JS_HIT), (0.40, JS_F1),
                          (0.51, JS_FOLLOW), (0.66, JS_LAND), (0.88, READY)],
                      0.35, jump=(0.13, 0.66, 0.50), hold_at=0.095, blend_in=0.09),
    "drop": _mk("drop", [(0, READY), (0.08, OH_PREP), (0.14, OH_TROPHY), (0.18, OH_FALL), (0.215, OH_LOAD),
                         (0.245, OH_WHIP), (0.27, OH_DROP), (0.33, DROP_FOLLOW), (0.45, DROP_FOLLOW2),
                         (0.72, READY)], 0.27, blend_in=0.10),
    "bh_high": _mk("bh_high", [(0, READY), (0.07, BH_PIVOT), (0.13, BH_TURN), (0.215, BH_LOAD), (0.245, BH_WHIP),
                               (0.27, BH_HIGH), (0.34, BH_HIGH_F), (0.44, BH_DOWN), (0.56, BH_RECOVER),
                               (0.76, READY)], 0.27, blend_in=0.10),
    "lift": _mk("lift", [(0, READY), (0.11, UF_PREP), (0.21, UF_LOAD), (0.27, UF_LIFT), (0.38, UF_LIFT_F),
                         (0.57, UF_RECOVER), (0.80, READY)], 0.27, blend_in=0.10),
    "net": _mk("net", [(0, READY), (0.11, UF_NET_P), (0.20, UF_NET_L), (0.26, UF_NET), (0.36, UF_NET_F),
                       (0.54, UF_NET_R), (0.76, READY)], 0.26, blend_in=0.10),
    "bh_lift": _mk("bh_lift", [(0, READY), (0.11, UB_PREP), (0.21, UB_LOAD), (0.27, UB_HIT), (0.38, UB_FOLLOW),
                               (0.57, UB_RECOVER), (0.80, READY)], 0.27, blend_in=0.10),
    "drive": _mk("drive", [(0, READY), (0.10, FD_PREP), (0.165, FD_LOAD), (0.195, FD_WHIP), (0.22, FD_HIT),
                           (0.32, FD_FOLLOW), (0.45, FD_RECOVER), (0.62, READY)], 0.22, blend_in=0.09),
    "bh_drive": _mk("bh_drive", [(0, READY), (0.10, BD_PREP), (0.165, BD_LOAD), (0.195, BD_WHIP), (0.22, BD_HIT),
                                 (0.32, BD_FOLLOW), (0.45, BD_RECOVER), (0.62, READY)], 0.22, blend_in=0.09),
    # the serve hold pauses in the calm serve stance (hold_at); the game resumes it from t=0.12
    "serve_high": _mk("serve_high", [(0, SV_SET), (0.12, SV_SET), (0.20, SV_BACK), (0.27, SV_LOAD),
                                     (0.30, SV_WHIP), (0.32, SV_HIT), (0.37, SV_F1), (0.47, SV_FOLLOW),
                                     (0.80, READY)], 0.32, hold_at=0.10, blend_in=0.12),
    "serve_short": _mk("serve_short", [(0, SS_SET), (0.12, SS_SET), (0.22, SS_LOAD), (0.30, SS_HIT),
                                       (0.38, SS_FOLLOW), (0.50, SS_UP), (0.70, READY)], 0.30, hold_at=0.10,
                       blend_in=0.14),
    "cheer": _mk("cheer", [(0, READY), (0.14, pose(CHEER_PUMP, drop=0.2)), (0.30, CHEER), (0.48, CHEER_PUMP),
                           (0.64, CHEER), (0.82, CHEER_PUMP), (0.98, CHEER), (1.35, READY)], 99,
                 jump=(0.16, 0.42, 0.16), blend_in=0.12),
    "sad": _mk("sad", [(0, READY), (0.20, SAD_0), (0.42, SAD), (1.0, SAD), (1.4, RELAX)], 99, blend_in=0.12),
    "dive_r": _mk("dive_r", [(0, READY), (0.09, DR_PUSH), (0.20, DR_FLY), (0.28, DR_HIT),
                             (0.46, DR_SLIDE), (0.72, DR_RISE), (0.94, READY)],
                  0.28, jump=(0.07, 0.36, 0.22), blend_in=0.06, no_loco=True),
    "dive_l": _mk("dive_l", [(0, READY), (0.09, DL_PUSH), (0.20, DL_FLY), (0.28, DL_HIT),
                             (0.46, DL_SLIDE), (0.72, DL_RISE), (0.94, READY)],
                  0.28, jump=(0.07, 0.36, 0.22), blend_in=0.06, no_loco=True),
    "dive_f": _mk("dive_f", [(0, READY), (0.09, DF_PUSH), (0.20, DF_FLY), (0.28, DF_HIT),
                             (0.46, DF_SLIDE), (0.72, DF_RISE), (0.94, READY)],
                  0.28, jump=(0.07, 0.36, 0.22), blend_in=0.06, no_loco=True),
}


def sample_clip(clip, t):
    """Pose of `clip` at time t (monotone cubic Hermite between keys; feet step instead of sliding)."""
    ts = clip.times
    n = len(ts)
    if t <= ts[0]:
        return _unflatten(clip.flat[0])
    if t >= ts[-1]:
        return _unflatten(clip.flat[-1])
    i = 0
    while i < n - 2 and t >= ts[i + 1]:
        i += 1
    t0, t1 = ts[i], ts[i + 1]
    h = max(1e-6, t1 - t0)
    s = (t - t0) / h
    s2, s3 = s * s, s * s * s
    h00 = 2 * s3 - 3 * s2 + 1
    h10 = s3 - 2 * s2 + s
    h01 = -2 * s3 + 3 * s2
    h11 = s3 - s2
    a, b = clip.flat[i], clip.flat[i + 1]
    ma, mb = clip.tan[i], clip.tan[i + 1]
    f = [h00 * a[c] + h10 * h * ma[c] + h01 * b[c] + h11 * h * mb[c] for c in range(len(a))]
    # foot lift while a foot travels between keys
    for ch, k in _FOOT_IDX.items():
        dx = b[k] - a[k]
        dy = b[k + 1] - a[k + 1]
        d = math.sqrt(dx * dx + dy * dy)
        if d > 0.04:
            f[k + 2] += min(0.13, 0.42 * d) * math.sin(math.pi * s)
    return _unflatten(f)


def blend(a, b, w):
    if w <= 0:
        return a
    if w >= 1:
        return b
    out = {}
    for ch in VEC_CH + TUP_CH:
        out[ch] = Vec3(*a[ch]) * (1 - w) + Vec3(*b[ch]) * w
    for ch in NUM_CH:
        out[ch] = a[ch] * (1 - w) + b[ch] * w
    return out


# ---------------------------------------------------------------- anticipation layer
# How a real player carries the racket between shots: relaxed in front of the body while the
# shuttle travels to the opponent, a split step as the opponent strikes, then the racket is "set"
# (架拍) for the incoming shot the moment its height / side is read.
CARRY = W(pelvis=(0, -4, 0), spine=(0, -1, 0), chest=(0, 0, 0), head=(0, 6, 0),
          hR=V(0.23, 0.24, 0.90), eR=V(1, -0.6, -0.6), rD=V(0.18, 0.96, 0.10), rU=V(0, 0, 1),
          hL=V(-0.22, 0.10, 0.90), eL=V(-1, -0.5, -0.4), fR=V(0.04, -0.02, 0), fL=V(-0.04, 0.03, 0),
          drop=0.05)


def _prep_from(src, w, keep_feet=0.5):
    p = blend(READY, src, w)
    p["fR"] = Vec3(READY["fR"]) * (1 - keep_feet) + Vec3(p["fR"]) * keep_feet
    p["fL"] = Vec3(READY["fL"]) * (1 - keep_feet) + Vec3(p["fL"]) * keep_feet
    return p


PREP = {
    "oh": _prep_from(OH_PREP, 0.92, 0.8),      # side-on, racket up by the head, free arm rising
    "bh_oh": _prep_from(BH_PIVOT, 0.75, 0.6),  # turning to the backhand corner
    "fh": _prep_from(FD_PREP, 0.70, 0.5),      # racket drawn back on the forehand side
    "bh": _prep_from(BD_PREP, 0.70, 0.5),      # racket across the chest
    # low shots: racket head dropped in front, knees loaded, ready to step in
    "fh_low": W(READY, pelvis=(-12, -14, 0), spine=(-4, -5, 0), chest=(-6, -8, 0), head=(14, 14, 0),
                hR=V(0.40, 0.44, 0.86), eR=V(1, -0.3, -0.7), rD=V(0.50, 0.72, -0.30), rU=V(0, 0, 1),
                hL=V(-0.30, 0.20, 0.95), eL=V(-1, -0.4, -0.5), drop=0.24),
    "bh_low": W(READY, pelvis=(22, -14, 0), spine=(6, -5, 0), chest=(14, -8, 0), head=(-14, 14, 0),
                hR=V(-0.14, 0.46, 0.88), eR=V(0.4, 0.7, 0.1), rD=V(-0.62, 0.62, -0.30), rU=V(0, 0, 1),
                hL=V(-0.32, 0.02, 0.98), eL=V(-1, -0.3, -0.5), drop=0.24),
}


def _smooth(x):
    x = max(0.0, min(1.0, x))
    return x * x * x * (x * (x * 6.0 - 15.0) + 10.0)


# ====================================================================== character
# ====================================================================== refined procedural body kit
# Everything below is purely cosmetic geometry: smooth parametric surfaces with analytic
# (finite-difference) normals, monotone-cubic section profiles, rolled fabric hems and a
# star-shaped sculpted head.  Meshes are built once per character and flattened per joint.
import bisect as _bisect
from . import shaders as _S

_LIGHT_BUILD = False      # set by measure_contact_offsets(): skeleton + racket only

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


LHAND_H = -90.0


class Character:
    BLEND_IN = 0.09

    def __init__(self, parent, name, shirt, accent, hair=HAIR, number="1", headband=None,
                 skin=SKIN, racket_variant="navy"):
        self.name = name
        self.root = parent.attachNewNode(name)
        self.shirt = shirt
        self.accent = accent
        self.facing = 0.0
        self.vel = Vec3(0, 0, 0)
        self.phase = 0.0
        self.clip = None
        self.clip_t = 0.0
        self.clip_speed = 1.0
        self.holding = False
        self.hold_timer = 0.0
        self.look_target = None
        self.jump_h = 0.0
        self._blend_t = 1.0
        self._blend_len = self.BLEND_IN
        self._from = None
        self._last_clip = None
        self._loco_dir = Vec3(0, 1, 0)
        self._anim = dict(READY)
        self._loco_k = 0.0
        self._idle_t = 0.0
        self._idle_w = 0.0
        self._clip_damp = 1.0
        self._prev_lv = Vec3(0, 0, 0)
        self._acc_lv = Vec3(0, 0, 0)
        self._prev_speed = 0.0
        self._decel_k = 0.0
        self._head_yaw = 0.0
        self._head_pit = 0.0
        self._foot_pitch = {"R": 0.0, "L": 0.0}
        self._build(shirt, accent, hair, number, headband, skin, racket_variant)
        self.pose = dict(READY)
        self._ready = 0.6
        self._ready_tgt = 0.6
        self._prep_tgt = (None, 0.0)
        self._prep_w = {k: 0.0 for k in PREP}
        self._split_t = None
        self.apply_pose(self.pose)

    # ------------------------------------------------------------ build
    def _build(self, shirt, accent, hair, number, headband, skin, racket_variant="navy"):
        r = self.root
        # ---- skeleton (names / offsets are part of the animation contract) ----
        self.hips = r.attachNewNode("hips"); self.hips.setZ(HIP_H)
        self.thigh = {}; self.shin = {}; self.foot = {}
        for side, sx in (("R", 1), ("L", -1)):
            th = self.hips.attachNewNode("thigh" + side); th.setPos(sx * 0.092, 0, -0.06)
            kn = th.attachNewNode("knee" + side); kn.setZ(-THIGH)
            an = kn.attachNewNode("ankle" + side); an.setZ(-SHIN)
            ft = an.attachNewNode("foot" + side)
            self.thigh[side] = th; self.shin[side] = kn; self.foot[side] = ft
        self.spine = self.hips.attachNewNode("spine"); self.spine.setZ(0.09)
        self.chest = self.spine.attachNewNode("chest"); self.chest.setZ(0.22)
        self.neck = self.chest.attachNewNode("neck"); self.neck.setZ(0.25)
        self.head = self.neck.attachNewNode("head"); self.head.setZ(0.065)
        self.sh = {}; self.el = {}; self.wr = {}
        for side, sx in (("R", 1), ("L", -1)):
            s = self.chest.attachNewNode("shoulder" + side); s.setPos(sx * SHOULDER.x, 0, SHOULDER.z)
            e = s.attachNewNode("elbow" + side); e.setZ(-UPPER)
            w = e.attachNewNode("wrist" + side); w.setZ(-FORE)
            self.sh[side] = s; self.el[side] = e; self.wr[side] = w

        try:
            rk, sweet = M.make_racket(accent=accent, variant=racket_variant)
        except TypeError:
            rk, sweet = M.make_racket(accent=accent)
        rk.reparentTo(self.wr["R"]); rk.setZ(-0.035)
        self.racket = rk
        self.sweet = sweet
        self.held = self.wr["L"].attachNewNode("held"); self.held.setZ(-0.10)
        if _LIGHT_BUILD:
            return

        # ---- palette ----
        white = (0.97, 0.97, 0.98, 1.0)
        pal = dict(
            shirt=_col(shirt), accent=_col(accent), skin=_col(skin), hair=_col(hair),
            shirt_dark=_col(shirt, 0.60), shirt_deep=_col(shirt, 0.36),
            shorts=SHORTS, shorts_dark=_col(SHORTS, 0.6), white=white,
            acc2=_col(accent) if _cdist(accent, white) > 0.25 else _col(shirt),
            num=(1, 1, 1, 1) if _lum(shirt) < 0.76 else (0.12, 0.14, 0.18, 1),
        )
        self._pal = pal
        self._groups = {}
        self._build_legs(pal)
        self._build_torso(pal, number)
        self._build_arms(pal)
        self._build_head(pal, headband)
        for g in self._groups.values():
            g.flattenStrong()

    def _geo(self, joint, mat):
        key = (joint.getKey(), mat)
        g = self._groups.get(key)
        if g is None:
            g = joint.attachNewNode("geo_" + mat)
            gl, sp = _MATS[mat]
            _S.glossy(g, gl, sp)
            self._groups[key] = g
        return g

    def _put(self, np, joint, mat, pos=None, hpr=None):
        np.reparentTo(self._geo(joint, mat))
        if pos is not None:
            np.setPos(pos)
        if hpr is not None:
            np.setHpr(hpr)
        return np

    # ------------------------------------------------------------ legs & shorts
    def _build_legs(self, P):
        TAU = 2.0 * math.pi
        sh, shd, acc = P["shorts"], P["shorts_dark"], P["accent"]
        skin = P["skin"]

        def shorts_col(a, z, p, u, v):
            # subtle fabric shading: slightly lighter on top of the glutes, darker underneath
            return _col(sh, 0.92 + 0.12 * _sst(-0.13, 0.02, z))

        def pelvis_def(p, a, z):
            back = max(0.0, -math.sin(a))
            p.y -= 0.010 * _g(z + 0.050, 0.040) * back ** 1.5 * (0.6 + 0.4 * _g(abs(p.x) - 0.07, 0.06))
            return p

        pel = _Prof([
            (0.072, 0.134, 0.088, 0.0, 0.002, 2.1),
            (0.030, 0.146, 0.100, 0.0, -0.002, 2.15),
            (-0.010, 0.155, 0.108, 0.0, -0.005, 2.2),
            (-0.050, 0.160, 0.113, 0.0, -0.008, 2.25),
            (-0.090, 0.154, 0.108, 0.0, -0.008, 2.25),
            (-0.118, 0.124, 0.088, 0.0, -0.005, 2.2),
            (-0.136, 0.072, 0.056, 0.0, -0.002, 2.0),
            (-0.146, 0.0005, 0.0005, 0.0, 0.000, 2.0),
        ], deform=pelvis_def)
        ps = pel.surf()
        self._put(ps.mesh(lambda u, v: (TAU * u, _lerp(-0.146, 0.072, v)), 36, 12, shorts_col, "pelvis", wrap=True),
                  self.hips, "shorts")
        for sx in (1, -1):
            a0 = 0.0 if sx > 0 else math.pi
            self._put(ps.mesh(lambda u, v, a0=a0: (a0 + (u - 0.5) * 0.17, _lerp(-0.118, -0.0, v)), 2, 6, acc,
                              "hipstripe", off=0.0014), self.hips, "shorts")

        # shorts leg: slightly flared tube with rolled hem + outer accent stripe
        for side, sx in (("R", 1), ("L", -1)):
            th, kn, ft = self.thigh[side], self.shin[side], self.foot[side]
            leg = _Prof([
                (0.005, 0.062, 0.066, -sx * 0.016, -0.004),
                (-0.040, 0.078, 0.084, -sx * 0.008, -0.006),
                (-0.100, 0.087, 0.092, -sx * 0.003, -0.006),
                (-0.180, 0.090, 0.094, -sx * 0.001, -0.004),
                (-0.236, 0.093, 0.096, 0.0, -0.002),
            ], power=2.1)
            ls = leg.surf()
            self._put(ls.mesh(lambda u, v: (TAU * u, _lerp(-0.236, 0.005, v)), 24, 8, shorts_col, "shortleg", wrap=True),
                      th, "shorts")
            self._put(ls.lip(lambda u: TAU * u, -0.236, -1, 0.0028, 0.0, 24, _col(sh, 0.9), shd, "shorthem"), th, "shorts")
            a_out = 0.0 if sx > 0 else math.pi
            self._put(ls.mesh(lambda u, v, a=a_out: (a + (u - 0.5) * 0.20, _lerp(-0.228, 0.0, v)), 2, 8, acc,
                              "legstripe", off=0.0015), th, "shorts")
            self._put(ls.mesh(lambda u, v, a=a_out: (a + sx * 0.135 + (u - 0.5) * 0.035, _lerp(-0.228, 0.0, v)), 1, 8,
                              P["shirt"], "legpip", off=0.0015), th, "shorts")

            # thigh (only the part below the hem is visible; top kept inside the shorts)
            def thigh_def(p, a, z, sx=sx):
                f = -z / THIGH
                sa, ca = math.sin(a), math.cos(a)
                med = max(0.0, -ca * sx)            # medial side
                front = max(0.0, sa)
                back = max(0.0, -sa)
                # vastus medialis teardrop just above the knee (front-inner)
                vm = 0.0065 * _g(f - 0.84, 0.10) * (med * front) ** 0.8 * 1.6
                p.x += -sx * vm * 0.6; p.y += vm * 0.8
                # rectus / vastus lateralis sweep
                p.y += 0.0035 * _g(f - 0.62, 0.20) * front ** 2
                p.x += sx * 0.003 * _g(f - 0.55, 0.22) * max(0.0, ca * sx) ** 2
                # hamstring tendons framing the back of the knee
                p.y -= 0.0030 * _g(f - 0.90, 0.07) * back ** 2 * (0.4 + _g(abs(p.x) - 0.024, 0.012))
                return p

            tp = _Prof([
                (-0.10, 0.078, 0.081, 0.0, 0.003),
                (-0.20, 0.076, 0.080, 0.0, 0.004),
                (-0.28, 0.068, 0.071, 0.0, 0.003),
                (-0.35, 0.057, 0.059, 0.0, 0.002),
                (-0.405, 0.049, 0.051, 0.0, 0.000),
                (-0.432, 0.045, 0.047, 0.0, -0.002),
            ], deform=thigh_def)
            self._put(tp.surf().mesh(lambda u, v: (TAU * u, _lerp(-0.432, -0.12, v)), 24, 11, skin, "thigh", wrap=True),
                      th, "skin")
            # patella rides with the thigh end, knee ball fills the joint
            self._put(_ell(0.020, 0.010, 0.025, 10, 6, skin, "patella"), th, "skin", pos=Vec3(0, 0.041, -THIGH + 0.014))
            self._put(_ell(0.046, 0.049, 0.048, 14, 8, skin, "kneeball"), kn, "skin", pos=Vec3(0, -0.002, 0.0))

            def shin_def(p, a, z, sx=sx):
                f = -z / SHIN
                sa, ca = math.sin(a), math.cos(a)
                back = max(0.0, -sa)
                med = max(0.0, -ca * sx)
                lat = max(0.0, ca * sx)
                # gastrocnemius: medial head larger / lower than lateral head
                gm = 0.0075 * _g(f - 0.30, 0.13) * back ** 1.3 * (0.55 + 0.6 * med)
                gl = 0.0055 * _g(f - 0.24, 0.11) * back ** 1.3 * (0.4 + 0.6 * lat)
                p.y -= gm + gl
                p.x += -sx * 0.0035 * _g(f - 0.30, 0.14) * med * back
                # tibial crest
                p.y += 0.0022 * _g(f - 0.45, 0.30) * max(0.0, sa) ** 6
                return p

            sp = _Prof([
                (0.015, 0.046, 0.048, 0.0, 0.000),
                (-0.040, 0.049, 0.051, 0.0, -0.004),
                (-0.100, 0.052, 0.056, 0.0, -0.009),
                (-0.160, 0.050, 0.054, 0.0, -0.009),
                (-0.240, 0.041, 0.044, 0.0, -0.006),
                (-0.320, 0.034, 0.036, 0.0, -0.003),
                (-0.400, 0.031, 0.033, 0.0, 0.000),
                (-0.455, 0.032, 0.035, 0.0, 0.002),
            ], deform=shin_def)
            ss = sp.surf()
            sock_top = -SHIN + 0.150
            self._put(ss.mesh(lambda u, v: (TAU * u, _lerp(sock_top - 0.02, 0.015, v)), 24, 11, skin, "shin", wrap=True),
                      kn, "skin")

            # crew sock with ribbed cuff, two stripes and a rolled top
            def sock_off(a, z):
                ank = _g(z + SHIN - 0.004, 0.012) * _g(math.cos(a) - math.copysign(1.0, math.cos(a)), 0.5)
                return 0.0032 + 0.0014 * _sst(sock_top - 0.034, sock_top - 0.028, z) + 0.0035 * ank

            sk = sp.surf(off=sock_off)

            def sock_col(a, z, p, u, v):
                rib = 1.0 - 0.035 * (0.5 + 0.5 * math.cos(a * 24.0)) * _sst(sock_top - 0.036, sock_top - 0.030, z)
                return _col(SOCK, rib * (0.96 + 0.04 * _sst(-SHIN - 0.02, sock_top, z)))

            self._put(sk.mesh(lambda u, v: (TAU * u, _lerp(-SHIN - 0.03, sock_top, v)), 24, 8, sock_col, "sock", wrap=True),
                      kn, "sock")
            self._put(sk.lip(lambda u: TAU * u, sock_top, +1, 0.0024, 0.0, 24, _col(SOCK, 0.97), _col(SOCK, 0.8), "sockroll"),
                      kn, "sock")
            for zc, hgt, c in ((sock_top - 0.013, 0.006, P["shirt"]), (sock_top - 0.023, 0.004, P["acc2"])):
                self._put(sk.mesh(lambda u, v, zc=zc, hgt=hgt: (TAU * u, zc + hgt * (v - 0.5)), 24, 1, c, "sockstripe",
                                  off=0.0008, wrap=True), kn, "sock")
            self._build_shoe(ft, P, sx)

    # ------------------------------------------------------------ court shoe
    def _build_shoe(self, ft, P, sx):
        TAU = 2.0 * math.pi
        white = (0.965, 0.965, 0.975, 1.0)
        mid_w = (0.94, 0.945, 0.95, 1.0)
        gum = GUM_SOLE
        c1 = P["shirt"]
        c2 = P["acc2"] if _cdist(P["acc2"], P["shirt"]) > 0.25 else P["shirt_dark"]
        dark = (0.12, 0.13, 0.16, 1.0)
        L, CY = 0.138, 0.059

        wcurve = _Curve([(-1.0, 0.029), (-0.75, 0.0345), (-0.35, 0.0365), (-0.05, 0.0365), (0.30, 0.0455),
                         (0.58, 0.0490), (0.80, 0.0445), (0.94, 0.034), (1.0, 0.026)])

        def outline(a, y0, y1, wk, pw=2.35):
            """Foot-shaped planform at a given lengthwise extent [y0, y1] and width scale."""
            ca, sa = math.cos(a), math.sin(a)
            w = wcurve(sa)[0] * wk
            # medial arch narrower, toe box shifted towards the big toe
            if ca * sx < 0:
                w *= 1.0 - 0.10 * _g(sa + 0.10, 0.35)
            e = 2.0 / pw
            x = w * math.copysign(abs(ca) ** e, ca) - sx * 0.005 * _sst(0.1, 0.9, sa)
            mid, half = 0.5 * (y0 + y1), 0.5 * (y1 - y0)
            y = mid + half * math.copysign(abs(sa) ** (2.0 / 2.15), sa)
            return x, y

        def spring(y):
            s = (y - (CY - L)) / (2 * L)
            return 0.011 * _sst(0.70, 1.02, s) ** 1.4 + 0.004 * _sst(0.10, -0.02, s)

        # ---- outsole (gum) & midsole (foam) as one stacked surface: t in [0, 1] bottom -> top
        def sole_fn(a, t):
            # t 0..0.25 outsole (rounded bottom edge), 0.25..1 midsole (flared wall)
            if t < 0.25:
                k = t / 0.25
                z = -0.0850 + 0.0075 * k
                inset = 0.0030 * (1 - math.sin(min(1.0, k * 2.2) * math.pi / 2))
            else:
                k = (t - 0.25) / 0.75
                inset = -0.0012 + 0.0035 * k * k
                z = -0.0775 + 0.0195 * k
            x, y = outline(a, CY - L - 0.002 + inset, CY + L + 0.002 - inset, 1.04 - inset * 9.0)
            zz = z + spring(y)
            if t >= 0.25:
                # heel drop: midsole top rises toward the heel
                hk = _sst(0.06, -0.06, y)
                zz += 0.009 * hk * k
            return Vec3(x, y, zz)

        sole = _PSurf(sole_fn, lambda s, t, p: Vec3(p.x, p.y - CY, 0.0), 1e-4, 1e-4)

        def sole_col(a, t, p, u, v):
            if t < 0.25:
                return gum
            k = (t - 0.25) / 0.75
            groove = 1.0 - 0.22 * _g(k - 0.42, 0.06)
            return _col(mid_w, groove * (0.93 + 0.07 * k))

        self._put(sole.mesh(lambda u, v: (TAU * u, v), 36, 6, sole_col, "sole", wrap=True), ft, "sole")
        # flat tread bottom
        bot = []
        for i in range(36):
            bot.append(sole_fn(TAU * i / 36, 0.0))
        cen = Vec3(0, CY, -0.0850 + spring(CY))
        Pp = [[cen] * 36, bot]
        Nn = [[Vec3(0, 0, -1)] * 36, [Vec3(0, 0, -1)] * 36]
        Cc = [[_col(gum, 0.85)] * 36, [_col(gum, 0.85)] * 36]
        self._put(_grid_np(Pp, Nn, Cc, True, "tread"), ft, "sole")
        # lateral TPU shank accent on the midsole wall
        for side_a in (0.0, math.pi):
            self._put(sole.mesh(lambda u, v, sa=side_a: (sa + (u - 0.5) * 0.5 * (1 if sa == 0.0 else -1) - 0.42 * (1 if sa == 0.0 else -1), _lerp(0.50, 0.92, v)),
                                6, 2, c2, "shank", off=0.0010), ft, "sole")

        # ---- upper: z-slices of a shoe last
        up_secs = _Curve([
            (-0.060, -0.0790, 0.1950, 1.000),
            (-0.046, -0.0805, 0.1935, 0.995),
            (-0.033, -0.0810, 0.1860, 0.975),
            (-0.020, -0.0800, 0.1690, 0.945),
            (-0.008, -0.0780, 0.1440, 0.905),
            (0.004, -0.0745, 0.1150, 0.870),
            (0.016, -0.0700, 0.0860, 0.850),
            (0.027, -0.0650, 0.0620, 0.860),
            (0.036, -0.0605, 0.0480, 0.880),
        ])
        Z0, Z1 = -0.060, 0.036

        def upper_fn(a, t):
            z = _lerp(Z0, Z1, t)
            yb, yf, wk = up_secs(z)
            x, y = outline(a, yb, yf, wk)
            sa = math.sin(a)
            zz = z + spring(y) * (1.0 - t)
            # collar: heel tab up, ankle dip at the sides
            top = _sst(0.75, 1.0, t)
            zz += top * (0.010 * max(0.0, -sa) ** 3 - 0.006 * (1.0 - abs(sa)) ** 2)
            # heel rises with the midsole
            zz += 0.009 * _sst(0.06, -0.06, y) * (1.0 - t) * 0.9
            return Vec3(x, y, zz)

        up = _PSurf(upper_fn, lambda s, t, p: Vec3(p.x, p.y - 0.03, (p.z - 0.0) * 0.4), 1e-4, 1e-4)

        def up_col(a, t, p, u, v):
            # faint perforation/mesh shading on the forefoot
            return _col(white, 0.97 + 0.03 * _sst(0.0, 0.6, t))

        self._put(up.mesh(lambda u, v: (TAU * u, v), 36, 10, up_col, "upper", wrap=True), ft, "shoe")
        self._put(up.lip(lambda u: TAU * u, 1.0, +1, 0.0045, 0.0, 36, dark, _col(dark, 0.8), "collar", inner=0.10),
                  ft, "shoe")

        # toe bumper (wraps the front, low)
        def asin_s(x):
            return math.asin(max(-1.0, min(1.0, x)))
        self._put(up.mesh(lambda u, v: (math.pi / 2 + (u - 0.5) * 2.4, _lerp(0.0, 0.26 - 0.10 * abs(2 * u - 1) ** 2, v)),
                          12, 2, c1, "toecap", off=0.0012), ft, "shoe")
        # heel counter
        self._put(up.mesh(lambda u, v: (-math.pi / 2 + (u - 0.5) * 2.2, _lerp(0.0, 0.80 - 0.30 * abs(2 * u - 1) ** 1.6, v)),
                          12, 4, dark, "heelcounter", off=0.0012), ft, "shoe")
        # generic double speed-stripe rising from forefoot to heel on both sides
        for side_k in (1, -1):
            def stripe_map(u, v, k=side_k, w=0.0, h=0.110, base=0.12):
                # u: 0 forefoot -> 1 rear; along the side of the shoe
                sa = _lerp(0.52, -0.62, u)
                a = asin_s(sa) if k > 0 else math.pi - asin_s(sa)
                tc = base + 0.50 * u ** 1.15
                return a, tc + (v - 0.5) * h * (0.75 + 0.5 * u)
            self._put(up.mesh(stripe_map, 10, 1, c1, "stripe1", off=0.0016), ft, "shoe")

            def stripe2(u, v, k=side_k):
                sa = _lerp(0.40, -0.55, u)
                a = asin_s(sa) if k > 0 else math.pi - asin_s(sa)
                tc = 0.28 + 0.48 * u ** 1.15
                return a, tc + (v - 0.5) * 0.035
            self._put(up.mesh(stripe2, 9, 1, c2, "stripe2", off=0.0016), ft, "shoe")

        # eyestays (dark strips framing the lace opening) + tongue + laces
        def eyestay(u, v, e):
            t = _lerp(0.40, 0.98, v)
            return math.pi / 2 + e * (0.30 + 0.16 * u), t
        for e in (1, -1):
            self._put(up.mesh(lambda u, v, e=e: eyestay(u, v, e), 1, 6, dark, "eyestay", off=0.0013), ft, "shoe")
        tongue_p = []
        for k in range(4):
            t = _lerp(0.80, 1.0, k / 3)
            p, n = up.pn(math.pi / 2, t)
            tongue_p.append(p + n * (-0.003 + 0.004 * k / 3))
        top = tongue_p[-1]
        tongue_p.append(top + Vec3(0, 0.003, 0.011))
        self._put(_tube(tongue_p, [0.0120, 0.0140, 0.0150, 0.0150, 0.0125], 10, white, "tongue",
                        flat=0.30, up=Vec3(0, 1, 0.4)), ft, "shoe")
        tab_a, tab_b = tongue_p[-1], tongue_p[-2]
        self._put(_tube([tab_b + Vec3(0, 0.0045, 0.0), tab_a + Vec3(0, 0.0045, -0.002)], [0.0075, 0.0070], 8, c1,
                        "tongue_tab", flat=0.3, up=Vec3(0, 1, 0.4)), ft, "shoe")
        lace_c = (0.98, 0.98, 0.99, 1.0)
        ts = [0.44, 0.53, 0.62, 0.71, 0.80, 0.89]
        for i in range(len(ts) - 1):
            t0, t1 = ts[i], ts[i + 1]
            pL0, nL0 = up.pn(math.pi / 2 + 0.32, t0)
            pR1, nR1 = up.pn(math.pi / 2 - 0.32, t1)
            pR0, nR0 = up.pn(math.pi / 2 - 0.32, t0)
            pL1, nL1 = up.pn(math.pi / 2 + 0.32, t1)
            pm, nm = up.pn(math.pi / 2, 0.5 * (t0 + t1))
            self._put(_tube([pL0 + nL0 * 0.0022, pm + nm * 0.0042, pR1 + nR1 * 0.0022], [0.0021] * 3, 4, lace_c, "lace",
                            cap=False), ft, "shoe")
            self._put(_tube([pR0 + nR0 * 0.0022, pm + nm * 0.0055, pL1 + nL1 * 0.0022], [0.0021] * 3, 4, lace_c, "lace",
                            cap=False), ft, "shoe")

    # ------------------------------------------------------------ torso / jersey
    def _build_torso(self, P, number):
        TAU = 2.0 * math.pi
        shirt, dark, deep, acc = P["shirt"], P["shirt_dark"], P["shirt_deep"], P["accent"]

        def tdef(p, a, z):
            sa, ca = math.sin(a), math.cos(a)
            front, back = max(0.0, sa), max(0.0, -sa)
            ax = abs(p.x)
            # pectorals (crisper lower edge) + sternum valley
            pz = z - 0.352
            pec = math.exp(-(pz / (0.036 if pz < 0 else 0.065)) ** 2) * _g(ax - 0.062, 0.060)
            p.y += 0.0052 * pec * front ** 1.2
            p.y -= 0.0022 * _g(p.x, 0.016) * _g(z - 0.33, 0.07) * front ** 3
            # flat stomach, slight lower-back curve
            p.y -= 0.0025 * _g(z - 0.10, 0.08) * front ** 2
            p.y += 0.0045 * _g(z - 0.11, 0.09) * back ** 2
            # scapulae + spine groove
            sc = _g(z - 0.370, 0.055) * _g(ax - 0.078, 0.040)
            p.y -= 0.0080 * sc * back ** 1.2
            p.y += 0.0030 * _g(p.x, 0.014) * _g(z - 0.28, 0.16) * back ** 4
            # lat flare
            p.x += math.copysign(0.0050, p.x) * _g(z - 0.30, 0.06) * (1.0 - abs(sa)) ** 1.5
            # deltoid / shoulder mass around the shoulder joints (keeps the sleeve cap inside)
            side = abs(ca) ** 2.5
            dl = _g(z - 0.415, 0.042) * side
            p.x += math.copysign(0.016, p.x) * dl
            p.y += 0.012 * dl * math.copysign(min(1.0, abs(sa) * 3.0), sa) * (0.8 if sa > 0 else 1.0)
            return p

        T = _Prof([
            (-0.105, 0.181, 0.134, 0.0, -0.003, 2.15),
            (-0.060, 0.172, 0.125, 0.0, -0.004, 2.15),
            (0.000, 0.160, 0.113, 0.0, -0.002, 2.15),
            (0.070, 0.149, 0.104, 0.0, 0.000, 2.15),
            (0.150, 0.150, 0.104, 0.0, 0.003, 2.2),
            (0.230, 0.162, 0.110, 0.0, 0.006, 2.25),
            (0.300, 0.176, 0.115, 0.0, 0.008, 2.3),
            (0.360, 0.182, 0.116, 0.0, 0.007, 2.35),
            (0.405, 0.175, 0.110, 0.0, 0.003, 2.4),
            (0.440, 0.150, 0.095, 0.0, -0.002, 2.4),
            (0.465, 0.110, 0.078, 0.0, -0.004, 2.3),
            (0.482, 0.075, 0.065, 0.0, -0.004, 2.1),
            (0.497, 0.063, 0.059, 0.0, -0.004, 2.0),
        ], deform=tdef)
        ab = T.surf(off=lambda a, z: -0.0025 * _sst(0.17, 0.215, z))
        ch = T.surf(off=lambda a, z: -0.0040 * (1.0 - _sst(0.17, 0.215, z)))

        def jcol(a, z, p, u, v):
            k = 0.98 + 0.06 * _sst(-0.10, 0.40, z)
            d = (p.x * 0.80 + p.z * 0.60) / 0.11
            k *= 1.0 + 0.030 * math.sin(d * TAU) * _sst(0.42, 0.25, z)
            return _col(shirt, k)

        g_sp = self._geo(self.spine, "jersey")
        g_ch = self._geo(self.chest, "jersey").attachNewNode("spine_space")
        g_ch.setZ(-0.22)

        def put_sp(np):
            np.reparentTo(g_sp)

        def put_ch(np):
            np.reparentTo(g_ch)

        put_sp(ab.mesh(lambda u, v: (TAU * u, _lerp(-0.105, 0.215, v)), 44, 18, jcol, "abdomen", wrap=True))
        put_ch(ch.mesh(lambda u, v: (TAU * u, _lerp(0.170, 0.497, v)), 44, 20, jcol, "chest", wrap=True))
        # hem band + rolled hem
        put_sp(ab.mesh(lambda u, v: (TAU * u, _lerp(-0.105, -0.093, v)), 48, 1, dark, "hemband", off=0.0010, wrap=True))
        put_sp(ab.lip(lambda u: TAU * u, -0.105, -1, 0.0026, 0.0010, 48, dark, deep, "hem"))
        put_sp(ab.mesh(lambda u, v: (TAU * u, _lerp(-0.091, -0.085, v)), 48, 1, acc, "hemline", off=0.0016, wrap=True))

        hw = _curve1([(-0.105, 0.19), (0.05, 0.150), (0.20, 0.168), (0.30, 0.215), (0.36, 0.255)])

        def ragw(z):
            return 1.22 * max(0.0, min(1.0, (z - 0.345) / 0.150)) ** 0.72

        for sd in (1, -1):
            a0 = 0.0 if sd > 0 else math.pi
            # accent side panels (armpit -> hem), split across the two torso pieces
            put_sp(ab.mesh(lambda u, v, a0=a0: (a0 + (2 * u - 1) * hw(_lerp(-0.093, 0.215, v)), _lerp(-0.093, 0.215, v)),
                           6, 14, acc, "sidepanel", off=0.0014))
            put_ch(ch.mesh(lambda u, v, a0=a0: (a0 + (2 * u - 1) * hw(_lerp(0.17, 0.365, v)), _lerp(0.17, 0.365, v)),
                           6, 9, acc, "sidepanel", off=0.0014))
            # thin dark keyline along the panel edges
            for e in (-1, 1):
                put_sp(ab.mesh(lambda u, v, a0=a0, e=e: (a0 + e * (hw(_lerp(-0.093, 0.215, v)) + 0.022 * u), _lerp(-0.093, 0.215, v)),
                               1, 14, deep, "panelkey", off=0.0014))
                put_ch(ch.mesh(lambda u, v, a0=a0, e=e: (a0 + e * (hw(_lerp(0.17, 0.352, v)) + 0.022 * u), _lerp(0.17, 0.352, v)),
                               1, 9, deep, "panelkey", off=0.0014))
            # raglan shoulder yoke in the deep colour + accent seam piping
            put_ch(ch.mesh(lambda u, v, a0=a0: (a0 + (2 * u - 1) * ragw(_lerp(0.345, 0.497, v)), _lerp(0.345, 0.497, v)),
                           12, 10, dark, "yoke", off=0.0019))
            for e in (-1, 1):
                put_ch(ch.mesh(lambda u, v, a0=a0, e=e: (a0 + e * (ragw(_lerp(0.352, 0.494, v)) + 0.042 * u), _lerp(0.352, 0.494, v)),
                               1, 14, acc, "raglanpip", off=0.0024))

        # small generic chevron emblem on the right chest
        for k, (dz, wdt) in enumerate(((0.0, 0.010), (-0.014, 0.008))):
            def chev(u, v, dz=dz, wdt=wdt):
                a = math.pi / 2 - 0.46 + (u - 0.5) * 0.30
                zc = 0.392 + dz - 0.040 * abs(2 * u - 1)
                return a, zc + (v - 0.5) * wdt
            put_ch(ch.mesh(chev, 8, 1, acc if k == 0 else dark, "emblem", off=0.0024))

        # ---- crew collar with a short front notch (separate ring around the neck base)
        def zb(a):
            sa = math.sin(a)
            return 0.474 - 0.010 * max(0.0, sa) ** 2 + 0.004 * max(0.0, -sa) ** 2

        def col_h(a):
            da = _wrap_pi(a - math.pi / 2)
            return 0.0175 - 0.011 * _g(da, 0.11)

        def collar_fn(a, t):
            z0 = zb(a)
            pb, nb = ch.pn(a, z0)
            axis = T.axis(z0)
            d = Vec3(pb.x - axis.x, pb.y - axis.y, 0.0); d.normalize()
            r0 = Vec3(pb.x - axis.x, pb.y - axis.y, 0).length() + 0.0012
            rt = 0.0595 + 0.002 * abs(math.cos(a))
            z = z0 + col_h(a) * t
            rr = _lerp(r0, rt, _sst(0.0, 1.0, t ** 0.8)) + 0.0025 * math.sin(math.pi * t)
            return Vec3(axis.x + d.x * rr, axis.y + d.y * rr, z)

        cs = _PSurf(collar_fn, lambda s, t, p: Vec3(p.x, p.y + 0.004, 0.0), 1e-4, 1e-4)
        put_ch(cs.mesh(lambda u, v: (TAU * u, v), 40, 4, acc, "collar", wrap=True))
        put_ch(cs.lip(lambda u: TAU * u, 1.0, +1, 0.0022, 0.0, 40, acc, deep, "collar_roll", inner=0.8))
        put_ch(cs.mesh(lambda u, v: (TAU * u, _lerp(0.0, 0.16, v)), 40, 1, dark, "collar_base", off=0.0006, wrap=True))

        # ---- numbers (TextNodes keep the names "num" / "chest_num")
        pb, nb = ch.pn(-math.pi / 2, 0.30)
        tn = TextNode("num"); tn.setText(number); tn.setAlign(TextNode.ACenter)
        tn.setTextColor(*P["num"])
        self._num = self.chest.attachNewNode(tn)
        self._num.setPos(0, pb.y - 0.0045, 0.022); self._num.setScale(0.180)
        self._num.setLightOff(1); self._num.setShaderOff(1); self._num.setDepthOffset(2)
        bold = self._num.attachNewNode(tn.generate()); bold.setX(0.028)

        a_cn, z_cn = math.pi / 2 + 0.46, 0.378
        cp, cn = ch.pn(a_cn, z_cn)
        cn_h = math.degrees(math.atan2(cn.x, -cn.y))
        tnf = TextNode("chest_num"); tnf.setText(number); tnf.setAlign(TextNode.ACenter)
        tnf.setTextColor(*P["num"])
        self._num_front = self.chest.attachNewNode(tnf)
        self._num_front.setPos(cp.x + cn.x * 0.004, cp.y + cn.y * 0.004, z_cn - 0.22 - 0.020)
        self._num_front.setHpr(cn_h, 0, 0)
        self._num_front.setScale(0.052)
        self._num_front.setLightOff(1); self._num_front.setShaderOff(1); self._num_front.setDepthOffset(2)
        bold_f = self._num_front.attachNewNode(tnf.generate()); bold_f.setX(0.034)

        # ---- neck (sits on the neck joint; never rotates relative to the chest)
        skin = P["skin"]

        def neck_def(p, a, z):
            sa = math.sin(a)
            p.y += 0.0035 * _g(z - 0.050, 0.010) * _g(p.x, 0.010) * max(0.0, sa) ** 4      # larynx
            # sternocleidomastoid ridges
            for s in (1, -1):
                xc = s * _lerp(0.012, 0.034, _sst(0.08, -0.02, z))
                w = _g(p.x - xc, 0.010) * max(0.0, sa) ** 2
                p.y += 0.0022 * w * _sst(-0.02, 0.06, z)
            return p

        npf = _Prof([
            (-0.040, 0.062, 0.058, 0.0, -0.006),
            (-0.005, 0.056, 0.054, 0.0, -0.004),
            (0.030, 0.051, 0.051, 0.0, -0.001),
            (0.065, 0.049, 0.051, 0.0, 0.003),
            (0.100, 0.047, 0.049, 0.0, 0.004),
            (0.150, 0.043, 0.046, 0.0, 0.002),
        ], deform=neck_def)

        def neck_col(a, z, p, u, v):
            ao = 1.0 - 0.16 * _sst(0.035, 0.085, z) * max(0.0, math.sin(a)) ** 0.7
            ao *= 1.0 - 0.10 * _sst(0.0, -0.035, z)
            return _col(skin, ao)

        self._put(npf.surf().mesh(lambda u, v: (TAU * u, _lerp(-0.040, 0.150, v)), 28, 10, neck_col, "neck", wrap=True),
                  self.neck, "skin")

    # ------------------------------------------------------------ arms & hands
    def _build_arms(self, P):
        TAU = 2.0 * math.pi
        skin, dark, deep, acc, shirt = P["skin"], P["shirt_dark"], P["shirt_deep"], P["accent"], P["shirt"]
        wb_stripe = shirt if _cdist(shirt, acc) > 0.25 else dark
        for side, sx in (("R", 1), ("L", -1)):
            s, e, w = self.sh[side], self.el[side], self.wr[side]
            slp = _Prof([
                (0.036, 0.0004, 0.0004, sx * 0.010, 0.0),
                (0.031, 0.028, 0.029, sx * 0.009, 0.0),
                (0.020, 0.044, 0.046, sx * 0.007, 0.0),
                (0.004, 0.055, 0.057, sx * 0.004, 0.0),
                (-0.020, 0.062, 0.063, sx * 0.002, 0.0),
                (-0.070, 0.062, 0.062, sx * 0.001, 0.0),
                (-0.120, 0.0605, 0.0605, 0.0, 0.0),
                (-0.150, 0.0595, 0.0595, 0.0, 0.0),
            ])
            ss = slp.surf()
            self._put(ss.mesh(lambda u, v: (TAU * u, _lerp(-0.150, 0.036, v)), 24, 11, dark, "sleeve", wrap=True), s, "jersey")
            self._put(ss.lip(lambda u: TAU * u, -0.150, -1, 0.0024, 0.0, 24, dark, deep, "sleevehem"), s, "jersey")
            self._put(ss.mesh(lambda u, v: (TAU * u, _lerp(-0.138, -0.130, v)), 24, 1, acc, "cuffline", off=0.0011,
                              wrap=True), s, "jersey")

            def up_def(p, a, z):
                f = -z / UPPER
                sa = math.sin(a)
                p.y += 0.0050 * _g(f - 0.58, 0.17) * max(0.0, sa) ** 2            # biceps
                p.y -= 0.0042 * _g(f - 0.42, 0.20) * max(0.0, -sa) ** 2           # triceps
                return p

            upf = _Prof([
                (-0.060, 0.047, 0.048), (-0.120, 0.049, 0.050, 0.0, 0.001), (-0.180, 0.046, 0.049, 0.0, 0.002),
                (-0.240, 0.041, 0.043, 0.0, 0.001), (-0.285, 0.037, 0.038), (-0.305, 0.034, 0.035),
            ], deform=up_def)
            self._put(upf.surf().mesh(lambda u, v: (TAU * u, _lerp(-0.305, -0.070, v)), 20, 9, skin, "upperarm", wrap=True),
                      s, "skin")
            self._put(_ell(0.0365, 0.0365, 0.037, 14, 8, skin, "elbowball"), e, "skin")

            def fo_def(p, a, z):
                sa, ca = math.sin(a), math.cos(a)
                p.y -= 0.0042 * _g(z + 0.004, 0.016) * max(0.0, -sa) ** 3          # olecranon
                p.x += sx * 0.0030 * _g(z + 0.055, 0.035) * max(0.0, ca * sx) * max(0.0, sa + 0.3)   # brachioradialis
                return p

            fof = _Prof([
                (0.020, 0.035, 0.035), (-0.020, 0.041, 0.040, 0.0, -0.001), (-0.060, 0.0435, 0.040, 0.0, 0.001),
                (-0.110, 0.040, 0.036), (-0.170, 0.0335, 0.030), (-0.220, 0.0285, 0.0245), (-0.250, 0.0262, 0.0222),
                (-0.266, 0.0180, 0.0150),
            ], deform=fo_def)
            fs = fof.surf()
            self._put(fs.mesh(lambda u, v: (TAU * u, _lerp(-0.180, 0.020, v)), 20, 9, skin, "forearm", wrap=True), e, "skin")
            # terry wristband with rolled edges and a centre stripe
            wz0, wz1 = -FORE + 0.012, -FORE + 0.066
            wbs = fof.surf(off=lambda a, z: 0.0065)
            self._put(wbs.mesh(lambda u, v: (TAU * u, _lerp(wz0, wz1, v)), 24, 4, acc, "wristband", wrap=True), e, "terry")
            self._put(wbs.lip(lambda u: TAU * u, wz1, +1, 0.0032, 0.0, 24, acc, _col(acc, 0.8), "wb_top", inner=0.004), e, "terry")
            self._put(wbs.lip(lambda u: TAU * u, wz0, -1, 0.0032, 0.0, 24, acc, _col(acc, 0.8), "wb_bot", inner=0.004), e, "terry")
            self._put(wbs.mesh(lambda u, v: (TAU * u, _lerp(-FORE + 0.034, -FORE + 0.044, v)), 24, 1, wb_stripe, "wb_stripe",
                               off=0.0007, wrap=True), e, "terry")
            # skin between band and hand
            self._put(fs.mesh(lambda u, v: (TAU * u, _lerp(-0.266, wz0 + 0.004, v)), 20, 3, skin, "wrist", wrap=True), e, "skin")
            if side == "R":
                self._grip_hand(w, P)
            else:
                self._relaxed_hand(w, P)

    def _grip_hand(self, w, P):
        """Right hand closed around the racket handle (handle axis = wrist -Z, string normal = Y)."""
        skin = P["skin"]
        knuck = _col(skin, 0.97)
        self._put(_ell(0.0235, 0.0215, 0.022, 12, 6, skin, "wristball"), w, "skin", pos=Vec3(0.0, -0.004, -0.004))
        palm = _Prof([
            (0.010, 0.0004, 0.0004, -0.002, -0.016, 2.0),
            (-0.004, 0.024, 0.016, -0.002, -0.017, 2.3),
            (-0.030, 0.029, 0.0185, -0.001, -0.017, 2.5),
            (-0.070, 0.029, 0.0185, 0.000, -0.017, 2.5),
            (-0.098, 0.025, 0.0165, 0.001, -0.016, 2.4),
            (-0.116, 0.0004, 0.0004, 0.001, -0.014, 2.0),
        ])
        self._put(palm.surf().mesh(lambda u, v: (2 * math.pi * u, _lerp(-0.116, 0.010, v)), 18, 9, skin, "palm", wrap=True),
                  w, "skin")
        fingers = ((-0.099, 0.0084, 150.0), (-0.078, 0.0090, 165.0), (-0.057, 0.0086, 165.0), (-0.037, 0.0076, 158.0))
        for zk, rk, end in fingers:
            R = 0.0158 + rk * 0.92
            pts, rad = [], []
            angs = [-62.0, -25.0, 15.0, 55.0, 95.0, 130.0, end]
            for k, ang in enumerate(angs):
                aa = math.radians(ang)
                rr = R * (1.0 if ang < 120 else 0.97)
                pts.append(Vec3(rr * math.cos(aa), rr * math.sin(aa), zk - 0.004 * (ang + 60.0) / 220.0))
                rad.append(rk * _lerp(1.04, 0.80, k / (len(angs) - 1)))
            self._put(_tube(pts, rad, 7, skin, "finger"), w, "skin")
            # knuckle bump on the back of the hand
            aa = math.radians(-58.0)
            self._put(_ell(rk * 0.95, rk * 0.95, rk * 1.05, 8, 4, knuck, "knuckle"), w, "skin",
                      pos=Vec3(R * 0.96 * math.cos(aa), R * 0.96 * math.sin(aa), zk))
        thumb = [Vec3(-0.018, -0.020, -0.010), Vec3(-0.026, -0.007, -0.030), Vec3(-0.0255, 0.006, -0.050),
                 Vec3(-0.0195, 0.0150, -0.066), Vec3(-0.0125, 0.0200, -0.076)]
        self._put(_tube(thumb, [0.0125, 0.0115, 0.0100, 0.0090, 0.0082], 10, skin, "thumb"), w, "skin")
        self._put(_ell(0.0150, 0.0130, 0.0230, 10, 6, skin, "thenar"), w, "skin", pos=Vec3(-0.015, -0.014, -0.026))

    def _relaxed_hand(self, w, P):
        """Left hand: relaxed open hand, fingers grouped and softly curled, thumb separated."""
        skin = P["skin"]
        hand = w.attachNewNode("lhand")
        hand.setH(LHAND_H)
        w = hand
        self._put(_ell(0.0235, 0.0185, 0.022, 12, 6, skin, "wristball"), w, "skin", pos=Vec3(0.0, 0.0, -0.002))
        palm = _Prof([
            (0.008, 0.0004, 0.0004, 0.0, 0.003, 2.0),
            (-0.006, 0.027, 0.0135, 0.0, 0.003, 2.4),
            (-0.040, 0.035, 0.0150, 0.001, 0.004, 2.6),
            (-0.072, 0.038, 0.0135, 0.001, 0.005, 2.6),
            (-0.088, 0.034, 0.0110, 0.001, 0.006, 2.4),
            (-0.100, 0.0004, 0.0004, 0.001, 0.007, 2.0),
        ])
        self._put(palm.surf().mesh(lambda u, v: (2 * math.pi * u, _lerp(-0.100, 0.008, v)), 18, 9, skin, "palm", wrap=True),
                  w, "skin")
        for xk, ln, rk in ((0.025, 0.070, 0.0078), (0.0085, 0.080, 0.0082), (-0.008, 0.076, 0.0078), (-0.0235, 0.060, 0.0068)):
            pts, rad = [], []
            for k in range(6):
                f = k / 5.0
                curl = f * f
                pts.append(Vec3(xk * (1.0 + 0.08 * f), 0.006 + 0.020 * curl, -0.080 - ln * (f - 0.18 * curl * f)))
                rad.append(rk * _lerp(1.0, 0.78, f))
            self._put(_tube(pts, rad, 7, skin, "lfinger"), w, "skin")
        thumb = [Vec3(0.022, 0.006, -0.016), Vec3(0.034, 0.015, -0.036), Vec3(0.036, 0.026, -0.055),
                 Vec3(0.031, 0.034, -0.069)]
        self._put(_tube(thumb, [0.0115, 0.0105, 0.0090, 0.0078], 10, skin, "thumb"), w, "skin")
        self._put(_ell(0.0140, 0.0120, 0.0220, 10, 6, skin, "thenar"), w, "skin", pos=Vec3(0.019, 0.010, -0.030))

    # ------------------------------------------------------------ head, face & hair
    def _build_head(self, P, headband):
        skin, hair = P["skin"], P["hair"]
        style = "crop" if headband else "swept"
        H = self.head

        def face(p):
            x, y, z = p.x, p.y, p.z
            fr = _sst(0.0, 0.05, y)
            if fr <= 0.0:
                return p
            ax = abs(x)
            dy = 0.0
            # nose: bridge -> tip -> columella, alae
            nh, ns = nose_c(z)
            dy += nh * _g(x, ns)
            dy += 0.0042 * _g(ax - 0.0125, 0.0055) * _g(z - 0.0875, 0.0060)
            # brow ridge & glabella
            dy += 0.0038 * _g(z - 0.137, 0.008) * _g(ax - 0.028, 0.026)
            # eye sockets
            dy -= 0.0090 * _g(ax - 0.0325, 0.0145) * _g(z - 0.1185, 0.0098)
            # lips, mentolabial groove, chin
            dy += 0.0046 * _g(z - 0.0630, 0.0042) * _g(x, 0.0165)
            dy += 0.0052 * _g(z - 0.0530, 0.0044) * _g(x, 0.0145)
            dy -= 0.0024 * _g(z - 0.0430, 0.0040) * _g(x, 0.0150)
            dy += 0.0050 * _g(z - 0.0235, 0.0110) * _g(x, 0.0200)
            # philtrum
            dy += 0.0010 * _g(z - 0.0725, 0.0040) * _g(ax - 0.0042, 0.0022)
            # cheekbones (outward) and hollow cheeks (inward)
            rad = (0.0042 * _g(ax - 0.050, 0.014) * _g(z - 0.100, 0.012)
                   - 0.0032 * _g(ax - 0.050, 0.013) * _g(z - 0.068, 0.012))
            q = Vec3(p)
            q.y += dy * fr
            q.x += math.copysign(rad * fr * 0.8, x)
            q.y += rad * fr * 0.6
            return q

        nose_cv = _Curve([(0.0790, 0.0, 0.0090), (0.0840, 0.0100, 0.0092), (0.0895, 0.0172, 0.0094),
                          (0.0960, 0.0162, 0.0078), (0.1100, 0.0108, 0.0062), (0.1250, 0.0066, 0.0060),
                          (0.1370, 0.0030, 0.0072), (0.1460, 0.0, 0.0080)])

        def nose_c(z):
            if z < 0.0790 or z > 0.1460:
                return 0.0, 0.01
            return nose_cv(z)

        hd = _Head([
            (0.000, 0.012, 0.012, 0.042, 2.0),
            (0.008, 0.028, 0.026, 0.036, 2.0),
            (0.020, 0.044, 0.046, 0.026, 2.1),
            (0.038, 0.060, 0.068, 0.014, 2.15),
            (0.060, 0.069, 0.085, 0.007, 2.15),
            (0.085, 0.074, 0.094, 0.003, 2.15),
            (0.112, 0.077, 0.098, -0.001, 2.1),
            (0.142, 0.0785, 0.100, -0.005, 2.05),
            (0.172, 0.0760, 0.097, -0.009, 2.0),
            (0.198, 0.0670, 0.086, -0.011, 2.0),
            (0.218, 0.0480, 0.062, -0.012, 2.0),
            (0.229, 0.0200, 0.026, -0.012, 2.0),
            (0.232, 0.0010, 0.0012, -0.012, 2.0),
        ], face=face)
        self._hd = hd
        lip_c = _mulc(skin, (0.86, 0.62, 0.62))

        def head_col(s, t, p, u, v):
            x, y, z = p.x, p.y, p.z
            ax = abs(x)
            fr = _sst(0.0, 0.06, y)
            c = skin
            wl = _g(z - 0.0575, 0.0068) * _g(x, 0.0175) * fr
            c = _mixc(c, lip_c, wl * 0.85)
            k = 1.0
            k *= 1.0 - 0.30 * _g(z - 0.0578, 0.0016) * _g(x, 0.0150) * fr                     # mouth line
            k *= 1.0 - 0.12 * _g(ax - 0.0315, 0.0150) * _g(z - 0.1185, 0.0110) * fr           # socket AO
            k *= 1.0 - 0.35 * _g(ax - 0.0085, 0.0040) * _g(z - 0.0815, 0.0028) * fr           # nostrils
            k *= 1.0 - 0.14 * _sst(0.045, 0.0, z) * _sst(0.05, -0.01, y)                       # under jaw
            c = _col(c, k)
            blush = _g(ax - 0.046, 0.016) * _g(z - 0.084, 0.014) * fr
            c = _mixc(c, _mulc(skin, (1.02, 0.88, 0.86)), blush * 0.25)
            # subtle beard shadow on the jaw/chin
            beard = _sst(0.072, 0.040, z) * _sst(-0.03, 0.02, y) * (1.0 - wl)
            c = _mixc(c, _mulc(skin, (0.86, 0.84, 0.86)), beard * 0.22)
            return c

        def lon_map(u):
            t = 2.0 * u - 1.0
            return math.pi / 2 + math.pi * (0.36 * t + 0.64 * t * t * t)

        def lat_map(v):
            t = 2.0 * v - 1.0
            s = 0.46 * t + 0.54 * t * t * t
            c = -0.12
            return c + s * (math.pi / 2 - c) if s > 0 else c + s * (math.pi / 2 + c)

        hs = hd.surf()
        self._put(hs.mesh(lambda u, v: (lon_map(u), lat_map(v)), 50, 38, head_col, "head", wrap=True), H, "skin")

        # ---- eyes: eyeball + iris + pupil + catchlight, upper/lower lids with lash line, brows
        sclera = (0.95, 0.94, 0.92, 1.0)
        iris_c = (0.25, 0.16, 0.09, 1.0)
        lid_c = _col(skin, 0.93)
        lash = (0.07, 0.05, 0.05, 1.0)
        for sx in (1, -1):
            tgt = Vec3(sx * 0.0325, 0.12, 0.1185)
            d = tgt - hd.C; d.normalize()
            ps = hd.full(*_dir_to_ll(d))
            ec = Vec3(sx * 0.0325, ps.y - 0.0068, 0.1185)
            eye = H.attachNewNode("eye")
            eye.setPos(ec); eye.setH(-sx * 8.0)
            ER = 0.0124
            self._put(_ell(ER, ER, ER, 12, 8, sclera, "eyeball"), eye, "eye")
            # iris / pupil as shallow caps facing +Y (rotate the cap's +Z onto +Y)
            self._put(_ell(0.0064, 0.0064, 0.0064, 12, 3, iris_c, "iris", zmin=0.6), eye, "eye",
                      pos=Vec3(0, ER - 0.0064 * 0.6 - 0.0012, 0), hpr=Vec3(0, -90, 0))
            self._put(_ell(0.0031, 0.0031, 0.0031, 8, 2, (0.02, 0.02, 0.025, 1.0), "pupil", zmin=0.6), eye, "eye",
                      pos=Vec3(0, ER - 0.0031 * 0.6 - 0.0003, 0), hpr=Vec3(0, -90, 0))
            self._put(_ell(0.0011, 0.0011, 0.0011, 6, 3, (1, 1, 1, 1), "glint"), eye, "eye",
                      pos=Vec3(0.0022 * sx, ER + 0.0004, 0.0024))
            # lids: spherical caps slightly larger than the eyeball
            self._put(_ell(ER + 0.0011, ER + 0.0011, ER + 0.0011, 14, 4, lid_c, "lid_up", zmin=0.40), eye, "skin",
                      hpr=Vec3(0, -4, -sx * 7))
            self._put(_ell(ER + 0.0013, ER + 0.0013, ER + 0.0013, 14, 1, lash, "lash", zmin=0.37, zmax=0.44), eye, "hair",
                      hpr=Vec3(0, -4, -sx * 7))
            self._put(_ell(ER + 0.0009, ER + 0.0009, ER + 0.0009, 14, 2, _col(skin, 0.95), "lid_lo", zmin=-1.0, zmax=-0.56),
                      eye, "skin", hpr=Vec3(0, 10, sx * 4))
            # eyebrow: tapered strip conforming to the brow ridge
            def brow_map(u, v, sx=sx):
                lon = math.pi / 2 - sx * _lerp(0.13, 0.66, u)
                arch = 0.026 * math.sin(math.pi * min(1.0, u * 1.2)) - 0.012 * u
                lat = 0.200 + arch + (v - 0.5) * _lerp(0.050, 0.020, u)
                return lon, lat
            self._put(hs.mesh(brow_map, 8, 2, _col(hair, 0.9), "brow", off=0.0012), H, "hair")

        # ---- ears: shell + helix rim + lobe + darker concha
        for sx in (1, -1):
            d = Vec3(sx * 1.0, -0.14, -0.08); d.normalize()
            base = hd.base_dir(d)
            ear = H.attachNewNode("ear")
            ear.setPos(base.x - sx * 0.004, base.y - 0.004, 0.103)
            ear.setHpr(sx * 14.0, -6.0, sx * 4.0)
            self._put(_ell(0.0065, 0.0165, 0.0285, 12, 8, skin, "earshell"), ear, "skin", pos=Vec3(sx * 0.006, 0, 0))
            self._put(_ell(0.0040, 0.0100, 0.0150, 10, 5, _col(skin, 0.78), "concha"), ear, "skin",
                      pos=Vec3(sx * 0.0095, 0.0035, -0.004))
            rim = []
            for k in range(9):
                ang = math.radians(_lerp(70.0, 300.0, k / 8))
                rim.append(Vec3(sx * 0.0105, 0.0150 * math.cos(ang) - 0.001, 0.0270 * math.sin(ang) + 0.001))
            self._put(_tube(rim, [0.0028, 0.0034, 0.0036, 0.0036, 0.0034, 0.0032, 0.0030, 0.0030, 0.0034], 6,
                            _col(skin, 1.0), "helix", capn=1), ear, "skin")
            self._put(_ell(0.0055, 0.0075, 0.0080, 8, 4, skin, "lobe"), ear, "skin", pos=Vec3(sx * 0.007, 0.002, -0.025))

        self._build_hair(hd, hs, P, style, headband)

    def _build_hair(self, hd, hs, P, style, headband):
        H = self.head
        hair, skin = P["hair"], P["skin"]
        hair_hi = _mixc(hair, (0.62, 0.55, 0.50, 1.0), 0.16)
        hair_lo = _col(hair, 0.72)
        fade_col = _mixc(_mulc(skin, (0.70, 0.68, 0.68)), hair, 0.35)

        if style == "crop":
            hl = _curve1([(0.0, 0.640), (0.35, 0.625), (0.62, 0.560), (0.85, 0.420), (1.02, 0.150), (1.10, -0.090),
                          (1.20, -0.060), (1.30, 0.240), (1.45, 0.350), (1.75, 0.335), (1.95, 0.180), (2.25, -0.200),
                          (2.60, -0.470), (math.pi, -0.540)])
        else:
            hl = _curve1([(0.0, 0.600), (0.35, 0.590), (0.62, 0.530), (0.85, 0.400), (1.02, 0.150), (1.10, -0.020),
                          (1.20, 0.000), (1.30, 0.250), (1.45, 0.360), (1.75, 0.340), (1.95, 0.190), (2.25, -0.150),
                          (2.60, -0.400), (math.pi, -0.460)])

        def hairline(lon):
            return hl(abs(_wrap_pi(lon - math.pi / 2)))

        part_lon = math.pi / 2 + 0.52

        def thick(lon, lat):
            th = abs(_wrap_pi(lon - math.pi / 2))
            h0 = hairline(lon)
            edge = _sst(h0, h0 + 0.09, lat)
            if style == "crop":
                fl = _lerp(0.60, 0.74, _sst(0.3, 1.4, th))             # fade (weight) line latitude
                top = _sst(fl - 0.05, fl + 0.10, lat)
                fade = _sst(h0, fl, lat)
                T = _lerp(_lerp(0.0010, 0.0032, fade), 0.0150, top)
                T += 0.0040 * _g(lat - 1.05, 0.30) * top              # crown volume
                T += 0.0035 * _g(th, 0.55) * _g(lat - 0.80, 0.20)     # front lift (textured fringe base)
            else:
                dl = _wrap_pi(lon - part_lon)
                top = _sst(0.30, 0.60, lat)
                T = _lerp(0.0055, 0.0165, top)
                T += 0.0060 * top * _sst(0.05, -0.6, dl) * _g(th, 1.0)   # swept volume on the far side
                T -= 0.0030 * top * _g(dl, 0.10) * _sst(0.4, 0.9, lat)  # part groove
                T += 0.0035 * _g(lat - 0.95, 0.40) * top
            return max(0.0009, T * (0.25 + 0.75 * edge))

        self._hair_T = thick

        def hcol(lon, lat, p, u, v):
            T = thick(lon, lat)
            k = _sst(0.0012, 0.0075, T)
            c = _mixc(fade_col, hair, k)
            # faint strand streaks
            st = math.sin(lon * 23.0 + lat * 7.0) * math.sin(lon * 9.0 - lat * 31.0)
            return _col(c, 0.94 + 0.08 * st * k)

        shell = hd.surf(face=False, off=lambda s, t: thick(s, t))
        self._hair_shell = shell

        def hmap(u, v):
            lon = math.pi / 2 + 2 * math.pi * u
            h0 = hairline(lon) - 0.010
            lat = h0 + (math.pi / 2 - h0) * (v ** 0.85)
            return lon, min(lat, math.pi / 2 - 1e-4)

        self._put(shell.mesh(hmap, 50, 16, hcol, "hairshell", wrap=True), H, "hair")

        # ---- strand clumps (tapered flat locks) for texture & silhouette
        rnd = _Rng(7 if style == "crop" else 19)
        C = hd.C

        def on_shell(dvec, lift):
            lon, lat = _dir_to_ll(dvec)
            p, n = shell.pn(lon, min(lat, math.pi / 2 - 1e-3))
            return p + n * lift, n

        def lock(d0, d1, n_pts, lift0, lift1, r0, flat, col, bend=0.0, sink=0.0015):
            pts, rad = [], []
            upv = None
            for k in range(n_pts):
                f = k / (n_pts - 1)
                dv = _slerp(d0, d1, f)
                lift = _lerp(lift0, lift1, f ** 1.6) + bend * math.sin(math.pi * f) - sink * (1 - f)
                p, n = on_shell(dv, lift)
                pts.append(p)
                rad.append(r0 * (1.0 - 0.82 * f ** 1.3) + 0.0007)
                if upv is None:
                    upv = n
            self._put(_tube(pts, rad, 5, lambda f: _mixc(col, hair_hi, 0.25 * f), "lock", flat=flat, up=upv, capn=1), H, "hair")

        def ll_dir(lon, lat):
            return hd.dir(lon, lat)

        if style == "crop":
            # textured top: clumps radiating from the crown towards the front, tips lifted
            for i in range(20):
                lo = math.pi / 2 + rnd(-1.05, 1.05)
                la0 = rnd(1.00, 1.40)
                d0 = ll_dir(math.pi / 2 + math.pi + rnd(-0.5, 0.5), la0) if rnd() < 0.3 else ll_dir(lo, la0)
                d1 = ll_dir(lo + rnd(-0.12, 0.12), rnd(0.82, 0.95) if headband else rnd(0.74, 0.92))
                col = hair if rnd() < 0.6 else (hair_hi if rnd() < 0.5 else hair_lo)
                lock(d0, d1, 5, 0.0, rnd(0.0020, 0.0045), rnd(0.0100, 0.0130), 0.24, col, bend=0.0012, sink=0.003)
            # front fringe: short forward/up flicks (kept above a headband)
            fr_lat = 0.71 if headband else 0.64
            for i in range(9):
                lo = math.pi / 2 + (i - 4) * 0.13 + rnd(-0.03, 0.03)
                d0 = ll_dir(lo, rnd(0.90, 1.02))
                d1 = ll_dir(lo + rnd(-0.08, 0.08), fr_lat + rnd(-0.01, 0.04))
                lock(d0, d1, 5, 0.0, rnd(0.0050, 0.0085), rnd(0.0095, 0.0115), 0.26,
                     hair_hi if i % 3 == 0 else hair, bend=0.0030, sink=0.003)
            # crown whorl clumps (visible from the broadcast camera behind)
            for i in range(7):
                lo = -math.pi / 2 + (i - 3.0) * 0.34
                d0 = ll_dir(lo, 1.38)
                d1 = ll_dir(lo + 0.30, rnd(0.82, 0.95))
                lock(d0, d1, 5, 0.0, 0.0012, rnd(0.0095, 0.0115), 0.24, hair_lo if i % 2 else hair, bend=0.0010, sink=0.003)
        else:
            # side part, hair swept from the part towards the right side and back
            for i in range(24):
                la0 = rnd(0.55, 1.30)
                lo0 = part_lon + rnd(-0.06, 0.02) if la0 < 1.2 else part_lon + rnd(-0.4, 0.2)
                d0 = ll_dir(lo0, la0)
                d1 = ll_dir(lo0 - rnd(0.9, 1.5), la0 - rnd(0.10, 0.35))
                col = hair if rnd() < 0.6 else (hair_hi if rnd() < 0.5 else hair_lo)
                lock(d0, d1, 6, 0.0, rnd(0.0015, 0.0035), rnd(0.0100, 0.0130), 0.24, col, bend=0.0025, sink=0.003)
            # short side of the part
            for i in range(7):
                lo0 = part_lon + rnd(0.02, 0.10)
                la0 = rnd(0.55, 1.05)
                d0 = ll_dir(lo0, la0)
                d1 = ll_dir(lo0 + rnd(0.45, 0.75), la0 - rnd(0.15, 0.30))
                lock(d0, d1, 5, 0.0, 0.0012, rnd(0.0090, 0.0110), 0.24, hair_lo if i % 2 else hair, bend=0.0014, sink=0.003)
            # front quiff sweeping up and across
            for i in range(7):
                lo0 = part_lon - 0.05 - i * 0.09
                d0 = ll_dir(lo0, 0.60 + rnd(0.0, 0.05))
                d1 = ll_dir(lo0 - rnd(0.55, 0.80), 0.80 + rnd(0.0, 0.10))
                lock(d0, d1, 6, 0.0, rnd(0.0045, 0.0070), rnd(0.0105, 0.0125), 0.26,
                     hair_hi if i % 2 == 0 else hair, bend=0.0035, sink=0.003)
            # back of the head: clumps flowing down
            for i in range(9):
                lo = -math.pi / 2 + (i - 4) * 0.26
                d0 = ll_dir(lo, rnd(1.05, 1.30))
                d1 = ll_dir(lo + rnd(-0.1, 0.1), rnd(0.25, 0.45))
                lock(d0, d1, 6, 0.0, 0.0010, rnd(0.0100, 0.0120), 0.24, hair_lo if i % 2 else hair, bend=0.0012, sink=0.003)

        if headband:
            self._build_headband(hd, P, headband)

    def _build_headband(self, hd, P, headband):
        H = self.head
        stripe = P["shirt"] if _cdist(P["shirt"], headband) > 0.25 else P["accent"]
        hb = _col(headband)
        T = self._hair_T

        def latc(lon):
            th = abs(_wrap_pi(lon - math.pi / 2))
            return 0.475 + 0.085 * (1.0 - math.cos(th)) * 0.5

        HALF = 0.105

        def band_off(s, t):
            return T(s, t) + 0.0032

        base = hd.surf(face=False)

        ocache = {}

        def band_k(k):
            o = ocache.get(k)
            if o is None:
                lon = k * 0.02
                o = 0.0
                for dl in (-0.14, -0.07, 0.0, 0.07, 0.14):
                    for f in (-1.25, -0.6, 0.0, 0.6, 1.25):
                        o = max(o, T(lon + dl, latc(lon + dl) + f * HALF))
                o += 0.0030
                ocache[k] = o
            return o

        def band_o(lon):
            # piecewise-linear over a 0.02 rad grid of window maxima -> continuous, smooth normals
            f = lon / 0.02
            k = math.floor(f)
            t = f - k
            return band_k(k) * (1.0 - t) + band_k(k + 1) * t

        def band_fn(lon, v):
            lat = latc(lon) + (v - 0.5) * 2.0 * HALF
            p, n = base.pn(lon, lat)
            return p + n * band_o(lon)

        bs = _PSurf(band_fn, lambda s, t, p: p - hd.C, 1e-4, 1e-4)
        TAU = 2.0 * math.pi
        self._put(bs.mesh(lambda u, v: (math.pi / 2 + TAU * u, v), 48, 4, hb, "band", wrap=True), H, "band")
        self._put(bs.lip(lambda u: math.pi / 2 + TAU * u, 1.0, +1, 0.0020, 0.0, 48, hb, _col(hb, 0.8), "band_top",
                         inner=0.15), H, "band")
        self._put(bs.lip(lambda u: math.pi / 2 + TAU * u, 0.0, -1, 0.0020, 0.0, 48, hb, _col(hb, 0.8), "band_bot",
                         inner=0.15), H, "band")
        self._put(bs.mesh(lambda u, v: (math.pi / 2 + TAU * u, 0.44 + 0.12 * v), 48, 1, stripe, "band_stripe",
                          off=0.0006, wrap=True), H, "band")
        # knot at the back + two short tails
        kp, kn = bs.pn(-math.pi / 2, 0.5)
        self._put(_ell(0.010, 0.008, 0.011, 12, 8, hb, "knot"), H, "band", pos=kp + kn * 0.004)
        for s_, dz, dy in ((1, -0.050, -0.030), (-1, -0.060, -0.024)):
            pts = [kp + kn * 0.004,
                   kp + kn * 0.010 + Vec3(s_ * 0.010, dy * 0.45, dz * 0.35),
                   kp + kn * 0.012 + Vec3(s_ * 0.018, dy * 0.85, dz * 0.70),
                   kp + kn * 0.012 + Vec3(s_ * 0.023, dy * 1.10, dz * 1.00)]
            self._put(_tube(pts, [0.0065, 0.0085, 0.0085, 0.0070], 8, hb, "band_tail", flat=0.22,
                            up=Vec3(0, -1, 0)), H, "band")

    # ------------------------------------------------------------ animation API
    def play(self, name, speed=1.0, hold=False):
        """Start clip `name`.  With hold=True the swing pauses in its loaded position
        (Clip.hold_at) until release() is called."""
        self._from = dict(self._anim)
        self._blend_t = 0.0
        self.clip = CLIPS[name]
        self._blend_len = self.clip.blend_in
        self.clip_t = 0.0
        self.clip_speed = speed
        self.holding = hold
        self.hold_timer = 0.0

    def release(self):
        """Continue a held swing through contact without jarring snaps."""
        if self.clip:
            self.holding = False
            if self.clip.name == "jump_smash" or (self.clip.contact - self.clip.hold_at) > 0.12:
                return
            if self.clip_t < self.clip.hold_at:
                if self.clip.hold_at - self.clip_t > 0.04:
                    self._from = dict(self._anim)
                    self._blend_t = 0.0
                    self._blend_len = 0.055
                self.clip_t = self.clip.hold_at

    # ---- anticipation API (driven by the game every frame)
    def set_readiness(self, r):
        """0 = relaxed carry between shots, 1 = athletic ready stance."""
        self._ready_tgt = max(0.0, min(1.0, r))

    def set_prep(self, kind, w=1.0):
        """Pre-set the racket for the incoming shot: kind in PREP (oh, bh_oh, fh, bh, fh_low, bh_low) or None."""
        self._prep_tgt = (kind if kind in PREP else None, max(0.0, min(1.0, w)))

    def split_step(self):
        """Small unweighting hop as the opponent strikes."""
        if self.clip is None and (self._split_t is None or self._split_t > 0.25):
            self._split_t = 0.0

    def _stance(self, dt):
        """Pose used whenever no stroke clip is playing."""
        if dt > 0.0:
            rate = 8.0 if self._ready_tgt > self._ready else 6.0
            self._ready += (self._ready_tgt - self._ready) * min(1.0, dt * rate)
            kind, wt = self._prep_tgt
            for k in self._prep_w:
                tgt = wt if k == kind else 0.0
                r = 6.5 if tgt > self._prep_w[k] else 8.0
                self._prep_w[k] += (tgt - self._prep_w[k]) * min(1.0, dt * r)
        p = blend(CARRY, READY, _smooth(self._ready))
        for k, w in self._prep_w.items():
            if w > 0.01:
                p = blend(p, PREP[k], _smooth(min(1.0, w)))
        if self._split_t is not None:
            if dt > 0.0:
                self._split_t += dt
            t = self._split_t
            if t >= 0.34:
                self._split_t = None
            else:
                p = dict(p)
                if t < 0.15:                       # unweight: small hop
                    p["jump"] = p["jump"] + 0.055 * math.sin(math.pi * t / 0.15)
                    p["drop"] = p["drop"] - 0.02 * math.sin(math.pi * t / 0.15)
                else:                              # land wide and loaded
                    f = (t - 0.15) / 0.19
                    p["drop"] = p["drop"] + 0.065 * math.sin(math.pi * f)
                wide = 0.05 * math.sin(math.pi * min(1.0, t / 0.34))
                p["fR"] = Vec3(p["fR"]) + Vec3(wide, 0, 0)
                p["fL"] = Vec3(p["fL"]) - Vec3(wide, 0, 0)
        return p

    @property
    def busy(self):
        return self.clip is not None and self.clip_t < self.clip.length - 0.15

    def racket_pos(self):
        return self.sweet.getPos(self.root.getParent())

    def _apply_idle(self, p, dt):
        """Live idle breathing, ~1.6 Hz athletic knee-spring bounce, subtle weight sway & poised racket."""
        target_w = 1.0 if self.clip is None else 0.0
        if dt > 0.0:
            self._idle_t += dt
            rate = 6.5 if target_w > self._idle_w else 12.0
            self._idle_w += (target_w - self._idle_w) * min(1.0, dt * rate)
        w = self._idle_w
        if w < 0.002:
            return
        t = self._idle_t
        stand_w = max(0.0, 1.0 - self._loco_k * 1.25) * w
        br = math.sin(t * 2.4)                         # ~0.38 Hz deep athletic breathing
        bn = math.sin(t * 2.0 * math.pi * 1.6) * (0.25 + 0.75 * self._ready)   # knee-spring only when alert
        sw = math.sin(t * 3.8)                         # gentle weight sway
        sw2 = math.cos(t * 3.8)
        # subtle chest/torso breathing (stays faintly alive even while walking/shuffling)
        ch = Vec3(*p["chest"])
        sp = Vec3(*p["spine"])
        pel = Vec3(*p["pelvis"])
        hd = Vec3(*p["head"])
        ch += Vec3(0.0, 1.5 * br * w, -0.85 * sw * stand_w)
        sp += Vec3(0.0, 0.7 * br * w, -0.35 * sw * stand_w)
        pel += Vec3(1.1 * sw * stand_w, -0.75 * bn * stand_w, 1.1 * sw * stand_w)
        hd += Vec3(-0.9 * sw * stand_w, -1.1 * br * w, 0.0)
        p["chest"] = ch; p["spine"] = sp; p["pelvis"] = pel; p["head"] = hd
        # athletic knee-spring bounce & subtle lateral weight transfer
        p["drop"] = p["drop"] + 0.013 * bn * stand_w
        p["hp"] = Vec3(p["hp"]) + Vec3(0.015 * sw * stand_w, 0.004 * bn * stand_w, 0.0)
        # natural poised racket & balance arm readiness float
        p["hR"] = Vec3(p["hR"]) + Vec3(0.012 * sw * stand_w, 0.009 * sw2 * stand_w,
                                       (0.007 * br * w - 0.006 * bn * stand_w))
        p["rD"] = Vec3(p["rD"]) + Vec3(0.036 * sw * stand_w, 0.024 * math.sin(t * 3.1) * stand_w, 0.0)
        p["hL"] = Vec3(p["hL"]) + Vec3(-0.009 * sw * stand_w, 0.006 * bn * stand_w,
                                       (0.006 * br * w - 0.005 * bn * stand_w))

    def _apply_hold_tension(self, p):
        """Coiled tension / charge breathing pulse while holding a swing (especially JS_COIL)."""
        if not (self.clip and self.holding and self.hold_timer > 0.0):
            return
        ht = self.hold_timer
        if self.clip.name == "jump_smash":
            ramp = min(1.0, ht / 0.85)
            pulse = math.sin(ht * 7.2)
            # deep grounded crouch tightens and breathes with coiled explosive energy (zero jump!)
            p["drop"] = p["drop"] + 0.024 * ramp + 0.008 * pulse
            pel = Vec3(*p["pelvis"]); ch = Vec3(*p["chest"]); sp = Vec3(*p["spine"])
            pel += Vec3(-4.0 * ramp, -2.5 * ramp - 0.8 * pulse, 0.0)
            sp += Vec3(-1.5 * ramp, -1.2 * ramp, 0.0)
            ch += Vec3(-3.5 * ramp, -1.8 * ramp + 1.1 * pulse, -1.2 * ramp)
            p["pelvis"] = pel; p["spine"] = sp; p["chest"] = ch
            p["hR"] = Vec3(p["hR"]) + Vec3(0.006 * pulse, -0.018 * ramp, 0.010 * pulse)
            p["hL"] = Vec3(p["hL"]) + Vec3(0.0, 0.012 * ramp, 0.010 * pulse)
        elif self.clip.name in ("serve_high", "serve_short"):
            br = math.sin(ht * 2.3)
            p["chest"] = Vec3(*p["chest"]) + Vec3(0.0, 1.0 * br, 0.0)
            p["hR"] = Vec3(p["hR"]) + Vec3(0.0, 0.0, 0.005 * br)
        else:
            ramp = min(1.0, ht / 0.75)
            pulse = math.sin(ht * 6.0)
            p["drop"] = p["drop"] + 0.010 * ramp + 0.004 * pulse
            p["chest"] = Vec3(*p["chest"]) + Vec3(-2.5 * ramp, 0.8 * pulse, 0.0)
            p["hR"] = Vec3(p["hR"]) + Vec3(0.0, -0.012 * ramp, 0.006 * pulse)

    def update(self, dt, world_vel):
        self.vel = Vec3(world_vel)
        h = math.radians(self.root.getH())
        ch, sh_ = math.cos(-h), math.sin(-h)
        lv = Vec3(world_vel.x * ch - world_vel.y * sh_, world_vel.x * sh_ + world_vel.y * ch, 0)
        speed = lv.length()
        self._blend_t += dt
        if self.clip is None and self._last_clip is not None:
            # clip was cleared from outside (e.g. rally reset): ease back to the ready stance
            self._from = dict(self._anim)
            self._blend_t = 0.0
            self._blend_len = 0.18
        if self.clip:
            cur = self.clip
            if self.holding:
                if self.clip_t < self.clip.hold_at:
                    self.clip_t = min(self.clip.hold_at, self.clip_t + dt * self.clip_speed)
                if self.clip_t >= self.clip.hold_at:
                    self.hold_timer += dt
            else:
                self.clip_t += dt * self.clip_speed
            if self.clip_t >= self.clip.length:
                self.clip = None
                if self._from is None:
                    self._from = sample_clip(cur, cur.length)
                    self._blend_t = 0.0
                    self._blend_len = 0.18
                anim = self._stance(dt)
            else:
                anim = sample_clip(self.clip, self.clip_t)
        else:
            anim = self._stance(dt)
        self._last_clip = self.clip
        if self._from is not None and self._blend_t < self._blend_len:
            anim = blend(self._from, anim, _smooth(self._blend_t / self._blend_len))
        else:
            self._from = None
        self._anim = anim
        p = dict(anim)
        self._apply_hold_tension(p)
        no_loco = self.clip is not None and self.clip.no_loco
        if no_loco:
            self._loco_k *= max(0.0, 1.0 - dt * 15.0)
            self._clip_damp *= max(0.0, 1.0 - dt * 15.0)
            self._decel_k *= max(0.0, 1.0 - dt * 12.0)
            self._foot_pitch["R"] *= max(0.0, 1.0 - dt * 15.0)
            self._foot_pitch["L"] *= max(0.0, 1.0 - dt * 15.0)
            self._prev_lv = lv
            self._prev_speed = speed
        else:
            self._locomotion(p, lv, speed, dt)
        self._apply_idle(p, dt)
        # head tracks target smoothly (no 1-frame snapping on state / visibility changes)
        tyaw, tpit = 0.0, 0.0
        if self.look_target is not None and not no_loco:
            lt = self.root.getRelativePoint(self.root.getParent(), self.look_target)
            yaw = math.degrees(math.atan2(-lt.x, max(0.3, lt.y)))
            pit = math.degrees(math.atan2(lt.z - 1.6, max(0.5, Vec3(lt.x, lt.y, 0).length())))
            wgt = 0.35 if self.clip else 0.62
            tyaw = max(-50.0, min(50.0, yaw)) * wgt
            tpit = max(-20.0, min(45.0, pit)) * 0.5
        if dt > 0.0:
            hr = min(1.0, dt * 10.5)
            self._head_yaw += (tyaw - self._head_yaw) * hr
            self._head_pit += (tpit - self._head_pit) * hr
        if abs(self._head_yaw) > 0.05 or abs(self._head_pit) > 0.05:
            p["head"] = Vec3(*p["head"]) + Vec3(self._head_yaw, self._head_pit, 0.0)
        self.pose = p
        self.apply_pose(p)

    def _locomotion(self, p, lv, speed, dt):
        """Layer a fluid athletic walk / run / shuffle cycle on top of the animated pose."""
        # smoothly damped transition into/out of clips:
        # NOTE: while holding serve stance before launch, keep full lower-body footsteps (no ice-skating!)
        serve_hold = self.clip is not None and self.clip.name in ("serve_high", "serve_short") and self.holding
        if self.clip is None:
            damp_tgt = 1.0
        elif serve_hold:
            damp_tgt = 0.92
        elif self.clip.name in ("cheer", "sad", "serve_high", "serve_short"):
            damp_tgt = 0.0
        elif self.clip.name == "jump_smash" and 0.06 <= self.clip_t <= 0.72:
            damp_tgt = 0.0
        else:
            damp_tgt = 0.52
        if dt > 0.0:
            drate = 13.0 if damp_tgt < self._clip_damp else 7.5
            self._clip_damp += (damp_tgt - self._clip_damp) * min(1.0, dt * drate)
            # local acceleration & braking deceleration cushioning
            raw_acc = (lv - self._prev_lv) / max(dt, 1e-3)
            raw_acc.x = max(-16.0, min(16.0, raw_acc.x))
            raw_acc.y = max(-16.0, min(16.0, raw_acc.y))
            self._acc_lv += (raw_acc - self._acc_lv) * min(1.0, dt * 8.0)
            decel_raw = max(0.0, self._prev_speed - speed) / max(dt, 1e-3)
            decel_tgt = min(1.0, decel_raw / 12.0) if self._prev_speed > 0.7 else 0.0
            self._decel_k += (decel_tgt - self._decel_k) * min(1.0, dt * (11.0 if decel_tgt > self._decel_k else 6.0))
            self._prev_lv = Vec3(lv)
            self._prev_speed = speed
        damp = self._clip_damp
        k_target = min(1.0, speed / 2.0) if speed > 0.08 else 0.0
        a = min(1.0, dt * (9.5 if k_target > self._loco_k else 7.5)) if dt > 0.0 else 0.0
        self._loco_k += (k_target - self._loco_k) * a
        k = self._loco_k
        # braking knee-bend cushioning applies smoothly even as speed reaches zero
        if self._decel_k > 0.01 and damp > 0.01:
            dk = self._decel_k * damp
            p["drop"] = p["drop"] + 0.048 * dk
            p["spine"] = Vec3(*p["spine"]) + Vec3(0.0, -2.2 * dk, 0.0)
            p["chest"] = Vec3(*p["chest"]) + Vec3(0.0, -1.8 * dk, 0.0)
        if k < 0.01 or damp < 0.01:
            if dt > 0.0:
                self._foot_pitch["R"] *= max(0.0, 1.0 - dt * 12.0)
                self._foot_pitch["L"] *= max(0.0, 1.0 - dt * 12.0)
            if k < 0.006:
                self.phase = 0.0
            return
        if speed > 0.14:
            want_dir = Vec3(lv) / speed
            if dt > 0.0:
                self._loco_dir += (want_dir - self._loco_dir) * min(1.0, dt * 11.5)
                if self._loco_dir.lengthSquared() > 1e-5:
                    self._loco_dir.normalize()
            else:
                self._loco_dir = want_dir
        d = self._loco_dir
        side = abs(d.x)
        # natural gait scaling: calm, full-stride walk at low speed -> athletic sprint at high speed
        run_f = max(0.0, min(1.0, (speed - 2.3) / 3.2))
        fwd_amp = (0.21 + 0.17 * run_f) * k * damp
        lat_amp = (0.12 + 0.055 * run_f) * k * damp
        amp = fwd_amp * (1.0 - side) + lat_amp * side
        freq = (1.32 + 0.72 * run_f + 0.28 * side) * (0.72 + 0.28 * k)
        freq = max(1.20, min(2.60, freq))
        self.phase += dt * freq * 2.0 * math.pi
        s0, c0 = math.sin(self.phase), math.cos(self.phase)
        # asymmetric natural stride sweep + smooth knee lift + heel-to-toe ankle articulation
        lift = ((0.088 + 0.052 * run_f) * (1.0 - side) + (0.062 + 0.022 * run_f) * side) * k * damp
        ankle_w = k * damp * (1.0 - 0.55 * side)
        for key, ph in (("R", self.phase), ("L", self.phase + math.pi)):
            sp_ = math.sin(ph)
            cp_ = math.cos(ph)
            sweep = sp_ + 0.11 * math.sin(2.0 * ph)
            swing = max(0.0, cp_)
            z_lift = (swing ** 0.85) * lift
            off = Vec3(d.x * amp * sweep, d.y * amp * sweep, z_lift)
            p["f" + key] = Vec3(p["f" + key]) + off
            # heel-strike dorsiflexion (+) as foot swings forward, toe push-off (-) behind body
            heel_up = max(0.0, sp_) * max(0.0, cp_ + 0.35) * 14.0
            toe_push = max(0.0, -sp_) * max(0.0, -cp_ + 0.45) * 21.0
            tgt_fp = (heel_up - toe_push) * ankle_w
            if dt > 0.0:
                self._foot_pitch[key] += (tgt_fp - self._foot_pitch[key]) * min(1.0, dt * 16.0)
            else:
                self._foot_pitch[key] = tgt_fp
        # smooth C2 double-frequency vertical bounce (zero V-cusp bobbing) + pelvic lateral weight shift
        bounce = 0.5 * (1.0 - math.cos(2.0 * self.phase - 0.35))
        p["drop"] = p["drop"] + (0.026 * bounce + 0.018 + 0.014 * run_f) * k * damp
        wshift = -0.024 * s0 * k * damp * (1.0 - 0.45 * side)
        p["hp"] = Vec3(p["hp"]) + Vec3(wshift, 0.008 * bounce * k * damp, 0.0)
        # moving back: open hips side-on (chasse to rear court); gentler during serve positioning
        back_w = 0.35 if serve_hold else 1.0
        back = max(0.0, min(1.0, (-d.y - 0.3) / 0.5)) * k * damp * back_w
        turn = -30.0 * back * (1.0 if d.x >= -0.3 else -0.6)
        # smooth forward/lateral acceleration tilt + rhythmic shoulder-hip counter-rotation
        lean_scale = 0.45 if serve_hold else 1.0
        lean_p = max(-14.0, min(12.0, -lv.y * 2.1 - self._acc_lv.y * 0.48)) * damp * lean_scale
        lean_r = max(-12.0, min(12.0, lv.x * 1.65 + self._acc_lv.x * 0.40)) * damp * lean_scale
        twist = (7.4 + 2.4 * run_f) * s0 * k * (1.0 - 0.62 * side) * damp * (0.45 if serve_hold else 1.0)
        hip_roll = -2.5 * s0 * k * damp * (1.0 - 0.4 * side)
        pel = Vec3(*p["pelvis"])
        pel += Vec3(turn + twist, lean_p * 0.52, lean_r * 0.50 + hip_roll)
        p["pelvis"] = pel
        p["yR"] = p["yR"] + turn * 1.15
        p["yL"] = p["yL"] + turn * 0.80
        sp = Vec3(*p["spine"])
        sp += Vec3(-twist * 0.45, lean_p * 0.25, lean_r * 0.22 - hip_roll * 0.45)
        p["spine"] = sp
        ch_ = Vec3(*p["chest"])
        ch_ += Vec3(-twist * 0.88, lean_p * 0.26, lean_r * 0.24 - hip_roll * 0.70)
        p["chest"] = ch_
        # head counter-stabilizes tilt smoothly so gaze stays steady
        p["head"] = Vec3(*p["head"]) + Vec3(twist * 0.32, -lean_p * 0.36, -lean_r * 0.28)
        # upper arms: keep steady when holding the shuttle in serve stance, swing fluidly during normal movement
        arm_w = 0.08 if serve_hold else 1.0
        # left arm swings naturally opposite to left leg (and balances outward on lateral shuffle)
        p["hL"] = Vec3(p["hL"]) + Vec3(-0.048 * d.x * k * damp * arm_w,
                                       (0.18 + 0.07 * run_f) * s0 * k * (1.0 - 0.52 * side) * damp * arm_w,
                                       (0.038 * bounce + 0.014 * run_f) * k * damp * arm_w)
        # organic racket-arm balance sway during free movement (stays poised in front, never stiff)
        free_arm = (1.0 if self.clip is None else 0.0) * k * damp
        if free_arm > 0.01:
            p["hR"] = Vec3(p["hR"]) + Vec3(-0.028 * d.x * free_arm - 0.020 * s0 * free_arm,
                                           -(0.056 + 0.028 * run_f) * s0 * (1.0 - 0.48 * side) * free_arm,
                                           0.024 * bounce * free_arm)
            p["rD"] = Vec3(p["rD"]) + Vec3(0.068 * d.x * free_arm - 0.052 * s0 * free_arm,
                                           0.055 * d.y * free_arm + 0.036 * c0 * free_arm,
                                           0.0)

    def apply_pose(self, p):
        jump = p["jump"]
        if self.clip and self.clip.jump:
            t0, t1, hh = self.clip.jump
            if t0 < self.clip_t < t1:
                f = (self.clip_t - t0) / (t1 - t0)
                jump = 4 * hh * f * (1 - f)
        self.jump_h = jump
        hp = Vec3(p["hp"])
        self.hips.setPos(hp.x, hp.y, HIP_H - p["drop"] + jump)
        self.hips.setHpr(*tuple(p["pelvis"]))
        self.spine.setHpr(*tuple(p["spine"]))
        self.chest.setHpr(*tuple(p["chest"]))
        self.head.setHpr(*tuple(p["head"]))
        # arms
        for side in ("R", "L"):
            s = self.sh[side]
            start = s.getPos()
            tgt = Vec3(p["h" + side])
            pole = Vec3(p["e" + side])
            q, ang, _ = two_bone(start, tgt, pole, UPPER, FORE)
            s.setQuat(q)
            self.el[side].setHpr(0, ang, 0)
        # racket wrist orientation (chest space)
        D = _norm(p["rD"])
        z = -D
        U = Vec3(p["rU"])
        y = U - z * U.dot(z)
        if y.lengthSquared() < 1e-6:
            y = Vec3(1, 0, 0) - z * z.x
        y = _norm(y)
        x = _norm(y.cross(z))
        y = z.cross(x)
        self.wr["R"].setQuat(self.chest, basis_quat(x, y, z))
        self.wr["L"].setHpr(0, 15, 0)
        # legs (targets in root space)
        reach = (THIGH + SHIN) * 0.985
        # smooth prone factor (0 upright -> 1 horizontal dive) so knees point downward and toes drag
        prone = max(0.0, min(1.0, (p["drop"] - 0.42) / 0.25))
        air_toe = min(18.0, max(0.0, jump - 0.05) * 40.0) * (1.0 - prone)
        for side, sx in (("R", 1), ("L", -1)):
            f = Vec3(p["f" + side])
            tgt_root = Vec3(sx * 0.15, 0, ANKLE_H + jump * 0.6) + f
            tgt_root.z = max(ANKLE_H + (jump * 0.4 if jump > 0 else 0), tgt_root.z)
            th = self.thigh[side]
            start_root = self.root.getRelativePoint(self.hips, th.getPos())
            # rise onto the toes when the foot is out of reach (no knee snap / sliding)
            heel = 0.0
            dd = tgt_root - start_root
            if dd.length() > reach:
                horiz = Vec3(dd.x, dd.y, 0).length()
                need_z = math.sqrt(max(0.0, reach * reach - horiz * horiz))
                raise_z = (-dd.z) - need_z
                heel = max(0.0, min(0.10, raise_z))
                tgt_root.z += heel
            yaw = p["y" + side]
            yr = math.radians(yaw)
            fwd = Vec3(-math.sin(yr), math.cos(yr), 0)
            tgt = self.hips.getRelativePoint(self.root, tgt_root)
            horiz_d = Vec3(dd.x, dd.y, 0).length()
            behind = max(0.0, min(1.0, (horiz_d - 0.35) / 0.30)) * prone
            pole_root = (fwd + Vec3(sx * 0.14, 0, 0.15 * prone)) * (1.0 - behind) + Vec3(sx * 0.35, 0, -0.30) * behind
            pole = self.hips.getRelativeVector(self.root, pole_root)
            start = th.getPos()
            q, ang, kn_h = two_bone(start, tgt, pole, THIGH, SHIN)
            if self.root.getRelativePoint(self.hips, kn_h).z < 0.08:
                pole = self.hips.getRelativeVector(self.root, fwd + Vec3(sx * 0.25, 0.0, 1.2))
                q, ang, _ = two_bone(start, tgt, pole, THIGH, SHIN)
            th.setQuat(q)
            self.shin[side].setHpr(0, ang, 0)
            lifted = tgt_root.z - ANKLE_H - heel - max(0.0, jump * 0.6)
            fp_ang = self._foot_pitch.get(side, 0.0) * (1.0 - prone)
            toe = fp_ang - min(35.0, heel * 420.0) - min(12.0, max(0.0, lifted) * 75.0) - air_toe - 122.0 * behind
            self.foot[side].setHpr(self.root, Vec3(yaw, toe, 0))

    # positions (world helpers)
    def pos(self):
        return self.root.getPos()


# ====================================================================== helpers for the game
_CONTACT_CACHE = None


def measure_contact_offsets():
    """For each stroke clip, pose a temporary character at clip.contact and return
    {clip_name: Vec3 sweet-spot position in the character's root space}. Used by the game to know where
    the racket meets the shuttle (e.g. clear ~ (0.2, 0.3, 2.6)).

    Works without a window (pure scene-graph math).  Includes the jump height for jump_smash.
    The result is cached; a copy is returned."""
    global _CONTACT_CACHE
    if _CONTACT_CACHE is None:
        global _LIGHT_BUILD
        tmp = NodePath("contact_probe")
        _LIGHT_BUILD = True          # only the skeleton + racket matter for the measurement
        try:
            c = Character(tmp, "probe", (1, 1, 1, 1), (0, 0, 0, 1))
        finally:
            _LIGHT_BUILD = False
        out = {}
        for name, clip in CLIPS.items():
            if clip.contact >= clip.length:
                continue
            c.play(name)
            c._from = None
            c.clip_t = clip.contact
            c.update(0.0, Vec3(0, 0, 0))
            out[name] = Vec3(c.sweet.getPos(c.root))
        tmp.removeNode()
        _CONTACT_CACHE = out
    return {k: Vec3(v) for k, v in _CONTACT_CACHE.items()}
