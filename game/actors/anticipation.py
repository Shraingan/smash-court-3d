"""Readiness between shots, like a real player: relaxed after the own stroke, split step as the
opponent strikes, racket set (架拍) for the incoming shot once its height and side are read."""
import math

from panda3d.core import Vec3


def incoming_contact(g, a):
    """(time, point) where athlete a will most likely meet the shuttle."""
    best = None
    for (t, p, v) in g.predict_path:
        if t < g.sim_time or p.y * a.side <= 0.05:
            continue
        if 0.1 < p.z < 3.3 and math.hypot(p.x - a.pos.x, p.y - a.pos.y) < 2.6:
            return t - g.sim_time, p
        best = (t - g.sim_time, p)
    return best if best else (9.0, Vec3(g.shuttle.pos))


def _prep(a, p):
    lx = a.local_x(p)
    if p.z >= 1.75:
        return "bh_oh" if lx < -0.38 else "oh"
    if p.z >= 0.95:
        return "bh" if lx < -0.10 else "fh"
    return "bh_low" if lx < -0.10 else "fh_low"


def drive(g, a):
    """Set readiness and racket preparation of one character for this frame."""
    c = a.char
    ready, kind, w = 1.0, None, 0.0
    if g.state in ("point", "end"):
        ready = 0.1
    elif g.state == "menu":
        ready = 0.3
    elif g.state == "serve":
        ready = 1.0 if a is g.receiver else (0.85 if a.team != g.match.server else 0.6)
    elif g.shuttle.state != "flight":
        ready = 0.5
    elif g.shuttle.last == a.team:
        # own shot on its way: recover relaxed, tighten as the opponent is about to strike
        t = min(incoming_contact(g, o)[0] for o in g.athletes if o.team != a.team)
        ready = 0.15 + 0.85 * max(0.0, min(1.0, (0.70 - t) / 0.45))
    elif not (g.doubles and g.brains[a.team].assignee not in (None, a)):       # not the partner's shuttle
        t, p = incoming_contact(g, a)
        if t <= 0.95:
            kind, w = _prep(a, p), max(0.0, min(1.0, (0.95 - t) / 0.5))
    if a is g.player and g.first_person:
        # own racket waits low at the side of the view and comes up only for the stroke
        ready *= 0.25
        w = max(0.0, w - 0.45) if kind in ("oh", "bh_oh") else w * 0.6
    c.set_readiness(ready)
    c.set_prep(kind, w)
