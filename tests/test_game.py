"""Headless checks.  Run from the project root:  python -m unittest discover -s tests -v"""
import math
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from panda3d.core import ClockObject, Vec3, loadPrcFileData  # noqa: E402

loadPrcFileData("", ("load-display p3headlessgl\n" if sys.platform.startswith("linux") else "")
                + "window-type offscreen\nwin-size 320 180\naudio-library-name null\nnotify-level error")

from game.sim import shots  # noqa: E402
from game.sim.rules import Match  # noqa: E402


class Rules(unittest.TestCase):
    def test_doubles_rotation(self):
        """Server and receiver always follow score parity; courts change only when the serving side scores."""
        rnd = random.Random(3)
        for _ in range(200):
            m = Match(doubles=True)
            while not m.game_won() or sum(m.score.values()) == 0:
                srv, rec = m.serving_pair()
                want = "R" if m.score[m.server] % 2 == 0 else "L"
                self.assertEqual((m.court[srv], m.court[rec]), (want, want))
                courts, team, win = dict(m.court), m.server, rnd.choice("PA")
                m.point(win)
                if win == team:
                    self.assertEqual(m.serving_pair()[0], srv)
                    self.assertNotEqual(m.court[srv], courts[srv])
                else:
                    self.assertEqual(m.court, courts)

    def test_deuce_and_cap(self):
        m = Match(target=21)
        m.score = {"P": 21, "A": 20}
        self.assertFalse(m.game_won())
        m.score = {"P": 30, "A": 29}
        self.assertTrue(m.game_won())

    def test_every_key_works_in_the_air(self):
        got = {k: shots.resolve(k, 2.9, -4.0, 100, airborne=True) for k in shots.KEYS}
        self.assertEqual(got, dict(clear="clear", drive="flat_clear", drop="drop", smash="jump_smash"))

    def test_stamina_lasts_for_a_long_attack(self):
        """Full jump smashes one after the other, own stroke every 2.3 s: how many until there is no strength left?"""
        from game import config as C

        def smashes(sprint):
            left, n = C.MAX_STAMINA, 0
            need = C.JUMP_COST + C.COST["jump_smash"]
            while left >= need and n < 60:
                left -= min(left, need + C.CHARGE_EXTRA)
                left = min(C.MAX_STAMINA, max(0.0, left - C.SPRINT_DRAIN * sprint) + C.REGEN_MOVING * (2.3 - 0.6 - sprint))
                n += 1
            return n
        self.assertGreaterEqual(smashes(0.5), 10)
        self.assertGreaterEqual(smashes(1.7), 5)            # sprinting all the time
        self.assertLessEqual(smashes(1.0), 12)              # but it still has to be shared out


def game():
    """One shared Game (ShowBase allows a single instance), stepped at 60 fps without drawing."""
    if not hasattr(game, "g"):
        from game.app import Game
        game.g = Game()
        clock = ClockObject.getGlobalClock()
        clock.setMode(ClockObject.MNonRealTime)
        clock.setFrameRate(60)
        game.g.win.setActive(False)
    return game.g


class World(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.g = game()

    def feed(self, kind):
        """Opponent plays a high shuttle to the player, who jumps and then presses `kind`."""
        g = self.g
        g.start_match()
        g.state = "rally"
        p = g.player
        p.pos = Vec3(0, -4.0, 0)
        p.char.clip = None
        from game.sim import physics as PH
        a = g.ai
        v = PH.solve_shot("clear", (0, 4.5, 2.5), (0.2, -4.6))
        g.flight.launch(a, "clear", Vec3(0, 4.5, 2.5), v)
        jumped = pressed = False
        for _ in range(400):
            g.taskMgr.step()
            sp = g.movement.spot
            if sp is not None and not jumped and sp["t"] - g.sim_time < 0.36:
                p.pos = Vec3(sp["stand"])
                g.on_jump()
                jumped = True
            elif jumped and not pressed and p.airborne:
                pressed = True
                g.on_shot(kind)
            if g.last_hitter is p:
                return g.last_shot
        return None

    def test_jump_then_choose(self):
        want = dict(clear="clear", drive="flat_clear", drop="drop", smash="jump_smash")
        for kind, shot in want.items():
            self.assertEqual(self.feed(kind), shot, kind)

    def test_feet_never_slide(self):
        g = self.g
        g.settings["mode"] = "双打"
        g.start_match()
        prev, worst = {}, 0.0
        for _ in range(1500):
            g.taskMgr.step()
            for a in g.athletes:
                for k, f in a.char.feet.feet.items():
                    key = (a.key, k)
                    if g.state == "rally" and f.planted and key in prev and prev[key][1]:
                        worst = max(worst, (f.pos - prev[key][0]).length())
                    prev[key] = (Vec3(f.pos), f.planted)
        g.settings["mode"] = "单打"
        self.assertLess(worst, 1e-4)


class Feel(unittest.TestCase):
    """The keyboard must answer at once: no frozen pose, the latest key wins, early presses are kept."""

    @classmethod
    def setUpClass(cls):
        cls.g = game()

    def setUp(self):
        self.down = set()
        self.g.controls.down = lambda *b: any(str(x) in self.down for x in b)
        self.g.start_match()
        self.g.state = "rally"
        self.g.hitting.pending_serve = None
        self.g.shuttle.last, self.g.shuttle.state = "P", "dead"
        p = self.g.player
        p.pos, p.char.clip = Vec3(0, -4.0, 0), None
        self.frozen = self.longest = 0.0

    def tearDown(self):
        del self.g.controls.down

    def incoming(self, shot="clear", target=(0.2, -4.6), start=(0, 4.5, 2.5)):
        """The opponent has just played `shot`; the human already stands where it comes down."""
        from game.sim import physics as PH
        g = self.g
        g.flight.launch(g.ai, shot, Vec3(*start), PH.solve_shot(shot, start, target))
        g.movement.update_spot()
        g.player.pos = Vec3(g.movement.spot["stand"])

    def step(self, n=1, until=None):
        """Step n frames (or until the condition holds); measures how long the swing stands still."""
        g, c = self.g, self.g.player.char
        for i in range(n):
            clip, t = c.clip, c.clip_t
            g.taskMgr.step()
            still = clip is not None and c.clip is clip and abs(c.clip_t - t) < 1e-6
            self.frozen = self.frozen + 1 / 60.0 if still and "k" not in self.down else 0.0
            self.longest = max(self.longest, self.frozen)
            if until is not None and until():
                return i + 1
        return n if until is None else None

    def played(self):
        return self.g.last_hitter is self.g.player

    def eta(self):
        return self.g.movement.spot["t"] - self.g.sim_time

    def swinging(self):
        return self.g.player.pending is not None

    def names(self):
        c = self.g.player.char.clip
        return c.name if c is not None else None

    def test_charge_starts_and_shows_with_the_key(self):
        """K held while still running: the charge fills at once, the ring shows it, and the smash gets it."""
        g, a = self.g, self.g.player
        self.incoming()
        a.pos = a.pos + Vec3(-2.0, 0, 0)
        self.down = {"k", "d"}
        g.on_shot("smash")
        self.step(2)
        self.assertIsNotNone(a.intent)
        self.assertIn(a.key, g.fx.charge_nodes)
        self.step(30)
        self.assertGreater((a.intent or a.pending)["charge"], 0.95)
        self.down = set()                                       # let go: kept until the shuttle is there
        a.pos = Vec3(g.movement.spot["stand"])
        self.step(3)
        self.assertGreater((a.intent or a.pending)["charge"], 0.95)
        self.assertIn(a.key, g.fx.charge_nodes)

    def test_held_smash_key_waits_for_the_next_shuttle(self):
        g, a = self.g, self.g.player
        self.down = {"k"}
        g.on_shot("smash")
        self.step(60)                                           # nothing to hit yet: no swing, no forgetting
        self.assertIsNone(a.pending)
        self.assertGreater(a.intent["charge"], 0.95)
        self.incoming()
        self.assertIsNotNone(self.step(200, self.played))
        self.assertIn(g.last_shot, ("smash", "jump_smash"))

    def test_nothing_brakes_a_held_direction_key(self):
        """Running through the hitting spot: the legs keep their speed."""
        from game import config as C
        self.incoming()
        g, a = self.g, self.g.player
        while g.movement.spot["t"] - g.sim_time > 0.8:
            g.taskMgr.step()
        a.pos = a.pos + Vec3(-1.4, 0.1, 0)
        self.down = {"d"}
        self.step(9)
        slow = min(self.step(1) and a.vel.length() for _ in range(18))
        self.assertGreater(slow, 0.97 * C.RUN_SPEED)

    def test_early_press_is_an_intent_and_never_holds(self):
        self.incoming()
        self.g.on_shot("clear")
        a = self.g.player
        self.assertIsNone(a.char.clip, "running with a loaded racket instead of normal footwork")
        self.assertEqual(a.intent["kind"], "clear")
        self.assertIsNotNone(self.step(200, self.played))
        self.assertEqual(self.g.last_shot, "clear")
        self.assertLess(self.longest, 0.02)
        self.assertIsNone(a.intent)

    def test_press_in_time_swings_at_once(self):
        self.incoming()
        self.step(200, lambda: self.eta() < 0.21)
        self.g.on_shot("clear")
        self.step(1)
        self.assertEqual(self.names(), "clear")
        self.assertIsNotNone(self.step(60, self.played))
        self.assertLess(self.longest, 0.02)

    def test_racket_answers_the_key_at_once(self):
        """Pressed far too early the swing waits, but the racket visibly goes up within a tenth of a second."""
        c = self.g.player.char
        self.incoming()
        self.step(200, lambda: self.eta() < 0.8)
        old = c.sweet.getPos(c.root)
        self.g.on_shot("clear")
        self.step(6)
        self.assertGreater((c.sweet.getPos(c.root) - old).length(), 0.25)

    def test_swing_is_never_slow_motion(self):
        """However early the key comes, the stroke itself runs at its natural speed."""
        for shot, kind, target in (("clear", "clear", (0.2, -4.6)), ("clear", "drop", (0.2, -4.6)),
                                   ("drive", "drive", (0.4, -5.0)), ("net", "clear", (0.4, -1.2))):
            for lead in (0.9, 0.5, 0.35, 0.25):
                with self.subTest(shot=shot, lead=lead):
                    self.setUp()
                    self.incoming(shot, target, (0, 3.0, 2.2) if shot != "net" else (0, 1.2, 1.0))
                    self.step(200, lambda: self.eta() < lead)
                    self.g.on_shot(kind)
                    self.assertIsNotNone(self.step(200, self.swinging))
                    n = self.step(200, self.played)
                    self.assertIsNotNone(n)
                    self.assertLess(n / 60.0, 0.40)       # real seconds from the first movement to contact

    def test_legs_answer_the_keys_at_once(self):
        from panda3d.core import KeyboardButton as K
        a, top = self.g.player, 5.4
        self.down = {str(K.asciiKey("d"))}
        self.step(9)
        self.assertGreater(a.vel.x, 0.9 * top)
        self.down = {str(K.asciiKey("a"))}
        self.step(13)
        self.assertLess(a.vel.x, -0.9 * top)
        self.down = set()
        self.step(6)
        self.assertLess(a.vel.length(), 0.3)

    def test_early_press_costs_no_precision(self):
        seen = []
        hit = self.g.hitting
        target = hit._player_target
        hit._player_target = lambda a, shot, q, aim: (seen.append(q), target(a, shot, q, aim))[1]
        try:
            self.incoming()
            self.g.on_shot("clear")
            self.step(200, self.played)
        finally:
            del hit._player_target
        self.assertEqual(seen, [1.0])

    def test_later_key_replaces_earlier_key(self):
        for early in (True, False):                    # while waiting, and with the swing already started
            with self.subTest(early=early):
                self.setUp()
                self.incoming()
                self.g.on_shot("clear")
                self.step(200, (lambda: self.eta() < 0.8) if early else self.swinging)
                self.g.on_shot("drop")
                self.assertIsNotNone(self.step(200, self.played))
                self.assertEqual(self.g.last_shot, "drop")

    def test_direction_taps_steer_a_waiting_shot(self):
        self.incoming()
        self.g.on_shot("clear")
        self.g.controls._tap(1, 0)
        self.assertEqual(self.g.player.intent["aim"], [1, 0])
        self.step(200, self.swinging)
        self.assertEqual(self.g.player.pending["aim"], [1, 0])
        self.g.controls._tap(-1, 0)
        self.assertEqual(self.g.player.pending["aim"], [-1, 0])

    def test_jump_after_pressing_a_shot(self):
        for early in (True, False):
            with self.subTest(early=early):
                self.setUp()
                self.incoming()
                self.g.on_shot("smash")
                self.step(200, (lambda: self.eta() < 0.45) if early else self.swinging)
                self.g.on_jump()
                self.assertIsNotNone(self.g.player.jump)
                self.assertIsNotNone(self.step(200, self.played))
                self.assertEqual(self.g.last_shot, "jump_smash")

    def test_jump_out_of_a_low_stroke(self):
        """A lift is loaded but the shuttle is still high: Space makes it an overhead in the air."""
        a, g = self.g.player, self.g
        self.incoming()
        self.step(200, lambda: self.eta() < 0.40)
        self.assertTrue(g.hitting.swing(a, "clear"))
        g.hitting._retarget(a, "lift")
        self.step(2)
        g.on_jump()
        self.assertIsNotNone(a.jump)
        self.assertEqual(a.pending["clip"], "clear")

    def test_dive_after_pressing_a_shot(self):
        for early in (True, False):
            with self.subTest(early=early):
                self.setUp()
                self.incoming()
                self.g.on_shot("clear")
                if not early:
                    self.step(200, self.swinging)
                self.g.on_dive()
                self.assertIsNotNone(self.g.player.dive)
                self.assertIsNone(self.g.player.pending)
                self.assertIsNone(self.g.player.intent)

    def test_new_shot_shortly_after_contact(self):
        self.incoming()
        self.g.on_shot("clear")
        self.step(200, self.played)
        self.step(2)
        self.g.on_shot("drive")
        n = self.step(20, lambda: self.names() == "drive")
        self.assertIsNotNone(n)
        self.assertLessEqual(n, 10)

    def test_same_key_again_at_contact_is_not_a_second_swing(self):
        self.incoming()
        self.g.on_shot("clear")
        self.step(200, self.played)
        self.g.on_shot("clear")
        self.step(12)
        self.assertFalse(self.swinging())

    def test_keys_during_the_own_serve_are_kept(self):
        g = self.g
        g.start_match()
        self.assertIs(g.server_ath, g.player)
        g.on_shot("clear")
        g.on_shot("drop")
        self.assertEqual(g.player.intent["kind"], "drop")
        self.step(60, lambda: g.state == "rally")
        self.assertEqual(g.player.intent["kind"], "drop")
        self.step(60)
        self.assertFalse(self.swinging())

    def test_jump_and_dive_after_contact(self):
        for key in ("jump", "dive"):
            with self.subTest(key=key):
                self.setUp()
                self.incoming()
                self.g.on_shot("clear")
                self.step(200, self.played)
                getattr(self.g, "on_" + key)()
                self.step(3)
                self.assertIsNotNone(getattr(self.g.player, key))

    def test_running_cuts_the_follow_through(self):
        from panda3d.core import KeyboardButton as K
        self.incoming()
        self.g.on_shot("clear")
        self.step(200, self.played)
        self.down = {str(K.asciiKey("w"))}
        self.step(13)
        self.assertGreater(self.g.player.vel.y, 3.8)
        self.step(5)
        self.assertIsNone(self.g.player.char.clip)

    def test_early_jump_and_dive_are_buffered(self):
        a = self.g.player
        self.g.on_jump()
        self.step(200, lambda: a.jump is None and a.land_lag > 0.05)
        self.g.on_jump()
        self.assertIsNone(a.jump)
        self.assertIsNotNone(self.step(20, lambda: a.jump is not None))
        self.setUp()
        a.dive_cd = 0.2
        self.g.on_dive()
        self.assertIsNone(a.dive)
        self.assertIsNotNone(self.step(30, lambda: a.dive is not None))

    def test_air_swing_is_quick(self):
        self.g.on_shot("clear")
        self.step(1)
        self.assertEqual(self.names(), "clear")
        n = self.step(60, lambda: not self.swinging())
        self.assertLess(n / 60.0, 0.55)
        self.assertLess(self.longest, 0.02)
        self.g.on_shot("drop")
        self.assertIsNotNone(self.step(6, lambda: self.names() == "drop"))

    def test_press_just_before_the_opponent_hits_is_kept(self):
        g = self.g
        g.shuttle.last, g.shuttle.state = "P", "flight"
        g.shuttle.pos, g.shuttle.vel = Vec3(0, 4.4, 2.6), Vec3(0, 0.1, 0.1)
        g.ai.pending, keep = dict(eta=0.2), g.hitting.step
        g.hitting.step = lambda a, dt, rdt: keep(a, dt, rdt) if a is g.player else None
        try:
            g.on_shot("drop")
            self.step(3)
            self.assertIsNone(self.names())
            self.assertEqual(g.player.intent["kind"], "drop")
        finally:
            del g.hitting.step
            g.ai.pending = None
        self.incoming()
        self.assertIsNotNone(self.step(200, self.played))
        self.assertEqual(g.last_shot, "drop")

    def test_smash_tap_does_not_wait(self):
        self.incoming()
        self.g.on_shot("smash")
        self.assertIsNotNone(self.step(200, self.played))
        self.assertEqual(self.g.last_shot, "smash")
        self.assertLess(self.longest, 0.02)

    def test_holding_k_charges_and_other_keys_switch(self):
        a = self.g.player
        for switch in (False, True):
            with self.subTest(switch=switch):
                self.setUp()
                self.incoming()
                self.down = {"k"}
                self.g.on_shot("smash")
                self.step(200, lambda: self.swinging() and a.pending["charge"] > 0.5)
                self.assertTrue(a.pending["charging"])
                if switch:
                    self.g.on_shot("drop")
                    self.assertFalse(a.pending["charging"])
                self.assertIsNotNone(self.step(200, self.played))
                self.assertEqual(self.g.last_shot, "drop" if switch else "smash")

    def test_letting_go_of_k_early_keeps_the_charge(self):
        a = self.g.player
        self.incoming()
        self.down = {"k"}
        self.g.on_shot("smash")
        self.step(200, lambda: self.swinging() and a.pending["charge"] > 0.2)
        self.down = set()
        self.g.hitting.release_charge()
        self.assertIsNotNone(self.step(200, self.played))
        self.assertEqual(self.g.last_shot, "smash")
        self.assertGreater(self.g.last_charge, 0.15)
        self.assertLess(self.longest, 0.02)


if __name__ == "__main__":
    unittest.main()


class Contact(unittest.TestCase):
    """The shuttle is only hit when the strings are really there, and the arm never jumps to get there."""

    setUp, tearDown, step, incoming = Feel.setUp, Feel.tearDown, Feel.step, Feel.incoming

    @classmethod
    def setUpClass(cls):
        cls.g = game()

    def play(self, kind, offset=(0, 0), **shot):
        """Incoming shuttle, standing `offset` away from the right spot.  Distance of the racket head's path to the
        shuttle at contact, None if it was not hit."""
        g, p = self.g, self.g.player
        g.start_match()
        g.state, g.serve_flag, g.hitting.pending_serve = "rally", False, None
        p.char.clip = None
        self.incoming(**shot)
        stand = p.pos + Vec3(*offset, 0)
        launch, at = g.flight.launch, []
        g.flight.launch = lambda a, s, q, v, **k: (at.append(Vec3(q)), launch(a, s, q, v, **k))
        old = None
        try:
            for _ in range(200):
                if p.pending is None:
                    p.pos, p.vel = Vec3(stand), Vec3(0, 0, 0)
                    if g.movement.spot is not None and g.movement.spot["t"] - g.sim_time < 0.3 and not p.intent:
                        g.on_shot(kind)
                g.taskMgr.step()
                head = p.char.sweet.getPos(g.render)
                if at:
                    d = head - old
                    f = max(0.0, min(1.0, (at[0] - old).dot(d) / max(1e-9, d.lengthSquared())))
                    return (old + d * f - at[0]).length() if g.last_hitter is p else None
                if g.state != "rally":
                    return None
                old = head
        finally:
            del g.flight.launch
        return None

    def test_swing_is_heard_just_before_the_hit(self):
        g = self.g
        for kind, swing, hit in (("clear", "swing", "hit"), ("smash", "swing_big", "smash"), ("drop", "swing", "hit_light")):
            with self.subTest(kind=kind):
                heard = []
                g.sfx = lambda name, volume=1.0, rate=1.0: heard.append((name, g.sim_time))
                try:
                    self.assertIsNotNone(self.play(kind), "not hit")
                finally:
                    del g.sfx
                names = [n for n, _ in heard]
                self.assertEqual(names.count(swing), 1)
                gap = heard[names.index(hit)][1] - heard[names.index(swing)][1]
                self.assertTrue(0.03 < gap < 0.13, gap)

    def test_racket_goes_through_the_shuttle(self):
        for kind, shot in (("clear", {}), ("smash", {}), ("drop", {}),
                           ("drive", dict(shot="drive", target=(0.6, -5.0), start=(0, 3.0, 1.5))),
                           ("clear", dict(shot="net", target=(0.8, -1.2), start=(0.5, 1.2, 1.0)))):
            for offset in ((0, 0), (0.45, 0.2), (-0.4, -0.3)):
                with self.subTest(kind=kind, offset=offset, **shot):
                    gap = self.play(kind, offset, **shot)
                    self.assertIsNotNone(gap, "not hit")
                    self.assertLess(gap, 0.15)

    def test_out_of_reach_is_a_miss(self):
        for offset in ((3.2, 0), (-3.2, 0), (0, 3.2)):
            with self.subTest(offset=offset):
                self.assertIsNone(self.play("clear", offset))

    def test_arm_never_jumps_when_the_shuttle_is_given_up(self):
        """The game stops leading the racket during the whip (net cord, out of reach): the arm swings on smoothly."""
        c = self.g.player.char
        for name in ("bh_lift", "net", "lift", "drive", "clear"):
            for stop in (0.07, 0.05, 0.03):
                with self.subTest(clip=name, stop=stop):
                    self.step(1)
                    c.play(name)
                    old, worst = None, 0.0
                    while c.clip is not None and c.clip_t < c.clip.contact + 0.1:
                        if c.clip.contact - c.clip_t > stop:
                            c.reach_for(Vec3(0.7, 0.5, 0.4))
                        c.update(1 / 75.0, Vec3(0, 0, 0))
                        w = c.wr["R"].getPos(c.root)
                        worst = max(worst, (w - old).length() if old is not None else 0.0)
                        old = w
                    self.assertLess(worst, 0.36)

    def wrist_jump(self, frames, each):
        """Largest way of the racket wrist in one frame, seen from the body."""
        c = self.g.player.char
        old, worst = c.wr["R"].getPos(c.root), 0.0
        for i in range(frames):
            each(i)
            c.update(1 / 75.0, Vec3(0, 0, 0))
            w = c.wr["R"].getPos(c.root)
            worst, old = max(worst, (w - old).length()), w
        return worst

    def test_arm_does_not_jump_at_the_start_of_a_dive(self):
        c = self.g.player.char
        for name in ("dive_l", "dive_r", "dive_f"):
            with self.subTest(clip=name):
                self.step(30)
                c.play(name)
                self.assertLess(self.wrist_jump(8, lambda i: c.reach_for(Vec3(0.5, 0.4, 0.4), max(0.0, 0.04 - i / 75.0))), 0.42)
                c.clip = None

    def test_body_does_not_jump_when_a_stroke_ends_in_the_air(self):
        c = self.g.player.char
        self.step(30)
        c.play("clear")
        c.clip_t = 0.60
        try:
            self.wrist_jump(6, lambda i: c.set_air(0.5, 0.0, 3.0))
            self.assertIsNotNone(c.clip)
            self.assertLess(self.wrist_jump(24, lambda i: c.set_air(0.5, 0.0, 3.0)), 0.2)
            self.assertIsNone(c.clip)
        finally:
            c.set_air(None)


class Audio(unittest.TestCase):
    def test_start_of_a_match_is_quiet(self):
        """Nothing loud or sudden when the start button is pressed."""
        g, played = game(), []
        g.sfx, old = (lambda name, volume=1.0, rate=1.0: played.append((name, volume))), g.__dict__.get("sfx")
        try:
            g.start_match()
        finally:
            del g.sfx
            if old is not None:
                g.sfx = old
        self.assertTrue(played)
        from game.audio import sound as S
        rng = random.Random(42)
        tables = {k: S._vowel_table(v, rng) for k, v in S._VOWELS.items()}
        for name, volume in played:                 # what really comes out of the loudspeaker
            x = [v / 32768.0 * volume for v in (S._CROWD[name](random.Random(5), tables) if name in S._CROWD
                                                else S._SIMPLE[name](random.Random(5)))]
            w = S.SR // 10
            parts = [(sum(v * v for v in x[i:i + w]) / w) ** 0.5 for i in range(0, max(1, len(x) - w), w)]
            self.assertLess(parts[0], 0.01, name)
            self.assertLess(max(parts), 0.045, name)
            self.assertLess(max(map(abs, x)), 0.25, name)

    def test_crowd_swells_and_stays_behind_the_rackets(self):
        """No bang at the beginning, never louder than quiet background, no stacked clipping at the end of a match."""
        from game.audio import sound as S
        rng = random.Random(42)
        tables = {k: S._vowel_table(v, rng) for k, v in S._VOWELS.items()}

        def rms(x):
            return (sum(v * v for v in x) / len(x)) ** 0.5
        for gen in (S.gen_cheer, S.gen_applause, S.gen_ooh, S.gen_groan):
            with self.subTest(gen=gen.__name__):
                x = [v / 32768.0 for v in gen(random.Random(5), tables)]
                w = S.SR // 10
                parts = [rms(x[i:i + w]) for i in range(0, len(x) - w, w)]
                self.assertLess(parts[0], 0.25 * max(parts))
                self.assertGreater(parts.index(max(parts)), 1)
                self.assertLess(max(parts), 0.10)
                self.assertLess(max(map(abs, x)), 0.46)

    def test_strokes_sound_like_a_broadcast(self):
        """Measured at the All England: up at once, full for some 15 ms, then the arena answers about 19 dB below."""
        from game.audio import sound as S
        ms = S.SR // 1000

        def level(x, a, b):
            return 10.0 * math.log10(sum(v * v for v in x[a * ms:b * ms]) / (b - a) + 1e-9)
        for gen in (S.gen_hit, S.gen_smash, S.gen_serve):
            for seed in range(5):
                with self.subTest(gen=gen.__name__, seed=seed):
                    x = [v / 32768.0 for v in gen(random.Random(seed))]
                    e = [level(x, i, i + 1) for i in range(30)]
                    self.assertGreater(max(e[:2]), max(e) - 4.0)
                    self.assertLess(max(level(x, i, i + 4) for i in range(24, 120, 2)) - level(x, 0, 4), -6.0)      # one hit, not two
                    top = level(x, 0, 3)
                    self.assertTrue(-14.0 < level(x, 4, 12) - top < -0.3, level(x, 4, 12) - top)
                    self.assertTrue(-26.0 < level(x, 40, 120) - top < -9.0, level(x, 40, 120) - top)
                    self.assertLess(level(x, 250, 280) - top, -20.0)

    def test_swing_is_a_deep_whoosh(self):
        """No hiss: most of it below 1.2 kHz, loudest when the shuttle is about to be hit."""
        from game.audio import sound as S
        w = S.SR // 50
        for gen in (S.gen_swing, S.gen_swing_big):
            for seed in range(5):
                with self.subTest(gen=gen.__name__, seed=seed):
                    x = [float(v) for v in gen(random.Random(seed))]
                    low = S._lowpass(S._lowpass(x, 1200), 1200)
                    self.assertGreater(sum(v * v for v in low) / sum(v * v for v in x), 0.4)
                    parts = [sum(v * v for v in x[i:i + w]) for i in range(0, len(x) - w, w // 2)]
                    self.assertAlmostEqual((parts.index(max(parts)) + 1) * 0.01, S.SWING_LEAD, delta=0.035)

    def test_smash_has_weight(self):
        """A smash has a deep layer that a clear lacks, a charged one is the heaviest of all, and nothing clips."""
        from game.audio import sound as S

        def deep(x):
            return sum(v * v for v in S._lowpass(S._lowpass(x, 350), 350))
        for seed in range(3):
            hit, smash, power, heavy = ([v / 32768.0 for v in gen(random.Random(seed))]
                                        for gen in (S.gen_hit, S.gen_smash, S.gen_power, S.gen_smash_heavy))
            both = [0.95 * a + 0.57 * b for a, b in zip(smash, power)]
            self.assertLess(max(map(abs, both)), 1.2)
            self.assertLess(max(map(abs, heavy)), 1.0)
            self.assertGreater(deep(both), 2.0 * deep(hit))
            self.assertGreater(deep(heavy), 4.0 * deep(hit))


class Partner(unittest.TestCase):
    """Doubles: every shuttle has somebody who goes for it, whatever the human does."""

    @classmethod
    def setUpClass(cls):
        cls.g = game()

    def setUp(self):
        g = self.g
        random.seed(7)
        g.settings["mode"] = "双打"
        g.movement.key_dir = lambda: Vec3(0, 0, 0)      # hands off the keyboard

    def tearDown(self):
        self.g.settings["mode"] = "单打"
        del self.g.movement.key_dir

    def feed(self, human, mate, target, shot="clear", start=(0.5, 4.5, 2.5)):
        """The opponents play `shot` to `target`; both of us stand where told."""
        from game.sim import physics as PH
        g = self.g
        g.start_match()
        g.state, g.serve_flag, g.hitting.pending_serve = "rally", False, None
        g.player.pos, g.mate.pos = Vec3(*human, 0), Vec3(*mate, 0)
        for a in g.athletes:
            a.char.clip = None
        g.flight.launch(g.ai, shot, Vec3(*start), PH.solve_shot(shot, start, target))

    def run_until_played(self, each=None, n=300):
        g, tried = self.g, False
        for _ in range(n):
            if each is not None:
                each()
            g.taskMgr.step()
            tried = tried or g.mate.pending is not None or g.mate.dive is not None
            if g.state != "rally" or g.shuttle.last == "P":
                break
        return tried

    def test_partner_plays_when_the_human_stands_still(self):
        # the human could reach all of them, but does not move
        for target in ((1.8, -5.6), (0.9, -5.8), (-1.8, -5.6), (0.0, -5.0)):
            with self.subTest(target=target):
                self.feed((1.3, -2.6), (-1.0, -3.8), target)
                self.assertTrue(self.run_until_played())
                self.assertIs(self.g.last_hitter, self.g.mate)

    def test_partner_covers_a_swing_that_misses(self):
        g = self.g
        self.feed((1.2, -4.9), (-0.9, -4.0), (1.2, -5.3))
        for _ in range(12):
            g.taskMgr.step()
        self.assertIs(g.brains["P"].assignee, g.player)
        done = []

        def whiff():                                    # a real swing, but the racket never meets the shuttle
            if g.player.pending is not None:
                done.append(1)
                g.hitting.cancel(g.player)
            elif not done and g.predict_path[-1][0] - g.sim_time < 0.75:
                g.on_shot("clear")
        self.assertTrue(self.run_until_played(whiff))
        self.assertTrue(done)
        self.assertIs(g.last_hitter, g.mate)

    def test_partner_leaves_the_shuttle_to_a_ready_human(self):
        g = self.g
        self.feed((1.2, -4.9), (-1.2, -4.0), (1.2, -5.4))
        g.movement.update_spot()

        def play():
            sp = g.movement.spot
            if sp is not None and g.player.intent is None and g.player.pending is None and sp["t"] - g.sim_time < 0.35:
                g.on_shot("clear")
        self.assertFalse(self.run_until_played(play), "the partner swung at the human's shuttle")
        self.assertIs(g.last_hitter, g.player)

    def test_partner_throws_himself_at_a_hard_smash(self):
        """Too fast to be reached with a step: he may lose the point, but never by standing and watching."""
        from game.sim import physics as PH
        g = self.g
        for start, land in (((1.1, 0.4, 2.3), (-2.3, -3.7)), ((1.3, 0.3, 2.3), (-2.4, -3.0)), ((0.5, 1.4, 2.4), (-2.6, -3.9))):
            with self.subTest(land=land):
                self.feed((1.4, -3.8), (-0.1, -2.5), land)
                g.flight.launch(g.ai, "smash", Vec3(*start), PH.solve_shot("smash", start, land, 85.0))
                self.assertTrue(self.run_until_played())

    def test_partner_returns_to_a_sensible_place(self):
        """While we attack, one is at the net and one behind; the partner fills what the human leaves open."""
        g = self.g
        for human in ((0.3, -2.0), (0.2, -5.0)):
            self.feed(human, (0.0, -3.5), (0.0, -5.0))
            brain = g.brains["P"]
            brain.form, brain.front = "attack", None
            y = brain.target_pos(g.mate).y
            self.assertTrue(y < -3.8 if human[1] > -3 else y > -2.6, (human, y))

