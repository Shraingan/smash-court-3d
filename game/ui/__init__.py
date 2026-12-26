"""User interface for 极速羽球 3D (SMASH COURT): a sports-poster menu and, in the match, one family of
broadcast graphics (flat navy panels, white data cells, red / blue team accents, a single gold highlight).

Pure Panda3D / DirectGUI.  Every card, slanted block and icon is generated at runtime
(PNMImage textures, cached per process) and drawn as small dynamic quads, so nothing needs image
files and edges stay crisp at any resolution:

  * 'sharp'  - rounded-rect alpha mask with a 1px anti-aliased edge and a tiny corner radius.  Drawn
               as a 9-slice quad it gives razor edges; drawn inside a *sheared* node it becomes the
               house-style slanted ("斜切") block with anti-aliased diagonal edges, no MSAA needed.
  * 'soft'   - radial falloff for drop shadows / glows.
  * 'shuttle'- shuttlecock icon.

The match graphics are flat: untextured Box / Poly shapes laid out in 1080p design pixels inside a _px
node, static parts merged by _bake, reveals and digit rolls masked with scissor rectangles (_clip).

Layering: everything lives under one root in aspect2d with an explicit 'unsorted' cull bin so draw
order == scene-graph order.  Each screen (menu / hud / fx / pause / end) is a layer with its own
anchor nodes (tl, tc, tr, l, c, r, bl, bc, br) re-placed from base.a2dLeft/Right/Top/Bottom whenever
they change, so the UI follows window resizes and any aspect ratio.

Modules: theme (palette, texts), textures, widgets, base (layers + helpers) and one part per screen or
graphic (menu, scorebug, lower, hud, minimap, tags, overlays).  UI below is the only class the rest of the game talks to.
"""
from .base import UIBase
from .hud import HudPart
from .lower import LowerPart
from .menu import MenuPart
from .minimap import MinimapPart
from .overlays import OverlayPart
from .scorebug import ScoreBugPart
from .tags import TagPart
from .textures import load_font

__all__ = ["UI", "load_font"]


class UI(MenuPart, HudPart, ScoreBugPart, LowerPart, MinimapPart, TagPart, OverlayPart, UIBase):
    pass
