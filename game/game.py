"""Main game: state machine, input, hit detection, rules, camera."""
import math
import os
import random

from direct.showbase.ShowBase import ShowBase
from panda3d.core import (Vec3, Point3, Point2, DirectionalLight, KeyboardButton, WindowProperties, OrthographicLens,
                          AntialiasAttrib, TransparencyAttrib, ClockObject)

from .sim import physics as PH
from .view import shaders as S
from .models import primitives as M
from .models.shuttle import make_shuttle
from .arena import Arena
from .anim.character import Character, measure_contact_offsets
from .anim.clips import CLIPS
from .view.effects import Effects, Ribbon
from .ai import AIController, TeamBrain

TIME_SCALE = 0.80
PHYS_DT = 1.0 / 120.0
MAX_STAMINA = 100.0
COST = dict(clear=10, lift=8, push=7, drop=4, net=3, block=4, drive=7, smash=13, jump_smash=21,
            serve_high=2, serve_short=1, dive=15, dive_lift=0)
SHOT_NAMES = dict(clear="高远球", lift="挑球", push="推后场", drop="吊球", net="放网", block="挡网",
                  drive="平抽", smash="杀球！", jump_smash="跳杀！！", serve_high="发高远球",
                  serve_short="发网前球", dive_lift="鱼跃救球！")
SHOT_COLORS = dict(smash=(1.0, 0.55, 0.15, 1), jump_smash=(1.0, 0.3, 0.2, 1), drop=(0.45, 0.9, 1.0, 1),
                   net=(0.45, 0.9, 1.0, 1), block=(0.45, 0.9, 1.0, 1), dive_lift=(0.24, 0.95, 0.84, 1))
REACH = 1.30
CHARGE_TIME = 0.45      # seconds of holding K / Space for a full charge
CHARGE_EXTRA = 6.0      # extra stamina at full charge
SMASH_SPEED = (52.0, 56.0)   # pro smash: ~187 km/h base -> ~389 km/h full charge (m/s)
JUMP_SPEED = (60.0, 58.0)    # pro jump smash: ~216 km/h -> ~425 km/h full charge (m/s)
DIVE_BURST = 7.4             # initial horizontal lunge speed on dive (m/s)
DIVE_DUR = 0.94
DIVE_ACTIVE = 0.42
FORMATS = {"11分 · 一局": (11, 1), "21分 · 一局": (21, 1), "21分 · 三局两胜": (21, 2)}

K = KeyboardButton


class Shuttle:
    def __init__(self, render):
        self.np = make_shuttle()
        self.np.reparentTo(render)
        S.glossy(self.np, 30, 0.3)
        self.glow = None
        self.pos = Vec3(0, -3, 1)
        self.vel = Vec3(0, 0, 0)
        self.state = "held"   # held | flight | dead
        self.last = None
        self.net_touch = False
        self.acc = 0.0

    def set(self, pos, vel):
        self.pos = Vec3(pos)
        self.vel = Vec3(vel)


class Athlete:
    def __init__(self, key, char, side, team=None):
        self.key = key
        self.team = team or key
        self.char = char
        self.side = side
        self.pos = Vec3(0, side * 3.4, 0)
        self.vel = Vec3(0, 0, 0)
        self.stamina = MAX_STAMINA
        self.pending = None
        self.dive = None
        self.dive_cd = 0.0
        self.sprinting = False
        self.stats = dict(smash=0, smash_pts=0, errors=0, winners=0, dives=0, dive_saves=0)
        self.heading = 0 if side < 0 else 180

    def local_x(self, p):
        """x of point p relative to body, positive = racket (right) side."""
        return (p.x - self.pos.x) * (1 if self.side < 0 else -1)


class Game(ShowBase):
    SMASH_COST = COST["smash"]
    JUMP_COST = COST["jump_smash"]
    DIVE_COST = COST["dive"]

    def __init__(self):
        ShowBase.__init__(self)
        self.disableMouse()
        self.setBackgroundColor(0.02, 0.025, 0.04, 1)
        self.render.setAntialias(AntialiasAttrib.MMultisample)
        self.camLens.setFov(60)
        self.camLens.setNearFar(0.2, 200)
        self.data_dir = self._data_dir()

        from .ui import UI, load_font
        self.font = load_font(self.loader)
        try:
            from .audio.sound import Sound
            self.sound = Sound(self.loader, os.path.join(self.data_dir, "sounds"))
        except Exception as e:  # pragma: no cover
            print("sound disabled:", e)
            self.sound = None

        self._setup_lights()
        self.arena = Arena(self.render, self.font)
        self.fx = Effects(self.render, self.camera)
        self.shuttle = Shuttle(self.render)
        self.trail = Ribbon(self.render, 16, 0.045, (1, 1, 1, 0.55))
        from panda3d.core import ColorBlendAttrib
        glow = M.quad(0.42, 0.42, (1, 1, 1, 0.55), "sglow")
        glow.reparentTo(self.shuttle.np); glow.setTexture(self.fx.glow_tex); glow.setBillboardPointEye()
        glow.setTransparency(TransparencyAttrib.MAlpha)
        glow.setAttrib(ColorBlendAttrib.make(ColorBlendAttrib.MAdd, ColorBlendAttrib.OIncomingAlpha, ColorBlendAttrib.OOne))
        glow.setDepthWrite(False); glow.setBin("fixed", 29); S.unlit(glow); glow.setLightOff(1)
        self.shuttle.glow = glow
        self.swoosh = {"P": Ribbon(self.render, 10, 0.12, (1.0, 0.9, 0.7, 0.5)),
                       "A": Ribbon(self.render, 10, 0.12, (0.7, 0.85, 1.0, 0.5))}

        pc = Character(self.render, "player", (0.84, 0.13, 0.18, 1), (0.98, 0.98, 0.98, 1), number="1",
                       headband=(0.98, 0.98, 0.98, 1), racket_variant="navy")
        ac = Character(self.render, "cpu", (0.12, 0.36, 0.85, 1), (1.0, 0.82, 0.15, 1), number="8",
                       hair=(0.22, 0.14, 0.08, 1), skin=(0.86, 0.68, 0.52, 1))
        for c in (pc, ac):
            S.glossy(c.root, 20.0, 0.14)
            S.glossy(c.racket, 95.0, 0.72)
            num = c.root.find("**/num")
            if not num.isEmpty():
                num.setShaderOff(1)
        # doubles: AI partner (red #2) and second opponent (blue #5); hidden in singles
        tc = Character(self.render, "mate", (0.84, 0.13, 0.18, 1), (0.98, 0.98, 0.98, 1), number="2",
                       hair=(0.10, 0.07, 0.05, 1), skin=(0.90, 0.72, 0.58, 1), racket_variant="navy")
        bc = Character(self.render, "cpu2", (0.12, 0.36, 0.85, 1), (1.0, 0.82, 0.15, 1), number="5",
                       hair=(0.05, 0.04, 0.04, 1), skin=(0.95, 0.80, 0.68, 1))
        for c in (tc, bc):
            S.glossy(c.root, 20.0, 0.14)
            S.glossy(c.racket, 95.0, 0.72)
            num = c.root.find("**/num")
            if not num.isEmpty():
                num.setShaderOff(1)
        self.player = Athlete("P", pc, -1, "P")
        self.ai = Athlete("A", ac, 1, "A")
        self.mate = Athlete("T", tc, -1, "P")
        self.ai2 = Athlete("B", bc, 1, "A")
        self.fx.foot_ring("P", (1.0, 0.78, 0.15, 0.70))   # you: gold ring
        self.fx.foot_ring("A", (0.3, 0.6, 1.0, 0.45))
        self.fx.foot_ring("T", (1.0, 0.55, 0.55, 0.40))
        self.fx.foot_ring("B", (0.45, 0.7, 1.0, 0.40))
        self.swoosh["T"] = Ribbon(self.render, 10, 0.12, (1.0, 0.9, 0.7, 0.4))
        self.swoosh["B"] = Ribbon(self.render, 10, 0.12, (0.7, 0.85, 1.0, 0.4))
        self.doubles = False
        self.athletes = [self.player, self.ai]
        self.brains = {}
        self.ctls = {}
        self.server_ath = self.player
        self.receiver = self.ai
        self.court = {}
        self.last_hitter = None
        self._set_roster(False)

        self.settings = {"mode": "单打", "view": "第三人称", "difficulty": "自适应", "format": "21分 · 一局", "hint": True, "fullscreen": False}
        self.ai_ctl = AIController(self.settings["difficulty"], self.ai)
        self.ctls = {"A": self.ai_ctl}
        self.ui = UI(self, self.font, self.sound)

        self.state = "menu"
        self.paused = False
        self.sim_time = 0.0
        self.real_time = 0.0
        self.shot_id = 0
        self.last_charge = 0.0
        self.last_heavy = False
        self.predict_path = []
        self.predicted_land = None
        self.serve_flag = False
        self.serve_in_box_pred = True
        self.server = "P"
        self.score = {"P": 0, "A": 0}
        self.games = {"P": 0, "A": 0}
        self.game_history = []
        self.game_no = 1
        self.rally = 0
        self.longest = 0
        self.point_timer = 0.0
        self.pending_serve = None
        self.shake = 0.0
        self.cam_pos = Vec3(0, -13, 8)
        self.hint_timer = 0.0
        self.excite = 0.0
        self.last_land = None
        self.hitstop = 0.0
        self.fov_kick = 0.0
        self.contact_off = measure_contact_offsets()

        self._bind_keys()
        self.taskMgr.add(self._loop, "loop")
        self._enter_menu()

    # ------------------------------------------------------------------ roster (singles / doubles)
    def _set_roster(self, doubles):
        self.doubles = doubles
        self.athletes = [self.player, self.mate, self.ai, self.ai2] if doubles else [self.player, self.ai]
        for a in (self.mate, self.ai2):
            vis = doubles
            for n in (a.char.root, self.fx.foot_rings[a.key]):
                if vis:
                    n.show()
                else:
                    n.hide()
            if not vis:
                self.swoosh[a.key].clear()
                self.swoosh[a.key].update(Vec3(0, 0, 0))

    def team_of(self, team):
        return [a for a in self.athletes if a.team == team]

    def partner_of(self, a):
        for b in self.athletes:
            if b is not a and b.team == a.team:
                return b
        return None

    def ctl_of(self, a):
        return self.ctls.get(a.key)

    def partner_call(self, a, text):
        if a.char.root.isHidden():
            return
        self._athlete_tag(a, text, (1.0, 0.62, 0.55, 1), duration=0.6)

    # ------------------------------------------------------------------ setup
    def _data_dir(self):
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        d = os.path.join(base, "SmashCourt3D")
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
        sn = self.render.attachNewNode(sun)
        sn.setPos(3.5, -5.0, 24)
        sn.lookAt(0, 0.5, 0)
        self.render.setLight(sn)
        self.sun = sn
        self.render.setShader(S.make_shader())
        S.apply_defaults(self.render)

    def _bind_keys(self):
        # Without this, holding Shift (sprint) turns "j" into "shift-j" and swings are lost
        from panda3d.core import ModifierButtons
        if self.mouseWatcherNode is not None:
            self.mouseWatcherNode.setModifierButtons(ModifierButtons())
        for bt in (self.buttonThrowers or []):
            bt.node().setModifierButtons(ModifierButtons())
        self.aim_events = []
        for keyname, dx, dy in (("a", -1, 0), ("arrow_left", -1, 0), ("d", 1, 0), ("arrow_right", 1, 0),
                                ("w", 0, 1), ("arrow_up", 0, 1), ("s", 0, -1), ("arrow_down", 0, -1)):
            self.accept(keyname, self._aim_tap, [dx, dy])
        self.accept("j", self.on_shot, ["clear"])
        self.accept("k", self.on_shot, ["smash"])
        self.accept("k-up", self.on_charge_release)
        self.accept("space-up", self.on_charge_release)
        self.accept("l", self.on_shot, ["drop"])
        self.accept("i", self.on_shot, ["drive"])
        self.accept("space", self.on_shot, ["jump_smash"])
        self.accept("lcontrol", self.on_dive)
        self.accept("rcontrol", self.on_dive)
        self.accept("control", self.on_dive)
        self.accept("h", self.toggle_hint)
        self.accept("v", self.toggle_view)
        self.accept("m", self.toggle_mode)
        self.accept("f1", lambda: self.ui.toggle_controls())
        self.accept("escape", self.on_escape)
        self.accept("f11", self.toggle_fullscreen)

    def key(self, *btns):
        mw = self.mouseWatcherNode
        if mw is None:
            return False
        return any(mw.isButtonDown(b) for b in btns)

    # ------------------------------------------------------------------ menu / flow
    def _enter_menu(self):
        self.state = "menu"
        if getattr(self, "_fp_ready", False):
            self._fp_set_head_visible(True)
            self._fp_gaze = None
            self._fp_eye = None
            self._fp_fov = 110.0
            self.camLens.setNearFar(0.2, 200)
        self.camLens.setFov(60.0)
        self.fx.set_fp_guide(None, None, self.real_time, False)
        mm_fn = getattr(self.ui, "set_minimap", None)
        if mm_fn is not None:
            mm_fn(False)
        self.ui.hide_hud()
        self.ui.hide_end()
        self.ui.hide_pause()
        self.paused = False
        self.shuttle.state = "dead"
        self.shuttle.np.hide()
        self._set_roster(self.settings.get("mode") == "双打")
        self.player.pos = Vec3(0.5, -3.2, 0)
        self.ai.pos = Vec3(-0.5, 3.2, 0)
        self.ui.show_menu(dict(self.settings), self.start_match, self.quit, self.on_settings)
        if self.sound:
            self.sound.start_ambient()

    def on_settings(self, s):
        old_fs = self.settings.get("fullscreen")
        self.settings.update(s)
        if self.state == "menu":
            self._set_roster(self.settings.get("mode") == "双打")
        if self.settings.get("fullscreen") != old_fs:
            self._apply_fullscreen(self.settings["fullscreen"])

    def toggle_fullscreen(self):
        self.settings["fullscreen"] = not self.settings.get("fullscreen")
        self._apply_fullscreen(self.settings["fullscreen"])

    def _apply_fullscreen(self, fs):
        wp = WindowProperties()
        if fs:
            w, h = self.pipe.getDisplayWidth(), self.pipe.getDisplayHeight()
            wp.setFullscreen(True)
            wp.setSize(w, h)
        else:
            wp.setFullscreen(False)
            wp.setSize(1600, 900)
        try:
            self.win.requestProperties(wp)
        except Exception:
            pass

    def quit(self):
        self.userExit()

    def start_match(self):
        self.ui.hide_menu()
        self.ui.hide_end()
        self.ui.hide_pause()
        self.paused = False
        doubles = self.settings.get("mode") == "双打"
        self._set_roster(doubles)
        diff = self.settings["difficulty"]
        self.ai_ctl = AIController(diff, self.ai)
        self.ctls = {"A": self.ai_ctl}
        if doubles:
            self.ctls["B"] = AIController(diff, self.ai2)
            self.ctls["T"] = AIController("普通" if diff == "自适应" else diff, self.mate)
            self.brains = {"P": TeamBrain(self, "P"), "A": TeamBrain(self, "A")}
            self._ui_team_names("你 / 队友", "P1·P2", "电脑队", "CPU", "男子双打")
            self.court = {"P": "R", "T": "L", "A": "R", "B": "L"}
        else:
            self.brains = {}
            self._ui_team_names("你", "P1", "电脑", "CPU", "男子单打")
            self.court = {}
        self.server_ath = self.player
        self.target, self.games_needed = FORMATS.get(self.settings["format"], (21, 1))
        self.score = {"P": 0, "A": 0}
        self.games = {"P": 0, "A": 0}
        self.game_history = []
        self.game_no = 1
        self.longest = 0
        for a in self.athletes:
            a.stamina = MAX_STAMINA
            a.stats = dict(smash=0, smash_pts=0, errors=0, winners=0, dives=0, dive_saves=0)
            a.pending = None
            a.dive = None
            a.dive_cd = 0.0
        self.server = "P"
        self.ui.show_hud()
        self._update_score_ui()
        self._setup_serve()
        if self.sound:
            self.sound.play("whistle", 0.7)

    def on_escape(self):
        if self.state in ("serve", "rally", "point"):
            if self.paused:
                self._resume()
            else:
                self.paused = True
                self.ui.show_pause(self._resume, self._restart, self._to_menu)

    def _resume(self):
        self.paused = False
        self.ui.hide_pause()

    def _restart(self):
        self.ui.hide_pause()
        self.start_match()

    def _to_menu(self):
        self.ui.hide_pause()
        self._enter_menu()

    def toggle_view(self):
        if self.paused:
            return
        fp = self.settings.get("view") != "第一人称"
        self.settings["view"] = "第一人称" if fp else "第三人称"
        self._ui_sync("view", self.settings["view"])
        self.ui.shot_tag("视角：" + ("第一人称" if fp else "第三人称"), (0.0, 0.78),
                         (0.65, 0.92, 1, 1), side="center", duration=0.95, tag_key="sys")

    def _ui_team_names(self, *names):
        # ui.set_team_names is provided by the UI layer once it supports doubles; optional
        fn = getattr(self.ui, "set_team_names", None)
        if fn is not None:
            fn(*names)

    def _ui_sync(self, key, value):
        fn = getattr(self.ui, "sync_setting", None)
        if fn is not None:
            fn(key, value)

    def toggle_mode(self):
        """M in the menu: switch singles / doubles (the menu background shows the line-up)."""
        if self.state != "menu":
            return
        dbl = self.settings.get("mode") != "双打"
        self.settings["mode"] = "双打" if dbl else "单打"
        self._ui_sync("mode", self.settings["mode"])
        self._set_roster(dbl)
        self.ui.shot_tag("模式：" + ("双打（你 + 电脑队友）" if dbl else "单打"), (0.0, 0.78),
                         (1.0, 0.85, 0.3, 1), side="center", duration=1.2, tag_key="sys")

    def toggle_hint(self):
        self.settings["hint"] = not self.settings["hint"]
        self.ui.shot_tag("落点提示：" + ("开" if self.settings["hint"] else "关"), (0.0, 0.78),
                         (0.65, 0.92, 1, 1), side="center", duration=0.85, tag_key="sys")

    def _project_a2d(self, pos):
        """Project a 3D world point to aspect2d (x, z), clamped safely inside the viewport."""
        ar = self.getAspectRatio() if self.win else 16.0 / 9.0
        if self.camLens is None or self.cam is None:
            return (0.0, 0.0)
        p_cam = self.cam.getRelativePoint(self.render, Point3(pos))
        p2 = Point2()
        if not self.camLens.project(p_cam, p2):
            return (0.0, 0.0)
        ax = max(-ar + 0.14, min(ar - 0.14, p2.x * ar))
        az = max(-0.82, min(0.84, p2.y))
        return (ax, az)

    def _athlete_tag(self, a, text, color=(1, 1, 1, 1), heavy=False, duration=0.85):
        """Show a compact floating shot tag right beside athlete `a`."""
        if a.dive is not None:
            pos2d = self._project_a2d(Vec3(a.pos.x, a.pos.y, 1.35))
            self.ui.shot_tag(text, pos2d, color=color, heavy=heavy, side="center", duration=duration, tag_key=a.key)
            return
        side = "left" if a.pos.x > 0.7 else "right"
        ox = -0.48 if side == "left" else 0.48
        oz = 1.48 if a.side < 0 else 1.78
        pos2d = self._project_a2d(Vec3(a.pos.x + ox, a.pos.y, oz))
        self.ui.shot_tag(text, pos2d, color=color, heavy=heavy, side=side, duration=duration, tag_key=a.key)

    # ------------------------------------------------------------------ serve setup
    def _serve_positions(self):
        srv = self.server
        even = self.score[srv] % 2 == 0
        # player's right court is x>0, AI's right court is x<0
        if srv == "P":
            px = 0.55 if even else -0.55
            ax = -0.7 if even else 0.7
            pp, ap = Vec3(px, -2.55, 0), Vec3(ax, 3.3, 0)
        else:
            ax = -0.55 if even else 0.55
            px = 0.7 if even else -0.7
            ap, pp = Vec3(ax, 2.55, 0), Vec3(px, -3.3, 0)
        return pp, ap, even

    @staticmethod
    def _court_x_sign(a, court):
        """World x sign of athlete a's right ('R') or left ('L') service court."""
        return (1 if a.side < 0 else -1) * (1 if court == "R" else -1)

    def _doubles_serve_setup(self):
        """Doubles: server stands in the court given by his team's score parity, receiver diagonally."""
        srv_team = self.server
        rec_team = "A" if srv_team == "P" else "P"
        even = self.score[srv_team] % 2 == 0
        want = "R" if even else "L"
        srv = next(a for a in self.team_of(srv_team) if self.court[a.key] == want)
        rec = next(a for a in self.team_of(rec_team) if self.court[a.key] == want)
        self.server_ath, self.receiver = srv, rec
        self.serve_right = even
        for a in self.athletes:
            xs = self._court_x_sign(a, self.court[a.key])
            if a is srv:
                a.pos = Vec3(xs * 0.45, a.side * 2.35, 0)
            elif a is rec:
                a.pos = Vec3(xs * 0.65, a.side * 2.55, 0)
            elif a.team == srv_team:
                a.pos = Vec3(xs * 0.35, a.side * 4.2, 0)       # server's partner: behind, middle
            else:
                a.pos = Vec3(xs * 1.25, a.side * 4.1, 0)        # receiver's partner: back half of own court

    def _setup_serve(self):
        self.state = "serve"
        self.rally = 0
        self.ui.set_rally(0)
        if self.doubles:
            self._doubles_serve_setup()
        else:
            pp, ap, even = self._serve_positions()
            self.serve_right = even
            self.player.pos, self.ai.pos = pp, ap
            self.server_ath = self.player if self.server == "P" else self.ai
            self.receiver = self.ai if self.server == "P" else self.player
        for a in self.athletes:
            a.vel = Vec3(0, 0, 0)
            a.pending = None
            a.dive = None
            a.dive_cd = 0.0
            a.char.clip = None
        sh = self.shuttle
        sh.state = "held"
        sh.last = None
        sh.net_touch = False
        sh.np.show()
        self.pending_serve = None
        self.serve_flag = False
        self.predict_path = []
        self.predicted_land = None
        self.trail.clear()
        for c in self.ctls.values():
            c.reset()
        srv = self.server_ath
        srv.char.play("serve_high", hold=True)
        srv.char.clip_t = 0.0
        self._serve_hold_clip = "serve_high"
        if srv is self.player:
            self.ui.set_prompt("按 J 发高远球  ·  按 L 发网前球")
        elif srv is self.mate:
            self.ui.set_prompt("队友发球")
        else:
            self.ui.set_prompt("你接发球" if self.receiver is self.player else ("队友接发球" if self.doubles else None))

    def _do_serve(self, who, kind):
        if self.pending_serve or self.shuttle.state != "held":
            return
        a = who if isinstance(who, Athlete) else (self.player if who == "P" else self.ai)
        if a is not self.server_ath:
            return
        clip = "serve_high" if kind == "high" else "serve_short"
        a.char.play(clip)
        a.char.clip_t = 0.12
        self.pending_serve = dict(who=a, kind=kind, clip=clip)
        self.ui.set_prompt(None)

    def ai_serve(self, kind, me=None):
        self._do_serve(me or self.ai, kind)

    def _launch_serve(self):
        ps = self.pending_serve
        a = ps["who"]
        sh = self.shuttle
        p = a.char.sweet.getPos(self.render)
        p.z = max(0.7, min(1.15, p.z))
        # diagonal service box on the receiver's side
        rs = -a.side  # receiver side sign (y)
        # receiver's right court: for side +1 (AI) x<0; for side -1 (player) x>0
        right_sign = -1 if rs > 0 else 1
        want = right_sign if self.serve_right else -right_sign
        if ps["kind"] == "high":
            if self.doubles:   # doubles long service line is 0.76 m inside the baseline
                tx, ty = want * random.uniform(0.6, 2.4), rs * random.uniform(5.35, 5.8)
            else:
                tx, ty = want * random.uniform(0.6, 1.9), rs * random.uniform(6.0, 6.5)
            shot = "serve_high"
        else:
            tx, ty = want * random.uniform(0.15, 0.9 if self.doubles else 1.2), rs * random.uniform(2.1, 2.4)
            shot = "serve_short"
        ctl = self.ctl_of(a)
        if ctl is not None and random.random() < ctl.p["mistake"] * 0.5:
            ty += rs * random.choice([-0.45, 0.5])
        v = PH.solve_shot(shot, (p.x, p.y, p.z), (tx, ty))
        sh.set(p, Vec3(*v))
        sh.state = "flight"
        sh.last = a.team
        self.last_hitter = a
        self.last_shot = shot
        self.serve_flag = True
        a.stamina = max(0.0, a.stamina - COST[shot])
        self.state = "rally"
        self.rally = 1
        self._new_shot()
        self.pending_serve = None
        if self.sound:
            self.sound.play("serve", 0.8)
        if a is self.player or a is self.mate:
            self._athlete_tag(a, SHOT_NAMES[shot], (0.9, 0.96, 1, 1), duration=0.72)

    # ------------------------------------------------------------------ shots
    def clip_for(self, kind, z, lx):
        if z >= 1.75:
            if lx < -0.38:
                return "bh_high"
            if kind == "smash":
                return "smash"
            if kind == "jump_smash":
                return "jump_smash" if z >= 1.95 else "smash"
            if kind == "drop":
                return "drop"
            return "clear"
        if z >= 0.95:
            return "bh_drive" if lx < -0.1 else "drive"
        if lx < -0.1:
            return "bh_lift"
        return "net" if kind == "drop" else "lift"

    def clip_contact_time(self, kind, z):
        return CLIPS[self.clip_for(kind, z, 0.3)].contact

    def _predict_contact(self, a):
        """First point on the predicted path within (generous) reach of athlete a."""
        best = None
        for (t, p, v) in self.predict_path:
            if t < self.sim_time:
                continue
            if t - self.sim_time > 0.7:
                break
            if p.y * a.side <= 0.05:
                continue
            d = math.hypot(p.x - a.pos.x, p.y - a.pos.y)
            if d < REACH + 1.2 and 0.1 < p.z < 3.4:
                best = p
                break
        if best is None:
            return Vec3(self.shuttle.pos)
        return best

    def _time_to_hit(self, a, zmin=1.65, zmax=3.20, r_extra=0.20):
        """Earliest future time until the predicted shuttle enters athlete `a`'s half
        within horizontal radius REACH + r_extra and height [zmin, zmax]."""
        r = REACH + r_extra
        for (t, p, _v) in self.predict_path:
            if t < self.sim_time:
                continue
            if p.y * a.side <= 0.05:
                continue
            if zmin <= p.z <= zmax and math.hypot(p.x - a.pos.x, p.y - a.pos.y) <= r:
                return t - self.sim_time
        return None

    def on_shot(self, kind):
        if self.paused:
            return
        if self.state == "serve" and self.server_ath is self.player and self.shuttle.state == "held":
            if kind in ("clear", "smash", "jump_smash"):
                self._do_serve("P", "high")
            elif kind in ("drop", "drive"):
                self._do_serve("P", "short")
            return
        if self.state != "rally":
            return
        self.swing(self.player, kind, charge=kind in ("smash", "jump_smash"))

    def ai_swing(self, kind, me=None):
        self.swing(me or self.ai, kind)

    def on_dive(self):
        if self.paused or self.state != "rally":
            return
        self.start_dive(self.player)

    def ai_dive(self, target_xy, me=None):
        if self.state != "rally":
            return
        me = me or self.ai
        d = Vec3(target_xy.x - me.pos.x, target_xy.y - me.pos.y, 0)
        self.start_dive(me, d)

    def _dive_target_dir(self, a):
        """Best horizontal direction for athlete `a` to dive toward the incoming shuttle."""
        sh = self.shuttle
        aim_pt = None
        if sh.state == "flight" and sh.last != a.team:
            for (t, p, v) in self.predict_path:
                if t < self.sim_time:
                    continue
                if t - self.sim_time > 0.65:
                    break
                if p.y * a.side > 0.04 and p.z <= 1.25:
                    aim_pt = p
                    if p.z <= 0.65:
                        break
            if aim_pt is None and self.predicted_land is not None and self.predicted_land.y * a.side > 0.04:
                aim_pt = self.predicted_land
        if a.key == "P":
            ix = (1 if self.key(K.asciiKey("d"), K.right()) else 0) - (1 if self.key(K.asciiKey("a"), K.left()) else 0)
            iy = (1 if self.key(K.asciiKey("w"), K.up()) else 0) - (1 if self.key(K.asciiKey("s"), K.down()) else 0)
            key_v = Vec3(ix, iy, 0)
            sh_v = Vec3(aim_pt.x - a.pos.x, aim_pt.y - a.pos.y, 0) if aim_pt is not None else Vec3(0, 0, 0)
            if key_v.lengthSquared() > 0:
                key_v.normalize()
                if sh_v.lengthSquared() > 0.04:
                    sh_v.normalize()
                    if key_v.dot(sh_v) > 0.65:
                        v = key_v * 0.55 + sh_v * 0.45
                        v.normalize()
                        return v
                return key_v
            if sh_v.lengthSquared() > 0.01:
                sh_v.normalize()
                return sh_v
            return Vec3(0, 1, 0)
        if aim_pt is not None:
            v = Vec3(aim_pt.x - a.pos.x, aim_pt.y - a.pos.y, 0)
            if v.lengthSquared() > 0.01:
                v.normalize()
                return v
        return Vec3(0, -a.side, 0)

    def start_dive(self, a, dir_vec=None):
        if a.dive is not None or a.dive_cd > 0:
            return
        if a.stamina < COST["dive"]:
            if a.key == "P":
                self.ui.flash_stamina("耐力不足，无法鱼跃")
                if self.sound:
                    self.sound.play("error", 0.7)
            return
        if dir_vec is None or dir_vec.lengthSquared() < 1e-4:
            d = self._dive_target_dir(a)
        else:
            d = Vec3(dir_vec.x, dir_vec.y, 0)
            d.normalize()
        # choose dive clip in athlete local coords (+x = right/forehand, +y = toward net)
        s = 1 if a.side < 0 else -1
        lx, ly = d.x * s, d.y * s
        if abs(lx) < 0.36 and ly > 0.42:
            clip = "dive_f"
        elif lx >= 0:
            clip = "dive_r"
        else:
            clip = "dive_l"
        a.pending = None
        self.fx.set_charge(a.key, None)
        a.stamina = max(0.0, a.stamina - COST["dive"])
        a.stats["dives"] += 1
        a.char.play(clip, hold=False)
        a.dive = dict(dir=d, t=0.0, dur=DIVE_DUR, clip=clip, saved=False, slid=False, d_prev=None,
                      aim=self._initial_aim() if a.key == "P" else [0, 0])
        a.vel = d * DIVE_BURST
        self.fx.floor_ring(a.pos, (0.35, 0.92, 0.85, 0.65), 1.1, 0.45)
        if self.sound:
            self.sound.play("squeak", 0.55, 0.88)

    def _step_dive(self, a, dt):
        d = a.dive
        d["t"] += dt
        t = d["t"]
        # speed profile: explosive airborne lunge -> sliding brake -> stationary push-up recovery
        if t < 0.28:
            f = t / 0.28
            sp = DIVE_BURST * (1.0 - 0.36 * f)
            a.vel = d["dir"] * sp
        elif t < 0.52:
            if not d["slid"]:
                d["slid"] = True
                self.fx.floor_ring(a.pos, (0.85, 0.90, 0.95, 0.45), 0.95, 0.45)
            f = (t - 0.28) / 0.24
            sp = DIVE_BURST * 0.64 * max(0.0, 1.0 - f) ** 1.5
            a.vel = d["dir"] * sp
        else:
            a.vel *= max(0.0, 1.0 - dt * 14.0)
        a.pos += a.vel * dt
        # active rescue scoop window
        sh = self.shuttle
        if not d["saved"] and 0.04 <= t <= DIVE_ACTIVE and sh.state == "flight" and sh.last != a.team \
                and not (self.serve_flag and self.doubles and a is not self.receiver):
            p = sh.pos
            if p.y * a.side > 0.02 and 0.03 <= p.z <= 1.30:
                sw = a.char.sweet.getPos(self.render)
                C = self._contact_point(a, d["clip"])
                d_sw = (p - sw).length()
                d_cp = (p - C).length()
                d_min = min(d_sw, d_cp)
                hd = math.hypot(p.x - a.pos.x, p.y - a.pos.y)
                in_zone = (d_min <= 0.62 and hd <= 1.62) or (hd <= 0.90 and p.z <= 1.15)
                if in_zone:
                    prev = d["d_prev"]
                    d["d_prev"] = d_min
                    if (prev is not None and d_min > prev + 0.002) or d_min < 0.36 or p.z < 0.40 or t >= DIVE_ACTIVE - 0.05:
                        self._do_dive_save(a)
                else:
                    d["d_prev"] = None
        if t >= d["dur"]:
            a.dive = None
            a.dive_cd = 0.32

    def _do_dive_save(self, a):
        sh = self.shuttle
        d = a.dive
        in_shot = getattr(self, "last_shot", "")
        in_speed = sh.vel.length()
        p = Vec3(sh.pos)
        sw = a.char.sweet.getPos(self.render)
        if (sw - p).length() < 1.35:
            p = p + (sw - p) * 0.45
        p.z = max(0.14, p.z)
        if p.y * a.side <= 0.05:
            p.y = a.side * 0.06
        shot = "dive_lift"
        opp_side = -a.side
        ai_net_err = False
        if a.key == "P":
            aim = d.get("aim", [0, 0])
            tx = aim[0] * 1.9 + random.gauss(0, 0.32)
            ty = (5.45 + aim[1] * 0.45) + random.gauss(0, 0.35)
            ty = max(3.6, min(6.35, ty))
            if abs(p.y) < 1.9 and aim[1] < 0:
                shot = "block"
                ty = random.uniform(1.1, 1.7)
            self.fx.set_aim(Vec3(tx, ty, 0), SHOT_COLORS["dive_lift"], hold=0.6)
        else:
            tx, ty = self.ctl_of(a).choose_target("lift", p, self)
            ty = abs(ty)
            if in_shot in ("smash", "jump_smash"):
                ty = random.uniform(2.8, 4.6)
                tx = max(-2.1, min(2.1, tx + random.gauss(0, 0.35)))
                fast_in = in_shot == "jump_smash" or in_speed >= 15.0
                if random.random() < (0.22 if fast_in else 0.12):
                    ai_net_err = True
        v = PH.solve_shot(shot, (p.x, p.y, p.z), (tx, opp_side * ty))
        if ai_net_err:
            v = self._into_net(p, v)
        sh.set(p, Vec3(*v))
        sh.last = a.team
        self.last_hitter = a
        sh.net_touch = False
        self.serve_flag = False
        d["saved"] = True
        a.stats["dive_saves"] += 1
        self.rally += 1
        self.longest = max(self.longest, self.rally)
        self.ui.set_rally(self.rally)
        self.last_shot = shot
        self._new_shot()
        self.trail.color = (0.35, 0.98, 0.88, 0.8)
        self.trail.width = 0.065
        self.fx.burst(p, SHOT_COLORS["dive_lift"], 1.35, 0.36)
        self.fx.burst(p, (1, 1, 1, 0.9), 0.75, 0.22, ring=False)
        self.shake = 0.22 if a.key == "P" else 0.12
        self.excite = max(self.excite, 0.65)
        if self.sound:
            self.sound.play("hit", 0.95, 1.12)
            self.sound.play("cheer", 0.45)
        lbl = {"P": "鱼跃救球！", "T": "队友鱼跃救球！"}.get(a.key, "电脑鱼跃救球！")
        col = SHOT_COLORS["dive_lift"] if a.team == "P" else (0.48, 0.82, 1.0, 1)
        self._athlete_tag(a, lbl, col, heavy=True, duration=1.0)

    AIM_WINDOW = 0.28   # a direction tapped this long before the shot key still counts

    def _aim_tap(self, dx, dy):
        self.aim_events.append((self.real_time, dx, dy))
        self.aim_events = [e for e in self.aim_events if self.real_time - e[0] < 1.0]
        pend = self.player.pending
        if pend is not None and "aim" in pend:
            if dx:
                pend["aim"][0] = dx
            if dy:
                pend["aim"][1] = dy
        dive = self.player.dive
        if dive is not None and "aim" in dive:
            if dx:
                dive["aim"][0] = dx
            if dy:
                dive["aim"][1] = dy

    def _initial_aim(self):
        aim = [0, 0]
        for (t, dx, dy) in self.aim_events:
            if self.real_time - t <= self.AIM_WINDOW:
                if dx:
                    aim[0] = dx
                if dy:
                    aim[1] = dy
        return aim

    @staticmethod
    def aim_text(aim):
        lr = {-1: "左", 0: "中", 1: "右"}[aim[0]]
        fb = {-1: "短", 0: "", 1: "深"}[aim[1]]
        return "落点 " + lr + ("·" + fb if fb else "")

    @staticmethod
    def _release_smooth(c):
        """Release a held clip without teleporting a jump clip forward along its parabola."""
        if c.clip is None:
            return
        t_before = c.clip_t
        c.release()
        if c.clip is not None and c.clip.jump is not None:
            c.clip_t = t_before

    def on_charge_release(self):
        pend = self.player.pending
        if not pend:
            return
        if pend["clip"] == "jump_smash" and not pend.get("airborne"):
            pend["charging"] = False
        elif pend.get("charging"):
            pend["charging"] = False

    def swing(self, a, kind, charge=False):
        c = a.char
        if a.pending is not None or a.dive is not None:
            return
        if c.clip is not None and c.clip.name not in ("cheer", "sad") and c.clip_t < c.clip.contact + 0.12:
            return
        if kind in ("smash", "jump_smash") and a.stamina < COST[kind]:
            if kind == "jump_smash" and a.stamina >= COST["smash"]:
                kind = "smash"
            elif a.key == "P":
                self.ui.flash_stamina()
                if self.sound:
                    self.sound.play("error", 0.7)
                return
            else:
                kind = "clear"
        cp = self._predict_contact(a)
        lx = a.local_x(cp)
        clip = self.clip_for(kind, cp.z, lx)
        ai_jump = (a is not self.player and clip == "jump_smash")
        c.play(clip, hold=not ai_jump)
        a.pending = dict(kind=kind, timer=0.8, clip=clip, held=0.0, charging=charge, charge=0.0, grace=None,
                         t_charge=0.0, airborne=ai_jump)
        if a.key == "P":
            a.pending["aim"] = self._initial_aim()
        if a is not self.player and kind in ("smash", "jump_smash"):
            sp = self.ctl_of(a).p["smash_p"]
            a.pending["charge"] = random.uniform(0.1, 0.35 + sp)
            a.pending["charge"] = min(a.pending["charge"], max(0.0, (a.stamina - COST[kind]) / CHARGE_EXTRA))

    def _contact_point(self, a, clip):
        off = self.contact_off.get(clip)
        if off is None:
            return Vec3(a.pos.x, a.pos.y, 1.5)
        s = 1 if a.side < 0 else -1
        return Vec3(a.pos.x + off.x * s, a.pos.y + off.y * s, off.z)

    def _hittable(self, a):
        """Shuttle is within the racket's reach: near the clip's real contact point, or inside a
        generous body zone (so what looks like a hit is a hit)."""
        sh = self.shuttle
        if sh.state != "flight" or sh.last == a.team:
            return False
        if self.doubles and self.serve_flag and a is not self.receiver:
            return False          # only the receiver may return the serve
        p = sh.pos
        if p.y * a.side <= 0.03:
            return False
        clip = a.pending["clip"] if a.pending else ""
        C = self._contact_point(a, clip)
        if (p - C).length() <= 0.95:
            return True
        reach = REACH
        if clip in ("lift", "net", "bh_lift", "drive", "bh_drive"):
            reach += 0.3
        if a.sprinting:
            reach += 0.1
        d = math.hypot(p.x - a.pos.x, p.y - a.pos.y)
        zmax = 3.55 if clip == "jump_smash" else 3.15
        return d <= reach and 0.06 <= p.z <= zmax

    def _final_shot(self, a, kind, p):
        z = p.z
        near_net = abs(p.y) < 2.6
        if kind == "jump_smash":
            if z >= 1.95 and a.stamina >= COST["jump_smash"]:
                return "jump_smash"
            kind = "smash"
        if kind == "smash":
            if z >= 1.7 and a.stamina >= COST["smash"]:
                return "smash"
            return "drive" if z >= 0.6 else "lift"
        if kind == "clear":
            if z >= 1.55:
                return "clear"
            return "push" if z >= 0.95 else "lift"
        if kind == "drop":
            if z >= 1.55:
                return "drop"
            return "net" if near_net else "block"
        if kind == "drive":
            return "drive" if z >= 0.6 else "lift"
        return "clear"

    DEPTH = dict(clear=(5.15, 5.85, 6.3), lift=(5.0, 5.7, 6.25), push=(4.2, 5.0, 5.7), smash=(2.9, 3.9, 4.9),
                 jump_smash=(2.6, 3.4, 4.4), drop=(1.15, 1.7, 2.4), net=(0.5, 0.75, 1.05), block=(0.9, 1.3, 1.9),
                 drive=(3.6, 4.6, 5.5))

    def _aim_point(self, shot, aim):
        d = self.DEPTH.get(shot, (3.0, 4.0, 5.0))[aim[1] + 1]
        return (aim[0] * 2.0, d)

    def _player_target(self, shot, p, quality, aim):
        tx, depth = self._aim_point(shot, aim)
        sig = 0.15 * (1.0 + (1.0 - quality) * 1.4)
        if self.player.stamina < 15:
            sig *= 1.6
        return (tx + random.gauss(0, sig), depth + random.gauss(0, sig * (0.5 if shot in ("net", "drop") else 1.0)))

    def _preview_shot(self, a):
        """Shot type the pending swing will most likely produce (for the aim reticle)."""
        cp = self._predict_contact(a)
        return self._final_shot(a, a.pending["kind"], cp)

    def _do_hit(self, a):
        sh = self.shuttle
        pend = a.pending
        p = Vec3(sh.pos)
        shot = self._final_shot(a, pend["kind"], p)
        cost = COST[shot]
        quality = 1.0
        if a.key == "P":
            quality = max(0.0, 1.0 - max(0.0, pend["held"] - pend["t_charge"] - 0.35) * 1.0)
            if pend.get("late"):
                quality = min(quality, 0.6)
            aim = pend.get("aim", [0, 0])
            tx, ty = self._player_target(shot, p, quality, aim)
            self.fx.set_aim(Vec3(*self._aim_point(shot, aim), 0), SHOT_COLORS.get(shot, (0.4, 0.9, 1.0, 1)), hold=0.6)
        else:
            tx, ty = self.ctl_of(a).choose_target(shot, p, self)
        charge = pend.get("charge", 0.0) if shot in ("smash", "jump_smash") else 0.0
        speed = None
        if shot == "smash":
            speed = SMASH_SPEED[0] + SMASH_SPEED[1] * charge
        elif shot == "jump_smash":
            speed = JUMP_SPEED[0] + JUMP_SPEED[1] * charge
        cost += CHARGE_EXTRA * charge
        # launch from where the racket actually meets the shuttle
        C = self._contact_point(a, pend["clip"])
        dc = (C - p).length()
        if dc < 1.1:
            p = p + (C - p) * 0.5
            p.z = max(0.15, p.z)
            if p.y * a.side <= 0.05:
                p.y = a.side * 0.06
        v = PH.solve_shot(shot, (p.x, p.y, p.z), (tx, ty), speed)
        if a is not self.player and self.ctl_of(a).fault == "net":
            v = self._into_net(p, v)
        elif a.key == "P" and quality < 0.3 and random.random() < 0.15:
            v = self._into_net(p, v)
        sh.set(p, Vec3(*v))
        sh.last = a.team
        self.last_hitter = a
        sh.net_touch = False
        self.serve_flag = False
        was_js = pend["clip"] == "jump_smash"
        was_airborne = pend.get("airborne", False)
        a.stamina = max(0.0, a.stamina - cost)
        a.pending = None
        c = a.char
        if was_js:
            self._release_smooth(c)
            if c.clip is not None and was_airborne and abs(c.clip_t - c.clip.contact) < 0.055:
                diff = c.clip.contact - c.clip_t
                if diff > 0.015:
                    c.clip_t += min(0.02, diff - 0.015)
        else:
            c.release()
            if c.clip is not None and c.clip_t < c.clip.contact - 0.015:
                c.clip_t = c.clip.contact - 0.015
        self.fx.set_charge(a.key, None)
        self.rally += 1
        self.longest = max(self.longest, self.rally)
        self.ui.set_rally(self.rally)
        self.last_shot = shot
        v_len = Vec3(*v).length()
        heavy = shot in ("smash", "jump_smash") and (charge >= 0.65 or v_len >= 92.0)
        self.last_charge = charge
        self.last_heavy = heavy
        if shot in ("smash", "jump_smash"):
            a.stats["smash"] += 1
            self.shake = (0.65 if heavy else 0.35) if a.key == "P" else (0.38 if heavy else 0.2)
        for b in self.athletes:
            if b.team != a.team and b.dive is None and b.pending is None:
                b.char.split_step()
        self._new_shot()
        if heavy:
            self.hitstop = 0.085
            self.fov_kick = 1.0
            self.trail.color = (1.0, 0.35, 0.15, 0.95)
            self.trail.width = 0.095
            self.excite = 0.75
        elif shot in ("smash", "jump_smash"):
            self.trail.color = (1.0, 0.8, 0.5, 0.72)
            self.trail.width = 0.062
        else:
            self.trail.color = (1, 1, 1, 0.55)
            self.trail.width = 0.045
        # feedback
        col = SHOT_COLORS.get(shot, (1, 1, 1, 1))
        big = shot in ("smash", "jump_smash")
        self.fx.burst(p, col, 1.15 if big else 0.6)
        if big:
            self.fx.burst(p, (1, 0.9, 0.6, 1), 0.5 + charge * 0.65, 0.18, ring=False)
        if heavy:
            self.fx.burst(p, (1.0, 0.35, 0.15, 1), 2.1, 0.4)
            self.fx.burst(p, (1.0, 0.8, 0.4, 1), 1.35, 0.3, ring=False)
        if self.sound:
            if big:
                self.sound.play("smash", 1.0, 0.82 if heavy else 1.0)
                if heavy:
                    self.sound.play("cheer", 0.40)
            elif shot in ("drop", "net", "block"):
                self.sound.play("hit_light", 0.8)
            else:
                self.sound.play("hit", 0.9, random.uniform(0.95, 1.05))
        if a.key == "P":
            side = "反手" if a.local_x(p) < -0.1 else "正手"
            if heavy:
                self._athlete_tag(a, "重杀！ %d km/h" % int(v_len * 3.6), (1.0, 0.42, 0.18, 1),
                                  heavy=True, duration=1.05)
            elif big:
                self._athlete_tag(a, SHOT_NAMES[shot] + " %d km/h" % int(v_len * 3.6), col,
                                  heavy=False, duration=0.85)
            else:
                self._athlete_tag(a, side + " · " + SHOT_NAMES[shot], col, duration=0.75)
        elif big:
            self._athlete_tag(a, ("重杀！ " if heavy else "杀球 ") + "%d km/h" % int(v_len * 3.6),
                              (1.0, 0.6, 0.5, 1) if a.team == "P" else (0.48, 0.78, 1, 1), heavy=heavy, duration=0.85)

    def _into_net(self, p, v):
        s = 1.0
        for _ in range(14):
            s -= 0.05
            vv = (v[0] * s, v[1] * s, v[2] * s)
            _, nz = PH.simulate((p.x, p.y, p.z), vv, PHYS_DT, 4.0)
            if nz is None or nz < PH.NET_H - 0.15:
                return vv
        return vv

    def _new_shot(self):
        self.shot_id += 1
        sh = self.shuttle
        path, _ = PH.simulate(tuple(sh.pos), tuple(sh.vel), PHYS_DT, 6.0)
        self.predict_path = [(self.sim_time + t, Vec3(*p), Vec3(*v)) for (t, p, v) in path]
        self.predicted_land = Vec3(*path[-1][1])
        if self.serve_flag:
            l = self.predicted_land
            rs = -1 if sh.last == "A" else 1
            box = PH.in_service_box_doubles if self.doubles else PH.in_service_box
            self.serve_in_box_pred = box(l.x, l.y, rs, self.serve_right)
        self.trail.clear()

    # ------------------------------------------------------------------ physics & rules
    def _step_shuttle(self, dt):
        sh = self.shuttle
        if sh.state != "flight":
            return
        sh.acc += dt
        while sh.acc >= PHYS_DT and sh.state == "flight":
            sh.acc -= PHYS_DT
            p0 = sh.pos
            (x, y, z), v = PH.step(tuple(sh.pos), tuple(sh.vel), PHYS_DT)
            p1 = Vec3(x, y, z)
            # net collision
            if not sh.net_touch and (p0.y < 0) != (p1.y < 0) and abs(p1.x) <= PH.HALF_W_D:
                f = abs(p0.y) / max(1e-9, abs(p1.y - p0.y))
                zc = p0.z + (p1.z - p0.z) * f
                top = PH.NET_H + (PH.NET_POST_H - PH.NET_H) * (p1.x / PH.HALF_W_D) ** 2
                cord = (top - 0.05 < zc < top + 0.015) and random.random() < 0.45
                if cord:
                    # clipped the net tape but trickles over
                    v = (v[0] * 0.3, v[1] * 0.22, max(v[2] * 0.2, 0.6))
                    p1 = Vec3(p1.x, p1.y, max(p1.z, top + 0.03))
                    self.arena.net_hit(p1.x, 0.6)
                    self.arena.net_flash(p1.x, (1.0, 0.85, 0.2, 1))
                    self.ui.shot_tag("擦网过网！", self._project_a2d(Vec3(p1.x, 0, top + 0.35)),
                                     (1.0, 0.85, 0.3, 1), side="center", duration=0.85, tag_key="net")
                    if self.sound:
                        self.sound.play("net", 0.5, 1.2)
                    sh.pos, sh.vel = p1, Vec3(*v)
                    self._new_shot()
                    continue
                if zc < top + 0.015:
                    self.arena.net_hit(p1.x, 1.0)
                    self.arena.net_flash(p1.x, (1.0, 0.25, 0.2, 1))
                    self.ui.shot_tag("下网", self._project_a2d(Vec3(p1.x, 0, top + 0.30)),
                                     (1.0, 0.4, 0.35, 1), side="center", duration=0.75, tag_key="net")
                    sh.net_touch = True
                    sgn = 1 if p0.y > 0 else -1
                    p1 = Vec3(p1.x, sgn * 0.05, min(zc, top - 0.02))
                    v = (v[0] * 0.15, -v[1] * 0.06, min(v[2], 0.0) * 0.2 - 0.3)
                    if self.sound:
                        self.sound.play("net", 0.6)
                    self.fx.burst(p1, (1, 1, 1, 0.6), 0.5, 0.3)
                    sh.pos, sh.vel = p1, Vec3(*v)
                    self._new_shot()
                    continue
            if (p0.y < 0) != (p1.y < 0) and not sh.net_touch:
                self.arena.net_flash(p1.x, (0.55, 1.0, 0.6, 1))   # cleared the net
            sh.pos, sh.vel = p1, Vec3(*v)
            if p1.z <= 0.0:
                sh.pos = Vec3(p1.x, p1.y, 0.0)
                self._landed()
                break

    def _landed(self):
        sh = self.shuttle
        sh.state = "dead"
        p = sh.pos
        hitter = sh.last
        h_side = -1 if hitter == "P" else 1
        recv_side = -h_side
        if p.y * h_side > 0:
            valid, reason = False, "下网" if sh.net_touch or abs(p.y) < 2.5 else "未过网"
        elif self.serve_flag:
            box = PH.in_service_box_doubles if self.doubles else PH.in_service_box
            valid = box(p.x, p.y, recv_side, self.serve_right)
            reason = "发球得分" if valid else "发球失误"
        else:
            valid = (PH.in_doubles if self.doubles else PH.in_singles)(p.x, p.y, recv_side)
            reason = "界内" if valid else "出界"
        winner = hitter if valid else ("A" if hitter == "P" else "P")
        hit_a = self.last_hitter if self.last_hitter is not None else (self.player if hitter == "P" else self.ai)
        win_a = hit_a if valid else self.team_of(winner)[0]
        if valid:
            win_a.stats["winners"] += 1
            if getattr(self, "last_shot", "") in ("smash", "jump_smash") and not self.serve_flag:
                win_a.stats["smash_pts"] += 1
                reason = "杀球得分"
        else:
            hit_a.stats["errors"] += 1
        self.fx.floor_ring(p, (0.3, 1.0, 0.5, 1) if valid else (1.0, 0.3, 0.3, 1), 1.4, 0.9)
        if self.sound:
            self.sound.play("land", 0.35, random.uniform(0.92, 1.08))
        self._point(winner, reason)

    def _point(self, winner, reason):
        self.state = "point"
        self.point_timer = 2.0
        self.score[winner] += 1
        self.longest = max(self.longest, self.rally)
        for a in self.athletes:
            a.pending = None
            self.fx.set_charge(a.key, None)
        pw = winner == "P"
        title = ("我方得分！" if self.doubles else "你得分！") if pw else ("电脑队得分" if self.doubles else "电脑得分")
        sub = reason
        who = "你的球"
        if self.doubles and self.last_hitter is self.mate:
            who = "队友的球"
        if reason == "出界":
            sub = "电脑出界" if pw else who + "出界了"
        elif reason in ("下网", "未过网"):
            sub = "电脑下网" if pw else who + "下网了"
        elif reason == "发球失误":
            sub = "电脑发球失误" if pw else "发球失误"
        elif reason == "界内":
            sub = "好球！对方没接到" if pw else "没接到这一球"
        if self.rally >= 10:
            sub += "  ·  %d 拍多拍回合" % self.rally
        self.ui.banner(title, sub, (1.0, 0.85, 0.25, 1) if pw else (0.55, 0.75, 1.0, 1), 1.8)
        for a in self.athletes:
            if a.dive is None:
                a.char.play("cheer" if a.team == winner else "sad")
        self.excite = 1.0 if pw else 0.5
        if self.sound:
            self.sound.play("point" if pw else "lose", 0.7)
            self.sound.play("cheer" if (pw or self.rally > 8) else "groan", 0.8 if pw else 0.5)
        for k in ("A", "B"):
            if k in self.ctls:
                self.ctls[k].on_point(self.score["A"], self.score["P"], not pw)
        if self.doubles:
            if winner == self.server:
                # serving side won the rally: server switches service court, same server
                a1, a2 = self.team_of(winner)
                self.court[a1.key], self.court[a2.key] = self.court[a2.key], self.court[a1.key]
            # receiving side won: they now serve from the court given by their score; no one moves
        self.server = winner
        self._update_score_ui()

    def _after_point(self):
        w = self.server
        s_w, s_l = self.score[w], self.score["A" if w == "P" else "P"]
        cap = 30 if self.target == 21 else 15
        if (s_w >= self.target and s_w - s_l >= 2) or s_w >= cap:
            self.games[w] += 1
            self.game_history.append((self.score["P"], self.score["A"]))
            if self.games[w] >= self.games_needed:
                self._match_end(w)
                return
            self.ui.banner("第 %d 局结束" % self.game_no, ("你赢下本局 %d : %d" if w == "P" else "电脑赢下本局 %d : %d")
                           % (self.score["P"], self.score["A"]), (1, 1, 1, 1), 2.2)
            self.game_no += 1
            self.score = {"P": 0, "A": 0}
            if self.doubles:
                self.court = {"P": "R", "T": "L", "A": "R", "B": "L"}
            for a in self.athletes:
                a.stamina = MAX_STAMINA
            if self.sound:
                self.sound.play("whistle", 0.7)
        self._update_score_ui()
        self._setup_serve()

    def _match_end(self, w):
        self.state = "end"
        self.ui.hide_hud()
        def team_stats(team):
            tot = dict(smash=0, smash_pts=0, errors=0, winners=0, dives=0, dive_saves=0)
            for a in self.team_of(team):
                for k in tot:
                    tot[k] += a.stats.get(k, 0)
            return tot
        P, A = team_stats("P"), team_stats("A")
        stats = {
            "局分": "%d : %d" % (self.games["P"], self.games["A"]),
            "末局比分": "%d : %d" % (self.score["P"], self.score["A"]),
            ("杀球 (我方/电脑队)" if self.doubles else "杀球 (你/电脑)"): "%d / %d" % (P["smash"], A["smash"]),
            "杀球得分": "%d / %d" % (P["smash_pts"], A["smash_pts"]),
            "失误": "%d / %d" % (P["errors"], A["errors"]),
            "最长回合": "%d 拍" % self.longest,
        }
        if P["dives"] or A["dives"]:
            stats["鱼跃救球"] = "%d/%d  /  %d/%d" % (P["dive_saves"], P["dives"], A["dive_saves"], A["dives"])
        if self.ai_ctl.difficulty == "自适应":
            stats["AI 最终水平"] = "%d%%" % int(30 + self.ai_ctl.skill * 70)
        self.ui.show_end(w == "P", stats, self.start_match, self._enter_menu)
        if self.sound:
            self.sound.play("whistle", 0.8)
            self.sound.play("cheer", 1.0)

    def _update_score_ui(self):
        self.ui.set_score(self.score["P"], self.score["A"], self.games["P"], self.games["A"], self.game_no,
                          self.server, getattr(self, "target", 21), getattr(self, "games_needed", 1),
                          history=getattr(self, "game_history", []))

    # ------------------------------------------------------------------ per-frame
    def _move_player(self, dt):
        a = self.player
        ix = (1 if self.key(K.asciiKey("d"), K.right()) else 0) - (1 if self.key(K.asciiKey("a"), K.left()) else 0)
        iy = (1 if self.key(K.asciiKey("w"), K.up()) else 0) - (1 if self.key(K.asciiKey("s"), K.down()) else 0)
        want = Vec3(ix, iy, 0)
        if want.lengthSquared() > 0:
            want.normalize()
        sprint = self.key(K.shift(), K.lshift(), K.rshift()) and a.stamina > 3 and want.lengthSquared() > 0
        vmax = 5.4 * (1.28 if sprint else 1.0)
        if a.stamina < 20:
            vmax *= 0.82
        if a.char.clip is not None and a.char.clip.name not in ("cheer", "sad"):
            vmax *= 0.55
        if self.state == "serve" and self.server == "P":
            vmax *= 0.5
        a.sprinting = sprint
        self._accel(a, want * vmax, dt, 32.0)
        if sprint:
            a.stamina = max(0.0, a.stamina - 16 * dt)

    def _accel(self, a, target_v, dt, acc):
        dv = target_v - a.vel
        m = dv.length()
        step = acc * dt
        if m > step:
            dv *= step / m
        old = Vec3(a.vel)
        a.vel += dv
        # shoe squeak on hard direction change
        if self.sound and old.length() > 3.5 and a.vel.dot(old) < 0.2 * old.lengthSquared() and random.random() < 0.08:
            self.sound.play("squeak", 0.35, random.uniform(0.9, 1.15))
        a.pos += a.vel * dt

    def _clamp(self, a):
        p = a.pos
        if self.state == "serve" and (a is self.server_ath or a is self.receiver):
            # server and receiver stay in their (diagonal) service courts before the serve
            right = self.serve_right
            sgn = (1 if a.side < 0 else -1) * (1 if right else -1)
            w = 2.9 if self.doubles else 2.5
            lo, hi = (0.05, w) if sgn > 0 else (-w, -0.05)
            p.x = max(lo, min(hi, p.x))
            p.y = a.side * max(2.1, min(6.4, abs(p.y)))
        else:
            p.x = max(-3.7, min(3.7, p.x))
            p.y = a.side * max(0.35, min(7.6, abs(p.y)))

    def _separate(self):
        """Team-mates never walk through each other."""
        for team in ("P", "A"):
            m = self.team_of(team)
            if len(m) < 2:
                continue
            a, b = m
            d = Vec3(b.pos.x - a.pos.x, b.pos.y - a.pos.y, 0)
            dist = d.length()
            if dist < 0.75:
                if dist < 1e-3:
                    d = Vec3(1, 0, 0); dist = 1e-3
                push = d * ((0.75 - dist) / dist * 0.5)
                if a is not self.player:
                    a.pos -= push * (2.0 if b is self.player else 1.0)
                if b is not self.player:
                    b.pos += push * (2.0 if a is self.player else 1.0)

    def _regen(self, a, dt):
        moving = a.vel.length() > 0.6
        if not a.sprinting:
            a.stamina = min(MAX_STAMINA, a.stamina + (8.5 if moving else 14.5) * dt)

    def _loop(self, task):
        rdt = min(ClockObject.getGlobalClock().getDt(), 1 / 20.0)
        self.real_time += rdt
        self.ui.update(rdt)
        if self.state == "menu":
            self._menu_frame(rdt)
            return task.cont
        if self.paused:
            return task.cont
        dt = rdt * TIME_SCALE
        if self.hitstop > 0:          # heavy-smash impact freeze
            self.hitstop -= rdt
            dt *= 0.12
        self.sim_time += dt
        sh = self.shuttle

        # dive cooldown & movement
        for a in self.athletes:
            if a.dive_cd > 0:
                a.dive_cd = max(0.0, a.dive_cd - dt)
        for b in self.brains.values():
            b.update(dt)
        # player
        if self.player.dive is not None:
            self._step_dive(self.player, dt)
        elif self.state in ("serve", "rally"):
            self._move_player(dt)
        else:
            self._accel(self.player, Vec3(0, 0, 0), dt, 20)
        # computer-controlled athletes (opponents and the doubles partner)
        for a in self.athletes:
            if a is self.player:
                continue
            if a.dive is not None:
                self._step_dive(a, dt)
            elif self.state in ("serve", "rally"):
                ctl = self.ctl_of(a)
                want = ctl.update(dt, self) if ctl is not None else Vec3(0, 0, 0)
                if a.dive is None:
                    if a.stamina < 20:
                        want *= 0.85
                    if a.char.clip is not None and a.char.clip.name not in ("cheer", "sad"):
                        want *= 0.6
                    self._accel(a, want, dt, 30.0)
            else:
                self._accel(a, Vec3(0, 0, 0), dt, 20)
        for a in self.athletes:
            if self.state != "end":
                self._clamp(a)
            if a.dive is None:
                self._regen(a, dt)
        if self.doubles and self.state == "rally":
            self._separate()

        # serve
        if self.state == "serve":
            srv = self.server_ath
            if sh.state == "held":
                sh.pos = srv.char.held.getPos(self.render)
                sh.vel = Vec3(0, 0, 0)
            if self.pending_serve:
                c = srv.char
                if c.clip is None or c.clip_t >= CLIPS[self.pending_serve["clip"]].contact:
                    self._launch_serve()
            elif srv.char.clip is None or srv.char.clip.name != "serve_high":
                srv.char.play("serve_high", hold=True)

        # pending swings / hits
        for a in self.athletes:
            pend = a.pending
            if not pend:
                continue
            c = a.char
            # smash charging (player holds K / Space)
            if pend["charging"]:
                down = self.key(K.asciiKey("k"), K.space())
                maxc = max(0.0, min(1.0, (a.stamina - COST[pend["kind"]]) / CHARGE_EXTRA))
                if not down or pend["t_charge"] > 2.2:
                    pend["charging"] = False
                else:
                    pend["t_charge"] += rdt
                    before = pend["charge"]
                    pend["charge"] = min(maxc, pend["charge"] + rdt / CHARGE_TIME)
                    if before < 1.0 <= pend["charge"]:
                        self._athlete_tag(a, "满蓄力！", (1.0, 0.55, 0.2, 1), duration=0.55)
                self.fx.set_charge(a.key, pend["charge"], c.sweet.getPos(self.render), a.pos)
            elif a.key == "P":
                self.fx.set_charge(a.key, pend["charge"] if pend["kind"] in ("smash", "jump_smash") else None,
                                   c.sweet.getPos(self.render), a.pos)
            # jump-smash takeoff: launch smoothly off grounded crouch on release or shuttle arrival
            if pend["clip"] == "jump_smash" and not pend.get("airborne"):
                lead = max(0.05, c.clip.contact - c.clip.hold_at) if c.clip else 0.25
                t_hit = self._time_to_hit(a) if (sh.state == "flight" and sh.last != a.team) else None
                if not pend["charging"] or (t_hit is not None and t_hit <= lead + 0.025):
                    pend["airborne"] = True
                    pend["charging"] = False
                    self._release_smooth(c)
            is_js_air = pend["clip"] == "jump_smash" and pend.get("airborne")
            if not pend["charging"] and pend["grace"] is None:
                if not is_js_air or c.clip is None or c.clip_t >= c.clip.contact + 0.06:
                    pend["timer"] -= dt
            if not is_js_air and c.clip and c.clip_t >= c.clip.hold_at - 0.01:
                pend["held"] += dt
            if self._hittable(a):
                p = self.shuttle.pos
                d3 = (p - self._contact_point(a, pend["clip"])).length()
                prev = pend.get("d")
                pend["d"] = d3
                # strike when the shuttle is closest to the racket's contact point
                ai_hit = (a is not self.player and (pend["clip"] != "jump_smash" or c.clip is None
                                            or c.clip_t >= c.clip.contact - 0.055 or p.z < 2.05))
                if ai_hit or pend["grace"] is not None or (prev is not None and d3 > prev + 0.002) \
                        or d3 < 0.3 or p.z < 0.3 or pend["timer"] < 0.05:
                    self._do_hit(a)
                    continue
            else:
                pend["d"] = None
            if pend["grace"] is not None:
                pend["grace"] -= dt
                if pend["grace"] <= 0:
                    a.pending = None
                    self.fx.set_charge(a.key, None)
            elif is_js_air:
                if c.clip is None or c.clip_t >= c.clip.contact + 0.08:
                    pend["grace"] = 0.14
                    pend["late"] = True
                    self._release_smooth(c)
                    if self.sound:
                        self.sound.play("hover", 0.3)
            elif pend["timer"] <= 0:
                # swing goes through, but keep a short late-contact window
                pend["grace"] = 0.16
                pend["late"] = True
                c.release()
                if self.sound:
                    self.sound.play("hover", 0.3)

        self._step_shuttle(dt)

        if self.state == "point":
            self.point_timer -= rdt
            if self.point_timer <= 0:
                self._after_point()

        self._animate(dt)
        self._update_visuals(rdt)
        return task.cont

    def _incoming_contact(self, a):
        """(time-to-contact, point) of the incoming shuttle where athlete `a` will most likely meet it."""
        best = None
        for (t, p, v) in self.predict_path:
            if t < self.sim_time or p.y * a.side <= 0.05:
                continue
            if 0.1 < p.z < 3.3 and math.hypot(p.x - a.pos.x, p.y - a.pos.y) < 2.6:
                return t - self.sim_time, p
            best = (t - self.sim_time, p)
        return best if best else (9.0, Vec3(self.shuttle.pos))

    def _anticipate(self, a):
        """Drive the character's readiness / racket preparation like a real player:
        relaxed carry after your own shot, split step when the opponent strikes, racket set early
        for the incoming shot once its height and side are read."""
        c = a.char
        sh = self.shuttle
        if self.state in ("point", "end"):
            c.set_readiness(0.1); c.set_prep(None); return
        if self.state == "menu":
            c.set_readiness(0.3); c.set_prep(None); return
        if self.state == "serve":
            if a is self.receiver:
                r = 1.0
            elif a.team != self.server:
                r = 0.85
            else:
                r = 0.6
            c.set_readiness(r); c.set_prep(None); return
        if sh.state != "flight":
            c.set_readiness(0.5); c.set_prep(None); return
        if sh.last == a.team:
            # own shot on its way: recover relaxed; tighten into the ready stance only as the
            # opponent is about to strike (split step comes on their contact)
            t_opp = min(self._incoming_contact(o)[0] for o in self.athletes if o.team != a.team)
            c.set_readiness(0.15 + 0.85 * max(0.0, min(1.0, (0.70 - t_opp) / 0.45)))
            c.set_prep(None)
            return
        c.set_readiness(1.0)
        if self.doubles and a.team in self.brains and self.brains[a.team].assignee not in (None, a):
            c.set_prep(None); return       # partner's ball: stay ready, don't set the racket
        t, p = self._incoming_contact(a)
        if t > 1.1:
            c.set_prep(None); return
        lx = a.local_x(p)
        if p.z >= 1.75:
            kind = "bh_oh" if lx < -0.38 else "oh"
        elif p.z >= 0.95:
            kind = "bh" if lx < -0.10 else "fh"
        else:
            kind = "bh_low" if lx < -0.10 else "fh_low"
        c.set_prep(kind, max(0.0, min(1.0, (1.05 - t) / 0.6)))

    def _animate(self, dt):
        for a in self.athletes:
            c = a.char
            if hasattr(c, "set_readiness"):
                self._anticipate(a)
            c.root.setPos(a.pos)
            c.root.setH(a.heading)
            c.look_target = Vec3(self.shuttle.pos) if self.shuttle.np.isHidden() is False else None
            c.update(dt, a.vel)

    def _update_visuals(self, rdt):
        sh = self.shuttle
        sh.np.setPos(sh.pos)
        if sh.state == "flight" and sh.vel.lengthSquared() > 0.01:
            sh.np.lookAt(sh.pos + sh.vel)
        elif sh.state == "dead":
            sh.np.setHpr(0, 90 if sh.np.getP() >= 0 else 90, 0)
        cam_pos = self.camera.getPos(self.render)
        if sh.state == "flight":
            self.trail.push(sh.pos)
        sp = sh.vel.length() if sh.state == "flight" else 0
        self.trail.update(cam_pos, min(1.0, 0.25 + sp / 25.0))
        self.fx.set_shadow(sh.pos, not sh.np.isHidden())
        # landing hint on player's side
        show = (self.settings.get("hint") and sh.state == "flight" and sh.last == "A"
                and self.predicted_land is not None and self.predicted_land.y < 0)
        self.fx.set_marker(self.predicted_land, self.real_time, bool(show))
        for a in self.athletes:
            ring = self.fx.foot_rings[a.key]
            ring.setPos(a.pos.x, a.pos.y, 0.006)
            c = a.char
            sw = self.swoosh[a.key]
            if c.clip and c.clip.name not in ("cheer", "sad") and abs(c.clip_t - c.clip.contact) < 0.14:
                sw.push(c.sweet.getPos(self.render))
            else:
                sw.clear()
            sw.update(cam_pos)
        self.fx.update(rdt)
        self.arena.update(rdt)
        self.excite = max(0.0, self.excite - rdt * 0.5)
        self.arena.crowd_bounce(self.real_time, self.excite)
        # HUD
        aim_pt = None
        if self.state in ("serve", "rally", "point"):
            self.ui.set_stamina(self.player.stamina, self.ai.stamina, COST["smash"], COST["jump_smash"], MAX_STAMINA)
            pend = self.player.pending
            if pend is not None and "aim" in pend and self.state == "rally":
                shot = self._preview_shot(self.player)
                aim_pt = self._aim_point(shot, pend["aim"])
                self.fx.set_aim(Vec3(*aim_pt, 0), (0.4, 0.9, 1.0, 1))
            self.hint_timer -= rdt
            if self.hint_timer <= 0:
                self.hint_timer = 0.12
                if pend is not None and "aim" in pend:
                    self.ui.set_shot_hint(self.aim_text(pend["aim"]) + "  (挥拍时点按 A/D/W/S 改落点)")
                else:
                    self.ui.set_shot_hint(self._shot_hint())
        self._camera(rdt)
        fp_on = self.settings.get("view") == "第一人称" and self.state in ("serve", "rally", "point")
        sh = self.shuttle
        fp_land = None
        if (self.state == "rally" and sh.state == "flight" and sh.last == "A"
                and self.predicted_land is not None and self.predicted_land.y < 0.0):
            fp_land = self.predicted_land
        self.fx.set_fp_guide(self.player.pos, fp_land, self.real_time,
                             bool(fp_on and self.settings.get("hint") and fp_land is not None))
        mm_fn = getattr(self.ui, "set_minimap", None)
        if mm_fn is not None:
            if fp_on:
                players = [(a.key, a.team, a.pos.x, a.pos.y) for a in self.athletes]
                sh_pos = (sh.pos.x, sh.pos.y, sh.pos.z) if sh.state != "dead" else None
                land = (fp_land.x, fp_land.y) if fp_land is not None else None
                gaze_deg = self._fp_gaze[0] if getattr(self, "_fp_gaze", None) else 0.0
                mm_fn(True, players=players, shuttle=sh_pos, landing=land, aim=aim_pt, gaze_deg=gaze_deg)
            else:
                mm_fn(False)

    def _shot_hint(self):
        sh = self.shuttle
        if self.state == "serve" and self.server == "P":
            return "发球：J 高远 · L 网前"
        if self.state != "rally" or sh.last != "A" or sh.state != "flight":
            return None
        cp = self._predict_contact(self.player)
        if cp is None:
            return None
        side = "反手" if self.player.local_x(cp) < -0.1 else "正手"
        if cp.z >= 1.75:
            if self.player.stamina >= COST["smash"]:
                return side + " · 高点  K 杀球(按住蓄力)"
            return side + " · 高点  (耐力不足以杀球)"
        if cp.z >= 0.95:
            return side + " · 中路  I 平抽 · J 推后场"
        dist_p = math.hypot(cp.x - self.player.pos.x, cp.y - self.player.pos.y)
        if dist_p > REACH + 0.35 and self.player.stamina >= COST["dive"]:
            return "远距离低球  Ctrl 鱼跃救球！"
        return side + " · 低点  J 挑球 · L 放网"

    # ------------------------------------------------------------------ first-person camera
    def _fp_setup(self):
        """Main camera stops drawing the player's own head (shadows still include it)."""
        from panda3d.core import BitMask32
        if getattr(self, "_fp_ready", False):
            return
        self._fp_ready = True
        self.cam.node().setCameraMask(BitMask32.bit(1))
        try:
            self.sun.node().setCameraMask(BitMask32.bit(2))
        except Exception:
            pass
        self._fp_gaze = None
        self._fp_eye = None
        self._fp_fov = 110.0
        self._fp_hist = []

    def _fp_hidden_nodes(self):
        """Geometry the eye camera must not draw: head, neck, torso, pelvis and upper arms.
        Forearms, hands, racket and legs stay visible, as in a real first-person view."""
        if getattr(self, "_fp_hide_list", None) is not None:
            return self._fp_hide_list
        c = self.player.char
        joints = {c.hips.node(), c.spine.node(), c.chest.node(), c.neck.node(), c.head.node()}
        for d in (c.thigh, c.shin, c.foot, c.sh, c.el, c.wr):
            for n in d.values():
                joints.add(n.node())
        hide = [c.head]
        for j in (c.hips, c.spine, c.chest, c.neck, c.sh["R"], c.sh["L"]):
            for ch in j.getChildren():
                if ch.node() not in joints:
                    hide.append(ch)
        self._fp_hide_list = hide
        return hide

    def _fp_set_head_visible(self, vis):
        from panda3d.core import BitMask32
        if getattr(self, "_fp_body_vis", None) == vis:
            return
        self._fp_body_vis = vis
        for n in self._fp_hidden_nodes():
            if vis:
                n.show(BitMask32.bit(1))
            else:
                n.hide(BitMask32.bit(1))

    def _fp_target(self):
        """Where a real player looks: tracks the shuttle while keeping court floor, running path and opponent in view."""
        sh = self.shuttle
        a = self.player
        if self.state == "serve":
            if self.server == "P":
                rec = self.receiver.pos
                return Vec3(rec.x * 0.55 + a.vel.x * 0.25, max(0.8, rec.y - 1.3), 0.78)
            srv = self.server_ath.pos
            return Vec3(srv.x * 0.85, srv.y - 0.5, 0.85)
        opps = [o for o in self.athletes if o.team == "A"]
        lp = self.predicted_land if self.predicted_land is not None else sh.pos
        o = min(opps, key=lambda o: (o.pos.x - lp.x) ** 2 + (o.pos.y - lp.y) ** 2)
        opp = Vec3(o.pos.x, o.pos.y, 0.95)
        if sh.state == "flight":
            if sh.last == "P":
                # own shot on its way: keep lower court & opponent solidly framed while watching the arc
                w = 0.68 if sh.pos.z > 2.2 else 0.54
                base = sh.pos * (1.0 - w) + opp * w
                return Vec3(base.x + a.vel.x * 0.14, base.y, max(0.65, base.z - 0.18))
            # incoming shot: anchor peripheral vision on court floor / running path + opponent while ball is high/far
            lead = sh.pos + sh.vel * 0.045
            dist = (sh.pos - a.pos).length()
            if self.predicted_land is not None and self.predicted_land.y < 0.0:
                # blend court-floor landing corridor so player can see where they are running
                corridor = Vec3(self.predicted_land.x * 0.55 + opp.x * 0.45,
                                max(0.6, self.predicted_land.y * 0.35 + opp.y * 0.55), 0.72)
            else:
                corridor = Vec3(opp.x * 0.60, max(1.4, opp.y * 0.68), 0.85)
            w = 0.12
            if sh.pos.z > 1.9 or sh.pos.y > 0.2 or dist > 3.6:
                hi = min(1.0, max(0.0, (sh.pos.z - 1.8) / 3.6))
                far = min(1.0, max(0.0, (dist - 2.6) / 5.2))
                w = 0.20 + 0.22 * max(hi, far)
            tgt = lead * (1.0 - w) + corridor * w
            if a.vel.lengthSquared() > 0.25:
                tgt += Vec3(a.vel.x * 0.12, max(0.0, a.vel.y * 0.08), -0.10)
            return tgt
        if sh.state == "dead":
            return Vec3(sh.pos.x * 0.60, max(0.4, sh.pos.y * 0.50), 0.45)
        return Vec3(opp.x * 0.5, max(2.0, opp.y * 0.65), 0.85)

    def _fp_camera(self, rdt):
        self._fp_setup()
        self._fp_set_head_visible(False)
        c = self.player.char
        head = c.head
        # elevated eye point ahead of the ready racket keeps the full court floor & path unobstructed
        eye = head.getPos(self.render) + self.render.getRelativeVector(head, Vec3(0, 0.09, 0.22))
        if self._fp_eye is None:
            self._fp_eye = Vec3(eye)
        # eyes ride on the head but are stabilised (vestibulo-ocular reflex): smooth out jitter
        self._fp_eye += (eye - self._fp_eye) * min(1.0, rdt * 18.0)
        pos = Vec3(self._fp_eye)
        # visual reaction latency ~70 ms: look where the shuttle was a moment ago (plus a little lead)
        tgt = self._fp_target()
        self._fp_hist.append((self.real_time, Vec3(tgt)))
        while len(self._fp_hist) > 2 and self.real_time - self._fp_hist[1][0] > 0.070:
            self._fp_hist.pop(0)
        tgt = self._fp_hist[0][1]
        d = tgt - pos
        if d.lengthSquared() < 1e-4:
            d = Vec3(0, 1, 0)
        d.normalize()
        want_h = math.degrees(math.atan2(-d.x, d.y))
        want_p = math.degrees(math.asin(max(-1.0, min(1.0, d.z))))
        want_h = max(-76.0, min(76.0, want_h))
        want_p = max(-36.0, min(38.0, want_p))
        if self._fp_gaze is None:
            self._fp_gaze = [want_h, want_p]
        gh, gp = self._fp_gaze
        eh, ep = want_h - gh, want_p - gp
        err = math.hypot(eh, ep)
        # smooth pursuit (≈ 180°/s) with saccades when the target jumps away (≈ 600°/s)
        vmax = 600.0 if err > 18.0 else 180.0
        step = min(err, vmax * rdt, err * min(1.0, rdt * 14.0) + 2.0 * rdt)
        if err > 1e-6:
            gh += eh / err * step
            gp += ep / err * step
        self._fp_gaze = [gh, gp]
        if self.shake > 0:
            self.shake = max(0.0, self.shake - rdt)
            a = self.shake * 1.8
            gh += random.uniform(-a, a); gp += random.uniform(-a, a)
        # panoramic first-person FOV (110° base -> 118° on high clears) keeps court lines, path & opponent in view
        want_fov = 110.0 + min(8.0, max(0.0, (gp - 6.0) * 0.26))
        self._fp_fov += (want_fov - self._fp_fov) * min(1.0, rdt * 6.0)
        self.fov_kick = max(0.0, self.fov_kick - rdt * 4.0)
        self.camLens.setFov(self._fp_fov - 3.5 * math.sin(min(1.0, self.fov_kick) * math.pi))
        self.camLens.setNearFar(0.06, 200)
        self.camera.setPos(pos)
        self.camera.setHpr(gh, gp, 0)

    def _camera(self, rdt):
        fp = self.settings.get("view") == "第一人称" and self.state in ("serve", "rally", "point")
        if fp:
            self._fp_camera(rdt)
            return
        if getattr(self, "_fp_ready", False):
            self._fp_set_head_visible(True)
            self._fp_gaze = None
            self._fp_eye = None
            self.camLens.setNearFar(0.2, 200)
        px = self.player.pos.x
        sh = self.shuttle
        # pull back / tilt up while the shuttle is high so clears stay in view
        hz = sh.pos.z if sh.state == "flight" else 0.0
        lift = min(5.0, max(0.0, hz - 3.2))
        target = Vec3(px * 0.30, -16.2 - lift * 0.25, 10.2 + lift * 0.15)
        look = Vec3(px * 0.2, 1.4, 0.9 + lift * 0.22)
        k = min(1.0, rdt * 2.5)
        self.cam_pos += (target - self.cam_pos) * k
        if not hasattr(self, "cam_look"):
            self.cam_look = Vec3(look)
            self.cam_fov = 60.0
        self.cam_look += (look - self.cam_look) * k
        look = Vec3(self.cam_look)
        self.cam_fov += (60.0 + lift * 2.4 - self.cam_fov) * k
        self.fov_kick = max(0.0, self.fov_kick - rdt * 4.0)
        self.camLens.setFov(self.cam_fov - 4.0 * math.sin(min(1.0, self.fov_kick) * math.pi))
        pos = Vec3(self.cam_pos)
        if self.shake > 0:
            self.shake = max(0.0, self.shake - rdt)
            a = self.shake * 0.25
            pos += Vec3(random.uniform(-a, a), random.uniform(-a, a), random.uniform(-a, a))
        self.camera.setPos(pos)
        self.camera.lookAt(look)

    def _menu_frame(self, rdt):
        t = self.real_time * 0.08
        self.camera.setPos(math.sin(t) * 11.8, -math.cos(t) * 14.2, 6.0 + math.sin(t * 0.7) * 0.8)
        self.camera.lookAt(0, 0, 0.8)
        for a in self.athletes:
            a.vel = Vec3(0, 0, 0)
        self.ai.pos = Vec3(-0.5, 3.2, 0)
        self.player.pos = Vec3(0.5, -3.2, 0)
        if self.doubles:
            self.player.pos = Vec3(1.0, -2.6, 0)
            self.mate.pos = Vec3(-0.9, -4.4, 0)
            self.ai.pos = Vec3(-1.0, 2.6, 0)
            self.ai2.pos = Vec3(1.0, 4.4, 0)
        if self.player.char.clip is None and random.random() < 0.004:
            self.player.char.play(random.choice(["clear", "smash", "drop", "drive"]))
        if self.ai.char.clip is None and random.random() < 0.004:
            self.ai.char.play(random.choice(["clear", "lift", "net", "bh_drive"]))
        self._animate(rdt)
        self.fx.set_shadow(self.shuttle.pos, False)
        self.fx.set_marker(None, 0, False)
        for a in self.athletes:
            self.fx.foot_rings[a.key].setPos(a.pos.x, a.pos.y, 0.006)
        self.fx.update(rdt)
        self.arena.crowd_bounce(self.real_time, 0.2)
