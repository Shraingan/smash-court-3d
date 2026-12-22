"""Bone lengths and two-bone IK shared by the character rig and the pose library."""
import math
from panda3d.core import Vec3, Quat, Mat3


THIGH, SHIN = 0.425, 0.415
UPPER, FORE = 0.29, 0.25
HIP_H = 0.95
ANKLE_H = 0.085
SHOULDER = Vec3(0.178, 0, 0.20)      # right shoulder in chest space (left = mirrored)


def V(*a):
    return Vec3(*a)


def _norm(v):
    v = Vec3(v)
    if v.lengthSquared() < 1e-9:
        return Vec3(0, 0, 1)
    v.normalize()
    return v


def basis_quat(x, y, z):
    m = Mat3(x.x, x.y, x.z, y.x, y.y, y.z, z.x, z.y, z.z)
    q = Quat()
    q.setFromMatrix(m)
    return q


def two_bone(start, target, pole, l1, l2):
    """Return (upper_quat, lower_pitch_deg, elbow_pos) in the parent space of `start`.
    The bone hangs along local -Z; the lower bone bends about local X (positive P)."""
    d = target - start
    dist = d.length()
    dist = max(0.02, min(dist, (l1 + l2) * 0.999))
    dh = _norm(d)
    a = (l1 * l1 - l2 * l2 + dist * dist) / (2 * dist)
    h = math.sqrt(max(l1 * l1 - a * a, 0.0))
    pp = pole - dh * pole.dot(dh)
    if pp.lengthSquared() < 1e-8:
        pp = Vec3(0, 1, 0) - dh * dh.y
    pp = _norm(pp)
    elbow = start + dh * a + pp * h
    tgt = start + dh * dist
    z = _norm(-(elbow - start))
    w = tgt - elbow
    y = w - z * w.dot(z)
    if y.lengthSquared() < 1e-8:
        y = -pp
    y = _norm(y)
    x = _norm(y.cross(z))
    y = z.cross(x)
    q = basis_quat(x, y, z)
    lower_dir = _norm(tgt - elbow)
    cosang = max(-1.0, min(1.0, (-z).dot(lower_dir)))
    ang = math.degrees(math.acos(cosang))
    return q, ang, elbow
