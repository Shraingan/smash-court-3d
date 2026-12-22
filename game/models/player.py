"""The badminton player's body: joint skeleton plus procedurally modelled skin, kit, hair and racket.

Purely the rig and its geometry.  Animation lives in anim/ and only touches the joint nodes
(hips, spine, chest, neck, head, sh, el, wr, thigh, shin, foot); joint names and offsets are the
contract between the two."""
import math
from panda3d.core import Vec3, TextNode
from . import racket as RK
from ..view import shaders as _S
from ..anim.skeleton import FORE, HIP_H, SHIN, SHOULDER, THIGH, UPPER
from .surface import (
    GUM_SOLE, HAIR, SHORTS, SKIN, SOCK, _Curve, _Head, _MATS, _PSurf, _Prof, _Rng, _cdist, _col,
    _curve1, _dir_to_ll, _ell, _g, _grid_np, _lerp, _lum, _mixc, _mulc, _slerp, _sst, _tube,
    _wrap_pi)

LHAND_H = -90.0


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
            th = self.hips.attachNewNode("thigh" + side); th.setPos(sx * 0.092, 0, -0.06)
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
        pal = dict(
            shirt=_col(shirt), accent=_col(accent), skin=_col(skin), hair=_col(hair),
            shirt_dark=_col(shirt, 0.60), shirt_deep=_col(shirt, 0.36),
            shorts=SHORTS, shorts_dark=_col(SHORTS, 0.6), white=white,
            acc2=_col(accent) if _cdist(accent, white) > 0.25 else _col(shirt),
            num=(1, 1, 1, 1) if _lum(shirt) < 0.76 else (0.12, 0.14, 0.18, 1),
        )
        self._pal = pal
        self._groups = {}
        self._build_legs(pal)
        self._build_torso(pal, number)
        self._build_arms(pal)
        self._build_head(pal, headband)
        for g in self._groups.values():
            g.flattenStrong()

    def _geo(self, joint, mat):
        key = (joint.getKey(), mat)
        g = self._groups.get(key)
        if g is None:
            g = joint.attachNewNode("geo_" + mat)
            gl, sp = _MATS[mat]
            _S.glossy(g, gl, sp)
            self._groups[key] = g
        return g

    def _put(self, np, joint, mat, pos=None, hpr=None):
        np.reparentTo(self._geo(joint, mat))
        if pos is not None:
            np.setPos(pos)
        if hpr is not None:
            np.setHpr(hpr)
        return np

    # ------------------------------------------------------------ legs & shorts
    def _build_legs(self, P):
        TAU = 2.0 * math.pi
        sh, shd, acc = P["shorts"], P["shorts_dark"], P["accent"]
        skin = P["skin"]

        def shorts_col(a, z, p, u, v):
            # subtle fabric shading: slightly lighter on top of the glutes, darker underneath
            return _col(sh, 0.92 + 0.12 * _sst(-0.13, 0.02, z))

        def pelvis_def(p, a, z):
            back = max(0.0, -math.sin(a))
            p.y -= 0.010 * _g(z + 0.050, 0.040) * back ** 1.5 * (0.6 + 0.4 * _g(abs(p.x) - 0.07, 0.06))
            return p

        pel = _Prof([
            (0.072, 0.134, 0.088, 0.0, 0.002, 2.1),
            (0.030, 0.146, 0.100, 0.0, -0.002, 2.15),
            (-0.010, 0.155, 0.108, 0.0, -0.005, 2.2),
            (-0.050, 0.160, 0.113, 0.0, -0.008, 2.25),
            (-0.090, 0.154, 0.108, 0.0, -0.008, 2.25),
            (-0.118, 0.124, 0.088, 0.0, -0.005, 2.2),
            (-0.136, 0.072, 0.056, 0.0, -0.002, 2.0),
            (-0.146, 0.0005, 0.0005, 0.0, 0.000, 2.0),
        ], deform=pelvis_def)
        ps = pel.surf()
        self._put(ps.mesh(lambda u, v: (TAU * u, _lerp(-0.146, 0.072, v)), 36, 12, shorts_col, "pelvis", wrap=True),
                  self.hips, "shorts")
        for sx in (1, -1):
            a0 = 0.0 if sx > 0 else math.pi
            self._put(ps.mesh(lambda u, v, a0=a0: (a0 + (u - 0.5) * 0.17, _lerp(-0.118, -0.0, v)), 2, 6, acc,
                              "hipstripe", off=0.0014), self.hips, "shorts")

        # shorts leg: slightly flared tube with rolled hem + outer accent stripe
        for side, sx in (("R", 1), ("L", -1)):
            th, kn, ft = self.thigh[side], self.shin[side], self.foot[side]
            leg = _Prof([
                (0.005, 0.062, 0.066, -sx * 0.016, -0.004),
                (-0.040, 0.078, 0.084, -sx * 0.008, -0.006),
                (-0.100, 0.087, 0.092, -sx * 0.003, -0.006),
                (-0.180, 0.090, 0.094, -sx * 0.001, -0.004),
                (-0.236, 0.093, 0.096, 0.0, -0.002),
            ], power=2.1)
            ls = leg.surf()
            self._put(ls.mesh(lambda u, v: (TAU * u, _lerp(-0.236, 0.005, v)), 24, 8, shorts_col, "shortleg", wrap=True),
                      th, "shorts")
            self._put(ls.lip(lambda u: TAU * u, -0.236, -1, 0.0028, 0.0, 24, _col(sh, 0.9), shd, "shorthem"), th, "shorts")
            a_out = 0.0 if sx > 0 else math.pi
            self._put(ls.mesh(lambda u, v, a=a_out: (a + (u - 0.5) * 0.20, _lerp(-0.228, 0.0, v)), 2, 8, acc,
                              "legstripe", off=0.0015), th, "shorts")
            self._put(ls.mesh(lambda u, v, a=a_out: (a + sx * 0.135 + (u - 0.5) * 0.035, _lerp(-0.228, 0.0, v)), 1, 8,
                              P["shirt"], "legpip", off=0.0015), th, "shorts")

            # thigh (only the part below the hem is visible; top kept inside the shorts)
            def thigh_def(p, a, z, sx=sx):
                f = -z / THIGH
                sa, ca = math.sin(a), math.cos(a)
                med = max(0.0, -ca * sx)            # medial side
                front = max(0.0, sa)
                back = max(0.0, -sa)
                # vastus medialis teardrop just above the knee (front-inner)
                vm = 0.0065 * _g(f - 0.84, 0.10) * (med * front) ** 0.8 * 1.6
                p.x += -sx * vm * 0.6; p.y += vm * 0.8
                # rectus / vastus lateralis sweep
                p.y += 0.0035 * _g(f - 0.62, 0.20) * front ** 2
                p.x += sx * 0.003 * _g(f - 0.55, 0.22) * max(0.0, ca * sx) ** 2
                # hamstring tendons framing the back of the knee
                p.y -= 0.0030 * _g(f - 0.90, 0.07) * back ** 2 * (0.4 + _g(abs(p.x) - 0.024, 0.012))
                return p

            tp = _Prof([
                (-0.10, 0.078, 0.081, 0.0, 0.003),
                (-0.20, 0.076, 0.080, 0.0, 0.004),
                (-0.28, 0.068, 0.071, 0.0, 0.003),
                (-0.35, 0.057, 0.059, 0.0, 0.002),
                (-0.405, 0.049, 0.051, 0.0, 0.000),
                (-0.432, 0.045, 0.047, 0.0, -0.002),
            ], deform=thigh_def)
            self._put(tp.surf().mesh(lambda u, v: (TAU * u, _lerp(-0.432, -0.12, v)), 24, 11, skin, "thigh", wrap=True),
                      th, "skin")
            # patella rides with the thigh end, knee ball fills the joint
            self._put(_ell(0.020, 0.010, 0.025, 10, 6, skin, "patella"), th, "skin", pos=Vec3(0, 0.041, -THIGH + 0.014))
            self._put(_ell(0.046, 0.049, 0.048, 14, 8, skin, "kneeball"), kn, "skin", pos=Vec3(0, -0.002, 0.0))

            def shin_def(p, a, z, sx=sx):
                f = -z / SHIN
                sa, ca = math.sin(a), math.cos(a)
                back = max(0.0, -sa)
                med = max(0.0, -ca * sx)
                lat = max(0.0, ca * sx)
                # gastrocnemius: medial head larger / lower than lateral head
                gm = 0.0075 * _g(f - 0.30, 0.13) * back ** 1.3 * (0.55 + 0.6 * med)
                gl = 0.0055 * _g(f - 0.24, 0.11) * back ** 1.3 * (0.4 + 0.6 * lat)
                p.y -= gm + gl
                p.x += -sx * 0.0035 * _g(f - 0.30, 0.14) * med * back
                # tibial crest
                p.y += 0.0022 * _g(f - 0.45, 0.30) * max(0.0, sa) ** 6
                return p

            sp = _Prof([
                (0.015, 0.046, 0.048, 0.0, 0.000),
                (-0.040, 0.049, 0.051, 0.0, -0.004),
                (-0.100, 0.052, 0.056, 0.0, -0.009),
                (-0.160, 0.050, 0.054, 0.0, -0.009),
                (-0.240, 0.041, 0.044, 0.0, -0.006),
                (-0.320, 0.034, 0.036, 0.0, -0.003),
                (-0.400, 0.031, 0.033, 0.0, 0.000),
                (-0.455, 0.032, 0.035, 0.0, 0.002),
            ], deform=shin_def)
            ss = sp.surf()
            sock_top = -SHIN + 0.150
            self._put(ss.mesh(lambda u, v: (TAU * u, _lerp(sock_top - 0.02, 0.015, v)), 24, 11, skin, "shin", wrap=True),
                      kn, "skin")

            # crew sock with ribbed cuff, two stripes and a rolled top
            def sock_off(a, z):
                ank = _g(z + SHIN - 0.004, 0.012) * _g(math.cos(a) - math.copysign(1.0, math.cos(a)), 0.5)
                return 0.0032 + 0.0014 * _sst(sock_top - 0.034, sock_top - 0.028, z) + 0.0035 * ank

            sk = sp.surf(off=sock_off)

            def sock_col(a, z, p, u, v):
                rib = 1.0 - 0.035 * (0.5 + 0.5 * math.cos(a * 24.0)) * _sst(sock_top - 0.036, sock_top - 0.030, z)
                return _col(SOCK, rib * (0.96 + 0.04 * _sst(-SHIN - 0.02, sock_top, z)))

            self._put(sk.mesh(lambda u, v: (TAU * u, _lerp(-SHIN - 0.03, sock_top, v)), 24, 8, sock_col, "sock", wrap=True),
                      kn, "sock")
            self._put(sk.lip(lambda u: TAU * u, sock_top, +1, 0.0024, 0.0, 24, _col(SOCK, 0.97), _col(SOCK, 0.8), "sockroll"),
                      kn, "sock")
            for zc, hgt, c in ((sock_top - 0.013, 0.006, P["shirt"]), (sock_top - 0.023, 0.004, P["acc2"])):
                self._put(sk.mesh(lambda u, v, zc=zc, hgt=hgt: (TAU * u, zc + hgt * (v - 0.5)), 24, 1, c, "sockstripe",
                                  off=0.0008, wrap=True), kn, "sock")
            self._build_shoe(ft, P, sx)

    # ------------------------------------------------------------ court shoe
    def _build_shoe(self, ft, P, sx):
        TAU = 2.0 * math.pi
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

    # ------------------------------------------------------------ torso / jersey
    def _build_torso(self, P, number):
        TAU = 2.0 * math.pi
        shirt, dark, deep, acc = P["shirt"], P["shirt_dark"], P["shirt_deep"], P["accent"]

        def tdef(p, a, z):
            sa, ca = math.sin(a), math.cos(a)
            front, back = max(0.0, sa), max(0.0, -sa)
            ax = abs(p.x)
            # pectorals (crisper lower edge) + sternum valley
            pz = z - 0.352
            pec = math.exp(-(pz / (0.036 if pz < 0 else 0.065)) ** 2) * _g(ax - 0.062, 0.060)
            p.y += 0.0052 * pec * front ** 1.2
            p.y -= 0.0022 * _g(p.x, 0.016) * _g(z - 0.33, 0.07) * front ** 3
            # flat stomach, slight lower-back curve
            p.y -= 0.0025 * _g(z - 0.10, 0.08) * front ** 2
            p.y += 0.0045 * _g(z - 0.11, 0.09) * back ** 2
            # scapulae + spine groove
            sc = _g(z - 0.370, 0.055) * _g(ax - 0.078, 0.040)
            p.y -= 0.0080 * sc * back ** 1.2
            p.y += 0.0030 * _g(p.x, 0.014) * _g(z - 0.28, 0.16) * back ** 4
            # lat flare
            p.x += math.copysign(0.0050, p.x) * _g(z - 0.30, 0.06) * (1.0 - abs(sa)) ** 1.5
            # deltoid / shoulder mass around the shoulder joints (keeps the sleeve cap inside)
            side = abs(ca) ** 2.5
            dl = _g(z - 0.415, 0.042) * side
            p.x += math.copysign(0.016, p.x) * dl
            p.y += 0.012 * dl * math.copysign(min(1.0, abs(sa) * 3.0), sa) * (0.8 if sa > 0 else 1.0)
            return p

        T = _Prof([
            (-0.105, 0.181, 0.134, 0.0, -0.003, 2.15),
            (-0.060, 0.172, 0.125, 0.0, -0.004, 2.15),
            (0.000, 0.160, 0.113, 0.0, -0.002, 2.15),
            (0.070, 0.149, 0.104, 0.0, 0.000, 2.15),
            (0.150, 0.150, 0.104, 0.0, 0.003, 2.2),
            (0.230, 0.162, 0.110, 0.0, 0.006, 2.25),
            (0.300, 0.176, 0.115, 0.0, 0.008, 2.3),
            (0.360, 0.182, 0.116, 0.0, 0.007, 2.35),
            (0.405, 0.175, 0.110, 0.0, 0.003, 2.4),
            (0.440, 0.150, 0.095, 0.0, -0.002, 2.4),
            (0.465, 0.110, 0.078, 0.0, -0.004, 2.3),
            (0.482, 0.075, 0.065, 0.0, -0.004, 2.1),
            (0.497, 0.063, 0.059, 0.0, -0.004, 2.0),
        ], deform=tdef)
        ab = T.surf(off=lambda a, z: -0.0025 * _sst(0.17, 0.215, z))
        ch = T.surf(off=lambda a, z: -0.0040 * (1.0 - _sst(0.17, 0.215, z)))

        def jcol(a, z, p, u, v):
            k = 0.98 + 0.06 * _sst(-0.10, 0.40, z)
            d = (p.x * 0.80 + p.z * 0.60) / 0.11
            k *= 1.0 + 0.030 * math.sin(d * TAU) * _sst(0.42, 0.25, z)
            return _col(shirt, k)

        g_sp = self._geo(self.spine, "jersey")
        g_ch = self._geo(self.chest, "jersey").attachNewNode("spine_space")
        g_ch.setZ(-0.22)

        def put_sp(np):
            np.reparentTo(g_sp)

        def put_ch(np):
            np.reparentTo(g_ch)

        put_sp(ab.mesh(lambda u, v: (TAU * u, _lerp(-0.105, 0.215, v)), 44, 18, jcol, "abdomen", wrap=True))
        put_ch(ch.mesh(lambda u, v: (TAU * u, _lerp(0.170, 0.497, v)), 44, 20, jcol, "chest", wrap=True))
        # hem band + rolled hem
        put_sp(ab.mesh(lambda u, v: (TAU * u, _lerp(-0.105, -0.093, v)), 48, 1, dark, "hemband", off=0.0010, wrap=True))
        put_sp(ab.lip(lambda u: TAU * u, -0.105, -1, 0.0026, 0.0010, 48, dark, deep, "hem"))
        put_sp(ab.mesh(lambda u, v: (TAU * u, _lerp(-0.091, -0.085, v)), 48, 1, acc, "hemline", off=0.0016, wrap=True))

        hw = _curve1([(-0.105, 0.19), (0.05, 0.150), (0.20, 0.168), (0.30, 0.215), (0.36, 0.255)])

        def ragw(z):
            return 1.22 * max(0.0, min(1.0, (z - 0.345) / 0.150)) ** 0.72

        for sd in (1, -1):
            a0 = 0.0 if sd > 0 else math.pi
            # accent side panels (armpit -> hem), split across the two torso pieces
            put_sp(ab.mesh(lambda u, v, a0=a0: (a0 + (2 * u - 1) * hw(_lerp(-0.093, 0.215, v)), _lerp(-0.093, 0.215, v)),
                           6, 14, acc, "sidepanel", off=0.0014))
            put_ch(ch.mesh(lambda u, v, a0=a0: (a0 + (2 * u - 1) * hw(_lerp(0.17, 0.365, v)), _lerp(0.17, 0.365, v)),
                           6, 9, acc, "sidepanel", off=0.0014))
            # thin dark keyline along the panel edges
            for e in (-1, 1):
                put_sp(ab.mesh(lambda u, v, a0=a0, e=e: (a0 + e * (hw(_lerp(-0.093, 0.215, v)) + 0.022 * u), _lerp(-0.093, 0.215, v)),
                               1, 14, deep, "panelkey", off=0.0014))
                put_ch(ch.mesh(lambda u, v, a0=a0, e=e: (a0 + e * (hw(_lerp(0.17, 0.352, v)) + 0.022 * u), _lerp(0.17, 0.352, v)),
                               1, 9, deep, "panelkey", off=0.0014))
            # raglan shoulder yoke in the deep colour + accent seam piping
            put_ch(ch.mesh(lambda u, v, a0=a0: (a0 + (2 * u - 1) * ragw(_lerp(0.345, 0.497, v)), _lerp(0.345, 0.497, v)),
                           12, 10, dark, "yoke", off=0.0019))
            for e in (-1, 1):
                put_ch(ch.mesh(lambda u, v, a0=a0, e=e: (a0 + e * (ragw(_lerp(0.352, 0.494, v)) + 0.042 * u), _lerp(0.352, 0.494, v)),
                               1, 14, acc, "raglanpip", off=0.0024))

        # small generic chevron emblem on the right chest
        for k, (dz, wdt) in enumerate(((0.0, 0.010), (-0.014, 0.008))):
            def chev(u, v, dz=dz, wdt=wdt):
                a = math.pi / 2 - 0.46 + (u - 0.5) * 0.30
                zc = 0.392 + dz - 0.040 * abs(2 * u - 1)
                return a, zc + (v - 0.5) * wdt
            put_ch(ch.mesh(chev, 8, 1, acc if k == 0 else dark, "emblem", off=0.0024))

        # ---- crew collar with a short front notch (separate ring around the neck base)
        def zb(a):
            sa = math.sin(a)
            return 0.474 - 0.010 * max(0.0, sa) ** 2 + 0.004 * max(0.0, -sa) ** 2

        def col_h(a):
            da = _wrap_pi(a - math.pi / 2)
            return 0.0175 - 0.011 * _g(da, 0.11)

        def collar_fn(a, t):
            z0 = zb(a)
            pb, nb = ch.pn(a, z0)
            axis = T.axis(z0)
            d = Vec3(pb.x - axis.x, pb.y - axis.y, 0.0); d.normalize()
            r0 = Vec3(pb.x - axis.x, pb.y - axis.y, 0).length() + 0.0012
            rt = 0.0595 + 0.002 * abs(math.cos(a))
            z = z0 + col_h(a) * t
            rr = _lerp(r0, rt, _sst(0.0, 1.0, t ** 0.8)) + 0.0025 * math.sin(math.pi * t)
            return Vec3(axis.x + d.x * rr, axis.y + d.y * rr, z)

        cs = _PSurf(collar_fn, lambda s, t, p: Vec3(p.x, p.y + 0.004, 0.0), 1e-4, 1e-4)
        put_ch(cs.mesh(lambda u, v: (TAU * u, v), 40, 4, acc, "collar", wrap=True))
        put_ch(cs.lip(lambda u: TAU * u, 1.0, +1, 0.0022, 0.0, 40, acc, deep, "collar_roll", inner=0.8))
        put_ch(cs.mesh(lambda u, v: (TAU * u, _lerp(0.0, 0.16, v)), 40, 1, dark, "collar_base", off=0.0006, wrap=True))

        # ---- numbers (TextNodes keep the names "num" / "chest_num")
        pb, nb = ch.pn(-math.pi / 2, 0.30)
        tn = TextNode("num"); tn.setText(number); tn.setAlign(TextNode.ACenter)
        tn.setTextColor(*P["num"])
        self._num = self.chest.attachNewNode(tn)
        self._num.setPos(0, pb.y - 0.0045, 0.022); self._num.setScale(0.180)
        self._num.setLightOff(1); self._num.setShaderOff(1); self._num.setDepthOffset(2)
        bold = self._num.attachNewNode(tn.generate()); bold.setX(0.028)

        a_cn, z_cn = math.pi / 2 + 0.46, 0.378
        cp, cn = ch.pn(a_cn, z_cn)
        cn_h = math.degrees(math.atan2(cn.x, -cn.y))
        tnf = TextNode("chest_num"); tnf.setText(number); tnf.setAlign(TextNode.ACenter)
        tnf.setTextColor(*P["num"])
        self._num_front = self.chest.attachNewNode(tnf)
        self._num_front.setPos(cp.x + cn.x * 0.004, cp.y + cn.y * 0.004, z_cn - 0.22 - 0.020)
        self._num_front.setHpr(cn_h, 0, 0)
        self._num_front.setScale(0.052)
        self._num_front.setLightOff(1); self._num_front.setShaderOff(1); self._num_front.setDepthOffset(2)
        bold_f = self._num_front.attachNewNode(tnf.generate()); bold_f.setX(0.034)

        # ---- neck (sits on the neck joint; never rotates relative to the chest)
        skin = P["skin"]

        def neck_def(p, a, z):
            sa = math.sin(a)
            p.y += 0.0035 * _g(z - 0.050, 0.010) * _g(p.x, 0.010) * max(0.0, sa) ** 4      # larynx
            # sternocleidomastoid ridges
            for s in (1, -1):
                xc = s * _lerp(0.012, 0.034, _sst(0.08, -0.02, z))
                w = _g(p.x - xc, 0.010) * max(0.0, sa) ** 2
                p.y += 0.0022 * w * _sst(-0.02, 0.06, z)
            return p

        npf = _Prof([
            (-0.040, 0.062, 0.058, 0.0, -0.006),
            (-0.005, 0.056, 0.054, 0.0, -0.004),
            (0.030, 0.051, 0.051, 0.0, -0.001),
            (0.065, 0.049, 0.051, 0.0, 0.003),
            (0.100, 0.047, 0.049, 0.0, 0.004),
            (0.150, 0.043, 0.046, 0.0, 0.002),
        ], deform=neck_def)

        def neck_col(a, z, p, u, v):
            ao = 1.0 - 0.16 * _sst(0.035, 0.085, z) * max(0.0, math.sin(a)) ** 0.7
            ao *= 1.0 - 0.10 * _sst(0.0, -0.035, z)
            return _col(skin, ao)

        self._put(npf.surf().mesh(lambda u, v: (TAU * u, _lerp(-0.040, 0.150, v)), 28, 10, neck_col, "neck", wrap=True),
                  self.neck, "skin")

    # ------------------------------------------------------------ arms & hands
    def _build_arms(self, P):
        TAU = 2.0 * math.pi
        skin, dark, deep, acc, shirt = P["skin"], P["shirt_dark"], P["shirt_deep"], P["accent"], P["shirt"]
        wb_stripe = shirt if _cdist(shirt, acc) > 0.25 else dark
        for side, sx in (("R", 1), ("L", -1)):
            s, e, w = self.sh[side], self.el[side], self.wr[side]
            slp = _Prof([
                (0.036, 0.0004, 0.0004, sx * 0.010, 0.0),
                (0.031, 0.028, 0.029, sx * 0.009, 0.0),
                (0.020, 0.044, 0.046, sx * 0.007, 0.0),
                (0.004, 0.055, 0.057, sx * 0.004, 0.0),
                (-0.020, 0.062, 0.063, sx * 0.002, 0.0),
                (-0.070, 0.062, 0.062, sx * 0.001, 0.0),
                (-0.120, 0.0605, 0.0605, 0.0, 0.0),
                (-0.150, 0.0595, 0.0595, 0.0, 0.0),
            ])
            ss = slp.surf()
            self._put(ss.mesh(lambda u, v: (TAU * u, _lerp(-0.150, 0.036, v)), 24, 11, dark, "sleeve", wrap=True), s, "jersey")
            self._put(ss.lip(lambda u: TAU * u, -0.150, -1, 0.0024, 0.0, 24, dark, deep, "sleevehem"), s, "jersey")
            self._put(ss.mesh(lambda u, v: (TAU * u, _lerp(-0.138, -0.130, v)), 24, 1, acc, "cuffline", off=0.0011,
                              wrap=True), s, "jersey")

            def up_def(p, a, z):
                f = -z / UPPER
                sa = math.sin(a)
                p.y += 0.0050 * _g(f - 0.58, 0.17) * max(0.0, sa) ** 2            # biceps
                p.y -= 0.0042 * _g(f - 0.42, 0.20) * max(0.0, -sa) ** 2           # triceps
                return p

            upf = _Prof([
                (-0.060, 0.047, 0.048), (-0.120, 0.049, 0.050, 0.0, 0.001), (-0.180, 0.046, 0.049, 0.0, 0.002),
                (-0.240, 0.041, 0.043, 0.0, 0.001), (-0.285, 0.037, 0.038), (-0.305, 0.034, 0.035),
            ], deform=up_def)
            self._put(upf.surf().mesh(lambda u, v: (TAU * u, _lerp(-0.305, -0.070, v)), 20, 9, skin, "upperarm", wrap=True),
                      s, "skin")
            self._put(_ell(0.0365, 0.0365, 0.037, 14, 8, skin, "elbowball"), e, "skin")

            def fo_def(p, a, z):
                sa, ca = math.sin(a), math.cos(a)
                p.y -= 0.0042 * _g(z + 0.004, 0.016) * max(0.0, -sa) ** 3          # olecranon
                p.x += sx * 0.0030 * _g(z + 0.055, 0.035) * max(0.0, ca * sx) * max(0.0, sa + 0.3)   # brachioradialis
                return p

            fof = _Prof([
                (0.020, 0.035, 0.035), (-0.020, 0.041, 0.040, 0.0, -0.001), (-0.060, 0.0435, 0.040, 0.0, 0.001),
                (-0.110, 0.040, 0.036), (-0.170, 0.0335, 0.030), (-0.220, 0.0285, 0.0245), (-0.250, 0.0262, 0.0222),
                (-0.266, 0.0180, 0.0150),
            ], deform=fo_def)
            fs = fof.surf()
            self._put(fs.mesh(lambda u, v: (TAU * u, _lerp(-0.180, 0.020, v)), 20, 9, skin, "forearm", wrap=True), e, "skin")
            # terry wristband with rolled edges and a centre stripe
            wz0, wz1 = -FORE + 0.012, -FORE + 0.066
            wbs = fof.surf(off=lambda a, z: 0.0065)
            self._put(wbs.mesh(lambda u, v: (TAU * u, _lerp(wz0, wz1, v)), 24, 4, acc, "wristband", wrap=True), e, "terry")
            self._put(wbs.lip(lambda u: TAU * u, wz1, +1, 0.0032, 0.0, 24, acc, _col(acc, 0.8), "wb_top", inner=0.004), e, "terry")
            self._put(wbs.lip(lambda u: TAU * u, wz0, -1, 0.0032, 0.0, 24, acc, _col(acc, 0.8), "wb_bot", inner=0.004), e, "terry")
            self._put(wbs.mesh(lambda u, v: (TAU * u, _lerp(-FORE + 0.034, -FORE + 0.044, v)), 24, 1, wb_stripe, "wb_stripe",
                               off=0.0007, wrap=True), e, "terry")
            # skin between band and hand
            self._put(fs.mesh(lambda u, v: (TAU * u, _lerp(-0.266, wz0 + 0.004, v)), 20, 3, skin, "wrist", wrap=True), e, "skin")
            if side == "R":
                self._grip_hand(w, P)
            else:
                self._relaxed_hand(w, P)

    def _grip_hand(self, w, P):
        """Right hand closed around the racket handle (handle axis = wrist -Z, string normal = Y)."""
        skin = P["skin"]
        knuck = _col(skin, 0.97)
        self._put(_ell(0.0235, 0.0215, 0.022, 12, 6, skin, "wristball"), w, "skin", pos=Vec3(0.0, -0.004, -0.004))
        palm = _Prof([
            (0.010, 0.0004, 0.0004, -0.002, -0.016, 2.0),
            (-0.004, 0.024, 0.016, -0.002, -0.017, 2.3),
            (-0.030, 0.029, 0.0185, -0.001, -0.017, 2.5),
            (-0.070, 0.029, 0.0185, 0.000, -0.017, 2.5),
            (-0.098, 0.025, 0.0165, 0.001, -0.016, 2.4),
            (-0.116, 0.0004, 0.0004, 0.001, -0.014, 2.0),
        ])
        self._put(palm.surf().mesh(lambda u, v: (2 * math.pi * u, _lerp(-0.116, 0.010, v)), 18, 9, skin, "palm", wrap=True),
                  w, "skin")
        fingers = ((-0.099, 0.0084, 150.0), (-0.078, 0.0090, 165.0), (-0.057, 0.0086, 165.0), (-0.037, 0.0076, 158.0))
        for zk, rk, end in fingers:
            R = 0.0158 + rk * 0.92
            pts, rad = [], []
            angs = [-62.0, -25.0, 15.0, 55.0, 95.0, 130.0, end]
            for k, ang in enumerate(angs):
                aa = math.radians(ang)
                rr = R * (1.0 if ang < 120 else 0.97)
                pts.append(Vec3(rr * math.cos(aa), rr * math.sin(aa), zk - 0.004 * (ang + 60.0) / 220.0))
                rad.append(rk * _lerp(1.04, 0.80, k / (len(angs) - 1)))
            self._put(_tube(pts, rad, 7, skin, "finger"), w, "skin")
            # knuckle bump on the back of the hand
            aa = math.radians(-58.0)
            self._put(_ell(rk * 0.95, rk * 0.95, rk * 1.05, 8, 4, knuck, "knuckle"), w, "skin",
                      pos=Vec3(R * 0.96 * math.cos(aa), R * 0.96 * math.sin(aa), zk))
        thumb = [Vec3(-0.018, -0.020, -0.010), Vec3(-0.026, -0.007, -0.030), Vec3(-0.0255, 0.006, -0.050),
                 Vec3(-0.0195, 0.0150, -0.066), Vec3(-0.0125, 0.0200, -0.076)]
        self._put(_tube(thumb, [0.0125, 0.0115, 0.0100, 0.0090, 0.0082], 10, skin, "thumb"), w, "skin")
        self._put(_ell(0.0150, 0.0130, 0.0230, 10, 6, skin, "thenar"), w, "skin", pos=Vec3(-0.015, -0.014, -0.026))

    def _relaxed_hand(self, w, P):
        """Left hand: relaxed open hand, fingers grouped and softly curled, thumb separated."""
        skin = P["skin"]
        hand = w.attachNewNode("lhand")
        hand.setH(LHAND_H)
        w = hand
        self._put(_ell(0.0235, 0.0185, 0.022, 12, 6, skin, "wristball"), w, "skin", pos=Vec3(0.0, 0.0, -0.002))
        palm = _Prof([
            (0.008, 0.0004, 0.0004, 0.0, 0.003, 2.0),
            (-0.006, 0.027, 0.0135, 0.0, 0.003, 2.4),
            (-0.040, 0.035, 0.0150, 0.001, 0.004, 2.6),
            (-0.072, 0.038, 0.0135, 0.001, 0.005, 2.6),
            (-0.088, 0.034, 0.0110, 0.001, 0.006, 2.4),
            (-0.100, 0.0004, 0.0004, 0.001, 0.007, 2.0),
        ])
        self._put(palm.surf().mesh(lambda u, v: (2 * math.pi * u, _lerp(-0.100, 0.008, v)), 18, 9, skin, "palm", wrap=True),
                  w, "skin")
        for xk, ln, rk in ((0.025, 0.070, 0.0078), (0.0085, 0.080, 0.0082), (-0.008, 0.076, 0.0078), (-0.0235, 0.060, 0.0068)):
            pts, rad = [], []
            for k in range(6):
                f = k / 5.0
                curl = f * f
                pts.append(Vec3(xk * (1.0 + 0.08 * f), 0.006 + 0.020 * curl, -0.080 - ln * (f - 0.18 * curl * f)))
                rad.append(rk * _lerp(1.0, 0.78, f))
            self._put(_tube(pts, rad, 7, skin, "lfinger"), w, "skin")
        thumb = [Vec3(0.022, 0.006, -0.016), Vec3(0.034, 0.015, -0.036), Vec3(0.036, 0.026, -0.055),
                 Vec3(0.031, 0.034, -0.069)]
        self._put(_tube(thumb, [0.0115, 0.0105, 0.0090, 0.0078], 10, skin, "thumb"), w, "skin")
        self._put(_ell(0.0140, 0.0120, 0.0220, 10, 6, skin, "thenar"), w, "skin", pos=Vec3(0.019, 0.010, -0.030))

    # ------------------------------------------------------------ head, face & hair
    def _build_head(self, P, headband):
        skin, hair = P["skin"], P["hair"]
        style = "crop" if headband else "swept"
        H = self.head

        def face(p):
            x, y, z = p.x, p.y, p.z
            fr = _sst(0.0, 0.05, y)
            if fr <= 0.0:
                return p
            ax = abs(x)
            dy = 0.0
            # nose: bridge -> tip -> columella, alae
            nh, ns = nose_c(z)
            dy += nh * _g(x, ns)
            dy += 0.0042 * _g(ax - 0.0125, 0.0055) * _g(z - 0.0875, 0.0060)
            # brow ridge & glabella
            dy += 0.0038 * _g(z - 0.137, 0.008) * _g(ax - 0.028, 0.026)
            # eye sockets
            dy -= 0.0090 * _g(ax - 0.0325, 0.0145) * _g(z - 0.1185, 0.0098)
            # lips, mentolabial groove, chin
            dy += 0.0046 * _g(z - 0.0630, 0.0042) * _g(x, 0.0165)
            dy += 0.0052 * _g(z - 0.0530, 0.0044) * _g(x, 0.0145)
            dy -= 0.0024 * _g(z - 0.0430, 0.0040) * _g(x, 0.0150)
            dy += 0.0050 * _g(z - 0.0235, 0.0110) * _g(x, 0.0200)
            # philtrum
            dy += 0.0010 * _g(z - 0.0725, 0.0040) * _g(ax - 0.0042, 0.0022)
            # cheekbones (outward) and hollow cheeks (inward)
            rad = (0.0042 * _g(ax - 0.050, 0.014) * _g(z - 0.100, 0.012)
                   - 0.0032 * _g(ax - 0.050, 0.013) * _g(z - 0.068, 0.012))
            q = Vec3(p)
            q.y += dy * fr
            q.x += math.copysign(rad * fr * 0.8, x)
            q.y += rad * fr * 0.6
            return q

        nose_cv = _Curve([(0.0790, 0.0, 0.0090), (0.0840, 0.0100, 0.0092), (0.0895, 0.0172, 0.0094),
                          (0.0960, 0.0162, 0.0078), (0.1100, 0.0108, 0.0062), (0.1250, 0.0066, 0.0060),
                          (0.1370, 0.0030, 0.0072), (0.1460, 0.0, 0.0080)])

        def nose_c(z):
            if z < 0.0790 or z > 0.1460:
                return 0.0, 0.01
            return nose_cv(z)

        hd = _Head([
            (0.000, 0.012, 0.012, 0.042, 2.0),
            (0.008, 0.028, 0.026, 0.036, 2.0),
            (0.020, 0.044, 0.046, 0.026, 2.1),
            (0.038, 0.060, 0.068, 0.014, 2.15),
            (0.060, 0.069, 0.085, 0.007, 2.15),
            (0.085, 0.074, 0.094, 0.003, 2.15),
            (0.112, 0.077, 0.098, -0.001, 2.1),
            (0.142, 0.0785, 0.100, -0.005, 2.05),
            (0.172, 0.0760, 0.097, -0.009, 2.0),
            (0.198, 0.0670, 0.086, -0.011, 2.0),
            (0.218, 0.0480, 0.062, -0.012, 2.0),
            (0.229, 0.0200, 0.026, -0.012, 2.0),
            (0.232, 0.0010, 0.0012, -0.012, 2.0),
        ], face=face)
        self._hd = hd
        lip_c = _mulc(skin, (0.86, 0.62, 0.62))

        def head_col(s, t, p, u, v):
            x, y, z = p.x, p.y, p.z
            ax = abs(x)
            fr = _sst(0.0, 0.06, y)
            c = skin
            wl = _g(z - 0.0575, 0.0068) * _g(x, 0.0175) * fr
            c = _mixc(c, lip_c, wl * 0.85)
            k = 1.0
            k *= 1.0 - 0.30 * _g(z - 0.0578, 0.0016) * _g(x, 0.0150) * fr                     # mouth line
            k *= 1.0 - 0.12 * _g(ax - 0.0315, 0.0150) * _g(z - 0.1185, 0.0110) * fr           # socket AO
            k *= 1.0 - 0.35 * _g(ax - 0.0085, 0.0040) * _g(z - 0.0815, 0.0028) * fr           # nostrils
            k *= 1.0 - 0.14 * _sst(0.045, 0.0, z) * _sst(0.05, -0.01, y)                       # under jaw
            c = _col(c, k)
            blush = _g(ax - 0.046, 0.016) * _g(z - 0.084, 0.014) * fr
            c = _mixc(c, _mulc(skin, (1.02, 0.88, 0.86)), blush * 0.25)
            # subtle beard shadow on the jaw/chin
            beard = _sst(0.072, 0.040, z) * _sst(-0.03, 0.02, y) * (1.0 - wl)
            c = _mixc(c, _mulc(skin, (0.86, 0.84, 0.86)), beard * 0.22)
            return c

        def lon_map(u):
            t = 2.0 * u - 1.0
            return math.pi / 2 + math.pi * (0.36 * t + 0.64 * t * t * t)

        def lat_map(v):
            t = 2.0 * v - 1.0
            s = 0.46 * t + 0.54 * t * t * t
            c = -0.12
            return c + s * (math.pi / 2 - c) if s > 0 else c + s * (math.pi / 2 + c)

        hs = hd.surf()
        self._put(hs.mesh(lambda u, v: (lon_map(u), lat_map(v)), 50, 38, head_col, "head", wrap=True), H, "skin")

        # ---- eyes: eyeball + iris + pupil + catchlight, upper/lower lids with lash line, brows
        sclera = (0.95, 0.94, 0.92, 1.0)
        iris_c = (0.25, 0.16, 0.09, 1.0)
        lid_c = _col(skin, 0.93)
        lash = (0.07, 0.05, 0.05, 1.0)
        for sx in (1, -1):
            tgt = Vec3(sx * 0.0325, 0.12, 0.1185)
            d = tgt - hd.C; d.normalize()
            ps = hd.full(*_dir_to_ll(d))
            ec = Vec3(sx * 0.0325, ps.y - 0.0068, 0.1185)
            eye = H.attachNewNode("eye")
            eye.setPos(ec); eye.setH(-sx * 8.0)
            ER = 0.0124
            self._put(_ell(ER, ER, ER, 12, 8, sclera, "eyeball"), eye, "eye")
            # iris / pupil as shallow caps facing +Y (rotate the cap's +Z onto +Y)
            self._put(_ell(0.0064, 0.0064, 0.0064, 12, 3, iris_c, "iris", zmin=0.6), eye, "eye",
                      pos=Vec3(0, ER - 0.0064 * 0.6 - 0.0012, 0), hpr=Vec3(0, -90, 0))
            self._put(_ell(0.0031, 0.0031, 0.0031, 8, 2, (0.02, 0.02, 0.025, 1.0), "pupil", zmin=0.6), eye, "eye",
                      pos=Vec3(0, ER - 0.0031 * 0.6 - 0.0003, 0), hpr=Vec3(0, -90, 0))
            self._put(_ell(0.0011, 0.0011, 0.0011, 6, 3, (1, 1, 1, 1), "glint"), eye, "eye",
                      pos=Vec3(0.0022 * sx, ER + 0.0004, 0.0024))
            # lids: spherical caps slightly larger than the eyeball
            self._put(_ell(ER + 0.0011, ER + 0.0011, ER + 0.0011, 14, 4, lid_c, "lid_up", zmin=0.40), eye, "skin",
                      hpr=Vec3(0, -4, -sx * 7))
            self._put(_ell(ER + 0.0013, ER + 0.0013, ER + 0.0013, 14, 1, lash, "lash", zmin=0.37, zmax=0.44), eye, "hair",
                      hpr=Vec3(0, -4, -sx * 7))
            self._put(_ell(ER + 0.0009, ER + 0.0009, ER + 0.0009, 14, 2, _col(skin, 0.95), "lid_lo", zmin=-1.0, zmax=-0.56),
                      eye, "skin", hpr=Vec3(0, 10, sx * 4))
            # eyebrow: tapered strip conforming to the brow ridge
            def brow_map(u, v, sx=sx):
                lon = math.pi / 2 - sx * _lerp(0.13, 0.66, u)
                arch = 0.026 * math.sin(math.pi * min(1.0, u * 1.2)) - 0.012 * u
                lat = 0.200 + arch + (v - 0.5) * _lerp(0.050, 0.020, u)
                return lon, lat
            self._put(hs.mesh(brow_map, 8, 2, _col(hair, 0.9), "brow", off=0.0012), H, "hair")

        # ---- ears: shell + helix rim + lobe + darker concha
        for sx in (1, -1):
            d = Vec3(sx * 1.0, -0.14, -0.08); d.normalize()
            base = hd.base_dir(d)
            ear = H.attachNewNode("ear")
            ear.setPos(base.x - sx * 0.004, base.y - 0.004, 0.103)
            ear.setHpr(sx * 14.0, -6.0, sx * 4.0)
            self._put(_ell(0.0065, 0.0165, 0.0285, 12, 8, skin, "earshell"), ear, "skin", pos=Vec3(sx * 0.006, 0, 0))
            self._put(_ell(0.0040, 0.0100, 0.0150, 10, 5, _col(skin, 0.78), "concha"), ear, "skin",
                      pos=Vec3(sx * 0.0095, 0.0035, -0.004))
            rim = []
            for k in range(9):
                ang = math.radians(_lerp(70.0, 300.0, k / 8))
                rim.append(Vec3(sx * 0.0105, 0.0150 * math.cos(ang) - 0.001, 0.0270 * math.sin(ang) + 0.001))
            self._put(_tube(rim, [0.0028, 0.0034, 0.0036, 0.0036, 0.0034, 0.0032, 0.0030, 0.0030, 0.0034], 6,
                            _col(skin, 1.0), "helix", capn=1), ear, "skin")
            self._put(_ell(0.0055, 0.0075, 0.0080, 8, 4, skin, "lobe"), ear, "skin", pos=Vec3(sx * 0.007, 0.002, -0.025))

        self._build_hair(hd, hs, P, style, headband)

    def _build_hair(self, hd, hs, P, style, headband):
        H = self.head
        hair, skin = P["hair"], P["skin"]
        hair_hi = _mixc(hair, (0.62, 0.55, 0.50, 1.0), 0.16)
        hair_lo = _col(hair, 0.72)
        fade_col = _mixc(_mulc(skin, (0.70, 0.68, 0.68)), hair, 0.35)

        if style == "crop":
            hl = _curve1([(0.0, 0.640), (0.35, 0.625), (0.62, 0.560), (0.85, 0.420), (1.02, 0.150), (1.10, -0.090),
                          (1.20, -0.060), (1.30, 0.240), (1.45, 0.350), (1.75, 0.335), (1.95, 0.180), (2.25, -0.200),
                          (2.60, -0.470), (math.pi, -0.540)])
        else:
            hl = _curve1([(0.0, 0.600), (0.35, 0.590), (0.62, 0.530), (0.85, 0.400), (1.02, 0.150), (1.10, -0.020),
                          (1.20, 0.000), (1.30, 0.250), (1.45, 0.360), (1.75, 0.340), (1.95, 0.190), (2.25, -0.150),
                          (2.60, -0.400), (math.pi, -0.460)])

        def hairline(lon):
            return hl(abs(_wrap_pi(lon - math.pi / 2)))

        part_lon = math.pi / 2 + 0.52

        def thick(lon, lat):
            th = abs(_wrap_pi(lon - math.pi / 2))
            h0 = hairline(lon)
            edge = _sst(h0, h0 + 0.09, lat)
            if style == "crop":
                fl = _lerp(0.60, 0.74, _sst(0.3, 1.4, th))             # fade (weight) line latitude
                top = _sst(fl - 0.05, fl + 0.10, lat)
                fade = _sst(h0, fl, lat)
                T = _lerp(_lerp(0.0010, 0.0032, fade), 0.0150, top)
                T += 0.0040 * _g(lat - 1.05, 0.30) * top              # crown volume
                T += 0.0035 * _g(th, 0.55) * _g(lat - 0.80, 0.20)     # front lift (textured fringe base)
            else:
                dl = _wrap_pi(lon - part_lon)
                top = _sst(0.30, 0.60, lat)
                T = _lerp(0.0055, 0.0165, top)
                T += 0.0060 * top * _sst(0.05, -0.6, dl) * _g(th, 1.0)   # swept volume on the far side
                T -= 0.0030 * top * _g(dl, 0.10) * _sst(0.4, 0.9, lat)  # part groove
                T += 0.0035 * _g(lat - 0.95, 0.40) * top
            return max(0.0009, T * (0.25 + 0.75 * edge))

        self._hair_T = thick

        def hcol(lon, lat, p, u, v):
            T = thick(lon, lat)
            k = _sst(0.0012, 0.0075, T)
            c = _mixc(fade_col, hair, k)
            # faint strand streaks
            st = math.sin(lon * 23.0 + lat * 7.0) * math.sin(lon * 9.0 - lat * 31.0)
            return _col(c, 0.94 + 0.08 * st * k)

        shell = hd.surf(face=False, off=lambda s, t: thick(s, t))
        self._hair_shell = shell

        def hmap(u, v):
            lon = math.pi / 2 + 2 * math.pi * u
            h0 = hairline(lon) - 0.010
            lat = h0 + (math.pi / 2 - h0) * (v ** 0.85)
            return lon, min(lat, math.pi / 2 - 1e-4)

        self._put(shell.mesh(hmap, 50, 16, hcol, "hairshell", wrap=True), H, "hair")

        # ---- strand clumps (tapered flat locks) for texture & silhouette
        rnd = _Rng(7 if style == "crop" else 19)
        C = hd.C

        def on_shell(dvec, lift):
            lon, lat = _dir_to_ll(dvec)
            p, n = shell.pn(lon, min(lat, math.pi / 2 - 1e-3))
            return p + n * lift, n

        def lock(d0, d1, n_pts, lift0, lift1, r0, flat, col, bend=0.0, sink=0.0015):
            pts, rad = [], []
            upv = None
            for k in range(n_pts):
                f = k / (n_pts - 1)
                dv = _slerp(d0, d1, f)
                lift = _lerp(lift0, lift1, f ** 1.6) + bend * math.sin(math.pi * f) - sink * (1 - f)
                p, n = on_shell(dv, lift)
                pts.append(p)
                rad.append(r0 * (1.0 - 0.82 * f ** 1.3) + 0.0007)
                if upv is None:
                    upv = n
            self._put(_tube(pts, rad, 5, lambda f: _mixc(col, hair_hi, 0.25 * f), "lock", flat=flat, up=upv, capn=1), H, "hair")

        def ll_dir(lon, lat):
            return hd.dir(lon, lat)

        if style == "crop":
            # textured top: clumps radiating from the crown towards the front, tips lifted
            for i in range(20):
                lo = math.pi / 2 + rnd(-1.05, 1.05)
                la0 = rnd(1.00, 1.40)
                d0 = ll_dir(math.pi / 2 + math.pi + rnd(-0.5, 0.5), la0) if rnd() < 0.3 else ll_dir(lo, la0)
                d1 = ll_dir(lo + rnd(-0.12, 0.12), rnd(0.82, 0.95) if headband else rnd(0.74, 0.92))
                col = hair if rnd() < 0.6 else (hair_hi if rnd() < 0.5 else hair_lo)
                lock(d0, d1, 5, 0.0, rnd(0.0020, 0.0045), rnd(0.0100, 0.0130), 0.24, col, bend=0.0012, sink=0.003)
            # front fringe: short forward/up flicks (kept above a headband)
            fr_lat = 0.71 if headband else 0.64
            for i in range(9):
                lo = math.pi / 2 + (i - 4) * 0.13 + rnd(-0.03, 0.03)
                d0 = ll_dir(lo, rnd(0.90, 1.02))
                d1 = ll_dir(lo + rnd(-0.08, 0.08), fr_lat + rnd(-0.01, 0.04))
                lock(d0, d1, 5, 0.0, rnd(0.0050, 0.0085), rnd(0.0095, 0.0115), 0.26,
                     hair_hi if i % 3 == 0 else hair, bend=0.0030, sink=0.003)
            # crown whorl clumps (visible from the broadcast camera behind)
            for i in range(7):
                lo = -math.pi / 2 + (i - 3.0) * 0.34
                d0 = ll_dir(lo, 1.38)
                d1 = ll_dir(lo + 0.30, rnd(0.82, 0.95))
                lock(d0, d1, 5, 0.0, 0.0012, rnd(0.0095, 0.0115), 0.24, hair_lo if i % 2 else hair, bend=0.0010, sink=0.003)
        else:
            # side part, hair swept from the part towards the right side and back
            for i in range(24):
                la0 = rnd(0.55, 1.30)
                lo0 = part_lon + rnd(-0.06, 0.02) if la0 < 1.2 else part_lon + rnd(-0.4, 0.2)
                d0 = ll_dir(lo0, la0)
                d1 = ll_dir(lo0 - rnd(0.9, 1.5), la0 - rnd(0.10, 0.35))
                col = hair if rnd() < 0.6 else (hair_hi if rnd() < 0.5 else hair_lo)
                lock(d0, d1, 6, 0.0, rnd(0.0015, 0.0035), rnd(0.0100, 0.0130), 0.24, col, bend=0.0025, sink=0.003)
            # short side of the part
            for i in range(7):
                lo0 = part_lon + rnd(0.02, 0.10)
                la0 = rnd(0.55, 1.05)
                d0 = ll_dir(lo0, la0)
                d1 = ll_dir(lo0 + rnd(0.45, 0.75), la0 - rnd(0.15, 0.30))
                lock(d0, d1, 5, 0.0, 0.0012, rnd(0.0090, 0.0110), 0.24, hair_lo if i % 2 else hair, bend=0.0014, sink=0.003)
            # front quiff sweeping up and across
            for i in range(7):
                lo0 = part_lon - 0.05 - i * 0.09
                d0 = ll_dir(lo0, 0.60 + rnd(0.0, 0.05))
                d1 = ll_dir(lo0 - rnd(0.55, 0.80), 0.80 + rnd(0.0, 0.10))
                lock(d0, d1, 6, 0.0, rnd(0.0045, 0.0070), rnd(0.0105, 0.0125), 0.26,
                     hair_hi if i % 2 == 0 else hair, bend=0.0035, sink=0.003)
            # back of the head: clumps flowing down
            for i in range(9):
                lo = -math.pi / 2 + (i - 4) * 0.26
                d0 = ll_dir(lo, rnd(1.05, 1.30))
                d1 = ll_dir(lo + rnd(-0.1, 0.1), rnd(0.25, 0.45))
                lock(d0, d1, 6, 0.0, 0.0010, rnd(0.0100, 0.0120), 0.24, hair_lo if i % 2 else hair, bend=0.0012, sink=0.003)

        if headband:
            self._build_headband(hd, P, headband)

    def _build_headband(self, hd, P, headband):
        H = self.head
        stripe = P["shirt"] if _cdist(P["shirt"], headband) > 0.25 else P["accent"]
        hb = _col(headband)
        T = self._hair_T

        def latc(lon):
            th = abs(_wrap_pi(lon - math.pi / 2))
            return 0.475 + 0.085 * (1.0 - math.cos(th)) * 0.5

        HALF = 0.105

        def band_off(s, t):
            return T(s, t) + 0.0032

        base = hd.surf(face=False)

        ocache = {}

        def band_k(k):
            o = ocache.get(k)
            if o is None:
                lon = k * 0.02
                o = 0.0
                for dl in (-0.14, -0.07, 0.0, 0.07, 0.14):
                    for f in (-1.25, -0.6, 0.0, 0.6, 1.25):
                        o = max(o, T(lon + dl, latc(lon + dl) + f * HALF))
                o += 0.0030
                ocache[k] = o
            return o

        def band_o(lon):
            # piecewise-linear over a 0.02 rad grid of window maxima -> continuous, smooth normals
            f = lon / 0.02
            k = math.floor(f)
            t = f - k
            return band_k(k) * (1.0 - t) + band_k(k + 1) * t

        def band_fn(lon, v):
            lat = latc(lon) + (v - 0.5) * 2.0 * HALF
            p, n = base.pn(lon, lat)
            return p + n * band_o(lon)

        bs = _PSurf(band_fn, lambda s, t, p: p - hd.C, 1e-4, 1e-4)
        TAU = 2.0 * math.pi
        self._put(bs.mesh(lambda u, v: (math.pi / 2 + TAU * u, v), 48, 4, hb, "band", wrap=True), H, "band")
        self._put(bs.lip(lambda u: math.pi / 2 + TAU * u, 1.0, +1, 0.0020, 0.0, 48, hb, _col(hb, 0.8), "band_top",
                         inner=0.15), H, "band")
        self._put(bs.lip(lambda u: math.pi / 2 + TAU * u, 0.0, -1, 0.0020, 0.0, 48, hb, _col(hb, 0.8), "band_bot",
                         inner=0.15), H, "band")
        self._put(bs.mesh(lambda u, v: (math.pi / 2 + TAU * u, 0.44 + 0.12 * v), 48, 1, stripe, "band_stripe",
                          off=0.0006, wrap=True), H, "band")
        # knot at the back + two short tails
        kp, kn = bs.pn(-math.pi / 2, 0.5)
        self._put(_ell(0.010, 0.008, 0.011, 12, 8, hb, "knot"), H, "band", pos=kp + kn * 0.004)
        for s_, dz, dy in ((1, -0.050, -0.030), (-1, -0.060, -0.024)):
            pts = [kp + kn * 0.004,
                   kp + kn * 0.010 + Vec3(s_ * 0.010, dy * 0.45, dz * 0.35),
                   kp + kn * 0.012 + Vec3(s_ * 0.018, dy * 0.85, dz * 0.70),
                   kp + kn * 0.012 + Vec3(s_ * 0.023, dy * 1.10, dz * 1.00)]
            self._put(_tube(pts, [0.0065, 0.0085, 0.0085, 0.0070], 8, hb, "band_tail", flat=0.22,
                            up=Vec3(0, -1, 0)), H, "band")
