"""UI part: layers, animation driver and shared drawing helpers."""
from collections import deque
from panda3d.core import CardMaker, Point3, TextNode, TransparencyAttrib
from direct.gui.OnscreenText import OnscreenText
from .textures import FS, SOFT_F, _textures
from .theme import (
    CONTROL_ROWS, GOLD, INK, PX, SK, TEAM, TEAM_D, VC, WHITE, _clamp, _on, ease_out_cubic)
from .widgets import Box, Poly, Slice9, _Anim, _Button, _Layer, _skew, _vgrad


# --------------------------------------------------------------------------------------------
# UI
# --------------------------------------------------------------------------------------------


class UIBase:
    def __init__(self, base, font, sound=None):
        self.base = base
        self.font = font
        self.sound = sound
        _textures()
        self.root = base.aspect2d.attachNewNode('ui-root')
        self.root.setBin('unsorted', 0)
        self.root.setDepthTest(False)
        self.root.setDepthWrite(False)
        self.root.setTwoSided(True)
        self.root.setTransparency(TransparencyAttrib.MAlpha)
        self._meas = TextNode('ui-measure')
        self._meas.setFont(font)
        self.L = {n: _Layer(self.root, n) for n in ('menu', 'hud', 'fx', 'pause', 'end')}
        self.L['hud'].fit = 1.6
        self.L['end'].fit = self.L['pause'].fit = 1.1
        self.L['fx'].show()
        self.L['fx'].alpha = 1.0
        self.L['fx'].np.setAlphaScale(1)
        self._anims = []
        self._time = 0.0
        self._last_place = None
        self.hud = None
        self.menu = None
        self.bug = None
        self._lows = []
        self._tags = {}
        self.log = deque(maxlen=4000)     # (event, args) -- read by tests/sim.py
        self._place()

    # ------------------------------------------------------------------ helpers
    def _play(self, name):
        if self.sound is not None:
            try:
                self.sound.play(name)
            except Exception:
                pass

    @staticmethod
    def _st(t, text):
        if getattr(t, '_ui_txt', None) != text:
            t._ui_txt = text
            t.setText(text)

    @staticmethod
    def _sf(t, col):
        col = tuple(round(c, 3) for c in col)
        if getattr(t, '_ui_fg', None) != col:
            t._ui_fg = col
            t.setFg(col)

    def _tw(self, text, scale):
        return self._meas.calcWidth(text) * scale

    def _text(self, parent, text, x, y, scale, fg=INK, align='left', shadow=None, center=False, italic=0.0):
        """OnscreenText. center=True puts the visual centre of CJK text on y.  italic=k puts the text
        into a sheared wrapper node at (x, y); the returned object then lives at the wrapper origin."""
        al = {'left': TextNode.ALeft, 'center': TextNode.ACenter, 'right': TextNode.ARight}[align]
        if center:
            y = y - scale * VC
        kw = {}
        if shadow:
            kw['shadow'] = shadow
            kw['shadowOffset'] = (0.05, 0.05)
        if italic:
            w = _skew(parent, italic, x, y + scale * VC, 'ital')
            return OnscreenText(parent=w, text=text, pos=(0, -scale * VC), scale=scale, fg=fg, align=al,
                                font=self.font, mayChange=True, **kw)
        return OnscreenText(parent=parent, text=text, pos=(x, y), scale=scale, fg=fg, align=al,
                            font=self.font, mayChange=True, **kw)

    def _rect(self, parent, x0, y0, x1, y1, col, c=0.006, kind='sharp'):
        T = _textures()
        s = Slice9(parent, T[kind], FS if kind == 'sharp' else SOFT_F)
        s.set(x0, y0, x1, y1, c, col)
        return s

    # ---- broadcast package: panels are laid out in 1080p design pixels inside a _px node
    @staticmethod
    def _px(parent, name, x=0.0, z=0.0, k=1.0):
        n = parent.attachNewNode(name)
        n.setPos(x, 0, z)
        n.setScale(PX * k)
        n.setTransparency(TransparencyAttrib.MAlpha)
        return n

    def _label(self, parent, text, x, y, scale, fg=WHITE, align='left'):
        """Text that never changes, as plain geometry that _bake can merge (y = visual centre)."""
        self._meas.setText(text)
        self._meas.setTextColor(*fg)
        self._meas.setAlign({'left': TextNode.ALeft, 'center': TextNode.ACenter, 'right': TextNode.ARight}[align])
        n = parent.attachNewNode(self._meas.generate(), 1)     # sort 1: _bake keeps text above the boxes
        self._meas.clearText()
        n.setPos(x, 0, y - scale * VC)
        n.setScale(scale)
        return n

    @staticmethod
    def _bake(node):
        """Merge a finished static group (boxes below, labels above) into as few Geoms as possible.
        Never call it on a node that is being animated: its current alpha and offset would be baked in."""
        node.flattenStrong()
        return node

    @staticmethod
    def _clip(node, x0, y0, x1, y1):
        node.setScissor(Point3(x0, 0, y0), Point3(max(x1, x0 + 0.01), 0, max(y1, y0 + 0.01)))

    def _mark(self, parent, x, y, h, col=GOLD):
        """Event mark: three rising vanes of a feather, left edge at x, centred on y. Returns its width."""
        w = h * 0.20
        for i in range(3):
            x0, top = x + i * w * 1.55, h * (0.18 + 0.16 * i)
            lean = (top + h * 0.5) * 0.28
            Poly(parent, 4).set([(x0, y - h * 0.5), (x0 + w, y - h * 0.5), (x0 + w + lean, y + top),
                                 (x0 + lean, y + top)], col)
        return w * 4.1 + h * 0.28

    def _emblem(self, parent, side, x0, y0, s):
        """Square team badge: P = red with two rising chevrons, A = blue with a split diamond."""
        Box(parent, x0, y0, x0 + s, y0 + s, _vgrad(TEAM[side], TEAM_D[side]))
        cx, cy = x0 + s * 0.5, y0 + s * 0.5
        if side == 'P':
            for dy, a in ((-0.17, 0.62), (0.05, 1.0)):
                for d in (-1, 1):
                    x, y, t = d * s * 0.24, cy + dy * s, s * 0.13
                    Poly(parent, 4).set([(cx, y + s * 0.18), (cx + x, y), (cx + x, y - t), (cx, y + s * 0.18 - t)],
                                        (1, 1, 1, a))
        else:
            g, r = s * 0.03, s * 0.27
            for d, a in ((-1, 0.62), (1, 1.0)):
                Poly(parent, 3).set([(cx + d * g, cy - r), (cx + d * (g + r * 0.8), cy), (cx + d * g, cy + r)],
                                    (1, 1, 1, a))

    def _anim(self, dur, fn, delay=0.0, ease=ease_out_cubic, done=None, owner=None, node=None):
        a = _Anim(dur, fn, delay, ease, done, owner, node)
        self._anims.append(a)
        return a

    def _kill_anims(self, owner):
        for a in self._anims:
            if a.owner == owner:
                a.dead = True
        self._anims = [a for a in self._anims if not a.dead]

    def _button(self, layer, parent, *args, **kw):
        b = _Button(self, parent, *args, **kw)
        self.L[layer].buttons.append(b)
        if not self.L[layer].visible:
            b.set_enabled(False)
        return b

    def _place(self):
        b = self.base
        try:
            L, R, T, B = b.a2dLeft, b.a2dRight, b.a2dTop, b.a2dBottom
        except AttributeError:
            ar = b.getAspectRatio() if b.win else 16 / 9.0
            L, R, T, B = (-ar, ar, 1.0, -1.0) if ar >= 1 else (-1.0, 1.0, 1 / ar, -1 / ar)
        key = (L, R, T, B)
        if key == self._last_place:
            return
        self._last_place = key
        for layer in self.L.values():
            layer.place(L, R, T, B)

    def _quad(self, parent, tex, x0, y0, x1, y1, col=(1, 1, 1, 1)):
        cm = CardMaker('q')
        cm.setFrame(x0, x1, y0, y1)
        np_ = parent.attachNewNode(cm.generate())
        np_.setTexture(tex)
        np_.setTransparency(TransparencyAttrib.MAlpha)
        np_.setColor(*col)
        return np_

    def _glow(self, parent, x, y, w, h, col):
        s = Slice9(parent, _textures()['soft'], SOFT_F)
        s.set(x - w * 0.5, y - h * 0.5, x + w * 0.5, y + h * 0.5, min(w, h) * 0.5, col)
        return s

    def _chip(self, parent, x, y, text, bg, fg=None, scale=0.024, padx=0.016, h=None, align='left', k=SK,
              italic=0.0):
        """Small slanted label chip. x = left edge (or right edge if align='right', centre if 'center').
        Returns (node, width)."""
        n = parent.attachNewNode('chip')
        tw = self._tw(text, scale)
        w = tw + padx * 2
        h = h or scale * 1.55
        x0 = {'left': x, 'right': x - w, 'center': x - w * 0.5}[align]
        sk = _skew(n, k, 0, y)
        self._rect(sk, x0, -h * 0.5, x0 + w, h * 0.5, bg, c=0.004)
        self._text(n, text, x0 + w * 0.5, y, scale, fg=fg or _on(bg), align='center', center=True, italic=italic)
        return n, w

    def _keycap(self, parent, x, y, label, s=1.0):
        """Ink keycap (slanted) with its left edge at x, centred on y. Returns its width."""
        h = 0.052 * s
        ts = 0.030 * s if len(label) > 1 else 0.034 * s
        w = max(h * 1.05, self._tw(label, ts) + 0.032 * s)
        sk = _skew(parent, SK * 0.8, 0, y)
        self._rect(sk, x, -h * 0.5 - 0.007 * s, x + w, h * 0.5 - 0.004 * s, (0.0, 0.0, 0.0, 0.85), c=0.006 * s)
        self._rect(sk, x, -h * 0.5, x + w, h * 0.5, _vgrad((0.20, 0.22, 0.27, 1), INK), c=0.006 * s)
        self._rect(sk, x + 0.004 * s, h * 0.5 - 0.006 * s, x + w - 0.004 * s, h * 0.5 - 0.003 * s,
                   (1, 1, 1, 0.16), c=0.0)
        self._text(parent, label, x + w * 0.5, y, ts, fg=WHITE, align='center', center=True)
        return w

    def _controls_rows(self, parent, x0, ytop, s=1.0, desc_col=INK, rows=CONTROL_ROWS, dx=0.30, sp=0.078,
                       ds=0.038, band_w=None):
        y = ytop
        for i, (keys, desc) in enumerate(rows):
            if band_w and i % 2 == 0:
                self._rect(parent, x0 - 0.02, y - sp * 0.5, x0 - 0.02 + band_w, y + sp * 0.5, (0.0, 0.02, 0.06, 0.035),
                           c=0.0)
            kx = x0
            for k in keys:
                kx += self._keycap(parent, kx, y, k, s) + 0.010 * s
            self._text(parent, desc, x0 + dx, y, ds, fg=desc_col, center=True)
            y -= sp
        return y

    # ================================================================== update
    def update(self, dt):
        try:
            dt = float(dt)
        except Exception:
            dt = 0.016
        if dt != dt:
            dt = 0.016
        dt = _clamp(dt, 0.0, 0.1)
        self._time += dt
        self._place()
        paused = self.L['pause'].visible          # match graphics freeze with the match
        stepping, self._anims = self._anims, []
        alive = []
        for a in stepping:
            if a.dead:
                continue
            if paused and a.owner != 'pause':
                alive.append(a)
                continue
            try:
                if a.step(dt):
                    alive.append(a)
            except Exception:
                a.dead = True
        self._anims = [a for a in alive if not a.dead] + self._anims
        for layer in self.L.values():
            layer.update(dt)
        if self.hud is not None and self.L['hud'].alpha > 0 and not paused:
            self._update_hud(dt)
        if self.menu is not None:
            self._update_menu(dt)

    # ================================================================== teardown
    def destroy_all(self):
        self._anims = []
        for L in self.L.values():
            L.clear()
        self.root.removeNode()
        self.hud = None
        self.menu = None
        self.bug = None
        self._lows = []
        self._tags = {}
        self.L = {}
