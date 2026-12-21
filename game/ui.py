"""User interface for 极速羽球 3D (SMASH COURT) -- bright sports-poster style.

Pure Panda3D / DirectGUI.  Every card, slanted block, stripe and icon is generated at runtime
(PNMImage textures, cached per process) and drawn as small dynamic quads, so nothing needs image
files and edges stay crisp at any resolution:

  * 'sharp'  - rounded-rect alpha mask with a 1px anti-aliased edge and a tiny corner radius.  Drawn
               as a 9-slice quad it gives razor edges; drawn inside a *sheared* node it becomes the
               house-style slanted ("斜切") block with anti-aliased diagonal edges, no MSAA needed.
  * 'soft'   - radial falloff for drop shadows / glows.
  * 'stripe' - tileable 45deg stripes, scrolled through stamina fills.
  * 'shuttle'- shuttlecock icon.

Text is never drawn sheared except headline numbers / titles, which are put in a sheared node to
get a fake italic.

Layering: everything lives under one root in aspect2d with an explicit 'unsorted' cull bin so draw
order == scene-graph order.  Each screen (menu / hud / fx / pause / end) is a layer with its own
anchor nodes (tl, tc, tr, l, c, r, bl, bc, br) re-placed from base.a2dLeft/Right/Top/Bottom whenever
they change, so the UI follows window resizes and any aspect ratio.
"""
import colorsys
import math
import os
from collections import deque

from panda3d.core import (PNMImage, Texture, SamplerState, NodePath, TextNode, TransparencyAttrib,
                          GeomVertexFormat, GeomVertexData, GeomVertexWriter, Geom, GeomTriangles,
                          GeomNode, CardMaker, DynamicTextFont, Filename, TextureStage)
from direct.gui.DirectGui import DirectButton, DGG
from direct.gui.OnscreenText import OnscreenText

# --------------------------------------------------------------------------------------------
# palette  (bright poster: paper white, team red / computer blue, ink, a volt-yellow pop)
# --------------------------------------------------------------------------------------------
RED = (0.90, 0.09, 0.17, 1.0)
RED_D = (0.64, 0.03, 0.10, 1.0)
RED_L = (1.00, 0.30, 0.34, 1.0)
RED_T = (1.00, 0.86, 0.86, 1.0)     # red tint for warnings on paper
BLUE = (0.07, 0.36, 0.88, 1.0)
BLUE_D = (0.03, 0.19, 0.56, 1.0)
BLUE_L = (0.36, 0.62, 1.00, 1.0)
ORANGE = (0.98, 0.50, 0.06, 1.0)
VOLT = (1.00, 0.84, 0.05, 1.0)
INK = (0.075, 0.08, 0.11, 1.0)
INK2 = (0.27, 0.30, 0.35, 1.0)
INK3 = (0.52, 0.55, 0.60, 1.0)
INK4 = (0.70, 0.72, 0.76, 1.0)
WHITE = (1.0, 1.0, 1.0, 1.0)
PAPER = (0.985, 0.985, 0.980, 1.0)
LIGHT = (0.925, 0.930, 0.940, 1.0)
LIGHT2 = (0.88, 0.89, 0.905, 1.0)
LINE = (0.82, 0.83, 0.855, 1.0)
GOLD = VOLT                         # kept for backwards compatibility
TXT = INK

SK = 0.21       # house slant: x shift per unit of height (~12 deg)
VC = 0.34       # baseline offset (fraction of text scale) that visually centres CJK text on a line

VIEWS = ['第三人称', '第一人称']
MODES = ['单打', '双打']
CONTROL_ROWS = [
    (['W', 'A', 'S', 'D'], '移动'),
    (['Shift'], '冲刺（消耗耐力）'),
    (['Ctrl'], '鱼跃救球（低球扑救，耗耐力）'),
    (['J'], '高远球 / 挑球'),
    (['K'], '杀球（按住蓄力，职业球速）'),
    (['L'], '吊球 / 放网'),
    (['I'], '平抽'),
    (['空格'], '跳杀（按住蓄力）'),
    (['A', 'D'], '挥拍时点按：落点打左 / 右'),
    (['W', 'S'], '挥拍时点按：落点打深 / 短'),
    (['H'], '落点提示 开 / 关'),
    (['V'], '切换 第一 / 第三人称视角'),
    (['M'], '菜单中切换 单打 / 双打'),
    (['F1'], '显示 / 隐藏操作说明'),
    (['Esc'], '暂停'),
]
CONTROL_NOTE = '正手 / 反手根据球的位置自动选择'
CONTROL_ROWS_COMPACT = [
    (['W', 'A', 'S', 'D'], '移动'),
    (['Shift'], '冲刺（耗耐力）'),
    (['Ctrl'], '鱼跃救球'),
    (['J'], '高远球 / 挑球'),
    (['K'], '杀球（按住蓄力）'),
    (['L'], '吊球 / 放网'),
    (['I'], '平抽'),
    (['空格'], '跳杀（同样可蓄力）'),
    (['A', 'D', 'W', 'S'], '挥拍时点按：选落点'),
    (['H'], '落点提示'),
    (['V'], '切换视角'),
    (['M'], '菜单：单打 / 双打'),
    (['Esc'], '暂停'),
]

DIFF_DESC = {
    '简单': 'AI 反应较慢，回球以稳为主',
    '普通': 'AI 攻守均衡，适合大多数玩家',
    '困难': 'AI 反应迅速，进攻凶狠',
    '自适应': 'AI 会根据比分动态调整，保持势均力敌',
}
DIFFS = ['简单', '普通', '困难', '自适应']
FORMATS = ['11分 · 一局', '21分 · 一局', '21分 · 三局两胜']

EVENT_NAME = 'FEATHER CUP 2026'
EVENT_SUB = '男子单打'


# --------------------------------------------------------------------------------------------
# small math helpers
# --------------------------------------------------------------------------------------------
def _clamp(v, a=0.0, b=1.0):
    return a if v < a else (b if v > b else v)


def _lerp(a, b, t):
    return a + (b - a) * t


def _lerpc(c1, c2, t):
    return tuple(c1[i] + (c2[i] - c1[i]) * t for i in range(4))


def _alpha(c, a):
    return (c[0], c[1], c[2], c[3] * a)


def _bright(c, k):
    return (min(1.0, c[0] * k), min(1.0, c[1] * k), min(1.0, c[2] * k), c[3])


def _c4(c):
    c = tuple(c)
    return c + (1.0,) * (4 - len(c))


def _lum(c):
    return 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]


def ease_out_cubic(t):
    t = _clamp(t)
    return 1 - (1 - t) ** 3


def ease_in_cubic(t):
    t = _clamp(t)
    return t * t * t


def ease_in_out(t):
    t = _clamp(t)
    return t * t * (3 - 2 * t)


def ease_out_back(t, s=1.9):
    t = _clamp(t) - 1
    return t * t * ((s + 1) * t + s) + 1


def _approach(v, target, rate, dt):
    return v + (target - v) * min(1.0, rate * dt)


def _team(color):
    """Map an arbitrary (dark-UI era) colour onto the poster palette: 'P' red / 'A' blue / 'N' ink."""
    c = _c4(color)
    h, s, v = colorsys.rgb_to_hsv(c[0], c[1], c[2])
    if s < 0.22:
        return 'N'
    if 0.45 <= h <= 0.75:
        return 'A'
    return 'P'


def _vivid(color, heavy=False):
    """A saturated, mid-value version of `color` that reads on white paper (or carries white text)."""
    c = _c4(color)
    h, s, v = colorsys.rgb_to_hsv(c[0], c[1], c[2])
    if s < 0.22:
        return INK
    if heavy and (h < 0.075 or h > 0.93):
        return RED
    if 0.52 <= h <= 0.70:
        return BLUE
    if 0.40 <= h < 0.52:            # teal / cyan family -> deep teal
        r, g, b = colorsys.hsv_to_rgb(h, max(s, 0.85), 0.72)
        return (r, g, b, 1.0)
    if 0.10 <= h < 0.18:            # yellow / amber -> volt
        return (0.99, 0.74, 0.02, 1.0)
    r, g, b = colorsys.hsv_to_rgb(h, max(s, 0.86), _clamp(v, 0.80, 0.95))
    return (r, g, b, 1.0)


def _on(col):
    """Readable text colour on a filled block of colour `col`."""
    return INK if _lum(col) > 0.62 else WHITE


# --------------------------------------------------------------------------------------------
# font
# --------------------------------------------------------------------------------------------
def load_font(loader):
    """Try Windows CJK fonts (bold first), then Linux Noto CJK, then Panda's default font."""
    cands = [
        ('C:/Windows/Fonts/msyhbd.ttc', 0),
        ('C:/Windows/Fonts/msyh.ttc', 0),
        ('C:/Windows/Fonts/simhei.ttf', 0),
        ('C:/Windows/Fonts/simsun.ttc', 0),
        # Noto CJK .ttc face order is JP, KR, SC, TC, HK -> face 2 = Simplified Chinese
        ('/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc', 2),
        ('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 2),
    ]
    font = None
    for path, face in cands:
        if not os.path.exists(path):
            continue
        try:
            f = DynamicTextFont(Filename.fromOsSpecific(path), face)
            if f.isValid():
                font = f
                break
        except Exception:
            pass
        try:
            f = loader.loadFont(Filename.fromOsSpecific(path).getFullpath())
            if f is not None and f.isValid():
                font = f
                break
        except Exception:
            pass
    if font is None:
        font = TextNode.getDefaultFont()
    try:
        font.setPixelsPerUnit(72)
        font.setPageSize(1024, 1024)
        font.setMinfilter(SamplerState.FT_linear)
        font.setMagfilter(SamplerState.FT_linear)
    except Exception:
        pass
    return font


# --------------------------------------------------------------------------------------------
# runtime textures (cached per process)
# --------------------------------------------------------------------------------------------
_TEX = {}
SHARP_S = 64
SHARP_R = 5.0
FS = 8.0 / SHARP_S          # 9-slice corner fraction of the 'sharp' texture
SOFT_F = 0.5


def _sd_rrect(px, py, w, h, r):
    qx = abs(px - w * 0.5) - (w * 0.5 - r)
    qy = abs(py - h * 0.5) - (h * 0.5 - r)
    out = math.hypot(max(qx, 0.0), max(qy, 0.0))
    ins = min(max(qx, qy), 0.0)
    return out + ins - r


def _to_tex(img, name, repeat=False, mip=True):
    t = Texture(name)
    t.load(img)
    t.setMinfilter(SamplerState.FT_linear_mipmap_linear if mip else SamplerState.FT_linear)
    t.setMagfilter(SamplerState.FT_linear)
    wm = SamplerState.WM_repeat if repeat else SamplerState.WM_clamp
    t.setWrapU(wm)
    t.setWrapV(wm)
    t.setAnisotropicDegree(2)
    return t


def _textures():
    if _TEX:
        return _TEX
    # crisp rect mask: 1px AA edge, small corner radius
    S = SHARP_S
    sharp = PNMImage(S, S, 4)
    sharp.fill(1, 1, 1)
    for y in range(S):
        for x in range(S):
            d = _sd_rrect(x + 0.5, y + 0.5, S, S, SHARP_R)
            sharp.setAlpha(x, y, _clamp(0.5 - d))
    _TEX['sharp'] = _to_tex(sharp, 'ui_sharp', mip=False)

    # soft radial falloff (shadows / glows)
    N = 64
    soft = PNMImage(N, N, 4)
    soft.fill(1, 1, 1)
    for y in range(N):
        for x in range(N):
            dist = math.hypot(x + 0.5 - N * 0.5, y + 0.5 - N * 0.5) / (N * 0.5)
            s = 1.0 - ease_in_out(_clamp(dist))
            soft.setAlpha(x, y, s * s)
    _TEX['soft'] = _to_tex(soft, 'ui_soft')

    # 45deg stripes (tileable), white on transparent
    P = 32
    st = PNMImage(P, P, 4)
    st.fill(1, 1, 1)
    for y in range(P):
        for x in range(P):
            u = ((x + y) % P) / float(P)          # 0..1 along the diagonal period
            d = abs(u - 0.5) * P - P * 0.22       # stripe half-width ~22% of period
            st.setAlpha(x, y, _clamp(0.5 - d))
    _TEX['stripe'] = _to_tex(st, 'ui_stripe', repeat=True)

    # shuttlecock icon (white, tinted at use)
    N = 64
    sh = PNMImage(N, N, 4)
    sh.fill(1, 1, 1)
    sh.alphaFill(0)
    for y in range(N):
        for x in range(N):
            px, py = x + 0.5, y + 0.5
            a = 0.0
            dc = math.hypot(px - 32, py - 50) - 9.5
            a = max(a, _clamp(0.5 - dc))
            if 5 <= py <= 45:
                t = (py - 5) / 40.0
                half = _lerp(24, 8, t)
                ed = abs(px - 32) - half
                sa = _clamp(0.5 - ed)
                rib = 0.75 + 0.25 * abs(math.cos((px - 32) / max(half, 1) * 3.2))
                band = 1.0 if abs(py - 30) > 2.0 else 0.55
                top = _clamp((py - 5) * 1.5)
                a = max(a, sa * 0.95 * rib * band * top)
            sh.setXelA(x, y, 1, 1, 1, a)
    _TEX['shuttle'] = _to_tex(sh, 'ui_shuttle')
    return _TEX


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


class TexQuad:
    """Quad whose UVs follow its world coordinates (for tiling textures such as stripes)."""

    def __init__(self, parent, tex, period=0.04, name='tq'):
        fmt = GeomVertexFormat.getV3c4t2()
        vd = GeomVertexData(name, fmt, Geom.UHDynamic)
        vd.setNumRows(4)
        prim = GeomTriangles(Geom.UHStatic)
        prim.addVertices(0, 1, 2)
        prim.addVertices(0, 2, 3)
        g = Geom(vd)
        g.addPrimitive(prim)
        gn = GeomNode(name)
        gn.addGeom(g)
        self.np = parent.attachNewNode(gn)
        self.np.setTexture(tex)
        self.np.setTransparency(TransparencyAttrib.MAlpha)
        self.period = period
        self._key = None

    def set(self, x0, y0, x1, y1, col):
        key = (x0, y0, x1, y1, col)
        if key == self._key:
            return
        self._key = key
        p = self.period
        vd = self.np.node().modifyGeom(0).modifyVertexData()
        vw = GeomVertexWriter(vd, 'vertex')
        cw = GeomVertexWriter(vd, 'color')
        tw = GeomVertexWriter(vd, 'texcoord')
        for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
            vw.setData3(x, 0, y)
            cw.setData4(*col)
            tw.setData2(x / p, y / p)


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
    hover), 'danger' (white card, ink accent, red label on hover)."""

    def __init__(self, ui, parent, x, y, w, h, text, command, style='normal', value=None,
                 toggle=None, text_scale=None, align='left', sub=None, arrow=None):
        self.ui = ui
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
        sk = _skew(inner, SK)
        self.sk = sk
        self.shadow = Slice9(sk, T['soft'], SOFT_F)
        self.border = Slice9(sk, T['sharp'], FS)
        self.body = Slice9(sk, T['sharp'], FS)
        self.acc = Slice9(sk, T['sharp'], FS)
        self.shine = Slice9(sk, T['sharp'], FS) if primary else None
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
        if self.style == 'primary':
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
            col = WHITE if self.style == 'primary' else _lerpc(INK, RED, h)
            self.play.set([(ax - s * 0.75, -s), (ax + s, 0), (ax - s * 0.75, s)], col)
        self.inner.setX(-w * 0.5 + 0.012 * h)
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


# --------------------------------------------------------------------------------------------
# layers / animation plumbing
# --------------------------------------------------------------------------------------------
_ANCHORS = ('tl', 'tc', 'tr', 'l', 'c', 'r', 'bl', 'bc', 'br')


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
        self.np.stash()
        self.np.setAlphaScale(0)

    def place(self, L, R, T, B):
        xs = {'l': L, 'c': 0.0, 'r': R}
        ys = {'t': T, 'c': 0.0, 'b': B}
        for k, n in self.a.items():
            if len(k) == 2:
                y, x = ys[k[0]], xs[k[1]]
            else:
                y, x = 0.0, xs[k]
            n.setPos(x, 0, y)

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


# --------------------------------------------------------------------------------------------
# UI
# --------------------------------------------------------------------------------------------
class UI:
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
        self.L['fx'].show()
        self.L['fx'].alpha = 1.0
        self.L['fx'].np.setAlphaScale(1)
        self._anims = []
        self._time = 0.0
        self._last_place = None
        self.hud = None
        self.menu = None
        self._banner = None
        self._banner_anim = None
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

    def _shadow(self, parent, x0, y0, x1, y1, a=0.28, off=(0.010, -0.016), sp=0.04):
        return self._rect(parent, x0 - sp * 0.5 + off[0], y0 - sp * 0.5 + off[1], x1 + sp * 0.5 + off[0],
                          y1 + sp * 0.5 + off[1], (0.0, 0.01, 0.03, a), c=sp, kind='soft')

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
        stepping, self._anims = self._anims, []
        alive = []
        for a in stepping:
            if a.dead:
                continue
            try:
                if a.step(dt):
                    alive.append(a)
            except Exception:
                a.dead = True
        self._anims = [a for a in alive if not a.dead] + self._anims
        for layer in self.L.values():
            layer.update(dt)
        if self.hud is not None and self.L['hud'].alpha > 0:
            self._update_hud(dt)
        if self.menu is not None:
            self._update_menu(dt)

    # ================================================================== menu
    def show_menu(self, settings, on_start, on_quit, on_change):
        L = self.L['menu']
        self._kill_anims('menu')
        L.clear()
        self.settings = dict(settings)
        self._on_change = on_change
        tl = L.a['tl']
        m = self.menu = {}
        T = _textures()

        # ---- paper backdrop (absolute coords, re-placed on resize)
        paper = L.bg.attachNewNode('paper')
        m['paper'] = paper
        m['p_shadow'] = Poly(paper, 4)
        m['p_body'] = Poly(paper, 4)
        m['p_mark'] = paper.attachNewNode('mark')
        m['p_red'] = Poly(paper, 4)
        m['p_blue'] = Poly(paper, 4)
        m['p_ink'] = Poly(paper, 4)
        m['p_vig'] = Slice9(L.bg, T['sharp'], FS)
        self._menu_place_bg()

        MX = 0.12
        # ---- title block
        title_n = tl.attachNewNode('title')
        m['title'] = title_n
        zc = -0.275
        sk = _skew(title_n, SK, 0, zc)
        y0, y1 = -0.155, 0.155
        self._rect(sk, -0.5, y0 - 0.022, 1.52, y1 - 0.022, (0.0, 0.01, 0.03, 0.22), c=0.0)
        blk = sk.attachNewNode('blk')
        m['t_blk'] = blk
        self._rect(blk, -0.5, y0, 1.50, y1, _vgrad(_bright(RED, 1.04), _lerpc(RED, RED_D, 0.35)), c=0.0)
        self._rect(blk, 1.30, y0, 1.50, y1, _hgrad(_alpha(RED_D, 0.0), _alpha(RED_D, 0.65)), c=0.0)
        # stripes under the block
        self._rect(sk, -0.5, y0 - 0.050, 1.12, y0 - 0.030, INK, c=0.0)
        self._rect(sk, 1.16, y0 - 0.050, 1.34, y0 - 0.030, BLUE, c=0.0)
        self._rect(sk, 1.37, y0 - 0.050, 1.42, y0 - 0.030, BLUE, c=0.0)
        ts = 0.158
        t1 = '极速羽球'
        w1 = self._tw(t1, ts)
        self._text(title_n, t1, MX, zc - 0.004, ts, fg=WHITE, center=True, italic=SK * 0.85,
                   shadow=(0.35, 0.0, 0.03, 0.35))
        cx0 = MX + w1 + 0.045
        w3 = self._tw('3D', 0.118) + 0.05
        chip = _skew(title_n, SK, 0, zc)
        self._rect(chip, cx0, -0.075, cx0 + w3, 0.075, WHITE, c=0.006)
        self._text(title_n, '3D', cx0 + w3 * 0.5, zc - 0.002, 0.118, fg=RED, align='center', center=True,
                   italic=SK * 0.85)
        ic = title_n.attachNewNode('icon')
        ic.setPos(min(1.36, cx0 + w3 + 0.16), 0, zc + 0.01)
        ic.setR(32)
        self._quad(ic, T['shuttle'], -0.062, -0.062, 0.062, 0.062, (1, 1, 1, 0.95))
        self._text(title_n, EVENT_NAME + '   ·   OFFICIAL GAME', MX, -0.082, 0.024, fg=INK2, center=True)
        sc_x = MX
        self._text(title_n, 'S M A S H    C O U R T', sc_x, -0.522, 0.030, fg=RED, center=True, italic=SK * 0.6)
        sw = self._tw('S M A S H    C O U R T', 0.030)
        self._rect(title_n, sc_x + sw + 0.03, -0.537, sc_x + sw + 0.034, -0.507, INK4, c=0.0)
        self._text(title_n, '单打 / 双打 · 与电脑一决高下', sc_x + sw + 0.064, -0.522, 0.030, fg=INK2, center=True)

        # ---- button column
        col = tl.attachNewNode('col')
        col.setTransparency(TransparencyAttrib.MAlpha)
        m['col'] = col
        BW, BH = 0.86, 0.084
        btns = []
        btns.append(self._button('menu', col, MX, -0.665, BW, 0.112, '开始比赛', on_start, style='primary',
                                 sub='START MATCH'))
        m['b_mode'] = self._button('menu', col, MX, -0.805, BW, BH, '模式', self._cycle_mode,
                                   value=self.settings.get('mode', MODES[0]), sub='MODE')
        btns.append(m['b_mode'])
        m['b_diff'] = self._button('menu', col, MX, -0.907, BW, BH, '难度', self._cycle_diff,
                                   value=self.settings.get('difficulty', '普通'), sub='DIFFICULTY')
        btns.append(m['b_diff'])
        m['diff_desc'] = self._text(col, '', MX + 0.04, -0.979, 0.028, fg=INK2, center=True)
        m['diff_dot'] = _skew(col, SK, 0, -0.979)
        self._rect(m['diff_dot'], MX + 0.012, -0.011, MX + 0.024, 0.011, RED, c=0.002)
        m['b_fmt'] = self._button('menu', col, MX, -1.049, BW, BH, '赛制', self._cycle_fmt,
                                  value=self.settings.get('format', FORMATS[1]), sub='FORMAT')
        btns.append(m['b_fmt'])
        m['b_view'] = self._button('menu', col, MX, -1.151, BW, BH, '视角', self._cycle_view,
                                   value=self.settings.get('view', VIEWS[0]), sub='CAMERA')
        btns.append(m['b_view'])
        m['b_hint'] = self._button('menu', col, MX, -1.253, BW, BH, '落点提示', self._toggle_hint,
                                   toggle=bool(self.settings.get('hint', True)), sub='LANDING HINT')
        btns.append(m['b_hint'])
        m['b_fs'] = self._button('menu', col, MX, -1.355, BW, BH, '全屏', self._toggle_fs,
                                 toggle=bool(self.settings.get('fullscreen', False)), sub='FULLSCREEN')
        btns.append(m['b_fs'])
        btns.append(self._button('menu', col, MX, -1.457, BW, BH, '操作说明', self._open_controls, sub='CONTROLS',
                                 arrow=True))
        btns.append(self._button('menu', col, MX, -1.559, BW, BH, '退出游戏', on_quit, style='danger', sub='QUIT'))
        m['btns'] = btns
        self._set_diff_desc()

        foot = col.attachNewNode('foot')
        _n, cw1 = self._chip(foot, MX, -1.895, 'F1', INK, scale=0.022)
        fx = MX + cw1 + 0.016
        self._text(foot, '游戏中随时查看操作说明', fx, -1.895, 0.026, fg=INK3, center=True)
        fx += self._tw('游戏中随时查看操作说明', 0.026) + 0.045
        _n, cw2 = self._chip(foot, fx, -1.895, 'Esc', INK, scale=0.022)
        self._text(foot, '暂停', fx + cw2 + 0.016, -1.895, 0.026, fg=INK3, center=True)
        m['foot'] = foot

        # ---- controls panel (hidden until 操作说明)
        cp = tl.attachNewNode('ctrl')
        cp.setTransparency(TransparencyAttrib.MAlpha)
        m['ctrl'] = cp
        px0, py1 = MX, -0.62
        pw = 0.98
        rsp_m = 0.066
        rows_h = rsp_m * len(CONTROL_ROWS)
        ph = 0.125 + rows_h + 0.15
        py0 = py1 - ph
        Card(cp, px0, py0, px0 + pw, py1, col=PAPER, shadow=0.30, border=LINE, c=0.008)
        hs = _skew(cp, SK, 0, py1 - 0.048)
        self._rect(hs, px0 - 0.02, -0.048, px0 + pw * 0.62, 0.048, INK, c=0.0)
        self._rect(hs, px0 + pw * 0.62 + 0.012, -0.048, px0 + pw * 0.62 + 0.05, 0.048, RED, c=0.0)
        self._text(cp, '操作说明', px0 + 0.05, py1 - 0.048, 0.046, fg=WHITE, center=True)
        self._text(cp, 'CONTROLS', px0 + 0.05 + self._tw('操作说明', 0.046) + 0.024, py1 - 0.050, 0.024,
                   fg=RED_L, center=True, italic=SK * 0.6)
        self._controls_rows(cp, px0 + 0.05, py1 - 0.16, 0.92, INK, sp=rsp_m, ds=0.033, dx=0.30,
                            band_w=pw - 0.06)
        self._text(cp, '注：' + CONTROL_NOTE, px0 + 0.05, py0 + 0.075, 0.028, fg=INK2, center=True)
        m['b_back'] = self._button('menu', cp, px0 + pw - 0.05 - 0.24, py0 + 0.075, 0.24, 0.072, '返回',
                                   self._close_controls, align='center')
        cp.stash()
        m['ctrl_open'] = False
        m['b_back'].set_enabled(False)

        L.show(speed=4.0)
        # entrance: paper sweeps in, title block slashes across, buttons stagger
        self._anim(0.55, lambda t: paper.setX(-1.6 * (1 - t)), owner='menu')
        self._anim(0.5, lambda t: (blk.setX(-1.8 * (1 - t)), blk.setSx(_lerp(0.6, 1.0, t))), delay=0.05,
                   owner='menu', ease=lambda k: ease_out_back(k, 1.2))
        title_n.setTransparency(TransparencyAttrib.MAlpha)
        self._anim(0.5, lambda t: title_n.setAlphaScale(t), owner='menu')
        for i, b in enumerate(btns):
            node = b.np
            x0 = node.getX()
            node.setTransparency(TransparencyAttrib.MAlpha)
            self._anim(0.42, (lambda n, xx: (lambda t: (n.setX(xx - 0.22 * (1 - t)), n.setAlphaScale(t))))(node, x0),
                       delay=0.16 + i * 0.045, owner='menu')

    def _menu_place_bg(self):
        m = self.menu
        if not m:
            return
        L, R, T, B = self._last_place or (-16 / 9.0, 16 / 9.0, 1, -1)
        H = T - B
        pw = 1.10
        slope = 0.155
        xb = L + pw                    # paper right edge at the bottom
        xt = xb + slope * H            # ... at the top
        ink = (0.0, 0.01, 0.03)
        m['p_shadow'].set([(xb, B), (xb + 0.10, B), (xt + 0.10, T), (xt, T)],
                          [ink + (0.30,), ink + (0.0,), ink + (0.0,), ink + (0.30,)])
        top = (1.0, 1.0, 1.0, 0.975)
        bot = (0.925, 0.93, 0.945, 0.975)
        m['p_body'].set([(L, B), (xb, B), (xt, T), (L, T)], [bot, bot, top, top])
        o1, o2 = 0.030, 0.056
        m['p_red'].set([(xb + o1, B), (xb + o2, B), (xt + o2, T), (xt + o1, T)], RED)
        hb = B + H * 0.58
        o3, o4 = 0.075, 0.087
        m['p_blue'].set([(xb + o3, B), (xb + o4, B), (xb + o4 + slope * (hb - B), hb), (xb + o3 + slope * (hb - B), hb)],
                        BLUE)
        it = T - H * 0.30
        o5, o6 = 0.075, 0.082
        m['p_ink'].set([(xb + o5 + slope * (it - B), it), (xb + o6 + slope * (it - B), it), (xt + o6, T), (xt + o5, T)],
                       INK)
        # pale watermark
        mk = m['p_mark']
        for c in mk.getChildren():
            c.removeNode()
        self._text(mk, 'SMASH', L + 0.04, B + 0.16, 0.30, fg=(0.0, 0.02, 0.08, 0.040), italic=SK)
        # bottom vignette on the arena side
        m['p_vig'].set(L, B, R, B + 0.32, 0.0, _vgrad((0, 0, 0, 0), (0, 0.01, 0.03, 0.30)))
        m['bg_key'] = self._last_place

    def _update_menu(self, dt):
        m = self.menu
        if m.get('bg_key') != self._last_place:
            self._menu_place_bg()

    def _set_diff_desc(self):
        d = self.settings.get('difficulty', '普通')
        self.menu['diff_desc'].setText(DIFF_DESC.get(d, ''))
        self.menu['diff_desc'].setFg(RED_D if d == '自适应' else INK2)

    def _changed(self):
        if self._on_change:
            self._on_change(dict(self.settings))

    def _cycle_diff(self):
        cur = self.settings.get('difficulty', '普通')
        i = DIFFS.index(cur) if cur in DIFFS else 0
        self.settings['difficulty'] = DIFFS[(i + 1) % len(DIFFS)]
        self.menu['b_diff'].set_value(self.settings['difficulty'])
        self._set_diff_desc()
        self._changed()

    def _cycle_fmt(self):
        cur = self.settings.get('format', FORMATS[1])
        i = FORMATS.index(cur) if cur in FORMATS else 0
        self.settings['format'] = FORMATS[(i + 1) % len(FORMATS)]
        self.menu['b_fmt'].set_value(self.settings['format'])
        self._changed()

    def sync_setting(self, key, value):
        """A setting changed outside the menu (e.g. M key): keep the menu's copy and button in step."""
        s = getattr(self, 'settings', None)
        if s is None:
            return
        s[key] = value
        btn = (getattr(self, 'menu', None) or {}).get({'mode': 'b_mode', 'view': 'b_view'}.get(key, ''))
        if btn is not None:
            btn.set_value(value)

    def _cycle_mode(self):
        cur = self.settings.get('mode', MODES[0])
        i = MODES.index(cur) if cur in MODES else 0
        self.settings['mode'] = MODES[(i + 1) % len(MODES)]
        self.menu['b_mode'].set_value(self.settings['mode'])
        self._changed()

    def _cycle_view(self):
        cur = self.settings.get('view', VIEWS[0])
        i = VIEWS.index(cur) if cur in VIEWS else 0
        self.settings['view'] = VIEWS[(i + 1) % len(VIEWS)]
        self.menu['b_view'].set_value(self.settings['view'])
        self._changed()

    def _toggle_hint(self):
        self.settings['hint'] = not bool(self.settings.get('hint', True))
        self.menu['b_hint'].set_toggle(self.settings['hint'])
        self._changed()

    def _toggle_fs(self):
        self.settings['fullscreen'] = not bool(self.settings.get('fullscreen', False))
        self.menu['b_fs'].set_toggle(self.settings['fullscreen'])
        self._changed()

    def _open_controls(self):
        m = self.menu
        if m is None or m['ctrl_open']:
            return
        m['ctrl_open'] = True
        col, cp = m['col'], m['ctrl']
        for b in m['btns']:
            b.set_enabled(False)
        self._anim(0.22, lambda t: (col.setAlphaScale(1 - t), col.setX(-0.10 * t)), owner='menu',
                   done=lambda: col.stash())
        cp.unstash()
        m['b_back'].set_enabled(True)
        self._anim(0.35, lambda t: (cp.setAlphaScale(t), cp.setX(0.12 * (1 - t))), delay=0.1, owner='menu')

    def _close_controls(self):
        m = self.menu
        if m is None or not m['ctrl_open']:
            return
        m['ctrl_open'] = False
        col, cp = m['col'], m['ctrl']
        m['b_back'].set_enabled(False)
        self._anim(0.2, lambda t: (cp.setAlphaScale(1 - t), cp.setX(0.10 * t)), owner='menu',
                   done=lambda: cp.stash())
        col.unstash()
        for b in m['btns']:
            b.set_enabled(True)
        self._anim(0.3, lambda t: (col.setAlphaScale(t), col.setX(-0.10 * (1 - t))), delay=0.08, owner='menu')

    def hide_menu(self):
        if self.menu is None:
            return
        L = self.L['menu']

        def gone():
            self._kill_anims('menu')
            L.clear()
            self.menu = None
        L.hide(speed=5.0, on_hidden=gone)

    # ================================================================== HUD
    def _ensure_hud(self):
        if self.hud is not None:
            return
        L = self.L['hud']
        h = self.hud = {}
        T = _textures()

        # ---------------- broadcast scoreboard (top left)
        # local frame: x from the board's left edge, z downward from its top.  Shapes live in a node
        # sheared about ZC so the whole board leans; text positions are corrected with X(x, z).
        tl = L.a['tl']
        sb = tl.attachNewNode('score')
        sb.setPos(0.085, 0, -0.04)
        sb.setScale(1.1)
        h['sb'] = sb
        K = SK * 0.9
        HDR = 0.050
        ROW = 0.080
        z_h0 = -HDR
        z_p1, z_p0 = z_h0 - 0.004, z_h0 - 0.004 - ROW
        z_a1, z_a0 = z_p0 - 0.003, z_p0 - 0.003 - ROW
        ZC = (0.0 + z_a0) * 0.5
        h['sb_K'], h['sb_ZC'] = K, ZC
        h['sb_geom'] = (z_h0, z_p0, z_p1, z_a0, z_a1, ROW, HDR)
        sk = _skew(sb, K, 0, ZC)
        h['sb_sk'] = sk

        def Z(z):
            return z - ZC
        h['sbZ'] = Z
        h['sb_shadow'] = Slice9(sk, T['soft'], SOFT_F)
        h['sb_body'] = Slice9(sk, T['sharp'], FS)
        h['sb_hdr'] = Slice9(sk, T['sharp'], FS)
        h['sb_hdr_red'] = Slice9(sk, T['sharp'], FS)
        h['sb_div'] = Slice9(sk, T['sharp'], FS)
        h['row_bar'] = {}
        h['cur_cell'] = {}
        h['cur_flash'] = {}
        h['hist_node'] = sk.attachNewNode('hist')
        h['hist_txt'] = sb.attachNewNode('hist_txt')
        for side, col in (('P', RED), ('A', BLUE)):
            h['row_bar'][side] = Slice9(sk, T['sharp'], FS)
            h['cur_cell'][side] = Slice9(sk, T['sharp'], FS)
            h['cur_flash'][side] = Slice9(sk, T['sharp'], FS)
        h['game_lbl'] = self._text(sb, '第1局', 0, 0, 0.026, fg=WHITE, align='center', center=True)
        h['evt_lbl'] = self._text(sb, '', 0, 0, 0.021, fg=(1, 1, 1, 0.92), center=True)
        # names
        h['names'] = {}
        tn = getattr(self, '_team_names', {'P': ('你', 'P1'), 'A': ('电脑', 'CPU')})
        for side, name, tag, z0, z1 in (('P', tn['P'][0], tn['P'][1], z_p0, z_p1), ('A', tn['A'][0], tn['A'][1], z_a0, z_a1)):
            cz = (z0 + z1) * 0.5
            t1 = self._text(sb, name, 0, cz, 0.046, fg=INK, center=True)
            t2 = self._text(sb, tag, 0, cz - 0.002, 0.021, fg=INK3, center=True)
            h['names'][side] = (t1, t2, cz)
        # current score numbers (italic, inside the sheared node)
        for side, z0, z1 in (('P', z_p0, z_p1), ('A', z_a0, z_a1)):
            n = sk.attachNewNode('num' + side)
            n.setPos(0, 0, Z((z0 + z1) * 0.5))
            t = OnscreenText(parent=n, text='0', pos=(0, -0.066 * VC), scale=0.066, fg=WHITE,
                             align=TextNode.ACenter, font=self.font, mayChange=True)
            h['num' + side] = (n, t)
        # serving shuttle
        srv = sb.attachNewNode('srv')
        h['srv_icon'] = self._quad(srv, T['shuttle'], -0.022, -0.022, 0.022, 0.022, RED)
        srv.setR(-28)
        h['srv'] = srv
        h['srv_y'] = None
        h['sb_row_cy'] = {'P': (z_p0 + z_p1) * 0.5, 'A': (z_a0 + z_a1) * 0.5}
        # game / match point tag (protrudes right of the header)
        pt = sb.attachNewNode('pt_tag')
        h['pt_tag'] = pt
        h['pt_sk'] = _skew(pt, K, 0, ZC)
        h['pt_bg'] = Slice9(h['pt_sk'], T['sharp'], FS)
        h['pt_flag'] = Slice9(h['pt_sk'], T['sharp'], FS)
        h['pt_txt'] = self._text(pt, '', 0, 0, 0.028, fg=INK, align='center', center=True)
        h['pt_sub'] = self._text(pt, '', 0, 0, 0.017, fg=INK2, align='center', center=True)
        h['pt_key'] = None
        pt.stash()
        # rally badge under the board
        rally = sb.attachNewNode('rally')
        rally.setTransparency(TransparencyAttrib.MAlpha)
        h['rally'] = rally
        rz1 = z_a0 - 0.016
        rz0 = rz1 - 0.046
        h['rally_y'] = (rz0, rz1)
        rsk = _skew(rally, K, 0, ZC)
        h['rally_sh'] = Slice9(rsk, T['soft'], SOFT_F)
        h['rally_lbl_bg'] = Slice9(rsk, T['sharp'], FS)
        h['rally_bg'] = Slice9(rsk, T['sharp'], FS)
        h['rally_lbl'] = self._text(rally, 'RALLY', 0, 0, 0.020, fg=WHITE, align='center', center=True)
        h['rally_num'] = self._text(rally, '', 0, 0, 0.034, fg=INK, center=True)
        h['rally_a'] = 0.0
        h['rally_t'] = 0.0
        h['rally_n'] = 0
        h['rally_pop'] = 0.0
        rally.setAlphaScale(0)
        rally.stash()
        h['score'] = None
        h['pop'] = {'P': 0.0, 'A': 0.0}
        h['sb_w'] = 0.64
        h['pt_pulse'] = 0.0

        # ---------------- player stamina (bottom left)
        bl = L.a['bl']
        st = bl.attachNewNode('stam')
        h['st'] = st
        ZS = 0.137
        ssk = _skew(st, SK * 0.9, 0, ZS)
        h['st_ZS'] = ZS
        h['st_K'] = SK * 0.9

        def XS(x, z):
            return x + SK * 0.9 * (z - ZS)
        h['XS'] = XS
        cx0, cz0, cx1, cz1 = 0.07, 0.05, 0.90, 0.224
        h['st_card'] = Card(ssk, cx0, cz0 - ZS, cx1, cz1 - ZS, col=_vgrad(WHITE, (0.94, 0.945, 0.955, 1)),
                            shadow=0.32, border=None, c=0.008)
        h['st_card_rect'] = (cx0, cz0, cx1, cz1)
        h['st_flash_bg'] = Slice9(ssk, T['sharp'], FS)
        h['st_flash_bg'].set(cx0, cz0 - ZS, cx1, cz1 - ZS, 0.008, (1, 0.2, 0.2, 0.0))
        h['st_blk'] = Slice9(ssk, T['sharp'], FS)
        h['st_blk'].set(cx0, cz0 - ZS, cx0 + 0.165, cz1 - ZS, 0.008,
                        _vgrad(_bright(RED, 1.05), _lerpc(RED, RED_D, 0.3)))
        self._rect(ssk, cx0 + 0.165, cz0 - ZS, cx0 + 0.173, cz1 - ZS, INK, c=0.0)
        self._text(st, '耐力', XS(cx0 + 0.083, 0.155), 0.155, 0.050, fg=WHITE, align='center', center=True)
        self._text(st, 'STAMINA', XS(cx0 + 0.083, 0.092), 0.092, 0.021, fg=(1, 1, 1, 0.88), align='center',
                   center=True)
        bx0, bx1, bz0, bz1 = 0.255, 0.70, 0.082, 0.128
        h['bar'] = (bx0, bx1, bz0, bz1)
        self._rect(ssk, bx0, bz0 - ZS, bx1, bz1 - ZS, _vgrad(LIGHT2, LIGHT), c=0.004)
        self._rect(ssk, bx0, bz1 - ZS - 0.007, bx1, bz1 - ZS, (0.0, 0.02, 0.06, 0.10), c=0.0)
        h['ghost'] = Slice9(ssk, T['sharp'], FS)
        h['fill'] = Slice9(ssk, T['sharp'], FS)
        h['fill_str'] = TexQuad(ssk, T['stripe'], period=0.036)
        h['fill_hi'] = Slice9(ssk, T['sharp'], FS)
        h['flash'] = Slice9(ssk, T['sharp'], FS)
        h['flash'].set(bx0, bz0 - ZS, bx1, bz1 - ZS, 0.004, (1, 0.15, 0.15, 0.0))
        h['ticks'] = {}
        h['tick_ok'] = {}
        for key, lbl, al in (('smash', '杀', 'right'), ('jump', '跳杀', 'left')):
            tk = ssk.attachNewNode('tick_' + key)
            line = self._rect(tk, -0.0025, bz0 - ZS - 0.006, 0.0025, bz1 - ZS + 0.030, INK, c=0.0)
            tw = self._tw(lbl, 0.024) + 0.022
            cx_ = -tw if al == 'right' else 0.0
            bg = self._rect(tk, cx_, bz1 - ZS + 0.008, cx_ + tw, bz1 - ZS + 0.040, INK, c=0.003)
            tn = st.attachNewNode('tick_t_' + key)
            t = self._text(tn, lbl, 0, 0.152, 0.024, fg=WHITE, align='center', center=True)
            h['ticks'][key] = (tk, tn, t, bg, line, cx_ + tw * 0.5, al)
        h['st_val'] = self._text(st, '100', XS(0.865, 0.137), 0.137, 0.080, fg=INK, align='right', center=True,
                                 italic=SK)
        h['st_valk'] = None
        h['stam'] = {'p': 100.0, 'p_disp': 100.0, 'ghost': 100.0, 'ghost_hold': 0.0, 'ai': 100.0,
                     'ai_disp': 100.0, 'max': 100.0, 'smash': 30.0, 'jump': 50.0}
        h['flash_t'] = 0.0
        h['warn_t'] = 0.0
        h['stripe_off'] = 0.0
        # shot hint chip (above the stamina card)
        sh = st.attachNewNode('shot')
        sh.setTransparency(TransparencyAttrib.MAlpha)
        h['shot'] = sh
        hz = 0.276
        hsk = _skew(sh, SK, 0, hz)
        h['shot_sh'] = Slice9(hsk, T['soft'], SOFT_F)
        h['shot_bg'] = Slice9(hsk, T['sharp'], FS)
        h['shot_flag'] = Slice9(hsk, T['sharp'], FS)
        h['shot_txt'] = self._text(sh, '', 0.115, hz, 0.031, fg=INK, center=True)
        h['shot_ic'] = self._text(sh, '提示', 0.083, hz, 0.021, fg=WHITE, align='center', center=True)
        h['shot_a'] = 0.0
        h['shot_t'] = 0.0
        sh.setAlphaScale(0)
        sh.stash()
        # stamina warning chip (above the hint, right aligned to the card)
        wn = st.attachNewNode('warn')
        wn.setTransparency(TransparencyAttrib.MAlpha)
        h['warn'] = wn
        wz = 0.345
        h['warn_z'] = wz
        wsk = _skew(wn, SK, 0, wz)
        h['warn_sh'] = Slice9(wsk, T['soft'], SOFT_F)
        h['warn_bg'] = Slice9(wsk, T['sharp'], FS)
        h['warn_ex'] = Slice9(wsk, T['sharp'], FS)
        h['warn_txt'] = self._text(wn, '', 0, wz, 0.032, fg=WHITE, align='right', center=True)
        h['warn_mark'] = self._text(wn, '!', 0, wz, 0.036, fg=WHITE, align='center', center=True)
        self._set_warn_text('耐力不足，无法杀球')
        wn.setAlphaScale(0)
        wn.stash()

        # ---------------- AI stamina (top right)
        tr = L.a['tr']
        ai = tr.attachNewNode('ai')
        ZA = -0.105
        ask = _skew(ai, SK * 0.9, 0, ZA)

        def XA(x, z):
            return x + SK * 0.9 * (z - ZA)
        ax0c, az0, ax1c, az1 = -0.66, -0.165, -0.075, -0.045
        Card(ask, ax0c, az0 - ZA, ax1c, az1 - ZA, col=_vgrad(WHITE, (0.94, 0.945, 0.955, 1)), shadow=0.30, c=0.008)
        self._rect(ask, ax0c, az0 - ZA, ax0c + 0.15, az1 - ZA, _vgrad(_bright(BLUE, 1.08), BLUE_D), c=0.008)
        self._rect(ask, ax0c + 0.15, az0 - ZA, ax0c + 0.157, az1 - ZA, INK, c=0.0)
        self._text(ai, '电脑', XA(ax0c + 0.075, -0.093), -0.093, 0.036, fg=WHITE, align='center', center=True)
        self._text(ai, 'CPU', XA(ax0c + 0.075, -0.137), -0.137, 0.020, fg=(1, 1, 1, 0.85), align='center', center=True)
        self._text(ai, 'STAMINA', XA(-0.478, -0.078), -0.078, 0.021, fg=INK3, center=True)
        h['ai_val'] = self._text(ai, '100', XA(-0.095, -0.083), -0.083, 0.046, fg=INK, align='right', center=True,
                                 italic=SK)
        ax0, ax1, az0b, az1b = -0.478, -0.095, -0.146, -0.118
        h['ai_bar'] = (ax0, ax1, az0b - ZA, az1b - ZA)
        self._rect(ask, ax0, az0b - ZA, ax1, az1b - ZA, _vgrad(LIGHT2, LIGHT), c=0.003)
        h['ai_fill'] = Slice9(ask, T['sharp'], FS)
        h['ai_str'] = TexQuad(ask, T['stripe'], period=0.030)

        # ---------------- first-person tactical court minimap (right below AI stamina)
        mm = tr.attachNewNode('minimap')
        mm.setTransparency(TransparencyAttrib.MAlpha)
        h['mm'] = mm
        mx0, mx1 = -0.445, -0.075
        mz0, mz1 = -0.935, -0.195
        Card(mm, mx0, mz0, mx1, mz1, col=_vgrad(WHITE, (0.95, 0.955, 0.968, 1)), shadow=0.30, c=0.008)
        # header strip
        mh0 = mz1 - 0.056
        self._rect(mm, mx0, mh0, mx1, mz1, INK, c=0.006)
        self._rect(mm, mx0, mh0, mx0 + 0.015, mz1, RED, c=0.0)
        self._text(mm, '球场站位', mx0 + 0.028, (mh0 + mz1) * 0.5, 0.026, fg=WHITE, center=True)
        h['mm_zone'] = self._text(mm, '中场', mx1 - 0.018, (mh0 + mz1) * 0.5, 0.021, fg=(1.0, 0.84, 0.32, 1.0),
                                  align='right', center=True)
        # top-down lavender court (isotropic meters -> aspect2d)
        mcx = (mx0 + mx1) * 0.5
        mcz = -0.576
        msc = 0.0365
        h['mm_map'] = (mcx, mcz, msc)

        def _mr(wx0, wy0, wx1, wy1, col, c=0.0):
            return self._rect(mm, mcx + wx0 * msc, mcz + wy0 * msc, mcx + wx1 * msc, mcz + wy1 * msc, col, c=c)

        _mr(-4.25, -8.20, 4.25, 8.20, (0.13, 0.11, 0.19, 0.96), c=0.004)
        _mr(-3.90, -7.85, 3.90, 7.85, (0.30, 0.21, 0.46, 1.0), c=0.003)
        _mr(-3.05, -6.70, 3.05, 6.70, (0.49, 0.38, 0.69, 1.0), c=0.0)
        wcol = (0.97, 0.97, 1.0, 0.94)
        wdim = (0.95, 0.95, 1.0, 0.52)
        lt = 0.048   # half-thickness in world meters (~1.45e-3 aspect2d)
        # sidelines (doubles & singles)
        for sx in (-3.05, 3.05, -2.59, 2.59):
            _mr(sx - lt, -6.70, sx + lt, 6.70, wcol)
        # baselines & short service lines
        for sy in (-6.70, 6.70, -1.98, 1.98):
            _mr(-3.05, sy - lt, 3.05, sy + lt, wcol)
        # doubles long service lines
        for sy in (-5.94, 5.94):
            _mr(-3.05, sy - lt * 0.75, 3.05, sy + lt * 0.75, wdim)
        # center service lines
        _mr(-lt, 1.98, lt, 6.70, wcol)
        _mr(-lt, -6.70, lt, -1.98, wcol)
        # net bar + posts
        _mr(-3.24, -0.14, 3.24, 0.04, (0.04, 0.03, 0.08, 0.48))
        _mr(-3.22, -0.09, 3.22, 0.09, WHITE)
        for px in (-3.28, 3.28):
            _mr(px - 0.12, -0.16, px + 0.12, 0.16, (0.85, 0.87, 0.92, 1.0))
        self._text(mm, '对手', mcx, mcz + 7.26 * msc, 0.016, fg=(0.90, 0.86, 0.98, 0.78), align='center', center=True)
        self._text(mm, '我方', mcx, mcz - 7.30 * msc, 0.016, fg=(0.90, 0.86, 0.98, 0.78), align='center', center=True)

        def _mm_disc(parent, r, col, segs=18):
            p = Poly(parent, segs, name='mmdisc')
            pts = [(r * math.cos(2.0 * math.pi * i / segs), r * math.sin(2.0 * math.pi * i / segs)) for i in range(segs)]
            p.set(pts, col)
            p.np.setTwoSided(True)
            return p

        mm_dyn = mm.attachNewNode('mm_dyn')
        # golden path connector from player -> incoming landing spot
        path_poly = Poly(mm_dyn, 4, name='mm_path')
        path_poly.set([(0, 0), (0, 0), (0, 0), (0, 0)], (1.0, 0.88, 0.24, 0.78))
        path_poly.np.setTwoSided(True)
        path_poly.np.hide()
        h['mm_path'] = path_poly
        # player FOV / gaze cone (rotates around +Z via setR(-gaze_deg))
        cone_np = mm_dyn.attachNewNode('mm_cone')
        cone = Poly(cone_np, 11, name='mm_fov')
        cone_r = 4.6 * msc
        cone_pts = [(0.0, 0.0)]
        cone_cols = [(1.0, 0.28, 0.34, 0.52)]
        for i in range(10):
            ang = math.radians(-56.0 + 112.0 * i / 9.0)
            cone_pts.append((cone_r * math.sin(ang), cone_r * math.cos(ang)))
            cone_cols.append((1.0, 0.92, 0.94, 0.12))
        cone.set(cone_pts, cone_cols)
        cone.np.setTwoSided(True)
        # tiny white nose pointer inside cone
        nose = Poly(cone_np, 3, name='mm_nose')
        nose.set([(0.0, 0.0265), (-0.0072, 0.0155), (0.0072, 0.0155)], WHITE)
        nose.np.setTwoSided(True)
        cone_np.hide()
        h['mm_cone'] = cone_np

        # incoming landing ring (pulsing amber)
        land_np = mm_dyn.attachNewNode('mm_land')
        _mm_disc(land_np, 0.0185, (1.0, 0.84, 0.08, 0.95))
        _mm_disc(land_np, 0.0115, (0.45, 0.34, 0.65, 0.90))
        land_np.hide()
        h['mm_land'] = land_np

        # aim target dot (cyan)
        aim_np = mm_dyn.attachNewNode('mm_aim')
        _mm_disc(aim_np, 0.0130, (0.20, 0.92, 1.0, 0.92))
        _mm_disc(aim_np, 0.0055, WHITE)
        aim_np.hide()
        h['mm_aim'] = aim_np

        # player & opponent markers
        mm_pl = {}
        for key, col, big in (('P', RED, True), ('T', ORANGE, False), ('A', BLUE, False), ('B', BLUE_L, False)):
            pn = mm_dyn.attachNewNode('mm_p_' + key)
            r0 = 0.0155 if big else 0.0135
            _mm_disc(pn, r0 + 0.0018, (0.05, 0.04, 0.09, 0.72))
            _mm_disc(pn, r0, WHITE)
            _mm_disc(pn, r0 - 0.0032, col)
            pn.hide()
            mm_pl[key] = pn
        h['mm_players'] = mm_pl

        # shuttlecock marker
        sh_np = mm_dyn.attachNewNode('mm_shuttle')
        _mm_disc(sh_np, 0.0102, (0.05, 0.04, 0.09, 0.78))
        _mm_disc(sh_np, 0.0074, (1.0, 0.96, 0.25, 1.0))
        sh_np.hide()
        h['mm_shuttle'] = sh_np

        # compact legend footer
        lz = mz0 + 0.022
        lx = mx0 + 0.032
        for lcol, ltxt in ((RED, '你'), (BLUE, '对手'), (VOLT, '球')):
            dn = mm.attachNewNode('mm_lg')
            dn.setPos(lx, 0, lz)
            _mm_disc(dn, 0.0068, lcol, segs=12)
            self._text(mm, ltxt, lx + 0.012, lz, 0.019, fg=INK2, center=True)
            lx += 0.024 + self._tw(ltxt, 0.019) + 0.022

        h['mm_a'] = 0.0
        h['mm_t'] = 0.0
        mm.setAlphaScale(0.0)
        mm.stash()

        # ---------------- prompt (bottom centre)
        bc = L.a['bc']
        pr = bc.attachNewNode('prompt')
        pr.setTransparency(TransparencyAttrib.MAlpha)
        h['prompt'] = pr
        pz = 0.225
        psk = _skew(pr, SK, 0, pz)
        h['prompt_sh'] = Slice9(psk, T['soft'], SOFT_F)
        h['prompt_bg'] = Slice9(psk, T['sharp'], FS)
        h['prompt_l'] = Slice9(psk, T['sharp'], FS)
        h['prompt_r'] = Slice9(psk, T['sharp'], FS)
        h['prompt_txt'] = self._text(pr, '', 0, pz, 0.036, fg=WHITE, align='center', center=True)
        h['prompt_a'] = 0.0
        h['prompt_t'] = 0.0
        pr.setAlphaScale(0)
        pr.stash()

        # ---------------- controls (bottom right, F1)
        br = L.a['br']
        cw = br.attachNewNode('ctrl')
        cw.setTransparency(TransparencyAttrib.MAlpha)
        h['ctrl'] = cw
        s = 0.62
        pw = 0.64
        rsp = 0.049
        rows_h = rsp * len(CONTROL_ROWS_COMPACT)
        ph = 0.078 + rows_h + 0.05
        x0, y0 = -0.06 - pw, 0.05
        Card(cw, x0, y0, -0.06, y0 + ph, col=_vgrad(WHITE, (0.95, 0.955, 0.965, 1)), shadow=0.30, border=None,
             c=0.008)
        hsk = _skew(cw, SK, 0, y0 + ph - 0.031)
        self._rect(hsk, x0, -0.031, x0 + pw * 0.60, 0.031, INK, c=0.0)
        self._rect(hsk, x0 + pw * 0.60 + 0.010, -0.031, x0 + pw * 0.60 + 0.034, 0.031, RED, c=0.0)
        ty = y0 + ph - 0.031
        self._text(cw, '操作说明', x0 + 0.03, ty, 0.031, fg=WHITE, center=True)
        self._text(cw, 'CONTROLS', x0 + 0.03 + self._tw('操作说明', 0.031) + 0.018, ty - 0.001, 0.017, fg=RED_L,
                   center=True)
        self._chip(cw, -0.085, ty, 'F1 隐藏', LIGHT, fg=INK2, scale=0.019, align='right')
        y = self._controls_rows(cw, x0 + 0.035, ty - 0.073, s, INK, rows=CONTROL_ROWS_COMPACT,
                                dx=0.215, sp=rsp, ds=0.027)
        self._text(cw, CONTROL_NOTE, x0 + 0.035, y + 0.010, 0.022, fg=INK3, center=True)
        h['ctrl_on'] = True
        h['ctrl_a'] = 1.0
        h['ctrl_t'] = 1.0

        self.set_score(0, 0, 0, 0, 1, 'P', 21)
        self._apply_stamina(force=True)

    def show_hud(self):
        first = self.hud is None
        self._ensure_hud()
        h = self.hud
        if first:
            h['ctrl_t'] = 1.0
        L = self.L['hud']
        L.show(speed=4.0)
        sb, st = h['sb'], h['st']
        self._anim(0.5, lambda t: sb.setX(0.085 - 0.6 * (1 - t)), owner='hud', ease=lambda k: ease_out_back(k, 1.1))
        self._anim(0.5, lambda t: st.setX(-0.5 * (1 - t)), delay=0.08, owner='hud',
                   ease=lambda k: ease_out_back(k, 1.1))

    def hide_hud(self):
        if self.hud is not None:
            self.L['hud'].hide(speed=6.0)

    def set_minimap(self, visible, players=None, shuttle=None, landing=None, aim=None, gaze_deg=0.0):
        """Show/update the top-down court radar (auto-enabled in first-person view)."""
        if not visible:
            if self.hud is not None:
                self.hud['mm_t'] = 0.0
            return
        self._ensure_hud()
        h = self.hud
        mm = h['mm']
        h['mm_t'] = 1.0
        if mm.isStashed():
            mm.unstash()
        mcx, mcz, msc = h['mm_map']

        def _pos(wx, wy):
            cx = max(-4.10, min(4.10, float(wx)))
            cy = max(-8.00, min(8.00, float(wy)))
            return (mcx + cx * msc, mcz + cy * msc)

        seen = set()
        p_pos = None
        p_world = None
        for item in (players or ()):
            key, _team, wx, wy = item
            pn = h['mm_players'].get(key)
            if pn is None:
                continue
            x2, z2 = _pos(wx, wy)
            pn.setPos(x2, 0, z2)
            pn.show()
            seen.add(key)
            if key == 'P':
                p_pos = (x2, z2)
                p_world = (float(wx), float(wy))
        for key, pn in h['mm_players'].items():
            if key not in seen:
                pn.hide()

        if p_world is not None and 'mm_zone' in h:
            px, py = p_world
            lr = '左' if px < -0.75 else ('右' if px > 0.75 else '中')
            fb = '网前' if py > -2.3 else ('后场' if py < -4.9 else '中场')
            if py < -6.0:
                zone = '近底线!'
                zcol = RED_L
            elif abs(px) > 2.35:
                zone = ('左' if px < 0 else '右') + '边线!'
                zcol = RED_L
            else:
                zone = (lr + fb) if not (lr == '中' and fb == '中场') else '中心位'
                zcol = (1.0, 0.86, 0.34, 1.0)
            self._st(h['mm_zone'], zone)
            self._sf(h['mm_zone'], zcol)

        cone = h['mm_cone']
        if p_pos is not None:
            cone.setPos(p_pos[0], 0, p_pos[1])
            cone.setR(-float(gaze_deg))
            cone.show()
        else:
            cone.hide()

        sh_np = h['mm_shuttle']
        if shuttle is not None:
            sx, sy, sz = shuttle
            x2, z2 = _pos(sx, sy)
            sh_np.setPos(x2, 0, z2)
            sh_np.setScale(0.85 + min(0.70, max(0.0, float(sz)) * 0.13))
            sh_np.show()
        else:
            sh_np.hide()

        land_np = h['mm_land']
        path_poly = h.get('mm_path')
        if landing is not None:
            lx2, lz2 = _pos(landing[0], landing[1])
            land_np.setPos(lx2, 0, lz2)
            land_np.show()
            if path_poly is not None and p_pos is not None:
                dx = lx2 - p_pos[0]
                dz = lz2 - p_pos[1]
                d = math.hypot(dx, dz)
                if d > 0.020:
                    nx, nz = -dz / d * 0.0042, dx / d * 0.0042
                    path_poly.set([
                        (p_pos[0] + nx, p_pos[1] + nz),
                        (p_pos[0] - nx, p_pos[1] - nz),
                        (lx2 - nx, lz2 - nz),
                        (lx2 + nx, lz2 + nz),
                    ], [
                        (1.0, 0.90, 0.30, 0.25),
                        (1.0, 0.90, 0.30, 0.25),
                        (1.0, 0.86, 0.14, 0.88),
                        (1.0, 0.86, 0.14, 0.88),
                    ])
                    path_poly.np.show()
                else:
                    path_poly.np.hide()
        else:
            land_np.hide()
            if path_poly is not None:
                path_poly.np.hide()

        aim_np = h['mm_aim']
        if aim is not None:
            x2, z2 = _pos(aim[0], aim[1])
            aim_np.setPos(x2, 0, z2)
            aim_np.show()
        else:
            aim_np.hide()

    # ---- score (broadcast bug, poster style)
    def set_team_names(self, p_name, p_tag, a_name, a_tag, event_sub):
        """Scoreboard team labels, e.g. ('你 / 队友', 'P1·P2', '电脑队', 'CPU', '男子双打')."""
        self._team_names = {'P': (p_name, p_tag), 'A': (a_name, a_tag)}
        self._event_sub = event_sub
        h = getattr(self, 'hud', None)
        if h and 'names' in h:
            for side in ('P', 'A'):
                t1, t2, _cz = h['names'][side]
                self._st(t1, self._team_names[side][0])
                self._st(t2, self._team_names[side][1])
            h['score'] = None

    def set_score(self, p, a, games_p, games_a, game_no, server, target, games_needed=None, history=None):
        self._ensure_hud()
        h = self.hud
        prev = h['score']
        history = list(history or [])
        multi = (games_needed or 1) > 1
        z_h0, z_p0, z_p1, z_a0, z_a1, ROW, HDR = h['sb_geom']
        K, ZC, Z = h['sb_K'], h['sb_ZC'], h['sbZ']

        def X(x, z):
            return x + K * (z - ZC)

        # columns: [colour bar | name + srv] [prev games...] [games won (Bo3)] [current score]
        bar_w = 0.020
        name_w = 0.300
        hist_w = 0.074
        sets_w = 0.074 if multi else 0.0
        cur_w = 0.124
        fmt_str = '三局两胜' if multi else ('%d分制' % int(target))
        evt = '%s  ·  %s  ·  %s' % (EVENT_NAME, getattr(self, '_event_sub', EVENT_SUB), fmt_str)
        game_txt = '第%d局' % int(game_no)
        gw = self._tw(game_txt, 0.026) + 0.044
        hdr_need = gw + 0.024 + self._tw(evt, 0.021) + 0.03
        rows_w = name_w + len(history) * hist_w + sets_w + cur_w
        if rows_w < hdr_need:
            name_w += hdr_need - rows_w
            rows_w = hdr_need
        W = rows_w
        h['sb_w'] = W
        # static frame
        h['sb_shadow'].set(-0.02 + 0.010, Z(z_a0) - 0.02 - 0.016, W + 0.02 + 0.010, Z(0) + 0.02 - 0.016, 0.04,
                           (0.0, 0.01, 0.03, 0.34))
        h['sb_body'].set(0, Z(z_a0), W, Z(z_h0), 0.006, _vgrad(WHITE, (0.955, 0.96, 0.968, 1)))
        h['sb_hdr'].set(0, Z(z_h0), W, Z(0), 0.006, INK)
        h['sb_hdr_red'].set(0, Z(z_h0), gw, Z(0), 0.006, RED)
        h['sb_div'].set(bar_w, Z(z_p0) - 0.0015, W - cur_w, Z(z_p0) + 0.0005, 0.0, LINE)
        hz = z_h0 * 0.5
        h['game_lbl'].setPos(X(gw * 0.5, hz), hz - 0.026 * VC)
        self._st(h['game_lbl'], game_txt)
        h['evt_lbl'].setPos(X(gw + 0.022, hz), hz - 0.021 * VC)
        self._st(h['evt_lbl'], evt)

        srv_p = str(server).upper().startswith('P')
        x_cur0 = W - cur_w
        for side, z0, z1, col, dcol in (('P', z_p0, z_p1, RED, RED_D), ('A', z_a0, z_a1, BLUE, BLUE_D)):
            h['row_bar'][side].set(0, Z(z0), bar_w, Z(z1), 0.0, col)
            h['cur_cell'][side].set(x_cur0, Z(z0), W, Z(z1), 0.0, _vgrad(_bright(col, 1.06), _lerpc(col, dcol, 0.4)))
            n, t = h['num' + side]
            n.setX(x_cur0 + cur_w * 0.5)
            v = p if side == 'P' else a
            self._st(t, str(v))
            if prev is not None and prev[side] != v:
                h['pop'][side] = 1.0
            t1, t2, cz = h['names'][side]
            t1.setPos(X(bar_w + 0.026, cz), cz - 0.046 * VC)
            t2.setPos(X(bar_w + 0.034 + self._tw(t1.getText(), 0.046), cz - 0.002), cz - 0.002 - 0.021 * VC)

        # previous game columns + games-won column
        hist_key = (tuple(history), games_p, games_a, games_needed, round(W, 4))
        if prev is None or prev.get('hist') != hist_key:
            for node_k in ('hist_node', 'hist_txt'):
                for c in h[node_k].getChildren():
                    c.removeNode()
            x_col = bar_w + name_w
            for gp_s, ga_s in history:
                xc = x_col + hist_w * 0.5
                self._rect(h['hist_node'], x_col, Z(z_a0), x_col + 0.0015, Z(z_p1), LINE, c=0.0)
                for val, opp, z0, z1 in ((gp_s, ga_s, z_p0, z_p1), (ga_s, gp_s, z_a0, z_a1)):
                    won_g = val > opp
                    cz = (z0 + z1) * 0.5
                    if won_g:
                        self._rect(h['hist_node'], x_col + 0.006, Z(z0) + 0.008, x_col + hist_w - 0.006,
                                   Z(z1) - 0.008, LIGHT, c=0.003)
                    self._text(h['hist_txt'], str(val), X(xc, cz), cz, 0.040 if won_g else 0.036,
                               fg=INK if won_g else INK4, align='center', center=True)
                x_col += hist_w
            if multi:
                xc = x_col + sets_w * 0.5
                self._rect(h['hist_node'], x_col, Z(z_a0), x_col + sets_w, Z(z_p1), INK, c=0.0)
                for gv, z0, z1 in ((games_p, z_p0, z_p1), (games_a, z_a0, z_a1)):
                    cz = (z0 + z1) * 0.5
                    self._text(h['hist_txt'], str(gv), X(xc, cz), cz, 0.044,
                               fg=VOLT if gv > 0 else (1, 1, 1, 0.55), align='center', center=True)
                self._rect(h['hist_node'], x_col + 0.006, Z(z_p0) - 0.0015, x_col + sets_w - 0.006, Z(z_p0) + 0.0005,
                           (1, 1, 1, 0.18), c=0.0)

        # game point / match point tag
        cap = 30 if int(target) == 21 else 15
        gn = games_needed or 1
        p_gp = p >= target - 1 and (p - a >= 1 or p == cap - 1)
        a_gp = a >= target - 1 and (a - p >= 1 or a == cap - 1)
        if p_gp or a_gp:
            p_mp = p_gp and (games_p + 1) >= gn
            a_mp = a_gp and (games_a + 1) >= gn
            is_mp = p_mp or a_mp
            who = ('P' if p_mp else 'A') if is_mp else ('P' if p_gp else 'A')
            txt, sub = ('赛点', 'MATCH POINT') if is_mp else ('局点', 'GAME POINT')
            key = (txt, who, round(W, 4))
            pt = h['pt_tag']
            if h['pt_key'] != key:
                h['pt_key'] = key
                tw = max(self._tw(txt, 0.028), self._tw(sub, 0.017)) + 0.05
                x0 = W + 0.012
                z1, z0 = 0.0, z_h0 - 0.036
                h['pt_bg'].set(x0, Z(z0), x0 + tw, Z(z1), 0.004, VOLT)
                h['pt_flag'].set(x0, Z(z0), x0 + 0.012, Z(z1), 0.0, RED if who == 'P' else BLUE)
                xm = x0 + 0.006 + tw * 0.5
                zt, zs = -0.031, -0.067
                h['pt_txt'].setPos(X(xm, zt), zt - 0.028 * VC)
                self._st(h['pt_txt'], txt)
                h['pt_sub'].setPos(X(xm, zs), zs - 0.017 * VC)
                self._st(h['pt_sub'], sub)
                h['pt_pulse'] = 1.0
            pt.unstash()
        else:
            h['pt_key'] = None
            h['pt_tag'].stash()

        # serving shuttle glides between the rows
        sy_tgt = h['sb_row_cy']['P' if srv_p else 'A']
        srv = h['srv']
        h['srv_icon'].setColor(*(RED if srv_p else BLUE))
        sx = bar_w + name_w - 0.038

        def place_srv(z):
            srv.setPos(X(sx, z), 0, z)
        if h['srv_y'] is None:
            place_srv(sy_tgt)
            h['srv_y'] = sy_tgt
        elif abs(h['srv_y'] - sy_tgt) > 1e-4:
            y_from = h['srv_y']
            h['srv_y'] = sy_tgt
            self._kill_anims('srv')
            self._anim(0.3, lambda t: (place_srv(_lerp(y_from, sy_tgt, t)),
                                       srv.setR(-28 + math.sin(t * math.pi) * 30)),
                       owner='srv', ease=ease_in_out)
        else:
            place_srv(sy_tgt)
        h['score'] = {'P': p, 'A': a, 'g': (games_p, games_a, games_needed), 'hist': hist_key}
        self._layout_rally()

    # ---- stamina
    def set_stamina(self, player, ai, smash_cost, jump_cost, maxv=100):
        self._ensure_hud()
        s = self.hud['stam']
        s['p'] = float(player)
        s['ai'] = float(ai)
        s['smash'] = float(smash_cost)
        s['jump'] = float(jump_cost)
        s['max'] = float(maxv) if maxv else 100.0
        if s['p'] < s['ghost'] - 0.5 and s['ghost_hold'] <= 0:
            s['ghost_hold'] = 0.4

    def _stam_col(self, v, s):
        if v >= s['jump']:
            return RED, RED_D
        if v >= s['smash']:
            return ORANGE, (0.80, 0.33, 0.02, 1)
        return (0.50, 0.53, 0.58, 1), (0.36, 0.38, 0.43, 1)

    def _apply_stamina(self, force=False):
        h = self.hud
        s = h['stam']
        ZS = h['st_ZS']
        mx = max(s['max'], 1e-3)
        bx0, bx1, bz0, bz1 = h['bar']
        z0, z1 = bz0 - ZS, bz1 - ZS
        bw = bx1 - bx0
        f = _clamp(s['p_disp'] / mx)
        gf = _clamp(s['ghost'] / mx)
        col, dcol = self._stam_col(s['p_disp'], s)
        if f > 0.002:
            xe = bx0 + bw * f
            for k in ('fill', 'fill_hi'):
                h[k].np.show()
            h['fill_str'].np.show()
            h['fill'].set(bx0, z0, xe, z1, 0.004, _vgrad(_bright(col, 1.08), _lerpc(col, dcol, 0.5)))
            h['fill_str'].set(bx0, z0, xe, z1, (1, 1, 1, 0.20))
            h['fill_hi'].set(bx0, z1 - 0.008, xe, z1 - 0.003, 0.0, (1, 1, 1, 0.22))
        else:
            for k in ('fill', 'fill_hi'):
                h[k].np.hide()
            h['fill_str'].np.hide()
        if gf > f + 0.002:
            h['ghost'].np.show()
            h['ghost'].set(bx0, z0, bx0 + bw * gf, z1, 0.004, (1.0, 0.72, 0.70, 0.9))
        else:
            h['ghost'].np.hide()
        self._st(h['st_val'], '%d' % int(round(s['p_disp'])))
        self._sf(h['st_val'], INK if s['p_disp'] >= s['smash'] else RED)
        XS = h['XS']
        for key in ('smash', 'jump'):
            tk, tn, t, bg, line, tcx, al = h['ticks'][key]
            tf = _clamp(s[key] / mx)
            x = bx0 + bw * tf
            tk.setX(x)
            tz = bz1 + 0.024
            tn.setX(XS(x + tcx, tz))
            ok = s['p'] >= s[key]
            okk = (ok, round(x, 4))
            if h['tick_ok'].get(key) != okk:
                h['tick_ok'][key] = okk
                bg.np.setColor(*(INK if ok else LIGHT2))
                line.np.setColor(*(INK if ok else INK4))
                self._sf(t, WHITE if ok else INK3)
        # AI
        ax0, ax1, az0, az1 = h['ai_bar']
        af = _clamp(s['ai_disp'] / mx)
        if af > 0.002:
            h['ai_fill'].np.show()
            h['ai_str'].np.show()
            xe = ax0 + (ax1 - ax0) * af
            acol = BLUE if s['ai_disp'] >= s['smash'] else (0.50, 0.53, 0.58, 1)
            h['ai_fill'].set(ax0, az0, xe, az1, 0.003, _vgrad(_bright(acol, 1.15), _lerpc(acol, BLUE_D, 0.4)))
            h['ai_str'].set(ax0, az0, xe, az1, (1, 1, 1, 0.20))
        else:
            h['ai_fill'].np.hide()
            h['ai_str'].np.hide()
        self._st(h['ai_val'], '%d' % int(round(s['ai_disp'])))

    def _set_warn_text(self, msg):
        h = self.hud
        if getattr(h['warn_txt'], '_ui_txt', None) == msg:
            return
        self._st(h['warn_txt'], msg)
        wz = h['warn_z']
        x1 = 0.90
        tw = self._tw(msg, 0.032)
        x0 = x1 - tw - 0.032 - 0.050
        hh = 0.028
        h['warn_sh'].set(x0 - 0.01 + 0.008, -hh - 0.01 - 0.010, x1 + 0.01 + 0.008, hh + 0.01 - 0.010, 0.02,
                         (0.0, 0.01, 0.03, 0.32))
        h['warn_bg'].set(x0, -hh, x1, hh, 0.004, _vgrad(_bright(RED, 1.05), RED_D))
        h['warn_ex'].set(x0, -hh, x0 + 0.044, hh, 0.004, INK)
        h['warn_txt'].setPos(x1 - 0.018, wz - 0.032 * VC)
        h['warn_mark'].setPos(x0 + 0.022, wz - 0.036 * VC)

    def flash_stamina(self, msg=None):
        self._ensure_hud()
        self.log.append(('flash_stamina', (msg,)))
        self._set_warn_text(msg or '耐力不足，无法杀球')
        self.hud['flash_t'] = 0.55
        self.hud['warn_t'] = 1.4
        self.hud['warn'].unstash()

    def _update_hud(self, dt):
        h = self.hud
        s = h['stam']
        s['p_disp'] = _approach(s['p_disp'], s['p'], 10.0, dt)
        if abs(s['p_disp'] - s['p']) < 0.05:
            s['p_disp'] = s['p']
        s['ai_disp'] = _approach(s['ai_disp'], s['ai'], 8.0, dt)
        if abs(s['ai_disp'] - s['ai']) < 0.05:
            s['ai_disp'] = s['ai']
        if s['p'] >= s['ghost']:
            s['ghost'] = s['p_disp']
            s['ghost_hold'] = 0.0
        elif s['ghost_hold'] > 0:
            s['ghost_hold'] -= dt
        else:
            s['ghost'] = max(s['p_disp'], s['ghost'] - s['max'] * 0.9 * dt)
        self._apply_stamina()
        # stripes drift
        h['stripe_off'] = (h['stripe_off'] + dt * 0.9) % 1.0
        ts = TextureStage.getDefault()
        h['fill_str'].np.setTexOffset(ts, -h['stripe_off'], 0)
        h['ai_str'].np.setTexOffset(ts, -h['stripe_off'], 0)
        # flash + shake
        st = h['st']
        ZS = h['st_ZS']
        if h['flash_t'] > 0:
            h['flash_t'] = max(0.0, h['flash_t'] - dt)
            k = h['flash_t'] / 0.55
            bx0, bx1, bz0, bz1 = h['bar']
            pulse = 0.5 + 0.5 * math.sin(self._time * 40)
            h['flash'].set(bx0, bz0 - ZS, bx1, bz1 - ZS, 0.004, (1, 0.12, 0.12, 0.70 * k * (0.5 + 0.5 * pulse)))
            cx0, cz0, cx1, cz1 = h['st_card_rect']
            h['st_flash_bg'].set(cx0, cz0 - ZS, cx1, cz1 - ZS, 0.008, (1.0, 0.25, 0.25, 0.30 * k * (0.6 + 0.4 * pulse)))
            st.setPos(math.sin(self._time * 70) * 0.012 * k, 0, math.cos(self._time * 53) * 0.004 * k)
            if h['flash_t'] == 0:
                st.setPos(0, 0, 0)
                h['flash'].set(bx0, bz0 - ZS, bx1, bz1 - ZS, 0.004, (1, 0.15, 0.15, 0.0))
                h['st_flash_bg'].set(cx0, cz0 - ZS, cx1, cz1 - ZS, 0.008, (1, 0.2, 0.2, 0.0))
        if h['warn_t'] > 0:
            h['warn_t'] = max(0.0, h['warn_t'] - dt)
            k = h['warn_t']
            el = 1.4 - k
            a = _clamp(k / 0.30) * _clamp(el / 0.08)
            h['warn'].setAlphaScale(a)
            h['warn'].setX(-0.06 * (1 - ease_out_back(_clamp(el / 0.22), 2.0)))
            if h['warn_t'] == 0:
                h['warn'].stash()
        # score pops: number bounce + white flash over the cell
        z_h0, z_p0, z_p1, z_a0, z_a1, ROW, HDR = h['sb_geom']
        Z = h['sbZ']
        W = h['sb_w']
        for side, z0, z1 in (('P', z_p0, z_p1), ('A', z_a0, z_a1)):
            v = h['pop'][side]
            n, t = h['num' + side]
            fl = h['cur_flash'][side]
            if v > 0:
                v = max(0.0, v - dt / 0.5)
                h['pop'][side] = v
                k = 1 - v
                sc = 1.0 + 0.45 * math.sin(min(1.0, k * 1.7) * math.pi) * (1 - k * 0.4) if k < 0.59 else 1.0
                n.setScale(sc)
                fl.np.show()
                fl.set(W - 0.124, Z(z0), W, Z(z1), 0.0, (1, 1, 1, 0.75 * v * v))
            elif n.getScale()[0] != 1.0:
                n.setScale(1.0)
                fl.np.hide()
        if h['pt_pulse'] > 0:
            h['pt_pulse'] = max(0.0, h['pt_pulse'] - dt / 0.45)
            k = 1 - h['pt_pulse']
            e = ease_out_back(_clamp(k * 1.6), 2.2)
            h['pt_tag'].setX(-0.08 * (1 - e))
            h['pt_tag'].setTransparency(TransparencyAttrib.MAlpha)
            h['pt_tag'].setAlphaScale(_clamp(k * 3.0))
        # rally pop
        if h['rally_pop'] > 0:
            h['rally_pop'] = max(0.0, h['rally_pop'] - dt / 0.3)
            k = h['rally_pop']
            h['rally_num'].setScale(0.034 * (1 + 0.35 * k * k))
        # rally / shot hint / prompt / minimap fades
        for key, node in (('rally', h['rally']), ('shot', h['shot']), ('prompt', h['prompt']), ('mm', h['mm'])):
            a, t = h[key + '_a'], h[key + '_t']
            if a != t:
                a = _approach(a, t, 10.0, dt)
                if abs(a - t) < 0.01:
                    a = t
                h[key + '_a'] = a
                node.setAlphaScale(a)
                if key == 'shot':
                    node.setX(-0.04 * (1 - a))
                if a <= 0:
                    node.stash()
        if h['mm_t'] > 0 and not h['mm_land'].isHidden():
            h['mm_land'].setScale(1.0 + 0.15 * math.sin(self._time * 8.0))
        if h['prompt_t'] > 0:
            pulse = 0.80 + 0.20 * (0.5 + 0.5 * math.sin(self._time * 3.2))
            h['prompt'].setAlphaScale(h['prompt_a'] * pulse)
        ca, ct = h['ctrl_a'], h['ctrl_t']
        if ca != ct:
            ca = _approach(ca, ct, 9.0, dt)
            if abs(ca - ct) < 0.01:
                ca = ct
            h['ctrl_a'] = ca
            h['ctrl'].setAlphaScale(ca)
            h['ctrl'].setX(0.30 * (1 - ease_out_cubic(ca)))
            if ca <= 0:
                h['ctrl'].stash()

    # ---- floating tags beside athletes
    def shot_tag(self, text, pos, color=(1, 1, 1, 1), heavy=False, side='right', duration=0.85, tag_key=None):
        """Compact floating tag beside an athlete (pos in aspect2d coordinates).

        White slanted chip with a colour flag on the athlete side and ink text; heavy tags are a
        solid colour block with white text and a hard ink drop shadow."""
        fx = self.L['fx']
        if tag_key is not None:
            prev = self._tags.get(tag_key)
            if prev is not None:
                pn, pbase = prev
                if not pn.isEmpty():
                    pbase[0] += 0.10 if heavy else 0.085
        color = _c4(color)
        vc = _vivid(color, heavy)
        n = fx.a['c'].attachNewNode('shot_tag')
        n.setTransparency(TransparencyAttrib.MAlpha)
        sc = 0.042 if heavy else 0.031
        tw = self._tw(text, sc)
        flag = 0.020 if heavy else 0.013
        padx = 0.026 if heavy else 0.018
        w = tw + padx * 2 + flag
        hh = sc * 0.62 + (0.016 if heavy else 0.010)
        if side == 'left':
            x0, x1 = -w, 0.0
        elif side == 'right':
            x0, x1 = 0.0, w
        else:
            x0, x1 = -w * 0.5, w * 0.5
        body = n.attachNewNode('body')
        sk = _skew(body, SK, 0, 0)
        T = _textures()
        if heavy:
            self._rect(sk, x0 + 0.014, -hh - 0.016, x1 + 0.014, hh - 0.016, (0.0, 0.01, 0.03, 0.55), c=0.0)
            self._rect(sk, x0, -hh, x1, hh, _vgrad(_bright(vc, 1.06), _lerpc(vc, INK, 0.18)), c=0.004)
            fc = WHITE if _on(vc) == WHITE else INK
            if side == 'left':
                self._rect(sk, x1 - flag, -hh, x1, hh, INK, c=0.0)
                self._rect(sk, x1 - flag - 0.008, -hh, x1 - flag - 0.004, hh, fc, c=0.0)
            else:
                self._rect(sk, x0, -hh, x0 + flag, hh, INK, c=0.0)
                self._rect(sk, x0 + flag + 0.004, -hh, x0 + flag + 0.008, hh, fc, c=0.0)
            fg = _on(vc)
            shine = Slice9(sk, T['sharp'], FS)
        else:
            self._shadow(sk, x0, -hh, x1, hh, a=0.30, off=(0.006, -0.010), sp=0.024)
            self._rect(sk, x0, -hh, x1, hh, _vgrad(WHITE, (0.94, 0.945, 0.955, 1)), c=0.004)
            if side == 'left':
                self._rect(sk, x1 - flag, -hh, x1, hh, vc, c=0.0)
            else:
                self._rect(sk, x0, -hh, x0 + flag, hh, vc, c=0.0)
            fg = INK
            shine = None
        if side == 'left':
            tx = x0 + padx + tw * 0.5
        else:
            tx = x0 + flag + padx + tw * 0.5
        self._text(body, text, tx, 0, sc, fg=fg, align='center', center=True, italic=SK * 0.55 if heavy else 0.0)
        px, py = float(pos[0]), float(pos[1])
        n.setPos(px, 0, py)
        base_z = [py]
        if tag_key is not None:
            self._tags[tag_key] = (n, base_z)
        dur = max(0.35, float(duration))
        rise = 0.07 if heavy else 0.05
        slide = 0.05 if side == 'right' else (-0.05 if side == 'left' else 0.0)

        def f(t):
            tt = t * dur
            k_in = _clamp(tt / (0.14 if heavy else 0.11))
            e_in = ease_out_back(k_in, 2.2 if heavy else 1.4)
            sx = _lerp(0.3, 1.0, e_in) if k_in < 1 else 1.0
            n.setScale(sx, 1, _lerp(0.7, 1.0, ease_out_cubic(k_in)) if k_in < 1 else 1.0)
            n.setX(px + slide * (1.0 - ease_out_cubic(k_in)))
            n.setZ(base_z[0] + rise * ease_out_cubic(t))
            fade = _clamp((1.0 - t) / 0.30)
            n.setAlphaScale(_clamp(k_in * 2.2) * fade)
            if shine is not None:
                ks = _clamp((tt - 0.10) / 0.40)
                if 0 < ks < 1:
                    shine.np.show()
                    bw = 0.06
                    u = _lerp(x0 - bw, x1, ease_in_out(ks))
                    a0, a1 = max(x0, u), min(x1, u + bw)
                    if a1 > a0 + 0.002:
                        shine.set(a0, -hh, a1, hh, 0.0, _hgrad((1, 1, 1, 0.0), (1, 1, 1, 0.45)))
                    else:
                        shine.np.hide()
                else:
                    shine.np.hide()

        def done():
            if tag_key is not None:
                cur = self._tags.get(tag_key)
                if cur is not None and cur[0] is n:
                    del self._tags[tag_key]
            n.removeNode()

        self._anim(dur, f, ease=None, done=done, owner='fx', node=n)

    def popup_at(self, text, pos, color=(1, 1, 1, 1), size='m', side='right', duration=None, tag_key=None):
        """Tag near a screen position. size: 's' / 'm' (white chip) or 'l' (heavy colour block)."""
        heavy = str(size).lower() in ('l', 'large', 'heavy', 'xl')
        if duration is None:
            duration = 1.0 if heavy else 0.85
        self.shot_tag(text, pos, color=color, heavy=heavy, side=side, duration=duration, tag_key=tag_key)

    def popup(self, text, color=(1, 1, 1, 1), scale=0.09, duration=0.9, pos=(0, 0.25)):
        """Big centred call-out (slanted colour block, white italic text)."""
        self.log.append(('popup', (text, color)))
        fx = self.L['fx']
        n = fx.a['c'].attachNewNode('popup')
        n.setTransparency(TransparencyAttrib.MAlpha)
        n.setPos(pos[0], 0, pos[1])
        color = _c4(color)
        vc = _vivid(color, True)
        scale = float(scale)
        w = self._tw(text, scale) + scale * 1.2
        hh = scale * 0.85
        sk = _skew(n, SK, 0, 0)
        self._rect(sk, -w * 0.5 + 0.016, -hh - 0.018, w * 0.5 + 0.016, hh - 0.018, (0.0, 0.01, 0.03, 0.45), c=0.0)
        self._rect(sk, -w * 0.5, -hh, w * 0.5, hh, _vgrad(_bright(vc, 1.06), _lerpc(vc, INK, 0.15)), c=0.006)
        self._rect(sk, -w * 0.5, -hh, -w * 0.5 + scale * 0.22, hh, INK, c=0.0)
        self._text(n, text, scale * 0.11, 0, scale, fg=_on(vc), align='center', center=True, italic=SK * 0.6)
        dur = max(0.3, float(duration))
        y0 = pos[1]

        def f(t):
            tt = t * dur
            k_in = _clamp(tt / 0.16)
            n.setScale(_lerp(1.5, 1.0, ease_out_back(k_in, 2.2)) if k_in < 1 else 1.0)
            n.setZ(y0 + 0.06 * ease_out_cubic(t))
            fade = _clamp((1.0 - t) / 0.35)
            n.setAlphaScale(_clamp(k_in * 1.6) * fade)

        self._anim(dur, f, ease=None, done=n.removeNode, owner='fx', node=n)

    # ---- point banner: slanted poster strip
    def banner(self, title, subtitle='', color=(1, 0.85, 0.2, 1), duration=1.6):
        self.log.append(('banner', (title, subtitle)))
        fx = self.L['fx']
        if self._banner is not None:
            old, old_anim = self._banner, self._banner_anim
            if old_anim is not None:
                old_anim.dead = True
            if not old.isEmpty():
                a0 = old.getColorScale()[3]
                self._anim(0.15, lambda t: old.setAlphaScale(a0 * (1 - t)), done=old.removeNode, owner='fx',
                           node=old)
        color = _c4(color)
        team = _team(color)
        col, dcol = {'P': (RED, RED_D), 'A': (BLUE, BLUE_D), 'N': (INK, (0.0, 0.0, 0.02, 1))}[team]
        accent = {'P': INK, 'A': INK, 'N': RED}[team]
        tag = {'P': 'POINT  ·  P1', 'A': 'POINT  ·  CPU', 'N': 'GAME'}[team]
        n = fx.a['c'].attachNewNode('banner')
        n.setTransparency(TransparencyAttrib.MAlpha)
        n.setZ(0.60)          # top of the screen, over the far stands - keeps the court clear
        n.setScale(0.62)
        self._banner = n
        T = _textures()
        ts = 0.112
        tw = self._tw(title, ts)
        bw = max(tw + 0.42, 1.0)
        sw = self._tw(subtitle, 0.040) + 0.20 if subtitle else 0.0
        bh0, bh1 = -0.010, 0.150
        # main colour block (slides in from the left)
        blk = n.attachNewNode('blk')
        bsk = _skew(blk, SK, 0, 0)
        self._rect(bsk, -bw * 0.5 + 0.022, bh0 - 0.022, bw * 0.5 + 0.022, bh1 - 0.022, (0.0, 0.01, 0.03, 0.40), c=0.0)
        self._rect(bsk, -bw * 0.5, bh0, bw * 0.5, bh1, _vgrad(_bright(col, 1.07), _lerpc(col, dcol, 0.45)), c=0.004)
        self._rect(bsk, -bw * 0.5, bh0, -bw * 0.5 + 0.030, bh1, accent, c=0.0)
        self._rect(bsk, -bw * 0.5 + 0.040, bh0, -bw * 0.5 + 0.048, bh1, (1, 1, 1, 0.85), c=0.0)
        self._rect(bsk, bw * 0.5 - 0.20, bh1 - 0.010, bw * 0.5, bh1 - 0.004, (1, 1, 1, 0.35), c=0.0)
        shine = Slice9(bsk, T['sharp'], FS)
        # tag chip on top-left of the block
        chip_n, _cw = self._chip(blk, -bw * 0.5 + 0.075, bh1 + 0.020, tag, accent if team != 'N' else RED,
                                 scale=0.020)
        cont = blk.attachNewNode('content')
        self._text(cont, title, 0.03, (bh0 + bh1) * 0.5, ts, fg=WHITE, align='center', center=True, italic=SK * 0.8)
        # subtitle strip (slides in from the right)
        strip = n.attachNewNode('strip')
        if subtitle:
            ssk = _skew(strip, SK, 0, 0)
            sx0 = -sw * 0.5 + 0.12
            sz0, sz1 = -0.082, -0.010
            self._rect(ssk, sx0 + 0.016, sz0 - 0.016, sx0 + sw + 0.016, sz1 - 0.016, (0.0, 0.01, 0.03, 0.32), c=0.0)
            self._rect(ssk, sx0, sz0, sx0 + sw, sz1, WHITE, c=0.004)
            self._rect(ssk, sx0 + sw - 0.018, sz0, sx0 + sw, sz1, col, c=0.0)
            self._text(strip, subtitle, sx0 + (sw - 0.018) * 0.5 + SK * -0.046, (sz0 + sz1) * 0.5, 0.040, fg=INK,
                       align='center', center=True)
            # thin accent stripes
            self._rect(ssk, sx0 + sw + 0.03, sz0, sx0 + sw + 0.10, sz0 + 0.010, accent if team != 'N' else RED, c=0.0)
        dur = max(0.6, float(duration))

        def f(t):
            tt = t * dur
            kin = _clamp(tt / 0.30)
            e = ease_out_back(kin, 1.3)
            blk.setX(-2.6 * (1 - e))
            blk.setSx(_lerp(1.35, 1.0, ease_out_cubic(kin)))
            ks = _clamp((tt - 0.08) / 0.30)
            strip.setX(2.6 * (1 - ease_out_back(ks, 1.2)))
            kc = ease_out_cubic(_clamp((tt - 0.12) / 0.25))
            cont.setX(0.20 * (1 - kc))
            cont.setAlphaScale(kc)
            chip_n.setAlphaScale(kc)
            ksh = _clamp((tt - 0.30) / 0.45)
            if 0 < ksh < 1:
                shine.np.show()
                sbw = 0.18
                u = _lerp(-bw * 0.5 - sbw, bw * 0.5, ease_in_out(ksh))
                a0, a1 = max(-bw * 0.5, u), min(bw * 0.5, u + sbw)
                if a1 > a0 + 0.002:
                    shine.set(a0, bh0, a1, bh1, 0.0, _hgrad((1, 1, 1, 0.0), (1, 1, 1, 0.30)))
                else:
                    shine.np.hide()
            else:
                shine.np.hide()
            ko = _clamp((tt - (dur - 0.32)) / 0.32)
            if ko > 0:
                eo = ease_in_cubic(ko)
                blk.setX(blk.getX() + 0.9 * eo)
                strip.setX(strip.getX() - 0.9 * eo)
            n.setAlphaScale(1.0 - ko)

        def done():
            if self._banner is n:
                self._banner = None
            n.removeNode()
        self._banner_anim = self._anim(dur, f, ease=None, done=done, owner='fx', node=n)

    # ---- rally / prompt / hint
    def _layout_rally(self):
        h = self.hud
        if h is None or h['rally_n'] <= 0:
            return
        K, ZC = h['sb_K'], h['sb_ZC']
        rz0, rz1 = h['rally_y']
        cz = (rz0 + rz1) * 0.5
        txt = '%d 拍' % h['rally_n']
        self._st(h['rally_num'], txt)
        lw = self._tw('RALLY', 0.020) + 0.036
        nw = self._tw(txt, 0.034) + 0.044
        x0 = 0.0
        h['rally_sh'].set(x0 - 0.01 + 0.008, rz0 - ZC - 0.012 - 0.01, x0 + lw + nw + 0.01 + 0.008, rz1 - ZC + 0.01 - 0.01,
                          0.02, (0.0, 0.01, 0.03, 0.30))
        h['rally_lbl_bg'].set(x0, rz0 - ZC, x0 + lw, rz1 - ZC, 0.004, INK)
        h['rally_bg'].set(x0 + lw, rz0 - ZC, x0 + lw + nw, rz1 - ZC, 0.004, VOLT)
        h['rally_lbl'].setPos(x0 + lw * 0.5 + K * (cz - ZC), cz - 0.020 * VC)
        h['rally_num'].setPos(x0 + lw + 0.022 + K * (cz - ZC), cz - 0.034 * VC)

    def set_rally(self, n):
        self._ensure_hud()
        h = self.hud
        n = int(n or 0)
        if n <= 0:
            h['rally_t'] = 0.0
            return
        if n != h['rally_n']:
            if h['rally_n'] > 0 and n > h['rally_n']:
                h['rally_pop'] = 1.0
            h['rally_n'] = n
            self._layout_rally()
        h['rally'].unstash()
        h['rally_t'] = 1.0

    def set_prompt(self, text):
        self._ensure_hud()
        h = self.hud
        if not text:
            h['prompt_t'] = 0.0
            return
        if getattr(h['prompt_txt'], '_ui_txt', None) != text:
            self._st(h['prompt_txt'], text)
            w = self._tw(text, 0.036) * 0.5 + 0.075
            hh = 0.038
            h['prompt_sh'].set(-w - 0.012 + 0.01, -hh - 0.012 - 0.014, w + 0.012 + 0.01, hh + 0.012 - 0.014, 0.024,
                               (0.0, 0.01, 0.03, 0.36))
            h['prompt_bg'].set(-w, -hh, w, hh, 0.004, _vgrad((0.15, 0.16, 0.20, 0.97), _alpha(INK, 0.97)))
            h['prompt_l'].set(-w, -hh, -w + 0.022, hh, 0.0, RED)
            h['prompt_r'].set(w - 0.010, -hh, w, hh, 0.0, BLUE)
        h['prompt'].unstash()
        h['prompt_t'] = 1.0

    def set_shot_hint(self, text):
        self._ensure_hud()
        h = self.hud
        if not text:
            h['shot_t'] = 0.0
            return
        if getattr(h['shot_txt'], '_ui_txt', None) != text:
            self._st(h['shot_txt'], text)
            x0 = 0.07
            fw = 0.07
            w = fw + 0.022 + self._tw(text, 0.031) + 0.03
            hh = 0.028
            h['shot_sh'].set(x0 - 0.01 + 0.006, -hh - 0.01 - 0.008, x0 + w + 0.01 + 0.006, hh + 0.01 - 0.008, 0.02,
                             (0.0, 0.01, 0.03, 0.26))
            h['shot_bg'].set(x0, -hh, x0 + w, hh, 0.004, _vgrad(WHITE, (0.95, 0.955, 0.965, 1)))
            h['shot_flag'].set(x0, -hh, x0 + fw, hh, 0.004, INK)
            h['shot_ic'].setX(x0 + fw * 0.5)
            h['shot_txt'].setX(x0 + fw + 0.022)
        h['shot'].unstash()
        h['shot_t'] = 1.0

    def toggle_controls(self):
        self._ensure_hud()
        h = self.hud
        h['ctrl_on'] = not h['ctrl_on']
        h['ctrl_t'] = 1.0 if h['ctrl_on'] else 0.0
        if h['ctrl_on']:
            h['ctrl'].unstash()

    # ================================================================== modal screens
    def _modal_dim(self, layer, alpha=0.6, accent=None, accent2=None):
        T = _textures()
        d = Slice9(layer.bg, T['sharp'], FS)
        d.set(-4, -2, 4, 2, 0, (0.02, 0.03, 0.06, alpha))
        if accent is not None:
            band = layer.a['c'].attachNewNode('band')
            band.setR(-14)
            self._rect(band, -4.0, -0.26, 4.0, 0.16, _alpha(accent, 0.88), c=0.0)
            self._rect(band, -4.0, 0.19, 4.0, 0.212, _alpha(WHITE, 0.85), c=0.0)
            self._rect(band, -4.0, -0.315, 4.0, -0.29, _alpha(accent2 or INK, 0.95), c=0.0)
            return d, band
        return d, None

    def show_pause(self, on_resume, on_restart, on_menu):
        L = self.L['pause']
        self._kill_anims('pause')
        L.clear()
        _d, band = self._modal_dim(L, 0.55, accent=RED, accent2=BLUE)
        c = L.a['c']
        box = c.attachNewNode('box')
        box.setTransparency(TransparencyAttrib.MAlpha)
        w = 0.90
        y0, y1 = -0.40, 0.40
        Card(box, -w / 2, y0, w / 2, y1, col=_vgrad(WHITE, (0.94, 0.945, 0.955, 1)), shadow=0.45, c=0.010,
             sh_off=(0.016, -0.024), sh_spread=0.07)
        hsk = _skew(box, SK, 0, 0.36)
        self._rect(hsk, -w / 2 - 0.06 + 0.018, -0.085 - 0.018, 0.12 + 0.018, 0.085 - 0.018, (0.0, 0.01, 0.03, 0.30),
                   c=0.0)
        self._rect(hsk, -w / 2 - 0.06, -0.085, 0.12, 0.085, _vgrad(_bright(RED, 1.05), _lerpc(RED, RED_D, 0.4)), c=0.004)
        self._rect(hsk, 0.14, -0.085, 0.175, 0.085, INK, c=0.0)
        self._text(box, '暂停', -w / 2 + 0.02, 0.36, 0.105, fg=WHITE, center=True, italic=SK * 0.8)
        self._text(box, 'GAME', 0.215, 0.385, 0.026, fg=INK3, center=True, italic=SK * 0.6)
        self._text(box, 'PAUSED', 0.215, 0.345, 0.034, fg=INK, center=True, italic=SK * 0.6)
        bw, bh = 0.64, 0.094
        self._button('pause', box, -bw / 2, 0.135, bw, bh, '继续游戏', on_resume, style='primary', align='center',
                     text_scale=0.046)
        self._button('pause', box, -bw / 2, 0.005, bw, bh, '重新开始', on_restart, align='center')
        self._button('pause', box, -bw / 2, -0.125, bw, bh, '返回主菜单', on_menu, align='center')
        fz = -0.30
        cw_ = self._tw('Esc', 0.020) + 0.032
        tx = self._tw('按      继续比赛', 0.028)
        x = -tx * 0.5
        self._text(box, '按', x, fz, 0.028, fg=INK3, center=True)
        self._chip(box, x + self._tw('按 ', 0.028), fz, 'Esc', INK, scale=0.020)
        self._text(box, '继续比赛', x + self._tw('按 ', 0.028) + cw_ + 0.012, fz, 0.028, fg=INK3, center=True)
        L.show(speed=7.0)
        self._anim(0.32, lambda t: (box.setScale(_lerp(0.9, 1.0, t)), box.setZ(-0.05 * (1 - t))), owner='pause',
                   ease=ease_out_back)
        if band is not None:
            self._anim(0.40, lambda t: band.setX(-3.0 * (1 - t)), owner='pause')

    def hide_pause(self):
        L = self.L['pause']
        if L.visible:
            L.hide(speed=8.0, on_hidden=lambda: (self._kill_anims('pause'), L.clear()))

    def show_end(self, won, stats, on_again, on_menu):
        self.log.append(('show_end', (won, dict(stats or {}))))
        L = self.L['end']
        self._kill_anims('end')
        L.clear()
        tc = RED if won else BLUE
        tcd = RED_D if won else BLUE_D
        _d, band = self._modal_dim(L, 0.62, accent=tc, accent2=INK if won else RED)
        stats = dict(stats or {})
        c = L.a['c']
        box = c.attachNewNode('box')
        box.setTransparency(TransparencyAttrib.MAlpha)
        rows = [(str(k), str(v)) for k, v in stats.items() if k != '比分']
        sc = str(stats.get('比分', ''))
        row_h = 0.066
        w = 1.24
        z_score = -0.42
        z_div = -0.50 if sc else -0.36
        z_tab = z_div - 0.085
        table_bot = z_tab - len(rows) * row_h
        H = -(table_bot - 0.19)
        ytop = min(0.95, H * 0.5 + 0.06)
        inner = box.attachNewNode('inner')
        inner.setZ(ytop)
        Card(inner, -w / 2, -H, w / 2, -0.12, col=_vgrad(WHITE, (0.95, 0.955, 0.965, 1)), shadow=0.45, c=0.010,
             sh_off=(0.016, -0.024), sh_spread=0.07)
        # hero block
        hero = inner.attachNewNode('hero')
        hsk = _skew(hero, SK, 0, -0.17)
        hx0, hx1 = -w / 2 - 0.08, w / 2 - 0.02
        self._rect(hsk, hx0 + 0.018, -0.15 - 0.016, hx1 + 0.018, 0.15 - 0.016, (0.0, 0.01, 0.03, 0.22), c=0.0)
        self._rect(hsk, hx0, -0.15, hx1, 0.15, _vgrad(_bright(tc, 1.06), _lerpc(tc, tcd, 0.45)), c=0.005)
        self._rect(hsk, hx1 + 0.016, -0.15, hx1 + 0.05, 0.15, INK, c=0.0)
        self._rect(hsk, hx1 + 0.062, -0.15, hx1 + 0.074, 0.15, tc, c=0.0)
        self._rect(hsk, hx0, -0.15, hx0 + 0.035, 0.15, INK, c=0.0)
        title = '胜利！' if won else '惜败'
        tn = hero.attachNewNode('title')
        tn.setPos(-w / 2 + 0.05, 0, -0.17)
        self._text(tn, title, 0, 0, 0.175, fg=WHITE, center=True, italic=SK * 0.85, shadow=(0, 0, 0.03, 0.25))
        self._text(hero, 'VICTORY' if won else 'DEFEAT', w / 2 - 0.09, -0.135, 0.062, fg=WHITE, align='right',
                   center=True, italic=SK * 0.85)
        self._text(hero, EVENT_NAME + ' · ' + ('冠军' if won else '再接再厉'), w / 2 - 0.105, -0.215, 0.024,
                   fg=(1, 1, 1, 0.85), align='right', center=True)
        if sc:
            self._text(inner, sc, 0, z_score, 0.085, fg=INK, align='center', center=True, italic=SK * 0.8)
            half = self._tw(sc, 0.085) * 0.5
            for x0, col, name, al in ((-half - 0.07, RED, '你', 'right'), (half + 0.07, BLUE, '电脑', 'left')):
                self._chip(inner, x0, z_score, name, col, scale=0.034, padx=0.03, align=al)
        tx0, tx1 = -w / 2 + 0.07, w / 2 - 0.07
        self._rect(inner, tx0, z_div, tx1, z_div + 0.003, LINE, c=0.0)
        self._rect(inner, tx0, z_div, tx0 + 0.12, z_div + 0.005, tc, c=0.0)
        if rows:
            self._text(inner, '比赛数据', tx0 + 0.02, z_div - 0.045, 0.030, fg=INK, center=True)
            self._text(inner, 'MATCH STATS', tx0 + 0.04 + self._tw('比赛数据', 0.030), z_div - 0.046, 0.019, fg=INK3,
                       center=True)
            hx = tx1 - 0.03
            self._text(inner, '电脑', hx, z_div - 0.045, 0.026, fg=BLUE, align='right', center=True)
            hx -= self._tw('电脑', 0.026) + 0.014
            self._text(inner, '/', hx, z_div - 0.045, 0.026, fg=INK3, align='right', center=True)
            hx -= self._tw('/', 0.026) + 0.014
            self._text(inner, '你', hx, z_div - 0.045, 0.026, fg=RED, align='right', center=True)
        z = z_tab
        for i, (k, v) in enumerate(rows):
            if i % 2 == 0:
                self._rect(inner, tx0, z - row_h, tx1, z, (0.0, 0.02, 0.06, 0.045), c=0.004)
            cz = z - row_h * 0.5
            self._text(inner, k, tx0 + 0.03, cz, 0.033, fg=INK2, center=True)
            self._text(inner, v, tx1 - 0.03, cz, 0.036, fg=INK, align='right', center=True)
            z -= row_h
        bw, bh = 0.46, 0.094
        by = -H + 0.095
        self._button('end', inner, -bw - 0.03, by, bw, bh, '再来一局', on_again, style='primary', align='center',
                     text_scale=0.044)
        self._button('end', inner, 0.03, by, bw, bh, '返回主菜单', on_menu, align='center')
        L.show(speed=4.0)
        box.setZ(-0.12)
        self._anim(0.45, lambda t: box.setZ(-0.12 * (1 - t)), owner='end')
        self._anim(0.45, lambda t: (hero.setX(-2.4 * (1 - t))), delay=0.05, owner='end',
                   ease=lambda k: ease_out_back(k, 1.2))
        self._anim(0.55, lambda t: tn.setScale(_lerp(1.6, 1.0, t)), delay=0.2, owner='end', ease=ease_out_back)
        if band is not None:
            self._anim(0.5, lambda t: band.setX(3.0 * (1 - t)), owner='end')

    def hide_end(self):
        L = self.L['end']
        if L.visible:
            L.hide(speed=6.0, on_hidden=lambda: (self._kill_anims('end'), L.clear()))

    # ================================================================== teardown
    def destroy_all(self):
        self._anims = []
        for L in self.L.values():
            L.clear()
        self.root.removeNode()
        self.hud = None
        self.menu = None
        self._banner = None
        self._tags = {}
        self.L = {}
