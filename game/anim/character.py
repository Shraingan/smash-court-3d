"""Character = body + animation: stroke clips, anticipation stance and footwork layered every frame."""
import math
from panda3d.core import NodePath, Vec3
from ..models.player import PlayerBody
from .clips import CLIPS, _smooth, blend, sample_clip
from .poses import READY
from .skeleton import ANKLE_H, FORE, HIP_H, SHIN, THIGH, UPPER, _norm, basis_quat, two_bone
from .stances import CARRY, PREP


class Character(PlayerBody):
    BLEND_IN = 0.09

    def __init__(self, *args, **kw):
        PlayerBody.__init__(self, *args, **kw)
        self.facing = 0.0
        self.vel = Vec3(0, 0, 0)
        self.phase = 0.0
        self.clip = None
        self.clip_t = 0.0
        self.clip_speed = 1.0
        self.holding = False
        self.hold_timer = 0.0
        self.look_target = None
        self.jump_h = 0.0
        self._blend_t = 1.0
        self._blend_len = self.BLEND_IN
        self._from = None
        self._last_clip = None
        self._loco_dir = Vec3(0, 1, 0)
        self._anim = dict(READY)
        self._loco_k = 0.0
        self._idle_t = 0.0
        self._idle_w = 0.0
        self._clip_damp = 1.0
        self._prev_lv = Vec3(0, 0, 0)
        self._acc_lv = Vec3(0, 0, 0)
        self._prev_speed = 0.0
        self._decel_k = 0.0
        self._head_yaw = 0.0
        self._head_pit = 0.0
        self._foot_pitch = {"R": 0.0, "L": 0.0}
        self.pose = dict(READY)
        self._ready = 0.6
        self._ready_tgt = 0.6
        self._prep_tgt = (None, 0.0)
        self._prep_w = {k: 0.0 for k in PREP}
        self._split_t = None
        self.apply_pose(self.pose)

    # ------------------------------------------------------------ animation API
    def play(self, name, speed=1.0, hold=False):
        """Start clip `name`.  With hold=True the swing pauses in its loaded position
        (Clip.hold_at) until release() is called."""
        self._from = dict(self._anim)
        self._blend_t = 0.0
        self.clip = CLIPS[name]
        self._blend_len = self.clip.blend_in
        self.clip_t = 0.0
        self.clip_speed = speed
        self.holding = hold
        self.hold_timer = 0.0

    def release(self):
        """Continue a held swing through contact without jarring snaps."""
        if self.clip:
            self.holding = False
            if self.clip.name == "jump_smash" or (self.clip.contact - self.clip.hold_at) > 0.12:
                return
            if self.clip_t < self.clip.hold_at:
                if self.clip.hold_at - self.clip_t > 0.04:
                    self._from = dict(self._anim)
                    self._blend_t = 0.0
                    self._blend_len = 0.055
                self.clip_t = self.clip.hold_at

    # ---- anticipation API (driven by the game every frame)
    def set_readiness(self, r):
        """0 = relaxed carry between shots, 1 = athletic ready stance."""
        self._ready_tgt = max(0.0, min(1.0, r))

    def set_prep(self, kind, w=1.0):
        """Pre-set the racket for the incoming shot: kind in PREP (oh, bh_oh, fh, bh, fh_low, bh_low) or None."""
        self._prep_tgt = (kind if kind in PREP else None, max(0.0, min(1.0, w)))

    def split_step(self):
        """Small unweighting hop as the opponent strikes."""
        if self.clip is None and (self._split_t is None or self._split_t > 0.25):
            self._split_t = 0.0

    def _stance(self, dt):
        """Pose used whenever no stroke clip is playing."""
        if dt > 0.0:
            rate = 8.0 if self._ready_tgt > self._ready else 6.0
            self._ready += (self._ready_tgt - self._ready) * min(1.0, dt * rate)
            kind, wt = self._prep_tgt
            for k in self._prep_w:
                tgt = wt if k == kind else 0.0
                r = 6.5 if tgt > self._prep_w[k] else 8.0
                self._prep_w[k] += (tgt - self._prep_w[k]) * min(1.0, dt * r)
        p = blend(CARRY, READY, _smooth(self._ready))
        for k, w in self._prep_w.items():
            if w > 0.01:
                p = blend(p, PREP[k], _smooth(min(1.0, w)))
        if self._split_t is not None:
            if dt > 0.0:
                self._split_t += dt
            t = self._split_t
            if t >= 0.34:
                self._split_t = None
            else:
                p = dict(p)
                if t < 0.15:                       # unweight: small hop
                    p["jump"] = p["jump"] + 0.055 * math.sin(math.pi * t / 0.15)
                    p["drop"] = p["drop"] - 0.02 * math.sin(math.pi * t / 0.15)
                else:                              # land wide and loaded
                    f = (t - 0.15) / 0.19
                    p["drop"] = p["drop"] + 0.065 * math.sin(math.pi * f)
                wide = 0.05 * math.sin(math.pi * min(1.0, t / 0.34))
                p["fR"] = Vec3(p["fR"]) + Vec3(wide, 0, 0)
                p["fL"] = Vec3(p["fL"]) - Vec3(wide, 0, 0)
        return p

    @property
    def busy(self):
        return self.clip is not None and self.clip_t < self.clip.length - 0.15

    def racket_pos(self):
        return self.sweet.getPos(self.root.getParent())

    def _apply_idle(self, p, dt):
        """Live idle breathing, ~1.6 Hz athletic knee-spring bounce, subtle weight sway & poised racket."""
        target_w = 1.0 if self.clip is None else 0.0
        if dt > 0.0:
            self._idle_t += dt
            rate = 6.5 if target_w > self._idle_w else 12.0
            self._idle_w += (target_w - self._idle_w) * min(1.0, dt * rate)
        w = self._idle_w
        if w < 0.002:
            return
        t = self._idle_t
        stand_w = max(0.0, 1.0 - self._loco_k * 1.25) * w
        br = math.sin(t * 2.4)                         # ~0.38 Hz deep athletic breathing
        bn = math.sin(t * 2.0 * math.pi * 1.6) * (0.25 + 0.75 * self._ready)   # knee-spring only when alert
        sw = math.sin(t * 3.8)                         # gentle weight sway
        sw2 = math.cos(t * 3.8)
        # subtle chest/torso breathing (stays faintly alive even while walking/shuffling)
        ch = Vec3(*p["chest"])
        sp = Vec3(*p["spine"])
        pel = Vec3(*p["pelvis"])
        hd = Vec3(*p["head"])
        ch += Vec3(0.0, 1.5 * br * w, -0.85 * sw * stand_w)
        sp += Vec3(0.0, 0.7 * br * w, -0.35 * sw * stand_w)
        pel += Vec3(1.1 * sw * stand_w, -0.75 * bn * stand_w, 1.1 * sw * stand_w)
        hd += Vec3(-0.9 * sw * stand_w, -1.1 * br * w, 0.0)
        p["chest"] = ch; p["spine"] = sp; p["pelvis"] = pel; p["head"] = hd
        # athletic knee-spring bounce & subtle lateral weight transfer
        p["drop"] = p["drop"] + 0.013 * bn * stand_w
        p["hp"] = Vec3(p["hp"]) + Vec3(0.015 * sw * stand_w, 0.004 * bn * stand_w, 0.0)
        # natural poised racket & balance arm readiness float
        p["hR"] = Vec3(p["hR"]) + Vec3(0.012 * sw * stand_w, 0.009 * sw2 * stand_w,
                                       (0.007 * br * w - 0.006 * bn * stand_w))
        p["rD"] = Vec3(p["rD"]) + Vec3(0.036 * sw * stand_w, 0.024 * math.sin(t * 3.1) * stand_w, 0.0)
        p["hL"] = Vec3(p["hL"]) + Vec3(-0.009 * sw * stand_w, 0.006 * bn * stand_w,
                                       (0.006 * br * w - 0.005 * bn * stand_w))

    def _apply_hold_tension(self, p):
        """Coiled tension / charge breathing pulse while holding a swing (especially JS_COIL)."""
        if not (self.clip and self.holding and self.hold_timer > 0.0):
            return
        ht = self.hold_timer
        if self.clip.name == "jump_smash":
            ramp = min(1.0, ht / 0.85)
            pulse = math.sin(ht * 7.2)
            # deep grounded crouch tightens and breathes with coiled explosive energy (zero jump!)
            p["drop"] = p["drop"] + 0.024 * ramp + 0.008 * pulse
            pel = Vec3(*p["pelvis"]); ch = Vec3(*p["chest"]); sp = Vec3(*p["spine"])
            pel += Vec3(-4.0 * ramp, -2.5 * ramp - 0.8 * pulse, 0.0)
            sp += Vec3(-1.5 * ramp, -1.2 * ramp, 0.0)
            ch += Vec3(-3.5 * ramp, -1.8 * ramp + 1.1 * pulse, -1.2 * ramp)
            p["pelvis"] = pel; p["spine"] = sp; p["chest"] = ch
            p["hR"] = Vec3(p["hR"]) + Vec3(0.006 * pulse, -0.018 * ramp, 0.010 * pulse)
            p["hL"] = Vec3(p["hL"]) + Vec3(0.0, 0.012 * ramp, 0.010 * pulse)
        elif self.clip.name in ("serve_high", "serve_short"):
            br = math.sin(ht * 2.3)
            p["chest"] = Vec3(*p["chest"]) + Vec3(0.0, 1.0 * br, 0.0)
            p["hR"] = Vec3(p["hR"]) + Vec3(0.0, 0.0, 0.005 * br)
        else:
            ramp = min(1.0, ht / 0.75)
            pulse = math.sin(ht * 6.0)
            p["drop"] = p["drop"] + 0.010 * ramp + 0.004 * pulse
            p["chest"] = Vec3(*p["chest"]) + Vec3(-2.5 * ramp, 0.8 * pulse, 0.0)
            p["hR"] = Vec3(p["hR"]) + Vec3(0.0, -0.012 * ramp, 0.006 * pulse)

    def update(self, dt, world_vel):
        self.vel = Vec3(world_vel)
        h = math.radians(self.root.getH())
        ch, sh_ = math.cos(-h), math.sin(-h)
        lv = Vec3(world_vel.x * ch - world_vel.y * sh_, world_vel.x * sh_ + world_vel.y * ch, 0)
        speed = lv.length()
        self._blend_t += dt
        if self.clip is None and self._last_clip is not None:
            # clip was cleared from outside (e.g. rally reset): ease back to the ready stance
            self._from = dict(self._anim)
            self._blend_t = 0.0
            self._blend_len = 0.18
        if self.clip:
            cur = self.clip
            if self.holding:
                if self.clip_t < self.clip.hold_at:
                    self.clip_t = min(self.clip.hold_at, self.clip_t + dt * self.clip_speed)
                if self.clip_t >= self.clip.hold_at:
                    self.hold_timer += dt
            else:
                self.clip_t += dt * self.clip_speed
            if self.clip_t >= self.clip.length:
                self.clip = None
                if self._from is None:
                    self._from = sample_clip(cur, cur.length)
                    self._blend_t = 0.0
                    self._blend_len = 0.18
                anim = self._stance(dt)
            else:
                anim = sample_clip(self.clip, self.clip_t)
        else:
            anim = self._stance(dt)
        self._last_clip = self.clip
        if self._from is not None and self._blend_t < self._blend_len:
            anim = blend(self._from, anim, _smooth(self._blend_t / self._blend_len))
        else:
            self._from = None
        self._anim = anim
        p = dict(anim)
        self._apply_hold_tension(p)
        no_loco = self.clip is not None and self.clip.no_loco
        if no_loco:
            self._loco_k *= max(0.0, 1.0 - dt * 15.0)
            self._clip_damp *= max(0.0, 1.0 - dt * 15.0)
            self._decel_k *= max(0.0, 1.0 - dt * 12.0)
            self._foot_pitch["R"] *= max(0.0, 1.0 - dt * 15.0)
            self._foot_pitch["L"] *= max(0.0, 1.0 - dt * 15.0)
            self._prev_lv = lv
            self._prev_speed = speed
        else:
            self._locomotion(p, lv, speed, dt)
        self._apply_idle(p, dt)
        # head tracks target smoothly (no 1-frame snapping on state / visibility changes)
        tyaw, tpit = 0.0, 0.0
        if self.look_target is not None and not no_loco:
            lt = self.root.getRelativePoint(self.root.getParent(), self.look_target)
            yaw = math.degrees(math.atan2(-lt.x, max(0.3, lt.y)))
            pit = math.degrees(math.atan2(lt.z - 1.6, max(0.5, Vec3(lt.x, lt.y, 0).length())))
            wgt = 0.35 if self.clip else 0.62
            tyaw = max(-50.0, min(50.0, yaw)) * wgt
            tpit = max(-20.0, min(45.0, pit)) * 0.5
        if dt > 0.0:
            hr = min(1.0, dt * 10.5)
            self._head_yaw += (tyaw - self._head_yaw) * hr
            self._head_pit += (tpit - self._head_pit) * hr
        if abs(self._head_yaw) > 0.05 or abs(self._head_pit) > 0.05:
            p["head"] = Vec3(*p["head"]) + Vec3(self._head_yaw, self._head_pit, 0.0)
        self.pose = p
        self.apply_pose(p)

    def _locomotion(self, p, lv, speed, dt):
        """Layer a fluid athletic walk / run / shuffle cycle on top of the animated pose."""
        # smoothly damped transition into/out of clips:
        # NOTE: while holding serve stance before launch, keep full lower-body footsteps (no ice-skating!)
        serve_hold = self.clip is not None and self.clip.name in ("serve_high", "serve_short") and self.holding
        if self.clip is None:
            damp_tgt = 1.0
        elif serve_hold:
            damp_tgt = 0.92
        elif self.clip.name in ("cheer", "sad", "serve_high", "serve_short"):
            damp_tgt = 0.0
        elif self.clip.name == "jump_smash" and 0.06 <= self.clip_t <= 0.72:
            damp_tgt = 0.0
        else:
            damp_tgt = 0.52
        if dt > 0.0:
            drate = 13.0 if damp_tgt < self._clip_damp else 7.5
            self._clip_damp += (damp_tgt - self._clip_damp) * min(1.0, dt * drate)
            # local acceleration & braking deceleration cushioning
            raw_acc = (lv - self._prev_lv) / max(dt, 1e-3)
            raw_acc.x = max(-16.0, min(16.0, raw_acc.x))
            raw_acc.y = max(-16.0, min(16.0, raw_acc.y))
            self._acc_lv += (raw_acc - self._acc_lv) * min(1.0, dt * 8.0)
            decel_raw = max(0.0, self._prev_speed - speed) / max(dt, 1e-3)
            decel_tgt = min(1.0, decel_raw / 12.0) if self._prev_speed > 0.7 else 0.0
            self._decel_k += (decel_tgt - self._decel_k) * min(1.0, dt * (11.0 if decel_tgt > self._decel_k else 6.0))
            self._prev_lv = Vec3(lv)
            self._prev_speed = speed
        damp = self._clip_damp
        k_target = min(1.0, speed / 2.0) if speed > 0.08 else 0.0
        a = min(1.0, dt * (9.5 if k_target > self._loco_k else 7.5)) if dt > 0.0 else 0.0
        self._loco_k += (k_target - self._loco_k) * a
        k = self._loco_k
        # braking knee-bend cushioning applies smoothly even as speed reaches zero
        if self._decel_k > 0.01 and damp > 0.01:
            dk = self._decel_k * damp
            p["drop"] = p["drop"] + 0.048 * dk
            p["spine"] = Vec3(*p["spine"]) + Vec3(0.0, -2.2 * dk, 0.0)
            p["chest"] = Vec3(*p["chest"]) + Vec3(0.0, -1.8 * dk, 0.0)
        if k < 0.01 or damp < 0.01:
            if dt > 0.0:
                self._foot_pitch["R"] *= max(0.0, 1.0 - dt * 12.0)
                self._foot_pitch["L"] *= max(0.0, 1.0 - dt * 12.0)
            if k < 0.006:
                self.phase = 0.0
            return
        if speed > 0.14:
            want_dir = Vec3(lv) / speed
            if dt > 0.0:
                self._loco_dir += (want_dir - self._loco_dir) * min(1.0, dt * 11.5)
                if self._loco_dir.lengthSquared() > 1e-5:
                    self._loco_dir.normalize()
            else:
                self._loco_dir = want_dir
        d = self._loco_dir
        side = abs(d.x)
        # natural gait scaling: calm, full-stride walk at low speed -> athletic sprint at high speed
        run_f = max(0.0, min(1.0, (speed - 2.3) / 3.2))
        fwd_amp = (0.21 + 0.17 * run_f) * k * damp
        lat_amp = (0.12 + 0.055 * run_f) * k * damp
        amp = fwd_amp * (1.0 - side) + lat_amp * side
        freq = (1.32 + 0.72 * run_f + 0.28 * side) * (0.72 + 0.28 * k)
        freq = max(1.20, min(2.60, freq))
        self.phase += dt * freq * 2.0 * math.pi
        s0, c0 = math.sin(self.phase), math.cos(self.phase)
        # asymmetric natural stride sweep + smooth knee lift + heel-to-toe ankle articulation
        lift = ((0.088 + 0.052 * run_f) * (1.0 - side) + (0.062 + 0.022 * run_f) * side) * k * damp
        ankle_w = k * damp * (1.0 - 0.55 * side)
        for key, ph in (("R", self.phase), ("L", self.phase + math.pi)):
            sp_ = math.sin(ph)
            cp_ = math.cos(ph)
            sweep = sp_ + 0.11 * math.sin(2.0 * ph)
            swing = max(0.0, cp_)
            z_lift = (swing ** 0.85) * lift
            off = Vec3(d.x * amp * sweep, d.y * amp * sweep, z_lift)
            p["f" + key] = Vec3(p["f" + key]) + off
            # heel-strike dorsiflexion (+) as foot swings forward, toe push-off (-) behind body
            heel_up = max(0.0, sp_) * max(0.0, cp_ + 0.35) * 14.0
            toe_push = max(0.0, -sp_) * max(0.0, -cp_ + 0.45) * 21.0
            tgt_fp = (heel_up - toe_push) * ankle_w
            if dt > 0.0:
                self._foot_pitch[key] += (tgt_fp - self._foot_pitch[key]) * min(1.0, dt * 16.0)
            else:
                self._foot_pitch[key] = tgt_fp
        # smooth C2 double-frequency vertical bounce (zero V-cusp bobbing) + pelvic lateral weight shift
        bounce = 0.5 * (1.0 - math.cos(2.0 * self.phase - 0.35))
        p["drop"] = p["drop"] + (0.026 * bounce + 0.018 + 0.014 * run_f) * k * damp
        wshift = -0.024 * s0 * k * damp * (1.0 - 0.45 * side)
        p["hp"] = Vec3(p["hp"]) + Vec3(wshift, 0.008 * bounce * k * damp, 0.0)
        # moving back: open hips side-on (chasse to rear court); gentler during serve positioning
        back_w = 0.35 if serve_hold else 1.0
        back = max(0.0, min(1.0, (-d.y - 0.3) / 0.5)) * k * damp * back_w
        turn = -30.0 * back * (1.0 if d.x >= -0.3 else -0.6)
        # smooth forward/lateral acceleration tilt + rhythmic shoulder-hip counter-rotation
        lean_scale = 0.45 if serve_hold else 1.0
        lean_p = max(-14.0, min(12.0, -lv.y * 2.1 - self._acc_lv.y * 0.48)) * damp * lean_scale
        lean_r = max(-12.0, min(12.0, lv.x * 1.65 + self._acc_lv.x * 0.40)) * damp * lean_scale
        twist = (7.4 + 2.4 * run_f) * s0 * k * (1.0 - 0.62 * side) * damp * (0.45 if serve_hold else 1.0)
        hip_roll = -2.5 * s0 * k * damp * (1.0 - 0.4 * side)
        pel = Vec3(*p["pelvis"])
        pel += Vec3(turn + twist, lean_p * 0.52, lean_r * 0.50 + hip_roll)
        p["pelvis"] = pel
        p["yR"] = p["yR"] + turn * 1.15
        p["yL"] = p["yL"] + turn * 0.80
        sp = Vec3(*p["spine"])
        sp += Vec3(-twist * 0.45, lean_p * 0.25, lean_r * 0.22 - hip_roll * 0.45)
        p["spine"] = sp
        ch_ = Vec3(*p["chest"])
        ch_ += Vec3(-twist * 0.88, lean_p * 0.26, lean_r * 0.24 - hip_roll * 0.70)
        p["chest"] = ch_
        # head counter-stabilizes tilt smoothly so gaze stays steady
        p["head"] = Vec3(*p["head"]) + Vec3(twist * 0.32, -lean_p * 0.36, -lean_r * 0.28)
        # upper arms: keep steady when holding the shuttle in serve stance, swing fluidly during normal movement
        arm_w = 0.08 if serve_hold else 1.0
        # left arm swings naturally opposite to left leg (and balances outward on lateral shuffle)
        p["hL"] = Vec3(p["hL"]) + Vec3(-0.048 * d.x * k * damp * arm_w,
                                       (0.18 + 0.07 * run_f) * s0 * k * (1.0 - 0.52 * side) * damp * arm_w,
                                       (0.038 * bounce + 0.014 * run_f) * k * damp * arm_w)
        # organic racket-arm balance sway during free movement (stays poised in front, never stiff)
        free_arm = (1.0 if self.clip is None else 0.0) * k * damp
        if free_arm > 0.01:
            p["hR"] = Vec3(p["hR"]) + Vec3(-0.028 * d.x * free_arm - 0.020 * s0 * free_arm,
                                           -(0.056 + 0.028 * run_f) * s0 * (1.0 - 0.48 * side) * free_arm,
                                           0.024 * bounce * free_arm)
            p["rD"] = Vec3(p["rD"]) + Vec3(0.068 * d.x * free_arm - 0.052 * s0 * free_arm,
                                           0.055 * d.y * free_arm + 0.036 * c0 * free_arm,
                                           0.0)

    def apply_pose(self, p):
        jump = p["jump"]
        if self.clip and self.clip.jump:
            t0, t1, hh = self.clip.jump
            if t0 < self.clip_t < t1:
                f = (self.clip_t - t0) / (t1 - t0)
                jump = 4 * hh * f * (1 - f)
        self.jump_h = jump
        hp = Vec3(p["hp"])
        self.hips.setPos(hp.x, hp.y, HIP_H - p["drop"] + jump)
        self.hips.setHpr(*tuple(p["pelvis"]))
        self.spine.setHpr(*tuple(p["spine"]))
        self.chest.setHpr(*tuple(p["chest"]))
        self.head.setHpr(*tuple(p["head"]))
        # arms
        for side in ("R", "L"):
            s = self.sh[side]
            start = s.getPos()
            tgt = Vec3(p["h" + side])
            pole = Vec3(p["e" + side])
            q, ang, _ = two_bone(start, tgt, pole, UPPER, FORE)
            s.setQuat(q)
            self.el[side].setHpr(0, ang, 0)
        # racket wrist orientation (chest space)
        D = _norm(p["rD"])
        z = -D
        U = Vec3(p["rU"])
        y = U - z * U.dot(z)
        if y.lengthSquared() < 1e-6:
            y = Vec3(1, 0, 0) - z * z.x
        y = _norm(y)
        x = _norm(y.cross(z))
        y = z.cross(x)
        self.wr["R"].setQuat(self.chest, basis_quat(x, y, z))
        self.wr["L"].setHpr(0, 15, 0)
        # legs (targets in root space)
        reach = (THIGH + SHIN) * 0.985
        # smooth prone factor (0 upright -> 1 horizontal dive) so knees point downward and toes drag
        prone = max(0.0, min(1.0, (p["drop"] - 0.42) / 0.25))
        air_toe = min(18.0, max(0.0, jump - 0.05) * 40.0) * (1.0 - prone)
        for side, sx in (("R", 1), ("L", -1)):
            f = Vec3(p["f" + side])
            tgt_root = Vec3(sx * 0.15, 0, ANKLE_H + jump * 0.6) + f
            tgt_root.z = max(ANKLE_H + (jump * 0.4 if jump > 0 else 0), tgt_root.z)
            th = self.thigh[side]
            start_root = self.root.getRelativePoint(self.hips, th.getPos())
            # rise onto the toes when the foot is out of reach (no knee snap / sliding)
            heel = 0.0
            dd = tgt_root - start_root
            if dd.length() > reach:
                horiz = Vec3(dd.x, dd.y, 0).length()
                need_z = math.sqrt(max(0.0, reach * reach - horiz * horiz))
                raise_z = (-dd.z) - need_z
                heel = max(0.0, min(0.10, raise_z))
                tgt_root.z += heel
            yaw = p["y" + side]
            yr = math.radians(yaw)
            fwd = Vec3(-math.sin(yr), math.cos(yr), 0)
            tgt = self.hips.getRelativePoint(self.root, tgt_root)
            horiz_d = Vec3(dd.x, dd.y, 0).length()
            behind = max(0.0, min(1.0, (horiz_d - 0.35) / 0.30)) * prone
            pole_root = (fwd + Vec3(sx * 0.14, 0, 0.15 * prone)) * (1.0 - behind) + Vec3(sx * 0.35, 0, -0.30) * behind
            pole = self.hips.getRelativeVector(self.root, pole_root)
            start = th.getPos()
            q, ang, kn_h = two_bone(start, tgt, pole, THIGH, SHIN)
            if self.root.getRelativePoint(self.hips, kn_h).z < 0.08:
                pole = self.hips.getRelativeVector(self.root, fwd + Vec3(sx * 0.25, 0.0, 1.2))
                q, ang, _ = two_bone(start, tgt, pole, THIGH, SHIN)
            th.setQuat(q)
            self.shin[side].setHpr(0, ang, 0)
            lifted = tgt_root.z - ANKLE_H - heel - max(0.0, jump * 0.6)
            fp_ang = self._foot_pitch.get(side, 0.0) * (1.0 - prone)
            toe = fp_ang - min(35.0, heel * 420.0) - min(12.0, max(0.0, lifted) * 75.0) - air_toe - 122.0 * behind
            self.foot[side].setHpr(self.root, Vec3(yaw, toe, 0))

    # positions (world helpers)
    def pos(self):
        return self.root.getPos()


# ====================================================================== helpers for the game
_CONTACT_CACHE = None


def measure_contact_offsets():
    """For each stroke clip, pose a temporary character at clip.contact and return
    {clip_name: Vec3 sweet-spot position in the character's root space}. Used by the game to know where
    the racket meets the shuttle (e.g. clear ~ (0.2, 0.3, 2.6)).

    Works without a window (pure scene-graph math).  Includes the jump height for jump_smash.
    The result is cached; a copy is returned."""
    global _CONTACT_CACHE
    if _CONTACT_CACHE is None:
        tmp = NodePath("contact_probe")
        c = Character(tmp, "probe", (1, 1, 1, 1), (0, 0, 0, 1), light=True)
        out = {}
        for name, clip in CLIPS.items():
            if clip.contact >= clip.length:
                continue
            c.play(name)
            c._from = None
            c.clip_t = clip.contact
            c.update(0.0, Vec3(0, 0, 0))
            out[name] = Vec3(c.sweet.getPos(c.root))
        tmp.removeNode()
        _CONTACT_CACHE = out
    return {k: Vec3(v) for k, v in _CONTACT_CACHE.items()}
