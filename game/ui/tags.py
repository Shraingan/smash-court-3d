"""UI part: floating shot tags, pop-ups and the point banner."""
from panda3d.core import TransparencyAttrib
from .textures import FS, _textures
from .theme import (
    BLUE, BLUE_D, INK, RED, RED_D, SK, WHITE, _bright, _c4, _clamp, _lerp, _lerpc, _on, _team,
    _vivid, ease_in_cubic, ease_in_out, ease_out_back, ease_out_cubic)
from .widgets import Slice9, _hgrad, _skew, _vgrad


class TagPart:
    # ---- floating tags beside athletes
    def shot_tag(self, text, pos, color=(1, 1, 1, 1), heavy=False, side='right', duration=0.85, tag_key=None):
        """Compact floating tag beside an athlete (pos in aspect2d coordinates).

        White slanted chip with a colour flag on the athlete side and ink text; heavy tags are a
        solid colour block with white text and a hard ink drop shadow."""
        fx = self.L['fx']
        if tag_key is not None:
            prev = self._tags.get(tag_key)
            if prev is not None:
                pn, pbase = prev
                if not pn.isEmpty():
                    pbase[0] += 0.10 if heavy else 0.085
        color = _c4(color)
        vc = _vivid(color, heavy)
        n = fx.a['c'].attachNewNode('shot_tag')
        n.setTransparency(TransparencyAttrib.MAlpha)
        sc = 0.042 if heavy else 0.031
        tw = self._tw(text, sc)
        flag = 0.020 if heavy else 0.013
        padx = 0.026 if heavy else 0.018
        w = tw + padx * 2 + flag
        hh = sc * 0.62 + (0.016 if heavy else 0.010)
        if side == 'left':
            x0, x1 = -w, 0.0
        elif side == 'right':
            x0, x1 = 0.0, w
        else:
            x0, x1 = -w * 0.5, w * 0.5
        body = n.attachNewNode('body')
        sk = _skew(body, SK, 0, 0)
        T = _textures()
        if heavy:
            self._rect(sk, x0 + 0.014, -hh - 0.016, x1 + 0.014, hh - 0.016, (0.0, 0.01, 0.03, 0.55), c=0.0)
            self._rect(sk, x0, -hh, x1, hh, _vgrad(_bright(vc, 1.06), _lerpc(vc, INK, 0.18)), c=0.004)
            fc = WHITE if _on(vc) == WHITE else INK
            if side == 'left':
                self._rect(sk, x1 - flag, -hh, x1, hh, INK, c=0.0)
                self._rect(sk, x1 - flag - 0.008, -hh, x1 - flag - 0.004, hh, fc, c=0.0)
            else:
                self._rect(sk, x0, -hh, x0 + flag, hh, INK, c=0.0)
                self._rect(sk, x0 + flag + 0.004, -hh, x0 + flag + 0.008, hh, fc, c=0.0)
            fg = _on(vc)
            shine = Slice9(sk, T['sharp'], FS)
        else:
            self._shadow(sk, x0, -hh, x1, hh, a=0.30, off=(0.006, -0.010), sp=0.024)
            self._rect(sk, x0, -hh, x1, hh, _vgrad(WHITE, (0.94, 0.945, 0.955, 1)), c=0.004)
            if side == 'left':
                self._rect(sk, x1 - flag, -hh, x1, hh, vc, c=0.0)
            else:
                self._rect(sk, x0, -hh, x0 + flag, hh, vc, c=0.0)
            fg = INK
            shine = None
        if side == 'left':
            tx = x0 + padx + tw * 0.5
        else:
            tx = x0 + flag + padx + tw * 0.5
        self._text(body, text, tx, 0, sc, fg=fg, align='center', center=True, italic=SK * 0.55 if heavy else 0.0)
        px, py = float(pos[0]), float(pos[1])
        n.setPos(px, 0, py)
        base_z = [py]
        if tag_key is not None:
            self._tags[tag_key] = (n, base_z)
        dur = max(0.35, float(duration))
        rise = 0.07 if heavy else 0.05
        slide = 0.05 if side == 'right' else (-0.05 if side == 'left' else 0.0)

        def f(t):
            tt = t * dur
            k_in = _clamp(tt / (0.14 if heavy else 0.11))
            e_in = ease_out_back(k_in, 2.2 if heavy else 1.4)
            sx = _lerp(0.3, 1.0, e_in) if k_in < 1 else 1.0
            n.setScale(sx, 1, _lerp(0.7, 1.0, ease_out_cubic(k_in)) if k_in < 1 else 1.0)
            n.setX(px + slide * (1.0 - ease_out_cubic(k_in)))
            n.setZ(base_z[0] + rise * ease_out_cubic(t))
            fade = _clamp((1.0 - t) / 0.30)
            n.setAlphaScale(_clamp(k_in * 2.2) * fade)
            if shine is not None:
                ks = _clamp((tt - 0.10) / 0.40)
                if 0 < ks < 1:
                    shine.np.show()
                    bw = 0.06
                    u = _lerp(x0 - bw, x1, ease_in_out(ks))
                    a0, a1 = max(x0, u), min(x1, u + bw)
                    if a1 > a0 + 0.002:
                        shine.set(a0, -hh, a1, hh, 0.0, _hgrad((1, 1, 1, 0.0), (1, 1, 1, 0.45)))
                    else:
                        shine.np.hide()
                else:
                    shine.np.hide()

        def done():
            if tag_key is not None:
                cur = self._tags.get(tag_key)
                if cur is not None and cur[0] is n:
                    del self._tags[tag_key]
            n.removeNode()

        self._anim(dur, f, ease=None, done=done, owner='fx', node=n)

    def popup_at(self, text, pos, color=(1, 1, 1, 1), size='m', side='right', duration=None, tag_key=None):
        """Tag near a screen position. size: 's' / 'm' (white chip) or 'l' (heavy colour block)."""
        heavy = str(size).lower() in ('l', 'large', 'heavy', 'xl')
        if duration is None:
            duration = 1.0 if heavy else 0.85
        self.shot_tag(text, pos, color=color, heavy=heavy, side=side, duration=duration, tag_key=tag_key)

    def popup(self, text, color=(1, 1, 1, 1), scale=0.09, duration=0.9, pos=(0, 0.25)):
        """Big centred call-out (slanted colour block, white italic text)."""
        self.log.append(('popup', (text, color)))
        fx = self.L['fx']
        n = fx.a['c'].attachNewNode('popup')
        n.setTransparency(TransparencyAttrib.MAlpha)
        n.setPos(pos[0], 0, pos[1])
        color = _c4(color)
        vc = _vivid(color, True)
        scale = float(scale)
        w = self._tw(text, scale) + scale * 1.2
        hh = scale * 0.85
        sk = _skew(n, SK, 0, 0)
        self._rect(sk, -w * 0.5 + 0.016, -hh - 0.018, w * 0.5 + 0.016, hh - 0.018, (0.0, 0.01, 0.03, 0.45), c=0.0)
        self._rect(sk, -w * 0.5, -hh, w * 0.5, hh, _vgrad(_bright(vc, 1.06), _lerpc(vc, INK, 0.15)), c=0.006)
        self._rect(sk, -w * 0.5, -hh, -w * 0.5 + scale * 0.22, hh, INK, c=0.0)
        self._text(n, text, scale * 0.11, 0, scale, fg=_on(vc), align='center', center=True, italic=SK * 0.6)
        dur = max(0.3, float(duration))
        y0 = pos[1]

        def f(t):
            tt = t * dur
            k_in = _clamp(tt / 0.16)
            n.setScale(_lerp(1.5, 1.0, ease_out_back(k_in, 2.2)) if k_in < 1 else 1.0)
            n.setZ(y0 + 0.06 * ease_out_cubic(t))
            fade = _clamp((1.0 - t) / 0.35)
            n.setAlphaScale(_clamp(k_in * 1.6) * fade)

        self._anim(dur, f, ease=None, done=n.removeNode, owner='fx', node=n)

    # ---- point banner: slanted poster strip
    def banner(self, title, subtitle='', color=(1, 0.85, 0.2, 1), duration=1.6):
        self.log.append(('banner', (title, subtitle)))
        fx = self.L['fx']
        if self._banner is not None:
            old, old_anim = self._banner, self._banner_anim
            if old_anim is not None:
                old_anim.dead = True
            if not old.isEmpty():
                a0 = old.getColorScale()[3]
                self._anim(0.15, lambda t: old.setAlphaScale(a0 * (1 - t)), done=old.removeNode, owner='fx',
                           node=old)
        color = _c4(color)
        team = _team(color)
        col, dcol = {'P': (RED, RED_D), 'A': (BLUE, BLUE_D), 'N': (INK, (0.0, 0.0, 0.02, 1))}[team]
        accent = {'P': INK, 'A': INK, 'N': RED}[team]
        tag = {'P': 'POINT  ·  P1', 'A': 'POINT  ·  CPU', 'N': 'GAME'}[team]
        n = fx.a['c'].attachNewNode('banner')
        n.setTransparency(TransparencyAttrib.MAlpha)
        n.setZ(0.60)          # top of the screen, over the far stands - keeps the court clear
        n.setScale(0.62)
        self._banner = n
        T = _textures()
        ts = 0.112
        tw = self._tw(title, ts)
        bw = max(tw + 0.42, 1.0)
        sw = self._tw(subtitle, 0.040) + 0.20 if subtitle else 0.0
        bh0, bh1 = -0.010, 0.150
        # main colour block (slides in from the left)
        blk = n.attachNewNode('blk')
        bsk = _skew(blk, SK, 0, 0)
        self._rect(bsk, -bw * 0.5 + 0.022, bh0 - 0.022, bw * 0.5 + 0.022, bh1 - 0.022, (0.0, 0.01, 0.03, 0.40), c=0.0)
        self._rect(bsk, -bw * 0.5, bh0, bw * 0.5, bh1, _vgrad(_bright(col, 1.07), _lerpc(col, dcol, 0.45)), c=0.004)
        self._rect(bsk, -bw * 0.5, bh0, -bw * 0.5 + 0.030, bh1, accent, c=0.0)
        self._rect(bsk, -bw * 0.5 + 0.040, bh0, -bw * 0.5 + 0.048, bh1, (1, 1, 1, 0.85), c=0.0)
        self._rect(bsk, bw * 0.5 - 0.20, bh1 - 0.010, bw * 0.5, bh1 - 0.004, (1, 1, 1, 0.35), c=0.0)
        shine = Slice9(bsk, T['sharp'], FS)
        # tag chip on top-left of the block
        chip_n, _cw = self._chip(blk, -bw * 0.5 + 0.075, bh1 + 0.020, tag, accent if team != 'N' else RED,
                                 scale=0.020)
        cont = blk.attachNewNode('content')
        self._text(cont, title, 0.03, (bh0 + bh1) * 0.5, ts, fg=WHITE, align='center', center=True, italic=SK * 0.8)
        # subtitle strip (slides in from the right)
        strip = n.attachNewNode('strip')
        if subtitle:
            ssk = _skew(strip, SK, 0, 0)
            sx0 = -sw * 0.5 + 0.12
            sz0, sz1 = -0.082, -0.010
            self._rect(ssk, sx0 + 0.016, sz0 - 0.016, sx0 + sw + 0.016, sz1 - 0.016, (0.0, 0.01, 0.03, 0.32), c=0.0)
            self._rect(ssk, sx0, sz0, sx0 + sw, sz1, WHITE, c=0.004)
            self._rect(ssk, sx0 + sw - 0.018, sz0, sx0 + sw, sz1, col, c=0.0)
            self._text(strip, subtitle, sx0 + (sw - 0.018) * 0.5 + SK * -0.046, (sz0 + sz1) * 0.5, 0.040, fg=INK,
                       align='center', center=True)
            # thin accent stripes
            self._rect(ssk, sx0 + sw + 0.03, sz0, sx0 + sw + 0.10, sz0 + 0.010, accent if team != 'N' else RED, c=0.0)
        dur = max(0.6, float(duration))

        def f(t):
            tt = t * dur
            kin = _clamp(tt / 0.30)
            e = ease_out_back(kin, 1.3)
            blk.setX(-2.6 * (1 - e))
            blk.setSx(_lerp(1.35, 1.0, ease_out_cubic(kin)))
            ks = _clamp((tt - 0.08) / 0.30)
            strip.setX(2.6 * (1 - ease_out_back(ks, 1.2)))
            kc = ease_out_cubic(_clamp((tt - 0.12) / 0.25))
            cont.setX(0.20 * (1 - kc))
            cont.setAlphaScale(kc)
            chip_n.setAlphaScale(kc)
            ksh = _clamp((tt - 0.30) / 0.45)
            if 0 < ksh < 1:
                shine.np.show()
                sbw = 0.18
                u = _lerp(-bw * 0.5 - sbw, bw * 0.5, ease_in_out(ksh))
                a0, a1 = max(-bw * 0.5, u), min(bw * 0.5, u + sbw)
                if a1 > a0 + 0.002:
                    shine.set(a0, bh0, a1, bh1, 0.0, _hgrad((1, 1, 1, 0.0), (1, 1, 1, 0.30)))
                else:
                    shine.np.hide()
            else:
                shine.np.hide()
            ko = _clamp((tt - (dur - 0.32)) / 0.32)
            if ko > 0:
                eo = ease_in_cubic(ko)
                blk.setX(blk.getX() + 0.9 * eo)
                strip.setX(strip.getX() - 0.9 * eo)
            n.setAlphaScale(1.0 - ko)

        def done():
            if self._banner is n:
                self._banner = None
            n.removeNode()
        self._banner_anim = self._anim(dur, f, ease=None, done=done, owner='fx', node=n)
