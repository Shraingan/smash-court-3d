"""Championship hall: violet court mat, stands and LED boards, animated crowd, officials."""
from panda3d.core import BitMask32

from . import court as _court
from . import architecture as _arch
from . import crowd as _crowd
from . import officials as _officials

COURT_MARGIN = _court.COURT_MARGIN
MAT_W = _court.MAT_W
MAT_L = _court.MAT_L
NET_COLS = _court.NET_COLS
NET_ROWS = _court.NET_ROWS

court_texture = _court.court_texture
floor_texture = _court.floor_texture
net_texture = _court.net_texture
grad_texture = _court.grad_texture
SUN_MASK = BitMask32.bit(2)     # camera bit of the shadow-casting light (first_person.py uses the same one)


class Arena:
    def __init__(self, parent, font=None):
        self.root = parent.attachNewNode("arena")
        self.font = font
        self.crowd_groups = []
        _court.build_floor(self.root, self.font)
        _court.build_net(self)
        self.hall = self.root.attachNewNode("hall")        # everything around the court
        self._arch = _arch.build_architecture(self.hall, self.font)
        self._crowd = _crowd.CrowdManager(self.hall, _arch.LOWER_STANDS, _arch.UPPER_STANDS)
        self.crowd_groups = self._crowd.crowd_groups
        # The key light sits above the roof: without this the roof, the cube and the light rows shade the whole court
        # and nobody casts a shadow. Seats and spectators stay out of the shadow pass as well (cheaper).
        for sun in parent.findAllMatches("**/+DirectionalLight"):
            sun.node().setCameraMask(SUN_MASK)
        for part in self.hall.getChildren():
            part.hide(SUN_MASK)
        self._officials = _officials.build_officials(self.hall, self.font)
        self.umpire = self._officials.get("umpire_head")

    def net_hit(self, x, strength=1.0):
        self.ripples.append([x, strength, 0.0])

    def net_flash(self, x, color):
        self.flash_t = 0.35
        self.flash_x = x
        self.flash_col = color
        self.flash.setPos(x, 0, _court._net_top(x) - 0.02)
        self.flash.show()

    def set_dim(self, scale):
        """Darken the hall and the crowd (first person: shuttle and players must stand out)."""
        if scale is None:
            self.hall.clearColorScale()
            self._arch["root"].clearColorScale()
        else:
            self.hall.setColorScale(*scale)
            self._arch["root"].setColorScale(1.5, 1.5, 1.5, 1)      # the building keeps more light than the crowd

    def update(self, dt):
        _court.update_net(self, dt)
        _arch.update_architecture(self._arch, dt)
        _officials.update_officials(self._officials, dt)

    def crowd_bounce(self, t, excite):
        self._crowd.update(t, excite)
