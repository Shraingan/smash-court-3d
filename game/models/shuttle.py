"""Feather shuttlecock model."""
import math
from panda3d.core import NodePath, Vec3
from .primitives import ellipsoid, loft, tube_path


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
