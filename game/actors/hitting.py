"""Strokes: starting a swing, charging, timing the racket to the shuttle, contact, serving.

A swing is a dict on athlete.pending:
    kind      shot key (clear / drive / drop / smash), see sim/shots.py
    clip      animation being played
    timer     how long the swing may still wait for a shuttle (computer players only)
    held      how long it has been waiting loaded (computer players only)
    charge    0..1 smash charge, charging = key still held, t_charge = time spent charging
    aim       [left/right, short/deep] tapped by the player
    eta       seconds until the shuttle is closest to the racket (None = not coming)
    air       practice swing: there was no shuttle to hit

Before that a key of the human waits as athlete.intent, see press().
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
SERVES = ("serve_high", "serve_short")
LOW_CLIPS = ("lift", "net", "bh_lift", "drive", "bh_drive")
# (contact height, side) that leads to each clip: other keys switch within the same zone
CLIP_ZONE = {"clear": (2.5, 0.3), "smash": (2.5, 0.3), "jump_smash": (2.5, 0.3), "drop": (2.5, 0.3), "bh_high": (2.5, -0.5),
             "drive": (1.3, 0.3), "bh_drive": (1.3, -0.5), "lift": (0.5, 0.3), "net": (0.5, 0.3), "bh_lift": (0.5, -0.5)}


class Hitting:
    def __init__(self, game):
        self.g = game
        self.contact_off = measure_contact_offsets()
        self.pending_serve = None
        self.last_kind = None        # key of the human's last stroke, until its follow-through is over
        self.action = None           # [jump / dive, seconds left]: pressed a little too early

    # ------------------------------------------------------------------ geometry
    def contact_point(self, a, clip, ahead=0.0):
        """Where the racket meets the shuttle for this clip, `ahead` seconds from now."""
        off = self.contact_off.get(clip)
        run = min(ahead, 0.35)
        x, y, z = a.pos.x + a.vel.x * run, a.pos.y + a.vel.y * run, a.z
        if a.jump is not None and ahead > 0.0:
            t, vz = (ahead, a.vz) if a.jump == "air" else (max(0.0, ahead - C.JUMP_CROUCH + a.jump_t),
                                                           math.sqrt(2.0 * C.JUMP_G * C.JUMP_H))
            z = max(0.0, a.z + vz * t - 0.5 * C.JUMP_G * t * t)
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

    # ------------------------------------------------------------------ the human's keys
    #
    # A shot key becomes athlete.intent.  The swing starts from it so that it flows without a pause into
    # the contact: at once if the shuttle is close, otherwise as soon as it is.  Until the racket whips
    # forward the latest key replaces the earlier one.
    def press(self, kind):
        g = self.g
        a = g.player
        pend = a.pending
        if kind == "smash" and a.stamina < C.COST["smash"]:
            self._too_tired()
            return
        if self.action is not None and self.action[0] == "dive":
            self.action = None
        if pend is not None:
            if not self.whipping(a):
                self._switch(a, kind)
                return
            if not pend["air"]:
                return                          # contact is a few hundredths away
        c = a.char
        serving = g.state == "serve" or (c.clip is not None and c.clip.name in SERVES
                                         and c.clip_t < c.clip.contact + C.FOLLOW_CANCEL)
        if kind == self.last_kind and a.dive is None and c.clip is not None and c.clip_t < c.clip.contact + C.FOLLOW_CANCEL:
            return                              # the same key again at the moment of contact: that shot is played
        old = a.intent
        a.intent = dict(kind=kind, aim=old["aim"] if old else g.controls.initial_aim(), t=0.0, held=0.0,
                        charge=old["charge"] if old and old["kind"] == kind else 0.0,
                        air=not serving, left=C.SERVE_BUFFER if serving else C.INPUT_BUFFER)
        self._try_intent(a)

    def act(self, name):
        """Jump or dive key: now, or as soon as the body is free again."""
        a = self.g.player
        self.action = None
        if self.g.state == "rally" and not self._blocked(a, name):
            self._do(a, name)
        else:
            self.action = [name, C.AIR_BUFFER if a.jump is not None else C.INPUT_BUFFER]

    def _do(self, a, name):
        if name == "jump":
            self.g.movement.start_jump(a)
        else:
            self.g.diving.start(a)

    def _blocked(self, a, name):
        if a.dive is not None or a.jump is not None:
            return True
        if a.pending is not None and not a.pending["air"] and self.whipping(a):
            return True
        if name == "dive":
            return a.dive_cd > 0.0
        return a.land_lag > 0.05 or (a.pending is not None and a.pending["clip"] in LOW_CLIPS
                                     and not a.pending["air"] and not self._high_soon(a))

    def step_input(self, dt, rdt):
        """Everything pressed earlier that is still waiting for its moment."""
        g = self.g
        a = g.player
        if g.state not in ("serve", "rally"):
            self.action = a.intent = None
            return
        if self.action is not None:
            self.action[1] -= dt
            if g.state == "rally" and not self._blocked(a, self.action[0]):
                name, self.action = self.action[0], None
                self._do(a, name)
            elif self.action[1] <= 0.0:
                self.action = None
        it = a.intent
        if it is None:
            return
        it["t"] += dt
        if it["kind"] == "smash" and g.controls.down(K.asciiKey("k")):
            it["held"] += rdt
        else:
            it["held"] = 0.0
        if self.incoming(a):
            it["air"] = False                   # meant for this shuttle: no practice swing if someone else plays it
        else:
            it["left"] -= dt
            if it["left"] <= 0.0:
                a.intent = None
                return
        self._try_intent(a)

    def _try_intent(self, a):
        """Start the waiting shot if its moment has come."""
        g = self.g
        it = a.intent
        c = a.char
        if g.state != "rally" or a.dive is not None or a.pending is not None:
            return
        if c.clip is not None and c.clip.name not in EMOTES and c.clip_t < c.clip.contact + C.FOLLOW_CANCEL:
            return
        if self.incoming(a):
            clip, eta = self._plan(a, it["kind"])
            if eta is None or eta > (C.CHARGE_WINDOW if it["held"] >= C.CHARGE_PRESS else C.SWING_WINDOW):
                return
        elif not it["air"] or self._opponent_strikes(a) < 0.8 * C.INPUT_BUFFER:
            return
        else:                                   # nothing to hit: a quick practice swing
            clip = shots.clip_for(it["kind"], 1.3 if it["kind"] == "drive" else 2.5, 0.3, a.jump is not None)
        self._begin(a, it["kind"], clip, it["aim"], it["charge"], not self.incoming(a))

    def _begin(self, a, kind, clip, aim, charge=0.0, air=False):
        if kind == "smash" and a.stamina < C.COST["smash"]:
            self._too_tired()
            kind = "clear"
            clip = "clear" if clip in ("smash", "jump_smash") else clip
        a.intent = self.last_kind = None
        a.pending = self._new_swing(kind, clip, kind == "smash" and not air, aim, air)
        a.pending["charge"] = charge if kind == "smash" else 0.0
        a.char.play(clip, C.AIR_SWING_SPEED if air else 1.0)
        if air:
            self.g.sfx("hover", 0.3)

    @staticmethod
    def _new_swing(kind, clip, charging, aim, air=False):
        return dict(kind=kind, clip=clip, timer=C.SWING_WAIT, held=0.0, charging=charging, charge=0.0,
                    t_charge=0.0, grace=None, late=False, eta=None, aim=aim, total=0.0, air=air)

    def _too_tired(self):
        self.g.ui.flash_stamina()
        self.g.sfx("error", 0.7)

    def whipping(self, a):
        """The racket is already on its way forward: the stroke can no longer be changed."""
        c = a.char
        return a.pending is not None and (c.clip is None or c.clip_t >= c.clip.contact - C.WHIP_TIME)

    def _switch(self, a, kind):
        """Another shot key during the backswing."""
        pend = a.pending
        if kind != pend["kind"]:
            pend["kind"] = kind
            pend["charge"] = pend["t_charge"] = 0.0
            self.g.fx.set_charge(a.key, None)
        pend["charging"] = kind == "smash" and not pend["air"]
        z, lx = CLIP_ZONE[pend["clip"]]
        self._retarget(a, shots.clip_for(kind, z, lx, a.jump is not None))

    def _retarget(self, a, clip):
        """Go on with another clip from the same phase of the backswing."""
        pend, c = a.pending, a.char
        if clip == pend["clip"]:
            return
        old, t = pend["clip"], c.clip_t
        pend["clip"] = clip
        c.play(clip, c.clip_speed)
        c.clip_t = t * CLIPS[clip].contact / CLIPS[old].contact

    def _plan(self, a, kind):
        """(clip, seconds until contact) for playing `kind` on the incoming shuttle; None = can't be met."""
        g = self.g
        air = a.jump is not None
        sp = g.movement.spot
        if sp is not None:                      # the best place to meet it, if that is within arm's reach
            best = shots.clip_for(kind, 2.2 if air else sp["point"].z, 0.3 if sp["side"] == "fh" else -0.5, air)
            eta, dist, _ = self._approach(a, best)
            if dist <= C.MEET_R:
                return best, eta
        p = self.predict_contact(a)
        if p is not None:
            clip = self._clip_at(a, kind, p, 0.0)
            eta, dist, q = self._approach(a, clip)
            if q is not None and not air:       # refine: forehand / backhand, high / low where it really is met
                clip2 = self._clip_at(a, kind, q, min(eta, 0.35))
                if clip2 != clip:
                    eta2, dist2, q2 = self._approach(a, clip2)
                    if dist2 < dist:
                        clip, eta, dist = clip2, eta2, dist2
            if dist <= C.MEET_R:
                return clip, eta
        # still running: judge by the place where they will meet
        return (best, sp["t"] - g.sim_time) if sp is not None else (None, None)

    @staticmethod
    def _clip_at(a, kind, p, ahead):
        lx = a.local_x(Vec3(p.x - a.vel.x * ahead, p.y, p.z))
        if a.jump is not None:
            return shots.clip_for(kind, 2.2, lx, True)      # jumping: every key means its overhead version
        return shots.clip_for(kind, p.z, lx)

    def _opponent_strikes(self, a):
        """Seconds until an opponent plays the shuttle (9 = not in sight)."""
        g = self.g
        best = 9.0
        if g.shuttle.state == "flight" and g.shuttle.last == a.team:
            for o in g.athletes:
                ctl = g.ctl_of(o)
                if o.team == a.team or ctl is None:
                    continue
                if o.pending is not None:
                    best = min(best, o.pending["eta"] or 0.3)
                elif ctl.plan is not None:
                    best = min(best, max(0.0, ctl.plan["t"] - g.sim_time))
        return best

    def claims(self, a):
        """Doubles: a waiting shot key on a shuttle within reach means 'mine!'."""
        return a.intent is not None and self.incoming(a) and self.predict_contact(a) is not None

    def run_factor(self, a):
        """Running speed of the human while the racket is busy."""
        clip, pend = a.char.clip, a.pending
        if pend is not None:
            return C.CHARGE_RUN if pend["charging"] and a.char.holding else C.SWING_RUN
        return 0.58 if clip is not None and clip.name in SERVES and a.char.clip_t < clip.contact else 1.0

    def run_off(self, a):
        """Running after the stroke ends the rest of the follow-through."""
        c = a.char
        if a.pending is None and c.clip is not None and c.clip.name not in EMOTES and a.jump is None \
                and c.clip_t > c.clip.contact + C.RUN_CANCEL:
            c.clip = None

    # ------------------------------------------------------------------ swings
    def swing(self, a, kind, charge=False):
        """Start stroke `kind` for athlete a right now, on the ground or in the air."""
        g = self.g
        c = a.char
        if a.pending is not None or a.dive is not None:
            return False
        if c.clip is not None and c.clip.name not in EMOTES and c.clip_t < c.clip.contact + 0.12:
            return False
        if a is g.player:
            clip = self._plan(a, kind)[0] or shots.clip_for(kind, 2.5, 0.3, a.jump is not None)
            self._begin(a, kind, clip, g.controls.initial_aim(), air=not self.incoming(a))
            return True
        if kind == "smash" and a.stamina < C.COST["smash"]:
            kind = "clear"
        p = self.predict_contact(a) or g.shuttle.pos
        if a.jump is not None and kind != "smash" and p.z < 1.6:
            p = Vec3(p.x, p.y, 2.2)            # jumping: every key means its overhead version
        clip = shots.clip_for(kind, p.z, a.local_x(p), a.jump is not None)
        c.play(clip, hold=True)
        a.pending = self._new_swing(kind, clip, charge, [0, 0])
        if kind == "smash":
            a.pending["charge"] = min(random.uniform(0.1, 0.35 + g.ctl_of(a).p["smash_p"]),
                                      max(0.0, (a.stamina - C.COST["smash"]) / C.CHARGE_EXTRA))
        return True

    def _high_soon(self, a):
        """The incoming shuttle can still be met overhead after a jump."""
        g = self.g
        if not self.incoming(a):
            return False
        for (t, p, v) in g.predict_path:
            dt = t - g.sim_time
            if dt > 0.6:
                break
            if dt >= C.JUMP_CROUCH and p.y * a.side > 0.05 and 1.9 <= p.z <= 3.3 \
                    and math.hypot(p.x - a.pos.x, p.y - a.pos.y) < C.REACH + 0.3:
                return True
        return False

    def to_air(self, a):
        """The athlete jumps with a swing already loaded: keep it, as its airborne version."""
        pend = a.pending
        if a is self.g.player:                  # _blocked() has checked that there is something to jump for
            self._retarget(a, shots.clip_for(pend["kind"], 2.6, 0.2, True))
            return True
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
        # the human's last adjusting step (see step) closes a horizontal gap, so that the heights decide
        lunge = C.ASSIST[g.view_name]["lunge"] if a is g.player and a.jump is None else 0.0
        best, least = (None, 9.0, None), 9.0
        for (t, p, v) in g.predict_path:
            dt = t - g.sim_time
            if dt < 0.0:
                continue
            if dt > C.SWING_LOOKAHEAD:
                break
            if p.y * a.side <= 0.03:
                continue
            cp = self.contact_point(a, clip, dt)
            d = p - cp
            m = d.length() if not lunge else math.hypot(max(0.0, d.xy.length() - lunge * min(dt, 0.4)), d.z)
            if m < least:
                best, least = (dt, d.length(), p), m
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
        human = a is g.player
        # the racket head goes to meet the shuttle, and the whip starts just in time for it
        if coming and c.clip is not None:
            cp = self.contact_point(a, pend["clip"], eta)
            gap = q - cp
            c.reach_for(gap)
            if eta < 0.40 and a.jump is None:
                # last adjusting step / lunge so that racket and shuttle really meet
                gap.z = 0.0
                m = gap.length()
                if m > 0.06:
                    lim = C.ASSIST[g.view_name]["lunge"] if human else C.AI_LUNGE
                    a.pos += gap * (min(lim, m / max(0.05, eta)) * dt / m)
            if human:
                pass
            elif c.holding and not pend["charging"] and eta <= c.clip.contact - c.clip_t + 0.5 * dt:
                c.release()
            elif c.holding and eta <= c.clip.contact - c.clip.hold_at + 0.5 * dt:
                pend["charging"] = False
                c.release()
            if not human and not c.holding and c.clip_t < c.clip.contact:
                # stay in step with the shuttle: a late swing whips faster, an early one eases in
                c.clip_speed = max(0.75, min(3.2, (c.clip.contact - c.clip_t) / max(0.008, eta)))
        if human:
            sp = g.movement.spot
            pace = eta if coming and dist <= C.MEET_R or sp is None else sp["t"] - g.sim_time
            if self._flow(a, pend, pace):
                return
        elif c.clip and c.clip_t >= c.clip.hold_at - 0.01:
            pend["held"] += dt
        if not human and pend["grace"] is None and not coming:
            pend["timer"] -= dt
        if self.incoming(a) and self.in_reach(a, pend["clip"], sh.pos):
            d0 = (sh.pos - self.contact_point(a, pend["clip"])).length()
            nxt = sh.pos + sh.vel * dt
            d1 = (nxt - self.contact_point(a, pend["clip"], dt)).length()
            if d1 >= d0 - 0.002 or d0 < 0.16 or nxt.z < 0.16 or nxt.y * a.side <= 0.05:
                self._strike(a)
                return
        if human:
            if not (coming and eta < 0.12) and (c.clip is None or c.clip_t > c.clip.contact + C.LATE_CONTACT):
                self.cancel(a)
        elif pend["grace"] is not None:
            pend["grace"] -= dt
            if pend["grace"] <= 0:
                self.cancel(a)
        elif pend["timer"] <= 0 or pend["total"] > 2.6:
            # nothing came: the swing goes through, with a short late-contact window
            pend["grace"] = 0.16
            pend["late"] = True
            c.release()
            g.sfx("hover", 0.3)

    def _flow(self, a, pend, eta):
        """Pace the human's swing: a backswing stretched to the time left, then the whip at full speed, so
        that the racket never stands still and still meets the shuttle.  Only a held K stops it in the loaded
        position.  Returns True when the swing was put back to an intent."""
        c = a.char
        if c.clip is None:
            return False
        left = c.clip.contact - c.clip_t
        pend["late"] = left < -0.03
        if pend["air"]:
            pend["air"] = not self.incoming(a)
            return False
        if pend["charging"]:
            c.clip_speed = 1.0
            c.holding = eta is not None and eta > c.clip.contact - c.clip.hold_at
            pend["charging"] = c.holding
            return False
        c.holding = False
        if eta is None:
            c.clip_speed = 1.0
        elif left > C.WHIP_TIME:
            if eta > C.SWING_WINDOW + 0.12:     # K let go early, or the shuttle got away: run on, swing in time
                a.intent = dict(kind=pend["kind"], aim=pend["aim"], t=0.0, held=0.0, charge=pend["charge"], air=False,
                                left=C.INPUT_BUFFER)
                a.pending = c.clip = None
                self.g.fx.set_charge(a.key, None)
                return True
            c.clip_speed = max(0.25, min(3.2, (left - C.WHIP_TIME) / max(0.008, eta - C.WHIP_TIME)))
        elif left > 0.0:
            c.clip_speed = max(0.75, min(3.2, left / max(0.008, eta)))
        else:
            c.clip_speed = 1.0
        return False

    def cancel(self, a):
        a.pending = a.intent = None
        self.g.fx.set_charge(a.key, None)

    # ------------------------------------------------------------------ contact
    def preview(self, a):
        """Shot the pending swing will most likely produce (aim reticle)."""
        p = self.predict_contact(a) or self.g.shuttle.pos
        z = max(p.z, 2.4) if a.jump is not None else p.z
        return shots.resolve((a.pending or a.intent)["kind"], z, p.y, a.stamina, a.airborne)

    def _player_target(self, a, shot, quality, aim):
        tx, depth = shots.aim_point(shot, aim)
        sig = 0.15 * (1.0 + (1.0 - quality) * 1.4) * (1.6 if a.stamina < 15 else 1.0)
        return tx + random.gauss(0, sig), depth + random.gauss(0, sig * (0.5 if shot in ("net", "drop") else 1.0))

    def _strike(self, a):
        g = self.g
        sh = g.shuttle
        pend = a.pending
        human = a is g.player
        if human:
            self.last_kind = pend["kind"]
        p = Vec3(sh.pos)
        air = a.airborne and a.z > 0.08
        shot = shots.resolve(pend["kind"], p.z, p.y, a.stamina, air)
        quality = 1.0
        if human:
            quality = 0.6 if pend["late"] else 1.0
            self.action = None if self.action and self.action[0] == "dive" else self.action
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
        a.pending = a.intent = None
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
        self.pending_serve = self.action = self.last_kind = None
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
