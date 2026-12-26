"""Drawing primitives (9-slice, polygons, cards) plus buttons, layers and tweens."""
from panda3d.core import (
    Geom, GeomNode, GeomTriangles, GeomVertexData, GeomVertexFormat, GeomVertexWriter, TextNode, TransparencyAttrib)
from direct.gui.DirectGui import DirectButton, DGG
from direct.gui.OnscreenText import OnscreenText
from .textures import FS, SOFT_F, _textures
from .theme import (
    GOLD, INK, INK2, INK3, LIGHT, LIGHT2, LINE, MIST, NAVY, NAVY_L, PAPER, RED, RED_D, SK, VC, WHITE,
    _ANCHORS, _alpha, _approach, _bright, _clamp, _lerp, _lerpc, ease_in_out, ease_out_cubic)


# --------------------------------------------------------------------------------------------
# geometry primitives
# --------------------------------------------------------------------------------------------
class Slice9:
    """A 4x4-vertex 9-slice quad in the XZ plane with per-vertex bilinear gradient colour."""

    def __init__(self, parent, tex, frac, name='s9'):
        fmt = GeomVertexFormat.getV3c4t2()
        vd = GeomVertexData(name, fmt, Geom.UHDynamic)
        vd.setNumRows(16)
        prim = GeomTriangles(Geom.UHStatic)
        for j in range(3):
            for i in range(3):
                a = j * 4 + i
                prim.addVertices(a, a + 1, a + 5)
                prim.addVertices(a, a + 5, a + 4)
        g = Geom(vd)
        g.addPrimitive(prim)
        gn = GeomNode(name)
        gn.addGeom(g)
        self.np = parent.attachNewNode(gn)
        self.np.setTexture(tex)
        self.np.setTransparency(TransparencyAttrib.MAlpha)
        self.frac = frac
        self._key = None

    def set(self, x0, y0, x1, y1, corner, cols):
        """cols: single colour or (top_left, top_right, bottom_left, bottom_right)."""
        if len(cols) == 4 and not isinstance(cols[0], (int, float)):
            tl, tr, bl, br = cols
        else:
            tl = tr = bl = br = cols
        key = (x0, y0, x1, y1, corner, tl, tr, bl, br)
        if key == self._key:
            return
        self._key = key
        w = max(x1 - x0, 1e-5)
        h = max(y1 - y0, 1e-5)
        c = max(0.0, min(corner, w * 0.5, h * 0.5))
        f = self.frac
        xs = (x0, x0 + c, x1 - c, x1)
        ys = (y0, y0 + c, y1 - c, y1)
        us = (0.0, f, 1.0 - f, 1.0)
        vd = self.np.node().modifyGeom(0).modifyVertexData()
        vw = GeomVertexWriter(vd, 'vertex')
        cw = GeomVertexWriter(vd, 'color')
        tw = GeomVertexWriter(vd, 'texcoord')
        for j in range(4):
            v = (ys[j] - y0) / h
            for i in range(4):
                u = (xs[i] - x0) / w
                bot = _lerpc(bl, br, u)
                top = _lerpc(tl, tr, u)
                col = _lerpc(bot, top, v)
                vw.setData3(xs[i], 0, ys[j])
                cw.setData4(*col)
                tw.setData2(us[i], us[j])

    def removeNode(self):
        self.np.removeNode()


class Poly:
    """Untextured convex polygon (triangle fan) with per-vertex colour (triangles, chevrons...)."""

    def __init__(self, parent, n=3, name='poly'):
        fmt = GeomVertexFormat.getV3c4()
        vd = GeomVertexData(name, fmt, Geom.UHDynamic)
        vd.setNumRows(n)
        prim = GeomTriangles(Geom.UHStatic)
        for i in range(1, n - 1):
            prim.addVertices(0, i, i + 1)
        g = Geom(vd)
        g.addPrimitive(prim)
        gn = GeomNode(name)
        gn.addGeom(g)
        self.np = parent.attachNewNode(gn)
        self.np.setTransparency(TransparencyAttrib.MAlpha)
        self.n = n
        self._key = None

    def set(self, pts, cols):
        if len(cols) == 4 and isinstance(cols[0], (int, float)):
            cols = [cols] * self.n
        key = (tuple(pts), tuple(cols))
        if key == self._key:
            return
        self._key = key
        vd = self.np.node().modifyGeom(0).modifyVertexData()
        vw = GeomVertexWriter(vd, 'vertex')
        cw = GeomVertexWriter(vd, 'color')
        for (x, y), c in zip(pts, cols):
            vw.setData3(x, 0, y)
            cw.setData4(*c)


class Box(Poly):
    """Flat axis-aligned rectangle, one colour or a (top_left, top_right, bottom_left, bottom_right) gradient."""

    def __init__(self, parent, x0, y0, x1, y1, col, name='box'):
        super().__init__(parent, 4, name)
        self.rect(x0, y0, x1, y1, col)

    def rect(self, x0, y0, x1, y1, col=None):
        col = self.col = self.col if col is None else col
        tl, tr, bl, br = (col,) * 4 if isinstance(col[0], (int, float)) else col
        self.set([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], [bl, br, tr, tl])


def _vgrad(top, bot):
    return (top, top, bot, bot)


def _hgrad(left, right):
    return (left, right, left, right)


def _skew(parent, k=SK, x=0.0, z=0.0, name='skew'):
    n = parent.attachNewNode(name)
    n.setPos(x, 0, z)
    n.setShear(0, k, 0)
    return n


# --------------------------------------------------------------------------------------------
# card helper: crisp body + optional soft drop shadow + hairline border, all in one node
# --------------------------------------------------------------------------------------------
class Card:
    def __init__(self, parent, x0, y0, x1, y1, col=PAPER, shadow=0.30, border=None, c=0.008,
                 sh_off=(0.010, -0.016), sh_spread=0.040):
        T = _textures()
        self.np = parent.attachNewNode('card')
        self.c = c
        self.col = col
        self.border = border
        self.shadow_a = shadow
        self.sh_off = sh_off
        self.sh_spread = sh_spread
        self.sh = Slice9(self.np, T['soft'], SOFT_F) if shadow else None
        self.bd = Slice9(self.np, T['sharp'], FS) if border is not None else None
        self.body = Slice9(self.np, T['sharp'], FS)
        self.set_rect(x0, y0, x1, y1)

    def set_rect(self, x0, y0, x1, y1):
        self.rect = (x0, y0, x1, y1)
        if self.sh is not None:
            sp = self.sh_spread
            ox, oy = self.sh_off
            self.sh.set(x0 - sp * 0.5 + ox, y0 - sp * 0.5 + oy, x1 + sp * 0.5 + ox, y1 + sp * 0.5 + oy,
                        sp, (0.0, 0.01, 0.03, self.shadow_a))
        if self.bd is not None:
            b = 0.0032
            self.bd.set(x0 - b, y0 - b, x1 + b, y1 + b, self.c + b, self.border)
        self.body.set(x0, y0, x1, y1, self.c, self.col)

    def set_colors(self, col=None, border=None, shadow=None):
        if col is not None:
            self.col = col
        if border is not None and self.bd is not None:
            self.border = border
        if shadow is not None:
            self.shadow_a = shadow
        self.set_rect(*self.rect)

    def removeNode(self):
        self.np.removeNode()


# --------------------------------------------------------------------------------------------
# button
# --------------------------------------------------------------------------------------------
class _Button:
    """Slanted poster button. (x, y) = left edge / vertical centre in parent space.

    style: 'primary' (solid red, shine sweep, play arrow), 'normal' (white card, red accent bar on
    hover), 'danger' (white card, ink accent, red label on hover).  flat=True draws the in-match
    broadcast version instead: straight edges, white (primary) or navy, gold edge on hover."""

    def __init__(self, ui, parent, x, y, w, h, text, command, style='normal', value=None,
                 toggle=None, text_scale=None, align='left', sub=None, arrow=None, flat=False):
        self.ui = ui
        self.flat = flat
        self.w, self.h = w, h
        self.command = command
        self.style = style
        self.align = align
        self.enabled = True
        self.hov = 0.0
        self.hov_t = 0.0
        self.prs = 0.0
        self.prs_t = 0.0
        self.toggle_v = 1.0 if toggle else 0.0
        self.toggle = toggle
        self._dirty = True
        self.shine_t = 0.6
        primary = style == 'primary'
        self.arrow = primary if arrow is None else arrow
        T = _textures()

        self.np = parent.attachNewNode('btn')
        self.np.setPos(x, 0, y)
        self.vis = self.np.attachNewNode('vis')
        self.vis.setPos(w * 0.5, 0, 0)
        inner = self.vis.attachNewNode('inner')
        inner.setPos(-w * 0.5, 0, 0)
        self.inner = inner
        sk = _skew(inner, 0.0 if flat else SK)
        self.sk = sk
        self.shadow = Slice9(sk, T['soft'], SOFT_F)
        self.border = Slice9(sk, T['sharp'], FS)
        self.body = Slice9(sk, T['sharp'], FS)
        self.acc = Slice9(sk, T['sharp'], FS)
        self.shine = Slice9(sk, T['sharp'], FS) if primary and not flat else None
        ts = text_scale or (0.054 if primary else 0.040)
        self.ts = ts
        tx = {'left': 0.055, 'center': w * 0.5, 'right': w - 0.05}[align]
        if primary and align == 'center' and self.arrow:
            tx -= 0.025
        al = {'left': TextNode.ALeft, 'center': TextNode.ACenter, 'right': TextNode.ARight}[align]
        self.tx = tx
        self.label = OnscreenText(parent=inner, text=text, pos=(tx, -ts * VC), scale=ts, fg=INK,
                                  align=al, font=ui.font, mayChange=True)
        self.sub_txt = None
        if sub and align == 'left':
            self.sub_txt = OnscreenText(parent=inner, text=sub, pos=(tx + ui._tw(text, ts) + 0.022, -0.021 * VC),
                                        scale=0.021, fg=INK3, align=TextNode.ALeft, font=ui.font, mayChange=True)
        self.play = None
        if self.arrow:
            self.play = Poly(inner, 3)
            ax = w - 0.075
            if align == 'center':
                ax = tx + ui._tw(text, ts) * 0.5 + 0.045
            self.play_x = ax
        self.value_txt = None
        self.chev = None
        if value is not None:
            self.value_txt = OnscreenText(parent=inner, text='', pos=(w - 0.075, -0.038 * VC), scale=0.038,
                                          fg=INK, align=TextNode.ARight, font=ui.font, mayChange=True)
            self.chev = (Poly(inner, 3), Poly(inner, 3))
            self.set_value(value)
        self.sw = None
        self.sw_text = None
        if toggle is not None:
            tw_, th_ = 0.098, 0.042
            self.sw_rect = (w - 0.06 - tw_, -th_ * 0.5, w - 0.06, th_ * 0.5)
            self.sw = (Slice9(sk, T['sharp'], FS), Slice9(sk, T['sharp'], FS))
            self.sw_text = OnscreenText(parent=inner, text='', pos=(self.sw_rect[0] - 0.026, -0.034 * VC),
                                        scale=0.034, fg=INK3, align=TextNode.ARight, font=ui.font,
                                        mayChange=True)
            self.set_toggle(bool(toggle), instant=True)

        self.btn = DirectButton(parent=self.np, relief=None, frameSize=(0, w, -h * 0.5, h * 0.5),
                                command=self._click, pressEffect=0, rolloverSound=None, clickSound=None)
        self.btn.bind(DGG.ENTER, self._enter)
        self.btn.bind(DGG.EXIT, self._exit)
        self.btn.bind(DGG.B1PRESS, self._press)
        self.btn.bind(DGG.B1RELEASE, self._release)
        self._apply()

    # -- events
    def _enter(self, *_):
        if not self.enabled:
            return
        self.hov_t = 1.0
        self.ui._play('hover')

    def _exit(self, *_):
        self.hov_t = 0.0
        self.prs_t = 0.0

    def _press(self, *_):
        if self.enabled:
            self.prs_t = 1.0

    def _release(self, *_):
        self.prs_t = 0.0

    def _click(self, *_):
        if not self.enabled:
            return
        self.ui._play('click')
        self.prs = 1.0
        if self.command:
            self.command()

    # -- content
    def set_text(self, text):
        self.label.setText(text)

    def set_value(self, text):
        if self.value_txt is None:
            return
        self.value_txt.setText(text)
        xr = self.w - 0.075
        xl = xr - self.ui._tw(text, 0.038)
        a, b = 0.011, 0.014
        self.chev[0].set([(xl - 0.022, 0), (xl - 0.022 + a, -b), (xl - 0.022 + a, b)], RED)
        self.chev[1].set([(xr + 0.022, 0), (xr + 0.022 - a, b), (xr + 0.022 - a, -b)], RED)

    def set_toggle(self, on, instant=False):
        self.toggle = bool(on)
        if instant:
            self.toggle_v = 1.0 if on else 0.0
        if self.sw_text is not None:
            self.sw_text.setText('开' if on else '关')
            self.sw_text.setFg(RED if on else INK3)
        self._dirty = True
        self._apply()

    def set_enabled(self, en):
        self.enabled = en
        if not en:
            self.hov_t = 0.0
            self.prs_t = 0.0

    # -- animation
    def update(self, dt):
        moving = False
        for a, t, rate in (('hov', 'hov_t', 16.0), ('prs', 'prs_t', 24.0)):
            v, tg = getattr(self, a), getattr(self, t)
            if abs(v - tg) > 0.002:
                setattr(self, a, _approach(v, tg, rate, dt))
                moving = True
            elif v != tg:
                setattr(self, a, tg)
                moving = True
        if self.toggle is not None and self.sw is not None:
            tg = 1.0 if self.toggle else 0.0
            if abs(self.toggle_v - tg) > 0.002:
                self.toggle_v = _approach(self.toggle_v, tg, 14.0, dt)
                moving = True
            elif self.toggle_v != tg:
                self.toggle_v = tg
                moving = True
        if self.shine is not None:
            self.shine_t += dt
            self._shine()
        if moving or self._dirty:
            self._apply()

    def _shine(self):
        period = 3.4 if self.hov < 0.5 else 1.6
        t = self.shine_t % period
        dur = 0.65
        w, hh = self.w, self.h * 0.5
        if t > dur:
            self.shine.np.hide()
            return
        self.shine.np.show()
        k = ease_in_out(t / dur)
        bw = 0.11
        u = _lerp(-bw - 0.15, w + 0.15, k)
        x0, x1 = max(0.0, u), min(w, u + bw)
        if x1 - x0 < 0.002:
            self.shine.np.hide()
            return
        self.shine.set(x0, -hh, x1, hh, 0.0, _hgrad((1, 1, 1, 0.05), (1, 1, 1, 0.34)))

    def _apply(self):
        self._dirty = False
        h, p = self.hov, self.prs
        w, hh = self.w, self.h * 0.5
        c = 0.008
        if self.flat:
            lit = self.style == 'primary'
            body = _lerpc(WHITE, LIGHT, h) if lit else _lerpc(NAVY, NAVY_L, h)
            self.body.set(0, -hh, w, hh, 0.0, body)
            b = 0.0036
            self.border.set(-b, -hh - b, w + b, hh + b, 0.0, _lerpc(_alpha(MIST, 0.0 if lit else 0.55), GOLD, h))
            self.acc.set(0, -hh, 0.010 if lit else 0.010 * h, hh, 0.0, GOLD)
            sa = 0.0
            fg = NAVY if lit else WHITE
        elif self.style == 'primary':
            body = _lerpc(RED, (0.97, 0.16, 0.22, 1), h)
            self.body.set(0, -hh, w, hh, c, _vgrad(_bright(body, 1.06), _lerpc(body, RED_D, 0.30)))
            self.border.np.hide()
            sa = 0.34 + 0.14 * h
            fg = WHITE
            self.acc.set(w - 0.018, -hh, w, hh, 0.004, _vgrad(INK, INK))
            self.acc.np.setAlphaScale(0.0 + 0.9 * h)
        else:
            body = _lerpc(PAPER, WHITE, h)
            self.body.set(0, -hh, w, hh, c, _vgrad(body, _lerpc(body, LIGHT, 0.55)))
            hc = INK if self.style == 'danger' else RED
            b = 0.0032
            self.border.np.show()
            self.border.set(-b, -hh - b, w + b, hh + b, c + b, _lerpc(LINE, hc, h * 0.85))
            aw = 0.020 * h
            if aw > 0.0008:
                self.acc.np.show()
                self.acc.set(0, -hh, aw, hh, min(c, aw * 0.5), hc)
                self.acc.np.setAlphaScale(1.0)
            else:
                self.acc.np.hide()
            sa = 0.16 + 0.14 * h
            if self.style == 'danger':
                fg = _lerpc(INK2, RED, h)
            else:
                fg = _lerpc(INK, RED_D, h)
        so = 0.010 + 0.008 * h - 0.006 * p
        sp = 0.032
        self.shadow.set(-sp * 0.5 + so, -hh - sp * 0.5 - so * 1.3, w + sp * 0.5 + so, hh + sp * 0.5 - so * 1.3, sp,
                        (0.0, 0.01, 0.03, sa))
        self.label.setFg(fg)
        if self.align == 'left':
            self.label.setX(self.tx + 0.016 * h)
            if self.sub_txt is not None:
                self.sub_txt.setX(self.tx + 0.016 * h + self.ui._tw(self.label.getText(), self.ts) + 0.022)
                self.sub_txt.setFg(_lerpc(INK3, _alpha(RED_D, 0.8), h) if self.style != 'primary'
                                   else (1, 1, 1, 0.8))
        if self.play is not None:
            ax = self.play_x + 0.010 * h
            s = 0.021
            col = NAVY if self.flat else WHITE if self.style == 'primary' else _lerpc(INK, RED, h)
            self.play.set([(ax - s * 0.75, -s), (ax + s, 0), (ax - s * 0.75, s)], col)
        self.inner.setX(-w * 0.5 + (0.0 if self.flat else 0.012 * h))
        s = 1.0 - 0.03 * p
        self.vis.setScale(s)
        if self.sw is not None:
            v = self.toggle_v
            x0, y0, x1, y1 = self.sw_rect
            track, knob = self.sw
            tc = _lerpc(LIGHT2, RED, v)
            track.set(x0, y0, x1, y1, 0.006, _vgrad(_bright(tc, 0.94), tc))
            kw = (x1 - x0) * 0.46
            kx = _lerp(x0 + 0.005, x1 - 0.005 - kw, ease_in_out(v))
            knob.set(kx, y0 + 0.005, kx + kw, y1 - 0.005, 0.004, _lerpc(INK3, WHITE, v))

    def destroy(self):
        self.enabled = False
        try:
            self.btn.destroy()
        except Exception:
            pass
        self.np.removeNode()


class _Layer:
    def __init__(self, root, name):
        self.name = name
        self.np = root.attachNewNode(name)
        self.np.setTransparency(TransparencyAttrib.MAlpha)
        self.bg = self.np.attachNewNode('bg')
        self.a = {k: self.np.attachNewNode(k) for k in _ANCHORS}
        self.alpha = 0.0
        self.target = 0.0
        self.speed = 6.0
        self.buttons = []
        self.on_hidden = None
        self.fit = 0.0          # shrink the anchors' content on windows narrower than this aspect ratio
        self.np.stash()
        self.np.setAlphaScale(0)

    def place(self, L, R, T, B):
        xs = {'l': L, 'c': 0.0, 'r': R}
        ys = {'t': T, 'c': 0.0, 'b': B}
        fit = min(1.0, (R - L) / (2.0 * self.fit)) if self.fit else 1.0
        for k, n in self.a.items():
            if len(k) == 2:
                y, x = ys[k[0]], xs[k[1]]
            else:
                y, x = 0.0, xs[k]
            n.setPos(x, 0, y)
            n.setScale(fit)

    def show(self, speed=6.0):
        self.np.unstash()
        self.target = 1.0
        self.speed = speed
        self.on_hidden = None
        for b in self.buttons:
            b.set_enabled(True)

    def hide(self, speed=7.0, on_hidden=None, instant=False):
        self.target = 0.0
        self.speed = speed
        self.on_hidden = on_hidden
        for b in self.buttons:
            b.set_enabled(False)
        if instant:
            self.alpha = 0.0
            self._finish_hide()

    def _finish_hide(self):
        self.np.setAlphaScale(0)
        self.np.stash()
        cb, self.on_hidden = self.on_hidden, None
        if cb:
            cb()

    @property
    def visible(self):
        return self.target > 0.5

    def clear(self):
        for b in self.buttons:
            b.destroy()
        self.buttons = []
        for n in [self.bg] + list(self.a.values()):
            for c in n.getChildren():
                c.removeNode()

    def update(self, dt):
        if self.alpha <= 0.0 and self.target <= 0.0:
            return
        for b in self.buttons:
            b.update(dt)
        if self.alpha != self.target:
            step = self.speed * dt
            if self.target > self.alpha:
                self.alpha = min(self.target, self.alpha + step)
            else:
                self.alpha = max(self.target, self.alpha - step)
            self.np.setAlphaScale(ease_in_out(self.alpha))
            if self.alpha <= 0.0 and self.target <= 0.0:
                self._finish_hide()


class _Anim:
    def __init__(self, dur, fn, delay=0.0, ease=ease_out_cubic, done=None, owner=None, node=None):
        self.node = node
        self.dur = max(dur, 1e-4)
        self.fn = fn
        self.t = -delay
        self.ease = ease
        self.done = done
        self.owner = owner
        self.dead = False
        fn(ease(0.0) if ease else 0.0)

    def step(self, dt):
        if self.node is not None and self.node.isEmpty():
            return False
        self.t += dt
        if self.t < 0:
            return True
        k = _clamp(self.t / self.dur)
        self.fn(self.ease(k) if self.ease else k)
        if k >= 1.0:
            if self.done:
                self.done()
            return False
        return True
