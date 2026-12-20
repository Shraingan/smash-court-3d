"""Doubles team brain: formation (attack = front/back, defence = side-by-side), rotation and
who takes the incoming shuttle.  One brain per team; the human's partner and both computer
opponents read their positions and responsibilities from it.

Team-local frame: L(v) = (x*s, y*s) with s = team side (+1 for the far team).  In that frame the
team's own half is y>0 and the net is at y=0, exactly like the singles AI's frame."""
import math
from panda3d.core import Vec3

ATTACKING = ("smash", "jump_smash", "drop", "net", "block", "drive")
LIFTING = ("clear", "lift", "push", "serve_high", "dive_lift")
RUN_SPEED = 4.9


def L(v, s):
    return Vec3(v.x * s, v.y * s, v.z)


class TeamBrain:
    def __init__(self, game, team):
        self.g = game
        self.team = team
        self.form = "serve"      # serve | attack | defence
        self.front = None        # athlete playing at the net in attack formation
        self.left = None         # athlete covering the left half (team-local x<0) in defence
        self.assignee = None     # athlete responsible for the incoming shuttle
        self.seen_shot = -1
        self.called = -1
        self.locked = False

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

    # ---------------------------------------------------------------- per frame
    def update(self, dt):
        g = self.g
        sh = g.shuttle
        if g.state != "rally":
            self.form = "serve"
            self.assignee = None
            self.locked = False
            return
        if g.shot_id != self.seen_shot:
            self.seen_shot = g.shot_id
            self.locked = False
            self._on_new_shot()
        if sh.state == "flight" and sh.last != self.team:
            if not self.locked:
                self.assignee = self._responsibility()
            # once someone has started a swing or a dive the choice is final
            for m in self.members():
                if m.pending is not None or m.dive is not None:
                    self.assignee = m
                    self.locked = True
            self._call()
        else:
            self.assignee = None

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
    def _first_reach(self, a):
        """(t, point) of the earliest reachable contact for athlete a on the predicted path."""
        g = self.g
        s = self.side
        best = None
        for (t_abs, p, v) in g.predict_path:
            t = t_abs - g.sim_time
            if t < 0.02:
                continue
            lp = L(p, s)
            if lp.y < 0.25 or not (0.2 < p.z < 2.95):
                continue
            d = math.hypot(p.x - a.pos.x, p.y - a.pos.y)
            need = max(0.0, d - 0.9) / RUN_SPEED + 0.05
            if need <= t:
                return t, lp
            if best is None or need - t < best[0]:
                best = (need - t, lp, t)
        if best is None:
            return None
        return 9.0 + best[0], best[1]

    def _responsibility(self):
        g = self.g
        mem = self.members()
        if len(mem) < 2:
            return mem[0]
        # serve: only the receiver may return it
        if g.serve_flag and getattr(g, "receiver", None) in mem:
            return g.receiver
        a, b = mem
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
            rk = rb if self.front is a else ra
            lp = rf[1]
            pref = self.front if (lp.y < 3.1 and lp.z < 2.1) else back
        else:
            left = self.left if self.left in mem else min(mem, key=lambda m: L(m.pos, self.side).x)
            right = self.partner(left)
            # zone of the earliest reachable contact point
            lp = (ra if ra[0] <= rb[0] else rb)[1]
            if abs(lp.x) < 0.35:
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

    def _call(self):
        """'我来！' / '你的！' calls between the human and the AI partner."""
        g = self.g
        if self.team != "P" or not g.doubles or self.assignee is None:
            return
        key = (self.seen_shot, self.assignee.key)
        if self.called == key:
            return
        # call once per shot, plus once more if the partner has to take over a ball left to the human
        if isinstance(self.called, tuple) and self.called[0] == self.seen_shot and self.assignee is g.player:
            return
        self.called = key
        if self.assignee is g.player:
            g.partner_call(g.mate, "你的！")
        else:
            g.partner_call(g.mate, "我来！")

    # ---------------------------------------------------------------- positions
    def target_pos(self, a):
        """World position athlete a should hold when not playing the shuttle."""
        g = self.g
        s = self.side
        sh = g.shuttle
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
        return L(lp, s)
