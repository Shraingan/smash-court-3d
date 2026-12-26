"""Broadcast camera behind the player's half, and the slow orbit behind the menu."""
import math
import random

from panda3d.core import Vec3


def _shake(g, rdt, k):
    if g.shake <= 0:
        return Vec3(0, 0, 0)
    g.shake = max(0.0, g.shake - rdt)
    a = g.shake * k
    return Vec3(random.uniform(-a, a), random.uniform(-a, a), random.uniform(-a, a))


def _kick(g, rdt, amount):
    """Short FOV punch on a heavy smash."""
    g.fov_kick = max(0.0, g.fov_kick - rdt * 4.0)
    return -amount * math.sin(min(1.0, g.fov_kick) * math.pi)


def _each(v, k):
    return Vec3(v.x * k.x, v.y * k.y, v.z * k.z)


class ThirdPersonCamera:
    def __init__(self, game):
        self.g = game
        self.pos = Vec3(0, -13, 8)
        self.look = Vec3(0, 1.4, 0.9)
        self.fov = 60.0

    def enter(self):
        self.g.camLens.setNearFar(0.2, 200)

    def update(self, rdt):
        g = self.g
        sh = g.shuttle
        # pull back / tilt up while the shuttle is high so clears stay in view
        lift = min(5.0, max(0.0, (sh.pos.z if sh.state == "flight" else 0.0) - 3.2))
        px = g.player.pos.x
        k = min(1.0, rdt * 2.5)
        kx = min(1.0, rdt * 5.0)             # sideways it keeps up with the player: a late camera feels like slow legs
        k3 = Vec3(kx, k, k)
        self.pos += _each(Vec3(px * 0.30, -16.2 - lift * 0.25, 10.2 + lift * 0.15) - self.pos, k3)
        self.look += _each(Vec3(px * 0.2, 1.4, 0.9 + lift * 0.22) - self.look, k3)
        self.fov += (60.0 + lift * 2.4 - self.fov) * k
        g.camLens.setFov(self.fov + _kick(g, rdt, 4.0))
        g.camera.setPos(self.pos + _shake(g, rdt, 0.25))
        g.camera.lookAt(Vec3(self.look))


def menu_orbit(g):
    t = g.real_time * 0.08
    g.camLens.setFov(60.0)
    g.camera.setPos(math.sin(t) * 11.8, -math.cos(t) * 14.2, 6.0 + math.sin(t * 0.7) * 0.8)
    g.camera.lookAt(0, 0, 0.8)
