"""Computer player: reads the shuttle trajectory, moves to an intercept point, picks shots.

The controller thinks in a team-local frame where its own half is y>0 and it faces -y
(L(v) = (x*s, y*s) with s = its side).  The same code therefore drives the far-side opponents and
the human's doubles partner.  In doubles it follows the TeamBrain's formation and responsibilities."""
import math
import random
from panda3d.core import Vec3

from .. import config as C
from ..sim import shots

LEVELS = {
    "简单": dict(speed=4.3, react=0.34, err=0.55, smash_p=0.25, jump_p=0.00, mistake=0.12, leave_out=0.35, anticip=0.2),
    "普通": dict(speed=5.1, react=0.25, err=0.38, smash_p=0.45, jump_p=0.10, mistake=0.06, leave_out=0.65, anticip=0.45),
    "困难": dict(speed=5.8, react=0.17, err=0.25, smash_p=0.62, jump_p=0.25, mistake=0.03, leave_out=0.9, anticip=0.7),
    # the human's doubles partner: a sound professional at every difficulty, dives for whatever he cannot reach
    "队友": dict(speed=5.6, react=0.17, err=0.28, smash_p=0.50, jump_p=0.15, mistake=0.03, leave_out=0.95, anticip=0.7, dive=0.92),
}


def _lerp_level(f):
    a, b = LEVELS["简单"], LEVELS["困难"]
    return {k: a[k] + (b[k] - a[k]) * f for k in a}


def _L(v, s):
    return Vec3(v.x * s, v.y * s, v.z)


class AIController:
    def __init__(self, difficulty="普通", me=None):
        self.me = me
        self.difficulty = difficulty
        self.skill = 0.5  # adaptive skill 0..1
        self.p = dict(LEVELS.get(difficulty, LEVELS["普通"])) if difficulty != "自适应" else _lerp_level(self.skill)
        self.reset()

    def reset(self):
        self.fault = None
        self.plan = None
        self.react_timer = 0.0
        self.seen_shot = -1
        self.role = None             # doubles: "play" the shuttle or "cover" the partner
        self.judged = False          # in or out has been decided for this shuttle
        self.serve_timer = None
        self.swung = False
        self.jumped = False
        self.dive_tried = False
        self.leaving = False
        self.in_smash = False
        self.in_jump_smash = False
        self.in_speed = 0.0
        self.in_power = 0.0
        self.base = Vec3(0, 3.6, 0)

    # ---- adaptive difficulty: keep the score close
    def on_point(self, ai_score, player_score, ai_won):
        if self.difficulty != "自适应":
            return
        diff = ai_score - player_score
        self.skill += (-0.05 if ai_won else 0.05)
        self.skill -= diff * 0.012
        self.skill = max(0.0, min(1.0, self.skill))
        self.p = _lerp_level(self.skill)

    # ------------------------------------------------------------------
    def update(self, dt, w):
        """w is the Game. Returns desired world velocity (Vec3)."""
        s = self.me.side
        return _L(self._update_local(dt, w), s)

    def _opponents(self, w):
        return [a for a in w.athletes if a.team != self.me.team]

    def _opp_pos(self, w, near=None):
        """Local position of the opponent to play against (nearest to `near`, local)."""
        s = self.me.side
        opps = [_L(o.pos, s) for o in self._opponents(w)]
        if not opps:
            return Vec3(0, -3.4, 0)
        if near is None or len(opps) == 1:
            return opps[0] if len(opps) == 1 else Vec3((opps[0].x + opps[1].x) * 0.5, (opps[0].y + opps[1].y) * 0.5, 0)
        return min(opps, key=lambda o: (o - near).length())

    def _update_local(self, dt, w):
        me = self.me
        s = me.side
        sh = w.shuttle
        pos = _L(me.pos, s)
        doubles = getattr(w, "doubles", False)
        brain = w.brains.get(me.team) if doubles else None
        if w.state == "serve":
            self.plan = None
            self.in_smash = False
            self.in_jump_smash = False
            self.in_speed = 0.0
            self.in_power = 0.0
            if w.server_ath is me and sh.state == "held":
                if self.serve_timer is None:
                    self.serve_timer = random.uniform(0.9, 1.6)
                self.serve_timer -= dt
                if self.serve_timer <= 0:
                    self.serve_timer = None
                    # doubles is mostly served short
                    p_short = 0.85 if doubles else 0.62
                    w.ai_serve("short" if random.random() < p_short else "high", me)
            return Vec3(0, 0, 0)
        self.serve_timer = None
        if w.state != "rally" or sh.state != "flight":
            return self._goto(pos, self.base, dt, slow=True)

        if brain is not None and sh.last == me.team:
            # own team's shot on its way: take up the formation position
            self.plan = None
            self.swung = False
            self.dive_tried = False
            self.leaving = False
            if me.pending is not None:       # the partner got it first: pull the racket back
                w.hitting.cancel(me)
                if me.char.clip is not None and me.char.clip_t < me.char.clip.contact:
                    me.char.clip = None
            return self._goto(pos, _L(brain.target_pos(me), s), dt, slow=False)

        if sh.last == me.team:
            # recover to base; shade toward expected reply
            self.plan = None
            self.swung = False
            self.dive_tried = False
            self.leaving = False
            self.in_smash = False
            self.in_jump_smash = False
            self.in_speed = 0.0
            self.in_power = 0.0
            tgt = Vec3(self.base)
            land = _L(w.predicted_land, s) if w.predicted_land is not None else None
            if land is not None:
                tgt.x = max(-0.9, min(0.9, -land.x * 0.25))
                tgt.y = 3.5 if land.y < -4.0 else 3.2
            return self._goto(pos, tgt, dt, slow=False)

        # incoming shot from the player
        if w.shot_id != self.seen_shot:
            self.seen_shot = w.shot_id
            shot_kind = "" if getattr(w, "serve_flag", False) else getattr(w, "last_shot", "")
            self.in_speed = sh.vel.length()
            self.in_smash = shot_kind in ("smash", "jump_smash") and self.in_speed >= 15.0
            self.in_jump_smash = self.in_smash and shot_kind == "jump_smash"
            charge = float(getattr(w, "last_charge", 0.0)) if self.in_smash else 0.0
            sp_f = max(0.0, min(1.0, (self.in_speed - 52.0) / 56.0))
            self.in_power = (max(0.0, min(1.0, 0.55 * sp_f + 0.45 * charge + (0.18 if self.in_jump_smash else 0.0)))
                             if self.in_smash else 0.0)
            self.react_timer = self.p["react"] * random.uniform(0.8, 1.25)
            if self.in_smash:
                anticip = self.p["anticip"]
                pw = self.in_power
                if pw < 0.35:
                    # uncharged / light smash: sharp defensive reflex so rallies stay lively
                    self.react_timer = self.p["react"] * (0.40 + 0.34 * (pw / 0.35)) * random.uniform(0.85, 1.10)
                elif pw < 0.72:
                    # medium-charge smash: moderate pressure
                    f = (pw - 0.35) / 0.37
                    self.react_timer = self.p["react"] * (0.86 + 0.24 * f) + (0.015 + 0.04 * f) * (1.0 - anticip)
                else:
                    # full-charge heavy smash / jump smash: explosive put-away punch
                    extra = 0.065 + 0.085 * (1.0 - anticip)
                    self.react_timer = min(self.react_timer + extra, 0.21 + 0.24 * (1.0 - anticip))
                if doubles:
                    self.react_timer *= 0.75     # half the court to cover: set for the smash earlier
            self.plan = None
            self.swung = False
            self.jumped = False
            self.dive_tried = False
            self.leaving = False
            self.judged = False
            self.role = None
        if brain is not None:
            role = "play" if brain.responsible(me) or me.pending is not None else "cover"
            if role != self.role:
                if self.role == "cover":     # taking over: he has been watching the shuttle all along
                    self.react_timer = min(self.react_timer, 0.04)
                self.role = role
                self.plan = None
            elif self.plan is not None and role == "play" and me.pending is None and me.dive is None \
                    and w.sim_time > self.plan["t"] + 0.03:
                self.plan = None             # went past: is there a later chance?
            if self.plan is None and me.pending is None:
                self.swung = self.jumped = self.dive_tried = False
            if role == "cover":
                self.react_timer -= dt
                return self._goto(pos, self._cover_point(w, brain, pos), dt, slow=False)
        if self.react_timer > 0:
            self.react_timer -= dt
            if self.in_smash and self.react_timer < 0.6 * self.p["react"] and self._no_time(w) and self._last_ditch(w, pos):
                return Vec3(0, 0, 0)         # a reflex: the shuttle would be down before he can think
            if self.in_smash and self.in_power >= 0.40:
                # realistic human freeze / split-step while visually reading heavy smash direction
                return Vec3(0, 0, 0)
            # anticipation: mild drift toward the expected area (lighter on uncharged smashes)
            land = _L(w.predicted_land, s) if w.predicted_land is not None else None
            if land is not None and land.y > 0:
                guess = Vec3(land.x * 0.6, min(5.5, max(1.0, land.y)), 0)
                v = self._goto(pos, guess, dt, slow=False)
                scale = 0.24 if self.in_smash else 0.38
                return v * self.p["anticip"] * scale
            return Vec3(0, 0, 0)
        if self.leaving:
            return self._goto(pos, Vec3(pos.x, pos.y, 0), dt, slow=True)
        if self._last_ditch(w, pos):
            return Vec3(0, 0, 0)
        if self.plan is None:
            self.plan = self._make_plan(w)
            if self.plan is None:
                if brain is not None and not self.leaving and w.predicted_land is not None:
                    return self._goto(pos, _L(w.predicted_land, s), dt, slow=False)      # keep chasing it
                return Vec3(0, 0, 0)
        plan = self.plan
        tleft = plan["t"] - w.sim_time
        # diving save when a low incoming shot is slightly out of normal running reach
        pw = self.in_power if self.in_smash else 0.0
        t_dive_min = (0.09 if pw < 0.35 else (0.12 if pw < 0.72 else 0.15)) if self.in_smash else 0.08
        if (not self.swung and not self.dive_tried and me.dive is None and me.dive_cd <= 0
                and me.stamina >= C.COST["dive"] and t_dive_min <= tleft <= 0.38):
            cp = plan["contact"]
            dist = math.hypot(cp.x - pos.x, cp.y - pos.y)
            if self.in_smash:
                dmax = 2.25 if pw < 0.35 else (2.00 if pw < 0.72 else 1.85)
                dmin = 1.12
            else:
                dmin, dmax = 1.30, 2.35
            if cp.z <= 1.20 and dmin <= dist <= dmax and (plan["slack"] < -0.03 or dist > 1.62):
                self.dive_tried = True
                anticip = self.p["anticip"]
                if self.in_smash:
                    if pw < 0.35:
                        dive_p = 0.44 + 0.36 * anticip
                    elif pw < 0.72:
                        dive_p = 0.22 + 0.26 * anticip
                    else:
                        dive_p = 0.04 + 0.10 * anticip
                else:
                    dive_p = 0.22 + 0.42 * anticip
                dive_p = max(dive_p, self.p.get("dive", 0.0))
                if random.random() < dive_p:
                    self.swung = True
                    w.ai_dive(_L(cp, s), me)
                    return Vec3(0, 0, 0)
        if plan["jump_at"] is not None and not self.jumped and w.sim_time >= plan["jump_at"]:
            self.jumped = True
            # only leave the floor when the shuttle will really be above
            if math.hypot(plan["stand"].x - pos.x, plan["stand"].y - pos.y) < 0.8:
                w.ai_jump(me)
        if not self.swung and tleft <= plan["windup"] + 0.02:
            self.swung = True
            w.ai_swing(plan["kind"], me)
        stand = plan["stand"]
        return self._goto(pos, stand, dt, slow=False)

    def _no_time(self, w):
        """The shuttle lands in the court as soon as he has read it: too late for a stroke."""
        land = w.predicted_land
        return (land is not None and bool(w.predict_path) and abs(land.x) < 3.05 and abs(land.y) < 6.7
                and w.predict_path[-1][0] - w.sim_time - self.react_timer < 0.12)

    def _last_ditch(self, w, pos):
        """The partner never just watches a shuttle land: too late for a stroke, he throws himself at it."""
        me = self.me
        if ("dive" not in self.p or w.predicted_land is None or not w.predict_path or me.pending is not None
                or me.dive is not None or me.jump is not None or self.dive_tried or me.stamina < C.COST["dive"]):
            return False
        left = w.predict_path[-1][0] - w.sim_time
        land = _L(w.predicted_land, me.side)
        dist = math.hypot(land.x - pos.x, land.y - pos.y)
        if not (0.08 < left < 0.27 and land.y > 0.1 and 1.0 < dist < 3.3):
            return False
        self.dive_tried = self.swung = True
        w.ai_dive(_L(land, me.side), me)
        return True

    def _cover_point(self, w, brain, pos):
        """While the partner plays: between the formation and the spot where a missed shuttle can still be saved."""
        s = self.me.side
        home = _L(brain.target_pos(self.me), s)
        after = brain.cover_from(self.me)
        if after is None or self.react_timer > 0:
            return home
        mate = _L(brain.partner(self.me).pos, s)
        best = None
        for (t_abs, p, v) in w.predict_path:
            lp = _L(p, s)
            if t_abs < after or lp.y < 0.3 or not 0.25 < p.z < 2.6:
                continue
            # stand beside the line of flight, on the side away from the partner
            d = Vec3(lp.x - mate.x, lp.y - mate.y, 0)
            gap = d.length()
            stand = Vec3(lp.x, min(7.2, lp.y + 0.45), 0)
            if gap < 1.5:
                stand = brain.spread(stand, mate, pos, 1.5)
            late = (stand - Vec3(pos.x, pos.y, 0)).length() / self.p["speed"] - (t_abs - w.sim_time)
            if best is None or late < best[0]:
                best = (late, stand)
        if best is None:
            return home
        k = brain.cover_weight(self.me)
        return brain.spread(home * (1.0 - k) + best[1] * k, mate, pos, 1.45)

    def _goto(self, pos, tgt, dt, slow):
        d = Vec3(tgt.x - pos.x, tgt.y - pos.y, 0)
        dist = d.length()
        vmax = self.p["speed"] * (0.55 if slow else 1.0)
        if not slow and self.in_smash and self.in_power < 0.65:
            # defensive reflex burst against non-heavy smashes
            vmax *= 1.0 + 0.15 * (1.0 - self.in_power / 0.65)
        if dist < 0.04:
            return Vec3(0, 0, 0)
        sp = min(vmax, dist * 7.0)
        d.normalize()
        return d * sp

    def _make_plan(self, w):
        me = self.me
        s = me.side
        pos = _L(me.pos, s)
        path = [(t, _L(p, s), _L(v, s)) for (t, p, v) in w.predict_path]
        if not path:
            return None
        land = path[-1][1]
        # judge outs: sometimes leave a shuttle that is going long/wide
        half_w = 3.05 if getattr(w, "doubles", False) else 2.59
        out = abs(land.x) > half_w + 0.25 or land.y > 6.70 + 0.25
        if not self.judged:
            self.judged = True
            if (not w.serve_in_box_pred if w.serve_flag else out) and random.random() < self.p["leave_out"]:
                self.leaving = True
                if me is getattr(w, "mate", None) and getattr(w, "doubles", False):
                    w.partner_call(me, "出界，放！")
                return None
        can_jump = me.stamina >= C.JUMP_COST + C.COST["smash"] and random.random() < self.p["jump_p"] * 2
        zmax = 3.10 if can_jump else 2.80
        best = None
        fallback = None
        speed = self.p["speed"]
        if self.in_smash and self.in_power < 0.65:
            speed *= 1.0 + 0.15 * (1.0 - self.in_power / 0.65)
        zmin = 0.16 if self.in_smash else 0.25
        tmin = 0.02 if self.in_smash else 0.05
        off_of = w.hitting.contact_off
        for (t_abs, p, v) in path:
            if p.y < 0.3 or p.z < zmin or p.z > zmax:
                continue
            t = t_abs - w.sim_time
            if t < tmin:
                continue
            overhead = p.z >= shots.OVERHEAD_Z
            for side in ("fh", "bh"):
                # stand where this stroke's racket really meets the shuttle (forehand = local -x)
                off = off_of[shots.clip_for("clear", p.z, 0.4 if side == "fh" else -0.5)]
                stand = Vec3(p.x + off.x, max(0.4, min(7.3, p.y + off.y)), 0)
                travel = max(0.0, (stand - Vec3(pos.x, pos.y, 0)).length() - 0.25)
                slack = t - travel / speed - 0.05
                score = p.z * 0.9 - t * 0.25 + (0.7 if overhead else 0) - (0.3 if side == "bh" else 0)
                cand = dict(t=t_abs, contact=Vec3(p), stand=stand, side=side, z=p.z, slack=slack, vin=v.length())
                if slack >= 0:
                    if best is None or score > best[0]:
                        best = (score, cand)
                else:
                    if fallback is None or slack > fallback[0]:
                        fallback = (slack, cand)
        pick = best[1] if best else (fallback[1] if fallback else None)
        if pick is None:
            return None
        pick["kind"] = self._decide(pick, w)
        air = can_jump and pick["z"] >= 2.62 and pick["side"] == "fh" and pick["slack"] > 0.0
        pick["windup"] = w.hitting.clip_time(pick["kind"], pick["z"], air)
        pick["jump_at"] = None
        if air:
            # take off so that the body is at the needed height exactly at contact
            h = max(0.18, min(0.92 * C.JUMP_H, pick["z"] - 2.45))
            v0 = math.sqrt(2.0 * C.JUMP_G * C.JUMP_H)
            rise = (v0 - math.sqrt(max(0.0, v0 * v0 - 2.0 * C.JUMP_G * h))) / C.JUMP_G
            pick["jump_at"] = pick["t"] - rise - C.JUMP_CROUCH - 0.02
        # exact standing spot for the chosen stroke, then misjudge it a little
        # (accurate on light smashes, rattled on heavy / jump smashes)
        off = off_of[shots.clip_for(pick["kind"], pick["z"], 0.4 if pick["side"] == "fh" else -0.5, air)]
        cp = pick["contact"]
        e = self.p["err"] * 0.25
        if self.in_smash:
            e *= 1.02 + 0.74 * (self.in_power ** 1.35)
        pick["stand"] = Vec3(cp.x + off.x + random.gauss(0, e), max(0.4, min(7.3, cp.y + off.y + random.gauss(0, e))), 0)
        return pick

    def _decide(self, plan, w):
        z = plan["z"]
        cy = plan["contact"].y
        pp = self._opp_pos(w)
        st = self.me.stamina
        opts = []
        if z >= 2.0:
            if st >= C.COST["smash"] and cy < 5.6:
                attack = 1.5 if getattr(w, "doubles", False) else 0.8         # doubles is the attacking game
                opts.append(("smash", attack * self.p["smash_p"] * (1.4 if cy < 4.0 else 0.8) * (1.5 if z >= 2.62 else 1.0)))
            opts.append(("clear", 0.27 + (0.30 if pp.y > -2.6 else 0.0)))
            opts.append(("drive", 0.10 + (0.32 if pp.y > -3.4 else 0.0)))        # 平高球 behind a forward opponent
            opts.append(("drop", 0.30 + (0.35 if pp.y < -4.6 else 0.0)))
        elif z >= 1.0:
            if self.in_smash:
                opts.append(("drop", 0.45))
                opts.append(("clear", 0.35))
                opts.append(("drive", 0.20))
            else:
                opts.append(("drive", 0.45))
                opts.append(("drop", 0.25))
                opts.append(("clear", 0.30))
        else:
            if cy < 2.4:
                opts.append(("drop", 0.55))
                opts.append(("clear", 0.45))
            elif self.in_smash:
                opts.append(("clear", 0.60))
                opts.append(("drop", 0.40))
            else:
                opts.append(("clear", 0.75))
                opts.append(("drop", 0.25))
        tot = sum(wt for _, wt in opts)
        r = random.uniform(0, tot)
        for k, wt in opts:
            r -= wt
            if r <= 0:
                return k
        return opts[-1][0]

    def choose_target(self, shot, contact, w):
        """Returns a WORLD (x, y) target on the opponents' half."""
        s = self.me.side
        tx, ty = self._choose_target_local(shot, _L(contact, s), w)
        return (tx * s, ty * s)

    def _choose_target_local(self, shot, contact, w):
        pp = self._opp_pos(w)
        # unforced / forced errors: pressure from late arrival and fast incoming shots
        self.fault = None
        plan = self.plan or {}
        slack = plan.get("slack", 0.3)
        vin = plan.get("vin", 8.0)
        pw = self.in_power if self.in_smash else 0.0
        vin_w = (0.07 + 0.15 * pw) if self.in_smash else 0.22
        slack_w = (0.18 + 0.12 * pw) if self.in_smash else 0.28
        pressure = slack_w * max(0.0, min(1.0, (0.24 - slack) / 0.4)) + vin_w * max(0.0, min(1.0, (vin - 10.0) / 14.0))
        if plan.get("side") == "bh":
            pressure += 0.04
        if self.me.stamina < 15:
            pressure += 0.05
        anticip = self.p.get("anticip", 0.45)
        p_err = self.p["mistake"] + pressure * (1.20 - 0.5 * anticip)
        if self.in_smash:
            # light uncharged smash: low extra fault rate -> AI lifts/blocks back reliably
            # heavy charged / jump smash: high forced-error pressure -> decisive winner!
            smash_pressure = min(0.42, 0.03 + 0.36 * (pw ** 1.45) + (0.05 if (self.in_jump_smash and pw >= 0.60) else 0.0))
            p_err += smash_pressure * (1.15 - 0.35 * anticip)
        p_err = min(0.88, p_err)
        if random.random() < p_err:
            self.fault = "net" if random.random() < (0.52 if self.in_smash else 0.45) else "out"
        doubles = getattr(w, "doubles", False)
        if doubles:
            # doubles: hit into the space between / away from both opponents
            opps = [_L(o.pos, self.me.side) for o in self._opponents(w)]
            best, best_sc = 0.0, -1.0
            smash = shot in C.SMASHES                # smashes are placed: into the gap or down the line
            for cand in (-2.7, -1.6, -0.8, 0.0, 0.8, 1.6, 2.7) if smash else (-2.4, -1.6, -0.8, 0.0, 0.8, 1.6, 2.4):
                d = min(abs(cand - o.x) for o in opps)
                sc = d + random.uniform(0, 0.2 if smash else 0.6)
                if sc > best_sc:
                    best, best_sc = cand, sc
            tx = best
        elif random.random() < 0.7 and abs(pp.x) > 0.25:
            tx = -math.copysign(random.uniform(1.3, 2.15), pp.x)
        else:
            tx = random.uniform(-2.05, 2.05)
        depth = {
            "clear": (5.6, 6.25), "flat_clear": (5.4, 6.15), "lift": (5.4, 6.2), "push": (4.6, 5.4), "smash": (3.0, 4.8),
            "jump_smash": (2.6, 4.0), "drop": (1.3, 2.2), "net": (0.45, 1.0), "block": (1.0, 1.8),
            "drive": (3.8, 5.2),
        }.get(shot, (3.0, 5.0))
        ty = random.uniform(*depth)
        if shot in ("drop", "net", "block") and pp.y < -4.0:
            ty = min(ty, 1.6)
        err = self.p["err"]
        if self.in_smash:
            err *= 1.05 + 0.52 * pw
            if self.fault is None and shot in ("clear", "flat_clear", "lift", "push", "drive"):
                weak_p = min(0.85, (0.10 + 0.62 * (pw ** 1.35) + (0.10 if (self.in_jump_smash and pw >= 0.60) else 0.0)) * (1.15 - 0.35 * anticip))
                if random.random() < weak_p:
                    # weak defensive pop-up into mid-court for an easy put-away
                    ty = random.uniform(2.5, 3.9)
                    tx *= 0.65
                elif shot in ("clear", "flat_clear", "lift", "push"):
                    ty -= random.uniform(0.18, 0.72) * (0.25 + 0.75 * pw)
        if random.random() < self.p["mistake"]:
            err *= 2.6
        if self.me.stamina < 15:
            err *= 1.5
        tx += random.gauss(0, err * 0.55)
        ty += random.gauss(0, err * (0.35 if shot in ("net", "drop", "block") else 0.6))
        if self.fault is None:
            ty = max(0.55, ty)
        if self.fault == "out":
            if shot in ("clear", "flat_clear", "lift", "push", "drive") and random.random() < 0.6:
                ty = random.uniform(6.95, 7.5)
            else:
                edge = 3.05 if doubles else 2.59
                tx = math.copysign(random.uniform(edge + 0.16, edge + 0.6), tx if tx else 1.0)
        if doubles and shot in ("clear", "flat_clear", "lift", "push") and self.fault is None:
            ty = min(ty, 6.45)
        return (tx, -ty)
