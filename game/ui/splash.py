"""Opening animation, drawn from the first moment the window exists while the game loads behind it.

A shuttle is smashed across the screen, the title slams in on its trail, and the trail becomes the
loading line.  When loading is done the picture is cut diagonally and slides off the menu.

It has its own camera and scene, so nothing of the half-built game is drawn, and it runs on real time:
`pump()` draws a frame whenever one is due and may be called as often as wanted."""
import math
import sys
import time

from panda3d.core import (Camera, CardMaker, Geom, GeomNode, GeomTriangles, GeomVertexData, GeomVertexFormat,
                          GeomVertexWriter, LMatrix4f, NodePath, OrthographicLens, TextNode, TransparencyAttrib)

from .textures import _textures

BG_TOP, BG_LOW = (0.035, 0.030, 0.085, 1), (0.150, 0.075, 0.270, 1)
RED, RED_D, BLUE = (0.93, 0.09, 0.16, 1), (0.66, 0.04, 0.10, 1), (0.10, 0.38, 0.92, 1)
WHITE, GOLD = (1, 1, 1, 1), (1.0, 0.80, 0.28, 1)
FRAME = 1 / 45.0
MIN_TIME = 1.25              # the title is readable even when everything comes from the cache
OUT_TIME = 0.42
SLANT = 0.20


def _k(t, a, b):
    return max(0.0, min(1.0, (t - a) / (b - a)))


def _out(x):
    return 1.0 - (1.0 - x) ** 3


class Splash:
    def __init__(self, base, font):
        self.base = base
        self.t0 = self.last = time.perf_counter()
        self.goal = self.shown = 0.0
        self.done_at = None
        self.warm = False
        self.on_done = None
        self.ar = ar = base.getAspectRatio()
        self.scene = NodePath("splash")
        self.scene.setDepthTest(False)
        self.scene.setDepthWrite(False)
        self.scene.setTwoSided(True)
        self.scene.setBin("unsorted", 0)
        lens = OrthographicLens()
        lens.setFilmSize(2 * ar, 2)
        lens.setNearFar(-10, 10)
        self.cam = self.scene.attachNewNode(Camera("splash", lens))
        self.region = base.win.makeDisplayRegion()
        self.region.setSort(100)
        self.region.setCamera(self.cam)
        self.world = [r for r in base.win.getActiveDisplayRegions() if r != self.region and r.getCamera()]
        self._world(False)
        self._build(font, ar)
        self.pump(force=True)

    def _world(self, on):
        for r in self.world:
            r.setActive(on)

    # ------------------------------------------------------------------ picture
    @staticmethod
    def _poly(parent, pts, cols):
        """Convex polygon with one colour per corner (or one for all)."""
        vd = GeomVertexData("p", GeomVertexFormat.getV3c4(), Geom.UHStatic)
        vw, cw = GeomVertexWriter(vd, "vertex"), GeomVertexWriter(vd, "color")
        for i, (x, z) in enumerate(pts):
            vw.addData3(x, 0, z)
            cw.addData4(*(cols[i] if isinstance(cols, list) else cols))
        tr = GeomTriangles(Geom.UHStatic)
        for i in range(1, len(pts) - 1):
            tr.addVertices(0, i, i + 1)
        g = Geom(vd)
        g.addPrimitive(tr)
        node = GeomNode("p")
        node.addGeom(g)
        np = parent.attachNewNode(node)
        np.setTransparency(TransparencyAttrib.MAlpha)
        return np

    def _slab(self, parent, x0, z0, x1, z1, cols):
        """Slanted block; cols: one colour or [left, right]."""
        s = SLANT * (z1 - z0)
        if isinstance(cols, list):
            cols = [cols[0], cols[1], cols[1], cols[0]]
        return self._poly(parent, [(x0, z0), (x1, z0), (x1 + s, z1), (x0 + s, z1)], cols)

    def _text(self, parent, font, text, x, z, scale, col, align=TextNode.ACenter, italic=0.0):
        tn = TextNode("t")
        tn.setFont(font)
        tn.setText(text)
        tn.setAlign(align)
        tn.setTextColor(*col)
        np = parent.attachNewNode(tn)
        if italic:
            np.setMat(LMatrix4f(scale, 0, 0, 0, 0, 1, 0, 0, scale * italic, 0, scale, 0, x, 0, z, 1))
        else:
            np.setPos(x, 0, z)
            np.setScale(scale)
        return np, tn

    def _build(self, font, ar):
        tex = _textures()
        pic = self.pic = self.scene.attachNewNode("pic")
        e = ar + 0.25
        # everything lives left of a slanted edge, which becomes the closing wipe
        self._poly(pic, [(-e, -1.02), (e, -1.02), (e + 0.42, 1.02), (-e, 1.02)], [BG_LOW, BG_LOW, BG_TOP, BG_TOP])
        self._poly(pic, [(e, -1.02), (e + 0.09, -1.02), (e + 0.51, 1.02), (e + 0.42, 1.02)], RED)
        self._poly(pic, [(e + 0.09, -1.02), (e + 0.12, -1.02), (e + 0.54, 1.02), (e + 0.51, 1.02)], WHITE)
        # faint court lines in perspective
        fl = pic.attachNewNode("floor")
        for x in (-1.0, -0.86, 0.0, 0.86, 1.0):
            self._poly(fl, [(x * 1.65 - 0.004, -1.0), (x * 1.65 + 0.004, -1.0), (x * 0.62 + 0.0015, -0.42),
                            (x * 0.62 - 0.0015, -0.42)], (0.75, 0.65, 1.0, 0.20))
        for z in (-0.42, -0.50, -0.80):
            w = 0.62 + (1.65 - 0.62) * (-0.42 - z) / 0.58
            self._poly(fl, [(-w, z - 0.002), (w, z - 0.002), (w, z + 0.002), (-w, z + 0.002)], (0.75, 0.65, 1.0, 0.20))
        self.floor = fl
        # speed streaks
        self.streaks = []
        for i, (z, w, c) in enumerate(((0.74, 0.50, BLUE), (0.62, 0.85, RED_D), (-0.60, 0.70, BLUE), (-0.70, 0.36, RED))):
            self.streaks.append((self._slab(pic, -w, z, w, z + (0.012 if i % 2 else 0.022), c), (-1) ** i, 0.09 * i))
        # title
        tt = self.title = pic.attachNewNode("title")
        tt.setPos(0, 0, 0.12)
        self._slab(tt, -0.86, -0.170, 0.80, 0.170, [RED, RED_D])
        self._slab(tt, -0.92, -0.170, -0.885, 0.170, WHITE)
        self._slab(tt, 0.36, -0.115, 0.70, 0.115, WHITE)
        self._text(tt, font, "极速羽球", -0.27, -0.082, 0.245, WHITE, italic=SLANT)
        self._text(tt, font, "3D", 0.53, -0.068, 0.200, RED, italic=SLANT)
        self.flash = self._slab(tt, -0.86, -0.170, 0.80, 0.170, WHITE)
        self.sub = pic.attachNewNode("sub")
        self._text(self.sub, font, "S M A S H   C O U R T", 0, -0.205, 0.056, GOLD, italic=SLANT * 0.6)
        # loading line, drawn by the shuttle
        self.LX, self.LZ = 1.10, -0.34
        self.track = self._slab(pic, -self.LX, self.LZ - 0.003, self.LX, self.LZ + 0.003, (1, 1, 1, 0.16))
        self.bar = pic.attachNewNode("bar")
        self.bar.setPos(-self.LX, 0, self.LZ)
        self._slab(self.bar, 0, -0.005, 1, 0.005, [RED, GOLD])
        self.label = self._text(pic, font, "", self.LX, self.LZ - 0.085, 0.044, (0.86, 0.82, 0.96, 1), TextNode.ARight)
        # the shuttle and its trail
        self.trail = pic.attachNewNode("trail")
        self._poly(self.trail, [(-1, 0), (0, -0.035), (0, 0.035)], [(1, 1, 1, 0), (1, 0.92, 0.75, 0.85), (1, 0.92, 0.75, 0.85)])
        cm = CardMaker("s")
        cm.setFrame(-1, 1, -1, 1)
        self.shuttle = pic.attachNewNode(cm.generate())
        self.shuttle.setTexture(tex["shuttle"])
        self.shuttle.setTransparency(TransparencyAttrib.MAlpha)

    # ------------------------------------------------------------------ motion
    def _draw(self, t, dt):
        self.shown += (self.goal - self.shown) * min(1.0, dt * 11.0)
        p = 1.0 if self.goal >= 1.0 and self.shown > 0.995 else self.shown
        # 0.00-0.34 the smash crosses the screen, 0.20 the title lands on it
        fly = _k(t, 0.0, 0.34)
        x0, z0, x1, z1 = -self.ar - 0.2, -0.55, self.ar + 0.5, 0.75
        if fly < 1.0:
            x, z = x0 + (x1 - x0) * fly, z0 + (z1 - z0) * fly
            ang = -math.degrees(math.atan2(z1 - z0, x1 - x0))
            self.shuttle.setPosHprScale(x, 0, z, 0, 0, ang - 90.0, 0.15, 1, 0.15)
            self.trail.setPosHprScale(x, 0, z, 0, 0, ang, 1.7, 1, 1)
            self.trail.setAlphaScale(1.0)
        else:                                   # it comes back to draw the loading line
            q = _out(_k(t, 0.46, 0.66))
            x = -self.LX + 2 * self.LX * p
            self.shuttle.setPosHprScale(x + 0.02, 0, self.LZ, 0, 0, -90.0, 0.052, 1, 0.052)
            self.trail.setPosHprScale(x, 0, self.LZ, 0, 0, 0, 0.20, 1, 0.45)
            self.shuttle.setAlphaScale(q)
            self.trail.setAlphaScale(0.75 * q)
        self.bar.setScale(max(0.001, 2 * self.LX * p), 1, 1)
        a = _k(t, 0.44, 0.62)
        for n in (self.track, self.bar, self.label[0]):
            n.setAlphaScale(a)
        k = _k(t, 0.16, 0.36)
        self.title.setScale(1.32 * (1.0 + 0.55 * (1.0 - _out(k))))
        self.title.setAlphaScale(_k(t, 0.16, 0.26))
        self.flash.setAlphaScale(0.85 * (1.0 - _k(t, 0.30, 0.52)))
        s = _out(_k(t, 0.34, 0.60))
        self.sub.setX(-0.25 * (1.0 - s))
        self.sub.setAlphaScale(s)
        self.floor.setAlphaScale(_k(t, 0.10, 0.50))
        for n, d, delay in self.streaks:
            v = _out(_k(t, 0.14 + delay, 0.55 + delay))
            n.setX(d * (3.2 * (1.0 - v) + 0.62 - 0.03 * t))
        if self.done_at is not None:
            o = _k(time.perf_counter(), self.done_at, self.done_at + OUT_TIME)
            self.pic.setX(-(2 * self.ar + 1.2) * o * o * (3.0 - 2.0 * o))
            return o >= 1.0
        return False

    def pump(self, force=False):
        """Draw the next frame if it is due (called from inside the loading code)."""
        now = time.perf_counter()
        if not force and now - self.last < FRAME:
            return
        self._draw(now - self.t0, now - self.last)
        self.last = now
        self.base.graphicsEngine.renderFrame()
        if not self.base.win.isValid():         # the window was closed while loading
            sys.exit(0)

    def progress(self, value, text=None):
        self.goal = value
        if text is not None:
            self.label[1].setText(text)
        self.pump()

    # ------------------------------------------------------------------ closing
    def finish(self, on_done=None):
        """Loading is over: from now on a task runs the animation, then uncovers the game."""
        self.progress(1.0, "准备就绪")
        self.on_done = on_done
        self.base.taskMgr.add(self._task, "splash", sort=-10)

    def _task(self, task):
        now = time.perf_counter()
        if self.done_at is None and now - self.t0 >= MIN_TIME and self.shown > 0.985:
            if not self.warm:                   # one frame hidden behind the picture: shaders and textures go to the GPU
                self.warm = True
                self._world(True)
                if self.on_done:
                    self.on_done()
            else:
                self.done_at = now
        over = self._draw(now - self.t0, now - self.last)
        self.last = now
        if over:
            self.base.win.removeDisplayRegion(self.region)
            self.scene.removeNode()
            return task.done
        return task.cont
