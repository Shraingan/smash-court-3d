"""Procedural badminton footwork: every step is planned, planted and pushed off.

A foot is either PLANTED (locked to one spot of the court, so it never slides) or SWINGING to a
landing spot predicted from the body's velocity.  Which foot lifts, when and where it lands
follows from speed and direction relative to the hips:

  * standing     feet take small adjusting steps toward the pose's stance (ready stance, side-on
                 stance of an overhead, the wide base after a split step ...)
  * chasse       slow / medium sideways or side-on backward moves: the leading foot reaches out, the
                 trailing one closes up to it, feet never cross
  * run / cross  faster moves: alternating steps on a narrow track under the hips, with push-off
                 from the toes and a real flight phase; sideways this becomes the cross-over step
  * lunge        strokes near the net: the racket foot is timed to land just before contact

All positions are world space.  Character.update() feeds it and turns the result into leg IK."""
import math
from panda3d.core import Vec3

STANCE_X = 0.15          # neutral half stance width used by the pose channels fR / fL
MAX_REACH = 0.66         # a planted foot further than this from the hips must step now


def _c01(x):
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def _ss(a, b, x):
    x = _c01((x - a) / (b - a))
    return x * x * (3.0 - 2.0 * x)


def _wrap(a):
    return (a + 180.0) % 360.0 - 180.0


def _curve(v, pts):
    if v <= pts[0][0]:
        return pts[0][1]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if v <= x1:
            return y0 + (y1 - y0) * (v - x0) / (x1 - x0)
    return pts[-1][1]


STEP_TIME = ((0.5, 0.33), (1.6, 0.285), (3.0, 0.245), (5.4, 0.222), (7.0, 0.205))   # s between footfalls
DUTY = ((1.2, 0.62), (2.6, 0.50), (4.0, 0.39), (5.4, 0.33), (7.0, 0.29))            # stance share of a cycle


class _Foot:
    __slots__ = ("sx", "pos", "yaw", "planted", "t", "dur", "p0", "y0", "p1", "y1", "lift", "land_t",
                 "heel", "heel0", "pitch", "z", "locked", "run")

    def __init__(self, sx):
        self.sx = sx
        self.pos = Vec3(0, 0, 0)
        self.yaw = 0.0
        self.planted = True
        self.t = 0.0
        self.dur = 0.2
        self.p0 = Vec3(0, 0, 0)
        self.y0 = 0.0
        self.p1 = Vec3(0, 0, 0)
        self.y1 = 0.0
        self.lift = 0.05
        self.land_t = -1.0
        self.heel = 0.0
        self.heel0 = 0.0         # heel height at toe-off
        self.pitch = 0.0
        self.z = 0.0
        self.locked = 0.0        # while > 0 the foot stays planted (lunge / landing)
        self.run = 0.0


class Footwork:
    def __init__(self):
        self.R = _Foot(1)
        self.L = _Foot(-1)
        self.feet = {"R": self.R, "L": self.L}
        self.time = 0.0
        self.landed = []         # footfalls of this frame: (key, speed)
        self.ready = False
        self._root = Vec3(0, 0, 0)
        self.stride = 0.0        # -1..1, right foot ahead of left foot along the hips
        self.sway = 0.0          # -1..1, weight over the left / right foot
        self.airborne = False

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _axes(yaw):
        a = math.radians(yaw)
        return Vec3(math.cos(a), math.sin(a), 0), Vec3(-math.sin(a), math.cos(a), 0)   # right, forward

    def _stance_target(self, f, root, heading, want):
        off, yaw = want
        rt, fw = self._axes(heading)
        return root + rt * off.x + fw * off.y, heading + yaw

    def reset(self, root, heading, wants):
        for k, f in self.feet.items():
            f.pos, f.yaw = self._stance_target(f, root, heading, wants[k])
            f.planted, f.heel, f.pitch, f.z, f.locked = True, 0.0, 0.0, 0.0, 0.0
            f.land_t = self.time
        self.ready = True
        self.airborne = False
        self._root = Vec3(root)

    def _lift(self, f, dur, target, yaw, height, run=0.0):
        f.planted = False
        f.t = 0.0
        f.dur = max(0.09, dur)
        f.p0 = Vec3(f.pos)
        f.y0 = f.yaw
        f.heel0 = f.heel
        f.p1 = Vec3(target)
        f.y1 = f.yaw + _wrap(yaw - f.yaw)
        f.lift = height
        f.run = run

    # ------------------------------------------------------------------ per frame
    def update(self, dt, root, heading, vel, hip_yaw, wants, clip_w=0.0, plant=None, air=None):
        """root/vel: world.  hip_yaw: pelvis turn relative to heading (deg).  wants: {key: (offset, yaw)}
        stance offsets in root space.  clip_w: 0..1 how much the current stroke dictates the feet.
        plant: (key, seconds) = this foot must be down in that time (lunge).  air: None on the ground,
        else {key: (offset, z, pitch)} leg targets of the jump layer."""
        self.landed = []
        if not self.ready or (root - self._root).length() > 0.6:
            self.reset(root, heading, wants)
        droot = root - self._root
        self._root = Vec3(root)
        if dt <= 0.0:
            return
        self.time += dt
        if air is not None:
            self._air(dt, root, droot, heading, wants, air)
            return
        if self.airborne:                     # touch-down: both feet take the floor where they are
            self.airborne = False
            for k, f in self.feet.items():
                f.planted, f.heel = True, 0.0
                f.land_t = self.time
                f.locked = 0.09
            self.landed.append(("J", 3.0))
        speed = vel.length()
        d = vel / speed if speed > 1e-4 else Vec3(0, 1, 0)
        hy = heading + hip_yaw
        rt, fw = self._axes(hy)
        align, lat = d.dot(fw), d.dot(rt)
        step = _curve(speed, STEP_TIME)
        duty = _curve(speed, DUTY)
        chasse = _ss(0.66, 0.86, abs(lat)) * (1.0 - _ss(2.7, 3.7, speed))
        half = min(0.42, speed * duty * step)        # stance travel ahead of / behind the hips
        moving = _ss(0.30, 0.95, speed) * (1.0 - 0.55 * clip_w * (1.0 - _ss(2.0, 4.5, speed)))
        run = _ss(0.9, 2.6, speed) * (1.0 - chasse)
        width = 0.15 + (0.055 - 0.15) * run * (0.35 + 0.65 * abs(align))
        if chasse > 0.5:
            step *= 0.72
        plan = {}
        for k, f in self.feet.items():
            lead = f.sx * lat > 0.0
            if chasse > 0.5:
                ahead, behind = (0.36, 0.02) if lead else (0.02, 0.36)
            else:
                ahead = behind = half
            off = rt * (f.sx * width)
            if abs(lat) > 0.55 and chasse <= 0.5:    # cross-over: the crossing leg passes in front
                off += fw * ((-0.03 if lead else 0.10) * _ss(0.55, 0.8, abs(lat)))
            plan[k] = (ahead, behind, off)
        # ---- advance swinging feet
        for k, f in self.feet.items():
            f.locked = max(0.0, f.locked - dt)
            stance, syaw = self._stance_target(f, root, heading, wants[k])
            ahead, behind, off = plan[k]
            if f.planted:
                continue
            f.t += dt
            rem = max(0.0, f.dur - f.t)
            go = root + vel * rem + d * ahead + off + (stance - root - rt * f.sx * STANCE_X) * (0.35 * clip_w)
            go_yaw = hy + (-9.0 if f.sx > 0 else 9.0) + _wrap(self._yaw_of(d) - hy) * 0.30 * run * max(0.0, align)
            st = stance + vel * rem
            tgt = st + (go - st) * moving
            tyaw = syaw + _wrap(go_yaw - syaw) * moving
            s = _c01(f.t / f.dur)
            # the landing spot firms up during the swing (no last-moment twitch)
            f.p1 += (tgt - f.p1) * min(1.0, dt * (30.0 if s < 0.7 else 12.0))
            f.y1 += _wrap(tyaw - f.y1) * min(1.0, dt * 14.0)
            e = s * s * (3.0 - 2.0 * s)
            e = e * 0.75 + s * 0.25
            f.pos = f.p0 + (f.p1 - f.p0) * e
            f.pos.z = 0.0
            f.yaw = f.y0 + (f.y1 - f.y0) * e
            f.z = f.lift * math.sin(math.pi * min(1.0, s ** 0.82))
            peel = _ss(0.0, 0.25, s)                 # the planted foot peels off over its toes, no jump
            toe_off = peel * (1.0 - _ss(0.18, 0.60, s))
            strike = _ss(0.62, 0.95, s)
            f.pitch = -(16.0 + 34.0 * f.run) * toe_off + strike * (13.0 if align > 0.3 else 2.0) * max(f.run, 0.4)
            f.heel = f.heel0 * (1.0 - peel)
            if s >= 1.0:
                f.planted = True
                f.land_t = self.time
                f.z = 0.0
                self.landed.append((k, speed))
        # ---- lunge / timed plant
        if plant is not None:
            f = self.feet[plant[0]]
            if f.planted and f.locked <= 0.0 and plant[1] < 0.24:
                stance, syaw = self._stance_target(f, root, heading, wants[plant[0]])
                self._lift(f, max(0.10, plant[1]), stance + vel * plant[1], syaw, 0.07)
                f.locked = plant[1] + 0.16
            elif not f.planted and f.t < f.dur:
                f.dur = max(f.t + 0.03, min(f.dur, f.t + max(0.03, plant[1])))
                f.locked = max(f.locked, 0.16)
        # ---- decide who lifts next
        R, L = self.R, self.L
        cand = []
        for k, f in self.feet.items():
            if not f.planted or f.locked > 0.0:
                continue
            o = L if f is R else R
            ahead, behind, off = plan[k]
            rel = f.pos - root
            stance, syaw = self._stance_target(f, root, heading, wants[k])
            if rel.length() > MAX_REACH:
                cand.append((9.0 + rel.length(), k, True))
                continue
            if moving > 0.35:
                back = -(rel - off).dot(d)
                since = self.time - o.land_t
                # both feet down and the body already going: start with the foot that is furthest behind
                start = o.planted and since > step * 0.9 and back > -0.25 * half
                if back >= behind or (start and o.planted):
                    if o.planted or duty < 0.5 or chasse > 0.5:
                        cand.append((back / max(0.05, behind) + (0.4 if f.sx * lat > 0 and start else 0.0), k, False))
            else:
                err = (stance - f.pos).length()
                yerr = abs(_wrap(syaw - f.yaw))
                if (err > 0.085 or yerr > 26.0) and o.planted and self.time - max(o.land_t, f.land_t) > 0.035:
                    cand.append((err + yerr / 300.0, k, False))
        if cand:
            cand.sort(reverse=True)
            _, k, urgent = cand[0]
            f = self.feet[k]
            o = L if f is R else R
            stance, syaw = self._stance_target(f, root, heading, wants[k])
            ahead, behind, off = plan[k]
            if moving > 0.35 or urgent:
                land_o = (self.time - o.land_t) if o.planted else -(o.dur - o.t)
                dur = max(0.12, min(0.33, step - land_o))
                if urgent:
                    dur = min(dur, 0.17)
                height = (0.045 + 0.02 * min(1.0, speed / 3.0)) * (1.0 - run) + (0.09 + 0.12 * max(0.0, align)) * run
                self._lift(f, dur, root + vel * dur + d * ahead + off, hy, height, run * (0.35 + 0.65 * max(0.0, align)))
            else:
                err = (stance - f.pos).length()
                self._lift(f, 0.13 + min(0.09, err * 0.22), stance, syaw, 0.030 + min(0.05, err * 0.14))
        # ---- planted feet roll onto the toes as the body leaves them behind
        for k, f in self.feet.items():
            if f.planted:
                ahead, behind, off = plan[k]
                back = -(f.pos - root - off).dot(d) if speed > 0.4 else 0.0
                x = _ss(0.25, 1.0, back / max(0.12, behind)) * moving
                f.heel += (0.085 * x - f.heel) * min(1.0, dt * 22.0)
                f.z *= max(0.0, 1.0 - dt * 40.0)
                f.pitch *= max(0.0, 1.0 - dt * 20.0)
        # ---- signals for the upper body
        span = max(0.24, 2.0 * half)
        st = max(-1.0, min(1.0, (R.pos - L.pos).dot(fw) / span)) * moving
        self.stride += (st - self.stride) * min(1.0, dt * 18.0)
        sw = 0.0
        if R.planted != L.planted:
            sw = 1.0 if R.planted else -1.0
        self.sway += (sw * (0.35 + 0.65 * moving) - self.sway) * min(1.0, dt * 11.0)

    @staticmethod
    def _yaw_of(d):
        return math.degrees(math.atan2(-d.x, d.y))

    def _air(self, dt, root, droot, heading, wants, air):
        """Feet hang from the body (jump, dive)."""
        self.airborne = True
        rt, fw = self._axes(heading)
        for k, f in self.feet.items():
            off, z, pitch = air[k]
            tgt = root + rt * off.x + fw * off.y
            a = min(1.0, dt * 19.0)
            f.planted = False
            f.t, f.dur = 1.0, 1.0
            f.pos += droot
            f.pos += (tgt - f.pos) * a
            f.pos.z = 0.0
            f.z += (z - f.z) * a
            f.pitch += (pitch - f.pitch) * a
            f.heel *= max(0.0, 1.0 - dt * 16.0)
            f.yaw += _wrap(heading + wants[k][1] - f.yaw) * min(1.0, dt * 9.0)
        self.stride *= max(0.0, 1.0 - dt * 8.0)
        self.sway *= max(0.0, 1.0 - dt * 8.0)
