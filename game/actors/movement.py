"""Running, sprinting, the independent jump, position assist, court limits and stamina regeneration."""
import math
import random

from panda3d.core import KeyboardButton as K
from panda3d.core import Vec3

from .. import config as C
from ..sim.intercept import best_contact

EMOTES = ("cheer", "sad")


class Movement:
    def __init__(self, game):
        self.g = game
        self.squeak_at = 0.0         # no shoe squeaks before this time
        self.spot = None             # best contact for the human right now (see best_contact)

    # ------------------------------------------------------------------ input
    def key_dir(self):
        key = self.g.controls.down
        ix = (1 if key(K.asciiKey("d"), K.right()) else 0) - (1 if key(K.asciiKey("a"), K.left()) else 0)
        iy = (1 if key(K.asciiKey("w"), K.up()) else 0) - (1 if key(K.asciiKey("s"), K.down()) else 0)
        return Vec3(ix, iy, 0)

    def move_player(self, dt):
        g = self.g
        a = g.player
        want = self.key_dir()
        if want.lengthSquared() > 0:
            want.normalize()
        sprint = (g.controls.down(K.shift(), K.lshift(), K.rshift()) and a.stamina > 3
                  and want.lengthSquared() > 0 and a.jump is None)
        vmax = C.RUN_SPEED * (C.SPRINT if sprint else 1.0) * self.speed_factor(a)
        if g.state == "serve" and g.match.server == "P":
            vmax *= 0.5
        a.sprinting = sprint
        if want.lengthSquared() > 0:
            g.hitting.run_off(a)
        v = self._assist(a, want, vmax)
        self.accel(a, v, dt, C.HUMAN_BRAKE if (v - a.vel).dot(a.vel) < 0.0 else C.HUMAN_ACCEL)
        if sprint:
            a.stamina = max(0.0, a.stamina - C.SPRINT_DRAIN * dt)

    def speed_factor(self, a):
        f = 1.0
        if a.stamina < 20:
            f *= 0.84
        clip = a.char.clip
        if a is self.g.player:
            f *= self.g.hitting.run_factor(a)
        elif clip is not None and clip.name not in EMOTES:
            f *= 0.58
        if a.land_lag > 0.0:
            f *= 0.45
        return f

    # ------------------------------------------------------------------ position assist
    def update_spot(self):
        """Find where the human should stand to play the incoming shuttle (None if nothing to play)."""
        g = self.g
        sh = g.shuttle
        self.spot = None
        if g.state != "rally" or sh.state != "flight" or sh.last == "P":
            return
        if g.doubles and g.brains["P"].assignee is not g.player:
            return
        if g.predicted_land is None or g.predicted_land.y > 0.2:
            return
        self.spot = best_contact(g.predict_path, g.sim_time, g.player.pos, g.player.side, C.RUN_SPEED,
                                 contact=g.hitting.contact_off)

    def _assist(self, a, want, vmax):
        """Blend small adjusting steps toward the hitting spot into the player's own movement."""
        v = want * vmax
        sp = self.spot
        if sp is None or a.jump is not None:
            return v
        cfg = C.ASSIST[self.g.view_name]
        d = Vec3(sp["stand"].x - a.pos.x, sp["stand"].y - a.pos.y, 0)
        dist = d.length()
        t = sp["t"] - self.g.sim_time
        if dist < 0.04 or t > 1.25:
            return v
        dn = d / dist
        near = max(0.0, 1.0 - dist / cfg["range"])
        if want.lengthSquared() < 1e-6:
            if dist < cfg["range"]:
                return dn * min(cfg["speed"], dist * 6.0)
            return v
        along = want.dot(dn)
        if along < 0.25:
            return v                                   # moving somewhere else on purpose
        # a held key always runs at full speed: braking near the spot feels like glue.  The last step is made for
        # the player when the key is let go; close to the spot the direction is left alone too, it would swerve
        w = cfg["blend"] * (0.5 + 0.5 * near) * min(1.0, dist / 0.6)
        v = (want * (1.0 - w) + dn * w)
        v.normalize()
        return v * vmax

    # ------------------------------------------------------------------ integration
    def accel(self, a, target_v, dt, acc):
        if a.jump == "air":
            acc = C.AIR_ACCEL
        dv = target_v - a.vel
        m = dv.length()
        step = acc * dt
        if m > step:
            dv *= step / m
        old = Vec3(a.vel)
        a.vel += dv
        snd = self.g.sound
        if snd and old.length() > 2.6 and target_v.dot(old) < 0.0 and self.g.real_time > self.squeak_at:
            self.squeak_at = self.g.real_time + random.uniform(0.35, 1.1)       # a hard turn: not every one squeaks
            if random.random() < 0.6:
                snd.play("squeak", random.uniform(0.10, 0.22) * (1.0 if a.side < 0 else 0.6))
        a.pos += a.vel * dt

    # ------------------------------------------------------------------ jump
    def start_jump(self, a):
        """Take off straight away.  What is played up there is decided separately (hitting.swing)."""
        if a.jump is not None or a.dive is not None or a.land_lag > 0.05:
            return False
        if a.stamina < C.JUMP_COST:
            if a is self.g.player:
                self.g.ui.flash_stamina("耐力不足，无法起跳")
                self.g.sfx("error", 0.7)
            return False
        if a.pending is not None and not self.g.hitting.to_air(a):
            return False                                # busy with a low stroke
        a.stamina -= C.JUMP_COST
        a.stats["jumps"] += 1
        a.jump = "crouch"
        a.jump_t = 0.0
        return True

    def step_jump(self, a, dt):
        a.land_lag = max(0.0, a.land_lag - dt)
        if a.jump is None:
            return
        a.jump_t += dt
        if a.jump == "crouch":
            a.char.set_crouch(1.0)
            if a.jump_t >= C.JUMP_CROUCH:
                a.jump = "air"
                a.jump_v0 = a.vz = math.sqrt(2.0 * C.JUMP_G * C.JUMP_H)
                a.z = 0.0
                a.char.set_crouch(0.0)
                self.g.fx.floor_ring(a.pos, (0.9, 0.95, 1.0, 0.45), 0.9, 0.35)
                self.g.sfx("step", 0.30, 1.1)
            return
        a.vz -= C.JUMP_G * dt
        a.z += a.vz * dt
        if a.z <= 0.0 and a.vz < 0.0:
            self.end_jump(a)
            a.land_lag = C.LAND_LAG
            self.g.fx.floor_ring(a.pos, (0.85, 0.90, 0.95, 0.35), 0.8, 0.3)
            return
        a.char.set_air(a.z, a.vz, a.jump_v0)

    @staticmethod
    def end_jump(a):
        a.jump = None
        a.z = a.vz = 0.0
        a.char.set_crouch(0.0)
        a.char.set_air(None)

    # ------------------------------------------------------------------ limits
    def clamp(self, a):
        g = self.g
        p = a.pos
        if g.state == "serve" and (a is g.server_ath or a is g.receiver):
            # server and receiver stay in their (diagonal) service courts before the serve
            sgn = (1 if a.side < 0 else -1) * (1 if g.match.serve_right else -1)
            w = 2.9 if g.doubles else 2.5
            lo, hi = (0.05, w) if sgn > 0 else (-w, -0.05)
            p.x = max(lo, min(hi, p.x))
            p.y = a.side * max(2.1, min(6.4, abs(p.y)))
        else:
            p.x = max(-3.7, min(3.7, p.x))
            p.y = a.side * max(0.35, min(7.6, a.side * p.y))

    def separate(self):
        """Doubles partners never walk through each other; the computer gives way."""
        g = self.g
        for team in ("P", "A"):
            m = g.team_of(team)
            if len(m) < 2:
                continue
            a, b = m
            d = Vec3(b.pos.x - a.pos.x, b.pos.y - a.pos.y, 0)
            dist = d.length()
            if dist < 0.75:
                if dist < 1e-3:
                    d = Vec3(1, 0, 0); dist = 1e-3
                push = d * ((0.75 - dist) / dist * 0.5)
                if a is not g.player:
                    a.pos -= push * (2.0 if b is g.player else 1.0)
                if b is not g.player:
                    b.pos += push * (2.0 if a is g.player else 1.0)

    @staticmethod
    def regen(a, dt):
        if a.sprinting or a.dive is not None or a.jump is not None:
            return
        rate = C.REGEN_MOVING if a.vel.length() > 0.6 else C.REGEN_STILL
        a.stamina = min(C.MAX_STAMINA, a.stamina + rate * dt)
