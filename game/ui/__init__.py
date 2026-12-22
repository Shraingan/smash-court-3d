"""User interface for 极速羽球 3D (SMASH COURT) -- bright sports-poster style.

Pure Panda3D / DirectGUI.  Every card, slanted block, stripe and icon is generated at runtime
(PNMImage textures, cached per process) and drawn as small dynamic quads, so nothing needs image
files and edges stay crisp at any resolution:

  * 'sharp'  - rounded-rect alpha mask with a 1px anti-aliased edge and a tiny corner radius.  Drawn
               as a 9-slice quad it gives razor edges; drawn inside a *sheared* node it becomes the
               house-style slanted ("斜切") block with anti-aliased diagonal edges, no MSAA needed.
  * 'soft'   - radial falloff for drop shadows / glows.
  * 'stripe' - tileable 45deg stripes, scrolled through stamina fills.
  * 'shuttle'- shuttlecock icon.

Text is never drawn sheared except headline numbers / titles, which are put in a sheared node to
get a fake italic.

Layering: everything lives under one root in aspect2d with an explicit 'unsorted' cull bin so draw
order == scene-graph order.  Each screen (menu / hud / fx / pause / end) is a layer with its own
anchor nodes (tl, tc, tr, l, c, r, bl, bc, br) re-placed from base.a2dLeft/Right/Top/Bottom whenever
they change, so the UI follows window resizes and any aspect ratio.

Modules: theme (palette, texts), textures, widgets, base (layers + helpers) and one part per screen
(menu, hud, minimap, tags, overlays).  UI below is the only class the rest of the game talks to.
"""
from .base import UIBase
from .hud import HudPart
from .menu import MenuPart
from .minimap import MinimapPart
from .overlays import OverlayPart
from .tags import TagPart
from .textures import load_font

__all__ = ["UI", "load_font"]


class UI(MenuPart, HudPart, MinimapPart, TagPart, OverlayPart, UIBase):
    pass
