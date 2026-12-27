"""Strokes: starting a swing, charging, timing the racket to the shuttle, contact, serving.

A swing is a dict on athlete.pending:
    kind      shot key (clear / drive / drop / smash), see sim/shots.py
    clip      animation being played
    charge    0..1 smash charge, charging = key still held, t_charge = time spent charging
    aim       [left/right, short/deep] tapped by the player
    t         time (g.sim_time) at which racket and shuttle meet, see _meeting()
    eta       seconds until then (None = the shuttle is not coming)
    fixed     the whip has begun: clip and meeting time stay as they are
    tries     frames in which the racket did not get to the shuttle; missed = it never will
    heard     the racket has been heard cutting the air
    due       this is the frame of contact: the shuttle is drawn on the strings, the next step() plays it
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
from ..audio.sound import SWING_LEAD
from ..sim import physics as PH
from ..sim import shots

EMOTES = ("cheer", "sad")
SERVES = ("serve_high", "serve_short")
LOW_CLIPS = ("lift", "net", "bh_lift", "drive", "bh_drive")
# (contact height, side) that leads to each clip: other keys switch within the same zone
CLIP_ZONE = {"clear": (2.5, 0.3), "smash": (2.5, 0.3), "jump_smash": (2.5, 0.3), "drop": (2.5, 0.3), "bh_high": (2.5, -0.5),
             "drive": (1.3, 0.3), "bh_drive": (1.3, -0.5), "lift": (0.5, 0.3), "net": (0.5, 0.3), "bh_lift": (0.5, -0.5)}
# where the racket head can be led for each stroke (Character.reach_for): a ball in body space, x y z radius and
# flattening of the height.  Fitted to the arm, hips and lean of the figure; standing still, without a step
REACH_BALL = {"clear": (0.12, 0.03, 0.00, 2.25, 0.78), "smash": (0.12, 0.17, 1.45, 1.79, 1.29),
              "jump_smash": (0.11, 0.20, 0.62, 2.03, 0.92), "drop": (0.11, 0.05, 1.18, 1.92, 1.11),
              "bh_high": (-0.25, -0.03, 0.82, 2.03, 1.02), "drive": (0.32, 0.42, 1.20, 1.57, 0.40),
              "bh_drive": (-0.12, 0.45, 1.51, 1.64, 0.92), "lift": (0.40, 0.77, 0.87, 1.64, 0.58),
              "net": (0.40, 0.84, 1.45, 1.75, 0.78), "bh_lift": (-0.35, 0.99, 0.67, 1.68, 1.25)}


class Hitting:
    def __init__(self, game):
        self.g = game
        self.contact_off = measure_contact_offsets()
        self.pending_serve = None
        self.last_kind = None        # key of the human's last stroke, until its follow-through is over
        self.action = None           # [jump / dive, seconds left]: pressed a little too early

    # ------------------------------------------------------------------ geometry
    def _body_at(self, a, ahead):
        """(x, y, height of the feet) of the athlete `ahead` seconds from now."""
        run = min(ahead, 0.35)
        z = a.z
        if a.jump is not None and ahead > 0.0:
            t, vz = (ahead, a.vz) if a.jump == "air" else (max(0.0, ahead - C.JUMP_CROUCH + a.jump_t),
                                                           math.sqrt(2.0 * C.JUMP_G * C.JUMP_H))
            z = max(0.0, a.z + vz * t - 0.5 * C.JUMP_G * t * t)
        return a.pos.x + a.vel.x * run, a.pos.y + a.vel.y * run, z

    def contact_point(self, a, clip, ahead=0.0):
        """Where the racket meets the shuttle for this clip, `ahead` seconds from now."""
        off = self.contact_off.get(clip)
        x, y, z = self._body_at(a, ahead)
        if off is None:
            return Vec3(x, y, 1.5 + z)
        s = 1 if a.side < 0 else -1
        return Vec3(x + off.x * s, y + off.y * s, off.z + z)

    def lunge(self, a):
        """Speed of the last adjusting step toward the shuttle."""
        if a.jump is not None:
            return 0.0
        return C.ASSIST[self.g.view_name]["lunge"] if a is self.g.player else C.AI_LUNGE

    def _meeting(self, a, kind, cur=None, tmin=0.0, only=None):
        """Best way to play the incoming shuttle with key `kind`: (seconds from now, clip, metres out of reach) or None.

        Every moment from tmin on is judged with the stroke that fits height and side there: is it within reach,
        how far is it from the stroke's natural contact point, how long does it take, and can the swing under way
        (cur) go on.  only = consider nothing but this clip."""
        g = self.g
        path = g.predict_path
        if not path:
            return None
        s = 1 if a.side < 0 else -1
        air = a.jump is not None
        lunge = self.lunge(a)
        best, least = None, 9.0
        i = max(0, int((g.sim_time + tmin - path[0][0]) / C.PHYS_DT))
        while i < len(path):
            t, p, _ = path[i]
            dt = t - g.sim_time
            i += 1 if dt < 0.3 else 2
            if dt < tmin:
                continue
            if dt > C.SWING_LOOKAHEAD or 0.6 * dt >= least:
                break
            if p.y * a.side <= 0.08 or p.z < 0.08:
                continue
            x, y, z = self._body_at(a, dt)
            lx, ly = (p.x - x) * s, (p.y - y) * s
            fit = only or shots.clip_for(kind, 2.2 if air else p.z, lx, air)
            step = lunge * min(dt, 0.4)
            away = math.hypot(lx, ly) - step
            for clip in (fit,) if cur is None or cur == fit or only else (fit, cur):
                off = self.contact_off[clip]
                bx, by, bz, r, flat = REACH_BALL[clip]
                far = max(0.0, math.hypot(math.hypot(lx - bx, ly - by) - step, (p.z - z - bz) * flat) - r,
                          away - self.reach(a, clip) - C.FULL_STRETCH)
                cost = (2.0 * far + 0.3 * max(0.0, math.hypot(lx - off.x, ly - off.y) - step) + 0.4 * abs(p.z - z - off.z)
                        + 0.6 * dt + (0.2 if cur is not None and clip != cur else 0.0))
                if cost < least:
                    best, least = (dt, clip, far), cost
        return best

    def shuttle_at(self, t):
        """Predicted position of the shuttle at time t."""
        path = self.g.predict_path
        f = max(0.0, (t - path[0][0]) / C.PHYS_DT)
        i = int(f)
        if i >= len(path) - 1:
            return Vec3(path[-1][1])
        return path[i][1] + (path[i + 1][1] - path[i][1]) * (f - i)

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
        self._step_input(dt, rdt)
        a = self.g.player                       # the charge is seen from the moment K goes down, also while running
        if a.pending is None:
            self._show_charge(a, a.intent)

    def _step_input(self, dt, rdt):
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
        if self._loading(it):
            it["held"] += rdt
            it["charge"] = self._load(a, it["charge"], rdt)
        else:
            it["held"] = 0.0
        if self.incoming(a):
            it["air"] = False                   # meant for this shuttle: no practice swing if someone else plays it
        elif not self._loading(it):             # a held K waits, loaded, for the next shuttle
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
            if eta is None or eta > (C.CHARGE_WINDOW if it["held"] >= C.CHARGE_PRESS else self._window(a, clip)):
                return
        elif self._loading(it) or not it["air"] or self._opponent_strikes(a) < 0.8 * C.INPUT_BUFFER:
            return
        else:                                   # nothing to hit: a quick practice swing
            clip = shots.clip_for(it["kind"], 1.3 if it["kind"] == "drive" else 2.5, 0.3, a.jump is not None)
        self._begin(a, it["kind"], clip, it["aim"], it["charge"], not self.incoming(a))

    def _window(self, a, clip):
        """Seconds before contact at which a swing has to start to be played at its natural speed."""
        return max(C.MIN_SWING, (CLIPS[clip].contact - a.char.prepared(clip)) / C.SWING_PACE)

    def _begin(self, a, kind, clip, aim, charge=0.0, air=False):
        if kind == "smash" and a.stamina < C.COST["smash"]:
            self._too_tired()
            kind = "clear"
            clip = "clear" if clip in ("smash", "jump_smash") else clip
        a.intent = self.last_kind = None
        a.pending = self._new_swing(kind, clip, kind == "smash" and not air, aim, air)
        a.pending["charge"] = charge if kind == "smash" else 0.0
        ready = 0.0 if air else a.char.prepared(clip)
        a.char.play(clip, C.AIR_SWING_SPEED if air else 1.0)
        a.char.clip_t = ready                   # the racket is up already: go on from there

    @staticmethod
    def _new_swing(kind, clip, charging, aim, air=False):
        return dict(kind=kind, clip=clip, charging=charging, charge=0.0, t_charge=0.0, late=False, t=0.0, eta=None, heard=False,
                    fixed=False, shot=None, due=False, tries=0, missed=False, aim=aim, total=0.0, air=air)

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
        best = None
        if sp is not None:                      # the best place to meet it, if that is within arm's reach
            best = shots.clip_for(kind, 2.2 if air else sp["point"].z, 0.3 if sp["side"] == "fh" else -0.5, air)
            m = self._meeting(a, kind, only=best)
            if m is not None and m[2] <= C.STRETCH:
                return best, m[0]
        m = self._meeting(a, kind)
        if m is not None and m[2] <= C.STRETCH:
            return m[1], m[0]
        # still running: judge by the place where they will meet
        return (best, sp["t"] - g.sim_time) if sp is not None else (None, None)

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
        m = self._meeting(a, kind, tmin=C.MIN_SWING)
        if m is not None:
            clip = m[1]
        else:
            p = self.predict_contact(a) or g.shuttle.pos
            clip = self.clip_for(a, kind, p)
        c.play(clip)
        a.pending = self._new_swing(kind, clip, charge, [0, 0])
        if kind == "smash":
            low = 0.35 if g.doubles else 0.1    # two defenders cover the court: it takes harder smashes to score
            a.pending["charge"] = min(random.uniform(low, low + 0.25 + g.ctl_of(a).p["smash_p"]),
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
        if pend["clip"] in LOW_CLIPS or pend["fixed"]:
            return False
        self._retarget(a, shots.clip_for(pend["kind"], 2.6, 0.2, True))
        return True

    def release_charge(self):
        pend = self.g.player.pending
        if pend and pend["charging"]:
            pend["charging"] = False

    def _loading(self, it):
        """K is held down for the smash that waits."""
        return it["kind"] == "smash" and self.g.controls.down(K.asciiKey("k"))

    def _load(self, a, before, rdt):
        """The charge after holding K for another rdt seconds, as far as the stamina allows."""
        most = max(0.0, min(1.0, (a.stamina - C.COST["smash"]) / C.CHARGE_EXTRA))
        charge = min(most, before + rdt / (C.AIR_CHARGE_TIME if a.airborne else C.CHARGE_TIME))
        if before < 1.0 <= charge:
            self.g.tag(a, "满蓄力！", (1.0, 0.55, 0.2, 1), duration=0.55)
        return charge

    def _show_charge(self, a, stroke):
        """Ring round the feet and glow on the racket; stroke: the pending swing or the waiting intent, if any."""
        self.g.fx.set_charge(a.key, stroke["charge"] if stroke is not None and stroke["kind"] == "smash" else None,
                             a.char.sweet.getPos(self.g.render), a.pos)

    def _charge(self, a, pend, rdt):
        g = self.g
        if pend["charging"]:
            if not g.controls.down(K.asciiKey("k")) or pend["t_charge"] > 2.2:
                pend["charging"] = False
            else:
                pend["t_charge"] += rdt
                pend["charge"] = self._load(a, pend["charge"], rdt)
        if a is g.player:
            self._show_charge(a, pend)

    def step(self, a, dt, rdt):
        """Advance the pending swing of one athlete; plays the shuttle when the racket is there."""
        pend = a.pending
        if not pend:
            return
        if pend["due"]:
            self._contact(a, pend)
            if a.pending is None:
                return
        c = a.char
        self._charge(a, pend, rdt)
        pend["total"] += dt
        human = a is self.g.player
        near = self._aim_swing(a, pend, dt) if self.incoming(a) and c.clip is not None else False
        if not near:
            pend["eta"] = None
        if self._flow(a, pend, dt):
            return
        self._whoosh(a, pend)
        if near:
            self._step_in(a, pend, dt)
        if pend["due"]:
            return
        if c.clip is None or c.clip_t > c.clip.contact + C.LATE_CONTACT:
            self.cancel(a)                      # the swing went through without a shuttle
        elif not human and not near and pend["total"] > C.SWING_WAIT:
            self.cancel(a)

    def _whoosh(self, a, pend):
        """The racket is heard cutting the air, loudest just before it meets the shuttle."""
        c = a.char
        if pend["heard"] or c.clip is None or c.holding or c.clip_t >= c.clip.contact:
            return
        left = pend["eta"] if pend["eta"] is not None else (c.clip.contact - c.clip_t) / max(0.1, c.clip_speed)
        if left > SWING_LEAD * C.TIME_SCALE:
            return
        pend["heard"] = True
        near = 1.0 if a.side < 0 else 0.6
        if pend["kind"] == "smash":
            self.g.sfx("swing_big", (0.40 + 0.12 * pend["charge"]) * near, 0.96 + 0.08 * pend["charge"])
        else:
            self.g.sfx("swing", (0.42 if pend["air"] else C.SWING_VOLUME[pend["clip"]]) * near)

    def _aim_swing(self, a, pend, dt):
        """Decide when and with which stroke racket and shuttle meet.  Returns whether they can."""
        g = self.g
        c = a.char
        left = c.clip.contact - c.clip_t
        if pend["missed"]:
            return False
        if pend["fixed"]:
            if pend["shot"] != g.shot_id:       # the net has thrown it off its path
                pend["missed"] = True
                return False
            pend["eta"] = eta = pend["t"] - g.sim_time
            pend["due"] = eta < 0.5 * dt
            return True
        if left < -0.5 * dt:
            return False
        # a late swing takes a short backswing, but it always needs some time
        m = self._meeting(a, pend["kind"], pend["clip"], min(C.MIN_SWING, max(dt, left / C.SWING_RATE)))
        if m is None or m[2] > C.STRETCH + 1.5:
            return False
        eta, clip, far = m
        if clip != pend["clip"]:
            self._retarget(a, clip)
            left = c.clip.contact - c.clip_t
        pend["t"], pend["eta"] = g.sim_time + eta, eta
        if far > C.STRETCH and eta > C.WHIP_TIME + dt:
            return True                         # not in reach yet: decide when the whip begins
        if min(left, eta) <= C.WHIP_TIME + 0.5 * dt:
            pend["fixed"], pend["shot"] = True, g.shot_id
            if far > C.STRETCH:                 # it is going past: swing at the air rather than pretend
                pend["missed"] = True
                return False
            pend["due"] = eta < 0.5 * dt
        return True

    def _step_in(self, a, pend, dt):
        """The last adjusting step of the body, and the racket head reaching for the shuttle."""
        eta = max(0.0, pend["eta"])
        q = self.shuttle_at(self.g.sim_time if pend["due"] else pend["t"])
        gap = q - self.contact_point(a, pend["clip"], eta)
        lim = self.lunge(a)
        if eta < 0.40 and lim:
            m = gap.xy.length()
            if m > 0.03:
                v = Vec3(gap.x, gap.y, 0) * (min(lim, m / max(0.05, eta)) / m)
                a.pos += v * dt
                gap -= v * dt
        a.char.reach_for(gap)

    def _flow(self, a, pend, dt):
        """Pace the swing: a backswing stretched to the time left, then the whip at full speed, so that the
        racket never stands still and reaches its contact point in the same frame as the shuttle.  Only a held K
        stops it in the loaded position.  Returns True when the swing was put back to an intent."""
        c = a.char
        human = a is self.g.player
        if c.clip is None:
            return False
        left = c.clip.contact - c.clip_t
        eta = pend["eta"]
        if pend["air"]:
            pend["air"] = not self.incoming(a)
            return False
        if human and eta is None and left > C.WHIP_TIME and self.g.movement.spot is not None:
            eta = self.g.movement.spot["t"] - self.g.sim_time       # still running there
        if pend["charging"]:
            c.clip_speed = 1.0
            c.holding = eta is not None and eta > c.clip.contact - c.clip.hold_at
            pend["charging"] = c.holding
            return False
        c.holding = False
        if eta is None:
            c.clip_speed = 1.0
            return False
        time = eta + dt                         # the clip still advances in this frame
        if pend["due"]:
            c.clip_speed = left / dt if left > 0.0 else 0.35
        elif left > C.WHIP_TIME and not pend["fixed"]:
            if human and eta > C.SWING_BACK:       # K let go early, or the shuttle got away: run on, swing in time
                a.intent = dict(kind=pend["kind"], aim=pend["aim"], t=0.0, held=0.0, charge=pend["charge"], air=False,
                                left=C.INPUT_BUFFER)
                a.pending = c.clip = None
                self.g.fx.set_charge(a.key, None)
                return True
            c.clip_speed = max(0.25, (left - C.WHIP_TIME) / max(0.5 * dt, time - C.WHIP_TIME))
        else:
            c.clip_speed = left / time
        if c.clip_speed > C.SWING_RATE and left > 0.0:
            # too late for a full backswing: start further into the clip, blended from wherever the racket is
            c.skip_to(c.clip.contact - C.SWING_RATE * time, max(0.05, min(0.15, eta)))
            c.clip_speed = C.SWING_RATE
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

    def _contact(self, a, pend):
        """The last frame showed the moment of contact: if the racket really was at the shuttle, it is hit.  If
        the arm did not quite get there, the two have a few more frames to meet."""
        g = self.g
        sh = g.shuttle
        pend["due"] = False
        if not self.incoming(a) or sh.pos.y * a.side <= 0.0:
            pend["missed"] = True
            return
        p = sh.pos + sh.vel * sh.acc
        gap = (a.char.sweet.getPos(g.render) - p).length()
        if gap <= C.HIT_GAP and p.z > 0.03 and p.y * a.side > 0.03:
            pend["at"] = p
            self._strike(a)
        else:
            pend["late"] = True
            pend["tries"] += 1
            pend["missed"] = pend["tries"] > C.LATE_FRAMES or gap > C.HIT_GAP + 0.6
            pend["t"] = g.sim_time              # that is: once more in the next frame

    def _strike(self, a):
        g = self.g
        pend = a.pending
        human = a is g.player
        if human:
            self.last_kind = pend["kind"]
        p = pend["at"]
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
        g.fx.set_charge(a.key, None)
        g.flight.launch(a, shot, p, v)
        self._feedback(a, shot, p, Vec3(*v).length(), charge, air)

    def _feedback(self, a, shot, p, speed, charge, air):
        g = self.g
        human = a is g.player
        big = shot in C.SMASHES
        heavy = big and (charge >= 0.65 or speed >= 92.0)
        near = 1.0 if a.side < 0 else 0.80      # strokes on the far side of the court are quieter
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
            if heavy:
                g.sfx("smash_heavy", near)
            else:
                g.sfx("smash", 0.95 * near, 1.03)
                g.sfx("power", (0.42 + 0.23 * charge) * near, 1.06)
            if heavy:
                g.sfx("ooh", 0.45)
        elif shot in ("drop", "net", "block"):
            g.sfx("hit_light", 0.80 * near)
        else:
            g.sfx("hit", 0.92 * near, 1.05 if shot == "drive" else 1.0)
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
        g.sfx("serve", 0.95)
        if a.team == "P":
            g.tag(a, C.SHOT_NAMES[shot], (0.9, 0.96, 1, 1), duration=0.72)
