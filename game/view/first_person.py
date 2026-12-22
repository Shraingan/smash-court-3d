"""First-person camera.

What matters in badminton is seeing three things at once: the shuttle, the opponent, and where you
stand on the court.  So the view is anchored to the court (looking over the net at the opponent) and
only turns as far as it must to keep the shuttle inside the frame -- like a player who keeps the head
fairly still and tracks with the eyes.  The body never turns the view, so W/A/S/D always mean the same
court directions.

The eye sits slightly above and behind the real head: the net tape does not hide the opponent, and the
own racket and the contact point in front of the body stay visible."""
import math

from panda3d.core import BitMask32, Vec3

from .camera import _kick, _shake

EYE_BACK = 0.42              # m behind the head
EYE_UP = 0.56                # m above the head joint
FOV = 82.0                   # horizontal; close to human focus so distances look right
FOV_HIGH = 92.0              # when a clear goes up
YAW_KEEP = 25.0              # the shuttle may wander this far from the centre before the view turns
PITCH_KEEP_UP = 21.0
PITCH_KEEP_DOWN = 24.0
YAW_MAX = 38.0
PITCH_MIN, PITCH_MAX = -27.0, 36.0
DIM = (0.30, 0.30, 0.38, 1)  # crowd and hall step back so shuttle and players stand out

RIM = {"A": (0.35, 0.62, 1.0), "P": (0.75, 0.40, 0.35)}


def _clamp(v, a, b):
    return a if v < a else (b if v > b else v)


class _Follow:
    """Critically damped angle follower."""

    def __init__(self):
        self.x = self.v = 0.0

    def step(self, target, w, dt):
        n = max(1, int(math.ceil(dt * w / 0.4)))
        h = dt / n
        for _ in range(n):
            self.v += (w * w * (target - self.x) - 2.0 * w * self.v) * h
            self.x += self.v * h
        return self.x


class FirstPersonCamera:
    def __init__(self, game):
        self.g = game
        self.active = False
        self.eye = None
        self.yaw = _Follow()
        self.pitch = _Follow()
        self.fov = FOV
        self._hidden = None

    # ------------------------------------------------------------------ switching
    def enter(self):
        g = self.g
        if self._hidden is None:
            g.cam.node().setCameraMask(BitMask32.bit(1))
            try:
                g.sun.node().setCameraMask(BitMask32.bit(2))      # shadows still show the whole body
            except Exception:
                pass
            self._hidden = self._hidden_nodes()
        for n in self._hidden:
            n.hide(BitMask32.bit(1))
        g.camLens.setNearFar(0.08, 200)
        g.arena.set_dim(DIM)
        for a in g.athletes:
            if a is not g.player:            # a light edge keeps them readable against the dark hall
                a.char.root.setShaderInput("u_rim", RIM[a.team])
                a.char.root.setColorScale(1.30, 1.30, 1.30, 1)
        self.active = True
        self.eye = None
        self.fov = FOV
        self.yaw.x = self.yaw.v = self.pitch.v = 0.0
        self.pitch.x = -8.0

    def leave(self):
        if not self.active:
            return
        for n in self._hidden:
            n.show(BitMask32.bit(1))
        self.g.arena.set_dim(None)
        for a in (self.g.mate, self.g.ai, self.g.ai2):
            a.char.root.clearColorScale()
            a.char.root.setShaderInput("u_rim", (0.0, 0.0, 0.0))
        self.active = False

    def _hidden_nodes(self):
        """Own head, neck, torso, pelvis and upper arms are not drawn; forearms, racket and legs are."""
        c = self.g.player.char
        joints = {n.node() for n in (c.hips, c.spine, c.chest, c.neck, c.head)}
        for d in (c.thigh, c.shin, c.foot, c.sh, c.el, c.wr):
            joints.update(n.node() for n in d.values())
        hide = [c.head]
        for j in (c.hips, c.spine, c.chest, c.neck, c.sh["R"], c.sh["L"], c.el["L"], c.wr["L"], c.thigh["R"], c.thigh["L"]):
            hide += [ch for ch in j.getChildren() if ch.node() not in joints and ch != c.held]
        return hide

    # ------------------------------------------------------------------ framing
    def _angles(self, p):
        d = p - self.eye
        return (math.degrees(math.atan2(-d.x, max(0.05, d.y))),
                math.degrees(math.atan2(d.z, max(0.05, math.hypot(d.x, d.y)))))

    def _opponent(self):
        """The opponent who matters now: whoever will play the shuttle."""
        g = self.g
        opps = [a for a in g.athletes if a.team == "A"]
        if g.state == "serve":
            return g.server_ath if g.match.server == "A" else g.receiver
        land = g.predicted_land if g.predicted_land is not None and g.shuttle.last == "P" else g.shuttle.pos
        return min(opps, key=lambda o: (o.pos.x - land.x) ** 2 + (o.pos.y - land.y) ** 2)

    def update(self, rdt):
        g = self.g
        a = g.player
        head = a.char.head.getPos(g.render)
        eye = Vec3(a.pos.x + (head.x - a.pos.x) * 0.35, a.pos.y - EYE_BACK + (head.y - a.pos.y) * 0.25,
                   1.62 + (head.z - 1.62) * 0.75 + EYE_UP)
        if self.eye is None or (eye - self.eye).length() > 1.5:
            self.eye = Vec3(eye)
        k = min(1.0, rdt * 16.0)
        self.eye += Vec3((eye.x - self.eye.x) * k, (eye.y - self.eye.y) * k, (eye.z - self.eye.z) * k * 0.7)

        # anchor: the far court around the opponent
        opp = self._opponent()
        base_y, _ = self._angles(Vec3(opp.pos.x * 0.45, 3.4, 1.0))
        base_y *= 0.8
        base_p = -7.5
        want_y, want_p = base_y, base_p
        sh = g.shuttle
        edge = 0.0
        if sh.state == "flight" or (sh.state == "held" and g.server_ath is not a):
            sy, sp = self._angles(sh.pos + sh.vel * 0.05)
            want_y += _clamp(sy - base_y, -60.0, 60.0) * 0.16          # a hint of following
            want_p += _clamp(sp - base_p, -40.0, 60.0) * 0.10
            want_y += max(0.0, sy - want_y - YAW_KEEP) + min(0.0, sy - want_y + YAW_KEEP)
            want_p += max(0.0, sp - want_p - PITCH_KEEP_UP) + min(0.0, sp - want_p + PITCH_KEEP_DOWN)
            if sh.last == "P":                                         # own shot: eyes on the opponent
                want_p = min(want_p, 17.0)
            edge = max(abs(sy - self.yaw.x) / YAW_KEEP, abs(sp - self.pitch.x) / PITCH_KEEP_UP) - 1.0
        want_y = _clamp(want_y, -YAW_MAX, YAW_MAX)
        want_p = _clamp(want_p, PITCH_MIN, PITCH_MAX)
        w = 6.5 + 8.0 * _clamp(edge, 0.0, 1.0)
        yaw = self.yaw.step(want_y, w, rdt)
        pitch = self.pitch.step(want_p, w, rdt)
        want_fov = FOV + (FOV_HIGH - FOV) * _clamp((want_p - 2.0) / 22.0, 0.0, 1.0)
        self.fov += (want_fov - self.fov) * min(1.0, rdt * 5.0)
        j = _shake(g, rdt, 1.4)
        g.camLens.setFov(self.fov + _kick(g, rdt, 3.5))
        g.camera.setPos(self.eye)
        g.camera.setHpr(yaw + j.x, pitch + j.y, 0)
