"""Stylised heads of the four players: sculpted face, painted features, chunky hair.

The face is one smooth surface swept from chin to crown; eyes, brows, nose shadow and mouth are painted into a
texture that is projected from the front, so they stay crisp and never cast a shadow of their own.  The normals
of the face are smoothed and tilted towards the hall lights, which gives the near-flat shading of a drawn
character.  Hair is a cap plus a few big tapered clumps laid along paths on the skull.

Head space: face towards +Y, right hand at +X, origin at the top of the neck.  Hair angles are in degrees:
longitude 0 = forehead, + towards +X, 180 = back of the head; latitude 0 = level of the brows, 90 = crown."""
import math
from panda3d.core import SamplerState, Vec3
from .. import boot
from .surface import (
    TAU, _Canvas, _Curve, _Rng, _cdist, _col, _curve1, _ell, _g, _grid_np, _lerp, _mixc, _mulc, _normals, _sst, _tube)

GREY = (0.93, 0.93, 0.93, 1.0)
INK = (0.075, 0.055, 0.070, 1.0)
EYE_Z = 0.1040

# Everything that makes one player look like himself.  Lengths in metres.
#   face  width of the cheeks, width of the jaw, length and squareness of the chin
#   eye   x, half width, height above / below the centre line, tilt, lash thickness, iris (rx, rz), droop of the lid
#   brow  inner x, z / peak x, z / outer x, z, thickness
#   mouth half width, lift of the corners, sideways smirk
#   extra little marks: plaster over the nose, freckles, beauty spot
STYLES = {
    "spiky": dict(
        face=(1.00, 1.00, -0.008, 0.0), eye=(0.0350, 0.0184, 0.0134, 0.0102, 0.0008, 0.0042, (0.0101, 0.0134), 0.0),
        iris=((0.36, 0.13, 0.03, 1), (1.0, 0.66, 0.16, 1)),
        brow=((0.0125, 0.1285), (0.0370, 0.1385), (0.0575, 0.1305), 0.0064), mouth=(0.0145, 0.0026, 0.0012)),
    "swept": dict(
        face=(0.965, 0.96, -0.008, -0.2), eye=(0.0345, 0.0188, 0.0128, 0.0098, 0.0016, 0.0044, (0.0099, 0.0128), 0.15),
        iris=((0.03, 0.22, 0.16, 1), (0.40, 0.86, 0.52, 1)),
        brow=((0.0140, 0.1310), (0.0380, 0.1370), (0.0560, 0.1315), 0.0044), mouth=(0.0125, 0.0020, 0.0), extra="freckles"),
    "quiff": dict(
        face=(1.02, 1.10, -0.005, 1.2), eye=(0.0352, 0.0180, 0.0104, 0.0084, 0.0026, 0.0044, (0.0092, 0.0112), 0.25),
        iris=((0.03, 0.17, 0.42, 1), (0.28, 0.74, 1.0, 1)),
        brow=((0.0130, 0.1215), (0.0400, 0.1330), (0.0570, 0.1285), 0.0070), mouth=(0.0175, 0.0032, 0.0022), grin=0.0062,
        brows=(0.42, 0.25, 0.10, 1), extra="plaster"),
    "curtain": dict(
        face=(0.98, 0.94, -0.006, -0.3), eye=(0.0345, 0.0188, 0.0092, 0.0098, -0.0006, 0.0050, (0.0098, 0.0124), 0.55),
        iris=((0.24, 0.12, 0.42, 1), (0.72, 0.56, 0.98, 1)),
        brow=((0.0150, 0.1315), (0.0360, 0.1340), (0.0555, 0.1270), 0.0042), mouth=(0.0115, 0.0012, -0.0010), extra="spot"),
}


def _rad(d):
    return d * math.pi / 180.0


# ------------------------------------------------------------------------------------------ painted features
class _Paint(_Canvas):
    """Front projection of the face, painted in metres (x to the player's right, z up)."""
    X0, Z1, K = -0.064, 0.150, 8000.0

    def __init__(self, color):
        super().__init__(1024, 1024, color)

    @classmethod
    def uv(cls, x, z):
        return (x - cls.X0) * cls.K / 1024.0, 1.0 - (cls.Z1 - z) * cls.K / 1024.0

    def _rows(self, loop):
        """{row: [(x0, x1) ...]} of a closed outline given in metres."""
        pts = [((x - self.X0) * self.K, (self.Z1 - z) * self.K) for x, z in loop]
        rows = {}
        for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
            if y0 > y1:
                x0, y0, x1, y1 = x1, y1, x0, y0
            a, b = max(0, int(math.ceil(y0 - 0.5))), min(self.h - 1, int(math.ceil(y1 - 0.5)) - 1)
            if b < a:
                continue
            k = (x1 - x0) / (y1 - y0)
            x = x0 + (a + 0.5 - y0) * k
            for y in range(a, b + 1):
                rows.setdefault(y, []).append(x)
                x += k
        for y, xs in rows.items():
            xs.sort()
            rows[y] = list(zip(xs[::2], xs[1::2]))
        return rows

    def fill(self, loop, color, alpha=1.0, clip=None):
        """Fill an outline; color / alpha may be functions of z.  clip: rows of another outline (_rows)."""
        img, w = self.img, self.w
        cf, af = callable(color), callable(alpha)
        c, al = color, alpha
        for y, spans in (loop if isinstance(loop, dict) else self._rows(loop)).items():
            z = self.Z1 - (y + 0.5) / self.K
            if af:
                al = alpha(z)
            if al <= 0.003:
                continue
            if cf:
                q = color(z)
                c = (round(q[0], 2), round(q[1], 2), round(q[2], 2))
            if clip is not None:
                spans = [(max(a, m), min(b, n)) for a, b in spans for m, n in clip.get(y, ())]
            for x0, x1 in spans:
                x0, x1 = max(0.0, x0), min(float(w), x1)
                if x1 <= x0:
                    continue
                i0, i1 = int(math.ceil(x0)), int(x1)
                if i1 > i0:
                    ink = self._solid(c)
                    if al >= 1.0:
                        img.copySubImage(ink, i0, y, 0, 0, i1 - i0, 1)
                    else:
                        img.blendSubImage(ink, i0, y, 0, 0, i1 - i0, 1, al)
                if i0 - x0 > 0.03 and i0 > 0:
                    img.blend(i0 - 1, y, c[0], c[1], c[2], (i0 - x0) * al)
                if x1 - i1 > 0.03 and i0 <= i1 < w:
                    img.blend(i1, y, c[0], c[1], c[2], (x1 - i1) * al)

    def brush(self, path, width, color, alpha=1.0, clip=None):
        """Stroke along a polyline; width(f) in metres for f = 0..1 along it."""
        n, up, dn = len(path), [], []
        for i, (x, z) in enumerate(path):
            a, b = path[max(0, i - 1)], path[min(n - 1, i + 1)]
            dx, dz = b[0] - a[0], b[1] - a[1]
            d = math.hypot(dx, dz) or 1.0
            h = 0.5 * width(i / (n - 1))
            up.append((x - dz / d * h, z + dx / d * h)); dn.append((x + dz / d * h, z - dx / d * h))
        self.fill(up + dn[::-1], color, alpha, clip)


def _oval(x, z, rx, rz, n=28):
    return [(x + rx * math.cos(TAU * i / n), z + rz * math.sin(TAU * i / n)) for i in range(n)]


def _bez(a, b, c, n=12):
    """Curve from a to c that passes through b half way."""
    q = [2.0 * b[k] - 0.5 * (a[k] + c[k]) for k in (0, 1)]
    return [tuple((1 - t) ** 2 * a[k] + 2 * t * (1 - t) * q[k] + t * t * c[k] for k in (0, 1)) for t in (i / n for i in range(n + 1))]


def _paint_face(st, skin, hair):
    cv = _Paint(skin)
    shade = _mulc(skin, (0.80, 0.62, 0.60))                       # warm shadow colour of this skin
    deep = _mulc(skin, (0.55, 0.32, 0.32))
    lash = _mixc(INK, hair, 0.12)
    cx, hw, hu, hl, tilt, lt, (irx, irz), droop = st["eye"]
    dark, glow = st["iris"]
    n = 20
    for s in (1, -1):
        def up(e):                                               # upper lid, e = -1 inner .. 1 outer corner
            return EYE_Z + tilt * e + hu * (1.0 - abs((e - 0.05) / (1.05 if e < 0.05 else 0.95)) ** 2.6) - 0.0016 * (1 - e) * 0.5

        def low(e):
            return EYE_Z + tilt * e - hl * (1.0 - abs((e - 0.12) / (1.12 if e < 0.12 else 0.88)) ** 2.4) - 0.0016 * (1 - e) * 0.5
        es = [-1.0 + 2.0 * i / n for i in range(n + 1)]
        X = lambda e: s * (cx + hw * e)
        lid = [(X(e), up(e)) for e in es]
        hole = cv._rows(lid + [(X(e), low(e)) for e in es[::-1]])
        # crease above the lid and a breath of shadow below the eye
        cv.brush([(X(e), up(e) + lt + 0.0026 + 0.0010 * e) for e in es[4:]], lambda f: 0.0010 * math.sin(math.pi * f) ** 0.7,
                 deep, 0.60)
        cv.brush([(X(e), low(e) - 0.0024) for e in es[5:18]], lambda f: 0.0007 * math.sin(math.pi * f), shade, 0.55)
        # eyeball with the shadow of the lashes
        cv.fill(hole, (0.985, 0.985, 0.99))
        top = EYE_Z + hu
        cv.fill(hole, (0.60, 0.62, 0.76), lambda z: 0.85 * _sst(top - 0.0085, top - 0.0030, z))
        # iris: dark rim, vertical gradient, pupil, glow, two highlights on the same side in both eyes
        ix, iz = s * (cx - 0.0004), EYE_Z + 0.0002 + 0.25 * tilt
        rim = _col(dark, 0.42)
        cv.fill(_oval(ix, iz, irx, irz), rim, clip=hole)
        cv.fill(_oval(ix, iz, irx * 0.88, irz * 0.90), lambda z: _mixc(glow, dark, _sst(iz - 0.75 * irz, iz + 0.55 * irz, z)), clip=hole)
        cv.fill(_oval(ix, iz - 0.42 * irz, irx * 0.62, irz * 0.40), _mixc(glow, (1, 1, 1, 1), 0.45),
                lambda z: 0.75 * _sst(iz - 0.10 * irz, iz - 0.75 * irz, z), clip=hole)
        cv.fill(_oval(ix, iz + 0.04 * irz, irx * 0.40, irz * 0.44), _col(dark, 0.18), clip=hole)
        cv.fill(hole, _col(dark, 0.20), lambda z: 0.62 * _sst(top - 0.0075, top - 0.0020, z))
        cv.fill(_oval(ix - 0.0030, iz + 0.0036, 0.0025, 0.0030), (1.0, 1.0, 1.0), clip=hole)
        cv.fill(_oval(ix + 0.0032, iz - 0.0042, 0.0012, 0.0014), (1.0, 1.0, 1.0), 0.85, clip=hole)
        # lashes: heavy upper line running out into a wing, thin lower line on the outer half
        line = [(X(e), up(e) + 0.0002) for e in es]
        th = lambda e: lt * (0.30 + 0.70 * _sst(-1.0, 0.45, e)) * (1.0 - 0.10 * droop)
        crest = [(X(e), up(e) + th(e)) for e in es]
        wing = [(s * (cx + hw * 1.13), up(1.0) + 0.0030), (s * (cx + hw * 1.22), up(1.0) + 0.0040),
                (s * (cx + hw * 1.08), up(1.0) - 0.0002), (s * (cx + hw * 1.02), up(1.0) - 0.0018)]
        cv.fill(crest + wing + line[::-1], lash)
        cv.brush([(X(e), low(e) - 0.0002) for e in es[8:]], lambda f: 0.0015 * f + 0.0002, lash, 0.90)
        cv.brush([(X(e), low(e) - 0.0002) for e in es[1:10]], lambda f: 0.0006, deep, 0.45)
        # brow
        bc = st.get("brows") or _mixc(hair, INK, 0.50)
        (bx0, bz0), (bx1, bz1), (bx2, bz2), bt = st["brow"]
        cv.brush(_bez((s * bx0, bz0), (s * bx1, bz1), (s * bx2, bz2), 14),
                 lambda f: bt * min(1.0, 0.72 + 1.6 * f) * (1.0 - max(0.0, f - 0.35) / 0.65 * 0.86), bc)
    # nose: only the shadow under the tip and a soft light on it
    cv.fill([(-0.0052, 0.0642), (0.0, 0.0628), (0.0052, 0.0642), (0.0030, 0.0610), (0.0, 0.0600), (-0.0030, 0.0610)], shade, 0.55)
    cv.fill(_oval(0.0004, 0.0725, 0.0016, 0.0024), _mixc(skin, (1, 1, 1, 1), 0.7), 0.45)
    # mouth: tapered line, lifted corners, shadow of the lower lip; a grin shows the teeth
    mw, lift, smirk = st["mouth"]
    mz = 0.0455
    m = [(mw * e, mz + lift * e * e + smirk * e - 0.0006 * _g(e, 0.25)) for e in (-1.0 + i / 9.0 for i in range(19))]
    grin = st.get("grin", 0.0)
    if grin:
        cv.fill(m + [(x, z - grin * (1.0 - (x / mw) ** 2) ** 0.8) for x, z in m[::-1]], _mulc(deep, (0.80, 0.55, 0.60)))
        cv.fill(m[1:-1] + [(x, z - 0.70 * grin * (1.0 - (x / mw) ** 2) ** 0.7) for x, z in m[-2:0:-1]], (0.98, 0.97, 0.96))
    cv.brush(m, lambda f: 0.0004 + 0.0015 * math.sin(math.pi * f) ** 0.8, _mulc(deep, (0.75, 0.6, 0.65)))
    for e in (-1, 1):
        x, z = m[0] if e < 0 else m[-1]
        cv.brush([(x - e * 0.0008, z - 0.0004), (x + e * 0.0004, z + 0.0002), (x + e * 0.0011, z + 0.0012)], lambda f: 0.0010, deep, 0.8)
    cv.brush([(mw * 0.42 * e, mz - 0.0072 - 0.6 * grin - 0.0008 * (1 - e * e)) for e in (-1, -0.5, 0, 0.5, 1)],
             lambda f: 0.0014 * math.sin(math.pi * f), shade, 0.60)
    extra = st.get("extra")
    if extra == "freckles":
        for x, z, r in ((0.0310, 0.0800, 8), (0.0372, 0.0775, 7), (0.0440, 0.0805, 8), (0.0268, 0.0762, 6), (0.0405, 0.0828, 6)):
            for s in (1, -1):
                cv.fill(_oval(s * x + 0.0006, z, r * 1.1e-4, r * 0.9e-4, 10), deep, 0.50)
    elif extra == "spot":
        cv.fill(_oval(-0.0425, 0.0845, 0.0011, 0.0011, 12), INK, 0.85)
    elif extra == "plaster":
        x0, x1, z0, z1 = -0.0165, 0.0165, 0.0775, 0.0875
        c = 0.0028
        box = lambda g: [(x0 - g, z0 + c), (x0 + c, z0 - g), (x1 - c, z0 - g), (x1 + g, z0 + c), (x1 + g, z1 - c), (x1 - c, z1 + g), (x0 + c, z1 + g), (x0 - g, z1 - c)]
        cv.fill(box(0.0005), deep, 0.45)
        cv.fill(box(0.0), (0.97, 0.94, 0.90))
        cv.fill([(-0.0062, z0), (0.0062, z0), (0.0062, z1), (-0.0062, z1)], (0.86, 0.80, 0.76))
    tex = cv.texture("face")
    tex.setWrapU(SamplerState.WMClamp); tex.setWrapV(SamplerState.WMClamp)
    return tex


# ------------------------------------------------------------------------------------------ face surface
# chin to crown: z, half width, y of the widest point, front, back, roundness of the front half
_SLICES = ((0.0000, 0.00002, 0.0540, 0.05402, 0.05398, 2.0), (0.0008, 0.0110, 0.0500, 0.0680, 0.0380, 2.0),
           (0.0050, 0.0205, 0.0380, 0.0755, 0.0180, 2.0), (0.0130, 0.0310, 0.0200, 0.0785, -0.0060, 2.0),
           (0.0240, 0.0435, 0.0050, 0.0792, -0.0270, 2.0), (0.0370, 0.0555, -0.0040, 0.0805, -0.0450, 2.02),
           (0.0520, 0.0645, -0.0090, 0.0830, -0.0610, 2.06), (0.0690, 0.0712, -0.0110, 0.0855, -0.0760, 2.12),
           (0.0870, 0.0755, -0.0120, 0.0860, -0.0910, 2.16), (0.1060, 0.0774, -0.0120, 0.0850, -0.1040, 2.18),
           (0.1230, 0.0778, -0.0120, 0.0875, -0.1125, 2.12), (0.1400, 0.0774, -0.0120, 0.0890, -0.1133, 2.05),
           (0.1600, 0.0750, -0.0120, 0.0862, -0.1103, 2.0), (0.1800, 0.0692, -0.0120, 0.0786, -0.1026, 2.0),
           (0.2000, 0.0589, -0.0120, 0.0651, -0.0891, 2.0), (0.2170, 0.0443, -0.0120, 0.0460, -0.0700, 2.0),
           (0.2300, 0.0242, -0.0120, 0.0197, -0.0437, 2.0), (0.2350, 0.0010, -0.0120, -0.0105, -0.0135, 2.0))


def _slices(face, rows=50):
    """Rows of the head surface, smooth in every column."""
    cheek, jaw, chin, square = face
    knots = []
    for i, (z, w, yc, yf, yb, p) in enumerate(_SLICES):
        k = _sst(0.095, 0.045, z)
        w *= _lerp(cheek, jaw, k) if z < 0.14 else _lerp(cheek, 1.0, _sst(0.14, 0.17, z))
        w += 0.0035 * square * _g(z - 0.010, 0.012)
        z -= chin * _sst(0.060, 0.0, z)
        knots.append((float(i), z, w, yc, yf, yb, p))
    c, m, n = _Curve(knots), 6, len(knots) - 1
    tab = [c(i / m) for i in range(n * m + 1)]
    for _ in range(10):
        tab = [tab[0]] + [tuple((a + 2.0 * b + d) * 0.25 for a, b, d in zip(*tab[j - 1:j + 2])) for j in range(1, len(tab) - 1)] + [tab[-1]]
    out = []
    for j in range(rows + 1):
        t = j / rows * n * m
        i = min(len(tab) - 2, int(t))
        out.append(tuple(_lerp(a, b, t - i) for a, b in zip(tab[i], tab[i + 1])))
    return out


def _model_face(put, H, st):
    rows = _slices(st["face"])
    # columns: dense over the nose and the eyes, seam at the back of the head
    am = _curve1([(0.0, 0.0), (0.18, 0.13), (0.36, 0.40), (0.56, 0.80), (0.74, 1.45), (1.0, math.pi)])
    n = 58
    angs = [math.copysign(am(abs(2.0 * i / n - 1.0)), 2.0 * i / n - 1.0) for i in range(n + 1)]
    trig = [(math.sin(a), math.cos(a)) for a in angs]
    base, full, C, T = [], [], [], []
    for z, w, yc, yf, yb, pw in rows:
        br, fr, cr, tr = [], [], [], []
        eye_z = _g(z - EYE_Z - 0.002, 0.0150)
        cheek_z = _g(z - 0.0800, 0.0130)
        tip = _g(z - 0.0665, 0.0040 if z < 0.0665 else 0.0110)
        bridge = _sst(0.062, 0.070, z) * _sst(0.126, 0.090, z)
        lips = 0.0016 * _g(z - 0.0520, 0.0045) + 0.0016 * _g(z - 0.0412, 0.0040) - 0.0020 * _g(z - 0.0330, 0.0050)
        for s, c in trig:
            if c > 0.0:
                k = (abs(s) ** pw + c ** pw) ** (-1.0 / pw) if pw > 2.001 else 1.0
                x, y = w * k * s, yc + (yf - yc) * k * c
            else:
                x, y = w * s, yc + (yc - yb) * c
            ax, fw = abs(x), _sst(0.0, 0.5, c)
            d = -0.0030 * eye_z * _g(ax - 0.0330, 0.0170) + 0.0018 * cheek_z * _g(ax - 0.0390, 0.0170)
            br.append(Vec3(x, y, z))
            if fw > 0.0 and ax < 0.030:
                d += (0.0120 * tip * _g(x, 0.0062) + 0.0036 * bridge * _g(x, 0.0062) + lips * _g(x, 0.0130)) * fw
            fr.append(Vec3(x, y + d * fw, z))
            # vertex colours: blush, darker under the jaw and towards the back
            red = _g(ax - 0.0440, 0.0130) * _g(z - 0.0800, 0.0090) * fw + 0.45 * _g(ax, 0.010) * _g(z - 0.0690, 0.0070) * fw
            u = _sst(0.034, 0.0, z) * _sst(0.080, 0.030, y)
            q = 1.0 - 0.20 * u
            cr.append((q, q * (1.0 - 0.100 * red - 0.05 * u), q * (1.0 - 0.080 * red - 0.05 * u), 1.0))
            tr.append(_Paint.uv(x if c > 0.05 else math.copysign(0.09, s), z))
        base.append(br); full.append(fr); C.append(cr); T.append(tr)
    mid = lambda i, j: base[j][i] - Vec3(0, -0.01, 0.110)
    A, B = _normals(base, mid, False), _normals(full, mid, False)
    N = []
    for j, (ra, rb) in enumerate(zip(A, B)):
        w, nr = rows[j][1], []
        for i, (a, b) in enumerate(zip(ra, rb)):
            q = a * 0.34 + b * 0.22 + Vec3(trig[i][0] * 0.42, trig[i][1] * 0.52, -0.03) * _sst(0.0, 0.03, w)
            q.normalize()
            nr.append(q)
        nr[0] = nr[-1] = (nr[0] + nr[-1]) * 0.5
        N.append(nr)
    N[0] = [Vec3(0, 0.45, -0.89)] * (n + 1)
    put(_grid_np(full, N, C, False, "head", T), H, "face")


def _model_ears(put, H, st):
    """Simple drawn ear: a flat rounded shell with one soft hollow."""
    w = 0.0765 * st["face"][0]
    n = 20
    rows = ((0.001, 0.0056, 0.86), (0.30, 0.0056, 0.86), (0.52, 0.0068, 0.90), (0.70, 0.0092, 0.98), (0.86, 0.0086, 1.0),
            (0.97, 0.0052, 1.0), (1.00, 0.0010, 0.97), (0.84, -0.0060, 0.90))
    for sx in (1, -1):
        ear = H.attachNewNode("ear")
        ear.setPos(sx * (w - 0.0020), -0.0140, 0.0960)
        ear.setHpr(sx * 26.0, -10.0, sx * 6.0)
        P, C = [], []
        for f, h, k in rows:
            pr, cr = [], []
            for i in range(n):
                c, s = math.cos(TAU * i / n), math.sin(TAU * i / n)
                ry = 0.0125 * (1.0 - 0.30 * _sst(0.1, -1.0, s))
                pr.append(Vec3(sx * h, ry * c * f, (0.0225 if s > 0 else 0.0235) * s * f))
                cr.append(_mulc(GREY, (k, k * (0.86 + 0.14 * k), k * (0.84 + 0.16 * k))))
            P.append(pr); C.append(cr)
        N = _normals(P, lambda i, j: Vec3(sx if j < 6 else -sx * 0.2, P[j][i].y * 20 * (j > 4), P[j][i].z * 20 * (j > 4)), True)
        N = [[(q * 0.6 + Vec3(sx * 0.35, 0.1, 0.3)).normalized() for q in r] for r in N]
        put(_grid_np(P, N, C, True, "ear"), ear, "skin")


# ------------------------------------------------------------------------------------------ hair
_HC, _HR = Vec3(0.0, -0.012, 0.135), Vec3(0.0775, 0.1015, 0.1000)


def _hull(lon, lat, h=0.0):
    """Point h above the bare skull and the normal there; below the brows the hull hangs down almost straight."""
    a, b = _rad(lon), _rad(lat)
    sa, ca = math.sin(a), math.cos(a)
    if b >= 0.0:
        cl, sl = math.cos(b), math.sin(b)
        p = Vec3(_HC.x + _HR.x * cl * sa, _HC.y + _HR.y * cl * ca, _HC.z + _HR.z * sl)
        n = Vec3(cl * sa / _HR.x, cl * ca / _HR.y, sl / _HR.z)
    else:
        k = 1.0 - 0.08 * b * b
        p = Vec3(_HC.x + _HR.x * k * sa, _HC.y + _HR.y * k * ca, _HC.z + _HR.z * b)
        n = Vec3(sa / _HR.x, ca / _HR.y, 3.0 * b)
    n.normalize()
    return p + n * h, n


def _dir(lon, lat):
    a, b = _rad(lon), _rad(lat)
    return Vec3(math.cos(b) * math.sin(a), math.cos(b) * math.cos(a), math.sin(b))


class _Mane:
    """Collects the cap and the clumps of one hairstyle."""

    def __init__(self, put, H, hair, seed, tip=None):
        self.put, self.H, self.rnd = put, H, _Rng(seed)
        self.mid = hair
        self.lo = _mulc(hair, (0.52, 0.48, 0.56))
        self.hi = tip or _mixc(hair, (1.0, 0.92, 0.84, 1.0), 0.20)
        self.shine = _mixc(hair, (1.0, 0.97, 0.94, 1.0), 0.42)

    def cap(self, line, thick, side=None, rows=11):
        """Shell from the hairline (lon -> lat) to the crown; `side` colours a shaved part below lat 30."""
        ln = _curve1(line)
        n = 60
        P, C = [], []
        for j in range(rows + 1):
            pr, cr = [], []
            for i in range(n):
                lon = 360.0 * i / n
                h0 = ln(abs(lon - 360.0 if lon > 180.0 else lon))
                lat = min(89.9, h0 + (89.9 - h0) * (j / rows) ** 0.9)
                t = thick(lon, lat)
                pr.append(_hull(lon, lat, -0.0020 if j == 0 else t * _sst(-0.6, 2.2, j))[0])
                c = _mixc(self.lo, self.mid, 0.45 * _sst(h0, h0 + 50.0, lat))
                if side is not None:
                    c = _mixc(side, c, _sst(30.0, 36.0, lat))
                cr.append(_mixc(c, self.shine, 0.10 * _g(lat - 56.0, 7.0)))
            P.append(pr); C.append(cr)
        N = _normals(P, lambda i, j: P[j][i] - _HC, True)
        self.put(_grid_np(P, N, C, True, "cap"), self.H, "mane")

    def clump(self, a, b, w, h0=0.004, h1=0.010, bulge=0.004, flat=0.42, root=0.70, m=8, curl=0.0, tone=0.0, sharp=2.0, arc=False):
        """Tapered chunk from (lon, lat) a to b; h0 / h1 distance from the skull at root and tip, curl bends it sideways;
        arc takes the shortest way over the head (across the crown)."""
        pts, ups = [], []
        da, db = _dir(*a), _dir(*b)
        for k in range(m + 1):
            f = k / m
            lon = _lerp(a[0], b[0], f) + curl * math.sin(math.pi * f)
            lat = _lerp(a[1], b[1], f)
            if arc:
                d = da * (1.0 - f) + db * f
                lon, lat = math.degrees(math.atan2(d.x, d.y)), math.degrees(math.atan2(d.z, math.hypot(d.x, d.y)))
            p, n = _hull(lon, min(lat, 89.0), h0 + (h1 - h0) * f ** 1.6 + bulge * math.sin(math.pi * f ** 0.8))
            pts.append(p); ups.append(n)
        self._strand(pts, ups, w, flat, root, tone, sharp)

    def free(self, pts, up, w, flat=0.5, root=0.6, tone=0.0, sharp=2.0, m=8):
        """The same along free points (ponytail, loose ends)."""
        c = _Curve([(i / (len(pts) - 1),) + tuple(p) for i, p in enumerate(pts)])
        self._strand([Vec3(*c(k / m)) for k in range(m + 1)], [up] * (m + 1), w, flat, root, tone, sharp)

    RING = ((-1.0, -0.40), (-0.88, 0.28), (-0.50, 0.80), (0.0, 1.0), (0.50, 0.80), (0.88, 0.28), (1.0, -0.40), (0.0, -0.55))

    def _strand(self, pts, ups, w, flat, root, tone, sharp):
        m = len(pts) - 1
        P, N, C = [], [], []
        base = _mixc(self.mid, self.hi if tone > 0 else self.lo, abs(tone))
        for k in range(m + 1):
            f = k / m
            t = pts[min(m, k + 1)] - pts[max(0, k - 1)]
            t.normalize()
            n = ups[k] - t * ups[k].dot(t)
            n.normalize()
            b = t.cross(n)
            ww = w * (root + (1.0 - root) * _sst(0.0, 0.35, f)) * (1.0 - f ** sharp) + 0.0003
            hh = flat * ww + 0.0004
            lat = math.degrees(math.asin(max(-1.0, min(1.0, (pts[k].z - _HC.z) / 0.118))))
            glow = 0.60 * _g(lat - 48.0, 8.0) * _sst(0.0, 0.2, f)
            body = _mixc(_mixc(self.lo, base, _sst(0.0, 0.40, f)), self.hi, 0.55 * f * f)
            pr, nr, cr = [], [], []
            for bx, u in self.RING:
                pr.append(pts[k] + b * (ww * bx) + n * (hh * u))
                q = n * (0.9 if u > 0 else 0.35 if bx else -1.0) + b * (bx * 0.80) + t * (0.9 * f ** 3)
                q.normalize()
                nr.append(q)
                c = _mixc(body, self.shine, glow * (1.0 - 0.8 * abs(bx))) if u > 0 else _mixc(body, self.lo, 0.65)
                cr.append(c)
            P.append(pr); N.append(nr); C.append(cr)
        self.put(_grid_np(P, N, C, True, "clump"), self.H, "mane")


_FULL = ((0, 34), (30, 32), (46, 24), (58, 6), (66, -16), (76, -24), (85, -12), (94, -9), (103, -14), (114, -27), (134, -38), (180, -42))
_BAND = ((0, 23), (40, 21), (54, 8), (64, -14)) + _FULL[5:]
_BOB = ((0, 28), (28, 26), (44, 18), (56, 0), (66, -34), (80, -46), (180, -54))


def _hair_spiky(M, headband):
    M.cap(_BAND if headband else _FULL, lambda lon, lat: 0.0070 if lat > 24 else 0.0045)
    # below the band: sideburns and short ends round the back
    for s in (1, -1):
        for lon, la, w, h in ((61, -26, 0.0120, 0.003), (71, -38, 0.0125, 0.004), (82, -20, 0.0120, 0.008), (97, -14, 0.0140, 0.012),
                              (111, -28, 0.0170, 0.016), (128, -38, 0.0185, 0.020), (146, -46, 0.0185, 0.022), (164, -50, 0.0185, 0.022)):
            M.clump((s * lon, 13), (s * (lon + 5), la), w, h0=-0.003, h1=h, bulge=0.001, root=0.9, tone=0.12 if lon in (71, 111, 146) else -0.08)
    # above it: big spikes in three crowns, sweeping back
    for lon0, lat0, lon1, lat1, w, h in (
            (64, 50, 84, 13, 0.0280, 0.026), (94, 52, 112, 10, 0.0290, 0.034), (124, 50, 138, 14, 0.0300, 0.038), (156, 52, 164, 8, 0.0300, 0.036),
            (58, 72, 84, 34, 0.0290, 0.040), (104, 74, 122, 36, 0.0300, 0.050), (150, 72, 158, 34, 0.0310, 0.050),
            (40, 84, 74, 58, 0.0280, 0.044), (120, 86, 140, 58, 0.0290, 0.056)):
        for s in (1, -1):
            j = M.rnd(-6, 6)
            M.clump((s * lon0, lat0), (s * lon1 + j, lat1 + j * 0.5), w, h0=0.002, h1=h * M.rnd(0.9, 1.12), bulge=0.006, root=0.62, flat=0.46,
                    sharp=1.8, m=9, tone=M.rnd(-0.15, 0.30))
    M.clump((180, 60), (176, 18), 0.0300, h0=0.002, h1=0.040, bulge=0.006, root=0.7, sharp=1.8, tone=0.2)
    M.clump((176, 80), (188, 48), 0.0300, h0=0.002, h1=0.056, bulge=0.006, root=0.7, sharp=1.8)
    # fringe over the band
    for lon0, lon1, la, w, h in ((-54, -70, 8, 0.0215, 0.030), (-36, -47, 3, 0.0215, 0.024), (-15, -23, 12, 0.0220, 0.024),
                                 (5, 3, 1, 0.0205, 0.021), (24, 30, 10, 0.0215, 0.024), (44, 55, 4, 0.0215, 0.028)):
        M.clump((lon0 * 0.8, 72), (lon1, la), w, h0=0.004, h1=h, bulge=0.014, m=10, tone=0.18 if lon0 in (-36, 24) else 0.0, flat=0.46)


def _hair_swept(M, headband):
    M.cap(_FULL, lambda lon, lat: 0.0060)
    # pulled back to the tail
    for s in (1, -1):
        for lon, lat, w in ((66, 2, 0.0150), (76, -12, 0.0140), (90, 0, 0.0160), (104, -6, 0.0170), (122, -22, 0.0180), (144, -34, 0.0190), (62, 22, 0.0200), (68, 38, 0.0210)):
            M.clump((s * lon, lat), (s * 172, 26 + lat * 0.25), w, h0=0.002, h1=0.010, bulge=0.006, root=0.60, m=9, sharp=3.0, flat=0.34,
                    tone=0.15 if lon in (66, 90, 122, 68) else -0.1)
        M.clump((s * 58, 34), (s * 58, -52), 0.0125, h0=0.004, h1=0.007, bulge=0.005, m=10, curl=s * 3)       # lock in front of the ear
        M.clump((s * 66, 24), (s * 68, -34), 0.0110, h0=0.002, h1=0.005, bulge=0.002, tone=-0.2)
    # over the crown to the tail
    for k, lon in enumerate((-66, -46, -30, -14, 4, 22, 42, 62)):
        M.clump((lon, 44 + 0.10 * abs(lon - 4)), (180 - lon * 0.10, 36), 0.0215, h0=0.000, h1=0.010, bulge=0.011 + 0.005 * (k % 2), m=13, root=0.62, sharp=4.0, flat=0.38,
                arc=True, tone=0.14 if k % 2 else -0.08)
    # fringe from the parting on the left across the forehead
    for a, b, w, h, cu in (((-30, 40), (-25, 6), 0.0150, 0.007, 0), ((-25, 42), (8, 0), 0.0205, 0.009, 0), ((-21, 50), (30, -4), 0.0220, 0.012, 3),
                           ((-17, 59), (49, -5), 0.0230, 0.015, 5), ((-12, 68), (66, 4), 0.0240, 0.018, 6), ((-39, 47), (-50, -5), 0.0205, 0.010, -3),
                           ((-44, 60), (-68, 0), 0.0225, 0.013, -4)):
        M.clump(a, b, w, h0=-0.002, h1=h, bulge=0.006 + h, m=14, curl=cu, root=0.5, flat=0.38, tone=0.15 if w in (0.0205, 0.0230, 0.0150) else -0.05)
    # the tail: a swinging bundle that ends in three tips
    tie = _hull(180, 30, 0.012)[0]
    M.put(_ell(0.0150, 0.0110, 0.0150, 14, 8, (0.93, 0.93, 0.95, 1.0), "tie"), M.H, "mane", pos=tie, hpr=Vec3(0, 25, 0))
    for dx, dz, w, ln in ((0.000, 0.002, 0.0260, 1.0), (0.015, 0.0, 0.0220, 0.84), (-0.015, 0.0, 0.0220, 0.92), (0.004, -0.010, 0.0240, 0.74), (-0.006, 0.012, 0.0220, 0.80)):
        q = tie + Vec3(dx * 0.3, -0.004, dz * 0.5)
        M.free([q, q + Vec3(dx * 0.8, -0.028, 0.016 + dz), q + Vec3(dx * 1.7, -0.056 * ln, -0.008 * ln + dz), q + Vec3(dx * 1.8 + 0.004, -0.068 * ln, -0.060 * ln),
                q + Vec3(dx * 1.4 + 0.010, -0.080 * ln, -0.120 * ln)], Vec3(0, -0.9, 0.45), w, flat=0.55, root=0.55, sharp=2.2, tone=0.15 if dx == 0 else -0.05, m=11)


def _hair_quiff(M, headband):
    shaved = (0.30, 0.19, 0.12, 1.0)
    M.lo = _mixc(shaved, M.mid, 0.12)                              # dark roots
    M.cap(((0, 25), (28, 24), (44, 19), (57, 5), (66, -10), (75, -14), (85, -11), (94, -8), (103, -12), (114, -24), (134, -34), (180, -38)),
          lambda lon, lat: _lerp(0.0028, 0.0080, _sst(26, 40, lat)), side=shaved)
    # swept up from the forehead and over to one side
    for lon0, lat0, lon1, lat1, w, h in (
            (-47, 23, -70, 56, 0.0210, 0.030), (-31, 23, -38, 64, 0.0230, 0.044), (-14, 23, 2, 66, 0.0235, 0.056), (5, 23, 34, 62, 0.0240, 0.060),
            (24, 23, 60, 52, 0.0225, 0.050), (42, 24, 78, 38, 0.0205, 0.036),
            (-44, 48, -70, 74, 0.0250, 0.036), (-14, 46, 20, 82, 0.0270, 0.054), (18, 46, 70, 70, 0.0270, 0.052), (48, 46, 92, 50, 0.0250, 0.040),
            (-60, 66, -120, 70, 0.0270, 0.034), (10, 66, 120, 76, 0.0280, 0.046), (60, 62, 108, 56, 0.0270, 0.040)):
        M.clump((lon0, lat0), (lon1, lat1), w, h0=-0.004, h1=h, bulge=0.014, m=10, root=0.40, tone=M.rnd(-0.1, 0.35), sharp=1.8, flat=0.5)
    for lon, up, w, h in ((-39, 24, 0.0120, 0.020), (-23, 28, 0.0130, 0.026), (-5, 22, 0.0120, 0.026), (14, 30, 0.0140, 0.032), (33, 24, 0.0125, 0.026)):
        M.clump((lon, 20), (lon * 1.1 + 9, 20 + up), w, h0=-0.001, h1=h, bulge=0.006, m=7, root=0.55, tone=M.rnd(0.0, 0.4), sharp=1.7)
    side = _Mane(M.put, M.H, shaved, 5)
    side.lo = side.hi = side.shine = shaved
    for s in (1, -1):                                               # sideburns
        side.clump((s * 74, 10), (s * 74, -31), 0.0200, h0=-0.0022, h1=-0.0016, bulge=0.0, m=8, root=1.0, sharp=6.0, flat=0.24)
    # longer hair over the shaved sides and back
    for lon, lat1, w in ((74, 26, 0.0240), (98, 22, 0.0260), (124, 20, 0.0270), (150, 18, 0.0270), (-74, 26, 0.0240), (-98, 22, 0.0260), (-124, 20, 0.0270), (-150, 18, 0.0270), (180, 16, 0.0280)):
        M.clump((lon * 0.92, 74), (lon + M.rnd(-4, 8), lat1), w, h0=0.004, h1=0.018, bulge=0.012, m=9, root=0.60, tone=M.rnd(-0.1, 0.3), sharp=2.0)


def _hair_curtain(M, headband):
    M.cap(_BOB, lambda lon, lat: 0.0060)
    for s in (1, -1):
        for lon, la in ((75, -52), (93, -54), (112, -56), (131, -58), (150, -60), (169, -62)):             # darker layer underneath
            M.clump((s * lon, 66), (s * lon, la), 0.0230, h0=0.003, h1=0.004, bulge=0.004, m=9, tone=-0.6, sharp=3.0, flat=0.3)
        # long curtains: the front ones leave the middle parting, the others fan out from the crown
        for k, (a, b, w, cu) in enumerate((((160, 86), (157, -73), 0.0300, 0), ((124, 86), (132, -70), 0.0300, 0), ((88, 85), (107, -66), 0.0300, 0),
                                           ((50, 83), (84, -66), 0.0300, 3), ((9, 72), (65, -56), 0.0310, 8), ((3, 51), (42, -20), 0.0260, 7))):
            M.clump((s * a[0], a[1]), (s * b[0], b[1]), w, h0=0.000, h1=0.0080 + 0.0014 * k, bulge=0.0150 + 0.0016 * k, m=15, curl=s * cu, root=0.40,
                    tone=0.16 if k % 2 == 0 else -0.06, sharp=2.4, flat=0.36)
    M.clump((180, 86), (180, -76), 0.0290, h0=0.000, h1=0.012, bulge=0.017, m=15, root=0.42, tone=0.05, sharp=2.4, flat=0.38)


_HAIR = {"spiky": (_hair_spiky, 11), "swept": (_hair_swept, 19), "quiff": (_hair_quiff, 23), "curtain": (_hair_curtain, 31)}


def _model_band(put, H, col, stripe):
    n = 44
    dim = _col(col, 0.74)
    rows = ((-1.00, 0.0030, -70, dim), (-1.00, 0.0085, -45, dim), (-0.86, 0.0100, -12, col), (-0.24, 0.0106, 0, col), (-0.23, 0.0106, 0, stripe),
            (0.16, 0.0106, 0, stripe), (0.17, 0.0106, 0, col), (0.86, 0.0100, 12, col), (1.00, 0.0085, 45, dim), (1.00, 0.0030, 70, dim))
    P, N, C = [], [], []
    mid = lambda lon: 17.0 - 8.0 * 0.5 * (1.0 - math.cos(_rad(lon)))
    for v, h, tilt, c in rows:
        pr, nr = [], []
        for i in range(n):
            lon = 360.0 * i / n
            p, q = _hull(lon, mid(lon) + 7.4 * v, h)
            q = q * math.cos(_rad(tilt)) + Vec3(0, 0, math.sin(_rad(tilt)))
            q.normalize()
            pr.append(p); nr.append(q)
        P.append(pr); N.append(nr); C.append([c] * n)
    put(_grid_np(P, N, C, True, "band"), H, "band")
    k = _hull(180, mid(180), 0.014)[0]                             # knot and two tails at the back
    put(_ell(0.0100, 0.0070, 0.0110, 12, 8, col, "knot"), H, "band", pos=k)
    for s, dz, dy in ((1, -0.062, -0.040), (-1, -0.074, -0.032)):
        pts = [k] + [k + Vec3(s * x, dy * a - 0.004, dz * b) for x, a, b in ((0.009, 0.45, 0.25), (0.016, 0.85, 0.62), (0.022, 1.0, 1.0))]
        put(_tube(pts, [0.0050, 0.0090, 0.0105, 0.0095], 8, col, "tail", flat=0.18, up=Vec3(0, -1, 0)), H, "band")


# ------------------------------------------------------------------------------------------ assembly
def build_head(body, P, headband, style, scale):
    """Hang the head parts of `body` (a PlayerBody) under its head joint."""
    st = STYLES[style]
    look = body.head.attachNewNode("look")
    look.setScale(*scale)
    look.setZ(-0.005)
    skin, hair = _mulc(P["tone"], GREY), P["hair"]
    tex = boot.cached_texture("face_" + style, (skin, hair), lambda: _paint_face(st, skin, hair))
    for n in body._rigid(("face", style), look, lambda r: _model_face(body._put, r, st)):
        n.setTexture(tex)
    if style != "curtain":                                         # hidden under the hair
        for n in body._rigid(("ears", style), look, lambda r: _model_ears(body._put, r, st)):
            n.setShaderInput("u_shadow_on", 0.0)
    fn, seed = _HAIR[style]

    def wide(r):                                                    # hair follows the width of the cheeks
        n = r.attachNewNode("wide")
        n.setSx(st["face"][0])
        return n
    body._rigid(("hair", style, hair, bool(headband)), look, lambda r: fn(_Mane(body._put, wide(r), hair, seed), headband))
    if headband:
        stripe = P["shirt"] if _cdist(P["shirt"], headband) > 0.25 else P["accent"]
        body._rigid(("headband", headband, stripe), look, lambda r: _model_band(body._put, r, _col(headband), stripe))
