"""Computer opponent: reads the shuttle trajectory, moves to an intercept point, picks shots.
Plays on the y>0 half, facing -y."""
import math
import random
from panda3d.core import Vec3

LEVELS = {
    "简单": dict(speed=4.3, react=0.34, err=0.55, smash_p=0.25, jump_p=0.00, mistake=0.12, leave_out=0.35, anticip=0.2),
    "普通": dict(speed=5.1, react=0.25, err=0.38, smash_p=0.45, jump_p=0.10, mistake=0.06, leave_out=0.65, anticip=0.45),
    "困难": dict(speed=5.8, react=0.17, err=0.25, smash_p=0.62, jump_p=0.25, mistake=0.03, leave_out=0.9, anticip=0.7),
}


def _lerp_level(f):
    a, b = LEVELS["简单"], LEVELS["困难"]
    return {k: a[k] + (b[k] - a[k]) * f for k in a}


class AIController:
    def __init__(self, difficulty="普通"):
        self.difficulty = difficulty
        self.skill = 0.5  # adaptive skill 0..1
        self.p = dict(LEVELS.get(difficulty, LEVELS["普通"])) if difficulty != "自适应" else _lerp_level(self.skill)
        self.reset()

    def reset(self):
        self.fault = None
        self.plan = None
        self.react_timer = 0.0
        self.seen_shot = -1
        self.serve_timer = None
        self.swung = False
        self.dive_tried = False
        self.leaving = False
        self.in_smash = False
        self.in_jump_smash = False
        self.in_speed = 0.0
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
        """w is the Game. Returns desired velocity (Vec3)."""
        me = w.ai
        sh = w.shuttle
        pos = me.pos
        if w.state == "serve":
            self.plan = None
            self.in_smash = False
            self.in_jump_smash = False
            self.in_speed = 0.0
            if w.server == "A" and sh.state == "held":
                if self.serve_timer is None:
                    self.serve_timer = random.uniform(0.9, 1.6)
                self.serve_timer -= dt
                if self.serve_timer <= 0:
                    self.serve_timer = None
                    w.ai_serve("short" if random.random() < 0.62 else "high")
            return Vec3(0, 0, 0)
        self.serve_timer = None
        if w.state != "rally" or sh.state != "flight":
            return self._goto(pos, self.base, dt, slow=True)

        if sh.last == "A":
            # recover to base; shade toward expected reply
            self.plan = None
            self.swung = False
            self.dive_tried = False
            self.leaving = False
            self.in_smash = False
            self.in_jump_smash = False
            self.in_speed = 0.0
            tgt = Vec3(self.base)
            land = w.predicted_land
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
            self.react_timer = self.p["react"] * random.uniform(0.8, 1.25)
            if self.in_smash:
                anticip = self.p["anticip"]
                heavy = self.in_speed >= 78.0 or self.in_jump_smash
                extra = (0.06 + 0.08 * (1.0 - anticip)) if heavy else (0.02 + 0.05 * (1.0 - anticip))
                self.react_timer = min(self.react_timer + extra, 0.20 + 0.24 * (1.0 - anticip))
            self.plan = None
            self.swung = False
            self.dive_tried = False
            self.leaving = False
        if self.react_timer > 0:
            self.react_timer -= dt
            if self.in_smash:
                # realistic human freeze / split-step while visually reading smash direction
                return Vec3(0, 0, 0)
            # anticipation: mild drift toward the expected area on non-smash shots
            land = w.predicted_land
            if land is not None and land.y > 0:
                guess = Vec3(land.x * 0.6, min(5.5, max(1.0, land.y)), 0)
                v = self._goto(pos, guess, dt, slow=False)
                return v * self.p["anticip"] * 0.38
            return Vec3(0, 0, 0)
        if self.leaving:
            return self._goto(pos, Vec3(pos.x, pos.y, 0), dt, slow=True)
        if self.plan is None:
            self.plan = self._make_plan(w)
            if self.plan is None:
                return Vec3(0, 0, 0)
        plan = self.plan
        tleft = plan["t"] - w.sim_time
        # diving save when a low incoming shot is slightly out of normal running reach
        t_dive_min = 0.14 if self.in_smash else 0.08
        if (not self.swung and not self.dive_tried and me.dive is None and me.dive_cd <= 0
                and me.stamina >= w.DIVE_COST and t_dive_min <= tleft <= 0.36):
            cp = plan["contact"]
            dist = math.hypot(cp.x - pos.x, cp.y - pos.y)
            dmin, dmax = (1.15, 1.90) if self.in_smash else (1.30, 2.35)
            if cp.z <= 1.15 and dmin <= dist <= dmax and (plan["slack"] < -0.04 or dist > 1.65):
                self.dive_tried = True
                anticip = self.p["anticip"]
                if self.in_smash:
                    heavy_dive = self.in_speed >= 80.0 or self.in_jump_smash
                    dive_p = (0.04 + 0.12 * anticip) if heavy_dive else (0.12 + 0.24 * anticip)
                else:
                    dive_p = 0.22 + 0.42 * anticip
                if random.random() < dive_p:
                    self.swung = True
                    w.ai_dive(cp)
                    return Vec3(0, 0, 0)
        if not self.swung and tleft <= plan["windup"] + 0.02:
            self.swung = True
            w.ai_swing(plan["kind"])
        stand = plan["stand"]
        return self._goto(pos, stand, dt, slow=False)

    def _goto(self, pos, tgt, dt, slow):
        d = Vec3(tgt.x - pos.x, tgt.y - pos.y, 0)
        dist = d.length()
        vmax = self.p["speed"] * (0.55 if slow else 1.0)
        if dist < 0.04:
            return Vec3(0, 0, 0)
        sp = min(vmax, dist * 7.0)
        d.normalize()
        return d * sp

    def _make_plan(self, w):
        me = w.ai
        pos = me.pos
        path = w.predict_path
        if not path:
            return None
        land = path[-1][1]
        # judge outs: sometimes leave a shuttle that is going long/wide
        out = abs(land.x) > 2.59 + 0.25 or land.y > 6.70 + 0.25
        if out and random.random() < self.p["leave_out"] and w.serve_flag is False:
            self.leaving = True
            return None
        if w.serve_flag and not w.serve_in_box_pred and random.random() < self.p["leave_out"]:
            self.leaving = True
            return None
        can_jump = me.stamina >= w.JUMP_COST and random.random() < self.p["jump_p"] * 2
        zmax = 3.3 if can_jump else 2.85
        best = None
        fallback = None
        speed = self.p["speed"]
        zmin = 0.16 if self.in_smash else 0.25
        tmin = 0.02 if self.in_smash else 0.05
        for (t_abs, p, v) in path:
            if p.y < 0.3 or p.z < zmin or p.z > zmax:
                continue
            t = t_abs - w.sim_time
            if t < tmin:
                continue
            overhead = p.z >= 1.75
            low = p.z < 0.95
            # forehand side for AI is world -x: stand to +x of the contact point
            for side, off in (("fh", 0.48), ("bh", -0.40)):
                sy = p.y + (0.30 if overhead else (0.70 if low else 0.35))
                stand = Vec3(p.x + off, min(7.3, sy), 0)
                travel = (stand - Vec3(pos.x, pos.y, 0)).length()
                need = travel / speed + 0.06
                slack = t - need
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
        # misjudgement error (larger against fast / heavy smashes)
        e = self.p["err"] * 0.25
        if self.in_smash:
            heavy = self.in_speed >= 78.0 or self.in_jump_smash
            e *= 1.7 if heavy else 1.35
        pick["stand"] += Vec3(random.gauss(0, e), random.gauss(0, e), 0)
        pick["kind"] = self._decide(pick, w)
        pick["windup"] = w.clip_contact_time(pick["kind"], pick["z"])
        return pick

    def _decide(self, plan, w):
        z = plan["z"]
        cy = plan["contact"].y
        pp = w.player.pos
        st = w.ai.stamina
        opts = []
        if z >= 2.0:
            if st >= w.SMASH_COST and cy < 5.6:
                opts.append(("smash", self.p["smash_p"] * (1.4 if cy < 4.0 else 0.8)))
            if st >= w.JUMP_COST and z >= 2.3 and cy < 5.0:
                opts.append(("jump_smash", self.p["jump_p"]))
            opts.append(("clear", 0.35 + (0.45 if pp.y > -2.6 else 0.0)))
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
        pp = w.player.pos
        # unforced / forced errors: pressure from late arrival and fast incoming shots
        self.fault = None
        plan = self.plan or {}
        slack = plan.get("slack", 0.3)
        vin = plan.get("vin", 8.0)
        pressure = 0.30 * max(0.0, min(1.0, (0.25 - slack) / 0.4)) + 0.22 * max(0.0, min(1.0, (vin - 10.0) / 14.0))
        if plan.get("side") == "bh":
            pressure += 0.04
        if w.ai.stamina < 15:
            pressure += 0.05
        anticip = self.p.get("anticip", 0.45)
        p_err = self.p["mistake"] + pressure * (1.25 - 0.5 * anticip)
        sf = 0.0
        if self.in_smash:
            sf = max(0.0, min(1.0, (self.in_speed - 52.0) / 58.0))
            smash_pressure = min(0.38, 0.18 + 0.18 * sf + (0.04 if self.in_jump_smash else 0.0))
            p_err += smash_pressure * (1.15 - 0.35 * anticip)
        p_err = min(0.88, p_err)
        if random.random() < p_err:
            self.fault = "net" if random.random() < (0.52 if self.in_smash else 0.45) else "out"
        if random.random() < 0.7 and abs(pp.x) > 0.25:
            tx = -math.copysign(random.uniform(1.3, 2.15), pp.x)
        else:
            tx = random.uniform(-2.05, 2.05)
        depth = {
            "clear": (5.6, 6.25), "lift": (5.4, 6.2), "push": (4.6, 5.4), "smash": (3.0, 4.8),
            "jump_smash": (2.6, 4.0), "drop": (1.3, 2.2), "net": (0.45, 1.0), "block": (1.0, 1.8),
            "drive": (3.8, 5.2),
        }.get(shot, (3.0, 5.0))
        ty = random.uniform(*depth)
        if shot in ("drop", "net", "block") and pp.y < -4.0:
            ty = min(ty, 1.6)
        err = self.p["err"]
        if self.in_smash:
            err *= 1.25 + 0.35 * sf
            if self.fault is None and shot in ("clear", "lift", "push", "drive"):
                weak_p = min(0.85, (0.28 + 0.42 * sf + (0.10 if self.in_jump_smash else 0.0)) * (1.15 - 0.35 * anticip))
                if random.random() < weak_p:
                    # weak defensive pop-up into mid-court for an easy put-away
                    ty = random.uniform(2.5, 3.9)
                    tx *= 0.65
                elif shot in ("clear", "lift", "push"):
                    ty -= random.uniform(0.25, 0.75) * (0.4 + 0.6 * sf)
        if random.random() < self.p["mistake"]:
            err *= 2.6
        if w.ai.stamina < 15:
            err *= 1.5
        tx += random.gauss(0, err * 0.55)
        ty += random.gauss(0, err * (0.35 if shot in ("net", "drop", "block") else 0.6))
        if self.fault is None:
            ty = max(0.55, ty)
        if self.fault == "out":
            if shot in ("clear", "lift", "push", "drive") and random.random() < 0.6:
                ty = random.uniform(6.95, 7.5)
            else:
                tx = math.copysign(random.uniform(2.75, 3.2), tx if tx else 1.0)
        return (tx, -ty)
