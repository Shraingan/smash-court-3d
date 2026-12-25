"""UI part: tactical mini-map used by the first-person view."""
import math
from panda3d.core import TransparencyAttrib
from .theme import (
    BLUE_L, GOLD, MIST, NAVY, NAVY_D, NAVY_T, ORANGE, RED_L, TEAM, VOLT, WHITE, _clamp)
from .widgets import Box, Poly, _vgrad


class MinimapPart:
    def _build_minimap(self):
        h = self.hud
        tr = self.L['hud'].a['tr']
        # ---------------- first-person footwork arrow (bottom centre): which way to step, how far
        sg = self.L['hud'].a['bc'].attachNewNode('step_guide')
        sg.setPos(0, 0, 0.44)
        h['sg'] = sg
        self._glow(sg, 0, 0, 0.42, 0.42, (0, 0, 0, 0.34))
        arrow = sg.attachNewNode('sg_arrow')
        for off, col in ((0.010, (0.05, 0.05, 0.08, 0.85)), (0.0, (1, 1, 1, 1))):
            p = Poly(arrow, 7, name='sg_poly')
            p.set([(0.0, 0.112 + off), (0.060 + off, 0.034 - off * 0.4), (0.024 + off * 0.8, 0.034 - off * 0.4),
                   (0.024 + off * 0.8, -0.030 - off), (-0.024 - off * 0.8, -0.030 - off),
                   (-0.024 - off * 0.8, 0.034 - off * 0.4), (-0.060 - off, 0.034 - off * 0.4)], col)
            p.np.setTwoSided(True)
        h['sg_arrow'] = arrow
        dot = Poly(sg, 20, name='sg_dot')
        dot.set([(0.045 * math.cos(math.pi * i / 10), 0.045 * math.sin(math.pi * i / 10) + 0.02) for i in range(20)],
                (0.20, 0.86, 0.38, 0.95))
        dot.np.setTwoSided(True)
        h['sg_dot'] = dot.np
        h['sg_txt'] = self._text(sg, '', 0, -0.085, 0.040, fg=WHITE, align='center', center=True)
        self._fader('sg', sg)

        # ---------------- first-person tactical court minimap (right below AI stamina)
        mm = tr.attachNewNode('minimap')
        mm.setTransparency(TransparencyAttrib.MAlpha)
        h['mm'] = mm
        base = mm.attachNewNode('base')
        mx0, mx1 = -0.445, -0.074
        mz0, mz1 = -0.915, -0.172
        mh0 = mz1 - 0.056
        cz = (mh0 + mz1) * 0.5
        Box(base, mx0, mz0, mx1, mh0, _vgrad(NAVY_T, NAVY))
        Box(base, mx0, mh0, mx1, mz1, NAVY_D)
        Box(base, mx0, mh0, mx1, mh0 + 0.003, GOLD)
        # top-down lavender court (isotropic meters -> aspect2d)
        mcx = (mx0 + mx1) * 0.5
        mcz = -0.553
        msc = 0.0365
        h['mm_map'] = (mcx, mcz, msc)

        def _mr(wx0, wy0, wx1, wy1, col):
            Box(base, mcx + wx0 * msc, mcz + wy0 * msc, mcx + wx1 * msc, mcz + wy1 * msc, col)

        _mr(-4.25, -8.20, 4.25, 8.20, (0.13, 0.11, 0.19, 0.96))
        _mr(-3.90, -7.85, 3.90, 7.85, (0.30, 0.21, 0.46, 1.0))
        _mr(-3.05, -6.70, 3.05, 6.70, (0.49, 0.38, 0.69, 1.0))
        wcol = (0.97, 0.97, 1.0, 0.94)
        wdim = (0.95, 0.95, 1.0, 0.52)
        lt = 0.048   # half-thickness in world meters (~1.45e-3 aspect2d)
        # sidelines (doubles & singles)
        for sx in (-3.05, 3.05, -2.59, 2.59):
            _mr(sx - lt, -6.70, sx + lt, 6.70, wcol)
        # baselines & short service lines
        for sy in (-6.70, 6.70, -1.98, 1.98):
            _mr(-3.05, sy - lt, 3.05, sy + lt, wcol)
        # doubles long service lines
        for sy in (-5.94, 5.94):
            _mr(-3.05, sy - lt * 0.75, 3.05, sy + lt * 0.75, wdim)
        # center service lines
        _mr(-lt, 1.98, lt, 6.70, wcol)
        _mr(-lt, -6.70, lt, -1.98, wcol)
        # net bar + posts
        _mr(-3.24, -0.14, 3.24, 0.04, (0.04, 0.03, 0.08, 0.48))
        _mr(-3.22, -0.09, 3.22, 0.09, WHITE)
        for px in (-3.28, 3.28):
            _mr(px - 0.12, -0.16, px + 0.12, 0.16, (0.85, 0.87, 0.92, 1.0))
        for name, d in (('对手', 7.28), ('我方', -7.28)):
            self._label(base, name, mcx, mcz + d * msc, 0.017, (0.90, 0.86, 0.98, 0.85), 'center')
        self._label(base, '球场站位', mx0 + 0.022, cz, 0.027)
        # legend
        lx, lz = mx0 + 0.030, mz0 + 0.026
        for lcol, ltxt in ((TEAM['P'], '你'), (TEAM['A'], '对手'), (VOLT, '球')):
            Box(base, lx - 0.007, lz - 0.007, lx + 0.007, lz + 0.007, lcol)
            self._label(base, ltxt, lx + 0.014, lz, 0.021, MIST)
            lx += 0.024 + self._tw(ltxt, 0.021) + 0.024
        self._bake(base)
        h['mm_zone'] = self._text(mm, '中场', mx1 - 0.020, cz, 0.023, fg=GOLD, align='right', center=True)

        def _mm_disc(parent, r, col, segs=18):
            p = Poly(parent, segs, name='mmdisc')
            pts = [(r * math.cos(2.0 * math.pi * i / segs), r * math.sin(2.0 * math.pi * i / segs)) for i in range(segs)]
            p.set(pts, col)
            p.np.setTwoSided(True)
            return p

        mm_dyn = mm.attachNewNode('mm_dyn')
        # golden path connector from player -> incoming landing spot
        path_poly = Poly(mm_dyn, 4, name='mm_path')
        path_poly.set([(0, 0), (0, 0), (0, 0), (0, 0)], (1.0, 0.88, 0.24, 0.78))
        path_poly.np.setTwoSided(True)
        path_poly.np.hide()
        h['mm_path'] = path_poly
        # player FOV / gaze cone (rotates around +Z via setR(-gaze_deg))
        cone_np = mm_dyn.attachNewNode('mm_cone')
        cone = Poly(cone_np, 11, name='mm_fov')
        cone_r = 4.6 * msc
        cone_pts = [(0.0, 0.0)]
        cone_cols = [(1.0, 0.28, 0.34, 0.52)]
        for i in range(10):
            ang = math.radians(-43.0 + 86.0 * i / 9.0)
            cone_pts.append((cone_r * math.sin(ang), cone_r * math.cos(ang)))
            cone_cols.append((1.0, 0.92, 0.94, 0.12))
        cone.set(cone_pts, cone_cols)
        cone.np.setTwoSided(True)
        # tiny white nose pointer inside cone
        nose = Poly(cone_np, 3, name='mm_nose')
        nose.set([(0.0, 0.0265), (-0.0072, 0.0155), (0.0072, 0.0155)], WHITE)
        nose.np.setTwoSided(True)
        cone_np.hide()
        h['mm_cone'] = cone_np

        # incoming landing ring (pulsing amber)
        land_np = mm_dyn.attachNewNode('mm_land')
        _mm_disc(land_np, 0.0185, (1.0, 0.84, 0.08, 0.95))
        _mm_disc(land_np, 0.0115, (0.45, 0.34, 0.65, 0.90))
        land_np.hide()
        h['mm_land'] = land_np

        # aim target dot (cyan)
        aim_np = mm_dyn.attachNewNode('mm_aim')
        _mm_disc(aim_np, 0.0130, (0.20, 0.92, 1.0, 0.92))
        _mm_disc(aim_np, 0.0055, WHITE)
        aim_np.hide()
        h['mm_aim'] = aim_np

        # player & opponent markers
        mm_pl = {}
        for key, col, big in (('P', TEAM['P'], True), ('T', ORANGE, False), ('A', TEAM['A'], False), ('B', BLUE_L, False)):
            pn = mm_dyn.attachNewNode('mm_p_' + key)
            r0 = 0.0155 if big else 0.0135
            _mm_disc(pn, r0 + 0.0018, (0.05, 0.04, 0.09, 0.72))
            _mm_disc(pn, r0, WHITE)
            _mm_disc(pn, r0 - 0.0032, col)
            pn.hide()
            mm_pl[key] = pn
        h['mm_players'] = mm_pl

        # shuttlecock marker
        sh_np = mm_dyn.attachNewNode('mm_shuttle')
        _mm_disc(sh_np, 0.0102, (0.05, 0.04, 0.09, 0.78))
        _mm_disc(sh_np, 0.0074, (1.0, 0.96, 0.25, 1.0))
        sh_np.hide()
        h['mm_shuttle'] = sh_np

        self._fader('mm', mm)

    def set_step_guide(self, guide):
        """First-person footwork arrow: guide = (angle deg from the view direction, metres, in place, seconds
        to contact), or None."""
        h = self.hud
        if h is None:
            return
        if guide is None:
            h['sg_t'] = 0.0
            return
        ang, dist, ok, t = guide
        h['sg_t'] = 1.0
        if h['sg'].isStashed():
            h['sg'].unstash()
        col = (0.16, 0.80, 0.34, 1.0) if ok else ((0.95, 0.20, 0.16, 1.0) if t < 0.45 and dist > 1.0 else VOLT)
        h['sg_arrow'].setR(ang)
        h['sg_arrow'].setScale(0.86 + 0.22 * _clamp(dist / 3.0))
        h['sg_arrow'].setColorScale(*col)
        h['sg_arrow'].hide() if ok else h['sg_arrow'].show()
        h['sg_dot'].show() if ok else h['sg_dot'].hide()
        self._st(h['sg_txt'], '就位' if ok else '%.1f 米' % dist)
        self._sf(h['sg_txt'], (0.55, 1.0, 0.62, 1) if ok else WHITE)

    def set_minimap(self, visible, players=None, shuttle=None, landing=None, aim=None, gaze_deg=0.0):
        """Show/update the top-down court radar (auto-enabled in first-person view)."""
        if not visible:
            if self.hud is not None:
                self.hud['mm_t'] = 0.0
            return
        self._ensure_hud()
        h = self.hud
        mm = h['mm']
        h['mm_t'] = 1.0
        if mm.isStashed():
            mm.unstash()
        mcx, mcz, msc = h['mm_map']

        def _pos(wx, wy):
            cx = max(-4.10, min(4.10, float(wx)))
            cy = max(-8.00, min(8.00, float(wy)))
            return (mcx + cx * msc, mcz + cy * msc)

        seen = set()
        p_pos = None
        p_world = None
        for item in (players or ()):
            key, _side, wx, wy = item
            pn = h['mm_players'].get(key)
            if pn is None:
                continue
            x2, z2 = _pos(wx, wy)
            pn.setPos(x2, 0, z2)
            pn.show()
            seen.add(key)
            if key == 'P':
                p_pos = (x2, z2)
                p_world = (float(wx), float(wy))
        for key, pn in h['mm_players'].items():
            if key not in seen:
                pn.hide()

        if p_world is not None and 'mm_zone' in h:
            px, py = p_world
            lr = '左' if px < -0.75 else ('右' if px > 0.75 else '中')
            fb = '网前' if py > -2.3 else ('后场' if py < -4.9 else '中场')
            if py < -6.0:
                zone = '近底线!'
                zcol = RED_L
            elif abs(px) > 2.35:
                zone = ('左' if px < 0 else '右') + '边线!'
                zcol = RED_L
            else:
                zone = (lr + fb) if not (lr == '中' and fb == '中场') else '中心位'
                zcol = GOLD
            self._st(h['mm_zone'], zone)
            self._sf(h['mm_zone'], zcol)

        cone = h['mm_cone']
        if p_pos is not None:
            cone.setPos(p_pos[0], 0, p_pos[1])
            cone.setR(-float(gaze_deg))
            cone.show()
        else:
            cone.hide()

        sh_np = h['mm_shuttle']
        if shuttle is not None:
            sx, sy, sz = shuttle
            x2, z2 = _pos(sx, sy)
            sh_np.setPos(x2, 0, z2)
            sh_np.setScale(0.85 + min(0.70, max(0.0, float(sz)) * 0.13))
            sh_np.show()
        else:
            sh_np.hide()

        land_np = h['mm_land']
        path_poly = h.get('mm_path')
        if landing is not None:
            lx2, lz2 = _pos(landing[0], landing[1])
            land_np.setPos(lx2, 0, lz2)
            land_np.show()
            if path_poly is not None and p_pos is not None:
                dx = lx2 - p_pos[0]
                dz = lz2 - p_pos[1]
                d = math.hypot(dx, dz)
                if d > 0.020:
                    nx, nz = -dz / d * 0.0042, dx / d * 0.0042
                    path_poly.set([
                        (p_pos[0] + nx, p_pos[1] + nz),
                        (p_pos[0] - nx, p_pos[1] - nz),
                        (lx2 - nx, lz2 - nz),
                        (lx2 + nx, lz2 + nz),
                    ], [
                        (1.0, 0.90, 0.30, 0.25),
                        (1.0, 0.90, 0.30, 0.25),
                        (1.0, 0.86, 0.14, 0.88),
                        (1.0, 0.86, 0.14, 0.88),
                    ])
                    path_poly.np.show()
                else:
                    path_poly.np.hide()
        else:
            land_np.hide()
            if path_poly is not None:
                path_poly.np.hide()

        aim_np = h['mm_aim']
        if aim is not None:
            x2, z2 = _pos(aim[0], aim[1])
            aim_np.setPos(x2, 0, z2)
            aim_np.show()
        else:
            aim_np.hide()
