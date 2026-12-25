"""Poses used between strokes: relaxed carry, and the racket preparations (架拍)."""
from panda3d.core import Vec3
from .clips import blend
from .poses import BD_PREP, BH_PIVOT, FD_PREP, OH_PREP, READY, W
from .skeleton import V


# ---------------------------------------------------------------- anticipation layer
# How a real player carries the racket between shots: relaxed in front of the body while the
# shuttle travels to the opponent, a split step as the opponent strikes, then the racket is "set"
# (架拍) for the incoming shot the moment its height / side is read.
CARRY = W(pelvis=(0, -4, 0), spine=(0, -1, 0), chest=(0, 0, 0), head=(0, 6, 0),
          hR=V(0.23, 0.19, 0.985), eR=V(0.35, -1, -0.3), rD=V(-0.22, 0.80, -0.50), rU=V(1, 0.2, 0),
          hL=V(-0.24, 0.11, 0.965), eL=V(-0.35, -1, -0.3), fR=V(0.05, 0.03, 0), fL=V(-0.05, -0.03, 0),
          yR=-14.0, yL=12.0, drop=-0.012)


def _prep_from(src, w, keep_feet=0.5):
    p = blend(READY, src, w)
    p["fR"] = Vec3(READY["fR"]) * (1 - keep_feet) + Vec3(p["fR"]) * keep_feet
    p["fL"] = Vec3(READY["fL"]) * (1 - keep_feet) + Vec3(p["fL"]) * keep_feet
    return p


PREP = {
    "oh": _prep_from(OH_PREP, 0.92, 0.8),      # side-on, racket up by the head, free arm rising
    "bh_oh": _prep_from(BH_PIVOT, 0.75, 0.6),  # turning to the backhand corner
    "fh": _prep_from(FD_PREP, 0.70, 0.5),      # racket drawn back on the forehand side
    "bh": _prep_from(BD_PREP, 0.70, 0.5),      # racket across the chest
    # low shots: racket head dropped in front, knees loaded, ready to step in
    "fh_low": W(READY, pelvis=(-12, -14, 0), spine=(-4, -5, 0), chest=(-6, -8, 0), head=(14, 14, 0),
                hR=V(0.35, 0.42, 0.93), eR=V(0.6, -0.4, -1), rD=V(0.50, 0.72, -0.30), rU=V(0, 0, 1),
                hL=V(-0.30, 0.20, 0.95), eL=V(-0.7, -0.4, -1), drop=0.19),
    "bh_low": W(READY, pelvis=(22, -14, 0), spine=(6, -5, 0), chest=(14, -8, 0), head=(-14, 14, 0),
                hR=V(-0.14, 0.46, 0.88), eR=V(0.5, 0.4, -0.7), rD=V(-0.62, 0.62, -0.30), rU=V(0, 0, 1),
                hL=V(-0.42, -0.04, 1.05), eL=V(-0.5, -0.5, -1), drop=0.19),
}
