"""Key-pose library: every stroke, serve, dive and celebration pose.

A pose is a dict of channels (see BASE).  Key poses are authored in ROOT space through W(...),
which converts arm / racket targets to CHEST space for that pose's torso.
Panda HPR: H>0 turns left, P<0 leans an upright torso forward, R<0 tilts it to the left."""
from panda3d.core import NodePath, Vec3, Point3
from .skeleton import HIP_H, V


# ====================================================================== poses
# Channels
#   pelvis/spine/chest/head : (H, P, R) degrees, each relative to its parent
#   hR / hL : wrist target in chest space        eR / eL : elbow pole (direction the elbow points)
#   rD : racket direction (handle -> head) in chest space;  rU : racket face normal
#   fR / fL : foot offsets in root space (from the neutral +-0.15 m stance)
#   yR / yL : foot yaw in degrees (root space, + = toes turned left)
#   hp : pelvis translation in root space (weight shift), drop = hip lowering, jump = lift
#
# Key poses are authored with the arm/racket targets in ROOT space (where the contact
# point matters) via W(...), which converts them to chest space for the pose's torso.

def pose(_base=None, **kw):
    p = dict(_base if _base is not None else BASE)
    p.update(kw)
    return p


_PR = NodePath("pose_probe")
_PH = _PR.attachNewNode("hips")
_PS = _PH.attachNewNode("spine"); _PS.setZ(0.09)

_PC = _PS.attachNewNode("chest"); _PC.setZ(0.22)



def _probe(p):
    hp = Vec3(*p["hp"])
    _PH.setPos(hp.x, hp.y, HIP_H - p["drop"])
    _PH.setHpr(*tuple(p["pelvis"]))
    _PS.setHpr(*tuple(p["spine"]))
    _PC.setHpr(*tuple(p["chest"]))
    return _PC


def W(_base=None, **kw):
    """Like pose(), but hR/hL (points) and eR/eL/rD/rU (directions) are given in ROOT space."""
    root_keys = {k: kw.pop(k) for k in ("hR", "hL", "eR", "eL", "rD", "rU") if k in kw}
    p = pose(_base, **kw)
    ch = _probe(p)
    for k, v in root_keys.items():
        if k in ("hR", "hL"):
            p[k] = Vec3(ch.getRelativePoint(_PR, Point3(*v)))
        else:
            p[k] = Vec3(ch.getRelativeVector(_PR, Vec3(*v)))
    return p


def root_of(p, k):
    """Inverse of W for inspection: channel k of pose p expressed in root space."""
    ch = _probe(p)
    if k in ("hR", "hL"):
        return Vec3(_PR.getRelativePoint(ch, Point3(*p[k])))
    return Vec3(_PR.getRelativeVector(ch, Vec3(*p[k])))


_BASE0 = dict(pelvis=(0, -10, 0), spine=(0, -4, 0), chest=(0, -4, 0), head=(0, 10, 0),
              hR=V(0, 0, 0), eR=V(0, 0, 0), rD=V(0, 0, 1), rU=V(0, 1, 0), hL=V(0, 0, 0), eL=V(0, 0, 0),
              fR=V(0.08, -0.06, 0), fL=V(-0.08, 0.06, 0), yR=-14.0, yL=10.0,
              hp=V(0, 0, 0), drop=0.15, jump=0.0)
BASE = _BASE0
# defaults of every channel a key pose does not set itself
BASE = W(_BASE0, hR=V(0.30, 0.36, 1.18), eR=V(1, -0.2, -0.9), rD=V(0.10, 0.25, 1), rU=V(0, 1, 0),
         hL=V(-0.27, 0.30, 1.10), eL=V(-1, -0.3, -1))

# rally-ready: wide base with the racket foot a little ahead, knees over the toes, hips back under a
# long forward-leaning trunk; elbows hang in front of the ribs, racket head up toward the backhand side
READY = W(pelvis=(0, -18, 0), spine=(0, -5, 0), chest=(0, -2, 0), head=(0, 20, 0),
          hR=V(0.18, 0.43, 1.08), eR=V(0.35, -0.35, -1), rD=V(-0.36, 0.82, 0.33), rU=V(1, 0.35, 0.2),
          hL=V(-0.32, 0.40, 1.15), eL=V(-0.6, -0.35, -1),
          fR=V(0.15, 0.07, 0), fL=V(-0.15, -0.06, 0), yR=-20.0, yL=18.0, hp=V(0, -0.06, 0), drop=0.10)
# receiving serve: free-side foot forward and loaded, racket foot back on its toes, racket held up high
RECEIVE = W(pelvis=(-20, -15, 0), spine=(-4, -5, 0), chest=(-2, -3, 0), head=(26, 20, 0),
            hR=V(0.22, 0.47, 1.25), eR=V(0.45, -0.35, -1), rD=V(-0.10, 0.50, 0.86), rU=V(1, 0.3, 0),
            hL=V(-0.21, 0.57, 1.15), eL=V(-0.45, -0.3, -1),
            fR=V(0.07, -0.30, 0), fL=V(-0.02, 0.27, 0), yR=-42.0, yL=-6.0, hp=V(-0.02, 0.05, 0), drop=0.12)
RELAX = W(pelvis=(0, -3, 0), spine=(0, -1, 0), chest=(0, 0, 0), head=(0, 2, 0),
          hR=V(0.25, 0.14, 0.95), eR=V(1, -0.6, -0.4), rD=V(0.25, 0.85, -0.35), rU=V(0, 0, 1),
          hL=V(-0.24, 0.06, 0.92), eL=V(-1, -0.6, -0.3), fR=V(0.0, 0.0, 0), fL=V(0.0, 0.0, 0),
          drop=0.03)

# ---------------------------------------------------------------- overhead forehand
# side-on stance: right foot back, left shoulder pointing at the net
_SIDE = dict(fR=V(-0.06, -0.34, 0), fL=V(0.04, 0.20, 0), yR=-80.0, yL=-35.0)
OH_PREP = W(pelvis=(-45, -4, 0), spine=(-12, -2, 0), chest=(-16, 0, -4), head=(48, 6, 0),
            hR=V(0.30, -0.05, 1.55), eR=V(0.6, -0.6, -0.5), rD=V(0.20, -0.05, 1), rU=V(1, 0, 0),
            hL=V(-0.10, 0.36, 1.68), eL=V(-1, 0.2, -0.6), hp=V(0.0, -0.08, 0), drop=0.13, **_SIDE)
# trophy: racket arm like a waiter (elbow at shoulder height), free arm pointing at the shuttle,
# weight on the back foot, slight backward arch
OH_TROPHY = W(OH_PREP, pelvis=(-58, 2, 2), spine=(-14, 2, 0), chest=(-14, 6, -8), head=(66, 10, 6),
              hR=V(0.18, -0.42, 1.72), eR=V(1, -0.6, -0.2), rD=V(0.15, -0.35, 1), rU=V(1, 0, 0),
              hL=V(-0.05, 0.42, 1.98), eL=V(-1, 0.3, -0.4), hp=V(0.03, -0.14, 0), drop=0.11)
# racket falls back behind the head (pointing backward) on its way into the drop
OH_FALL = W(OH_TROPHY, pelvis=(-50, 1, 2), spine=(-12, 2, 0), chest=(-12, 7, -10), head=(58, 11, 7),
            hR=V(0.16, -0.46, 1.60), eR=V(1, 0.1, -0.2), rD=V(0.20, -0.95, 0.05), rU=V(1, 0, 0),
            hL=V(-0.08, 0.42, 1.86), drop=0.10)
# racket drop ("back scratch"): hips open ahead of chest (x-factor kinetic chain), elbow leads high
OH_LOAD = W(OH_TROPHY, pelvis=(-36, 0, 2), spine=(-10, 2, 0), chest=(-12, 8, -12), head=(46, 12, 8),
            hR=V(0.14, -0.42, 1.50), eR=V(0.5, 0.6, 0.9), rD=V(0.05, -0.35, -1), rU=V(1, 0, 0),
            hL=V(-0.12, 0.40, 1.70), eL=V(-1, 0.2, -0.5), hp=V(0.03, -0.12, 0), drop=0.08)
# racket head whips up behind the shoulder, edge first, chest lagging hips for elastic whip
OH_WHIP = W(OH_LOAD, pelvis=(-22, -2, 0), spine=(-6, 0, 0), chest=(-6, 4, -12), head=(30, 12, 6),
            hR=V(0.20, -0.04, 1.92), eR=V(0.5, 0.5, 1), rD=V(0.35, -0.85, 0.35), rU=V(1, 0, 0),
            hL=V(-0.22, 0.30, 1.30), eL=V(-1, 0.0, -0.6), hp=V(0.02, -0.06, 0), drop=0.04)
# contact: full extension, racket above and slightly in front of the right shoulder
OH_CLEAR = W(OH_LOAD, pelvis=(-16, -4, 0), spine=(-4, -2, 0), chest=(0, -2, -12), head=(14, 16, 4),
             hR=V(0.19, 0.10, 2.06), eR=V(1, 0.3, 0.1), rD=V(0.03, 0.33, 1), rU=V(0, 1, -0.3),
             hL=V(-0.30, 0.18, 1.08), eL=V(-1, -0.4, -0.6), hp=V(0.02, -0.02, 0), drop=0.0)
OH_DROP = W(OH_CLEAR, hR=V(0.19, 0.16, 2.05), rD=V(0.02, 0.58, 1), rU=V(0, 1, -0.6))
OH_SMASH = W(OH_CLEAR, pelvis=(-10, -10, 0), spine=(-2, -4, 0), chest=(2, -4, -10), head=(8, 6, 2),
             hR=V(0.19, 0.26, 2.00), eR=V(1, 0.3, 0.1), rD=V(0.0, 0.95, 0.75), rU=V(0, 0.8, -1),
             hL=V(-0.30, 0.14, 1.00))
# follow-through with pronation: racket travels forward then down across the body
OH_F1 = W(pelvis=(4, -10, 0), spine=(2, -4, 0), chest=(8, -6, -4), head=(0, 10, 0),
          hR=V(0.10, 0.50, 1.55), eR=V(1.0, 0.0, -0.3), rD=V(-0.35, 0.9, -0.15), rU=V(0.7, 0.5, -0.3),
          hL=V(-0.32, 0.0, 1.00), eL=V(-1, -0.3, -0.5),
          fR=V(0.02, -0.10, 0), fL=V(-0.02, 0.02, 0), yR=-40.0, yL=-15.0, hp=V(0.0, 0.04, 0), drop=0.10)
OH_FOLLOW = W(OH_F1, pelvis=(16, -14, 0), spine=(6, -6, 0), chest=(14, -10, 4), head=(-8, 8, 0),
              hR=V(-0.16, 0.42, 1.08), eR=V(1.0, -0.2, -0.4), rD=V(-0.52, 0.50, -0.70), rU=V(0.3, 0.3, 1),
              hL=V(-0.36, -0.10, 0.98),
              fR=V(0.04, 0.12, 0), fL=V(-0.04, -0.12, 0), yR=-20.0, yL=-5.0, hp=V(0.0, 0.08, 0), drop=0.16)
OH_FOLLOW2 = W(OH_FOLLOW, pelvis=(8, -10, 0), chest=(6, -6, 2), head=(-2, 8, 0),
               hR=V(-0.02, 0.38, 1.02), rD=V(-0.30, 0.85, -0.35), rU=V(0, 0, 1), drop=0.15)
SM_F1 = W(OH_F1, pelvis=(4, -16, 0), spine=(2, -8, 0), chest=(8, -12, -4), head=(0, 14, 0),
          hR=V(0.10, 0.55, 1.35), rD=V(-0.28, 0.88, -0.42), rU=V(0.7, 0.3, -0.6), drop=0.14)
SM_FOLLOW = W(OH_FOLLOW, pelvis=(18, -24, 0), spine=(6, -10, 0), chest=(16, -18, 4), head=(-6, 16, 0),
              hR=V(-0.14, 0.42, 0.86), rD=V(-0.40, 0.30, -0.88), drop=0.21)
SM_FOLLOW2 = W(SM_FOLLOW, pelvis=(8, -16, 0), chest=(8, -10, 2), hR=V(-0.02, 0.40, 0.95),
               rD=V(-0.30, 0.85, -0.40), rU=V(0, 0, 1), drop=0.18)
DROP_FOLLOW = W(OH_F1, pelvis=(0, -10, 0), spine=(0, -4, 0), chest=(4, -6, -4), head=(0, 10, 0),
                hR=V(0.14, 0.48, 1.62), eR=V(1, -0.1, -0.4), rD=V(0.0, 0.95, 0.05), rU=V(0.4, 0, -1),
                drop=0.12)
DROP_FOLLOW2 = W(DROP_FOLLOW, hR=V(0.18, 0.44, 1.40), rD=V(0.05, 0.85, 0.45), rU=V(1, 0, -0.2), drop=0.14)
# jump smash: grounded deep explosive coil -> continuous airborne bow-arch -> scissor-kick smash -> cushioned land
JS_COIL = W(pelvis=(-50, -14, 2), spine=(-10, -6, 0), chest=(-14, -4, -4), head=(58, 22, 2),
            hR=V(0.28, -0.14, 1.32), eR=V(0.8, -0.6, -0.4), rD=V(0.22, -0.25, 0.95), rU=V(1, 0, 0),
            hL=V(-0.22, 0.44, 1.24), eL=V(-1.0, -0.2, -0.8),
            fR=V(-0.04, -0.30, 0.0), fL=V(0.05, 0.18, 0.0), yR=-72.0, yL=-30.0,
            hp=V(0.02, -0.06, 0.0), drop=0.32)
JS_LAUNCH = W(pelvis=(-54, -4, 2), spine=(-12, 2, 0), chest=(-14, 4, -6), head=(60, 14, 4),
              hR=V(0.22, -0.34, 1.68), eR=V(1.0, -0.5, -0.2), rD=V(0.18, -0.32, 0.95), rU=V(1, 0, 0),
              hL=V(-0.04, 0.42, 1.88), eL=V(-1, 0.3, -0.4),
              fR=V(-0.04, -0.26, 0.01), fL=V(0.04, 0.16, 0.01), yR=-68.0, yL=-28.0,
              hp=V(0.02, -0.06, 0.0), drop=0.09)
JS_ARCH = W(pelvis=(-58, 8, 4), spine=(-14, 8, 0), chest=(-14, 14, -10), head=(64, 6, 8),
            hR=V(0.16, -0.46, 1.72), eR=V(1.0, -0.2, 0.0), rD=V(0.18, -0.88, 0.30), rU=V(1, 0, 0),
            hL=V(-0.04, 0.44, 2.04), eL=V(-1, 0.3, -0.3),
            fR=V(-0.04, -0.38, 0.24), fL=V(0.04, -0.14, 0.18), yR=-76.0, yL=-36.0,
            hp=V(0.03, -0.12, 0.0), drop=0.05)
JS_LOAD = W(pelvis=(-42, 4, 2), spine=(-10, 4, 0), chest=(-10, 10, -12), head=(48, 10, 8),
            hR=V(0.14, -0.42, 1.54), eR=V(0.5, 0.6, 0.9), rD=V(0.06, -0.38, -0.98), rU=V(1, 0, 0),
            hL=V(-0.14, 0.38, 1.72), eL=V(-1, 0.2, -0.5),
            fR=V(-0.04, -0.36, 0.34), fL=V(0.04, 0.14, 0.22), yR=-68.0, yL=-30.0,
            hp=V(0.02, -0.10, 0.0), drop=0.04)
JS_WHIP = W(pelvis=(-22, -4, 0), spine=(-4, -2, 0), chest=(-4, 0, -12), head=(26, 12, 6),
            hR=V(0.20, -0.02, 1.94), eR=V(0.5, 0.5, 1.0), rD=V(0.32, -0.82, 0.40), rU=V(1, 0, 0),
            hL=V(-0.24, 0.24, 1.26), eL=V(-1, 0.0, -0.6),
            fR=V(-0.01, -0.20, 0.32), fL=V(0.01, 0.14, 0.24), yR=-48.0, yL=-24.0,
            hp=V(0.02, -0.04, 0.0), drop=0.02)
JS_HIT = W(pelvis=(-6, -12, 0), spine=(0, -6, 0), chest=(4, -6, -10), head=(4, 8, 2),
           hR=V(0.19, 0.28, 2.02), eR=V(1.0, 0.3, 0.1), rD=V(0.0, 0.92, 0.78), rU=V(0, 0.8, -1),
           hL=V(-0.32, 0.10, 0.98), eL=V(-1, -0.4, -0.6),
           fR=V(0.02, -0.02, 0.26), fL=V(-0.02, 0.04, 0.24), yR=-32.0, yL=-16.0,
           hp=V(0.01, 0.02, 0.0), drop=0.0)
JS_F1 = W(pelvis=(12, -16, 0), spine=(4, -8, 0), chest=(10, -12, -4), head=(-4, 14, 0),
          hR=V(0.08, 0.54, 1.36), eR=V(1.0, 0.0, -0.3), rD=V(-0.3, 0.85, -0.45), rU=V(0.7, 0.3, -0.6),
          hL=V(-0.34, -0.06, 0.98), eL=V(-1, -0.3, -0.5),
          fR=V(0.04, 0.22, 0.22), fL=V(-0.04, -0.24, 0.20), yR=-18.0, yL=-8.0,
          hp=V(0.0, 0.06, 0.0), drop=0.06)
JS_FOLLOW = W(pelvis=(16, -20, 0), spine=(6, -8, 0), chest=(14, -14, 4), head=(-6, 14, 0),
              hR=V(-0.14, 0.42, 0.92), eR=V(1.0, -0.2, -0.4), rD=V(-0.38, 0.34, -0.86), rU=V(0.3, 0.3, 1),
              hL=V(-0.36, -0.10, 0.98), eL=V(-1, -0.3, -0.5),
              fR=V(0.06, 0.20, 0.12), fL=V(-0.06, -0.18, 0.02), yR=-14.0, yL=4.0,
              hp=V(0.0, 0.08, 0.0), drop=0.14)
JS_LAND = W(pelvis=(6, -18, 0), spine=(2, -6, 0), chest=(6, -10, 2), head=(-2, 16, 0),
            hR=V(0.08, 0.46, 1.04), eR=V(0.50, -0.40, -1), rD=V(-0.18, 0.80, -0.25), rU=V(0, 0, 1),
            hL=V(-0.30, 0.10, 0.98), eL=V(-1, -0.3, -0.7),
            fR=V(0.08, 0.14, 0.0), fL=V(-0.08, -0.14, 0.0), yR=-16.0, yL=8.0,
            hp=V(0.0, 0.04, 0.0), drop=0.28)
JS_PREP = JS_COIL

# ---------------------------------------------------------------- overhead backhand (back to the net)
_BH_FEET = dict(fR=V(-0.42, -0.40, 0), fL=V(0.08, 0.10, 0), yR=120.0, yL=55.0, hp=V(-0.12, -0.14, 0))
# pivot: racket comes across in front of the chest to the backhand side
BH_PIVOT = W(pelvis=(45, -8, 0), spine=(8, -4, 0), chest=(10, -6, 0), head=(-30, 8, 0),
             hR=V(-0.12, 0.30, 1.24), eR=V(0.4, 0.4, -0.8), rD=V(-0.85, 0.20, 0.45), rU=V(0, 1, 0.2),
             hL=V(-0.3, 0.2, 1.06), eL=V(-1, -0.6, -0.4),
             fR=V(-0.18, -0.16, 0.0), fL=V(0.03, 0.08, 0), yR=55.0, yL=25.0, hp=V(-0.06, -0.06, 0), drop=0.15)
BH_TURN = W(pelvis=(85, -6, 0), spine=(16, -4, 0), chest=(20, -6, 0), head=(-60, 10, 0),
            hR=V(-0.30, -0.22, 1.22), eR=V(-0.5, -0.4, 0.5), rD=V(-0.05, -0.35, -0.9), rU=V(-0.8, -0.6, 0),
            hL=V(-0.15, -0.44, 1.04), eL=V(0.65, -0.3, -1.0), drop=0.16, **_BH_FEET)
BH_LOAD = W(BH_TURN, pelvis=(100, -6, 0), spine=(18, -4, 0), chest=(22, -4, 6), head=(-78, 16, 0),
            hR=V(-0.30, -0.30, 1.40), eR=V(-0.5, -0.3, 1), rD=V(-0.20, 0.0, -1), rU=V(-0.8, -0.6, 0),
            drop=0.10)
BH_WHIP = W(BH_LOAD, pelvis=(100, -4, 0), chest=(22, 0, 8),
            hR=V(-0.38, -0.14, 1.84), eR=V(-0.4, 0.2, 1), rD=V(-0.72, -0.38, 0.45), rU=V(-0.5, 0.3, 0.8),
            drop=0.06)
BH_HIGH = W(BH_LOAD, pelvis=(98, -2, 0), spine=(14, -2, 0), chest=(20, 4, 10), head=(-76, 26, 0),
            hR=V(-0.36, 0.08, 1.98), eR=V(-0.3, 0.5, 0.6), rD=V(-0.25, 0.30, 1), rU=V(0, 1, -0.3),
            hL=V(-0.02, -0.41, 1.0), drop=0.04)
BH_HIGH_F = W(BH_HIGH, hR=V(-0.36, 0.14, 1.96), rD=V(-0.20, 0.90, 0.40), rU=V(0, 0.4, -1), drop=0.08)
# elbow poles of the backhand windup, given in chest space (elbow leads forward, then up)
BH_PIVOT["eR"] = V(0.5, 0.5, -0.8)
BH_TURN["eR"] = V(0.0, 1, 0.3)
BH_LOAD["eR"] = V(-0.1, 0.7, 0.8)
BH_WHIP["eR"] = V(-0.2, 0.4, 1)
BH_DOWN = W(BH_HIGH_F, pelvis=(80, -6, 0), chest=(16, -2, 4), head=(-56, 14, 0),
            hR=V(-0.30, 0.20, 1.50), eR=V(-0.2, 0.8, -0.2), rD=V(-0.30, 0.60, 0.80), rU=V(0, 0.5, -1),
            fR=V(-0.36, -0.34, 0), yR=105.0, drop=0.12)
BH_RECOVER = W(READY, pelvis=(40, -8, 0), chest=(10, -4, 0), head=(-20, 8, 0),
               hR=V(-0.05, 0.40, 1.30), eR=V(0.8, 0.3, -0.6), rD=V(-0.2, 0.6, 1), rU=V(0, 1, 0),
               fR=V(-0.20, -0.20, 0), fL=V(0.02, 0.08, 0), yR=60.0, yL=20.0, hp=V(-0.06, -0.08, 0),
               drop=0.15)

# ---------------------------------------------------------------- forehand lunge family (front right)
LUNGE = dict(pelvis=(-24, -24, 4), spine=(-4, -10, 0), chest=(-6, -10, 0), head=(20, 30, 0),
             fR=V(0.12, 0.80, 0), fL=V(-0.03, -0.42, 0), yR=-22.0, yL=-60.0,
             hp=V(0.06, 0.26, 0), drop=0.36)
LUNGE_STEP = dict(pelvis=(-20, -18, 2), spine=(-4, -6, 0), chest=(-6, -6, 0), head=(16, 20, 0),
                  fR=V(0.10, 0.50, 0.0), fL=V(-0.03, -0.30, 0), yR=-20.0, yL=-45.0,
                  hp=V(0.04, 0.16, 0), drop=0.24)
_LH = dict(hL=V(-0.42, 0.0, 0.88), eL=V(-1, -0.2, -0.6))
UF_PREP = W(READY, hR=V(0.46, 0.36, 1.12), eR=V(0.50, 0, -1), rD=V(0.45, -0.45, 0.80), rU=V(0, -0.3, 1),
            **dict(LUNGE_STEP, hL=V(-0.40, 0.10, 0.98), eL=V(-1, -0.2, -0.6)))
UF_LOAD = W(READY, hR=V(0.44, 0.56, 0.84), eR=V(0.20, 0, -1), rD=V(0.95, 0.10, -0.28), rU=V(0, -0.2, 1),
            **dict(LUNGE, **_LH))
UF_LIFT = W(READY, hR=V(0.34, 0.74, 0.72), eR=V(0.60, -0.20, -1), rD=V(0.25, 0.80, -0.50), rU=V(0, 0.5, 1),
            **dict(LUNGE, **_LH))
UF_LIFT_F = W(READY, hR=V(0.26, 0.76, 1.08), eR=V(1, -0.3, -0.6), rD=V(0.0, 0.65, 0.75), rU=V(0, 1, -0.3),
              **dict(LUNGE, **dict(_LH, drop=0.33, chest=(2, -8, 0))))
UF_RECOVER = W(UF_LIFT_F, hR=V(0.30, 0.55, 1.15), rD=V(0.1, 0.4, 1), **dict(LUNGE_STEP, hL=V(-0.36, 0.10, 1.0)))
UF_NET_P = W(READY, hR=V(0.40, 0.55, 1.02), eR=V(1, -0.3, -0.7), rD=V(0.30, 0.70, 0.65), rU=V(0, -0.4, 1),
             **dict(LUNGE_STEP, hL=V(-0.40, 0.10, 0.98), eL=V(-1, -0.2, -0.6)))
UF_NET_L = W(READY, hR=V(0.36, 0.62, 0.82), eR=V(1, -0.3, -0.8), rD=V(0.25, 0.95, 0.10), rU=V(0, -0.2, 1),
             **dict(LUNGE, **_LH))
UF_NET = W(UF_NET_L, hR=V(0.35, 0.66, 0.82), rD=V(0.22, 0.97, 0.0), rU=V(0, -0.1, 1))
UF_NET_F = W(UF_NET_L, hR=V(0.34, 0.70, 0.86), rD=V(0.15, 0.90, 0.35), rU=V(0, -0.2, 1), drop=0.35)
UF_NET_R = W(UF_NET_F, hR=V(0.32, 0.55, 1.10), rD=V(0.1, 0.5, 1), **dict(LUNGE_STEP, hL=V(-0.36, 0.10, 1.0)))

# ---------------------------------------------------------------- backhand lunge (front left)
LUNGE_B = dict(pelvis=(34, -22, -4), spine=(8, -10, 0), chest=(14, -10, 0), head=(-26, 28, 0),
               fR=V(-0.44, 0.70, 0), fL=V(0.10, -0.38, 0), yR=32.0, yL=-10.0,
               hp=V(-0.14, 0.22, 0), drop=0.34)
LUNGE_B_STEP = dict(pelvis=(28, -16, -2), spine=(6, -6, 0), chest=(12, -6, 0), head=(-20, 18, 0),
                    fR=V(-0.30, 0.44, 0.0), fL=V(0.08, -0.26, 0), yR=28.0, yL=-10.0,
                    hp=V(-0.10, 0.14, 0), drop=0.22)
_LHB = dict(hL=V(-0.10, -0.25, 0.92), eL=V(-0.6, -0.6, -0.6))
UB_PREP = W(READY, hR=V(-0.16, 0.42, 1.08), eR=V(0.40, 0.40, -0.80), rD=V(-0.82, 0.05, 0.58), rU=V(0, 0.3, 1),
            **dict(LUNGE_B_STEP, hL=V(-0.20, -0.10, 1.0), eL=V(-1, -0.4, -0.6)))
UB_LOAD = W(READY, hR=V(-0.28, 0.54, 0.90), eR=V(0.60, 0.50, -0.40), rD=V(-0.95, -0.15, -0.25), rU=V(0, 0.3, 1),
            **dict(LUNGE_B, **_LHB))
UB_HIT = W(READY, hR=V(-0.30, 0.70, 0.72), eR=V(0.20, 0.10, -1), rD=V(-0.30, 0.80, -0.50), rU=V(-0.2, 0.5, 1),
           **dict(LUNGE_B, **_LHB))
UB_FOLLOW = W(READY, hR=V(-0.24, 0.74, 1.04), eR=V(0.10, 0.10, -1), rD=V(-0.10, 0.60, 0.80), rU=V(0, 1, -0.2),
              **dict(LUNGE_B, **dict(_LHB, drop=0.31)))
UB_RECOVER = W(UB_FOLLOW, hR=V(-0.10, 0.50, 1.15), rD=V(0.0, 0.4, 1), eR=V(0.30, -0.10, -1), **dict(LUNGE_B_STEP, hL=V(-0.25, 0.0, 1.0)))

# ---------------------------------------------------------------- drives (flat, chest height)
_FD = dict(fR=V(0.24, 0.06, 0), fL=V(-0.04, 0.02, 0), yR=-55.0, yL=-10.0, hp=V(0.08, 0, 0), drop=0.18)
FD_PREP = W(pelvis=(-40, -8, 0), spine=(-8, -2, 0), chest=(-20, -4, 0), head=(50, 8, 0),
            hR=V(0.46, 0.06, 1.32), eR=V(0.50, 0.30, -0.80), rD=V(0.35, -0.72, 0.60), rU=V(0, 0, 1),
            hL=V(-0.20, 0.40, 1.15), eL=V(-1, -0.3, -0.6), **_FD)
FD_LOAD = W(FD_PREP, pelvis=(-34, -8, 0), chest=(-16, -4, 0),
            hR=V(0.48, 0.10, 1.26), rD=V(0.68, -0.70, 0.12), rU=V(0, 0, 1), eR=V(0.40, 0.50, -0.70))
FD_WHIP = W(FD_PREP, pelvis=(-20, -8, 0), chest=(-8, -4, 0),
            hR=V(0.48, 0.22, 1.23), rD=V(0.97, 0.05, -0.05), rU=V(0, 1, 0), eR=V(0.40, 0.10, -1))
FD_HIT = W(FD_PREP, pelvis=(-8, -8, 0), spine=(-2, -2, 0), chest=(0, -4, 0), head=(24, 8, 0),
           hR=V(0.44, 0.30, 1.22), eR=V(0.70, -0.30, -0.90), rD=V(0.62, 0.78, 0.08), rU=V(-0.6, 1, 0),
           hL=V(-0.30, 0.20, 1.02))
FD_FOLLOW = W(FD_HIT, pelvis=(10, -8, 0), chest=(14, -4, 0), head=(4, 8, 0),
              hR=V(0.02, 0.46, 1.24), eR=V(1, -0.2, -0.6), rD=V(-0.60, 0.78, 0.15), rU=V(0, 0.2, 1))
FD_RECOVER = W(FD_FOLLOW, pelvis=(4, -9, 0), chest=(4, -4, 0), head=(2, 9, 0),
               hR=V(0.18, 0.42, 1.20), rD=V(-0.18, 0.65, 0.72), rU=V(0, 0.8, 0.6), drop=0.16)
_BD = dict(fR=V(-0.32, 0.26, 0), fL=V(0.04, -0.06, 0), yR=40.0, yL=0.0, hp=V(-0.08, 0.06, 0), drop=0.18)
BD_PREP = W(pelvis=(34, -8, 0), spine=(8, -2, 0), chest=(22, -4, 0), head=(-50, 8, 0),
            hR=V(-0.22, 0.32, 1.30), eR=V(0.2, 0.8, 0.4), rD=V(-0.72, -0.55, 0.42), rU=V(0, 0, 1),
            hL=V(-0.4, -0.2, 1.07), eL=V(-0.3, -0.6, -1.0), **_BD)
BD_LOAD = W(BD_PREP, hR=V(-0.22, 0.28, 1.27), rD=V(-0.62, -0.78, 0.0))
BD_WHIP = W(BD_PREP, pelvis=(24, -8, 0), chest=(12, -4, 0),
            hR=V(-0.28, 0.32, 1.24), rD=V(-0.97, 0.10, 0.0), rU=V(0, 1, 0))
BD_HIT = W(BD_PREP, pelvis=(12, -8, 0), spine=(2, -2, 0), chest=(0, -4, 0), head=(-20, 8, 0),
           hR=V(-0.30, 0.38, 1.22), eR=V(0.0, 0.8, 0.3), rD=V(-0.72, 0.68, 0.10), rU=V(0.6, 1, 0))
BD_FOLLOW = W(BD_HIT, pelvis=(0, -8, 0), chest=(-12, -4, 0), head=(-6, 8, 0),
              hR=V(0.0, 0.50, 1.28), eR=V(0.4, 0.6, -0.2), rD=V(0.15, 0.90, 0.35), rU=V(0, 0, 1))
BD_RECOVER = W(BD_FOLLOW, pelvis=(0, -9, 0), chest=(-4, -4, 0), head=(-2, 9, 0),
               hR=V(0.18, 0.42, 1.22), eR=V(0.8, 0.1, -0.6), rD=V(0.18, 0.60, 0.78), rU=V(0, 0.8, 0.4), drop=0.16)

# ---------------------------------------------------------------- serves
# forehand high serve: side-on, left hand holds the shuttle out in front, racket cocked behind
_SV = dict(fR=V(0.02, -0.26, 0), fL=V(-0.04, 0.22, 0), yR=-60.0, yL=-20.0)
SV_SET = W(pelvis=(-32, -8, 0), spine=(-6, -2, 0), chest=(-10, -6, 0), head=(36, 8, 0),
           hR=V(0.44, -0.10, 1.22), eR=V(0.50, 0, -1), rD=V(0.22, -0.30, 0.95), rU=V(0, 1, 0),
           hL=V(0.14, 0.44, 1.18), eL=V(-1, -0.3, -0.7), hp=V(0, -0.04, 0), drop=0.12, **_SV)
SV_BACK = W(SV_SET, pelvis=(-40, -6, 0), chest=(-14, -4, 0),
            hR=V(0.42, -0.30, 1.24), eR=V(0.60, 0.20, -0.80), rD=V(0.30, -0.85, 0.40), rU=V(0, 0, 1),
            hL=V(0.16, 0.46, 1.16), hp=V(0, -0.08, 0))
SV_LOAD = W(SV_BACK, pelvis=(-30, -8, 0), chest=(-8, -6, 0),
            hR=V(0.38, -0.12, 0.96), rD=V(0.30, -0.60, -0.75), rU=V(0, 0, 1),
            hL=V(0.22, 0.56, 1.04), hp=V(0, -0.02, 0), eR=V(0.60, -0.80, -0.30))
SV_WHIP = W(SV_LOAD, pelvis=(-20, -9, 0), chest=(-4, -7, 0),
            hR=V(0.32, 0.0, 0.98), rD=V(0.30, -0.25, -0.92), rU=V(0, 1, 0),
            hL=V(0.22, 0.62, 1.02), hp=V(0, 0.02, 0))
SV_HIT = W(SV_SET, pelvis=(-10, -10, 0), spine=(-2, -4, 0), chest=(0, -8, 0), head=(16, 12, 0),
           hR=V(0.28, 0.12, 0.97), eR=V(0.40, -1, -0.10), rD=V(0.10, 0.95, -0.15), rU=V(0, 0.4, 1),
           hL=V(0.18, 0.64, 1.02), hp=V(0, 0.06, 0))
SV_F1 = W(SV_HIT, pelvis=(0, -9, 0), chest=(8, -6, 0), head=(6, 10, 0),
          hR=V(0.20, 0.45, 1.18), rD=V(0.0, 0.75, 0.65), rU=V(0, 1, 0),
          hL=V(-0.20, 0.30, 1.00), hp=V(0, 0.08, 0), eR=V(0.60, -0.30, -1))
SV_FOLLOW = W(SV_HIT, pelvis=(10, -8, 0), spine=(2, -2, 0), chest=(16, -4, 0), head=(0, 8, 0),
              hR=V(-0.20, 0.40, 1.50), eR=V(0.60, 0.60, -0.90), rD=V(-0.45, 0.10, 0.90), rU=V(0, 1, 0),
              hL=V(-0.32, 0.0, 1.0), hp=V(0, 0.10, 0), fR=V(0.02, -0.14, 0))
# backhand short serve: square stance, right foot forward, racket head down in front of the waist,
# shuttle held by its feathers in front of the racket face
_SS = dict(fR=V(0.0, 0.20, 0), fL=V(-0.02, -0.14, 0), yR=-5.0, yL=25.0, hp=V(0, 0.04, 0), drop=0.14)
SS_SET = W(pelvis=(4, -10, 0), spine=(0, -3, 0), chest=(2, -4, 0), head=(-4, 14, 0),
           hR=V(0.08, 0.31, 1.24), eR=V(1, 0.10, 0.10), rD=V(-0.46, 0.30, -0.80), rU=V(0, 1, 0.3),
           hL=V(-0.24, 0.54, 0.92), eL=V(-1, -0.3, -0.6), **_SS)
SS_LOAD = W(SS_SET, hR=V(0.08, 0.27, 1.25), rD=V(-0.52, 0.18, -0.82))
SS_HIT = W(SS_SET, hR=V(0.06, 0.32, 1.25), rD=V(-0.40, 0.52, -0.76), hL=V(-0.30, 0.46, 0.90))
SS_UP = W(SS_SET, hR=V(0.14, 0.40, 1.24), eR=V(0.40, -0.30, -1), rD=V(-0.10, 0.90, 0.40), rU=V(0, 0, 1),
          hL=V(-0.30, 0.12, 1.0), drop=0.15)
SS_FOLLOW = W(SS_SET, hR=V(0.06, 0.38, 1.27), rD=V(-0.32, 0.70, -0.62), hL=V(-0.34, 0.22, 0.98))

# ---------------------------------------------------------------- celebrations
CHEER = W(pelvis=(0, -2, 0), spine=(0, 2, 0), chest=(0, 6, 0), head=(0, 20, 0),
          hR=V(0.30, 0.10, 2.00), eR=V(1, 0, -0.3), rD=V(0.2, 0.1, 1), rU=V(0, 1, 0),
          hL=V(-0.28, 0.24, 1.22), eL=V(-1, -0.3, -1),
          fR=V(0.02, 0.0, 0), fL=V(-0.02, 0.0, 0), drop=0.05)
CHEER_PUMP = W(CHEER, hR=V(0.30, 0.14, 1.92), hL=V(-0.24, 0.30, 1.30), eL=V(-1, -0.6, -0.6), drop=0.12,
               chest=(0, 2, 0), head=(0, 14, 0))
SAD_0 = W(pelvis=(0, -8, 0), spine=(0, -3, 0), chest=(0, -6, 0), head=(0, -6, 0),
          hR=V(0.28, 0.34, 1.00), eR=V(1, -0.4, -0.6), rD=V(0.20, 1, 0.10), rU=V(0, 0, 1),
          hL=V(-0.22, 0.24, 1.15), eL=V(-1, -0.3, -0.8), fR=V(0.04, 0.0, 0), fL=V(-0.04, 0.0, 0), drop=0.08)
SAD = W(pelvis=(0, -6, 0), spine=(0, -4, 0), chest=(0, -12, 0), head=(0, -28, 0),
        hR=V(0.26, 0.20, 0.86), eR=V(1, -0.4, -0.6), rD=V(0.15, 0.55, -0.82), rU=V(0, 0, 1),
        hL=V(-0.04, 0.30, 1.56), eL=V(-1, 0.2, -1),
        fR=V(0.0, 0.0, 0), fL=V(0.0, 0.0, 0), drop=0.04)

# ---------------------------------------------------------------- diving saves (Ctrl)
# Forehand dive to right / front-right: explosive push-off -> full-stretch airborne scoop ->
# chest/left-hand slide -> push-up recovery back to ready stance.
DR_PUSH = W(pelvis=(-42, -32, 6), spine=(-6, -8, 0), chest=(-8, -6, 4), head=(34, 34, 0),
            hR=V(0.55, 0.36, 0.78), eR=V(0.30, -0.10, -1), rD=V(0.75, 0.45, -0.35), rU=V(0, 0, 1),
            hL=V(-0.32, 0.14, 0.74), eL=V(-1, -0.4, -0.4),
            fR=V(0.20, 0.30, 0), fL=V(-0.22, -0.26, 0), yR=-55.0, yL=-40.0,
            hp=V(0.12, 0.10, 0), drop=0.40)
DR_FLY = W(pelvis=(-58, -68, 8), spine=(0, 8, 0), chest=(-4, 12, 4), head=(30, 44, -6),
           hR=V(0.88, 0.56, 0.40), eR=V(0.4, -0.2, -0.9), rD=V(0.80, 0.50, -0.18), rU=V(0, 0.2, 1),
           hL=V(0.28, 0.80, 0.28), eL=V(-0.3, 0.9, 0.55),
           fR=V(-0.62, -0.44, 0.20), fL=V(-0.56, -0.56, 0.14), yR=-62.0, yL=-58.0,
           hp=V(0.18, 0.14, 0), drop=0.70)
DR_HIT = W(pelvis=(-56, -70, 8), spine=(0, 10, 0), chest=(-2, 14, 4), head=(28, 44, -6),
           hR=V(0.94, 0.64, 0.40), eR=V(0.4, -0.2, -0.9), rD=V(0.75, 0.58, 0.12), rU=V(-0.2, 0.3, 1),
           hL=V(0.34, 0.84, 0.18), eL=V(-0.3, 0.9, 0.55),
           fR=V(-0.68, -0.46, 0.16), fL=V(-0.60, -0.58, 0.10), yR=-62.0, yL=-58.0,
           hp=V(0.22, 0.16, 0), drop=0.72)
DR_SLIDE = W(pelvis=(-52, -74, 10), spine=(0, 12, 0), chest=(0, 14, 6), head=(24, 44, -6),
             hR=V(0.78, 0.64, 0.52), eR=V(0.5, 0.0, -0.8), rD=V(0.35, 0.50, 0.78), rU=V(0, 1, 0),
             hL=V(0.38, 0.82, 0.10), eL=V(-0.3, 0.9, 0.55),
             fR=V(-0.66, -0.44, 0.04), fL=V(-0.56, -0.52, 0.03), yR=-60.0, yL=-55.0,
             hp=V(0.20, 0.14, 0), drop=0.80)
DR_RISE = W(pelvis=(-30, -40, 4), spine=(0, 4, 0), chest=(-4, 4, 2), head=(18, 28, 0),
            hR=V(0.48, 0.48, 0.90), eR=V(0.9, -0.3, -0.5), rD=V(0.25, 0.55, 0.80), rU=V(0, 1, 0),
            hL=V(-0.18, 0.24, 0.50), eL=V(-1, -0.3, 0.2),
            fR=V(0.16, 0.26, 0), fL=V(-0.20, -0.22, 0), yR=-35.0, yL=-28.0,
            hp=V(0.08, 0.06, 0), drop=0.40)

# Backhand dive to left / front-left: turn left shoulder back, right arm stretches across to -X/+Y
DL_PUSH = W(pelvis=(44, -32, -6), spine=(6, -8, 0), chest=(10, -6, -4), head=(-36, 34, 0),
            hR=V(-0.42, 0.42, 0.82), eR=V(0.40, 0, -0.80), rD=V(-0.78, 0.42, -0.30), rU=V(0, 0.2, 1),
            hL=V(-0.34, -0.14, 0.76), eL=V(-0.6, -0.8, -0.2),
            fR=V(-0.30, 0.26, 0), fL=V(0.18, -0.24, 0), yR=52.0, yL=32.0,
            hp=V(-0.12, 0.10, 0), drop=0.38)
DL_FLY = W(pelvis=(58, -68, -8), spine=(0, 8, 0), chest=(6, 12, -4), head=(-32, 44, 6),
           hR=V(-0.80, 0.66, 0.40), eR=V(-0.2, 0.85, -0.25), rD=V(-0.80, 0.48, -0.18), rU=V(0, 0.2, 1),
           hL=V(-0.88, -0.18, 0.28), eL=V(-0.7, -0.65, 0.55),
           fR=V(0.56, -0.46, 0.18), fL=V(0.60, -0.58, 0.14), yR=60.0, yL=55.0,
           hp=V(-0.18, 0.14, 0), drop=0.70)
DL_HIT = W(pelvis=(56, -70, -8), spine=(0, 10, 0), chest=(4, 14, -4), head=(-30, 44, 6),
           hR=V(-0.86, 0.72, 0.40), eR=V(-0.2, 0.85, -0.25), rD=V(-0.75, 0.58, 0.12), rU=V(0.2, 0.3, 1),
           hL=V(-0.92, -0.10, 0.18), eL=V(-0.7, -0.65, 0.55),
           fR=V(0.62, -0.48, 0.14), fL=V(0.64, -0.60, 0.12), yR=60.0, yL=55.0,
           hp=V(-0.22, 0.16, 0), drop=0.72)
DL_SLIDE = W(pelvis=(52, -74, -10), spine=(0, 12, 0), chest=(2, 14, -6), head=(-26, 44, 6),
             hR=V(-0.82, 0.76, 0.52), eR=V(-0.2, 0.90, -0.15), rD=V(-0.35, 0.50, 0.78), rU=V(0, 1, 0),
             hL=V(-0.86, 0.02, 0.10), eL=V(-0.7, -0.65, 0.55),
             fR=V(0.60, -0.46, 0.04), fL=V(0.66, -0.56, 0.04), yR=58.0, yL=52.0,
             hp=V(-0.20, 0.14, 0), drop=0.80)
DL_RISE = W(pelvis=(30, -40, -4), spine=(0, 4, 0), chest=(6, 4, -2), head=(-18, 28, 0),
            hR=V(-0.26, 0.52, 0.90), eR=V(0.4, 0.4, -0.6), rD=V(-0.20, 0.55, 0.80), rU=V(0, 1, 0),
            hL=V(-0.24, 0.32, 0.50), eL=V(-0.8, -0.4, 0.2),
            fR=V(-0.20, 0.26, 0), fL=V(0.14, -0.20, 0), yR=32.0, yL=22.0,
            hp=V(-0.08, 0.06, 0), drop=0.40)

# Forward dive (toward a tight net drop)
DF_PUSH = W(pelvis=(-14, -34, 2), spine=(-2, -8, 0), chest=(-4, -6, 0), head=(10, 34, 0),
            hR=V(0.32, 0.62, 0.78), eR=V(0.9, -0.3, -0.6), rD=V(0.18, 0.90, -0.25), rU=V(0, 0.2, 1),
            hL=V(-0.32, 0.18, 0.74), eL=V(-1, -0.4, -0.4),
            fR=V(0.12, 0.44, 0), fL=V(-0.10, -0.32, 0), yR=-16.0, yL=-12.0,
            hp=V(0.04, 0.16, 0), drop=0.38)
DF_FLY = W(pelvis=(-16, -68, 4), spine=(0, 8, 0), chest=(-2, 12, 2), head=(10, 46, 0),
           hR=V(0.36, 1.02, 0.40), eR=V(0.8, -0.2, -0.7), rD=V(0.15, 0.96, -0.15), rU=V(0, 0.2, 1),
           hL=V(-0.36, 0.78, 0.28), eL=V(-0.9, 0.1, 0.55),
           fR=V(0.04, -0.78, 0.18), fL=V(-0.12, -0.82, 0.14), yR=-18.0, yL=-10.0,
           hp=V(0.06, 0.22, 0), drop=0.70)
DF_HIT = W(pelvis=(-14, -70, 4), spine=(0, 10, 0), chest=(0, 14, 2), head=(8, 46, 0),
           hR=V(0.36, 1.08, 0.40), eR=V(0.8, -0.2, -0.7), rD=V(0.12, 0.96, 0.14), rU=V(0, 0.3, 1),
           hL=V(-0.38, 0.82, 0.18), eL=V(-0.9, 0.1, 0.55),
           fR=V(0.04, -0.82, 0.14), fL=V(-0.12, -0.86, 0.10), yR=-18.0, yL=-10.0,
           hp=V(0.06, 0.26, 0), drop=0.72)
DF_SLIDE = W(pelvis=(-12, -74, 4), spine=(0, 12, 0), chest=(0, 14, 2), head=(6, 46, 0),
             hR=V(0.32, 0.96, 0.52), eR=V(0.8, 0.0, -0.6), rD=V(0.08, 0.58, 0.80), rU=V(0, 1, 0),
             hL=V(-0.36, 0.82, 0.10), eL=V(-0.9, 0.1, 0.55),
             fR=V(0.04, -0.78, 0.04), fL=V(-0.12, -0.80, 0.03), yR=-16.0, yL=-10.0,
             hp=V(0.04, 0.24, 0), drop=0.80)
DF_RISE = W(pelvis=(-8, -40, 2), spine=(0, 4, 0), chest=(0, 4, 0), head=(4, 28, 0),
            hR=V(0.32, 0.60, 0.90), eR=V(0.9, -0.2, -0.5), rD=V(0.10, 0.55, 0.82), rU=V(0, 1, 0),
            hL=V(-0.26, 0.28, 0.50), eL=V(-1, -0.3, 0.2),
            fR=V(0.10, 0.36, 0), fL=V(-0.08, -0.26, 0), yR=-16.0, yL=6.0,
            hp=V(0.02, 0.10, 0), drop=0.40)
