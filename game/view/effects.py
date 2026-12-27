"""Visual effects: ribbons (shuttle / racket trails), hit bursts, floor markers, popups."""
import math
import time
from panda3d.core import (GeomVertexFormat, GeomVertexData, GeomVertexWriter, Geom, GeomTriangles, GeomNode,
                          NodePath, Vec3, TransparencyAttrib, ColorBlendAttrib, PNMImage, Texture, SamplerState)
from ..models import primitives as M
from . import shaders as S


def _radial_tex(kind="ring", size=128):
    img = PNMImage(size, size, 4)
    c = (size - 1) / 2
    for y in range(size):
        for x in range(size):
            r = math.hypot(x - c, y - c) / c
            if kind == "ring":
                a = max(0.0, 1 - abs(r - 0.82) / 0.12)
            elif kind == "blob":
                a = max(0.0, 1 - r) ** 1.6
            else:  # glow
                a = max(0.0, 1 - r) ** 2.5
            img.setXelA(x, y, 1, 1, 1, a)
    t = Texture(kind)
    t.load(img)
    t.setMinfilter(SamplerState.FT_linear_mipmap_linear)
    t.setWrapU(SamplerState.WM_clamp); t.setWrapV(SamplerState.WM_clamp)
    return t


class Ribbon:
    def __init__(self, parent, n=14, width=0.05, color=(1, 1, 1, 0.6), additive=True):
        self.n = n
        self.width = width
        self.color = color
        self.pts = []
        fmt = GeomVertexFormat.getV3n3c4t2()
        self.vdata = GeomVertexData("ribbon", fmt, Geom.UHDynamic)
        self.vdata.setNumRows(n * 3)             # edge, middle, edge: the light fades out sideways
        tris = GeomTriangles(Geom.UHStatic)
        for i in range(n - 1):
            for k in (3 * i, 3 * i + 1):
                tris.addVertices(k, k + 1, k + 4)
                tris.addVertices(k, k + 4, k + 3)
        g = Geom(self.vdata); g.addPrimitive(tris)
        node = GeomNode("ribbon"); node.addGeom(g)
        self.np = parent.attachNewNode(node)
        self.np.setTransparency(TransparencyAttrib.MAlpha)
        self.np.setTwoSided(True)
        self.np.setDepthWrite(False)
        self.np.setBin("fixed", 20)
        self.np.setLightOff(1)
        if additive:
            self.np.setAttrib(ColorBlendAttrib.make(ColorBlendAttrib.MAdd, ColorBlendAttrib.OIncomingAlpha, ColorBlendAttrib.OOne))
        S.unlit(self.np)
        self.np.node().setBounds(__import__("panda3d.core", fromlist=["OmniBoundingVolume"]).OmniBoundingVolume())
        self.np.node().setFinal(True)

    def clear(self):
        self.pts = []

    def push(self, p):
        self.pts.append(Vec3(p))
        if len(self.pts) > self.n:
            self.pts.pop(0)

    def update(self, cam_pos, intensity=1.0):
        vw = GeomVertexWriter(self.vdata, "vertex")
        cw = GeomVertexWriter(self.vdata, "color")
        pts = self.pts
        m = len(pts)
        r, g, b, a = self.color
        for i in range(self.n):
            if m < 2:
                p = Vec3(0, 0, -50)
                for _ in range(3):
                    vw.setData3(p); cw.setData4(0, 0, 0, 0)
                continue
            k = min(m - 1, max(0, i - (self.n - m)))
            p = pts[k]
            d = pts[min(m - 1, k + 1)] - pts[max(0, k - 1)]
            view = cam_pos - p
            side = d.cross(view)
            if side.lengthSquared() < 1e-10:
                side = Vec3(0, 0, 1)
            side.normalize()
            f = k / max(1, m - 1)
            w = self.width * f
            al = a * f * f * intensity
            vw.setData3(p + side * w); vw.setData3(p); vw.setData3(p - side * w)
            cw.setData4(r, g, b, 0); cw.setData4(r, g, b, al); cw.setData4(r, g, b, 0)


class Effects:
    def __init__(self, render, cam):
        self.render = render
        self.cam = cam
        self.ring_tex = _radial_tex("ring")
        self.blob_tex = _radial_tex("blob")
        self.glow_tex = _radial_tex("glow")
        self.items = []
        # shuttle shadow blob
        self.shadow = M.quad(0.34, 0.34, (0, 0, 0, 0.55), "sblob")
        self.shadow.reparentTo(render); self.shadow.setTexture(self.blob_tex)
        self.shadow.setTransparency(TransparencyAttrib.MAlpha); self.shadow.setDepthWrite(False)
        self.shadow.setBin("fixed", 5); S.unlit(self.shadow)
        # landing marker
        self.marker = M.quad(0.9, 0.9, (1.0, 0.85, 0.2, 0.9), "marker")
        self.marker.reparentTo(render); self.marker.setTexture(self.ring_tex)
        self.marker.setTransparency(TransparencyAttrib.MAlpha); self.marker.setDepthWrite(False)
        self.marker.setBin("fixed", 6); S.unlit(self.marker)
        self.marker.hide()
        self.marker_dot = M.quad(0.22, 0.22, (1.0, 0.85, 0.2, 0.8), "mdot")
        self.marker_dot.reparentTo(self.marker); self.marker_dot.setTexture(self.glow_tex); self.marker_dot.setZ(0.001)
        S.unlit(self.marker_dot)
        # aim reticle on the opponent's court
        self.aim = self.render.attachNewNode("aim")
        ring = M.quad(0.8, 0.8, (1, 1, 1, 0.95), "aimring"); ring.reparentTo(self.aim); ring.setTexture(self.ring_tex)
        for w, h in ((0.9, 0.035), (0.035, 0.9)):
            bar = M.quad(w, h, (1, 1, 1, 0.8), "aimbar"); bar.reparentTo(self.aim)
        dot = M.quad(0.2, 0.2, (1, 1, 1, 1), "aimdot"); dot.reparentTo(self.aim); dot.setTexture(self.glow_tex)
        self.aim.setTransparency(TransparencyAttrib.MAlpha); self.aim.setDepthWrite(False); self.aim.setBin("fixed", 8)
        S.unlit(self.aim)
        self.aim.hide()
        self.aim_hold = 0.0
        self.aim_live = False
        # player selection rings under feet
        self.foot_rings = {}
        # smash charge: arc meter at the feet + glow on the racket head
        self.charge_nodes = {}
        # first-person floor path guide (high-contrast stepping discs + landing vertical column)
        self.fp_dots = []
        for i in range(8):
            d = M.quad(0.42, 0.42, (1.0, 0.92, 0.22, 0.92), f"fpg_{i}")
            d.reparentTo(self.render)
            d.setTexture(self.blob_tex)
            d.setTransparency(TransparencyAttrib.MAlpha)
            d.setDepthWrite(False)
            d.setBin("fixed", 7)
            S.unlit(d)
            d.hide()
            self.fp_dots.append(d)
        # first person: where to stand, and a closing timing ring around the shuttle
        self.fp_spot = M.quad(1.25, 1.25, (1, 1, 1, 1), "fp_spot")
        self.fp_spot.reparentTo(self.render)
        self.fp_spot.setTexture(self.ring_tex)
        self.fp_spot.setTransparency(TransparencyAttrib.MAlpha)
        self.fp_spot.setDepthWrite(False)
        self.fp_spot.setBin("fixed", 7)
        S.unlit(self.fp_spot)
        self.fp_spot.hide()
        self.timing = M.sprite(1.0, 1.0, (1, 1, 1, 0.9), "timing")
        self.timing.reparentTo(self.render)
        self.timing.setTexture(self.ring_tex)
        self.timing.setBillboardPointEye()
        self.timing.setTransparency(TransparencyAttrib.MAlpha)
        self.timing.setDepthWrite(False)
        self.timing.setDepthTest(False)
        self.timing.setBin("fixed", 28)
        S.unlit(self.timing)
        self.timing.hide()

    def foot_ring(self, key, color):
        r = M.quad(1.1, 1.1, color, "fring")
        r.reparentTo(self.render); r.setTexture(self.ring_tex)
        r.setTransparency(TransparencyAttrib.MAlpha); r.setDepthWrite(False); r.setBin("fixed", 4)
        S.unlit(r)
        self.foot_rings[key] = r
        return r

    def _arc(self, frac, r0=0.84, r1=1.04, segs=60):
        n = max(2, int(segs * frac) + 1)
        vdata = GeomVertexData("arc", GeomVertexFormat.getV3n3c4t2(), Geom.UHStatic)
        vw = GeomVertexWriter(vdata, "vertex"); cw = GeomVertexWriter(vdata, "color")
        nw = GeomVertexWriter(vdata, "normal")
        for i in range(n):
            t = frac * i / (n - 1)
            ang = math.pi / 2 - t * 2 * math.pi
            c = (1.0, 0.22, 0.10, 1.0) if frac >= 0.999 else (1.0, 0.95 - 0.6 * t, 0.25 - 0.15 * t, 1.0)      # full: all red
            for r in (r0, r1):
                vw.addData3(r * math.cos(ang), r * math.sin(ang), 0); cw.addData4(*c); nw.addData3(0, 0, 1)
        tris = GeomTriangles(Geom.UHStatic)
        for i in range(n - 1):
            a, b, c2, d = 2 * i, 2 * i + 1, 2 * i + 2, 2 * i + 3
            tris.addVertices(a, c2, d); tris.addVertices(a, d, b)
        g = Geom(vdata); g.addPrimitive(tris)
        node = GeomNode("arc"); node.addGeom(g)
        return NodePath(node)

    def set_charge(self, key, frac, racket_pos=None, feet_pos=None):
        st = self.charge_nodes.get(key)
        if frac is None or frac <= 0.001:
            if st:
                st["arc"].removeNode(); st["glow"].removeNode(); st["bg"].removeNode()
                del self.charge_nodes[key]
            return
        if st is None:
            bg = self._arc(1.0)                     # the empty track: how much is still missing
            bg.reparentTo(self.render); bg.setColor(0.03, 0.03, 0.08, 0.72)
            bg.setTransparency(TransparencyAttrib.MAlpha); bg.setDepthWrite(False); bg.setBin("fixed", 8)
            S.unlit(bg)
            glow = M.sprite(1, 1, (1.0, 0.6, 0.2, 1), "cglow")
            glow.reparentTo(self.render); glow.setTexture(self.glow_tex); glow.setBillboardPointEye()
            glow.setTransparency(TransparencyAttrib.MAlpha)
            glow.setAttrib(ColorBlendAttrib.make(ColorBlendAttrib.MAdd, ColorBlendAttrib.OIncomingAlpha, ColorBlendAttrib.OOne))
            glow.setDepthWrite(False); glow.setBin("fixed", 31); S.unlit(glow)
            st = dict(arc=NodePath("arc"), glow=glow, bg=bg, frac=-1)
            self.charge_nodes[key] = st
        if abs(st["frac"] - frac) > 0.01:
            st["arc"].removeNode()
            arc = self._arc(min(1.0, frac))
            arc.reparentTo(self.render)
            arc.setTransparency(TransparencyAttrib.MAlpha); arc.setDepthWrite(False); arc.setBin("fixed", 9)
            S.unlit(arc)
            st["arc"] = arc
            st["frac"] = frac
        if feet_pos is not None:
            st["arc"].setPos(feet_pos.x, feet_pos.y, 0.015)
            st["bg"].setPos(feet_pos.x, feet_pos.y, 0.012)
            beat = 1.0 + (0.05 * math.sin(time.perf_counter() * 16.0) if frac >= 0.999 else 0.0)       # full: it throbs
            st["arc"].setScale(beat)
        if racket_pos is not None:
            st["glow"].setPos(racket_pos)
            pulse = 1.0 + 0.15 * math.sin(frac * 40)
            st["glow"].setScale((0.35 + 0.95 * frac) * pulse)
            st["glow"].setColorScale(1, 1 - 0.5 * frac, 0.4 - 0.3 * frac, 0.4 + 0.6 * frac)

    def burst(self, pos, color=(1, 1, 1, 1), size=0.6, life=0.28, ring=True):
        tex = self.ring_tex if ring else self.glow_tex
        q = M.sprite(1, 1, color, "burst")
        q.reparentTo(self.render)
        q.setTexture(tex)
        q.setPos(pos)
        q.setBillboardPointEye()
        q.setTransparency(TransparencyAttrib.MAlpha)
        q.setAttrib(ColorBlendAttrib.make(ColorBlendAttrib.MAdd, ColorBlendAttrib.OIncomingAlpha, ColorBlendAttrib.OOne))
        q.setDepthWrite(False); q.setBin("fixed", 30)
        S.unlit(q)
        self.items.append([q, 0.0, life, size, color, "burst"])

    def floor_ring(self, pos, color, size=1.4, life=0.7):
        q = M.quad(1, 1, color, "fr")
        q.reparentTo(self.render); q.setTexture(self.ring_tex)
        q.setPos(pos.x, pos.y, 0.012)
        q.setTransparency(TransparencyAttrib.MAlpha); q.setDepthWrite(False); q.setBin("fixed", 7)
        S.unlit(q)
        self.items.append([q, 0.0, life, size, color, "floor"])

    def set_aim(self, pos, color, hold=None):
        self.aim.show()
        self.aim.setPos(pos.x, pos.y, 0.02)
        self.aim.setColorScale(*color)
        self.aim_live = True
        if hold is not None:
            self.aim_hold = hold

    def update(self, dt):
        # reticle: visible while aiming, then fades shortly after the hit
        if self.aim_live:
            self.aim_live = False
            self.aim.setScale(1.45)
        elif self.aim_hold > 0:
            self.aim_hold -= dt
            self.aim.setScale(1.45 + (0.6 - self.aim_hold) * 0.8)
            if self.aim_hold <= 0:
                self.aim.hide()
        else:
            self.aim.hide()
        keep = []
        for it in self.items:
            q, t, life, size, color, kind = it
            t += dt
            it[1] = t
            f = t / life
            if f >= 1:
                q.removeNode()
                continue
            if kind == "burst":
                q.setScale(size * (0.3 + 1.4 * f))
            else:
                q.setScale(size * (0.4 + 0.8 * f))
            q.setColorScale(1, 1, 1, (1 - f) ** 1.5)
            keep.append(it)
        self.items = keep

    def set_shadow(self, pos, visible=True):
        if not visible:
            self.shadow.hide(); return
        self.shadow.show()
        h = max(0.0, pos.z)
        s = 1.0 + h * 0.12
        self.shadow.setPos(pos.x, pos.y, 0.008)
        self.shadow.setScale(s)
        self.shadow.setColorScale(1, 1, 1, max(0.25, 1.0 - h * 0.08))

    def set_marker(self, pos, t, visible=True):
        if not visible or pos is None:
            self.marker.hide(); return
        self.marker.show()
        self.marker.setPos(pos.x, pos.y, 0.01)
        self.marker.setScale(0.85 + 0.12 * math.sin(t * 10))

    def set_fp_guide(self, start_pos, target_pos, t, visible=True, ok=False):
        """Floor path from the player's feet to the spot to hit from; the spot turns green when reached."""
        if not visible or start_pos is None or target_pos is None:
            for d in self.fp_dots:
                d.hide()
            self.fp_spot.hide()
            return
        dx = target_pos.x - start_pos.x
        dy = target_pos.y - start_pos.y
        dist = math.hypot(dx, dy)
        self.fp_spot.show()
        self.fp_spot.setPos(target_pos.x, target_pos.y, 0.016)
        self.fp_spot.setScale(1.0 + 0.07 * math.sin(t * 9.0))
        self.fp_spot.setColorScale(*((0.30, 1.0, 0.45, 1.0) if ok else (1.0, 0.86, 0.18, 0.95)))
        n = len(self.fp_dots)
        flow = (t * 1.55) % 1.0
        for i, d in enumerate(self.fp_dots):
            f = (i + flow) / n
            if dist < 0.70 or f < 0.12 or f > 0.94:
                d.hide()
                continue
            d.show()
            d.setPos(start_pos.x + dx * f, start_pos.y + dy * f, 0.018)
            d.setScale(0.55 + 0.35 * f)
            d.setColorScale(1.0, 0.94, 0.28, 0.40 + 0.42 * math.sin(math.pi * f))

    def set_timing(self, pos, frac=0.0, hot=False, dist=5.0):
        """Ring around the incoming shuttle: closes in as contact approaches, green = hit now."""
        if pos is None:
            self.timing.hide()
            return
        self.timing.show()
        self.timing.setPos(pos)
        base = 0.16 + 0.034 * dist                       # roughly constant size on screen
        self.timing.setScale(base * (1.0 + 2.4 * frac))
        self.timing.setColorScale(*((0.35, 1.0, 0.45, 1.0) if hot else (1.0, 0.92 - 0.25 * (1 - frac), 0.35, 0.85)))
