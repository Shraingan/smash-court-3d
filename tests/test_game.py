"""Headless checks.  Run from the project root:  python -m unittest discover -s tests -v"""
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


class World(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from game.app import Game
        cls.g = Game()
        clock = ClockObject.getGlobalClock()
        clock.setMode(ClockObject.MNonRealTime)
        clock.setFrameRate(60)
        cls.g.win.setActive(False)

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


if __name__ == "__main__":
    unittest.main()
