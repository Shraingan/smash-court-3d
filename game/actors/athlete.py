"""State of one player on court, and of the shuttle."""
from panda3d.core import Vec3

from ..config import MAX_STAMINA
from ..models.shuttle import make_shuttle
from ..view import shaders as S


def new_stats():
    return dict(smash=0, smash_pts=0, errors=0, winners=0, dives=0, dive_saves=0, jumps=0)


class Shuttle:
    def __init__(self, render):
        self.np = make_shuttle()
        self.np.reparentTo(render)
        S.glossy(self.np, 30, 0.3)
        self.glow = None
        self.pos = Vec3(0, -3, 1)
        self.vel = Vec3(0, 0, 0)
        self.state = "held"      # held | flight | dead
        self.last = None         # team that played it last
        self.net_touch = False
        self.acc = 0.0

    def set(self, pos, vel):
        self.pos = Vec3(pos)
        self.vel = Vec3(vel)


class Athlete:
    """key: P (you), T (your partner), A / B (opponents).  side: -1 near half, +1 far half."""

    def __init__(self, key, char, side, team=None):
        self.key = key
        self.team = team or key
        self.char = char
        self.side = side
        self.heading = 0 if side < 0 else 180
        self.pos = Vec3(0, side * 3.4, 0)
        self.stats = new_stats()
        self.reset()
        self.stamina = MAX_STAMINA

    def reset(self):
        """Clear everything that belongs to a rally (not stamina or statistics)."""
        self.vel = Vec3(0, 0, 0)
        self.pending = None      # swing in progress, see actors/hitting.py
        self.intent = None       # human: shot key waiting for its moment, dict(kind, aim, t = seconds since the press, ..)
        self.dive = None         # dive in progress, see actors/diving.py
        self.dive_cd = 0.0
        self.sprinting = False
        self.jump = None         # None | "crouch" | "air"
        self.jump_t = 0.0
        self.jump_v0 = 0.0
        self.z = 0.0             # height of the feet above the floor
        self.vz = 0.0
        self.land_lag = 0.0

    @property
    def airborne(self):
        return self.jump == "air"

    def local_x(self, p):
        """x of point p relative to the body, positive = racket (right) side."""
        return (p.x - self.pos.x) * (1 if self.side < 0 else -1)

    def local(self, v):
        """World horizontal vector -> body frame (+y toward the net, +x racket side)."""
        s = 1 if self.side < 0 else -1
        return Vec3(v.x * s, v.y * s, v.z)
