"""Key-framed clips (monotone cubic Hermite between key poses) and pose blending."""
import math
from panda3d.core import Vec3
from .poses import (
    BASE, BD_FOLLOW, BD_HIT, BD_LOAD, BD_PREP, BD_RECOVER, BD_WHIP, BH_DOWN, BH_HIGH, BH_HIGH_F,
    BH_LOAD, BH_PIVOT, BH_RECOVER, BH_TURN, BH_WHIP, CHEER, CHEER_PUMP, DF_FLY, DF_HIT, DF_PUSH,
    DF_RISE, DF_SLIDE, DL_FLY, DL_HIT, DL_PUSH, DL_RISE, DL_SLIDE, DROP_FOLLOW, DROP_FOLLOW2, DR_FLY,
    DR_HIT, DR_PUSH, DR_RISE, DR_SLIDE, FD_FOLLOW, FD_HIT, FD_LOAD, FD_PREP, FD_RECOVER, FD_WHIP,
    JS_ARCH, JS_F1, JS_FOLLOW, JS_HIT, JS_LAND, JS_LAUNCH, JS_LOAD, JS_WHIP, OH_CLEAR,
    OH_DROP, OH_F1, OH_FALL, OH_FOLLOW, OH_FOLLOW2, OH_LOAD, OH_PREP, OH_SMASH, OH_TROPHY, OH_WHIP,
    READY, RELAX, SAD, SAD_0, SM_F1, SM_FOLLOW, SM_FOLLOW2, SS_FOLLOW, SS_HIT, SS_LOAD, SS_SET,
    SS_UP, SV_BACK, SV_F1, SV_FOLLOW, SV_HIT, SV_LOAD, SV_SET, SV_WHIP, UB_FOLLOW, UB_HIT, UB_LOAD,
    UB_PREP, UB_RECOVER, UF_LIFT, UF_LIFT_F, UF_LOAD, UF_NET, UF_NET_F, UF_NET_L, UF_NET_P, UF_NET_R,
    UF_PREP, UF_RECOVER, pose)


# ====================================================================== clips
VEC_CH = ("hR", "eR", "rD", "rU", "hL", "eL", "fR", "fL", "hp")
TUP_CH = ("pelvis", "spine", "chest", "head")
NUM_CH = ("drop", "jump", "yR", "yL")
_LAYOUT = []
for _c in VEC_CH + TUP_CH:
    _LAYOUT.append((_c, 3))
for _c in NUM_CH:
    _LAYOUT.append((_c, 1))


def flatten(p):
    out = []
    for ch, n in _LAYOUT:
        v = p.get(ch, BASE[ch])
        if n == 3:
            out.extend((float(v[0]), float(v[1]), float(v[2])))
        else:
            out.append(float(v))
    return out


def unflatten(f):
    out = {}
    i = 0
    for ch, n in _LAYOUT:
        if n == 3:
            out[ch] = Vec3(f[i], f[i + 1], f[i + 2])
            i += 3
        else:
            out[ch] = f[i]
            i += 1
    return out


_FOOT_IDX = {}
_i = 0
for _c, _n in _LAYOUT:
    if _c in ("fR", "fL"):
        _FOOT_IDX[_c] = _i
    if _c == "rU":
        _RU_IDX = _i
    _i += _n


class Clip:
    """Key-framed clip.  keys: list of (time, pose).  contact: time the racket meets the shuttle.
    jump: optional (t0, t1, height) parabola.  hold_at: where a held swing (play(..., hold=True))
    pauses until release(); defaults to just before contact."""

    def __init__(self, name, keys, contact, jump=None, hold_at=None, blend_in=0.08, no_loco=False):
        self.name = name
        self.blend_in = blend_in   # cross-fade time from whatever pose the character was in
        self.no_loco = no_loco
        self.keys = keys
        self.contact = contact
        self.length = keys[-1][0]
        self.jump = jump
        self.hold_at = hold_at if hold_at is not None else contact - 0.05
        self.times = [k[0] for k in keys]
        self.flat = [flatten(k[1]) for k in keys]
        # the racket is two-sided, so the face normal's sign is free: align it key to key so the
        # racket never spins about its own axis between keys
        u = _RU_IDX
        for i in range(1, len(self.flat)):
            a, b = self.flat[i - 1], self.flat[i]
            if a[u] * b[u] + a[u + 1] * b[u + 1] + a[u + 2] * b[u + 2] < 0:
                b[u], b[u + 1], b[u + 2] = -b[u], -b[u + 1], -b[u + 2]
        n = len(keys)
        dim = len(self.flat[0])
        # monotone cubic tangents (Fritsch-Carlson style), time scaled
        self.tan = []
        for i in range(n):
            m = [0.0] * dim
            if 0 < i < n - 1:
                t0, t1, t2 = self.times[i - 1], self.times[i], self.times[i + 1]
                for c in range(dim):
                    d0 = (self.flat[i][c] - self.flat[i - 1][c]) / max(1e-6, t1 - t0)
                    d1 = (self.flat[i + 1][c] - self.flat[i][c]) / max(1e-6, t2 - t1)
                    if d0 * d1 <= 0:
                        continue
                    s = (self.flat[i + 1][c] - self.flat[i - 1][c]) / max(1e-6, t2 - t0)
                    lim = 3.0 * min(abs(d0), abs(d1))
                    m[c] = max(-lim, min(lim, s))
            self.tan.append(m)


def _mk(name, seq, contact, jump=None, hold_at=None, blend_in=0.08, no_loco=False):
    return Clip(name, seq, contact, jump, hold_at, blend_in, no_loco)


CLIPS = {
    "clear": _mk("clear", [(0, READY), (0.08, OH_PREP), (0.14, OH_TROPHY), (0.18, OH_FALL), (0.215, OH_LOAD),
                           (0.245, OH_WHIP), (0.27, OH_CLEAR), (0.31, OH_F1), (0.39, OH_FOLLOW), (0.50, OH_FOLLOW2),
                           (0.74, READY)], 0.27, hold_at=0.13, blend_in=0.10),
    "smash": _mk("smash", [(0, READY), (0.08, OH_PREP), (0.13, OH_TROPHY), (0.17, OH_FALL), (0.205, OH_LOAD),
                           (0.235, OH_WHIP),
                           (0.26, OH_SMASH), (0.295, SM_F1), (0.37, SM_FOLLOW), (0.52, SM_FOLLOW2),
                           (0.78, READY)], 0.26, hold_at=0.12, blend_in=0.10),
    # struck in the air: the jump itself (height, legs) is the game's independent jump layer
    "jump_smash": _mk("jump_smash", [(0, READY), (0.08, JS_LAUNCH), (0.145, JS_ARCH), (0.195, JS_LOAD),
                                     (0.225, JS_WHIP), (0.25, JS_HIT), (0.30, JS_F1), (0.41, JS_FOLLOW),
                                     (0.56, JS_LAND), (0.82, READY)], 0.25, hold_at=0.145, blend_in=0.09),
    "drop": _mk("drop", [(0, READY), (0.08, OH_PREP), (0.14, OH_TROPHY), (0.18, OH_FALL), (0.215, OH_LOAD),
                         (0.245, OH_WHIP), (0.27, OH_DROP), (0.33, DROP_FOLLOW), (0.45, DROP_FOLLOW2),
                         (0.72, READY)], 0.27, hold_at=0.13, blend_in=0.10),
    "bh_high": _mk("bh_high", [(0, READY), (0.07, BH_PIVOT), (0.13, BH_TURN), (0.215, BH_LOAD), (0.245, BH_WHIP),
                               (0.27, BH_HIGH), (0.34, BH_HIGH_F), (0.44, BH_DOWN), (0.56, BH_RECOVER),
                               (0.76, READY)], 0.27, hold_at=0.12, blend_in=0.10),
    "lift": _mk("lift", [(0, READY), (0.11, UF_PREP), (0.21, UF_LOAD), (0.27, UF_LIFT), (0.38, UF_LIFT_F),
                         (0.57, UF_RECOVER), (0.80, READY)], 0.27, hold_at=0.10, blend_in=0.10),
    "net": _mk("net", [(0, READY), (0.11, UF_NET_P), (0.20, UF_NET_L), (0.26, UF_NET), (0.36, UF_NET_F),
                       (0.54, UF_NET_R), (0.76, READY)], 0.26, hold_at=0.10, blend_in=0.10),
    "bh_lift": _mk("bh_lift", [(0, READY), (0.11, UB_PREP), (0.21, UB_LOAD), (0.27, UB_HIT), (0.38, UB_FOLLOW),
                               (0.57, UB_RECOVER), (0.80, READY)], 0.27, hold_at=0.10, blend_in=0.10),
    "drive": _mk("drive", [(0, READY), (0.10, FD_PREP), (0.165, FD_LOAD), (0.195, FD_WHIP), (0.22, FD_HIT),
                           (0.32, FD_FOLLOW), (0.45, FD_RECOVER), (0.62, READY)], 0.22, hold_at=0.09, blend_in=0.09),
    "bh_drive": _mk("bh_drive", [(0, READY), (0.10, BD_PREP), (0.165, BD_LOAD), (0.195, BD_WHIP), (0.22, BD_HIT),
                                 (0.32, BD_FOLLOW), (0.45, BD_RECOVER), (0.62, READY)], 0.22, hold_at=0.09, blend_in=0.09),
    # the serve hold pauses in the calm serve stance (hold_at); the game resumes it from t=0.12
    "serve_high": _mk("serve_high", [(0, SV_SET), (0.12, SV_SET), (0.20, SV_BACK), (0.27, SV_LOAD),
                                     (0.30, SV_WHIP), (0.32, SV_HIT), (0.37, SV_F1), (0.47, SV_FOLLOW),
                                     (0.80, READY)], 0.32, hold_at=0.10, blend_in=0.12),
    "serve_short": _mk("serve_short", [(0, SS_SET), (0.12, SS_SET), (0.22, SS_LOAD), (0.30, SS_HIT),
                                       (0.38, SS_FOLLOW), (0.50, SS_UP), (0.70, READY)], 0.30, hold_at=0.10,
                       blend_in=0.14),
    "cheer": _mk("cheer", [(0, READY), (0.14, pose(CHEER_PUMP, drop=0.2)), (0.30, CHEER), (0.48, CHEER_PUMP),
                           (0.64, CHEER), (0.82, CHEER_PUMP), (0.98, CHEER), (1.35, READY)], 99,
                 jump=(0.16, 0.42, 0.16), blend_in=0.12),
    "sad": _mk("sad", [(0, READY), (0.20, SAD_0), (0.42, SAD), (1.0, SAD), (1.4, RELAX)], 99, blend_in=0.12),
    "dive_r": _mk("dive_r", [(0, READY), (0.09, DR_PUSH), (0.20, DR_FLY), (0.28, DR_HIT),
                             (0.46, DR_SLIDE), (0.72, DR_RISE), (0.94, READY)],
                  0.28, jump=(0.07, 0.36, 0.22), blend_in=0.06, no_loco=True),
    "dive_l": _mk("dive_l", [(0, READY), (0.09, DL_PUSH), (0.20, DL_FLY), (0.28, DL_HIT),
                             (0.46, DL_SLIDE), (0.72, DL_RISE), (0.94, READY)],
                  0.28, jump=(0.07, 0.36, 0.22), blend_in=0.06, no_loco=True),
    "dive_f": _mk("dive_f", [(0, READY), (0.09, DF_PUSH), (0.20, DF_FLY), (0.28, DF_HIT),
                             (0.46, DF_SLIDE), (0.72, DF_RISE), (0.94, READY)],
                  0.28, jump=(0.07, 0.36, 0.22), blend_in=0.06, no_loco=True),
}


def sample_clip(clip, t):
    """Pose of `clip` at time t (monotone cubic Hermite between keys; feet step instead of sliding)."""
    ts = clip.times
    n = len(ts)
    if t <= ts[0]:
        return unflatten(clip.flat[0])
    if t >= ts[-1]:
        return unflatten(clip.flat[-1])
    i = 0
    while i < n - 2 and t >= ts[i + 1]:
        i += 1
    t0, t1 = ts[i], ts[i + 1]
    h = max(1e-6, t1 - t0)
    s = (t - t0) / h
    s2, s3 = s * s, s * s * s
    h00 = 2 * s3 - 3 * s2 + 1
    h10 = s3 - 2 * s2 + s
    h01 = -2 * s3 + 3 * s2
    h11 = s3 - s2
    a, b = clip.flat[i], clip.flat[i + 1]
    ma, mb = clip.tan[i], clip.tan[i + 1]
    f = [h00 * a[c] + h10 * h * ma[c] + h01 * b[c] + h11 * h * mb[c] for c in range(len(a))]
    # foot lift while a foot travels between keys
    for ch, k in _FOOT_IDX.items():
        dx = b[k] - a[k]
        dy = b[k + 1] - a[k + 1]
        d = math.sqrt(dx * dx + dy * dy)
        if d > 0.04:
            f[k + 2] += min(0.13, 0.42 * d) * math.sin(math.pi * s)
    return unflatten(f)


def blend(a, b, w):
    if w <= 0:
        return a
    if w >= 1:
        return b
    out = {}
    for ch in VEC_CH + TUP_CH:
        out[ch] = Vec3(*a[ch]) * (1 - w) + Vec3(*b[ch]) * w
    for ch in NUM_CH:
        out[ch] = a[ch] * (1 - w) + b[ch] * w
    return out


def smooth(x):
    x = max(0.0, min(1.0, x))
    return x * x * x * (x * (x * 6.0 - 15.0) + 10.0)
