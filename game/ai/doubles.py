"""Doubles team brain: formation (attack = front/back, defence = side-by-side), rotation and
who takes the incoming shuttle.  One brain per team; the human's partner and both computer
opponents read their positions and responsibilities from it.

Every incoming shuttle has an assignee and a cover.  The choice is checked every frame: if the assignee
swings past it, cannot get there, or (the human) does not go for it, the other one takes over.

Team-local frame: L(v) = (x*s, y*s) with s = team side (+1 for the far team).  In that frame the
team's own half is y>0 and the net is at y=0, exactly like the singles AI's frame."""
import math
from panda3d.core import Vec3

from .. import config as C
from ..sim.intercept import best_contact

ATTACKING = ("smash", "jump_smash", "drop", "net", "block", "drive")
LIFTING = ("clear", "flat_clear", "lift", "push", "serve_high", "dive_lift")
RUN_SPEED = 4.9


def L(v, s):
    return Vec3(v.x * s, v.y * s, v.z)


class TeamBrain:
    def __init__(self, game, team):
        self.g = game
        self.team = team
        self.trust = 1.0         # how reliably the human plays his shuttles lately (0..1), read from what he does
        self.form = "serve"      # serve | attack | defence
        self.front = None        # athlete playing at the net in attack formation
        self.left = None         # athlete covering the left half (team-local x<0) in defence
        self.seen_shot = -1
        self.called = None
        self._clear()

    def _clear(self):
        self.assignee = None     # athlete who plays the incoming shuttle; the other one covers him
        self.first = None        # who it was given to when the opponents struck
        self.t_main = None       # when the assignee is expected to hit it
        self.t_shot = self.g.sim_time
        self.busy = set()        # keys of members swinging or diving at this shuttle
        self.missed = set()      # keys of members who swung or dived past it

    # ---------------------------------------------------------------- helpers
    def members(self):
        return [a for a in self.g.athletes if a.team == self.team]

    def partner(self, a):
        for m in self.members():
            if m is not a:
                return m
        return a

    @property
    def side(self):
        return self.members()[0].side

    def human(self):
        return self.g.player if self.g.player.team == self.team else None

    # ---------------------------------------------------------------- per frame
    def update(self, dt):
        g = self.g
        sh = g.shuttle
        if g.state != "rally":
            if self.first is not None and g.state == "point":
                self._judge_human(False)
            self.form = "serve"
            self._clear()
            return
        if g.shot_id != self.seen_shot:
            self.seen_shot = g.shot_id
            if self.first is not None:
                self._judge_human(g.last_hitter is self.g.player)
            self._clear()
            self._on_new_shot()
        if sh.state == "flight" and sh.last != self.team:
            self._watch_swings()
            before, self.assignee = self.assignee, self._choose()
            if self.first is None:
                self.first = self.assignee
            if self.assignee is not before:
                self.t_main = self._contact_time(self.assignee)
            self._call(before)
        else:
            self.assignee = None

    def _judge_human(self, played):
        """The partner learns whether the human takes care of the shuttles that are his."""
        h = self.human()
        if h is None:
            return
        if played:
            self.trust += (1.0 - self.trust) * 0.45
        elif self.first is h:
            self.trust *= 0.65
        else:
            self.trust += max(0.0, 0.6 - self.trust) * 0.15      # nothing to go by: give him another chance

    def _watch_swings(self):
        """Who has swung or dived at this shuttle and did not get it?"""
        for m in self.members():
            pend = m.pending
            swinging = m.dive is not None or (pend is not None and not pend["air"])
            if swinging:
                late = pend is not None and m.char.clip is not None and m.char.clip_t > m.char.clip.contact + C.LATE_CONTACT
                self.busy.add(m.key)
                if late:
                    self.missed.add(m.key)
            elif m.key in self.busy:
                self.busy.discard(m.key)
                if m.intent is None:            # (a swing put back because it came too early is no miss)
                    self.missed.add(m.key)

    def _on_new_shot(self):
        g = self.g
        sh = g.shuttle
        shot = getattr(g, "last_shot", "")
        hitter = getattr(g, "last_hitter", None)
        mem = self.members()
        s = self.side
        if g.serve_flag and sh.last == self.team:
            # serving team: short serve -> server stays front, partner back
            if shot == "serve_short":
                self._set_attack(front=hitter)
            else:
                self._set_defence()
            return
        if g.serve_flag and sh.last != self.team:
            # receiving: receiver attacks a short serve from the front, partner covers the back
            rec = getattr(g, "receiver", None)
            if rec in mem:
                self._set_attack(front=rec) if shot == "serve_short" else self._set_attack(front=self.partner(rec))
            return
        if sh.last == self.team:
            if shot in ATTACKING:
                # we keep the attack: hitter stays where he is, partner fills the other half
                if hitter in mem:
                    ly = L(hitter.pos, s).y
                    self._set_attack(front=hitter if ly < 3.0 else self.partner(hitter))
            elif shot in LIFTING:
                self._set_defence()
        else:
            if shot in LIFTING:
                # opponents lifted: we attack; whoever is deeper will smash, partner closes the net
                deep = max(mem, key=lambda m: L(m.pos, s).y)
                self._set_attack(front=self.partner(deep))
            elif shot in ("smash", "jump_smash"):
                self._set_defence()

    def _set_attack(self, front):
        self.form = "attack"
        self.front = front

    def _set_defence(self):
        self.form = "defence"
        s = self.side
        mem = self.members()
        self.left = min(mem, key=lambda m: L(m.pos, s).x)

    # ---------------------------------------------------------------- responsibilities
    def _speed(self, a):
        ctl = self.g.ctl_of(a)
        return ctl.p["speed"] if ctl is not None else RUN_SPEED

    def _first_reach(self, a):
        """(t, point, slack) of the earliest reachable contact on the predicted path, else of the least late one."""
        g = self.g
        s = self.side
        speed = self._speed(a)
        best = None
        for (t_abs, p, v) in g.predict_path:
            t = t_abs - g.sim_time
            if t < 0.02:
                continue
            lp = L(p, s)
            if lp.y < 0.25 or not (0.2 < p.z < 2.95):
                continue
            slack = t - max(0.0, math.hypot(p.x - a.pos.x, p.y - a.pos.y) - 0.9) / speed - 0.05
            if slack >= 0.0:
                return t, lp, slack
            if best is None or slack > best[2]:
                best = (9.0 - slack, lp, slack)
        return best

    def _slack(self, a):
        """> 0: athlete a still gets there on his feet; > -0.2: with a dive."""
        r = self._first_reach(a)
        return r[2] if r is not None else -9.0

    def _contact_time(self, a):
        g = self.g
        if a is None:
            return None
        sp = best_contact(g.predict_path, g.sim_time, a.pos, a.side, self._speed(a), contact=g.hitting.contact_off)
        return sp["t"] if sp is not None else g.sim_time

    def _beside(self, h, r=1.35):
        """Can the human play it with a step or two, without his partner standing right on it?"""
        g = self.g
        sp = best_contact(g.predict_path, g.sim_time, h.pos, h.side, C.RUN_SPEED, contact=g.hitting.contact_off)
        if sp is None or sp["slack"] < 0.0:
            return False
        d = math.hypot(sp["stand"].x - h.pos.x, sp["stand"].y - h.pos.y)
        m = self.partner(h)
        return d < r and d - 0.5 < math.hypot(sp["stand"].x - m.pos.x, sp["stand"].y - m.pos.y)

    def _going(self, h):
        """Is the human really playing this shuttle?  Judged by what he does, not by where he could be."""
        g = self.g
        if h.pending is not None or h.dive is not None or g.hitting.claims(h):
            return True
        now = g.sim_time
        if now - self.t_shot < 0.12 + 0.26 * self.trust:
            return True                         # give him the time to read it
        sp = best_contact(g.predict_path, now, h.pos, h.side, C.RUN_SPEED, contact=g.hitting.contact_off)
        if sp is None:
            return False
        d = Vec3(sp["stand"].x - h.pos.x, sp["stand"].y - h.pos.y, 0)
        dist = d.length()
        if dist > 0.3 and sp["slack"] > -0.18 and h.vel.dot(d) / dist > 1.2:
            return True                         # on his way
        if self.t_main is not None and now > self.t_main - 0.10:
            return False                        # it is upon him and he has not reacted
        return dist < 0.35 + 0.65 * self.trust  # he is waiting for it

    def _choose(self):
        """Who plays the incoming shuttle, decided anew every frame."""
        g = self.g
        mem = self.members()
        if len(mem) < 2:
            return mem[0]
        if g.serve_flag and g.receiver in mem:
            return g.receiver                   # only the receiver may return the serve
        h = self.human()
        fit = [m for m in mem if m.key not in self.missed]
        if len(fit) == 1:
            return fit[0]                       # the other one swung past it
        for m in mem:                           # a stroke under way is not taken away
            if m is not h and (m.pending is not None or m.dive is not None):
                return m
        if h is not None and (h.pending is not None or h.dive is not None or g.hitting.claims(h)):
            return h
        cur = self.assignee
        if cur is None:
            cur = self._responsibility()
            if cur is None:
                return self.partner(h) if h is not None else mem[0]
            if h is not None and self._beside(h):
                cur = h                         # it comes right to him: always his first
            elif cur is h and self.trust < 0.45 and self._slack(self.partner(h)) >= 0.0:
                cur = self.partner(h)           # he has left several shuttles alone: take what can be taken
        other = self.partner(cur)
        if cur is h and not self._going(h):
            return other
        mine, his = self._slack(cur), self._slack(other)
        if mine < -0.05 and his > mine + 0.10 and (other is not h or self._going(h)):
            return other                        # it is out of his reach (or already past him)
        return cur

    def _responsibility(self):
        """First choice by zone: front / back in attack, left / right in defence."""
        a, b = mem = self.members()
        ra, rb = self._first_reach(a), self._first_reach(b)
        if ra is None and rb is None:
            return None
        if ra is None:
            return b
        if rb is None:
            return a
        if self.form == "attack" and self.front in mem:
            back = self.partner(self.front)
            rf = ra if self.front is a else rb
            lp = rf[1]
            pref = self.front if (lp.y < 3.1 and lp.z < 2.1) else back
        else:
            left = self.left if self.left in mem else min(mem, key=lambda m: L(m.pos, self.side).x)
            right = self.partner(left)
            # zone of the earliest reachable contact point
            lp = (ra if ra[0] <= rb[0] else rb)[1]
            h = self.human()
            if h is not None and abs(lp.x) < 0.75 and (ra if h is a else rb)[2] > 0.0:
                pref = h                        # down the middle: his, if he can get there
            elif abs(lp.x) < 0.35:
                pref = a if ra[0] <= rb[0] else b
            else:
                pref = left if lp.x < 0 else right
        other = self.partner(pref)
        r_pref = ra if pref is a else rb
        r_oth = rb if pref is a else ra
        # preferred player can't get there but partner can: cover for him
        if r_pref[0] >= 9.0 and r_oth[0] < 9.0:
            return other
        return pref

    def responsible(self, a):
        return self.assignee is a

    def cover_from(self, a):
        """Time from which athlete a should be ready to play the shuttle his partner may miss."""
        return self.t_main + 0.08 if self.t_main is not None else None

    def cover_weight(self, a):
        """0..1: how far he leaves the formation to back up his partner."""
        p = self.partner(a)
        if p is not self.human():
            return 0.25
        sure = p.pending is not None or p.intent is not None
        return max(0.35 if sure else 0.55, 1.0 - 0.6 * self.trust)

    def _call(self, before):
        """'我来！' / '你的！' / '我补！' between the human and his partner."""
        g = self.g
        if self.team != "P" or not g.doubles or self.assignee is None or self.assignee is before:
            return
        if self.assignee is g.player:
            text = "你的！"
        else:
            text = "我来！" if before is None else "我补！"
        key = (self.seen_shot, text)
        if self.called is not None and self.called[0] == self.seen_shot and (text == "你的！" or self.called == key):
            return
        self.called = key
        g.partner_call(g.mate, text)

    # ---------------------------------------------------------------- positions
    def _follow_human(self, m):
        """The human runs where he likes: the partner always fills the other part of the court."""
        h = L(self.human().pos, self.side)
        if self.form == "attack":
            if h.y < 2.9:
                self.front = self.human()
            elif h.y > 3.7:
                self.front = m
        elif abs(h.x) > 0.3:
            self.left = m if h.x > 0 else self.human()

    def target_pos(self, a):
        """World position athlete a should hold when not playing the shuttle."""
        g = self.g
        s = self.side
        sh = g.shuttle
        h = self.human()
        mate = h is not None and a is not h
        if mate:
            self._follow_human(a)
        # lateral shading toward where the opponents are likely to hit from / to
        ref = sh.pos if sh.state == "flight" else Vec3(0, 0, 0)
        lx_ref = L(ref, s).x
        if self.form == "attack" and self.front is not None:
            if a is self.front:
                lp = Vec3(max(-0.9, min(0.9, lx_ref * 0.45)), 2.05, 0)
            else:
                lp = Vec3(max(-1.2, min(1.2, lx_ref * 0.55)), 4.35, 0)
        else:
            left = self.left if self.left in self.members() else min(self.members(), key=lambda m: L(m.pos, s).x)
            shade = max(-0.35, min(0.35, lx_ref * 0.15))
            lp = Vec3((-1.35 if a is left else 1.35) + shade, 3.65, 0)
        if mate:
            hp = L(h.pos, s)
            if self.form != "attack" and hp.y < 2.4:         # he is still at the net: everything behind him is open
                lp = Vec3(lp.x * 0.45, 4.4, 0)
            elif self.form != "attack" and hp.y > 5.2:       # he is in the back corner: hold the middle
                lp = Vec3(lp.x * 0.7, 3.2, 0)
            k = 0.7 * max(0.0, 0.75 - self.trust) / 0.75     # an idle partner: cover the whole court from its centre
            lp = lp * (1.0 - k) + Vec3(max(-0.5, min(0.5, -hp.x * 0.4)), 3.5, 0) * k
            lp = self.spread(lp, hp, L(a.pos, s))
        return L(lp, s)

    @staticmethod
    def spread(lp, other, me, room=1.75):
        """Shift a target (team-local) so that the partners never stand on top of each other."""
        d = Vec3(lp.x - other.x, lp.y - other.y, 0)
        if d.length() >= room:
            return lp
        if d.length() < 0.5:                    # same place: go to the side he is on anyway
            d = Vec3(me.x - other.x or 0.1, 0.35, 0)
        d.normalize()
        p = Vec3(other.x + d.x * room, other.y + d.y * room, 0)
        if abs(p.x) > 2.6 or not 1.5 < p.y < 6.4:        # no room there: sideways towards the open half
            p = Vec3(other.x + (-room if other.x > 0 else room), max(2.2, min(5.6, lp.y)), 0)
        return p
