"""Turns game state into HUD updates: stamina, context hints, mini-map and first-person guides."""
import math

from .. import config as C
from ..sim import shots


class HudFeed:
    def __init__(self, game):
        self.g = game
        self.hint_timer = 0.0
        self.shown = None

    def update(self, rdt):
        g = self.g
        if g.state not in ("serve", "rally", "point"):
            return
        a = g.player
        g.ui.set_stamina(a.stamina, g.ai.stamina, C.COST["smash"], C.JUMP_COST + C.COST["jump_smash"], C.MAX_STAMINA)
        aim = None
        pend = a.pending or a.intent
        shot = None
        if pend is not None and g.state == "rally" and g.hitting.incoming(a):
            shot = g.hitting.preview(a)
            aim = shots.aim_point(shot, pend["aim"])
            g.fx.set_aim(g.vec(*aim, 0), (0.4, 0.9, 1.0, 1))
        self.hint_timer -= rdt
        shown = (shot, tuple(pend["aim"])) if shot is not None else None
        if self.hint_timer <= 0 or shown != self.shown:         # a key press shows in the same frame
            self.hint_timer, self.shown = 0.08, shown
            load = pend["charge"] if pend is not None and pend["kind"] == "smash" and g.state == "rally" else 0.0
            if load > 0.0:
                bar = int(load * 10.0 + 0.001)
                g.ui.set_shot_hint("杀球蓄力 " + "■" * bar + "□" * (10 - bar) + ("  满！" if load >= 0.999 else "  %d%%" % (load * 100))
                                   + (" · " + shots.aim_text(pend["aim"]) if shot is not None else ""))
            elif shot is not None:
                g.ui.set_shot_hint(C.SHOT_NAMES[shot].rstrip("！") + " · " + shots.aim_text(pend["aim"])
                                   + ("  (可换键 · A/D/W/S 改落点)" if pend is a.intent else "  (A/D/W/S 改落点)"))
            else:
                g.ui.set_shot_hint(self._hint())
        self._guides(aim)

    # ------------------------------------------------------------------ first person
    def _guides(self, aim):
        g = self.g
        on = g.first_person
        a = g.player
        sh = g.shuttle
        sp = g.movement.spot if on and g.settings.get("hint") else None
        if not on:
            g.fx.set_fp_guide(None, None, g.real_time, False)
            g.fx.set_timing(None)
            g.ui.set_minimap(False)
            g.ui.set_step_guide(None)
            return
        land = None
        if sp is not None:
            d = g.vec(sp["stand"].x - a.pos.x, sp["stand"].y - a.pos.y, 0)
            dist = d.length()
            t = sp["t"] - g.sim_time
            ok = dist < 0.42
            g.fx.set_fp_guide(a.pos, sp["stand"], g.real_time, True, ok)
            land = (sp["stand"].x, sp["stand"].y)
            hot = g.hitting.in_reach(a, sp["clip"], sh.pos)
            g.fx.set_timing(sh.pos, max(0.0, min(1.0, t / 1.1)), hot, (sh.pos - g.camera.getPos(g.render)).length())
            # arrow relative to the view: 0 = straight ahead, + = to the right
            ang = math.degrees(math.atan2(d.x, d.y)) + g.fp_cam.yaw.x
            g.ui.set_step_guide((ang, dist, ok, t))
        else:
            g.fx.set_fp_guide(None, None, g.real_time, False)
            g.fx.set_timing(None)
            g.ui.set_step_guide(None)
        g.ui.set_minimap(True, players=[(b.key, b.team, b.pos.x, b.pos.y) for b in g.athletes],
                         shuttle=tuple(sh.pos) if sh.state != "dead" else None, landing=land, aim=aim,
                         gaze_deg=g.fp_cam.yaw.x)

    # ------------------------------------------------------------------ context hint
    def _hint(self):
        g = self.g
        sh = g.shuttle
        a = g.player
        if g.state == "serve" and g.server_ath is a:
            return "发球：J 高远 · L 网前"
        if g.state != "rally" or sh.last != "A" or sh.state != "flight":
            return None
        if a.airborne:
            return "空中  K 跳杀 · J 高远 · I 平高 · L 吊球"
        p = g.hitting.predict_contact(a)
        if p is None:
            return None
        hand = "反手" if a.local_x(p) < -0.1 else "正手"
        if p.z >= shots.OVERHEAD_Z:
            if a.stamina >= C.COST["smash"]:
                return hand + " · 高点  K 杀 · J 高远 · I 平高 · L 吊 · 空格起跳"
            return hand + " · 高点  (耐力不足以杀球)"
        if p.z >= 0.95:
            return hand + " · 中路  I 平抽 · J 推后场"
        if math.hypot(p.x - a.pos.x, p.y - a.pos.y) > C.REACH + 0.35 and a.stamina >= C.COST["dive"]:
            return "远距离低球  Ctrl 鱼跃救球！"
        return hand + " · 低点  J 挑球 · L 放网"
