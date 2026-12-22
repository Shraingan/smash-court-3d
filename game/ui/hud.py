"""UI part: in-game HUD: scoreboard, stamina, rally counter, prompts, controls panel."""
import math
from panda3d.core import TextNode, TransparencyAttrib, TextureStage
from direct.gui.OnscreenText import OnscreenText
from .textures import FS, SOFT_F, _textures
from .theme import (
    BLUE, BLUE_D, BLUE_L, CONTROL_NOTE, CONTROL_ROWS_COMPACT, EVENT_NAME, EVENT_SUB, INK, INK2, INK3,
    INK4, LIGHT, LIGHT2, LINE, ORANGE, RED, RED_D, RED_L, SK, VC, VOLT, WHITE, _alpha, _approach,
    _bright, _clamp, _lerp, _lerpc, ease_in_out, ease_out_back, ease_out_cubic)
from .widgets import Card, Poly, Slice9, TexQuad, _skew, _vgrad


class HudPart:
    # ================================================================== HUD
    def _ensure_hud(self):
        if self.hud is not None:
            return
        L = self.L['hud']
        h = self.hud = {}
        T = _textures()

        # ---------------- broadcast scoreboard (top left)
        # local frame: x from the board's left edge, z downward from its top.  Shapes live in a node
        # sheared about ZC so the whole board leans; text positions are corrected with X(x, z).
        tl = L.a['tl']
        sb = tl.attachNewNode('score')
        sb.setPos(0.085, 0, -0.04)
        sb.setScale(1.1)
        h['sb'] = sb
        K = SK * 0.9
        HDR = 0.050
        ROW = 0.080
        z_h0 = -HDR
        z_p1, z_p0 = z_h0 - 0.004, z_h0 - 0.004 - ROW
        z_a1, z_a0 = z_p0 - 0.003, z_p0 - 0.003 - ROW
        ZC = (0.0 + z_a0) * 0.5
        h['sb_K'], h['sb_ZC'] = K, ZC
        h['sb_geom'] = (z_h0, z_p0, z_p1, z_a0, z_a1, ROW, HDR)
        sk = _skew(sb, K, 0, ZC)
        h['sb_sk'] = sk

        def Z(z):
            return z - ZC
        h['sbZ'] = Z
        h['sb_shadow'] = Slice9(sk, T['soft'], SOFT_F)
        h['sb_body'] = Slice9(sk, T['sharp'], FS)
        h['sb_hdr'] = Slice9(sk, T['sharp'], FS)
        h['sb_hdr_red'] = Slice9(sk, T['sharp'], FS)
        h['sb_div'] = Slice9(sk, T['sharp'], FS)
        h['row_bar'] = {}
        h['cur_cell'] = {}
        h['cur_flash'] = {}
        h['hist_node'] = sk.attachNewNode('hist')
        h['hist_txt'] = sb.attachNewNode('hist_txt')
        for side, col in (('P', RED), ('A', BLUE)):
            h['row_bar'][side] = Slice9(sk, T['sharp'], FS)
            h['cur_cell'][side] = Slice9(sk, T['sharp'], FS)
            h['cur_flash'][side] = Slice9(sk, T['sharp'], FS)
        h['game_lbl'] = self._text(sb, '第1局', 0, 0, 0.026, fg=WHITE, align='center', center=True)
        h['evt_lbl'] = self._text(sb, '', 0, 0, 0.021, fg=(1, 1, 1, 0.92), center=True)
        # names
        h['names'] = {}
        tn = getattr(self, '_team_names', {'P': ('你', 'P1'), 'A': ('电脑', 'CPU')})
        for side, name, tag, z0, z1 in (('P', tn['P'][0], tn['P'][1], z_p0, z_p1), ('A', tn['A'][0], tn['A'][1], z_a0, z_a1)):
            cz = (z0 + z1) * 0.5
            t1 = self._text(sb, name, 0, cz, 0.046, fg=INK, center=True)
            t2 = self._text(sb, tag, 0, cz - 0.002, 0.021, fg=INK3, center=True)
            h['names'][side] = (t1, t2, cz)
        # current score numbers (italic, inside the sheared node)
        for side, z0, z1 in (('P', z_p0, z_p1), ('A', z_a0, z_a1)):
            n = sk.attachNewNode('num' + side)
            n.setPos(0, 0, Z((z0 + z1) * 0.5))
            t = OnscreenText(parent=n, text='0', pos=(0, -0.066 * VC), scale=0.066, fg=WHITE,
                             align=TextNode.ACenter, font=self.font, mayChange=True)
            h['num' + side] = (n, t)
        # serving shuttle
        srv = sb.attachNewNode('srv')
        h['srv_icon'] = self._quad(srv, T['shuttle'], -0.022, -0.022, 0.022, 0.022, RED)
        srv.setR(-28)
        h['srv'] = srv
        h['srv_y'] = None
        h['sb_row_cy'] = {'P': (z_p0 + z_p1) * 0.5, 'A': (z_a0 + z_a1) * 0.5}
        # game / match point tag (protrudes right of the header)
        pt = sb.attachNewNode('pt_tag')
        h['pt_tag'] = pt
        h['pt_sk'] = _skew(pt, K, 0, ZC)
        h['pt_bg'] = Slice9(h['pt_sk'], T['sharp'], FS)
        h['pt_flag'] = Slice9(h['pt_sk'], T['sharp'], FS)
        h['pt_txt'] = self._text(pt, '', 0, 0, 0.028, fg=INK, align='center', center=True)
        h['pt_sub'] = self._text(pt, '', 0, 0, 0.017, fg=INK2, align='center', center=True)
        h['pt_key'] = None
        pt.stash()
        # rally badge under the board
        rally = sb.attachNewNode('rally')
        rally.setTransparency(TransparencyAttrib.MAlpha)
        h['rally'] = rally
        rz1 = z_a0 - 0.016
        rz0 = rz1 - 0.046
        h['rally_y'] = (rz0, rz1)
        rsk = _skew(rally, K, 0, ZC)
        h['rally_sh'] = Slice9(rsk, T['soft'], SOFT_F)
        h['rally_lbl_bg'] = Slice9(rsk, T['sharp'], FS)
        h['rally_bg'] = Slice9(rsk, T['sharp'], FS)
        h['rally_lbl'] = self._text(rally, 'RALLY', 0, 0, 0.020, fg=WHITE, align='center', center=True)
        h['rally_num'] = self._text(rally, '', 0, 0, 0.034, fg=INK, center=True)
        h['rally_a'] = 0.0
        h['rally_t'] = 0.0
        h['rally_n'] = 0
        h['rally_pop'] = 0.0
        rally.setAlphaScale(0)
        rally.stash()
        h['score'] = None
        h['pop'] = {'P': 0.0, 'A': 0.0}
        h['sb_w'] = 0.64
        h['pt_pulse'] = 0.0

        # ---------------- player stamina (bottom left)
        bl = L.a['bl']
        st = bl.attachNewNode('stam')
        h['st'] = st
        ZS = 0.137
        ssk = _skew(st, SK * 0.9, 0, ZS)
        h['st_ZS'] = ZS
        h['st_K'] = SK * 0.9

        def XS(x, z):
            return x + SK * 0.9 * (z - ZS)
        h['XS'] = XS
        cx0, cz0, cx1, cz1 = 0.07, 0.05, 0.90, 0.224
        h['st_card'] = Card(ssk, cx0, cz0 - ZS, cx1, cz1 - ZS, col=_vgrad(WHITE, (0.94, 0.945, 0.955, 1)),
                            shadow=0.32, border=None, c=0.008)
        h['st_card_rect'] = (cx0, cz0, cx1, cz1)
        h['st_flash_bg'] = Slice9(ssk, T['sharp'], FS)
        h['st_flash_bg'].set(cx0, cz0 - ZS, cx1, cz1 - ZS, 0.008, (1, 0.2, 0.2, 0.0))
        h['st_blk'] = Slice9(ssk, T['sharp'], FS)
        h['st_blk'].set(cx0, cz0 - ZS, cx0 + 0.165, cz1 - ZS, 0.008,
                        _vgrad(_bright(RED, 1.05), _lerpc(RED, RED_D, 0.3)))
        self._rect(ssk, cx0 + 0.165, cz0 - ZS, cx0 + 0.173, cz1 - ZS, INK, c=0.0)
        self._text(st, '耐力', XS(cx0 + 0.083, 0.155), 0.155, 0.050, fg=WHITE, align='center', center=True)
        self._text(st, 'STAMINA', XS(cx0 + 0.083, 0.092), 0.092, 0.021, fg=(1, 1, 1, 0.88), align='center',
                   center=True)
        bx0, bx1, bz0, bz1 = 0.255, 0.70, 0.082, 0.128
        h['bar'] = (bx0, bx1, bz0, bz1)
        self._rect(ssk, bx0, bz0 - ZS, bx1, bz1 - ZS, _vgrad(LIGHT2, LIGHT), c=0.004)
        self._rect(ssk, bx0, bz1 - ZS - 0.007, bx1, bz1 - ZS, (0.0, 0.02, 0.06, 0.10), c=0.0)
        h['ghost'] = Slice9(ssk, T['sharp'], FS)
        h['fill'] = Slice9(ssk, T['sharp'], FS)
        h['fill_str'] = TexQuad(ssk, T['stripe'], period=0.036)
        h['fill_hi'] = Slice9(ssk, T['sharp'], FS)
        h['flash'] = Slice9(ssk, T['sharp'], FS)
        h['flash'].set(bx0, bz0 - ZS, bx1, bz1 - ZS, 0.004, (1, 0.15, 0.15, 0.0))
        h['ticks'] = {}
        h['tick_ok'] = {}
        for key, lbl, al in (('smash', '杀', 'right'), ('jump', '跳杀', 'left')):
            tk = ssk.attachNewNode('tick_' + key)
            line = self._rect(tk, -0.0025, bz0 - ZS - 0.006, 0.0025, bz1 - ZS + 0.030, INK, c=0.0)
            tw = self._tw(lbl, 0.024) + 0.022
            cx_ = -tw if al == 'right' else 0.0
            bg = self._rect(tk, cx_, bz1 - ZS + 0.008, cx_ + tw, bz1 - ZS + 0.040, INK, c=0.003)
            tn = st.attachNewNode('tick_t_' + key)
            t = self._text(tn, lbl, 0, 0.152, 0.024, fg=WHITE, align='center', center=True)
            h['ticks'][key] = (tk, tn, t, bg, line, cx_ + tw * 0.5, al)
        h['st_val'] = self._text(st, '100', XS(0.865, 0.137), 0.137, 0.080, fg=INK, align='right', center=True,
                                 italic=SK)
        h['st_valk'] = None
        h['stam'] = {'p': 100.0, 'p_disp': 100.0, 'ghost': 100.0, 'ghost_hold': 0.0, 'ai': 100.0,
                     'ai_disp': 100.0, 'max': 100.0, 'smash': 30.0, 'jump': 50.0}
        h['flash_t'] = 0.0
        h['warn_t'] = 0.0
        h['stripe_off'] = 0.0
        # shot hint chip (above the stamina card)
        sh = st.attachNewNode('shot')
        sh.setTransparency(TransparencyAttrib.MAlpha)
        h['shot'] = sh
        hz = 0.276
        hsk = _skew(sh, SK, 0, hz)
        h['shot_sh'] = Slice9(hsk, T['soft'], SOFT_F)
        h['shot_bg'] = Slice9(hsk, T['sharp'], FS)
        h['shot_flag'] = Slice9(hsk, T['sharp'], FS)
        h['shot_txt'] = self._text(sh, '', 0.115, hz, 0.031, fg=INK, center=True)
        h['shot_ic'] = self._text(sh, '提示', 0.083, hz, 0.021, fg=WHITE, align='center', center=True)
        h['shot_a'] = 0.0
        h['shot_t'] = 0.0
        sh.setAlphaScale(0)
        sh.stash()
        # stamina warning chip (above the hint, right aligned to the card)
        wn = st.attachNewNode('warn')
        wn.setTransparency(TransparencyAttrib.MAlpha)
        h['warn'] = wn
        wz = 0.345
        h['warn_z'] = wz
        wsk = _skew(wn, SK, 0, wz)
        h['warn_sh'] = Slice9(wsk, T['soft'], SOFT_F)
        h['warn_bg'] = Slice9(wsk, T['sharp'], FS)
        h['warn_ex'] = Slice9(wsk, T['sharp'], FS)
        h['warn_txt'] = self._text(wn, '', 0, wz, 0.032, fg=WHITE, align='right', center=True)
        h['warn_mark'] = self._text(wn, '!', 0, wz, 0.036, fg=WHITE, align='center', center=True)
        self._set_warn_text('耐力不足，无法杀球')
        wn.setAlphaScale(0)
        wn.stash()

        # ---------------- AI stamina (top right)
        tr = L.a['tr']
        ai = tr.attachNewNode('ai')
        ZA = -0.105
        ask = _skew(ai, SK * 0.9, 0, ZA)

        def XA(x, z):
            return x + SK * 0.9 * (z - ZA)
        ax0c, az0, ax1c, az1 = -0.66, -0.165, -0.075, -0.045
        Card(ask, ax0c, az0 - ZA, ax1c, az1 - ZA, col=_vgrad(WHITE, (0.94, 0.945, 0.955, 1)), shadow=0.30, c=0.008)
        self._rect(ask, ax0c, az0 - ZA, ax0c + 0.15, az1 - ZA, _vgrad(_bright(BLUE, 1.08), BLUE_D), c=0.008)
        self._rect(ask, ax0c + 0.15, az0 - ZA, ax0c + 0.157, az1 - ZA, INK, c=0.0)
        self._text(ai, '电脑', XA(ax0c + 0.075, -0.093), -0.093, 0.036, fg=WHITE, align='center', center=True)
        self._text(ai, 'CPU', XA(ax0c + 0.075, -0.137), -0.137, 0.020, fg=(1, 1, 1, 0.85), align='center', center=True)
        self._text(ai, 'STAMINA', XA(-0.478, -0.078), -0.078, 0.021, fg=INK3, center=True)
        h['ai_val'] = self._text(ai, '100', XA(-0.095, -0.083), -0.083, 0.046, fg=INK, align='right', center=True,
                                 italic=SK)
        ax0, ax1, az0b, az1b = -0.478, -0.095, -0.146, -0.118
        h['ai_bar'] = (ax0, ax1, az0b - ZA, az1b - ZA)
        self._rect(ask, ax0, az0b - ZA, ax1, az1b - ZA, _vgrad(LIGHT2, LIGHT), c=0.003)
        h['ai_fill'] = Slice9(ask, T['sharp'], FS)
        h['ai_str'] = TexQuad(ask, T['stripe'], period=0.030)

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
        h['sg_a'], h['sg_t'] = 0.0, 0.0
        sg.setAlphaScale(0)
        sg.stash()

        # ---------------- first-person tactical court minimap (right below AI stamina)
        mm = tr.attachNewNode('minimap')
        mm.setTransparency(TransparencyAttrib.MAlpha)
        h['mm'] = mm
        mx0, mx1 = -0.445, -0.075
        mz0, mz1 = -0.935, -0.195
        Card(mm, mx0, mz0, mx1, mz1, col=_vgrad(WHITE, (0.95, 0.955, 0.968, 1)), shadow=0.30, c=0.008)
        # header strip
        mh0 = mz1 - 0.056
        self._rect(mm, mx0, mh0, mx1, mz1, INK, c=0.006)
        self._rect(mm, mx0, mh0, mx0 + 0.015, mz1, RED, c=0.0)
        self._text(mm, '球场站位', mx0 + 0.028, (mh0 + mz1) * 0.5, 0.026, fg=WHITE, center=True)
        h['mm_zone'] = self._text(mm, '中场', mx1 - 0.018, (mh0 + mz1) * 0.5, 0.021, fg=(1.0, 0.84, 0.32, 1.0),
                                  align='right', center=True)
        # top-down lavender court (isotropic meters -> aspect2d)
        mcx = (mx0 + mx1) * 0.5
        mcz = -0.576
        msc = 0.0365
        h['mm_map'] = (mcx, mcz, msc)

        def _mr(wx0, wy0, wx1, wy1, col, c=0.0):
            return self._rect(mm, mcx + wx0 * msc, mcz + wy0 * msc, mcx + wx1 * msc, mcz + wy1 * msc, col, c=c)

        _mr(-4.25, -8.20, 4.25, 8.20, (0.13, 0.11, 0.19, 0.96), c=0.004)
        _mr(-3.90, -7.85, 3.90, 7.85, (0.30, 0.21, 0.46, 1.0), c=0.003)
        _mr(-3.05, -6.70, 3.05, 6.70, (0.49, 0.38, 0.69, 1.0), c=0.0)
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
        self._text(mm, '对手', mcx, mcz + 7.26 * msc, 0.016, fg=(0.90, 0.86, 0.98, 0.78), align='center', center=True)
        self._text(mm, '我方', mcx, mcz - 7.30 * msc, 0.016, fg=(0.90, 0.86, 0.98, 0.78), align='center', center=True)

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
        for key, col, big in (('P', RED, True), ('T', ORANGE, False), ('A', BLUE, False), ('B', BLUE_L, False)):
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

        # compact legend footer
        lz = mz0 + 0.022
        lx = mx0 + 0.032
        for lcol, ltxt in ((RED, '你'), (BLUE, '对手'), (VOLT, '球')):
            dn = mm.attachNewNode('mm_lg')
            dn.setPos(lx, 0, lz)
            _mm_disc(dn, 0.0068, lcol, segs=12)
            self._text(mm, ltxt, lx + 0.012, lz, 0.019, fg=INK2, center=True)
            lx += 0.024 + self._tw(ltxt, 0.019) + 0.022

        h['mm_a'] = 0.0
        h['mm_t'] = 0.0
        mm.setAlphaScale(0.0)
        mm.stash()

        # ---------------- prompt (bottom centre)
        bc = L.a['bc']
        pr = bc.attachNewNode('prompt')
        pr.setTransparency(TransparencyAttrib.MAlpha)
        h['prompt'] = pr
        pz = 0.225
        psk = _skew(pr, SK, 0, pz)
        h['prompt_sh'] = Slice9(psk, T['soft'], SOFT_F)
        h['prompt_bg'] = Slice9(psk, T['sharp'], FS)
        h['prompt_l'] = Slice9(psk, T['sharp'], FS)
        h['prompt_r'] = Slice9(psk, T['sharp'], FS)
        h['prompt_txt'] = self._text(pr, '', 0, pz, 0.036, fg=WHITE, align='center', center=True)
        h['prompt_a'] = 0.0
        h['prompt_t'] = 0.0
        pr.setAlphaScale(0)
        pr.stash()

        # ---------------- controls (bottom right, F1)
        br = L.a['br']
        cw = br.attachNewNode('ctrl')
        cw.setTransparency(TransparencyAttrib.MAlpha)
        h['ctrl'] = cw
        s = 0.62
        pw = 0.64
        rsp = 0.049
        rows_h = rsp * len(CONTROL_ROWS_COMPACT)
        ph = 0.078 + rows_h + 0.05
        x0, y0 = -0.06 - pw, 0.05
        Card(cw, x0, y0, -0.06, y0 + ph, col=_vgrad(WHITE, (0.95, 0.955, 0.965, 1)), shadow=0.30, border=None,
             c=0.008)
        hsk = _skew(cw, SK, 0, y0 + ph - 0.031)
        self._rect(hsk, x0, -0.031, x0 + pw * 0.60, 0.031, INK, c=0.0)
        self._rect(hsk, x0 + pw * 0.60 + 0.010, -0.031, x0 + pw * 0.60 + 0.034, 0.031, RED, c=0.0)
        ty = y0 + ph - 0.031
        self._text(cw, '操作说明', x0 + 0.03, ty, 0.031, fg=WHITE, center=True)
        self._text(cw, 'CONTROLS', x0 + 0.03 + self._tw('操作说明', 0.031) + 0.018, ty - 0.001, 0.017, fg=RED_L,
                   center=True)
        self._chip(cw, -0.085, ty, 'F1 隐藏', LIGHT, fg=INK2, scale=0.019, align='right')
        y = self._controls_rows(cw, x0 + 0.035, ty - 0.073, s, INK, rows=CONTROL_ROWS_COMPACT,
                                dx=0.215, sp=rsp, ds=0.027)
        self._text(cw, CONTROL_NOTE, x0 + 0.035, y + 0.010, 0.022, fg=INK3, center=True)
        h['ctrl_on'] = True
        h['ctrl_a'] = 1.0
        h['ctrl_t'] = 1.0

        self.set_score(0, 0, 0, 0, 1, 'P', 21)
        self._apply_stamina(force=True)

    def show_hud(self):
        first = self.hud is None
        self._ensure_hud()
        h = self.hud
        if first:
            h['ctrl_t'] = 1.0
        L = self.L['hud']
        L.show(speed=4.0)
        sb, st = h['sb'], h['st']
        self._anim(0.5, lambda t: sb.setX(0.085 - 0.6 * (1 - t)), owner='hud', ease=lambda k: ease_out_back(k, 1.1))
        self._anim(0.5, lambda t: st.setX(-0.5 * (1 - t)), delay=0.08, owner='hud',
                   ease=lambda k: ease_out_back(k, 1.1))

    def hide_hud(self):
        if self.hud is not None:
            self.L['hud'].hide(speed=6.0)

    # ---- score (broadcast bug, poster style)
    def set_team_names(self, p_name, p_tag, a_name, a_tag, event_sub):
        """Scoreboard team labels, e.g. ('你 / 队友', 'P1·P2', '电脑队', 'CPU', '男子双打')."""
        self._team_names = {'P': (p_name, p_tag), 'A': (a_name, a_tag)}
        self._event_sub = event_sub
        h = getattr(self, 'hud', None)
        if h and 'names' in h:
            for side in ('P', 'A'):
                t1, t2, _cz = h['names'][side]
                self._st(t1, self._team_names[side][0])
                self._st(t2, self._team_names[side][1])
            h['score'] = None

    def set_score(self, p, a, games_p, games_a, game_no, server, target, games_needed=None, history=None):
        self._ensure_hud()
        h = self.hud
        prev = h['score']
        history = list(history or [])
        multi = (games_needed or 1) > 1
        z_h0, z_p0, z_p1, z_a0, z_a1, ROW, HDR = h['sb_geom']
        K, ZC, Z = h['sb_K'], h['sb_ZC'], h['sbZ']

        def X(x, z):
            return x + K * (z - ZC)

        # columns: [colour bar | name + srv] [prev games...] [games won (Bo3)] [current score]
        bar_w = 0.020
        name_w = 0.300
        hist_w = 0.074
        sets_w = 0.074 if multi else 0.0
        cur_w = 0.124
        fmt_str = '三局两胜' if multi else ('%d分制' % int(target))
        evt = '%s  ·  %s  ·  %s' % (EVENT_NAME, getattr(self, '_event_sub', EVENT_SUB), fmt_str)
        game_txt = '第%d局' % int(game_no)
        gw = self._tw(game_txt, 0.026) + 0.044
        hdr_need = gw + 0.024 + self._tw(evt, 0.021) + 0.03
        rows_w = name_w + len(history) * hist_w + sets_w + cur_w
        if rows_w < hdr_need:
            name_w += hdr_need - rows_w
            rows_w = hdr_need
        W = rows_w
        h['sb_w'] = W
        # static frame
        h['sb_shadow'].set(-0.02 + 0.010, Z(z_a0) - 0.02 - 0.016, W + 0.02 + 0.010, Z(0) + 0.02 - 0.016, 0.04,
                           (0.0, 0.01, 0.03, 0.34))
        h['sb_body'].set(0, Z(z_a0), W, Z(z_h0), 0.006, _vgrad(WHITE, (0.955, 0.96, 0.968, 1)))
        h['sb_hdr'].set(0, Z(z_h0), W, Z(0), 0.006, INK)
        h['sb_hdr_red'].set(0, Z(z_h0), gw, Z(0), 0.006, RED)
        h['sb_div'].set(bar_w, Z(z_p0) - 0.0015, W - cur_w, Z(z_p0) + 0.0005, 0.0, LINE)
        hz = z_h0 * 0.5
        h['game_lbl'].setPos(X(gw * 0.5, hz), hz - 0.026 * VC)
        self._st(h['game_lbl'], game_txt)
        h['evt_lbl'].setPos(X(gw + 0.022, hz), hz - 0.021 * VC)
        self._st(h['evt_lbl'], evt)

        srv_p = str(server).upper().startswith('P')
        x_cur0 = W - cur_w
        for side, z0, z1, col, dcol in (('P', z_p0, z_p1, RED, RED_D), ('A', z_a0, z_a1, BLUE, BLUE_D)):
            h['row_bar'][side].set(0, Z(z0), bar_w, Z(z1), 0.0, col)
            h['cur_cell'][side].set(x_cur0, Z(z0), W, Z(z1), 0.0, _vgrad(_bright(col, 1.06), _lerpc(col, dcol, 0.4)))
            n, t = h['num' + side]
            n.setX(x_cur0 + cur_w * 0.5)
            v = p if side == 'P' else a
            self._st(t, str(v))
            if prev is not None and prev[side] != v:
                h['pop'][side] = 1.0
            t1, t2, cz = h['names'][side]
            t1.setPos(X(bar_w + 0.026, cz), cz - 0.046 * VC)
            t2.setPos(X(bar_w + 0.034 + self._tw(t1.getText(), 0.046), cz - 0.002), cz - 0.002 - 0.021 * VC)

        # previous game columns + games-won column
        hist_key = (tuple(history), games_p, games_a, games_needed, round(W, 4))
        if prev is None or prev.get('hist') != hist_key:
            for node_k in ('hist_node', 'hist_txt'):
                for c in h[node_k].getChildren():
                    c.removeNode()
            x_col = bar_w + name_w
            for gp_s, ga_s in history:
                xc = x_col + hist_w * 0.5
                self._rect(h['hist_node'], x_col, Z(z_a0), x_col + 0.0015, Z(z_p1), LINE, c=0.0)
                for val, opp, z0, z1 in ((gp_s, ga_s, z_p0, z_p1), (ga_s, gp_s, z_a0, z_a1)):
                    won_g = val > opp
                    cz = (z0 + z1) * 0.5
                    if won_g:
                        self._rect(h['hist_node'], x_col + 0.006, Z(z0) + 0.008, x_col + hist_w - 0.006,
                                   Z(z1) - 0.008, LIGHT, c=0.003)
                    self._text(h['hist_txt'], str(val), X(xc, cz), cz, 0.040 if won_g else 0.036,
                               fg=INK if won_g else INK4, align='center', center=True)
                x_col += hist_w
            if multi:
                xc = x_col + sets_w * 0.5
                self._rect(h['hist_node'], x_col, Z(z_a0), x_col + sets_w, Z(z_p1), INK, c=0.0)
                for gv, z0, z1 in ((games_p, z_p0, z_p1), (games_a, z_a0, z_a1)):
                    cz = (z0 + z1) * 0.5
                    self._text(h['hist_txt'], str(gv), X(xc, cz), cz, 0.044,
                               fg=VOLT if gv > 0 else (1, 1, 1, 0.55), align='center', center=True)
                self._rect(h['hist_node'], x_col + 0.006, Z(z_p0) - 0.0015, x_col + sets_w - 0.006, Z(z_p0) + 0.0005,
                           (1, 1, 1, 0.18), c=0.0)

        # game point / match point tag
        cap = 30 if int(target) == 21 else 15
        gn = games_needed or 1
        p_gp = p >= target - 1 and (p - a >= 1 or p == cap - 1)
        a_gp = a >= target - 1 and (a - p >= 1 or a == cap - 1)
        if p_gp or a_gp:
            p_mp = p_gp and (games_p + 1) >= gn
            a_mp = a_gp and (games_a + 1) >= gn
            is_mp = p_mp or a_mp
            who = ('P' if p_mp else 'A') if is_mp else ('P' if p_gp else 'A')
            txt, sub = ('赛点', 'MATCH POINT') if is_mp else ('局点', 'GAME POINT')
            key = (txt, who, round(W, 4))
            pt = h['pt_tag']
            if h['pt_key'] != key:
                h['pt_key'] = key
                tw = max(self._tw(txt, 0.028), self._tw(sub, 0.017)) + 0.05
                x0 = W + 0.012
                z1, z0 = 0.0, z_h0 - 0.036
                h['pt_bg'].set(x0, Z(z0), x0 + tw, Z(z1), 0.004, VOLT)
                h['pt_flag'].set(x0, Z(z0), x0 + 0.012, Z(z1), 0.0, RED if who == 'P' else BLUE)
                xm = x0 + 0.006 + tw * 0.5
                zt, zs = -0.031, -0.067
                h['pt_txt'].setPos(X(xm, zt), zt - 0.028 * VC)
                self._st(h['pt_txt'], txt)
                h['pt_sub'].setPos(X(xm, zs), zs - 0.017 * VC)
                self._st(h['pt_sub'], sub)
                h['pt_pulse'] = 1.0
            pt.unstash()
        else:
            h['pt_key'] = None
            h['pt_tag'].stash()

        # serving shuttle glides between the rows
        sy_tgt = h['sb_row_cy']['P' if srv_p else 'A']
        srv = h['srv']
        h['srv_icon'].setColor(*(RED if srv_p else BLUE))
        sx = bar_w + name_w - 0.038

        def place_srv(z):
            srv.setPos(X(sx, z), 0, z)
        if h['srv_y'] is None:
            place_srv(sy_tgt)
            h['srv_y'] = sy_tgt
        elif abs(h['srv_y'] - sy_tgt) > 1e-4:
            y_from = h['srv_y']
            h['srv_y'] = sy_tgt
            self._kill_anims('srv')
            self._anim(0.3, lambda t: (place_srv(_lerp(y_from, sy_tgt, t)),
                                       srv.setR(-28 + math.sin(t * math.pi) * 30)),
                       owner='srv', ease=ease_in_out)
        else:
            place_srv(sy_tgt)
        h['score'] = {'P': p, 'A': a, 'g': (games_p, games_a, games_needed), 'hist': hist_key}
        self._layout_rally()

    # ---- stamina
    def set_stamina(self, player, ai, smash_cost, jump_cost, maxv=100):
        self._ensure_hud()
        s = self.hud['stam']
        s['p'] = float(player)
        s['ai'] = float(ai)
        s['smash'] = float(smash_cost)
        s['jump'] = float(jump_cost)
        s['max'] = float(maxv) if maxv else 100.0
        if s['p'] < s['ghost'] - 0.5 and s['ghost_hold'] <= 0:
            s['ghost_hold'] = 0.4

    def _stam_col(self, v, s):
        if v >= s['jump']:
            return RED, RED_D
        if v >= s['smash']:
            return ORANGE, (0.80, 0.33, 0.02, 1)
        return (0.50, 0.53, 0.58, 1), (0.36, 0.38, 0.43, 1)

    def _apply_stamina(self, force=False):
        h = self.hud
        s = h['stam']
        ZS = h['st_ZS']
        mx = max(s['max'], 1e-3)
        bx0, bx1, bz0, bz1 = h['bar']
        z0, z1 = bz0 - ZS, bz1 - ZS
        bw = bx1 - bx0
        f = _clamp(s['p_disp'] / mx)
        gf = _clamp(s['ghost'] / mx)
        col, dcol = self._stam_col(s['p_disp'], s)
        if f > 0.002:
            xe = bx0 + bw * f
            for k in ('fill', 'fill_hi'):
                h[k].np.show()
            h['fill_str'].np.show()
            h['fill'].set(bx0, z0, xe, z1, 0.004, _vgrad(_bright(col, 1.08), _lerpc(col, dcol, 0.5)))
            h['fill_str'].set(bx0, z0, xe, z1, (1, 1, 1, 0.20))
            h['fill_hi'].set(bx0, z1 - 0.008, xe, z1 - 0.003, 0.0, (1, 1, 1, 0.22))
        else:
            for k in ('fill', 'fill_hi'):
                h[k].np.hide()
            h['fill_str'].np.hide()
        if gf > f + 0.002:
            h['ghost'].np.show()
            h['ghost'].set(bx0, z0, bx0 + bw * gf, z1, 0.004, (1.0, 0.72, 0.70, 0.9))
        else:
            h['ghost'].np.hide()
        self._st(h['st_val'], '%d' % int(round(s['p_disp'])))
        self._sf(h['st_val'], INK if s['p_disp'] >= s['smash'] else RED)
        XS = h['XS']
        for key in ('smash', 'jump'):
            tk, tn, t, bg, line, tcx, al = h['ticks'][key]
            tf = _clamp(s[key] / mx)
            x = bx0 + bw * tf
            tk.setX(x)
            tz = bz1 + 0.024
            tn.setX(XS(x + tcx, tz))
            ok = s['p'] >= s[key]
            okk = (ok, round(x, 4))
            if h['tick_ok'].get(key) != okk:
                h['tick_ok'][key] = okk
                bg.np.setColor(*(INK if ok else LIGHT2))
                line.np.setColor(*(INK if ok else INK4))
                self._sf(t, WHITE if ok else INK3)
        # AI
        ax0, ax1, az0, az1 = h['ai_bar']
        af = _clamp(s['ai_disp'] / mx)
        if af > 0.002:
            h['ai_fill'].np.show()
            h['ai_str'].np.show()
            xe = ax0 + (ax1 - ax0) * af
            acol = BLUE if s['ai_disp'] >= s['smash'] else (0.50, 0.53, 0.58, 1)
            h['ai_fill'].set(ax0, az0, xe, az1, 0.003, _vgrad(_bright(acol, 1.15), _lerpc(acol, BLUE_D, 0.4)))
            h['ai_str'].set(ax0, az0, xe, az1, (1, 1, 1, 0.20))
        else:
            h['ai_fill'].np.hide()
            h['ai_str'].np.hide()
        self._st(h['ai_val'], '%d' % int(round(s['ai_disp'])))

    def _set_warn_text(self, msg):
        h = self.hud
        if getattr(h['warn_txt'], '_ui_txt', None) == msg:
            return
        self._st(h['warn_txt'], msg)
        wz = h['warn_z']
        x1 = 0.90
        tw = self._tw(msg, 0.032)
        x0 = x1 - tw - 0.032 - 0.050
        hh = 0.028
        h['warn_sh'].set(x0 - 0.01 + 0.008, -hh - 0.01 - 0.010, x1 + 0.01 + 0.008, hh + 0.01 - 0.010, 0.02,
                         (0.0, 0.01, 0.03, 0.32))
        h['warn_bg'].set(x0, -hh, x1, hh, 0.004, _vgrad(_bright(RED, 1.05), RED_D))
        h['warn_ex'].set(x0, -hh, x0 + 0.044, hh, 0.004, INK)
        h['warn_txt'].setPos(x1 - 0.018, wz - 0.032 * VC)
        h['warn_mark'].setPos(x0 + 0.022, wz - 0.036 * VC)

    def flash_stamina(self, msg=None):
        self._ensure_hud()
        self.log.append(('flash_stamina', (msg,)))
        self._set_warn_text(msg or '耐力不足，无法杀球')
        self.hud['flash_t'] = 0.55
        self.hud['warn_t'] = 1.4
        self.hud['warn'].unstash()

    def _update_hud(self, dt):
        h = self.hud
        s = h['stam']
        s['p_disp'] = _approach(s['p_disp'], s['p'], 10.0, dt)
        if abs(s['p_disp'] - s['p']) < 0.05:
            s['p_disp'] = s['p']
        s['ai_disp'] = _approach(s['ai_disp'], s['ai'], 8.0, dt)
        if abs(s['ai_disp'] - s['ai']) < 0.05:
            s['ai_disp'] = s['ai']
        if s['p'] >= s['ghost']:
            s['ghost'] = s['p_disp']
            s['ghost_hold'] = 0.0
        elif s['ghost_hold'] > 0:
            s['ghost_hold'] -= dt
        else:
            s['ghost'] = max(s['p_disp'], s['ghost'] - s['max'] * 0.9 * dt)
        self._apply_stamina()
        # stripes drift
        h['stripe_off'] = (h['stripe_off'] + dt * 0.9) % 1.0
        ts = TextureStage.getDefault()
        h['fill_str'].np.setTexOffset(ts, -h['stripe_off'], 0)
        h['ai_str'].np.setTexOffset(ts, -h['stripe_off'], 0)
        # flash + shake
        st = h['st']
        ZS = h['st_ZS']
        if h['flash_t'] > 0:
            h['flash_t'] = max(0.0, h['flash_t'] - dt)
            k = h['flash_t'] / 0.55
            bx0, bx1, bz0, bz1 = h['bar']
            pulse = 0.5 + 0.5 * math.sin(self._time * 40)
            h['flash'].set(bx0, bz0 - ZS, bx1, bz1 - ZS, 0.004, (1, 0.12, 0.12, 0.70 * k * (0.5 + 0.5 * pulse)))
            cx0, cz0, cx1, cz1 = h['st_card_rect']
            h['st_flash_bg'].set(cx0, cz0 - ZS, cx1, cz1 - ZS, 0.008, (1.0, 0.25, 0.25, 0.30 * k * (0.6 + 0.4 * pulse)))
            st.setPos(math.sin(self._time * 70) * 0.012 * k, 0, math.cos(self._time * 53) * 0.004 * k)
            if h['flash_t'] == 0:
                st.setPos(0, 0, 0)
                h['flash'].set(bx0, bz0 - ZS, bx1, bz1 - ZS, 0.004, (1, 0.15, 0.15, 0.0))
                h['st_flash_bg'].set(cx0, cz0 - ZS, cx1, cz1 - ZS, 0.008, (1, 0.2, 0.2, 0.0))
        if h['warn_t'] > 0:
            h['warn_t'] = max(0.0, h['warn_t'] - dt)
            k = h['warn_t']
            el = 1.4 - k
            a = _clamp(k / 0.30) * _clamp(el / 0.08)
            h['warn'].setAlphaScale(a)
            h['warn'].setX(-0.06 * (1 - ease_out_back(_clamp(el / 0.22), 2.0)))
            if h['warn_t'] == 0:
                h['warn'].stash()
        # score pops: number bounce + white flash over the cell
        z_h0, z_p0, z_p1, z_a0, z_a1, ROW, HDR = h['sb_geom']
        Z = h['sbZ']
        W = h['sb_w']
        for side, z0, z1 in (('P', z_p0, z_p1), ('A', z_a0, z_a1)):
            v = h['pop'][side]
            n, t = h['num' + side]
            fl = h['cur_flash'][side]
            if v > 0:
                v = max(0.0, v - dt / 0.5)
                h['pop'][side] = v
                k = 1 - v
                sc = 1.0 + 0.45 * math.sin(min(1.0, k * 1.7) * math.pi) * (1 - k * 0.4) if k < 0.59 else 1.0
                n.setScale(sc)
                fl.np.show()
                fl.set(W - 0.124, Z(z0), W, Z(z1), 0.0, (1, 1, 1, 0.75 * v * v))
            elif n.getScale()[0] != 1.0:
                n.setScale(1.0)
                fl.np.hide()
        if h['pt_pulse'] > 0:
            h['pt_pulse'] = max(0.0, h['pt_pulse'] - dt / 0.45)
            k = 1 - h['pt_pulse']
            e = ease_out_back(_clamp(k * 1.6), 2.2)
            h['pt_tag'].setX(-0.08 * (1 - e))
            h['pt_tag'].setTransparency(TransparencyAttrib.MAlpha)
            h['pt_tag'].setAlphaScale(_clamp(k * 3.0))
        # rally pop
        if h['rally_pop'] > 0:
            h['rally_pop'] = max(0.0, h['rally_pop'] - dt / 0.3)
            k = h['rally_pop']
            h['rally_num'].setScale(0.034 * (1 + 0.35 * k * k))
        # rally / shot hint / prompt / minimap fades
        for key, node in (('rally', h['rally']), ('shot', h['shot']), ('prompt', h['prompt']), ('mm', h['mm']),
                          ('sg', h['sg'])):
            a, t = h[key + '_a'], h[key + '_t']
            if a != t:
                a = _approach(a, t, 10.0, dt)
                if abs(a - t) < 0.01:
                    a = t
                h[key + '_a'] = a
                node.setAlphaScale(a)
                if key == 'shot':
                    node.setX(-0.04 * (1 - a))
                if a <= 0:
                    node.stash()
        if h['mm_t'] > 0 and not h['mm_land'].isHidden():
            h['mm_land'].setScale(1.0 + 0.15 * math.sin(self._time * 8.0))
        if h['prompt_t'] > 0:
            pulse = 0.80 + 0.20 * (0.5 + 0.5 * math.sin(self._time * 3.2))
            h['prompt'].setAlphaScale(h['prompt_a'] * pulse)
        ca, ct = h['ctrl_a'], h['ctrl_t']
        if ca != ct:
            ca = _approach(ca, ct, 9.0, dt)
            if abs(ca - ct) < 0.01:
                ca = ct
            h['ctrl_a'] = ca
            h['ctrl'].setAlphaScale(ca)
            h['ctrl'].setX(0.30 * (1 - ease_out_cubic(ca)))
            if ca <= 0:
                h['ctrl'].stash()

    # ---- rally / prompt / hint
    def _layout_rally(self):
        h = self.hud
        if h is None or h['rally_n'] <= 0:
            return
        K, ZC = h['sb_K'], h['sb_ZC']
        rz0, rz1 = h['rally_y']
        cz = (rz0 + rz1) * 0.5
        txt = '%d 拍' % h['rally_n']
        self._st(h['rally_num'], txt)
        lw = self._tw('RALLY', 0.020) + 0.036
        nw = self._tw(txt, 0.034) + 0.044
        x0 = 0.0
        h['rally_sh'].set(x0 - 0.01 + 0.008, rz0 - ZC - 0.012 - 0.01, x0 + lw + nw + 0.01 + 0.008, rz1 - ZC + 0.01 - 0.01,
                          0.02, (0.0, 0.01, 0.03, 0.30))
        h['rally_lbl_bg'].set(x0, rz0 - ZC, x0 + lw, rz1 - ZC, 0.004, INK)
        h['rally_bg'].set(x0 + lw, rz0 - ZC, x0 + lw + nw, rz1 - ZC, 0.004, VOLT)
        h['rally_lbl'].setPos(x0 + lw * 0.5 + K * (cz - ZC), cz - 0.020 * VC)
        h['rally_num'].setPos(x0 + lw + 0.022 + K * (cz - ZC), cz - 0.034 * VC)

    def set_rally(self, n):
        self._ensure_hud()
        h = self.hud
        n = int(n or 0)
        if n <= 0:
            h['rally_t'] = 0.0
            return
        if n != h['rally_n']:
            if h['rally_n'] > 0 and n > h['rally_n']:
                h['rally_pop'] = 1.0
            h['rally_n'] = n
            self._layout_rally()
        h['rally'].unstash()
        h['rally_t'] = 1.0

    def set_prompt(self, text):
        self._ensure_hud()
        h = self.hud
        if not text:
            h['prompt_t'] = 0.0
            return
        if getattr(h['prompt_txt'], '_ui_txt', None) != text:
            self._st(h['prompt_txt'], text)
            w = self._tw(text, 0.036) * 0.5 + 0.075
            hh = 0.038
            h['prompt_sh'].set(-w - 0.012 + 0.01, -hh - 0.012 - 0.014, w + 0.012 + 0.01, hh + 0.012 - 0.014, 0.024,
                               (0.0, 0.01, 0.03, 0.36))
            h['prompt_bg'].set(-w, -hh, w, hh, 0.004, _vgrad((0.15, 0.16, 0.20, 0.97), _alpha(INK, 0.97)))
            h['prompt_l'].set(-w, -hh, -w + 0.022, hh, 0.0, RED)
            h['prompt_r'].set(w - 0.010, -hh, w, hh, 0.0, BLUE)
        h['prompt'].unstash()
        h['prompt_t'] = 1.0

    def set_shot_hint(self, text):
        self._ensure_hud()
        h = self.hud
        if not text:
            h['shot_t'] = 0.0
            return
        if getattr(h['shot_txt'], '_ui_txt', None) != text:
            self._st(h['shot_txt'], text)
            x0 = 0.07
            fw = 0.07
            w = fw + 0.022 + self._tw(text, 0.031) + 0.03
            hh = 0.028
            h['shot_sh'].set(x0 - 0.01 + 0.006, -hh - 0.01 - 0.008, x0 + w + 0.01 + 0.006, hh + 0.01 - 0.008, 0.02,
                             (0.0, 0.01, 0.03, 0.26))
            h['shot_bg'].set(x0, -hh, x0 + w, hh, 0.004, _vgrad(WHITE, (0.95, 0.955, 0.965, 1)))
            h['shot_flag'].set(x0, -hh, x0 + fw, hh, 0.004, INK)
            h['shot_ic'].setX(x0 + fw * 0.5)
            h['shot_txt'].setX(x0 + fw + 0.022)
        h['shot'].unstash()
        h['shot_t'] = 1.0

    def set_controls_visible(self, on):
        """Open / close the controls panel (first person starts with a clear view)."""
        self._ensure_hud()
        if self.hud['ctrl_on'] != on:
            self.toggle_controls()

    def toggle_controls(self):
        self._ensure_hud()
        h = self.hud
        h['ctrl_on'] = not h['ctrl_on']
        h['ctrl_t'] = 1.0 if h['ctrl_on'] else 0.0
        if h['ctrl_on']:
            h['ctrl'].unstash()
