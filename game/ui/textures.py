"""Runtime-generated UI textures and the CJK font loader."""
import math
import os
from panda3d.core import PNMImage, Texture, SamplerState, TextNode, DynamicTextFont, Filename
from .theme import _clamp, _lerp, ease_in_out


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
