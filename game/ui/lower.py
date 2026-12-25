"""UI part: lower-third graphics (bottom centre): point banner, match introduction, game result.

One graphic at a time: a new one wipes in from the left while the previous one wipes out to the right.
All of them run on the timeline in _update_lower: panel wipe -> content slides in -> hold -> wipe out."""
from panda3d.core import TransparencyAttrib
from .textures import SOFT_F, _textures
from .theme import (
    EVENT_NAME, EVENT_ROUND, GOLD, MIST, NAVY, NAVY_D, NAVY_L, NAVY_T, PX, TEAM, TEAM_D, WHITE,
    _alpha, _c4, _team, ease_in_cubic, ease_out_cubic)
from .widgets import Box, Slice9, _hgrad, _vgrad

Z0 = 82                      # bottom edge above the window's lower border
T_IN, T_OUT = 0.50, 0.32


class LowerPart:
    # ================================================================== timeline
    def _lower_open(self, kind, w, h, hold):
        """New graphic of w x h pixels standing on z = 0, centred. Returns it; 'body' takes the panels."""
        busy = False
        for low in self._lows:
            if low['t'] <= 0:
                low['np'].removeNode()           # replaced before it was ever drawn
            else:
                low['hold'] = min(low['hold'], low['t'])
                busy = True
        self._lows = [low for low in self._lows if low['t'] > 0]
        n = self._px(self.L['hud'].a['bc'], 'lower', 0, Z0 * PX)
        sh = Slice9(n, _textures()['soft'], SOFT_F)
        low = dict(np=n, kind=kind, w=w, h=h, hold=hold, t=0.0, wait=0.12 if busy else 0.0, sh=sh,
                   body=n.attachNewNode('body'), parts=[])
        self._lows.append(low)
        return low

    def _lower_part(self, low, delay=0.0, dx=-24):
        """Content group that slides in by dx pixels `delay` s after the panel starts to open."""
        n = low['body'].attachNewNode('part')
        n.setTransparency(TransparencyAttrib.MAlpha)
        low['parts'].append((n, delay, dx))
        return n

    def _lower_done(self, low):
        """Static content is complete: merge it and show the first frame."""
        for c in low['body'].getChildren():
            self._bake(c)
        self._lower_apply(low)

    def _lower_apply(self, low):
        t, w = low['t'] - low['wait'], low['w']
        k = ease_out_cubic(t / T_IN)
        out = ease_in_cubic((low['t'] - low['hold']) / T_OUT)
        x0, x1 = -w / 2 + w * out, -w / 2 + w * k
        low['np'].show() if t > 0 and x1 - x0 > 1 else low['np'].hide()
        self._clip(low['body'], x0, 0, x1, low['h'])
        low['sh'].set(x0 - 24, -30, max(x1, x0 + 1) + 24, low['h'] + 18, 36, (0.0, 0.0, 0.02, 0.45))
        for n, delay, dx in low['parts']:
            p = ease_out_cubic((t - 0.12 - delay) / 0.40)
            n.setX(dx * (1 - p))
            n.setAlphaScale(p)

    def _update_lower(self, dt):
        for low in self._lows:
            low['t'] += dt
            self._lower_apply(low)
            if low['t'] >= low['hold'] + T_OUT:
                low['np'].removeNode()
                low['np'] = None
        self._lows = [low for low in self._lows if low['np'] is not None]

    def _lower_serve(self):
        """The rally starts: the introduction leaves at once, a game result after its minimum time."""
        for low in self._lows:
            if low['kind'] in ('intro', 'game'):
                low['hold'] = min(low['hold'], max(low['t'], 0.0 if low['kind'] == 'intro' else 2.2))

    def _lower_clear(self):
        for low in self._lows:
            low['np'].removeNode()
        self._lows = []

    # ================================================================== graphics
    def banner(self, title, subtitle='', color=(1, 0.85, 0.2, 1), duration=1.6):
        """Slim point strip: team badge, call on the team colour, reason on white."""
        self.log.append(('banner', (title, subtitle)))
        self._ensure_hud()
        team = _team(_c4(color))
        h, ts, ss = 58, 31, 21
        a = h if team != 'N' else 52
        b = a + self._tw(title, ts) + 52
        w = b + (self._tw(subtitle, ss) + 52 if subtitle else 0)
        low = self._lower_open('point', w, h, max(0.9, float(duration)))
        x = -w / 2
        base = low['body'].attachNewNode('panel')
        if team == 'N':
            Box(base, x, 0, x + b, h, _vgrad(NAVY_T, NAVY))
            self._mark(base, x + 20, h * 0.5, 24)
        else:
            Box(base, x, 0, x + b, h, _vgrad(TEAM[team], TEAM_D[team]))
            self._emblem(base, team, x, 0, h)
            Box(base, x + a, 0, x + a + 1.5, h, (1, 1, 1, 0.35))
        if subtitle:
            Box(base, x + b, 0, x + w, h, _vgrad(WHITE, (0.92, 0.93, 0.965, 1)))
            self._label(self._lower_part(low, 0.10), subtitle, x + b + 26, h * 0.5, ss, NAVY)
        self._label(self._lower_part(low), title, x + a + 24, h * 0.5, ts)
        self._lower_done(low)

    def _lower_frame(self, kind, hold, head, head_r, foot):
        """Three-storey panel shared by introduction and game result: header, 84 px stage, white footer."""
        w, hh, mh, fh = 820, 34, 88, 32
        low = self._lower_open(kind, w, hh + mh + fh, hold)
        x0, x1 = -w / 2, w / 2
        y1, y2 = fh, fh + mh
        base = low['body'].attachNewNode('panel')
        Box(base, x0, y2, x1, y2 + hh, NAVY_D)
        Box(base, x0, y1, x1, y2, _vgrad(NAVY_T, NAVY))
        Box(base, x0, y1, x0 + w * 0.42, y2, _hgrad(_alpha(TEAM['P'], 0.42), _alpha(TEAM['P'], 0.0)))
        Box(base, x1 - w * 0.42, y1, x1, y2, _hgrad(_alpha(TEAM['A'], 0.0), _alpha(TEAM['A'], 0.42)))
        Box(base, x0, y2, x1, y2 + 1.5, GOLD)
        Box(base, x0, 0, x1, y1, WHITE)
        self._emblem(base, 'P', x0, y1, mh)
        self._emblem(base, 'A', x1 - mh, y1, mh)
        top = self._lower_part(low)
        cy = y2 + hh * 0.5
        mx = self._mark(top, x0 + 18, cy, 17)
        self._label(top, head, x0 + 18 + mx + 8, cy, 17)
        self._label(top, head_r, x1 - 18, cy, 16, MIST, 'right')
        bot = self._lower_part(low, 0.22)
        self._label(bot, foot, 0, fh * 0.5, 16, NAVY, 'center')
        names = {'P': self._lower_part(low, 0.10), 'A': self._lower_part(low, 0.10, 24)}
        cz = (y1 + y2) * 0.5
        for side, d, al in (('P', -1, 'left'), ('A', 1, 'right')):
            name, tag = self._team_names[side]
            size = min(36, 36 * 176 / self._tw(name, 36))
            x = d * (w / 2 - mh - 22)
            self._label(names[side], name, x, cz + 10, size, WHITE, al)
            self._label(names[side], tag, x, cz - 21, 14, MIST, al)
        return low, cz

    def _match_format(self, s):
        return '%d 分制 · %s' % (s['target'], '三局两胜' if s['need'] > 1 else '一局定胜负')

    def _show_intro(self, s):
        low, cz = self._lower_frame('intro', 3.4, EVENT_NAME, '%s · %s' % (self._event_sub, EVENT_ROUND),
                                    self._match_format(s))
        self._label(self._lower_part(low, 0.18, 0), 'VS', 0, cz, 30, GOLD, 'center')
        self._lower_done(low)

    def _show_game(self, s):
        """Result of the game that has just been added to the history."""
        p, a = s['hist'][-1]
        no, win = len(s['hist']), 'P' if p > a else 'A'
        foot = '%s赢下第 %d 局     局分  %d : %d' % ((self._team_names[win][0].replace(' ', ''), no) + tuple(s['games']))
        if no > 1:
            foot += '     ' + '   '.join('%d-%d' % g for g in s['hist'])
        low, cz = self._lower_frame('game', 3.6, '第 %d 局结束' % no, '%s · %s' % (EVENT_NAME, self._event_sub), foot)
        n = self._lower_part(low, 0.18, 0)
        for d, v, won in ((-1, p, win == 'P'), (1, a, win == 'A')):
            x = d * 48
            Box(n, x - 42, cz - 30, x + 42, cz + 30, WHITE if won else NAVY_L)
            self._label(n, str(v), x, cz, 42, NAVY if won else MIST, 'center')
        self._lower_done(low)
