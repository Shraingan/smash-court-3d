"""Original attacking racket (our own design): isometric head, aero / box frame, woven string bed.

Everything is vertex-coloured and merged into four Geoms: paint (glossy), matte parts, wordmark and
string bed.  Finished rackets are cached per variant, so every further player only costs a copy."""
import bisect
import math
from panda3d.core import NodePath, PNMImage, SamplerState, TextNode, Texture, TransparencyAttrib, Vec3
from .. import boot
from .primitives import MeshBuilder

BLACK = (0.045, 0.045, 0.055, 1.0)

# deep / main / bright: paint gradient from the crown to the shoulders; line: pinstripes
VARIANTS = {
    "navy": dict(deep=(0.030, 0.045, 0.135, 1), main=(0.050, 0.105, 0.36, 1), bright=(0.09, 0.29, 0.80, 1),
                 line=(1.00, 0.76, 0.30, 1), pale=(1.00, 0.89, 0.60, 1), grip=(0.93, 0.92, 0.88, 1),
                 string=(1.00, 0.97, 0.86, 1)),
    "crimson": dict(deep=(0.10, 0.012, 0.025, 1), main=(0.42, 0.025, 0.055, 1), bright=(0.80, 0.10, 0.08, 1),
                    line=(0.93, 0.93, 0.96, 1), pale=(1, 1, 1, 1), grip=(0.13, 0.13, 0.15, 1),
                    string=(1, 1, 1, 1)),
    "ice": dict(deep=(0.52, 0.62, 0.70, 1), main=(0.80, 0.88, 0.93, 1), bright=(0.32, 0.78, 0.90, 1),
                line=(0.06, 0.30, 0.52, 1), pale=(0.03, 0.18, 0.36, 1), grip=(0.20, 0.42, 0.58, 1),
                string=(0.80, 0.97, 1.00, 1)),
    "jade": dict(deep=(0.012, 0.07, 0.06, 1), main=(0.02, 0.24, 0.18, 1), bright=(0.08, 0.52, 0.36, 1),
                 line=(0.98, 0.70, 0.52, 1), pale=(1.00, 0.86, 0.74, 1), grip=(0.92, 0.92, 0.90, 1),
                 string=(1.00, 0.95, 0.80, 1)),
}

# head geometry in units of the racket scale (sweet spot and length are part of the animation contract)
CZ = -0.585                     # head centre
A, B = 0.1055, 0.1362           # half width / half height of the frame centre line
W, D = 0.0037, 0.0056           # half width (in the string plane) / half depth of the frame section
MAIN, CROSS = 0.0092, 0.0111    # string spacing: 22 mains x 24 crosses

# half of the frame section from the outer groove over the face to the inside: (radial, depth, zone)
SECTION = ((0.58, 0.00, "groove"), (0.60, 0.24, "groove"), (0.98, 0.34, "groove"), (0.98, 0.34, "side"),
           (1.00, 0.50, "side"), (0.82, 0.82, "side"), (0.56, 0.97, "side"), (0.56, 0.97, "line"),
           (0.28, 1.00, "line"), (0.28, 1.00, "face"), (-0.25, 0.99, "face"), (-0.72, 0.82, "face"),
           (-0.97, 0.45, "face"), (-1.00, 0.00, "face"))

_cache = {}
_weave = None


def _mix(a, b, t):
    t = max(0.0, min(1.0, t))
    return tuple(p + (q - p) * t for p, q in zip(a, b))


def _head_point(t, a, b, cz):
    """Isometric head contour in the XZ plane: squarer crown, softer shoulders.  t=0 at the top (-Z end)."""
    st, ct = math.sin(t), math.cos(t)
    e = 2.0 / (2.60 if ct > 0 else 2.28)
    return Vec3(a * math.copysign(abs(st) ** e, st), 0, cz - b * math.copysign(abs(ct) ** e, ct))


def _contour(cuts, n=112):
    """(clock 0..12, point, outward normal) around the head, evenly spaced along the edge; every clock
    position in `cuts` gets a double sample so that paint edges stay sharp."""
    fine = [_head_point(2 * math.pi * i / 2400, A, B, CZ) for i in range(2401)]
    run = [0.0]
    for p, q in zip(fine, fine[1:]):
        run.append(run[-1] + (q - p).length())
    marks = [12.0 * i / n for i in range(n)]
    marks = [m for m in marks if all(abs(m - c) > 0.03 for c in cuts)]
    marks += [c + d for c in cuts for d in (-0.004, 0.004)]
    out = []
    for c in sorted(marks):
        k = min(2399, max(1, bisect.bisect(run, run[-1] * c / 12.0)))
        p = fine[k - 1] + (fine[k] - fine[k - 1]) * ((run[-1] * c / 12.0 - run[k - 1]) / (run[k] - run[k - 1]))
        t = fine[(k + 3) % 2400] - fine[(k - 4) % 2400]
        nrm = Vec3(t.z, 0, -t.x)
        nrm.normalize()
        out.append((c, p, nrm if nrm.dot(p - Vec3(0, 0, CZ)) > 0 else -nrm))
    return out


def _side_of(clock):
    """Clock position folded to one half: 0 crown, 3 widest part, 6 throat."""
    return min(clock, 12.0 - clock)


def _frame(paint, matte, pal, s):
    """Hoop with grommet groove and pinstripes, bumper over the crown, grommet barrels."""
    # accent panel on the shoulders, its ends cut diagonally by shifting the edge over the section
    hoop = _contour([c for e in (2.05, 2.25, 3.95, 4.15, 1.45) for c in (e, 12 - e)])
    half = [(u, v, z) for u, v, z in SECTION]
    prof = half + [(u, -v, z) for u, v, z in reversed(half[1:-1])]
    rows, cols = [], []
    for c, p, n in hoop:
        k = _side_of(c)
        blade = max(0.0, 1.0 - ((k - 3.2) / 2.0) ** 2)         # thin aero blade at the sides, box elsewhere
        w, d = W * (1.0 - 0.14 * blade), D * (1.0 + 0.10 * blade)
        body = _mix(pal["deep"], pal["main"], (k - 0.6) / 1.5)
        body = _mix(body, pal["deep"], (k - 4.6) / 1.4)
        rows.append([(p + n * (u * w) + Vec3(0, v * d, 0)) * s for u, v, _ in prof])
        row = []
        for u, v, zone in prof:
            if zone == "groove":
                col = BLACK
            elif zone == "line":
                col = pal["line"] if 1.45 < k < 5.3 else body
            elif zone == "side":
                col = pal["bright"] if 2.05 < k < 4.15 else body
            else:
                col = pal["line"] if 2.05 < k < 2.25 or 3.95 < k < 4.15 else body
            row.append(col)
        cols.append(row)
    paint.grid(rows, cols, [p * s for _, p, _ in hoop], wrap_v=True)
    # bumper: soft guard strip clipped into the groove over the crown, tapering out at both ends
    arc = [h for h in hoop if h[0] >= 10.35] + [h for h in hoop if h[0] <= 1.65]
    prof = ((0.5, -0.36), (1.02, -0.70), (1.26, -0.42), (1.34, 0.0), (1.26, 0.42), (1.02, 0.70), (0.5, 0.36))
    rows = []
    for c, p, n in arc:
        f = min(1.0, (1.65 - _side_of(c)) / 0.25)
        rows.append([(p + n * (W * (0.55 + (u - 0.55) * f)) + Vec3(0, v * D * (0.5 + 0.5 * f), 0)) * s
                     for u, v in prof])
    matte.grid(rows, [[BLACK] * len(prof)] * len(rows), [p * s for _, p, _ in arc], wrap_u=False)
    # thin grommet strip along the bottom of the groove on the sides
    for lo, hi in ((1.65, 5.6), (6.4, 10.35)):
        arc = [h for h in hoop if lo <= h[0] <= hi]
        prof = ((0.55, -0.20), (0.86, -0.13), (0.86, 0.13), (0.55, 0.20))
        matte.grid([[(p + n * (u * W) + Vec3(0, v * D, 0)) * s for u, v in prof] for _, p, n in arc],
                   [[(0.10, 0.10, 0.12, 1)] * 4] * len(arc), [p * s for _, p, _ in arc], wrap_u=False)
    # one barrel per string end
    ai, bi = A - W * 0.8, B - W * 0.8
    ends = []
    for k in range(11):
        x = (k + 0.5) * MAIN
        ends += [(sx * x, sz, "z") for sx in (1, -1) for sz in (1, -1)]
    for k in range(12):
        z = (k + 0.5) * CROSS
        ends += [(sx, sz * z, "x") for sx in (1, -1) for sz in (1, -1)]
    ring = [(math.cos(a), math.sin(a)) for a in (0, 1.257, 2.513, 3.770, 5.027)]
    for u, v, axis in ends:
        if axis == "z":
            e = 2.28 if v > 0 else 2.60
            base, dr, side = Vec3(u, 0, CZ + v * bi * (1 - abs(u / ai) ** e) ** (1 / e)), Vec3(0, 0, -v), Vec3(1, 0, 0)
        else:
            e = 2.28 if v > 0 else 2.60
            base, dr, side = Vec3(u * ai * (1 - abs(v / bi) ** e) ** (1 / e), 0, CZ + v), Vec3(-u, 0, 0), Vec3(0, 0, 1)
        rows = [[(base + dr * h + side * (x * r) + Vec3(0, y * r, 0)) * s for x, y in ring]
                for h, r in ((-0.0010, 0.00125), (0.0021, 0.00095), (0.0025, 0.0004))]
        matte.grid(rows, [[BLACK] * 5] * 3, [(base + dr * h) * s for h in (-0.0015, 0.0015, 0.0015)])


def _throat(paint, pal, s):
    """T-joint: the round shaft flares out into the underside of the hoop in one skin."""
    rows, cols, mid, n = [], [], [], 28
    z1 = CZ + B - 0.0008                       # just inside the hoop
    for i in range(15):
        f = i / 14.0
        z = -0.4245 + (z1 + 0.4245) * f
        rx = 0.0036 + 0.0009 * f + 0.0215 * max(0.0, (f - 0.25) / 0.75) ** 3.2
        ry = 0.0036 + (0.0049 - 0.0036) * min(1.0, f * 1.4)
        e = 2.0 / (2.0 + 0.7 * f)
        ring = []
        for j in range(n):
            ca, sa = math.cos(2 * math.pi * j / n), math.sin(2 * math.pi * j / n)
            x = rx * math.copysign(abs(ca) ** e, ca)
            lift = B * (1 - (1 - min(1.0, abs(x) / A) ** 2.28) ** (1 / 2.28)) * f       # follow the hoop's curve
            ring.append(Vec3(x, ry * math.copysign(abs(sa) ** e, sa), z - lift) * s)
        rows.append(ring)
        cols.append([_mix(pal["main"], pal["deep"], f)] * n)
        mid.append(Vec3(0, 0, z) * s)
    paint.grid(rows, cols, mid)


def _handle(paint, matte, pal, grip, s):
    """Butt cap, bevelled eight-sided grip with overlapping tape, cone and shaft."""
    octa = []                                   # samples on the corners and on the middle of each flat
    for j in range(16):
        a = math.pi * j / 8
        r = 1.0 if j % 2 else 0.955
        octa.append((r * math.cos(a), 0.93 * r * math.sin(a)))
    deep, main, line, pale = pal["deep"], pal["main"], pal["line"], pal["pale"]
    prof = [(0.0060, 0.0, line), (0.0060, 0.0052, line), (0.0058, 0.0056, main), (0.0052, 0.0118, main),
            (0.0030, 0.0152, main), (-0.0010, 0.0166, main), (-0.0065, 0.0163, main), (-0.0082, 0.0159, line),
            (-0.0100, 0.0157, line), (-0.0101, 0.0157, deep), (-0.0130, 0.0150, deep), (-0.0140, 0.0120, deep)]
    paint.lathe([(z * s, r * s, c) for z, r, c in prof], octa)
    # overgrip: one tape strip wound upward, every turn lapping over the one below
    turns, z0, z1 = 10.0, -0.0125, -0.1745
    pitch = (z1 - z0) / (turns + 1.0)
    edge, worn = _mix(grip, (0, 0, 0, 1), 0.42), _mix(grip, (0, 0, 0, 1), 0.10)
    edge = edge[:3] + (1.0,)
    worn = worn[:3] + (1.0,)
    # (position across the strip, thickness, colour)
    lap = ((0.00, 0.00000, edge), (0.03, 0.00065, worn), (0.12, 0.00085, grip), (0.60, 0.00055, grip),
           (0.93, 0.00020, worn), (1.05, 0.00000, edge))
    rows, cols, mid = [], [], []
    for k in range(int(turns * 16) + 1):
        ox, oy = octa[k % 16]
        f = k / 16.0
        fat = 0.0137 * (1.0 + 0.05 * math.sin(math.pi * f / turns))
        rows.append([Vec3(ox * (fat + h), oy * (fat + h), z0 + pitch * (f + u)) * s for u, h, _ in lap])
        cols.append([c for _, _, c in lap])
        mid.append(Vec3(0, 0, z0 + pitch * (f + 0.5)) * s)
    matte.grid(rows, cols, mid, wrap_u=False)
    matte.lathe([(z * s, r * s, c) for z, r, c in (             # core under the tape, finishing tape
        (-0.0125, 0.0136, worn), (-0.1720, 0.0136, worn), (-0.1725, 0.0147, deep), (-0.1850, 0.0141, deep),
        (-0.1856, 0.0120, deep))], octa)
    # cone and shaft
    round_ = [(math.cos(math.pi * j / 7), math.sin(math.pi * j / 7)) for j in range(14)]
    prof = [(-0.1850, 0.0126, main), (-0.1900, 0.0121, main), (-0.1960, 0.0108, main), (-0.1960, 0.0108, line),
            (-0.1972, 0.0105, line), (-0.1972, 0.0105, main), (-0.1990, 0.0099, main), (-0.1990, 0.0099, line),
            (-0.1996, 0.0097, line), (-0.1996, 0.0097, main), (-0.2060, 0.0076, main), (-0.2130, 0.0058, deep),
            (-0.2210, 0.0047, deep), (-0.2300, 0.0042, deep)]
    for z, r, w in ((-0.2520, 0.0040, 0.0034), (-0.2570, 0.0040, 0.0010), (-0.3950, 0.0036, 0.0010),
                    (-0.3990, 0.0036, 0.0034)):
        prof += [(z, r, deep), (z, r + 0.0001, line), (z - w, r + 0.0001, line), (z - w, r, deep)]
    prof += [(-0.4250, 0.0036, main)]
    paint.lathe([(z * s, r * s, c) for z, r, c in prof], round_)


def _wordmark(text, colour, s):
    """Lettering along the shaft, one copy on each face."""
    root = NodePath("wordmark")
    tn = TextNode("wordmark")
    tn.setText(text)
    tn.setAlign(TextNode.ACenter)
    tn.setTextColor(*colour)
    for side in (1, -1):
        np_ = root.attachNewNode(tn.generate())
        np_.setScale(0.0078 * s)
        # letters run toward the head; the baseline is shifted so that they sit centred on the shaft
        np_.setPosHpr(side * 0.0027 * s, side * 0.0041 * s, -0.325 * s, 180 if side > 0 else 0, 0, 90)
    root.flattenStrong()
    root.setShaderOff(1); root.setLightOff(1)
    return root


def _weave_texture():
    """Two by two woven strings, repeated over the bed.  Mip-maps average the holes away, so the bed
    turns into an even light veil far off instead of flickering or filling up."""
    global _weave
    if _weave is None:
        n = 128
        img = PNMImage(n, n, 4)
        half = 2.7                                            # string radius in texels (64 per cell)

        def string(d):
            """(coverage, roundness) at distance d from a string's axis."""
            return max(0.0, min(1.0, half + 0.5 - abs(d))), 1.0 - 0.42 * min(1.0, abs(d) / half) ** 2

        for y in range(n):
            j, dy = y // 64, y % 64 - 31.5
            cy, ry = string(dy)
            for x in range(n):
                i, dx = x // 64, x % 64 - 31.5
                cx, rx = string(dx)
                if cx <= 0.0 and cy <= 0.0:
                    img.setXelA(x, y, 0.86, 0.86, 0.86, 0.0)
                    continue
                up = (i + j) % 2 == 0                         # which string is on top at this crossing
                near = max(abs(dx), abs(dy))
                shade = min(1.0, 0.45 + max(0.0, near - half) / 12.0)       # lower string dips into shadow
                if up:
                    v, h = rx, ry * (shade if cx < 1.0 else 0.45)
                    c = v * cx + h * (1 - cx) if cy > 0 else v
                else:
                    v, h = ry, rx * (shade if cy < 1.0 else 0.45)
                    c = v * cy + h * (1 - cy) if cx > 0 else v
                img.setXelA(x, y, c, c, c, max(cx, cy))
        _weave = Texture("string_weave")
        _weave.load(img)
        _weave.setWrapU(SamplerState.WM_repeat); _weave.setWrapV(SamplerState.WM_repeat)
        _weave.setMinfilter(SamplerState.FT_linear_mipmap_linear)
        _weave.setMagfilter(SamplerState.FT_linear)
        _weave.setAnisotropicDegree(8)
    return _weave


def _string_bed(pal, s):
    """String bed as one textured sheet; the ink mark only colours the strings, like a real stencil."""
    mesh = MeshBuilder("strings")
    up = Vec3(0, 1, 0)

    def uv(p):
        return p.x / (2 * MAIN * s), (p.z / s - CZ) / (2 * CROSS)

    ring = [_head_point(2 * math.pi * i / 72, A, B, CZ) * s for i in range(72)]
    mesh.fan(Vec3(0, 0, CZ * s), ring, up, pal["string"], uv)
    # original mark: a flying shuttle drawn as a dot and two wing strokes, pointing up the head
    ink = pal["line"][:3] + (0.85,)

    def shape(pts):
        c = sum((Vec3(x, 0, CZ + z) for x, z in pts), Vec3(0, 0, 0)) / len(pts)
        mesh.fan(c * s, [Vec3(x, 0, CZ + z) * s for x, z in pts], up, ink, uv)

    for z, w, th in ((-0.016, 0.038, 0.017), (0.016, 0.052, 0.017)):
        for sx in (1, -1):
            shape([(0, z), (sx * w, z + w * 0.72), (sx * w, z + w * 0.72 + th), (0, z + th * 1.25)])
    shape([(0.0125 * math.cos(a), -0.037 + 0.0125 * math.sin(a)) for a in (math.pi * k / 8 for k in range(16))])
    bed = mesh.build()
    bed.setTexture(_weave_texture())
    bed.setTransparency(TransparencyAttrib.MAlpha)
    bed.setTwoSided(True); bed.setDepthWrite(False)           # coplanar ink never fights: nothing writes depth
    bed.setShaderInput("u_unlit", 1.0)
    return bed


def _build(variant, frame_color, grip, s):
    pal = dict(VARIANTS.get(variant, VARIANTS["navy"]))
    if frame_color is not None:
        pal["main"] = frame_color
    paint, matte = MeshBuilder("frame"), MeshBuilder("trim")
    _frame(paint, matte, pal, s)
    _throat(paint, pal, s)
    _handle(paint, matte, pal, grip or pal["grip"], s)
    root = NodePath("racket")
    p = paint.build()
    p.reparentTo(root); p.setShaderInput("u_gloss", 62.0); p.setShaderInput("u_spec", 0.75)
    p.setShaderInput("u_sky", (0.66, 0.72, 0.84)); p.setShaderInput("u_ground", (0.36, 0.34, 0.34))
    m = matte.build()
    m.reparentTo(root); m.setShaderInput("u_gloss", 12.0); m.setShaderInput("u_spec", 0.08)
    _wordmark("SMASH COURT", pal["pale"], s).reparentTo(root)
    _string_bed(pal, s).reparentTo(root)
    root.attachNewNode("sweet").setZ(CZ * s)
    return root


def make_racket(frame_color=None, accent=None, grip=None, scale=1.15, variant="navy"):
    """Racket built along -Z: butt at z=0, head toward -Z, string plane = XZ (face normal +/-Y).
    variant: "navy" (navy + gold), "crimson", "ice" or "jade"; frame_color / grip override its paint.
    accent is accepted for the callers' sake, the trim always belongs to the variant.
    Returns (root, sweet) with sweet at the head centre."""
    key = (variant, frame_color, grip, scale)
    if key not in _cache:
        _cache[key] = boot.cached("racket_" + variant, key, lambda: _build(*key))
    root = _cache[key].copyTo(NodePath())
    return root, root.find("sweet")
