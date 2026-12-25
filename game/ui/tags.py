"""UI part: floating shot tags and pop-ups."""
from panda3d.core import TransparencyAttrib
from .theme import (
    NAVY, NAVY_D, WHITE, _alpha, _bright, _c4, _clamp, _lerpc, _on, _vivid, ease_out_cubic)
from .widgets import Box, _vgrad


class TagPart:
    # ---- floating tags beside athletes
    def shot_tag(self, text, pos, color=(1, 1, 1, 1), heavy=False, side='right', duration=0.85, tag_key=None):
        """Compact floating tag beside an athlete (pos in aspect2d coordinates).

        Navy chip with a colour edge on the athlete side; heavy tags are a solid colour block."""
        fx = self.L['fx']
        if tag_key is not None:
            prev = self._tags.get(tag_key)
            if prev is not None:
                pn, pbase = prev
                if not pn.isEmpty():
                    pbase[0] += 0.085 if heavy else 0.065
        col = _vivid(_c4(color), heavy)
        n = self._px(fx.a['c'], 'shot_tag')
        ts, hh, pad, bar = (24, 21, 20, 0) if heavy else (17, 15, 13, 5)
        w = self._tw(text, ts) + pad * 2 + bar
        x0 = {'left': -w, 'right': 0.0}.get(side, -w * 0.5)
        body = n.attachNewNode('body')
        lx = x0 + pad
        if heavy:
            Box(body, x0, -hh, x0 + w, hh, _vgrad(_bright(col, 1.08), _lerpc(col, NAVY_D, 0.30)))
            Box(body, x0, -hh, x0 + w, -hh + 3, _on(col))
        else:
            Box(body, x0, -hh, x0 + w, hh, _alpha(NAVY, 0.93))
            bx = x0 + w - bar if side == 'left' else x0
            Box(body, bx, -hh, bx + bar, hh, col)
            lx += 0 if side == 'left' else bar
        self._label(body, text, lx, 0, ts, _on(col) if heavy else WHITE)
        self._bake(body)
        px, py = float(pos[0]), float(pos[1])
        n.setPos(px, 0, py)
        base_z = [py]
        if tag_key is not None:
            self._tags[tag_key] = (n, base_z)
        dur = max(0.35, float(duration))
        rise = 0.07 if heavy else 0.05

        def f(t):                           # opens away from the athlete, drifts up, fades
            k = ease_out_cubic(t * dur / 0.18)
            if side == 'left':
                self._clip(body, -w * k, -hh, 0, hh)
            elif side == 'right':
                self._clip(body, 0, -hh, w * k, hh)
            else:
                self._clip(body, -w * 0.5 * k, -hh, w * 0.5 * k, hh)
            n.setZ(base_z[0] + rise * ease_out_cubic(t))
            n.setAlphaScale(_clamp((1.0 - t) / 0.30))

        def done():
            if tag_key is not None:
                cur = self._tags.get(tag_key)
                if cur is not None and cur[0] is n:
                    del self._tags[tag_key]
            n.removeNode()

        self._anim(dur, f, ease=None, done=done, owner='fx', node=n)

    def popup_at(self, text, pos, color=(1, 1, 1, 1), size='m', side='right', duration=None, tag_key=None):
        """Tag near a screen position. size: 's' / 'm' (navy chip) or 'l' (heavy colour block)."""
        heavy = str(size).lower() in ('l', 'large', 'heavy', 'xl')
        if duration is None:
            duration = 1.0 if heavy else 0.85
        self.shot_tag(text, pos, color=color, heavy=heavy, side=side, duration=duration, tag_key=tag_key)

    def popup(self, text, color=(1, 1, 1, 1), scale=0.09, duration=0.9, pos=(0, 0.25)):
        """Big centred call-out."""
        self.log.append(('popup', (text, color)))
        col = _vivid(_c4(color), True)
        n = self.L['fx'].a['c'].attachNewNode('popup')
        n.setTransparency(TransparencyAttrib.MAlpha)
        n.setPos(pos[0], 0, pos[1])
        scale = float(scale)
        w, hh = self._tw(text, scale) * 0.5 + scale * 0.6, scale * 0.8
        Box(n, -w, -hh, w, hh, _vgrad(_bright(col, 1.08), _lerpc(col, NAVY_D, 0.30)))
        self._label(n, text, 0, 0, scale, _on(col), 'center')
        self._bake(n)
        dur = max(0.3, float(duration))

        def f(t):
            k = ease_out_cubic(t * dur / 0.22)
            self._clip(n, -w * k, -hh, w * k, hh)
            n.setAlphaScale(_clamp((1.0 - t) / 0.35))

        self._anim(dur, f, ease=None, done=n.removeNode, owner='fx', node=n)
