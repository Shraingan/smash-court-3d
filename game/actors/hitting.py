"""Strokes: starting a swing, charging, timing the racket to the shuttle, contact, serving.

A swing is a dict on athlete.pending:
    kind      shot key (clear / drive / drop / smash), see sim/shots.py
    clip      animation being played
    timer     how long the swing may still wait for a shuttle
    held      how long it has been waiting loaded
    charge    0..1 smash charge, charging = key still held, t_charge = time spent charging
    aim       [left/right, short/deep] tapped by the player
    eta       seconds until the shuttle is closest to the racket (None = not coming)
"""
import math
import random

from panda3d.core import KeyboardButton as K
from panda3d.core import Vec3

from .. import config as C
from ..anim.character import measure_contact_offsets
from ..anim.clips import CLIPS
from ..sim import physics as PH
from ..sim import shots

EMOTES = ("cheer", "sad")
LOW_CLIPS = ("lift", "net", "bh_lift", "drive", "bh_drive")


class Hitting:
    def __init__(self, game):
        self.g = game
        self.contact_off = measure_contact_offsets()
        self.pending_serve = None
        self.queued = None           # (shot key, seconds left): pressed during the previous follow-through

    # ------------------------------------------------------------------ geometry
    def contact_point(self, a, clip, ahead=0.0):
        """Where the racket meets the shuttle for this clip, `ahead` seconds from now."""
        off = self.contact_off.get(clip)
        x, y, z = a.pos.x + a.vel.x * ahead, a.pos.y + a.vel.y * ahead, a.z
        if a.jump == "air" and ahead > 0.0:
            z = max(0.0, a.z + a.vz * ahead - 0.5 * C.JUMP_G * ahead * ahead)
        if off is None:
            return Vec3(x, y, 1.5 + z)
        s = 1 if a.side < 0 else -1
        return Vec3(x + off.x * s, y + off.y * s, off.z + z)

    def clip_for(self, a, kind, p):
        return shots.clip_for(kind, p.z, a.local_x(p), a.airborne)

    def clip_time(self, kind, z, airborne=False):
        return CLIPS[shots.clip_for(kind, z, 0.3, airborne)].contact

    def incoming(self, a):
        sh = self.g.shuttle
        if sh.state != "flight" or sh.last == a.team:
            return False
        return not (self.g.doubles and self.g.serve_flag and a is not self.g.receiver)

    def predict_contact(self, a):
        """First point on the predicted path within generous reach of the athlete."""
        g = self.g
        for (t, p, v) in g.predict_path:
            if t < g.sim_time:
                continue
            if t - g.sim_time > C.SWING_LOOKAHEAD:
                break
            if p.y * a.side > 0.05 and 0.1 < p.z < 3.5 and math.hypot(p.x - a.pos.x, p.y - a.pos.y) < C.REACH + 1.0:
                return p
        return None

    def reach(self, a, clip):
        r = C.REACH + (0.3 if clip in LOW_CLIPS else 0.0) + (0.1 if a.sprinting else 0.0)
        if a is self.g.player:
            r += C.ASSIST[self.g.view_name]["reach"]
        return r

    def in_reach(self, a, clip, p):
        """Near the clip's real contact point, or inside a generous zone around the body."""
        if p.y * a.side <= 0.03:
            return False
        if (p - self.contact_point(a, clip)).length() <= C.CONTACT_R:
            return True
        z = a.z
        return (math.hypot(p.x - a.pos.x, p.y - a.pos.y) <= self.reach(a, clip) and 0.06 <= p.z <= 3.12 + z)

    # ------------------------------------------------------------------ swings
    def press(self, kind):
        """The human pressed a shot key.  If the last stroke is still finishing, remember it briefly."""
        a = self.g.player
        self.queued = None
        if not self.swing(a, kind, charge=kind == "smash") and a.pending is None and a.dive is None \
                and (kind != "smash" or a.stamina >= C.COST["smash"]):
            self.queued = [kind, C.INPUT_BUFFER]

    def step_queue(self, dt):
        if self.queued is None:
            return
        self.queued[1] -= dt
        a = self.g.player
        if self.queued[1] <= 0.0 or a.pending is not None or a.dive is not None or self.g.state != "rally":
            self.queued = None
        elif self.swing(a, self.queued[0], charge=self.queued[0] == "smash"):
            self.queued = None

    def swing(self, a, kind, charge=False):
        """Start stroke `kind` for athlete a, on the ground or in the air."""
        g = self.g
        c = a.char
        if a.pending is not None or a.dive is not None:
            return False
        if c.clip is not None and c.clip.name not in EMOTES and c.clip_t < c.clip.contact + 0.12:
            return False
        if kind == "smash" and a.stamina < C.COST["smash"]:
            if a is g.player:
                g.ui.flash_stamina()
                g.sfx("error", 0.7)
                return False
            kind = "clear"
        p = self.predict_contact(a) or g.shuttle.pos
        if a.jump is not None and kind != "smash" and p.z < 1.6:
            p = Vec3(p.x, p.y, 2.2)            # jumping: every key means its overhead version
        clip = shots.clip_for(kind, p.z, a.local_x(p), a.jump is not None)
        c.play(clip, hold=True)
        a.pending = dict(kind=kind, clip=clip, timer=C.SWING_WAIT, held=0.0, charging=charge, charge=0.0,
                         t_charge=0.0, grace=None, late=False, eta=None, aim=[0, 0], total=0.0)
        if a is g.player:
            a.pending["aim"] = g.controls.initial_aim()
        elif kind == "smash":
            a.pending["charge"] = min(random.uniform(0.1, 0.35 + g.ctl_of(a).p["smash_p"]),
                                      max(0.0, (a.stamina - C.COST["smash"]) / C.CHARGE_EXTRA))
        return True

    def to_air(self, a):
        """The athlete jumps with a swing already loaded: keep it, as its airborne version."""
        pend = a.pending
        if pend["clip"] in LOW_CLIPS or pend["grace"] is not None:
            return False
        clip = shots.clip_for(pend["kind"], 2.6, 0.2, True)
        if clip != pend["clip"]:
            pend["clip"] = clip
            a.char.play(clip, hold=True)
            a.char.clip_t = CLIPS[clip].hold_at * 0.6
        return True

    def release_charge(self):
        pend = self.g.player.pending
        if pend and pend["charging"]:
            pend["charging"] = False

    def _charge(self, a, pend, rdt):
        g = self.g
        if pend["charging"]:
            maxc = max(0.0, min(1.0, (a.stamina - C.COST["smash"]) / C.CHARGE_EXTRA))
            if not g.controls.down(K.asciiKey("k")) or pend["t_charge"] > 2.2:
                pend["charging"] = False
            else:
                pend["t_charge"] += rdt
                before = pend["charge"]
                full = C.AIR_CHARGE_TIME if a.airborne else C.CHARGE_TIME
                pend["charge"] = min(maxc, before + rdt / full)
                if before < 1.0 <= pend["charge"]:
                    g.tag(a, "满蓄力！", (1.0, 0.55, 0.2, 1), duration=0.55)
        if a is g.player:
            g.fx.set_charge(a.key, pend["charge"] if pend["kind"] == "smash" else None,
                            a.char.sweet.getPos(g.render), a.pos)

    def _approach(self, a, clip):
        """(seconds until the shuttle is closest to the racket, distance then, shuttle point)."""
        g = self.g
        best = (None, 9.0, None)
        for (t, p, v) in g.predict_path:
            dt = t - g.sim_time
            if dt < 0.0:
                continue
            if dt > C.SWING_LOOKAHEAD:
                break
            if p.y * a.side <= 0.03:
                continue
            cp = self.contact_point(a, clip, min(dt, 0.35))
            d = (p - cp).length()
            if d < best[1]:
                best = (dt, d, p)
        return best

    def step(self, a, dt, rdt):
        """Advance the pending swing of one athlete; plays the shuttle when it meets the racket."""
        pend = a.pending
        if not pend:
            return
        g = self.g
        c = a.char
        sh = g.shuttle
        self._charge(a, pend, rdt)
        pend["total"] += dt
        eta, dist = None, 9.0
        if self.incoming(a):
            eta, dist, q = self._approach(a, pend["clip"])
        pend["eta"] = eta
        coming = eta is not None and dist < self.reach(a, pend["clip"]) + 1.1
        # the racket head goes to meet the shuttle, and the whip starts just in time for it
        if coming and c.clip is not None:
            cp = self.contact_point(a, pend["clip"], min(eta, 0.35))
            gap = q - cp
            c.reach_for(gap)
            if eta < 0.40 and a.jump is None:
                # last adjusting step / lunge so that racket and shuttle really meet
                gap.z = 0.0
                m = gap.length()
                if m > 0.06:
                    lim = C.ASSIST[g.view_name]["lunge"] if a is g.player else C.AI_LUNGE
                    a.pos += gap * (min(lim, m / max(0.05, eta)) * dt / m)
            if c.holding and not pend["charging"] and eta <= c.clip.contact - c.clip_t + 0.5 * dt:
                c.release()
            elif c.holding and eta <= c.clip.contact - c.clip.hold_at + 0.5 * dt:
                pend["charging"] = False
                c.release()
            if not c.holding and c.clip_t < c.clip.contact:
                # stay in step with the shuttle: a late swing whips faster, an early one eases in
                c.clip_speed = max(0.75, min(3.2, (c.clip.contact - c.clip_t) / max(0.008, eta)))
        if c.clip and c.clip_t >= c.clip.hold_at - 0.01:
            pend["held"] += dt
        if not pend["charging"] and pend["grace"] is None and not coming:
            pend["timer"] -= dt
        if self.incoming(a) and self.in_reach(a, pend["clip"], sh.pos):
            d0 = (sh.pos - self.contact_point(a, pend["clip"])).length()
            nxt = sh.pos + sh.vel * dt
            d1 = (nxt - self.contact_point(a, pend["clip"], dt)).length()
            if d1 >= d0 - 0.002 or d0 < 0.16 or nxt.z < 0.16 or nxt.y * a.side <= 0.05:
                self._strike(a)
                return
        if pend["grace"] is not None:
            pend["grace"] -= dt
            if pend["grace"] <= 0:
                self.cancel(a)
        elif pend["timer"] <= 0 or pend["total"] > 2.6:
            # nothing came: the swing goes through, with a short late-contact window
            pend["grace"] = 0.16
            pend["late"] = True
            c.release()
            g.sfx("hover", 0.3)

    def cancel(self, a):
        a.pending = None
        self.g.fx.set_charge(a.key, None)

    # ------------------------------------------------------------------ contact
    def preview(self, a):
        """Shot the pending swing will most likely produce (aim reticle)."""
        p = self.predict_contact(a) or self.g.shuttle.pos
        z = max(p.z, 2.4) if a.jump is not None else p.z
        return shots.resolve(a.pending["kind"], z, p.y, a.stamina, a.airborne)

    def _player_target(self, a, shot, quality, aim):
        tx, depth = shots.aim_point(shot, aim)
        sig = 0.15 * (1.0 + (1.0 - quality) * 1.4) * (1.6 if a.stamina < 15 else 1.0)
        return tx + random.gauss(0, sig), depth + random.gauss(0, sig * (0.5 if shot in ("net", "drop") else 1.0))

    def _strike(self, a):
        g = self.g
        sh = g.shuttle
        pend = a.pending
        human = a is g.player
        p = Vec3(sh.pos)
        air = a.airborne and a.z > 0.08
        shot = shots.resolve(pend["kind"], p.z, p.y, a.stamina, air)
        quality = 1.0
        if human:
            # waiting a long time in the loaded position costs a little precision
            quality = max(0.35, 1.0 - 0.5 * max(0.0, pend["held"] - pend["t_charge"] - 0.7))
            if pend["late"]:
                quality = min(quality, 0.6)
            tx, ty = self._player_target(a, shot, quality, pend["aim"])
            g.fx.set_aim(Vec3(*shots.aim_point(shot, pend["aim"]), 0), C.SHOT_COLORS.get(shot, (0.4, 0.9, 1.0, 1)),
                         hold=0.6)
        else:
            tx, ty = g.ctl_of(a).choose_target(shot, p, g)
        charge = pend["charge"] if shot in C.SMASHES else 0.0
        speed = None
        if shot in C.SMASHES:
            base, extra = C.JUMP_SPEED if shot == "jump_smash" else C.SMASH_SPEED
            speed = base + extra * charge
        # launch from where the racket actually meets the shuttle
        cp = self.contact_point(a, pend["clip"])
        if (cp - p).length() < 1.1:
            p += (cp - p) * 0.5
            p.z = max(0.15, p.z)
            if p.y * a.side <= 0.05:
                p.y = a.side * 0.06
        v = PH.solve_shot(shot, (p.x, p.y, p.z), (tx, ty), speed)
        if (not human and g.ctl_of(a).fault == "net") or (human and pend["late"] and random.random() < 0.10):
            v = self.into_net(p, v)
        a.stamina = max(0.0, a.stamina - C.COST[shot] - C.CHARGE_EXTRA * charge)
        a.pending = None
        a.char.release()
        if a.char.clip is not None:
            a.char.clip_speed = 1.0
            a.char.skip_to(a.char.clip.contact - 0.012)
        g.fx.set_charge(a.key, None)
        g.flight.launch(a, shot, p, v)
        self._feedback(a, shot, p, Vec3(*v).length(), charge, air)

    def _feedback(self, a, shot, p, speed, charge, air):
        g = self.g
        human = a is g.player
        big = shot in C.SMASHES
        heavy = big and (charge >= 0.65 or speed >= 92.0)
        g.last_charge = charge
        if big:
            a.stats["smash"] += 1
            g.shake = (0.65 if heavy else 0.35) if human else (0.38 if heavy else 0.2)
        for b in g.athletes:
            if b.team != a.team and b.dive is None and b.pending is None:
                b.char.split_step()
        if heavy:
            g.hitstop = 0.085
            g.fov_kick = 1.0
            g.excite = 0.75
            g.trail.color, g.trail.width = (1.0, 0.35, 0.15, 0.95), 0.095
        elif big:
            g.trail.color, g.trail.width = (1.0, 0.8, 0.5, 0.72), 0.062
        else:
            g.trail.color, g.trail.width = (1, 1, 1, 0.55), 0.045
        col = C.SHOT_COLORS.get(shot, (1, 1, 1, 1))
        g.fx.burst(p, col, 1.15 if big else 0.6)
        if big:
            g.fx.burst(p, (1, 0.9, 0.6, 1), 0.5 + charge * 0.65, 0.18, ring=False)
        if heavy:
            g.fx.burst(p, (1.0, 0.35, 0.15, 1), 2.1, 0.4)
            g.fx.burst(p, (1.0, 0.8, 0.4, 1), 1.35, 0.3, ring=False)
        if big:
            g.sfx("smash", 1.0, 0.82 if heavy else 1.0)
            if heavy:
                g.sfx("cheer", 0.40)
        elif shot in ("drop", "net", "block"):
            g.sfx("hit_light", 0.8)
        else:
            g.sfx("hit", 0.9, random.uniform(0.95, 1.05))
        kmh = int(speed * 3.6)
        if human:
            if heavy:
                g.tag(a, ("重跳杀！ %d km/h" if shot == "jump_smash" else "重杀！ %d km/h") % kmh, (1.0, 0.42, 0.18, 1),
                      heavy=True, duration=1.05)
            elif big:
                g.tag(a, C.SHOT_NAMES[shot] + " %d km/h" % kmh, col, duration=0.85)
            else:
                name = C.AIR_NAMES.get(shot) if air else None
                hand = "反手" if a.local_x(p) < -0.1 else "正手"
                g.tag(a, name or hand + " · " + C.SHOT_NAMES[shot], col, duration=0.75)
        elif big:
            g.tag(a, ("重杀！ " if heavy else ("跳杀 " if shot == "jump_smash" else "杀球 ")) + "%d km/h" % kmh,
                  (1.0, 0.6, 0.5, 1) if a.team == "P" else (0.48, 0.78, 1, 1), heavy=heavy, duration=0.85)

    @staticmethod
    def into_net(p, v):
        s = 1.0
        vv = v
        for _ in range(14):
            s -= 0.05
            vv = (v[0] * s, v[1] * s, v[2] * s)
            _, nz = PH.simulate((p.x, p.y, p.z), vv, C.PHYS_DT, 4.0)
            if nz is None or nz < PH.NET_H - 0.15:
                break
        return vv

    # ------------------------------------------------------------------ serve
    def hold_serve(self, a):
        self.pending_serve = None
        self.queued = None
        a.char.play("serve_high", hold=True)

    def serve(self, a, kind):
        """kind: 'high' or 'short'."""
        g = self.g
        if self.pending_serve or g.shuttle.state != "held" or a is not g.server_ath:
            return
        clip = "serve_high" if kind == "high" else "serve_short"
        a.char.play(clip)
        a.char.clip_t = 0.12
        self.pending_serve = dict(kind=kind, clip=clip)
        g.ui.set_prompt(None)

    def step_serve(self):
        g = self.g
        a = g.server_ath
        sh = g.shuttle
        if sh.state == "held":
            sh.pos = a.char.held.getPos(g.render)
            sh.vel = Vec3(0, 0, 0)
        if self.pending_serve:
            if a.char.clip is None or a.char.clip_t >= CLIPS[self.pending_serve["clip"]].contact:
                self._launch_serve(a)
        elif a.char.clip is None or a.char.clip.name != "serve_high":
            a.char.play("serve_high", hold=True)

    def _launch_serve(self, a):
        g = self.g
        kind = self.pending_serve["kind"]
        self.pending_serve = None
        p = a.char.sweet.getPos(g.render)
        p.z = max(0.7, min(1.15, p.z))
        rs = -a.side
        want = g.match.court_x_sign(rs, "R" if g.match.serve_right else "L")
        if kind == "high":
            shot = "serve_high"
            if g.doubles:            # the doubles long service line is 0.76 m inside the baseline
                tx, ty = want * random.uniform(0.6, 2.4), rs * random.uniform(5.35, 5.8)
            else:
                tx, ty = want * random.uniform(0.6, 1.9), rs * random.uniform(6.0, 6.5)
        else:
            shot = "serve_short"
            tx, ty = want * random.uniform(0.15, 0.9 if g.doubles else 1.2), rs * random.uniform(2.1, 2.4)
        ctl = g.ctl_of(a)
        if ctl is not None and random.random() < ctl.p["mistake"] * 0.5:
            ty += rs * random.choice([-0.45, 0.5])
        a.stamina = max(0.0, a.stamina - C.COST[shot])
        g.state = "rally"
        g.flight.launch(a, shot, p, PH.solve_shot(shot, (p.x, p.y, p.z), (tx, ty)), serve=True)
        g.sfx("serve", 0.8)
        if a.team == "P":
            g.tag(a, C.SHOT_NAMES[shot], (0.9, 0.96, 1, 1), duration=0.72)
