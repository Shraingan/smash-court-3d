"""UI part: main menu."""
from panda3d.core import TransparencyAttrib
from .textures import FS, _textures
from .theme import (
    BLUE, CONTROL_NOTE, CONTROL_ROWS, DIFFS, DIFF_DESC, EVENT_NAME, FORMATS, INK, INK2, INK3, INK4,
    LINE, MODES, PAPER, RED, RED_D, RED_L, SK, VIEWS, WHITE, _alpha, _bright, _lerp, _lerpc,
    ease_out_back)
from .widgets import Card, Poly, Slice9, _hgrad, _skew, _vgrad


class MenuPart:
    # ================================================================== menu
    def show_menu(self, settings, on_start, on_quit, on_change):
        L = self.L['menu']
        self._kill_anims('menu')
        L.clear()
        self.settings = dict(settings)
        self._on_change = on_change
        tl = L.a['tl']
        m = self.menu = {}
        T = _textures()

        # ---- paper backdrop (absolute coords, re-placed on resize)
        paper = L.bg.attachNewNode('paper')
        m['paper'] = paper
        m['p_shadow'] = Poly(paper, 4)
        m['p_body'] = Poly(paper, 4)
        m['p_mark'] = paper.attachNewNode('mark')
        m['p_red'] = Poly(paper, 4)
        m['p_blue'] = Poly(paper, 4)
        m['p_ink'] = Poly(paper, 4)
        m['p_vig'] = Slice9(L.bg, T['sharp'], FS)
        self._menu_place_bg()

        MX = 0.12
        # ---- title block
        title_n = tl.attachNewNode('title')
        m['title'] = title_n
        zc = -0.275
        sk = _skew(title_n, SK, 0, zc)
        y0, y1 = -0.155, 0.155
        self._rect(sk, -0.5, y0 - 0.022, 1.52, y1 - 0.022, (0.0, 0.01, 0.03, 0.22), c=0.0)
        blk = sk.attachNewNode('blk')
        m['t_blk'] = blk
        self._rect(blk, -0.5, y0, 1.50, y1, _vgrad(_bright(RED, 1.04), _lerpc(RED, RED_D, 0.35)), c=0.0)
        self._rect(blk, 1.30, y0, 1.50, y1, _hgrad(_alpha(RED_D, 0.0), _alpha(RED_D, 0.65)), c=0.0)
        # stripes under the block
        self._rect(sk, -0.5, y0 - 0.050, 1.12, y0 - 0.030, INK, c=0.0)
        self._rect(sk, 1.16, y0 - 0.050, 1.34, y0 - 0.030, BLUE, c=0.0)
        self._rect(sk, 1.37, y0 - 0.050, 1.42, y0 - 0.030, BLUE, c=0.0)
        ts = 0.158
        t1 = '极速羽球'
        w1 = self._tw(t1, ts)
        self._text(title_n, t1, MX, zc - 0.004, ts, fg=WHITE, center=True, italic=SK * 0.85,
                   shadow=(0.35, 0.0, 0.03, 0.35))
        cx0 = MX + w1 + 0.045
        w3 = self._tw('3D', 0.118) + 0.05
        chip = _skew(title_n, SK, 0, zc)
        self._rect(chip, cx0, -0.075, cx0 + w3, 0.075, WHITE, c=0.006)
        self._text(title_n, '3D', cx0 + w3 * 0.5, zc - 0.002, 0.118, fg=RED, align='center', center=True,
                   italic=SK * 0.85)
        ic = title_n.attachNewNode('icon')
        ic.setPos(min(1.36, cx0 + w3 + 0.16), 0, zc + 0.01)
        ic.setR(32)
        self._quad(ic, T['shuttle'], -0.062, -0.062, 0.062, 0.062, (1, 1, 1, 0.95))
        self._text(title_n, EVENT_NAME + '   ·   OFFICIAL GAME', MX, -0.082, 0.024, fg=INK2, center=True)
        sc_x = MX
        self._text(title_n, 'S M A S H    C O U R T', sc_x, -0.522, 0.030, fg=RED, center=True, italic=SK * 0.6)
        sw = self._tw('S M A S H    C O U R T', 0.030)
        self._rect(title_n, sc_x + sw + 0.03, -0.537, sc_x + sw + 0.034, -0.507, INK4, c=0.0)
        self._text(title_n, '单打 / 双打 · 与电脑一决高下', sc_x + sw + 0.064, -0.522, 0.030, fg=INK2, center=True)

        # ---- button column
        col = tl.attachNewNode('col')
        col.setTransparency(TransparencyAttrib.MAlpha)
        m['col'] = col
        BW, BH = 0.86, 0.084
        btns = []
        btns.append(self._button('menu', col, MX, -0.665, BW, 0.112, '开始比赛', on_start, style='primary',
                                 sub='START MATCH'))
        m['b_mode'] = self._button('menu', col, MX, -0.805, BW, BH, '模式', self._cycle_mode,
                                   value=self.settings.get('mode', MODES[0]), sub='MODE')
        btns.append(m['b_mode'])
        m['b_diff'] = self._button('menu', col, MX, -0.907, BW, BH, '难度', self._cycle_diff,
                                   value=self.settings.get('difficulty', '普通'), sub='DIFFICULTY')
        btns.append(m['b_diff'])
        m['diff_desc'] = self._text(col, '', MX + 0.04, -0.979, 0.028, fg=INK2, center=True)
        m['diff_dot'] = _skew(col, SK, 0, -0.979)
        self._rect(m['diff_dot'], MX + 0.012, -0.011, MX + 0.024, 0.011, RED, c=0.002)
        m['b_fmt'] = self._button('menu', col, MX, -1.049, BW, BH, '赛制', self._cycle_fmt,
                                  value=self.settings.get('format', FORMATS[1]), sub='FORMAT')
        btns.append(m['b_fmt'])
        m['b_view'] = self._button('menu', col, MX, -1.151, BW, BH, '视角', self._cycle_view,
                                   value=self.settings.get('view', VIEWS[0]), sub='CAMERA')
        btns.append(m['b_view'])
        m['b_hint'] = self._button('menu', col, MX, -1.253, BW, BH, '落点提示', self._toggle_hint,
                                   toggle=bool(self.settings.get('hint', True)), sub='LANDING HINT')
        btns.append(m['b_hint'])
        m['b_fs'] = self._button('menu', col, MX, -1.355, BW, BH, '全屏', self._toggle_fs,
                                 toggle=bool(self.settings.get('fullscreen', False)), sub='FULLSCREEN')
        btns.append(m['b_fs'])
        btns.append(self._button('menu', col, MX, -1.457, BW, BH, '操作说明', self._open_controls, sub='CONTROLS',
                                 arrow=True))
        btns.append(self._button('menu', col, MX, -1.559, BW, BH, '退出游戏', on_quit, style='danger', sub='QUIT'))
        m['btns'] = btns
        self._set_diff_desc()

        foot = col.attachNewNode('foot')
        _n, cw1 = self._chip(foot, MX, -1.895, 'F1', INK, scale=0.022)
        fx = MX + cw1 + 0.016
        self._text(foot, '游戏中随时查看操作说明', fx, -1.895, 0.026, fg=INK3, center=True)
        fx += self._tw('游戏中随时查看操作说明', 0.026) + 0.045
        _n, cw2 = self._chip(foot, fx, -1.895, 'Esc', INK, scale=0.022)
        self._text(foot, '暂停', fx + cw2 + 0.016, -1.895, 0.026, fg=INK3, center=True)
        m['foot'] = foot

        # ---- controls panel (hidden until 操作说明)
        cp = tl.attachNewNode('ctrl')
        cp.setTransparency(TransparencyAttrib.MAlpha)
        m['ctrl'] = cp
        px0, py1 = MX, -0.62
        pw = 0.98
        rsp_m = 0.066
        rows_h = rsp_m * len(CONTROL_ROWS)
        ph = 0.125 + rows_h + 0.15
        py0 = py1 - ph
        Card(cp, px0, py0, px0 + pw, py1, col=PAPER, shadow=0.30, border=LINE, c=0.008)
        hs = _skew(cp, SK, 0, py1 - 0.048)
        self._rect(hs, px0 - 0.02, -0.048, px0 + pw * 0.62, 0.048, INK, c=0.0)
        self._rect(hs, px0 + pw * 0.62 + 0.012, -0.048, px0 + pw * 0.62 + 0.05, 0.048, RED, c=0.0)
        self._text(cp, '操作说明', px0 + 0.05, py1 - 0.048, 0.046, fg=WHITE, center=True)
        self._text(cp, 'CONTROLS', px0 + 0.05 + self._tw('操作说明', 0.046) + 0.024, py1 - 0.050, 0.024,
                   fg=RED_L, center=True, italic=SK * 0.6)
        self._controls_rows(cp, px0 + 0.05, py1 - 0.16, 0.92, INK, sp=rsp_m, ds=0.033, dx=0.30,
                            band_w=pw - 0.06)
        self._text(cp, '注：' + CONTROL_NOTE, px0 + 0.05, py0 + 0.075, 0.028, fg=INK2, center=True)
        m['b_back'] = self._button('menu', cp, px0 + pw - 0.05 - 0.24, py0 + 0.075, 0.24, 0.072, '返回',
                                   self._close_controls, align='center')
        cp.stash()
        m['ctrl_open'] = False
        m['b_back'].set_enabled(False)

        L.show(speed=4.0)
        # entrance: paper sweeps in, title block slashes across, buttons stagger
        self._anim(0.55, lambda t: paper.setX(-1.6 * (1 - t)), owner='menu')
        self._anim(0.5, lambda t: (blk.setX(-1.8 * (1 - t)), blk.setSx(_lerp(0.6, 1.0, t))), delay=0.05,
                   owner='menu', ease=lambda k: ease_out_back(k, 1.2))
        title_n.setTransparency(TransparencyAttrib.MAlpha)
        self._anim(0.5, lambda t: title_n.setAlphaScale(t), owner='menu')
        for i, b in enumerate(btns):
            node = b.np
            x0 = node.getX()
            node.setTransparency(TransparencyAttrib.MAlpha)
            self._anim(0.42, (lambda n, xx: (lambda t: (n.setX(xx - 0.22 * (1 - t)), n.setAlphaScale(t))))(node, x0),
                       delay=0.16 + i * 0.045, owner='menu')

    def _menu_place_bg(self):
        m = self.menu
        if not m:
            return
        L, R, T, B = self._last_place or (-16 / 9.0, 16 / 9.0, 1, -1)
        H = T - B
        pw = 1.10
        slope = 0.155
        xb = L + pw                    # paper right edge at the bottom
        xt = xb + slope * H            # ... at the top
        ink = (0.0, 0.01, 0.03)
        m['p_shadow'].set([(xb, B), (xb + 0.10, B), (xt + 0.10, T), (xt, T)],
                          [ink + (0.30,), ink + (0.0,), ink + (0.0,), ink + (0.30,)])
        top = (1.0, 1.0, 1.0, 0.975)
        bot = (0.925, 0.93, 0.945, 0.975)
        m['p_body'].set([(L, B), (xb, B), (xt, T), (L, T)], [bot, bot, top, top])
        o1, o2 = 0.030, 0.056
        m['p_red'].set([(xb + o1, B), (xb + o2, B), (xt + o2, T), (xt + o1, T)], RED)
        hb = B + H * 0.58
        o3, o4 = 0.075, 0.087
        m['p_blue'].set([(xb + o3, B), (xb + o4, B), (xb + o4 + slope * (hb - B), hb), (xb + o3 + slope * (hb - B), hb)],
                        BLUE)
        it = T - H * 0.30
        o5, o6 = 0.075, 0.082
        m['p_ink'].set([(xb + o5 + slope * (it - B), it), (xb + o6 + slope * (it - B), it), (xt + o6, T), (xt + o5, T)],
                       INK)
        # pale watermark
        mk = m['p_mark']
        for c in mk.getChildren():
            c.removeNode()
        self._text(mk, 'SMASH', L + 0.04, B + 0.16, 0.30, fg=(0.0, 0.02, 0.08, 0.040), italic=SK)
        # bottom vignette on the arena side
        m['p_vig'].set(L, B, R, B + 0.32, 0.0, _vgrad((0, 0, 0, 0), (0, 0.01, 0.03, 0.30)))
        m['bg_key'] = self._last_place

    def _update_menu(self, dt):
        m = self.menu
        if m.get('bg_key') != self._last_place:
            self._menu_place_bg()

    def _set_diff_desc(self):
        d = self.settings.get('difficulty', '普通')
        self.menu['diff_desc'].setText(DIFF_DESC.get(d, ''))
        self.menu['diff_desc'].setFg(RED_D if d == '自适应' else INK2)

    def _changed(self):
        if self._on_change:
            self._on_change(dict(self.settings))

    def _cycle_diff(self):
        cur = self.settings.get('difficulty', '普通')
        i = DIFFS.index(cur) if cur in DIFFS else 0
        self.settings['difficulty'] = DIFFS[(i + 1) % len(DIFFS)]
        self.menu['b_diff'].set_value(self.settings['difficulty'])
        self._set_diff_desc()
        self._changed()

    def _cycle_fmt(self):
        cur = self.settings.get('format', FORMATS[1])
        i = FORMATS.index(cur) if cur in FORMATS else 0
        self.settings['format'] = FORMATS[(i + 1) % len(FORMATS)]
        self.menu['b_fmt'].set_value(self.settings['format'])
        self._changed()

    def sync_setting(self, key, value):
        """A setting changed outside the menu (e.g. M key): keep the menu's copy and button in step."""
        s = getattr(self, 'settings', None)
        if s is None:
            return
        s[key] = value
        btn = (getattr(self, 'menu', None) or {}).get({'mode': 'b_mode', 'view': 'b_view'}.get(key, ''))
        if btn is not None:
            btn.set_value(value)

    def _cycle_mode(self):
        cur = self.settings.get('mode', MODES[0])
        i = MODES.index(cur) if cur in MODES else 0
        self.settings['mode'] = MODES[(i + 1) % len(MODES)]
        self.menu['b_mode'].set_value(self.settings['mode'])
        self._changed()

    def _cycle_view(self):
        cur = self.settings.get('view', VIEWS[0])
        i = VIEWS.index(cur) if cur in VIEWS else 0
        self.settings['view'] = VIEWS[(i + 1) % len(VIEWS)]
        self.menu['b_view'].set_value(self.settings['view'])
        self._changed()

    def _toggle_hint(self):
        self.settings['hint'] = not bool(self.settings.get('hint', True))
        self.menu['b_hint'].set_toggle(self.settings['hint'])
        self._changed()

    def _toggle_fs(self):
        self.settings['fullscreen'] = not bool(self.settings.get('fullscreen', False))
        self.menu['b_fs'].set_toggle(self.settings['fullscreen'])
        self._changed()

    def _open_controls(self):
        m = self.menu
        if m is None or m['ctrl_open']:
            return
        m['ctrl_open'] = True
        col, cp = m['col'], m['ctrl']
        for b in m['btns']:
            b.set_enabled(False)
        self._anim(0.22, lambda t: (col.setAlphaScale(1 - t), col.setX(-0.10 * t)), owner='menu',
                   done=lambda: col.stash())
        cp.unstash()
        m['b_back'].set_enabled(True)
        self._anim(0.35, lambda t: (cp.setAlphaScale(t), cp.setX(0.12 * (1 - t))), delay=0.1, owner='menu')

    def _close_controls(self):
        m = self.menu
        if m is None or not m['ctrl_open']:
            return
        m['ctrl_open'] = False
        col, cp = m['col'], m['ctrl']
        m['b_back'].set_enabled(False)
        self._anim(0.2, lambda t: (cp.setAlphaScale(1 - t), cp.setX(0.10 * t)), owner='menu',
                   done=lambda: cp.stash())
        col.unstash()
        for b in m['btns']:
            b.set_enabled(True)
        self._anim(0.3, lambda t: (col.setAlphaScale(t), col.setX(-0.10 * (1 - t))), delay=0.08, owner='menu')

    def hide_menu(self):
        if self.menu is None:
            return
        L = self.L['menu']

        def gone():
            self._kill_anims('menu')
            L.clear()
            self.menu = None
        L.hide(speed=5.0, on_hidden=gone)
