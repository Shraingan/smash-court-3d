"""Championship hall around the court: LED boards, stands, enclosure, roof, light rows, video cube and banners.

Everything that shares a material goes into one Batch, so the whole hall is about twenty Geoms.
Exports LOWER_STANDS / UPPER_STANDS (crowd.py seats people from the same specs), build_architecture() and
update_architecture()."""
import math

from panda3d.core import NodePath, PNMImage, TextNode, TextureStage, TransparencyAttrib

from .. import boot
from ..view import shaders as S
from .common import ALL_FACES, Batch, additive, shade, tex_from, unlit_fixed

# Stand specs shared with crowd.py (must match to the millimetre)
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

# albedos (the hall lights add up to about 1.8 outside the shadow map)
_BLACK = (0.020, 0.021, 0.034)
_CONCRETE = (0.068, 0.070, 0.106)
_CONCRETE_B = (0.054, 0.056, 0.088)
_NOSING = (0.150, 0.148, 0.200)
_DARK_STEEL = (0.075, 0.080, 0.112)
_STEEL = (0.17, 0.18, 0.23)
_CHROME = (0.46, 0.48, 0.55)
_SEAT = (0.100, 0.066, 0.170)
_SEAT_B = (0.084, 0.060, 0.150)
# emissive colours
_LILAC = (0.62, 0.50, 0.98)
_GOLD = (0.98, 0.80, 0.42)
_STEP = (0.52, 0.41, 0.26)
_WHITE = (0.97, 0.97, 1.0)
_LAMP = (1.0, 0.98, 0.94)

PAGE_HOLD = 9.0         # seconds every board message stays up
PAGE_FADE = 0.8


# ---------------------------------------------------------------- textures
def _mix(a, b, t):
    t = max(0.0, min(1.0, t))
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def _led_texture():
    """Seamless flowing gradient for every LED strip (indigo > violet > plum) with soft slanted light bands."""
    w, h = 256, 32
    img = PNMImage(w, h, 3)
    deep, violet, plum = (0.050, 0.055, 0.215), (0.205, 0.085, 0.430), (0.330, 0.075, 0.330)
    for y in range(h):
        fy = y / (h - 1)
        for x in range(w):
            a = 2 * math.pi * x / w
            c = _mix(deep, violet, 0.5 + 0.5 * math.sin(a + fy * 0.7))
            c = _mix(c, plum, max(0.0, math.sin(a * 2 + 1.3 - fy * 0.9)) ** 3 * 0.55)
            k = 1.0 + 0.55 * max(0.0, math.sin(a * 3 + 0.4 + fy * 1.6)) ** 14
            k *= 0.80 + 0.28 * math.sin(math.pi * (0.12 + 0.76 * fy))
            img.setXel(x, y, *(min(1.0, v * k) for v in c))
    return tex_from(img, "led_flow", repeat=True, aniso=16)


def _screen_texture():
    """Video screen backdrop: dark indigo, a violet glow and five feather rays."""
    w, h = 256, 128
    img = PNMImage(w, h, 3)
    for y in range(h):
        fy = 1 - y / (h - 1)
        for x in range(w):
            fx = x / (w - 1)
            dx, dy = (fx - 0.24) * 2.0, fy - 0.10
            c = _mix((0.018, 0.022, 0.085), (0.165, 0.065, 0.360), math.exp(-(dx * dx * 0.9 + (fy - 0.45) ** 2 * 3.0)))
            ang = math.degrees(math.atan2(dx, dy)) if dy > 0 else 180.0
            ray = max(0.0, 1 - abs((ang + 8.5) % 17.0 - 8.5) / 6.0) if abs(ang) < 42 else 0.0
            c = _mix(c, (0.36, 0.22, 0.66), ray * 0.20 * math.exp(-math.hypot(dx, dy) * 0.6))
            if fy < 0.05:
                c = _mix((0.62, 0.46, 0.22), (0.38, 0.22, 0.75), fx)
            img.setXel(x, y, *c)
    return tex_from(img, "screen_bg", aniso=8)


def _wall_texture():
    """One 4 m bay of acoustic wall, z = 5 to 16.6: vertical slats and a violet uplight scallop."""
    w, h = 128, 128
    img = PNMImage(w, h, 3)
    for y in range(h):
        fz = 1 - y / (h - 1)
        for x in range(w):
            fx = abs(x / w * 2 - 1)                 # 1 = the column, 0 = middle of the bay
            slat = 1.0 if x % 8 < 6 else 0.55
            up = max(0.0, fz - 0.24)
            spread = 0.20 + up * 1.1
            glow = math.exp(-(fx / spread) ** 2) * math.exp(-up * 3.2) * (1.0 if fz > 0.24 else 0.25)
            c = _mix((0.026, 0.029, 0.062), (0.200, 0.115, 0.430), glow)
            img.setXel(x, y, *(v * slat for v in c))
    return tex_from(img, "wall_bay", repeat=True, aniso=8)


def _glow_texture():
    size = 64
    img = PNMImage(size, size, 4)
    img.fill(1, 1, 1)
    for y in range(size):
        for x in range(size):
            r2 = (x * 2 / (size - 1) - 1) ** 2 + (y * 2 / (size - 1) - 1) ** 2
            img.setAlpha(x, y, max(0.0, (math.exp(-r2 * 16) * 0.6 + math.exp(-r2 * 4.0) * 0.4) * (1 - r2)))
    return tex_from(img, "lamp_glow")


# ---------------------------------------------------------------- shared material batches
class _Kit:
    """The batches and text groups every builder writes into."""

    def __init__(self, root, font):
        self.root, self.font = root, font
        self.concrete, self.seats, self.steel, self.chrome = Batch(), Batch(), Batch(), Batch()
        self.glass, self.wall, self.led, self.screen = Batch(), Batch(), Batch(), Batch()
        self.light = Batch()            # steady emissive colours
        self.trim = Batch()             # emissive trims that breathe slowly
        self.mark = Batch()             # emblems and other alpha-blended emissive shapes
        self.shaft, self.halo = Batch(), Batch()
        self.text = root.attachNewNode("arena_text")
        self.pages = [root.attachNewNode("arena_page_%d" % i) for i in (0, 1)]

    def word(self, grp, frame, text, x, z, size, max_w, col=_WHITE, y=-0.02):
        """Flat text centred on (x, z) in the local XZ plane of frame; shrinks to max_w, never cut."""
        tn = TextNode("arena_txt")
        tn.setText(text)
        tn.setTextColor(*col, 1.0)
        if self.font is not None:
            tn.setFont(self.font)
        np = NodePath(tn.generate())
        lo, hi = np.getTightBounds()
        sc = min(size, max_w / max(0.1, hi.x - lo.x))
        holder = grp.attachNewNode("word")
        holder.setMat(frame)
        np.reparentTo(holder)
        np.setScale(sc)
        np.setPos(x - (lo.x + hi.x) * 0.5 * sc, y, z - (lo.z + hi.z) * 0.5 * sc)
        return (hi.x - lo.x) * sc

    def finish(self):
        for b, name, gloss, spec in ((self.concrete, "concrete", 16.0, 0.05), (self.seats, "seats", 36.0, 0.16),
                                     (self.steel, "steel", 60.0, 0.30), (self.chrome, "chrome", 90.0, 0.60)):
            S.glossy(b.node(self.root, name), gloss, spec)
        S.unlit(self.wall.node(self.root, "walls", _wall_texture()))
        S.unlit(self.screen.node(self.root, "screens", _screen_texture()))
        S.unlit(self.light.node(self.root, "lights"))
        self.trim = _unlit(self.trim.node(self.root, "trims"))
        self.led = unlit_fixed(self.led.node(self.root, "led_faces", _led_texture()))
        glass = self.glass.node(self.root, "glass")
        glass.setTransparency(TransparencyAttrib.MAlpha)
        glass.setTwoSided(True)
        glass.setDepthWrite(False)
        glass.setBin("transparent", 12)
        S.glossy(glass, 110.0, 0.5)
        mark = _unlit(self.mark.node(self.root, "marks"))
        mark.setTransparency(TransparencyAttrib.MAlpha)
        mark.setDepthWrite(False)
        additive(self.shaft.node(self.root, "light_shafts"), 16)
        additive(self.halo.node(self.root, "lamp_halos", _glow_texture()), 18)
        for grp in (self.text, *self.pages):
            grp.flattenStrong()
            unlit_fixed(grp, blend=True)
            grp.setDepthWrite(False)
        self.pages[1].hide()


def _unlit(np):
    S.unlit(np)
    return np


# ---------------------------------------------------------------- 1. LED boards around the court
BOARD_H = 0.78
BOARD_Z = 0.08
# (position along the board, widest text, page 1, page 2). At both ends the words sit in the gaps between the line
# judges (x = +-2.55), the coach chairs and the cameras, so the main camera reads every one of them whole.
_END_MARKS = [(0.0, 3.3, "FEATHER CUP 2026", "极速羽球公开赛"), (-3.78, 1.55, "极速羽球", "SMASH OPEN"),
              (3.78, 1.55, "SMASH OPEN", "极速羽球")]
_SIDE_MARKS = [(5.5, 3.1, "极速羽球公开赛", "SMASH OPEN"), (1.1, 3.1, "SMASH OPEN", "FEATHER CUP 2026"),
               (-3.3, 3.1, "FEATHER CUP 2026", "紫曜中心球场")]


def _board(k, x, y, h, length, marks=(), emblems=(), flip=1):
    """One LED run facing local -Y, leaning back 8 degrees, with its glow on the carpet."""
    k.steel.at(x, y, 0, h=h)
    base = k.steel.frame
    k.steel.box((0, 0.05, 0.04), (length, 0.30, 0.08), _BLACK)
    n = max(1, round(length / 1.2))
    for i in range(n):                                     # rear struts
        k.steel.rod((length * ((i + 0.5) / n - 0.5), 0.34, 0.03), (length * ((i + 0.5) / n - 0.5), 0.16, 0.62), 0.018,
                    _STEEL, 4)
    for b in (k.steel, k.led, k.trim, k.light, k.mark):
        b.at(0, 0, BOARD_Z, p=-8, base=base)
    k.steel.box((0, 0.06, BOARD_H / 2), (length, 0.12, BOARD_H), _BLACK)
    k.led.panel(0, BOARD_H / 2, length - 0.03, BOARD_H - 0.05, _WHITE, -0.004,
                (0, 0, max(1, round(length / 5.6)), 1))
    k.trim.box((0, 0.02, BOARD_H + 0.008), (length, 0.05, 0.016), _LILAC)
    for i in range(1, n):                                  # cabinet joints
        k.light.panel(length * (i / n - 0.5), BOARD_H / 2, 0.008, BOARD_H - 0.05, (0.018, 0.015, 0.06), -0.006)
    for s, w, *pages in marks:
        for grp, text in zip(k.pages, pages):
            k.word(grp, k.led.frame, text, s * flip, BOARD_H * 0.49, 0.60, w, y=-0.014)
    for s in emblems:
        k.mark.emblem(s * flip, BOARD_H * 0.49, 0.50, (0.93, 0.86, 1.0, 0.95), (*_GOLD, 1.0), y=-0.012)
    k.shaft.at(x, y, 0, h=h)
    c = (0.36, 0.17, 0.72)
    e = length / 2
    for y0, y1, a0, a1 in ((-0.10, -0.55, 0.42, 0.13), (-0.55, -1.7, 0.13, 0.0)):
        k.shaft.poly([(-e, y1, -0.004), (e, y1, -0.004), (e, y0, -0.004), (-e, y0, -0.004)],
                     ((*c, a1), (*c, a1), (*c, a0), (*c, a0)), normal=(0, 0, 1))


def _build_boards(k):
    for y, h in ((9.6, 0.0), (-9.6, 180.0)):
        _board(k, 0, y, h, 13.1, _END_MARKS, (-2.02, 2.02))
    for x, h, flip in ((6.8, -90.0, -1), (-6.8, 90.0, 1)):
        _board(k, x, 0, h, 16.7, _SIDE_MARKS, (7.65, 3.3, -1.1, -5.5, -7.7), flip)
    for sx in (-1, 1):
        for sy in (-1, 1):
            a, b = sorted(((sx * 6.6, sy * 9.6), (sx * 6.8, sy * 8.4)), key=lambda p: math.atan2(p[1], p[0]),
                          reverse=True)
            h = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
            _board(k, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2, h, 1.16)


# ---------------------------------------------------------------- 2. stands
def _seats(k, spec, row_k):
    width, tread = spec["width"], spec["tread"]
    aisles = [a * width for a in spec["aisles"]]
    usable = width - 0.68
    n = max(1, int(usable / 0.56))
    cp, sp = math.cos(math.radians(-11)), math.sin(math.radians(-11))
    for r in range(spec["rows"]):
        y0, z0 = -r * tread, (r + 1) * spec["rise"]
        for c in range(n + 1):
            x = -usable / 2 + c * usable / n
            if any(abs(x - a) < 0.55 for a in aisles):
                continue
            col = shade(_SEAT if (r + c) % 3 else _SEAT_B, row_k(r))
            k.seats.box((x, y0 - 0.06, z0 + 0.225), (0.43, 0.35, 0.06), col, ("y", "z", "x", "-x"))
            # backrest: front, back and top, leaning back
            fy, fz = y0 - 0.215, z0 + 0.225
            ty, tz = fy + 0.42 * sp, fz + 0.42 * cp
            a, b = x - 0.21, x + 0.21
            back = shade(col, 1.15)
            k.seats.poly([(b, fy, fz), (a, fy, fz), (a, ty, tz), (b, ty, tz)], back)
            k.seats.poly([(a, fy - 0.05, fz), (b, fy - 0.05, fz), (b, ty - 0.05, tz), (a, ty - 0.05, tz)], col)
            k.seats.poly([(a, ty - 0.05, tz), (b, ty - 0.05, tz), (b, ty, tz), (a, ty, tz)], back)


def _stand(k, spec, upper):
    width, rows, rise, tread = spec["width"], spec["rows"], spec["rise"], spec["tread"]
    aisles = sorted(a * width for a in spec["aisles"])
    for b in (k.concrete, k.seats, k.steel, k.chrome, k.glass, k.light):
        b.at(*spec["pos"], h=spec["h"])

    def row_k(r):                                          # court light reaches the front rows first
        return (0.78 if upper else 1.18) - r * (0.05 if upper else 0.075)

    for r in range(rows):
        y, top, c = -r * tread, (r + 1) * rise, row_k(r)
        low = 0.0 if not upper else top - rise - 0.22
        k.concrete.box((0, y, (top + low) / 2), (width, tread + 0.03, top - low),
                       shade(_CONCRETE if r % 2 else _CONCRETE_B, c), ("y", "z", "x", "-x") + (("-z",) if upper else ()))
        k.concrete.box((0, y + tread / 2 - 0.012, top - 0.010), (width, 0.05, 0.028), shade(_NOSING, c), ("y", "z"))
        for sx in (-1, 1):
            cheek = (top + 0.42, (top + 0.42) / 2) if not upper else (rise + 0.55, top + 0.36 - (rise + 0.55) / 2)
            k.concrete.box((sx * (width / 2 + 0.14), y, cheek[1]), (0.28, tread + 0.04, cheek[0]), shade(_CONCRETE_B, c))
        for ax in aisles:
            k.concrete.box((ax, y + tread * 0.24, top - rise * 0.74), (1.04, tread * 0.52, rise * 0.52),
                           shade(_CONCRETE, c), ("y", "z"))
            k.light.box((ax, y + tread / 2 + 0.016, top - 0.014), (0.90, 0.012, 0.018), shade(_STEP, c), ("y", "z"))
    _seats(k, spec, row_k)

    # concourse deck behind the last row, with its rail
    back, top = -(rows - 0.5) * tread, rows * rise
    deep = 1.65 if not upper else 1.40
    if spec["name"] in ("east", "west"):
        deep = 5.2
    low = 0.0 if not upper else top - 0.4
    k.concrete.box((0, back - deep / 2, (top + low) / 2), (width + 0.4, deep, top - low), _CONCRETE_B,
                   ("z", "x", "-x", "y"))
    if not upper:
        k.chrome.box((0, back - 0.18, top + 0.78), (width, 0.04, 0.04), _CHROME)
        n = max(2, int(width / 2.4))
        for i in range(n + 1):
            k.steel.box((width * 0.48 * (2 * i / n - 1), back - 0.18, top + 0.39), (0.035, 0.035, 0.78), _STEEL,
                        ("x", "-x", "y", "-y"))

    # stair handrail down the middle of every aisle
    for ax in aisles:
        a = (ax, -tread * 0.9, 2 * rise + 0.86)
        b = (ax, -(rows - 1) * tread, rows * rise + 0.90)
        k.chrome.rod(a, b, 0.020, _CHROME)
        for r in range(1, rows, 2):
            y = -r * tread
            k.chrome.rod((ax, y, (r + 1) * rise), (ax, y, (r + 1) * rise + 0.90), 0.016, _CHROME, 5)

    # front balustrade: glass between slim posts, open at the lower aisles
    y, z0, z1 = tread / 2 - 0.03, (0.0 if upper else rise), (0.80 if upper else rise + 0.72)
    cuts = [-width / 2] + ([] if upper else [c for a in aisles for c in (a - 0.52, a + 0.52)]) + [width / 2]
    for x0, x1 in zip(cuts[::2], cuts[1::2]):
        mid, span = (x0 + x1) / 2, x1 - x0
        k.concrete.box((mid, y, z0 + 0.04), (span, 0.07, 0.08), _BLACK)
        k.glass.poly([(x1, y, z0 + 0.08), (x0, y, z0 + 0.08), (x0, y, z1), (x1, y, z1)],
                     [(0.20, 0.22, 0.36, a) for a in (0.30, 0.30, 0.12, 0.12)])
        k.chrome.box((mid, y, z1), (span + 0.03, 0.045, 0.035), _CHROME)
        n = max(1, int(span / 2.0))
        for i in range(n + 1):
            k.chrome.box((x0 + 0.04 + (span - 0.08) * i / n, y, (z0 + z1) / 2), (0.026, 0.040, z1 - z0), _CHROME,
                         ("x", "-x", "y", "-y"))


def _build_stands(k):
    for spec in LOWER_STANDS:
        _stand(k, spec, False)
    for spec in UPPER_STANDS:
        _stand(k, spec, True)
    # draped corner platforms close the pits between the straight and the diagonal lower stands
    k.concrete.at()
    k.light.at()
    for sx in (-1, 1):
        pts = [(sx * 9.0, 10.1), (sx * 13.4, 10.1), (sx * 9.0, 14.6)]
        if sx < 0:
            pts.reverse()
        k.concrete.poly([(x, y, 0.62) for x, y in pts], shade(_CONCRETE, 0.8))


# ---------------------------------------------------------------- 3. ribbon board, concourse and players' tunnels
# ring under the upper tier, clockwise from the north-west, so local -Y looks at the court
_RING = [(-12.6, 18.8), (12.6, 18.8), (17.5, 13.4), (17.5, -13.4), (12.6, -25.4), (-12.6, -25.4), (-17.5, -13.4),
         (-17.5, 13.4)]
_RIBBON = ["极速羽球公开赛", "SMASH OPEN 2026", "FEATHER CUP 2026", "CHAMPIONSHIP FINALS", "紫曜中心球场"]


def _build_ribbon(k):
    z = 4.80
    for i, (x0, y0) in enumerate(_RING):
        x1, y1 = _RING[(i + 1) % len(_RING)]
        length = math.hypot(x1 - x0, y1 - y0)
        h = math.degrees(math.atan2(y1 - y0, x1 - x0))
        for b in (k.steel, k.led, k.trim, k.light, k.mark, k.concrete):
            b.at((x0 + x1) / 2, (y0 + y1) / 2, 0, h=h)
        k.steel.box((0, 0.19, z), (length + 0.16, 0.36, 0.74), _BLACK, ALL_FACES)
        k.led.panel(0, z, length + 0.02, 0.62, shade(_WHITE, 0.86), -0.004, (0, 0, max(1, round(length / 6.5)), 1))
        k.trim.box((0, 0, z + 0.335), (length + 0.05, 0.03, 0.022), _LILAC, ("-y", "z", "-z"))
        k.trim.box((0, 0, z - 0.335), (length + 0.05, 0.03, 0.022), _LILAC, ("-y", "z", "-z"))
        n = max(1, round(length / 5.4))
        for j in range(n):
            s = length * ((j + 0.5) / n - 0.5)
            w = k.word(k.text, k.led.frame, _RIBBON[(i * 2 + j) % len(_RIBBON)], s, z, 0.42, length / n - 1.3,
                       (0.94, 0.90, 1.0))
            if n > 1 or w < length - 1.6:
                k.mark.emblem(s - w / 2 - 0.32, z, 0.40, (*_GOLD, 0.95), y=-0.014)

        # concourse wall behind it, washed from above; doorways light the side stands
        off = 4.65 if i in (3, 5) else 0.75
        k.concrete.box((0, off / 2, 4.42), (length + 0.4, off, 0.12), _CONCRETE_B, ("-z",))
        k.light.panel(0, 2.2, length + 0.8, 4.4, ((0.020, 0.021, 0.042), (0.088, 0.066, 0.170)), off)
        k.light.box((0, off - 0.05, 4.33), (length, 0.05, 0.03), (0.60, 0.46, 0.80), ("-y", "-z"))
        if i in (2, 6):
            for n, s in enumerate((-8.6, -2.9, 2.9, 8.6)):
                k.light.panel(s, 2.90, 1.70, 2.24, ((0.030, 0.028, 0.060), (0.215, 0.165, 0.330)), off - 0.02)
                k.light.panel(s, 3.90, 1.30, 0.05, _LAMP, off - 0.03)
                for e in (-0.88, 0.88):
                    k.light.panel(s + e, 2.90, 0.05, 2.24, shade(_LILAC, 0.8), off - 0.03)
                k.steel.box((s, off - 0.10, 4.10), (1.9, 0.12, 0.24), _BLACK)
                k.word(k.text, k.steel.frame, "%s%d 入口" % ("E" if i == 2 else "W", n + 1), s, 4.10, 0.20, 1.7,
                       y=off - 0.18)


def _build_tunnels(k):
    """Players' entrances beside the south ends of the side stands."""
    for sx in (-1, 1):
        for b in (k.steel, k.light, k.trim, k.led):
            b.at(sx * 9.2, -11.9, 0, h=-90 * sx)
        for s in (-1, 1):
            k.steel.box((s * 1.38, 1.9, 1.25), (0.16, 3.8, 2.5), _DARK_STEEL, ALL_FACES)
            k.trim.box((s * 1.24, -0.02, 1.2), (0.06, 0.05, 2.4), _LILAC)
        k.steel.box((0, 1.9, 2.72), (2.92, 3.8, 0.55), _DARK_STEEL, ALL_FACES)
        k.led.panel(0, 2.72, 2.88, 0.50, _WHITE, -0.02, (0, 0, 0.5, 1))
        k.word(k.text, k.led.frame, "球员通道 PLAYERS", 0, 2.72, 0.34, 2.5, y=-0.04)
        k.trim.box((0, -0.02, 2.42), (2.5, 0.05, 0.06), _LILAC)
        k.light.panel(0, 1.2, 2.6, 2.4, ((0.10, 0.07, 0.20), (0.40, 0.33, 0.56)), 3.6)
        for y in (0.9, 1.8, 2.7):
            k.light.box((0, y, 2.40), (1.9, 0.10, 0.02), _LAMP, ("-z", "-y"))


# ---------------------------------------------------------------- 4. enclosure and end screens
def _screen(k, x, y, z, h, w, hgt, title, pages, sub):
    """Video screen facing local -Y: emblem on the left, type on the right, second line alternating."""
    for b in (k.steel, k.screen, k.trim, k.mark):
        b.at(x, y, z, h=h)
    k.steel.box((0, 0.20, 0), (w + 0.24, 0.36, hgt + 0.24), _BLACK, ALL_FACES)
    k.screen.panel(0, 0, w, hgt, _WHITE, -0.004)
    k.trim.box((0, 0, hgt / 2 + 0.07), (w + 0.2, 0.03, 0.03), _LILAC, ("-y", "z", "-z"))
    k.mark.emblem(-w * 0.30, hgt * 0.02, hgt * 0.62, (0.90, 0.84, 1.0, 1.0), (*_GOLD, 1.0), y=-0.014)
    f, cx, tw = k.screen.frame, w * 0.165, w * 0.56
    k.word(k.text, f, title, cx, hgt * 0.20, hgt * 0.30, tw)
    for grp, text in zip(k.pages, pages):
        k.word(grp, f, text, cx, -hgt * 0.08, hgt * 0.20, tw, _GOLD)
    k.word(k.text, f, sub, cx, -hgt * 0.29, hgt * 0.105, tw, (0.72, 0.66, 0.92))


def _build_enclosure(k):
    z0, z1 = 5.0, 16.6
    for x, y, h, w in ((0, 25.2, 0, 47.6), (0, -31.0, 180, 47.6), (23.8, -2.9, -90, 56.2), (-23.8, -2.9, 90, 56.2)):
        for b in (k.wall, k.light, k.steel, k.trim):
            b.at(x, y, 0, h=h)
        n = round(w / 4)
        k.wall.panel(0, (z0 + z1) / 2, w, z1 - z0, _WHITE, 0, (0, 0, n, 1))
        k.light.panel(0, z0 / 2, w, z0, ((0.012, 0.013, 0.026), (0.030, 0.030, 0.060)))
        k.trim.box((0, -0.10, 7.72), (w, 0.10, 0.05), shade(_LILAC, 0.55), ("-y", "z"))
        for i in range(n + 1):                             # columns on the bay joints
            k.steel.box((w * (i / n - 0.5), -0.24, 10.8), (0.34, 0.42, 11.6), _DARK_STEEL, ("-y", "x", "-x"))
    _screen(k, 0, 24.0, 12.35, 0, 10.4, 4.1, "极速羽球公开赛", ("FEATHER CUP 2026", "SMASH OPEN 2026"),
            "CHAMPIONSHIP FINALS")
    _screen(k, 0, -29.8, 12.35, 180, 10.4, 4.1, "FEATHER CUP", ("紫曜中心球场", "SMASH OPEN 2026"), "CHAMPIONSHIP FINALS")
    k.steel.at()
    for y in (24.2, -30.0):
        for x in (-4.2, 0.0, 4.2):
            k.steel.rod((x, y, 14.3), (x, y, 15.4), 0.045, _STEEL)


# ---------------------------------------------------------------- 5. roof, light rows, cube, banners
def _truss(k, p0, p1, z, w=0.55, hgt=0.62, bay=1.6, col=_STEEL):
    """Triangular lattice girder: two lower chords, one upper chord, zig-zag webs."""
    length = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
    k.steel.at((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2, z, h=math.degrees(math.atan2(p1[1] - p0[1], p1[0] - p0[0])))
    e, dark = length / 2, shade(col, 0.72)
    for y, dz in ((-w / 2, 0), (w / 2, 0), (0, hgt)):
        k.steel.rod((-e, y, dz), (e, y, dz), 0.040, col, 5)
    n = max(2, round(length / bay))
    for i in range(n):
        x0, x1 = -e + length * i / n, -e + length * (i + 1) / n
        for y in (-w / 2, w / 2):
            k.steel.rod((x0, y, 0), ((x0 + x1) / 2, 0, hgt), 0.018, dark, 3)
            k.steel.rod(((x0 + x1) / 2, 0, hgt), (x1, y, 0), 0.018, dark, 3)
        k.steel.rod((x0, -w / 2, 0), (x1, w / 2, 0), 0.016, dark, 3)


def _lamp(k, x, y, z, roll, h, shaft):
    """1.7 m LED panel light: finned housing, four bright cells, halo and an optional shaft of light."""
    k.steel.at(x, y, z, h=h)
    base = k.steel.frame
    for b in (k.steel, k.light, k.halo):
        b.at(0, 0, 0, r=roll, base=base)
    k.steel.box((0, 0, 0.05), (0.70, 1.76, 0.12), _BLACK, ALL_FACES)
    k.steel.box((0, 0, 0.16), (0.50, 0.90, 0.10), _DARK_STEEL)
    for i in range(4):
        c = (i - 1.5) * 0.43
        k.light.poly([(-0.30, c + 0.195, -0.014), (0.30, c + 0.195, -0.014), (0.30, c - 0.195, -0.014),
                      (-0.30, c - 0.195, -0.014)], _LAMP)
    k.halo.poly([(-1.5, -2.1, -0.10), (1.5, -2.1, -0.10), (1.5, 2.1, -0.10), (-1.5, 2.1, -0.10)],
                (0.86, 0.84, 1.0, 0.55), normal=(0, 0, -1))
    if shaft:                                              # two crossed cards, bright at the lamp, soft at the rims
        k.shaft.at(x, y, z, h=h)
        lean, n = math.tan(math.radians(roll)) * 0.55, 8.6
        c = (0.70, 0.68, 1.0)
        for ax, half0, half1 in ((0, 0.30, 1.25), (1, 0.80, 1.75)):
            def pt(s, depth):
                half = half0 + (half1 - half0) * depth
                off = -lean * n * depth
                return (off + s * half, 0, -n * depth) if ax == 0 else (off, s * half, -n * depth)
            for d0, d1, a0, a1 in ((0.0, 0.35, 0.085, 0.040), (0.35, 1.0, 0.040, 0.0)):
                for s in (-1, 1):
                    k.shaft.poly([pt(s, d1), pt(0, d1), pt(0, d0), pt(s, d0)],
                                 ((*c, 0), (*c, a1), (*c, a0), (*c, 0)), normal=(0, 0, 1))


def _build_roof(k):
    k.light.at()
    ceil, mid = (0.014, 0.016, 0.034), (0.034, 0.034, 0.070)
    xs, ys = (-24, -12, 0, 12, 24), (-31.2, -18, -6, 6, 18, 25.4)
    for x0, x1 in zip(xs, xs[1:]):                         # ceiling, a touch lighter over the court
        for y0, y1 in zip(ys, ys[1:]):
            q = [(x0, y1), (x1, y1), (x1, y0), (x0, y0)]
            k.light.poly([(x, y, 16.6) for x, y in q],
                         [_mix(mid, ceil, math.hypot(x, y) / 20.0) for x, y in q], normal=(0, 0, -1))
    for y in (-27.0, -20.0, -13.0, -6.5, 0.0, 6.5, 13.0, 20.0):
        _truss(k, (-23.6, y), (23.6, y), 15.3, 0.7, 0.9, 2.4)
    for x in (-15.0, 15.0):
        _truss(k, (x, -30.8), (x, 25.0), 15.2, 0.6, 0.8, 2.6)

    # light rows beside the sidelines and beyond the baselines, never above the court itself
    for sx in (-1, 1):
        _truss(k, (sx * 5.9, -11.4), (sx * 5.9, 11.4), 13.15)
        for i in range(8):
            _lamp(k, sx * 5.7, -9.1 + 2.6 * i, 12.95, sx * 24.0, 0, i in (1, 3, 4, 6))
    for sy in (-1, 1):
        _truss(k, (-6.4, sy * 11.9), (6.4, sy * 11.9), 13.15)
        for i in range(5):
            _lamp(k, -4.4 + 2.2 * i, sy * 11.7, 12.95, 26.0, 90 * sy, False)
    k.steel.at()
    for x in (-5.9, 5.9):
        for y in (-11.0, -6.5, 0.0, 6.5, 11.0):
            k.steel.rod((x, y, 13.75), (x, y, 15.4), 0.022, _STEEL, 4)

    # long cloth banners along the side stands and beside the end screen
    cloths = (((0.150, 0.080, 0.330), (0.055, 0.036, 0.150)), ((0.060, 0.080, 0.270), (0.030, 0.036, 0.125)))
    places = [(sx * 12.9, y, -90 * sx) for sx in (-1, 1) for y in (-10.4, -5.2, 0.0, 5.2, 10.4)]
    places += [(x, 22.6, 0) for x in (-10.9, -8.6, 8.6, 10.9)]
    for i, (x, y, h) in enumerate(places):
        top, low = cloths[i % 2]
        for b in (k.light, k.steel, k.mark):
            b.at(x, y, 12.75, h=h)
        k.light.panel(0, 0.0, 1.5, 3.4, (low, top))
        k.light.panel(0, 0.0, 1.5, 3.4, (low, top), 0.02)
        k.light.poly([(0.75, 0.02, -1.7), (-0.75, 0.02, -1.7), (-0.75, 0.02, 1.7), (0.75, 0.02, 1.7)], low)
        for z in (1.72, -1.72):
            k.steel.box((0, 0.01, z), (1.62, 0.05, 0.05), _STEEL)
        k.mark.emblem(0, 0.55, 1.15, (0.80, 0.74, 0.96, 0.9), (*_GOLD, 0.9), y=-0.012)
        k.light.panel(0, -1.38, 1.0, 0.035, shade(_GOLD, 0.7), -0.010)
        k.word(k.text, k.light.frame, "2026", 0, -0.80, 0.52, 1.1, (0.80, 0.74, 0.96), y=-0.014)
        for s in (-0.6, 0.6):
            k.steel.rod((s, 0.01, 1.72), (s, 0.01, 2.7), 0.010, _STEEL, 3)


def _build_cube(k):
    """Four-sided video cube over the net, with a ribbon ring below and an emblem on its underside."""
    z, w, hgt = 13.15, 4.7, 2.3
    k.steel.at(0, 0, z)
    k.steel.box((0, 0, 0), (w - 0.1, w - 0.1, hgt + 0.3), _BLACK, ALL_FACES)
    for sx in (-1, 1):
        for sy in (-1, 1):
            k.steel.box((sx * (w / 2 - 0.02), sy * (w / 2 - 0.02), -0.1), (0.22, 0.22, hgt + 0.6), _DARK_STEEL, ALL_FACES)
            k.steel.rod((sx * 1.7, sy * 1.7, 1.25), (sx * 1.7, sy * 1.7, 2.3), 0.035, _STEEL)
    for i, h in enumerate((0, 90, 180, 270)):
        a = math.radians(h)
        x, y = math.sin(a) * w / 2, -math.cos(a) * w / 2
        _screen(k, x, y, z + 0.05, h, w - 0.36, hgt - 0.1, "极速羽球公开赛", ("FEATHER CUP 2026", "CHAMPIONSHIP FINALS"),
                "紫曜中心球场")
        k.led.at(x, y, z - 1.42, h=h)
        k.steel.at(x, y, z - 1.42, h=h)
        k.steel.box((0, 0.13, 0), (w + 0.1, 0.22, 0.36), _BLACK, ALL_FACES)
        k.led.panel(0, 0, w, 0.30, _WHITE, 0.012, (0, 0, 1, 1))
        k.word(k.text, k.led.frame, "SMASH OPEN 2026", 0, 0, 0.24, 3.4, y=-0.004)
    for b in (k.light, k.mark):
        b.at(0, 0, z - 1.36, p=90)
    k.light.panel(0, 0, w - 0.5, w - 0.5, ((0.040, 0.030, 0.105), (0.085, 0.050, 0.200)))
    k.mark.emblem(0, 0, 2.4, (0.62, 0.52, 0.86, 0.9), (*_GOLD, 0.9), y=-0.02)


# ---------------------------------------------------------------- public
def build_architecture(root, font=None):
    """Build the hall under root. Returns the state for update_architecture()."""
    arch = boot.cached("hall", font and font.getName(), lambda: _model_hall(font))
    arch.reparentTo(root)
    return dict(root=arch, trim=arch.find("trims"), led=arch.find("led_faces"),
                pages=[arch.find("arena_page_%d" % i) for i in (0, 1)], stage=TextureStage.getDefault(), time=0.0, fade=1.0)


def _model_hall(font):
    arch = NodePath("arena_architecture")
    k = _Kit(arch, font)
    _build_boards(k)
    _build_stands(k)
    _build_ribbon(k)
    _build_tunnels(k)
    _build_enclosure(k)
    _build_roof(k)
    _build_cube(k)
    k.finish()
    return arch


def update_architecture(state, dt):
    """Let the LED gradient drift, cross-fade the board messages and breathe the trims."""
    if not state:
        return
    t = state["time"] = state["time"] + dt
    state["led"].setTexOffset(state["stage"], t * 0.012 % 1.0, 0)
    k = 0.92 + 0.08 * math.sin(t * 1.3)
    state["trim"].setColorScale(k, k, k, 1)
    page, into = int(t // PAGE_HOLD) % 2, t % PAGE_HOLD
    fade = min(1.0, into / PAGE_FADE) if t >= PAGE_HOLD else 1.0
    if fade != state["fade"] or fade < 1.0:
        state["fade"] = fade
        for i, np in enumerate(state["pages"]):            # old message out during the first half, new one in after it
            a = max(0.0, 2 * fade - 1) if i == page else max(0.0, 1 - 2 * fade)
            np.show() if a > 0 else np.hide()
            np.setColorScale(1, 1, 1, a)
