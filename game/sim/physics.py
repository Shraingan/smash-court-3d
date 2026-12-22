"""Shuttlecock flight model (gravity + quadratic drag) and shot solvers."""
import math

G = 9.81
VT = 7.0            # terminal velocity of a feather shuttle (m/s)
KD = G / (VT * VT)
NET_H = 1.524
NET_POST_H = 1.55
HALF_L = 6.70        # baseline distance from net
HALF_W = 2.59        # singles sideline
HALF_W_D = 3.05      # doubles sideline (net posts)
SHORT_LINE = 1.98
SOLVE_DT = 1.0 / 120.0


def step(p, v, dt):
    x, y, z = p
    vx, vy, vz = v
    sp = math.sqrt(vx * vx + vy * vy + vz * vz)
    k = KD * sp
    ax, ay, az = -k * vx, -k * vy, -G - k * vz
    vx += ax * dt; vy += ay * dt; vz += az * dt
    return (x + vx * dt, y + vy * dt, z + vz * dt), (vx, vy, vz)


def simulate(p, v, dt=SOLVE_DT, tmax=6.0, floor=0.0):
    """Returns (path, net_z) where path = [(t, p, v)], net_z = height when crossing y=0 (or None)."""
    path = [(0.0, p, v)]
    t = 0.0
    net_z = None
    while t < tmax:
        np_, nv = step(p, v, dt)
        if net_z is None and (p[1] == 0 or (p[1] < 0) != (np_[1] < 0)):
            f = abs(p[1]) / max(1e-9, abs(np_[1] - p[1]))
            net_z = p[2] + (np_[2] - p[2]) * f
        t += dt
        p, v = np_, nv
        path.append((t, p, v))
        if p[2] <= floor:
            break
    return path, net_z


def _land(p0, v0):
    path, net_z = simulate(p0, v0)
    return path[-1][1], net_z, path[-1][0]


def _vel(dirx, diry, speed, elev):
    ce, se = math.cos(elev), math.sin(elev)
    return (dirx * speed * ce, diry * speed * ce, speed * se)


def _range_along(p0, end, dirx, diry):
    return (end[0] - p0[0]) * dirx + (end[1] - p0[1]) * diry


def solve_lob(p0, target, elev_deg, smin=2.0, smax=75.0):
    """Fixed launch elevation, bisection on speed so the shuttle lands at target (x, y)."""
    dx, dy = target[0] - p0[0], target[1] - p0[1]
    D = math.hypot(dx, dy)
    if D < 1e-3:
        return None
    ux, uy = dx / D, dy / D
    el = math.radians(elev_deg)
    lo, hi = smin, smax
    end, _, _ = _land(p0, _vel(ux, uy, hi, el))
    if _range_along(p0, end, ux, uy) < D:
        return _vel(ux, uy, hi, el)  # can't reach: max effort
    for _ in range(20):
        mid = (lo + hi) / 2
        end, _, _ = _land(p0, _vel(ux, uy, mid, el))
        if _range_along(p0, end, ux, uy) < D:
            lo = mid
        else:
            hi = mid
    return _vel(ux, uy, (lo + hi) / 2, el)


def solve_flat(p0, target, speed, emin=-40.0, emax=25.0):
    """Fixed speed, bisection on elevation (low trajectory branch)."""
    dx, dy = target[0] - p0[0], target[1] - p0[1]
    D = math.hypot(dx, dy)
    if D < 1e-3:
        return None
    ux, uy = dx / D, dy / D
    lo, hi = math.radians(emin), math.radians(emax)
    end, _, _ = _land(p0, _vel(ux, uy, speed, hi))
    if _range_along(p0, end, ux, uy) < D:
        return None
    end, _, _ = _land(p0, _vel(ux, uy, speed, lo))
    if _range_along(p0, end, ux, uy) > D:
        return _vel(ux, uy, speed, lo)
    for _ in range(18):
        mid = (lo + hi) / 2
        end, _, _ = _land(p0, _vel(ux, uy, speed, mid))
        if _range_along(p0, end, ux, uy) < D:
            lo = mid
        else:
            hi = mid
    return _vel(ux, uy, speed, (lo + hi) / 2)


def net_clear(p0, v0, margin=0.04):
    _, net_z, _ = _land(p0, v0)
    if net_z is None:
        return False, None
    return net_z > NET_H + margin, net_z


# shot table: kind -> (mode, param)
SHOTS = {
    "clear": ("lob", 36.0),
    "flat_clear": ("lob", 14.0),      # attacking clear: just above the reach of a standing opponent
    "lift": ("lob", 48.0),
    "push": ("lob", 20.0),
    "drop": ("lob", 6.0),
    "net": ("lob", 48.0),
    "block": ("lob", 30.0),
    "drive": ("flat", 19.0),
    "smash": ("flat", 55.0),
    "jump_smash": ("flat", 65.0),
    "serve_high": ("lob", 52.0),
    "serve_short": ("lob", 24.0),
    "dive_lift": ("lob", 56.0),
}


def _min_clear_elev(p0, ux, uy, speed, margin=0.06, emin=-40.0, emax=25.0):
    """Lowest launch elevation (rad) at this speed that still clears the net, or None."""
    lo, hi = math.radians(emin), math.radians(emax)
    if not net_clear(p0, _vel(ux, uy, speed, hi), margin)[0]:
        return None
    if net_clear(p0, _vel(ux, uy, speed, lo), margin)[0]:
        return lo
    for _ in range(18):
        mid = (lo + hi) / 2
        if net_clear(p0, _vel(ux, uy, speed, mid), margin)[0]:
            hi = mid
        else:
            lo = mid
    return hi


def solve_smash(p0, target, speed):
    """Pro-speed smash: keep the requested speed as long as possible.  Aim at the target; if the
    straight line would hit the net, use the flattest angle that clears it (lands deeper), and
    only give up speed when even that would fly long."""
    dx, dy = target[0] - p0[0], target[1] - p0[1]
    D = math.hypot(dx, dy)
    if D < 1e-3:
        return None
    ux, uy = dx / D, dy / D
    lim_x = max(HALF_W - 0.04, abs(target[0]) + 0.15)
    lim_y = max(HALF_L - 0.18, abs(target[1]) + 0.15)
    sp = speed
    for _ in range(12):
        v = solve_flat(p0, target, sp)
        if v is not None and net_clear(p0, v, 0.05)[0]:
            return v
        el = _min_clear_elev(p0, ux, uy, sp, margin=0.06)
        if el is not None:
            v = _vel(ux, uy, sp, el)
            end, nz, _ = _land(p0, v)
            if nz is not None and end[1] * p0[1] < 0 and abs(end[1]) <= lim_y and abs(end[0]) <= lim_x:
                return v
        sp *= 0.90
    return None


def solve_shot(kind, p0, target, speed=None):
    """Velocity for a shot; adjusts elevation/speed so it clears the net when possible."""
    mode, param = SHOTS[kind]
    if speed is not None and mode == "flat":
        param = speed
    if mode == "flat" and kind in ("smash", "jump_smash"):
        v = solve_smash(p0, target, param)
        if v is not None:
            return v
    if mode == "flat":
        sp = param
        for _ in range(5):
            v = solve_flat(p0, target, sp)
            if v is not None:
                ok, _ = net_clear(p0, v)
                if ok:
                    return v
            sp *= 0.85
        mode, param = "lob", 12.0
    el = param
    v = None
    for _ in range(9):
        v = solve_lob(p0, target, min(84.0, el))
        if v is not None:
            ok, _ = net_clear(p0, v, 0.05)
            if ok:
                return v
        if el >= 84.0:
            break
        el = min(84.0, el + 6.0)
    return v


def predict(p, v, dt=1.0 / 60.0, tmax=4.0):
    path, _ = simulate(p, v, dt, tmax)
    return path


def in_singles(x, y, side):
    """side = +1 for y>0 half, -1 for y<0 half. Lines are in."""
    if side * y < 0:
        return False
    return abs(x) <= HALF_W + 0.02 and abs(y) <= HALF_L + 0.02


def in_service_box(x, y, side, right_box):
    """right_box: the receiving player's right court (from that player's perspective)."""
    if side * y < SHORT_LINE - 0.02:
        return False
    if abs(y) > HALF_L + 0.02 or abs(x) > HALF_W + 0.02:
        return False
    # receiver facing -side*y direction: for side=+1 (facing -y) right is -x
    right_sign = -1 if side > 0 else 1
    want = right_sign if right_box else -right_sign
    return x * want >= -0.02


# ---------------------------------------------------------------- doubles
LONG_SERVICE_D = HALF_L - 0.76   # doubles long service line (5.94 m from the net)


def in_doubles(x, y, side):
    """Rally in/out for doubles (side lines at 3.05 m). Lines are in."""
    if side * y < 0:
        return False
    return abs(x) <= HALF_W_D + 0.02 and abs(y) <= HALF_L + 0.02


def in_service_box_doubles(x, y, side, right_box):
    """Doubles service court: short service line to the doubles long service line, out to the
    doubles side line. right_box = the receiver's right court (receiver's own perspective)."""
    if side * y < SHORT_LINE - 0.02:
        return False
    if abs(y) > LONG_SERVICE_D + 0.02 or abs(x) > HALF_W_D + 0.02:
        return False
    right_sign = -1 if side > 0 else 1
    want = right_sign if right_box else -right_sign
    return x * want >= -0.02
