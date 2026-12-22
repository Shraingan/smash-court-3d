"""Procedurally generated sound effects for the badminton game.

Everything is synthesised with the Python standard library only (no numpy,
no downloaded assets), written once as 22050 Hz / mono / 16-bit WAV files
into a cache directory, and then loaded through Panda3D's loader.

Public API:
    snd = Sound(base.loader, cache_dir)
    snd.play(name, volume=1.0, rate=1.0)
    snd.set_master(v)
    snd.start_ambient() / snd.stop_ambient()
"""

import math
import os
import random
import struct
import wave
from array import array

VERSION = 1
SR = 22050
TWO_PI = 2.0 * math.pi

# Sounds that may overlap quickly get several loaded instances (round robin).
POOLED = {"hit": 3, "hit_light": 3, "land": 2, "squeak": 2}
AMBIENT_VOLUME = 0.55     # relative playback volume of the ambient loop


# ---------------------------------------------------------------------------
# DSP helpers (pure python, written for speed with local bindings)
# ---------------------------------------------------------------------------

def _n(dur):
    return int(dur * SR)


def _zeros(n):
    return [0.0] * n


def _noise(n, rng):
    r = rng.random
    return [r() * 2.0 - 1.0 for _ in range(n)]


def _lowpass(x, fc):
    a = 1.0 - math.exp(-TWO_PI * fc / SR)
    y = 0.0
    out = [0.0] * len(x)
    for i, v in enumerate(x):
        y += a * (v - y)
        out[i] = y
    return out


def _highpass(x, fc):
    a = 1.0 - math.exp(-TWO_PI * fc / SR)
    y = 0.0
    out = [0.0] * len(x)
    for i, v in enumerate(x):
        y += a * (v - y)
        out[i] = v - y
    return out


def _bandpass(x, f, q):
    """RBJ biquad band-pass (0 dB peak gain)."""
    w0 = TWO_PI * f / SR
    alpha = math.sin(w0) / (2.0 * q)
    a0 = 1.0 + alpha
    b0 = alpha / a0
    b2 = -alpha / a0
    a1 = -2.0 * math.cos(w0) / a0
    a2 = (1.0 - alpha) / a0
    x1 = x2 = y1 = y2 = 0.0
    out = [0.0] * len(x)
    for i, v in enumerate(x):
        y = b0 * v + b2 * x2 - a1 * y1 - a2 * y2
        x2 = x1
        x1 = v
        y2 = y1
        y1 = y
        out[i] = y
    return out


def _decay(n, tau, attack=0.0):
    """Exponential decay envelope with optional linear attack (seconds)."""
    k = math.exp(-1.0 / (tau * SR))
    out = [0.0] * n
    na = int(attack * SR)
    e = 1.0
    for i in range(n):
        if i < na:
            out[i] = i / na
        else:
            out[i] = e
            e *= k
    return out


def _mul(a, b, g=1.0):
    return [x * y * g for x, y in zip(a, b)]


def _add(dst, src, gain=1.0, offset=0):
    end = min(len(dst), offset + len(src))
    for i in range(offset, end):
        dst[i] += src[i - offset] * gain
    return dst


def _tone(n, f0, tau, f1=None, phase=0.0, attack=0.0005):
    """Decaying sine; optional exponential pitch glide f0 -> f1."""
    sin = math.sin
    out = [0.0] * n
    k = math.exp(-1.0 / (tau * SR))
    if f1 is None:
        f1 = f0
    ratio = (f1 / f0) ** (1.0 / max(1, n))
    w = TWO_PI * f0 / SR
    ph = phase
    e = 1.0
    na = max(1, int(attack * SR))
    for i in range(n):
        g = e if i >= na else e * i / na
        out[i] = sin(ph) * g
        ph += w
        w *= ratio
        e *= k
    return out


def _finalize(x, peak_db=-3.0, fade_in=0.001, fade_out=0.006):
    n = len(x)
    m = sum(x) / max(1, n)          # remove DC before fading so ends hit 0
    x = [v - m for v in x]
    fi = max(1, int(fade_in * SR))
    fo = max(1, int(fade_out * SR))
    for i in range(min(fi, n)):
        x[i] *= i / fi
    for i in range(min(fo, n)):
        x[n - 1 - i] *= i / fo
    return _to_pcm(x, peak_db, dc=False)


def _to_pcm(x, peak_db, dc=True):
    m = sum(x) / max(1, len(x)) if dc else 0.0
    peak = max(1e-9, max(abs(v - m) for v in x))
    g = 32767.0 * (10.0 ** (peak_db / 20.0)) / peak
    return array("h", [int(round((v - m) * g)) for v in x])


def _write_wav(path, pcm):
    tmp = path + ".tmp"
    w = wave.open(tmp, "wb")
    try:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        if struct.pack("=h", 1) != struct.pack("<h", 1):
            pcm = array("h", pcm)
            pcm.byteswap()
        w.writeframes(pcm.tobytes())
    finally:
        w.close()
    os.replace(tmp, path)


# ---------------------------------------------------------------------------
# Crowd voice synthesis: formant wavetables played at varying pitch
# ---------------------------------------------------------------------------

_TABLE = 1024
_VRNG = random.Random(7)   # private RNG: never touch the global one
_MASK = _TABLE - 1
_VOWELS = {
    #       (F1, F2, F3) formants (Hz) with relative amplitudes
    "ah": ((750, 1.0), (1200, 0.55), (2600, 0.25)),
    "oh": ((480, 1.0), (850, 0.55), (2500, 0.15)),
    "eh": ((550, 1.0), (1800, 0.5), (2550, 0.25)),
    "oo": ((330, 1.0), (800, 0.35), (2300, 0.1)),
    "ee": ((300, 0.9), (2250, 0.45), (3000, 0.25)),
}


def _vowel_table(formants, rng, f0=200.0):
    sin = math.sin
    amps = []
    k = 1
    while k * f0 < 4200:
        f = k * f0
        a = 0.0
        for fc, g in formants:
            bw = 90.0 + fc * 0.12
            d = (f - fc) / bw
            a += g * math.exp(-d * d)
        amps.append((k, a / math.sqrt(k) + 0.02 / k, rng.random() * TWO_PI))
        k += 1
    tbl = [0.0] * _TABLE
    step = TWO_PI / _TABLE
    for k, a, ph in amps:
        if a < 0.004:
            continue
        w = step * k
        for j in range(_TABLE):
            tbl[j] += a * sin(w * j + ph)
    pk = max(abs(v) for v in tbl)
    return [v / pk for v in tbl]


def _voice(dst, table, start, n, f0, f1, amp, att, rel):
    """Mix one voice blip (pitch glide f0->f1) into dst at sample `start`."""
    end = min(len(dst), start + n)
    if end <= start:
        return
    step = f0 * _TABLE / SR
    dstep = (f1 - f0) * _TABLE / SR / n
    na = max(1, int(att * SR))
    nr = max(1, int(rel * SR))
    ia = amp / na
    ir = amp / nr
    ph = _VRNG.random() * _TABLE
    mask = _MASK
    tail = n - nr
    for i in range(end - start):
        if i < na:
            e = i * ia
        elif i > tail:
            e = (n - i) * ir
        else:
            e = amp
        dst[start + i] += table[int(ph) & mask] * e
        ph += step
        step += dstep


# ---------------------------------------------------------------------------
# Individual sound designs
# ---------------------------------------------------------------------------

def gen_hit_light(rng):
    n = _n(0.07)
    nz = _bandpass(_noise(n, rng), 3200, 1.0)
    x = _mul(nz, _decay(n, 0.009, 0.0008), 1.2)
    _add(x, _tone(n, 1800, 0.018), 0.45)
    _add(x, _tone(n, 3950, 0.010), 0.12)
    _add(x, _tone(n, 420, 0.012, 330), 0.25)
    return _finalize(x, fade_in=0.0008)


def gen_hit(rng):
    n = _n(0.11)
    raw = _noise(n, rng)
    nz = _bandpass(raw, 2300, 0.8)
    x = _mul(nz, _decay(n, 0.014, 0.0006), 1.4)
    hi = _highpass(raw, 4000)
    _add(x, _mul(hi, _decay(n, 0.004)), 0.35)
    _add(x, _tone(n, 1450, 0.030), 0.40)
    _add(x, _tone(n, 2930, 0.020), 0.18)
    _add(x, _tone(n, 260, 0.028, 170), 0.55)
    return _finalize(x, fade_in=0.0006, fade_out=0.010)


def gen_smash(rng):
    n = _n(0.18)
    raw = _noise(n, rng)
    crack = _mul(_highpass(raw, 2500), _decay(n, 0.006, 0.0003), 1.6)
    body = _mul(_bandpass(raw, 1500, 0.6), _decay(n, 0.030, 0.0005), 1.3)
    x = crack
    _add(x, body)
    _add(x, _tone(n, 160, 0.055, 85), 0.9)
    _add(x, _tone(n, 1100, 0.045), 0.35)
    _add(x, _tone(n, 2650, 0.030), 0.20)
    # gentle saturation for aggression without harshness
    t = math.tanh
    x = [t(v * 1.6) for v in x]
    x = _lowpass(x, 7500)
    return _finalize(x, fade_in=0.0004, fade_out=0.015)


def gen_serve(rng):
    n = _n(0.08)
    x = _tone(n, 900, 0.016)
    _add(x, _tone(n, 470, 0.022, 420), 0.7)
    nz = _bandpass(_noise(n, rng), 2000, 1.2)
    _add(x, _mul(nz, _decay(n, 0.006)), 0.6)
    return _finalize(x, fade_in=0.0008, fade_out=0.008)


def gen_net(rng):
    n = _n(0.15)
    nz = _lowpass(_lowpass(_noise(n, rng), 650), 650)
    x = _mul(nz, _decay(n, 0.040, 0.005), 3.0)
    _add(x, _tone(n, 130, 0.045, 95, attack=0.004), 0.5)
    return _finalize(x, fade_in=0.002, fade_out=0.020)


def gen_land(rng):
    n = _n(0.06)
    nz = _bandpass(_noise(n, rng), 4000, 1.4)
    x = _mul(nz, _decay(n, 0.005, 0.0004), 1.0)
    _add(x, _tone(n, 2500, 0.006), 0.5)
    _add(x, _tone(n, 700, 0.008), 0.25)
    return _finalize(x, fade_in=0.0005, fade_out=0.008)


def gen_whistle(rng):
    n = _n(0.45)
    sin = math.sin
    x = [0.0] * n
    breath = _bandpass(_noise(n, rng), 3000, 2.0)
    segs = ((0.0, 0.17), (0.23, 0.45))
    for t0, t1 in segs:
        i0, i1 = _n(t0), _n(t1)
        na, nr = _n(0.012), _n(0.025)
        ph = 0.0
        L = i1 - i0
        for i in range(L):
            t = i / SR
            trill = 0.5 + 0.5 * sin(TWO_PI * 31.0 * t)    # pea rattle
            f = 2980.0 + 90.0 * trill
            ph += TWO_PI * f / SR
            e = min(1.0, i / na, (L - i) / nr)
            am = 0.55 + 0.45 * trill
            v = sin(ph) + 0.12 * sin(2.0 * ph)
            x[i0 + i] += (v * am + breath[i0 + i] * 0.6) * e
    return _finalize(x, fade_in=0.002, fade_out=0.01)


def _applause(n, env, rng, density, f=1500.0):
    """Sparse random clap impulses shaping noise -> applause texture."""
    r = rng.random
    k = math.exp(-1.0 / (0.004 * SR))
    c = 0.0
    out = [0.0] * n
    for i in range(n):
        if r() < density * env[i]:
            c += 0.4 + r()
        c *= k
        out[i] = (r() * 2.0 - 1.0) * c
    return _bandpass(out, f, 0.7)


def gen_cheer(rng, tables):
    n = _n(2.2)
    env = [0.0] * n
    for i in range(n):
        t = i / SR
        if t < 0.35:
            u = t / 0.35
            e = u * u * (3 - 2 * u)
        elif t < 1.0:
            e = 1.0 + 0.08 * math.sin((t - 0.35) / 0.65 * math.pi)
        else:
            u = (t - 1.0) / 1.2
            e = (1.0 - u) ** 1.6
        env[i] = e
    roar = _highpass(_lowpass(_noise(n, rng), 2200), 250)
    x = _mul(roar, env, 0.55)
    _add(x, _applause(n, env, rng, 0.07), 1.3)
    names = ("ah", "oh", "eh", "oo", "ee", "ah", "oh")
    for _ in range(42):
        t0 = rng.uniform(0.02, 1.25)
        dur = rng.uniform(0.25, 0.7)
        f0 = rng.uniform(190, 420)
        f1 = f0 * rng.uniform(1.0, 1.35)     # rising "woo!"
        ei = env[min(n - 1, _n(t0 + dur * 0.5))]
        _voice(x, tables[rng.choice(names)], _n(t0), _n(dur), f0, f1,
               rng.uniform(0.05, 0.12) * (0.4 + ei), 0.06, dur * 0.5)
    x = _lowpass(x, 4500)
    return _finalize(x, fade_in=0.01, fade_out=0.05)


def gen_groan(rng, tables):
    n = _n(1.0)
    x = [0.0] * n
    for _ in range(12):
        t0 = rng.uniform(0.0, 0.08)
        dur = rng.uniform(0.6, 0.9)
        f0 = rng.uniform(165, 260)
        _voice(x, tables[rng.choice(("oh", "oh", "oo", "ah"))], _n(t0),
               _n(dur), f0, f0 * rng.uniform(0.62, 0.75),
               rng.uniform(0.12, 0.2), rng.uniform(0.07, 0.14), dur * 0.55)
    nz = _lowpass(_highpass(_noise(n, rng), 150), 700)
    env = _decay(n, 0.35, 0.1)
    _add(x, _mul(nz, env), 0.5)
    x = _lowpass(x, 2800)
    return _finalize(x, fade_in=0.01, fade_out=0.08)


def gen_ambient(rng, tables):
    loop = _n(6.0)
    xf = _n(1.0)
    n = loop + xf
    nz = _lowpass(_bandpass(_noise(n, rng), 480, 0.5), 1600)
    # slow random amplitude drift (control points every 0.25 s)
    step = _n(0.25)
    pts = [rng.uniform(0.65, 1.0) for _ in range(n // step + 2)]
    x = [0.0] * n
    for i in range(n):
        j = i // step
        u = (i - j * step) / step
        u = u * u * (3 - 2 * u)
        x[i] = nz[i] * (pts[j] + (pts[j + 1] - pts[j]) * u)
    names = ("ah", "eh", "oh", "ee", "oo")
    for _ in range(46):
        dur = rng.uniform(0.08, 0.28)
        t0 = rng.uniform(0.0, (n - _n(dur)) / SR)
        f0 = rng.uniform(100, 250)
        _voice(x, tables[rng.choice(names)], _n(t0), _n(dur), f0,
               f0 * rng.uniform(0.85, 1.15), rng.uniform(0.04, 0.1),
               0.025, dur * 0.4)
    # a few faint distant claps
    for _ in range(6):
        p = rng.randrange(0, n - 400)
        for i in range(300):
            x[p + i] += (rng.random() * 2 - 1) * 0.25 * math.exp(-i / 50.0)
    x = _lowpass(x, 2400)
    # seamless loop: equal-power crossfade of the tail into the head
    out = x[:loop]
    for i in range(xf):
        th = (math.pi * 0.5) * i / xf
        out[i] = x[i] * math.sin(th) + x[loop + i] * math.cos(th)
    return _to_pcm(out, -12.0)


def gen_squeak(rng):
    n = _n(0.12)
    sin = math.sin
    x = [0.0] * n
    f0, f1 = 1200.0, 2400.0
    ph = 0.0
    na, nr = _n(0.01), _n(0.03)
    for i in range(n):
        u = i / n
        f = f0 * (f1 / f0) ** u
        rough = 1.0 + 0.25 * sin(TWO_PI * 85.0 * i / SR + 1.3 * sin(i * 0.013))
        ph += TWO_PI * f / SR
        e = min(1.0, i / na, (n - i) / nr)
        x[i] = (sin(ph) + 0.4 * sin(2 * ph) + 0.2 * sin(3 * ph)) * e * rough
    x = _lowpass(x, 6000)
    return _finalize(x, fade_in=0.002, fade_out=0.01)


def gen_click(rng):
    n = _n(0.03)
    x = _tone(n, 2000, 0.004)
    _add(x, _tone(n, 1000, 0.007), 0.6)
    _add(x, _mul(_highpass(_noise(n, rng), 3000), _decay(n, 0.0015)), 0.4)
    return _finalize(x, fade_in=0.0005, fade_out=0.006)


def gen_hover(rng):
    n = _n(0.02)
    x = _tone(n, 3200, 0.003, attack=0.001)
    _add(x, _tone(n, 1600, 0.004, attack=0.001), 0.3)
    return _finalize(x, peak_db=-9.0, fade_in=0.001, fade_out=0.006)


def gen_error(rng):
    n = _n(0.25)
    sin = math.sin
    x = [0.0] * n
    for t0, t1, f in ((0.0, 0.11, 220.0), (0.13, 0.25, 175.0)):
        i0, i1 = _n(t0), _n(t1)
        L = i1 - i0
        na, nr = _n(0.006), _n(0.02)
        w = TWO_PI * f / SR
        for i in range(L):
            p = w * i
            v = (sin(p) + 0.5 * sin(2 * p) + 0.33 * sin(3 * p)
                 + 0.22 * sin(4 * p) + 0.15 * sin(5 * p))
            x[i0 + i] += v * min(1.0, i / na, (L - i) / nr)
    x = _lowpass(x, 1800)
    return _finalize(x, fade_in=0.002, fade_out=0.01)


def _bell(n, f, tau):
    x = _tone(n, f, tau, attack=0.002)
    _add(x, _tone(n, f * 2.0, tau * 0.6, attack=0.002), 0.25)
    _add(x, _tone(n, f * 2.76, tau * 0.35, attack=0.002), 0.12)
    return x


def gen_point(rng):
    n = _n(0.35)
    x = [0.0] * n
    _add(x, _bell(n, 1318.5, 0.14), 0.8)
    d = _n(0.07)
    _add(x, _bell(n - d, 1760.0, 0.16), 0.9, d)
    d2 = _n(0.12)
    _add(x, _bell(n - d2, 2637.0, 0.08), 0.25, d2)
    return _finalize(x, fade_in=0.001, fade_out=0.03)


def gen_lose(rng):
    n = _n(0.4)
    x = [0.0] * n
    for t0, f in ((0.0, 392.0), (0.17, 311.1)):
        d = _n(t0)
        m = n - d
        nt = _tone(m, f, 0.12, f * 0.985, attack=0.01)
        _add(nt, _tone(m, f * 2, 0.07, attack=0.01), 0.25)
        _add(x, nt, 1.0, d)
    x = _lowpass(x, 2500)
    return _finalize(x, fade_in=0.003, fade_out=0.04)


_SIMPLE = {
    "hit_light": gen_hit_light, "hit": gen_hit, "smash": gen_smash,
    "serve": gen_serve, "net": gen_net, "land": gen_land,
    "whistle": gen_whistle, "squeak": gen_squeak, "click": gen_click,
    "hover": gen_hover, "error": gen_error, "point": gen_point,
    "lose": gen_lose,
}
_CROWD = {"cheer": gen_cheer, "groan": gen_groan, "ambient": gen_ambient}
SOUND_NAMES = tuple(_SIMPLE) + tuple(_CROWD)


def wav_path(cache_dir, name):
    return os.path.join(cache_dir, "%s_v%d.wav" % (name, VERSION))


def generate_all(cache_dir, force=False):
    """Write any missing WAVs into cache_dir. Returns list of generated names."""
    os.makedirs(cache_dir, exist_ok=True)
    made = []
    tables = None
    for idx, name in enumerate(SOUND_NAMES):
        path = wav_path(cache_dir, name)
        if not force and os.path.exists(path):
            continue
        rng = random.Random(1000 + idx * 7919)
        _VRNG.seed(idx)
        if name in _CROWD:
            if tables is None:
                trng = random.Random(42)
                tables = {k: _vowel_table(v, trng) for k, v in _VOWELS.items()}
            pcm = _CROWD[name](rng, tables)
        else:
            pcm = _SIMPLE[name](rng)
        _write_wav(path, pcm)
        made.append(name)
    return made


# ---------------------------------------------------------------------------
# Runtime player
# ---------------------------------------------------------------------------

class Sound:
    def __init__(self, loader, cache_dir):
        self.master = 1.0
        self.enabled = False
        self._sounds = {}       # name -> list of AudioSound
        self._rr = {}
        self._ambient_on = False
        try:
            generate_all(cache_dir)
        except Exception as e:     # disk problems etc.
            print("[sound] generation failed:", e)
            return
        try:
            from panda3d.core import Filename
            for name in SOUND_NAMES:
                fn = Filename.fromOsSpecific(wav_path(cache_dir, name))
                inst = []
                for _ in range(POOLED.get(name, 1)):
                    s = loader.loadSfx(fn)
                    if s is not None:
                        inst.append(s)
                if inst:
                    self._sounds[name] = inst
                    self._rr[name] = 0
            amb = self._sounds.get("ambient")
            if amb:
                amb[0].setLoop(True)
            self.enabled = bool(self._sounds)
        except Exception as e:
            print("[sound] audio unavailable, running silent:", e)
            self._sounds = {}
            self.enabled = False

    def play(self, name, volume=1.0, rate=1.0):
        inst = self._sounds.get(name)
        if not inst:
            return
        try:
            i = self._rr[name]
            self._rr[name] = (i + 1) % len(inst)
            s = inst[i]
            s.stop()
            s.setVolume(max(0.0, min(1.0, volume * self.master)))
            s.setPlayRate(rate)
            s.play()
        except Exception:
            pass

    def set_master(self, v):
        self.master = max(0.0, min(1.0, float(v)))
        if self._ambient_on:
            self._apply_ambient_volume()

    def _apply_ambient_volume(self):
        amb = self._sounds.get("ambient")
        if amb:
            try:
                amb[0].setVolume(AMBIENT_VOLUME * self.master)
            except Exception:
                pass

    def start_ambient(self):
        amb = self._sounds.get("ambient")
        if not amb:
            return
        try:
            self._ambient_on = True
            s = amb[0]
            s.setLoop(True)
            self._apply_ambient_volume()
            from panda3d.core import AudioSound
            if s.status() != AudioSound.PLAYING:
                s.play()
        except Exception:
            pass

    def stop_ambient(self):
        self._ambient_on = False
        amb = self._sounds.get("ambient")
        if amb:
            try:
                amb[0].stop()
            except Exception:
                pass
