"""Grand Tournament Arena Architecture (dark theatre showcase style, pure Panda3D).

Self-contained procedural architecture module for a World Series 1000 indoor
badminton championship arena ("Lavender Court / Smash Open").
Exports:
    - LOWER_STANDS, UPPER_STANDS (exact shared stand specs for Crowd Builder alignment)
    - build_architecture(root, font=None) -> state dict
    - update_architecture(state, dt) -> None
"""
import math
from panda3d.core import (
    ColorBlendAttrib,
    Geom,
    GeomNode,
    GeomTriangles,
    GeomVertexData,
    GeomVertexFormat,
    GeomVertexWriter,
    NodePath,
    PNMImage,
    SamplerState,
    TextNode,
    Texture,
    TransparencyAttrib,
    Vec3,
)

try:
    from game import meshes as M
    from game import shaders as S
except ImportError:
    from . import meshes as M
    from . import shaders as S


# =============================================================================
# Exact Shared Stand Specifications (must match Crowd Builder to the millimeter)
# =============================================================================
LOWER_STANDS = [
    dict(name="north",  pos=(0.0,   11.2, 0.0), h=180.0, width=17.4, rows=8, rise=0.42, tread=0.88, aisles=(-0.28, 0.28)),
    dict(name="east",   pos=(9.2,    0.0, 0.0), h=90.0,  width=19.6, rows=5, rise=0.36, tread=0.84, aisles=(-0.30, 0.30)),
    dict(name="west",   pos=(-9.2,   0.0, 0.0), h=-90.0, width=19.6, rows=5, rise=0.36, tread=0.84, aisles=(-0.30, 0.30)),
    dict(name="ne",     pos=(11.4,  12.6, 0.0), h=135.0, width=6.6,  rows=7, rise=0.42, tread=0.86, aisles=()),
    dict(name="nw",     pos=(-11.4, 12.6, 0.0), h=-135.0,width=6.6,  rows=7, rise=0.42, tread=0.86, aisles=()),
    dict(name="se",     pos=(13.6, -15.6, 0.0), h=45.0,  width=7.4,  rows=6, rise=0.38, tread=0.84, aisles=()),
    dict(name="sw",     pos=(-13.6,-15.6, 0.0), h=-45.0, width=7.4,  rows=6, rise=0.38, tread=0.84, aisles=()),
    dict(name="south",  pos=(0.0,  -19.8, 0.0), h=0.0,   width=19.0, rows=6, rise=0.42, tread=0.88, aisles=(-0.28, 0.28)),
]
UPPER_STANDS = [
    dict(name="u_north", pos=(0.0,   19.2, 5.2), h=180.0, width=24.0, rows=6, rise=0.52, tread=0.88, aisles=(-0.30, 0.0, 0.30)),
    dict(name="u_east",  pos=(17.8,   0.0, 5.2), h=90.0,  width=26.0, rows=6, rise=0.52, tread=0.88, aisles=(-0.32, 0.0, 0.32)),
    dict(name="u_west",  pos=(-17.8,  0.0, 5.2), h=-90.0, width=26.0, rows=6, rise=0.52, tread=0.88, aisles=(-0.32, 0.0, 0.32)),
    dict(name="u_south", pos=(0.0,  -25.8, 5.2), h=0.0,   width=24.0, rows=5, rise=0.52, tread=0.88, aisles=(-0.30, 0.30)),
]

# =============================================================================
# Arena Palette (Dark Theatre / Royal Purple / Midnight Indigo / Champagne Gold)
# =============================================================================
_OBSIDIAN = (0.040, 0.044, 0.068, 1.0)
_CHARCOAL = (0.068, 0.072, 0.105, 1.0)
_SLATE_A = (0.095, 0.100, 0.140, 1.0)
_SLATE_B = (0.078, 0.082, 0.118, 1.0)
_NOSING = (0.145, 0.148, 0.195, 1.0)
_WALL_DARK = (0.036, 0.040, 0.064, 1.0)
_WALL_RIB = (0.054, 0.058, 0.090, 1.0)
_STEEL = (0.105, 0.112, 0.152, 1.0)
_STEEL_DARK = (0.062, 0.066, 0.095, 1.0)
_CHROME = (0.76, 0.78, 0.85, 1.0)
_GLASS = (0.48, 0.62, 0.86, 0.24)
_SEAT_PLUM = (0.155, 0.092, 0.220, 1.0)
_SEAT_PLUM_ALT = (0.132, 0.080, 0.192, 1.0)
_SEAT_FRAME = (0.065, 0.055, 0.090, 1.0)
_GOLD = (0.96, 0.80, 0.34, 1.0)
_GOLD_BRIGHT = (1.00, 0.90, 0.56, 1.0)
_LAVENDER = (0.74, 0.52, 1.00, 1.0)
_VIOLET_GLOW = (0.58, 0.26, 0.96, 1.0)
_AMBER_STEP = (1.00, 0.78, 0.36, 1.0)
_LAMP_WHITE = (1.00, 0.98, 0.92, 1.0)

_BOARD_COPY = [
    ("极速羽球公开赛 · SMASH OPEN", (1.00, 0.88, 0.44, 1.0)),
    ("WORLD SERIES 1000", (0.86, 0.74, 1.00, 1.0)),
    ("紫曜中心球场 · LAVENDER COURT", (1.00, 0.86, 0.42, 1.0)),
    ("CHAMPIONSHIP FINALS", (0.98, 0.98, 1.00, 1.0)),
    ("FEATHER CUP 2026", (0.76, 0.90, 1.00, 1.0)),
    ("全力杀球 · 决胜网前", (1.00, 0.85, 0.38, 1.0)),
]


# =============================================================================
# Procedural Texture Builders (pure Panda3D PNMImage)
# =============================================================================
def _tex_from(img, name, repeat=False, aniso=8):
    tex = Texture(name)
    tex.load(img)
    tex.setMinfilter(SamplerState.FT_linear_mipmap_linear)
    tex.setMagfilter(SamplerState.FT_linear)
    tex.setAnisotropicDegree(aniso)
    wrap = SamplerState.WM_repeat if repeat else SamplerState.WM_clamp
    tex.setWrapU(wrap)
    tex.setWrapV(wrap)
    return tex


def _lerp3(a, b, t):
    return (
        a[0] + (b[0] - a[0]) * t,
        a[1] + (b[1] - a[1]) * t,
        a[2] + (b[2] - a[2]) * t,
    )


def _clamp01(v):
    return 0.0 if v < 0.0 else (1.0 if v > 1.0 else v)


def _make_led_board_tex(name, c_left, c_mid, c_right, accent):
    """Sleek royal-purple / midnight-indigo / gold gradient LED panel texture."""
    w, h = 128, 32
    img = PNMImage(w, h, 3)
    for y in range(h):
        fy = y / (h - 1)
        v_shade = 0.78 + 0.28 * math.sin(fy * math.pi)
        scan = 0.95 if (y % 2 == 0) else 1.0
        for x in range(w):
            fx = x / (w - 1)
            if fx < 0.5:
                base = _lerp3(c_left, c_mid, fx * 2.0)
            else:
                base = _lerp3(c_mid, c_right, (fx - 0.5) * 2.0)
            r, g, b = base[0] * v_shade * scan, base[1] * v_shade * scan, base[2] * v_shade * scan
            d1 = abs((fx - 0.07) * 2.2 - (fy - 0.5) * 0.45)
            d2 = abs((fx - 0.93) * 2.2 + (fy - 0.5) * 0.45)
            slash = max(0.0, 1.0 - d1 / 0.055, 1.0 - d2 / 0.055)
            if slash > 0.0:
                s2 = slash * slash * 0.55
                r = _clamp01(r + accent[0] * s2)
                g = _clamp01(g + accent[1] * s2)
                b = _clamp01(b + accent[2] * s2)
            if y <= 1 or y >= h - 2:
                r, g, b = _lerp3((r, g, b), accent, 0.72)
            img.setXel(x, y, _clamp01(r), _clamp01(g), _clamp01(b))
    return _tex_from(img, name)


def _make_fascia_tex(name="fascia_led"):
    """Continuous mid-tier violet-to-gold championship LED ribbon texture."""
    w, h = 128, 32
    img = PNMImage(w, h, 3)
    c_deep = (0.09, 0.04, 0.22)
    c_violet = (0.36, 0.12, 0.68)
    c_gold = (0.85, 0.62, 0.20)
    for y in range(h):
        fy = y / (h - 1)
        band = 0.72 + 0.34 * math.sin(fy * math.pi)
        for x in range(w):
            fx = x / (w - 1)
            wave = 0.5 + 0.5 * math.sin(fx * math.pi * 2.0)
            col = _lerp3(c_deep, c_violet, 0.45 + 0.55 * wave)
            gold_w = max(0.0, math.sin(fx * math.pi * 2.0 - fy * 1.4)) ** 5 * 0.48
            col = _lerp3(col, c_gold, gold_w)
            r, g, b = col[0] * band, col[1] * band, col[2] * band
            if y <= 1:
                r, g, b = _lerp3((r, g, b), (0.98, 0.82, 0.36), 0.82)
            elif y >= h - 2:
                r, g, b = _lerp3((r, g, b), (0.72, 0.48, 1.00), 0.78)
            img.setXel(x, y, _clamp01(r), _clamp01(g), _clamp01(b))
    return _tex_from(img, name, repeat=True)


def _make_screen_tex(name="giant_screen", variant=0):
    """Broadcast-grade giant arena LED video wall & jumbotron backdrop texture."""
    w, h = 128, 64
    img = PNMImage(w, h, 3)
    if variant == 0:
        c_top = (0.14, 0.06, 0.34)
        c_mid = (0.05, 0.04, 0.16)
        c_bot = (0.22, 0.08, 0.44)
        accent = (0.96, 0.78, 0.30)
        glow = (0.62, 0.32, 0.98)
    else:
        c_top = (0.08, 0.07, 0.28)
        c_mid = (0.04, 0.04, 0.14)
        c_bot = (0.20, 0.09, 0.42)
        accent = (0.76, 0.56, 1.00)
        glow = (0.96, 0.78, 0.30)

    for y in range(h):
        fy = y / (h - 1)
        base_v = _lerp3(c_top, c_mid, fy * 2.0) if fy < 0.5 else _lerp3(c_mid, c_bot, (fy - 0.5) * 2.0)
        scan = 0.96 if (y % 2 == 0) else 1.0
        for x in range(w):
            fx = x / (w - 1)
            dx = (fx - 0.5) * 2.0
            dy = (fy - 0.5) * 2.0
            rad = math.sqrt(dx * dx * 0.7 + dy * dy)
            center_glow = math.exp(-rad * rad * 2.4) * 0.28
            r = (base_v[0] + glow[0] * center_glow) * scan
            g = (base_v[1] + glow[1] * center_glow) * scan
            b = (base_v[2] + glow[2] * center_glow) * scan
            if 0.09 <= fy <= 0.20:
                r, g, b = _lerp3((r, g, b), (0.28, 0.12, 0.54), 0.42)
            elif 0.80 <= fy <= 0.91:
                r, g, b = _lerp3((r, g, b), (0.16, 0.07, 0.36), 0.45)
            if abs(fy - 0.20) < 0.018 or abs(fy - 0.80) < 0.018:
                r, g, b = _lerp3((r, g, b), accent, 0.75)
            in_corner_x = fx < 0.09 or fx > 0.91
            in_corner_y = fy < 0.14 or fy > 0.86
            edge_x = fx < 0.022 or fx > 0.978
            edge_y = fy < 0.038 or fy > 0.962
            if (in_corner_x and edge_y) or (in_corner_y and edge_x):
                r, g, b = accent
            elif edge_x or edge_y:
                r, g, b = _lerp3((r, g, b), glow, 0.45)
            img.setXel(x, y, _clamp01(r), _clamp01(g), _clamp01(b))
    return _tex_from(img, name)


def _make_banner_tex(name, primary, secondary, trim):
    """Hanging championship arena banner with geometric chevron crest."""
    w, h = 64, 128
    img = PNMImage(w, h, 3)
    for y in range(h):
        fy = y / (h - 1)
        base = _lerp3(primary, secondary, fy)
        for x in range(w):
            fx = x / (w - 1)
            r, g, b = base
            if abs(fx - 0.5) < 0.14:
                r, g, b = _lerp3((r, g, b), secondary, 0.35)
            cx = abs(fx - 0.5)
            cy1 = abs((fy - 0.34) - cx * 0.48)
            cy2 = abs((fy - 0.43) - cx * 0.48)
            if (cy1 < 0.026 or cy2 < 0.026) and cx < 0.34:
                r, g, b = trim
            if 0.76 <= fy <= 0.79 or 0.83 <= fy <= 0.85:
                r, g, b = trim
            if fx < 0.06 or fx > 0.94 or fy < 0.025 or fy > 0.975:
                r, g, b = trim
            img.setXel(x, y, _clamp01(r), _clamp01(g), _clamp01(b))
    return _tex_from(img, name)


def _make_halo_tex(name="spot_halo"):
    """Soft radial additive glow sprite for overhead stadium spotlights."""
    size = 64
    img = PNMImage(size, size, 4)
    for y in range(size):
        dy = (y / (size - 1)) * 2.0 - 1.0
        for x in range(size):
            dx = (x / (size - 1)) * 2.0 - 1.0
            r2 = dx * dx + dy * dy
            if r2 >= 1.0:
                img.setXelA(x, y, 0.0, 0.0, 0.0, 0.0)
            else:
                core = math.exp(-r2 * 14.0)
                halo = math.exp(-r2 * 4.2) * (1.0 - r2)
                alpha = _clamp01(core * 0.75 + halo * 0.55)
                cr = _clamp01(0.95 + 0.05 * core)
                cg = _clamp01(0.90 + 0.09 * core)
                cb = _clamp01(0.98)
                img.setXelA(x, y, cr, cg, cb, alpha)
    return _tex_from(img, name)


def _make_under_medallion_tex(name="jumbo_under_medallion"):
    """Concentric lavender-and-gold geometric medallion texture for Jumbotron underside."""
    size = 128
    img = PNMImage(size, size, 3)
    c_bg_edge = (0.042, 0.036, 0.095)
    c_bg_mid = (0.125, 0.058, 0.265)
    c_gold = (0.98, 0.84, 0.42)
    c_lav = (0.74, 0.50, 1.00)
    for y in range(size):
        dy = (y / (size - 1)) * 2.0 - 1.0
        for x in range(size):
            dx = (x / (size - 1)) * 2.0 - 1.0
            rad = math.hypot(dx, dy)
            ang = math.atan2(dy, dx)
            # Soft radial royal-violet theatrical glow
            glow = math.exp(-((rad - 0.46) ** 2) * 7.5) * 0.85 + math.exp(-(rad * rad) * 4.0) * 0.45
            r, g, b = _lerp3(c_bg_edge, c_bg_mid, _clamp01(glow))

            # Subtle 16-ray radial geometric shimmer inside outer ring
            if 0.24 < rad < 0.84:
                rays = 0.5 + 0.5 * math.cos(ang * 16.0)
                r, g, b = _lerp3((r, g, b), c_lav, (rays ** 6) * 0.14)

            # Outer square architectural hairline border
            sq = max(abs(dx), abs(dy))
            if 0.92 <= sq <= 0.965:
                r, g, b = _lerp3((r, g, b), c_gold, 0.82)
            elif 0.875 <= sq < 0.90:
                r, g, b = _lerp3((r, g, b), c_lav, 0.55)

            # Concentric lavender & gold championship rings
            d_outer = abs(rad - 0.80)
            d_mid = abs(rad - 0.58)
            d_inner = abs(rad - 0.36)
            if d_outer < 0.026:
                r, g, b = _lerp3((r, g, b), c_lav, (1.0 - d_outer / 0.026) * 0.88)
            if d_mid < 0.030:
                r, g, b = _lerp3((r, g, b), c_gold, (1.0 - d_mid / 0.030) * 0.95)
            if d_inner < 0.024:
                r, g, b = _lerp3((r, g, b), c_lav, (1.0 - d_inner / 0.024) * 0.85)

            # Crisp 8-point geometric starburst crest around central medallion
            star_r = 0.46 + 0.10 * math.cos(ang * 8.0)
            d_star = abs(rad - star_r)
            if d_star < 0.018:
                r, g, b = _lerp3((r, g, b), c_gold, (1.0 - d_star / 0.018) * 0.72)

            img.setXel(x, y, _clamp01(r), _clamp01(g), _clamp01(b))
    return _tex_from(img, name)


# =============================================================================
# Text & Geometry Utilities
# =============================================================================
def _add_text(parent, text, color, font, pos, hpr=(0, 0, 0), max_w=None, max_h=0.45, text_grp=None):
    """Bake a crisp unlit static text mesh centered horizontally and vertically at pos."""
    tn = TextNode("arena_txt")
    tn.setText(text)
    tn.setAlign(TextNode.ACenter)
    tn.setTextColor(*color)
    if font is not None:
        tn.setFont(font)
    raw_w = tn.getWidth()
    sc = max_h
    if max_w is not None and raw_w > 0.05:
        sc = min(max_h, max_w / raw_w)
    np_ = parent.attachNewNode(tn.generate())
    np_.setScale(sc)
    # Center vertically roughly around baseline (cap-height ~0.72)
    np_.setPos(pos[0], pos[1], pos[2] - sc * 0.30)
    np_.setHpr(*hpr)
    if text_grp is not None:
        np_.wrtReparentTo(text_grp)
    else:
        np_.setShaderOff(1)
        np_.setLightOff(1)
        np_.setTransparency(TransparencyAttrib.MAlpha)
    return np_


def _register_led(led_accents, node, base_color, phase=0.0, speed=1.4, amp=0.12):
    S.unlit(node)
    led_accents.append(dict(
        node=node,
        base_color=tuple(base_color),
        phase=phase,
        speed=speed,
        amp=amp,
    ))
    return node


def _build_angled_panel_transform(p0, p1):
    """Return (mid_xy, length, heading_deg) for a panel running p0->p1 whose -Y faces right of p0->p1."""
    dx = p1[0] - p0[0]
    dy = p1[1] - p0[1]
    length = math.hypot(dx, dy)
    mid = ((p0[0] + p1[0]) * 0.5, (p0[1] + p1[1]) * 0.5)
    # Local +X = (cos h, sin h) along (dx, dy) -> local -Y = (sin h, -cos h)
    h = math.degrees(math.atan2(dy, dx))
    return mid, length, h


# =============================================================================
# 1. Glowing Championship LED Perimeter Boards (A-Boards)
# =============================================================================
def _build_perimeter_boards(parent, font, led_accents, text_grp=None):
    root = parent.attachNewNode("perimeter_boards")
    static_grp = root.attachNewNode("boards_static")
    S.glossy(static_grp, 55.0, 0.38)

    tex_a = _make_led_board_tex(
        "board_led_a",
        (0.08, 0.03, 0.24),
        (0.24, 0.08, 0.50),
        (0.07, 0.04, 0.22),
        (0.95, 0.78, 0.32),
    )
    tex_b = _make_led_board_tex(
        "board_led_b",
        (0.05, 0.06, 0.24),
        (0.18, 0.07, 0.46),
        (0.11, 0.04, 0.28),
        (0.74, 0.54, 1.00),
    )

    led_face_a = root.attachNewNode("boards_led_a")
    led_face_a.setTexture(tex_a)
    S.unlit(led_face_a)

    led_face_b = root.attachNewNode("boards_led_b")
    led_face_b.setTexture(tex_b)
    S.unlit(led_face_b)

    trim_gold_grp = root.attachNewNode("boards_trim_gold")
    trim_lav_grp = root.attachNewNode("boards_trim_lav")

    def make_panel(pos, h, width, text, text_col, idx, include_text=True):
        # Grounded horizontal plinth + rear support struts in static_grp
        p_static = static_grp.attachNewNode(f"ab_st_{idx}")
        p_static.setPos(pos)
        p_static.setH(h)

        plinth = M.box(width, 0.24, 0.06, _OBSIDIAN, "plinth")
        plinth.reparentTo(p_static)
        plinth.setZ(0.03)

        for sx in (-0.34, 0.34):
            strut = M.box(0.045, 0.045, 0.72, _STEEL_DARK, "strut")
            strut.reparentTo(p_static)
            strut.setPos(sx * width, 0.22, 0.36)
            strut.setP(22.0)

        # Tilted A-board chassis (P = -12 deg: top leans back away from court)
        board_h = 0.82
        board_d = 0.18
        st_tilt = p_static.attachNewNode("st_tilt")
        st_tilt.setZ(0.06)
        st_tilt.setP(-12.0)
        body = M.box(width, board_d, board_h, _OBSIDIAN, "body")
        body.reparentTo(st_tilt)
        body.setZ(board_h * 0.5)

        # Vibrant unlit LED screen (batched by texture)
        face_parent = (led_face_a if idx % 2 == 0 else led_face_b).attachNewNode("lf_tf")
        face_parent.setPos(pos[0], pos[1], pos[2] + 0.06)
        face_parent.setHpr(h, -12.0, 0.0)
        led = M.quad(width - 0.06, board_h - 0.10, (1, 1, 1, 1), "led_face")
        led.reparentTo(face_parent)
        led.setP(90)
        led.setPos(0, -board_d * 0.5 - 0.005, board_h * 0.5)

        # Top & bottom glowing lavender-gold LED trim bars (batched into 2 animated wave groups)
        top_grp = trim_gold_grp if idx % 2 == 0 else trim_lav_grp
        bot_grp = trim_lav_grp if idx % 2 == 0 else trim_gold_grp

        t_tf = top_grp.attachNewNode("tt_tf")
        t_tf.setPos(pos[0], pos[1], pos[2] + 0.06)
        t_tf.setHpr(h, -12.0, 0.0)
        top_bar = M.box(width - 0.02, 0.030, 0.036, (1, 1, 1, 1), "trim_top")
        top_bar.reparentTo(t_tf)
        top_bar.setPos(0, -board_d * 0.5 - 0.004, board_h - 0.022)

        b_tf = bot_grp.attachNewNode("bt_tf")
        b_tf.setPos(pos[0], pos[1], pos[2] + 0.06)
        b_tf.setHpr(h, -12.0, 0.0)
        bot_bar = M.box(width - 0.02, 0.030, 0.032, (1, 1, 1, 1), "trim_bot")
        bot_bar.reparentTo(b_tf)
        bot_bar.setPos(0, -board_d * 0.5 - 0.004, 0.020)

        if include_text and text:
            txt_tf = root.attachNewNode(f"ab_txt_{idx}")
            txt_tf.setPos(pos[0], pos[1], pos[2] + 0.06)
            txt_tf.setHpr(h, -12.0, 0.0)
            _add_text(
                txt_tf,
                text,
                text_col,
                font,
                pos=(0.0, -board_d * 0.5 - 0.018, board_h * 0.5),
                max_w=width - 0.45,
                max_h=0.38,
                text_grp=text_grp,
            )
            if text_grp is not None:
                txt_tf.removeNode()

    idx = 0
    # North (y = +9.6, 3 panels spanning x = -6.6..+6.6, facing -Y => H = 0)
    for cx in (-4.4, 0.0, 4.4):
        txt, col = _BOARD_COPY[idx % len(_BOARD_COPY)]
        make_panel((cx, 9.6, 0.0), 0.0, 4.36, txt, col, idx)
        idx += 1

    # South (y = -9.6, 3 panels spanning x = -6.6..+6.6, facing +Y => H = 180)
    for cx in (-4.4, 0.0, 4.4):
        txt, col = _BOARD_COPY[idx % len(_BOARD_COPY)]
        make_panel((cx, -9.6, 0.0), 180.0, 4.36, txt, col, idx)
        idx += 1

    # East (x = +6.8, 3 panels spanning y = -8.4..+8.4, facing -X => H = -90)
    for cy in (-5.6, 0.0, 5.6):
        txt, col = _BOARD_COPY[idx % len(_BOARD_COPY)]
        make_panel((6.8, cy, 0.0), -90.0, 5.56, txt, col, idx)
        idx += 1

    # West (x = -6.8, 3 panels spanning y = -8.4..+8.4, facing +X => H = +90)
    for cy in (-5.6, 0.0, 5.6):
        txt, col = _BOARD_COPY[idx % len(_BOARD_COPY)]
        make_panel((-6.8, cy, 0.0), 90.0, 5.56, txt, col, idx)
        idx += 1

    # Angled corner stanchions & sleek bridging corner A-panels connecting N/S to E/W
    corners = [
        ((6.6, 9.6), (6.8, 8.4)),     # NE
        ((6.8, -8.4), (6.6, -9.6)),   # SE
        ((-6.6, -9.6), (-6.8, -8.4)), # SW
        ((-6.8, 8.4), (-6.6, 9.6)),   # NW
    ]
    for p0, p1 in corners:
        mid, length, h = _build_angled_panel_transform(p0, p1)
        make_panel((mid[0], mid[1], 0.0), h, max(0.9, length - 0.06), "", _GOLD, idx, include_text=False)
        idx += 1
        for px, py in (p0, p1):
            post = M.cylinder(0.11, 0.90, 12, _CHARCOAL, "corner_post")
            post.reparentTo(static_grp)
            post.setPos(px, py, 0.0)
            cap = M.cylinder(0.118, 0.04, 12, _GOLD, "corner_cap")
            cap.reparentTo(static_grp)
            cap.setPos(px, py, 0.88)
            ring = M.cylinder(0.116, 0.08, 12, (1, 1, 1, 1), "corner_led")
            ring.reparentTo(trim_lav_grp)
            ring.setPos(px, py, 0.78)

    static_grp.flattenStrong()
    led_face_a.flattenStrong()
    led_face_b.flattenStrong()
    trim_gold_grp.flattenStrong()
    trim_lav_grp.flattenStrong()

    trim_gold_grp.setColorScale(*_GOLD_BRIGHT)
    _register_led(led_accents, trim_gold_grp, _GOLD_BRIGHT, phase=0.0, speed=1.45, amp=0.14)
    trim_lav_grp.setColorScale(*_LAVENDER)
    _register_led(led_accents, trim_lav_grp, _LAVENDER, phase=1.7, speed=1.45, amp=0.14)
    return root


# =============================================================================
# 2. Lower & Upper Grandstands (Risers, Molded Seats, Illuminated Aisles, Glass)
# =============================================================================
def _build_batched_seats_geom(spec, name):
    """Build all contoured molded stadium seats for a stand in a single GeomNode.

    Each seat has a dark pedestal mount, angled plum-charcoal seat pan, and
    curved 2-segment angled backrest with subtle color variation.
    Skips aisle widths +/-0.55m around each aisle_frac * width.
    """
    width = spec["width"]
    rows = spec["rows"]
    rise = spec["rise"]
    tread = spec["tread"]
    aisle_xs = [a * width for a in spec["aisles"]]

    # Precompute valid seat positions (row, x)
    seat_pitch = 0.56
    margin = 0.34
    usable_w = max(0.0, width - 2.0 * margin)
    n_cols = max(1, int(usable_w / seat_pitch))
    step_x = usable_w / max(1, n_cols)

    positions = []
    for r in range(rows):
        y_c = -r * tread
        z_top = (r + 1) * rise
        for c in range(n_cols + 1):
            x = -usable_w * 0.5 + c * step_x
            if any(abs(x - ax) < 0.55 for ax in aisle_xs):
                continue
            positions.append((r, c, x, y_c, z_top))

    if not positions:
        return NodePath(name)

    # Per seat: 3 oriented boxes (pedestal + seat pan + angled backrest)
    # 6 faces * 4 verts = 24 verts/box => 72 verts/seat (36 tris/seat)
    verts_per_seat = 72
    vdata = GeomVertexData(name, GeomVertexFormat.getV3n3c4t2(), Geom.UHStatic)
    vdata.setNumRows(len(positions) * verts_per_seat)
    vw = GeomVertexWriter(vdata, "vertex")
    nw = GeomVertexWriter(vdata, "normal")
    cw = GeomVertexWriter(vdata, "color")
    tw = GeomVertexWriter(vdata, "texcoord")
    tris = GeomTriangles(Geom.UHStatic)

    uvs = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))
    unit_faces = (
        ((1.0, 0.0, 0.0), ((1, -1, -1), (1, 1, -1), (1, 1, 1), (1, -1, 1))),
        ((-1.0, 0.0, 0.0), ((-1, 1, -1), (-1, -1, -1), (-1, -1, 1), (-1, 1, 1))),
        ((0.0, 1.0, 0.0), ((1, 1, -1), (-1, 1, -1), (-1, 1, 1), (1, 1, 1))),
        ((0.0, -1.0, 0.0), ((-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1))),
        ((0.0, 0.0, 1.0), ((-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1))),
        ((0.0, 0.0, -1.0), ((-1, 1, -1), (1, 1, -1), (1, -1, -1), (-1, -1, -1))),
    )

    v_idx = 0

    def emit_box(cx, cy, cz, hx, hy, hz, pitch_rad, col):
        nonlocal v_idx
        cp = math.cos(pitch_rad)
        sp = math.sin(pitch_rad)
        for (nx, ny, nz), corners in unit_faces:
            # Rotate normal around X by pitch_rad: y' = y*cp - z*sp, z' = y*sp + z*cp
            rny = ny * cp - nz * sp
            rnz = ny * sp + nz * cp
            for k, (sx, sy, sz) in enumerate(corners):
                lx, ly, lz = sx * hx, sy * hy, sz * hz
                py = cy + ly * cp - lz * sp
                pz = cz + ly * sp + lz * cp
                vw.addData3(cx + lx, py, pz)
                nw.addData3(nx, rny, rnz)
                cw.addData4(*col)
                tw.addData2(*uvs[k])
            tris.addVertices(v_idx, v_idx + 1, v_idx + 2)
            tris.addVertices(v_idx, v_idx + 2, v_idx + 3)
            v_idx += 4

    pan_pitch = math.radians(-5.0)
    back_pitch = math.radians(-11.0)

    for (r, c, x, y_c, z_top) in positions:
        # Subtle rich stadium seat tone variation
        base_col = _SEAT_PLUM if ((r + c) % 3 != 0) else _SEAT_PLUM_ALT
        # Dark steel riser pedestal
        emit_box(x, y_c - 0.14, z_top + 0.105, 0.075, 0.065, 0.105, 0.0, _SEAT_FRAME)
        # Contoured seat pan (sits at z_top + 0.22, facing +Y)
        emit_box(x, y_c - 0.06, z_top + 0.225, 0.215, 0.175, 0.032, pan_pitch, base_col)
        # Molded curved-angle backrest (sits cleanly behind seat pan)
        back_col = (base_col[0] * 1.08, base_col[1] * 1.08, base_col[2] * 1.10, 1.0)
        emit_box(x, y_c - 0.245, z_top + 0.435, 0.210, 0.032, 0.210, back_pitch, back_col)

    geom = Geom(vdata)
    geom.addPrimitive(tris)
    gnode = GeomNode(name)
    gnode.addGeom(geom)
    return NodePath(gnode)


def _build_stand_section(buckets, spec, is_upper, led_accents):
    name = spec["name"]
    pos = spec["pos"]
    h = spec["h"]
    width = spec["width"]
    rows = spec["rows"]
    rise = spec["rise"]
    tread = spec["tread"]
    aisle_xs = [a * width for a in spec["aisles"]]

    concrete_grp = buckets["concrete"].attachNewNode(f"concrete_{name}")
    concrete_grp.setPos(*pos)
    concrete_grp.setH(h)

    chrome_grp = buckets["chrome"].attachNewNode(f"chrome_{name}")
    chrome_grp.setPos(*pos)
    chrome_grp.setH(h)

    glass_grp = buckets["glass"].attachNewNode(f"glass_{name}")
    glass_grp.setPos(*pos)
    glass_grp.setH(h)

    aisle_led_grp = None
    if aisle_xs:
        aisle_led_grp = buckets["aisles"].attachNewNode(f"aisle_leds_{name}")
        aisle_led_grp.setPos(*pos)
        aisle_led_grp.setH(h)
        S.unlit(aisle_led_grp)

    # --- Tiered Concrete Risers ---
    for r in range(rows):
        y_c = -r * tread
        z_top = (r + 1) * rise
        col = _SLATE_A if (r % 2 == 0) else _SLATE_B
        if not is_upper:
            # Solid down to z = 0
            slab_h = z_top
            slab_zc = z_top * 0.5
        else:
            # Stepped structural concrete balcony deck (never dips below z_local = -0.18)
            slab_h = rise + 0.22
            slab_zc = z_top - slab_h * 0.5
        step = M.box(width, tread + 0.03, slab_h, col, "riser")
        step.reparentTo(concrete_grp)
        step.setPos(0.0, y_c, slab_zc)

        # Crisp front nosing trim strip along each row
        nose = M.box(width + 0.01, 0.055, 0.032, _NOSING, "nosing")
        nose.reparentTo(concrete_grp)
        nose.setPos(0.0, y_c + tread * 0.5 - 0.01, z_top - 0.012)

    # Rear concourse deck behind row rows - 1
    last_y = -(rows - 1) * tread
    last_top = rows * rise
    conc_depth = 1.65 if not is_upper else 1.40
    conc_y = last_y - tread * 0.5 - conc_depth * 0.5
    if not is_upper:
        conc = M.box(width + 0.4, conc_depth, last_top, _CHARCOAL, "concourse")
        conc.reparentTo(concrete_grp)
        conc.setPos(0.0, conc_y, last_top * 0.5)
        # Low concourse safety rail behind last row (top <= 4.16m, cleanly below orbit cam z=5.2)
        rail_y = last_y - tread * 0.5 - 0.18
        top_rail = M.box(width, 0.045, 0.045, _CHROME, "back_rail")
        top_rail.reparentTo(chrome_grp)
        top_rail.setPos(0.0, rail_y, last_top + 0.78)
        n_posts = max(3, int(width / 2.2) + 1)
        for pi in range(n_posts):
            px = -width * 0.48 + (width * 0.96) * pi / max(1, n_posts - 1)
            post = M.box(0.038, 0.038, 0.78, _STEEL, "back_post")
            post.reparentTo(concrete_grp)
            post.setPos(px, rail_y, last_top + 0.39)
    else:
        conc = M.box(width + 0.4, conc_depth, 0.40, _CHARCOAL, "u_concourse")
        conc.reparentTo(concrete_grp)
        conc.setPos(0.0, conc_y, last_top - 0.20)
        # Upper stand structural front lip connecting into mid-tier fascia
        lip = M.box(width + 0.1, 0.30, 0.30, _OBSIDIAN, "u_lip")
        lip.reparentTo(concrete_grp)
        lip.setPos(0.0, tread * 0.5 - 0.10, -0.10)

    # Side cheek walls framing the stand ends
    for sx in (-1.0, 1.0):
        side_x = sx * (width * 0.5 + 0.14)
        for r in range(rows):
            y_c = -r * tread
            z_top = (r + 1) * rise
            cheek_h = (z_top + 0.42) if not is_upper else (rise + 0.55)
            cheek_zc = (z_top + 0.42) * 0.5 if not is_upper else (z_top + 0.36 - cheek_h * 0.5)
            chk = M.box(0.28, tread + 0.04, cheek_h, _CHARCOAL, "cheek")
            chk.reparentTo(concrete_grp)
            chk.setPos(side_x, y_c, cheek_zc)

    # --- Molded Stadium Seats (merged across all stands into shared seats bucket) ---
    seats_np = _build_batched_seats_geom(spec, f"seats_{name}")
    seats_np.reparentTo(buckets["seats"])
    seats_np.setPos(*pos)
    seats_np.setH(h)

    # --- Illuminated Walkway Aisles (Half-Steps + Glowing Step-Edge LEDs) ---
    for ai, ax in enumerate(aisle_xs):
        for r in range(rows):
            y_c = -r * tread
            z_top = (r + 1) * rise
            # Intermediate half-step in the walkway aisle
            hs = M.box(1.04, tread * 0.52, rise * 0.52, _CHARCOAL, "half_step")
            hs.reparentTo(concrete_grp)
            hs.setPos(ax, y_c + tread * 0.24, z_top - rise * 0.74)

            # Warm-amber glowing step-edge LED strip on main row riser
            led_main = M.box(0.92, 0.024, 0.024, _AMBER_STEP, "step_led")
            led_main.reparentTo(aisle_led_grp)
            led_main.setPos(ax, y_c + tread * 0.50 + 0.006, z_top - 0.014)

            # Soft-lavender secondary step LED on half-step
            led_half = M.box(0.84, 0.020, 0.020, _LAVENDER, "half_led")
            led_half.reparentTo(aisle_led_grp)
            led_half.setPos(ax, y_c + 0.01, z_top - rise * 0.50 - 0.012)

            # Subtle vertical side runner guides bordering the aisle
            for sx in (-0.50, 0.50):
                side_led = M.box(0.018, tread * 0.85, 0.018, (0.85, 0.65, 1.0, 1.0), "aisle_side")
                side_led.reparentTo(aisle_led_grp)
                side_led.setPos(ax + sx, y_c, z_top + 0.012)

    # --- Front Glass & Chrome Safety Balustrade ---
    bal_y = tread * 0.5 - 0.03
    if not is_upper:
        z_bot = rise
        z_top_rail = rise + 0.72
    else:
        z_bot = 0.0
        z_top_rail = 0.80
    bal_h = z_top_rail - z_bot

    # Split balustrade into clean spans between aisles (with small entry gaps at lower aisles)
    cuts = [-width * 0.5]
    for ax in sorted(aisle_xs):
        if not is_upper:
            cuts.extend([ax - 0.52, ax + 0.52])
    cuts.append(width * 0.5)

    for i in range(0, len(cuts), 2):
        x0, x1 = cuts[i], cuts[i + 1]
        span = x1 - x0
        if span < 0.4:
            continue
        mid_x = (x0 + x1) * 0.5

        # Dark anodized base shoe channel
        shoe = M.box(span, 0.07, 0.075, _OBSIDIAN, "shoe")
        shoe.reparentTo(concrete_grp)
        shoe.setPos(mid_x, bal_y, z_bot + 0.038)

        # Smoked architectural safety glass panel
        pane = M.box(span - 0.04, 0.022, bal_h - 0.11, _GLASS, "glass_pane")
        pane.reparentTo(glass_grp)
        pane.setPos(mid_x, bal_y, z_bot + 0.075 + (bal_h - 0.11) * 0.5)

        # Brushed chrome top handrail
        rail = M.box(span + 0.04, 0.052, 0.042, _CHROME, "handrail")
        rail.reparentTo(chrome_grp)
        rail.setPos(mid_x, bal_y, z_top_rail)

        # Brushed chrome vertical stanchions every ~1.8m
        n_st = max(2, int(span / 1.8) + 1)
        for si in range(n_st):
            sx_pos = x0 + 0.06 + (span - 0.12) * si / max(1, n_st - 1)
            st = M.box(0.034, 0.048, bal_h - 0.04, _CHROME, "stanchion")
            st.reparentTo(chrome_grp)
            st.setPos(sx_pos, bal_y, z_bot + (bal_h - 0.04) * 0.5)

    # Flatten per-stand animated aisle LEDs while static concrete/seats/chrome/glass flatten globally
    if aisle_led_grp is not None:
        aisle_led_grp.flattenStrong()
        aisle_led_grp.setColorScale(1.0, 1.0, 1.0, 1.0)
        _register_led(led_accents, aisle_led_grp, (1.0, 1.0, 1.0, 1.0), phase=len(led_accents) * 0.3, speed=1.1, amp=0.08)


def _build_grandstands(parent, led_accents):
    root = parent.attachNewNode("grandstands")

    concrete_all = root.attachNewNode("grandstands_concrete")
    S.glossy(concrete_all, 16.0, 0.08)

    seats_all = root.attachNewNode("grandstands_seats")
    S.glossy(seats_all, 36.0, 0.24)

    chrome_all = root.attachNewNode("grandstands_chrome")
    S.glossy(chrome_all, 92.0, 0.80)

    glass_all = root.attachNewNode("grandstands_glass")
    glass_all.setTransparency(TransparencyAttrib.MAlpha)
    glass_all.setTwoSided(True)
    glass_all.setDepthWrite(False)
    glass_all.setBin("transparent", 12)
    S.glossy(glass_all, 110.0, 0.72)

    aisles_root = root.attachNewNode("grandstands_aisle_leds")

    buckets = dict(
        concrete=concrete_all,
        seats=seats_all,
        chrome=chrome_all,
        glass=glass_all,
        aisles=aisles_root,
    )

    for spec in LOWER_STANDS:
        _build_stand_section(buckets, spec, is_upper=False, led_accents=led_accents)
    for spec in UPPER_STANDS:
        _build_stand_section(buckets, spec, is_upper=True, led_accents=led_accents)

    concrete_all.flattenStrong()
    seats_all.flattenStrong()
    chrome_all.flattenStrong()
    glass_all.flattenStrong()
    return root


# =============================================================================
# 3. Mid-Tier Glowing LED Fascia Ribbon (z = 4.45..5.15)
# =============================================================================
def _build_mid_fascia(parent, font, led_accents, text_grp=None):
    root = parent.attachNewNode("mid_tier_fascia")
    housing_grp = root.attachNewNode("fascia_housing")
    S.glossy(housing_grp, 60.0, 0.45)

    fascia_tex = _make_fascia_tex()

    # Continuous closed octagonal fascia ring right under upper balcony (z = 4.45..5.15)
    # Ordered clockwise from North-West so local -Y points inward toward center court!
    # North: y=18.8, East: x=17.5, West: x=-17.5, South: y=-25.4 + NE/SE/SW/NW bridges
    ring_pts = [
        (-12.6,  18.8),  # 0: North left
        ( 12.6,  18.8),  # 1: North right
        ( 17.5,  13.4),  # 2: East north
        ( 17.5, -13.4),  # 3: East south
        ( 12.6, -25.4),  # 4: South right
        (-12.6, -25.4),  # 5: South left
        (-17.5, -13.4),  # 6: West south
        (-17.5,  13.4),  # 7: West north
    ]
    segment_texts = [
        "极速羽球公开赛  ·  WORLD SERIES 1000  ·  紫曜中心球场",
        "LAVENDER COURT",
        "CHAMPIONSHIP FINALS  ·  SMASH OPEN  ·  FEATHER CUP 2026",
        "WORLD SERIES 1000",
        "极速羽球公开赛  ·  CHAMPIONSHIP FINALS  ·  全力杀球",
        "SMASH OPEN 2026",
        "紫曜中心球场  ·  LAVENDER COURT  ·  WORLD SERIES 1000",
        "FEATHER CUP 2026",
    ]

    z_mid = 4.80
    ribbon_h = 0.70

    strip_grp = root.attachNewNode("fascia_strips")
    strip_grp.setTexture(fascia_tex)
    S.unlit(strip_grp)

    f_top_grp = root.attachNewNode("fascia_trim_top")
    f_bot_grp = root.attachNewNode("fascia_trim_bot")

    for i in range(len(ring_pts)):
        p0 = ring_pts[i]
        p1 = ring_pts[(i + 1) % len(ring_pts)]
        mid, length, h = _build_angled_panel_transform(p0, p1)

        seg = root.attachNewNode(f"fascia_seg_{i}")
        seg.setPos(mid[0], mid[1], z_mid)
        seg.setH(h)

        # Dark metallic fascia backing box (extends outward along +Y local, away from court)
        box_d = 0.38
        backing = M.box(length + 0.16, box_d, ribbon_h + 0.04, _OBSIDIAN, "fascia_body")
        backing.reparentTo(housing_grp)
        rad = math.radians(h)
        out_x, out_y = -math.sin(rad) * (box_d * 0.5), math.cos(rad) * (box_d * 0.5)
        backing.setPos(mid[0] + out_x, mid[1] + out_y, z_mid)
        backing.setH(h)

        # Glowing violet-to-gold gradient LED strip facing court (-Y local)
        s_tf = strip_grp.attachNewNode("fs_tf")
        s_tf.setPos(mid[0], mid[1], z_mid)
        s_tf.setH(h)
        uv_rep = max(1.0, round(length / 6.5))
        strip = M.quad(length + 0.04, ribbon_h - 0.10, (1, 1, 1, 1), "fascia_strip", uv=(uv_rep, 1))
        strip.reparentTo(s_tf)
        strip.setP(90)
        strip.setPos(0.0, -0.006, 0.0)

        # Animated top gold & bottom lavender luminous trim rails (batched)
        tt_tf = f_top_grp.attachNewNode("ft_tf")
        tt_tf.setPos(mid[0], mid[1], z_mid)
        tt_tf.setH(h)
        t_trim = M.box(length + 0.06, 0.025, 0.038, (1, 1, 1, 1), "f_trim_top")
        t_trim.reparentTo(tt_tf)
        t_trim.setPos(0.0, -0.012, ribbon_h * 0.5 - 0.018)

        bt_tf = f_bot_grp.attachNewNode("fb_tf")
        bt_tf.setPos(mid[0], mid[1], z_mid)
        bt_tf.setH(h)
        b_trim = M.box(length + 0.06, 0.025, 0.034, (1, 1, 1, 1), "f_trim_bot")
        b_trim.reparentTo(bt_tf)
        b_trim.setPos(0.0, -0.012, -ribbon_h * 0.5 + 0.018)

        # Repeating championship accent copy
        copy_str = segment_texts[i]
        if length > 18.0:
            for sx in (-0.26, 0.26):
                _add_text(
                    seg,
                    copy_str,
                    (1.0, 0.94, 0.72, 1.0),
                    font,
                    pos=(sx * length, -0.022, 0.0),
                    max_w=length * 0.44,
                    max_h=0.33,
                    text_grp=text_grp,
                )
        else:
            _add_text(
                seg,
                copy_str,
                (0.92, 0.84, 1.0, 1.0),
                font,
                pos=(0.0, -0.022, 0.0),
                max_w=length * 0.80,
                max_h=0.30,
                text_grp=text_grp,
            )
        if text_grp is not None:
            seg.removeNode()

        # Recessed under-balcony concourse back wall (pushed back on SE/SW corners to clear se/sw stands)
        wall_off = 4.65 if i in (3, 5) else 0.75
        wall_out_x, wall_out_y = -math.sin(rad) * wall_off, math.cos(rad) * wall_off
        c_wall = M.box(length + 0.6, 0.26, 4.46, _WALL_DARK, "conc_wall")
        c_wall.reparentTo(housing_grp)
        c_wall.setPos(mid[0] + wall_out_x, mid[1] + wall_out_y, 2.23)
        c_wall.setH(h)

        # Subtle architectural soffit ceiling bridging fascia to concourse back wall
        soffit = M.box(length + 0.4, wall_off + 0.05, 0.14, _CHARCOAL, "soffit")
        soffit.reparentTo(housing_grp)
        soffit.setPos(mid[0] + wall_out_x * 0.5, mid[1] + wall_out_y * 0.5, 4.42)
        soffit.setH(h)

    housing_grp.flattenStrong()
    strip_grp.flattenStrong()
    f_top_grp.flattenStrong()
    f_bot_grp.flattenStrong()

    f_top_grp.setColorScale(*_GOLD_BRIGHT)
    _register_led(led_accents, f_top_grp, _GOLD_BRIGHT, phase=0.6, speed=1.25, amp=0.13)
    f_bot_grp.setColorScale(*_LAVENDER)
    _register_led(led_accents, f_bot_grp, _LAVENDER, phase=2.2, speed=1.25, amp=0.13)
    return root


# =============================================================================
# 4. Upper Arena Enclosure, Structural Columns & Twin Giant North End-Screens
# =============================================================================
def _add_ibeam_column(parent, x, y, z0, z1, heading=0.0, w=0.46, d=0.48, flange=0.08):
    """Build a steel I-beam structural column between z0 and z1."""
    h = z1 - z0
    zc = (z0 + z1) * 0.5
    col_node = parent.attachNewNode("ibeam")
    col_node.setPos(x, y, zc)
    col_node.setH(heading)
    # Central web
    web = M.box(w * 0.28, d - flange * 2.0, h, _STEEL_DARK, "web")
    web.reparentTo(col_node)
    # Front and back flanges
    for sy in (-1.0, 1.0):
        fl = M.box(w, flange, h, _STEEL, "flange")
        fl.reparentTo(col_node)
        fl.setY(sy * (d * 0.5 - flange * 0.5))
    # Subtle gold/steel capital bracket near top
    cap = M.box(w + 0.12, d + 0.12, 0.26, _CHARCOAL, "cap")
    cap.reparentTo(col_node)
    cap.setZ(h * 0.5 - 0.14)


def _build_enclosure_and_screens(parent, font, led_accents, text_grp=None):
    root = parent.attachNewNode("enclosure_and_screens")
    walls_grp = root.attachNewNode("outer_walls")
    S.glossy(walls_grp, 14.0, 0.08)

    steel_grp = root.attachNewNode("columns_steel")
    S.glossy(steel_grp, 60.0, 0.45)

    # Outer arena acoustic perimeter walls (z = 0..17.0) cleanly outside all upper bowls
    # X in [-24.0, +24.0], Y in [-31.2, +25.4]
    wall_h = 17.0
    wall_zc = wall_h * 0.5
    wall_defs = [
        # (cx, cy, sx, sy)
        (  0.0,  25.4, 48.6, 0.40),  # North
        (  0.0, -31.2, 48.6, 0.40),  # South
        ( 24.0,  -2.9, 0.40, 57.0),  # East
        (-24.0,  -2.9, 0.40, 57.0),  # West
    ]
    for cx, cy, sx, sy in wall_defs:
        w_box = M.box(sx, sy, wall_h, _WALL_DARK, "outer_wall")
        w_box.reparentTo(walls_grp)
        w_box.setPos(cx, cy, wall_zc)

    # Subtle vertical acoustic panel ribs along upper walls (z = 5.2..16.5) for rich dark texture
    for x in range(-20, 21, 4):
        for y_rib in (25.12, -30.92):
            rib = M.box(0.24, 0.16, 11.2, _WALL_RIB, "rib_ns")
            rib.reparentTo(walls_grp)
            rib.setPos(float(x), y_rib, 10.8)
    for y in range(-28, 25, 4):
        for x_rib in (23.72, -23.72):
            rib = M.box(0.16, 0.24, 11.2, _WALL_RIB, "rib_ew")
            rib.reparentTo(walls_grp)
            rib.setPos(x_rib, float(y), 10.8)

    # Subtle ambient upper-wall horizontal LED architectural cove wash (z = 11.4, batched)
    cove_grp = root.attachNewNode("cove_leds")
    cove_defs = [
        ((  0.0,  25.05, 11.4), (46.8, 0.08, 0.10)),
        ((  0.0, -30.85, 11.4), (46.8, 0.08, 0.10)),
        (( 23.65, -2.9,  11.4), (0.08, 55.6, 0.10)),
        ((-23.65, -2.9,  11.4), (0.08, 55.6, 0.10)),
    ]
    cove_col = (0.42, 0.22, 0.78, 1.0)
    for pos, sz in cove_defs:
        cove = M.box(sz[0], sz[1], sz[2], (1, 1, 1, 1), "cove_led")
        cove.reparentTo(cove_grp)
        cove.setPos(*pos)
    cove_grp.flattenStrong()
    cove_grp.setColorScale(*cove_col)
    _register_led(led_accents, cove_grp, cove_col, phase=0.9, speed=0.9, amp=0.14)

    # Structural Steel I-Beam Columns framing upper bowl bays (strictly outside r = 17.5!)
    for x in (-18.0, -12.0, -6.0, 0.0, 6.0, 12.0, 18.0):
        _add_ibeam_column(steel_grp, x, 24.8, 5.0, 16.4, heading=0.0)
        _add_ibeam_column(steel_grp, x, -30.5, 5.0, 16.4, heading=0.0)
    for y in (-24.0, -16.0, -8.0, 0.0, 8.0, 16.0, 22.0):
        _add_ibeam_column(steel_grp, 23.4, y, 5.0, 16.4, heading=90.0)
        _add_ibeam_column(steel_grp, -23.4, y, 5.0, 16.4, heading=90.0)

    # Lower concourse structural support columns tucked behind fascia line (z = 0..4.5, r > 17.9)
    for x in (-11.0, -5.5, 5.5, 11.0):
        _add_ibeam_column(steel_grp, x, 19.35, 0.0, 4.5, heading=0.0, w=0.34, d=0.36)
        _add_ibeam_column(steel_grp, x, -25.95, 0.0, 4.5, heading=0.0, w=0.34, d=0.36)
    for y in (-11.0, -5.5, 0.0, 5.5, 11.0):
        _add_ibeam_column(steel_grp, 18.05, y, 0.0, 4.5, heading=90.0, w=0.34, d=0.36)
        _add_ibeam_column(steel_grp, -18.05, y, 0.0, 4.5, heading=90.0, w=0.34, d=0.36)

    # --- Twin Giant Arena Video Screens (North End: x = +/-6.6, y = 24.0, z = 11.2, 6.0 x 3.2) ---
    # Mounted cleanly above & behind upper North spectators (u_north rows end at y=23.6, z<=9.2)
    screen_tex_l = _make_screen_tex("north_screen_l", variant=0)
    screen_tex_r = _make_screen_tex("north_screen_r", variant=1)

    screen_specs = [
        (-6.6, screen_tex_l, "WORLD SERIES 1000", "极速羽球公开赛", "紫曜中心球场 · SHOW COURT 1"),
        ( 6.6, screen_tex_r, "CHAMPIONSHIP FINALS", "SMASH OPEN 2026", "FEATHER CUP · 巅峰对决"),
    ]
    scr_w, scr_h = 6.0, 3.2
    for si, (sx, tex, header, main_t, sub_t) in enumerate(screen_specs):
        sc_node = root.attachNewNode(f"giant_screen_{si}")
        sc_node.setPos(sx, 24.0, 11.2)

        # Heavy dark architectural bezel chassis
        chassis = M.box(scr_w + 0.34, 0.34, scr_h + 0.34, _OBSIDIAN, "scr_chassis")
        chassis.reparentTo(sc_node)
        chassis.setY(0.17)
        S.glossy(chassis, 55.0, 0.42)

        # Glowing LED screen face facing -Y
        face = M.quad(scr_w, scr_h, (1, 1, 1, 1), "scr_face")
        face.reparentTo(sc_node)
        face.setP(90)
        face.setY(-0.008)
        face.setTexture(tex)
        S.unlit(face)

        # Top & bottom luminous trim bars
        for sz, col, ph in ((scr_h * 0.5 + 0.14, _GOLD_BRIGHT, si * 0.9), (-scr_h * 0.5 - 0.14, _LAVENDER, si * 0.9 + 1.5)):
            bar = M.box(scr_w + 0.30, 0.05, 0.065, (1, 1, 1, 1), "scr_trim")
            bar.reparentTo(sc_node)
            bar.setPos(0.0, -0.005, sz)
            bar.setColorScale(*col)
            _register_led(led_accents, bar, col, phase=ph, speed=1.3, amp=0.14)

        # Broadcast typography on screen
        _add_text(sc_node, header, _GOLD_BRIGHT, font, pos=(0.0, -0.025, 1.10), max_w=scr_w * 0.85, max_h=0.34, text_grp=text_grp)
        _add_text(sc_node, main_t, (1.0, 1.0, 1.0, 1.0), font, pos=(0.0, -0.025, 0.04), max_w=scr_w * 0.86, max_h=0.72, text_grp=text_grp)
        _add_text(sc_node, sub_t, (0.86, 0.78, 1.0, 1.0), font, pos=(0.0, -0.025, -1.10), max_w=scr_w * 0.86, max_h=0.30, text_grp=text_grp)

        # Steel suspension hangers up to North roof truss (z = 12.95..15.30)
        for hx in (-2.2, 2.2):
            rod = M.cylinder(0.045, 2.35, 8, _STEEL, "scr_hanger")
            rod.reparentTo(steel_grp)
            rod.setPos(sx + hx, 24.17, 12.95)
        # Rear horizontal tie-back struts to upper North wall (y = 24.30..25.40)
        for hx in (-2.2, 2.2):
            tie = M.box(0.09, 1.10, 0.09, _STEEL_DARK, "scr_tie")
            tie.reparentTo(steel_grp)
            tie.setPos(sx + hx, 24.85, 12.55)

    # --- Central Illuminated Championship Header Crest (x = 0, y = 24.0, z = 11.5) ---
    crest = root.attachNewNode("championship_crest")
    crest.setPos(0.0, 24.0, 11.5)
    crest_w, crest_h = 6.1, 1.65

    c_body = M.box(crest_w, 0.28, crest_h, _OBSIDIAN, "crest_body")
    c_body.reparentTo(crest)
    c_body.setY(0.14)
    S.glossy(c_body, 65.0, 0.48)

    c_bg = M.quad(crest_w - 0.16, crest_h - 0.16, (1, 1, 1, 1), "crest_bg")
    c_bg.reparentTo(crest)
    c_bg.setP(90)
    c_bg.setY(-0.008)
    c_bg.setTexture(screen_tex_l)
    S.unlit(c_bg)

    # Double illuminated gold & lavender crest border bars
    for sz, col in ((crest_h * 0.5 - 0.02, _GOLD_BRIGHT), (-crest_h * 0.5 + 0.02, _GOLD_BRIGHT)):
        hb = M.box(crest_w + 0.06, 0.05, 0.06, (1, 1, 1, 1), "crest_hbar")
        hb.reparentTo(crest)
        hb.setPos(0.0, -0.010, sz)
        hb.setColorScale(*col)
        _register_led(led_accents, hb, col, phase=0.3, speed=1.4, amp=0.15)
    for sx in (-crest_w * 0.5 + 0.02, crest_w * 0.5 - 0.02):
        vb = M.box(0.06, 0.05, crest_h, (1, 1, 1, 1), "crest_vbar")
        vb.reparentTo(crest)
        vb.setPos(sx, -0.010, 0.0)
        vb.setColorScale(*_LAVENDER)
        _register_led(led_accents, vb, _LAVENDER, phase=1.8, speed=1.4, amp=0.15)

    # Original geometric shuttle-wing chevron emblem above header copy (batched)
    wings_grp = crest.attachNewNode("crest_wings")
    S.unlit(wings_grp)
    for side in (-1.0, 1.0):
        for k, dz in enumerate((0.46, 0.56)):
            wing = M.box(0.56 - k * 0.10, 0.03, 0.055, _GOLD_BRIGHT, "crest_wing")
            wing.reparentTo(wings_grp)
            wing.setPos(side * (0.24 - k * 0.04), -0.018, dz)
            wing.setR(side * 22.0)
    wings_grp.flattenStrong()

    _add_text(
        crest,
        "极速羽球公开赛  ·  WORLD SERIES 1000",
        _GOLD_BRIGHT,
        font,
        pos=(0.0, -0.024, 0.05),
        max_w=crest_w - 0.45,
        max_h=0.38,
        text_grp=text_grp,
    )
    _add_text(
        crest,
        "LAVENDER COURT  ·  CENTER ARENA",
        (0.88, 0.80, 1.0, 1.0),
        font,
        pos=(0.0, -0.024, -0.46),
        max_w=crest_w - 0.80,
        max_h=0.22,
        text_grp=text_grp,
    )

    # Crest suspension hangers up to overhead truss (z = 12.30..15.30) & rear tie-backs
    for hx in (-2.0, 2.0):
        rod = M.cylinder(0.04, 3.00, 8, _STEEL, "crest_hanger")
        rod.reparentTo(steel_grp)
        rod.setPos(hx, 24.14, 12.30)
        tie = M.box(0.08, 1.15, 0.08, _STEEL_DARK, "crest_tie")
        tie.reparentTo(steel_grp)
        tie.setPos(hx, 24.82, 12.15)

    walls_grp.flattenStrong()
    steel_grp.flattenStrong()
    return root


# =============================================================================
# 5. Overhead Roof Trusses, Spotlight Rig, Halos, Banners & 4-Sided Jumbotron
# =============================================================================
def _add_truss_span(parent, p0, p1, z_bot, z_top, bay_len=4.2):
    """Add an open-web Warren/Pratt steel roof truss spanning p0->p1 in XY."""
    mid, length, h = _build_angled_panel_transform(p0, p1)
    tr = parent.attachNewNode("truss")
    tr.setPos(mid[0], mid[1], 0.0)
    tr.setH(h)

    # Top and bottom chords
    for zc in (z_bot, z_top):
        ch = M.box(length, 0.22, 0.16, _STEEL, "chord")
        ch.reparentTo(tr)
        ch.setZ(zc)

    # Vertical posts and diagonal web members
    n_bays = max(2, int(round(length / bay_len)))
    step = length / n_bays
    height = z_top - z_bot
    diag_len = math.hypot(step, height)
    diag_ang = math.degrees(math.atan2(height, step))

    for i in range(n_bays + 1):
        x = -length * 0.5 + i * step
        post = M.box(0.11, 0.14, height, _STEEL_DARK, "tpost")
        post.reparentTo(tr)
        post.setPos(x, 0.0, (z_bot + z_top) * 0.5)
        if i < n_bays:
            mx = x + step * 0.5
            diag = M.box(diag_len, 0.10, 0.10, _STEEL_DARK, "tdiag")
            diag.reparentTo(tr)
            diag.setPos(mx, 0.0, (z_bot + z_top) * 0.5)
            diag.setR(diag_ang if (i % 2 == 0) else -diag_ang)


def _build_overhead_and_jumbotron(parent, font, led_accents, text_grp=None):
    root = parent.attachNewNode("overhead_structure")

    # --- Dark Acoustic Arena Ceiling at z = 16.6 ---
    ceil = M.quad(56.0, 68.0, (0.024, 0.027, 0.044, 1.0), "ceiling")
    ceil.reparentTo(root)
    ceil.setPos(0.0, -2.5, 16.6)
    ceil.setP(180.0)
    S.unlit(ceil)

    # --- Steel Roof Trusses (z = 15.2..16.2, flattened) ---
    truss_grp = root.attachNewNode("roof_trusses")
    S.glossy(truss_grp, 55.0, 0.42)

    # Main East-West trusses
    for ty in (-24.0, -16.0, -8.0, 0.0, 8.0, 16.0, 22.0):
        _add_truss_span(truss_grp, (-23.8, ty), (23.8, ty), 15.2, 16.2, bay_len=4.6)

    # Longitudinal North-South tie trusses
    for tx in (-16.0, -7.0, 7.0, 16.0):
        _add_truss_span(truss_grp, (tx, -30.6), (tx, 24.8), 15.25, 16.15, bay_len=5.5)

    # --- Rectangular Overhead Lighting Catwalk Truss (x = +/-7.0, y = +/-9.6, z = 13.8) ---
    cw_z = 13.8
    cw_sides = [
        ((-7.0,  9.6), ( 7.0,  9.6)),  # North
        (( 7.0, -9.6), (-7.0, -9.6)),  # South
        (( 7.0,  9.6), ( 7.0, -9.6)),  # East
        ((-7.0, -9.6), (-7.0,  9.6)),  # West
    ]
    for p0, p1 in cw_sides:
        mid, length, h = _build_angled_panel_transform(p0, p1)
        cw = truss_grp.attachNewNode("catwalk_seg")
        cw.setPos(mid[0], mid[1], cw_z)
        cw.setH(h)
        # Lower walkway deck + side safety rails
        deck = M.box(length + 0.5, 0.62, 0.12, _STEEL_DARK, "cw_deck")
        deck.reparentTo(cw)
        for sy in (-0.28, 0.28):
            rail = M.box(length + 0.5, 0.055, 0.055, _STEEL, "cw_rail")
            rail.reparentTo(cw)
            rail.setPos(0.0, sy, 0.56)
        n_b = max(3, int(length / 2.2))
        for bi in range(n_b + 1):
            bx = -length * 0.5 + length * bi / n_b
            for sy in (-0.28, 0.28):
                up = M.box(0.05, 0.05, 0.56, _STEEL, "cw_post")
                up.reparentTo(cw)
                up.setPos(bx, sy, 0.28)

    # Catwalk vertical suspension rods up to main roof truss (z = 13.8..15.3)
    for sx in (-7.0, 0.0, 7.0):
        for sy in (-9.6, 0.0, 9.6):
            if sx == 0.0 and sy == 0.0:
                continue
            hanger = M.cylinder(0.042, 1.55, 8, _STEEL, "cw_hanger")
            hanger.reparentTo(truss_grp)
            hanger.setPos(sx, sy, 13.8)

    # --- ~28 Stadium LED Spotlight Fixtures + Emissive Lenses + Volumetric Halos ---
    spot_positions = []
    # East & West catwalk rails: 8 fixtures each (16)
    for sx in (-7.0, 7.0):
        for i in range(8):
            y = -8.4 + 16.8 * i / 7.0
            spot_positions.append((sx, y, cw_z - 0.16))
    # North & South catwalk rails: 6 fixtures each (12) => Total = 28
    for sy in (-9.6, 9.6):
        for i in range(6):
            x = -5.5 + 11.0 * i / 5.0
            spot_positions.append((x, sy, cw_z - 0.16))

    lens_grp = root.attachNewNode("spot_lenses")
    S.unlit(lens_grp)

    halo_tex = _make_halo_tex()
    halo_grp = root.attachNewNode("spot_halos")
    halo_grp.setTexture(halo_tex)
    halo_grp.setTransparency(TransparencyAttrib.MAlpha)
    halo_grp.setAttrib(ColorBlendAttrib.make(
        ColorBlendAttrib.MAdd,
        ColorBlendAttrib.OIncomingAlpha,
        ColorBlendAttrib.OOne,
    ))
    halo_grp.setDepthWrite(False)
    halo_grp.setTwoSided(True)
    halo_grp.setBin("transparent", 18)
    S.unlit(halo_grp)

    cone_grp = root.attachNewNode("spot_cones")
    cone_grp.setTransparency(TransparencyAttrib.MAlpha)
    cone_grp.setAttrib(ColorBlendAttrib.make(
        ColorBlendAttrib.MAdd,
        ColorBlendAttrib.OIncomingAlpha,
        ColorBlendAttrib.OOne,
    ))
    cone_grp.setDepthWrite(False)
    cone_grp.setTwoSided(True)
    cone_grp.setBin("transparent", 16)
    S.unlit(cone_grp)

    for idx, (sx, sy, sz) in enumerate(spot_positions):
        # Compute aim vector toward center court (0, 0, 0.5)
        aim_dir = Vec3(-sx * 0.45, -sy * 0.45, 0.5 - sz)
        aim_dir.normalize()
        # Orient fixture node so local -Z points along aim_dir
        fix = truss_grp.attachNewNode("spot_housing")
        fix.setPos(sx, sy, sz)
        fix.lookAt(sx + aim_dir.x, sy + aim_dir.y, sz + aim_dir.z)
        # lookAt aligns local +Y with aim_dir
        body = M.box(0.46, 0.28, 0.30, _OBSIDIAN, "lamp_body")
        body.reparentTo(fix)
        visor = M.box(0.50, 0.12, 0.34, _CHARCOAL, "lamp_visor")
        visor.reparentTo(fix)
        visor.setY(0.16)

        # Glowing emissive LED lens
        lens_np = lens_grp.attachNewNode("lens_tf")
        lens_np.setPos(sx, sy, sz)
        lens_np.lookAt(sx + aim_dir.x, sy + aim_dir.y, sz + aim_dir.z)
        lens = M.quad(0.42, 0.24, _LAMP_WHITE, "lens")
        lens.reparentTo(lens_np)
        lens.setP(-90.0)
        lens.setY(0.155)

        # Additive radial glow halo sprite facing along spotlight beam
        h_tf = halo_grp.attachNewNode("halo_tf")
        h_tf.setPos(sx + aim_dir.x * 0.24, sy + aim_dir.y * 0.24, sz + aim_dir.z * 0.24)
        h_tf.lookAt(sx + aim_dir.x * 2.0, sy + aim_dir.y * 2.0, sz + aim_dir.z * 2.0)
        q1 = M.quad(1.65, 1.65, (1.0, 0.96, 0.90, 0.52), "halo_q")
        q1.reparentTo(h_tf)
        q1.setP(-90.0)
        # Crossed secondary glow card so halo reads softly from steep side angles too
        q2 = M.quad(1.35, 1.35, (0.94, 0.88, 1.0, 0.26), "halo_q2")
        q2.reparentTo(h_tf)

        # Subtle volumetric showcase light beam cone on 8 key fixtures (stays high >= z=9.0)
        if idx in (0, 3, 7, 8, 11, 15, 18, 25):
            c_tf = cone_grp.attachNewNode("cone_tf")
            c_tf.setPos(sx + aim_dir.x * 0.20, sy + aim_dir.y * 0.20, sz + aim_dir.z * 0.20)
            c_tf.lookAt(sx + aim_dir.x * 3.0, sy + aim_dir.y * 3.0, sz + aim_dir.z * 3.0)
            shaft = M.loft(
                [(0.0, 0.22, 0.22), (1.8, 0.62, 0.62), (4.4, 1.25, 1.25)],
                segs=12,
                color=(0.94, 0.90, 1.0, 0.042),
                name="light_shaft",
                close=False,
            )
            shaft.reparentTo(c_tf)
            shaft.setP(-90.0)

    # --- Hanging Championship Banners (z = 11.9..14.5, safely outside court center) ---
    banner_texs = [
        _make_banner_tex("banner_purple", (0.28, 0.09, 0.54), (0.14, 0.05, 0.30), (0.96, 0.78, 0.30)),
        _make_banner_tex("banner_navy",   (0.08, 0.11, 0.32), (0.04, 0.05, 0.18), (0.94, 0.80, 0.36)),
        _make_banner_tex("banner_gold",   (0.58, 0.42, 0.14), (0.30, 0.18, 0.08), (1.00, 0.92, 0.62)),
    ]
    banners_grp = root.attachNewNode("championship_banners")
    banner_buckets = []
    for ti, btex in enumerate(banner_texs):
        bk = banners_grp.attachNewNode(f"banners_t{ti}")
        bk.setTexture(btex)
        bk.setTwoSided(True)
        S.glossy(bk, 12.0, 0.08)
        banner_buckets.append(bk)

    banner_placements = []
    for sx, h_deg in ((12.5, -90.0), (-12.5, 90.0)):
        for by in (-11.0, -5.5, 0.0, 5.5, 11.0):
            banner_placements.append((sx, by, h_deg))
    for bx in (-13.6, -11.2, 11.2, 13.6):
        banner_placements.append((bx, 15.5, 0.0))

    b_w, b_h = 1.45, 2.55
    b_zc = 13.20  # spans z = 11.925 .. 14.475 (cleanly >= 11.8!)
    for bi, (bx, by, bh) in enumerate(banner_placements):
        bk = banner_buckets[bi % len(banner_buckets)]
        bn = bk.attachNewNode(f"banner_{bi}")
        bn.setPos(bx, by, b_zc)
        bn.setH(bh)
        cloth = M.quad(b_w, b_h, (1, 1, 1, 1), "banner_cloth")
        cloth.reparentTo(bn)
        cloth.setP(90.0)

        for dz in (b_h * 0.5 + 0.03, -b_h * 0.5 - 0.03):
            bar = M.box(b_w + 0.14, 0.06, 0.06, _GOLD, "banner_bar")
            bar.reparentTo(truss_grp)
            bar.setPos(bx, by, b_zc + dz)
            bar.setH(bh)
        rad = math.radians(bh)
        for sx_off in (-0.52, 0.52):
            cx = bx + sx_off * math.cos(rad)
            cy = by + sx_off * math.sin(rad)
            wire = M.cylinder(0.012, 0.75, 6, _STEEL, "banner_wire")
            wire.reparentTo(truss_grp)
            wire.setPos(cx, cy, b_zc + b_h * 0.5 + 0.03)

    for bk in banner_buckets:
        bk.flattenStrong()

    # --- 4-Sided Suspended Center Jumbotron at (0, 0, 12.8), 4.4 x 4.4 x 1.8 ---
    jumbo = root.attachNewNode("center_jumbotron")
    jumbo.setPos(0.0, 0.0, 12.8)  # bottom at z = 11.9, top at z = 13.7

    jb_w, jb_h = 4.4, 1.8
    j_body_grp = jumbo.attachNewNode("jumbo_body")
    S.glossy(j_body_grp, 62.0, 0.45)

    j_core = M.box(jb_w - 0.12, jb_w - 0.12, jb_h - 0.04, _OBSIDIAN, "jumbo_core")
    j_core.reparentTo(j_body_grp)

    # Top & bottom sculpted metal shrouds
    j_top = M.box(jb_w + 0.12, jb_w + 0.12, 0.14, _CHARCOAL, "jumbo_top")
    j_top.reparentTo(j_body_grp)
    j_top.setZ(jb_h * 0.5 + 0.02)

    j_bot = M.box(jb_w + 0.08, jb_w + 0.08, 0.12, _CHARCOAL, "jumbo_bot")
    j_bot.reparentTo(j_body_grp)
    j_bot.setZ(-jb_h * 0.5 - 0.01)

    # Underside illuminated lavender-gold halo ring + geometric medallion & cross-bracing
    u_ring_outer = M.box(jb_w - 0.40, jb_w - 0.40, 0.04, (1, 1, 1, 1), "jumbo_under_led")
    u_ring_outer.reparentTo(jumbo)
    u_ring_outer.setZ(-jb_h * 0.5 - 0.065)
    u_ring_outer.setColorScale(*_LAVENDER)
    _register_led(led_accents, u_ring_outer, _LAVENDER, phase=0.5, speed=1.4, amp=0.14)

    u_inner = M.box(jb_w - 0.68, jb_w - 0.68, 0.048, _OBSIDIAN, "jumbo_under_hub")
    u_inner.reparentTo(j_body_grp)
    u_inner.setZ(-jb_h * 0.5 - 0.068)

    # Downward-facing (normal -Z) concentric lavender/gold geometric medallion panel
    u_med_z = -jb_h * 0.5 - 0.095
    u_med_tex = _make_under_medallion_tex()
    u_med = M.quad(jb_w - 0.80, jb_w - 0.80, (1, 1, 1, 1), "jumbo_under_medallion")
    u_med.reparentTo(jumbo)
    u_med.setZ(u_med_z)
    u_med.setP(180.0)  # M.quad (+Z normal) rotated 180 deg -> downward -Z normal
    u_med.setTexture(u_med_tex)
    S.unlit(u_med)

    # Recessed 3D structural cross-bracing ribs + central hub boss on underside
    brace_span = jb_w - 0.82
    diag_span = brace_span * math.sqrt(2.0) - 0.14
    for h_brace in (45.0, -45.0):
        dbrace = M.box(diag_span, 0.085, 0.024, _STEEL_DARK, "jumbo_under_dbrace")
        dbrace.reparentTo(j_body_grp)
        dbrace.setZ(u_med_z - 0.012)
        dbrace.setH(h_brace)
    for h_rib in (0.0, 90.0):
        orib = M.box(brace_span, 0.065, 0.022, _CHARCOAL, "jumbo_under_orib")
        orib.reparentTo(j_body_grp)
        orib.setZ(u_med_z - 0.011)
        orib.setH(h_rib)
    u_hub_boss = M.box(0.86, 0.86, 0.032, _CHARCOAL, "jumbo_under_boss")
    u_hub_boss.reparentTo(j_body_grp)
    u_hub_boss.setZ(u_med_z - 0.016)
    u_hub_boss.setH(45.0)
    j_body_grp.flattenStrong()

    # 4 outward-facing glowing LED screens + batched Jumbotron trims
    jumbo_tex = _make_screen_tex("jumbo_screen", variant=0)
    j_scr_grp = jumbo.attachNewNode("jumbo_screens")
    j_scr_grp.setTexture(jumbo_tex)
    S.unlit(j_scr_grp)
    j_gold_grp = jumbo.attachNewNode("jumbo_trim_gold")
    j_lav_grp = jumbo.attachNewNode("jumbo_trim_lav")

    # Central underside illuminated lavender/gold layered geometric medallion accents
    u_lav_dia = M.box(0.72, 0.72, 0.014, (1, 1, 1, 1), "jumbo_under_lav_dia")
    u_lav_dia.reparentTo(j_lav_grp)
    u_lav_dia.setZ(u_med_z - 0.039)
    u_lav_dia.setH(45.0)

    u_gold_dia = M.box(0.48, 0.48, 0.014, (1, 1, 1, 1), "jumbo_under_gold_dia")
    u_gold_dia.reparentTo(j_gold_grp)
    u_gold_dia.setZ(u_med_z - 0.053)

    face_w, face_h = jb_w - 0.36, jb_h - 0.28
    for fi, h_deg in enumerate((0.0, 90.0, 180.0, -90.0)):
        f_node = jumbo.attachNewNode(f"jumbo_face_{fi}")
        f_node.setH(h_deg)

        s_tf = j_scr_grp.attachNewNode("js_tf")
        s_tf.setH(h_deg)
        scr = M.quad(face_w, face_h, (1, 1, 1, 1), "j_scr")
        scr.reparentTo(s_tf)
        scr.setP(90.0)
        scr.setY(-jb_w * 0.5 + 0.04)

        for dz, grp in ((jb_h * 0.5 - 0.08, j_gold_grp), (-jb_h * 0.5 + 0.08, j_lav_grp)):
            t_tf = grp.attachNewNode("jt_tf")
            t_tf.setH(h_deg)
            tb = M.box(face_w + 0.14, 0.04, 0.055, (1, 1, 1, 1), "j_trim")
            tb.reparentTo(t_tf)
            tb.setPos(0.0, -jb_w * 0.5 + 0.02, dz)

        _add_text(
            f_node,
            "SMASH OPEN 1000",
            _GOLD_BRIGHT,
            font,
            pos=(0.0, -jb_w * 0.5 + 0.015, 0.24),
            max_w=face_w * 0.86,
            max_h=0.38,
            text_grp=text_grp,
        )
        _add_text(
            f_node,
            "中心球场 · SHOW COURT",
            (0.95, 0.92, 1.0, 1.0),
            font,
            pos=(0.0, -jb_w * 0.5 + 0.015, -0.30),
            max_w=face_w * 0.86,
            max_h=0.28,
            text_grp=text_grp,
        )
        if text_grp is not None:
            f_node.removeNode()

    # 4 glowing vertical lavender-gold corner trims on Jumbotron
    c_off = jb_w * 0.5 - 0.02
    for cx, cy in ((-c_off, -c_off), (c_off, -c_off), (c_off, c_off), (-c_off, c_off)):
        ctrim = M.box(0.14, 0.14, jb_h + 0.04, (1, 1, 1, 1), "j_corner")
        ctrim.reparentTo(j_gold_grp)
        ctrim.setPos(cx, cy, 0.0)

    j_scr_grp.flattenStrong()
    j_gold_grp.flattenStrong()
    j_lav_grp.flattenStrong()
    j_gold_grp.setColorScale(*_GOLD_BRIGHT)
    _register_led(led_accents, j_gold_grp, _GOLD_BRIGHT, phase=0.4, speed=1.55, amp=0.15)
    j_lav_grp.setColorScale(*_LAVENDER)
    _register_led(led_accents, j_lav_grp, _LAVENDER, phase=1.9, speed=1.55, amp=0.15)

    # 4 steel suspension cables + central rigging hub rising to roof truss (z = 13.7..15.3)
    hub = M.cylinder(0.32, 0.28, 12, _STEEL_DARK, "jumbo_hub")
    hub.reparentTo(truss_grp)
    hub.setPos(0.0, 0.0, 13.75)
    for cx in (-1.85, 1.85):
        for cy in (-1.85, 1.85):
            cable = M.cylinder(0.032, 1.65, 8, _STEEL, "jumbo_cable")
            cable.reparentTo(truss_grp)
            cable.setPos(cx, cy, 13.72)

    # Flatten heavy static overhead groups
    truss_grp.flattenStrong()
    lens_grp.flattenStrong()
    halo_grp.flattenStrong()
    cone_grp.flattenStrong()

    return root, jumbo


# =============================================================================
# Public API
# =============================================================================
def build_architecture(root, font=None):
    """Build the complete grand championship arena architecture under `root`.

    Args:
        root: Panda3D NodePath to attach architecture geometry under.
        font: Optional Panda3D TextFont (supports Simplified Chinese).

    Returns:
        state dict containing:
            - root: NodePath of the architecture container
            - led_accents: list of animated LED accent descriptors
            - jumbotron: NodePath of the 4-sided center jumbotron
            - time: float elapsed animation time
    """
    arch_root = root.attachNewNode("arena_architecture")
    led_accents = []

    text_grp = arch_root.attachNewNode("arena_baked_text")

    _build_perimeter_boards(arch_root, font, led_accents, text_grp=text_grp)
    _build_grandstands(arch_root, led_accents)
    _build_mid_fascia(arch_root, font, led_accents, text_grp=text_grp)
    _build_enclosure_and_screens(arch_root, font, led_accents, text_grp=text_grp)
    _, jumbotron = _build_overhead_and_jumbotron(arch_root, font, led_accents, text_grp=text_grp)

    text_grp.flattenStrong()
    text_grp.setShaderOff(1)
    text_grp.setLightOff(1)
    text_grp.setTransparency(TransparencyAttrib.MAlpha)

    return dict(
        root=arch_root,
        led_accents=led_accents,
        jumbotron=jumbotron,
        time=0.0,
    )


def update_architecture(state, dt):
    """Gently breathe/shimmer LED trim strips and jumbotron accents each frame."""
    if not state:
        return
    t = state.get("time", 0.0) + dt
    state["time"] = t
    for item in state.get("led_accents", ()):
        node = item["node"]
        if node.isEmpty():
            continue
        r, g, b, a = item["base_color"]
        pulse = 1.0 + item["amp"] * math.sin(t * item["speed"] + item["phase"])
        node.setColorScale(
            min(1.0, r * pulse),
            min(1.0, g * pulse),
            min(1.0, b * pulse),
            a,
        )
