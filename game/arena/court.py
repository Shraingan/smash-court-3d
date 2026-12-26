"""Violet championship mat, arena carpet, painted event marks and the tournament net."""
import math
import random

from panda3d.core import (Geom, GeomNode, GeomTriangles, GeomVertexData, GeomVertexFormat, GeomVertexWriter, LColorf, NodePath,
                          PNMImage, TextNode, TransparencyAttrib, Vec3)

from .. import boot
from ..models import primitives as M
from ..sim.physics import HALF_L, HALF_W, HALF_W_D, NET_H, NET_POST_H, SHORT_LINE
from ..view import shaders as S
from .common import Batch, tex_from

COURT_MARGIN = 0.95
MAT_W = HALF_W_D * 2 + COURT_MARGIN * 2
MAT_L = HALF_L * 2 + COURT_MARGIN * 2
NET_COLS = 64
NET_ROWS = 6

# albedos: the hall lights add up to about 1.8 on the floor
COURT_COL = (0.245, 0.182, 0.400)
APRON_COL = (0.098, 0.092, 0.232)
CARPET_COL = (0.047, 0.050, 0.108)
LINE_COL = (0.70, 0.70, 0.72)
SEAM_X = 2.0            # the mat is laid in 2 m rolls: joints under the centre line and at x = +-2
CARPET_W, CARPET_L = 13.5, 19.1


# ---------------------------------------------------------------- textures
def grad_texture(top, bottom, h=256):
    img = PNMImage(4, h, 3)
    for y in range(h):
        f = y / (h - 1)
        c = [top[i] * (1.0 - f) + bottom[i] * f for i in range(3)]
        for x in range(4):
            img.setXel(x, y, *c)
    return tex_from(img, "grad")


def _grain(img, layers):
    """Multiply fine Perlin grain into img: (feature size in px, strength, seed)."""
    w, h = img.getXSize(), img.getYSize()
    for size, k, seed in layers:
        n = PNMImage(512, 512, 3)
        n.perlinNoiseFill(size / 512, size / 512, 256, seed)
        n *= k
        n += LColorf(1.0 - k * 0.5, 1.0 - k * 0.5, 1.0 - k * 0.5, 0)
        for y in range(0, h, 512):
            for x in range(0, w, 512):
                img.multSubImage(n, x, y, 0, 0, 512, 512, 1.0)


def _scuff_stamps(rng, count=8, size=72):
    """Short soft shoe marks at random angles (white; alpha carries the shape)."""
    out = []
    for _ in range(count):
        im = PNMImage(size, size, 4)
        im.fill(0.62, 0.58, 0.74)
        im.alphaFill(0)
        a, bend = rng.uniform(0, math.pi), rng.uniform(-0.25, 0.25)
        ln, wd = rng.uniform(0.5, 0.9), rng.uniform(0.03, 0.09)
        for y in range(size):
            for x in range(size):
                u, v = x * 2 / size - 1, y * 2 / size - 1
                s = u * math.cos(a) + v * math.sin(a)
                t = -u * math.sin(a) + v * math.cos(a) - bend * s * s
                e = max(0.0, 1 - (s / ln) ** 2) * math.exp(-(t / wd) ** 2)
                if e > 0.01:
                    im.setAlpha(x, y, e)
        out.append(im)
    return out


def court_texture():
    """One quarter of the mat (x and y >= 0, 256 px/m), mirrored onto the other three by build_floor.

    Lines are drawn with exact sub-pixel coverage, so their edges stay clean and their size is not rounded."""
    W, H = 1024, 2048
    kx, ky = W / (MAT_W / 2), H / (MAT_L / 2)
    img = PNMImage(W, H, 3)
    img.fill(*APRON_COL)

    def rect(x0, y0, x1, y1, col, alpha=1.0):
        """Metres, measured from the court centre; partly covered border pixels are blended."""
        def spans(a, b, k, n):
            a, b = max(0.0, a * k), min(float(n), b * k)
            i0, i1 = math.ceil(a - 1e-6), math.floor(b + 1e-6)
            if i1 < i0:
                return [(i1, 1, b - a)]
            return [s for s in ((i0 - 1, 1, i0 - a), (i0, i1 - i0, 1.0), (i1, 1, b - i1)) if s[1] > 0 and s[2] > 1e-3]
        for px, sx, cx in spans(x0, x1, kx, W):
            for py, sy, cy in spans(y0, y1, ky, H):
                ink = PNMImage(sx, sy, 3)
                ink.fill(*col)
                img.blendSubImage(ink, px, py, 0, 0, sx, sy, alpha * cx * cy)

    lw = 0.045 / 2
    rect(0, 0, HALF_W_D + lw, HALF_L + lw, COURT_COL)
    # painted pinstripe that frames the apron
    e = 0.10
    rect(MAT_W / 2 - e - 0.03, 0, MAT_W / 2 - e, MAT_L / 2 - e, (0.30, 0.24, 0.52))
    rect(0, MAT_L / 2 - e - 0.03, MAT_W / 2 - e, MAT_L / 2 - e, (0.30, 0.24, 0.52))
    _grain(img, ((3.0, 0.30, 7), (9.0, 0.14, 19)))

    # wear: shoe marks gather around the T and thin out towards the back
    rng = random.Random(5)
    stamps = _scuff_stamps(rng)
    for i in range(150):
        if i < 95:
            x, y = abs(rng.gauss(0.35, 0.75)), rng.gauss(SHORT_LINE + 0.35, 0.65)
        else:
            x, y = rng.uniform(0, 2.4), rng.uniform(0.8, 6.4)
        s = rng.choice(stamps)
        img.blendSubImage(s, int(x * kx) - 36, int(max(0.2, y) * ky) - 36, 0, 0, 72, 72, rng.uniform(0.02, 0.075))

    # joint between two rolls: hairline shadow with a lit lip
    rect(SEAM_X - 0.004, 0, SEAM_X + 0.004, MAT_L / 2, (0.02, 0.015, 0.05), 0.42)
    rect(SEAM_X + 0.004, 0, SEAM_X + 0.010, MAT_L / 2, (0.6, 0.55, 0.8), 0.10)

    for xx in (0.0, HALF_W, HALF_W_D):
        rect(max(0.0, xx - lw), SHORT_LINE if xx == 0.0 else 0.0, xx + lw, HALF_L + lw, LINE_COL)
    for yy in (SHORT_LINE, HALF_L - 0.76, HALF_L):
        rect(0, yy - lw, HALF_W_D + lw, yy + lw, LINE_COL)
    return tex_from(img, "court", aniso=16)


def floor_texture():
    """Neutral needle-felt weave with faint tile joints; the vertex colours carry the hue."""
    img = PNMImage(512, 512, 3)
    img.fill(0.92, 0.92, 0.92)
    _grain(img, ((2.2, 0.34, 11), (60.0, 0.14, 29)))
    joint = PNMImage(512, 2, 3)
    joint.fill(0.66, 0.66, 0.70)
    for a in (0, 256):
        img.blendSubImage(joint, 0, a, 0, 0, 512, 2, 0.6)
    joint = PNMImage(2, 512, 3)
    joint.fill(0.66, 0.66, 0.70)
    for a in (0, 256):
        img.blendSubImage(joint, a, 0, 0, 0, 2, 512, 0.6)
    return tex_from(img, "floor", repeat=True, aniso=16)


# ---------------------------------------------------------------- floor
def _pool(x, y):
    """Brightness of the floor: two overlapping pools under the light rows, falling off to the boards."""
    a = math.exp(-(x / 4.6) ** 2 - ((abs(y) - 3.4) / 4.4) ** 2)
    return 0.70 + 0.52 * a


def _lit_grid(w, l, nx, ny, color, uv):
    """Flat grid whose vertex colours carry the light pools. color(x, y) and uv(x, y) are per vertex."""
    b = Batch()
    xs = [-w / 2 + w * i / nx for i in range(nx + 1)]
    ys = [-l / 2 + l * j / ny for j in range(ny + 1)]
    for i in range(nx):
        for j in range(ny):
            q = [(xs[i], ys[j]), (xs[i + 1], ys[j]), (xs[i + 1], ys[j + 1]), (xs[i], ys[j + 1])]
            b.poly([(x, y, 0) for x, y in q], [color(x, y) for x, y in q], [uv(x, y) for x, y in q], (0, 0, 1))
    return b


def _floor_text(parent, text, x, y, h, size, max_w, color, font):
    """Painted wordmark lying on the floor, centred on (x, y); its top points along heading h."""
    tn = TextNode("floor_mark")
    tn.setText(text)
    tn.setTextColor(*color)
    if font is not None:
        tn.setFont(font)
    np = parent.attachNewNode(tn.generate())
    lo, hi = np.getTightBounds()
    np.setScale(min(size, max_w / max(0.1, hi.x - lo.x)))
    c = (lo + hi) * 0.5
    np.setPosHpr(x, y, 0.004, h, -90, 0)
    np.setPos(np, -c.x, 0, -c.z)


def build_floor(root, font=None):
    """Hall floor, arena carpet, the PVC mat and the painted event marks."""
    grp = boot.cached("floor", font and font.getName(), lambda: _model_floor(font))
    grp.reparentTo(root)
    return grp


def _model_floor(font):
    grp = NodePath("court_floor_system")
    felt = floor_texture()

    floor = M.quad(72.0, 72.0, (0.040, 0.043, 0.072, 1), "arena_floor", uv=(24, 24))
    floor.reparentTo(grp)
    floor.setZ(-0.016)
    floor.setTexture(felt)
    S.glossy(floor, 45.0, 0.10)

    def carpet_col(x, y):
        edge = min(CARPET_W / 2 - abs(x), CARPET_L / 2 - abs(y))
        k = _pool(x, y) * (0.80 + 0.35 * min(1.0, edge / 2.0))
        return CARPET_COL[0] * k, CARPET_COL[1] * k, CARPET_COL[2] * k
    carpet = _lit_grid(CARPET_W, CARPET_L, 14, 20, carpet_col, lambda x, y: (x / 2.4, y / 2.4)).node(
        grp, "runway_pad", felt)
    carpet.setZ(-0.008)
    S.glossy(carpet, 18.0, 0.05)

    tex = court_texture()

    def mat_col(x, y):
        k = _pool(x, y)
        worn = 0.05 * math.exp(-(x / 1.5) ** 2 - ((abs(y) - SHORT_LINE - 0.3) / 0.9) ** 2)
        return min(1.0, k * 0.90 + worn), min(1.0, k * 0.90 + worn), min(1.0, k * 0.90)
    # even counts, so every fold of the mirrored texture falls on a grid line
    mat = _lit_grid(MAT_W, MAT_L, 20, 36, mat_col,
                    lambda x, y: (abs(x) / (MAT_W / 2), 1.0 - abs(y) / (MAT_L / 2))).node(grp, "court_mat", tex)
    S.glossy(mat, 34.0, 0.16)
    mat.setShaderInput("u_spot0", (0.0, 4.5, 12.0))
    mat.setShaderInput("u_spot1", (0.0, 13.5, 12.0))

    # bevelled rubber edge of the mat
    edge = Batch()
    hx, hy, r = MAT_W / 2, MAT_L / 2, 0.05
    inner = [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]
    for i in range(4):
        (ax, ay), (bx, by) = inner[i], inner[(i + 1) % 4]
        out = [(px + math.copysign(r, px), py + math.copysign(r, py), -0.008) for px, py in ((ax, ay), (bx, by))]
        edge.poly([out[0], out[1], (bx, by, 0), (ax, ay, 0)], (0.10, 0.085, 0.20))
    S.glossy(edge.node(grp, "mat_bevel_edge"), 22.0, 0.12)

    # painted marks: tonal on the carpet, a little brighter on the mat's end aprons
    paint = Batch().at(p=-90)
    for sy in (-1, 1):
        for sx in (-1, 1):
            paint.at(sx * 5.55, sy * 5.9, -0.005, h=sx * -90, p=-90)
            paint.emblem(0, 0, 1.5, (0.40, 0.34, 0.72, 0.20))
            paint.at(sx * 2.05, sy * (HALF_L + 0.50), 0.003, p=-90)
            paint.emblem(0, 0, 0.42, (0.86, 0.82, 1.0, 0.62))
            paint.panel(sx * 0.95, 0, 1.1, 0.014, (0.86, 0.82, 1.0, 0.30))
    paint = paint.node(grp, "floor_marks")
    paint.setTransparency(TransparencyAttrib.MAlpha)
    paint.setDepthWrite(False)
    paint.setDepthOffset(1)
    S.unlit(paint)
    words = grp.attachNewNode("floor_decals")
    for sy in (-1, 1):
        _floor_text(words, "FEATHER CUP 2026", 0, sy * (HALF_L + 0.50), 0, 0.40, 3.4, (0.86, 0.82, 1.0, 0.72), font)
        _floor_text(words, "SMASH OPEN", 0, sy * 8.62, 0, 0.95, 3.6, (0.40, 0.34, 0.72, 0.26), font)
        for sx in (-1, 1):
            _floor_text(words, "SMASH OPEN", sx * (HALF_W_D + 0.46), sy * 4.3, -90 * sx, 0.34, 2.4,
                        (0.86, 0.82, 1.0, 0.40), font)
    words.flattenStrong()
    words.setShaderOff(1)
    words.setLightOff(1)
    words.setTransparency(TransparencyAttrib.MAlpha)
    words.setDepthWrite(False)
    words.setDepthOffset(1)
    return grp


# ---------------------------------------------------------------- net texture & mesh
def net_texture():
    """Knotted cord, 1.9 cm squares, cord about 1.8 mm. Soft edges average to an even veil in the mip-maps (no moire)."""
    cell, n = 32, 8
    size = cell * n
    img = PNMImage(size, size, 4)
    img.fill(0.030, 0.028, 0.040)
    img.alphaFill(0)
    half = 1.55
    for y in range(size):
        dy = min(y % cell, cell - y % cell)
        for x in range(size):
            dx = min(x % cell, cell - x % cell)
            a = max(0.0, min(1.0, half + 0.5 - min(dx, dy)))
            k = max(0.0, min(1.0, 3.6 - math.hypot(dx, dy)))        # knot
            if a or k:
                img.setAlpha(x, y, max(a * 0.92, k))
                if k:
                    img.setXel(x, y, 0.030 + 0.07 * k, 0.028 + 0.065 * k, 0.040 + 0.08 * k)
    return tex_from(img, "net", repeat=True, aniso=16)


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
            tw.addData2((x + HALF_W_D) / 0.1525, (z - top + 0.69) / 0.1525)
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


# ---------------------------------------------------------------- posts and hardware
GRAPHITE = (0.085, 0.088, 0.115, 1.0)
SATIN = (0.30, 0.31, 0.36, 1.0)
STEEL = (0.52, 0.53, 0.57, 1.0)
VIOLET = (0.26, 0.15, 0.50, 1.0)
GOLD = (0.62, 0.48, 0.20, 1.0)
RUBBER = (0.025, 0.025, 0.030, 1.0)


def _build_post(parent, sx):
    """1.55 m post on a wheeled ballast trolley, with cable pulley, worm-gear tensioner and crank. Stays outside the
    doubles line (|x| > HALF_W_D)."""
    grp = parent.attachNewNode("net_post_%s" % ("R" if sx > 0 else "L"))
    matte, metal = grp.attachNewNode("matte"), grp.attachNewNode("metal")
    S.glossy(matte, 36.0, 0.22)
    S.glossy(metal, 90.0, 0.62)
    px = sx * (HALF_W_D + 0.042)

    def put(np, x, y, z, to=metal, p=0.0):
        np.reparentTo(to)
        np.setPos(x, y, z)
        np.setP(p)

    # upright: satin tube, foot sleeve, violet band, domed cap level with the 1.55 m cable
    put(M.cylinder(0.030, NET_POST_H + 0.004, 20, SATIN, "shaft"), px, 0, 0)
    put(M.cylinder(0.039, 0.34, 20, GRAPHITE, "sleeve"), px, 0, 0)
    put(M.cylinder(0.0405, 0.014, 20, GOLD, "ring"), px, 0, 0.335)
    put(M.cylinder(0.0312, 0.20, 20, VIOLET, "band"), px, 0, 1.18, matte)
    put(M.ellipsoid(0.034, 0.034, 0.018, 18, 5, GRAPHITE, "cap", zmin=0.0), px, 0, NET_POST_H + 0.004)

    # cable: over the pulley wheel at the top and down into the tensioner
    wx = px + sx * 0.050
    put(M.box(0.062, 0.030, 0.050, GRAPHITE, "pulley_block"), px + sx * 0.030, 0, NET_POST_H - 0.030)
    put(M.cylinder(0.021, 0.012, 16, STEEL, "pulley"), px + sx * 0.052, 0.006, NET_POST_H - 0.016, p=90)
    put(M.tube_path([Vec3(px - sx * 0.04, 0, NET_POST_H - 0.004), Vec3(px + sx * 0.05, 0, NET_POST_H + 0.004),
                     Vec3(px + sx * 0.073, 0, NET_POST_H - 0.025), Vec3(wx + sx * 0.012, 0, 1.03)],
                    0.0035, 6, STEEL, "cable"), 0, 0, 0)
    put(M.box(0.060, 0.070, 0.130, GRAPHITE, "tensioner"), wx, 0, 0.98)
    put(M.cylinder(0.034, 0.016, 20, STEEL, "ratchet"), wx, 0.054, 0.99, p=90)
    put(M.box(0.016, 0.012, 0.120, STEEL, "crank"), wx, 0.062, 0.945)
    put(M.cylinder(0.011, 0.055, 12, RUBBER, "crank_grip"), wx, 0.115, 0.892, matte, 90)

    # ballast trolley: rounded steel weight, badge plate, two transport wheels, folded handle
    cx = px + sx * 0.29
    secs = [(0.022, 0.27, 0.30), (0.040, 0.285, 0.315), (0.150, 0.285, 0.315), (0.172, 0.272, 0.302), (0.180, 0.25, 0.28)]
    put(M.loft(secs, 40, GRAPHITE, "ballast", power=7.0), cx, 0, 0, matte)
    put(M.loft([(0.084, 0.2875, 0.3175), (0.102, 0.2875, 0.3175)], 40, VIOLET, "ballast_band", power=7.0, close=False),
        cx, 0, 0, matte)
    put(M.loft([(0.105, 0.2872, 0.3172), (0.110, 0.2872, 0.3172)], 40, GOLD, "ballast_pin", power=7.0, close=False),
        cx, 0, 0)
    for sy in (-1, 1):
        y = sy * 0.348
        put(M.cylinder(0.070, 0.040, 24, RUBBER, "wheel"), cx + sx * 0.17, y + 0.020, 0.070, matte, 90)
        put(M.cylinder(0.038, 0.046, 18, STEEL, "hub"), cx + sx * 0.17, y + 0.023, 0.070, p=90)
        put(M.tube_path([Vec3(px, sy * 0.012, 0.42), Vec3(cx + sx * 0.02, sy * 0.13, 0.178)], 0.011, 8, SATIN, "stay"),
            0, 0, 0)
    hx = cx + sx * 0.235
    put(M.tube_path([Vec3(hx, -0.17, 0.17), Vec3(hx, -0.17, 0.235), Vec3(hx, -0.15, 0.25), Vec3(hx, 0.15, 0.25),
                     Vec3(hx, 0.17, 0.235), Vec3(hx, 0.17, 0.17)], 0.010, 8, STEEL, "handle"), 0, 0, 0)
    badge = Batch().at(cx + sx * 0.04, 0, 0.1825, h=-90 * sx, p=-90)
    badge.emblem(0, 0, 0.17, (0.50, 0.44, 0.66)).node(matte, "badge")
    grp.flattenStrong()
    return grp


def _tape_texture():
    """White 7.5 cm tape folded over the cable: soft shading, two rows of stitching."""
    img = PNMImage(64, 64, 3)
    for y in range(64):
        f = y / 63.0                                   # 0 = fold at the top, 1 = lower hem
        k = 0.985 - 0.16 * max(0.0, f - 0.12) ** 1.5 - (0.10 if f < 0.05 else 0.0)
        for x in range(64):
            s = k
            if y in (47, 48, 55, 56) and x % 16 < 11:
                s -= 0.20
            elif y in (49, 57) and x % 16 < 11:
                s += 0.02
            img.setXel(x, y, s * 0.99, s * 0.99, s)
    return tex_from(img, "tape", repeat=True, aniso=16)


def build_net(arena):
    """Net mesh with its ripple / flash state, tapes, cables and posts."""
    root = arena.root
    net, arena.net_vdata = _net_mesh()
    net.reparentTo(root)
    tex = boot.cached_texture("net", (), net_texture)
    net.setTexture(tex)
    net.setTransparency(TransparencyAttrib.MAlpha)
    net.setTwoSided(True)
    net.setDepthWrite(False)
    net.setBin("transparent", 10)
    S.unlit(net)
    arena.net_np = net
    arena.ripples = []  # [x0, strength, t]

    # faint veil so a shuttle behind / below the net reads as behind the mesh
    veil = _net_mesh()[0]
    veil.reparentTo(root)
    veil.setColor(0.025, 0.022, 0.045, 0.15)
    veil.setTransparency(TransparencyAttrib.MAlpha)
    veil.setTwoSided(True)
    veil.setDepthWrite(False)
    veil.setBin("transparent", 9)
    S.unlit(veil)
    arena.veil = veil
    arena.veil_vdata = veil.node().modifyGeom(0).modifyVertexData()

    # top tape folded over the cable, and the side tapes, in one unlit strip
    tape = Batch()
    n = 60
    fold = ((-0.0065, -0.075, 0.0), (-0.0065, -0.006, 0.94), (0.0, 0.0, 1.0), (0.0065, -0.006, 0.94),
            (0.0065, -0.075, 0.0))
    xs = [-HALF_W_D + 2 * HALF_W_D * i / n for i in range(n + 1)]
    for x0, x1 in zip(xs, xs[1:]):
        t0, t1 = _net_top(x0), _net_top(x1)
        for (ya, za, va), (yb, zb, vb) in zip(fold, fold[1:]):
            tape.poly([(x0, ya, t0 + za), (x1, ya, t1 + za), (x1, yb, t1 + zb), (x0, yb, t0 + zb)], (1, 1, 1),
                      ((x0 / 0.11, va), (x1 / 0.11, va), (x1 / 0.11, vb), (x0 / 0.11, vb)))
    for sx in (-1, 1):
        x, top = sx * (HALF_W_D - 0.02), NET_POST_H - 0.06
        for f in (-1, 1):
            tape.poly([(x - f * 0.02, f * 0.005, top - 0.70), (x + -f * 0.02, f * 0.005, top),
                       (x + f * 0.02, f * 0.005, top), (x + f * 0.02, f * 0.005, top - 0.70)], (0.95, 0.95, 0.96),
                      ((0, 0.0), (6.4, 0.0), (6.4, 0.94), (0, 0.94)))
    tape = tape.node(root, "net_tape", boot.cached_texture("tape", (), _tape_texture))
    tape.setTwoSided(True)
    S.unlit(tape)

    # hem cord and the ties to the posts
    hw = root.attachNewNode("net_static")
    cord = [Vec3(x, 0, _net_top(x) - 0.76) for x in xs[::3]]
    M.tube_path(cord, 0.0045, 6, (0.10, 0.10, 0.12, 1), "cord").reparentTo(hw)
    for sx in (-1, 1):
        for z in (NET_POST_H - 0.10, NET_POST_H - 0.30, NET_POST_H - 0.52, NET_POST_H - 0.745):
            tie = M.box(0.045, 0.008, 0.012, (0.55, 0.55, 0.60, 1), "net_tie")
            tie.reparentTo(hw)
            tie.setPos(sx * (HALF_W_D + 0.012), 0, z)
    hw.flattenStrong()

    # glow strip used for "over the net" / "net hit" flashes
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

    for sx in (-1, 1):
        _build_post(root, sx)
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
