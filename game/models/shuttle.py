"""Feather shuttlecock model."""
import math
from panda3d.core import NodePath, PNMImage, SamplerState, Texture, Vec3
from .primitives import MeshBuilder

FEATHERS = 16
QUILL = (0.80, 0.76, 0.66, 1.0)
THREAD = (0.62, 0.72, 0.80, 1.0)
LEATHER = (0.90, 0.89, 0.86, 1.0)
BAND = (0.66, 0.05, 0.10, 1.0)
GOLD = (0.95, 0.74, 0.30, 1.0)

_barbs = None


def _barb_texture():
    """Fine barbs running outward from the quill (u = 0.5) toward the tip."""
    global _barbs
    if _barbs is None:
        n = 64
        img = PNMImage(n, n, 3)
        for y in range(n):
            for x in range(n):
                k = 2 * math.pi * (y - 0.9 * abs(x - 31.5)) / n
                img.setXel(x, y, 0.955 + 0.028 * math.sin(k * 12) + 0.017 * math.sin(k * 3 + 1.3))
        _barbs = Texture("barbs")
        _barbs.load(img)
        _barbs.setWrapU(SamplerState.WM_clamp); _barbs.setWrapV(SamplerState.WM_repeat)
        _barbs.setMinfilter(SamplerState.FT_linear_mipmap_linear)
        _barbs.setAnisotropicDegree(4)
    return _barbs


def _spine(f):
    """(radius, y) of the quills at f = 0 (cork) .. 1 (tip): a cone that flares gently."""
    return 0.0112 + 0.0208 * (0.82 * f + 0.18 * f * f), -0.004 - 0.063 * f


def _tube(mesh, points, r, colour, sides=4, closed=False):
    """Thin tube around the shuttle's axis; r: radius per point."""
    rows = []
    n = len(points)
    for i, p in enumerate(points):
        t = points[(i + 1) % n if closed else min(i + 1, n - 1)] - points[i - 1 if closed else max(i - 1, 0)]
        t.normalize()
        out = Vec3(p.x, 0, p.z)
        out -= t * out.dot(t)
        out.normalize()
        side = t.cross(out)
        rows.append([p + (out * math.cos(a) + side * math.sin(a)) * r[i]
                     for a in (2 * math.pi * (j + 0.5) / sides for j in range(sides))])
    mesh.grid(rows, [[colour] * sides] * n, points, wrap_v=closed)


def make_shuttle(scale=2.0):
    """Shuttlecock along +Y: cork at origin, skirt toward -Y. (scaled up for readability)"""
    root = NodePath("shuttle")
    s = scale
    vanes, trim, cork = MeshBuilder("vanes"), MeshBuilder("quills"), MeshBuilder("cork")
    # vane outline: (position along the quill, half width)
    shape = ((0.40, 0.0006), (0.45, 0.0040), (0.53, 0.0063), (0.66, 0.0077), (0.80, 0.0085), (0.90, 0.0087),
             (1.00, 0.0082))
    across = (-1.0, -0.75, -0.4, 0.0, 0.4, 0.75, 1.0)
    for k in range(FEATHERS):
        a = 2 * math.pi * k / FEATHERS
        out, side = Vec3(math.cos(a), 0, math.sin(a)), Vec3(-math.sin(a), 0, math.cos(a))
        rows, cols, uvs = [], [], []
        for f, w in shape:
            row, col = [], []
            for u in across:
                # each vane is turned about its quill: one edge lies over its neighbour, the other under
                lift = 0.0013 * u - 0.0011 * u * u + 0.0008 * max(0.0, f - 0.8) * 5 * (1 - u * u)
                # rounded tip with a small notch at the quill
                back = max(0.0, f - 0.7) / 0.3 * 0.0082 * u ** 4 + (0.0016 if f == 1.0 and u == 0.0 else 0.0)
                r, y = _spine(f - back / 0.063)
                row.append((out * (r + lift) + side * (u * w) + Vec3(0, y, 0)) * s)
                c = (0.70 + 0.12 * min(1.0, (f - 0.38) / 0.3)) * (0.90 if u == -1.0 else 1.0)
                col.append((c, c, c * 0.985, 1.0))
            rows.append(row)
            cols.append(col)
            uvs.append([(0.5 + 0.48 * u * w / 0.0085, f * 2.2) for u in across])
        vanes.grid(rows, cols, [Vec3(0, r[0].y, 0) for r in rows], wrap_u=False, uv=uvs)
        pts = []
        for f in (-0.03, 0.25, 0.5, 0.75, 0.965):
            r, y = _spine(f)
            pts.append((out * r + Vec3(0, y, 0)) * s)
        _tube(trim, pts, [q * s for q in (0.00105, 0.00100, 0.00085, 0.00060, 0.00030)], QUILL)
    # two rows of binding thread, looped around every quill
    for f in (0.20, 0.34):
        ring = []
        for k in range(FEATHERS * 2):
            a = math.pi * k / FEATHERS
            r, y = _spine(f)
            r += 0.0009 if k % 2 == 0 else 0.0003
            ring.append(Vec3(r * math.cos(a), y, r * math.sin(a)) * s)
        _tube(trim, ring, [0.0006 * s] * len(ring), THREAD, closed=True)
    # leather-covered cork with a band
    prof = [(0.0135 * math.cos(b), 0.0137 * math.sin(b), LEATHER) for b in (math.pi / 2 * i / 8 for i in range(9))]
    prof += [(-0.0008, 0.01372, LEATHER), (-0.0008, 0.01385, GOLD), (-0.0015, 0.01385, GOLD),
             (-0.0015, 0.01385, BAND), (-0.0052, 0.01370, BAND), (-0.0052, 0.01365, LEATHER),
             (-0.0068, 0.0130, LEATHER), (-0.0074, 0.0118, LEATHER), (-0.0068, 0.0, LEATHER)]
    ring = [(math.cos(math.pi * j / 12), math.sin(math.pi * j / 12)) for j in range(24)]
    cork.lathe([(z * s, max(r, 0.0) * s, c) for z, r, c in prof], ring)
    c = cork.build()
    c.setP(-90)                                  # turned along z, flies along +Y
    c.reparentTo(root)
    c.setShaderInput("u_gloss", 26.0); c.setShaderInput("u_spec", 0.32)
    for mesh in (vanes, trim):
        np_ = mesh.build()
        np_.reparentTo(root)
        np_.setTwoSided(True)
        np_.setShaderInput("u_gloss", 14.0); np_.setShaderInput("u_spec", 0.06)
    # white feather lets light through and must stay readable: the shaded side never goes grey
    root.setShaderInput("u_sky", (0.80, 0.84, 0.92)); root.setShaderInput("u_ground", (0.70, 0.69, 0.71))
    root.find("vanes").setTexture(_barb_texture())
    c.flattenLight()
    return root
