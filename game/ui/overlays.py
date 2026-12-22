"""UI part: pause and match-end screens."""
from panda3d.core import TransparencyAttrib
from .textures import FS, _textures
from .theme import (
    BLUE, BLUE_D, EVENT_NAME, INK, INK2, INK3, LINE, RED, RED_D, SK, WHITE, _alpha, _bright, _lerp,
    _lerpc, ease_out_back)
from .widgets import Card, Slice9, _skew, _vgrad


class OverlayPart:
    # ================================================================== modal screens
    def _modal_dim(self, layer, alpha=0.6, accent=None, accent2=None):
        T = _textures()
        d = Slice9(layer.bg, T['sharp'], FS)
        d.set(-4, -2, 4, 2, 0, (0.02, 0.03, 0.06, alpha))
        if accent is not None:
            band = layer.a['c'].attachNewNode('band')
            band.setR(-14)
            self._rect(band, -4.0, -0.26, 4.0, 0.16, _alpha(accent, 0.88), c=0.0)
            self._rect(band, -4.0, 0.19, 4.0, 0.212, _alpha(WHITE, 0.85), c=0.0)
            self._rect(band, -4.0, -0.315, 4.0, -0.29, _alpha(accent2 or INK, 0.95), c=0.0)
            return d, band
        return d, None

    def show_pause(self, on_resume, on_restart, on_menu):
        L = self.L['pause']
        self._kill_anims('pause')
        L.clear()
        _d, band = self._modal_dim(L, 0.55, accent=RED, accent2=BLUE)
        c = L.a['c']
        box = c.attachNewNode('box')
        box.setTransparency(TransparencyAttrib.MAlpha)
        w = 0.90
        y0, y1 = -0.40, 0.40
        Card(box, -w / 2, y0, w / 2, y1, col=_vgrad(WHITE, (0.94, 0.945, 0.955, 1)), shadow=0.45, c=0.010,
             sh_off=(0.016, -0.024), sh_spread=0.07)
        hsk = _skew(box, SK, 0, 0.36)
        self._rect(hsk, -w / 2 - 0.06 + 0.018, -0.085 - 0.018, 0.12 + 0.018, 0.085 - 0.018, (0.0, 0.01, 0.03, 0.30),
                   c=0.0)
        self._rect(hsk, -w / 2 - 0.06, -0.085, 0.12, 0.085, _vgrad(_bright(RED, 1.05), _lerpc(RED, RED_D, 0.4)), c=0.004)
        self._rect(hsk, 0.14, -0.085, 0.175, 0.085, INK, c=0.0)
        self._text(box, '暂停', -w / 2 + 0.02, 0.36, 0.105, fg=WHITE, center=True, italic=SK * 0.8)
        self._text(box, 'GAME', 0.215, 0.385, 0.026, fg=INK3, center=True, italic=SK * 0.6)
        self._text(box, 'PAUSED', 0.215, 0.345, 0.034, fg=INK, center=True, italic=SK * 0.6)
        bw, bh = 0.64, 0.094
        self._button('pause', box, -bw / 2, 0.135, bw, bh, '继续游戏', on_resume, style='primary', align='center',
                     text_scale=0.046)
        self._button('pause', box, -bw / 2, 0.005, bw, bh, '重新开始', on_restart, align='center')
        self._button('pause', box, -bw / 2, -0.125, bw, bh, '返回主菜单', on_menu, align='center')
        fz = -0.30
        cw_ = self._tw('Esc', 0.020) + 0.032
        tx = self._tw('按      继续比赛', 0.028)
        x = -tx * 0.5
        self._text(box, '按', x, fz, 0.028, fg=INK3, center=True)
        self._chip(box, x + self._tw('按 ', 0.028), fz, 'Esc', INK, scale=0.020)
        self._text(box, '继续比赛', x + self._tw('按 ', 0.028) + cw_ + 0.012, fz, 0.028, fg=INK3, center=True)
        L.show(speed=7.0)
        self._anim(0.32, lambda t: (box.setScale(_lerp(0.9, 1.0, t)), box.setZ(-0.05 * (1 - t))), owner='pause',
                   ease=ease_out_back)
        if band is not None:
            self._anim(0.40, lambda t: band.setX(-3.0 * (1 - t)), owner='pause')

    def hide_pause(self):
        L = self.L['pause']
        if L.visible:
            L.hide(speed=8.0, on_hidden=lambda: (self._kill_anims('pause'), L.clear()))

    def show_end(self, won, stats, on_again, on_menu):
        self.log.append(('show_end', (won, dict(stats or {}))))
        L = self.L['end']
        self._kill_anims('end')
        L.clear()
        tc = RED if won else BLUE
        tcd = RED_D if won else BLUE_D
        _d, band = self._modal_dim(L, 0.62, accent=tc, accent2=INK if won else RED)
        stats = dict(stats or {})
        c = L.a['c']
        box = c.attachNewNode('box')
        box.setTransparency(TransparencyAttrib.MAlpha)
        rows = [(str(k), str(v)) for k, v in stats.items() if k != '比分']
        sc = str(stats.get('比分', ''))
        row_h = 0.066
        w = 1.24
        z_score = -0.42
        z_div = -0.50 if sc else -0.36
        z_tab = z_div - 0.085
        table_bot = z_tab - len(rows) * row_h
        H = -(table_bot - 0.19)
        ytop = min(0.95, H * 0.5 + 0.06)
        inner = box.attachNewNode('inner')
        inner.setZ(ytop)
        Card(inner, -w / 2, -H, w / 2, -0.12, col=_vgrad(WHITE, (0.95, 0.955, 0.965, 1)), shadow=0.45, c=0.010,
             sh_off=(0.016, -0.024), sh_spread=0.07)
        # hero block
        hero = inner.attachNewNode('hero')
        hsk = _skew(hero, SK, 0, -0.17)
        hx0, hx1 = -w / 2 - 0.08, w / 2 - 0.02
        self._rect(hsk, hx0 + 0.018, -0.15 - 0.016, hx1 + 0.018, 0.15 - 0.016, (0.0, 0.01, 0.03, 0.22), c=0.0)
        self._rect(hsk, hx0, -0.15, hx1, 0.15, _vgrad(_bright(tc, 1.06), _lerpc(tc, tcd, 0.45)), c=0.005)
        self._rect(hsk, hx1 + 0.016, -0.15, hx1 + 0.05, 0.15, INK, c=0.0)
        self._rect(hsk, hx1 + 0.062, -0.15, hx1 + 0.074, 0.15, tc, c=0.0)
        self._rect(hsk, hx0, -0.15, hx0 + 0.035, 0.15, INK, c=0.0)
        title = '胜利！' if won else '惜败'
        tn = hero.attachNewNode('title')
        tn.setPos(-w / 2 + 0.05, 0, -0.17)
        self._text(tn, title, 0, 0, 0.175, fg=WHITE, center=True, italic=SK * 0.85, shadow=(0, 0, 0.03, 0.25))
        self._text(hero, 'VICTORY' if won else 'DEFEAT', w / 2 - 0.09, -0.135, 0.062, fg=WHITE, align='right',
                   center=True, italic=SK * 0.85)
        self._text(hero, EVENT_NAME + ' · ' + ('冠军' if won else '再接再厉'), w / 2 - 0.105, -0.215, 0.024,
                   fg=(1, 1, 1, 0.85), align='right', center=True)
        if sc:
            self._text(inner, sc, 0, z_score, 0.085, fg=INK, align='center', center=True, italic=SK * 0.8)
            half = self._tw(sc, 0.085) * 0.5
            for x0, col, name, al in ((-half - 0.07, RED, '你', 'right'), (half + 0.07, BLUE, '电脑', 'left')):
                self._chip(inner, x0, z_score, name, col, scale=0.034, padx=0.03, align=al)
        tx0, tx1 = -w / 2 + 0.07, w / 2 - 0.07
        self._rect(inner, tx0, z_div, tx1, z_div + 0.003, LINE, c=0.0)
        self._rect(inner, tx0, z_div, tx0 + 0.12, z_div + 0.005, tc, c=0.0)
        if rows:
            self._text(inner, '比赛数据', tx0 + 0.02, z_div - 0.045, 0.030, fg=INK, center=True)
            self._text(inner, 'MATCH STATS', tx0 + 0.04 + self._tw('比赛数据', 0.030), z_div - 0.046, 0.019, fg=INK3,
                       center=True)
            hx = tx1 - 0.03
            self._text(inner, '电脑', hx, z_div - 0.045, 0.026, fg=BLUE, align='right', center=True)
            hx -= self._tw('电脑', 0.026) + 0.014
            self._text(inner, '/', hx, z_div - 0.045, 0.026, fg=INK3, align='right', center=True)
            hx -= self._tw('/', 0.026) + 0.014
            self._text(inner, '你', hx, z_div - 0.045, 0.026, fg=RED, align='right', center=True)
        z = z_tab
        for i, (k, v) in enumerate(rows):
            if i % 2 == 0:
                self._rect(inner, tx0, z - row_h, tx1, z, (0.0, 0.02, 0.06, 0.045), c=0.004)
            cz = z - row_h * 0.5
            self._text(inner, k, tx0 + 0.03, cz, 0.033, fg=INK2, center=True)
            self._text(inner, v, tx1 - 0.03, cz, 0.036, fg=INK, align='right', center=True)
            z -= row_h
        bw, bh = 0.46, 0.094
        by = -H + 0.095
        self._button('end', inner, -bw - 0.03, by, bw, bh, '再来一局', on_again, style='primary', align='center',
                     text_scale=0.044)
        self._button('end', inner, 0.03, by, bw, bh, '返回主菜单', on_menu, align='center')
        L.show(speed=4.0)
        box.setZ(-0.12)
        self._anim(0.45, lambda t: box.setZ(-0.12 * (1 - t)), owner='end')
        self._anim(0.45, lambda t: (hero.setX(-2.4 * (1 - t))), delay=0.05, owner='end',
                   ease=lambda k: ease_out_back(k, 1.2))
        self._anim(0.55, lambda t: tn.setScale(_lerp(1.6, 1.0, t)), delay=0.2, owner='end', ease=ease_out_back)
        if band is not None:
            self._anim(0.5, lambda t: band.setX(3.0 * (1 - t)), owner='end')

    def hide_end(self):
        L = self.L['end']
        if L.visible:
            L.hide(speed=6.0, on_hidden=lambda: (self._kill_anims('end'), L.clear()))
