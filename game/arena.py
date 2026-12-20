"""Stadium: court mat with lines, net, floor, LED boards, stands with crowd, umpire chair."""
import math
import random
from panda3d.core import (PNMImage, Texture, SamplerState, NodePath, Vec3, TextNode, TransparencyAttrib,
                          GeomVertexFormat, GeomVertexData, GeomVertexWriter, Geom, GeomTriangles, GeomNode)
from . import meshes as M
from . import shaders as S
from .physics import HALF_L, HALF_W, HALF_W_D, SHORT_LINE, NET_H, NET_POST_H

COURT_MARGIN = 0.9
MAT_W = HALF_W_D * 2 + COURT_MARGIN * 2
MAT_L = HALF_L * 2 + COURT_MARGIN * 2


def _tex_from(img, name, repeat=False, aniso=8):
    t = Texture(name)
    t.load(img)
    t.setMinfilter(SamplerState.FT_linear_mipmap_linear)
    t.setMagfilter(SamplerState.FT_linear)
    t.setAnisotropicDegree(aniso)
    if repeat:
        t.setWrapU(SamplerState.WM_repeat); t.setWrapV(SamplerState.WM_repeat)
    else:
        t.setWrapU(SamplerState.WM_clamp); t.setWrapV(SamplerState.WM_clamp)
    return t


def _noise_blend(img, scale, opacity, seed):
    n = PNMImage(img.getXSize(), img.getYSize(), 4)
    n.perlinNoiseFill(scale, scale, 256, seed)
    n.alphaFill(1.0)
    img.blendSubImage(n, 0, 0, 0, 0, -1, -1, opacity)


def court_texture():
    W, H = 1024, 2048
    img = PNMImage(W, H, 3)
    img.fill(0.13, 0.43, 0.30)
    _noise_blend(img, 40.0, 0.07, 3)
    ppm_x = W / MAT_W
    ppm_y = H / MAT_L
    # inner court slightly brighter green
    inner = PNMImage(int(HALF_W_D * 2 * ppm_x), int(HALF_L * 2 * ppm_y), 3)
    inner.fill(0.15, 0.50, 0.34)
    _noise_blend(inner, 30.0, 0.06, 7)
    img.copySubImage(inner, int(COURT_MARGIN * ppm_x), int(COURT_MARGIN * ppm_y))
    white = PNMImage(W, H, 3)
    white.fill(0.96, 0.97, 0.95)
    lw = 0.045

    def px(x):
        return int((x + MAT_W / 2) * ppm_x)

    def py(y):
        return int((MAT_L / 2 - y) * ppm_y)

    def rect(x0, y0, x1, y1):
        ax, bx = sorted((px(x0), px(x1)))
        ay, by = sorted((py(y0), py(y1)))
        img.copySubImage(white, ax, ay, 0, 0, max(1, bx - ax), max(1, by - ay))

    for sx in (-1, 1):
        for xx in (HALF_W_D, HALF_W):
            rect(sx * xx - lw / 2, -HALF_L, sx * xx + lw / 2, HALF_L)
    for sy in (-1, 1):
        for yy in (HALF_L, HALF_L - 0.76, SHORT_LINE):
            rect(-HALF_W_D, sy * yy - lw / 2, HALF_W_D, sy * yy + lw / 2)
        y0, y1 = sorted((sy * SHORT_LINE, sy * HALF_L))
        rect(-lw / 2, y0, lw / 2, y1)
    return _tex_from(img, "court")


def floor_texture():
    img = PNMImage(512, 512, 3)
    img.fill(0.10, 0.20, 0.36)
    _noise_blend(img, 60.0, 0.10, 11)
    # subtle board seams
    seam = PNMImage(512, 3, 3); seam.fill(0.07, 0.15, 0.28)
    for k in range(0, 512, 128):
        img.copySubImage(seam, 0, k)
    return _tex_from(img, "floor", repeat=True)


def net_texture():
    """Fine knotted mesh: ~1.9 cm squares, dark cord with lighter knots."""
    W, H = 512, 128
    img = PNMImage(W, H, 4)
    img.fill(0, 0, 0); img.alphaFill(0)
    cell = 16
    line = PNMImage(W, 3, 4); line.fill(0.04, 0.04, 0.05); line.alphaFill(0.95)
    col = PNMImage(3, H, 4); col.fill(0.04, 0.04, 0.05); col.alphaFill(0.95)
    knot = PNMImage(5, 5, 4); knot.fill(0.22, 0.22, 0.24); knot.alphaFill(1.0)
    for y in range(0, H, cell):
        img.copySubImage(line, 0, y)
    for x in range(0, W, cell):
        img.copySubImage(col, x, 0)
    for y in range(0, H, cell):
        for x in range(0, W, cell):
            img.copySubImage(knot, max(0, x - 1), max(0, y - 1))
    return _tex_from(img, "net", repeat=True, aniso=16)


def grad_texture(top, bottom, h=256):
    img = PNMImage(4, h, 3)
    for y in range(h):
        f = y / (h - 1)
        c = [top[i] * (1 - f) + bottom[i] * f for i in range(3)]
        for x in range(4):
            img.setXel(x, y, *c)
    return _tex_from(img, "grad")


NET_COLS = 64
NET_ROWS = 6


def _net_top(x):
    return NET_H + (NET_POST_H - NET_H) * (x / HALF_W_D) ** 2


def _net_mesh():
    """Grid mesh so the net can ripple when the shuttle hits it."""
    vdata = GeomVertexData("net", GeomVertexFormat.getV3n3c4t2(), Geom.UHDynamic)
    vw = GeomVertexWriter(vdata, "vertex"); nw = GeomVertexWriter(vdata, "normal")
    cw = GeomVertexWriter(vdata, "color"); tw = GeomVertexWriter(vdata, "texcoord")
    for i in range(NET_COLS + 1):
        x = -HALF_W_D + 2 * HALF_W_D * i / NET_COLS
        top = _net_top(x) - 0.07
        for j in range(NET_ROWS + 1):
            z = top - 0.69 * (1 - j / NET_ROWS)
            vw.addData3(x, 0, z); nw.addData3(0, -1, 0); cw.addData4(1, 1, 1, 1)
            tw.addData2((x + HALF_W_D) / 0.62, (z - top + 0.69) / 0.155)
    tris = GeomTriangles(Geom.UHStatic)
    R = NET_ROWS + 1
    for i in range(NET_COLS):
        for j in range(NET_ROWS):
            a, b = i * R + j, i * R + j + 1
            c, d = (i + 1) * R + j, (i + 1) * R + j + 1
            tris.addVertices(a, c, d); tris.addVertices(a, d, b)
    g = Geom(vdata); g.addPrimitive(tris)
    n = GeomNode("netmesh"); n.addGeom(g)
    return NodePath(n), vdata


class Arena:
    def __init__(self, parent, font=None):
        self.root = parent.attachNewNode("arena")
        self.font = font
        self.crowd_groups = []
        self._floor()
        self._net()
        self._boards()
        self._stands()
        self._umpire()
        self._ceiling()

    def _floor(self):
        fl = M.quad(60, 60, (1, 1, 1, 1), "floor", uv=(12, 12))
        fl.reparentTo(self.root); fl.setZ(-0.01)
        fl.setTexture(floor_texture())
        S.glossy(fl, 40.0, 0.25)
        mat = M.quad(MAT_W, MAT_L, (1, 1, 1, 1), "court")
        mat.reparentTo(self.root); mat.setZ(0.0)
        mat.setTexture(court_texture())
        S.glossy(mat, 30.0, 0.12)
        # mat edge (thickness)
        for sx in (-1, 1):
            e = M.box(0.04, MAT_L, 0.012, (0.10, 0.34, 0.24, 1), "edge"); e.reparentTo(self.root); e.setPos(sx * MAT_W / 2, 0, -0.004)
        for sy in (-1, 1):
            e = M.box(MAT_W, 0.04, 0.012, (0.10, 0.34, 0.24, 1), "edge"); e.reparentTo(self.root); e.setPos(0, sy * MAT_L / 2, -0.004)

    def _net(self):
        net, self.net_vdata = _net_mesh()
        net.reparentTo(self.root)
        net.setTexture(net_texture())
        net.setTransparency(TransparencyAttrib.MAlpha)
        net.setTwoSided(True)
        net.setDepthWrite(False)
        net.setBin("transparent", 10)
        S.glossy(net, 8, 0.0)
        self.net_np = net
        self.ripples = []  # [x0, strength, t]
        # faint dark veil so a shuttle behind/below the net reads as "behind the mesh"
        veil = _net_mesh()[0]
        veil.reparentTo(self.root); veil.setColor(0.02, 0.03, 0.05, 0.22)
        veil.setTransparency(TransparencyAttrib.MAlpha); veil.setTwoSided(True); veil.setDepthWrite(False)
        veil.setBin("transparent", 9); S.unlit(veil)
        self.veil = veil
        self.veil_vdata = veil.node().modifyGeom(0).modifyVertexData()
        # top tape: bright, double-folded white band (7.5 cm) + cable through it
        pts = []
        for i in range(61):
            x = -HALF_W_D + 2 * HALF_W_D * i / 60
            pts.append(Vec3(x, 0, _net_top(x) - 0.035))
        for dy in (-0.006, 0.006):
            band = M.tube_path([Vec3(p.x, dy, p.z) for p in pts], 0.038, 10, (1, 1, 1, 1), "tape")
            band.reparentTo(self.root); band.setSy(0.18)
            S.unlit(band)
        cable = M.tube_path([Vec3(p.x, 0, p.z + 0.03) for p in pts], 0.006, 6, (0.75, 0.75, 0.78, 1), "cable")
        cable.reparentTo(self.root)
        # glow strip used for "over the net" / "net hit" flashes
        self.flash = M.tube_path([Vec3(-0.7 + 1.4 * i / 10, 0, 0) for i in range(11)], 0.05, 8, (1, 1, 1, 1), "flash")
        self.flash.reparentTo(self.root); S.unlit(self.flash)
        self.flash.setTransparency(TransparencyAttrib.MAlpha); self.flash.setDepthWrite(False)
        self.flash.setBin("fixed", 25)
        self.flash.hide()
        self.flash_t = 0.0
        self.flash_x = 0.0
        self.flash_col = (1, 1, 1, 1)
        bottom = M.tube_path([Vec3(p.x, 0, p.z - 0.73) for p in pts], 0.008, 6, (0.85, 0.85, 0.85, 1), "cord")
        bottom.reparentTo(self.root)
        # side tapes
        for sx in (-1, 1):
            x = sx * (HALF_W_D - 0.02)
            st = M.box(0.04, 0.012, 0.76, (1, 1, 1, 1), "sidetape"); st.reparentTo(self.root)
            st.setPos(x, 0, _net_top(x) - 0.38); S.unlit(st)
        for sx in (-1, 1):
            post = M.cylinder(0.038, NET_POST_H + 0.02, 16, (0.92, 0.92, 0.94, 1), "post")
            post.reparentTo(self.root); post.setX(sx * (HALF_W_D + 0.04))
            S.glossy(post, 80, 0.6)
            for k in range(3):
                ring = M.cylinder(0.0395, 0.12, 16, (0.85, 0.12, 0.15, 1), "pstripe")
                ring.reparentTo(self.root); ring.setPos(sx * (HALF_W_D + 0.04), 0, 0.25 + k * 0.42)
            cap = M.ellipsoid(0.045, 0.045, 0.03, 12, 6, (0.85, 0.12, 0.15, 1), "pcap"); cap.reparentTo(self.root)
            cap.setPos(sx * (HALF_W_D + 0.04), 0, NET_POST_H + 0.02)
            base = M.box(0.5, 0.7, 0.08, (0.85, 0.12, 0.15, 1), "pbase"); base.reparentTo(self.root)
            base.setPos(sx * (HALF_W_D + 0.32), 0, 0.04)
        # net line on the floor under the net (helps judge sides)
        nl = M.quad(HALF_W_D * 2, 0.03, (1, 1, 1, 0.35), "netline")
        nl.reparentTo(self.root); nl.setZ(0.004); nl.setTransparency(TransparencyAttrib.MAlpha); S.unlit(nl)

    def net_hit(self, x, strength=1.0):
        self.ripples.append([x, strength, 0.0])

    def net_flash(self, x, color):
        self.flash_t = 0.35
        self.flash_x = x
        self.flash_col = color
        self.flash.setPos(x, 0, _net_top(x) - 0.02)
        self.flash.show()

    def _write_net(self, vdata, disp):
        vw = GeomVertexWriter(vdata, "vertex")
        R = NET_ROWS + 1
        for i in range(NET_COLS + 1):
            x = -HALF_W_D + 2 * HALF_W_D * i / NET_COLS
            top = _net_top(x) - 0.07
            for j in range(R):
                z = top - 0.69 * (1 - j / NET_ROWS)
                dy = disp(x, j / NET_ROWS)
                vw.setData3(x, dy, z)

    def update(self, dt):
        if self.ripples:
            for r in self.ripples:
                r[2] += dt
            self.ripples = [r for r in self.ripples if r[2] < 1.2]

            def disp(x, h):
                s = 0.0
                for x0, st, t in self.ripples:
                    s += st * 0.09 * math.exp(-((x - x0) / 0.55) ** 2) * math.exp(-t * 4.0) * math.sin(t * 26.0) \
                        * (0.35 + 0.65 * h)
                return s
            self._write_net(self.net_vdata, disp)
            self._write_net(self.veil_vdata, disp)
            if not self.ripples:
                self._write_net(self.net_vdata, lambda x, h: 0.0)
                self._write_net(self.veil_vdata, lambda x, h: 0.0)
        if self.flash_t > 0:
            self.flash_t -= dt
            f = max(0.0, self.flash_t / 0.35)
            r, g, b, _ = self.flash_col
            self.flash.setColorScale(r, g, b, f)
            if self.flash_t <= 0:
                self.flash.hide()

    def _board(self, pos, h, w, text, color):
        node = self.root.attachNewNode("board")
        node.setPos(pos); node.setH(h)
        body = M.box(w, 0.22, 0.85, (0.04, 0.05, 0.08, 1), "bb"); body.reparentTo(node); body.setZ(0.425)
        led = M.quad(w - 0.06, 0.74, (1, 1, 1, 1), "led")
        led.reparentTo(node); led.setP(90); led.setPos(0, -0.115, 0.43)
        led.setTexture(grad_texture((0.02, 0.05, 0.16), (0.0, 0.01, 0.05)))
        S.unlit(led)
        tn = TextNode("bt"); tn.setText(text); tn.setAlign(TextNode.ACenter); tn.setTextColor(*color)
        if self.font:
            tn.setFont(self.font)
        t = node.attachNewNode(tn)
        sc = min(0.42, (w - 0.5) / max(0.1, tn.getWidth()))
        t.setPos(0, -0.125, 0.43 - sc * 0.32); t.setScale(sc)
        t.setShaderOff(1); t.setLightOff(1)
        return node

    def _boards(self):
        texts = [("极速羽球 3D  ·  SMASH COURT", (1.0, 0.85, 0.2, 1)), ("FEATHER CUP 2026", (0.4, 0.9, 1.0, 1)),
                 ("全力杀球  决胜网前", (1.0, 1.0, 1.0, 1)), ("HYPER SHUTTLE", (1.0, 0.35, 0.4, 1))]
        k = 0
        for sy in (-1, 1):
            for sx in (-1, 0, 1):
                txt, col = texts[k % len(texts)]; k += 1
                self._board(Vec3(sx * 4.6, sy * 9.4, 0), 0 if sy > 0 else 180, 4.5, txt, col)
        for sx in (-1, 1):
            for sy in (-1, 1):
                txt, col = texts[k % len(texts)]; k += 1
                self._board(Vec3(sx * 6.8, sy * 4.2, 0), -90 * sx, 6.0, txt, col)

    def _stands(self):
        rng = random.Random(42)
        palette = [(0.85, 0.15, 0.2), (0.15, 0.35, 0.8), (0.95, 0.85, 0.2), (0.95, 0.95, 0.95), (0.2, 0.6, 0.3),
                   (0.95, 0.5, 0.1), (0.5, 0.2, 0.6), (0.1, 0.1, 0.12), (0.6, 0.75, 0.9)]
        skins = [(0.93, 0.76, 0.62), (0.85, 0.66, 0.5), (0.7, 0.52, 0.38), (0.96, 0.82, 0.7)]
        sections = []
        # (origin, heading, width, rows)
        sections.append((Vec3(0, 11.0, 0), 180, 16.0))
        for sx in (-1, 1):
            sections.append((Vec3(sx * 9.0, 0, 0), 90 * sx, 20.0))
        for (o, h, width) in sections:
            sec = self.root.attachNewNode("stand")
            sec.setPos(o); sec.setH(h)
            # tiers: rows go away from the court (+ -y local, after heading the court is at local +y)
            rows = 9
            for r in range(rows):
                step = M.box(width, 0.85, 0.45 * (r + 1), (0.16, 0.17, 0.22, 1) if r % 2 == 0 else (0.13, 0.14, 0.19, 1), "tier")
                step.reparentTo(sec); step.setPos(0, -r * 0.85, 0.225 * (r + 1))
            crowd_root = sec.attachNewNode("crowd")
            groups = [crowd_root.attachNewNode("g%d" % i) for i in range(3)]
            for r in range(rows):
                n = int(width / 0.55)
                for i in range(n):
                    if rng.random() < 0.18:
                        continue
                    g = groups[rng.randrange(3)]
                    x = -width / 2 + 0.3 + i * 0.55 + rng.uniform(-0.08, 0.08)
                    z = 0.45 * (r + 1)
                    y = -r * 0.85 + 0.05
                    col = palette[rng.randrange(len(palette))] + (1,)
                    body = M.box(0.38, 0.26, 0.52, col, "b"); body.reparentTo(g); body.setPos(x, y, z + 0.30)
                    head = M.ellipsoid(0.10, 0.11, 0.12, 8, 5, skins[rng.randrange(4)] + (1,), "h")
                    head.reparentTo(g); head.setPos(x, y + 0.02, z + 0.70)
                    if rng.random() < 0.3:
                        hair = M.ellipsoid(0.105, 0.115, 0.07, 8, 4, (0.08, 0.06, 0.05, 1), "hh", zmin=0.0)
                        hair.reparentTo(g); hair.setPos(x, y + 0.01, z + 0.73)
            for g in groups:
                g.flattenStrong()
                self.crowd_groups.append(g)
            # back wall
            wall = M.box(width + 2, 0.3, 8.0, (0.07, 0.08, 0.12, 1), "wall"); wall.reparentTo(sec)
            wall.setPos(0, -rows * 0.85 - 0.4, 4.0)

    def _umpire(self):
        u = self.root.attachNewNode("umpire")
        u.setPos(HALF_W_D + 1.25, 0, 0)
        col = (0.75, 0.76, 0.8, 1)
        for dx in (-0.25, 0.25):
            for dy in (-0.25, 0.25):
                leg = M.cylinder(0.025, 1.4, 8, col, "leg"); leg.reparentTo(u); leg.setPos(dx, dy, 0)
        seat = M.box(0.6, 0.6, 0.06, (0.12, 0.12, 0.16, 1), "seat"); seat.reparentTo(u); seat.setZ(1.42)
        back = M.box(0.6, 0.05, 0.5, (0.12, 0.12, 0.16, 1), "back"); back.reparentTo(u); back.setPos(0.28, 0, 1.7); back.setH(90)
        # seated official (simple)
        blazer = (0.12, 0.16, 0.32, 1)
        torso = M.loft([(0, 0.15, 0.11), (0.25, 0.16, 0.11), (0.48, 0.13, 0.09), (0.52, 0.06, 0.05)], 14, blazer, "ut")
        torso.reparentTo(u); torso.setPos(0.05, 0, 1.47); torso.setH(90)
        head = M.ellipsoid(0.08, 0.09, 0.11, 12, 8, (0.9, 0.74, 0.6, 1), "uh"); head.reparentTo(u); head.setPos(0.03, 0, 2.12)
        hair = M.ellipsoid(0.085, 0.095, 0.07, 12, 6, (0.5, 0.5, 0.52, 1), "uhh", zmin=0.0); hair.reparentTo(u); hair.setPos(0.04, 0, 2.15)
        for dy in (-0.09, 0.09):
            th = M.capsule(0.42, 0.06, 0.05, 10, (0.15, 0.15, 0.18, 1), "uth"); th.reparentTo(u); th.setPos(0.0, dy, 1.52); th.setR(-90)
            sh = M.capsule(0.45, 0.05, 0.04, 10, (0.15, 0.15, 0.18, 1), "ush"); sh.reparentTo(u); sh.setPos(-0.42, dy, 1.52)
        self.umpire = u

    def _ceiling(self):
        c = M.quad(60, 60, (0.03, 0.035, 0.05, 1), "ceil")
        c.reparentTo(self.root); c.setZ(16); c.setP(180)
        S.unlit(c)
        for sx in (-1, 1):
            for sy in (-2, -1, 0, 1, 2):
                l = M.quad(1.6, 0.8, (1.0, 0.98, 0.9, 1), "lamp")
                l.reparentTo(self.root); l.setPos(sx * 3.5, sy * 4.0, 15.9); l.setP(180)
                S.unlit(l)

    def crowd_bounce(self, t, excite):
        for i, g in enumerate(self.crowd_groups):
            g.setZ(max(0.0, math.sin(t * (9 + i % 3) + i)) * 0.08 * excite)
