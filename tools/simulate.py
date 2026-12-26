"""Headless match with a scripted human (8-direction keys + shot keys, like a real player).

    python tools/simulate.py [--mode 双打] [--diff 普通] [--view 第一人称] [--seed 1] [--frames 20000]

--early presses the shot key long before the shuttle arrives, --mash also presses random other keys, jumps and dives.

Prints score, rally lengths, shot counts and how close the racket really is to the shuttle at contact.
Use it after every gameplay change: difficulty balance and hit quality show up here first."""
import argparse
import os
import random
import statistics as st
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from panda3d.core import ClockObject, Vec3, loadPrcFileData  # noqa: E402

loadPrcFileData("", ("load-display p3headlessgl\n" if sys.platform.startswith("linux") else "")
                + "window-type offscreen\nwin-size 320 180\naudio-library-name null\nnotify-level error")
from game.actors.hitting import Hitting  # noqa: E402
from game.actors.movement import Movement  # noqa: E402
from game.app import Game  # noqa: E402
from game.sim.flight import Flight  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--mode", default="单打")
ap.add_argument("--diff", default="自适应")
ap.add_argument("--view", default="第三人称")
ap.add_argument("--format", default="21分 · 一局")
ap.add_argument("--seed", type=int, default=1)
ap.add_argument("--frames", type=int, default=20000)
ap.add_argument("--react", type=float, default=0.25, help="reaction time of the scripted human")
ap.add_argument("--jump", type=float, default=0.3, help="share of overheads played in the air")
ap.add_argument("--early", type=float, default=0.35, help="shot key is pressed this long before contact (s)")
ap.add_argument("--mash", type=float, default=0.0, help="random extra key presses per second")
args = ap.parse_args()
random.seed(args.seed)


class Script:
    shot, wait, jump = -1, 0.0, False


KINDS = ["clear", "smash", "drop", "drive"]
latency, hold = Counter(), dict(now=0.0, longest=0.0)


def press(g, kind):
    """Press a shot key and note what the player sees of it in the same frame."""
    a = g.player
    clip, old = a.char.clip, (a.pending and a.pending["kind"], getattr(a, "intent", None))
    g.on_shot(kind)
    new = (a.pending and a.pending["kind"], getattr(a, "intent", None))
    latency["swing" if a.char.clip is not clip else ("intent / switch" if new != old else "no change")] += 1


def key_dir(self):
    g, a, sp = self.g, self.g.player, self.spot
    if g.shot_id != Script.shot:
        Script.shot, Script.wait = g.shot_id, args.react * random.uniform(0.8, 1.3)
        Script.jump = random.random() < args.jump
    Script.wait -= 1 / 60.0
    if args.mash and random.random() < args.mash / 60.0:
        act = random.choice(KINDS * 2 + ["jump", "dive"])
        g.on_jump() if act == "jump" else (g.on_dive() if act == "dive" else press(g, act))
    if g.state == "serve":
        if g.server_ath is a and random.random() < 0.03:
            g.on_shot(random.choice(["clear", "drop"]))
        return Vec3(0, 0, 0)
    tgt = Vec3(0, -3.6, 0)
    if sp is not None:
        tgt = Vec3(a.pos)
        if Script.wait <= 0:
            tgt = sp["stand"]
            t = sp["t"] - g.sim_time
            if (sp["overhead"] and Script.jump and a.jump is None and t < 0.36 and sp["point"].z > 2.4
                    and (tgt - a.pos).length() < 1.0):
                g.on_jump()
            if a.pending is None and getattr(a, "intent", None) is None and t < args.early:
                press(g, random.choice(KINDS if sp["overhead"] else ["clear", "drop", "drive"]))
                swing = a.pending or getattr(a, "intent", None)
                if swing:
                    swing["aim"] = [random.choice([-1, 0, 1]), random.choice([-1, 0, 1])]
    d = tgt - a.pos
    return Vec3((d.x > .18) - (d.x < -.18), (d.y > .18) - (d.y < -.18), 0)


Movement.key_dir = key_dir
struck, gaps, played, rallies, reasons = [], {}, Counter(), [], Counter()
late = []                                      # clip time minus contact time when the shuttle was struck
strike, point, launch = Hitting._strike, Game._point, Flight.launch
heads, contacts, paths = {}, [], {}            # racket heads of the last frames; (athlete, dive?, point) of this frame


def on_launch(self, a, shot, p, v, serve=False):
    if not serve:
        contacts.append((a, a.dive is not None, Vec3(p)))
    launch(self, a, shot, p, v, serve)


def to_path(p, path):
    """Distance of point p from the way the racket head has taken."""
    best = 9.0
    for a, b in zip(path, path[1:]):
        d = b - a
        f = max(0.0, min(1.0, (p - a).dot(d) / max(1e-9, d.lengthSquared())))
        best = min(best, (a + d * f - p).length())
    return best


def on_strike(self, a):
    clip = a.char.clip
    if a.key == "P" and clip is not None:
        late.append(a.char.clip_t - clip.contact)
    strike(self, a)
    struck.append((a, Vec3(self.g.shuttle.pos)))
    played[(a.key, self.g.last_shot + (" (空中)" if a.airborne else ""))] += 1


def on_point(self, winner, reason):
    rallies.append(self.rally)
    reasons[(winner, reason)] += 1
    point(self, winner, reason)


Hitting._strike, Game._point, Flight.launch = on_strike, on_point, on_launch
g = Game()
clock = ClockObject.getGlobalClock()
clock.setMode(ClockObject.MNonRealTime)
clock.setFrameRate(60)
g.settings.update(mode=args.mode, difficulty=args.diff, view=args.view, format=args.format)
g.start_match()
for w in g.graphicsEngine.getWindows():
    w.setActive(False)
for _ in range(args.frames):
    char = g.player.char
    clip, clip_t = char.clip, char.clip_t
    g.taskMgr.step()
    if clip is not None and char.clip is clip and char.clip_t == clip_t and g.state == "rally":
        hold["now"] += 1 / 60.0
        hold["longest"] = max(hold["longest"], hold["now"])
    else:
        hold["now"] = 0.0
    for a, p in struck:
        gaps.setdefault(a.key, []).append((a.char.sweet.getPos(g.render) - p).length())
    struck.clear()
    for a in g.athletes:
        heads[a.key] = heads.get(a.key, [])[-2:] + [a.char.sweet.getPos(g.render)]
    for a, dive, p in contacts:
        paths.setdefault("dive" if dive else a.key, []).append(to_path(p, heads[a.key]))
    contacts.clear()
    if g.state == "end":
        break
print("SIM OK score", g.match.score, "games", g.match.games)
if rallies:
    print("rallies %d  mean %.1f  longest %d" % (len(rallies), st.mean(rallies), g.longest))
for k, v in gaps.items():
    print("%s  hits %d  racket-shuttle gap median %.2f m  p90 %.2f m" % (k, len(v), st.median(v), sorted(v)[int(len(v) * .9)]))
for k, v in sorted(paths.items()):
    v.sort()
    print("PATH %-4s hits %3d  racket path to shuttle median %.2f  p90 %.2f  max %.2f m  over 0.45 m: %d" % (
        k, len(v), st.median(v), v[int(len(v) * .9)], v[-1], sum(d > 0.45 for d in v)))
print("longest frozen swing %.2f s   key press ->" % hold["longest"], dict(latency))
if late:
    late.sort()
    print("clip vs shuttle at contact: median %+.3f s  p10 %+.3f  p90 %+.3f" % tuple(late[int(len(late) * q)] for q in (.5, .1, .9)))
print("points", {"%s %s" % k: n for k, n in sorted(reasons.items())})
for k, n in sorted(played.items()):
    print("  ", *k, n)
