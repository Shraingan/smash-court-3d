"""Headless match with a scripted human (8-direction keys + shot keys, like a real player).

    python tools/simulate.py [--mode 双打] [--diff 普通] [--view 第一人称] [--seed 1] [--frames 20000]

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

ap = argparse.ArgumentParser()
ap.add_argument("--mode", default="单打")
ap.add_argument("--diff", default="自适应")
ap.add_argument("--view", default="第三人称")
ap.add_argument("--format", default="21分 · 一局")
ap.add_argument("--seed", type=int, default=1)
ap.add_argument("--frames", type=int, default=20000)
ap.add_argument("--react", type=float, default=0.25, help="reaction time of the scripted human")
ap.add_argument("--jump", type=float, default=0.3, help="share of overheads played in the air")
args = ap.parse_args()
random.seed(args.seed)


class Script:
    shot, wait, jump = -1, 0.0, False


def key_dir(self):
    g, a, sp = self.g, self.g.player, self.spot
    if g.shot_id != Script.shot:
        Script.shot, Script.wait = g.shot_id, args.react * random.uniform(0.8, 1.3)
        Script.jump = random.random() < args.jump
    Script.wait -= 1 / 60.0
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
            if a.pending is None and t < 0.35:
                g.on_shot(random.choice(["clear", "smash", "drop", "drive"] if sp["overhead"] else ["clear", "drop", "drive"]))
                if a.pending:
                    a.pending["aim"] = [random.choice([-1, 0, 1]), random.choice([-1, 0, 1])]
    d = tgt - a.pos
    return Vec3((d.x > .18) - (d.x < -.18), (d.y > .18) - (d.y < -.18), 0)


Movement.key_dir = key_dir
struck, gaps, played, rallies = [], {}, Counter(), []
strike, point = Hitting._strike, Game._point


def on_strike(self, a):
    strike(self, a)
    struck.append((a, Vec3(self.g.shuttle.pos)))
    played[(a.key, self.g.last_shot + (" (空中)" if a.airborne else ""))] += 1


def on_point(self, winner, reason):
    rallies.append(self.rally)
    point(self, winner, reason)


Hitting._strike, Game._point = on_strike, on_point
g = Game()
clock = ClockObject.getGlobalClock()
clock.setMode(ClockObject.MNonRealTime)
clock.setFrameRate(60)
g.settings.update(mode=args.mode, difficulty=args.diff, view=args.view, format=args.format)
g.start_match()
for w in g.graphicsEngine.getWindows():
    w.setActive(False)
for _ in range(args.frames):
    g.taskMgr.step()
    for a, p in struck:
        gaps.setdefault(a.key, []).append((a.char.sweet.getPos(g.render) - p).length())
    struck.clear()
    if g.state == "end":
        break
print("SIM OK score", g.match.score, "games", g.match.games)
if rallies:
    print("rallies %d  mean %.1f  longest %d" % (len(rallies), st.mean(rallies), g.longest))
for k, v in gaps.items():
    print("%s  hits %d  racket-shuttle gap median %.2f m  p90 %.2f m" % (k, len(v), st.median(v), sorted(v)[int(len(v) * .9)]))
for k, n in sorted(played.items()):
    print("  ", *k, n)
