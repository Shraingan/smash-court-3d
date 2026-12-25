"""The badminton player's body: joint skeleton plus procedurally modelled skin, kit, hair and racket.

Animation lives in anim/ and only touches the joint nodes (hips, spine, chest, neck, head, sh, el, wr,
thigh, shin, foot); joint names and offsets are the contract between the two.

Two kinds of geometry hang on that skeleton:
  rigid   hands, shoes, head, hair, bands: flattened to one Geom per joint and material
  soft    limbs, neck, jersey, shorts: skinned across the joints with half-way bones (_Bend), so
          knees, elbows, hips and shoulders bend without seams.  A cull callback refreshes the bones
          once per rendered frame, only for players that are on screen.
Shapes are modelled once and shared by all players; kit prints are painted into one texture each."""
import math
from panda3d.core import (
    CallbackNode, ClockObject, NodePath, OmniBoundingVolume, PythonCallbackObject, UserVertexTransform, Mat4, Vec3)
from . import racket as RK
from .. import boot
from ..view import shaders as _S
from ..anim.skeleton import FORE, HIP_H, SHIN, SHOULDER, THIGH, UPPER
from .surface import (
    GUM_SOLE, HAIR, SHORTS, SKIN, SOCK, TAU, _Bend, _Canvas, _Curve, _MATS, _PSurf, _Prof, _Rng, _Skull, _Soft, _cdist,
    _col, _curve1, _ell, _g, _grid_np, _lerp, _lum, _mixc, _mulc, _normals, _span, _sst, _tube, _wrap_pi)

LHAND_H = -90.0
NEUTRAL = (0.93, 0.93, 0.93, 1.0)       # skin is modelled in grey tints; each player's tone is a colour scale
WARMTH = (1.15, 1.02, 0.91)             # the hall light is cold: keeps skin from turning grey
HIP = Vec3(0.092, 0.0, -0.06)
ARM_BIND = Vec3(math.sin(math.radians(35)), 0.0, -math.cos(math.radians(35)))   # sleeves are cut for a raised arm
# number: (name on the back, hair style, head scale x / y / z)
LOOKS = {
    "1": ("YUFENG", "crop", (1.0, 1.0, 1.0)),
    "2": ("LINGXI", "swept", (0.97, 1.0, 1.02)),
    "8": ("KESTREL", "quiff", (1.03, 1.0, 0.99)),
    "5": ("VORTA", "curtain", (0.98, 0.99, 1.015)),
}
_CACHE = {}


def _tint(c):
    return (c[0] * WARMTH[0] / NEUTRAL[0], c[1] * WARMTH[1] / NEUTRAL[1], c[2] * WARMTH[2] / NEUTRAL[2], 1.0)


class PlayerBody:
    def __init__(self, parent, name, shirt, accent, hair=HAIR, number="1", headband=None,
                 skin=SKIN, racket_variant="navy", light=False):
        """light=True builds only the skeleton and racket (used to measure contact points)."""
        self.name = name
        self.root = parent.attachNewNode(name)
        self.shirt = shirt
        self.accent = accent
        self._build(shirt, accent, hair, number, headband, skin, racket_variant, light)

    # ------------------------------------------------------------ build
    def _build(self, shirt, accent, hair, number, headband, skin, racket_variant="navy", light=False):
        r = self.root
        # ---- skeleton (names / offsets are part of the animation contract) ----
        self.hips = r.attachNewNode("hips"); self.hips.setZ(HIP_H)
        self.thigh = {}; self.shin = {}; self.foot = {}
        for side, sx in (("R", 1), ("L", -1)):
            th = self.hips.attachNewNode("thigh" + side); th.setPos(sx * HIP.x, HIP.y, HIP.z)
            kn = th.attachNewNode("knee" + side); kn.setZ(-THIGH)
            an = kn.attachNewNode("ankle" + side); an.setZ(-SHIN)
            ft = an.attachNewNode("foot" + side)
            self.thigh[side] = th; self.shin[side] = kn; self.foot[side] = ft
        self.spine = self.hips.attachNewNode("spine"); self.spine.setZ(0.09)
        self.chest = self.spine.attachNewNode("chest"); self.chest.setZ(0.22)
        self.neck = self.chest.attachNewNode("neck"); self.neck.setZ(0.25)
        self.head = self.neck.attachNewNode("head"); self.head.setZ(0.065)
        self.sh = {}; self.el = {}; self.wr = {}
        for side, sx in (("R", 1), ("L", -1)):
            s = self.chest.attachNewNode("shoulder" + side); s.setPos(sx * SHOULDER.x, 0, SHOULDER.z)
            e = s.attachNewNode("elbow" + side); e.setZ(-UPPER)
            w = e.attachNewNode("wrist" + side); w.setZ(-FORE)
            self.sh[side] = s; self.el[side] = e; self.wr[side] = w

        try:
            rk, sweet = RK.make_racket(accent=accent, variant=racket_variant)
        except TypeError:
            rk, sweet = RK.make_racket(accent=accent)
        rk.reparentTo(self.wr["R"]); rk.setZ(-0.035)
        self.racket = rk
        self.sweet = sweet
        self.held = self.wr["L"].attachNewNode("held"); self.held.setZ(-0.10)
        if light:
            return

        # ---- palette ----
        white = (0.97, 0.97, 0.98, 1.0)
        P = dict(
            shirt=_col(shirt), accent=_col(accent), skin=NEUTRAL, tone=_mulc(_tint(skin), NEUTRAL), hair=_col(hair),
            shirt_dark=_col(shirt, 0.60), shirt_deep=_col(shirt, 0.36), white=white,
            acc2=_col(accent) if _cdist(accent, white) > 0.25 else _col(shirt),
            num=(1.0, 1.0, 1.0, 1.0) if _lum(shirt) < 0.76 else (0.12, 0.14, 0.18, 1.0),
        )
        self._tone = _tint(skin)
        self._build_bones()
        self._build_kit(P, number)
        self._build_limbs(P)
        self._build_head(P, headband, number)

    def _build_bones(self):
        """Half-way bones of every joint that is skinned over, refreshed from the cull traversal."""
        self._still = UserVertexTransform("still")
        self._still.setMatrix(Mat4.identMat())
        self._bend = {"chest": _Bend(self.chest, (0, 0, 0.22)), "spine": _Bend(self.spine, (0, 0, 0.09)),
                      "head": _Bend(self.head, (0, 0, 0.065))}
        self._lift = {}
        for side, sx in (("R", 1), ("L", -1)):
            self._bend.update({
                "sh" + side: _Bend(self.sh[side], (sx * SHOULDER.x, 0, SHOULDER.z), (sx * ARM_BIND.x, 0, ARM_BIND.z)),
                "el" + side: _Bend(self.el[side], (0, 0, -UPPER)),
                "wr" + side: _Bend(self.wr[side], (0, 0, -FORE), (0, 0, -1)),
                "hip" + side: _Bend(self.thigh[side], (sx * HIP.x, HIP.y, HIP.z), turned=True),
                "knee" + side: _Bend(self.shin[side], (0, 0, -THIGH)),
                "foot" + side: _Bend(self.foot[side], (0, 0, -SHIN), turned=True),
            })
            self._lift[side] = UserVertexTransform("lift")
        self._frame = -1
        cb = CallbackNode("bones")
        cb.setCullCallback(PythonCallbackObject(self._update_bones))
        cb.setBounds(OmniBoundingVolume())
        cb.setFinal(True)
        self.root.attachNewNode(cb, -100)
        self._update_bones()

    def _update_bones(self, _data=None):
        frame = ClockObject.getGlobalClock().getFrameCount()
        if _data is not None and frame == self._frame:
            return                                   # the shadow camera already did it
        self._frame = frame
        for b in self._bend.values():
            b.update()
        # a raised thigh pushes the front of the jersey hem up and forward
        for side, sx in (("R", 1), ("L", -1)):
            d = self.thigh[side].getQuat().xform(Vec3(0, 0, -1))
            k = max(0.0, d.y - 0.15)
            self._lift[side].setMatrix(Mat4.translateMat(0.0, 0.050 * k, 0.085 * k))

    # ---- shared shapes
    def _rigid(self, key, joint, build):
        """Attach the rigid part `key`; build(root) models it the first time only."""
        tpl = _CACHE.get(key)
        if tpl is None:
            tpl = _CACHE[key] = boot.cached("body_" + (key if isinstance(key, str) else key[0]), key,
                                            lambda: self._model_rigid(build))
        for n in tpl.getChildren():
            c = n.copyTo(joint)
            if n.getName() == "geo_skin":
                c.setColorScale(self._tone)

    def _model_rigid(self, build):
        tpl = self._tpl = NodePath("tpl")
        build(tpl)
        for n in tpl.getChildren():
            if n.getName().startswith("geo_"):
                n.flattenStrong()
            else:
                n.removeNode()
        return tpl

    def _put(self, np, joint, mat, pos=None, hpr=None):
        """Place a mesh under `joint` (inside the template being built) and batch it by material."""
        np.reparentTo(joint)
        if pos is not None:
            np.setPos(pos)
        if hpr is not None:
            np.setHpr(hpr)
        g = self._tpl.find("geo_" + mat)
        if g.isEmpty():
            g = self._tpl.attachNewNode("geo_" + mat)
            _S.glossy(g, *_MATS[mat])
        np.wrtReparentTo(g)
        return np

    def _soft(self, key, joint, mat, bones, build, tex=None, reach=0.55):
        """Attach the skinned part `key`; build(soft) models it the first time only."""
        s = _CACHE.get(key)
        if s is None:
            def model():
                soft = _Soft()
                build(soft)
                return soft.store()
            s = _CACHE[key] = _Soft.load(boot.cached("soft_" + (key if isinstance(key, str) else key[0]), key, model))
        np = joint.attachNewNode("geo_" + mat)
        s.node(mat, [self._still] + bones, reach).reparentTo(np)
        _S.glossy(np, *_MATS[mat])
        if mat == "skin":
            np.setColorScale(self._tone)
        if tex is not None:
            np.setTexture(tex)
        return np

    # ------------------------------------------------------------ jersey & shorts
    def _build_kit(self, P, number):
        tex = boot.cached_texture("kit_" + number, sorted(P.items()), lambda: self._paint_kit(P, number))
        B = self._bend
        self._soft("belly", self.spine, "jersey", [B["chest"].half, B["spine"].back, self._lift["R"], self._lift["L"]],
                   lambda s: self._model_jersey(s, "belly"), tex)
        self._soft("chest", self.chest, "jersey", [B["chest"].back], lambda s: self._model_jersey(s, "chest"), tex)
        for side, sx in (("R", 1), ("L", -1)):
            b = B["sh" + side]
            self._soft("sleeve" + side, self.chest, "jersey", [b.half, b.full],
                       lambda s, sx=sx: self._model_sleeve(s, sx), tex)
        self._soft("shorts", self.hips, "shorts",
                   [B["hipR"].half, B["hipR"].full, B["hipL"].half, B["hipL"].full], self._model_shorts, tex)
        self._rigid(("collar", P["accent"], P["shirt_deep"]), self.chest, lambda r: self._model_collar(r, P))
        # the printed number is part of the kit texture; the node stays for whoever looks it up
        self._num = self.chest.attachNewNode("num")

    # kit texture: jersey body on top, sleeves and shorts below (1024 x 1024 px)
    @staticmethod
    def _uv_body(a, z):
        return a / TAU, 1.0 - (0.515 - z) / 0.635 * 0.625

    @staticmethod
    def _uv_sleeve(a, s):
        return (a + math.pi) / TAU * 0.5, 1.0 - (648.0 + (s + 0.085) / 0.25 * 176.0) / 1024.0

    @staticmethod
    def _uv_leg(a, z):
        return 0.5 + (a + math.pi) / TAU * 0.5, 1.0 - (648.0 + (0.05 - z) / 0.30 * 368.0) / 1024.0

    def _paint_kit(self, P, number):
        shirt, dark, deep, acc = P["shirt"], P["shirt_dark"], P["shirt_deep"], P["accent"]
        lite = _mixc(shirt, (1, 1, 1, 1), 0.16)
        cv = _Canvas(1024, 1024, shirt)

        def px(a, z):
            u, v = self._uv_body(a, z)
            return u * 1024.0, (1.0 - v) * 1024.0

        # body: the colour deepens towards the hem
        cv.shade(330, 640, deep, 0.0, 0.62)
        # feather blades sweeping up from the hem, front and back
        for mid in (0.25, 0.75):
            for i, (col, al) in enumerate(((dark, 0.75), (lite, 0.55), (dark, 0.60), (lite, 0.40), (deep, 0.55), (acc, 0.95))):
                x0 = mid - 0.205 + 0.050 * i
                w = 0.050 if i < 5 else 0.007
                tip = 0.19 + 0.030 * i
                lf, rt = [], []
                for k in range(15):
                    f = k / 14.0
                    z = _lerp(-0.12, tip, f)
                    bend = 0.030 * f + 0.095 * f * f
                    lf.append(((x0 + bend) * 1024.0, px(0, z)[1]))
                    rt.append(((x0 + bend + w * (1.0 - f) ** 0.7) * 1024.0, px(0, z)[1]))
                cv.poly([lf + rt[::-1]], col, al)
        # dark side panels with an accent edge, waisted
        for c in (0.0, 0.5, 1.0):
            hw = _curve1([(-0.13, 0.062), (0.04, 0.036), (0.18, 0.033), (0.30, 0.044), (0.40, 0.060)])
            zs = [_lerp(-0.13, 0.40, k / 20.0) for k in range(21)]
            for col, grow in ((acc, 0.0055), (deep, 0.0)):
                lf = [((c - hw(z) - grow) * 1024.0, px(0, z)[1]) for z in zs]
                rt = [((c + hw(z) + grow) * 1024.0, px(0, z)[1]) for z in zs]
                cv.poly([lf + rt[::-1]], col)
        # hem
        y = px(0, -0.103)[1]
        cv.poly([[(0, y), (1024, y), (1024, 640), (0, 640)]], deep)
        cv.poly([[(0, y - 5), (1024, y - 5), (1024, y - 1), (0, y - 1)]], acc)
        # chest: little shuttle-feather emblem and number
        ex, ey = px(math.pi / 2 - 0.52, 0.375)
        for k in (-1, 0, 1):
            cv.poly([[(ex + k * 3, ey + 17), (ex + k * 13 - 5, ey - 13 + abs(k) * 4), (ex + k * 15, ey - 19 + abs(k) * 5),
                      (ex + k * 13 + 5, ey - 13 + abs(k) * 4)]], acc)
        cv.poly([[(ex - 6, ey + 19), (ex + 6, ey + 19), (ex + 4, ey + 25), (ex - 4, ey + 25)]], P["num"])
        nx, ny = px(math.pi / 2 + 0.52, 0.375)
        cv.number(number, nx, ny - 22, 46, P["num"])
        # back: name and number
        cx, ny = px(1.5 * math.pi, 0.345)
        name = LOOKS.get(number, ("",))[0]
        if name:
            cv.text(name, cx, px(0, 0.372)[1], 40, P["num"])
        cv.number(number, cx, ny, 205, P["num"], deep, 6.0)

        # sleeves: solid shoulder, darker towards the cuff, slanted accent flash
        cv.shade(700, 832, deep, 0.0, 0.70, 0, 512)
        cv.poly([[(120, 800), (250, 716), (286, 716), (180, 800)]], dark, 0.8)
        cv.poly([[(188, 800), (294, 716), (302, 716), (200, 800)]], acc)
        cv.poly([[(0, 803), (512, 803), (512, 840), (0, 840)]], deep)
        cv.poly([[(0, 798), (512, 798), (512, 803), (0, 803)]], acc)

        # shorts
        fab = _mixc(SHORTS, P["shirt"], 0.06)
        cv.poly([[(512, 640), (1024, 640), (1024, 1024), (512, 1024)]], fab)
        cv.poly([[(0, 840), (512, 840), (512, 1024), (0, 1024)]], fab)
        u = 768.0                                   # outer side of the leg
        cv.poly([[(u - 40, 640), (u + 24, 640), (u + 64, 1010), (u - 8, 1010)]], P["shirt"])
        cv.poly([[(u + 24, 640), (u + 31, 640), (u + 72, 1010), (u + 64, 1010)]], P["accent"])
        cv.poly([[(512, 1000), (1024, 1000), (1024, 1024), (512, 1024)]], _col(fab, 0.65))
        return cv.texture("kit_" + number)

    # ---- cloth folds: (angle, height, tilt, width, length, depth); mirrored left / right where useful
    FOLDS = [(a if m > 0 else math.pi - a, z, t * m, w, l, d) for m in (1, -1) for a, z, t, w, l, d in (
        (0.62, 0.330, 0.90, 0.016, 0.070, 0.0042), (0.40, 0.255, 0.60, 0.018, 0.090, 0.0050),
        (0.75, 0.165, 0.32, 0.016, 0.085, 0.0042), (0.30, 0.105, -0.25, 0.017, 0.080, 0.0050),
        (0.95, 0.070, -0.40, 0.016, 0.080, 0.0036), (0.45, 0.020, -0.80, 0.018, 0.075, 0.0046),
        (-0.55, 0.335, -0.85, 0.017, 0.075, 0.0046), (-0.40, 0.250, -0.50, 0.018, 0.090, 0.0050),
        (-0.80, 0.180, -0.25, 0.017, 0.095, 0.0050), (-0.55, 0.105, 0.20, 0.018, 0.085, 0.0054),
        (-1.05, 0.085, 0.25, 0.016, 0.085, 0.0040), (-0.45, 0.025, 0.75, 0.018, 0.080, 0.0046))]

    @classmethod
    def _fold(cls, a, z):
        d = 0.0
        for a0, z0, t, w, l, dep in cls.FOLDS:
            dz = z - z0
            if abs(dz) > 0.16:
                continue
            dx = _wrap_pi(a - a0) * 0.155
            if abs(dx) > 0.16:
                continue
            c, s = math.cos(t), math.sin(t)
            al, pr = dx * c + dz * s, -dx * s + dz * c
            k = _g(al, l)
            d += dep * k * (_g(pr, w) - 0.75 * _g(pr - 1.7 * w, w))
        # long soft waves hanging into the hem
        d += 0.0050 * _sst(0.10, -0.10, z) * math.sin(5.0 * a + 0.7) + 0.0025 * _sst(0.04, -0.11, z) * math.sin(11.0 * a)
        return d

    @staticmethod
    def _neckline(a):
        return 0.500 - 0.024 * max(0.0, math.sin(a)) ** 1.5

    def _torso_surf(self):
        def tdef(p, a, z):
            sa, ca = math.sin(a), math.cos(a)
            front, back = max(0.0, sa), max(0.0, -sa)
            ax = abs(p.x)
            d = 0.0
            # pectorals with a soft lower edge, sternum valley, flat stomach
            pz = z - 0.355
            d += 0.0085 * math.exp(-(pz / (0.034 if pz < 0 else 0.065)) ** 2) * _g(ax - 0.068, 0.055) * front ** 1.2
            d -= 0.0035 * _g(p.x, 0.018) * _g(z - 0.33, 0.07) * front ** 3
            d -= 0.0035 * _g(z - 0.10, 0.08) * front ** 2
            # shoulder blades, spine groove, hollow of the back
            d += 0.0090 * _g(z - 0.375, 0.055) * _g(ax - 0.082, 0.040) * back ** 1.2
            d -= 0.0055 * _g(p.x, 0.016) * _g(z - 0.27, 0.15) * back ** 4
            d -= 0.0060 * _g(z - 0.09, 0.07) * back ** 2
            d += self._fold(a, z)
            p.x += ca * d; p.y += sa * d
            p.x += math.copysign(0.006, p.x) * _g(z - 0.30, 0.06) * (1.0 - abs(sa)) ** 1.5       # lats
            p.z -= 0.012 * _sst(-0.02, -0.12, z) * sa * sa                                          # curved hem
            return p

        return _Prof([
            (-0.120, 0.172, 0.130, 0.0, -0.004, 2.20), (-0.060, 0.165, 0.122, 0.0, -0.004, 2.20),
            (0.000, 0.156, 0.113, 0.0, -0.002, 2.20), (0.070, 0.147, 0.105, 0.0, 0.000, 2.20),
            (0.150, 0.147, 0.105, 0.0, 0.003, 2.20), (0.230, 0.156, 0.111, 0.0, 0.006, 2.25),
            (0.300, 0.166, 0.117, 0.0, 0.008, 2.30), (0.360, 0.169, 0.117, 0.0, 0.007, 2.55),
            (0.405, 0.164, 0.110, 0.0, 0.003, 2.80), (0.440, 0.151, 0.099, 0.0, -0.003, 2.70),
            (0.465, 0.132, 0.088, 0.0, -0.007, 2.20), (0.485, 0.104, 0.076, 0.0, -0.010, 2.10),
            (0.505, 0.072, 0.067, 0.0, -0.011, 2.00),
        ], deform=tdef)

    def _model_jersey(self, soft, part):
        def shade(a, z, p, u, v):
            k = 0.95 + 5.5 * self._fold(a, z)
            k -= 0.16 * _g(z - 0.30, 0.06) * _g(1.0 - abs(math.cos(a)), 0.15)             # under the arms
            k -= 0.10 * _g(p.x, 0.012) * _g(z - 0.27, 0.12) * max(0.0, -math.sin(a)) ** 4
            return _col((1, 1, 1, 1), max(0.45, k))

        def low(a, z):                                                 # belly, moves with the spine
            i, h, _ = _span(z - 0.22, 0.10, 1.0)
            push = _sst(0.03, -0.09, z) * max(0.0, math.sin(a)) ** 0.7
            r = push * _sst(-0.35, 0.55, math.cos(a)) * 0.9
            l = push * _sst(-0.35, 0.55, -math.cos(a)) * 0.9
            k = i / max(1.0, r + l + 1e-6)
            hem = min(0.75 * _sst(0.03, -0.12, z), max(0.0, i - (r + l) * k))
            return max(0.0, i - hem - (r + l) * k), h, hem, r * k, l * k

        def high(a, z):                                                # chest
            _, h, f = _span(z - 0.22, 1.0, 0.10)
            return f, h

        T = self._torso_surf().surf()
        if part == "chest":
            T.mesh(lambda u, v: (TAU * u, _lerp(0.22, self._neckline(TAU * u), v)), 58, 15, shade, "chest",
                   uv=self._uv_body, w=high, soft=soft, shift=Vec3(0, 0, -0.22))
            return
        T.mesh(lambda u, v: (TAU * u, _lerp(-0.120, 0.22, v)), 58, 20, shade, "belly", uv=self._uv_body, w=low, soft=soft)
        T.lip(lambda u: TAU * u, -0.120, -1, 0.0024, 0.0, 58, _col((1, 1, 1, 1), 0.9), _col((1, 1, 1, 1), 0.35), "hem",
              inner=0.05, uv=self._uv_body, w=low, soft=soft)

    def _model_sleeve(self, soft, sx):
        """Set-in sleeve: a tube that leaves the chest sideways and turns down along the raised arm."""
        path = _Curve([(-0.085, -0.085, 0.000, 0.0, 0.064, 0.070), (-0.040, -0.040, -0.002, -6.0, 0.053, 0.071),
                       (0.000, 0.000, -0.004, -26.0, 0.052, 0.066), (0.045, 0.030, -0.036, -47.0, 0.054, 0.063),
                       (0.090, 0.0535, -0.0725, -55.0, 0.055, 0.062), (0.130, 0.0765, -0.1050, -55.0, 0.0565, 0.0625),
                       (0.165, 0.0965, -0.1337, -55.0, 0.0595, 0.0650)])

        def fold(a, s):
            d = 0.0040 * _g(s - 0.055 - 0.018 * math.cos(a - 2.4), 0.011) * _sst(-0.2, -0.9, math.cos(a))
            d += 0.0035 * _g(s - 0.095 - 0.020 * math.cos(a - 1.2), 0.012) * _sst(0.4, -0.6, math.cos(a))
            d += 0.0030 * _sst(0.08, 0.165, s) * math.sin(4.0 * a + 1.0)
            return d

        def fn(a, s):
            cx, cz, ph, ru, ry = path(s)
            ph = math.radians(ph)
            o = fold(a, s)
            up = (ru + o) * math.cos(a)
            return Vec3(sx * (SHOULDER.x + cx - math.sin(ph) * up), (ry + o) * math.sin(a), SHOULDER.z + cz + math.cos(ph) * up)

        def hint(a, s, p):
            cx, cz = path(s)[:2]
            return p - Vec3(sx * (SHOULDER.x + cx), 0.0, SHOULDER.z + cz)

        def shade(a, s, p, u, v):
            k = 0.96 + 7.0 * fold(a, s) - 0.30 * _g(s, 0.06) * _sst(0.0, -0.9, math.cos(a))
            return _col((1, 1, 1, 1), max(0.45, k))

        def w(a, s):
            return _span(s, 0.075, 0.080)

        T = self._torso_surf()
        body = T.surf()

        def seam(a, s, p, n):                                          # shade the armhole like the body next to it
            k = _sst(0.035, -0.030, s)
            if k <= 0.0:
                return n
            z = min(0.480, p.z + 0.22)
            rx, ry, cx, cy, pw = T.c(z)
            q = n * (1.0 - k) + body.pn(math.atan2((p.y - cy) / ry, (p.x - cx) / rx), z)[1] * k
            q.normalize()
            return q

        S = _PSurf(fn, hint, 1e-4, 1e-4)
        S.mesh(lambda u, v: (_lerp(-math.pi, math.pi, u), _lerp(-0.085, 0.165, v)), 28, 16, shade, "sleeve",
               uv=self._uv_sleeve, w=w, soft=soft, bend=seam)
        S.lip(lambda u: _lerp(-math.pi, math.pi, u), 0.165, +1, 0.0024, 0.0, 28, _col((1, 1, 1, 1), 0.9),
              _col((1, 1, 1, 1), 0.35), "cuff", inner=0.05, wrap=False, uv=self._uv_sleeve, w=w, soft=soft)

    def _model_shorts(self, soft):
        W = (1, 1, 1, 1)

        def pelvis_def(p, a, z):
            back = max(0.0, -math.sin(a))
            p.y -= 0.013 * _g(z + 0.055, 0.042) * back ** 1.5 * (0.5 + 0.5 * _g(abs(p.x) - 0.07, 0.05))      # glutes
            p.y += 0.004 * _g(z + 0.050, 0.050) * back ** 3 * _g(p.x, 0.014)
            return p

        pel = _Prof([
            (0.080, 0.132, 0.090, 0.0, 0.002, 2.1), (0.030, 0.146, 0.101, 0.0, -0.002, 2.15),
            (-0.010, 0.155, 0.108, 0.0, -0.005, 2.2), (-0.050, 0.159, 0.112, 0.0, -0.008, 2.25),
            (-0.090, 0.152, 0.106, 0.0, -0.008, 2.25), (-0.118, 0.120, 0.086, 0.0, -0.005, 2.2),
            (-0.138, 0.066, 0.054, 0.0, -0.002, 2.0), (-0.147, 0.0005, 0.0005, 0.0, 0.000, 2.0),
        ], deform=pelvis_def)
        pel.surf().mesh(lambda u, v: (TAU * u, _lerp(-0.147, 0.080, v)), 36, 13,
                        lambda a, z, p, u, v: _col(W, 0.78 + 0.22 * _sst(-0.13, -0.02, z) - 0.25 * _sst(0.0, 0.06, z)),
                        "pelvis", wrap=True, uv=lambda a, z: (0.25, 0.09), w=lambda a, z: (1, 0, 0, 0, 0), soft=soft)
        for sx in (1, -1):
            def fold(a, z, sx=sx):
                c = math.cos(a) * sx                                  # +1 outer side, -1 inner side
                d = 0.0034 * _sst(-0.06, -0.24, z) * math.sin(5.0 * a * sx + 0.6)
                for z0, tilt, dep in ((-0.045, 0.50, 0.0050), (-0.085, 0.42, 0.0042), (-0.125, 0.30, 0.0032)):
                    q = z - z0 - tilt * 0.09 * c                       # drag lines fanning out from the crotch
                    d += dep * (_g(q, 0.012) - 0.7 * _g(q - 0.020, 0.012)) * _sst(0.9, -0.5, c)
                return d

            def ldef(p, a, z, fold=fold):
                d = fold(a, z)
                p.x += math.cos(a) * d; p.y += math.sin(a) * d
                return p

            leg = _Prof([
                (0.050, 0.060, 0.074, -sx * 0.018, -0.008), (0.000, 0.072, 0.087, -sx * 0.010, -0.010),
                (-0.050, 0.080, 0.094, -sx * 0.004, -0.009), (-0.110, 0.0855, 0.096, -sx * 0.001, -0.006),
                (-0.190, 0.0890, 0.099, 0.0, -0.002), (-0.250, 0.0920, 0.101, 0.0, -0.001),
            ], power=2.1, deform=ldef)
            at = Vec3(sx * HIP.x, HIP.y, HIP.z)

            def w(a, z, sx=sx):
                i, h, f = _span(-0.012 - z, 0.062, 0.095)
                return (i, h, f, 0, 0) if sx > 0 else (i, 0, 0, h, f)

            def uv(a, z, sx=sx):                                       # outer side in the middle of the print
                return self._uv_leg(_wrap_pi(a if sx > 0 else math.pi - a) * 0.9999, z)

            def shade(a, z, p, u, v, sx=sx, fold=fold):
                k = 0.97 + 9.0 * fold(a, z) - 0.25 * _sst(0.0, -1.0, math.cos(a) * sx) * _sst(-0.20, -0.05, z)
                return _col(W, max(0.45, k))

            am = (lambda u: _lerp(-math.pi, math.pi, u)) if sx > 0 else (lambda u: _lerp(0.0, TAU, u))
            ls = leg.surf()
            ls.mesh(lambda u, v, am=am: (am(u), _lerp(-0.250, 0.050, v)), 30, 15, shade, "leg", uv=uv, w=w, soft=soft, shift=at)
            ls.lip(am, -0.250, -1, 0.0026, 0.0, 30, _col(W, 0.9), _col(W, 0.35), "hem", inner=0.07, wrap=False,
                   uv=uv, w=w, soft=soft, shift=at)

    def _model_collar(self, root, P):
        """Ribbed crew collar, standing a little off the neck."""
        T = self._torso_surf()
        acc, deep = P["accent"], P["shirt_deep"]
        top = Vec3(0.0, -0.006, 0.0)

        def fn(a, t):
            z0 = self._neckline(a) - 0.004
            pb = T(a, z0)
            d = Vec3(math.cos(a) * 0.0600, math.sin(a) * 0.0585, 0.0) + top
            k = _sst(0.0, 1.0, t ** 0.8)
            k *= 0.70
            q = Vec3(pb.x + (d.x - pb.x) * k, pb.y + (d.y - pb.y) * k, z0 + 0.0130 * t)
            o = Vec3(q.x, q.y - top.y, 0.0); o.normalize()
            return q + o * (0.0026 + 0.0020 * math.sin(math.pi * t))

        S = _PSurf(fn, lambda s, t, p: Vec3(p.x, p.y - top.y, 0.0), 1e-4, 1e-4)
        at = root.attachNewNode("spine_space")
        at.setZ(-0.22)
        rib = lambda a, t, p, u, v: _col(acc, 0.93 + 0.07 * math.cos(a * 60.0))
        self._put(S.mesh(lambda u, v: (TAU * u, v), 44, 4, rib, "collar", wrap=True), at, "jersey")
        self._put(S.lip(lambda u: TAU * u, 1.0, +1, 0.0022, 0.0, 44, acc, deep, "collar_roll", inner=0.9), at, "jersey")
        # lining from the collar down to the neck, so nobody looks into an empty shirt
        rows = [[fn(TAU * i / 32, 0.9) * (1 - f) + (Vec3(math.cos(TAU * i / 32) * 0.050, math.sin(TAU * i / 32) * 0.050, 0.462)
                                                    + top) * f for i in range(32)] for f in (0.0, 0.5, 1.0)]
        self._put(_grid_np(rows, [[Vec3(0, 0, 1)] * 32] * 3, [[_col(deep, k)] * 32 for k in (0.9, 0.6, 0.4)], True, "lining"),
                  at, "jersey")
        self._put(S.mesh(lambda u, v: (TAU * u, _lerp(0.0, 0.14, v)), 44, 1, deep, "collar_base", off=0.0012, wrap=True),
                  at, "jersey")

    # ------------------------------------------------------------ arms, legs, neck, hands, shoes
    def _build_limbs(self, P):
        B = self._bend
        shirt, acc = P["shirt"], P["accent"]
        band2 = shirt if _cdist(shirt, acc) > 0.25 else P["shirt_dark"]
        self._soft("neck", self.neck, "skin", [B["head"].half, B["head"].full], self._model_neck)
        for side, sx in (("R", 1), ("L", -1)):
            sh, el, wr, th, kn, ft = (d[side] for d in (self.sh, self.el, self.wr, self.thigh, self.shin, self.foot))
            be, bw, bk, bf = (B[k + side] for k in ("el", "wr", "knee", "foot"))
            self._soft("upperarm" + side, sh, "skin", [be.half], lambda s: self._model_arm(s, sx, True))
            self._soft("forearm" + side, el, "skin", [be.back, bw.half, bw.full], lambda s: self._model_arm(s, sx, False))
            self._soft("thigh" + side, th, "skin", [bk.half], lambda s: self._model_leg(s, sx, "thigh"))
            self._soft("shin" + side, kn, "skin", [bk.back], lambda s: self._model_leg(s, sx, "shin"))
            self._soft(("sock" + side, shirt, P["acc2"]), kn, "sock", [bf.half, bf.full],
                       lambda s: self._model_leg(s, sx, "sock", P))
            self._rigid(("wristband" + side, acc, band2), el, lambda r: self._model_wristband(r, sx, acc, band2))
            self._rigid("hand" + side, wr, lambda r: (self._grip_hand if side == "R" else self._relaxed_hand)(r))
            self._rigid(("shoe" + side, shirt, P["acc2"]), ft, lambda r: self._build_shoe(r, P, sx))

    @staticmethod
    def _flesh(raw, extra=None):
        """Skin tint: hollows between the muscles darker and warmer, swellings lighter."""
        def col(a, z, p, u, v):
            q = raw(a, z)
            ax = raw.axis(z)
            d = Vec3(p - ax).length() - Vec3(q - ax).length()
            k = 1.0 + (9.0 if d > 0 else 22.0) * max(d, -0.006)
            c = _mulc(NEUTRAL, (k, k * (1.0 if d > 0 else 0.985), k * (1.0 if d > 0 else 0.97)))
            return extra(c, a, z) if extra else c
        return col

    def _arm_prof(self, sx):
        secs = [(-0.040, 0.047, 0.049), (-0.100, 0.0485, 0.051), (-0.160, 0.0470, 0.0505, 0.0, 0.002),
                (-0.215, 0.0420, 0.0445, 0.0, 0.001), (-0.262, 0.0375, 0.0385), (-0.290, 0.0370, 0.0375),
                (-0.320, 0.0395, 0.0390, sx * 0.001), (-0.355, 0.0420, 0.0395, sx * 0.002, 0.001),
                (-0.400, 0.0390, 0.0360, sx * 0.001), (-0.455, 0.0325, 0.0295), (-0.500, 0.0275, 0.0240)]
        # the free hand hangs thumb forward: its wrist is wide front to back
        secs += ([(-0.540, 0.0262, 0.0215), (-0.570, 0.0240, 0.0190)] if sx > 0 else
                 [(-0.540, 0.0225, 0.0255), (-0.570, 0.0165, 0.0250)])

        def adef(p, a, z):
            sa, ca = math.sin(a), math.cos(a) * sx                    # ca: +1 outer side
            f, b, o, m = max(0.0, sa), max(0.0, -sa), max(0.0, ca), max(0.0, -ca)
            d = 0.0070 * _g(z + 0.165, 0.050) * f ** 1.6                                   # biceps
            d += 0.0055 * _g(z + 0.125, 0.050) * b ** 1.4 * (0.6 + 0.6 * o)                # triceps, long / lateral head
            d -= 0.0032 * _g(z + 0.150, 0.060) * (_g(sa - 0.10, 0.22) * o + _g(sa + 0.05, 0.22) * m)     # groove between
            d += 0.0050 * _g(z + 0.292, 0.016) * b ** 4                                    # elbow point
            d -= 0.0026 * _g(z + 0.300, 0.020) * (_g(sa + 0.55, 0.16))
            d += 0.0062 * _g(z + 0.335, 0.042) * o * _sst(-0.5, 0.6, sa)                   # brachioradialis
            d += 0.0040 * _g(z + 0.350, 0.042) * m ** 1.4                                  # flexors
            d -= 0.0028 * _g(z + 0.345, 0.050) * f ** 6
            d -= 0.0022 * _g(z + 0.390, 0.060) * b ** 6
            d -= 0.010 * _sst(-0.165, -0.115, z)                                           # stays inside the sleeve
            p.x += math.cos(a) * d; p.y += sa * d
            return p
        return _Prof(secs, deform=adef), _Prof(secs)

    def _model_arm(self, soft, sx, upper):
        prof, raw = self._arm_prof(sx)

        def extra(c, a, z):
            k = 1.0 - 0.34 * _sst(-0.215, -0.135, z)                                       # shade of the sleeve
            red = 0.5 * _g(z + 0.292, 0.022) * max(0.0, -math.sin(a)) ** 2
            return _mulc(c, (k, k * (1.0 - 0.12 * red), k * (1.0 - 0.14 * red)))

        col = self._flesh(raw, extra)
        S = prof.surf()
        if upper:
            S.mesh(lambda u, v: (TAU * u, _lerp(-UPPER, -0.050, v)), 22, 12, col, "upper", wrap=True, soft=soft,
                   w=lambda a, z: _span(-UPPER - z, 0.055, 1.0)[:2])
            return

        def w(a, z):
            i, h, f = _span(-UPPER - z, 1.0, 0.055)
            j, hw, fw = _span(-UPPER - FORE - z, 0.028, 0.026)
            return (f, h, 0, 0) if z > -0.45 else (j, 0, hw, fw)
        S.mesh(lambda u, v: (TAU * u, _lerp(-0.570, -UPPER, v)), 22, 17, col, "fore", wrap=True, soft=soft, w=w,
               shift=Vec3(0, 0, UPPER))

    def _leg_prof(self, sx):
        """Whole leg in thigh space, where the front of the body is -Y (see _Bend.turned)."""
        secs = [(-0.080, 0.080, 0.086, 0.0, -0.002), (-0.180, 0.0780, 0.0840, 0.0, -0.005),
                (-0.260, 0.0700, 0.0755, 0.0, -0.005), (-0.330, 0.0590, 0.0630, 0.0, -0.003),
                (-0.385, 0.0500, 0.0535, 0.0, -0.002), (-0.425, 0.0465, 0.0500, 0.0, 0.000),
                (-0.465, 0.0450, 0.0475, 0.0, 0.002), (-0.500, 0.0465, 0.0495, 0.0, 0.006),
                (-0.550, 0.0510, 0.0545, 0.0, 0.011), (-0.600, 0.0490, 0.0525, 0.0, 0.011),
                (-0.660, 0.0415, 0.0440, 0.0, 0.008), (-0.720, 0.0345, 0.0370, 0.0, 0.004),
                (-0.785, 0.0305, 0.0340, 0.0, 0.001), (-0.840, 0.0310, 0.0370, 0.0, -0.002),
                (-0.880, 0.0320, 0.0420, 0.0, -0.006)]

        def ldef(p, a, z):
            sa, ca = -math.sin(a), -math.cos(a) * sx
            f, b, o, m = max(0.0, sa), max(0.0, -sa), max(0.0, ca), max(0.0, -ca)
            d = 0.0100 * _g(z + 0.362, 0.034) * (m * f) ** 0.8 * 1.5                       # vastus medialis
            d += 0.0060 * _g(z + 0.325, 0.050) * (o * f) ** 0.8 * 1.5                      # vastus lateralis
            d += 0.0045 * _g(z + 0.250, 0.080) * f ** 2                                    # rectus
            d -= 0.0035 * _g(z + 0.260, 0.110) * _g(sa, 0.25)                              # quad / hamstring groove
            d += 0.0045 * _g(z + 0.230, 0.080) * b ** 1.5
            d += 0.0065 * _g(z + 0.418, 0.020) * f ** 4                                    # kneecap
            d -= 0.0048 * _g(z + 0.420, 0.024) * _g(sa - 0.62, 0.17)                       # dimples beside it
            d += 0.0045 * _g(z + 0.468, 0.013) * f ** 8                                    # tibial tuberosity
            d -= 0.0055 * _g(z + 0.430, 0.032) * b ** 6                                    # hollow of the knee
            d += 0.0030 * _g(z + 0.415, 0.040) * b * _g(abs(ca) - 0.62, 0.20)              # hamstring tendons
            d += 0.0100 * _g(z + 0.552, 0.048) * b ** 1.2 * (0.45 + 0.75 * m)              # calf, inner head lower
            d += 0.0080 * _g(z + 0.532, 0.042) * b ** 1.2 * (0.35 + 0.75 * o)
            d -= 0.0030 * _g(z + 0.555, 0.045) * b ** 8
            d -= 0.0035 * _g(z + 0.625, 0.022) * b ** 1.5                                  # step into the Achilles tendon
            d += 0.0028 * _g(z + 0.580, 0.110) * f ** 7                                    # shin edge
            d -= 0.0022 * _g(z + 0.570, 0.090) * _g(sa - 0.55, 0.20) * m
            d += 0.0025 * _g(z + 0.830, 0.012) * _g(sa, 0.40)                              # ankle bones
            d -= 0.014 * _sst(-0.262, -0.205, z)                                           # stays inside the shorts
            p.x += math.cos(a) * d; p.y += math.sin(a) * d
            return p
        return _Prof(secs, deform=ldef), _Prof(secs)

    def _model_leg(self, soft, sx, part, P=None):
        prof, raw = self._leg_prof(sx)
        sock = -THIGH - SHIN + 0.165                                   # top of the sock
        if part == "sock":
            def off(a, z):
                return 0.0030 + 0.0016 * _sst(sock - 0.036, sock - 0.030, z) + 0.0010 * math.sin(z * 260.0) * _g(z + 0.79, 0.03)

            def col(a, z, p, u, v):
                c = SOCK
                for z0, h, cc in ((sock - 0.013, 0.0045, P["shirt"]), (sock - 0.024, 0.0025, P["acc2"])):
                    if abs(z - z0) < h:
                        c = cc
                k = 0.97 - 0.05 * (0.5 + 0.5 * math.cos(a * 22.0)) - 0.16 * _g(z + 0.835, 0.02)
                return _col(c, k)
            S = prof.surf(off=off)
            zs = [-0.875, -0.858, -0.842, -0.826, -0.810, -0.790, -0.770, -0.745, sock - 0.036, sock - 0.031, sock - 0.0266,
                  sock - 0.0264, sock - 0.0216, sock - 0.0214, sock - 0.0176, sock - 0.0174, sock - 0.0086, sock - 0.0084, sock]
            kw = dict(soft=soft, shift=Vec3(0, 0, THIGH), w=lambda a, z: _span(-THIGH - SHIN - z, 0.030, 0.030))
            S.mesh(lambda u, v: (TAU * u, zs[int(round(v * (len(zs) - 1)))]), 22, len(zs) - 1, col, "sock", wrap=True, **kw)
            S.lip(lambda u: TAU * u, sock, +1, 0.0022, 0.0, 22, _col(SOCK, 0.97), _col(SOCK, 0.7), "roll", **kw)
            return

        def extra(c, a, z):
            k = 1.0 - 0.42 * _sst(-0.300, -0.225, z) - 0.10 * _g(z - sock, 0.012)
            red = _g(z + 0.425, 0.035) * max(0.0, -math.sin(a)) ** 2
            return _mulc(c, (k * (1.0 - 0.02 * red), k * (1.0 - 0.09 * red), k * (1.0 - 0.10 * red)))

        col = self._flesh(raw, extra)
        S = prof.surf()
        if part == "thigh":
            S.mesh(lambda u, v: (TAU * u, _lerp(-THIGH, -0.130, v)), 26, 15, col, "thigh", wrap=True, soft=soft,
                   w=lambda a, z: _span(-THIGH - z, 0.075, 1.0)[:2])
        else:
            S.mesh(lambda u, v: (TAU * u, _lerp(sock - 0.012, -THIGH, v)), 26, 14, col, "shin", wrap=True, soft=soft,
                   w=lambda a, z: _span(-THIGH - z, 1.0, 0.070)[:0:-1], shift=Vec3(0, 0, THIGH))

    def _model_neck(self, soft):
        def ndef(p, a, z):
            sa = max(0.0, math.sin(a))
            p.y += 0.0040 * _g(z - 0.045, 0.010) * _g(p.x, 0.009) * sa ** 4                # larynx
            for s in (1, -1):                                                             # sternomastoids
                xc = s * _lerp(0.010, 0.036, _sst(-0.03, 0.09, z))
                p.y += 0.0040 * _g(p.x - xc, 0.009) * sa ** 1.5
            p.y -= 0.0035 * _g(p.x, 0.012) * _g(z + 0.012, 0.014) * sa ** 3                 # pit of the throat
            return p

        secs = [(-0.045, 0.072, 0.060, 0.0, -0.008), (-0.010, 0.059, 0.054, 0.0, -0.006),
                (0.025, 0.0510, 0.0500, 0.0, -0.002), (0.060, 0.0480, 0.0495, 0.0, 0.002),
                (0.100, 0.0470, 0.0490, 0.0, 0.003), (0.150, 0.0420, 0.0460, 0.0, 0.001)]
        prof, raw = _Prof(secs, deform=ndef), _Prof(secs)

        def extra(c, a, z):
            k = 1.0 - 0.34 * _sst(0.030, 0.085, z) * max(0.0, math.sin(a)) ** 0.6 - 0.22 * _sst(0.015, -0.03, z)
            return _mulc(c, (k, k * 0.99, k * 0.97))
        prof.surf().mesh(lambda u, v: (TAU * u, _lerp(-0.045, 0.150, v)), 26, 13, self._flesh(raw, extra), "neck",
                         wrap=True, soft=soft, w=lambda a, z: _span(z - 0.065, 0.075, 0.080))

    def _model_wristband(self, root, sx, acc, stripe):
        prof = self._arm_prof(sx)[0]
        S = prof.surf(off=lambda a, z: 0.0062)
        at = root.attachNewNode("arm_space")
        at.setZ(UPPER)
        z0, z1 = -UPPER - FORE + 0.016, -UPPER - FORE + 0.066
        zs = [z0, z0 + 0.012, z0 + 0.019, z0 + 0.0192, z0 + 0.031, z0 + 0.0312, z0 + 0.040, z1]

        def col(a, z, p, u, v):
            c = stripe if z0 + 0.0191 < z < z0 + 0.0311 else acc
            return _col(c, 0.97 - 0.10 * abs(2.0 * (z - z0) / (z1 - z0) - 1.0) ** 3 + 0.02 * math.sin(a * 31.0))
        self._put(S.mesh(lambda u, v: (TAU * u, zs[int(round(v * 7))]), 22, 7, col, "band", wrap=True), at, "terry")
        for z, d in ((z1, 1), (z0, -1)):
            self._put(S.lip(lambda u: TAU * u, z, d, 0.0031, 0.0, 22, _col(acc, 0.92), _col(acc, 0.6), "roll", inner=0.004),
                      at, "terry")

    # ------------------------------------------------------------ court shoe
    def _build_shoe(self, ft, P, sx):
        white = (0.965, 0.965, 0.975, 1.0)
        mid_w = (0.94, 0.945, 0.95, 1.0)
        gum = GUM_SOLE
        c1 = P["shirt"]
        c2 = P["acc2"] if _cdist(P["acc2"], P["shirt"]) > 0.25 else P["shirt_dark"]
        dark = (0.12, 0.13, 0.16, 1.0)
        L, CY = 0.138, 0.059

        wcurve = _Curve([(-1.0, 0.029), (-0.75, 0.0345), (-0.35, 0.0365), (-0.05, 0.0365), (0.30, 0.0455),
                         (0.58, 0.0490), (0.80, 0.0445), (0.94, 0.034), (1.0, 0.026)])

        def outline(a, y0, y1, wk, pw=2.35):
            """Foot-shaped planform at a given lengthwise extent [y0, y1] and width scale."""
            ca, sa = math.cos(a), math.sin(a)
            w = wcurve(sa)[0] * wk
            # medial arch narrower, toe box shifted towards the big toe
            if ca * sx < 0:
                w *= 1.0 - 0.10 * _g(sa + 0.10, 0.35)
            e = 2.0 / pw
            x = w * math.copysign(abs(ca) ** e, ca) - sx * 0.005 * _sst(0.1, 0.9, sa)
            mid, half = 0.5 * (y0 + y1), 0.5 * (y1 - y0)
            y = mid + half * math.copysign(abs(sa) ** (2.0 / 2.15), sa)
            return x, y

        def spring(y):
            s = (y - (CY - L)) / (2 * L)
            return 0.011 * _sst(0.70, 1.02, s) ** 1.4 + 0.004 * _sst(0.10, -0.02, s)

        # ---- outsole (gum) & midsole (foam) as one stacked surface: t in [0, 1] bottom -> top
        def sole_fn(a, t):
            # t 0..0.25 outsole (rounded bottom edge), 0.25..1 midsole (flared wall)
            if t < 0.25:
                k = t / 0.25
                z = -0.0850 + 0.0075 * k
                inset = 0.0030 * (1 - math.sin(min(1.0, k * 2.2) * math.pi / 2))
            else:
                k = (t - 0.25) / 0.75
                inset = -0.0012 + 0.0035 * k * k
                z = -0.0775 + 0.0195 * k
            x, y = outline(a, CY - L - 0.002 + inset, CY + L + 0.002 - inset, 1.04 - inset * 9.0)
            zz = z + spring(y)
            if t >= 0.25:
                # heel drop: midsole top rises toward the heel
                hk = _sst(0.06, -0.06, y)
                zz += 0.009 * hk * k
            return Vec3(x, y, zz)

        sole = _PSurf(sole_fn, lambda s, t, p: Vec3(p.x, p.y - CY, 0.0), 1e-4, 1e-4)

        def sole_col(a, t, p, u, v):
            if t < 0.25:
                return gum
            k = (t - 0.25) / 0.75
            groove = 1.0 - 0.22 * _g(k - 0.42, 0.06)
            return _col(mid_w, groove * (0.93 + 0.07 * k))

        self._put(sole.mesh(lambda u, v: (TAU * u, v), 36, 6, sole_col, "sole", wrap=True), ft, "sole")
        # flat tread bottom
        bot = []
        for i in range(36):
            bot.append(sole_fn(TAU * i / 36, 0.0))
        cen = Vec3(0, CY, -0.0850 + spring(CY))
        Pp = [[cen] * 36, bot]
        Nn = [[Vec3(0, 0, -1)] * 36, [Vec3(0, 0, -1)] * 36]
        Cc = [[_col(gum, 0.85)] * 36, [_col(gum, 0.85)] * 36]
        self._put(_grid_np(Pp, Nn, Cc, True, "tread"), ft, "sole")
        # lateral TPU shank accent on the midsole wall
        for side_a in (0.0, math.pi):
            self._put(sole.mesh(lambda u, v, sa=side_a: (sa + (u - 0.5) * 0.5 * (1 if sa == 0.0 else -1) - 0.42 * (1 if sa == 0.0 else -1), _lerp(0.50, 0.92, v)),
                                6, 2, c2, "shank", off=0.0010), ft, "sole")

        # ---- upper: z-slices of a shoe last
        up_secs = _Curve([
            (-0.060, -0.0790, 0.1950, 1.000),
            (-0.046, -0.0805, 0.1935, 0.995),
            (-0.033, -0.0810, 0.1860, 0.975),
            (-0.020, -0.0800, 0.1690, 0.945),
            (-0.008, -0.0780, 0.1440, 0.905),
            (0.004, -0.0745, 0.1150, 0.870),
            (0.016, -0.0700, 0.0860, 0.850),
            (0.027, -0.0650, 0.0620, 0.860),
            (0.036, -0.0605, 0.0480, 0.880),
        ])
        Z0, Z1 = -0.060, 0.036

        def upper_fn(a, t):
            z = _lerp(Z0, Z1, t)
            yb, yf, wk = up_secs(z)
            x, y = outline(a, yb, yf, wk)
            sa = math.sin(a)
            zz = z + spring(y) * (1.0 - t)
            # collar: heel tab up, ankle dip at the sides
            top = _sst(0.75, 1.0, t)
            zz += top * (0.010 * max(0.0, -sa) ** 3 - 0.006 * (1.0 - abs(sa)) ** 2)
            # heel rises with the midsole
            zz += 0.009 * _sst(0.06, -0.06, y) * (1.0 - t) * 0.9
            return Vec3(x, y, zz)

        up = _PSurf(upper_fn, lambda s, t, p: Vec3(p.x, p.y - 0.03, (p.z - 0.0) * 0.4), 1e-4, 1e-4)

        def up_col(a, t, p, u, v):
            # faint perforation/mesh shading on the forefoot
            return _col(white, 0.97 + 0.03 * _sst(0.0, 0.6, t))

        self._put(up.mesh(lambda u, v: (TAU * u, v), 36, 10, up_col, "upper", wrap=True), ft, "shoe")
        self._put(up.lip(lambda u: TAU * u, 1.0, +1, 0.0045, 0.0, 36, dark, _col(dark, 0.8), "collar", inner=0.10),
                  ft, "shoe")

        # toe bumper (wraps the front, low)
        def asin_s(x):
            return math.asin(max(-1.0, min(1.0, x)))
        self._put(up.mesh(lambda u, v: (math.pi / 2 + (u - 0.5) * 2.4, _lerp(0.0, 0.26 - 0.10 * abs(2 * u - 1) ** 2, v)),
                          12, 2, c1, "toecap", off=0.0012), ft, "shoe")
        # heel counter
        self._put(up.mesh(lambda u, v: (-math.pi / 2 + (u - 0.5) * 2.2, _lerp(0.0, 0.80 - 0.30 * abs(2 * u - 1) ** 1.6, v)),
                          12, 4, dark, "heelcounter", off=0.0012), ft, "shoe")
        # generic double speed-stripe rising from forefoot to heel on both sides
        for side_k in (1, -1):
            def stripe_map(u, v, k=side_k, w=0.0, h=0.110, base=0.12):
                # u: 0 forefoot -> 1 rear; along the side of the shoe
                sa = _lerp(0.52, -0.62, u)
                a = asin_s(sa) if k > 0 else math.pi - asin_s(sa)
                tc = base + 0.50 * u ** 1.15
                return a, tc + (v - 0.5) * h * (0.75 + 0.5 * u)
            self._put(up.mesh(stripe_map, 10, 1, c1, "stripe1", off=0.0016), ft, "shoe")

            def stripe2(u, v, k=side_k):
                sa = _lerp(0.40, -0.55, u)
                a = asin_s(sa) if k > 0 else math.pi - asin_s(sa)
                tc = 0.28 + 0.48 * u ** 1.15
                return a, tc + (v - 0.5) * 0.035
            self._put(up.mesh(stripe2, 9, 1, c2, "stripe2", off=0.0016), ft, "shoe")

        # eyestays (dark strips framing the lace opening) + tongue + laces
        def eyestay(u, v, e):
            t = _lerp(0.40, 0.98, v)
            return math.pi / 2 + e * (0.30 + 0.16 * u), t
        for e in (1, -1):
            self._put(up.mesh(lambda u, v, e=e: eyestay(u, v, e), 1, 6, dark, "eyestay", off=0.0013), ft, "shoe")
        tongue_p = []
        for k in range(4):
            t = _lerp(0.80, 1.0, k / 3)
            p, n = up.pn(math.pi / 2, t)
            tongue_p.append(p + n * (-0.003 + 0.004 * k / 3))
        top = tongue_p[-1]
        tongue_p.append(top + Vec3(0, 0.003, 0.011))
        self._put(_tube(tongue_p, [0.0120, 0.0140, 0.0150, 0.0150, 0.0125], 10, white, "tongue",
                        flat=0.30, up=Vec3(0, 1, 0.4)), ft, "shoe")
        tab_a, tab_b = tongue_p[-1], tongue_p[-2]
        self._put(_tube([tab_b + Vec3(0, 0.0045, 0.0), tab_a + Vec3(0, 0.0045, -0.002)], [0.0075, 0.0070], 8, c1,
                        "tongue_tab", flat=0.3, up=Vec3(0, 1, 0.4)), ft, "shoe")
        lace_c = (0.98, 0.98, 0.99, 1.0)
        ts = [0.44, 0.53, 0.62, 0.71, 0.80, 0.89]
        for i in range(len(ts) - 1):
            t0, t1 = ts[i], ts[i + 1]
            pL0, nL0 = up.pn(math.pi / 2 + 0.32, t0)
            pR1, nR1 = up.pn(math.pi / 2 - 0.32, t1)
            pR0, nR0 = up.pn(math.pi / 2 - 0.32, t0)
            pL1, nL1 = up.pn(math.pi / 2 + 0.32, t1)
            pm, nm = up.pn(math.pi / 2, 0.5 * (t0 + t1))
            self._put(_tube([pL0 + nL0 * 0.0022, pm + nm * 0.0042, pR1 + nR1 * 0.0022], [0.0021] * 3, 4, lace_c, "lace",
                            cap=False), ft, "shoe")
            self._put(_tube([pR0 + nR0 * 0.0022, pm + nm * 0.0055, pL1 + nL1 * 0.0022], [0.0021] * 3, 4, lace_c, "lace",
                            cap=False), ft, "shoe")

    # hands: the palm starts inside the wristband, fingers are tubes with knuckles and a shaded root
    @staticmethod
    def _finger_tone(f):
        k = 0.74 + 0.26 * _sst(0.0, 0.30, f) + 0.03 * _g(f - 0.55, 0.08)
        return _mulc(NEUTRAL, (k, k * (0.97 - 0.03 * _sst(0.7, 1.0, f)), k * (0.95 - 0.04 * _sst(0.7, 1.0, f))))

    def _palm(self, root, secs, z0, z1, back, tendons=1.0):
        """Palm surface; `back` = +1 / -1: side (in y) of the back of the hand, where the tendons run."""
        def pdef(p, a, z):
            b = max(0.0, math.sin(a) * back)
            for x in (-0.0195, -0.0065, 0.0065, 0.0190):
                p.y += tendons * back * 0.0016 * _g(p.x - x * (0.55 + 0.45 * _sst(-0.02, -0.08, z)), 0.0032) * b * _sst(-0.015, -0.06, z)
                p.y += tendons * back * 0.0026 * _g(p.x - x, 0.0052) * _g(z - z0 - 0.022, 0.0080) * b                   # knuckles
            return p

        def tone(a, z, p, u, v):
            b = max(0.0, math.sin(a) * back)
            k = 0.97 - 0.16 * (1.0 - b) * _g(z - z0 - 0.012, 0.018) - 0.10 * _g(z - z1, 0.012)
            r = _g(z - z0 - 0.022, 0.012) * b
            return _mulc(NEUTRAL, (k, k * (1.0 - 0.05 * r), k * (1.0 - 0.06 * r)))
        self._put(_Prof(secs, deform=pdef).surf().mesh(lambda u, v: (TAU * u, _lerp(z0, z1, v)), 28, 14, tone, "palm", wrap=True),
                  root, "skin")

    def _grip_hand(self, w):
        """Right hand closed around the racket handle (handle axis = wrist -Z, string normal = Y)."""
        self._palm(w, [
            (-0.119, 0.0004, 0.0004, 0.002, -0.013, 2.0), (-0.114, 0.0170, 0.0090, 0.002, -0.0145, 2.3),
            (-0.100, 0.0265, 0.0130, 0.002, -0.0165, 2.5), (-0.070, 0.0290, 0.0150, 0.001, -0.0175, 2.5),
            (-0.040, 0.0272, 0.0165, -0.001, -0.0150, 2.4), (-0.015, 0.0245, 0.0185, -0.001, -0.0080, 2.2),
            (0.004, 0.0222, 0.0185, 0.0, -0.0030, 2.0), (0.016, 0.0120, 0.0100, 0.0, 0.0, 2.0)], -0.119, 0.016, -1, 0.0)
        # index finger highest on the handle and a little apart, like a trigger
        for zk, rk, end, slant in ((-0.102, 0.0090, 146.0, -0.016), (-0.0795, 0.0096, 166.0, -0.005),
                                   (-0.0590, 0.0093, 168.0, -0.002), (-0.0398, 0.0083, 158.0, 0.001)):
            R = 0.0152 + rk * 0.92
            pts, rad = [], []
            for k in range(10):
                f = k / 9.0
                aa = math.radians(_lerp(-84.0, end, f))
                rr = R * (1.0 + 0.13 * _g(f - 0.12, 0.13) + 0.06 * _g(f - 0.50, 0.10))      # bent at the knuckles
                pts.append(Vec3(rr * math.cos(aa), rr * math.sin(aa), zk + slant * _sst(0.0, 0.7, f)))
                rad.append(rk * (_lerp(1.06, 0.80, f) + 0.09 * _g(f - 0.12, 0.07) + 0.07 * _g(f - 0.50, 0.06)))
            self._put(_tube(pts, rad, 8, self._finger_tone, "finger"), w, "skin")
        thumb = [Vec3(-0.014, -0.014, 0.000), Vec3(-0.0235, -0.010, -0.022), Vec3(-0.0265, 0.002, -0.043),
                 Vec3(-0.0225, 0.0120, -0.060), Vec3(-0.0165, 0.0175, -0.073), Vec3(-0.0110, 0.0195, -0.083)]
        self._put(_tube(thumb, [0.0130, 0.0135, 0.0108, 0.0103, 0.0092, 0.0078], 10, self._finger_tone, "thumb"), w, "skin")

    def _relaxed_hand(self, w):
        """Left hand: relaxed open hand, fingers softly curled and slightly fanned, thumb apart."""
        w = w.attachNewNode("lhand")
        w.setH(LHAND_H)
        self._palm(w, [
            (-0.100, 0.0004, 0.0004, 0.001, 0.006, 2.0), (-0.096, 0.0270, 0.0065, 0.001, 0.006, 2.4),
            (-0.084, 0.0350, 0.0100, 0.001, 0.005, 2.6), (-0.060, 0.0365, 0.0125, 0.001, 0.004, 2.6),
            (-0.030, 0.0325, 0.0145, 0.001, 0.003, 2.4), (-0.006, 0.0268, 0.0158, 0.0, 0.001, 2.2),
            (0.012, 0.0232, 0.0165, 0.0, 0.0, 2.0), (0.026, 0.0205, 0.0165, 0.0, 0.0, 2.0)], -0.100, 0.026, -1)
        for xk, ln, rk, fan, cu in ((0.0255, 0.069, 0.0078, 0.20, 0.8), (0.0088, 0.079, 0.0081, 0.05, 1.0),
                                    (-0.0080, 0.074, 0.0078, -0.08, 1.25), (-0.0240, 0.058, 0.0068, -0.24, 1.5)):
            pts, rad = [], []
            y, z = 0.005, -0.076
            for k in range(8):
                f = k / 7.0
                pts.append(Vec3(xk + fan * ln * f, y, z))
                rad.append(rk * (_lerp(1.0, 0.76, f) + 0.09 * _g(f - 0.42, 0.07) + 0.06 * _g(f - 0.72, 0.06)))
                t = cu * (0.18 + 0.62 * f)                                                    # palm side is +y
                y += math.sin(t) * ln / 6.2; z -= math.cos(t) * ln / 6.2
            self._put(_tube(pts, rad, 8, self._finger_tone, "lfinger"), w, "skin")
        thumb = [Vec3(0.012, 0.003, -0.004), Vec3(0.0255, 0.0090, -0.024), Vec3(0.0365, 0.0165, -0.044),
                 Vec3(0.0400, 0.0235, -0.061), Vec3(0.0385, 0.0300, -0.077)]
        self._put(_tube(thumb, [0.0125, 0.0135, 0.0105, 0.0095, 0.0078], 10, self._finger_tone, "thumb"), w, "skin")

    # ------------------------------------------------------------ head, face & hair
    EYE = Vec3(0.0315, 0.0, 0.1185)

    def _build_head(self, P, headband, number):
        _, style, k = LOOKS.get(number, ("", "crop" if headband else "swept", (1.0, 1.0, 1.0)))
        look = self.head.attachNewNode("look")
        look.setScale(*k)
        self._rigid("face", look, self._model_face)
        self._rigid(("brows", P["hair"]), look, lambda r: self._model_brows(r, P))
        self._rigid(("hair", style, P["hair"], P["tone"], bool(headband)), look,
                    lambda r: self._model_hair(r, P, style, headband))
        if headband:
            self._rigid(("headband", style, headband, P["shirt"], P["accent"]), look,
                        lambda r: self._model_headband(r, P, style, headband))

    @classmethod
    def _head_prof(cls):
        """(sculpted face, _Skull, face without the eye holes) of the shared head; made once."""
        if "head" in _CACHE:
            return _CACHE["head"]
        secs = [(0.000, 0.010, 0.010, 0.0, 0.044, 2.0), (0.005, 0.026, 0.023, 0.0, 0.040, 2.0),
                (0.018, 0.0395, 0.044, 0.0, 0.029, 2.1), (0.036, 0.0540, 0.066, 0.0, 0.016, 2.2),
                (0.060, 0.0655, 0.084, 0.0, 0.007, 2.25), (0.085, 0.0705, 0.093, 0.0, 0.002, 2.2),
                (0.112, 0.0740, 0.097, 0.0, -0.002, 2.15), (0.142, 0.0765, 0.100, 0.0, -0.006, 2.1),
                (0.172, 0.0750, 0.097, 0.0, -0.010, 2.0), (0.198, 0.0670, 0.086, 0.0, -0.012, 2.0),
                (0.218, 0.0480, 0.062, 0.0, -0.013, 2.0), (0.229, 0.0200, 0.026, 0.0, -0.013, 2.0),
                (0.232, 0.0010, 0.0012, 0.0, -0.013, 2.0)]
        nose = _Curve([(0.0765, 0.0, 0.0090), (0.0800, 0.0050, 0.0088), (0.0840, 0.0150, 0.0085), (0.0895, 0.0196, 0.0080),
                       (0.0960, 0.0180, 0.0070), (0.1080, 0.0132, 0.0060), (0.1220, 0.0082, 0.0062),
                       (0.1340, 0.0040, 0.0080), (0.1480, 0.0, 0.0090)])

        def face(p, a, z, socket=0.0150):
            fr = _sst(0.0, 0.05, p.y)
            if fr <= 0.0:
                return p
            x, ax = p.x, abs(p.x)
            d = 0.0
            if 0.0765 < z < 0.148:
                nh, ns = nose(z)
                d += nh * _g(x, ns)
            d += 0.0062 * _g(ax - 0.0118, 0.0046) * _g(z - 0.0860, 0.0050)                  # nostril wings
            d -= 0.0050 * _g(ax - 0.0060, 0.0030) * _g(z - 0.0795, 0.0026)
            d += 0.0052 * _g(z - 0.1375, 0.0075) * _g(ax - 0.028, 0.022)                    # brow ridge
            d -= 0.0010 * _g(z - 0.152, 0.010) * _g(ax, 0.040)
            q = math.hypot((ax - cls.EYE.x) / (0.0185 if ax > cls.EYE.x else 0.0150), (z - cls.EYE.z) / 0.0125)             # room for the eyes
            d -= socket * (1.0 - _sst(0.50, 0.98, q)) + 0.0030 * _g(ax - 0.0200, 0.0070) * _g(z - 0.122, 0.010)
            d += 0.0030 * _g(z - 0.0645, 0.0045) * _g(x, 0.0180)                            # lips
            d += 0.0040 * _g(z - 0.0538, 0.0046) * _g(x, 0.0160)
            d -= 0.0018 * _g(z - 0.0594, 0.0018) * _g(x, 0.0190)
            d -= 0.0032 * _g(z - 0.0435, 0.0048) * _g(x, 0.0200)
            d -= 0.0016 * _g(ax - 0.0245, 0.0040) * _g(z - 0.0595, 0.0050)                  # corners of the mouth
            d += 0.0062 * _g(z - 0.0225, 0.0110) * _g(x, 0.0190)                            # chin
            d -= 0.0014 * _g(x, 0.0022) * _g(z - 0.0720, 0.0050)                            # philtrum
            d -= 0.0018 * _g((ax - 0.0225) - (0.080 - z) * 0.35, 0.0035) * _g(z - 0.0780, 0.0120)   # nasolabial fold
            r = 0.0026 * _g(ax - 0.0520, 0.0150) * _g(z - 0.0990, 0.0140)                   # cheekbones
            r -= 0.0020 * _g(ax - 0.0500, 0.0130) * _g(z - 0.0660, 0.0180)
            r += 0.0016 * _g(ax - 0.0500, 0.0120) * _g(z - 0.0380, 0.0120)                  # jaw
            r -= 0.0025 * _g(ax - 0.0680, 0.0100) * _g(z - 0.1400, 0.0150)                  # temples
            p.x += math.copysign(r * fr * 0.8, x)
            p.y += d * fr + r * fr * 0.5
            return p

        prof = _Prof(secs, deform=face)
        _CACHE["head"] = prof, _Skull(prof), _Prof(secs, deform=lambda p, a, z: face(p, a, z, 0.0))
        return _CACHE["head"]

    def _model_face(self, H):
        prof, skull, smooth = self._head_prof()
        S = prof.surf()
        skin = NEUTRAL

        def tint(s, z, p, u, v):
            x, ax, y = p.x, abs(p.x), p.y
            fr = _sst(0.0, 0.05, y)
            up = _sst(0.0595, 0.0605, z)
            bow = 0.0690 - 0.0012 * _g(x, 0.0030) - 9.0 * max(0.0, ax - 0.005) ** 2          # edges of the lips
            low = 0.0490 + 11.0 * x * x
            m = fr * _sst(0.0230, 0.0190, ax) * _sst(low - 0.0012, low + 0.0012, z) * _sst(bow + 0.0012, bow - 0.0012, z)
            c = _mixc(skin, _mulc(skin, (0.92 - 0.06 * up, 0.68 - 0.06 * up, 0.70 - 0.05 * up)), m * 0.80)
            k = 1.0 - 0.55 * _g(z - 0.0594, 0.0013) * _sst(0.0240, 0.0180, ax) * fr           # mouth line
            k *= 1.0 - 0.45 * _g(ax - 0.0062, 0.0030) * _g(z - 0.0796, 0.0022) * fr           # nostrils
            k *= 1.0 - 0.14 * _g(ax - 0.0175, 0.0030) * _g(z - 0.0850, 0.0060) * fr
            k *= 1.0 - 0.22 * _g(ax - 0.0200, 0.0080) * _g(z - 0.1230, 0.0090) * fr           # inner eye corner
            k *= 1.0 - 0.10 * _g(z - 0.0440, 0.0040) * _g(x, 0.0170) * fr
            k *= 1.0 - 0.26 * _sst(0.040, 0.004, z) * _sst(0.075, 0.020, y)                   # under the jaw
            k *= 1.0 + 0.05 * _g(ax - 0.048, 0.016) * _g(z - 0.102, 0.010) * fr
            c = _mulc(c, (k, k, k))
            red = _g(ax - 0.044, 0.016) * _g(z - 0.086, 0.014) * fr + 0.7 * _g(ax, 0.010) * _g(z - 0.089, 0.008) * fr
            c = _mulc(c, (1.0, 1.0 - 0.07 * red, 1.0 - 0.08 * red))
            beard = _sst(0.076, 0.050, z) * _sst(-0.02, 0.025, y) * (1.0 - m)
            return _mulc(c, (1.0 - 0.07 * beard, 1.0 - 0.06 * beard, 1.0 - 0.02 * beard))

        am = _curve1([(0.0, 0.0), (0.22, 0.26), (0.45, 0.62), (0.62, 0.98), (0.80, 1.80), (1.0, math.pi)])
        zm = _curve1([(0.0, 0.0002), (0.05, 0.004), (0.11, 0.016), (0.24, 0.0450), (0.45, 0.0705), (0.62, 0.0950),
                      (0.78, 0.1350), (0.88, 0.1720), (0.95, 0.2120), (1.0, 0.2318)])
        self._put(S.mesh(lambda u, v: (math.pi / 2 + math.copysign(am(abs(2 * u - 1)), 2 * u - 1), zm(v)), 58, 56, tint,
                         "head"), H, "skin")
        for sx in (1, -1):
            self._model_eye(H, smooth, tint, sx)
            self._model_ear(H, skull, sx)

    def _model_eye(self, H, prof, tint, sx):
        """Eyeball with iris and catchlight, and a lid ring running from the lash line onto the face."""
        R = 0.0132
        x0, z0 = self.EYE.x, self.EYE.z

        surf = prof.surf()

        def skin_at(x, z):                                          # angle of the face surface in front of (x, z)
            lo, hi = 0.0, math.pi / 2
            for _ in range(14):
                m = 0.5 * (lo + hi)
                if prof(m, z).x > x:
                    lo = m
                else:
                    hi = m
            return lo

        def skin_y(x, z):
            return prof(skin_at(x, z), z).y

        yc = skin_y(x0 - 0.020, z0) * 0.35 + skin_y(x0 + 0.019, z0) * 0.65 - 0.0122
        eye = H.attachNewNode("eye")
        eye.setPos(sx * x0, yc, z0)
        eye.setH(-sx * 5.0)
        self._put(_ell(R, R, R, 16, 10, lambda p: _col((0.93, 0.91, 0.90, 1), 1.0 - 0.45 * _sst(0.0005, 0.0062, p.z)
                                                       - 0.12 * _sst(0.006, 0.011, abs(p.x))), "ball"), eye, "eye")

        def disc(rad, off, col, name, rings, pos=(0.0, 0.0)):
            a = math.asin(rad / R)
            np = _ell(R + off, R + off, R + off, 16, rings, col, name, zmin=math.cos(a), zmax=1.0)
            self._put(np, eye, "eye", hpr=Vec3(math.degrees(pos[0] / R), -90 + math.degrees(pos[1] / R), 0))
        iris = (0.30, 0.17, 0.08, 1)
        disc(0.0061, 0.0002, lambda p: _col(iris, 0.30 + 0.95 * _sst(0.0061, 0.0046, math.hypot(p.x, p.y))), "iris", 4)
        disc(0.0028, 0.0004, (0.015, 0.012, 0.012, 1), "pupil", 2)
        disc(0.0011, 0.0006, (1, 1, 1, 1), "glint", 1, (-0.0020, 0.0022))

        # lid ring, columns around the eye; rows: lash line, lid edge, lid, crease, brow side
        n = 26
        P, C = [[] for _ in range(6)], [[] for _ in range(6)]
        lash = (0.06, 0.045, 0.045, 1.0)
        for i in range(n):
            t = TAU * i / n
            c, s = math.cos(t), math.sin(t)                          # c: +1 outer corner
            top = max(0.0, s)
            ex = 0.0123 * c
            ez = (0.0044 * top ** 0.75 if s > 0 else -0.0037 * (-s) ** 0.9) + 0.0011 * c
            ox, oz = 0.0225 * c, (0.0160 if s > 0 else 0.0158) * s
            for r, (f, lift) in enumerate(((0.0, 0.0003), (0.045, 0.0013), (0.25, 0.0019), (0.50, 0.0012), (0.74, 0.0),
                                           (1.0, 0.0))):
                x, z = ex + (ox - ex) * f, ez + (oz - ez) * f
                q = max(0.0, 1.0 - (x * x + z * z) / ((R + lift) ** 2))
                ball = yc + (R + lift) * math.sqrt(q)
                face = skin_y(x0 + x, z0 + z) + (0.0010 if r < 5 else 0.0003)
                w = _sst(0.25, 0.74, f)
                y = max(ball, face - 0.0012 - 0.0048 * _sst(-0.6, 0.2, c)) * (1 - w) + face * w if f < 1.0 else face
                if r == 3:
                    y -= 0.0012 * top                                 # fold of the upper lid
                P[r].append(Vec3(sx * (x0 + x), y, z0 + z))
                k = ((0.78, 0.92, 1.0, 0.78, 0.92, 1.0) if s > 0 else (0.70, 0.86, 0.92, 0.94, 0.97, 1.0))[r]
                col = _mulc(tint(0, z0 + z, P[r][-1], 0, 0), (k, k, k))
                if r < 2:
                    col = _mixc(col, lash, (1.0 if r == 0 else 0.92) * _sst(-0.05, 0.25, s + 0.12 * c) + 0.30 * (s < 0) * (r == 0))
                C[r].append(col)
        N = _normals(P, lambda i, j: Vec3(P[j][i].x - sx * x0, 0.02, P[j][i].z - z0), True)
        for i, p in enumerate(P[5]):                                 # runs out flush with the cheek and brow
            a = skin_at(abs(p.x), p.z)
            N[5][i] = surf.pn(a if sx > 0 else math.pi - a, p.z)[1]
        self._put(_grid_np(P, N, C, True, "lids"), H, "skin")

    def _model_ear(self, H, skull, sx):
        """Shell-shaped ear: concha, antihelix, scapha and a rolled helix in one surface."""
        base, _ = skull.pn(math.pi / 2 - sx * (math.pi / 2 + 0.13), -0.08)
        ear = H.attachNewNode("ear")
        ear.setPos(base.x - sx * 0.002, base.y, 0.106)
        ear.setHpr(sx * 20.0, -8.0, sx * 4.0)
        n = 22
        rows = ((0.02, -0.0010, 0.60), (0.28, 0.0000, 0.62), (0.50, 0.0062, 0.90), (0.68, 0.0060, 0.88), (0.82, 0.0066, 0.92),
                (0.93, 0.0108, 1.02), (1.00, 0.0092, 1.0), (0.97, 0.0055, 0.90), (0.70, -0.0040, 0.70))
        P, C = [], []
        for f, h, k in rows:
            pr, cr = [], []
            for i in range(n):
                t = TAU * i / n
                c, s = math.cos(t), math.sin(t)                       # c: +1 forward
                ry = 0.0150 * (1.0 - 0.22 * _sst(0.2, -1.0, s)) * (0.80 if c > 0 else 1.0)
                rz = 0.0290 if s > 0 else 0.0285
                hh = h * (1.0 - 0.45 * _sst(0.45, 0.95, c) - 0.45 * _sst(-0.5, -0.95, s) * (f > 0.6))   # flat towards the face, lobe
                pr.append(Vec3(sx * hh, ry * c * f, rz * s * f))
                cr.append(_mulc(NEUTRAL, (k, k * 0.95, k * 0.92)))
            P.append(pr); C.append(cr)
        N = _normals(P, lambda i, j: Vec3(sx if j < 7 else -sx * 0.2, P[j][i].y * 20 * (j > 4), P[j][i].z * 20 * (j > 4)), True)
        self._put(_grid_np(P, N, C, True, "ear"), ear, "skin")

    def _model_brows(self, H, P):
        prof = self._head_prof()[0]
        S = prof.surf()
        col = _mixc(P["hair"], (0.05, 0.035, 0.03, 1), 0.4)
        for sx in (1, -1):
            def at(u, v):
                x = _lerp(0.0125, 0.0500, u)
                z = 0.1335 + 0.0062 * math.sin(math.pi * min(1.0, u * 0.78 + 0.02)) - 0.0030 * u
                z += (v - 0.5) * _lerp(0.0068, 0.0020, u ** 1.5) * min(1.0, 0.55 + 4.0 * u)
                rx, ry, cx, cy, pw = prof.c(z)
                q = min(0.98, x / rx)
                return math.atan2((1.0 - q ** pw) ** (1.0 / pw), sx * q), z
            self._put(S.mesh(at, 12, 3, col, "brow", off=lambda u, v: 0.0002 + 0.0016 * math.sin(math.pi * v) ** 0.5), H, "hair")

    # ---- hair: a shell of varying thickness with overlapping locks laid along the growth direction
    HAIRLINE = {
        "crop": [(0.0, 0.600), (0.40, 0.585), (0.72, 0.500), (0.92, 0.300), (1.08, 0.020), (1.18, -0.130), (1.27, -0.120),
                 (1.36, 0.120), (1.50, 0.260), (1.72, 0.250), (1.92, 0.060), (2.20, -0.280), (2.60, -0.440), (math.pi, -0.480)],
        "swept": [(0.0, 0.600), (0.40, 0.590), (0.72, 0.510), (0.92, 0.310), (1.08, 0.060), (1.18, -0.080), (1.27, -0.070),
                  (1.36, 0.130), (1.50, 0.260), (1.72, 0.250), (1.92, 0.060), (2.20, -0.280), (2.60, -0.440), (math.pi, -0.480)],
        "quiff": [(0.0, 0.680), (0.40, 0.670), (0.70, 0.540), (0.92, 0.300), (1.08, 0.060), (1.18, -0.060), (1.27, -0.050),
                  (1.36, 0.150), (1.50, 0.280), (1.72, 0.260), (1.92, 0.080), (2.20, -0.240), (2.60, -0.400), (math.pi, -0.440)],
        "curtain": [(0.0, 0.640), (0.40, 0.600), (0.70, 0.480), (0.92, 0.250), (1.08, 0.040), (1.20, -0.060), (1.35, 0.000),
                    (1.50, 0.080), (1.72, 0.060), (1.92, -0.040), (2.20, -0.340), (2.60, -0.500), (math.pi, -0.540)],
    }
    PART = {"swept": 0.55, "curtain": 0.05}

    @classmethod
    def _hair_depth(cls, style):
        """Thickness of the hair at (lon, lat) and the hairline latitude."""
        hl = _curve1(cls.HAIRLINE[style])

        def line(lon):
            return hl(abs(_wrap_pi(lon - math.pi / 2)))

        def depth(lon, lat):
            dl = _wrap_pi(lon - math.pi / 2)
            th = abs(dl)
            h0 = line(lon)
            grow = _sst(h0 - 0.01, h0 + (0.42 if style == "quiff" else 0.12), lat)
            if style == "curtain":
                T = _lerp(0.0090, 0.0150, _sst(0.0, 0.7, lat)) + 0.0050 * _g(th - 0.9, 0.5) * _g(lat - 0.55, 0.3)
                T -= 0.0050 * _g(dl - cls.PART[style], 0.09) * _sst(0.4, 0.7, lat) * _sst(1.5, 1.2, lat)
            else:
                fl = _lerp(0.52, 0.66, _sst(0.6, 1.5, th))                  # weight line above the short sides
                top = _sst(fl - 0.22, fl + 0.16, lat)
                T = _lerp(_lerp(0.0012, 0.0050, _sst(h0, fl, lat)), 0.0140, top)
                if style == "quiff":
                    T += 0.0130 * _g(th, 0.75) * _g(lat - 0.80, 0.26) * top
                elif style == "swept":
                    T += 0.0055 * top * _sst(cls.PART[style] + 0.05, cls.PART[style] - 0.7, dl) * _g(th, 1.2)
                    T -= 0.0050 * _g(dl - cls.PART[style], 0.09) * _sst(0.4, 0.7, lat) * _sst(1.5, 1.2, lat)
                else:
                    T += 0.0050 * _g(th, 0.9) * _g(lat - 0.80, 0.30) * top + 0.0030 * _g(lat - 1.2, 0.35)
            return max(0.0006, T * (0.12 + 0.88 * grow))
        return depth, line

    def _model_hair(self, H, P, style, headband):
        skull = self._head_prof()[1]
        depth, line = self._hair_depth(style)
        hair = P["hair"]
        hi, lo = _mixc(hair, (0.80, 0.62, 0.46, 1.0), 0.13), _col(hair, 0.62)
        stubble = _mixc(_mulc(P["tone"], (0.62, 0.60, 0.60)), hair, 0.45)

        # shell
        PP, CC = [], []
        nu, nv = 56, 17
        for j in range(nv + 1):
            pr, cr = [], []
            for i in range(nu):
                lon = TAU * i / nu
                h0 = line(lon) - 0.015
                lat = min(math.pi / 2 - 0.002, h0 + (math.pi / 2 - h0) * (j / nv) ** 0.9)
                T = depth(lon, lat)
                pr.append(skull.pn(lon, lat, T)[0])
                c = _mixc(stubble, lo, _sst(0.0008, 0.0060, T))
                c = _mixc(_col(P["tone"], 0.92), c, min(1.0, 0.25 + 0.42 * j))              # soft hairline
                cr.append(_col(c, 1.0 + 0.10 * math.sin(lon * 31.0 + lat * 5.0) * math.sin(lon * 13.0 - lat * 9.0)))
            PP.append(pr); CC.append(cr)
        self._put(_grid_np(PP, _normals(PP, lambda i, j: PP[j][i] - skull.C, True), CC, True, "shell"), H, "hair")

        rnd = _Rng({"crop": 11, "swept": 19, "quiff": 23, "curtain": 31}[style])
        mid = math.pi / 2

        def lock(path, r, lift, tone, root=0.55):
            """Flat tapered strand through (lon, lat) points; `lift` raises the tip off the shell."""
            pts, ups = [], []
            m = len(path)
            for k, (lon, lat) in enumerate(path):
                f = k / (m - 1)
                la = min(lat, math.pi / 2 - 0.02)
                p, n = skull.pn(lon, la, depth(lon, max(la, line(lon) + 0.06)) - 0.0030 * (1 - f) + lift * f * f + 0.0012 * math.sin(math.pi * f))
                pts.append(p); ups.append(n)
            PL, NL, CL = [], [], []
            ring = ((-1.0, 0.0), (-0.55, 0.75), (0.0, 1.0), (0.55, 0.75), (1.0, 0.0), (0.0, -0.45))
            for k in range(m):
                f = k / (m - 1)
                t = pts[min(m - 1, k + 1)] - pts[max(0, k - 1)]
                t.normalize()
                n = ups[k] - t * ups[k].dot(t); n.normalize()
                b = t.cross(n)
                w = r * (root + (1.90 - root) * f - 1.86 * f ** 2.2) + 0.0004
                hgt = 0.36 * w + 0.0006
                pr, nr, cr = [], [], []
                for bx, up in ring:
                    pr.append(pts[k] + b * (w * bx) + n * (hgt * up))
                    q = n * (0.75 if up >= 0 else -1.0) + b * (bx * 0.75)
                    q.normalize(); nr.append(q)
                    e = 1.0 - 0.34 * abs(bx) ** 2
                    cr.append(_col(_mixc(_mixc(lo, tone, min(1.0, 0.25 + 1.6 * f)), hi, 0.5 * f * f), e))
                PL.append(pr); NL.append(nr); CL.append(cr)
            self._put(_grid_np(PL, NL, CL, True, "lock"), H, "hair")

        def tone():
            q = rnd()
            return hair if q < 0.5 else (_mixc(hair, hi, 0.7) if q < 0.8 else _mixc(hair, lo, 0.5))

        def fan(count, lon, lat, dlon, dlat, r, lift, curve=0.0, m=6, root=0.55):
            """Evenly spread locks: lon / lat start ranges, dlon / dlat travel ranges, sideways curve."""
            for k in range(count):
                u = (k + 0.5) / count
                a0 = mid + _lerp(lon[0], lon[1], u) + rnd(-0.05, 0.05)
                b0 = rnd(*lat)
                da, db, c = rnd(*dlon), rnd(*dlat), rnd(-0.5, 0.5) * 0.10 + curve
                path = [(a0 + da * f + c * math.sin(math.pi * f), b0 + db * f) for f in (i / (m - 1) for i in range(m))]
                lock(path, rnd(*r), rnd(*lift), tone(), root)

        if style in ("crop", "swept", "quiff"):                          # short sides and back, combed down
            fan(13, (1.70, TAU - 1.70), (0.66, 0.90), (-0.10, 0.10), (-0.62, -0.42), (0.0110, 0.0140), (-0.0005, 0.0010))
            fan(11, (1.90, TAU - 1.90), (0.98, 1.20), (-0.15, 0.15), (-0.55, -0.38), (0.0120, 0.0150), (0.0, 0.0015))
            fan(5, (0.95, 1.65), (0.70, 0.86), (-0.02, 0.12), (-0.34, -0.22), (0.0100, 0.0120), (0.0, 0.0010))
            fan(5, (-0.95, -1.65), (0.70, 0.86), (-0.12, 0.02), (-0.34, -0.22), (0.0100, 0.0120), (0.0, 0.0010))
        if style == "crop":                                              # tousled top, fringe falling forward
            low = 0.61 if headband else 0.52
            fan(9, (-2.2, 2.2), (1.30, 1.45), (-0.30, 0.30), (-0.45, -0.30), (0.0125, 0.0150), (0.0010, 0.0040))
            fan(11, (-1.25, 1.25), (1.12, 1.30), (0.05, 0.30), (-0.42, -0.30), (0.0125, 0.0155), (0.0020, 0.0060))
            fan(12, (-1.05, 1.05), (0.96, 1.08), (0.04, 0.22), (low - 1.02, low - 0.94), (0.0110, 0.0140), (0.0030, 0.0080), 0.05)
            fan(7, (-0.75, 0.75), (0.86, 0.94), (-0.20, 0.05), (low - 0.93, low - 0.84), (0.0090, 0.0115), (0.0050, 0.0100), -0.04)
        elif style == "quiff":                                           # brushed up and back from the forehead
            fan(9, (-2.6, 2.6), (1.40, 1.48), (-0.20, 0.20), (-0.50, -0.35), (0.0125, 0.0150), (0.0, 0.0020))
            for row, (la, up) in enumerate(((1.00, 0.44), (0.84, 0.42), (0.68, 0.38))):
                fan(11 - row, (0.85, -0.80), (la, la + 0.05), (-0.50, -0.25), (up, up + 0.12), (0.0110, 0.0140),
                    (0.0060, 0.0150), -0.05, 7, 0.20)
        else:                                                            # parted: locks leave the parting to both sides
            p0 = self.PART[style]
            long_ = style == "curtain"
            for la in (0.62, 0.74, 0.88, 1.02, 1.16, 1.30):
                far, near = (rnd(0.95, 1.15), rnd(0.80, 0.95))
                drop = 0.48 if long_ else 0.16
                for sg, reach in ((-1, far * (1.0 if long_ else 1.45)), (1, near if long_ else near * 0.75)):
                    for q in range(3 if sg < 0 or long_ else 2):
                        b0 = la + rnd(-0.04, 0.04)
                        r1 = reach * rnd(0.80, 1.15)
                        d1 = drop * rnd(0.75, 1.25) + (0.0 if long_ or sg < 0 else 0.22)
                        path = [(mid + p0 + sg * (0.03 + r1 * f), b0 - 0.05 * q + 0.10 * math.sin(math.pi * f) * (sg < 0 or long_)
                                 - d1 * f ** 1.6) for f in (i / 6.0 for i in range(7))]
                        lock(path, rnd(0.0115, 0.0150), rnd(0.0010, 0.0050), tone())
            if long_:                                                    # length over the ears and the neck
                for a0, a1 in ((1.15, 2.05), (-1.15, -2.05)):
                    fan(8, (a0, a1), (0.45, 0.62), (-0.06, 0.06), (-0.52, -0.38), (0.0125, 0.0150), (0.0020, 0.0060))
                fan(12, (2.05, TAU - 2.05), (0.35, 0.60), (-0.08, 0.08), (-0.85, -0.70), (0.0130, 0.0160), (0.0010, 0.0050))
                fan(11, (1.70, TAU - 1.70), (0.95, 1.15), (-0.10, 0.10), (-0.70, -0.50), (0.0130, 0.0160), (0.0, 0.0020))
            else:                                                        # swept fringe over the forehead
                fan(7, (0.42, -0.65), (0.70, 0.78), (-0.55, -0.40), (-0.16, -0.08), (0.0110, 0.0135), (0.0030, 0.0070), 0.0, 7)

    def _model_headband(self, H, P, style, headband):
        skull = self._head_prof()[1]
        depth, _ = self._hair_depth(style)
        stripe = P["shirt"] if _cdist(P["shirt"], headband) > 0.25 else P["accent"]
        hb = _col(headband)
        HALF, n = 0.100, 48

        def centre(lon):
            return 0.455 + 0.050 * (1.0 - math.cos(_wrap_pi(lon - math.pi / 2))) * 0.5

        lift = [max(depth(TAU * i / n + d, centre(TAU * i / n) + f * HALF) for d in (-0.12, 0.0, 0.12) for f in (-1.0, 0.0, 1.0))
                for i in range(n)]
        lift = [(lift[i - 1] + lift[i] + lift[(i + 1) % n]) / 3.0 + 0.0022 for i in range(n)]
        # cross-section: (height -1..1, distance factor, normal tilt, colour)
        dim = _col(hb, 0.72)
        rows = ((-0.98, -0.4, -90.0, dim), (-1.00, 0.6, -55.0, dim), (-0.90, 1.0, -20.0, hb), (-0.20, 1.12, 0.0, hb), (-0.19, 1.12, 0.0, stripe),
                (0.05, 1.12, 0.0, stripe), (0.06, 1.12, 0.0, hb), (0.90, 1.0, 20.0, hb), (1.00, 0.6, 55.0, dim), (0.98, -0.4, 90.0, dim))
        PP, NN, CC = [], [], []
        for v, f, tilt, c in rows:
            pr, nr = [], []
            for i in range(n):
                lon = TAU * i / n
                lat = centre(lon) + v * HALF
                p, nm = skull.pn(lon, lat, lift[i] * min(1.0, f) + 0.0022 * (f - 0.4))
                north = Vec3(-math.sin(lat) * math.cos(lon), -math.sin(lat) * math.sin(lon), math.cos(lat))
                q = nm * math.cos(math.radians(tilt)) + north * math.sin(math.radians(tilt))
                q.normalize()
                pr.append(p); nr.append(q)
            PP.append(pr); NN.append(nr); CC.append([c] * n)
        self._put(_grid_np(PP, NN, CC, True, "band"), H, "band")
        # knot and two tails at the back
        lon = -math.pi / 2
        kp, kn = skull.pn(lon, centre(lon), lift[n * 3 // 4] + 0.003)
        self._put(_ell(0.0095, 0.0065, 0.0105, 12, 8, hb, "knot"), H, "band", pos=kp + kn * 0.002)
        for s, dz, dy in ((1, -0.054, -0.026), (-1, -0.066, -0.020)):
            pts = [kp + kn * 0.002] + [kp + kn * 0.006 + Vec3(s * x, dy * a, dz * b) for x, a, b in (
                (0.008, 0.45, 0.30), (0.014, 0.85, 0.66), (0.020, 1.00, 1.00))]
            self._put(_tube(pts, [0.0050, 0.0085, 0.0095, 0.0085], 8, hb, "tail", flat=0.18, up=Vec3(0, -1, 0)), H, "band")
