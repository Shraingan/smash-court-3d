"""UI part: the broadcast score bug (top left) with its rally, game-point and interval strips.

Everything is laid out in design pixels, x to the right and z down from the board's top-left corner.
Values only ever come in through set_score / set_rally / set_team_names; what changed since the last call
decides which animation plays, so repeated or rapid calls simply retarget the running ones."""
from panda3d.core import TransparencyAttrib
from .textures import SOFT_F, _textures
from .theme import (
    EVENT_NAME, EVENT_SUB, GOLD, HAIR, LINE, MIST, NAVY, NAVY_D, NAVY_L, NAVY_T, TEAM, VC, WHITE,
    _alpha, _clamp, _lerp, ease_in_cubic, ease_in_out, ease_out_cubic)
from .widgets import Box, Slice9, _hgrad, _vgrad

HDR, ROW = 30, 46                    # header and row heights
BAR, CHIP, SRV = 6, 46, 40           # team colour, badge and serve marker columns
HIST, CUR = 40, 62                   # finished-game column, current-game box
NAME_MIN = 172
STRIP, RALLY = 32, 28                # strips sliding out from under the board
BOTTOM = HDR + 2 * ROW
ROWS = {'P': HDR, 'A': HDR + ROW}    # top of each row


def score_cap(target):
    return 30 if target == 21 else 15


def game_over(p, a, target):
    return (max(p, a) >= target and abs(p - a) >= 2) or max(p, a) >= score_cap(target)


def game_point(s):
    """(label, english, side, count) while one rally can end the game; side is None at the final cap."""
    last = score_cap(s['target']) - 1
    if game_over(s['P'], s['A'], s['target']):
        return None
    if s['P'] == s['A'] == last:
        return '决胜分', 'DECIDING POINT', None, 1
    side, v, o = ('P', s['P'], s['A']) if s['P'] > s['A'] else ('A', s['A'], s['P'])
    if v < s['target'] - 1 or v == o:
        return None
    match = s['games'][side == 'A'] + 1 >= s['need']
    return (('赛点', 'MATCH POINT') if match else ('局点', 'GAME POINT')) + (side, v - o)


class ScoreBugPart:
    _team_names = {'P': ('你', 'P1'), 'A': ('电脑', 'CPU')}
    _event_sub = EVENT_SUB

    # ================================================================== construction
    def _build_bug(self):
        b = self.bug = {'s': None, 'fresh': True, 'cols': 0.0, 'clock': 0.0, 'iv': 0.0, 'st': None,
                        'st_want': None, 'st_k': 0.0, 'rally': 0, 'rl_k': 0.0, 'rl_on': False}
        root = b['root'] = self._px(self.L['hud'].a['tl'], 'score', 0.074, -0.067, 1.12)
        b['shadow'] = Slice9(root, _textures()['soft'], SOFT_F)

        rl = b['rl'] = root.attachNewNode('rally')
        b['rl_bg'] = Box(rl, 0, -RALLY, 10, 0, NAVY_D)
        self._label(rl, '回合', 14, -RALLY * 0.5, 15, MIST)
        b['rl_txt'] = self._text(rl, '', 14 + self._tw('回合', 15) + 9, -RALLY * 0.5, 18, fg=WHITE, center=True)

        st = b['strip'] = root.attachNewNode('strip')
        b['st_bg'] = Box(st, 0, -STRIP, 10, 0, GOLD)
        b['st_bar'] = Box(st, 0, -STRIP, BAR, 0, GOLD)
        b['st_txt'] = self._text(st, '', 18, -STRIP * 0.5, 19, center=True)
        b['st_sub'] = self._text(st, '', 0, -STRIP * 0.5, 12, center=True)
        b['st_num'] = self._text(st, '', 0, -STRIP * 0.5, 20, align='right', center=True)

        rows = b['rows'] = root.attachNewNode('rows')
        b['bg'], b['tint'], b['sweep'], b['name'], b['cell'] = {}, {}, {}, {}, {}
        for side, top in ROWS.items():
            b['bg'][side] = Box(rows, 0, -top - ROW, 10, -top, _vgrad(NAVY_T, NAVY))
            b['tint'][side] = Box(rows, 0, -top - ROW, 10, -top, _hgrad(TEAM[side], _alpha(TEAM[side], 0.15)))
            b['tint'][side].np.hide()
            lane = b['sweep'][side] = rows.attachNewNode('sweep')
            light = lane.attachNewNode('light')
            light.setShear(0, 0.35, 0)
            Box(light, -150, -top - ROW, 0, -top, _hgrad((1, 1, 1, 0), (1, 1, 1, 0.42)))
            Box(light, 0, -top - ROW, 46, -top, _hgrad((1, 1, 1, 0.42), (1, 1, 1, 0)))
            self._bake(light)
            lane.hide()
        chips = rows.attachNewNode('chips')
        for side, top in ROWS.items():
            Box(chips, 0, -top - ROW, BAR, -top, TEAM[side])
            self._emblem(chips, side, BAR + 10, -top - ROW * 0.5 - 14, 28)
        self._bake(chips)
        b['div'] = Box(rows, BAR, -HDR - ROW - 0.5, 10, -HDR - ROW + 0.5, HAIR)
        b['hist'] = rows.attachNewNode('hist')
        b['cur'] = rows.attachNewNode('cur')
        Box(b['cur'], 0, -BOTTOM, CUR, -HDR, _vgrad(WHITE, (0.92, 0.93, 0.965, 1)))
        Box(b['cur'], 9, -HDR - ROW - 0.5, CUR - 9, -HDR - ROW + 0.5, LINE)
        self._bake(b['cur'])
        for side, top in ROWS.items():
            cz = -top - ROW * 0.5
            b['name'][side] = self._text(rows, '', BAR + CHIP, cz, 25, fg=WHITE, center=True)
            cell = b['cur'].attachNewNode('cell')
            cell.setPos(CUR * 0.5, 0, cz)
            self._clip(cell, -CUR * 0.5, -ROW * 0.5 + 4, CUR * 0.5, ROW * 0.5 - 4)
            old, new = (cell.attachNewNode(k) for k in ('old', 'new'))
            b['cell'][side] = dict(v=None, old=old, new=new, t_old=self._digit(old), t_new=self._digit(new))
        srv = b['srv'] = rows.attachNewNode('srv')
        self._quad(srv, _textures()['shuttle'], -12, -12, 12, 12, GOLD)
        srv.setR(-30)
        b['srv_side'] = None

        hdr = b['hdr'] = root.attachNewNode('header')
        b['hdr_bg'] = Box(hdr, 0, -HDR, 10, 0, NAVY_D)
        b['hdr_line'] = Box(hdr, 0, -HDR, 10, -HDR + 1.5, GOLD)
        x = 12 + self._mark(hdr, 12, -HDR * 0.5, 15) + 6
        self._label(hdr, EVENT_NAME, x, -HDR * 0.5, 14)
        x += self._tw(EVENT_NAME, 14) + 12
        b['evt'] = self._text(hdr, '', x, -HDR * 0.5, 14, fg=MIST, center=True)
        b['evt_x'] = x
        b['clock_txt'] = self._text(hdr, '0:00', 0, -HDR * 0.5, 15, fg=WHITE, align='right', center=True)
        self._bug_names()

    def _digit(self, parent):
        return self._text(parent, '', 0, 0, 35, fg=NAVY, align='center', center=True)

    # ================================================================== layout
    def _bug_names(self):
        b = self.bug
        name_w = NAME_MIN
        for side in ROWS:
            text = self._team_names[side][0]
            self._st(b['name'][side], text)
            name_w = max(name_w, self._tw(text, 25) + 12)
        s = b['s']
        sub = self._event_sub
        if s and s['need'] > 1:
            sub += ' · 第%d局' % s['no']
        self._st(b['evt'], sub)
        head = b['evt_x'] + self._tw(sub, 14) + 22 + self._tw('00:00', 15) + 12
        b['x_hist'] = max(BAR + CHIP + name_w + SRV, head - CUR)
        self._bug_layout()

    def _bug_layout(self):
        """Place everything that depends on the board's width (cols = finished-game columns, may be fractional)."""
        b = self.bug
        x_cur = b['x_hist'] + b['cols'] * HIST
        w = b['w'] = x_cur + CUR
        b['shadow'].set(-22, -BOTTOM - 26, w + 26, 16, 34, (0.0, 0.0, 0.02, 0.42))
        for side, top in ROWS.items():
            b['bg'][side].rect(0, -top - ROW, w, -top)
            b['tint'][side].rect(0, -top - ROW, w, -top)
            self._clip(b['sweep'][side], 0, -top - ROW, x_cur, -top)
        b['div'].rect(BAR, -HDR - ROW - 0.5, w, -HDR - ROW + 0.5)
        b['cur'].setX(x_cur)
        b['hist'].setX(b['x_hist'])
        b['srv'].setX(b['x_hist'] - SRV * 0.5)
        b['hdr_bg'].rect(0, -HDR, w, 0)
        b['hdr_line'].rect(0, -HDR, w, -HDR + 1.5)
        b['clock_txt'].setX(w - 12)
        b['st_bg'].rect(0, -STRIP, w, 0)
        b['st_num'].setX(w - 14)

    def _bug_strips(self):
        """Strips hang below the board; hidden they sit exactly behind it."""
        b = self.bug
        k = b['st_k']
        b['strip'].setZ(-BOTTOM + (1 - k) * STRIP)
        b['strip'].show() if k > 0 else b['strip'].hide()
        r = b['rl_k']
        b['rl'].setZ(-BOTTOM - k * STRIP + (1 - ease_out_cubic(r)) * RALLY)
        b['rl'].show() if r > 0 else b['rl'].hide()

    # ================================================================== public
    def set_team_names(self, p_name, p_tag, a_name, a_tag, event_sub):
        """Scoreboard team labels, e.g. ('你 / 队友', 'P1·P2', '电脑队', 'CPU', '男子双打')."""
        self._team_names = {'P': (p_name, p_tag), 'A': (a_name, a_tag)}
        self._event_sub = event_sub
        if self.bug is not None:
            self._bug_names()
            self._st(self.hud['ai_name'], a_name)

    def set_score(self, p, a, games_p, games_a, game_no, server, target, games_needed=None, history=None):
        self._ensure_hud()
        b = self.bug
        prev = b['s']
        s = b['s'] = dict(P=int(p), A=int(a), games=(games_p, games_a), no=int(game_no), target=int(target),
                          srv='P' if str(server).upper().startswith('P') else 'A', need=games_needed or 1,
                          hist=[tuple(x) for x in (history or [])])
        n = len(s['hist'])
        if b['fresh'] or prev is None or s['hist'][:len(prev['hist'])] != prev['hist']:
            self._bug_set(s)
            if b['fresh']:
                b['fresh'] = False
                self._show_intro(s)
            return
        new_game = n > len(prev['hist'])
        if new_game:
            c0 = b['cols']
            self._kill_anims('bug-cols')
            self._bug_columns(s, len(prev['hist']))
            self._anim(0.55, lambda t: (b.update(cols=_lerp(c0, n, t)), self._bug_layout()), owner='bug-cols',
                       ease=ease_in_out)
            self._show_game(s)
        self._bug_names()
        for side in ROWS:
            if s[side] != b['cell'][side]['v']:
                self._bug_roll(side, s[side])
                if s[side] > prev[side] and not new_game:
                    self._bug_sweep(side)
        self._bug_serve(s['srv'])
        half = s['target'] // 2 + 1
        if max(prev['P'], prev['A']) < half <= max(s['P'], s['A']) < s['target'] - 1 and not new_game:
            b['iv'] = 3.4
        elif (s['P'], s['A']) != (prev['P'], prev['A']):
            b['iv'] = 0.0
        self._bug_status()

    def set_rally(self, n):
        self._ensure_hud()
        b = self.bug
        n = int(n or 0)
        b['rl_on'] = n > 0
        if n > 0:
            self._lower_serve()
            if n != b['rally']:
                b['rally'] = n
                self._st(b['rl_txt'], '%d 拍' % n)
                self._sf(b['rl_txt'], GOLD if n >= 10 else WHITE)
                b['rl_bg'].rect(0, -RALLY, 14 + self._tw('回合', 15) + 9 + self._tw('%d 拍' % n, 18) + 16, 0)

    # ================================================================== state changes
    def _bug_set(self, s):
        """Show state s at once (match start, restart): only the build-on may be running."""
        b = self.bug
        for owner in ('bug-cols', 'bug-srv', 'bug-st', 'bug-swP', 'bug-swA'):
            self._kill_anims(owner)
        for side in ROWS:
            b['tint'][side].np.hide()
            b['sweep'][side].hide()
        b.update(cols=float(len(s['hist'])), iv=0.0, st=None, st_k=0.0, srv_side=None)
        self._bug_columns(s, len(s['hist']))
        self._bug_names()
        for side in ROWS:
            self._bug_roll(side, s[side], delay=0.62 if side == 'P' else 0.72, rise=True)
        self._bug_serve(s['srv'])
        self._bug_status()
        self._bug_strips()

    def _bug_build_on(self):
        """Match start: the header wipes in, the rows unfold beneath it, then the content arrives."""
        b = self.bug
        b.update(s=None, fresh=True, clock=0.0, rally=0, rl_k=0.0, rl_on=False, st=None, st_want=None, st_k=0.0)
        self._kill_anims('bug')
        self._st(b['clock_txt'], '0:00')
        self._bug_strips()
        hdr, rows, shadow = b['hdr'], b['rows'], b['shadow'].np
        self._anim(0.45, lambda t: self._clip(hdr, 0, -HDR, b['w'] * t, 0), owner='bug', done=hdr.clearScissor)
        self._anim(0.50, lambda t: self._clip(rows, 0, -HDR - 2 * ROW * t, 900, -HDR), delay=0.28, owner='bug',
                   done=rows.clearScissor)
        shadow.setTransparency(TransparencyAttrib.MAlpha)
        self._anim(0.50, shadow.setAlphaScale, delay=0.25, owner='bug')
        for i, side in enumerate(ROWS):
            t_ = b['name'][side]
            t_.setTransparency(TransparencyAttrib.MAlpha)
            self._anim(0.45, (lambda n: lambda t: (n.setX(BAR + CHIP + 14 * (1 - t)), n.setAlphaScale(t)))(t_),
                       delay=0.46 + 0.10 * i, owner='bug')
        srv = b['srv']
        self._anim(0.35, lambda t: srv.setScale(max(0.01, t)), delay=0.85, owner='bug')

    def _bug_columns(self, s, keep):
        """Finished-game columns; those from index `keep` on fade in while the board widens."""
        b = self.bug
        b['hist'].getChildren().detach()
        for i, score in enumerate(s['hist']):
            col = b['hist'].attachNewNode('col')
            col.setX(i * HIST)
            for side, v, o in (('P', *score), ('A', *score[::-1])):
                cz = -ROWS[side] - ROW * 0.5
                if v > o:
                    Box(col, 5, cz - 14, HIST - 5, cz + 14, NAVY_L)
                self._label(col, str(v), HIST * 0.5, cz, 23, WHITE if v > o else _alpha(MIST, 0.72), 'center')
            self._bake(col)
            if i >= keep:
                col.setTransparency(TransparencyAttrib.MAlpha)
                self._anim(0.35, col.setAlphaScale, delay=0.30, owner='bug-cols', node=col)

    def _bug_roll(self, side, v, delay=0.0, rise=False):
        """Vertical digit roll: the old value leaves upwards exactly one row ahead of the new one."""
        c = self.bug['cell'][side]
        owner = 'bug-n' + side
        self._kill_anims(owner)
        self._st(c['t_old'], '' if rise or c['v'] is None else str(c['v']))
        self._st(c['t_new'], str(v))
        c['v'] = v
        old, new = c['old'], c['new']
        self._anim(0.40, lambda t: (old.setZ(ROW * t), new.setZ(-ROW * (1 - t))), delay=delay, owner=owner,
                   ease=ease_out_cubic if rise else ease_in_out, done=lambda: self._st(c['t_old'], ''))

    def _bug_sweep(self, side):
        """Point won: the row flushes in the team colour and a light runs across it."""
        b = self.bug
        tint, lane = b['tint'][side].np, b['sweep'][side]
        light, owner = lane.getChild(0), 'bug-sw' + side
        self._kill_anims(owner)
        tint.show()
        self._anim(1.3, lambda t: tint.setAlphaScale(_clamp((1 - t) * 1.8) * 0.85), owner=owner, ease=None,
                   done=tint.hide)
        lane.show()
        self._anim(0.75, lambda t: light.setX(_lerp(-60, b['w'] + 200, t)), owner=owner, ease=ease_in_out,
                   done=lane.hide)

    def _bug_serve(self, side):
        b = self.bug
        srv, was = b['srv'], b['srv_side']
        b['srv_side'] = side
        z1 = -ROWS[side] - ROW * 0.5
        if was is None:
            srv.setZ(z1)
        elif was != side:
            z0 = srv.getZ()
            self._kill_anims('bug-srv')
            self._anim(0.45, lambda t: (srv.setZ(_lerp(z0, z1, t)), srv.setR(-30 + 360 * t)), owner='bug-srv',
                       ease=ease_in_out)

    # ---- game / match point and interval strip
    def _bug_status(self):
        """Point the strip at what the current state calls for; it retracts before showing something else."""
        b = self.bug
        s = b['s']
        gp = game_point(s)
        want = ('gp',) + gp if gp else None
        if want is None and b['iv'] > 0:
            want = ('iv', s['P'], s['A'])
        b['st_want'] = want
        if want == b['st']:
            if want is not None and b['st_k'] < 1:
                self._bug_strip_move(1.0)
            return
        if want and b['st'] and want[:-1] == b['st'][:-1] and want[0] == 'gp':
            self._bug_strip_fill(want)           # only the number of points changed
        elif b['st'] is not None and b['st_k'] > 0:
            self._bug_strip_move(0.0)
        elif want is not None:
            self._bug_strip_fill(want)
            self._bug_strip_move(1.0)

    def _bug_strip_move(self, k1):
        b = self.bug
        k0 = b['st_k']
        self._kill_anims('bug-st')

        def done():
            if k1 == 0:
                b['st'] = None
                if b['st_want'] is not None:
                    self._bug_status()
        self._anim(0.40 if k1 else 0.25, lambda t: (b.update(st_k=_lerp(k0, k1, t)), self._bug_strips()),
                   delay=0.25 if k1 else 0.0, owner='bug-st', ease=ease_out_cubic if k1 else ease_in_cubic, done=done)

    def _bug_strip_fill(self, want):
        b = self.bug
        b['st'] = want
        if want[0] == 'gp':
            _kind, label, sub, side, count = want
            col, ink, ink2 = GOLD, NAVY_D, _alpha(NAVY_D, 0.72)
            num = '×%d' % count if count > 1 else ''
            bar = TEAM[side] if side else NAVY_D
        else:
            label, sub, num = '技术暂停', 'INTERVAL', '%d - %d' % want[1:]
            col, ink, ink2, bar = NAVY_L, WHITE, MIST, GOLD
        b['st_bg'].rect(0, -STRIP, b['w'], 0, col)
        b['st_bar'].rect(0, -STRIP, BAR, 0, bar)
        for key, text, c in (('st_txt', label, ink), ('st_sub', sub, ink2), ('st_num', num, ink)):
            self._st(b[key], text)
            self._sf(b[key], c)
        b['st_sub'].setPos(18 + self._tw(label, 19) + 11, -STRIP * 0.5 - 12 * VC)

    # ================================================================== per frame
    def _update_bug(self, dt):
        b = self.bug
        if self.L['hud'].visible:
            t0 = int(b['clock'])
            b['clock'] += dt
            t1 = int(b['clock'])
            if t1 != t0:
                self._st(b['clock_txt'], '%d:%02d' % (t1 // 60, t1 % 60))
        if b['iv'] > 0:
            b['iv'] -= dt
            if b['iv'] <= 0 and b['s'] is not None:
                self._bug_status()
        target = 1.0 if b['rl_on'] else 0.0
        if b['rl_k'] != target:
            step = dt / (0.35 if target else 0.25)
            b['rl_k'] = _clamp(b['rl_k'] + (step if target else -step))
            self._bug_strips()
