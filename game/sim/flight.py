"""The shuttle in play: launching, stepping with net collisions, prediction, landing."""
import random

from panda3d.core import Vec3

from ..config import PHYS_DT
from . import physics as PH


class Flight:
    def __init__(self, game):
        self.g = game
        self.fresh = False           # launched in this frame, not moved yet

    def launch(self, a, shot, p, v, serve=False):
        """Athlete a has just played `shot`: everything that changes when the shuttle turns round."""
        g = self.g
        sh = g.shuttle
        sh.set(p, Vec3(*v))
        sh.state = "flight"
        sh.acc = 0.0
        sh.last = a.team
        sh.net_touch = False
        g.last_hitter = a
        g.last_shot = shot
        g.serve_flag = serve
        g.rally += 1
        g.longest = max(g.longest, g.rally)
        g.ui.set_rally(g.rally)
        self.predict()
        self.fresh = True

    def predict(self):
        """Path of the shuttle from here on, on the clock of g.sim_time."""
        g = self.g
        sh = g.shuttle
        g.shot_id += 1
        path, _ = PH.simulate(tuple(sh.pos), tuple(sh.vel), PHYS_DT, 6.0)
        now = g.sim_time - sh.acc            # the shuttle moves in fixed steps and may lag behind the frame a little
        g.predict_path = [(now + t, Vec3(*p), Vec3(*v)) for (t, p, v) in path]
        g.predicted_land = land = Vec3(*path[-1][1])
        if g.serve_flag:
            g.serve_in_box_pred = g.match.serve_in(land.x, land.y, -1 if sh.last == "A" else 1)
        g.trail.clear()

    def step(self, dt):
        g = self.g
        sh = g.shuttle
        if sh.state != "flight":
            return
        if self.fresh:                       # it left at the beginning of this frame: set the clock of the prediction
            self.fresh = False
            late = g.predict_path[0][0] - (g.sim_time - dt)
            if abs(late) > 1e-9:
                g.predict_path = [(t - late, p, v) for t, p, v in g.predict_path]
        sh.acc += dt
        while sh.acc >= PHYS_DT and sh.state == "flight":
            sh.acc -= PHYS_DT
            p0 = sh.pos
            (x, y, z), v = PH.step(tuple(sh.pos), tuple(sh.vel), PHYS_DT)
            p1 = Vec3(x, y, z)
            crossing = (p0.y < 0) != (p1.y < 0) and not sh.net_touch
            if crossing and abs(p1.x) <= PH.HALF_W_D and self._net(p0, p1, v):
                continue
            if crossing:
                g.arena.net_flash(p1.x, (0.55, 1.0, 0.6, 1))        # cleared the net
            sh.pos, sh.vel = p1, Vec3(*v)
            if p1.z <= 0.0:
                sh.pos = Vec3(p1.x, p1.y, 0.0)
                sh.state = "dead"
                g.on_landed()
                break

    def _net(self, p0, p1, v):
        """Tape clip or net hit; returns True when the shuttle was deflected."""
        g = self.g
        sh = g.shuttle
        f = abs(p0.y) / max(1e-9, abs(p1.y - p0.y))
        zc = p0.z + (p1.z - p0.z) * f
        top = PH.NET_H + (PH.NET_POST_H - PH.NET_H) * (p1.x / PH.HALF_W_D) ** 2
        if zc >= top + 0.015:
            return False
        if zc > top - 0.05 and random.random() < 0.45:
            # clipped the tape but trickles over
            g.arena.net_hit(p1.x, 0.6)
            g.arena.net_flash(p1.x, (1.0, 0.85, 0.2, 1))
            g.world_tag("擦网过网！", Vec3(p1.x, 0, top + 0.35), (1.0, 0.85, 0.3, 1), 0.85)
            g.sfx("net", 0.5, 1.2)
            sh.pos = Vec3(p1.x, p1.y, max(p1.z, top + 0.03))
            sh.vel = Vec3(v[0] * 0.3, v[1] * 0.22, max(v[2] * 0.2, 0.6))
        else:
            g.arena.net_hit(p1.x, 1.0)
            g.arena.net_flash(p1.x, (1.0, 0.25, 0.2, 1))
            g.world_tag("下网", Vec3(p1.x, 0, top + 0.30), (1.0, 0.4, 0.35, 1), 0.75)
            g.sfx("net", 0.6)
            sh.net_touch = True
            sh.pos = Vec3(p1.x, (1 if p0.y > 0 else -1) * 0.05, min(zc, top - 0.02))
            sh.vel = Vec3(v[0] * 0.15, -v[1] * 0.06, min(v[2], 0.0) * 0.2 - 0.3)
            g.fx.burst(sh.pos, (1, 1, 1, 0.6), 0.5, 0.3)
        self.predict()
        return True
