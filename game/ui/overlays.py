"""UI part: pause panel and the match result board."""
import re
from panda3d.core import TransparencyAttrib
from .textures import SOFT_F, _textures
from .theme import (
    EVENT_NAME, EVENT_ROUND, GOLD, HAIR, MIST, NAVY, NAVY_D, NAVY_L, NAVY_T, PX, TEAM, TEAM_D, WHITE,
    _alpha)
from .widgets import Box, Slice9, _hgrad, _vgrad

PAIR = re.compile(r'^\s*(\d+)(/\d+)?\s*[/:]\s*(\d+)(/\d+)?\s*$')     # "3 / 5", "21 : 17", "1/2  /  0/3"
HEAD = 42


class OverlayPart:
    # ================================================================== modal screens
    def _modal(self, name, w, h, head_r, tint):
        """Dimmed background plus a centred panel of w x h pixels with the event header.
        Returns (box in screen units, px node with its origin at the panel's top centre)."""
        L = self.L[name]
        self._kill_anims(name)
        L.clear()
        Box(L.bg, -4, -4, 4, 4, (0.012, 0.016, 0.050, 0.66))
        box = L.a['c'].attachNewNode('box')
        pane = self._px(box, 'pane', 0, h * 0.5 * PX)
        sh = Slice9(pane, _textures()['soft'], SOFT_F)
        sh.set(-w / 2 - 50, -h - 60, w / 2 + 50, 40, 70, (0.0, 0.0, 0.02, 0.55))
        body = pane.attachNewNode('body')
        base = body.attachNewNode('base')
        Box(base, -w / 2, -h, w / 2, -HEAD, _vgrad(NAVY_T, NAVY))
        Box(base, -w / 2, -HEAD - 100, w / 2, -HEAD, _hgrad(_alpha(tint, 0.85), _alpha(tint, 0.0)))
        Box(base, -w / 2, -HEAD, w / 2, 0, NAVY_D)
        Box(base, -w / 2, -HEAD, w / 2, -HEAD + 2, GOLD)
        mx = self._mark(base, -w / 2 + 24, -HEAD * 0.5, 20)
        self._label(base, EVENT_NAME, -w / 2 + 24 + mx + 9, -HEAD * 0.5, 18)
        self._label(base, head_r, w / 2 - 24, -HEAD * 0.5, 16, MIST, 'right')
        self._bake(base)
        self._anim(0.45, lambda t: (self._clip(body, -w / 2, -h * t, w / 2, 0), sh.np.setAlphaScale(t)), owner=name,
                   done=body.clearScissor)
        return box, body

    def _modal_part(self, name, body, delay, dx=-26):
        """Fading, sliding content group; returns the static node to fill (and _bake) inside it."""
        n = body.attachNewNode('part')
        n.setTransparency(TransparencyAttrib.MAlpha)
        self._anim(0.40, lambda t: (n.setX(dx * (1 - t)), n.setAlphaScale(t)), delay=delay, owner=name)
        return n.attachNewNode('static')

    def _modal_buttons(self, name, box, items, delay):
        """items: (x, y, w, h, text, command, primary) in screen units."""
        n = box.attachNewNode('buttons')
        n.setTransparency(TransparencyAttrib.MAlpha)
        for x, y, w, h, text, cmd, primary in items:
            self._button(name, n, x, y, w, h, text, cmd, style='primary' if primary else 'normal', align='center',
                         text_scale=0.040, flat=True)
        self._anim(0.35, n.setAlphaScale, delay=delay, owner=name)

    def show_pause(self, on_resume, on_restart, on_menu):
        s = (self.bug or {}).get('s')
        w, h = 560, 478 if s else 390
        box, body = self._modal('pause', w, h, self._event_sub, NAVY_L)
        head = self._modal_part('pause', body, 0.10)
        self._label(head, '比赛暂停', -w / 2 + 40, -HEAD - 52, 42)
        self._label(head, 'PAUSED', w / 2 - 40, -HEAD - 56, 20, MIST, 'right')
        self._bake(head)
        top = HEAD + 100
        if s:                                   # current score strip
            row = self._modal_part('pause', body, 0.18)
            cz = -top - 34
            Box(row, -w / 2 + 40, cz - 30, w / 2 - 40, cz + 30, NAVY_D)
            for side, d, al in (('P', -1, 'left'), ('A', 1, 'right')):
                x = d * (w / 2 - 40)
                Box(row, min(x, x - d * 6), cz - 30, max(x, x - d * 6), cz + 30, TEAM[side])
                Box(row, d * 34 - 30, cz - 22, d * 34 + 30, cz + 22, WHITE)
                name = self._team_names[side][0]
                self._label(row, name, x - d * 22, cz, min(24, 24 * 130 / self._tw(name, 24)), WHITE, al)
                self._label(row, str(s[side]), d * 34, cz, 30, NAVY, 'center')
            self._bake(row)
            top += 88
        y = (h * 0.5 - top - 34) * PX
        bw, bh, gap = (w - 80) * PX, 54 * PX, 66 * PX
        self._modal_buttons('pause', box, [(-bw / 2, y - i * gap, bw, bh, text, cmd, i == 0) for i, (text, cmd) in
                                           enumerate((('继续比赛', on_resume), ('重新开始', on_restart),
                                                      ('返回主菜单', on_menu)))], 0.18)
        self._label(self._modal_part('pause', body, 0.25, 0), '按 Esc 继续比赛', 0, -h + 26, 15, MIST, 'center')
        self.L['pause'].show(speed=8.0)

    def hide_pause(self):
        L = self.L['pause']
        if L.visible:
            L.hide(speed=8.0, on_hidden=lambda: (self._kill_anims('pause'), L.clear()))

    # ================================================================== result board
    def _end_games(self, stats):
        """Every finished game as (P, A) plus the games won; the score bug has seen all but the last one."""
        def pair(key):
            m = PAIR.match(stats.pop(key, ''))
            return (int(m[1]), int(m[3])) if m else None
        won, last = pair('局分'), pair('末局比分') or pair('比分')
        games = list(((self.bug or {}).get('s') or {}).get('hist', ()))
        if last:
            games.append(last)
        if won:
            games = games[:max(1, sum(won))]
        else:
            won = (sum(p > a for p, a in games), sum(a > p for p, a in games))
        return games, won

    def show_end(self, won, stats, on_again, on_menu):
        self.log.append(('show_end', (won, dict(stats or {}))))
        stats = {str(k): str(v) for k, v in (stats or {}).items()}
        games, total = self._end_games(stats)
        bars = [(re.sub(r'\s*\(.*\)', '', k), PAIR.match(v)) for k, v in stats.items() if PAIR.match(v)]
        info = ['%s  %s' % kv for kv in stats.items() if not PAIR.match(kv[1])]
        w, hero, cap, row, sr = 1000, 100, 34, 58, 42
        z_rows = HEAD + hero + cap
        z_stats = z_rows + 2 * row + 24
        z_info = z_stats + sr * len(bars) + 14
        h = z_info + (44 if info else 0) + 88
        winner = 'P' if won else 'A'
        box, body = self._modal('end', w, h, '%s · %s · 比赛结束' % (self._event_sub, EVENT_ROUND), TEAM[winner])
        x0, x1 = -w / 2, w / 2

        n = self._modal_part('end', body, 0.15)
        cz = -HEAD - hero * 0.5
        self._label(n, '胜利' if won else '惜败', x0 + 40, cz, 62)
        self._label(n, 'VICTORY' if won else 'DEFEAT', x0 + 40 + self._tw('胜利', 62) + 26, cz - 8, 26,
                    _alpha(WHITE, 0.75))
        self._label(n, '%s  夺得冠军' % self._team_names[winner][0], x1 - 40, cz, 24, GOLD, 'right')
        self._bake(n)

        # game-by-game table
        cw, tw_ = 78, 96
        x_tot = x1 - 40 - tw_
        x_g = x_tot - cw * len(games)
        n = self._modal_part('end', body, 0.24, 0)
        cz = -HEAD - hero - cap * 0.5 - 2
        self._label(n, '总比分', x0 + 40, cz, 16, MIST)
        self._label(n, '局分', x_tot + tw_ * 0.5, cz, 16, GOLD, 'center')
        for i in range(len(games)):
            self._label(n, '第%d局' % (i + 1), x_g + cw * (i + 0.5), cz, 16, MIST, 'center')
        for j, side in enumerate('PA'):
            n = self._modal_part('end', body, 0.28 + 0.08 * j)
            y1 = -z_rows - j * row - (2 if j else 0)
            y0, cz = y1 - row + 2, y1 - row * 0.5 + 1
            Box(n, x0 + 40, y0, x_tot, y1, NAVY_D)
            Box(n, x_tot, y0, x1 - 40, y1, _vgrad(TEAM[side], TEAM_D[side]) if side == winner else NAVY_L)
            Box(n, x0 + 40, y0, x0 + 46, y1, TEAM[side])
            self._emblem(n, side, x0 + 58, cz - 19, 38)
            name, tag = self._team_names[side]
            self._label(n, name, x0 + 114, cz, 28, WHITE if side == winner else MIST)
            self._label(n, tag, x0 + 114 + self._tw(name, 28) + 14, cz - 2, 15, MIST)
            for i, g in enumerate(games):
                v, o = g[j], g[1 - j]
                self._label(n, str(v), x_g + cw * (i + 0.5), cz, 30, WHITE if v > o else _alpha(MIST, 0.75), 'center')
            self._label(n, str(total[j]), x_tot + tw_ * 0.5, cz, 36, WHITE, 'center')
            self._bake(n)

        # statistics: bars grow outwards from the label column
        for i, (label, m) in enumerate(bars):
            n = self._modal_part('end', body, 0.42 + 0.05 * i, 0)
            cz = -z_stats - sr * (i + 0.5)
            vals = int(m[1]), int(m[3])
            texts = m[1] + (m[2] or ''), m[3] + (m[4] or '')
            Box(n, x0 + 40, cz - sr * 0.5, x1 - 40, cz - sr * 0.5 + 1, HAIR)
            self._label(n, label, 0, cz, 19, WHITE, 'center')
            for d, v, text, side in ((-1, vals[0], texts[0], 'P'), (1, vals[1], texts[1], 'A')):
                lead = v >= max(vals)
                a, b = d * 100, d * 380
                Box(n, min(a, b), cz - 5, max(a, b), cz + 5, (0, 0, 0, 0.35))
                self._label(n, text, d * (w / 2 - 40), cz, 24, WHITE if lead else MIST, 'left' if d < 0 else 'right')
                if v:
                    bar = Box(n, 0, cz - 5, 1, cz + 5, TEAM[side] if lead else _alpha(TEAM[side], 0.6))
                    reach = (b - a) * v / max(vals)
                    self._anim(0.7, (lambda br, x, r, y: lambda t: br.rect(min(x, x + r * t), y - 5, max(x, x + r * t),
                                                                           y + 5))(bar, a, reach, cz),
                               delay=0.55 + 0.05 * i, owner='end')
        if info:
            n = self._modal_part('end', body, 0.60, 0)
            self._label(n, '      '.join(info), 0, -z_info - 18, 18, MIST, 'center')
        bw, bh, y = 0.62, 0.100, (h * 0.5 - h + 50) * PX
        self._modal_buttons('end', box, [(-bw - 0.015, y, bw, bh, '再来一局', on_again, True),
                                         (0.015, y, bw, bh, '返回主菜单', on_menu, False)], 0.60)
        self.L['end'].show(speed=9.0)

    def hide_end(self):
        L = self.L['end']
        if L.visible:
            L.hide(speed=6.0, on_hidden=lambda: (self._kill_anims('end'), L.clear()))
