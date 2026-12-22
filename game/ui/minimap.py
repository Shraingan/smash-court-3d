"""UI part: tactical mini-map used by the first-person view."""
import math
from .theme import RED_L, VOLT, WHITE, _clamp


class MinimapPart:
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
                zcol = (1.0, 0.86, 0.34, 1.0)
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
