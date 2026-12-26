"""The game application: builds the world, owns the match state machine and runs the frame loop.

    menu -> serve -> rally -> point -> serve ... -> end -> menu

Game is also the "world" object the systems share (g / w in their code):

    controls     keyboard                      controls.py
    movement     running, jump, assist         actors/movement.py
    hitting      swings, contact, serve        actors/hitting.py
    diving       diving saves                  actors/diving.py
    flight       the shuttle in play           sim/flight.py
    match        score and service rules       sim/rules.py
    ctls/brains  computer players              ai/
    ui, fx, arena, tp_cam, fp_cam, hud         presentation
"""
import os
import random

from direct.showbase.ShowBase import ShowBase
from panda3d.core import (AntialiasAttrib, ClockObject, ColorBlendAttrib, DirectionalLight, OrthographicLens,
                          Point2, Point3, TransparencyAttrib, Vec3, WindowProperties)

from . import boot
from . import config as C
from .actors import anticipation
from .actors.athlete import Athlete, Shuttle, new_stats
from .actors.diving import Diving
from .actors.hitting import Hitting
from .actors.movement import EMOTES, Movement
from .ai import AIController, TeamBrain
from .anim.character import Character
from .arena import Arena
from .controls import Controls
from .models import primitives as M
from .sim.flight import Flight
from .sim.rules import Match
from .view import shaders as S
from .view.camera import ThirdPersonCamera, menu_orbit
from .view.effects import Effects, Ribbon
from .view.first_person import FirstPersonCamera
from .view.hud_feed import HudFeed

RED, BLUE = (0.84, 0.13, 0.18, 1), (0.12, 0.36, 0.85, 1)
WHITE, GOLD = (0.98, 0.98, 0.98, 1), (1.0, 0.82, 0.15, 1)
# key: side, team, name, shirt, accent, look, foot ring, racket swoosh
CAST = {
    "P": (-1, "P", "player", RED, WHITE, dict(number="1", headband=WHITE,
                                              hair=(0.11, 0.13, 0.22, 1), skin=(0.91, 0.81, 0.78, 1)),
          (1.0, 0.78, 0.15, 0.70), (1.0, 0.9, 0.7, 0.5)),
    "T": (-1, "P", "mate", RED, WHITE, dict(number="2", racket_variant="jade",
                                            hair=(0.52, 0.20, 0.10, 1), skin=(0.91, 0.86, 0.84, 1)),
          (1.0, 0.55, 0.55, 0.40), (1.0, 0.9, 0.7, 0.4)),
    "A": (1, "A", "cpu", BLUE, GOLD, dict(number="8", racket_variant="crimson",
                                          hair=(0.90, 0.66, 0.26, 1), skin=(0.79, 0.68, 0.60, 1)),
          (0.3, 0.6, 1.0, 0.45), (0.7, 0.85, 1.0, 0.5)),
    "B": (1, "A", "cpu2", BLUE, GOLD, dict(number="5", racket_variant="ice",
                                           hair=(0.58, 0.56, 0.76, 1), skin=(0.92, 0.89, 0.91, 1)),
          (0.45, 0.7, 1.0, 0.40), (0.7, 0.85, 1.0, 0.4)),
}
PLAYING = ("serve", "rally", "point")


class Game(ShowBase):
    def __init__(self, splash=False):
        """splash: opening animation and mesh cache (the real program); tests and tools build everything at once."""
        ShowBase.__init__(self)
        self.disableMouse()
        self.setBackgroundColor(0.02, 0.025, 0.04, 1)
        self.render.setAntialias(AntialiasAttrib.MMultisample)
        self.data_dir = self._data_dir()

        from .ui import UI, load_font
        self.font = load_font(self.loader)
        self.ready = False               # True once the menu is up
        self.splash = None
        if splash:
            from .ui.splash import Splash
            boot.set_cache_dir(os.path.join(self.data_dir, "meshes"))
            self.splash = Splash(self, self.font)
            boot.set_heartbeat(self.splash.pump)
        self._progress(0.06, "正在准备音效")
        try:
            from .audio.sound import Sound
            self.sound = Sound(self.loader, os.path.join(self.data_dir, "sounds"))
        except Exception as e:  # pragma: no cover
            print("sound disabled:", e)
            self.sound = None

        # ---- match state
        self.settings = {"mode": "单打", "view": "第三人称", "difficulty": "自适应", "format": "21分 · 一局",
                         "hint": True, "fullscreen": False}
        self.state = "menu"
        self.paused = False
        self.sim_time = 0.0
        self.real_time = 0.0
        self.match = Match()
        self.rally = 0
        self.longest = 0
        self.point_timer = 0.0
        self.serve_flag = False          # the shuttle in the air is a serve
        self.serve_in_box_pred = True
        self.shot_id = 0
        self.last_shot = ""
        self.last_hitter = None
        self.last_charge = 0.0
        self.predict_path = []           # [(absolute time, position, velocity)] of the current flight
        self.predicted_land = None
        # ---- feedback state shared with the cameras
        self.shake = self.fov_kick = self.hitstop = self.excite = 0.0

        # ---- world
        self._progress(0.14, "正在搭建球场")
        self._setup_lights()
        self.arena = Arena(self.render, self.font)
        self.fx = Effects(self.render, self.camera)
        self.shuttle = Shuttle(self.render)
        self.shuttle.glow = self._shuttle_glow()
        self.trail = Ribbon(self.render, 16, 0.045, (1, 1, 1, 0.55))
        self.swoosh = {}
        cast = {}
        for i, (key, spec) in enumerate(CAST.items()):
            self._progress(0.50 + 0.11 * i, "球员入场")
            cast[key] = self._make_athlete(key, *spec)
        self._progress(0.94, "正在检录")
        self.player, self.mate, self.ai, self.ai2 = (cast[k] for k in "PTAB")
        self.doubles = False
        self.athletes = [self.player, self.ai]
        self.server_ath, self.receiver = self.player, self.ai

        # ---- systems
        self.ui = UI(self, self.font, self.sound)
        self.movement = Movement(self)
        self.hitting = Hitting(self)
        self.diving = Diving(self)
        self.flight = Flight(self)
        self.ctls = {"A": AIController(self.settings["difficulty"], self.ai)}
        self.brains = {}
        self.tp_cam = ThirdPersonCamera(self)
        self.fp_cam = FirstPersonCamera(self)
        self.hud = HudFeed(self)
        self._set_roster(False)
        boot.set_heartbeat(None)
        if self.splash:
            self.splash.finish(self._open)
        else:
            self._open()

    def _progress(self, value, text):
        if self.splash:
            self.splash.progress(value, text)

    def _open(self):
        """Everything is built (and the splash starts to slide away): the menu comes in."""
        self.controls = Controls(self)
        self.taskMgr.add(self._loop, "loop")
        self._enter_menu()
        self.ready = True

    # ------------------------------------------------------------------ construction
    @staticmethod
    def _data_dir():
        d = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "SmashCourt3D")
        os.makedirs(d, exist_ok=True)
        return d

    def _setup_lights(self):
        sun = DirectionalLight("sun")
        sun.setColor((0.95, 0.92, 0.85, 1))
        sun.setShadowCaster(True, 2048, 2048)
        lens = OrthographicLens()
        lens.setFilmSize(18, 24)
        lens.setNearFar(2, 60)
        sun.setLens(lens)
        self.sun = self.render.attachNewNode(sun)
        self.sun.setPos(3.5, -5.0, 24)
        self.sun.lookAt(0, 0.5, 0)
        self.render.setLight(self.sun)
        self.render.setShader(S.make_shader())
        S.apply_defaults(self.render)

    def _shuttle_glow(self):
        glow = M.sprite(0.42, 0.42, (1, 1, 1, 0.55), "sglow")
        glow.reparentTo(self.shuttle.np)
        glow.setTexture(self.fx.glow_tex)
        glow.setBillboardPointEye()
        glow.setTransparency(TransparencyAttrib.MAlpha)
        glow.setAttrib(ColorBlendAttrib.make(ColorBlendAttrib.MAdd, ColorBlendAttrib.OIncomingAlpha,
                                             ColorBlendAttrib.OOne))
        glow.setDepthWrite(False)
        glow.setBin("fixed", 29)
        S.unlit(glow)
        glow.setLightOff(1)
        return glow

    def _make_athlete(self, key, side, team, name, shirt, accent, look, ring, swoosh):
        c = Character(self.render, name, shirt, accent, **look)
        S.glossy(c.root, 20.0, 0.14)
        S.glossy(c.racket, 95.0, 0.72)
        num = c.root.find("**/num")
        if not num.isEmpty():
            num.setShaderOff(1)
        self.fx.foot_ring(key, ring)
        self.swoosh[key] = Ribbon(self.render, 10, 0.12, swoosh)
        return Athlete(key, c, side, team)

    # ------------------------------------------------------------------ small helpers for the systems
    vec = Vec3

    @property
    def view_name(self):
        return self.settings.get("view", "第三人称")

    @property
    def first_person(self):
        return self.view_name == "第一人称" and self.state in PLAYING

    def sfx(self, name, volume=1.0, rate=1.0):
        if self.sound:
            self.sound.play(name, volume, rate)

    def team_of(self, team):
        return [a for a in self.athletes if a.team == team]

    def partner_of(self, a):
        return next((b for b in self.athletes if b is not a and b.team == a.team), None)

    def ctl_of(self, a):
        return self.ctls.get(a.key)

    def by_key(self, key):
        return next(a for a in self.athletes if a.key == key)

    def _project(self, pos):
        """World point -> aspect2d (x, z), clamped inside the window."""
        ar = self.getAspectRatio() if self.win else 16.0 / 9.0
        p2 = Point2()
        if self.cam is None or not self.camLens.project(self.cam.getRelativePoint(self.render, Point3(pos)), p2):
            return 0.0, 0.0
        return max(-ar + 0.14, min(ar - 0.14, p2.x * ar)), max(-0.82, min(0.84, p2.y))

    def tag(self, a, text, color=(1, 1, 1, 1), heavy=False, duration=0.85):
        """Compact shot tag right beside athlete a."""
        if a is self.player and self.first_person:
            pos, side = (0.0, -0.30), "center"
        elif a.dive is not None:
            pos, side = self._project(Vec3(a.pos.x, a.pos.y, 1.35)), "center"
        else:
            side = "left" if a.pos.x > 0.7 else "right"
            pos = self._project(Vec3(a.pos.x + (-0.48 if side == "left" else 0.48), a.pos.y,
                                     a.z + (1.48 if a.side < 0 else 1.78)))
        self.ui.shot_tag(text, pos, color=color, heavy=heavy, side=side, duration=duration, tag_key=a.key)

    def world_tag(self, text, pos, color, duration, key="net"):
        self.ui.shot_tag(text, self._project(pos), color, side="center", duration=duration, tag_key=key)

    def _sys_tag(self, text, color=(0.65, 0.92, 1, 1), duration=0.95):
        self.ui.shot_tag(text, (0.0, 0.78), color, side="center", duration=duration, tag_key="sys")

    def partner_call(self, a, text):
        if not a.char.root.isHidden():
            self.tag(a, text, (1.0, 0.62, 0.55, 1), duration=0.6)

    # ------------------------------------------------------------------ key actions
    def on_shot(self, kind):
        if self.paused:
            return
        a = self.player
        if self.state == "serve":
            if self.server_ath is a and self.hitting.pending_serve is None:
                self.hitting.serve(a, "high" if kind in ("clear", "smash") else "short")
            else:
                self.hitting.press(kind)
        elif self.state == "rally":
            self.hitting.press(kind)

    def on_jump(self):
        if not self.paused and self.state in ("serve", "rally"):
            self.hitting.act("jump")

    def on_dive(self):
        if not self.paused and self.state in ("serve", "rally"):
            self.hitting.act("dive")

    def toggle_view(self):
        if self.paused:
            return
        self.settings["view"] = "第三人称" if self.view_name == "第一人称" else "第一人称"
        self.ui.sync_setting("view", self.settings["view"])
        self._sys_tag("视角：" + self.settings["view"])

    def toggle_mode(self):
        """M in the menu: singles / doubles (the menu background shows the line-up)."""
        if self.state != "menu":
            return
        dbl = self.settings["mode"] != "双打"
        self.settings["mode"] = "双打" if dbl else "单打"
        self.ui.sync_setting("mode", self.settings["mode"])
        self._set_roster(dbl)
        self._sys_tag("模式：" + ("双打（你 + 电脑队友）" if dbl else "单打"), (1.0, 0.85, 0.3, 1), 1.2)

    def toggle_hint(self):
        self.settings["hint"] = not self.settings["hint"]
        self._sys_tag("落点提示：" + ("开" if self.settings["hint"] else "关"), duration=0.85)

    def toggle_fullscreen(self):
        self.settings["fullscreen"] = not self.settings.get("fullscreen")
        self._apply_fullscreen(self.settings["fullscreen"])

    def _apply_fullscreen(self, fs):
        wp = WindowProperties()
        wp.setFullscreen(bool(fs))
        if fs:
            wp.setSize(self.pipe.getDisplayWidth(), self.pipe.getDisplayHeight())
        else:
            wp.setSize(1600, 900)
        try:
            self.win.requestProperties(wp)
        except Exception:
            pass

    # ------------------------------------------------------------------ computer players' actions
    def ai_serve(self, kind, me):
        self.hitting.serve(me, kind)

    def ai_swing(self, kind, me):
        self.hitting.swing(me, kind)

    def ai_jump(self, me):
        return self.state == "rally" and self.movement.start_jump(me)

    def ai_dive(self, target, me):
        if self.state == "rally":
            self.diving.start(me, Vec3(target.x - me.pos.x, target.y - me.pos.y, 0))

    # ------------------------------------------------------------------ menu / match flow
    def _set_roster(self, doubles):
        self.doubles = doubles
        self.athletes = [self.player, self.mate, self.ai, self.ai2] if doubles else [self.player, self.ai]
        for a in (self.mate, self.ai2):
            for n in (a.char.root, self.fx.foot_rings[a.key]):
                n.show() if doubles else n.hide()
            if not doubles:
                self.swoosh[a.key].clear()
                self.swoosh[a.key].update(Vec3(0, 0, 0))

    def _enter_menu(self):
        self.state = "menu"
        self.paused = False
        self._apply_view()
        self.hud._guides(None)
        self.ui.hide_hud()
        self.ui.hide_end()
        self.ui.hide_pause()
        self.shuttle.state = "dead"
        self.shuttle.np.hide()
        self._set_roster(self.settings["mode"] == "双打")
        self._reset_athletes()
        self._menu_places()
        self.ui.show_menu(dict(self.settings), self.start_match, self.userExit, self.on_settings)
        if self.sound:
            self.sound.start_ambient()

    def _menu_places(self):
        if self.doubles:
            spots = ((self.player, 1.0, -2.6), (self.mate, -0.9, -4.4), (self.ai, -1.0, 2.6), (self.ai2, 1.0, 4.4))
        else:
            spots = ((self.player, 0.5, -3.2), (self.ai, -0.5, 3.2))
        for a, x, y in spots:
            a.pos = Vec3(x, y, 0)
            a.vel = Vec3(0, 0, 0)

    def on_settings(self, s):
        old_fs = self.settings.get("fullscreen")
        self.settings.update(s)
        if self.state == "menu":
            self._set_roster(self.settings["mode"] == "双打")
        if self.settings.get("fullscreen") != old_fs:
            self._apply_fullscreen(self.settings["fullscreen"])

    def _reset_athletes(self):
        for a in self.athletes:
            self.movement.end_jump(a)
            a.reset()
            a.char.clip = None
            self.fx.set_charge(a.key, None)

    def start_match(self):
        self.ui.hide_menu()
        self.ui.hide_end()
        self.ui.hide_pause()
        self.paused = False
        doubles = self.settings["mode"] == "双打"
        self._set_roster(doubles)
        diff = self.settings["difficulty"]
        self.ctls = {"A": AIController(diff, self.ai)}
        self.brains = {}
        if doubles:
            self.ctls["B"] = AIController(diff, self.ai2)
            self.ctls["T"] = AIController("队友", self.mate)
            self.brains = {"P": TeamBrain(self, "P"), "A": TeamBrain(self, "A")}
            self.ui.set_team_names("你 / 队友", "P1·P2", "电脑队", "CPU", "男子双打")
        else:
            self.ui.set_team_names("你", "P1", "电脑", "CPU", "男子单打")
        self.match = Match(doubles, *C.FORMATS.get(self.settings["format"], (21, 1)))
        self.longest = 0
        for a in self.athletes:
            a.stamina = C.MAX_STAMINA
            a.stats = new_stats()
        self.ui.show_hud()
        self._update_score_ui()
        self._setup_serve()
        self.sfx("applause", 0.25)               # from far away: nothing may startle at the start of a match

    def on_escape(self):
        if self.state in PLAYING:
            if self.paused:
                self._resume()
            else:
                self.paused = True
                self.ui.show_pause(self._resume, self.start_match, self._enter_menu)

    def _resume(self):
        self.paused = False
        self.ui.hide_pause()

    # ------------------------------------------------------------------ rally flow
    def _setup_serve(self):
        self.state = "serve"
        self.rally = 0
        self.ui.set_rally(0)
        self._reset_athletes()
        m = self.match
        srv, rec = (self.by_key(k) for k in m.serving_pair())
        self.server_ath, self.receiver = srv, rec
        court = "R" if m.serve_right else "L"
        for a in self.athletes:
            xs = m.court_x_sign(a.side, m.court.get(a.key, court))
            if a is srv:
                x, y = (0.45, 2.35) if self.doubles else (0.55, 2.55)
            elif a is rec:
                x, y = (0.65, 2.55) if self.doubles else (0.70, 3.30)
            elif a.team == srv.team:
                x, y = 0.35, 4.2                  # server's partner: behind, near the middle
            else:
                x, y = 1.25, 4.1                  # receiver's partner: back of the own court
            a.pos = Vec3(xs * x, a.side * y, 0)
        sh = self.shuttle
        sh.state = "held"
        sh.last = None
        sh.net_touch = False
        sh.np.show()
        self.serve_flag = False
        self.predict_path = []
        self.predicted_land = None
        self.trail.clear()
        for c in self.ctls.values():
            c.reset()
        self.hitting.hold_serve(srv)
        if srv is self.player:
            self.ui.set_prompt("按 J 发高远球  ·  按 L 发网前球")
        elif srv is self.mate:
            self.ui.set_prompt("队友发球")
        else:
            self.ui.set_prompt("你接发球" if rec is self.player else "队友接发球")

    def on_landed(self):
        """The shuttle touched the floor: line call, statistics, point."""
        sh = self.shuttle
        p = sh.pos
        winner, reason, good = self.match.judge(p.x, p.y, sh.last, self.serve_flag, sh.net_touch)
        hitter = self.last_hitter or self.team_of(sh.last)[0]
        if good:
            hitter.stats["winners"] += 1
            if self.last_shot in C.SMASHES and not self.serve_flag:
                hitter.stats["smash_pts"] += 1
                reason = "杀球得分"
        else:
            hitter.stats["errors"] += 1
        self.fx.floor_ring(p, (0.3, 1.0, 0.5, 1) if good else (1.0, 0.3, 0.3, 1), 1.4, 0.9)
        self.sfx("land", 0.35)
        self._point(winner, reason)

    def _point(self, winner, reason):
        self.state = "point"
        self.point_timer = 2.0
        self.match.point(winner)
        won = winner == "P"
        if self.doubles:
            title = "我方得分！" if won else "电脑队得分"
        else:
            title = "你得分！" if won else "电脑得分"
        who = "队友的球" if self.doubles and self.last_hitter is self.mate else "你的球"
        sub = {"出界": "电脑出界" if won else who + "出界了",
               "下网": "电脑下网" if won else who + "下网了",
               "未过网": "电脑下网" if won else who + "下网了",
               "发球失误": "电脑发球失误" if won else "发球失误",
               "界内": "好球！对方没接到" if won else "没接到这一球"}.get(reason, reason)
        if self.rally >= 10:
            sub += "  ·  %d 拍多拍回合" % self.rally
        self.ui.banner(title, sub, (1.0, 0.85, 0.25, 1) if won else (0.55, 0.75, 1.0, 1), 1.8)
        for a in self.athletes:
            self.hitting.cancel(a)
            if a.dive is None and a.jump is None:
                a.char.play("cheer" if a.team == winner else "sad")
        self.excite = 1.0 if won else 0.5
        if won:
            self.sfx("cheer", 0.8)
        else:                                    # a long rally is applauded whoever wins it
            self.sfx("applause" if self.rally > 8 else "groan", 0.6)
        for k in ("A", "B"):
            if k in self.ctls:
                self.ctls[k].on_point(self.match.score["A"], self.match.score["P"], not won)
        self._update_score_ui()

    def _after_point(self):
        m = self.match
        if m.game_won():
            decided = m.close_game()
            if decided:
                self._match_end(m.server)
                return
            self.ui.banner("第 %d 局结束" % m.game_no, ("你赢下本局 %d : %d" if m.server == "P" else "电脑赢下本局 %d : %d")
                           % (m.score["P"], m.score["A"]), (1, 1, 1, 1), 2.2)
            m.next_game()
            for a in self.athletes:
                a.stamina = C.MAX_STAMINA
            self.sfx("applause", 0.8)
        self._update_score_ui()
        self._setup_serve()

    def _match_end(self, w):
        self.state = "end"
        self._apply_view()
        self.hud._guides(None)
        self.ui.hide_hud()
        P, A = ({k: sum(a.stats[k] for a in self.team_of(t)) for k in new_stats()} for t in ("P", "A"))
        m = self.match
        stats = {
            "局分": "%d : %d" % (m.games["P"], m.games["A"]),
            "末局比分": "%d : %d" % (m.score["P"], m.score["A"]),
            "杀球 (我方/电脑队)" if self.doubles else "杀球 (你/电脑)": "%d / %d" % (P["smash"], A["smash"]),
            "杀球得分": "%d / %d" % (P["smash_pts"], A["smash_pts"]),
            "失误": "%d / %d" % (P["errors"], A["errors"]),
            "最长回合": "%d 拍" % self.longest,
        }
        if P["dives"] or A["dives"]:
            stats["鱼跃救球"] = "%d/%d  /  %d/%d" % (P["dive_saves"], P["dives"], A["dive_saves"], A["dives"])
        ctl = self.ctls["A"]
        if ctl.difficulty == "自适应":
            stats["AI 最终水平"] = "%d%%" % int(30 + ctl.skill * 70)
        self.ui.show_end(w == "P", stats, self.start_match, self._enter_menu)
        self.sfx("cheer", 1.0)
        self.sfx("applause", 0.9)

    def _update_score_ui(self):
        m = self.match
        self.ui.set_score(m.score["P"], m.score["A"], m.games["P"], m.games["A"], m.game_no, m.server,
                          m.target, m.games_needed, history=m.history)

    # ------------------------------------------------------------------ frame loop
    def _loop(self, task):
        rdt = min(ClockObject.getGlobalClock().getDt(), 1 / 20.0)
        self.real_time += rdt
        self.ui.update(rdt)
        if self.state == "menu":
            self._menu_frame(rdt)
        elif not self.paused:
            dt = rdt * C.TIME_SCALE
            if self.hitstop > 0:                 # impact freeze of a heavy smash
                self.hitstop -= rdt
                dt *= 0.12
            self.sim_time += dt
            self._step_athletes(dt)
            if self.state == "serve":
                self.hitting.step_serve()
            self.hitting.step_input(dt, rdt)
            for a in self.athletes:
                self.hitting.step(a, dt, rdt)
            self.flight.step(dt)
            if self.state == "point":
                self.point_timer -= rdt
                if self.point_timer <= 0:
                    self._after_point()
            self._animate(dt)
            self._present(rdt)
        return task.cont

    def _step_athletes(self, dt):
        mv = self.movement
        for b in self.brains.values():
            b.update(dt)
        mv.update_spot()
        active = self.state in ("serve", "rally")
        for a in self.athletes:
            a.dive_cd = max(0.0, a.dive_cd - dt)
            if a.dive is not None:
                self.diving.step(a, dt)
            elif not active:
                mv.accel(a, Vec3(0, 0, 0), dt, 14.0)
            elif a is self.player:
                mv.move_player(dt)
            else:
                want = self.ctl_of(a).update(dt, self)
                if a.dive is None:
                    mv.accel(a, want * mv.speed_factor(a), dt, C.ACCEL)
            mv.step_jump(a, dt)
            if self.state != "end":
                mv.clamp(a)
            mv.regen(a, dt)
        if self.doubles and self.state == "rally":
            mv.separate()

    def _animate(self, dt):
        look = None if self.shuttle.np.isHidden() else Vec3(self.shuttle.pos)
        for a in self.athletes:
            c = a.char
            anticipation.drive(self, a)
            c.root.setPos(a.pos)
            c.root.setH(a.heading)
            c.look_target = look
            c.update(dt, a.vel)
            for key, speed in c.feet.landed:         # footfalls; the far side of the court is quieter
                self.sfx("step", (0.34 if key == "J" else 0.07 + 0.030 * min(6.0, speed)) * (1.0 if a.side < 0 else 0.6))

    def _apply_view(self):
        """Switch cameras when the view setting or the game state calls for it."""
        if self.first_person:
            if not self.fp_cam.active:
                self.fp_cam.enter()
                self.ui.set_controls_visible(False)
            return self.fp_cam
        if self.fp_cam.active:
            self.fp_cam.leave()
        self.tp_cam.enter()
        return self.tp_cam

    def _present(self, rdt):
        sh = self.shuttle
        sh.np.setPos(sh.pos)
        flying = sh.state == "flight"
        if flying and sh.vel.lengthSquared() > 0.01:
            sh.np.lookAt(sh.pos + sh.vel)
        elif sh.state == "dead":
            sh.np.setHpr(0, 90, 0)
        self._apply_view().update(rdt)
        cam_pos = self.camera.getPos(self.render)
        if flying:
            self.trail.push(sh.pos)
        self.trail.update(cam_pos, min(1.0, 0.25 + (sh.vel.length() if flying else 0.0) / 25.0))
        self.fx.set_shadow(sh.pos, not sh.np.isHidden())
        # landing marker on the player's side
        land = self.predicted_land
        self.fx.set_marker(land, self.real_time, bool(self.settings.get("hint") and flying and sh.last == "A"
                                                      and land is not None and land.y < 0))
        for a in self.athletes:
            self.fx.foot_rings[a.key].setPos(a.pos.x, a.pos.y, 0.006)
            c, sw = a.char, self.swoosh[a.key]
            if c.clip and c.clip.name not in EMOTES and abs(c.clip_t - c.clip.contact) < 0.14:
                sw.push(c.sweet.getPos(self.render))
            else:
                sw.clear()
            sw.update(cam_pos)
        self.hud.update(rdt)
        self.fx.update(rdt)
        self.arena.update(rdt)
        self.excite = max(0.0, self.excite - rdt * 0.5)
        self.arena.crowd_bounce(self.real_time, self.excite)

    def _menu_frame(self, rdt):
        menu_orbit(self)
        self._menu_places()
        for a, clips in ((self.player, ("clear", "smash", "drop", "drive")), (self.ai, ("clear", "lift", "net", "bh_drive"))):
            if a.char.clip is None and random.random() < 0.004:
                a.char.play(random.choice(clips))
        self._animate(rdt)
        self.fx.set_shadow(self.shuttle.pos, False)
        self.fx.set_marker(None, 0, False)
        for a in self.athletes:
            self.fx.foot_rings[a.key].setPos(a.pos.x, a.pos.y, 0.006)
        self.fx.update(rdt)
        self.arena.crowd_bounce(self.real_time, 0.2)
