"""High-Detail Sculpted Spectator Crowd & Multi-Layered Crowd Animation System.

Self-contained procedural crowd module for the grand tournament arena.
Matches the exact stand geometry contract of part_architecture.py:
  dict(name, pos=(x, y, z), h=heading_deg, width=w, rows=r,
       rise=step_h, tread=step_d, aisles=(...))

Inside each stand node (setPos(*pos), setH(h)):
  - Local +Y faces the court; -Y climbs away from the court.
  - Row r (0..rows-1) has riser top surface at z = (r + 1) * rise and tread center y = -r * tread.
  - Spectator sits at y_seat = -r * tread + 0.04, z_seat = (r + 1) * rise + 0.14.
  - Skips any x within 0.62m of aisle_frac * width.
"""

import array
import math
import os
import random
import struct
import sys

from panda3d.core import (
    ColorBlendAttrib,
    Geom,
    GeomNode,
    GeomTriangles,
    GeomVertexData,
    GeomVertexFormat,
    GeomVertexReader,
    GeomVertexWriter,
    NodePath,
    PNMImage,
    SamplerState,
    Texture,
    TransparencyAttrib,
    Vec3,
)

try:
    from . import meshes as M
    from . import shaders as S
except ImportError:
    _game_root = r"e:\桌面\羽毛球-gemini"
    if os.path.isdir(_game_root) and _game_root not in sys.path:
        sys.path.insert(0, _game_root)
    from game import meshes as M
    from game import shaders as S


# ---------------------------------------------------------------------------
# Natural Tournament Audience Palette (cohesive grand-theatre championship)
# ---------------------------------------------------------------------------

# (rgb, weight) for torsos / jackets / tournament jerseys
_SHIRT_PALETTE = [
    ((0.10, 0.14, 0.26), 14),  # rich navy
    ((0.17, 0.19, 0.23), 13),  # slate charcoal
    ((0.11, 0.12, 0.16), 10),  # midnight ink
    ((0.86, 0.87, 0.89), 9),   # crisp off-white
    ((0.82, 0.78, 0.70), 8),   # warm cream / oatmeal
    ((0.42, 0.34, 0.58), 9),   # muted lavender fan tee
    ((0.30, 0.18, 0.36), 7),   # deep plum / aubergine
    ((0.44, 0.14, 0.18), 7),   # rich burgundy / wine
    ((0.14, 0.30, 0.22), 6),   # forest green
    ((0.26, 0.40, 0.56), 8),   # soft denim blue
    ((0.62, 0.31, 0.22), 5),   # warm terracotta
    ((0.82, 0.64, 0.22), 3),   # supporter gold jersey (occasional)
    ((0.74, 0.17, 0.20), 3),   # supporter crimson jersey (occasional)
]
_SHIRT_COLORS = [c for c, _ in _SHIRT_PALETTE]
_SHIRT_WEIGHTS = [w for _, w in _SHIRT_PALETTE]

_ACCENT_COLORS = [
    (0.88, 0.74, 0.30),  # tournament gold
    (0.92, 0.92, 0.94),  # crisp white
    (0.56, 0.44, 0.78),  # lavender accent
    (0.76, 0.20, 0.24),  # supporter crimson
    (0.14, 0.20, 0.36),  # deep navy trim
    (0.78, 0.74, 0.65),  # warm cream trim
]

_PANTS_PALETTE = [
    (0.11, 0.15, 0.23),  # dark indigo denim
    (0.14, 0.15, 0.18),  # charcoal slacks
    (0.09, 0.11, 0.18),  # deep navy trousers
    (0.22, 0.19, 0.16),  # dark khaki / espresso
    (0.19, 0.24, 0.33),  # washed slate denim
]

_SKIN_PALETTE = [
    (0.91, 0.77, 0.66),  # fair warm
    (0.87, 0.71, 0.57),  # light peach
    (0.83, 0.66, 0.51),  # medium warm
    (0.75, 0.57, 0.42),  # golden tan
    (0.63, 0.46, 0.33),  # olive / warm bronze
    (0.47, 0.33, 0.23),  # rich brown
    (0.34, 0.23, 0.17),  # deep umber
]

_HAIR_PALETTE = [
    (0.07, 0.07, 0.09),  # jet black
    (0.13, 0.09, 0.07),  # dark espresso
    (0.26, 0.16, 0.10),  # warm chestnut
    (0.58, 0.47, 0.30),  # sandy blonde
    (0.54, 0.56, 0.59),  # silver grey
    (0.35, 0.16, 0.10),  # deep auburn
]

_CAP_PALETTE = [
    (0.10, 0.15, 0.30),  # tournament navy
    (0.16, 0.17, 0.20),  # charcoal
    (0.36, 0.24, 0.48),  # royal plum
    (0.48, 0.14, 0.18),  # burgundy
    (0.84, 0.81, 0.74),  # cream
    (0.14, 0.28, 0.20),  # forest
]

_BEANIE_PALETTE = [
    (0.16, 0.17, 0.20),  # charcoal knit
    (0.46, 0.15, 0.20),  # burgundy knit
    (0.12, 0.17, 0.30),  # navy knit
    (0.74, 0.69, 0.60),  # oatmeal knit
    (0.40, 0.35, 0.52),  # muted lavender knit
]

# Glowing thundersticks (S.unlit)
_STICK_COLORS = [
    (0.78, 0.56, 1.00),  # lavender glow
    (1.00, 0.84, 0.30),  # tournament gold glow
    (1.00, 0.30, 0.36),  # supporter crimson glow
    (0.34, 0.90, 1.00),  # electric cyan glow
]

# Cheering towels / mini flags (SMASH tournament colors)
_FLAG_COLORS = [
    ((0.56, 0.42, 0.82), (0.92, 0.78, 0.32)),  # lavender + gold
    ((0.90, 0.72, 0.24), (0.12, 0.16, 0.32)),  # gold + navy
    ((0.80, 0.18, 0.22), (0.94, 0.94, 0.96)),  # crimson + white
    ((0.93, 0.93, 0.96), (0.50, 0.38, 0.76)),  # white + lavender
]


def _jitter_col(rgb, rng, scale=1.0, spread=0.07):
    f = scale * rng.uniform(1.0 - spread, 1.0 + spread)
    return (
        max(0.0, min(1.0, rgb[0] * f)),
        max(0.0, min(1.0, rgb[1] * f)),
        max(0.0, min(1.0, rgb[2] * f)),
    )


def _clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


# ---------------------------------------------------------------------------
# Fast Mesh Template Extraction & Batched GeomNode Accumulator
# ---------------------------------------------------------------------------

_V3N3C4T2_PACK = struct.Struct("<6f4B2f").pack_into
_V3N3C4T2_STRIDE = 36


def _extract_np_template(np_):
    """Extract (verts_xyz, norms_xyz, tris) from a Panda3D NodePath built via M.loft/M.box/etc."""
    gn = np_.node()
    geom = gn.getGeom(0)
    vdata = geom.getVertexData()
    vr = GeomVertexReader(vdata, "vertex")
    nr = GeomVertexReader(vdata, "normal")
    verts = []
    norms = []
    while not vr.isAtEnd():
        v = vr.getData3f()
        n = nr.getData3f()
        verts.append((v.x, v.y, v.z))
        norms.append((n.x, n.y, n.z))
    tris = []
    for p_idx in range(geom.getNumPrimitives()):
        prim = geom.getPrimitive(p_idx).decompose()
        for k in range(prim.getNumPrimitives()):
            s = prim.getPrimitiveStart(k)
            tris.append((prim.getVertex(s), prim.getVertex(s + 1), prim.getVertex(s + 2)))
    return verts, norms, tris


def _make_loft_template(sections, segs, power=2.0, cap_top=False, peak_top=None, ring_tags=None):
    """Build a sculpted loft template using M.loft (smooth normals) with optional lean cap or dome peak.

    Returns (verts, norms, tris, tags) where tags[i] is the section/ring index of vertex i.
    """
    np_ = M.loft(sections, segs=segs, color=(1, 1, 1, 1), name="tpl", power=power, close=False)
    verts, norms, tris = _extract_np_template(np_)
    nr = len(sections)
    if ring_tags is None:
        tags = [i for i in range(nr) for _ in range(segs)]
    else:
        tags = [ring_tags[i] for i in range(nr) for _ in range(segs)]

    up = 1.0 if sections[-1][0] > sections[0][0] else -1.0
    top_off = (nr - 1) * segs

    if peak_top is not None and segs >= 3:
        # Rounded dome apex vertex sharing the top ring (segs tris, smooth dome shading)
        px, py, pz = peak_top
        apex_idx = len(verts)
        verts.append((px, py, pz))
        norms.append((0.0, 0.0, up))
        tags.append(tags[top_off])
        for j in range(segs):
            a = top_off + j
            b = top_off + (j + 1) % segs
            if up > 0:
                tris.append((a, b, apex_idx))
            else:
                tris.append((a, apex_idx, b))
    elif cap_top and segs >= 3:
        # Lean convex fan cap (segs - 2 tris)
        base = len(verts)
        for j in range(segs):
            verts.append(verts[top_off + j])
            norms.append((0.0, 0.0, up))
            tags.append(tags[top_off + j])
        for j in range(1, segs - 1):
            if up > 0:
                tris.append((base, base + j, base + j + 1))
            else:
                tris.append((base, base + j + 1, base + j))

    return verts, norms, tris, tags


def _make_tube_segment(p0, p1, r0, r1, segs=3, cap_end=False, tag=0):
    """Build a sleek tapered tube along arbitrary 3D segment p0 -> p1."""
    v0 = Vec3(*p0)
    v1 = Vec3(*p1)
    d = v1 - v0
    if d.lengthSquared() < 1e-10:
        d = Vec3(0, 0, 1)
    d.normalize()
    ref = Vec3(0, 0, 1) if abs(d.z) < 0.85 else Vec3(1, 0, 0)
    u = d.cross(ref)
    u.normalize()
    w = d.cross(u)
    w.normalize()

    verts = []
    norms = []
    tags = []
    for ring_idx, (pt, rad) in enumerate(((v0, r0), (v1, r1))):
        for j in range(segs):
            a = 2.0 * math.pi * (j + 0.5) / segs
            ca, sa = math.cos(a), math.sin(a)
            n = u * ca + w * sa
            p = pt + n * rad
            verts.append((p.x, p.y, p.z))
            norms.append((n.x, n.y, n.z))
            tags.append(tag if isinstance(tag, int) else tag[ring_idx])

    tris = []
    for j in range(segs):
        j2 = (j + 1) % segs
        a = j
        b = j2
        c = segs + j
        d_idx = segs + j2
        tris.append((a, b, d_idx))
        tris.append((a, d_idx, c))

    if cap_end and segs >= 3:
        base = len(verts)
        for j in range(segs):
            verts.append(verts[segs + j])
            norms.append((d.x, d.y, d.z))
            tags.append(tags[segs + j])
        for j in range(1, segs - 1):
            tris.append((base, base + j, base + j + 1))

    return verts, norms, tris, tags


def _make_bent_arm_tip(p0, p1, p2, r0, r1, segs=3, ring_tags=(0, 1, 1)):
    """Sleek bent arm (shoulder -> elbow -> tapered hand tip) in 3*segs = 9 tris!"""
    pts = [Vec3(*p0), Vec3(*p1), Vec3(*p2)]
    t0 = pts[1] - pts[0]
    t1 = pts[2] - pts[0]
    t2 = pts[2] - pts[1]
    for t in (t0, t1, t2):
        if t.lengthSquared() < 1e-10:
            t.set(0, 0, 1)
        else:
            t.normalize()

    verts, norms, tags = [], [], []
    prev_u = None
    for i, (pt, rad, tang) in enumerate(((pts[0], r0, t0), (pts[1], r1, t1))):
        if prev_u is None:
            ref = Vec3(0, 0, 1) if abs(tang.z) < 0.85 else Vec3(1, 0, 0)
            u = tang.cross(ref)
            u.normalize()
        else:
            u = prev_u - tang * prev_u.dot(tang)
            if u.lengthSquared() < 1e-8:
                ref = Vec3(0, 0, 1) if abs(tang.z) < 0.85 else Vec3(1, 0, 0)
                u = tang.cross(ref)
            u.normalize()
        prev_u = u
        w = tang.cross(u)
        w.normalize()
        for j in range(segs):
            a = 2.0 * math.pi * (j + 0.5) / segs
            n = u * math.cos(a) + w * math.sin(a)
            p = pt + n * rad
            verts.append((p.x, p.y, p.z))
            norms.append((n.x, n.y, n.z))
            tags.append(ring_tags[i])

    # Hand apex at p2
    tip_idx = len(verts)
    verts.append((pts[2].x, pts[2].y, pts[2].z))
    norms.append((t2.x, t2.y, t2.z))
    tags.append(ring_tags[2])

    tris = []
    for j in range(segs):
        j2 = (j + 1) % segs
        # Upper arm band (2 tris/face)
        tris.append((j, j2, segs + j2))
        tris.append((j, segs + j2, segs + j))
        # Tapered forearm-to-hand cone (1 tri/face)
        tris.append((segs + j, segs + j2, tip_idx))

    return verts, norms, tris, tags


def _make_seated_leg_template(side, full_shin=True):
    """Seated thigh + knee (+ shin for exposed rows), resting cleanly atop molded seat pan.

    Seat pan top in part_architecture.py is at z_local = +0.117 (z_top + 0.257),
    front edge at y_local = +0.075, and riser floor at z_local = -0.14 (z_top).
    """
    sx = float(side)
    # 3-point visible C-profile (outer, top/front, inner): 2 quads = 4 tris per band
    hip = (sx * 0.084, 0.032, 0.122)
    knee = (sx * 0.088, 0.232, 0.114)
    ankle = (sx * 0.092, 0.278, -0.132)

    def _thigh_ring(center, rx, rz):
        cx, cy, cz = center
        pts = [
            (cx + sx * rx, cy, cz - rz * 0.35),
            (cx, cy, cz + rz),
            (cx - sx * rx, cy, cz - rz * 0.35),
        ]
        nrm = [
            (sx * 0.90, 0.0, 0.44),
            (0.0, 0.10, 0.99),
            (-sx * 0.90, 0.0, 0.44),
        ]
        return pts, nrm

    def _shin_ring(center, rx, ry):
        cx, cy, cz = center
        pts = [
            (cx + sx * rx, cy - ry * 0.35, cz),
            (cx, cy + ry, cz),
            (cx - sx * rx, cy - ry * 0.35, cz),
        ]
        nrm = [
            (sx * 0.90, 0.44, 0.0),
            (0.0, 0.99, 0.10),
            (-sx * 0.90, 0.44, 0.0),
        ]
        return pts, nrm

    r0p, r0n = _thigh_ring(hip, 0.060, 0.034)
    r1p, r1n = _thigh_ring(knee, 0.052, 0.038)
    verts = r0p + r1p
    norms = r0n + r1n
    tags = [0] * 6
    tris = []

    for j in range(2):
        if sx > 0:
            tris.append((j, 3 + j, 3 + j + 1))
            tris.append((j, 3 + j + 1, j + 1))
        else:
            tris.append((j, 3 + j + 1, 3 + j))
            tris.append((j, j + 1, 3 + j + 1))

    if full_shin:
        r2p, r2n = _shin_ring((knee[0], knee[1] + 0.006, knee[2] - 0.014), 0.048, 0.046)
        r3p, r3n = _shin_ring(ankle, 0.038, 0.044)
        o2 = len(verts)
        verts.extend(r2p)
        verts.extend(r3p)
        norms.extend(r2n)
        norms.extend(r3n)
        tags.extend([0, 0, 0, 1, 1, 1])  # tag 1 = shoe/ankle tint
        o3 = o2 + 3
        for j in range(2):
            if sx > 0:
                tris.append((o2 + j, o3 + j, o3 + j + 1))
                tris.append((o2 + j, o3 + j + 1, o2 + j + 1))
            else:
                tris.append((o2 + j, o3 + j + 1, o3 + j))
                tris.append((o2 + j, o2 + j + 1, o3 + j + 1))

    return verts, norms, tris, tags


def _merge_templates(*tpls):
    """Concatenate multiple (verts, norms, tris, tags) templates into one."""
    verts, norms, tris, tags = [], [], [], []
    for v, n, t, tg in tpls:
        off = len(verts)
        verts.extend(v)
        norms.extend(n)
        tags.extend(tg)
        for i0, i1, i2 in t:
            tris.append((i0 + off, i1 + off, i2 + off))
    return verts, norms, tris, tags


class _MeshAccum:
    """Fast batched accumulator producing a single flat Panda3D GeomNode (V3n3c4t2)."""

    __slots__ = ("verts", "norms", "cols", "tris", "_n")

    def __init__(self):
        self.verts = []
        self.norms = []
        self.cols = []
        self.tris = array.array("I")
        self._n = 0

    @property
    def num_verts(self):
        return self._n

    @property
    def num_tris(self):
        return len(self.tris) // 3

    def stamp(self, tpl, tx, ty, tz, cos_h, sin_h, sx, sy, sz, color_map):
        """Transform and append template into accumulator."""
        v_list, n_list, t_list, tg_list = tpl
        off = self._n
        verts = self.verts
        norms = self.norms
        cols = self.cols

        if isinstance(color_map, tuple) and len(color_map) >= 3 and isinstance(color_map[0], (int, float)):
            c_byte = (
                int(color_map[0] * 255.0 + 0.5),
                int(color_map[1] * 255.0 + 0.5),
                int(color_map[2] * 255.0 + 0.5),
                255,
            )
            tag_bytes = None
        else:
            c_byte = None
            tag_bytes = {
                k: (
                    int(rgb[0] * 255.0 + 0.5),
                    int(rgb[1] * 255.0 + 0.5),
                    int(rgb[2] * 255.0 + 0.5),
                    255,
                )
                for k, rgb in color_map.items()
            }

        for i in range(len(v_list)):
            vx, vy, vz = v_list[i]
            vx *= sx
            vy *= sy
            vz *= sz
            wx = vx * cos_h - vy * sin_h + tx
            wy = vx * sin_h + vy * cos_h + ty
            wz = vz + tz
            verts.append((wx, wy, wz))

            nx, ny, nz = n_list[i]
            rnx = nx * cos_h - ny * sin_h
            rny = nx * sin_h + ny * cos_h
            norms.append((rnx, rny, nz))

            cols.append(c_byte if c_byte is not None else tag_bytes[tg_list[i]])

        tris = self.tris
        for i0, i1, i2 in t_list:
            tris.append(i0 + off)
            tris.append(i1 + off)
            tris.append(i2 + off)

        self._n = off + len(v_list)

    def build(self, name, origin=(0.0, 0.0, 0.0)):
        """Finalize into a single GeomNode NodePath with vertices shifted relative to origin."""
        n = self._n
        if n == 0 or len(self.tris) == 0:
            return None

        ox, oy, oz = origin
        fmt = GeomVertexFormat.getV3n3c4t2()
        vdata = GeomVertexData(name, fmt, Geom.UHStatic)
        vdata.setNumRows(n)

        verts = self.verts
        norms = self.norms
        cols = self.cols

        if fmt.getArray(0).getStride() == _V3N3C4T2_STRIDE:
            buf = bytearray(n * _V3N3C4T2_STRIDE)
            pack = _V3N3C4T2_PACK
            for i in range(n):
                vx, vy, vz = verts[i]
                nx, ny, nz = norms[i]
                r, g, b, a = cols[i]
                pack(buf, i * 36, vx - ox, vy - oy, vz - oz, nx, ny, nz, r, g, b, a, 0.5, 0.5)
            vdata.modifyArray(0).modifyHandle().setData(bytes(buf))
        else:
            vw = GeomVertexWriter(vdata, "vertex")
            nw = GeomVertexWriter(vdata, "normal")
            cw = GeomVertexWriter(vdata, "color")
            tw = GeomVertexWriter(vdata, "texcoord")
            for i in range(n):
                vx, vy, vz = verts[i]
                nx, ny, nz = norms[i]
                r, g, b, a = cols[i]
                vw.addData3f(vx - ox, vy - oy, vz - oz)
                nw.addData3f(nx, ny, nz)
                cw.addData4f(r / 255.0, g / 255.0, b / 255.0, a / 255.0)
                tw.addData2f(0.5, 0.5)

        prim = GeomTriangles(Geom.UHStatic)
        if n <= 65535:
            prim.setIndexType(Geom.NTUint16)
            idx16 = array.array("H", self.tris)
            prim.modifyVertices().modifyHandle().setData(idx16.tobytes())
        else:
            prim.setIndexType(Geom.NTUint32)
            prim.modifyVertices().modifyHandle().setData(self.tris.tobytes())

        geom = Geom(vdata)
        geom.addPrimitive(prim)
        gnode = GeomNode(name)
        gnode.addGeom(geom)
        return NodePath(gnode)


# ---------------------------------------------------------------------------
# Sculpted Spectator Template Library (built once & cached)
# ---------------------------------------------------------------------------

_TEMPLATES_CACHE = None


def _build_templates():
    global _TEMPLATES_CACHE
    if _TEMPLATES_CACHE is not None:
        return _TEMPLATES_CACHE

    T = {}

    # All vertical heights calibrated to part_architecture.py molded seats:
    # seat pan top = z_local +0.117, backrest top = z_local +0.505, riser floor = z_local -0.14.

    # 1. Lower-bowl tapered sculpted torso (waist -> broad chest/shoulders -> collar, segs=5 = 20 tris)
    #    Bottom waist ring at z=0.145 rests cleanly atop dark thighs with zero clipping V-notches.
    #    tag 0 = base shirt, tag 1 = chest/shoulder stripe accent (0 extra tris!)
    T["torso_lower"] = _make_loft_template(
        [
            (0.145, 0.156, 0.104, 0.0, -0.004),
            (0.39, 0.214, 0.114, 0.0, 0.006),
            (0.50, 0.068, 0.062, 0.0, 0.014),
        ],
        segs=5,
        power=2.25,
        ring_tags=(0, 1, 0),
    )

    # Rear lower-bowl lean sculpted torso (segs=4 = 16 tris)
    T["torso_lower_far"] = _make_loft_template(
        [
            (0.145, 0.156, 0.104, 0.0, -0.004),
            (0.39, 0.214, 0.114, 0.0, 0.006),
            (0.50, 0.070, 0.064, 0.0, 0.014),
        ],
        segs=4,
        power=2.2,
        ring_tags=(0, 1, 0),
    )

    # Collar / supporter scarf accent (10 tris)
    T["collar"] = _make_loft_template(
        [
            (0.425, 0.148, 0.106, 0.0, 0.014),
            (0.505, 0.088, 0.082, 0.0, 0.016),
        ],
        segs=5,
        power=2.2,
        ring_tags=(0, 0),
    )

    # Seated legs: front rows get full thighs + knees + shins (16 tris); occluded rear rows get thighs + knees (8 tris)
    T["legs_full"] = _merge_templates(
        _make_seated_leg_template(-1, full_shin=True),
        _make_seated_leg_template(1, full_shin=True),
    )
    T["legs_thighs"] = _merge_templates(
        _make_seated_leg_template(-1, full_shin=False),
        _make_seated_leg_template(1, full_shin=False),
    )

    # Integrated sculpted Neck + Head (segs=5: neck -> jaw/cheek -> brow -> rounded crown -> flat dome)
    # tag 1 = shaded neck skin, tag 0 = face/head skin
    T["head_lower"] = _make_loft_template(
        [
            (0.485, 0.046, 0.048, 0.0, 0.015),  # neck base
            (0.578, 0.066, 0.074, 0.0, 0.025),  # jaw / chin
            (0.675, 0.090, 0.098, 0.0, 0.020),  # cheeks / temples
            (0.742, 0.062, 0.068, 0.0, 0.015),  # rounded crown ring
        ],
        segs=5,
        power=2.0,
        peak_top=(0.0, 0.014, 0.774),
        ring_tags=(1, 0, 0, 0),
    )

    # Rear lower-bowl sculpted Head (segs=4, rounded crown + flatter dome = 20 tris)
    T["head_lower_far"] = _make_loft_template(
        [
            (0.545, 0.064, 0.072, 0.0, 0.022),
            (0.675, 0.090, 0.098, 0.0, 0.020),
            (0.742, 0.062, 0.068, 0.0, 0.015),
        ],
        segs=4,
        power=2.0,
        peak_top=(0.0, 0.014, 0.774),
        ring_tags=(0, 0, 0),
    )

    # Rear lower-bowl rounded hair dome (segs=4, cleanly encloses rounded head_lower_far)
    T["hair_far_dome"] = _make_loft_template(
        [
            (0.668, 0.096, 0.104, 0.0, 0.014),
            (0.744, 0.067, 0.073, 0.0, 0.015),
        ],
        segs=4,
        power=2.0,
        peak_top=(0.0, 0.014, 0.779),
        ring_tags=(0, 0),
    )

    # Upper-bowl lean 4-tri hair cap (lowered apex z=0.758, matching head_upper z=0.752)
    h_u_v = [
        (-0.095, 0.008, 0.672),
        (0.000, 0.106, 0.680),
        (0.095, 0.008, 0.672),
        (0.000, -0.098, 0.664),
        (0.000, 0.008, 0.758),
    ]
    h_u_n = [(-0.82, 0.0, 0.57), (0.0, 0.82, 0.57), (0.82, 0.0, 0.57), (0.0, -0.82, 0.57), (0.0, 0.0, 1.0)]
    h_u_t = [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)]
    T["hair_upper_dome"] = (h_u_v, h_u_n, h_u_t, [0] * 5)

    # 5 Varied Hair / Hat Styles (aligned to rounded head z=0.58..0.774, segs=5)
    # (1) Short cropped hair (rounded dome cleanly covering crown)
    T["hair_short"] = _make_loft_template(
        [
            (0.665, 0.095, 0.103, 0.0, 0.012),
            (0.745, 0.067, 0.073, 0.0, 0.015),
        ],
        segs=5,
        power=2.0,
        peak_top=(0.0, 0.014, 0.779),
        ring_tags=(0, 0),
    )

    # (2) Bob / medium layered hair (fuller back & sides framing jaw + rounded crown)
    T["hair_bob"] = _make_loft_template(
        [
            (0.575, 0.104, 0.102, 0.0, -0.014),
            (0.688, 0.098, 0.104, 0.0, 0.008),
            (0.745, 0.067, 0.073, 0.0, 0.015),
        ],
        segs=5,
        power=2.0,
        peak_top=(0.0, 0.014, 0.780),
        ring_tags=(0, 0, 0),
    )

    # (3) High ponytail (skullcap + angled back tuft)
    ponytail_tuft = _make_tube_segment(
        (0.0, -0.068, 0.728), (0.0, -0.178, 0.598), 0.036, 0.012, segs=3, cap_end=False, tag=0
    )
    T["hair_ponytail"] = _merge_templates(T["hair_short"], ponytail_tuft)

    # (4) Sporty baseball cap (rounded dome + forward curved visor)
    cap_dome = _make_loft_template(
        [
            (0.692, 0.096, 0.104, 0.0, 0.016),
            (0.748, 0.070, 0.076, 0.0, 0.015),
        ],
        segs=5,
        power=2.0,
        peak_top=(0.0, 0.015, 0.782),
        ring_tags=(0, 0),
    )
    v_pts = [
        (-0.082, 0.082, 0.696),
        (0.000, 0.104, 0.704),
        (0.082, 0.082, 0.696),
        (-0.062, 0.174, 0.680),
        (0.000, 0.200, 0.688),
        (0.062, 0.174, 0.680),
    ]
    visor_verts = v_pts + [v_pts[0], v_pts[2], v_pts[3], v_pts[5]]
    visor_norms = [(0.0, 0.16, 0.98)] * 6 + [(0.0, -0.16, -0.98)] * 4
    visor_tris = [
        (0, 3, 4), (0, 4, 1), (1, 4, 5), (1, 5, 2),  # curved top brim
        (6, 7, 9), (6, 9, 8),                         # underside brim
    ]
    visor_tags = [1] * 10
    T["hair_cap"] = _merge_templates(cap_dome, (visor_verts, visor_norms, visor_tris, visor_tags))

    # (5) Beanie / knitted hat (ribbed cuff + rounded dome crown, no pointy apex)
    T["hair_beanie"] = _make_loft_template(
        [
            (0.680, 0.100, 0.108, 0.0, 0.014),
            (0.744, 0.072, 0.078, 0.0, 0.015),
        ],
        segs=5,
        power=2.0,
        peak_top=(0.0, 0.014, 0.785),
        ring_tags=(1, 0),  # tag 1 = darker knitted cuff rib
    )

    # -----------------------------------------------------------------------
    # Articulated Lower-Bowl Arm & Cheering Prop Templates (lean segs=3)
    # tag 0 = sleeve (shirt), tag 1 = forearm/hand, tag 2 = prop main, tag 3 = prop trim
    # -----------------------------------------------------------------------

    # Archetype 1: CLAP (both clapping arms merged for unified brisk applause layer)
    clap_l = _make_bent_arm_tip(
        (-0.20, 0.01, 0.405), (-0.18, 0.12, 0.25), (-0.056, 0.248, 0.305),
        0.044, 0.036, segs=3, ring_tags=(0, 1, 1),
    )
    clap_r = _make_bent_arm_tip(
        (0.20, 0.01, 0.405), (0.18, 0.12, 0.25), (0.056, 0.248, 0.305),
        0.044, 0.036, segs=3, ring_tags=(0, 1, 1),
    )
    T["clap_arms"] = _merge_templates(clap_l, clap_r)

    # Archetype 2: STICKS (lowered arms + unlit glowing twin thundersticks z=0.56..0.96)
    sticks_arm_l = _make_tube_segment(
        (-0.20, 0.01, 0.405), (-0.19, 0.11, 0.590), 0.042, 0.032, segs=3, cap_end=False, tag=(0, 1)
    )
    sticks_arm_r = _make_tube_segment(
        (0.20, 0.01, 0.405), (0.19, 0.11, 0.590), 0.042, 0.032, segs=3, cap_end=False, tag=(0, 1)
    )
    T["sticks_arms"] = _merge_templates(sticks_arm_l, sticks_arm_r)
    stick_glow_l = _make_tube_segment(
        (-0.19, 0.11, 0.560), (-0.125, 0.145, 0.960), 0.025, 0.028, segs=3, cap_end=False, tag=0
    )
    stick_glow_r = _make_tube_segment(
        (0.19, 0.11, 0.560), (0.125, 0.145, 0.960), 0.025, 0.028, segs=3, cap_end=False, tag=0
    )
    T["sticks_glow"] = _merge_templates(stick_glow_l, stick_glow_r)

    # Archetype 3: FLAG / CHEERING TOWEL
    T["rest_arm_l"] = _make_tube_segment(
        (-0.20, 0.01, 0.405), (-0.16, 0.15, 0.19), 0.042, 0.030, segs=3, cap_end=False, tag=(0, 1)
    )
    T["rest_arm_r"] = _make_tube_segment(
        (0.20, 0.01, 0.405), (0.16, 0.15, 0.19), 0.042, 0.030, segs=3, cap_end=False, tag=(0, 1)
    )
    f_arm = _make_tube_segment(
        (0.20, 0.01, 0.405), (0.21, 0.09, 0.680), 0.042, 0.032, segs=3, cap_end=False, tag=(0, 1)
    )
    f_pole = _make_tube_segment(
        (0.21, 0.09, 0.645), (0.24, 0.11, 1.12), 0.011, 0.009, segs=3, cap_end=False, tag=3
    )
    pen_verts = [
        (0.238, 0.110, 1.11),
        (0.232, 0.106, 0.87),
        (0.050, 0.145, 1.07),
        (0.045, 0.140, 0.92),
        (-0.145, 0.090, 1.00),
    ]
    pen_norms = [(0.0, 0.96, 0.28)] * 5
    pen_tris = [(0, 1, 3), (0, 3, 2), (2, 3, 4)]
    pen_tags = [2, 2, 2, 2, 2]
    T["flag_pennant"] = _merge_templates(f_arm, f_pole, (pen_verts, pen_norms, pen_tris, pen_tags))

    t_arm = _make_tube_segment(
        (-0.20, 0.01, 0.405), (-0.19, 0.09, 0.725), 0.042, 0.032, segs=3, cap_end=False, tag=(0, 1)
    )
    tw_verts = [
        (-0.21, 0.10, 0.74),
        (-0.02, 0.14, 0.80),
        (0.19, 0.09, 0.74),
        (-0.22, 0.08, 0.95),
        (-0.01, 0.13, 1.00),
        (0.20, 0.08, 0.94),
    ]
    tw_norms = [(0.0, 0.98, 0.18)] * 6
    tw_tris = [(0, 1, 4), (0, 4, 3), (1, 2, 5), (1, 5, 4)]
    tw_tags = [2, 2, 2, 2, 2, 2]
    T["flag_towel"] = _merge_templates(t_arm, (tw_verts, tw_norms, tw_tris, tw_tags))

    # Archetype 4: PHONE (arms raised holding dark phone + glowing unlit screen)
    ph_arm_l = _make_tube_segment(
        (-0.20, 0.01, 0.405), (-0.068, 0.23, 0.595), 0.040, 0.030, segs=3, cap_end=False, tag=(0, 1)
    )
    ph_arm_r = _make_tube_segment(
        (0.20, 0.01, 0.405), (0.068, 0.23, 0.595), 0.040, 0.030, segs=3, cap_end=False, tag=(0, 1)
    )
    # Slim dark casing quad behind screen (two-sided via phone_np? No, emit front+back = 4 tris)
    ph_b_v = [
        (-0.045, 0.238, 0.558), (0.045, 0.238, 0.558),
        (0.045, 0.238, 0.706), (-0.045, 0.238, 0.706),
        (-0.045, 0.230, 0.558), (0.045, 0.230, 0.558),
        (0.045, 0.230, 0.706), (-0.045, 0.230, 0.706),
    ]
    ph_b_n = [(0.0, 1.0, 0.0)] * 4 + [(0.0, -1.0, 0.0)] * 4
    ph_b_t = [(0, 1, 2), (0, 2, 3), (4, 6, 5), (4, 7, 6)]
    ph_b_tg = [2] * 8
    T["phone_arms"] = _merge_templates(ph_arm_l, ph_arm_r, (ph_b_v, ph_b_n, ph_b_t, ph_b_tg))

    scr_verts = [
        (-0.036, 0.246, 0.568),
        (0.036, 0.246, 0.568),
        (0.036, 0.246, 0.696),
        (-0.036, 0.246, 0.696),
    ]
    scr_norms = [(0.0, 1.0, 0.0)] * 4
    scr_tris = [(0, 1, 2), (0, 2, 3)]
    scr_tags = [0, 0, 0, 0]
    T["phone_screen"] = (scr_verts, scr_norms, scr_tris, scr_tags)

    # Archetype 5: WATCH (relaxed arms -> fist-pumping on excitement)
    T["watch_arms"] = _merge_templates(T["rest_arm_l"], T["rest_arm_r"])

    # -----------------------------------------------------------------------
    # Upper-Bowl Lean Theatre-Dimmed Sculpted Templates (~34 tris average!)
    # -----------------------------------------------------------------------
    T["torso_upper"] = _make_loft_template(
        [
            (0.145, 0.156, 0.104, 0.0, -0.004),
            (0.39, 0.216, 0.116, 0.0, 0.005),
            (0.50, 0.072, 0.066, 0.0, 0.012),
        ],
        segs=4,
        power=2.2,
        ring_tags=(0, 0, 0),
    )  # 16 tris

    # Upper-Bowl sculpted ovoid head (4-sided double-cone = 8 tris, flattened crown z=0.752)
    hu_v = [
        (0.000, 0.020, 0.540),   # chin apex
        (-0.090, 0.018, 0.658),  # left
        (0.000, 0.116, 0.660),   # front
        (0.090, 0.018, 0.658),   # right
        (0.000, -0.080, 0.654),  # back
        (0.000, 0.014, 0.752),   # crown apex
    ]
    hu_n = [
        (0.0, 0.15, -0.98),
        (-0.98, 0.0, 0.15),
        (0.0, 0.98, 0.15),
        (0.98, 0.0, 0.15),
        (0.0, -0.98, 0.15),
        (0.0, 0.0, 1.0),
    ]
    hu_t = [
        (0, 2, 1), (0, 3, 2), (0, 4, 3), (0, 1, 4),
        (1, 2, 5), (2, 3, 5), (3, 4, 5), (4, 1, 5),
    ]
    T["head_upper"] = (hu_v, hu_n, hu_t, [0] * 6)  # 8 tris

    T["hair_upper"] = T["hair_upper_dome"]  # 4 tris, z=0.758 apex

    # Upper-bowl raised cheering arms (2-face folded V-profile per arm = 8 tris total!)
    def _v_arm(sx, z0, z1, y0, y1, r, x1=None):
        xx0 = sx * 0.20
        xx1 = (sx * 0.19) if x1 is None else x1
        verts = [
            (xx0, y0 + r, z0), (xx0 + sx * r, y0, z0), (xx0, y0 - r, z0),
            (xx1, y1 + r, z1), (xx1 + sx * r, y1, z1), (xx1, y1 - r, z1),
        ]
        nrm = [(0.0, 0.95, 0.2), (sx * 0.95, 0.0, 0.2), (0.0, -0.95, 0.2)] * 2
        if sx > 0:
            tris = [(0, 4, 3), (0, 1, 4), (1, 5, 4), (1, 2, 5)]
        else:
            tris = [(0, 3, 4), (0, 4, 1), (1, 4, 5), (1, 5, 2)]
        return verts, nrm, tris, [0] * 6

    T["arms_upper"] = _merge_templates(
        _v_arm(-1, 0.40, 0.61, 0.01, 0.10, 0.036),
        _v_arm(1, 0.40, 0.61, 0.01, 0.10, 0.036),
    )  # 8 tris
    T["sticks_upper"] = _merge_templates(
        _v_arm(-1, 0.58, 0.96, 0.10, 0.13, 0.026, x1=-0.13),
        _v_arm(1, 0.58, 0.96, 0.10, 0.13, 0.026, x1=0.13),
    )  # 8 tris

    _TEMPLATES_CACHE = T
    return T


# ---------------------------------------------------------------------------
# Procedural Camera Flash Star-Flare Texture
# ---------------------------------------------------------------------------

def _make_flash_texture():
    """64x64 radial glow + crisp 4-point camera lens-flare star texture."""
    sz = 64
    img = PNMImage(sz, sz, 4)
    half = (sz - 1) * 0.5
    for y in range(sz):
        dy = (y - half) / half
        ay = abs(dy)
        for x in range(sz):
            dx = (x - half) / half
            ax = abs(dx)
            r = math.hypot(dx, dy)
            core = math.exp(-r * r * 6.5)
            halo = max(0.0, 1.0 - r) ** 2.2 * 0.65
            star_h = math.exp(-ay * 14.0) * max(0.0, 1.0 - ax) ** 1.25
            star_v = math.exp(-ax * 14.0) * max(0.0, 1.0 - ay) ** 1.25
            val = min(1.0, core + halo + 0.72 * (star_h + star_v))
            img.setXelA(x, y, min(1.0, 0.95 + 0.05 * core), min(1.0, 0.96 + 0.04 * core), 1.0, val)
    tex = Texture("crowd_flash")
    tex.load(img)
    tex.setMinfilter(SamplerState.FT_linear_mipmap_linear)
    tex.setMagfilter(SamplerState.FT_linear)
    tex.setWrapU(SamplerState.WM_clamp)
    tex.setWrapV(SamplerState.WM_clamp)
    return tex


# ---------------------------------------------------------------------------
# CrowdManager
# ---------------------------------------------------------------------------

class CrowdManager:
    """High-detail sculpted spectator crowd & multi-layered animation controller.

    Parameters
    ----------
    root : NodePath
        Parent node (e.g. arena root).
    lower_stands : list[dict]
        Lower-bowl stand definitions matching part_architecture.py contract.
    upper_stands : list[dict]
        Upper-bowl stand definitions matching part_architecture.py contract.
    seed : int, optional
        Deterministic RNG seed for reproducible audience distribution.
    """

    def __init__(self, root, lower_stands, upper_stands, seed=42):
        self.root = root.attachNewNode("crowd_root")
        # Matte fabric / skin shading response
        S.glossy(self.root, 10.0, 0.06)

        self.crowd_groups = []   # public compatibility list of primary animated NodePaths
        self._buckets = []       # rich per-bucket animation records
        self._flashes = []       # camera flash pool records
        self.lower_count = 0
        self.upper_count = 0
        self.spectator_count = 0

        self._last_t = None
        self._ex_smooth = 0.0
        self._clap_phase = 0.0
        self._stick_phase = 0.0

        rng = random.Random(seed)
        tpls = _build_templates()
        flash_candidates = []

        for stand in (lower_stands or ()):
            self._build_stand(stand, is_upper=False, rng=rng, tpls=tpls, flash_candidates=flash_candidates)

        for stand in (upper_stands or ()):
            self._build_stand(stand, is_upper=True, rng=rng, tpls=tpls, flash_candidates=flash_candidates)

        self.spectator_count = self.lower_count + self.upper_count
        self._build_flashes(flash_candidates, rng)

    # -----------------------------------------------------------------------
    # Stand Population & Geometry Batching
    # -----------------------------------------------------------------------

    def _build_stand(self, stand, is_upper, rng, tpls, flash_candidates):
        name = stand.get("name", "stand")
        pos = stand["pos"]
        px, py, pz = float(pos[0]), float(pos[1]), float(pos[2])
        heading = float(stand["h"])
        width = float(stand["width"])
        rows = int(stand["rows"])
        rise = float(stand["rise"])
        tread = float(stand["tread"])
        aisles = stand.get("aisles", ()) or ()

        if rows <= 0 or width <= 0.8:
            return

        stand_np = self.root.attachNewNode(f"crowd_{'upper' if is_upper else 'lower'}_{name}")
        stand_np.setPos(px, py, pz)
        stand_np.setH(heading)

        # Horizontal + jittered phase buckets (smooth stadium wave + ultra-lean draw calls):
        # - Distant / behind-camera stands (south, u_south, se, sw): 1 bucket (1-2 GeomNodes)
        # - Narrow corner stands (ne, nw): 1 bucket (~6.6m, uniform with ~6m wide stand buckets)
        # - Visible upper stands: 2 buckets
        # - Wide visible lower stands (north, east, west): 3 buckets
        name_l = name.lower()
        is_distant = name_l in ("south", "u_south", "se", "sw") or ("south" in name_l)
        if is_distant:
            n_buckets = 1
        elif is_upper:
            n_buckets = 2
        else:
            n_buckets = 1 if width < 12.0 else 3

        pitch = 0.64 if is_upper else 0.58
        occupancy = 0.78 if is_upper else 0.86
        color_mult = 0.55 if is_upper else 1.00
        edge_margin = 0.42
        aisle_xs = [float(af) * width for af in aisles]

        buckets = []
        for _ in range(n_buckets):
            if is_distant:
                acc = {
                    "body": _MeshAccum(),
                    "glow": _MeshAccum(),
                    "sum_x": 0.0,
                    "sum_y": 0.0,
                    "sum_z": 0.0,
                    "count": 0,
                }
            elif not is_upper:
                acc = {
                    "body": _MeshAccum(),
                    "phone_glow": _MeshAccum(),
                    "clap": _MeshAccum(),
                    "wave": _MeshAccum(),
                    "sticks_glow": _MeshAccum(),
                    "sum_x": 0.0,
                    "sum_y": 0.0,
                    "sum_z": 0.0,
                    "count": 0,
                }
            else:
                acc = {
                    "body": _MeshAccum(),
                    "arm": _MeshAccum(),
                    "arm_glow": _MeshAccum(),
                    "sum_x": 0.0,
                    "sum_y": 0.0,
                    "sum_z": 0.0,
                    "count": 0,
                }
            buckets.append(acc)

        rad_h = math.radians(heading)
        ch_stand = math.cos(rad_h)
        sh_stand = math.sin(rad_h)

        x_start = -width * 0.5 + edge_margin
        x_end = width * 0.5 - edge_margin
        n_cols = max(1, int((x_end - x_start) / pitch) + 1)
        actual_pitch = (x_end - x_start) / max(1, n_cols - 1) if n_cols > 1 else pitch

        hair_keys = ("hair_short", "hair_bob", "hair_ponytail", "hair_cap", "hair_beanie")
        hair_weights = (30, 22, 16, 18, 14)

        for r in range(rows):
            y_seat = -r * tread + 0.04
            z_seat = (r + 1) * rise + 0.14
            is_far_lower = (not is_upper) and (r >= 5 or is_distant)
            is_back_row = (not is_upper) and (r == rows - 1)

            for c in range(n_cols):
                x_base = x_start + c * actual_pitch if n_cols > 1 else 0.0
                # Exact contract: skip any x within 0.62m of aisle_frac * width
                blocked = False
                for ax in aisle_xs:
                    if abs(x_base - ax) < 0.62:
                        blocked = True
                        break
                if blocked:
                    continue

                if rng.random() > occupancy:
                    continue

                # Natural slight seat jitter (+/-0.05m) and varied facing angle (+/-10 deg)
                x = x_base + rng.uniform(-0.05, 0.05)
                y = y_seat + rng.uniform(-0.02, 0.02)
                z = z_seat
                yaw_rad = math.radians(rng.uniform(-10.0, 10.0))
                cy_loc = math.cos(yaw_rad)
                sy_loc = math.sin(yaw_rad)

                # Horizontal bucket with soft jitter -> smooth yet organic stadium waves
                if n_buckets > 1:
                    u_norm = (x + width * 0.5) / max(0.01, width)
                    u_jit = _clamp(u_norm + rng.uniform(-0.14, 0.14), 0.0, 0.9999)
                    b_idx = int(u_jit * n_buckets)
                else:
                    b_idx = 0
                acc = buckets[b_idx]
                acc["sum_x"] += x
                acc["sum_y"] += y
                acc["sum_z"] += z
                acc["count"] += 1

                sx = rng.uniform(0.90, 1.10)
                sy_s = rng.uniform(0.92, 1.08)
                sz = rng.uniform(0.92, 1.09)

                shirt_rgb = _jitter_col(rng.choices(_SHIRT_COLORS, weights=_SHIRT_WEIGHTS, k=1)[0], rng, color_mult)
                skin_rgb = _jitter_col(rng.choice(_SKIN_PALETTE), rng, color_mult, spread=0.05)
                neck_rgb = (skin_rgb[0] * 0.91, skin_rgb[1] * 0.91, skin_rgb[2] * 0.91)

                if is_upper:
                    self.upper_count += 1
                    acc["body"].stamp(tpls["torso_upper"], x, y, z, cy_loc, sy_loc, sx, sy_s, sz, shirt_rgb)
                    acc["body"].stamp(tpls["head_upper"], x, y, z, cy_loc, sy_loc, sx * 0.97, sy_s * 0.97, sz, skin_rgb)
                    if rng.random() < 0.78:
                        h_col = _jitter_col(
                            rng.choice(_CAP_PALETTE if rng.random() < 0.25 else _HAIR_PALETTE),
                            rng, color_mult,
                        )
                        acc["body"].stamp(tpls["hair_upper"], x, y, z, cy_loc, sy_loc, sx * 0.97, sy_s * 0.97, sz, h_col)
                    if rng.random() < 0.52:
                        arm_col = shirt_rgb if rng.random() < 0.6 else skin_rgb
                        arm_dst = acc["body"] if is_distant else acc["arm"]
                        glow_dst = acc["glow"] if is_distant else acc["arm_glow"]
                        arm_dst.stamp(tpls["arms_upper"], x, y, z, cy_loc, sy_loc, sx, sy_s, sz, arm_col)
                        if rng.random() < 0.36:
                            st_col = _jitter_col(rng.choice(_STICK_COLORS), rng, 0.65, spread=0.04)
                            glow_dst.stamp(tpls["sticks_upper"], x, y, z, cy_loc, sy_loc, sx, sy_s, sz, st_col)
                    if (not is_distant) and rng.random() < 0.12:
                        wx = px + x * ch_stand - (y + 0.38) * sh_stand
                        wy = py + x * sh_stand + (y + 0.38) * ch_stand
                        flash_candidates.append((wx, wy, pz + z + 0.76, False))
                    continue

                # ---------------- Lower-Bowl High-Detail Sculpted Spectator ----------------
                self.lower_count += 1
                body_acc = acc["body"]

                # Torso with optional jersey stripe (~20%) or sculpted collar/scarf (~16%)
                torso_tpl = tpls["torso_lower_far"] if is_far_lower else tpls["torso_lower"]
                accent_roll = rng.random()
                if accent_roll < 0.20:
                    stripe_rgb = _jitter_col(rng.choice(_ACCENT_COLORS), rng, color_mult)
                    body_acc.stamp(
                        torso_tpl, x, y, z, cy_loc, sy_loc, sx, sy_s, sz,
                        {0: shirt_rgb, 1: stripe_rgb},
                    )
                else:
                    body_acc.stamp(torso_tpl, x, y, z, cy_loc, sy_loc, sx, sy_s, sz, shirt_rgb)
                    if (not is_far_lower) and accent_roll < 0.36:
                        scarf_rgb = _jitter_col(rng.choice(_ACCENT_COLORS), rng, color_mult)
                        body_acc.stamp(tpls["collar"], x, y, z, cy_loc, sy_loc, sx, sy_s, sz, scarf_rgb)

                # Seated thighs & shins resting atop molded seat pan
                # Front rows 0..1 get full thighs+shins; rows 2..4 get visible thighs+knees; occluded back rows skip hidden laps
                if not is_far_lower:
                    pants_rgb = _jitter_col(rng.choice(_PANTS_PALETTE), rng, color_mult)
                    shoe_rgb = (0.09, 0.09, 0.11) if rng.random() < 0.72 else (0.72, 0.72, 0.74)
                    leg_tpl = tpls["legs_full"] if r <= 1 else tpls["legs_thighs"]
                    body_acc.stamp(
                        leg_tpl, x, y, z, cy_loc, sy_loc, sx, sy_s, 1.0,
                        {0: pants_rgb, 1: shoe_rgb},
                    )

                # Integrated Neck + Sculpted Head
                head_tpl = tpls["head_lower_far"] if is_far_lower else tpls["head_lower"]
                body_acc.stamp(
                    head_tpl, x, y, z, cy_loc, sy_loc, sx * 0.96, sy_s * 0.96, sz,
                    {0: skin_rgb, 1: neck_rgb},
                )

                # 5 Varied Hair / Hat Styles (lean rounded dome on far/rear rows)
                h_style = rng.choices(hair_keys, weights=hair_weights, k=1)[0]
                if is_far_lower and h_style != "hair_cap":
                    hc_pool = _BEANIE_PALETTE if h_style == "hair_beanie" else _HAIR_PALETTE
                    body_acc.stamp(
                        tpls["hair_far_dome"], x, y, z, cy_loc, sy_loc, sx * 0.96, sy_s * 0.96, sz,
                        _jitter_col(rng.choice(hc_pool), rng, color_mult),
                    )
                elif h_style == "hair_cap":
                    cap_rgb = _jitter_col(rng.choice(_CAP_PALETTE), rng, color_mult)
                    brim_rgb = (cap_rgb[0] * 0.80, cap_rgb[1] * 0.80, cap_rgb[2] * 0.80)
                    body_acc.stamp(
                        tpls["hair_cap"], x, y, z, cy_loc, sy_loc, sx * 0.96, sy_s * 0.96, sz,
                        {0: cap_rgb, 1: brim_rgb},
                    )
                elif h_style == "hair_beanie":
                    bn_rgb = _jitter_col(rng.choice(_BEANIE_PALETTE), rng, color_mult)
                    cuff_rgb = (bn_rgb[0] * 0.82, bn_rgb[1] * 0.82, bn_rgb[2] * 0.82)
                    body_acc.stamp(
                        tpls["hair_beanie"], x, y, z, cy_loc, sy_loc, sx * 0.96, sy_s * 0.96, sz,
                        {0: bn_rgb, 1: cuff_rgb},
                    )
                else:
                    hair_rgb = _jitter_col(rng.choice(_HAIR_PALETTE), rng, color_mult)
                    body_acc.stamp(
                        tpls[h_style], x, y, z, cy_loc, sy_loc, sx * 0.96, sy_s * 0.96, sz,
                        hair_rgb,
                    )

                # Long-sleeve jacket (~52%) vs short-sleeve tee (~48%)
                forearm_rgb = shirt_rgb if rng.random() < 0.52 else skin_rgb
                arm_cmap = {0: shirt_rgb, 1: forearm_rgb}

                # 5 Distinct Spectator Archetypes:
                # clap (~28%), sticks (~24%), flag (~14%), phone (~10%), watch (~24%)
                # Back row (r == rows - 1) skips sticks & flags to stay cleanly below mid-tier fascia.
                ar = rng.random()
                if is_back_row and 0.28 <= ar < 0.66:
                    ar = 0.14 if ar < 0.48 else 0.85

                if is_distant:
                    # Distant / behind-camera lower stand: bake lit arms into body, unlit glow into glow
                    if ar < 0.28:
                        body_acc.stamp(tpls["clap_arms"], x, y, z, cy_loc, sy_loc, sx, sy_s, sz, arm_cmap)
                    elif ar < 0.56:
                        body_acc.stamp(tpls["sticks_arms"], x, y, z, cy_loc, sy_loc, sx, sy_s, sz, arm_cmap)
                        st_col = _jitter_col(rng.choice(_STICK_COLORS), rng, 0.9, spread=0.05)
                        acc["glow"].stamp(tpls["sticks_glow"], x, y, z, cy_loc, sy_loc, sx, sy_s, sz, st_col)
                    elif ar < 0.70:
                        body_acc.stamp(
                            tpls["phone_arms"], x, y, z, cy_loc, sy_loc, sx, sy_s, sz,
                            {0: shirt_rgb, 1: forearm_rgb, 2: (0.06, 0.06, 0.08)},
                        )
                        scr_col = (0.86, 0.94, 1.00) if rng.random() < 0.7 else (1.00, 0.95, 0.84)
                        acc["glow"].stamp(tpls["phone_screen"], x, y, z, cy_loc, sy_loc, sx, sy_s, sz, scr_col)
                    else:
                        body_acc.stamp(tpls["watch_arms"], x, y, z, cy_loc, sy_loc, sx, sy_s, sz, arm_cmap)
                elif ar < 0.28:
                    acc["clap"].stamp(tpls["clap_arms"], x, y, z, cy_loc, sy_loc, sx, sy_s, sz, arm_cmap)
                elif ar < 0.52:
                    acc["wave"].stamp(tpls["sticks_arms"], x, y, z, cy_loc, sy_loc, sx, sy_s, sz, arm_cmap)
                    st_col = _jitter_col(rng.choice(_STICK_COLORS), rng, 1.0, spread=0.05)
                    acc["sticks_glow"].stamp(tpls["sticks_glow"], x, y, z, cy_loc, sy_loc, sx, sy_s, sz, st_col)
                elif ar < 0.66:
                    fc_main, fc_trim = rng.choice(_FLAG_COLORS)
                    fc_main = _jitter_col(fc_main, rng, color_mult, spread=0.05)
                    fc_trim = _jitter_col(fc_trim, rng, color_mult, spread=0.05)
                    if rng.random() < 0.55:
                        body_acc.stamp(tpls["rest_arm_l"], x, y, z, cy_loc, sy_loc, sx, sy_s, sz, arm_cmap)
                        acc["wave"].stamp(
                            tpls["flag_pennant"], x, y, z, cy_loc, sy_loc, sx, sy_s, sz,
                            {0: shirt_rgb, 1: forearm_rgb, 2: fc_main, 3: fc_trim},
                        )
                    else:
                        body_acc.stamp(tpls["rest_arm_r"], x, y, z, cy_loc, sy_loc, sx, sy_s, sz, arm_cmap)
                        acc["wave"].stamp(
                            tpls["flag_towel"], x, y, z, cy_loc, sy_loc, sx, sy_s, sz,
                            {0: shirt_rgb, 1: forearm_rgb, 2: fc_main, 3: fc_trim},
                        )
                elif ar < 0.76:
                    body_acc.stamp(
                        tpls["phone_arms"], x, y, z, cy_loc, sy_loc, sx, sy_s, sz,
                        {0: shirt_rgb, 1: forearm_rgb, 2: (0.06, 0.06, 0.08)},
                    )
                    scr_col = (0.86, 0.94, 1.00) if rng.random() < 0.7 else (1.00, 0.95, 0.84)
                    acc["phone_glow"].stamp(tpls["phone_screen"], x, y, z, cy_loc, sy_loc, sx, sy_s, sz, scr_col)
                    wx = px + x * ch_stand - (y + 0.44) * sh_stand
                    wy = py + x * sh_stand + (y + 0.44) * ch_stand
                    flash_candidates.append((wx, wy, pz + z + 0.86, True))
                else:
                    body_acc.stamp(tpls["watch_arms"], x, y, z, cy_loc, sy_loc, sx, sy_s, sz, arm_cmap)

        # Finalize each non-empty bucket into flattened GeomNodes anchored at bucket centroid
        for b, acc in enumerate(buckets):
            cnt = acc["count"]
            if cnt == 0:
                continue

            cx = acc["sum_x"] / cnt
            cy = acc["sum_y"] / cnt
            cz = acc["sum_z"] / cnt
            origin = (cx, cy, cz)

            bucket_np = stand_np.attachNewNode(f"bucket_{name}_{b}")
            bucket_np.setPos(cx, cy, cz)

            body_np = acc["body"].build(f"body_{name}_{b}", origin)
            if body_np is not None:
                body_np.reparentTo(bucket_np)
                body_np.flattenStrong()

            # World-space clockwise azimuth for Stadium Wave (west -> nw -> north -> ne -> east)
            wx = px + cx * ch_stand - cy * sh_stand
            wy = py + cx * sh_stand + cy * ch_stand
            wave_angle = math.atan2(wx, wy)

            rec = {
                "node": bucket_np,
                "base_pos": origin,
                "is_upper": is_upper,
                "is_distant": is_distant,
                "wave_angle": wave_angle,
                "phase": rng.uniform(0.0, math.tau),
                "freq": rng.uniform(8.8, 11.4),
                "stand_thresh": rng.uniform(0.28, 0.50),
                "amp_var": rng.uniform(0.85, 1.18),
            }

            if is_distant:
                glow_np = acc["glow"].build(f"dglow_{name}_{b}", origin)
                if glow_np is not None:
                    glow_np.reparentTo(bucket_np)
                    glow_np.setTwoSided(True)
                    S.unlit(glow_np)
                    glow_np.flattenStrong()
                rec["distant_glow"] = glow_np
            elif not is_upper:
                # Layer 1b: unlit phone screens anchored to bucket_np (moves in lockstep with body/phone casing)
                phone_glow = acc["phone_glow"].build(f"pglow_{name}_{b}", origin)
                if phone_glow is not None:
                    phone_glow.reparentTo(bucket_np)
                    phone_glow.setTwoSided(True)
                    S.unlit(phone_glow)
                    phone_glow.flattenStrong()
                rec["phone_glow"] = phone_glow

                # Layer 2: rhythmic clapping arms & hands
                clap_np = acc["clap"].build(f"clap_{name}_{b}", origin)
                if clap_np is not None:
                    clap_np.reparentTo(bucket_np)
                    clap_np.flattenStrong()
                rec["clap"] = clap_np

                # Layer 3 + 4: raised thunderstick arms + waving flags/towels, with unlit sticks_glow
                # parented directly under wave_np so glowing tips move in exact lockstep with hands!
                wave_np = acc["wave"].build(f"wave_{name}_{b}", origin)
                sticks_glow = acc["sticks_glow"].build(f"sglow_{name}_{b}", origin)
                if wave_np is not None:
                    wave_np.reparentTo(bucket_np)
                    wave_np.setTwoSided(True)
                    wave_np.flattenStrong()
                    if sticks_glow is not None:
                        sticks_glow.reparentTo(wave_np)
                        S.unlit(sticks_glow)
                        sticks_glow.flattenStrong()
                elif sticks_glow is not None:
                    sticks_glow.reparentTo(bucket_np)
                    S.unlit(sticks_glow)
                    sticks_glow.flattenStrong()
                    wave_np = sticks_glow
                rec["wave"] = wave_np
                rec["sticks_glow"] = sticks_glow
            else:
                arm_np = acc["arm"].build(f"uarm_{name}_{b}", origin)
                glow_np = acc["arm_glow"].build(f"ustick_{name}_{b}", origin)
                if arm_np is not None:
                    arm_np.reparentTo(bucket_np)
                    arm_np.flattenStrong()
                    if glow_np is not None:
                        glow_np.reparentTo(arm_np)
                        S.unlit(glow_np)
                        glow_np.flattenStrong()
                elif glow_np is not None:
                    glow_np.reparentTo(bucket_np)
                    S.unlit(glow_np)
                    glow_np.flattenStrong()
                    arm_np = glow_np
                rec["upper_arm"] = arm_np
                rec["upper_glow"] = glow_np

            self._buckets.append(rec)
            self.crowd_groups.append(bucket_np)

    # -----------------------------------------------------------------------
    # Camera Flash Pool (48 additive unlit lens-flare billboards, stashed when idle)
    # -----------------------------------------------------------------------

    def _build_flashes(self, candidates, rng):
        if not candidates:
            return
        phones = [c for c in candidates if c[3]]
        others = [c for c in candidates if not c[3]]
        rng.shuffle(phones)
        rng.shuffle(others)

        n_target = 48
        chosen = phones[:28] + others[:20]
        if len(chosen) < n_target:
            extras = phones[28:] + others[20:]
            chosen.extend(extras[: n_target - len(chosen)])
        if len(chosen) < n_target:
            pool = phones + others
            while len(chosen) < n_target:
                chosen.append(pool[len(chosen) % len(pool)])
        chosen = chosen[:n_target]
        rng.shuffle(chosen)

        flash_root = self.root.attachNewNode("crowd_flashes")
        tex = _make_flash_texture()
        blend = ColorBlendAttrib.make(
            ColorBlendAttrib.MAdd,
            ColorBlendAttrib.OIncomingAlpha,
            ColorBlendAttrib.OOne,
        )
        flash_root.setTexture(tex)
        flash_root.setTransparency(TransparencyAttrib.MAlpha)
        flash_root.setAttrib(blend)
        flash_root.setDepthWrite(False)
        flash_root.setTwoSided(True)
        flash_root.setBin("transparent", 30)
        S.unlit(flash_root)

        # 3 fixed-period banks -> zero phase jumps as excitement changes smoothly.
        # Billboard pivot owns setPos + setBillboardPointEye(); child quad owns setP(90) + scale/color
        # so the XY-plane quad faces the camera square-on and is NEVER overwritten edge-on.
        for idx, (wx, wy, wz, _is_phone) in enumerate(chosen):
            pivot = flash_root.attachNewNode(f"flash_piv_{idx}")
            pivot.setPos(wx, wy, wz)
            pivot.setBillboardPointEye()
            q = M.quad(0.74, 0.74, (1.0, 1.0, 1.0, 1.0), f"flash_{idx}")
            q.reparentTo(pivot)
            q.setP(90)
            pivot.stash()

            if idx < 10:
                period = rng.uniform(4.8, 8.2)
                min_ex = 0.0
            elif idx < 26:
                period = rng.uniform(2.0, 3.8)
                min_ex = 0.22
            else:
                period = rng.uniform(1.00, 2.05)
                min_ex = 0.48

            self._flashes.append({
                "pivot": pivot,
                "quad": q,
                "period": period,
                "offset": rng.uniform(0.0, period),
                "min_ex": min_ex,
                "dur": rng.uniform(0.16, 0.24),
                "max_scale": rng.uniform(0.60, 1.15),
                "visible": False,
            })

    # -----------------------------------------------------------------------
    # Per-Frame Multi-Layered Animation Update
    # -----------------------------------------------------------------------

    def update(self, t, excite):
        """Animate crowd bodies, standing ovations, stadium wave, props, and camera flashes.

        Parameters
        ----------
        t : float
            Elapsed time in seconds.
        excite : float
            Crowd excitement level in [0.0, 1.0].
        """
        ex_target = _clamp(float(excite), 0.0, 1.0)
        t = float(t)

        if self._last_t is None:
            self._ex_smooth = ex_target
            self._clap_phase = t * 9.0
            self._stick_phase = t * 8.2
        else:
            dt = t - self._last_t
            if 0.0 < dt < 0.25:
                tau = 0.12 if ex_target >= self._ex_smooth else 0.42
                alpha = 1.0 - math.exp(-dt / tau)
                self._ex_smooth += (ex_target - self._ex_smooth) * alpha
                self._clap_phase += dt * (7.8 + 7.2 * self._ex_smooth)
                self._stick_phase += dt * (6.2 + 6.8 * self._ex_smooth)
            else:
                self._ex_smooth = ex_target
                self._clap_phase = t * (7.8 + 7.2 * ex_target)
                self._stick_phase = t * (6.2 + 6.8 * ex_target)
        self._last_t = t

        ex = self._ex_smooth
        clap_p = self._clap_phase
        stick_p = self._stick_phase
        wave_gain = _clamp((ex - 0.50) / 0.35, 0.0, 1.0)
        glow_boost = 0.86 + 0.28 * ex
        calm_stick_drop = -0.14 * (1.0 - ex)

        for b in self._buckets:
            node = b["node"]
            bx, by, bz = b["base_pos"]
            ph = b["phase"]
            freq = b["freq"]
            is_upper = b["is_upper"]
            is_distant = b["is_distant"]
            tier_scale = 0.78 if is_upper else 1.0

            # 1) Calm organic breathing & rally sway
            breath_z = math.sin(t * 1.45 + ph) * 0.008
            sway_x = math.sin(t * 0.65 + ph * 1.37) * 0.009 * (1.0 - 0.45 * ex)
            calm_p = math.sin(t * 0.85 + ph * 0.73) * 0.60

            # 2) Staggered standing ovations & cheering bounces
            st_th = b["stand_thresh"]
            if ex > st_th:
                u_st = _clamp((ex - st_th) / max(0.24, 0.92 - st_th), 0.0, 1.0)
                stand_s = u_st * u_st * (3.0 - 2.0 * u_st)
            else:
                stand_s = 0.0

            stand_z = stand_s * (0.095 + 0.050 * b["amp_var"])
            bounce_s = math.sin(t * freq + ph)
            bounce_z = (bounce_s * bounce_s if bounce_s > 0.0 else 0.0) * (0.028 + 0.032 * ex) * (0.25 + 0.75 * stand_s) * ex
            lean_y = (0.014 * ex + stand_s * 0.042) * tier_scale

            # 3) Traveling Stadium Wave (west -> nw -> north -> ne -> east)
            if wave_gain > 0.0:
                w_sin = math.sin(t * 3.4 - b["wave_angle"] * 2.2)
                wave_z = wave_gain * (w_sin * w_sin * w_sin) * 0.095 if w_sin > 0.0 else 0.0
            else:
                wave_z = 0.0

            dz = (breath_z + stand_z + bounce_z + wave_z) * tier_scale
            pitch = (calm_p - stand_s * 0.85 - wave_z * 2.5) * tier_scale

            node.setPos(bx + sway_x, by + lean_y, bz + dz)
            node.setP(pitch)

            # 4) Articulated Arm & Cheering Prop Layers (parented to bucket_np)
            if is_distant:
                dg_np = b["distant_glow"]
                if dg_np is not None:
                    dg_np.setColorScale(glow_boost, glow_boost, glow_boost, 1.0)
            elif not is_upper:
                # Clap layer: brisk rhythmic applause bounce & forward-inward bob
                cl_np = b["clap"]
                if cl_np is not None:
                    inter = math.sin(t * 0.55 + ph * 1.9)
                    inter_act = (inter - 0.35) / 0.65 if inter > 0.35 else 0.0
                    clap_act = max(inter_act * 0.45, ex)
                    c_pulse = 0.5 - 0.5 * math.cos(clap_p + ph)
                    c_x = math.sin(clap_p * 0.5 + ph) * (0.008 + 0.014 * clap_act)
                    c_y = (0.018 + 0.024 * clap_act) * c_pulse + 0.012 * ex
                    c_z = (0.018 + 0.036 * clap_act) * c_pulse + 0.030 * ex + wave_z * 0.35
                    cl_np.setPos(c_x, c_y, c_z)

                # Wave layer: thundersticks + flags/towels overhead sway, bang & calm-state lowering
                wv_np = b["wave"]
                if wv_np is not None:
                    s_bang = 0.5 - 0.5 * math.cos(stick_p + ph * 1.2)
                    w_amp = 0.026 + 0.088 * ex
                    w_x = math.sin(t * 3.1 + ph * 0.9) * w_amp
                    w_y = 0.016 * ex * math.cos(t * 3.1 + ph * 0.9) + 0.012 * ex
                    w_z = (
                        0.012 * math.sin(t * 2.4 + ph)
                        + (0.030 + 0.095 * ex) * s_bang * ex
                        + 0.045 * ex
                        + wave_z * 0.60
                        + calm_stick_drop
                    )
                    wv_np.setPos(w_x, w_y, w_z)
                sg_np = b["sticks_glow"]
                if sg_np is not None:
                    sg_np.setColorScale(glow_boost, glow_boost, glow_boost, 1.0)
            else:
                # Upper-bowl cheering arms + dimmed thundersticks
                ua_np = b["upper_arm"]
                if ua_np is not None:
                    u_sway = math.sin(t * 2.0 + ph) * (0.014 + 0.030 * ex)
                    u_pump = max(0.0, math.sin(stick_p + ph)) * (0.025 + 0.110 * ex) * ex
                    ua_np.setPos(u_sway, 0.0, u_pump + wave_z * 0.55 + calm_stick_drop * 0.65)
                ug_np = b["upper_glow"]
                if ug_np is not None:
                    ug_np.setColorScale(glow_boost, glow_boost, glow_boost, 1.0)

        # 5) Camera Flash Sparkles across the darkened stands (stashed when idle = 0 draw calls)
        for fl in self._flashes:
            min_ex = fl["min_ex"]
            if ex < min_ex:
                if fl["visible"]:
                    fl["pivot"].stash()
                    fl["visible"] = False
                continue

            age = (t + fl["offset"]) % fl["period"]
            dur = fl["dur"]
            if age < dur:
                u = age / dur
                inten = (u / 0.18) if u < 0.18 else math.exp(-(u - 0.18) * 5.2)
                bank_gain = 1.0 if min_ex <= 0.0 else _clamp((ex - min_ex) / 0.25, 0.0, 1.0)
                a = _clamp(inten * bank_gain * (0.75 + 0.25 * ex), 0.0, 1.0)
                if a > 0.01:
                    if not fl["visible"]:
                        fl["pivot"].unstash()
                        fl["visible"] = True
                    q = fl["quad"]
                    sc = fl["max_scale"] * (0.35 + 0.85 * inten)
                    q.setScale(sc)
                    q.setColorScale(1.0, 1.0, 1.0, a)
                elif fl["visible"]:
                    fl["pivot"].stash()
                    fl["visible"] = False
            elif fl["visible"]:
                fl["pivot"].stash()
                fl["visible"] = False

    def crowd_bounce(self, t, excite):
        """Legacy compatibility alias for update(t, excite)."""
        self.update(t, excite)


# ---------------------------------------------------------------------------
# Standalone Benchmark & Geometry/Animation Verification Harness
# ---------------------------------------------------------------------------

def _measure_scene_stats(root_np):
    geom_nodes = root_np.findAllMatches("**/+GeomNode")
    n_draw = geom_nodes.getNumPaths()
    total_tris = 0
    total_verts = 0
    for i in range(n_draw):
        gnode = geom_nodes.getPath(i).node()
        for g_idx in range(gnode.getNumGeoms()):
            geom = gnode.getGeom(g_idx)
            total_verts += geom.getVertexData().getNumRows()
            for p_idx in range(geom.getNumPrimitives()):
                prim = geom.getPrimitive(p_idx)
                total_tris += prim.getNumPrimitives()
    return n_draw, total_verts, total_tris
