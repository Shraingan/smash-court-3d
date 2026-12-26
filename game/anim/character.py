"""Character = body + animation.

Every frame the pose is composed in layers:

    1. base      the playing stroke clip, or the stance between strokes (carry -> ready -> racket prep)
    2. inertial  whenever the base jumps to another motion, the old position AND velocity decay into
                 the new one, so nothing ever snaps or stops dead
    3. footwork  planted steps (footwork.py) drive hips, torso counter-rotation, arm swing, bounce
    4. air       crouch, take-off, scissor legs and landing of an independent jump
    5. gaze      the head tracks the shuttle in world space, whatever the torso does
    6. contact   around the hit hand, trunk and hips are corrected so that the strings meet the shuttle
    7. IK        legs reach the planted feet, arms reach the hand targets

The game drives it through: play / release, set_readiness, set_prep, split_step, set_air, look_target."""
import math
from panda3d.core import NodePath, Quat, Vec3
from ..models.player import PlayerBody
from .clips import CLIPS, blend, flatten, sample_clip, smooth, unflatten
from .footwork import STANCE_X, Footwork
from .poses import READY, RECEIVE
from .skeleton import ANKLE_H, FORE, HIP_H, SHIN, SHOULDER, THIGH, UPPER, _norm, basis_quat, two_bone
from .stances import CARRY, PREP

# momentum carried through a transition is capped per channel (m/s, deg/s)
_VEL_LIM = [7.0] * 27 + [320.0] * 12 + [2.0, 2.0, 320.0, 320.0]

MAX_TURN = 1.35        # rad: ... and how far the arm may swing away from the stroke
ARM = 0.985 * (UPPER + FORE)
SWIVEL = 24.0          # rad/s: fastest elbow swing around the shoulder-hand axis
RACKET_TURN = 38.0     # rad/s: fastest turn of the racket in the hand, except in the whip itself
DIVE_LEAD = 0.09       # s: a dive needs this long to lead the racket all the way to the shuttle
HIP_SHIFT = 0.42       # m: how far the hips may move sideways / forward to help the racket reach the shuttle
LEAN = 24.0            # deg: ... and how far the trunk may lean for it
STRETCH = 1.9          # m: largest correction of the racket head
PREP_CALM, PREP_QUICK = 11.0, 26.0           # 1/s: how fast the racket is set while reading the shuttle / once the key is down
# stance each stroke grows out of, and how far into the clip that stance already is
CLIP_PREP = {"clear": "oh", "smash": "oh", "jump_smash": "oh", "drop": "oh", "bh_high": "bh_oh", "drive": "fh",
             "bh_drive": "bh", "lift": "fh_low", "net": "fh_low", "bh_lift": "bh_low"}
PREP_DONE = {"clear": 0.07, "smash": 0.07, "jump_smash": 0.06, "drop": 0.07, "bh_high": 0.055, "drive": 0.06,
             "bh_drive": 0.06, "lift": 0.09, "net": 0.09, "bh_lift": 0.09}
LUNGES = ("lift", "net", "bh_lift")          # racket-foot lunge lands with the stroke
EMOTES = ("cheer", "sad")
SERVES = ("serve_high", "serve_short")


def _c01(x):
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def _ss(a, b, x):
    x = _c01((x - a) / (b - a))
    return x * x * (3.0 - 2.0 * x)


def _clamp(x, a, b):
    return a if x < a else (b if x > b else x)


class _Spring:
    """Second-order follower: follows a target with momentum (damping < 1 overshoots a little)."""
    __slots__ = ("x", "v", "w", "z")

    def __init__(self, w, z=1.0, x=0.0):
        self.x, self.v, self.w, self.z = x, 0.0, w, z

    def step(self, target, dt):
        n = max(1, int(math.ceil(dt * self.w / 0.35)))
        h = dt / n
        for _ in range(n):
            self.v += (self.w * self.w * (target - self.x) - 2.0 * self.z * self.w * self.v) * h
            self.x += self.v * h
        return self.x


class Character(PlayerBody):
    def __init__(self, *args, **kw):
        PlayerBody.__init__(self, *args, **kw)
        self.vel = Vec3(0, 0, 0)
        self.clip = None
        self.clip_t = 0.0
        self.clip_speed = 1.0
        self.holding = False
        self.hold_timer = 0.0
        self.look_target = None
        self.jump_h = 0.0
        self.feet = Footwork()
        self._last_clip = None
        # inertial blending state (flattened pose channels)
        self._out = flatten(READY)
        self._out_v = [0.0] * len(self._out)
        self._off = None
        self._off_v = None
        self._off_t = 0.0
        self._off_w = 40.0
        self._kick = False
        # anticipation
        self._ready = 0.6
        self._ready_tgt = 0.6
        self._recv = 0.0               # 1 = serve-receive stance instead of the rally base
        self._recv_tgt = 0.0
        self._prep_tgt = (None, 0.0)
        self._prep_w = {k: _Spring(PREP_CALM) for k in PREP}
        self._split_t = None
        # body dynamics
        self._idle_t = 0.37 * (sum(map(ord, self.root.getName())) % 17)    # nobody bounces in step
        self._heel = {"R": 0.0, "L": 0.0}     # light heels while waiting (m above the floor)
        self._hip_yaw = _Spring(18.0, 0.95)
        self._lean_p = _Spring(15.0, 0.85)
        self._lean_r = _Spring(15.0, 0.85)
        self._bob = _Spring(17.0, 0.50)
        self._clip_k = 0.0
        self._run_k = 0.0
        self._acc = Vec3(0, 0, 0)
        self._prev_lv = Vec3(0, 0, 0)
        self._head = [0.0, 0.0]
        self._back_side = 1.0
        self._swing_dir = {}           # joint -> current elbow / knee direction, swivels at a limited rate
        self._racket_q = None          # racket orientation in the chest of the last frame, see _turn_racket
        self._pose_dt = 0.0
        # contact layer (see _meet): corrections of the racket head, metres
        self._reach = Vec3(0, 0, 0)    # smoothed offset of the shuttle from the clip's contact point (world)
        self._reach_tgt = None
        self._reach_eta = None         # dive only: seconds until the shuttle is played
        self._reaching = False         # reach_for() was called for this frame
        self._fix = None               # (hips, knees, pelvis, turn of the arm, stretch of the arm)
        self._fix_w = 0.0              # how much of it is applied
        self._old_fix = None           # [correction, weight] of the motion before, fading out
        self._meet_clip = None
        # jump layer
        self._air = None               # (height, vertical speed, take-off speed) while airborne
        self._crouch = 0.0
        self._air_load = 1.0           # airborne: 1 = racket loaded, no stroke yet; 0 = a stroke is played
        self._crouch_tgt = 0.0
        self.pose = dict(READY)
        self._feet_wants(self.pose)
        self.apply_pose(self.pose)

    # ------------------------------------------------------------ API used by the game
    def play(self, name, speed=1.0, hold=False):
        """Start clip `name`.  With hold=True the swing pauses in its loaded position
        (Clip.hold_at) until release() is called."""
        self.clip = CLIPS[name]
        self._reach_tgt = self._reach_eta = None
        self._inertia(self.clip.blend_in)
        self.clip_t = 0.0
        self.clip_speed = speed
        self.holding = hold
        self.hold_timer = 0.0

    def release(self):
        """Let a held swing go: it whips through from the loaded pose."""
        self.holding = False

    def reach_for(self, offset, eta=None):
        """World-space offset of the shuttle from this clip's contact point: around contact the racket head
        is led through the shuttle.  eta (dive only): seconds until then, whatever the clip's own timing."""
        o = Vec3(offset)
        if o.length() > STRETCH:
            o *= STRETCH / o.length()
        self._reach_tgt, self._reach_eta, self._reaching = o, eta, True

    def skip_to(self, t, blend_in=0.05):
        """Jump forward inside the current clip (a short, late swing); the gap is blended inertially."""
        if self.clip is not None and self.clip_t < t:
            if t - self.clip_t > 0.02:
                self._inertia(blend_in)
            self.clip_t = t

    def set_readiness(self, r, receive=False):
        """0 = relaxed carry between shots, 1 = athletic ready stance (receive: the serve-receive stance)."""
        self._ready_tgt = _c01(r)
        self._recv_tgt = 1.0 if receive else 0.0

    def set_prep(self, kind, w=1.0, quick=False):
        """Pre-set the racket for the incoming shot: kind in PREP (oh, bh_oh, fh, bh, fh_low, bh_low) or None.
        quick: the shot has been chosen, the racket snaps up."""
        self._prep_tgt = (kind if kind in PREP else None, _c01(w))
        for sp in self._prep_w.values():
            sp.w = PREP_QUICK if quick else PREP_CALM

    def prepared(self, name):
        """Time inside clip `name` that the raised racket has already covered (0 = has to start from the stance)."""
        if self.clip is not None:
            return 0.0
        return PREP_DONE.get(name, 0.0) * smooth(self._prep_w[CLIP_PREP[name]].x) if name in CLIP_PREP else 0.0

    def split_step(self):
        """Small unweighting hop as the opponent strikes."""
        if self.clip is None and self._air is None and (self._split_t is None or self._split_t > 0.25):
            self._split_t = 0.0

    def set_crouch(self, c):
        """0..1: loading the legs before a jump."""
        self._crouch_tgt = _c01(c)

    def set_air(self, height, vz=0.0, v0=1.0):
        """Body height above the floor during a jump; height None = on the ground."""
        self._air = None if height is None else (height, vz, max(0.1, v0))

    @property
    def busy(self):
        return self.clip is not None and self.clip_t < self.clip.length - 0.15

    def racket_pos(self):
        return self.sweet.getPos(self.root.getParent())

    def pos(self):
        return self.root.getPos()

    # ------------------------------------------------------------ layer 1: base pose
    def _stance(self, dt):
        """Pose used whenever no stroke clip is playing."""
        if dt > 0.0:
            rate = 8.0 if self._ready_tgt > self._ready else 5.0
            self._ready += (self._ready_tgt - self._ready) * min(1.0, dt * rate)
            kind, wt = self._prep_tgt
            for k, sp in self._prep_w.items():
                sp.step(wt if k == kind else 0.0, dt)
            self._recv += (self._recv_tgt - self._recv) * min(1.0, dt * 7.0)
        p = blend(CARRY, blend(READY, RECEIVE, smooth(self._recv)), smooth(self._ready))
        for k, sp in self._prep_w.items():
            if sp.x > 0.01:
                p = blend(p, PREP[k], smooth(min(1.0, sp.x)))
        return p

    def _advance_clip(self, dt):
        c = self.clip
        if self.holding:
            if self.clip_t < c.hold_at:
                self.clip_t = min(c.hold_at, self.clip_t + dt * self.clip_speed)
            if self.clip_t >= c.hold_at:
                self.hold_timer += dt
        else:
            self.clip_t += dt * self.clip_speed
        if self.clip_t >= c.length:
            self.clip = None

    # ------------------------------------------------------------ layer 2: inertial transitions
    def _inertia(self, blend_in):
        """Mark a discontinuity: the difference to the new motion decays with its momentum."""
        self._kick = True
        self._off_w = 4.6 / max(0.03, blend_in)

    def _inertialize(self, base, dt):
        tgt = flatten(base)
        n = len(tgt)
        if self._kick:
            self._kick = False
            self._off = [self._out[i] - tgt[i] for i in range(n)]
            self._off_v = [_clamp(v, -s, s) for v, s in zip(self._out_v, _VEL_LIM)]
            self._off_t = 0.0
        if self._off is not None:
            self._off_t += dt
            t, w = self._off_t, self._off_w
            e = math.exp(-w * t)
            if e < 0.004:
                self._off = None
                out = tgt
            else:
                o, v = self._off, self._off_v
                out = [tgt[i] + (o[i] + (v[i] + w * o[i]) * t) * e for i in range(n)]
        else:
            out = tgt
        if dt > 1e-5:
            k = 1.0 / dt
            self._out_v = [(out[i] - self._out[i]) * k for i in range(n)]
        self._out = out
        return unflatten(out)

    # ------------------------------------------------------------ per frame
    def update(self, dt, world_vel):
        self.vel = Vec3(world_vel)
        heading = self.root.getH()
        h = math.radians(heading)
        ch, sh_ = math.cos(-h), math.sin(-h)
        lv = Vec3(world_vel.x * ch - world_vel.y * sh_, world_vel.x * sh_ + world_vel.y * ch, 0)
        if self.clip:
            self._advance_clip(dt)
            if self.clip is None:
                self._inertia(0.20)
        elif self._last_clip is not None:
            self._inertia(0.18)                # cleared from outside (rally reset)
        self._last_clip = self.clip
        base = sample_clip(self.clip, self.clip_t) if self.clip else self._stance(dt)
        p = self._inertialize(base, dt)
        self._hold_tension(p)
        free = self.clip is not None and self.clip.no_loco      # dive: the clip owns the whole body
        self._step_under(p, heading, free)
        self._body_layers(p, lv, dt, heading, free)
        self._gaze(p, dt, free)
        self._meet(p, base, dt, heading)
        self.pose = p
        self._pose_dt = dt * max(1.0, self.clip_speed if self.clip else 1.0)
        self.apply_pose(p)
        self._pose_dt = 0.0

    def _feet_wants(self, p):
        self._wants = {k: (Vec3(sx * STANCE_X, 0, 0) + Vec3(p["f" + k]), p["y" + k]) for k, sx in (("R", 1), ("L", -1))}
        return self._wants

    # ------------------------------------------------------------ layers 3 + 4: footwork, body dynamics, jump
    def _body_layers(self, p, lv, dt, heading, free):
        speed = lv.length()
        clip = self.clip
        name = clip.name if clip else ""
        k_tgt = 0.0
        if clip is not None:
            k_tgt = 0.35 if name in EMOTES else (0.5 if name in SERVES and self.holding else 1.0)
        if dt > 0.0:
            self._idle_t += dt
            self._clip_k += (k_tgt - self._clip_k) * min(1.0, dt * (16.0 if k_tgt > self._clip_k else 6.0))
            raw = (lv - self._prev_lv) / max(dt, 1e-3)
            raw.x = _clamp(raw.x, -18.0, 18.0)
            raw.y = _clamp(raw.y, -18.0, 18.0)
            self._acc += (raw - self._acc) * min(1.0, dt * 14.0)
            self._prev_lv = Vec3(lv)
        ck = self._clip_k
        loose = 1.0 - 0.80 * ck                 # how much the free-movement layers may bend the stroke
        run = _ss(0.8, 4.2, speed) * (0.0 if free else 1.0)
        self._run_k += (run - self._run_k) * min(1.0, dt * 16.0)
        run = self._run_k
        air = self._air
        grounded = air is None and not free and not (clip is not None and clip.jump is not None
                                                     and clip.jump[0] < self.clip_t < clip.jump[1])

        # --- hips open toward the running direction, chest stays on the net
        yaw_t = 0.0
        if speed > 0.5 and not free:
            th = math.degrees(math.atan2(lv.x, lv.y))        # 0 forward, +90 right, 180 back
            if abs(th) <= 112.0:
                yaw_t = -0.62 * th
            else:
                if speed > 1.5 and abs(lv.x) > 0.35 * speed:
                    self._back_side = 1.0 if lv.x > 0.0 or self._prep_tgt[0] != "bh_oh" else -1.0
                yaw_t = (-66.0 if lv.x > -0.2 * speed else -50.0) if self._back_side > 0 else 52.0
            yaw_t *= _ss(0.9, 3.4, speed)
        yaw_t = _clamp(yaw_t * loose, -80.0 - p["pelvis"][0], 80.0 - p["pelvis"][0])
        hip = self._hip_yaw.step(yaw_t, dt) if dt > 0.0 else self._hip_yaw.x

        # --- footwork
        wants = self._feet_wants(p)
        air_legs = None
        if free or (air is None and not grounded):
            jz = self._clip_jump() * (0.6 if not free else 0.0)
            air_legs = {k: (wants[k][0], jz + max(0.0, wants[k][0].z), 0.0) for k in wants}
        elif air is not None:
            air_legs = self._air_legs(air)
        plant = None
        if clip is not None and name in LUNGES and not self.holding and self.clip_t < clip.contact:
            plant = ("R", max(0.02, (clip.contact - self.clip_t) / max(0.1, self.clip_speed)))
        root = Vec3(self.root.getPos()); root.z = 0.0
        self.feet.update(dt, root, heading, self.vel, p["pelvis"][0] * 0.0 + hip, wants, ck, plant, air_legs)
        for key, sp in self.feet.landed:
            # each footfall gives the pelvis a push; the spring turns it into bounce and landing cushion
            self._bob.v -= 2.6 if key == "J" else 0.16 + 0.055 * min(6.0, sp)

        if free:
            for s in (self._lean_p, self._lean_r):
                s.x *= max(0.0, 1.0 - dt * 12.0); s.v = 0.0
            self._bob.x *= max(0.0, 1.0 - dt * 12.0); self._bob.v = 0.0
            return
        if dt > 0.0:
            self._bob.step(0.0, dt)
        stride, sway = self.feet.stride, self.feet.sway

        # --- lean: into acceleration first, then into speed (you fall into a start and sit back to brake)
        lp = _clamp(-lv.y * 1.35 - self._acc.y * 0.75, -17.0, 13.0) * (0.35 + 0.65 * loose)
        lr = _clamp(lv.x * 1.25 + self._acc.x * 0.70, -15.0, 15.0) * (0.35 + 0.65 * loose)
        if dt > 0.0:
            self._lean_p.step(lp, dt); self._lean_r.step(lr, dt)
        lp, lr = self._lean_p.x, self._lean_r.x
        # lean is world-aligned: express it in the turned pelvis frame
        a = math.radians(hip + p["pelvis"][0])
        lp_h = lp * math.cos(a) + lr * math.sin(a)
        lr_h = lr * math.cos(a) - lp * math.sin(a)

        tw = 9.0 * stride * (0.3 + 0.7 * run) * loose
        roll = -2.4 * sway * loose
        pel, spi, che = Vec3(*p["pelvis"]), Vec3(*p["spine"]), Vec3(*p["chest"])
        pel += Vec3(hip + tw, lp_h * 0.50, lr_h * 0.50 + roll)
        spi += Vec3(-0.24 * hip - 0.55 * tw, lp_h * 0.26, lr_h * 0.24 - roll * 0.5)
        che += Vec3(-0.40 * hip - 0.95 * tw, lp_h * 0.20, lr_h * 0.18 - roll * 0.6)

        # --- breathing, slow weight shifts, and the light heel-to-heel bounce of a waiting player
        t = self._idle_t
        still = (1.0 - run) * (1.0 - ck)
        br = math.sin(t * 2.0)
        w1 = math.sin(t * 0.9) * 0.6 + math.sin(t * 1.57 + 1.0) * 0.4
        live = still * smooth(self._ready) * (0.75 + 0.25 * math.sin(t * 0.7))
        beat = math.sin(t * 8.2) * live          # -1 / 1: weight over the left / right foot
        spring = math.cos(t * 16.4) * live       # the hips dip twice per beat, once on each foot
        heel_r = 0.026 * self._recv * live       # receiving: the back foot stands on its ball
        for k, up in (("R", heel_r + 0.017 * max(0.0, -beat)), ("L", 0.017 * max(0.0, beat))):
            up = up + 0.006 * live if self.feet.feet[k].planted else 0.0
            self._heel[k] += (up - self._heel[k]) * min(1.0, dt * 25.0)
        che += Vec3(0.9 * w1 * still, 0.8 * br, -0.5 * w1 * still - 0.7 * beat)
        spi += Vec3(0.0, 0.4 * br, -0.3 * beat)
        pel += Vec3(1.0 * w1 * still, -0.5 * spring, 0.8 * w1 * still + 1.0 * beat)
        p["pelvis"], p["spine"], p["chest"] = pel, spi, che

        # --- pelvis height and weight transfer
        drop = p["drop"] + 0.007 * spring
        drop += (0.095 - drop) * 0.55 * run * loose * (1.0 if grounded else 0.0)      # run tall-ish, wait low
        drop += -self._bob.x + 0.05 * _c01(abs(self._acc.y) / 16.0 + abs(self._acc.x) / 16.0) * loose
        self._crouch += (self._crouch_tgt - self._crouch) * min(1.0, dt * 26.0)
        drop += 0.17 * self._crouch
        p["drop"] = _clamp(drop, -0.03, 0.75)
        p["hp"] = Vec3(p["hp"]) * (1.0 - 0.7 * run) + Vec3(0.030 * sway + 0.012 * w1 * still + 0.011 * beat, 0.0, 0.0)

        # --- arms: free arm swings against the legs and balances the lean, racket arm floats
        arm = run * loose
        p["hL"] = Vec3(p["hL"]) + Vec3(-0.0035 * self._acc.x * loose - 0.05 * abs(stride) * arm,
                                       0.17 * stride * arm - 0.10 * arm, 0.06 * abs(stride) * arm - 0.05 * arm)
        free_r = arm * (1.0 - 0.6 * max(sp.x for sp in self._prep_w.values()))
        p["hR"] = Vec3(p["hR"]) + Vec3(0.006 * w1 * still, -0.085 * stride * free_r, 0.035 * abs(stride) * free_r
                                       + (0.004 * br - 0.005 * spring) * (1.0 - ck))
        p["rD"] = Vec3(p["rD"]) + Vec3(0.03 * w1 * still - 0.05 * stride * free_r,
                                       0.16 * free_r - 0.012 * self._acc.y * loose * (1.0 - ck), 0.0)

        # --- split step: unweight on the opponent's contact, land wide and loaded
        if self._split_t is not None:
            self._split_t += dt
            t = self._split_t
            if t >= 0.36 or clip is not None:
                self._split_t = None
            else:
                p["drop"] += -0.045 * math.sin(math.pi * _c01(t / 0.15)) + 0.085 * math.sin(math.pi * _c01((t - 0.12) / 0.24))
                p["fR"] = Vec3(p["fR"]) + Vec3(0.05, 0, 0)
                p["fL"] = Vec3(p["fL"]) - Vec3(0.05, 0, 0)

        if air is not None:
            self._air_body(p, air, dt)
        elif self._crouch > 0.01 and clip is None:
            c = self._crouch
            p["hL"] = Vec3(p["hL"]) + Vec3(-0.02, -0.10, -0.12) * c
            p["pelvis"] += Vec3(-14.0 * c, -9.0 * c, 0)

    def _clip_jump(self):
        c = self.clip
        if c is not None and c.jump:
            t0, t1, hh = c.jump
            if t0 < self.clip_t < t1:
                f = (self.clip_t - t0) / (t1 - t0)
                return 4 * hh * f * (1 - f)
        return 0.0

    def _scissor(self):
        """0 before the stroke in the air (racket leg back), 1 after it (racket leg swung through)."""
        c = self.clip
        if c is None:
            return 0.45
        return _ss(-0.05, 0.17, self.clip_t - c.contact)

    def _air_legs(self, air):
        h, vz, v0 = air
        u = _c01((v0 - vz) / (2.0 * v0))
        tuck = math.sin(math.pi * _c01(u * 1.05)) ** 0.8
        s = self._scissor()
        near = _ss(0.0, 0.22, h)
        rx, ry, rz = 0.13, -0.30 + 0.56 * s, 0.24 - 0.17 * s
        lx, ly, lz = -0.12, 0.04 - 0.36 * s, 0.07 + 0.13 * s
        return {"R": (Vec3(rx, ry * (0.45 + 0.55 * tuck), 0), h + rz * tuck * near, (-34.0 + 22.0 * s) * near),
                "L": (Vec3(lx, ly * (0.45 + 0.55 * tuck), 0), h + lz * tuck * near, (-22.0 - 10.0 * s) * near)}

    def _air_body(self, p, air, dt):
        """Hang and arch while waiting for the shuttle, fold forward with the stroke."""
        h, vz, v0 = air
        s = self._scissor()
        k = _ss(0.02, 0.2, h)
        p["drop"] = p["drop"] * (1.0 - 0.8 * k)
        # jumped without a stroke yet: racket loaded, side-on.  Fades, as strokes begin and end in mid-air too
        goal = 1.0 if self.clip is None else 0.0
        self._air_load = goal if h < 0.03 else self._air_load + (goal - self._air_load) * min(1.0, dt * 14.0)
        w = self._air_load * k
        p["pelvis"] += Vec3(-30.0 * w, 7.0 * w, 0)
        p["chest"] += Vec3(-12.0 * w, 6.0 * w, -4.0 * w)
        w = k - w
        p["spine"] += Vec3(0, (6.0 - 11.0 * s) * w, 0)
        p["chest"] += Vec3(0, (5.0 - 10.0 * s) * w, 0)

    def _meet(self, p, base, dt, heading):
        """Lead the racket head through the shuttle.

        Lean, footwork and blending move the racket away from where the bare clip has it at contact.  So the
        correction of arm, hips and trunk is solved for the pose the body will really have at contact, and
        faded in and out around it: the stroke keeps its own speed and shape and goes exactly through the shuttle."""
        c = self.clip
        if c is not self._meet_clip:                  # another motion: what is applied so far fades out
            self._meet_clip = c
            self._reach = Vec3(self._reach_tgt or Vec3(0, 0, 0))
            if self._fix is not None and self._fix_w > 0.01:
                self._old_fix = [self._fix, self._fix_w]
            self._fix, self._fix_w = None, 0.0
        if self._old_fix is not None:
            self._old_fix[1] *= math.exp(-dt * 16.0)
            if self._old_fix[1] < 0.01:
                self._old_fix = None
            else:
                self._correct(p, *self._old_fix)
        coming, self._reaching = self._reaching, False
        if c is None or self._reach_tgt is None or c.contact > 9.0:
            return
        t = self.clip_t - c.contact
        if c.no_loco:                                 # dive: played whenever the shuttle comes
            eta = self._reach_eta if coming else 0.0
            w = (min(1.0 - _ss(0.0, 0.16, eta), self._fix_w + dt / DIVE_LEAD) if coming
                 else self._fix_w * math.exp(-dt * 9.0))
        else:
            eta = max(0.0, -t) / max(0.1, self.clip_speed)
            # no longer led (played, or given up during the whip): only fade out from what is applied now
            w = _ss(-0.12, 0.0, t) if coming else min(self._fix_w, 1.0 - _ss(0.02, 0.18, t))
        if coming:
            self._reach += (self._reach_tgt - self._reach) * min(1.0, max(dt * 24.0, dt / (eta + dt + 1e-6)))
            if w > 0.002:
                a = math.radians(-heading)
                r = self._reach
                hit = sample_clip(c, c.contact)
                want = self._head_at(hit) + Vec3(r.x * math.cos(a) - r.y * math.sin(a),
                                                 r.x * math.sin(a) + r.y * math.cos(a), r.z)
                if c.no_loco:
                    want.z -= self._clip_jump()
                if c.no_loco or t > 1e-4:
                    hit = p
                else:
                    for ch in ("hR", "hp", "rD", "rU"):
                        hit[ch] = hit[ch] + (Vec3(p[ch]) - Vec3(base[ch]))
                    for ch in ("pelvis", "spine", "chest"):
                        hit[ch] = Vec3(*hit[ch]) + (Vec3(*p[ch]) - Vec3(*base[ch]))
                    hit["drop"] += p["drop"] - base["drop"]
                self._fix = self._solve(dict(hit), want)
        self._fix_w = w
        if self._fix is not None and w > 0.002:
            self._correct(p, self._fix, w)

    def _step_under(self, p, heading, free):
        """A far reach is carried by a wider step to that side."""
        c = self.clip
        if c is None or free or self._reach_tgt is None or c.contact > 9.0:
            return
        t = self.clip_t - c.contact
        w = _ss(-0.20, -0.04, t) * (1.0 - _ss(0.06, 0.24, t))
        a = math.radians(-heading)
        r = self._reach_tgt
        d = Vec3(r.x * math.cos(a) - r.y * math.sin(a), r.x * math.sin(a) + r.y * math.cos(a), 0)
        n = d.length()
        if w < 0.01 or n < 0.30:
            return
        d *= min(0.55, 0.8 * (n - 0.30)) * w / n
        lead = "fR" if d.x >= -0.6 * abs(d.y) else "fL"
        for k in ("fR", "fL"):
            p[k] = Vec3(p[k]) + d * (1.0 if k == lead else 0.15)

    def _head_at(self, p):
        """Sweet spot (body space) of the racket in pose p."""
        self._upper(p, False)
        return self.sweet.getPos(self.root)

    @staticmethod
    def _correct(p, fix, w):
        """Apply the share w of a correction found by _solve."""
        hips, knees, tilt, turn, stretch = fix
        q = Quat()
        n = turn.length()
        if n > 1e-5:
            q.setFromAxisAngleRad(n * w, turn / n)
        p["hp"] = Vec3(p["hp"]) + hips * w
        p["drop"] = _clamp(p["drop"] + knees * w, -0.03, 0.75)
        p["pelvis"] = Vec3(*p["pelvis"]) + tilt * w
        for ch in ("rD", "rU", "eR"):
            p[ch] = q.xform(Vec3(p[ch]))
        p["hR"] = SHOULDER + q.xform(Vec3(p["hR"]) - SHOULDER) + stretch * w

    def _solve(self, p, want):
        """Correction that brings the racket head of pose p to `want` (body space).  The arm swings there together
        with the racket and stretches or bends, knees and hips give a little, and what the arm cannot reach is
        left to the hips and to leaning over."""
        d = want - self._head_at(p)
        hp0, drop0, pel0, hand0 = Vec3(p["hp"]), p["drop"], Vec3(*p["pelvis"]), Vec3(p["hR"]) - SHOULDER
        lean, turned = Vec3(0, 0, 0), Quat()
        side = Vec3(0.2 * d.x, 0.2 * d.y, 0)
        down = -0.25 * d.z
        turn = MAX_TURN
        for _ in range(7):
            m = side.length()
            if m > HIP_SHIFT:
                side *= HIP_SHIFT / m
            p["hp"] = hp0 + side
            p["drop"] = _clamp(drop0 + down, min(drop0, -0.03), max(drop0, 0.62))
            down = p["drop"] - drop0
            head = self._head_at(p)
            if (want - head).lengthSquared() < 1.6e-5:
                break
            # both seen from the shoulder, in chest space
            at = self.chest.getRelativePoint(self.root, head) - SHOULDER
            to = self.chest.getRelativePoint(self.root, want) - SHOULDER
            hand = Vec3(p["hR"]) - SHOULDER
            axis = at.cross(to)
            ang = min(turn, math.atan2(axis.length(), at.dot(to)))
            if ang > 1e-3 and axis.normalize():
                turn -= ang
                q = Quat()
                q.setFromAxisAngleRad(ang, axis)
                turned = turned * q
                at, hand = q.xform(at), q.xform(hand)
                p["rD"], p["rU"] = q.xform(Vec3(p["rD"])), q.xform(Vec3(p["rU"]))
            hand += to - at
            n = hand.length()
            if n > ARM:
                over = self.root.getRelativeVector(self.chest, hand * (1.0 - ARM / n))
                hand *= ARM / n
                side += Vec3(over.x, over.y, 0) * 0.7
                down -= over.z * 0.8
                old = Vec3(lean)
                lean += Vec3(over.x, over.y, 0) * 45.0
                m = lean.length()
                if m > LEAN:
                    lean *= LEAN / m
                a = math.radians(pel0.x)
                fwd, right = old.y - lean.y, lean.x - old.x
                p["pelvis"] = Vec3(*p["pelvis"]) + Vec3(0, fwd * math.cos(a) + right * math.sin(a),
                                                        right * math.cos(a) - fwd * math.sin(a))
            elif n < 0.10:
                hand *= 0.10 / max(1e-4, n)
            p["hR"] = SHOULDER + hand
        ang, axis = turned.getAngleRad(), turned.getAxis()
        if ang > math.pi:
            ang -= 2.0 * math.pi
        return (Vec3(p["hp"]) - hp0, p["drop"] - drop0, Vec3(*p["pelvis"]) - pel0,
                _norm(axis) * ang if abs(ang) > 1e-5 else Vec3(0, 0, 0),
                Vec3(p["hR"]) - SHOULDER - turned.xform(hand0))

    @staticmethod
    def _torso_quat(p):
        q = Quat()
        for k in ("chest", "spine", "pelvis"):
            r = Quat()
            r.setHpr(Vec3(*p[k]))
            q = q * r
        return q

    # ------------------------------------------------------------ layer 5: gaze
    def _gaze(self, p, dt, free):
        ty = tp = None
        name = self.clip.name if self.clip else ""
        if self.look_target is not None and not free and name not in EMOTES:
            lt = self.root.getRelativePoint(self.root.getParent(), self.look_target)
            hz = 1.62 - p["drop"] + self.jump_h
            yaw = math.degrees(math.atan2(-lt.x, lt.y))
            pit = math.degrees(math.atan2(lt.z - hz, max(0.35, math.hypot(lt.x, lt.y))))
            body_h = p["pelvis"][0] + p["spine"][0] + p["chest"][0]
            body_p = p["pelvis"][1] + p["spine"][1] + p["chest"][1]
            ty = _clamp((yaw - body_h + 180.0) % 360.0 - 180.0, -72.0, 72.0)
            tp = _clamp(pit - body_p * math.cos(math.radians(ty)), -38.0, 46.0)
        cur = p["head"]
        w = 0.0 if ty is None else 0.86
        goal = (cur[0] * (1 - w) + (ty or 0.0) * w, cur[1] * (1 - w) + (tp or 0.0) * w)
        r = min(1.0, dt * 13.0) if dt > 0.0 else 0.0
        if dt > 0.0:
            self._head[0] += (goal[0] - self._head[0]) * r
            self._head[1] += (goal[1] - self._head[1]) * r
        p["head"] = Vec3(self._head[0], self._head[1], cur[2])

    def _hold_tension(self, p):
        """Coiled breathing while a swing is held (charging a smash, waiting to serve)."""
        if not (self.clip and self.holding and self.hold_timer > 0.0):
            return
        ht = self.hold_timer
        if self.clip.name in SERVES:
            br = math.sin(ht * 2.3)
            p["chest"] = Vec3(*p["chest"]) + Vec3(0.0, 1.0 * br, 0.0)
            p["hR"] = Vec3(p["hR"]) + Vec3(0.0, 0.0, 0.005 * br)
            return
        ramp = min(1.0, ht / 0.6)
        pulse = math.sin(ht * 6.0)
        p["drop"] = p["drop"] + 0.035 * ramp + 0.004 * pulse
        p["pelvis"] = Vec3(*p["pelvis"]) + Vec3(-7.0 * ramp, 0, 0)
        p["chest"] = Vec3(*p["chest"]) + Vec3(-6.0 * ramp, 2.5 * ramp + 0.8 * pulse, 0.0)
        p["hR"] = Vec3(p["hR"]) + Vec3(0.0, -0.03 * ramp, 0.006 * pulse)

    # ------------------------------------------------------------ layer 6: IK
    def _swivel(self, joint, reach, pole):
        """Elbow (or knee) direction around the shoulder-hand axis.  Between two poses the arm may pass right through
        its pole, where the elbow would flip over in one frame: it swivels at a human rate instead."""
        axis = _norm(reach)
        want = pole - axis * pole.dot(axis)
        far = want.length() / max(1e-6, pole.length())
        want = _norm(want)
        old = self._swing_dir.get(joint)
        if old is not None and self._pose_dt > 0.0:
            old = old - axis * old.dot(axis)
            if old.lengthSquared() > 1e-4:
                old.normalize()
                a = math.atan2(axis.dot(old.cross(want)), old.dot(want))
                lim = SWIVEL * self._pose_dt * min(1.0, 4.0 * far)
                if abs(a) > lim:
                    a = math.copysign(lim, a)
                    want = old * math.cos(a) + axis.cross(old) * math.sin(a)
        self._swing_dir[joint] = want
        return want

    def apply_pose(self, p):
        self._upper(p)
        self.wr["L"].setHpr(0, 15, 0)
        self._legs(p)

    def _upper(self, p, swivel=True):
        """Hips, trunk, arms and racket.  swivel=False: only to find out where the racket head goes."""
        jump = p["jump"] + self._clip_jump() + (self._air[0] if self._air else 0.0)
        self.jump_h = jump
        hp = Vec3(p["hp"])
        self.hips.setPos(hp.x, hp.y, HIP_H - p["drop"] + jump)
        self.hips.setHpr(*tuple(p["pelvis"]))
        self.spine.setHpr(*tuple(p["spine"]))
        self.chest.setHpr(*tuple(p["chest"]))
        self.head.setHpr(*tuple(p["head"]))
        # arms
        for side in ("R", "L") if swivel else ("R",):
            s = self.sh[side]
            start, hand, pole = s.getPos(), Vec3(p["h" + side]), Vec3(p["e" + side])
            q, ang, _ = two_bone(start, hand, self._swivel(side, hand - start, pole) if swivel else pole, UPPER, FORE)
            s.setQuat(q)
            self.el[side].setHpr(0, ang, 0)
        # racket wrist orientation (chest space)
        z = -_norm(p["rD"])
        U = Vec3(p["rU"])
        y = U - z * U.dot(z)
        if y.lengthSquared() < 1e-6:
            y = Vec3(1, 0, 0) - z * z.x
        y = _norm(y)
        x = _norm(y.cross(z))
        y = z.cross(x)
        q = basis_quat(x, y, z)
        self.wr["R"].setQuat(self.chest, self._turn_racket(q) if swivel else q)

    def _turn_racket(self, want):
        """Blending two opposite racket directions passes through zero, where the racket would flip over in one
        frame: outside the whip it turns at a limited rate."""
        old, c = self._racket_q, self.clip
        whip = c is not None and -0.06 < self.clip_t - c.contact < 0.10
        if old is not None and self._pose_dt > 0.0 and not whip:
            dot = old.dot(want)
            if dot < 0.0:
                want, dot = want * -1.0, -dot
            ang = 2.0 * math.acos(min(1.0, dot))
            lim = RACKET_TURN * self._pose_dt
            if ang > lim:
                k = lim / ang
                s = math.sin(0.5 * ang)
                want = old * (math.sin(0.5 * ang * (1.0 - k)) / s) + want * (math.sin(0.5 * ang * k) / s)
                want.normalize()
        self._racket_q = Quat(want)
        return want

    def _legs(self, p):
        root = self.root
        world = root.getParent()
        heading = root.getH()
        fw = self.feet
        if not fw.ready:
            rp = root.getPos(); rp.z = 0.0
            fw.reset(rp, heading, self._wants)
        reach = (THIGH + SHIN) * 0.990
        prone = _c01((p["drop"] - 0.42) / 0.25)        # horizontal dive: knees down, toes drag
        for side, sx in (("R", 1), ("L", -1)):
            f = fw.feet[side]
            tgt_root = root.getRelativePoint(world, Vec3(f.pos.x, f.pos.y, 0))
            heel = max(f.heel, self._heel[side])
            tgt_root.z = ANKLE_H + f.z + heel
            yaw = f.yaw - heading
            th = self.thigh[side]
            start_root = root.getRelativePoint(self.hips, th.getPos())
            # rise onto the toes when the foot is out of reach (no knee snap, no sliding)
            dd = tgt_root - start_root
            if dd.length() > reach:
                horiz = min(reach * 0.98, math.hypot(dd.x, dd.y))
                need_z = math.sqrt(max(0.0, reach * reach - horiz * horiz))
                raise_z = _clamp((-dd.z) - need_z, 0.0, 0.13)
                heel += raise_z
                tgt_root.z += raise_z
            yr = math.radians(yaw)
            fwd = Vec3(-math.sin(yr), math.cos(yr), 0)
            horiz_d = math.hypot(dd.x, dd.y)
            behind = _c01((horiz_d - 0.35) / 0.30) * prone
            # knees track between the toes and the pelvis direction
            py = math.radians(p["pelvis"][0])
            kn = _norm(fwd * 0.6 + Vec3(-math.sin(py), math.cos(py), 0) * 0.4)
            pole_root = (kn + Vec3(sx * 0.10, 0, 0.15 * prone)) * (1.0 - behind) + Vec3(sx * 0.35, 0, -0.30) * behind
            pole = self.hips.getRelativeVector(root, pole_root)
            start = th.getPos()
            tgt = self.hips.getRelativePoint(root, tgt_root)
            q, ang, kn_h = two_bone(start, tgt, pole, THIGH, SHIN)
            if root.getRelativePoint(self.hips, kn_h).z < 0.08:
                pole = self.hips.getRelativeVector(root, fwd + Vec3(sx * 0.25, 0.0, 1.2))
                q, ang, _ = two_bone(start, tgt, pole, THIGH, SHIN)
            if prone > 0.0 or (p["drop"] > 0.2 and "leg" + side in self._swing_dir):   # dive: knees never flip
                q, ang, _ = two_bone(start, tgt, self._swivel("leg" + side, tgt - start, pole), THIGH, SHIN)
            else:
                self._swing_dir.pop("leg" + side, None)
            th.setQuat(q)
            self.shin[side].setHpr(0, ang, 0)
            toe = f.pitch * (1.0 - prone) - min(42.0, heel * 400.0) - 122.0 * behind
            self.foot[side].setHpr(root, Vec3(yaw, toe, 0))


# ====================================================================== helpers for the game
_CONTACT_CACHE = None


def measure_contact_offsets():
    """Sweet-spot position (root space, standing height) of every stroke clip at its contact time, so
    the game knows where the racket meets the shuttle, e.g. clear ~ (0.2, 0.3, 2.6).  A jump adds the
    athlete's height on top.  Pure scene-graph math, cached; returns a copy."""
    global _CONTACT_CACHE
    if _CONTACT_CACHE is None:
        tmp = NodePath("contact_probe")
        c = Character(tmp, "probe", (1, 1, 1, 1), (0, 0, 0, 1), light=True)
        out = {}
        for name, clip in CLIPS.items():
            if clip.contact >= clip.length:
                continue
            pose_ = sample_clip(clip, clip.contact)
            c.apply_pose(pose_)
            out[name] = Vec3(c.sweet.getPos(c.root))
        tmp.removeNode()
        _CONTACT_CACHE = out
    return {k: Vec3(v) for k, v in _CONTACT_CACHE.items()}
