"""Where and when can a player meet the shuttle?  Shared by the AI, the position assist and the
first-person guides."""
import math
from panda3d.core import Vec3


def best_contact(path, now, pos, side, speed, zmax=2.85, zmin=0.25, tmin=0.05, contact=None):
    """Best interception on the predicted path for a player at `pos` (world) on court half `side`.

    path: [(abs time, Vec3 pos, Vec3 vel)].  contact: {clip: sweet-spot offset} (optional, exact standing
    spots).  Returns dict(t, point, stand, slack, overhead, side) or None; slack < 0 = can't get there
    in time (the least late option)."""
    best = fallback = None
    s = 1.0 if side < 0 else -1.0
    for (t_abs, p, v) in path:
        if p.y * side < 0.25 or p.z < zmin or p.z > zmax:
            continue
        t = t_abs - now
        if t < tmin:
            continue
        overhead, low = p.z >= 1.75, p.z < 0.95
        for hand in ("fh", "bh"):
            clip = ("clear" if overhead else ("lift" if low else "drive")) if hand == "fh" else \
                   ("bh_high" if overhead else ("bh_lift" if low else "bh_drive"))
            off = contact.get(clip) if contact else None
            if off is None:
                off = Vec3(0.42 if hand == "fh" else -0.42, 0.30 if overhead else 0.6, 0)
            stand = Vec3(p.x - off.x * s, p.y - off.y * s, 0)
            stand.y = side * max(0.35, min(7.4, stand.y * side))
            need = max(0.0, math.hypot(stand.x - pos.x, stand.y - pos.y) - 0.15) / speed + 0.04
            slack = t - need
            c = dict(t=t_abs, point=Vec3(p), stand=stand, slack=slack, overhead=overhead, side=hand, clip=clip)
            if slack >= 0:
                score = p.z * 0.9 - t * 0.25 + (0.7 if overhead else 0.0) - (0.45 if hand == "bh" else 0.0)
                if best is None or score > best[0]:
                    best = (score, c)
            elif fallback is None or slack > fallback[0]:
                fallback = (slack, c)
    return best[1] if best else (fallback[1] if fallback else None)
