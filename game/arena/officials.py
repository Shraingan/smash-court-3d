"""Pro Tournament Courtside Officials, Player Gear Zones, and TV Broadcast Equipment.

Builds courtside championship props cleanly outside the player clearance zone
[-4.1, +4.1] x [-8.1, +8.1] and inside the perimeter A-boards (x=+-6.8, y=+-9.6).
"""
import array
from functools import lru_cache
import math
import struct

from panda3d.core import (
    Geom,
    GeomNode,
    GeomTriangles,
    GeomVertexData,
    GeomVertexFormat,
    Mat3,
    NodePath,
    PNMImage,
    Quat,
    TextNode,
    TransparencyAttrib,
    Vec3,
)

from .. import boot
from ..models import primitives as M
from ..view import shaders as S
from .common import tex_from
from .crowd import _blob, _draw_face, _draw_text, _rect, _span


# ------------------------------------------------------------------ Palette
OBSIDIAN = (0.07, 0.08, 0.11, 1.0)
SLATE_DARK = (0.12, 0.13, 0.17, 1.0)
GUNMETAL = (0.22, 0.24, 0.30, 1.0)
SILVER = (0.76, 0.79, 0.85, 1.0)
SILVER_BRIGHT = (0.86, 0.88, 0.93, 1.0)

VIOLET_DEEP = (0.19, 0.11, 0.34, 1.0)
VIOLET_MID = (0.31, 0.18, 0.52, 1.0)
LAVENDER = (0.64, 0.54, 0.90, 1.0)
GOLD = (0.88, 0.72, 0.32, 1.0)
GOLD_SOFT = (0.94, 0.82, 0.48, 1.0)

NAVY_BLAZER = (0.13, 0.18, 0.36, 1.0)
PLUM_POLO = (0.34, 0.24, 0.58, 1.0)
WHITE_CRISP = (0.95, 0.96, 0.98, 1.0)
SLACKS = (0.17, 0.18, 0.23, 1.0)
CHINOS = (0.40, 0.36, 0.30, 1.0)
SHOE_DARK = (0.10, 0.09, 0.10, 1.0)
VEST_DARK = (0.22, 0.24, 0.29, 1.0)
TRACK_RED = (0.72, 0.10, 0.13, 1.0)
TRACK_BLUE = (0.10, 0.27, 0.66, 1.0)

SCREEN_GLOW = (0.44, 0.84, 0.97, 1.0)
SCREEN_UI = (0.76, 0.66, 0.98, 1.0)
GAUGE_GLASS = (0.66, 0.88, 0.98, 0.22)
GAUGE_LINE = (0.58, 0.96, 1.00, 0.96)
TALLY_RED = (1.00, 0.13, 0.15, 1.0)

SKINS = [
    (0.98, 0.79, 0.65, 1.0),
    (0.94, 0.73, 0.57, 1.0),
    (0.82, 0.61, 0.46, 1.0),
    (1.00, 0.83, 0.71, 1.0),
    (0.66, 0.47, 0.35, 1.0),
    (0.96, 0.76, 0.61, 1.0),
]
HAIRS = [
    (0.08, 0.07, 0.06, 1.0),
    (0.18, 0.13, 0.09, 1.0),
    (0.10, 0.09, 0.09, 1.0),
    (0.32, 0.24, 0.16, 1.0),
    (0.07, 0.06, 0.06, 1.0),
    (0.45, 0.45, 0.48, 1.0),
]

# ------------------------------------------------------------------ Material tiers
# Shared (u_gloss, u_spec) tiers so flattenStrong() merges static Geoms cleanly.
MATTE = (12.0, 0.08)   # uniforms, hair, skin, dark plastic, towels
SATIN = (40.0, 0.28)   # painted frames, chairs, camera bodies, bottles
METAL = (85.0, 0.65)   # aluminum umpire legs, lenses, chrome fittings


# ------------------------------------------------------------------ Geometry helpers
def _quat_from_z(z_dir):
    """Build a Panda3D Quat whose local +Z axis maps to unit vector z_dir."""
    z = Vec3(z_dir)
    if z.lengthSquared() < 1e-12:
        return Quat.identQuat()
    z.normalize()
    ref = Vec3(0, 1, 0) if abs(z.y) < 0.9 else Vec3(1, 0, 0)
    x = ref.cross(z)
    x.normalize()
    y = z.cross(x)
    y.normalize()
    q = Quat()
    q.setFromMatrix(Mat3(x, y, z))
    return q


def _cyl_between(parent, p0, p1, r, color, segs=10, name="strut", gloss=None):
    """Capped cylinder connecting local p0 -> p1."""
    a, b = Vec3(p0), Vec3(p1)
    d = b - a
    length = d.length()
    if length < 1e-5:
        return None
    np = M.cylinder(r, length, segs, color, name)
    np.reparentTo(parent)
    np.setPos(a)
    np.setQuat(_quat_from_z(d))
    if gloss is not None:
        S.glossy(np, gloss[0], gloss[1])
    return np


def _limb(parent, p0, p1, r0, r1, color, segs=10, name="limb", mid=None):
    """Tapered capsule limb from p0 (z=0) to p1 (z=-length)."""
    a, b = Vec3(p0), Vec3(p1)
    d = b - a
    length = d.length()
    if length < 1e-5:
        return None
    np = M.capsule(length, r0, r1, segs, color, name, mid=mid)
    np.reparentTo(parent)
    np.setPos(a)
    np.setQuat(_quat_from_z(-d))
    return np


def _heading_toward(src_xy, dst_xy):
    """Panda3D heading (deg) so local +Y at src_xy points toward dst_xy."""
    dx = dst_xy[0] - src_xy[0]
    dy = dst_xy[1] - src_xy[1]
    return math.degrees(math.atan2(-dx, dy))


def _make_label(parent, text, color, pos, hpr, max_w, scale_cap, font=None, name="lbl"):
    """Unlit crisp label baked from a TextNode into static geometry."""
    tn = TextNode(name)
    tn.setText(text)
    tn.setAlign(TextNode.ACenter)
    tn.setTextColor(*color)
    if font is not None:
        tn.setFont(font)
    w = max(0.1, tn.getWidth())
    sc = min(scale_cap, max_w / w)
    np = NodePath(tn.generate())
    np.reparentTo(parent)
    np.setPos(pos)
    np.setHpr(hpr)
    np.setScale(sc)
    np.setShaderOff(1)
    np.setLightOff(1)
    np.setDepthOffset(1)
    return np


# ------------------------------------------------------------------ People
# One atlas (1024 x 512) for skin and uniforms: faces on top, below them unrolled 256 x 192 uniforms
# (front in the middle, neck at the top edge).
_UNIFORMS = {"blazer": 0, "polo": 1, "vest": 2, "red": 3, "blue": 4, "plain": 5}
_PEOPLE_TEX = None


def _uniform(name):
    """Paint one unrolled uniform."""
    c = PNMImage(256, 192, 3)
    white = (0.95, 0.96, 0.98)
    if name == "plain":
        c.fill(1, 1, 1)
        return c
    base = {"blazer": NAVY_BLAZER, "polo": PLUM_POLO, "vest": VEST_DARK, "red": TRACK_RED, "blue": TRACK_BLUE}[name][:3]
    dark, light = tuple(v * 0.62 for v in base), tuple(min(1.0, v * 1.5 + 0.03) for v in base)
    c.fill(*base)
    if name == "blazer":
        for y in range(104):                                   # lapels, shirt V, tie
            h = 26.0 * (1.0 - y / 104.0)
            lap = 13.0 if y < 42 else (9.0 if y < 47 else 17.0 * max(0.0, 1.0 - (y - 47) / 60.0) + 1.0)
            w = min(h, 6.0 if y < 14 else 3.6 + y / 24.0)
            for r, col in ((h + lap + 1.2, dark), (h + lap, light), (h, white)):
                _span(c, 128 - r, 128 + r, y, col)
            if y > 5:
                _span(c, 128 - w, 128 + w, y, (0.60, 0.48, 0.86) if (y // 9) % 3 else (0.90, 0.76, 0.40))
        _rect(c, 127, 100, 2, 92, dark)
        for y in (112, 134):
            _blob(c, 133, y, 3, 3, (0.92, 0.76, 0.36), 0.9)
        for x in (78, 158):
            _rect(c, x, 150, 24, 7, light)
            _rect(c, x, 157, 24, 1, dark)
        _rect(c, 170, 72, 16, 4, (0.72, 0.62, 0.95))
        _blob(c, 84, 74, 6, 6, (0.90, 0.76, 0.40), 0.9)
        _rect(c, 0, 0, 100, 5, light)
        _rect(c, 156, 0, 100, 5, light)
    elif name == "polo":
        _rect(c, 0, 0, 256, 13, (0.80, 0.72, 0.98))
        _rect(c, 122, 13, 13, 44, light)
        for y in (24, 38, 52):
            _blob(c, 128, y, 1.8, 1.8, white, 0.9)
        for x in (56, 190):
            _rect(c, x, 0, 10, 192, (0.92, 0.90, 1.0))
            _rect(c, x + (12 if x < 128 else -4), 0, 2, 192, (0.92, 0.76, 0.36))
        _blob(c, 162, 52, 8, 8, (0.92, 0.76, 0.36), 0.9)
        _blob(c, 162, 52, 5, 5, base, 0.9)
        _draw_text(c, "司线", 0, 74, 40, (0.95, 0.94, 1.0))
        _draw_text(c, "司线", 256, 74, 40, (0.95, 0.94, 1.0))
    elif name == "vest":
        _rect(c, 126, 8, 4, 184, dark)
        for x in (74, 146):
            for y, h in ((48, 30), (108, 44)):
                _rect(c, x, y, 36, h, light)
                _rect(c, x, y + 9, 36, 2, dark)
        _rect(c, 0, 88, 256, 9, (0.80, 0.72, 0.98))
        _rect(c, 0, 0, 256, 6, dark)
        _draw_text(c, "媒体", 0, 70, 40, (0.96, 0.84, 0.46))
        _draw_text(c, "媒体", 256, 70, 40, (0.96, 0.84, 0.46))
    else:
        _rect(c, 0, 0, 256, 10, white)
        _rect(c, 127, 10, 3, 182, white)
        for x in (52, 196):
            _rect(c, x, 0, 8, 192, white)
        _rect(c, 60, 52, 136, 3, light)
        _rect(c, 0, 180, 256, 12, dark)
        for x in (82, 156):
            _rect(c, x, 138, 20, 2, dark)
        _draw_text(c, "教练", 0, 78, 42, white)
        _draw_text(c, "教练", 256, 78, 42, white)
    return c


def _people_texture():
    global _PEOPLE_TEX
    if _PEOPLE_TEX is None:
        img = PNMImage(1024, 512, 3)
        img.fill(1, 1, 1)
        for k in range(8):
            _draw_face(img, k)
        for name, k in _UNIFORMS.items():
            img.copySubImage(_uniform(name), (k % 4) * 256, 128 + (k // 4) * 192)
        _PEOPLE_TEX = tex_from(img, "officials_people")
    return _PEOPLE_TEX


_BLANK = (1.5 * 256 / 1024, 1.0 - (128 + 192 + 96) / 512)


def _uniform_uv(name, f, t):
    """f: 0..1 around the body from the back over +X, t: 0..1 hem to neck."""
    k = _UNIFORMS[name]
    return ((k % 4) + 0.004 + 0.992 * f) / 4, 1.0 - (128 + (k // 4) * 192 + 191 - 190 * min(1.0, max(0.0, t))) / 512


_VERT = struct.Struct("<6f4B2f").pack


@lru_cache(None)
def _grid_index(rows, m):
    idx = array.array("H")
    for a in (i * (m + 1) + j for i in range(rows - 1) for j in range(m)):
        idx.extend((a, a + 1, a + m + 2, a, a + m + 2, a + m + 1))
    return idx.tobytes()


def _grid(parent, P, color, uv=None, name="skin", soft=None):
    """Smooth closed-ring surface from rings P[i][j].  color / uv: constant or f(i, j); soft: added to the normals."""
    rows, m = len(P), len(P[0])
    out = []
    flat = None if callable(color) else [int(min(1.0, c) * 255) for c in color]
    for i in range(rows):
        lo, hi, ring = P[max(0, i - 1)], P[min(rows - 1, i + 1)], P[i]
        row = []
        for j in range(m):
            n = (ring[(j + 1) % m] - ring[j - 1]).cross(hi[j] - lo[j])
            if n.lengthSquared() < 1e-14:
                n = ring[0] - P[i - 1 if i else 1][0]
            n.normalize()
            if soft is not None:
                n += soft
                n.normalize()
            row.append((*ring[j], *n))
        for j in range(m + 1):
            c = flat or [int(min(1.0, v) * 255) for v in color(i, j)]
            out.append(_VERT(*row[j % m], *c, *(uv(i, j) if uv else _BLANK)))
    vdata = GeomVertexData(name, GeomVertexFormat.getV3n3c4t2(), Geom.UHStatic)
    vdata.uncleanSetNumRows(len(out))
    vdata.modifyArray(0).modifyHandle().setData(b"".join(out))
    tris = GeomTriangles(Geom.UHStatic)
    tris.modifyVertices().modifyHandle().setData(_grid_index(rows, m))
    geom = Geom(vdata)
    geom.addPrimitive(tris)
    node = GeomNode(name)
    node.addGeom(geom)
    return parent.attachNewNode(node)


def _sweep(parent, path, color, segs=12, name="limb", flat=None):
    """Tube through path = [(point, radius or (wide, thin)), ...] with rounded ends; flat: direction of the wide axis."""
    pts = [Vec3(*p) for p, _ in path]
    rings, prev = [], flat
    for i, (_, r) in enumerate(path):
        d = pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]
        d.normalize()
        u = Vec3(*prev) if prev is not None else Vec3(1, 0, 0)
        u -= d * u.dot(d)
        if u.lengthSquared() < 1e-3:
            u = Vec3(0, 1, 0) - d * d.y
        u.normalize()
        prev = u
        w = d.cross(u)
        ra, rb = r if isinstance(r, tuple) else (r, r)
        ring = [pts[i] + u * (ra * math.cos(math.tau * j / segs)) + w * (rb * math.sin(math.tau * j / segs)) for j in range(segs)]
        if i in (0, len(path) - 1):
            tip = pts[i] + d * (min(ra, rb) * (0.5 if i else -0.5))
            cap = [tip + (q - pts[i]) * 0.55 for q in ring]
            end = [Vec3(tip + d * (min(ra, rb) * (0.12 if i else -0.12)))] * segs
            rings += [ring, cap, end] if i else [end, cap, ring]
        else:
            rings.append(ring)
    if callable(color):
        n = len(path) - 1
        return _grid(parent, rings, lambda i, j: color(min(n, max(0, i - 2))), name=name)
    return _grid(parent, rings, color, name=name)


def _joint(a, b, la, lb, pole):
    """Elbow / knee position between a and b, bent towards pole; b is pulled in when out of reach."""
    a, b = Vec3(*a), Vec3(*b)
    d = b - a
    ln = min(d.length(), (la + lb) * 0.995)
    d.normalize()
    q = Vec3(*pole)
    q -= d * q.dot(d)
    q.normalize()
    x = (la * la - lb * lb + ln * ln) / (2 * ln)
    return a + d * x + q * math.sqrt(max(0.0, la * la - x * x)), a + d * ln


# Skull and neck, chin at z = 0: (z, half width, half depth, centre y)
_SKULL = [(-0.085, 0.056, 0.056, -0.034), (-0.045, 0.049, 0.052, -0.030), (-0.018, 0.047, 0.057, -0.022),
          (-0.004, 0.044, 0.062, -0.010), (0.010, 0.051, 0.073, -0.003), (0.032, 0.061, 0.084, -0.002),
          (0.058, 0.0685, 0.090, -0.003), (0.080, 0.0725, 0.093, -0.004), (0.105, 0.0755, 0.095, -0.006),
          (0.130, 0.077, 0.097, -0.008), (0.160, 0.076, 0.095, -0.011), (0.188, 0.068, 0.085, -0.013),
          (0.210, 0.051, 0.064, -0.014), (0.224, 0.028, 0.035, -0.014), (0.229, 0.004, 0.005, -0.014)]
# Hair rim height: front, front side, side, back side, back; thickness
_CUTS = {"short": ((0.186, 0.170, 0.106, 0.062, 0.040), 0.010), "part": ((0.180, 0.182, 0.112, 0.070, 0.045), 0.016),
         "crop": ((0.194, 0.182, 0.124, 0.080, 0.062), 0.005), "bun": ((0.188, 0.172, 0.112, 0.066, 0.046), 0.009),
         "bob": ((0.182, 0.160, 0.020, 0.000, -0.010), 0.015)}


def _skull_at(z):
    for a, b in zip(_SKULL, _SKULL[1:]):
        if z <= b[0]:
            k = max(0.0, (z - a[0]) / (b[0] - a[0]))
            return [u + (v - u) * k for u, v in zip(a[1:], b[1:])]
    return _SKULL[-1][1:]


def _add_head_details(pivot, skin, hair, headset=False, cap_color=None, cap_backward=False, face=0, cut="short"):
    """Head with neck, face texture, ears, hair or cap; the pivot sits at the chin (z = 0), facing +Y."""
    segs = 24
    P = []
    for z, rx, ry, cy in _SKULL:
        ring = []
        for j in range(segs):
            a = math.tau * j / segs - math.pi / 2
            f = abs(j - segs // 2) * 15.0                       # degrees from the face centre line
            jaw = 1.0 - 0.10 * max(0.0, 1.0 - abs(z - 0.02) / 0.05) * (0.5 + 0.5 * math.cos(2 * a))
            y = cy + ry * math.sin(a)
            bridge = max(0.0, 1.0 - abs(z - 0.076) / (0.026 if z < 0.076 else 0.052))
            y += (0.021 if f == 0 else 0.004 if f == 15 else 0.0) * bridge
            y -= 0.005 * max(0.0, 1.0 - abs(z - 0.110) / 0.03) * max(0.0, 1.0 - abs(f - 22.0) / 16.0)
            y += 0.004 * max(0.0, 1.0 - abs(z - 0.036) / 0.02) * max(0.0, 1.0 - f / 25.0)
            ring.append(Vec3(rx * jaw * math.cos(a), y, z))
        P.append(ring)

    def uv(i, j):
        f = j / segs * 4.0 - 2.0
        g = f * 0.42 if abs(f) <= 1.0 else math.copysign(0.42 + (abs(f) - 1.0) * 0.06, f)
        return (0.5 + g + face) / 8, 1.0 - (1.0 - min(0.97, max(0.03, (_SKULL[i][0] + 0.010) / 0.25))) / 4
    _grid(pivot, P, skin, uv, "head", soft=Vec3(0, 0.22, 0.18))
    for sx in (-1, 1):
        ear = _ball(pivot, (sx * 0.078, -0.010, 0.095), (0.010, 0.019, 0.030), skin, "ear")
        ear.setHpr(sx * -18.0, 0.0, sx * 6.0)

    edge, thick = _CUTS["crop" if cap_color is not None else cut]
    H, C = [], []
    for i in range(7):
        ring, k = [], i / 6.0
        for j in range(segs):
            a = abs(j / segs * 2.0 - 1.0) * 4.0
            q = min(3, int(a))
            s = a - q
            e = edge[q] + (edge[q + 1] - edge[q]) * s * s * (3 - 2 * s)
            z = e + (0.2285 - e) * math.sin(k * math.pi / 2)
            rx, ry, cy = _skull_at(max(z, 0.085) if cut == "bob" else z)
            if z < 0.05 and cut != "bob":
                ry += 0.018 * (0.05 - z) / 0.05                 # nape stays outside the neck
            o = thick * (0.35 + 0.65 * min(1.0, k * 3.0)) * (1.0 + 0.16 * math.sin(j * 2.6 + i * 0.7))
            b = math.tau * j / segs - math.pi / 2
            ring.append(Vec3((rx + o) * math.cos(b), cy + (ry + o) * math.sin(b), z + (o * 0.9 if k > 0.6 else 0.0)))
        H.append(ring)
    _grid(pivot, H, lambda i, j: tuple(c * (0.80 + 0.26 * ((j * 7 + i) % 3) / 2 + 0.10 * i / 6) for c in hair[:3]) + (1.0,),
          name="hair")
    if cut == "bun" and cap_color is None:
        _ball(pivot, (0.0, -0.118, 0.150), (0.038, 0.034, 0.036), hair, "hair_bun")

    if cap_color is not None:
        dome = []
        for z, k in ((0.150, 1.0), (0.172, 1.01), (0.196, 0.97), (0.216, 0.82), (0.232, 0.55), (0.240, 0.22), (0.242, 0.02)):
            dome.append([Vec3(0.089 * k * math.cos(a), -0.012 + 0.108 * k * math.sin(a), z)
                         for a in (math.tau * j / segs - math.pi / 2 for j in range(segs))])
        _grid(pivot, dome, cap_color, name="cap")
        d = -1.0 if cap_backward else 1.0
        brim = _ball(pivot, (0.0, d * 0.108 - 0.012, 0.152), (0.070, 0.074, 0.007), cap_color, "cap_brim")
        brim.setP(-10.0 * d)
        _ball(pivot, (0.0, -0.012, 0.244), (0.009, 0.009, 0.005), cap_color, "cap_button")

    if headset:
        arc = [(Vec3(0.090 * math.cos(a), -0.008, 0.105 + 0.140 * math.sin(a)), 0.006) for a in (math.pi * i / 12 for i in range(13))]
        _sweep(pivot, arc, OBSIDIAN, 6, "hs_band")
        for sx in (-1, 1):
            _ball(pivot, (sx * 0.090, -0.008, 0.098), (0.016, 0.030, 0.034), SLATE_DARK, "hs_cup")
            _ball(pivot, (sx * 0.102, -0.008, 0.098), (0.009, 0.020, 0.023), SILVER, "hs_trim")
        _sweep(pivot, [((-0.092, 0.006, 0.082), 0.0035), ((-0.080, 0.070, 0.050), 0.0035), ((-0.030, 0.104, 0.036), 0.0035)],
               OBSIDIAN, 6, "hs_boom")
        _ball(pivot, (-0.026, 0.106, 0.036), (0.010, 0.010, 0.008), OBSIDIAN, "hs_tip")


def _ball(parent, pos, radii, color, name):
    """Small ellipsoid."""
    P = []
    for i in range(8):
        b = math.pi * (i / 7.0 - 0.5)
        k = max(1e-3, math.cos(b))
        P.append([Vec3(radii[0] * k * math.cos(a), radii[1] * k * math.sin(a), radii[2] * math.sin(b))
                  for a in (math.tau * j / 12 for j in range(12))])
    np = _grid(parent, P, color, name=name)
    np.setPos(*pos)
    return np


def _hand(parent, wrist, aim, skin, side, palm=(0, 0, 1), curl=0.35):
    """Mitten hand with thumb from the wrist along aim; palm: normal of the hand back, curl bends the fingers."""
    w, d, up = Vec3(*wrist), Vec3(*aim), Vec3(*palm)
    d.normalize()
    up -= d * up.dot(d)
    up.normalize()
    across = d.cross(up)
    f = d - up * curl
    f.normalize()
    k = w + d * 0.075
    _sweep(parent, [(w - d * 0.01, (0.025, 0.021)), (w + d * 0.030, (0.036, 0.018)), (k, (0.041, 0.016)),
                    (k + f * 0.035, (0.039, 0.013)), (k + f * 0.070, (0.031, 0.010))], skin, 12, "hand", flat=across)
    t = across * (side if up.z >= 0 else -side)
    b = w + d * 0.025 - t * 0.026
    _sweep(parent, [(b, 0.012), (b + d * 0.030 - t * 0.014 - up * 0.010, 0.011), (b + d * 0.056 - t * 0.012 - up * 0.018, 0.008)],
           skin, 8, "thumb")


# Torso along the spine, hem to neck: (t, half width, half depth, forward bulge)
_BODY = [(-0.10, 0.168, 0.124, 0.000), (0.00, 0.172, 0.124, 0.000), (0.16, 0.164, 0.120, 0.006), (0.34, 0.153, 0.112, 0.010),
         (0.52, 0.163, 0.118, 0.014), (0.68, 0.180, 0.120, 0.012), (0.80, 0.187, 0.106, 0.004), (0.875, 0.170, 0.088, -0.004),
         (0.925, 0.128, 0.074, -0.006), (0.965, 0.084, 0.066, -0.002), (1.00, 0.064, 0.062, 0.002)]


def _add_person(parent, hip, neck, hands, feet, skin, hair, top, sleeve, pants=SLACKS, short=False, slim=1.0, face=0,
                head=(0.0, 0.0), aims=None, elbows=None, palms=None, knees=(0.35, 1.0, 0.6), cuff=False, head_node=None,
                thigh=0.40, **look):
    """Clothed figure posed by its end points.

    hip, neck: (y, z) of the pelvis centre and the neck base; hands / feet: right (+X) and left targets (wrists, soles);
    head: heading, pitch; look goes to _add_head_details.  head_node: separate parent for the head (umpire)."""
    body = parent.attachNewNode("person")
    body.setTexture(_people_texture())
    h, n = Vec3(0, *hip), Vec3(0, *neck)
    ax = n - h
    ln = ax.length()
    ax.normalize()
    fwd = Vec3(1, 0, 0).cross(ax) * -1.0
    segs = 24

    def spine(t):                                               # slight S curve: chest forward of the straight line
        return h + ax * (t * ln) - fwd * (0.022 * math.sin(math.pi * min(1.0, max(0.0, t * 1.15))))
    P = []
    for t, rx, ry, bulge in _BODY:
        c = spine(t) + fwd * bulge
        ring = []
        for j in range(segs):
            a = math.tau * j / segs - math.pi / 2
            ca, sa = math.cos(a), math.sin(a)
            ring.append(c + Vec3(1, 0, 0) * (rx * slim * math.copysign(abs(ca) ** 0.86, ca)) + fwd * (ry * math.copysign(abs(sa) ** 0.86, sa)))
        P.append(ring)
    _grid(body, P, (1, 1, 1, 1), lambda i, j: _uniform_uv(top, j / segs, (_BODY[i][0] + 0.10) / 1.10), "torso")

    aims = aims or ((-0.2, 1.0, -0.3), (0.2, 1.0, -0.3))
    elbows = elbows or ((1.0, -0.7, -0.8), (-1.0, -0.7, -0.8))
    palms = palms or ((0, 0, 1), (0, 0, 1))
    for k, s in enumerate((1, -1)):
        sh = spine(0.835) + Vec3(s * 0.158 * slim, 0, 0)
        wrist = Vec3(*hands[k])
        el, wr = _joint(sh, wrist, 0.275, 0.255, elbows[k])
        fore = wr - el
        ma, up = sh + (el - sh) * 0.50, el - sh
        if short:
            c = sh + up * 0.62
            _sweep(body, [(sh, 0.060), (sh + up * 0.18, 0.061), (ma, 0.057), (c, 0.056)], sleeve, 14, "sleeve")
            _sweep(body, [(sh + up * 0.45, 0.044), (sh + up * 0.72, 0.043), (el - up * 0.10, 0.038), (el + fore * 0.04, 0.038),
                          (el + fore * 0.28, 0.040), (el + fore * 0.62, 0.032), (wr, 0.025)], skin, 14, "forearm")
        else:
            _sweep(body, [(sh, 0.060), (sh + up * 0.18, 0.062), (ma, 0.056), (el - up * 0.14, 0.049), (el, 0.047),
                          (el + fore * 0.16, 0.047), (el + fore * 0.55, 0.041), (wr - fore * 0.06, 0.036)], sleeve, 14, "sleeve")
            if cuff:
                _sweep(body, [(wr - fore * 0.12, 0.033), (wr, 0.032)], WHITE_CRISP, 12, "cuff")
        _hand(body, wr, aims[k], skin, s, palms[k])

        # trousers: thigh, knee, calf, hem
        hp = h + Vec3(s * 0.088 * slim, 0, -0.005)
        ank = Vec3(*feet[k]) + Vec3(0, -0.045, 0.095)
        kn, ank = _joint(hp, ank, thigh, 0.43, (s * knees[0], knees[1], knees[2]))
        th, shn = kn - hp, ank - kn
        _sweep(body, [(hp, 0.090), (hp + th * 0.35, 0.084), (hp + th * 0.72, 0.069), (kn - th * 0.10, 0.060), (kn, 0.058),
                      (kn + shn * 0.12, 0.057), (kn + shn * 0.36, 0.059), (kn + shn * 0.72, 0.048), (ank, 0.046)],
               pants, 14, "leg")
        _add_shoe(body, Vec3(ank.x, ank.y + 0.045, feet[k][2]), SHOE_DARK if pants != CHINOS else (0.80, 0.80, 0.82, 1.0),
                  length=0.26, width=0.092, height=0.085, gloss=None)
    hd = head_node if head_node is not None else body.attachNewNode("head")
    if head_node is None:
        hd.setPos(n + ax * 0.012 + Vec3(0, 0.026, 0.008))
        hd.setHpr(head[0], head[1], 0.0)
    else:
        hd.setTexture(_people_texture())
    _add_head_details(hd, skin, hair, face=face, **look)
    return body


def _add_shoe(parent, pos, color=SHOE_DARK, length=0.22, width=0.085, height=0.065, gloss=SATIN):
    """Shoe with a pale sole, centred at pos, resting on pos.z."""
    grp = parent.attachNewNode("shoe")
    grp.setPos(pos)
    w, ln = width * 0.5, length * 0.5
    sole = ((0.0, 0.97, 0.97, 0.0), (0.20, 1.02, 1.02, 0.0))
    upper = ((0.20, 0.97, 0.97, 0.0), (0.46, 0.95, 0.93, -0.03), (0.74, 0.84, 0.70, -0.24), (1.0, 0.72, 0.44, -0.46), (0.98, 0.2, 0.1, -0.46))
    for rows, col in ((sole, (0.55, 0.55, 0.58, 1.0)), (upper, color)):
        P = [[Vec3(w * rx * math.copysign(abs(math.cos(a)) ** 0.8, math.cos(a)),
                   ln * (cy + ry * math.copysign(abs(math.sin(a)) ** 0.8, math.sin(a))), height * z)
              for a in (math.tau * j / 14 for j in range(14))] for z, rx, ry, cy in rows]
        np = _grid(grp, P, col, name="shoe")
        if gloss is not None:
            S.glossy(np, *gloss)
    return grp


# ------------------------------------------------------------------ 1. Umpire High-Chair & Umpire
def _build_umpire_station(static_root, anim_root, font=None):
    """Elevated Championship Umpire High-Chair + Detailed Seated Umpire at (+4.55, 0.0).

    Local +Y faces -X (toward court). All parts stay within local y <= +0.41
    so world x >= 4.14 (safely outside the 4.10 clearance boundary).
    """
    u = static_root.attachNewNode("umpire_station")
    u.setPos(4.55, 0.0, 0.0)
    u.setH(90.0)

    chair = u.attachNewNode("umpire_chair")
    metal_gloss = METAL
    dark_gloss = SATIN

    # Floor runner rails (obsidian + silver end-caps)
    for sx in (-1, 1):
        rail = M.box(0.055, 0.78, 0.036, OBSIDIAN, "u_rail")
        rail.reparentTo(chair)
        rail.setPos(sx * 0.34, -0.03, 0.018)
        S.glossy(rail, *dark_gloss)
        for ey in (-0.42, 0.36):
            cap = M.box(0.060, 0.032, 0.040, SILVER, "u_cap")
            cap.reparentTo(chair)
            cap.setPos(sx * 0.34, ey, 0.020)
            S.glossy(cap, *metal_gloss)

    # A-frame metallic-silver main legs & top seat frame
    for sx in (-1, 1):
        x0, x1 = sx * 0.34, sx * 0.28
        _cyl_between(chair, (x0, 0.33, 0.03), (x1, 0.20, 1.44), 0.022, SILVER, 10, "u_fleg", metal_gloss)
        _cyl_between(chair, (x0, -0.39, 0.03), (x1, -0.23, 1.44), 0.022, SILVER, 10, "u_rleg", metal_gloss)
        # Top side rail under seat
        _cyl_between(chair, (x1, -0.24, 1.44), (x1, 0.21, 1.44), 0.019, SILVER, 8, "u_toprail", metal_gloss)
        # Diagonal brace on rear-side
        _cyl_between(chair, (x0, -0.35, 0.16), (x1, 0.16, 1.12), 0.012, GUNMETAL, 8, "u_brace", dark_gloss)

    # Cross-beams connecting left/right A-frames
    for z, yf, yr in ((0.18, 0.31, -0.37), (0.98, 0.24, -0.28), (1.44, 0.20, -0.23)):
        _cyl_between(chair, (-0.31, yf, z), (0.31, yf, z), 0.015, GUNMETAL, 8, "u_xf", dark_gloss)
        _cyl_between(chair, (-0.31, yr, z), (0.31, yr, z), 0.015, GUNMETAL, 8, "u_xr", dark_gloss)

    # Side ladder rungs on the +X (North) side so South camera sees clean skirt + silver rungs peek
    # Plus rear ladder rungs along -Y for visual accessibility
    for z in (0.32, 0.62, 0.92, 1.22):
        f = (z - 0.03) / (1.44 - 0.03)
        x_side = 0.34 + (0.28 - 0.34) * f
        yf = 0.33 + (0.20 - 0.33) * f
        yr = -0.39 + (-0.23 - (-0.39)) * f
        _cyl_between(chair, (x_side, yr, z), (x_side, yf, z), 0.014, SILVER_BRIGHT, 8, "u_rung", metal_gloss)
        tread = M.box(0.036, (yf - yr) * 0.72, 0.010, OBSIDIAN, "u_tread")
        tread.reparentTo(chair)
        tread.setPos(x_side, 0.5 * (yf + yr), z + 0.012)

    # Dark-violet & gold tournament skirt panel wrapping base (front + South side + rear)
    # Front panel (faces +Y = court)
    f_skirt = M.box(0.60, 0.024, 0.80, VIOLET_DEEP, "u_skirt_f")
    f_skirt.reparentTo(chair)
    f_skirt.setPos(0.0, 0.275, 0.56)
    f_skirt.setP(-5.2)
    S.glossy(f_skirt, *SATIN)
    for dz, col, h in ((0.385, GOLD, 0.026), (-0.385, GOLD, 0.026), (0.345, LAVENDER, 0.012)):
        trim = M.box(0.604, 0.028, h, col, "u_trim_f")
        trim.reparentTo(chair)
        trim.setPos(0.0, 0.275 - dz * 0.091, 0.56 + dz)
        trim.setP(-5.2)
        S.glossy(trim, *METAL)

    # South-facing side panel (-X local = facing South gameplay camera!)
    s_skirt = M.box(0.024, 0.60, 0.78, VIOLET_DEEP, "u_skirt_s")
    s_skirt.reparentTo(chair)
    s_skirt.setPos(-0.312, -0.03, 0.56)
    s_skirt.setR(2.5)
    S.glossy(s_skirt, *SATIN)
    for dz, col, h in ((0.375, GOLD, 0.024), (-0.375, GOLD, 0.024), (0.335, LAVENDER, 0.011)):
        trim = M.box(0.028, 0.604, h, col, "u_trim_s")
        trim.reparentTo(chair)
        trim.setPos(-0.312 + dz * 0.043, -0.03, 0.56 + dz)
        trim.setR(2.5)
        S.glossy(trim, *METAL)

    # Rear modesty panel (-Y local)
    r_skirt = M.box(0.60, 0.022, 0.78, VIOLET_DEEP, "u_skirt_r")
    r_skirt.reparentTo(chair)
    r_skirt.setPos(0.0, -0.325, 0.56)
    r_skirt.setP(6.4)

    # Crisp gold "SMASH OPEN" tournament branding baked into static geometry
    u_labels = anim_root.attachNewNode("umpire_labels")
    u_labels.setPos(4.55, 0.0, 0.0)
    u_labels.setH(90.0)
    _make_label(
        u_labels,
        "SMASH OPEN",
        GOLD_SOFT,
        Vec3(0.0, 0.296, 0.55),
        Vec3(180.0, 5.2, 0.0),
        max_w=0.52,
        scale_cap=0.095,
        font=font,
        name="u_brand_f",
    )
    _make_label(
        u_labels,
        "SMASH OPEN",
        GOLD_SOFT,
        Vec3(-0.334, -0.03, 0.55),
        Vec3(-90.0, -2.5, 0.0),
        max_w=0.52,
        scale_cap=0.092,
        font=font,
        name="u_brand_s",
    )
    u_labels.flattenStrong()

    # Footrest bar (local y = +0.355 -> world x = 4.195)
    for sx in (-1, 1):
        _cyl_between(chair, (sx * 0.295, 0.24, 1.00), (sx * 0.26, 0.355, 0.99), 0.014, SILVER, 8, "u_fr_arm", metal_gloss)
    _cyl_between(chair, (-0.265, 0.355, 0.99), (0.265, 0.355, 0.99), 0.016, SILVER, 10, "u_fr_bar", metal_gloss)
    fpad = M.box(0.46, 0.055, 0.018, OBSIDIAN, "u_fr_pad")
    fpad.reparentTo(chair)
    fpad.setPos(0.0, 0.355, 1.004)

    # Ergonomic contoured seat pan (seat z = 1.48)
    base_plate = M.box(0.56, 0.48, 0.035, SLATE_DARK, "u_baseplate")
    base_plate.reparentTo(chair)
    base_plate.setPos(0.0, -0.01, 1.455)
    seat = M.loft(
        [
            (1.465, 0.265, 0.225),
            (1.485, 0.275, 0.235),
            (1.505, 0.255, 0.215),
        ],
        segs=18,
        color=OBSIDIAN,
        name="u_seat",
        power=3.0,
    )
    seat.reparentTo(chair)
    seat.setY(-0.01)
    S.glossy(seat, *SATIN)
    # Seat side bolsters (violet accent)
    for sx in (-1, 1):
        bol = M.box(0.045, 0.41, 0.045, VIOLET_MID, "u_seat_bol")
        bol.reparentTo(chair)
        bol.setPos(sx * 0.255, -0.01, 1.500)

    # Ergonomic backrest
    back_shell = M.loft(
        [
            (1.52, 0.26, 0.036, 0.0, -0.22),
            (1.74, 0.27, 0.042, 0.0, -0.24),
            (1.96, 0.24, 0.038, 0.0, -0.25),
            (2.04, 0.17, 0.030, 0.0, -0.245),
        ],
        segs=16,
        color=OBSIDIAN,
        name="u_back",
        power=3.0,
    )
    back_shell.reparentTo(chair)
    S.glossy(back_shell, *SATIN)
    # Backrest lavender piping & rear gold accent stripe
    for sx in (-1, 1):
        _cyl_between(chair, (sx * 0.255, -0.22, 1.53), (sx * 0.235, -0.25, 1.98), 0.014, VIOLET_MID, 8, "u_btrim")
        _cyl_between(chair, (sx * 0.22, -0.22, 1.46), (sx * 0.22, -0.25, 1.66), 0.016, SILVER, 8, "u_bsup", metal_gloss)
    gstripe = M.box(0.32, 0.012, 0.022, GOLD, "u_bstripe")
    gstripe.reparentTo(chair)
    gstripe.setPos(0.0, -0.285, 1.90)
    S.glossy(gstripe, *METAL)

    # Armrests (left & right)
    for sx in (-1, 1):
        _cyl_between(chair, (sx * 0.28, -0.14, 1.46), (sx * 0.295, -0.14, 1.71), 0.014, SILVER, 8, "u_arm_r", metal_gloss)
        _cyl_between(chair, (sx * 0.28, 0.16, 1.46), (sx * 0.295, 0.16, 1.71), 0.014, SILVER, 8, "u_arm_f", metal_gloss)
        pad = M.box(0.068, 0.39, 0.034, OBSIDIAN, "u_armpad")
        pad.reparentTo(chair)
        pad.setPos(sx * 0.295, 0.01, 1.725)
        S.glossy(pad, *SATIN)

    # Digital scoring console / tablet on articulated silver swing-arm (umpire's right = +X)
    _cyl_between(chair, (0.295, 0.19, 1.72), (0.27, 0.30, 1.75), 0.010, SILVER, 8, "u_tab_arm1", metal_gloss)
    _cyl_between(chair, (0.27, 0.30, 1.75), (0.19, 0.32, 1.79), 0.009, SILVER, 8, "u_tab_arm2", metal_gloss)
    tablet = u.attachNewNode("umpire_tablet")
    tablet.setPos(0.18, 0.32, 1.81)
    tablet.setHpr(22.0, -34.0, 0.0)
    bezel = M.box(0.25, 0.018, 0.175, OBSIDIAN, "u_tab_bezel")
    bezel.reparentTo(tablet)
    S.glossy(bezel, *SATIN)
    rim = M.box(0.258, 0.012, 0.182, SILVER, "u_tab_rim")
    rim.reparentTo(tablet)
    rim.setY(0.004)
    # Glowing cyan-lavender screen (faces -Y toward umpire and visible from angles)
    scr = M.quad(0.224, 0.148, SCREEN_GLOW, "u_tab_scr")
    scr.reparentTo(tablet)
    scr.setP(90.0)
    scr.setY(-0.011)
    S.unlit(scr)
    # Subtle unlit UI header & score bars on screen
    hdr = M.quad(0.214, 0.024, SCREEN_UI, "u_tab_hdr")
    hdr.reparentTo(tablet)
    hdr.setP(90.0)
    hdr.setPos(0.0, -0.0125, 0.054)
    S.unlit(hdr)
    for bx in (-0.055, 0.055):
        card = M.quad(0.088, 0.068, (0.90, 0.96, 1.0, 1.0), "u_tab_card")
        card.reparentTo(tablet)
        card.setP(90.0)
        card.setPos(bx, -0.0125, -0.006)
        S.unlit(card)

    # Slim curved gooseneck microphone on left front (-X)
    mic_pts = [
        Vec3(-0.275, 0.19, 1.73),
        Vec3(-0.275, 0.27, 1.80),
        Vec3(-0.240, 0.32, 1.91),
        Vec3(-0.165, 0.33, 1.99),
        Vec3(-0.085, 0.30, 2.01),
    ]
    goose = M.tube_path(mic_pts, 0.0055, 6, GUNMETAL, "u_mic_neck")
    goose.reparentTo(chair)
    S.glossy(goose, *METAL)
    mic_ring = M.ellipsoid(0.009, 0.009, 0.009, 8, 5, SILVER, "u_mic_ring")
    mic_ring.reparentTo(chair)
    mic_ring.setPos(-0.095, 0.305, 2.008)
    mic_foam = M.ellipsoid(0.015, 0.024, 0.015, 10, 6, OBSIDIAN, "u_mic_foam")
    mic_foam.reparentTo(chair)
    mic_foam.setPos(-0.072, 0.292, 2.012)
    mic_foam.setH(28.0)

    # ---------------- Seated umpire: blazer, shirt and tie, headset ----------------
    umpire_pivot = anim_root.attachNewNode("umpire_head_pivot")
    umpire_pivot.setPos(4.55, 0.0, 0.0)
    umpire_pivot.setH(90.0)
    umpire_head = umpire_pivot.attachNewNode("umpire_head")
    _add_person(u, hip=(-0.075, 1.595), neck=(-0.045, 2.115), hands=((0.205, 0.140, 1.765), (-0.285, 0.180, 1.775)),
                feet=((0.115, 0.335, 1.013), (-0.115, 0.335, 1.013)), skin=SKINS[0], hair=HAIRS[5], top="blazer",
                sleeve=NAVY_BLAZER, face=7, cut="part", headset=True, cuff=True, thigh=0.375, head_node=umpire_head,
                aims=((-0.12, 1.0, 0.55), (0.1, 1.0, -0.12)), knees=(0.2, 1.0, 0.7))
    S.glossy(umpire_head, *MATTE)
    umpire_head.flattenStrong()
    umpire_head.setPos(0.0, -0.016, 2.136)
    return umpire_head


# ------------------------------------------------------------------ 2. Service Judge & 1.15m Gauge
def _build_service_judge(static_root, anim_root):
    """Service Judge at (-4.55, 0.0) facing +X + 1.15m Service-Height Gauge at (-4.15, 0.45)."""
    sj = static_root.attachNewNode("service_judge_station")
    sj.setPos(-4.55, 0.0, 0.0)
    sj.setH(-90.0)  # local +Y -> world +X (toward net)

    # Sleek dark tournament official chair (seat z = 0.52)
    chair = sj.attachNewNode("sj_chair")
    metal_gloss = METAL
    for sx in (-1, 1):
        # Sled-frame tubular silver legs
        _cyl_between(chair, (sx * 0.23, -0.25, 0.018), (sx * 0.23, 0.22, 0.018), 0.014, SILVER, 8, "sj_rail", metal_gloss)
        _cyl_between(chair, (sx * 0.23, 0.21, 0.018), (sx * 0.23, 0.19, 0.50), 0.014, SILVER, 8, "sj_fl", metal_gloss)
        _cyl_between(chair, (sx * 0.23, -0.24, 0.018), (sx * 0.23, -0.21, 0.50), 0.014, SILVER, 8, "sj_rl", metal_gloss)
        # Armrests
        _cyl_between(chair, (sx * 0.24, 0.14, 0.50), (sx * 0.25, 0.14, 0.72), 0.011, GUNMETAL, 8, "sj_af")
        _cyl_between(chair, (sx * 0.24, -0.18, 0.50), (sx * 0.25, -0.18, 0.72), 0.011, GUNMETAL, 8, "sj_ar")
        arm = M.box(0.052, 0.34, 0.028, OBSIDIAN, "sj_armpad")
        arm.reparentTo(chair)
        arm.setPos(sx * 0.25, -0.02, 0.73)

    seat = M.loft(
        [(0.495, 0.23, 0.21), (0.525, 0.24, 0.22), (0.540, 0.22, 0.20)],
        segs=16,
        color=OBSIDIAN,
        name="sj_seat",
        power=3.0,
    )
    seat.reparentTo(chair)
    seat.setY(-0.02)
    back = M.loft(
        [
            (0.55, 0.23, 0.032, 0.0, -0.21),
            (0.76, 0.235, 0.036, 0.0, -0.23),
            (0.96, 0.21, 0.032, 0.0, -0.24),
        ],
        segs=14,
        color=OBSIDIAN,
        name="sj_back",
        power=3.0,
    )
    back.reparentTo(chair)
    btrim = M.box(0.36, 0.014, 0.022, VIOLET_MID, "sj_btrim")
    btrim.reparentTo(chair)
    btrim.setPos(0.0, -0.268, 0.88)

    # Seated service judge: same blazer, clipboard on the lap
    body = sj.attachNewNode("sj_body")
    _add_person(body, hip=(-0.065, 0.635), neck=(-0.010, 1.150), hands=((0.125, 0.185, 0.800), (-0.125, 0.185, 0.790)),
                feet=((0.120, 0.295, 0.0), (-0.120, 0.270, 0.0)), skin=SKINS[1], hair=HAIRS[1], top="blazer",
                sleeve=NAVY_BLAZER, face=6, cut="bun", slim=0.92, headset=True, cuff=True, thigh=0.375, head=(-3.0, -6.0),
                aims=((-0.35, 1.0, -0.1), (0.35, 1.0, -0.1)), knees=(0.15, 1.0, 0.7))

    # Clipboard with white form sheet & silver clip
    cb = body.attachNewNode("sj_clipboard")
    cb.setPos(0.0, 0.265, 0.835)
    cb.setP(20.0)
    board = M.box(0.22, 0.29, 0.012, OBSIDIAN, "cb_board")
    board.reparentTo(cb)
    paper = M.box(0.185, 0.245, 0.005, WHITE_CRISP, "cb_paper")
    paper.reparentTo(cb)
    paper.setPos(0.0, -0.005, 0.008)
    clip = M.box(0.075, 0.028, 0.014, SILVER, "cb_clip")
    clip.reparentTo(cb)
    clip.setPos(0.0, 0.125, 0.012)

    # ---------------- Iconic 1.15m Fixed-Height Service Gauge ----------------
    # Placed at x = -4.15, y = 0.45 with weighted base extending slightly toward -X
    # so EVERY vertex stays strictly <= -4.13 (< -4.10 clearance).
    gauge = static_root.attachNewNode("service_height_gauge")
    gauge.setPos(-4.155, 0.45, 0.0)

    g_opaque = gauge.attachNewNode("gauge_opaque")
    # Weighted dark-anodized base offset slightly toward -X (x in [-0.18, +0.025] local -> world [-4.335, -4.13])
    gbase = M.box(0.20, 0.28, 0.028, OBSIDIAN, "g_base")
    gbase.reparentTo(g_opaque)
    gbase.setPos(-0.075, 0.0, 0.014)
    S.glossy(gbase, *SATIN)
    gtrim = M.box(0.204, 0.284, 0.008, VIOLET_MID, "g_btrim")
    gtrim.reparentTo(g_opaque)
    gtrim.setPos(-0.075, 0.0, 0.028)

    # Slender dark-anodized mast centered at local x = -0.005 (world x = -4.16)
    mast = M.cylinder(0.014, 0.985, 12, OBSIDIAN, "g_mast")
    mast.reparentTo(g_opaque)
    mast.setPos(-0.005, 0.0, 0.024)
    S.glossy(mast, *SATIN)
    for cz in (0.04, 0.56, 0.965):
        col = M.cylinder(0.020, 0.026, 12, SILVER, "g_collar")
        col.reparentTo(g_opaque)
        col.setPos(-0.005, 0.0, cz)
        S.glossy(col, *METAL)

    # Aluminum frame holding the transparent glass sight-pane centered at z = 1.15m
    pane_w = 0.36
    pane_h = 0.32
    z_bot = 1.15 - pane_h * 0.5  # 0.99
    z_top = 1.15 + pane_h * 0.5  # 1.31
    # Horizontal bottom/top bars and side rails (in YZ plane at local x = 0)
    bot_bar = M.box(0.018, pane_w + 0.024, 0.018, OBSIDIAN, "g_botbar")
    bot_bar.reparentTo(g_opaque)
    bot_bar.setPos(0.0, 0.0, z_bot)
    top_bar = M.box(0.016, pane_w + 0.024, 0.014, OBSIDIAN, "g_topbar")
    top_bar.reparentTo(g_opaque)
    top_bar.setPos(0.0, 0.0, z_top)
    for sy in (-1, 1):
        rail = M.box(0.016, 0.014, pane_h, GUNMETAL, "g_rail")
        rail.reparentTo(g_opaque)
        rail.setPos(0.0, sy * (pane_w * 0.5 + 0.006), 1.15)
        S.glossy(rail, *METAL)
        # Small gold calibration ticks at exact z = 1.15m on both vertical frame edges
        tick = M.box(0.022, 0.022, 0.014, GOLD, "g_tick")
        tick.reparentTo(g_opaque)
        tick.setPos(0.0, sy * (pane_w * 0.5 + 0.008), 1.15)
        S.glossy(tick, *METAL)

    # Translucent glass sight-pane (kept separate from opaque flattened mesh)
    pane = M.box(0.005, pane_w - 0.004, pane_h - 0.016, GAUGE_GLASS, "g_glass")
    pane.reparentTo(anim_root)
    pane.setPos(-4.155, 0.45, 1.15)
    pane.setTransparency(TransparencyAttrib.MAlpha)
    pane.setTwoSided(True)
    pane.setDepthWrite(False)
    pane.setBin("transparent", 12)
    S.glossy(pane, *METAL)

    # Crisp glowing thin horizontal 1.15m sight-line (unlit)
    g_unlit = gauge.attachNewNode("gauge_unlit")
    sline = M.box(0.009, pane_w - 0.008, 0.0065, GAUGE_LINE, "g_sightline")
    sline.reparentTo(g_unlit)
    sline.setPos(0.0, 0.0, 1.15)
    # Secondary hairline ticks 4cm above/below for authentic optical sight feel
    for dz in (-0.04, 0.04):
        for sy in (-1, 1):
            st = M.box(0.008, 0.036, 0.003, (0.75, 0.92, 1.0, 0.85), "g_subtick")
            st.reparentTo(g_unlit)
            st.setPos(0.0, sy * (pane_w * 0.5 - 0.028), 1.15 + dz)
    S.unlit(g_unlit)


# ------------------------------------------------------------------ 3. Line Judges (6 officials)
def _add_line_judge(parent, pos, heading, idx):
    """Build one compact folding tournament chair + attentive seated line judge.

    Local footprint stays within y in [-0.30, +0.40], x in [-0.25, +0.25] so
    baseline judges at y=+-8.56 stay strictly outside |y| >= 8.16 (> 8.10).
    """
    lj = parent.attachNewNode(f"line_judge_{idx}")
    lj.setPos(pos)
    lj.setH(heading)

    # Compact dark-violet / charcoal X-frame folding tournament chair (seat z = 0.44)
    for sx in (-1, 1):
        x = sx * 0.205
        _cyl_between(lj, (x, -0.25, 0.012), (x, 0.18, 0.44), 0.011, SLATE_DARK, 6, "lj_l1")
        _cyl_between(lj, (x, 0.19, 0.012), (x, -0.22, 0.44), 0.011, SLATE_DARK, 6, "lj_l2")
        _cyl_between(lj, (x, -0.22, 0.43), (x, -0.27, 0.81), 0.011, SLATE_DARK, 6, "lj_bkpost")
    _cyl_between(lj, (-0.205, 0.15, 0.20), (0.205, 0.15, 0.20), 0.009, GUNMETAL, 6, "lj_xf")
    _cyl_between(lj, (-0.205, -0.21, 0.20), (0.205, -0.21, 0.20), 0.009, GUNMETAL, 6, "lj_xr")

    seat = M.box(0.41, 0.37, 0.036, VIOLET_DEEP, "lj_seat")
    seat.reparentTo(lj)
    seat.setPos(0.0, -0.02, 0.445)
    back = M.box(0.41, 0.032, 0.33, VIOLET_DEEP, "lj_back")
    back.reparentTo(lj)
    back.setPos(0.0, -0.245, 0.66)
    back.setP(8.0)
    bbar = M.box(0.414, 0.036, 0.020, LAVENDER, "lj_bbar")
    bbar.reparentTo(lj)
    bbar.setPos(0.0, -0.268, 0.815)

    # Leaning forward, hands on the knees, eyes on the line
    female = idx in (1, 3, 5)
    hx = 0.142
    _add_person(lj, hip=(-0.085, 0.560), neck=(0.075, 1.045), hands=((hx, 0.205, 0.640), (-hx, 0.205, 0.640)),
                feet=((0.135, 0.235, 0.0), (-0.135, 0.255, 0.0)), skin=SKINS[idx % len(SKINS)], hair=HAIRS[idx % len(HAIRS)],
                top="polo", sleeve=PLUM_POLO, short=True, slim=0.92 if female else 1.0, thigh=0.375,
                face=(0, 4, 2, 6, 1, 4)[idx], cut=("short", "bun", "part", "bob", "short", "bun")[idx],
                head=(((idx % 3) - 1) * 9.0, -7.0), cap_color=PLUM_POLO if idx in (1, 4) else None,
                aims=((-0.05, 1.0, -0.42), (0.05, 1.0, -0.42)), elbows=((1.0, -0.5, 0.2), (-1.0, -0.5, 0.2)),
                knees=(0.18, 1.0, 0.7))


def _build_line_judges(root):
    """Build 6 line judges grouped and flattened per court side for crisp FPS."""
    specs = {
        "north": [
            ((-2.55, 8.56, 0.0), 180.0, 0),
            ((2.55, 8.56, 0.0), 180.0, 1),
        ],
        "south": [
            ((-2.55, -8.56, 0.0), 0.0, 2),
            ((2.55, -8.56, 0.0), 0.0, 3),
        ],
        "west": [
            ((-4.95, 4.40, 0.0), -90.0, 4),
        ],
        "east": [
            ((4.95, -4.40, 0.0), 90.0, 5),
        ],
    }
    for side, items in specs.items():
        grp = root.attachNewNode(f"line_judges_{side}")
        for pos, heading, idx in items:
            _add_line_judge(grp, pos, heading, idx)


# ------------------------------------------------------------------ 4. Gear Boxes, Shuttle Dispenser, Coach Chairs
def _build_gear_basket(parent, pos, idx):
    """Sleek dark-obsidian / lavender-trimmed player equipment basket with towels, bottles & racket bag."""
    b = parent.attachNewNode(f"gear_basket_{idx}")
    b.setPos(pos)
    b.setH(-90.0)  # local +Y faces +X (toward court)

    # Molded tapered obsidian basket shell (0.56w x 0.40d x 0.34h)
    outer = M.loft(
        [
            (0.00, 0.255, 0.175),
            (0.03, 0.265, 0.185),
            (0.31, 0.285, 0.205),
            (0.34, 0.292, 0.212),
        ],
        segs=20,
        color=OBSIDIAN,
        name="gb_shell",
        power=5.0,
    )
    outer.reparentTo(b)
    S.glossy(outer, *SATIN)

    # Lavender top rim collar & gold front accent strip
    rim = M.loft(
        [(0.322, 0.294, 0.214), (0.346, 0.296, 0.216)],
        segs=20,
        color=LAVENDER,
        name="gb_rim",
        power=5.0,
    )
    rim.reparentTo(b)
    stripe = M.box(0.42, 0.012, 0.022, GOLD, "gb_gold")
    stripe.reparentTo(b)
    stripe.setPos(0.0, 0.206, 0.245)
    S.glossy(stripe, *METAL)

    # Recessed dark interior floor so props sit convincingly inside
    inner = M.box(0.48, 0.33, 0.24, (0.04, 0.04, 0.06, 1.0), "gb_inner")
    inner.reparentTo(b)
    inner.setPos(0.0, 0.0, 0.14)

    # Folded white & lavender towels stacked neatly inside & peeking above rim
    t1 = M.loft(
        [(0.24, 0.135, 0.125), (0.28, 0.142, 0.132), (0.315, 0.132, 0.122)],
        segs=16,
        color=WHITE_CRISP,
        name="gb_towel1",
        power=4.0,
    )
    t1.reparentTo(b)
    t1.setPos(-0.08, 0.02, 0.0)
    t2 = M.loft(
        [(0.31, 0.128, 0.118), (0.355, 0.134, 0.124), (0.382, 0.122, 0.112)],
        segs=16,
        color=LAVENDER if idx == 0 else (0.86, 0.84, 0.96, 1.0),
        name="gb_towel2",
        power=4.0,
    )
    t2.reparentTo(b)
    t2.setPos(-0.075, 0.015, 0.0)
    t2.setH(7.0)

    # Two sport water bottles standing upright on the right side
    bottle_specs = [
        ((0.155, 0.085, 0.20), (0.22, 0.68, 0.88, 1.0), OBSIDIAN),
        ((0.185, -0.055, 0.20), (0.88, 0.90, 0.94, 1.0), VIOLET_MID),
    ]
    for bpos, bcol, capcol in bottle_specs:
        bot = M.loft(
            [
                (0.0, 0.034, 0.034),
                (0.145, 0.036, 0.036),
                (0.185, 0.034, 0.034),
                (0.215, 0.022, 0.022),
                (0.235, 0.022, 0.022),
            ],
            segs=12,
            color=bcol,
            name="gb_bottle",
        )
        bot.reparentTo(b)
        bot.setPos(bpos)
        S.glossy(bot, *SATIN)
        cap = M.cylinder(0.023, 0.032, 10, capcol, "gb_bcap")
        cap.reparentTo(b)
        cap.setPos(bpos[0], bpos[1], bpos[2] + 0.232)
        sp = M.cylinder(0.008, 0.018, 8, WHITE_CRISP, "gb_spout")
        sp.reparentTo(b)
        sp.setPos(bpos[0], bpos[1], bpos[2] + 0.262)

    # Towel draped over the court-side rim, six-pack of water beside the box
    drape = _sweep(b, [((-0.10, 0.10, 0.375), (0.085, 0.012)), ((-0.10, 0.190, 0.372), (0.088, 0.011)),
                       ((-0.10, 0.232, 0.340), (0.088, 0.011)), ((-0.10, 0.236, 0.240), (0.090, 0.010)),
                       ((-0.10, 0.232, 0.130), (0.092, 0.011))], (0.95, 0.94, 0.98, 1.0), 10, "gb_drape", flat=(1, 0, 0))
    for z in (0.150, 0.172):
        band = M.box(0.184, 0.026, 0.009, VIOLET_MID, "gb_dband")
        band.reparentTo(b)
        band.setPos(-0.10, 0.233, z)
    drape.setX(0.0)
    for k in range(6):
        bx, by = 0.37 + 0.075 * (k % 2), -0.085 + 0.075 * (k // 2)
        water = M.loft([(0.0, 0.031, 0.031), (0.012, 0.034, 0.034), (0.135, 0.034, 0.034), (0.170, 0.026, 0.026), (0.190, 0.013, 0.013),
                        (0.200, 0.013, 0.013)], segs=10, color=(0.70, 0.84, 0.94, 1.0), name="gb_water")
        water.reparentTo(b)
        water.setPos(bx, by, 0.0)
        S.glossy(water, *SATIN)
        for z, r, h, col in ((0.060, 0.0348, 0.050, LAVENDER if idx else (0.86, 0.30, 0.34, 1.0)), (0.198, 0.015, 0.016, WHITE_CRISP)):
            part = M.cylinder(r, h, 10, col, "gb_wlabel")
            part.reparentTo(b)
            part.setPos(bx, by, z)

    # Spare racket bag sleeve & racket handle peeking diagonally out of the back-left corner
    bag = b.attachNewNode("gb_racketbag")
    bag.setPos(-0.18, -0.09, 0.24)
    bag.setHpr(24.0, -24.0, 14.0)
    sleeve = M.loft(
        [(0.0, 0.095, 0.042), (0.14, 0.088, 0.038), (0.24, 0.052, 0.030)],
        segs=12,
        color=NAVY_BLAZER,
        name="gb_sleeve",
        power=2.6,
    )
    sleeve.reparentTo(bag)
    # Spare racket shaft + cream overgrip handle + gold butt cap protruding cleanly
    shaft = M.cylinder(0.005, 0.14, 8, NAVY_BLAZER, "gb_rshaft")
    shaft.reparentTo(bag)
    shaft.setZ(0.22)
    grip = M.cylinder(0.015, 0.165, 10, (0.94, 0.92, 0.87, 1.0), "gb_rgrip")
    grip.reparentTo(bag)
    grip.setZ(0.35)
    bcap = M.cylinder(0.0165, 0.018, 10, GOLD, "gb_rbcap")
    bcap.reparentTo(bag)
    bcap.setZ(0.515)
    S.glossy(bcap, *METAL)


def _build_shuttle_dispenser(parent):
    """Standing Shuttlecock Tube Dispenser beside the service judge at (-4.55, -0.75)."""
    sd = parent.attachNewNode("shuttle_dispenser")
    sd.setPos(-4.55, -0.75, 0.0)

    # Weighted obsidian round pedestal base with gold ring
    base = M.cylinder(0.155, 0.034, 18, OBSIDIAN, "sd_base")
    base.reparentTo(sd)
    S.glossy(base, *SATIN)
    gring = M.cylinder(0.158, 0.009, 18, GOLD, "sd_gring")
    gring.reparentTo(sd)
    gring.setZ(0.026)
    S.glossy(gring, *METAL)

    # Brushed-silver stand pole
    pole = M.cylinder(0.015, 0.88, 12, SILVER, "sd_pole")
    pole.reparentTo(sd)
    pole.setZ(0.03)
    S.glossy(pole, *METAL)

    # Angled twin-ring tube holder & crisp white shuttlecock tube
    cradle = sd.attachNewNode("sd_cradle")
    cradle.setPos(0.035, 0.0, 0.72)
    cradle.setR(-12.0)  # tilted slightly toward service judge/court
    for zc in (-0.04, 0.16):
        ring = M.cylinder(0.044, 0.022, 14, VIOLET_DEEP, "sd_ring")
        ring.reparentTo(cradle)
        ring.setZ(zc)
        arm = M.box(0.045, 0.018, 0.018, GUNMETAL, "sd_arm")
        arm.reparentTo(cradle)
        arm.setPos(-0.04, 0.0, zc + 0.011)

    # Crisp white shuttlecock tube (h = 0.40m, r = 0.034m) with violet/gold championship bands
    tube = M.cylinder(0.034, 0.40, 16, WHITE_CRISP, "sd_tube")
    tube.reparentTo(cradle)
    tube.setZ(-0.08)
    S.glossy(tube, *SATIN)
    for zb, bh, col in ((-0.08, 0.025, OBSIDIAN), (0.04, 0.065, VIOLET_DEEP), (0.105, 0.012, GOLD), (0.29, 0.022, LAVENDER)):
        band = M.cylinder(0.0352, bh, 16, col, "sd_tband")
        band.reparentTo(cradle)
        band.setZ(zb)

    # Top feathered shuttlecock peeking out of the open tube
    skirt = M.loft([(0.315, 0.016, 0.016), (0.370, 0.031, 0.031)], 14, WHITE_CRISP, "sd_shskirt", close=False)
    skirt.reparentTo(cradle)
    skirt.setTwoSided(True)
    cork = M.ellipsoid(0.014, 0.014, 0.014, 10, 6, WHITE_CRISP, "sd_shcork")
    cork.reparentTo(cradle)
    cork.setZ(0.318)


_CROSSED = dict(neck=(-0.045, 1.095), hands=((-0.060, 0.150, 0.830), (0.055, 0.130, 0.785)), aims=((-1.0, 0.05, 0.10), (1.0, 0.10, 0.05)),
                palms=((0, 1, 0.2), (0, 1, 0.2)), elbows=((1.0, 0.1, -0.8), (-1.0, 0.1, -0.8)))
_LEANING = dict(neck=(0.130, 1.050), hands=((0.045, 0.330, 0.720), (-0.045, 0.325, 0.715)), aims=((-0.5, 1.0, -0.3), (0.5, 1.0, -0.3)),
                elbows=((1.0, 0.0, -0.8), (-1.0, 0.0, -0.8)))
_COACHES = {
    0: dict(pose=_LEANING, skin=SKINS[1], hair=HAIRS[0], top="red", sleeve=TRACK_RED, face=1, cut="crop", head=(0.0, 4.0)),
    1: dict(pose=_CROSSED, skin=SKINS[3], hair=HAIRS[1], top="red", sleeve=TRACK_RED, face=4, cut="bob", slim=0.92, head=(6.0, 0.0)),
    2: dict(pose=_CROSSED, skin=SKINS[5], hair=HAIRS[5], top="blue", sleeve=TRACK_BLUE, face=2, cut="part", head=(-4.0, 0.0)),
    3: dict(pose=_LEANING, skin=SKINS[4], hair=HAIRS[4], top="blue", sleeve=TRACK_BLUE, face=0, cut="short", head=(0.0, 4.0)),
}


def _build_coach_chair(parent, pos, target_xy, idx):
    """Sleek dark-obsidian & deep-violet tournament coach chair with its coach, tucked behind a baseline corner."""
    c = parent.attachNewNode(f"coach_chair_{idx}")
    c.setPos(pos)
    c.setH(_heading_toward((pos[0], pos[1]), target_xy))

    metal_gloss = METAL
    for sx in (-1, 1):
        _cyl_between(c, (sx * 0.24, -0.24, 0.016), (sx * 0.24, 0.21, 0.016), 0.014, SILVER, 8, "cc_base", metal_gloss)
        _cyl_between(c, (sx * 0.24, 0.20, 0.016), (sx * 0.24, 0.18, 0.44), 0.014, SILVER, 8, "cc_fl", metal_gloss)
        _cyl_between(c, (sx * 0.24, -0.23, 0.016), (sx * 0.24, -0.20, 0.44), 0.014, SILVER, 8, "cc_rl", metal_gloss)
        _cyl_between(c, (sx * 0.25, 0.14, 0.44), (sx * 0.26, 0.14, 0.64), 0.011, GUNMETAL, 6, "cc_af")
        _cyl_between(c, (sx * 0.25, -0.17, 0.44), (sx * 0.26, -0.17, 0.64), 0.011, GUNMETAL, 6, "cc_ar")
        apad = M.box(0.048, 0.34, 0.026, OBSIDIAN, "cc_apad")
        apad.reparentTo(c)
        apad.setPos(sx * 0.26, -0.015, 0.65)

    seat = M.loft(
        [(0.435, 0.235, 0.205), (0.465, 0.245, 0.215), (0.480, 0.225, 0.195)],
        segs=14,
        color=OBSIDIAN,
        name="cc_seat",
        power=3.0,
    )
    seat.reparentTo(c)
    seat.setY(-0.015)

    back = M.loft(
        [
            (0.49, 0.235, 0.032, 0.0, -0.205),
            (0.70, 0.240, 0.036, 0.0, -0.225),
            (0.90, 0.215, 0.032, 0.0, -0.235),
        ],
        segs=14,
        color=VIOLET_DEEP,
        name="cc_back",
        power=3.0,
    )
    back.reparentTo(c)
    trim = M.box(0.36, 0.012, 0.020, GOLD, "cc_trim")
    trim.reparentTo(c)
    trim.setPos(0.0, -0.265, 0.82)
    S.glossy(trim, *METAL)

    # Coaches in team track tops: red camp behind the player's court, blue behind the opponent's
    if idx in _COACHES:
        kw = dict(_COACHES[idx])
        pose = kw.pop("pose")
        _add_person(c, hip=(-0.080, 0.575), feet=((0.150, 0.330, 0.0), (-0.140, 0.270, 0.0)), knees=(0.30, 1.0, 0.7), **pose, **kw)

    # Subtle folded white towel draped over the top-right backrest on alternating chairs
    if idx % 2 == 0:
        towel = M.box(0.16, 0.082, 0.18, WHITE_CRISP, "cc_towel")
        towel.reparentTo(c)
        towel.setPos(0.09, -0.235, 0.83)


def _build_gear_and_coaches(root):
    """Build Player Equipment Baskets, Shuttle Dispenser, and Coach Chairs."""
    grp = root.attachNewNode("gear_and_coaches")

    # Two Player Equipment Baskets beside the service judge side
    _build_gear_basket(grp, (-5.45, 2.40, 0.0), 0)
    _build_gear_basket(grp, (-5.45, -2.40, 0.0), 1)

    # Standing Shuttlecock Tube Dispenser beside service judge
    _build_shuttle_dispenser(grp)

    # Twin Coach Chairs tucked behind the baseline corners (North chairs cleanly offset
    # behind the TV camera & photographer so zero geometry overlaps)
    coach_positions = [
        ((-5.15, -7.85, 0.0), (0.0, -2.0)),
        ((5.15, -7.85, 0.0), (0.0, -2.0)),
        ((-4.75, 8.55, 0.0), (0.0, 2.0)),
        ((4.75, 8.55, 0.0), (0.0, 2.0)),
    ]
    for i, (pos, tgt) in enumerate(coach_positions):
        _build_coach_chair(grp, pos, tgt, i)


# ------------------------------------------------------------------ 5. TV Broadcast Cameras & Photographer
def _build_tripod_broadcast_camera(static_root, anim_root, tally_lights):
    """Pro Broadcast TV Camera on heavy studio tripod + standing cameraman at (+5.55, +7.45)."""
    pos = (5.55, 7.45, 0.0)
    cam_root = static_root.attachNewNode("broadcast_tv_camera")
    cam_root.setPos(pos)
    cam_root.setH(_heading_toward((pos[0], pos[1]), (0.0, 0.0)))

    static = cam_root.attachNewNode("tv_cam_static")
    metal_gloss = METAL
    dark_gloss = SATIN

    # Heavy black studio tripod: 3 splayed twin-tube legs + floor spreader
    head_z = 1.36
    spreader_z = 0.24
    for k in range(3):
        ang = math.radians(k * 120.0 + 30.0)
        fx = 0.40 * math.cos(ang)
        fy = 0.40 * math.sin(ang)
        tx = 0.08 * math.cos(ang)
        ty = 0.08 * math.sin(ang)
        # Twin upper tubes per leg for heavy studio broadcast tripod look
        px, py = -math.sin(ang) * 0.022, math.cos(ang) * 0.022
        _cyl_between(static, (fx, fy, 0.015), (tx + px, ty + py, head_z), 0.013, OBSIDIAN, 8, "tp_leg1", dark_gloss)
        _cyl_between(static, (fx, fy, 0.015), (tx - px, ty - py, head_z), 0.013, OBSIDIAN, 8, "tp_leg2", dark_gloss)
        # Silver leg lock clamp & rubber foot
        clamp = M.ellipsoid(0.028, 0.028, 0.022, 8, 5, SILVER, "tp_clamp")
        clamp.reparentTo(static)
        clamp.setPos(0.55 * fx + 0.45 * tx, 0.55 * fy + 0.45 * ty, 0.64)
        foot = M.cylinder(0.028, 0.022, 8, OBSIDIAN, "tp_foot")
        foot.reparentTo(static)
        foot.setPos(fx, fy, 0.0)
        # Spreader strut
        sx = 0.31 * math.cos(ang)
        sy = 0.31 * math.sin(ang)
        _cyl_between(static, (0.0, 0.0, spreader_z), (sx, sy, spreader_z), 0.011, GUNMETAL, 6, "tp_spr")

    hub = M.cylinder(0.048, 0.04, 10, GUNMETAL, "tp_hub")
    hub.reparentTo(static)
    hub.setZ(spreader_z - 0.02)

    # Fluid pan/tilt studio head
    fhead = M.cylinder(0.092, 0.11, 14, GUNMETAL, "tp_fhead")
    fhead.reparentTo(static)
    fhead.setZ(head_z - 0.03)
    S.glossy(fhead, *SATIN)

    # Camera rig tilted slightly down (-5 deg) toward center court
    rig = static.attachNewNode("tv_cam_rig")
    rig.setPos(0.0, 0.0, head_z + 0.14)
    rig.setP(-5.0)

    # Camera body + rear battery pack + top carry handle
    cbody = M.box(0.21, 0.42, 0.22, OBSIDIAN, "cam_body")
    cbody.reparentTo(rig)
    S.glossy(cbody, *SATIN)
    for sx in (-1, 1):
        sidep = M.box(0.012, 0.28, 0.14, GUNMETAL, "cam_side")
        sidep.reparentTo(rig)
        sidep.setPos(sx * 0.106, -0.02, 0.0)
        accent = M.box(0.014, 0.22, 0.018, LAVENDER, "cam_acc")
        accent.reparentTo(rig)
        accent.setPos(sx * 0.108, -0.02, 0.075)
    batt = M.box(0.15, 0.09, 0.16, SLATE_DARK, "cam_batt")
    batt.reparentTo(rig)
    batt.setPos(0.0, -0.255, -0.01)
    # Top carry handle
    _cyl_between(rig, (0.0, -0.14, 0.11), (0.0, -0.14, 0.185), 0.014, GUNMETAL, 8, "cam_h1")
    _cyl_between(rig, (0.0, 0.14, 0.11), (0.0, 0.14, 0.185), 0.014, GUNMETAL, 8, "cam_h2")
    _cyl_between(rig, (0.0, -0.15, 0.185), (0.0, 0.16, 0.185), 0.016, OBSIDIAN, 8, "cam_htop")

    # Stepped telephoto broadcast lens + rectangular matte-box sun hood
    lens_b1 = M.cylinder(0.068, 0.16, 16, OBSIDIAN, "cam_l1")
    lens_b1.reparentTo(rig)
    lens_b1.setPos(0.0, 0.20, 0.0)
    lens_b1.setP(-90.0)
    S.glossy(lens_b1, *SATIN)
    lens_ring = M.cylinder(0.072, 0.032, 16, SILVER, "cam_lring")
    lens_ring.reparentTo(rig)
    lens_ring.setPos(0.0, 0.28, 0.0)
    lens_ring.setP(-90.0)
    S.glossy(lens_ring, *METAL)
    lens_b2 = M.cylinder(0.078, 0.12, 16, SLATE_DARK, "cam_l2")
    lens_b2.reparentTo(rig)
    lens_b2.setPos(0.0, 0.35, 0.0)
    lens_b2.setP(-90.0)
    # Matte box (flared rectangular hood)
    mbox = M.loft(
        [(0.45, 0.085, 0.080), (0.56, 0.118, 0.095)],
        segs=16,
        color=OBSIDIAN,
        name="cam_mbox",
        power=8.0,
    )
    mbox.reparentTo(rig)
    mbox.setP(-90.0)
    # Glossy dark optical glass front element
    glass = M.cylinder(0.072, 0.012, 16, (0.06, 0.12, 0.22, 1.0), "cam_glass")
    glass.reparentTo(rig)
    glass.setPos(0.0, 0.545, 0.0)
    glass.setP(-90.0)
    S.glossy(glass, *METAL)
    # Top French flag visor
    flag = M.box(0.22, 0.09, 0.008, OBSIDIAN, "cam_flag")
    flag.reparentTo(rig)
    flag.setPos(0.0, 0.59, 0.105)
    flag.setP(-16.0)

    # Viewfinder monitor on top-rear (with subtle glowing preview screen)
    vf = rig.attachNewNode("cam_vf")
    vf.setPos(0.0, -0.22, 0.21)
    vf.setP(-14.0)
    vf_box = M.box(0.18, 0.065, 0.125, OBSIDIAN, "vf_box")
    vf_box.reparentTo(vf)
    vf_scr = M.quad(0.155, 0.098, (0.32, 0.68, 0.58, 1.0), "vf_scr")
    vf_scr.reparentTo(vf)
    vf_scr.setP(90.0)
    vf_scr.setY(-0.035)
    S.unlit(vf_scr)

    # Dual tripod pan-bar handles extending back toward cameraman
    for sx in (-1, 1):
        _cyl_between(rig, (sx * 0.09, -0.06, -0.10), (sx * 0.21, -0.40, -0.16), 0.010, SILVER, 6, "cam_pan", metal_gloss)
        grip = M.cylinder(0.016, 0.11, 8, OBSIDIAN, "cam_pgrip")
        grip.reparentTo(rig)
        grip.setPos(sx * 0.21, -0.40, -0.16)
        grip.setQuat(_quat_from_z(Vec3(sx * 0.08, -0.22, -0.04)))

    # ---------------- Standing camera operator, hands on the pan bars ----------------
    cm = static.attachNewNode("cameraman")
    cm.setPos(0.0, -0.62, 0.0)
    _add_person(cm, hip=(-0.020, 0.940), neck=(0.050, 1.482), hands=((0.215, 0.160, 1.335), (-0.215, 0.160, 1.335)),
                feet=((0.150, 0.080, 0.0), (-0.150, -0.050, 0.0)), skin=SKINS[2], hair=HAIRS[0], top="vest", sleeve=SLATE_DARK,
                short=True, face=0, head=(0.0, -3.0), headset=True, cap_color=OBSIDIAN, cap_backward=True, thigh=0.43,
                aims=((0.0, 1.0, 0.2), (0.0, 1.0, 0.2)), knees=(0.3, 1.0, 0.0))

    # Dedicated animated ON-AIR Red Tally Light (NOT flattened!)
    tally = M.ellipsoid(0.024, 0.028, 0.020, 10, 6, TALLY_RED, "tally_tripod")
    tally.reparentTo(cam_root)
    tally.setPos(0.0, 0.145, head_z + 0.355)
    tally.wrtReparentTo(anim_root)
    S.unlit(tally)
    tally_lights.append(tally)


def _build_robotic_baseline_camera(static_root, anim_root, tally_lights):
    """Low-Angle Baseline Robotic TV Camera right in front of North center A-board (0.0, +8.85, 0.0)."""
    rob = static_root.attachNewNode("robotic_baseline_camera")
    rob.setPos(0.0, 8.85, 0.0)
    rob.setH(180.0)  # local +Y -> world -Y (toward center court)

    static = rob.attachNewNode("rob_static")
    dark_gloss = SATIN
    metal_gloss = METAL

    # Sleek beveled dark-obsidian low pedestal base
    ped = M.loft(
        [
            (0.00, 0.20, 0.18),
            (0.03, 0.20, 0.18),
            (0.14, 0.17, 0.15),
            (0.17, 0.14, 0.13),
        ],
        segs=16,
        color=OBSIDIAN,
        name="rob_ped",
        power=4.5,
    )
    ped.reparentTo(static)
    S.glossy(ped, *dark_gloss)
    collar = M.cylinder(0.11, 0.028, 16, SILVER, "rob_collar")
    collar.reparentTo(static)
    collar.setZ(0.165)
    S.glossy(collar, *metal_gloss)
    trim = M.box(0.28, 0.012, 0.018, LAVENDER, "rob_trim")
    trim.reparentTo(static)
    trim.setPos(0.0, 0.168, 0.075)

    # Motorized U-shaped pan/tilt yoke
    yoke_base = M.box(0.25, 0.11, 0.036, GUNMETAL, "rob_yb")
    yoke_base.reparentTo(static)
    yoke_base.setPos(0.0, 0.0, 0.21)
    for sx in (-1, 1):
        arm = M.box(0.036, 0.095, 0.21, GUNMETAL, "rob_ya")
        arm.reparentTo(static)
        arm.setPos(sx * 0.115, 0.0, 0.32)
        S.glossy(arm, *SATIN)
        pivot = M.cylinder(0.026, 0.016, 12, SILVER, "rob_piv")
        pivot.reparentTo(static)
        pivot.setPos(sx * 0.132, 0.0, 0.38)
        pivot.setR(-90.0 if sx > 0 else 90.0)

    # Compact cinema-grade robotic camera head aimed slightly upward (+6 deg) toward net
    head = static.attachNewNode("rob_head")
    head.setPos(0.0, 0.01, 0.38)
    head.setP(6.0)
    hbody = M.box(0.165, 0.26, 0.145, OBSIDIAN, "rob_body")
    hbody.reparentTo(head)
    S.glossy(hbody, *SATIN)
    lens1 = M.cylinder(0.056, 0.11, 16, SLATE_DARK, "rob_l1")
    lens1.reparentTo(head)
    lens1.setPos(0.0, 0.125, 0.0)
    lens1.setP(-90.0)
    lring = M.cylinder(0.059, 0.018, 16, GOLD, "rob_lring")
    lring.reparentTo(head)
    lring.setPos(0.0, 0.185, 0.0)
    lring.setP(-90.0)
    S.glossy(lring, *METAL)
    hood = M.loft([(0.22, 0.060, 0.056), (0.28, 0.076, 0.066)], 14, OBSIDIAN, "rob_hood", power=6.0)
    hood.reparentTo(head)
    hood.setP(-90.0)
    glass = M.cylinder(0.052, 0.010, 14, (0.06, 0.14, 0.24, 1.0), "rob_glass")
    glass.reparentTo(head)
    glass.setPos(0.0, 0.268, 0.0)
    glass.setP(-90.0)
    S.glossy(glass, *METAL)

    # Dedicated animated ON-AIR Red Tally Light (NOT flattened!)
    tally = M.ellipsoid(0.020, 0.024, 0.017, 10, 6, TALLY_RED, "tally_robotic")
    tally.reparentTo(rob)
    tally.setPos(0.0, 0.075, 0.478)
    tally.wrtReparentTo(anim_root)
    S.unlit(tally)
    tally_lights.append(tally)


def _build_courtside_photographer(root, pos=(-5.55, 7.55, 0.0), idx=0):
    """Sports photographer on a low stool behind a corner, with a white telephoto lens on a monopod."""
    ph = root.attachNewNode("courtside_photographer")
    ph.setPos(pos)
    ph.setH(_heading_toward((pos[0], pos[1]), (0.0, 0.0)))

    # Compact low folding photo stool (z = 0.27) + black camera gear bag beside photographer
    for sx in (-1, 1):
        _cyl_between(ph, (sx * 0.15, -0.14, 0.01), (sx * 0.15, 0.12, 0.27), 0.009, SLATE_DARK, 6, "ph_st1")
        _cyl_between(ph, (sx * 0.15, 0.12, 0.01), (sx * 0.15, -0.14, 0.27), 0.009, SLATE_DARK, 6, "ph_st2")
    st_top = M.box(0.32, 0.26, 0.028, OBSIDIAN, "ph_sttop")
    st_top.reparentTo(ph)
    st_top.setPos(0.0, -0.01, 0.275)

    # Compact black padded DSLR gear bag on floor to photographer's left
    bag = M.box(0.24, 0.34, 0.22, OBSIDIAN, "ph_bag")
    bag.reparentTo(ph)
    bag.setPos(-0.34, -0.06, 0.11)
    bag.setH(16.0)
    bzip = M.box(0.244, 0.344, 0.014, GUNMETAL, "ph_bzip")
    bzip.reparentTo(ph)
    bzip.setPos(-0.34, -0.06, 0.19)
    bzip.setH(16.0)

    # Low-seated photographer: eye at the finder, left hand under the lens barrel
    _add_person(ph, hip=(-0.050, 0.385), neck=(0.085, 0.902), hands=((0.095, 0.265, 0.965), (-0.030, 0.430, 0.925)),
                feet=((0.200, 0.300, 0.0), (-0.200, 0.260, 0.0)), skin=SKINS[3 - idx], hair=HAIRS[3 - idx], top="vest",
                sleeve=GUNMETAL, pants=CHINOS, short=True, face=0, head=(0.0, -2.0), cap_color=(VIOLET_DEEP, SLATE_DARK)[idx],
                cap_backward=True, aims=((-0.2, 0.8, 0.7), (0.2, 1.0, 0.3)), palms=((0.8, 0, 0.3), (0, 0, -1)), knees=(0.35, 1.0, 1.2))

    # Pro DSLR Body + Iconic White Telephoto Lens + Slim Black Monopod
    cam = ph.attachNewNode("ph_dslr")
    cam.setPos(0.01, 0.31, 1.040)
    cam.setP(4.0)  # aimed slightly up toward net height (1.5m)

    dbody = M.box(0.155, 0.095, 0.125, OBSIDIAN, "ph_dbody")
    dbody.reparentTo(cam)
    S.glossy(dbody, *SATIN)
    prism = M.box(0.068, 0.078, 0.042, OBSIDIAN, "ph_prism")
    prism.reparentTo(cam)
    prism.setPos(0.0, -0.005, 0.075)

    # Iconic white sports telephoto barrel (e.g. 400mm f/2.8 style)
    white_lens = (0.94, 0.94, 0.96, 1.0)
    barrel = M.loft(
        [
            (0.04, 0.042, 0.042),
            (0.14, 0.046, 0.046),
            (0.24, 0.060, 0.060),
            (0.42, 0.066, 0.066),
        ],
        segs=16,
        color=white_lens,
        name="ph_wtele",
    )
    barrel.reparentTo(cam)
    barrel.setP(-90.0)
    S.glossy(barrel, *SATIN)

    # Dark rubber focus/zoom control rings & signature red pro ring
    for ly, lr, lh, col in (
        (0.15, 0.052, 0.036, OBSIDIAN),
        (0.29, 0.068, 0.044, OBSIDIAN),
        (0.39, 0.0675, 0.009, (0.88, 0.12, 0.14, 1.0)),
    ):
        ring = M.cylinder(lr, lh, 16, col, "ph_lring")
        ring.reparentTo(cam)
        ring.setPos(0.0, ly, 0.0)
        ring.setP(-90.0)

    # White + black lined telephoto lens hood & glossy dark front element
    hood = M.cylinder(0.069, 0.11, 16, white_lens, "ph_lhood")
    hood.reparentTo(cam)
    hood.setPos(0.0, 0.415, 0.0)
    hood.setP(-90.0)
    S.glossy(hood, *SATIN)
    hfront = M.cylinder(0.070, 0.015, 16, OBSIDIAN, "ph_hfront")
    hfront.reparentTo(cam)
    hfront.setPos(0.0, 0.515, 0.0)
    hfront.setP(-90.0)
    glass = M.cylinder(0.060, 0.010, 14, (0.06, 0.13, 0.22, 1.0), "ph_glass")
    glass.reparentTo(cam)
    glass.setPos(0.0, 0.518, 0.0)
    glass.setP(-90.0)
    S.glossy(glass, *METAL)

    # Slim black monopod supporting the telephoto lens collar down to the floor
    _cyl_between(ph, (0.01, 0.54, 0.0), (0.01, 0.54, 1.00), 0.014, OBSIDIAN, 8, "ph_mono")
    mfoot = M.cylinder(0.026, 0.018, 8, GUNMETAL, "ph_mfoot")
    mfoot.reparentTo(ph)
    mfoot.setPos(0.01, 0.54, 0.0)


# ------------------------------------------------------------------ Public API
def build_officials(root, font=None):
    """Build all courtside officials, gear zones, and TV broadcast rigs under `root`.

    Returns state dict: {"umpire_head": NodePath, "tally_lights": [NodePath, ...], "time": 0.0}.
    """
    container = boot.cached("officials", font and font.getName(), lambda: _model_officials(font))
    container.reparentTo(root)
    return {
        "umpire_head": container.find("**/umpire_head"),
        "tally_lights": list(container.findAllMatches("**/=tally")),
        "time": 0.0,
    }


def _model_officials(font):
    container = NodePath("courtside_officials")
    static_root = container.attachNewNode("officials_static")
    S.glossy(static_root, *MATTE)
    tally_lights = []

    _build_umpire_station(static_root, container, font=font)
    _build_service_judge(static_root, container)
    _build_line_judges(static_root)
    _build_gear_and_coaches(static_root)
    _build_tripod_broadcast_camera(static_root, container, tally_lights)
    _build_robotic_baseline_camera(static_root, container, tally_lights)
    _build_courtside_photographer(static_root)
    _build_courtside_photographer(static_root, (6.05, 5.30, 0.0), 1)

    static_root.flattenStrong()
    for light in tally_lights:
        light.setTag("tally", "1")
    return container


def update_officials(state, dt):
    """Subtle rally-tracking umpire head pan and broadcast ON-AIR tally light pulse."""
    if not state:
        return
    t = state.get("time", 0.0) + dt
    state["time"] = t

    head = state.get("umpire_head")
    if head is not None and not head.isEmpty():
        yaw = math.sin(t * 1.15) * 18.0 + math.sin(t * 2.55) * 4.5
        pitch = -4.0 + math.sin(t * 0.85 + 0.6) * 2.8
        head.setHpr(yaw, pitch, 0.0)

    for i, light in enumerate(state.get("tally_lights", ())):
        if light is not None and not light.isEmpty():
            pulse = 0.80 + 0.20 * math.sin(t * 3.6 + i * 1.4)
            light.setColorScale(pulse, pulse, pulse, 1.0)
