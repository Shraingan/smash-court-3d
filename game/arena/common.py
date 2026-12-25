"""Helpers shared by the arena modules: textures, the one-Geom mesh batch, blending presets, the event emblem."""
import array
import math
import struct

from panda3d.core import (ColorBlendAttrib, Geom, GeomEnums, GeomNode, GeomTriangles, GeomVertexData, GeomVertexFormat,
                          LMatrix4f, LPoint3f, NodePath, SamplerState, Texture, TransformState, TransparencyAttrib,
                          Vec3)

from ..boot import tick
from ..view import shaders as S

_PACK = struct.Struct("<6f4B2f").pack
_UV4 = ((0, 0), (1, 0), (1, 1), (0, 1))
# corner signs per face: normal axis, sign, four corners (counter-clockwise from outside)
_FACES = {
    "x": (0, 1, ((1, -1, -1), (1, 1, -1), (1, 1, 1), (1, -1, 1))),
    "-x": (0, -1, ((-1, 1, -1), (-1, -1, -1), (-1, -1, 1), (-1, 1, 1))),
    "y": (1, 1, ((1, 1, -1), (-1, 1, -1), (-1, 1, 1), (1, 1, 1))),
    "-y": (1, -1, ((-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1))),
    "z": (2, 1, ((-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1))),
    "-z": (2, -1, ((-1, 1, -1), (1, 1, -1), (1, -1, -1), (-1, -1, -1))),
}
ALL_FACES = tuple(_FACES)
NO_BOTTOM = ("x", "-x", "y", "-y", "z")


def tex_from(img, name, repeat=False, aniso=8):
    """Mip-mapped, anisotropic texture from a PNMImage."""
    tick()
    tex = Texture(name)
    tex.load(img)
    tex.setMinfilter(SamplerState.FT_linear_mipmap_linear)
    tex.setMagfilter(SamplerState.FT_linear)
    tex.setAnisotropicDegree(aniso)
    wrap = SamplerState.WM_repeat if repeat else SamplerState.WM_clamp
    tex.setWrapU(wrap)
    tex.setWrapV(wrap)
    return tex


def shade(col, k, a=None):
    """Colour times k, clamped, optionally with another alpha."""
    return (min(1.0, col[0] * k), min(1.0, col[1] * k), min(1.0, col[2] * k),
            a if a is not None else (col[3] if len(col) > 3 else 1.0))


def unlit_fixed(np, blend=False):
    """Fixed-function unlit (keeps texture offsets and glyph textures working); blend=True for alpha."""
    np.setShaderOff(1)
    np.setLightOff(1)
    if blend:
        np.setTransparency(TransparencyAttrib.MAlpha)
    return np


def additive(np, sort=16):
    """Additive light: glows, shafts, reflections."""
    np.setTransparency(TransparencyAttrib.MAlpha)
    np.setAttrib(ColorBlendAttrib.make(ColorBlendAttrib.MAdd, ColorBlendAttrib.OIncomingAlpha, ColorBlendAttrib.OOne))
    np.setDepthWrite(False)
    np.setTwoSided(True)
    np.setBin("transparent", sort)
    S.unlit(np)
    return np


class Batch:
    """Collects boxes and polygons that share one material into a single Geom.

    at() sets the local frame (position + HPR, on top of the frame given as base) for everything added after it."""

    def __init__(self):
        self._v, self._i, self._n = [], array.array("I"), 0
        self.at()

    def at(self, x=0.0, y=0.0, z=0.0, h=0.0, p=0.0, r=0.0, base=None):
        tick()
        m = LMatrix4f(TransformState.makePosHpr(LPoint3f(x, y, z), Vec3(h, p, r)).getMat())
        if base is not None:
            m = m * base
        self.frame = m
        self._o = tuple(m.getRow3(3))
        self._ax = [tuple(m.getRow3(i)) for i in range(3)]
        return self

    def _world(self, p):
        o, (a, b, c), (x, y, z) = self._o, self._ax, p
        return (o[0] + a[0] * x + b[0] * y + c[0] * z,
                o[1] + a[1] * x + b[1] * y + c[1] * z,
                o[2] + a[2] * x + b[2] * y + c[2] * z)

    def poly(self, pts, col, uvs=_UV4, normal=None):
        """Convex polygon, counter-clockwise seen from its front. col: one colour or one per point."""
        w = [self._world(p) for p in pts]
        if normal is None:
            n = Vec3(*(w[1][i] - w[0][i] for i in range(3))).cross(Vec3(*(w[2][i] - w[0][i] for i in range(3))))
            n.normalize()
        else:
            o = self._o
            n = [v - o[i] for i, v in enumerate(self._world(normal))]
        many = not isinstance(col[0], (int, float))
        for i, p in enumerate(w):
            c = col[i] if many else col
            t = uvs[i % len(uvs)]
            self._v.append(_PACK(p[0], p[1], p[2], n[0], n[1], n[2],
                                 *(max(0, min(255, int(k * 255 + 0.5))) for k in (c if len(c) > 3 else (*c, 1.0))),
                                 t[0], t[1]))
        b = self._n
        for i in range(1, len(w) - 1):
            self._i.extend((b, b + i, b + i + 1))
        self._n += len(w)
        return self

    def box(self, c, s, col, faces=NO_BOTTOM):
        hx, hy, hz = s[0] / 2, s[1] / 2, s[2] / 2
        for f in faces:
            axis, sign, corners = _FACES[f]
            nrm = [0, 0, 0]
            nrm[axis] = sign
            self.poly([(c[0] + a * hx, c[1] + b * hy, c[2] + d * hz) for a, b, d in corners], col, normal=nrm)
        return self

    def panel(self, x, z, w, h, col, y=0.0, uv=(0, 0, 1, 1)):
        """Upright rectangle in the local XZ plane facing -Y; col may be (bottom, top)."""
        if not isinstance(col[0], (int, float)):
            col = (col[0], col[0], col[1], col[1])
        u0, v0, u1, v1 = uv
        return self.poly([(x - w / 2, y, z - h / 2), (x + w / 2, y, z - h / 2),
                          (x + w / 2, y, z + h / 2), (x - w / 2, y, z + h / 2)], col,
                         ((u0, v0), (u1, v0), (u1, v1), (u0, v1)), (0, -1, 0))

    def rod(self, p0, p1, r, col, segs=6):
        """Thin round bar between two local points."""
        a, b = Vec3(*p0), Vec3(*p1)
        t = b - a
        t.normalize()
        u = t.cross(Vec3(0, 0, 1) if abs(t.z) < 0.9 else Vec3(1, 0, 0))
        u.normalize()
        v = t.cross(u)
        d = [u * math.cos(2 * math.pi * k / segs) + v * math.sin(2 * math.pi * k / segs) for k in range(segs)]
        for k in range(segs):
            e, f = d[k], d[(k + 1) % segs]
            self.poly([a + f * r, b + f * r, b + e * r, a + e * r], col, normal=tuple((e + f) * 0.5))
        return self

    def emblem(self, x, z, s, col, col2=None, y=0.0):
        """Event mark: five feathers fanning out of a cork (original design), height about s, facing -Y."""
        col2 = col2 or col
        z -= s * 0.36
        for i in range(-2, 3):
            a = math.radians(i * 17.0)
            sa, ca = math.sin(a), math.cos(a)
            top = 0.92 - 0.045 * i * i

            def pt(side, r):
                return x + s * (r * sa + side * ca), y, z + s * (r * ca - side * sa)
            self.poly([pt(-0.022, 0.20), pt(0.022, 0.20), pt(0.072, top - 0.16), pt(0.030, top), pt(-0.072, top - 0.10)],
                      col, normal=(0, -1, 0))
        arc = [(x + s * 0.13 * math.cos(math.pi * (1 + k / 8)), y, z + s * (0.13 + 0.15 * math.sin(math.pi * (1 + k / 8))))
               for k in range(9)]
        return self.poly(arc, col2, normal=(0, -1, 0))

    def node(self, parent, name, tex=None):
        """Build the Geom, attach it under parent and return its NodePath."""
        vdata = GeomVertexData(name, GeomVertexFormat.getV3n3c4t2(), Geom.UHStatic)
        vdata.uncleanSetNumRows(self._n)
        vdata.modifyArrayHandle(0).copyDataFrom(b"".join(self._v))
        tris = GeomTriangles(Geom.UHStatic)
        tris.setIndexType(GeomEnums.NTUint32)
        idx = tris.modifyVertices(len(self._i))
        idx.modifyHandle().copyDataFrom(self._i.tobytes())
        geom = Geom(vdata)
        geom.addPrimitive(tris)
        node = GeomNode(name)
        node.addGeom(geom)
        np = NodePath(node)
        np.reparentTo(parent)
        if tex is not None:
            np.setTexture(tex)
        return np
