"""Diving save (鱼跃救球): lunge, slide, scoop the shuttle back, get up."""
import random

from panda3d.core import Vec3

from .. import config as C
from ..sim import physics as PH


class Diving:
    def __init__(self, game):
        self.g = game

    def _direction(self, a):
        """Best horizontal direction to dive toward the incoming shuttle (keys win for the player)."""
        g = self.g
        sh = g.shuttle
        aim = None
        if sh.state == "flight" and sh.last != a.team:
            for (t, p, v) in g.predict_path:
                if t < g.sim_time:
                    continue
                if t - g.sim_time > 0.65:
                    break
                if p.y * a.side > 0.04 and p.z <= 1.25:
                    aim = p
                    if p.z <= 0.65:
                        break
            if aim is None and g.predicted_land is not None and g.predicted_land.y * a.side > 0.04:
                aim = g.predicted_land
        to_sh = Vec3(aim.x - a.pos.x, aim.y - a.pos.y, 0) if aim is not None else Vec3(0, 0, 0)
        has_sh = to_sh.lengthSquared() > 0.01
        if has_sh:
            to_sh.normalize()
        if a is g.player:
            key = g.movement.key_dir()
            if key.lengthSquared() > 0:
                key.normalize()
                if has_sh and key.dot(to_sh) > 0.65:
                    v = key * 0.55 + to_sh * 0.45
                    v.normalize()
                    return v
                return key
        return to_sh if has_sh else Vec3(0, -a.side, 0)

    @staticmethod
    def _slide(t):
        """How far the body has come t seconds into a dive at full power."""
        t1 = min(t, 0.28)
        s = t1 - 0.36 * t1 * t1 / 0.56
        if t > 0.28:
            s += 0.64 * 0.24 / 2.5 * (1.0 - max(0.0, 1.0 - (t - 0.28) / 0.24) ** 2.5)
        return C.DIVE_BURST * s

    def _power(self, a, d, clip):
        """Strength of the push-off, so that the outstretched racket and not the body arrives at the shuttle."""
        g = self.g
        if not g.hitting.incoming(a):
            return 1.0
        best, least = 1.0, 2.5
        for (t, p, v) in g.predict_path:
            dt = t - g.sim_time
            if dt < C.DIVE_MIN:
                continue
            if dt > C.DIVE_ACTIVE:
                break
            if p.y * a.side > 0.05 and 0.05 <= p.z <= 1.30:
                rel = p - g.hitting.contact_point(a, clip)
                s = self._slide(dt)
                f = max(C.DIVE_SOFT, min(1.0, rel.dot(d) / s))
                m = (rel - d * (f * s)).length() + 0.4 * dt
                if m < least:
                    best, least = f, m
        return best

    def start(self, a, direction=None):
        g = self.g
        if a.dive is not None or a.dive_cd > 0 or a.jump is not None:
            return
        if a.stamina < C.COST["dive"]:
            if a is g.player:
                g.ui.flash_stamina("耐力不足，无法鱼跃")
                g.sfx("error", 0.7)
            return
        if direction is None or direction.lengthSquared() < 1e-4:
            d = self._direction(a)
        else:
            d = Vec3(direction.x, direction.y, 0)
            d.normalize()
        ld = a.local(d)
        if abs(ld.x) < 0.36 and ld.y > 0.42:
            clip = "dive_f"
        else:
            clip = "dive_r" if ld.x >= 0 else "dive_l"
        g.hitting.cancel(a)
        a.stamina = max(0.0, a.stamina - C.COST["dive"])
        a.stats["dives"] += 1
        a.char.play(clip)
        a.dive = dict(dir=d, t=0.0, clip=clip, saved=False, slid=False, meet=None, due=False,
                      aim=g.controls.initial_aim() if a is g.player else [0, 0])
        a.dive["push"] = self._power(a, d, clip) * C.DIVE_BURST
        a.vel = d * a.dive["push"]
        g.fx.floor_ring(a.pos, (0.35, 0.92, 0.85, 0.65), 1.1, 0.45)
        g.sfx("squeak", 0.35)

    def step(self, a, dt):
        g = self.g
        d = a.dive
        d["t"] += dt
        t = d["t"]
        # explosive airborne lunge -> sliding brake -> push-up recovery
        if t < 0.28:
            a.vel = d["dir"] * (d["push"] * (1.0 - 0.36 * t / 0.28))
        elif t < 0.52:
            if not d["slid"]:
                d["slid"] = True
                g.sfx("slide", 0.5)
                g.fx.floor_ring(a.pos, (0.85, 0.90, 0.95, 0.45), 0.95, 0.45)
            a.vel = d["dir"] * (d["push"] * 0.64 * max(0.0, 1.0 - (t - 0.28) / 0.24) ** 1.5)
        else:
            a.vel *= max(0.0, 1.0 - dt * 14.0)
        a.pos += a.vel * dt
        if not d["saved"] and g.hitting.incoming(a):
            self._scoop(a, d, t, dt)
        if t >= C.DIVE_DUR:
            a.dive = None
            a.dive_cd = 0.32

    def _scoop(self, a, d, t, dt):
        """Lead the racket to the shuttle; it is saved when the last frame showed the two together."""
        g = self.g
        hit = g.hitting
        if d["due"]:
            d["due"] = False
            p = g.shuttle.pos + g.shuttle.vel * g.shuttle.acc
            if p.y * a.side > 0.02 and (p - a.char.sweet.getPos(g.render)).length() <= C.DIVE_GAP:
                self._save(a, d, p)
                return
        if d["meet"] is None or d["meet"] - g.sim_time > C.WHIP_TIME:
            d["meet"] = self._meeting(a, d["clip"], max(0.0, C.DIVE_MIN - t), C.DIVE_ACTIVE - t)
        if d["meet"] is None:
            return
        eta = d["meet"] - g.sim_time
        if eta < 0.5 * dt:
            d["due"], d["meet"], eta = True, None, 0.0      # the next frame looks for another moment if this one fails
        q = hit.shuttle_at(g.sim_time + eta)
        a.char.reach_for(q - hit.contact_point(a, d["clip"], eta), eta)

    def _meeting(self, a, clip, t0, t1):
        """Time at which the diving racket best meets the shuttle, None = not within reach."""
        g = self.g
        best, least = None, C.DIVE_REACH
        for (t, p, v) in g.predict_path:
            dt = t - g.sim_time
            if dt < t0 - 1e-6:
                continue
            if dt > t1:
                break
            if p.y * a.side > 0.05 and 0.05 <= p.z <= 1.30:
                m = (p - g.hitting.contact_point(a, clip, dt)).length()
                if m < least:
                    best, least = t, m
        return best

    def _save(self, a, d, p):
        g = self.g
        sh = g.shuttle
        human = a is g.player
        in_shot, in_speed = g.last_shot, sh.vel.length()
        p.z = max(0.14, p.z)
        if p.y * a.side <= 0.05:
            p.y = a.side * 0.06
        shot = "dive_lift"
        net_err = False
        if human:
            aim = d["aim"]
            tx = aim[0] * 1.9 + random.gauss(0, 0.32)
            ty = max(3.6, min(6.35, 5.45 + aim[1] * 0.45 + random.gauss(0, 0.35)))
            if abs(p.y) < 1.9 and aim[1] < 0:
                shot = "block"
                ty = random.uniform(1.1, 1.7)
            g.fx.set_aim(Vec3(tx, ty, 0), C.SHOT_COLORS["dive_lift"], hold=0.6)
        else:
            tx, ty = g.ctl_of(a).choose_target("lift", p, g)
            ty = abs(ty)
            if in_shot in C.SMASHES:
                ty = random.uniform(2.8, 4.6)
                tx = max(-2.1, min(2.1, tx + random.gauss(0, 0.35)))
                net_err = random.random() < (0.22 if in_shot == "jump_smash" or in_speed >= 15.0 else 0.12)
        v = PH.solve_shot(shot, (p.x, p.y, p.z), (tx, -a.side * ty))
        if net_err:
            v = g.hitting.into_net(p, v)
        d["saved"] = True
        a.stats["dive_saves"] += 1
        g.flight.launch(a, shot, p, v)
        g.trail.color, g.trail.width = (0.35, 0.98, 0.88, 0.8), 0.065
        g.fx.burst(p, C.SHOT_COLORS["dive_lift"], 1.35, 0.36)
        g.fx.burst(p, (1, 1, 1, 0.9), 0.75, 0.22, ring=False)
        g.shake = 0.22 if human else 0.12
        g.excite = max(g.excite, 0.65)
        g.sfx("hit", 0.60, 1.03)
        g.sfx("ooh", 0.5)
        g.tag(a, {"P": "鱼跃救球！", "T": "队友鱼跃救球！"}.get(a.key, "电脑鱼跃救球！"),
              C.SHOT_COLORS["dive_lift"] if a.team == "P" else (0.48, 0.82, 1.0, 1), heavy=True, duration=1.0)
