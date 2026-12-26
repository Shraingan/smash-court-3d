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


def _intent_prep(a, p, kind):
    """The human already chose the shot: set the racket for that stroke while still running."""
    lx = a.local_x(p)
    if kind in ("smash", "clear") and p.z >= 1.45:
        return "bh_oh" if lx < -0.38 else "oh"
    return _prep(a, p)


def drive(g, a):
    """Set readiness and racket preparation of one character for this frame."""
    c = a.char
    ready, kind, w, receive, intent = 1.0, None, 0.0, False, None
    if g.state in ("point", "end"):
        ready = 0.1
    elif g.state == "menu":
        ready = 0.3
    elif g.state == "serve":
        receive = a is g.receiver
        ready = 1.0 if receive else (0.9 if a.team != g.match.server else 0.7)
    elif g.shuttle.state != "flight":
        ready = 0.5
    elif g.shuttle.last == a.team:
        # own shot on its way: recover relaxed, tighten as the opponent is about to strike
        t = min(incoming_contact(g, o)[0] for o in g.athletes if o.team != a.team)
        ready = 0.3 + 0.7 * max(0.0, min(1.0, (0.70 - t) / 0.45))
    elif not (g.doubles and g.brains[a.team].assignee not in (None, a)):       # not the partner's shuttle
        t, p = incoming_contact(g, a)
        intent = getattr(a, "intent", None)
        if intent:
            if t <= 1.5:
                kind, w = _intent_prep(a, p, intent.get("kind")), 1.0
        elif t <= 0.95:
            kind, w = _prep(a, p), max(0.0, min(1.0, (0.95 - t) / 0.5))
            if a is g.player:
                w *= 0.55                               # the rest follows visibly when the key is pressed
    if a is g.player and g.first_person:
        # own racket waits low at the side of the view and comes up only for the stroke
        ready *= 0.25
        w = max(0.0, w - 0.45) if kind in ("oh", "bh_oh") else w * 0.6
    c.set_readiness(ready, receive and not (a is g.player and g.first_person))
    c.set_prep(kind, w, quick=bool(intent))
