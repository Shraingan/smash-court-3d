"""How good is the doubles partner?  Scripted humans of different kinds play a match in doubles.

    python tools/partner.py [--human idle|whiff|half|normal] [--seed 1] [--frames 9000] [--diff 普通] [--log]

idle: never moves or swings.  whiff: runs to the shuttle but always swings past it.  half: plays only what
comes to where he stands.  normal: runs and hits.  Counted are the shuttles of a rally that fell into the
own court although the partner could have reached them, what he did about them, and how long he stood still."""
import argparse
import math
import os
import random
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from panda3d.core import ClockObject, Vec3, loadPrcFileData  # noqa: E402

loadPrcFileData("", ("load-display p3headlessgl\n" if sys.platform.startswith("linux") else "")
                + "window-type offscreen\nwin-size 320 180\naudio-library-name null\nnotify-level error")
from game.actors.movement import Movement  # noqa: E402
from game.app import Game  # noqa: E402
from game.sim.intercept import best_contact  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--human", default="normal", choices=("idle", "whiff", "half", "normal"))
ap.add_argument("--seed", type=int, default=1)
ap.add_argument("--frames", type=int, default=9000)
ap.add_argument("--diff", default="普通")
ap.add_argument("--log", action="store_true")
args = ap.parse_args()
random.seed(args.seed)
DT = 1 / 60.0


class Human:
    shot, wait = -1, 0.0


def key_dir(self):
    """Keyboard of the scripted human."""
    g, a = self.g, self.g.player
    if g.state == "serve":
        if g.server_ath is a and random.random() < 0.03:
            g.on_shot(random.choice(["clear", "drop"]))
        return Vec3(0, 0, 0)
    if args.human == "idle" or g.state != "rally":
        return Vec3(0, 0, 0)
    if g.shot_id != Human.shot:
        Human.shot, Human.wait = g.shot_id, 0.25 * random.uniform(0.8, 1.3)
    Human.wait -= DT
    tgt = Vec3(0, -3.6, 0) if args.human != "half" else Vec3(1.3, -3.8, 0)
    sp = self.spot
    if sp is not None and args.human != "half" and Human.wait <= 0:
        tgt = Vec3(sp["stand"])
        if args.human == "whiff":
            tgt += Vec3(1.9 if tgt.x < 0 else -1.9, 0, 0)
    if sp is not None and a.pending is None and a.intent is None and sp["t"] - g.sim_time < 0.33:
        if args.human != "half" or sp["slack"] > -0.05:
            g.on_shot(random.choice(["clear", "smash", "drop", "drive"] if sp["overhead"] else ["clear", "drop", "drive"]))
    d = tgt - a.pos
    return Vec3((d.x > .18) - (d.x < -.18), (d.y > .18) - (d.y < -.18), 0)


Movement.key_dir = key_dir
g = Game()
clock = ClockObject.getGlobalClock()
clock.setMode(ClockObject.MNonRealTime)
clock.setFrameRate(60)
g.settings.update(mode="双打", difficulty=args.diff)
g.start_match()
for w in g.graphicsEngine.getWindows():
    w.setActive(False)

count, hits, still, away, cur, state = Counter(), Counter(), 0.0, 0.0, None, None
takes, first, prev = Counter(), Counter(), None                   # takeovers by the partner and what the human was doing
near = []                                      # distance between the partners during rallies
for frame in range(args.frames):
    sh, m, h = g.shuttle, g.mate, g.player
    if g.state == "rally" and sh.state == "flight" and sh.last == "A" and not g.serve_flag:
        if cur is None or cur["id"] != g.shot_id:
            sp = best_contact(g.predict_path, g.sim_time, m.pos, m.side, 5.1, contact=g.hitting.contact_off)
            cur = dict(id=g.shot_id, slack=sp["slack"] if sp else -9.0, tried="", still=0.0, t0=g.sim_time, kind=g.last_shot,
                       mate=Vec3(m.pos), human=Vec3(h.pos), land=g.predicted_land)
            count["shuttles"] += 1
        if m.dive is not None:
            cur["tried"] = "dive"
        elif m.pending is not None and not cur["tried"]:
            cur["tried"] = "swing"
        who = g.brains["P"].assignee
        if prev is None and who is not None:       # first choice as the opponents strike
            br = g.brains["P"]
            rh, rm = br._first_reach(h), br._first_reach(m)
            first["you" if who is h else "partner"] += 1
            if who is m and rh and rm and rh[2] > 0.3 and rh[2] > rm[2] + 0.35:
                first["partner although you were clearly better placed"] += 1
            if br.trust < 0.45:
                first["(low trust)"] += 1
        if prev is h and who is m:
            br = g.brains["P"]
            sp = best_contact(g.predict_path, g.sim_time, h.pos, h.side, 5.4, contact=g.hitting.contact_off)
            why = ("he missed" if h.key in br.missed else "out of his reach" if sp is None or sp["slack"] < -0.15 else
                   "he was in place" if (sp["stand"] - h.pos).length() < 1.0 else
                   "he was running there" if h.vel.length() > 2 else "he did not go")
            takes[why] += 1
        prev = who
        t_left = g.predict_path[-1][0] - g.sim_time if g.predict_path else 0
        if g.brains["P"].assignee is not h and g.sim_time - cur["t0"] > 0.3 and m.vel.length() < 0.25 and m.pending is None \
                and (g.ctls["T"].plan is None or (g.ctls["T"].plan["stand"].xy + m.pos.xy).length() > 0.5) \
                and m.dive is None and math.hypot(sh.pos.x - m.pos.x, sh.pos.y - m.pos.y) > 1.2:
            still += DT
            cur["still"] += DT
    old, last = g.state, g.last_hitter
    sid = g.shot_id
    g.taskMgr.step()
    if g.shot_id != sid and g.last_hitter is not None and g.last_hitter.team == "P" and not g.serve_flag:
        hits[g.last_hitter.key] += 1
        cur = prev = None
    if old == "rally":
        near.append((h.pos - m.pos).length())
    if old == "rally" and g.state != "rally":
        if cur is not None and g.match.server == "A":
            cls = "not reachable" if cur["slack"] < -0.12 else "lost, partner tried (%s)" % cur["tried"] if cur["tried"] \
                else "LOST, PARTNER ONLY WATCHED"
            count[cls] += 1
            if args.log and "WATCHED" in cls:
                print("  %-10s land (%.1f, %.1f)  partner (%.1f, %.1f)  human (%.1f, %.1f)  slack %.2f  still %.2f s" % (
                    cur["kind"], *cur["land"].xy, *cur["mate"].xy, *cur["human"].xy, cur["slack"], cur["still"]))
        cur = None
    if g.state == "end":
        break
n = max(1, count.pop("shuttles"))
print("PARTNER human=%s seed=%d  score %s  shuttles against us %d  played: you %d, partner %d" % (
    args.human, args.seed, g.match.score, n, hits["P"], hits["T"]))
print("   ", dict(count), " partner stood still %.1f s" % still, " partners closer than 0.9 m: %.0f %%" % (
    100.0 * sum(d < 0.9 for d in near) / max(1, len(near))))
print("    first choice:", dict(first), " taken over from you:", dict(takes))
