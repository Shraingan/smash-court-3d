"""Keyboard: bindings, held keys, and the direction taps that steer the shuttle."""
from panda3d.core import ModifierButtons

from .config import AIM_WINDOW


class Controls:
    def __init__(self, game):
        self.g = game
        self.taps = []                 # (time, dx, dy) of recent direction taps
        self._bind()

    def _bind(self):
        g = self.g
        # without this, holding Shift (sprint) turns "j" into "shift-j" and swings are lost
        if g.mouseWatcherNode is not None:
            g.mouseWatcherNode.setModifierButtons(ModifierButtons())
        for bt in (g.buttonThrowers or []):
            bt.node().setModifierButtons(ModifierButtons())
        for name, dx, dy in (("a", -1, 0), ("arrow_left", -1, 0), ("d", 1, 0), ("arrow_right", 1, 0),
                             ("w", 0, 1), ("arrow_up", 0, 1), ("s", 0, -1), ("arrow_down", 0, -1)):
            g.accept(name, self._tap, [dx, dy])
        for name, kind in (("j", "clear"), ("k", "smash"), ("l", "drop"), ("i", "drive")):
            g.accept(name, g.on_shot, [kind])
        g.accept("k-up", g.hitting.release_charge)
        g.accept("space", g.on_jump)
        for name in ("lcontrol", "rcontrol", "control"):
            g.accept(name, g.on_dive)
        g.accept("h", g.toggle_hint)
        g.accept("v", g.toggle_view)
        g.accept("m", g.toggle_mode)
        g.accept("f1", g.ui.toggle_controls)
        g.accept("escape", g.on_escape)
        g.accept("f11", g.toggle_fullscreen)

    def down(self, *buttons):
        mw = self.g.mouseWatcherNode
        return mw is not None and any(mw.isButtonDown(b) for b in buttons)

    # ---------------------------------------------------------------- aiming
    def _tap(self, dx, dy):
        g = self.g
        self.taps = [t for t in self.taps if g.real_time - t[0] < 1.0] + [(g.real_time, dx, dy)]
        for action in (g.player.pending, g.player.intent, g.player.dive):
            if action is not None:
                if dx:
                    action["aim"][0] = dx
                if dy:
                    action["aim"][1] = dy

    def initial_aim(self):
        """Directions tapped just before the shot key still count."""
        aim = [0, 0]
        for (t, dx, dy) in self.taps:
            if self.g.real_time - t <= AIM_WINDOW:
                aim[0] = dx or aim[0]
                aim[1] = dy or aim[1]
        return aim
