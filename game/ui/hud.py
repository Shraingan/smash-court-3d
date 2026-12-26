"""UI part: in-game HUD around the score bug: stamina cards, prompt, shot hint, controls panel.

Same broadcast language as scorebug.py / lower.py: flat navy panels laid out in design pixels, a team
colour or gold edge, white values."""
import math
from panda3d.core import TransparencyAttrib
from .theme import (
    CONTROL_COLS, CONTROL_TIPS, GOLD, HAIR, MIST, NAVY, NAVY_D, NAVY_L, NAVY_T, ORANGE, PX, TEAM, TEAM_D,
    WHITE, _alpha, _approach, _bright, _clamp, ease_out_cubic)
from .widgets import Box, _vgrad

MX, MY = 0.074, 0.067                # screen margins
ST_W, ST_H = 404, 66                 # player stamina card
ST_BAR = (88, 304, 16, 28)
AI_W, AI_H = 300, 46
AI_BAR = (-226, -96, -28, -20)
SPENT = (0.48, 0.52, 0.64, 1.0)      # stamina too low for any attack


class HudPart:
    # ================================================================== HUD
    def _ensure_hud(self):
        if self.hud is not None:
            return
        self.hud = {}
        self._build_bug()
        self._build_stamina()
        self._build_minimap()
        self._build_prompt()
        self._build_controls()
        self._apply_stamina()

    def _build_stamina(self):
        h, L = self.hud, self.L['hud']
        # ---- player (bottom left), origin = bottom-left corner of the card
        st = h['st'] = self._px(L.a['bl'], 'stam', MX, MY)
        x0, x1, y0, y1 = ST_BAR
        base = st.attachNewNode('base')
        Box(base, 0, 0, ST_W, ST_H, _vgrad(NAVY_T, NAVY))
        Box(base, 0, 0, 6, ST_H, TEAM['P'])
        Box(base, x0, y0, x1, y1, NAVY_L)
        self._label(base, '耐力', 24, ST_H * 0.5, 22)
        self._bake(base)
        h['st_flash'] = Box(st, 0, 0, ST_W, ST_H, _alpha(TEAM['P'], 0.75))
        h['st_flash'].np.hide()
        h['ghost'] = Box(st, x0, y0, x1, y1, (1.0, 0.72, 0.70, 0.9))
        h['fill'] = Box(st, x0, y0, x1, y1, TEAM['P'])
        h['ticks'] = {}
        for key, lbl, dx, al in (('smash', '杀', 1, 'right'), ('jump', '跳杀', -1, 'left')):
            n = st.attachNewNode('tick_' + key)
            Box(n, -1, y0 - 4, 1, y1 + 7, WHITE)
            self._label(n, lbl, dx, y1 + 18, 15, align=al)
            self._bake(n)
            h['ticks'][key] = n
        h['st_val'] = self._text(st, '100', ST_W - 18, ST_H * 0.5, 36, fg=WHITE, align='right', center=True)
        h['stam'] = {'p': 100.0, 'p_disp': 100.0, 'ghost': 100.0, 'ghost_hold': 0.0, 'ai': 100.0,
                     'ai_disp': 100.0, 'max': 100.0, 'smash': 30.0, 'jump': 50.0}
        h['flash_t'] = 0.0
        # shot hint above the card, stamina warning above the hint
        for key, z, bar in (('shot', ST_H + 8, GOLD), ('warn', ST_H + 46, NAVY_D)):
            n = h[key] = st.attachNewNode(key)
            n.setZ(z)
            n.setTransparency(TransparencyAttrib.MAlpha)
            h[key + '_bg'] = Box(n, 0, 0, 10, 30, NAVY if key == 'shot' else _vgrad(TEAM['P'], TEAM_D['P']))
            Box(n, 0, 0, 5, 30, bar)
            h[key + '_txt'] = self._text(n, '', 18, 15, 17, fg=WHITE, center=True)
            self._fader(key, n)
        h['warn_t0'] = 0.0

        # ---- computer (top right), origin = top-right corner
        ai = h['ai'] = self._px(L.a['tr'], 'ai', -MX, -MY)
        x0, x1, y0, y1 = AI_BAR
        base = ai.attachNewNode('base')
        Box(base, -AI_W, -AI_H, 0, 0, _vgrad(NAVY_T, NAVY))
        Box(base, -6, -AI_H, 0, 0, TEAM['A'])
        Box(base, x0, y0, x1, y1, NAVY_L)
        self._bake(base)
        h['ai_fill'] = Box(ai, x0, y0, x1, y1, TEAM['A'])
        h['ai_name'] = self._text(ai, self._team_names['A'][0], -20, -AI_H * 0.5, 19, fg=WHITE, align='right',
                                  center=True)
        h['ai_val'] = self._text(ai, '100', -AI_W + 60, -AI_H * 0.5, 25, fg=WHITE, align='right', center=True)

    def _fader(self, key, node):
        """Register a panel that fades with hud[key + '_t'] (0 hidden, 1 shown)."""
        self.hud[key + '_a'] = self.hud[key + '_t'] = 0.0
        node.setAlphaScale(0)
        node.stash()

    def _build_prompt(self):
        h = self.hud
        pr = h['prompt'] = self._px(self.L['hud'].a['bc'], 'prompt', 0, 26 * PX)
        h['prompt_bg'] = Box(pr, -10, 0, 10, 40, NAVY)
        h['prompt_ln'] = Box(pr, -10, 0, 10, 2, GOLD)
        h['prompt_txt'] = self._text(pr, '', 0, 21, 20, fg=WHITE, align='center', center=True)
        self._fader('prompt', pr)

    def _build_controls(self):
        h = self.hud
        cw = h['ctrl'] = self._px(self.L['hud'].a['br'], 'ctrl', -MX, MY, 1.12)
        w, hh, rh, tips = 352, 28, 27, 50
        top = tips + 10 + rh * len(CONTROL_COLS[0]) + 6 + hh
        n = cw.attachNewNode('base')
        Box(n, -w, 0, 0, top - hh, _alpha(NAVY, 0.86))
        Box(n, -w, top - hh, 0, top, _alpha(NAVY_D, 0.94))
        Box(n, -w, top - hh, 0, top - hh + 1.5, GOLD)
        Box(n, -w + 14, tips + 2, -14, tips + 3, HAIR)
        self._label(n, '操作说明', -w + 14, top - hh * 0.5, 15)
        self._label(n, 'F1 隐藏', -14, top - hh * 0.5, 13, MIST, 'right')
        for rows, kx, dx in zip(CONTROL_COLS, (-w + 14, -w + 158), (62, 34)):
            y = top - hh - 7 - rh * 0.5
            for key, desc in rows:
                kw = max(22, self._tw(key, 13) + 12)
                Box(n, kx, y - 11, kx + kw, y + 11, (0, 0, 0, 0.55))
                Box(n, kx, y - 9, kx + kw, y + 11, _vgrad((0.24, 0.28, 0.50, 1), NAVY_L))
                self._label(n, key, kx + kw * 0.5, y + 1, 13, align='center')
                self._label(n, desc, kx + dx, y, 15)
                y -= rh
        self._label(n, CONTROL_TIPS[0], -w + 14, 36, 13.5, GOLD)
        self._label(n, CONTROL_TIPS[1], -w + 14, 14, 13.5, MIST)
        self._bake(n)
        h['ctrl_on'] = True
        self._fader('ctrl', cw)
        h['ctrl_t'] = 1.0
        cw.unstash()

    def show_hud(self):
        self._ensure_hud()
        h = self.hud
        self._kill_anims('hud')
        self._lower_clear()
        for key in ('shot', 'prompt', 'warn'):
            h[key + '_a'] = h[key + '_t'] = 0.0
            h[key].setAlphaScale(0)
            h[key].stash()
        h['warn_t0'] = h['flash_t'] = 0.0
        self.L['hud'].show(speed=12.0)
        st, ai = h['st'], h['ai']
        self._bug_build_on()
        self._anim(0.45, lambda t: (st.setX(MX - 0.30 * (1 - t)), st.setAlphaScale(t)), delay=0.25, owner='hud')
        self._anim(0.45, lambda t: (ai.setX(-MX + 0.30 * (1 - t)), ai.setAlphaScale(t)), delay=0.25, owner='hud')

    def hide_hud(self):
        if self.hud is not None:
            self.L['hud'].hide(speed=6.0, on_hidden=self._lower_clear)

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

    def _apply_stamina(self):
        h = self.hud
        s = h['stam']
        mx = max(s['max'], 1e-3)
        x0, x1, y0, y1 = ST_BAR

        def fill(box, lo, hi, col, geo):
            a, b, z0, z1 = geo
            if hi > lo + 0.002:
                box.np.show()
                box.rect(a + (b - a) * lo, z0, a + (b - a) * hi, z1, col)
            else:
                box.np.hide()
        v = s['p_disp']
        f = _clamp(v / mx)
        col = TEAM['P'] if v >= s['jump'] else (ORANGE if v >= s['smash'] else SPENT)
        fill(h['fill'], 0.0, f, _vgrad(_bright(col, 1.12), col), ST_BAR)
        fill(h['ghost'], f, _clamp(s['ghost'] / mx), (1.0, 0.72, 0.70, 0.9), ST_BAR)
        self._st(h['st_val'], '%d' % int(round(v)))
        self._sf(h['st_val'], WHITE if v >= s['smash'] else (1.0, 0.45, 0.45, 1.0))
        for key, n in h['ticks'].items():
            n.setX(x0 + (x1 - x0) * _clamp(s[key] / mx))
            n.setAlphaScale(1.0 if s['p'] >= s[key] else 0.40)
        v = s['ai_disp']
        col = TEAM['A'] if v >= s['smash'] else SPENT
        fill(h['ai_fill'], 0.0, _clamp(v / mx), _vgrad(_bright(col, 1.15), col), AI_BAR)
        self._st(h['ai_val'], '%d' % int(round(v)))

    def flash_stamina(self, msg=None):
        self._ensure_hud()
        self.log.append(('flash_stamina', (msg,)))
        self._chip_text('warn', msg or '耐力不足，无法杀球')
        self.hud['flash_t'] = 0.55
        self.hud['warn_t0'] = 1.4

    # ================================================================== per frame
    def _update_hud(self, dt):
        h = self.hud
        s = h['stam']
        for k, rate in (('p', 10.0), ('ai', 8.0)):
            s[k + '_disp'] = _approach(s[k + '_disp'], s[k], rate, dt)
            if abs(s[k + '_disp'] - s[k]) < 0.05:
                s[k + '_disp'] = s[k]
        if s['p'] >= s['ghost']:
            s['ghost'] = s['p_disp']
            s['ghost_hold'] = 0.0
        elif s['ghost_hold'] > 0:
            s['ghost_hold'] -= dt
        else:
            s['ghost'] = max(s['p_disp'], s['ghost'] - s['max'] * 0.9 * dt)
        self._apply_stamina()
        if h['flash_t'] > 0:                      # refused stroke: the card pulses red
            h['flash_t'] = max(0.0, h['flash_t'] - dt)
            fl = h['st_flash'].np
            fl.show() if h['flash_t'] > 0 else fl.hide()
            fl.setAlphaScale(h['flash_t'] / 0.55 * (0.6 + 0.4 * math.sin(self._time * 30)))
        if h['warn_t0'] > 0:
            h['warn_t0'] -= dt
            if h['warn_t0'] <= 0:
                h['warn_t'] = 0.0
        self._update_bug(dt)
        self._update_lower(dt)
        # fading panels
        for key in ('shot', 'warn', 'prompt', 'ctrl', 'mm', 'sg'):
            a, t = h[key + '_a'], h[key + '_t']
            if a != t:
                node = h[key]
                a = _approach(a, t, 12.0, dt)
                if abs(a - t) < 0.01:
                    a = t
                h[key + '_a'] = a
                node.setAlphaScale(a)
                if key in ('shot', 'warn'):
                    node.setX(-22 * (1 - a))
                elif key == 'ctrl':
                    node.setX(-MX + 0.05 * (1 - ease_out_cubic(a)))
                if a <= 0:
                    node.stash()
        if h['mm_t'] > 0 and not h['mm_land'].isHidden():
            h['mm_land'].setScale(1.0 + 0.15 * math.sin(self._time * 8.0))

    # ---- prompt / hint / controls
    def set_prompt(self, text):
        self._ensure_hud()
        h = self.hud
        if not text:
            h['prompt_t'] = 0.0
            self._lower_serve()
            return
        if getattr(h['prompt_txt'], '_ui_txt', None) != text:
            self._st(h['prompt_txt'], text)
            w = self._tw(text, 20) * 0.5 + 28
            h['prompt_bg'].rect(-w, 0, w, 40, _vgrad(_alpha(NAVY_T, 0.96), _alpha(NAVY, 0.96)))
            h['prompt_ln'].rect(-w, 0, w, 2)
        h['prompt'].unstash()
        h['prompt_t'] = 1.0

    def _chip_text(self, key, text):
        h = self.hud
        if getattr(h[key + '_txt'], '_ui_txt', None) != text:
            self._st(h[key + '_txt'], text)
            h[key + '_bg'].rect(0, 0, 18 + self._tw(text, 17) + 16, 30)
        h[key].unstash()
        h[key + '_t'] = 1.0

    def set_shot_hint(self, text):
        self._ensure_hud()
        if text:
            self._chip_text('shot', text)
        else:
            self.hud['shot_t'] = 0.0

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
