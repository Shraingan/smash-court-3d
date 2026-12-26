"""Spectators: textured, vertex-coloured people animated one by one on the GPU.

A person is a handful of cached parts (torso, head, hair, arms, legs, prop) in three levels of detail.
Placing a part only concatenates byte blocks: the vertex shader does the seat transform and all motion
(breathing, clapping, stick / flag waving, raised arms, standing up, stadium wave, heads following play),
so a whole stand block is one Geom and a frame costs two shader inputs.

Stand contract (architecture.py): dict(name, pos, h, width, rows, rise, tread, aisles); local +Y faces the
court, row r has its floor at z = (r + 1) * rise and its centre at y = -r * tread.  Person space: seat pan
top z = 0.117, floor z = -0.14, facing +Y.
"""
import array
import math
import os
import random
import struct

from panda3d.core import (BoundingBox, ColorBlendAttrib, Filename, Geom, GeomEnums, GeomNode, GeomTriangles,
                          GeomVertexArrayFormat, GeomVertexData, GeomVertexFormat, NodePath, OmniBoundingVolume,
                          PNMImage, PNMTextMaker, Point3, SamplerState, Shader, TransparencyAttrib, Vec3)

from .. import boot
from ..view import shaders as S
from .common import tex_from

# --------------------------------------------------------------------------------------- palettes
_CASUAL = [((0.12, 0.17, 0.32), 12), ((0.22, 0.25, 0.30), 11), ((0.14, 0.15, 0.20), 9), ((0.88, 0.88, 0.89), 11),
           ((0.80, 0.73, 0.61), 9), ((0.50, 0.42, 0.68), 7), ((0.36, 0.20, 0.42), 5), ((0.18, 0.38, 0.29), 6),
           ((0.32, 0.50, 0.68), 9), ((0.72, 0.38, 0.27), 5), ((0.86, 0.66, 0.24), 5), ((0.80, 0.52, 0.58), 5),
           ((0.45, 0.58, 0.50), 5), ((0.50, 0.38, 0.28), 5)]
_TEAM = {"red": (0.80, 0.11, 0.13), "blue": (0.10, 0.29, 0.74)}
_ACCENT = [(0.90, 0.74, 0.30), (0.93, 0.93, 0.95), (0.60, 0.48, 0.82), (0.78, 0.20, 0.24), (0.20, 0.34, 0.62)]
_PANTS = [(0.15, 0.21, 0.34), (0.16, 0.17, 0.21), (0.10, 0.12, 0.19), (0.42, 0.36, 0.28), (0.28, 0.36, 0.48)]
_SKIN = [(1.0, 0.82, 0.69), (0.98, 0.78, 0.63), (0.95, 0.73, 0.57), (1.0, 0.84, 0.73), (0.93, 0.72, 0.56),
         (0.80, 0.58, 0.43), (0.62, 0.43, 0.31), (0.46, 0.32, 0.24)]
_HAIR = [(0.07, 0.065, 0.07), (0.10, 0.075, 0.065), (0.16, 0.10, 0.07), (0.30, 0.18, 0.11), (0.50, 0.36, 0.20),
         (0.36, 0.15, 0.09)]
_GREY = [(0.58, 0.58, 0.60), (0.42, 0.42, 0.44), (0.74, 0.73, 0.71)]
_HATS = [(0.14, 0.20, 0.40), (0.20, 0.21, 0.25), (0.44, 0.30, 0.60), (0.62, 0.17, 0.20), (0.86, 0.82, 0.74)]
_STICKS = [(0.80, 0.58, 1.00), (1.00, 0.84, 0.32), (0.36, 0.90, 1.00)]
_STICK_TEAM = {"red": (1.00, 0.30, 0.32), "blue": (0.32, 0.62, 1.00)}
_WHITE = (1.0, 1.0, 1.0)


def _tint(rgb, rng, k=1.0, spread=0.08):
    f = k * rng.uniform(1.0 - spread, 1.0 + spread)
    return rgb[0] * f, rgb[1] * f, rgb[2] * f


# --------------------------------------------------------------------------------------- texture atlas
# 1024 x 512, 128 px cells.  Row 0: faces, row 1: shirts (both unrolled, front in the middle),
# row 2: four hand banners (256 px), row 3: two flags, fan, white cell, long banner (512 px).
_AW, _AH, _C = 1024, 512, 128
_FACES = 8
_BANNERS = [("加油", (0.80, 0.10, 0.14), (1.0, 0.92, 0.45)), ("必胜", (0.13, 0.28, 0.72), (1.0, 1.0, 1.0)),
            ("好球！", (0.97, 0.80, 0.24), (0.50, 0.07, 0.16)), ("冲鸭", (0.96, 0.95, 0.98), (0.42, 0.20, 0.72))]
_FONTS = [("C:/Windows/Fonts/msyhbd.ttc", 0), ("C:/Windows/Fonts/msyh.ttc", 0), ("C:/Windows/Fonts/simhei.ttf", 0),
          ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 2)]
_ATLAS = _MAKER = None


def _rect(img, x, y, w, h, col):
    p = PNMImage(int(w), int(h), 3)
    p.fill(*col)
    img.copySubImage(p, int(x), int(y))


def _blob(img, cx, cy, rx, ry, col, soft=1.0, half=0, power=2.0):
    """Soft superellipse; half = 1 / -1 keeps only the lower / upper half."""
    for y in range(int(cy - ry - 1), int(cy + ry + 2)):
        if half * (y - cy) < 0:
            continue
        for x in range(int(cx - rx - 1), int(cx + rx + 2)):
            d = (abs((x - cx) / rx) ** power + abs((y - cy) / ry) ** power) ** (1.0 / power)
            a = min(1.0, max(0.0, (1.0 - d) * min(rx, ry) * soft + 0.5))
            if a > 0.0:
                c = img.getXel(x, y)
                img.setXel(x, y, *(c[k] + (col[k] - c[k]) * a for k in range(3)))


def _draw_face(img, k):
    """Face k multiplied by the skin colour: brows, eyes, nose, mouth; glasses, beard, make-up by index."""
    x0, y0 = k * _C, 0
    _rect(img, x0, y0, _C, _C, (0.95, 0.95, 0.95))
    cx = x0 + 63.5
    female, glasses, beard = k in (4, 5, 6), k in (2, 6), k in (1, 2)
    if beard:
        _blob(img, cx, 100, 27, 20, (0.42, 0.36, 0.34) if k == 2 else (0.74, 0.70, 0.70), 0.12)
        _blob(img, cx, 88, 13, 7, (0.90, 0.88, 0.88), 0.2)
    _blob(img, cx, 116, 34, 9, (0.80, 0.71, 0.69), 0.15)                       # shade under the chin
    for s in (-1, 1):
        ex = cx + s * 14.5
        _blob(img, ex, 58, 10, 8, (0.80, 0.70, 0.68), 0.18)                    # eye socket
        _blob(img, cx + s * 21, 78, 10, 7, (1.0, 0.76, 0.72) if female else (0.97, 0.84, 0.80), 0.12)
        if k in (3, 5):                                                        # laughing, eyes closed
            _blob(img, ex, 60, 7, 5, (0.12, 0.07, 0.06), 0.8, half=-1)
            _blob(img, ex, 62, 6.5, 4, (0.90, 0.80, 0.78), 0.8)
        else:
            _blob(img, ex, 59, 7.5, 4.6, (1.0, 1.0, 1.0), 0.8)
            _blob(img, ex - s * 0.5, 59, 3.8, 4.4, (0.10, 0.06, 0.05), 0.8)
            _blob(img, ex, 55.5, 8.4, 2.4, (0.12, 0.08, 0.08), 0.8, half=-1)   # lash line
        _blob(img, ex + s, 48 if k != 3 else 46, 9, 2.0 if female else 3.0,
              (0.55, 0.54, 0.54) if k == 7 else (0.16, 0.11, 0.10), 0.6)
        if glasses:
            _blob(img, ex, 60, 12.5, 9.5, (0.08, 0.08, 0.10), 0.9, power=3.2)
            _blob(img, ex, 60, 10.3, 7.4, (0.90, 0.92, 0.96), 0.9, power=3.2)
            _blob(img, ex, 60, 4.0, 4.6, (0.12, 0.08, 0.07), 0.6)
            _rect(img, cx + (12 if s > 0 else -42), 57, 30, 2, (0.12, 0.12, 0.14))
    if glasses:
        _rect(img, cx - 3, 57, 7, 2, (0.08, 0.08, 0.10))
    _blob(img, cx, 77, 6.5, 3.0, (0.66, 0.50, 0.46), 0.4, half=1)              # nose
    lip = (0.80, 0.26, 0.28) if female else (0.68, 0.36, 0.34)
    if k in (3, 5):
        _blob(img, cx, 90, 11, 9, lip, 0.8, half=1)
        _blob(img, cx, 91, 9, 6.6, (0.24, 0.05, 0.06), 0.8, half=1)
        _rect(img, cx - 7, 91, 15, 2, (1.0, 1.0, 1.0))
    elif k in (1, 4, 6):
        _blob(img, cx, 90, 10, 4.2, lip, 0.7, half=1)
        _blob(img, cx, 89, 9, 2.0, (0.95, 0.85, 0.83), 0.7)
    else:
        _blob(img, cx, 91, 8.5, 2.2, lip, 0.7)


def _draw_shirts(img):
    """Shirt cells: 0 plain, 1 stripes, 2 chest band, 3 team jersey, 4 plaid, 5 hoodie (tinted); 6, 7 open jackets."""
    y0, w, d = _C, _WHITE, (0.36, 0.36, 0.42)
    for k in range(6):
        _rect(img, k * _C, y0, _C, _C, w)
    for k in range(8):
        _rect(img, _C + 0, y0 + k * 16, _C, 6, d)
    _rect(img, 2 * _C, y0 + 34, _C, 30, d)
    _rect(img, 2 * _C, y0 + 68, _C, 5, d)
    for x in (24, 92):
        _rect(img, 3 * _C + x, y0 + 26, 12, 102, (1.0, 1.0, 1.0))
        _rect(img, 3 * _C + x + 3, y0 + 26, 6, 102, d)
    _rect(img, 3 * _C, y0 + 14, _C, 5, d)
    for x in range(8):
        _rect(img, 4 * _C + x * 16, y0, 6, _C, (0.62, 0.62, 0.66))
        _rect(img, 4 * _C, y0 + x * 16, _C, 5, (0.50, 0.50, 0.56))
        _rect(img, 4 * _C + x * 16 + 10, y0, 1, _C, (1.0, 0.72, 0.62))
    ox = 5 * _C
    _rect(img, ox + 63, y0 + 20, 2, 108, (0.45, 0.45, 0.50))
    _rect(img, ox + 44, y0 + 88, 40, 2, (0.62, 0.62, 0.66))
    _rect(img, ox, y0 + 116, _C, 12, (0.80, 0.80, 0.82))
    for x in (56, 70):
        _rect(img, ox + x, y0 + 22, 2, 26, (0.70, 0.70, 0.72) if x == 56 else (0.62, 0.62, 0.66))
    for k, jac, tee in ((6, (0.13, 0.18, 0.34), (0.92, 0.92, 0.93)), (7, (0.62, 0.49, 0.33), (0.74, 0.16, 0.18))):
        ox = k * _C
        _rect(img, ox, y0, _C, _C, jac)
        for r in range(110):                                                   # V opening over the tee
            h = 2.5 + min(9.5, r * 0.4)
            _span(img, ox + 64 - h - 3, ox + 64 + h + 3, y0 + r + 18, tuple(c * 0.66 for c in jac))
            _span(img, ox + 64 - h, ox + 64 + h, y0 + r + 18, tee)
        for x in (38, 84):
            _rect(img, ox + x, y0 + 84, 10, 2, tuple(c * 0.6 for c in jac))


def _span(img, x0, x1, y, col):
    """One pixel row from x0 to x1 with smooth ends."""
    a, b = math.ceil(x0), math.floor(x1)
    if b > a:
        _rect(img, a, y, b - a, 1, col)
    for x, k in ((a - 1, a - x0), (b, x1 - b)):
        if k > 0.0:
            c = img.getXel(x, y)
            img.setXel(x, y, *(c[i] + (col[i] - c[i]) * k for i in range(3)))


_FONT_PX = 80


def _draw_text(img, s, cx, base, px, col):
    """Centred text with its baseline at y = base; skipped when no CJK font is installed."""
    global _MAKER
    if _MAKER is None:                                                         # opening the font is the slow part
        font = next(((p, i) for p, i in _FONTS if os.path.exists(p)), None)
        _MAKER = PNMTextMaker(Filename.fromOsSpecific(font[0]), font[1]) if font else False
        if _MAKER:
            _MAKER.setPixelSize(_FONT_PX)
            _MAKER.setAlign(PNMTextMaker.A_center)
            _MAKER.setFg((1, 1, 1, 1))
    if not _MAKER or not _MAKER.isValid():
        return
    w, h, k = _FONT_PX * (len(s) + 1), _FONT_PX * 3 // 2, px / _FONT_PX
    big = PNMImage(w, h, 3)
    _MAKER.generateInto(s, big, w // 2, _FONT_PX)
    mask = PNMImage(int(w * k), int(h * k), 3)
    mask.boxFilterFrom(0.5, big)
    ink = PNMImage(mask.getXSize(), mask.getYSize(), 4)
    ink.fill(*col)
    ink.copyChannel(mask, 0, 3)
    img.blendSubImage(ink, int(cx - w * k / 2), int(base - _FONT_PX * k))


def _atlas():
    global _ATLAS
    if _ATLAS is not None:
        return _ATLAS
    img = PNMImage(_AW, _AH, 3)
    img.fill(1.0, 1.0, 1.0)
    for k in range(_FACES):
        _draw_face(img, k)
    _draw_shirts(img)
    _draw_text(img, "8", 3 * _C + 64, _C + 76, 52, (0.36, 0.36, 0.42))                    # jersey number
    y0 = 2 * _C
    for k, (s, bg, fg) in enumerate(_BANNERS):
        _rect(img, k * 256, y0, 256, _C, fg)
        _rect(img, k * 256 + 7, y0 + 7, 242, _C - 14, bg)
        _draw_text(img, s, k * 256 + 128, y0 + 96, 92 if len(s) < 3 else 74, fg)
    y0 = 3 * _C
    for k, (a, b) in enumerate((((0.84, 0.13, 0.16), (1.0, 0.86, 0.36)), ((0.13, 0.32, 0.78), (0.95, 0.96, 1.0)))):
        ox = k * _C                                                            # flags: striped border, one word
        _rect(img, ox, y0, _C, _C, a)
        for y, h, c in ((0, 12, b), (17, 5, b), (106, 5, b), (116, 12, b)):
            _rect(img, ox, y0 + y, _C, h, c)
        _draw_text(img, "胜燃"[k], ox + 64, y0 + 90, 72, b)
    ox = 2 * _C                                                                # paper fan
    _rect(img, ox, y0, _C, _C, (0.96, 0.90, 0.80))
    _blob(img, ox + 64, y0 + 64, 50, 50, (0.86, 0.22, 0.24), 0.8)
    _blob(img, ox + 64, y0 + 64, 42, 42, (0.99, 0.95, 0.88), 0.8)
    _draw_text(img, "赞", ox + 64, y0 + 88, 66, (0.80, 0.14, 0.18))
    _rect(img, 512, y0, 512, _C, (0.98, 0.84, 0.36))
    _rect(img, 512, y0 + 7, 512, _C - 14, (0.74, 0.07, 0.12))
    _draw_text(img, "极速羽球 全场加油", 768, y0 + 84, 56, (1.0, 0.92, 0.50))
    _ATLAS = tex_from(img, "crowd_atlas", aniso=4)
    sampler = SamplerState(_ATLAS.getDefaultSampler())
    sampler.setMaxLod(4)                                                       # deeper mips would mix cells
    _ATLAS.setDefaultSampler(sampler)
    return _ATLAS


def _cell(col, row):
    """Texcoord offset (lower left corner) of an atlas cell."""
    return col * _C / _AW, 1.0 - (row + 1) * _C / _AH


_BLANK = _cell(3.5, 3)
_BLANK = (_BLANK[0], _BLANK[1] + 0.5 * _C / _AH)
_CU, _CV = _C / _AW, _C / _AH

# --------------------------------------------------------------------------------------- shader
_ANIM = """
in vec3 a_up;      // offset to the raised-arms pose
in vec3 a_stand;   // offset to the standing pose
in vec4 a_limb;    // signed hand weight (beyond 1: loose cloth), head weight, occlusion, glow
in vec4 a_seat;    // x, y, z, yaw
in vec4 a_who;     // phase, girth, height, motion kind
in vec4 a_life;    // look yaw, excitement threshold, follows play, wave angle
in vec2 a_cell;
uniform vec4 u_crowd;   // time, excitement, clap phase, stick phase
out float v_glow;
vec4 c_pos;
vec3 c_nrm;
vec2 rot(vec2 p, float a) { float c = cos(a), s = sin(a); return vec2(p.x * c - p.y * s, p.x * s + p.y * c); }
void crowd() {
  vec3 p = p3d_Vertex.xyz;
  vec3 n = p3d_Normal;
  float t = u_crowd.x, ex = u_crowd.y, ph = a_who.x * 6.2832, kind = a_who.w;
  float hand = abs(a_limb.x), grip = min(hand, 1.0), th = a_life.y;
  float wave = pow(max(0.0, sin(t * 3.2 - a_life.w * 2.2)), 3.0) * smoothstep(0.55, 0.9, ex);
  float whim = smoothstep(0.93, 1.0, sin(t * 0.37 + ph * 5.0)) * 0.55;       // someone always reacts
  float up = smoothstep(th, th + 0.28, ex + 0.10 * sin(t * 0.9 + ph * 3.0));
  wave *= step(th, 2.0);
  up = clamp(max(max(up, wave), whim * step(th, 0.75)), 0.0, 1.0);
  float st = th < 0.0 ? 1.0 : clamp(max(smoothstep(th + 0.12, th + 0.40, ex), wave * 0.9), 0.0, 1.0);
  p += a_up * up;
  if (kind == 1.0) {
    float busy = max(up, smoothstep(0.35, 0.8, sin(t * 0.5 + ph * 1.9)) * 0.8);
    float c = 0.5 + 0.5 * sin(u_crowd.z * (0.88 + 0.24 * a_who.x) + ph);
    p.x += -sign(a_limb.x) * grip * (0.028 - 0.085 * (1.0 - c) * busy);
    p.z += grip * 0.03 * c * busy;
  } else if (kind == 2.0) {
    float c = sin(u_crowd.w + ph * 0.35);
    p.x += grip * (0.03 + 0.10 * up) * c * (1.0 + 0.7 * step(1.01, hand) * (hand - 1.0));
    p.z += grip * (0.02 + 0.07 * up) * abs(cos(u_crowd.w * 0.5 + ph));
  } else if (kind == 3.0) {
    p.x += hand * sin(t * 3.0 + ph) * (0.02 + 0.09 * up);
    p.y += max(hand - 1.0, 0.0) * 0.10 * sin(t * 7.0 + ph + p.x * 16.0);
  } else if (kind == 4.0) {
    p.x += max(a_limb.x, 0.0) * sin(t * (7.0 + 3.0 * a_who.x) + ph) * 0.05;
  } else {
    p.z += grip * 0.010 * sin(t * 1.1 + ph * 4.0);
  }
  float look = a_life.x * (1.0 - 0.7 * up) + a_life.z * sin(t * 1.15 + 0.25 * sin(ph))
             + 0.16 * sin(t * 0.41 + ph * 3.0);
  look *= a_limb.y;
  p.xy = vec2(0.0, -0.03) + rot(p.xy - vec2(0.0, -0.03), look);
  p.z += a_limb.y * 0.006 * sin(t * 2.3 + ph * 2.0);
  p.xy *= mix(a_who.y, 1.0, 0.75 * a_limb.y);
  p.z = 0.13 + (p.z - 0.13) * a_who.z;
  float above = max(p.z - 0.15, 0.0);
  p.x += above * (0.030 * sin(t * 0.62 + ph) + 0.05 * ex * sin(t * 2.6 + ph * 2.0));
  p.y += above * (0.025 * sin(t * 0.47 + ph * 2.0) + 0.10 * ex * (1.0 - st));
  p += a_stand * st;
  p.z += st * ex * 0.055 * abs(sin(t * (4.3 + a_who.x) + ph)) * smoothstep(-0.05, 0.5, p.z);
  float yaw = a_seat.w;
  p.xy = rot(p.xy, yaw);
  n.xy = rot(n.xy, yaw + look);
  c_pos = vec4(p + a_seat.xyz, 1.0);
  c_nrm = n;
  v_glow = a_limb.w * (0.86 + 0.30 * ex);
}
"""

_FLASH_VERT = """
#version 130
uniform mat4 p3d_ModelViewMatrix;
uniform mat4 p3d_ProjectionMatrix;
uniform vec4 u_crowd;
in vec4 p3d_Vertex;
in vec2 p3d_MultiTexCoord0;
in vec4 a_life;    // period, offset, lowest excitement, size
out vec2 v_uv;
out float v_a;
void main() {
  float u = mod(u_crowd.x + a_life.y, a_life.x) / 0.2;
  v_a = u < 1.0 ? min(u / 0.18, exp(-(u - 0.18) * 5.2)) : 0.0;
  v_a *= a_life.z > 0.0 ? clamp((u_crowd.y - a_life.z) / 0.25, 0.0, 1.0) : 0.8;
  v_uv = p3d_MultiTexCoord0;
  vec4 c = p3d_ModelViewMatrix * p3d_Vertex;
  c.xy += v_uv * a_life.w * (0.13 + 0.31 * v_a);
  gl_Position = v_a > 0.01 ? p3d_ProjectionMatrix * c : vec4(2.0, 2.0, 2.0, 1.0);
}
"""
_FLASH_FRAG = """
#version 130
uniform vec4 p3d_ColorScale;
in vec2 v_uv;
in float v_a;
out vec4 o_color;
void main() {
  float r = length(v_uv);
  vec2 star = exp(-abs(v_uv.yx) * 14.0) * pow(max(vec2(1.0) - abs(v_uv), vec2(0.0)), vec2(1.25));
  float a = exp(-r * r * 6.5) * max(0.0, 1.0 - r) + 0.65 * pow(max(0.0, 1.0 - r), 2.2) + 0.72 * (star.x + star.y);
  o_color = vec4(vec3(0.96, 0.97, 1.0) * p3d_ColorScale.rgb, min(a, 1.0) * v_a);
}
"""


def _crowd_shader():
    """The arena lighting shader with the crowd motion in front of it."""
    head, body = S.VERT.split("void main() {")
    body = body.replace("p3d_Vertex", "c_pos").replace("p3d_Normal;", "c_nrm;")
    body = body.replace("v_col = p3d_Color", "v_col = vec4(p3d_Color.rgb * a_limb.z, p3d_Color.a)")
    body = body.replace("v_uv = p3d_MultiTexCoord0", "v_uv = p3d_MultiTexCoord0 + a_cell")
    frag = S.FRAG.replace("uniform vec3 u_sky;", "in float v_glow;\nuniform vec3 u_sky;", 1)
    frag = frag.replace("if (u_unlit > 0.5)", "if (v_glow > 0.4) { o_color = vec4(base.rgb * v_glow, base.a); return; }\n"
                        "  if (u_unlit > 0.5)", 1)
    return Shader.make(Shader.SL_GLSL, head + _ANIM + "void main() {\n  crowd();" + body, frag)


# --------------------------------------------------------------------------------------- mesh parts
_UP = (0.0, 0.16, 0.40)          # how far the upper body moves when standing up
_STATIC = struct.Struct("<18f").pack


class _Part:
    """Mesh piece with its animation columns.  tags name the colour slot of each vertex."""

    def __init__(self):
        self.static, self.tags, self.tris = [], [], []

    def grid(self, P, tags, uv=None, up=None, stand=_UP, limb=(0.0, 0.0, 1.0, 0.0), wrap=True, apex=None, both=False):
        """Rings P[i][j]; wrap closes them (texture seam at j = 0 when uv is given).

        tags: per ring; uv(i, j), up(i, j), stand, limb: constant or callable(i, j); apex: extra tip point."""
        m, seam = len(P[0]), wrap and uv is not None
        cols = m + 1 if seam else m
        base = len(self.static)
        rows = len(P)
        call = lambda f, i, j: f(i, j) if callable(f) else f                    # noqa: E731
        for i in range(rows):
            lo, hi = P[max(0, i - 1)], P[min(rows - 1, i + 1)]
            if i and tags[i] != tags[i - 1] and P[i][0] == P[i - 1][0]:
                lo = P[max(0, i - 2)]                                          # doubled ring at a colour edge
            elif i + 1 < rows and P[i][0] == P[i + 1][0]:
                hi = P[min(rows - 1, i + 2)]
            for j in range(cols):
                a, b = (j - 1) % m if wrap else max(0, j - 1), (j + 1) % m if wrap else min(m - 1, j + 1)
                n = (P[i][b] - P[i][a]).cross(hi[j % m] - lo[j % m])
                n.normalize()
                if tags[i] == "skin":                                          # soft faces under the ceiling lights
                    n += Vec3(0, 0.38, 0.30)
                    n.normalize()
                self._add(P[i][j % m], n, uv(i, j) if uv else (0.0, 0.0), call(up, i, j) or (0, 0, 0),
                          call(stand, i, j), call(limb, i, j), tags[i])
        quads = m if wrap else m - 1
        for i in range(rows - 1):
            if tags[i] != tags[i + 1] and P[i][0] == P[i + 1][0]:
                continue
            for j in range(quads):
                a, b = base + i * cols + j, base + i * cols + (j + 1) % cols
                q = (a, b, b + cols, a, b + cols, a + cols)
                self.tris += q
                if both:
                    self.tris += q[::-1]
        if apex is not None:
            i, k = rows - 1, len(self.static)
            d = apex - sum(P[i], Vec3()) / m
            d.normalize()
            self._add(apex, d, (uv(i, m / 2)[0], _CV * 0.95) if uv else (0.0, 0.0), call(up, i, 0) or (0, 0, 0), call(stand, i, 0),
                      call(limb, i, 0), tags[i])
            for j in range(quads):
                self.tris += (base + i * cols + j, base + i * cols + (j + 1) % cols, k)
        return self

    def _add(self, p, n, uv, up, stand, limb, tag):
        self.static.append(_STATIC(p[0], p[1], p[2] - 0.042 * limb[1], *n, *uv, *up, *stand, *limb))
        self.tags.append(tag)

    def tube(self, pts, radii, segs, tags, pts_up=None, apex=False, **kw):
        """Limb along pts; pts_up is the same limb with raised arms."""
        def rings(path):
            out = []
            for i, c in enumerate(path):
                d = path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]
                if d.lengthSquared() < 1e-9:
                    d = path[-1] - path[0]
                d.normalize()
                u = Vec3(1, 0, 0).cross(d)
                if u.lengthSquared() < 0.01:
                    u = Vec3(0, 0, 1)
                u.normalize()
                w = d.cross(u)
                r = radii[i] if isinstance(radii[i], tuple) else (radii[i], radii[i])
                out.append([c + u * (math.cos(a) * r[0]) + w * (math.sin(a) * r[1])
                            for a in (math.tau * (j + 0.5) / segs for j in range(segs))])
            return out
        n = len(pts) - 1 if apex else len(pts)
        A = rings(pts)[:n]
        if pts_up is not None:
            B = rings(pts_up)
            kw["up"] = lambda i, j: tuple(B[i][j % segs] - A[i][j % segs])
        return self.grid(A, tags[:n], apex=pts[-1] if apex else None, **kw)

    def bake(self):
        self.runs = []
        for tag in self.tags:
            if self.runs and self.runs[-1][0] == tag:
                self.runs[-1][1] += 1
            else:
                self.runs.append([tag, 1])
        self.n = len(self.static)
        self.static = b"".join(self.static)
        return self


def _ring(z, rx, ry, cy, segs, power=2.0):
    """Horizontal superellipse ring; j = 0 at the back, running over +X to the front."""
    e = 2.0 / power
    out = []
    for j in range(segs):
        a = math.tau * j / segs - math.pi / 2
        c, s = math.cos(a), math.sin(a)
        out.append(Vec3(rx * math.copysign(abs(c) ** e, c), cy + ry * math.copysign(abs(s) ** e, s), z))
    return out


def _lerp_rows(rows, z):
    """Interpolate (z, ...) rows at height z."""
    if z <= rows[0][0]:
        return rows[0][1:]
    for a, b in zip(rows, rows[1:]):
        if z <= b[0]:
            k = (z - a[0]) / (b[0] - a[0])
            return [u + (v - u) * k for u, v in zip(a[1:], b[1:])]
    return rows[-1][1:]


# (z, half width, half depth, centre y)
_TORSO = {"m": [(0.13, 0.140, 0.112, -0.070), (0.28, 0.136, 0.106, -0.062), (0.44, 0.162, 0.110, -0.052),
                (0.55, 0.174, 0.090, -0.052), (0.612, 0.120, 0.068, -0.050), (0.650, 0.058, 0.054, -0.042)],
          "f": [(0.13, 0.148, 0.116, -0.070), (0.28, 0.114, 0.090, -0.062), (0.43, 0.138, 0.114, -0.040),
                (0.55, 0.146, 0.080, -0.050), (0.612, 0.100, 0.062, -0.048), (0.650, 0.050, 0.048, -0.042)]}
_HEAD = [(0.625, 0.045, 0.046, -0.040), (0.700, 0.045, 0.058, -0.020), (0.722, 0.054, 0.072, -0.012),
         (0.772, 0.070, 0.088, -0.014), (0.835, 0.076, 0.094, -0.018), (0.890, 0.066, 0.080, -0.022),
         (0.930, 0.0, 0.0, -0.022)]
_HAIR_AT = [(0.60, 0.082, 0.082, -0.060), (0.70, 0.082, 0.086, -0.036)] + _HEAD[4:6] + [(0.900, 0.062, 0.076, -0.022)]
_LOD_SEGS = (8, 6, 4)


def _torso(sex, lod):
    segs = _LOD_SEGS[lod]
    rows = [_TORSO[sex][i] for i in ((0, 1, 2, 3, 4, 5), (0, 2, 3, 5), (0, 3, 5))[lod]]
    top = rows[-1][0] - rows[0][0]
    P = [_ring(z, rx, ry, cy, segs, 2.5) for z, rx, ry, cy in rows]
    ao = [0.62 + 0.38 * min(1.0, (r[0] - 0.13) / 0.24) for r in rows]
    ao[-1] = 0.72
    return _Part().grid(P, ["shirt"] * len(rows), limb=lambda i, j: (0.0, 0.0, ao[i], 0.0),
                        uv=lambda i, j: (_CU * (0.02 + 0.96 * j / segs), _CV * (0.02 + 0.96 * (rows[i][0] - 0.13) / top)))


def _face_u(j, segs):
    """The front half of the head gets most of the texture width."""
    f = j / segs * 4.0 - 2.0                                                   # -1 .. 1 is the front half
    g = f * 0.42 if abs(f) <= 1.0 else math.copysign(0.42 + (abs(f) - 1.0) * 0.06, f)
    return _CU * (0.5 + g)


def _head(lod):
    segs = _LOD_SEGS[lod]
    rows = [_HEAD[i] for i in ((0, 2, 3, 4, 5), (0, 2, 3, 4), (1, 5))[lod]]
    P = [_ring(z, rx, ry, cy, segs, 2.2) for z, rx, ry, cy in rows]
    if lod == 0:
        P[2][segs // 2].y += 0.020                                             # nose
        P[2][segs // 2].z += 0.004
    ao = [0.72 if z < 0.71 else 1.0 for z, *_ in rows]
    return _Part().grid(P, ["skin"] * len(rows), limb=lambda i, j: (0.0, 1.0 if i else 0.4, ao[i], 0.0),
                        uv=lambda i, j: (_face_u(j, segs), _CV * min(0.97, max(0.03, (rows[i][0] - 0.69) / 0.25))),
                        apex=Vec3(0, -0.02, 0.93) if lod < 2 else None)


_HEADLIMB = (0.0, 1.0, 1.0, 0.0)


def _shell(part, edge, off, segs, tag, rings=2, top=0.934, ao=0.72):
    """Hair or hat around the skull.  edge: lower rim height at front, front side, side, back side, back."""
    P = []
    for i in range(rings):
        ring = []
        for j in range(segs):
            a = abs(j / segs * 2.0 - 1.0) * 4.0
            k = min(3, int(a))
            z = edge[k] + (edge[k + 1] - edge[k]) * (a - k)
            z += (0.898 - z) * i / (rings - 1) if i and z < 0.898 else 0.0
            rx, ry, cy = _lerp_rows(_HAIR_AT, z)
            o = off * (1.0 if i else 0.75)
            b = math.tau * j / segs - math.pi / 2
            ring.append(Vec3((rx + o) * math.cos(b), cy + (ry + o) * math.sin(b), z + (off * 0.7 if i == rings - 1 and i else 0.0)))
        P.append(ring)
    return part.grid(P, [tag] * rings, limb=lambda i, j: (0.0, 1.0, ao if i == 0 else 1.0, 0.0),
                     apex=None if top is None else Vec3(0, -0.025, top + off * 0.6))


_EDGES = {"short": ((0.892, 0.876, 0.812, 0.775, 0.755), 0.011), "crop": ((0.900, 0.888, 0.836, 0.790, 0.770), 0.005),
          "side": ((0.872, 0.885, 0.822, 0.780, 0.755), 0.017), "curly": ((0.885, 0.870, 0.790, 0.750, 0.735), 0.032),
          "bob": ((0.882, 0.868, 0.715, 0.705, 0.700), 0.015), "long": ((0.892, 0.872, 0.640, 0.570, 0.540), 0.014),
          "tail": ((0.895, 0.878, 0.820, 0.775, 0.760), 0.008), "bun": ((0.895, 0.878, 0.820, 0.775, 0.760), 0.008),
          "veil": ((0.905, 0.850, 0.640, 0.600, 0.585), 0.018), "beanie": ((0.872, 0.868, 0.850, 0.835, 0.830), 0.016)}


def _hair(style, lod):
    segs, p = _LOD_SEGS[lod], _Part()
    if style == "cap":
        if lod < 2:
            _shell(p, (0.880, 0.866, 0.805, 0.775, 0.760), 0.006, segs, "hair", 2, top=None)
        _shell(p, (0.872, 0.868, 0.862, 0.858, 0.856), 0.013, segs, "hat", 2, ao=0.85)
        p.grid([[Vec3(s * 0.068, 0.045 + 0.037 * (s == 0), 0.868 + 0.008 * (s == 0)) for s in (-1, 0, 1)],
                [Vec3(s * 0.052, 0.128 + 0.022 * (s == 0), 0.852 + 0.006 * (s == 0)) for s in (-1, 0, 1)]], ["hat", "hat"], limb=(0.0, 1.0, 0.78, 0.0), wrap=False, both=True)
        return p
    edge, off = _EDGES[style]
    tag = "hat" if style in ("beanie", "veil") else "hair"
    _shell(p, edge, off, segs, tag, 3 if lod == 0 else (2 if lod == 1 else 1))
    if style == "tail" and lod < 2:
        p.tube([Vec3(0, -0.10, 0.885), Vec3(0, -0.165, 0.840), Vec3(0, -0.155, 0.690)], (0.020, 0.032, 0.0), 4,
               ["hair"] * 3, apex=True, limb=_HEADLIMB)
    if style == "bun" and lod < 2:
        p.tube([Vec3(0, -0.055, 0.915), Vec3(0, -0.072, 0.955), Vec3(0, -0.084, 0.985)], (0.030, 0.038, 0.0), 5,
               ["hair"] * 3, apex=True, limb=_HEADLIMB)
    return p


def _band(lod):
    """Supporter headband with a knot."""
    segs = _LOD_SEGS[lod]
    P = [_ring(z, rx + 0.014, ry + 0.014, -0.020, segs) for z, rx, ry in ((0.862, 0.072, 0.088), (0.888, 0.068, 0.082))]
    return _Part().grid(P, ["accent"] * 2, limb=_HEADLIMB)


def _scarf(lod):
    P = [_ring(z, rx, ry, cy, 6) for z, rx, ry, cy in ((0.592, 0.118, 0.092, -0.044), (0.640, 0.092, 0.088, -0.032),
                                                      (0.672, 0.062, 0.066, -0.026))]
    p = _Part().grid(P, ["scarf"] * 3)
    v = (0.0, 0.05, 0.40)
    return p.grid([[Vec3(0.078, 0.060, z0), Vec3(0.018, 0.068, z0)] for z0 in (0.33, 0.62)], ["scarf"] * 2, wrap=False,
                  both=True, uv=lambda i, j: (_CU * (0.1 + 0.8 * j), _CV * v[i + 1] * 2))


def _legs(lod, shoes):
    """Thigh, shin and shoe; the knees fold out of the way when the person stands."""
    p = _Part()
    segs = (5, 4, 3)[lod]
    sit = ((0.082, -0.06, 0.185), (0.105, 0.300, 0.215), (0.108, 0.355, 0.150), (0.104, 0.385, -0.085))
    std = ((0.080, 0.100, 0.600), (0.092, 0.135, 0.270), (0.092, 0.135, 0.200), (0.095, 0.100, -0.085))
    rad = (0.082, 0.062, 0.056, 0.040)
    keep = (0, 1, 2, 3) if shoes else (0, 2)
    ao = (0.55, 1.0, 0.9, 0.6)
    for s in (1, -1):
        d = [tuple(b - a if k else s * (b - a) for k, (a, b) in enumerate(zip(sit[i], std[i]))) for i in keep]
        a = [ao[i] for i in keep]
        p.tube([Vec3(s * sit[i][0], *sit[i][1:]) for i in keep], [rad[i] for i in keep], segs, ["pants"] * len(keep),
               stand=lambda i, j, d=d: d[i], limb=lambda i, j, a=a: (0.0, 0.0, a[i], 0.0),
               apex=False)
        if shoes:
            p.tube([Vec3(s * 0.104, 0.345, -0.108), Vec3(s * 0.108, 0.460, -0.112), Vec3(s * 0.110, 0.520, -0.122)],
                   ((0.034, 0.040), (0.030, 0.042), 0.0), 4, ["shoe"] * 3, apex=True, stand=d[-1])
    return p


# Hand targets (x outwards, y, z), elbow pole: right rest, right raised, left rest, left raised; motion kind
_LAP, _LAPU = ((0.095, 0.215, 0.275), (1.0, -0.7, -0.5)), ((0.300, 0.06, 1.02), (0.35, 1.0, 0.0))
_ARMS = {
    "lap": (_LAP, _LAPU, _LAP, _LAPU, 0),
    "clap": (((0.060, 0.205, 0.470), (1.0, -0.3, -0.9)), ((0.070, 0.160, 0.93), (1.0, 0.5, -0.4)),) * 2 + (1,),
    "sticks": (((0.150, 0.190, 0.400), (1.0, -0.5, -0.8)), ((0.285, 0.090, 1.00), (0.35, 1.0, 0.0)),) * 2 + (2,),
    "phone": (((0.042, 0.250, 0.700), (1.0, -0.2, -0.8)), ((0.042, 0.215, 0.90), (1.0, 0.2, -0.4)),) * 2 + (0,),
    "banner": (((0.255, 0.235, 0.470), (1.0, -0.6, -0.6)), ((0.270, 0.100, 1.00), (0.35, 1.0, 0.0)),) * 2 + (3,),
    "flag": (((0.215, 0.190, 0.560), (1.0, -0.4, -0.7)), ((0.290, 0.090, 1.01), (0.35, 1.0, 0.0)), _LAP, _LAPU, 3),
    "cross": (((-0.075, 0.125, 0.410), (1.0, 0.2, -0.8)), _LAPU, ((-0.080, 0.105, 0.360), (1.0, 0.2, -0.8)), _LAPU, 0),
    "chin": (((0.020, 0.080, 0.665), (0.5, 0.6, -1.0)), _LAPU, ((-0.060, 0.170, 0.330), (1.0, 0.0, -0.8)), _LAPU, 0),
    "cup": (((0.070, 0.200, 0.420), (1.0, -0.4, -0.8)), ((0.200, 0.160, 0.86), (1.0, 0.2, -0.3)), _LAP, _LAPU, 0),
    "fan": (((0.120, 0.170, 0.540), (1.0, -0.2, -0.9)), ((0.200, 0.130, 0.92), (1.0, 0.2, -0.3)), _LAP, _LAPU, 4),
}
_KIND = {k: float(v[4]) for k, v in _ARMS.items()}


def _hand(style, up):
    """Right hand tip of a pose."""
    return Vec3(*_ARMS[style][1 if up else 0][0])


def _arm_path(target, s, cut):
    (tx, ty, tz), pole = target
    sh, h = Vec3(0.170, -0.050, 0.560), Vec3(tx, ty, tz)
    d = h - sh
    a, b = 0.235, 0.285
    ln = min(d.length(), (a + b) * 0.985)
    d.normalize()
    q = Vec3(*pole)
    q -= d * q.dot(d)
    q.normalize()
    x = (a * a - b * b + ln * ln) / (2 * ln)
    el = sh + d * x + q * math.sqrt(max(0.0, a * a - x * x))
    end = sh + d * ln
    wr = el + (end - el) * 0.70
    if cut is None:
        path = [sh, el, end]
    elif cut:                                                                  # long sleeve: ends at the wrist
        path = [sh, el, wr, wr, wr + (end - wr) * 0.55, end]
    else:
        c = sh + (el - sh) * 0.72
        path = [sh, c, c, el, el + (end - el) * 0.80, end]
    return [Vec3(s * v.x, v.y, v.z) for v in path]


def _arms(style, long, lod):
    p = _Part()
    spec = _ARMS[style]
    segs = (4, 3, 3)[lod]
    if lod == 2:
        cut, rad, tags, w = None, (0.052, 0.040, 0.0), ["shirt", "sleeve", "sleeve"], (0.0, 0.3, 1.0)
    elif long:
        cut, rad, w = True, (0.056, 0.045, 0.036, 0.029, (0.036, 0.024), 0.0), (0.0, 0.3, 0.8, 0.8, 1.0, 1.0)
        tags = ["sleeve"] * 3 + ["skin2"] * 3
    else:
        cut, rad, w = False, (0.056, 0.050, 0.038, 0.034, (0.034, 0.022), 0.0), (0.0, 0.2, 0.2, 0.3, 0.8, 1.0)
        tags = ["sleeve"] * 2 + ["skin2"] * 4
    ao = (0.90, 0.85, 1.0, 1.0, 1.0, 1.0)
    for s, rest, up in ((1, spec[0], spec[1]), (-1, spec[2], spec[3])):
        one_hand = 1.0 if s > 0 or style not in ("fan", "flag") else 0.0
        p.tube(_arm_path(rest, s, cut), rad, segs, tags, _arm_path(up, s, cut), apex=True,
               limb=lambda i, j, s=s, k=one_hand: (s * w[i] * k, 0.0, ao[i], 0.0))
    return p


def _held(style):
    """Up offset of whatever the right hand of this style holds."""
    return tuple(_hand(style, True) - _hand(style, False))


def _prop(name, lod):
    p = _Part()
    if name == "sticks":
        up = _held("sticks")
        for s in (1, -1):
            h = Vec3(s * 0.150, 0.195, 0.400)
            d, e = Vec3(s * 0.02, 0.16, 0.42), Vec3(-s * 0.10, 0.04, 0.44)
            a, b = [h - d * 0.12, h + d], [h + Vec3(s * up[0], *up[1:]) - e * 0.12, h + Vec3(s * up[0], *up[1:]) + e]
            if lod < 2:
                a.append(a[1] + d * 0.05)
                b.append(b[1] + e * 0.05)
            p.tube(a, (0.020, 0.025, 0.0), 4 if lod < 2 else 3, ["glow"] * 3, b, apex=lod < 2,
                   limb=lambda i, j, s=s: (s * (1.0 if i == 0 else 1.9), 0.0, 1.0, 1.0))
    elif name == "flag":
        up, h = _held("flag"), _hand("flag", False)
        d = Vec3(0.05, 0.10, 0.62)
        p.tube([h - d * 0.15, h + d], (0.007, 0.006), 3, ["pole"] * 2, up=up, limb=(1.0, 0.0, 1.0, 0.0))
        P = [[h + d * k + Vec3(x, 0.012, 0.0) for x in (0.34, 0.17, 0.0)] for k in (0.50, 1.0)]
        p.grid(P, ["flag"] * 2, up=up, wrap=False, both=True,
               limb=lambda i, j: (1.0 + 0.45 * (2 - j), 0.0, 1.0, 0.0),
               uv=lambda i, j: (_CU * (0.02 + 0.48 * j), _CV * (0.02 + 0.96 * i)))
    elif name == "banner":
        up, h = _held("banner"), _hand("banner", False)
        xs = (0.31, 0.10, -0.10, -0.31)
        P = [[Vec3(x, h.y + 0.030 - abs(x) * 0.10 + z * 0.10, h.z + z) for x in xs] for z in (-0.15, 0.13)]
        p.grid(P, ["banner"] * 2, up=(0.0, *up[1:]), wrap=False, both=True,
               limb=lambda i, j: (1.12 if j in (1, 2) else 1.0, 0.0, 1.0, 0.0),
               uv=lambda i, j: (2 * _CU * (0.01 + 0.98 * (0.31 - xs[j]) / 0.62), _CV * (0.01 + 0.98 * i)))
    elif name == "long":
        xs = [1.12 - 0.56 * k for k in range(5)]
        P = [[Vec3(x, 0.30 + 0.02 * (k % 2), z) for k, x in enumerate(xs)] for z in (0.22, 0.74)]
        p.grid(P, ["long"] * 2, wrap=False, both=True, limb=lambda i, j: (1.12, 0.0, 1.0, 0.0),
               stand=(0, 0, 0), uv=lambda i, j: (4 * _CU * (0.004 + 0.248 * j), _CV * (0.01 + 0.98 * i)))
    elif name in ("screen", "torch"):
        up = _held("phone")
        c = Vec3(0, 0.275, 0.735)
        w, hh = (0.040, 0.075) if name == "torch" else (0.080, 0.042)
        quad = lambda w, hh, y, cx=0.0, cz=0.0: [[c + Vec3(cx + s * w, y + z * 0.2 * hh, cz + z * hh)     # noqa: E731
                                                  for s in (1, -1)] for z in (-1, 1)]
        p.grid(quad(w, hh, 0.0), ["phone"] * 2, up=up, wrap=False, both=True, limb=(0.0, 0.0, 1.0, 0.0))
        g = quad(0.013, 0.013, 0.006, -0.018, 0.045) if name == "torch" else quad(w * 0.90, hh * 0.86, 0.004)
        p.grid(g, ["screen"] * 2, up=up, wrap=False, both=True, limb=(0.0, 0.0, 1.0, 1.0))
    elif name == "fan":
        up, h = _held("fan"), _hand("fan", False) + Vec3(0, 0.02, 0.13)
        limb = (1.5, 0.0, 1.0, 0.0)
        k = 8 if lod == 0 else 6
        ring = [h + Vec3(-math.cos(a) * 0.105, 0.0, math.sin(a) * 0.095) for a in (math.tau * (j + 0.5) / k for j in range(k))]
        uv = [(_CU * (0.5 + 0.49 * math.cos(math.tau * (j + 0.5) / k)), _CV * (0.5 + 0.49 * math.sin(math.tau * (j + 0.5) / k)))
              for j in range(k)]
        base = len(p.static)
        for q, t in zip(ring, uv):
            p._add(q, (0, 1, 0), t, up, _UP, limb, "fan")
        for j in range(1, k - 1):
            p.tris += (base, base + j, base + j + 1, base, base + j + 1, base + j)
        p.tube([h - Vec3(0, 0, 0.17), h - Vec3(0, 0, 0.07)], (0.008, 0.008), 3, ["pole"] * 2, up=up, limb=(1.0, 0.0, 1.0, 0.0))
    else:                                                                      # drink with straw / popcorn box
        up, h = _held("cup"), _hand("cup", False)
        r = (0.030, 0.040) if name == "cup" else (0.045, 0.060)
        p.tube([h - Vec3(0, 0, 0.05), h + Vec3(0, 0.01, 0.09)], r, 5, ["accent"] * 2, up=up, limb=(1.0, 0.0, 1.0, 0.0))
        p.tube([h + Vec3(0, 0.01, 0.085), h + Vec3(0, 0.01, 0.125)], (r[1] * 0.96, 0.0), 5, ["foam"] * 2, up=up, apex=True,
               limb=(1.0, 0.0, 1.0, 0.0))
    return p


_CACHE = {}


def _part(fn, *key):
    k = (fn.__name__,) + key
    if k not in _CACHE:
        _CACHE[k] = fn(*key).bake()
    return _CACHE[k]


# --------------------------------------------------------------------------------------- batching
def _vertex_format():
    G = GeomEnums
    fmt = GeomVertexFormat()
    for cols in ((("vertex", 3, G.CPoint), ("normal", 3, G.CNormal), ("texcoord", 2, G.CTexcoord), ("a_up", 3, G.COther),
                  ("a_stand", 3, G.COther), ("a_limb", 4, G.COther)),
                 (("a_seat", 4, G.COther), ("a_who", 4, G.COther), ("a_life", 4, G.COther)),
                 (("color", 4, G.CColor), ("a_cell", 2, G.COther))):
        arr = GeomVertexArrayFormat()
        for name, n, contents in cols:
            arr.addColumn(name, n, G.NTUint8 if name == "color" else G.NTFloat32, contents)
        fmt.addArray(arr)
    return GeomVertexFormat.registerFormat(fmt)


_PERSON = struct.Struct("<12f").pack
_SKINCOL = struct.Struct("<4B2f").pack


def _slot(rgb, cell=_BLANK):
    """Colour and atlas cell of one tag."""
    return _SKINCOL(*(min(255, max(0, int(c * 255.0 + 0.5))) for c in rgb), 255, *cell)


class _Block:
    """People of one stand section, collected as raw vertex bytes and turned into a single Geom."""

    def __init__(self):
        self.a, self.b, self.c, self.idx, self.n = [], [], [], array.array("I"), 0

    def put(self, part, person, slots):
        off = self.n
        self.a.append(part.static)
        self.b.append(person * part.n)
        self.c += [slots[tag] * k for tag, k in part.runs]
        self.idx.extend([i + off for i in part.tris])
        self.n = off + part.n

    def build(self, name, fmt, box):
        vdata = GeomVertexData(name, fmt, Geom.UHStatic)
        vdata.uncleanSetNumRows(self.n)
        for k, parts in enumerate((self.a, self.b, self.c)):
            vdata.modifyArray(k).modifyHandle().setData(b"".join(parts))
        prim = GeomTriangles(Geom.UHStatic)
        small = self.n <= 65535
        prim.setIndexType(Geom.NTUint16 if small else Geom.NTUint32)
        prim.modifyVertices().modifyHandle().setData((array.array("H", self.idx) if small else self.idx).tobytes())
        geom = Geom(vdata)
        geom.addPrimitive(prim)
        geom.setBounds(box)                                                    # vertices are placed on the GPU
        node = GeomNode(name)
        node.addGeom(geom)
        node.setBounds(box)
        node.setFinal(True)
        if isinstance(box, BoundingBox):                                       # a .bam forgets them: see CrowdManager
            node.setTag("box", " ".join("%.4f" % v for p in (box.getMin(), box.getMax()) for v in p))
        return node


# --------------------------------------------------------------------------------------- the crowd
_STYLES = (("lap", 20), ("clap", 24), ("sticks", 17), ("phone", 9), ("banner", 5), ("flag", 6), ("cross", 7), ("chin", 4),
           ("cup", 5), ("fan", 3))
_FAR = ("u_south", "south", "se", "sw")                                        # behind the match camera


class CrowdManager:
    """Fills the stands and drives the motion.  crowd_groups lists the stand nodes (kept for other modules)."""

    def __init__(self, root, lower_stands, upper_stands, seed=42):
        self.root = root.attachNewNode("crowd_root")
        S.glossy(self.root, 10.0, 0.06)                                        # matte cloth and skin
        self.crowd_groups = []
        self._last_t = None
        self._ex = self._clap = self._stick = 0.0
        crowd = boot.cached("crowd", (seed, lower_stands, upper_stands), lambda: self._model(lower_stands, upper_stands, seed))
        crowd.reparentTo(self.root)
        for np in crowd.findAllMatches("**/+GeomNode"):                        # vertices are placed on the GPU
            v = [float(x) for x in np.getTag("box").split()]
            box = BoundingBox(Point3(*v[:3]), Point3(*v[3:])) if v else OmniBoundingVolume()
            np.node().modifyGeom(0).setBounds(box)
            np.node().setBounds(box)
            np.node().setFinal(True)
        people = crowd.find("crowd_people")
        people.setShader(_crowd_shader())
        people.setTexture(boot.cached_texture("crowd", (), _atlas))
        self.crowd_groups = list(people.getChildren())
        self.lower_count, self.upper_count = (int(x) for x in crowd.getTag("count").split())
        self.spectator_count = self.lower_count + self.upper_count
        flashes = crowd.find("crowd_flashes")
        if not flashes.isEmpty():
            flashes.setShader(Shader.make(Shader.SL_GLSL, _FLASH_VERT, _FLASH_FRAG))
        self.root.setShaderInput("u_crowd", (0.0, 0.0, 0.0, 0.0))

    def _model(self, lower_stands, upper_stands, seed):
        """All seated people and the camera flashes, without their shaders."""
        self.lower_count = self.upper_count = 0
        rng = random.Random(seed)
        crowd = NodePath("crowd")
        people = crowd.attachNewNode("crowd_people")
        fmt = _vertex_format()
        phones = []
        for upper, stands in ((False, lower_stands), (True, upper_stands)):
            for stand in stands or ():
                self._fill(people, stand, upper, rng, fmt, phones)
        self._build_flashes(crowd, phones, rng, fmt)
        crowd.setTag("count", "%d %d" % (self.lower_count, self.upper_count))
        return crowd

    def _fill(self, parent, stand, upper, rng, fmt, phones):
        name, (px, py, pz), width, rows = stand["name"], stand["pos"], float(stand["width"]), int(stand["rows"])
        rise, tread = float(stand["rise"]), float(stand["tread"])
        np = parent.attachNewNode("crowd_" + name)
        np.setPos(px, py, pz)
        np.setH(stand["h"])
        far = name in _FAR
        n_blocks = 1 if far or width < 12.0 else 3
        blocks = [_Block() for _ in range(n_blocks)]
        aisles = [a * width for a in stand.get("aisles") or ()]
        hr = math.radians(stand["h"])
        ch, sh = math.cos(hr), math.sin(hr)
        follow = 0.42 * abs(sh)                                                # side stands turn heads with the rally
        # same seat grid as architecture.py
        usable = width - 0.68
        cols = max(1, int(usable / 0.56))
        full = 0.64 if upper else 0.80
        for r in range(rows):
            boot.tick()
            lod = 2 if upper or far or (width < 12.0 and r > 3) else (0 if r == 0 else 1)
            y0, z0 = -r * tread, (r + 1) * rise + 0.14
            chat = None                                                        # look yaw for the next seat
            sign = rng.randrange(3, cols - 6) if lod < 2 and r == 3 and 14 < cols else None
            for c in range(cols + 1):
                x = -usable * 0.5 + c * usable / cols
                if any(abs(x - a) < 0.62 for a in aisles):
                    chat = None
                    continue
                holds = sign is not None and sign <= c < sign + 4
                if rng.random() > full and not holds:
                    chat = None
                    continue
                wx, wy = px + x * ch - y0 * sh, py + x * sh + y0 * ch
                # supporter blocks: red towards the player's end, blue towards the opponent's
                side = "red" if wy + 2.5 * math.sin(wx) < 1.0 and abs(wx) > 5 or wx < -1.5 and wy > 9 else "blue"
                fan = side if rng.random() < (0.44 if abs(x) < width * 0.34 else 0.16) else None
                look = chat if chat is not None else 0.0
                chat = None
                if not look and rng.random() < 0.10:
                    look, chat = -0.85, 0.85                                   # turns to the neighbour, who turns back
                elif not look:
                    look = rng.uniform(-0.22, 0.22)
                thr = -1.0 if (lod == 1 and rng.random() < 0.03) else rng.uniform(0.18, 1.05)
                if r == rows - 1 and not upper:
                    thr = 9.0                                                  # the fascia hangs above the last row
                block = blocks[min(n_blocks - 1, int((x / width + 0.5) * n_blocks))]
                style = self._person(block, rng, x + rng.uniform(-0.03, 0.03), y0 + 0.02 + rng.uniform(-0.02, 0.02), z0, lod,
                                     fan, look, thr, follow, math.atan2(wx, wy), 0.74 if upper else 1.0, r, r == rows - 1,
                                     "long" if holds and c == sign + 1 else ("held" if holds else None))
                if style == "phone":
                    phones.append((wx, wy, pz + z0 + 0.74))
                if upper:
                    self.upper_count += 1
                else:
                    self.lower_count += 1
        for b, block in enumerate(blocks):
            if block.n:
                x0, x1 = -width / 2 + width * b / n_blocks, -width / 2 + width * (b + 1) / n_blocks
                box = BoundingBox(Point3(x0 - 1.5, -rows * tread - 0.4, 0.0), Point3(x1 + 1.5, 1.2, rows * rise + 2.2))
                np.attachNewNode(block.build("crowd_%s_%d" % (name, b), fmt, box))

    def _person(self, block, rng, x, y, z, lod, fan, look, thr, follow, angle, dim, row, last, sign):
        """One spectator: pick looks, clothes and pose, then append the parts."""
        female = rng.random() < 0.46
        age = rng.random()                                                     # child < 0.10, senior > 0.86
        child, senior = age < 0.10, age > 0.86
        skin = _tint(rng.choice(_SKIN), rng, dim, 0.05)
        hair = _tint(rng.choice(_GREY if senior else _HAIR), rng, dim, 0.15)
        girth = rng.uniform(0.90, 1.10) * (0.96 if female else 1.02) * (rng.choice((1.0, 1.0, 1.14)))
        height = rng.uniform(0.94, 1.05) * (0.97 if female else 1.02)
        if child:
            girth, height = 0.80, rng.uniform(0.76, 0.86)
        accent = _TEAM[fan] if fan else rng.choice(_ACCENT)

        # clothes: team jersey / jacket / hoodie / patterned or plain top
        roll = rng.random()
        long = rng.random() < 0.55
        if fan:
            shirt, cell = _tint(_TEAM[fan], rng, dim, 0.18), rng.choice((3, 3, 2, 0, 1))
            if roll < 0.35:                                                    # neutral top, team scarf or headband
                shirt = _tint((0.90, 0.90, 0.92) if roll < 0.22 else (0.17, 0.18, 0.24), rng, dim)
            long = rng.random() < 0.25
        elif roll < 0.20:
            cell, long = rng.choice((6, 7)), True
            shirt = _tint(_WHITE if rng.random() < 0.6 else (0.72, 0.76, 0.80), rng, dim * 0.95, 0.05)
        else:
            shirt = _tint(rng.choices([c for c, _ in _CASUAL], [w for _, w in _CASUAL])[0], rng, dim)
            cell = 5 if roll < 0.36 else rng.choice((0, 0, 0, 1, 2, 4))
            long = long or cell == 5
        sleeve = shirt if cell < 6 else tuple(a * b for a, b in zip(shirt, ((0.13, 0.18, 0.34), (0.62, 0.49, 0.33))[cell - 6]))

        style = rng.choices([s for s, _ in _STYLES], [w for _, w in _STYLES])[0]
        if fan and style in ("cross", "chin", "cup"):
            style = rng.choice(("sticks", "flag", "clap", "banner"))
        if sign:
            style, thr, look = "banner", 0.62 + 9.0, look * 0.3
        elif (last and style in ("sticks", "flag", "banner")) or (lod == 2 and style in ("flag", "banner", "fan", "cup", "chin")):
            style = rng.choice(("clap", "lap"))

        dark = tuple(c * 0.9 for c in skin)
        slots = {"skin": _slot(skin, _cell(self._face(rng, female, senior, style), 0)), "skin2": _slot(dark),
                 "shirt": _slot(shirt, _cell(cell, 1)), "sleeve": _slot(sleeve if long or lod < 2 else dark),
                 "hair": _slot(hair), "hat": _slot(_tint(accent if fan else rng.choice(_HATS), rng, dim)),
                 "accent": _slot(_tint(accent, rng, dim)), "scarf": _slot(_tint(accent, rng, dim), _cell(1, 1)),
                 "pants": _slot(_tint(rng.choice(_PANTS), rng, dim)),
                 "shoe": _slot((0.85, 0.85, 0.86) if rng.random() < 0.5 else (0.13, 0.13, 0.15)),
                 "glow": _slot(_tint(_STICK_TEAM[fan] if fan else rng.choice(_STICKS), rng, 0.72 if dim < 1 else 1.0, 0.04)),
                 "flag": _slot(_WHITE, _cell(0 if fan == "red" or fan is None and rng.random() < 0.5 else 1, 3)),
                 "banner": _slot((0.95, 0.95, 0.95), _cell(2 * rng.randrange(4), 2)), "long": _slot(_WHITE, _cell(4, 3)),
                 "fan": _slot(_WHITE, _cell(2, 3)), "pole": _slot((0.78, 0.76, 0.72)), "phone": _slot((0.07, 0.07, 0.09)),
                 "screen": _slot((0.80, 0.91, 1.0) if rng.random() < 0.7 else (1.0, 0.93, 0.80)),
                 "foam": _slot((0.96, 0.92, 0.80))}
        kind = _KIND[style] if not sign else 0.0
        person = _PERSON(x, y, z, rng.uniform(-0.14, 0.14), rng.random(), girth, height, kind, look, thr, follow, angle)

        if female:
            hs = rng.choices(("long", "bob", "tail", "bun", "cap", "beanie", "veil", "curly"), (30, 18, 18, 8, 8, 5, 4, 5))[0]
        else:
            hs = rng.choices(("short", "side", "crop", "curly", "cap", "beanie", "bald"), (32, 20, 14, 6, 17, 5, 5))[0]
        put = block.put
        put(_part(_torso, "f" if female and not child else "m", lod), person, slots)
        put(_part(_head, lod), person, slots)
        if hs != "bald":
            put(_part(_hair, hs, lod), person, slots)
        if lod < 2:
            put(_part(_legs, lod, row == 0), person, slots)
            if fan and hs not in ("cap", "beanie", "veil") and rng.random() < 0.20:
                put(_part(_band, lod), person, slots)
            if hs != "veil" and hs != "long" and rng.random() < ((0.75 if roll < 0.35 else 0.12) if fan else 0.10):
                put(_part(_scarf, lod), person, slots)
        put(_part(_arms, style, long if lod < 2 else True, lod), person, slots)
        prop = {"sticks": "sticks", "flag": "flag", "banner": "banner", "fan": "fan", "cup": rng.choice(("cup", "popcorn")),
                "phone": rng.choice(("screen", "torch"))}.get(style) if not sign else ("long" if sign == "long" else None)
        if prop:
            put(_part(_prop, prop, lod), person, slots)
        return style

    @staticmethod
    def _face(rng, female, senior, style):
        if female:
            return rng.choice((4, 4, 5, 6))
        if senior:
            return rng.choice((7, 2, 7))
        return rng.choice((0, 0, 1, 2, 3) if style in ("lap", "cross", "chin", "phone") else (0, 1, 3, 3))

    # ----------------------------------------------------------------------------------- camera flashes
    def _build_flashes(self, parent, spots, rng, fmt, count=48):
        """Star flares in one Geom; the shader picks who fires and turns the quads to the camera."""
        if not spots:
            return
        rng.shuffle(spots)
        a, b, c, idx = [], [], [], array.array("H")
        for k in range(count):
            period, low = ((4.8, 8.2), 0.0) if k < 10 else (((2.0, 3.8), 0.22) if k < 26 else ((1.0, 2.05), 0.48))
            life = _PERSON(*(0.0,) * 8, rng.uniform(*period), rng.uniform(0.0, 9.0), low, rng.uniform(0.6, 1.15))
            for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                a.append(_STATIC(*spots[k % len(spots)], 0, 0, 1, u, v, *(0.0,) * 10))
            b.append(life * 4)
            c.append(_slot(_WHITE) * 4)
            idx.extend(4 * k + i for i in (0, 1, 2, 0, 2, 3))
        blk = _Block()
        blk.a, blk.b, blk.c, blk.idx, blk.n = a, b, c, idx, 4 * count
        node = parent.attachNewNode(blk.build("crowd_flashes", fmt, OmniBoundingVolume()))
        node.setTransparency(TransparencyAttrib.MAlpha)
        node.setAttrib(ColorBlendAttrib.make(ColorBlendAttrib.MAdd, ColorBlendAttrib.OIncomingAlpha, ColorBlendAttrib.OOne))
        node.setDepthWrite(False)
        node.setTwoSided(True)
        node.setBin("transparent", 30)

    # ----------------------------------------------------------------------------------- per frame
    def update(self, t, excite):
        """t: seconds, excite: 0..1.  Excitement rises fast and settles slowly; the beats speed up with it."""
        goal, t = min(1.0, max(0.0, float(excite))), float(t)
        dt = t - self._last_t if self._last_t is not None else -1.0
        self._last_t = t
        if 0.0 <= dt < 0.25:
            self._ex += (goal - self._ex) * (1.0 - math.exp(-dt / (0.12 if goal >= self._ex else 0.6)))
        else:
            self._ex = goal
            self._clap, self._stick, dt = t * 9.0, t * 6.0, 0.0
        self._clap += dt * (11.0 + 7.0 * self._ex)
        self._stick += dt * (4.5 + 6.5 * self._ex)
        self.root.setShaderInput("u_crowd", (t, self._ex, self._clap % (2000.0 * math.pi), self._stick % (2000.0 * math.pi)))

    def crowd_bounce(self, t, excite):
        """Same as update (older name)."""
        self.update(t, excite)
