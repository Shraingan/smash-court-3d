"""Lavender-Purple Grand Tournament Court Mat, Dark Theatre Show-Court Floor, and Championship Net System."""
import math
from panda3d.core import (
    PNMImage,
    LColorf,
    Texture,
    SamplerState,
    NodePath,
    Vec3,
    TextNode,
    TransparencyAttrib,
    GeomVertexFormat,
    GeomVertexData,
    GeomVertexWriter,
    Geom,
    GeomTriangles,
    GeomNode,
)
from . import meshes as M
from . import shaders as S
from .physics import HALF_L, HALF_W, HALF_W_D, SHORT_LINE, NET_H, NET_POST_H

COURT_MARGIN = 0.95
MAT_W = HALF_W_D * 2 + COURT_MARGIN * 2
MAT_L = HALF_L * 2 + COURT_MARGIN * 2
NET_COLS = 64
NET_ROWS = 6


# ---------------------------------------------------------------- texture helpers
def _tex_from(img, name, repeat=False, aniso=8):
    t = Texture(name)
    t.load(img)
    t.setMinfilter(SamplerState.FT_linear_mipmap_linear)
    t.setMagfilter(SamplerState.FT_linear)
    t.setAnisotropicDegree(aniso)
    if repeat:
        t.setWrapU(SamplerState.WM_repeat)
        t.setWrapV(SamplerState.WM_repeat)
    else:
        t.setWrapU(SamplerState.WM_clamp)
        t.setWrapV(SamplerState.WM_clamp)
    return t


def _noise_blend_layers(img, layers, half_res=True):
    """Blend one or more (scale, opacity, seed, tint) Perlin micro-grain passes into img.
    When half_res is True, noise is generated at min(512, W//2) x min(1024, H//2),
    combined in C++, and upscaled once via quickFilterFrom before adding to img."""
    w, h = img.getXSize(), img.getYSize()
    nw = max(1, min(512, w // 2)) if half_res else w
    nh = max(1, min(1024, h // 2)) if half_res else h
    acc = PNMImage(nw, nh, 3)
    acc.fill(0.0, 0.0, 0.0)
    keep = 1.0
    for scale, opacity, seed, tint in layers:
        n = PNMImage(nw, nh, 3)
        n.perlinNoiseFill(scale, scale, 256, seed)
        if tint is not None:
            n *= LColorf(tint[0] * opacity, tint[1] * opacity, tint[2] * opacity, 1.0)
        else:
            n *= opacity
        acc *= 1.0 - opacity
        acc += n
        keep *= 1.0 - opacity
    if nw != w or nh != h:
        n_full = PNMImage(w, h, 3)
        n_full.quickFilterFrom(acc)
    else:
        n_full = acc
    img *= LColorf(keep, keep, keep, 1.0)
    img += n_full


def _noise_blend(img, scale, opacity, seed, tint=None):
    """Blend subtle Perlin micro-grain into img. Optional tint=(r,g,b) scales noise so dark surfaces stay dark."""
    _noise_blend_layers(img, [(scale, opacity, seed, tint)], half_res=True)


def grad_texture(top, bottom, h=256):
    img = PNMImage(4, h, 3)
    for y in range(h):
        f = y / (h - 1)
        c = [top[i] * (1.0 - f) + bottom[i] * f for i in range(3)]
        for x in range(4):
            img.setXel(x, y, *c)
    return _tex_from(img, "grad")


# ---------------------------------------------------------------- court & floor textures
def court_texture():
    """1024x2048 Lavender-Purple World Series 1000 / grand championship show court texture."""
    W, H = 1024, 2048
    img = PNMImage(W, H, 3)

    # Outer run-off apron: rich royal plum-lavender
    img.fill(0.30, 0.21, 0.45)

    ppm_x = W / MAT_W
    ppm_y = H / MAT_L

    def px(x):
        return max(0, min(W, int(round((x + MAT_W / 2.0) * ppm_x))))

    def py(y):
        return max(0, min(H, int(round((MAT_L / 2.0 - y) * ppm_y))))

    def fill_rect(src_img, x0, y0, x1, y1):
        ax, bx = sorted((px(x0), px(x1)))
        ay, by = sorted((py(y0), py(y1)))
        if bx > ax and by > ay:
            img.copySubImage(src_img, ax, ay, 0, 0, bx - ax, by - ay)

    # Subtle darker lavender framing accent border along the outer edge of the mat
    border_dark = PNMImage(W, H, 3)
    border_dark.fill(0.22, 0.145, 0.35)
    bw = 0.13  # outer framing band width (m)
    hw, hl = MAT_W / 2.0, MAT_L / 2.0
    fill_rect(border_dark, -hw, -hl, hw, -hl + bw)
    fill_rect(border_dark, -hw, hl - bw, hw, hl)
    fill_rect(border_dark, -hw, -hl, -hw + bw, hl)
    fill_rect(border_dark, hw - bw, -hl, hw, hl)

    # Fine inset lavender pinstripe separating outer dark-plum trim from apron field
    pin = PNMImage(W, H, 3)
    pin.fill(0.40, 0.30, 0.58)
    pw = 0.022
    inset = bw + 0.025
    fill_rect(pin, -hw + inset, -hl + inset, hw - inset, -hl + inset + pw)
    fill_rect(pin, -hw + inset, hl - inset - pw, hw - inset, hl - inset)
    fill_rect(pin, -hw + inset, -hl + inset, -hw + inset + pw, hl - inset)
    fill_rect(pin, hw - inset - pw, -hl + inset, hw - inset, hl - inset)

    # Subtle woven PVC micro-grain across outer apron and framing border
    _noise_blend_layers(
        img,
        [
            (42.0, 0.055, 3, (0.56, 0.42, 0.80)),
            (145.0, 0.030, 17, (0.52, 0.38, 0.76)),
        ],
    )

    # Inner playing court (HALF_W_D*2 x HALF_L*2): vivid soft lavender-purple with
    # subtle radial spotlight warmth lift toward center court + fine PVC micro-grain
    ix0, ix1 = px(-HALF_W_D), px(HALF_W_D)
    iy0, iy1 = py(HALF_L), py(-HALF_L)
    iw, ih = max(1, ix1 - ix0), max(1, iy1 - iy0)

    # Build smooth radial spotlight warmth gradient at compact resolution, then bilinearly upscale
    gw, gh = 64, 128
    glow = PNMImage(gw, gh, 3)
    base_r, base_g, base_b = 0.48, 0.37, 0.68
    for gy in range(gh):
        ny = (gy + 0.5) / gh * 2.0 - 1.0  # -1..+1 along court length
        ny2 = ny * ny
        for gx in range(gw):
            nx = (gx + 0.5) / gw * 2.0 - 1.0  # -1..+1 across court width
            nx2 = nx * nx
            # Soft central spotlight warmth + gentle overhead twin-bank court glow
            w_center = math.exp(-1.55 * (nx2 * 0.85 + ny2 * 0.70))
            w_pools = 0.5 * (
                math.exp(-2.6 * (nx2 + (ny - 0.36) ** 2))
                + math.exp(-2.6 * (nx2 + (ny + 0.36) ** 2))
            )
            lift = 0.65 * w_center + 0.35 * w_pools
            # Warm lilac lift (+0.055 R, +0.048 G, +0.050 B max at center) keeps crisp white contrast
            glow.setXel(
                gx,
                gy,
                min(1.0, base_r + 0.058 * lift),
                min(1.0, base_g + 0.048 * lift),
                min(1.0, base_b + 0.052 * lift),
            )

    inner_half = PNMImage(max(1, min(512, iw // 2)), max(1, min(1024, ih // 2)), 3)
    inner_half.quickFilterFrom(glow)
    _noise_blend_layers(
        inner_half,
        [
            (34.0, 0.045, 7, (0.94, 0.74, 1.0)),
            (140.0, 0.028, 31, (0.90, 0.70, 1.0)),
        ],
        half_res=False,
    )
    inner = PNMImage(iw, ih, 3)
    inner.quickFilterFrom(inner_half)
    img.copySubImage(inner, ix0, iy0)

    # Crisp regulation white lines (lw = 0.045 m)
    white = PNMImage(W, H, 3)
    white.fill(0.97, 0.97, 0.99)
    lw = 0.045
    hlw = lw / 2.0

    # Doubles & singles sidelines
    for sx in (-1, 1):
        for xx in (HALF_W_D, HALF_W):
            fill_rect(white, sx * xx - hlw, -HALF_L - hlw, sx * xx + hlw, HALF_L + hlw)

    # Baselines, doubles long service lines, short service lines, and center service lines
    for sy in (-1, 1):
        for yy in (HALF_L, HALF_L - 0.76, SHORT_LINE):
            fill_rect(white, -HALF_W_D - hlw, sy * yy - hlw, HALF_W_D + hlw, sy * yy + hlw)
        y0, y1 = sorted((sy * SHORT_LINE, sy * HALF_L))
        fill_rect(white, -hlw, y0, hlw, y1)

    return _tex_from(img, "court", repeat=False, aniso=16)


def floor_texture():
    """512x512 dark obsidian-charcoal grand championship theatre floor with slate panel seams."""
    S_TEX = 512
    img = PNMImage(S_TEX, S_TEX, 3)
    img.fill(0.055, 0.060, 0.095)
    # Tinted dark noise preserves deep obsidian-charcoal luminance
    _noise_blend_layers(
        img,
        [
            (55.0, 0.14, 11, (0.11, 0.12, 0.18)),
            (140.0, 0.08, 29, (0.09, 0.10, 0.16)),
        ],
    )

    # Crisp dark slate panel seams (horizontal every 128 px + staggered cross joints every 256 px)
    seam_h = PNMImage(S_TEX, 3, 3)
    seam_h.fill(0.038, 0.042, 0.070)
    seam_v = PNMImage(3, 128, 3)
    seam_v.fill(0.038, 0.042, 0.070)
    for row_idx, y in enumerate(range(0, S_TEX, 128)):
        img.copySubImage(seam_h, 0, y)
        offset = 128 if (row_idx % 2 == 1) else 0
        for x in (offset, (offset + 256) % S_TEX):
            img.copySubImage(seam_v, x, y)

    return _tex_from(img, "floor", repeat=True, aniso=16)


# ---------------------------------------------------------------- geometry helpers
def _beveled_frame(w, l, rim_w, z_top, z_bot, color, name="mat_edge"):
    """Mitered 4-sided beveled outer edging sloping from z_top at the mat edge down to z_bot."""
    hx, hy = w / 2.0, l / 2.0
    ox, oy = hx + rim_w, hy + rim_w
    inner = [
        Vec3(-hx, -hy, z_top),
        Vec3(hx, -hy, z_top),
        Vec3(hx, hy, z_top),
        Vec3(-hx, hy, z_top),
    ]
    outer = [
        Vec3(-ox, -oy, z_bot),
        Vec3(ox, -oy, z_bot),
        Vec3(ox, oy, z_bot),
        Vec3(-ox, oy, z_bot),
    ]

    vdata = GeomVertexData(name, GeomVertexFormat.getV3n3c4t2(), Geom.UHStatic)
    vdata.setNumRows(16)
    vw = GeomVertexWriter(vdata, "vertex")
    nw = GeomVertexWriter(vdata, "normal")
    cw = GeomVertexWriter(vdata, "color")
    tw = GeomVertexWriter(vdata, "texcoord")
    tris = GeomTriangles(Geom.UHStatic)
    uv = [(0, 0), (1, 0), (1, 1), (0, 1)]

    for i in range(4):
        i2 = (i + 1) % 4
        a, b, c, d = inner[i], inner[i2], outer[i2], outer[i]
        n = (d - a).cross(b - a)
        if n.lengthSquared() > 1e-12:
            n.normalize()
        else:
            n = Vec3(0, 0, 1)
        base = i * 4
        for v, tc in zip((a, d, c, b), uv):
            vw.addData3(v)
            nw.addData3(n)
            cw.addData4(*color)
            tw.addData2(*tc)
        tris.addVertices(base, base + 1, base + 2)
        tris.addVertices(base, base + 2, base + 3)

    geom = Geom(vdata)
    geom.addPrimitive(tris)
    node = GeomNode(name)
    node.addGeom(geom)
    return NodePath(node)


def _perimeter_strip(parent, w, l, thickness, z, color, name="frame"):
    """Flat razor-thin rectangular perimeter frame in the XY plane."""
    grp = parent.attachNewNode(name)
    # Top and bottom bars span full width; left and right fill between them to prevent corner overlap
    inner_l = max(0.01, l - 2.0 * thickness)
    for sy in (-1, 1):
        bar = M.quad(w, thickness, color, name + "_h")
        bar.reparentTo(grp)
        bar.setPos(0, sy * (l / 2.0 - thickness / 2.0), z)
        S.unlit(bar)
    for sx in (-1, 1):
        bar = M.quad(thickness, inner_l, color, name + "_v")
        bar.reparentTo(grp)
        bar.setPos(sx * (w / 2.0 - thickness / 2.0), 0, z)
        S.unlit(bar)
    return grp


def _floor_decal(parent, text, pos, heading, max_width, target_scale, color, font=None, name="decal"):
    """Flush, low-contrast unlit floor typography baked as static geometry on the court apron."""
    tn = TextNode(name)
    tn.setText(text)
    tn.setAlign(TextNode.ACenter)
    tn.setTextColor(*color)
    if font is not None:
        tn.setFont(font)
    np_ = NodePath(tn.generate())
    np_.reparentTo(parent)
    w = max(0.1, tn.getWidth())
    sc = min(target_scale, max_width / w)
    np_.setScale(sc)
    # TextNode draws in XZ facing -Y; P=-90 lays it flat in XY facing +Z with +Z -> +Y.
    np_.setPos(pos)
    np_.setHpr(heading, -90, 0)
    # Center vertically around glyph baseline
    np_.setPos(np_, 0, 0, -0.32)
    np_.setTransparency(TransparencyAttrib.MAlpha)
    np_.setDepthWrite(False)
    np_.setDepthOffset(1)
    S.unlit(np_)
    np_.setShaderOff(1)
    np_.setLightOff(1)
    return np_


# ---------------------------------------------------------------- floor builder
def build_floor(root, font=None):
    """Build dark theatre floor, glowing runway pad, lavender-purple court mat, beveled edge, and apron decals."""
    floor_grp = root.attachNewNode("court_floor_system")

    # 1. Wide obsidian-charcoal arena floor (72x72)
    fl = M.quad(72.0, 72.0, (1, 1, 1, 1), "arena_floor", uv=(16, 16))
    fl.reparentTo(floor_grp)
    fl.setZ(-0.012)
    fl.setTexture(floor_texture())
    S.glossy(fl, 45.0, 0.22)

    # 2. Show-court surround runway pad (13.2 x 18.8) in deep matte midnight-violet
    pad_w, pad_l = 13.2, 18.8
    pad = M.quad(pad_w, pad_l, (0.09, 0.075, 0.145, 1.0), "runway_pad")
    pad.reparentTo(floor_grp)
    pad.setZ(-0.006)
    S.glossy(pad, 16.0, 0.07)

    # 3. Lavender-purple championship court mat
    mat = M.quad(MAT_W, MAT_L, (1, 1, 1, 1), "court_mat")
    mat.reparentTo(floor_grp)
    mat.setZ(0.0)
    mat.setTexture(court_texture())
    S.glossy(mat, 28.0, 0.10)

    # 4. Flattened floor-trim group: unlit runway perimeter strips + lit beveled mat edge
    trim_grp = floor_grp.attachNewNode("floor_trim")
    outer_frame = _perimeter_strip(
        trim_grp, pad_w, pad_l, 0.065, -0.002, (0.86, 0.72, 0.44, 1.0), "runway_gold_frame"
    )
    outer_frame.setDepthOffset(1)
    inner_frame = _perimeter_strip(
        trim_grp, pad_w - 0.24, pad_l - 0.24, 0.036, -0.0025, (0.62, 0.46, 0.90, 1.0), "runway_lav_frame"
    )
    inner_frame.setDepthOffset(1)
    edge = _beveled_frame(MAT_W, MAT_L, 0.055, 0.0, -0.006, (0.22, 0.15, 0.34, 1.0), "mat_bevel_edge")
    edge.reparentTo(trim_grp)
    S.glossy(edge, 22.0, 0.12)
    trim_grp.flattenStrong()

    # 5. Crisp, low-contrast flush floor decals on the outer lavender aprons (no real trademarks)
    decal_grp = floor_grp.attachNewNode("floor_decals")
    rules_grp = floor_grp.attachNewNode("apron_rules")
    decal_col = (0.78, 0.72, 0.92, 0.72)
    accent_bar_col = (0.78, 0.72, 0.92, 0.42)
    end_y = HALF_L + 0.48
    # Use ASCII hyphen/bullet fallback if no custom font is supplied (default Panda3D font is ASCII-safe)
    end_label = "SMASH OPEN · 1000" if font is not None else "SMASH OPEN - 1000"
    for sy in (-1, 1):
        y = sy * end_y
        _floor_decal(
            decal_grp,
            end_label,
            Vec3(0.0, y, 0.002),
            0.0,
            max_width=4.2,
            target_scale=0.34,
            color=decal_col,
            font=font,
            name="apron_decal_end",
        )
        # Subtle flanking hairline rules beside the end-apron wordmark
        for sx in (-1, 1):
            bar = M.quad(0.65, 0.018, accent_bar_col, "apron_rule")
            bar.reparentTo(rules_grp)
            bar.setPos(sx * 2.45, y, 0.002)
            bar.setTransparency(TransparencyAttrib.MAlpha)
            bar.setDepthWrite(False)
            bar.setDepthOffset(1)
            S.unlit(bar)

    # Subtle side-apron tournament court markers well clear of net post bases
    side_col = (0.76, 0.70, 0.90, 0.46)
    side_x = HALF_W_D + 0.49
    for sx in (-1, 1):
        for sy in (-1, 1):
            _floor_decal(
                decal_grp,
                "COURT 01",
                Vec3(sx * side_x, sy * 4.4, 0.002),
                -90.0 * sx,
                max_width=2.0,
                target_scale=0.22,
                color=side_col,
                font=font,
                name="apron_decal_side",
            )

    decal_grp.flattenStrong()
    rules_grp.flattenStrong()

    return floor_grp


# ---------------------------------------------------------------- net texture & mesh
def net_texture():
    """Fine knotted mesh: ~1.9 cm squares, dark cord with subtle silver-lavender knots."""
    W, H = 512, 128
    img = PNMImage(W, H, 4)
    img.fill(0, 0, 0)
    img.alphaFill(0)
    cell = 16
    line = PNMImage(W, 3, 4)
    line.fill(0.035, 0.035, 0.048)
    line.alphaFill(0.95)
    col = PNMImage(3, H, 4)
    col.fill(0.035, 0.035, 0.048)
    col.alphaFill(0.95)
    knot = PNMImage(5, 5, 4)
    knot.fill(0.24, 0.23, 0.28)
    knot.alphaFill(1.0)
    for y in range(0, H, cell):
        img.copySubImage(line, 0, y)
    for x in range(0, W, cell):
        img.copySubImage(col, x, 0)
    for y in range(0, H, cell):
        for x in range(0, W, cell):
            img.copySubImage(knot, max(0, x - 1), max(0, y - 1))
    return _tex_from(img, "net", repeat=True, aniso=16)


def _net_top(x):
    return NET_H + (NET_POST_H - NET_H) * (x / HALF_W_D) ** 2


def _net_mesh():
    """Grid mesh so the net can ripple when the shuttle hits it."""
    vdata = GeomVertexData("net", GeomVertexFormat.getV3n3c4t2(), Geom.UHDynamic)
    vw = GeomVertexWriter(vdata, "vertex")
    nw = GeomVertexWriter(vdata, "normal")
    cw = GeomVertexWriter(vdata, "color")
    tw = GeomVertexWriter(vdata, "texcoord")
    for i in range(NET_COLS + 1):
        x = -HALF_W_D + 2.0 * HALF_W_D * i / NET_COLS
        top = _net_top(x) - 0.07
        for j in range(NET_ROWS + 1):
            z = top - 0.69 * (1.0 - j / NET_ROWS)
            vw.addData3(x, 0, z)
            nw.addData3(0, -1, 0)
            cw.addData4(1, 1, 1, 1)
            tw.addData2((x + HALF_W_D) / 0.62, (z - top + 0.69) / 0.155)
    tris = GeomTriangles(Geom.UHStatic)
    R = NET_ROWS + 1
    for i in range(NET_COLS):
        for j in range(NET_ROWS):
            a, b = i * R + j, i * R + j + 1
            c, d = (i + 1) * R + j, (i + 1) * R + j + 1
            tris.addVertices(a, c, d)
            tris.addVertices(a, d, b)
    g = Geom(vdata)
    g.addPrimitive(tris)
    n = GeomNode("netmesh")
    n.addGeom(g)
    return NodePath(n), vdata


def _write_net(vdata, disp):
    vw = GeomVertexWriter(vdata, "vertex")
    R = NET_ROWS + 1
    for i in range(NET_COLS + 1):
        x = -HALF_W_D + 2.0 * HALF_W_D * i / NET_COLS
        top = _net_top(x) - 0.07
        for j in range(R):
            z = top - 0.69 * (1.0 - j / NET_ROWS)
            dy = disp(x, j / NET_ROWS)
            vw.setData3(x, dy, z)


# ---------------------------------------------------------------- championship net posts & system
def _build_championship_post(parent, sx):
    """Sleek brushed-titanium/dark-slate tournament post with lavender & gold collars,
    top pulley, tension ratchet winch, and low-profile obsidian/gold weighted base sled.
    Strictly placed outside the doubles line (|x| > HALF_W_D)."""
    px = sx * (HALF_W_D + 0.04)
    post_grp = parent.attachNewNode("net_post_%s" % ("R" if sx > 0 else "L"))

    # Two clean quantized material presets so flattenStrong() collapses each post into 2 Geoms
    matte_grp = post_grp.attachNewNode("post_matte_base")
    S.glossy(matte_grp, 42.0, 0.30)
    metal_grp = post_grp.attachNewNode("post_metallic")
    S.glossy(metal_grp, 95.0, 0.78)

    # Palette
    TITANIUM = (0.24, 0.25, 0.30, 1.0)
    SLATE_DARK = (0.11, 0.115, 0.15, 1.0)
    OBSIDIAN = (0.075, 0.078, 0.105, 1.0)
    LAVENDER = (0.48, 0.36, 0.74, 1.0)
    GOLD = (0.86, 0.70, 0.34, 1.0)
    STEEL = (0.76, 0.78, 0.82, 1.0)
    RUBBER = (0.04, 0.04, 0.05, 1.0)

    # Lower socket sleeve (stays outside HALF_W_D: 0.04 - 0.039 = +0.001 m clearance)
    socket = M.cylinder(0.039, 0.24, 18, SLATE_DARK, "post_socket")
    socket.reparentTo(metal_grp)
    socket.setPos(px, 0, 0.0)

    # Main brushed-titanium upright shaft
    shaft = M.cylinder(0.033, NET_POST_H + 0.02, 18, TITANIUM, "post_shaft")
    shaft.reparentTo(metal_grp)
    shaft.setPos(px, 0, 0.0)

    # Lavender & champagne-gold collar bands (3 tiers along the shaft)
    for zc in (0.34, 0.82, 1.28):
        lav_band = M.cylinder(0.0355, 0.095, 18, LAVENDER, "post_lav_collar")
        lav_band.reparentTo(matte_grp)
        lav_band.setPos(px, 0, zc)
        for dz in (-0.011, 0.095):
            g_ring = M.cylinder(0.0365, 0.011, 18, GOLD, "post_gold_trim")
            g_ring.reparentTo(metal_grp)
            g_ring.setPos(px, 0, zc + dz)

    # Top machined crown cap & gold finial ring
    crown_ring = M.cylinder(0.037, 0.018, 18, GOLD, "post_crown_ring")
    crown_ring.reparentTo(metal_grp)
    crown_ring.setPos(px, 0, NET_POST_H + 0.005)

    cap = M.ellipsoid(0.036, 0.036, 0.022, 16, 8, SLATE_DARK, "post_cap", zmin=0.0)
    cap.reparentTo(metal_grp)
    cap.setPos(px, 0, NET_POST_H + 0.022)

    # Top pulley assembly (grooved wheel on top of post guiding the net cable)
    pulley_z = NET_POST_H - 0.015
    pulley_housing = M.box(0.075, 0.028, 0.044, SLATE_DARK, "pulley_housing")
    pulley_housing.reparentTo(metal_grp)
    pulley_housing.setPos(px + sx * 0.012, 0, pulley_z)

    pulley = M.cylinder(0.022, 0.014, 16, STEEL, "pulley_wheel")
    pulley.reparentTo(metal_grp)
    pulley.setP(90)
    pulley.setPos(px + sx * 0.024, 0.007, pulley_z + 0.006)

    # Tension ratchet winch assembly on outer side of post (z ~ 1.05 m)
    winch_z = 1.05
    winch_x = px + sx * 0.048
    winch_box = M.box(0.056, 0.068, 0.095, SLATE_DARK, "winch_body")
    winch_box.reparentTo(metal_grp)
    winch_box.setPos(winch_x, 0, winch_z)

    # Brushed-gold ratchet wheel on the side of the winch
    ratchet = M.cylinder(0.036, 0.016, 18, GOLD, "ratchet_wheel")
    ratchet.reparentTo(metal_grp)
    ratchet.setP(90)
    ratchet.setPos(winch_x + sx * 0.008, 0.048, winch_z + 0.01)

    ratchet_hub = M.cylinder(0.014, 0.024, 12, SLATE_DARK, "ratchet_hub")
    ratchet_hub.reparentTo(metal_grp)
    ratchet_hub.setP(90)
    ratchet_hub.setPos(winch_x + sx * 0.008, 0.054, winch_z + 0.01)

    # Compact folded tension crank handle
    crank = M.box(0.014, 0.014, 0.085, STEEL, "winch_crank")
    crank.reparentTo(metal_grp)
    crank.setPos(winch_x + sx * 0.008, 0.056, winch_z - 0.032)

    knob = M.cylinder(0.009, 0.030, 10, LAVENDER, "winch_knob")
    knob.reparentTo(matte_grp)
    knob.setP(90)
    knob.setPos(winch_x + sx * 0.008, 0.082, winch_z - 0.068)

    # External steel tension cable running from top pulley down into the winch drum
    ext_cable = M.tube_path(
        [
            Vec3(px - sx * 0.02, 0, pulley_z + 0.014),
            Vec3(px + sx * 0.026, 0, pulley_z + 0.020),
            Vec3(px + sx * 0.044, 0, pulley_z - 0.025),
            Vec3(winch_x + sx * 0.005, 0, winch_z + 0.035),
        ],
        0.0045,
        6,
        STEEL,
        "post_ext_cable",
    )
    ext_cable.reparentTo(metal_grp)

    # Low-profile weighted dark-obsidian & gold tournament base sled (purely outside doubles line)
    # Inner edge at HALF_W_D + 0.02, outer edge at HALF_W_D + 0.62
    base_cx = sx * (HALF_W_D + 0.32)
    sled_main = M.box(0.60, 0.76, 0.050, OBSIDIAN, "post_base_sled")
    sled_main.reparentTo(matte_grp)
    sled_main.setPos(base_cx, 0, 0.025)

    # Stepped upper ballast plate
    sled_top = M.box(0.48, 0.62, 0.032, SLATE_DARK, "post_base_ballast")
    sled_top.reparentTo(matte_grp)
    sled_top.setPos(base_cx + sx * 0.02, 0, 0.062)

    # Gold perimeter trim rails & lavender tournament accent stripe on base sled
    for sy in (-1, 1):
        rail = M.box(0.58, 0.018, 0.012, GOLD, "base_gold_rail")
        rail.reparentTo(metal_grp)
        rail.setPos(base_cx, sy * 0.365, 0.052)

    outer_bar = M.box(0.022, 0.74, 0.014, GOLD, "base_gold_end")
    outer_bar.reparentTo(metal_grp)
    outer_bar.setPos(sx * (HALF_W_D + 0.605), 0, 0.052)

    lav_inlay = M.box(0.065, 0.46, 0.008, LAVENDER, "base_lav_inlay")
    lav_inlay.reparentTo(matte_grp)
    lav_inlay.setPos(base_cx + sx * 0.05, 0, 0.080)

    # Diagonal structural gusset brace linking post socket outward onto the weighted base sled
    brace = M.tube_path(
        [
            Vec3(px + sx * 0.025, 0, 0.21),
            Vec3(px + sx * 0.18, 0, 0.072),
        ],
        0.016,
        8,
        TITANIUM,
        "post_brace",
    )
    brace.reparentTo(metal_grp)

    # Twin tucked matte-rubber transport wheels at the outer rear corners of the base sled
    for sy in (-1, 1):
        wheel = M.cylinder(0.032, 0.026, 14, RUBBER, "base_wheel")
        wheel.reparentTo(matte_grp)
        wheel.setP(90)
        wheel.setPos(sx * (HALF_W_D + 0.615), sy * 0.26 + 0.013, 0.034)

    post_grp.flattenStrong()
    return post_grp


def build_net(arena):
    """Build the championship net mesh, ripple/flash state, top/side tapes, cables, and titanium posts."""
    root = arena.root

    # Dynamic knotted mesh
    net, arena.net_vdata = _net_mesh()
    net.reparentTo(root)
    net.setTexture(net_texture())
    net.setTransparency(TransparencyAttrib.MAlpha)
    net.setTwoSided(True)
    net.setDepthWrite(False)
    net.setBin("transparent", 10)
    S.glossy(net, 8.0, 0.0)
    arena.net_np = net
    arena.ripples = []  # [x0, strength, t]

    # Faint dark veil so a shuttle behind/below the net reads as behind the mesh
    veil = _net_mesh()[0]
    veil.reparentTo(root)
    veil.setColor(0.025, 0.022, 0.045, 0.22)
    veil.setTransparency(TransparencyAttrib.MAlpha)
    veil.setTwoSided(True)
    veil.setDepthWrite(False)
    veil.setBin("transparent", 9)
    S.unlit(veil)
    arena.veil = veil
    arena.veil_vdata = veil.node().modifyGeom(0).modifyVertexData()

    # Static net hardware (top/side tapes, cable, bottom cord, side tie straps) flattened together
    net_static = root.attachNewNode("net_static")

    # Top tape: bright double-folded pure white band (7.5 cm) + internal steel cable
    pts = []
    for i in range(61):
        x = -HALF_W_D + 2.0 * HALF_W_D * i / 60
        pts.append(Vec3(x, 0, _net_top(x) - 0.035))
    for dy in (-0.006, 0.006):
        band = M.tube_path([Vec3(p.x, dy, p.z) for p in pts], 0.038, 10, (0.99, 0.99, 1.0, 1.0), "tape")
        band.reparentTo(net_static)
        band.setSy(0.18)
        S.unlit(band)

    cable = M.tube_path(
        [Vec3(-(HALF_W_D + 0.035), 0, NET_POST_H - 0.005)]
        + [Vec3(p.x, 0, p.z + 0.03) for p in pts]
        + [Vec3(HALF_W_D + 0.035, 0, NET_POST_H - 0.005)],
        0.0055,
        6,
        (0.76, 0.78, 0.82, 1.0),
        "cable",
    )
    cable.reparentTo(net_static)
    S.glossy(cable, 90.0, 0.7)

    # Glow strip used for "over the net" / "net hit" flashes
    arena.flash = M.tube_path(
        [Vec3(-0.7 + 1.4 * i / 10, 0, 0) for i in range(11)], 0.05, 8, (1, 1, 1, 1), "flash"
    )
    arena.flash.reparentTo(root)
    S.unlit(arena.flash)
    arena.flash.setTransparency(TransparencyAttrib.MAlpha)
    arena.flash.setDepthWrite(False)
    arena.flash.setBin("fixed", 25)
    arena.flash.hide()
    arena.flash_t = 0.0
    arena.flash_x = 0.0
    arena.flash_col = (1, 1, 1, 1)

    # Bottom tension cord
    bottom = M.tube_path([Vec3(p.x, 0, p.z - 0.73) for p in pts], 0.0075, 6, (0.84, 0.84, 0.88, 1.0), "cord")
    bottom.reparentTo(net_static)

    # Crisp white side tapes + subtle net-to-post tension tie straps
    for sx in (-1, 1):
        x = sx * (HALF_W_D - 0.02)
        st = M.box(0.04, 0.012, 0.76, (0.99, 0.99, 1.0, 1.0), "sidetape")
        st.reparentTo(net_static)
        st.setPos(x, 0, _net_top(x) - 0.38)
        S.unlit(st)
        # Tie straps attaching side tape to post shaft
        for z_tie in (NET_POST_H - 0.09, NET_POST_H - 0.42, NET_POST_H - 0.73):
            tie = M.box(0.05, 0.010, 0.014, (0.16, 0.16, 0.20, 1.0), "net_tie")
            tie.reparentTo(net_static)
            tie.setPos(sx * (HALF_W_D + 0.01), 0, z_tie)

    net_static.flattenStrong()

    # Championship brushed-titanium net posts & low-profile weighted sled bases
    for sx in (-1, 1):
        _build_championship_post(root, sx)

    # Subtle floor line directly beneath the net (helps judge court halves)
    nl = M.quad(HALF_W_D * 2.0, 0.028, (0.96, 0.94, 1.0, 0.30), "netline")
    nl.reparentTo(root)
    nl.setZ(0.003)
    nl.setTransparency(TransparencyAttrib.MAlpha)
    nl.setDepthWrite(False)
    nl.setDepthOffset(1)
    S.unlit(nl)

    return net


def update_net(arena, dt):
    """Advance net impact ripples and top-tape flash animation."""
    if arena.ripples:
        for r in arena.ripples:
            r[2] += dt
        arena.ripples = [r for r in arena.ripples if r[2] < 1.2]

        def disp(x, h):
            s = 0.0
            for x0, st, t in arena.ripples:
                s += (
                    st
                    * 0.09
                    * math.exp(-((x - x0) / 0.55) ** 2)
                    * math.exp(-t * 4.0)
                    * math.sin(t * 26.0)
                    * (0.35 + 0.65 * h)
                )
            return s

        _write_net(arena.net_vdata, disp)
        _write_net(arena.veil_vdata, disp)
        if not arena.ripples:
            _write_net(arena.net_vdata, lambda x, h: 0.0)
            _write_net(arena.veil_vdata, lambda x, h: 0.0)

    if arena.flash_t > 0:
        arena.flash_t -= dt
        f = max(0.0, arena.flash_t / 0.35)
        r, g, b, _ = arena.flash_col
        arena.flash.setColorScale(r, g, b, f)
        if arena.flash_t <= 0:
            arena.flash.hide()


__all__ = [
    "COURT_MARGIN",
    "MAT_W",
    "MAT_L",
    "NET_COLS",
    "NET_ROWS",
    "_tex_from",
    "grad_texture",
    "court_texture",
    "floor_texture",
    "build_floor",
    "net_texture",
    "_net_top",
    "_net_mesh",
    "build_net",
    "update_net",
]
