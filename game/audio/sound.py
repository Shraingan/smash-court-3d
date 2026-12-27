"""Sound effects of a badminton match.

Strokes and racket swings are built from real recordings (samples.py), everything else is synthesised.  It is done with
the Python standard library only (no numpy), written once as 32 kHz / mono / 16-bit WAV files into a cache directory, and then loaded through Panda3D's loader.

How the realism is made:
    * strokes are two or three recordings on top of each other, answered by the arena as on television;
    * other impacts are a burst of noise plus many heavily damped, inharmonic modes that die within a few
      milliseconds.  A steady sine would be heard as a beep, so nothing rings;
    * every impact carries the first echoes and the short tail of the hall;
    * the crowd is made of single claps and single voices, never of one looped texture;
    * everything heard often exists in several takes, picked at random and never twice in a row.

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
import threading
import wave
from array import array

from . import samples

VERSION = 12
SR = 32000
TWO_PI = 2.0 * math.pi

# takes of each sound
TAKES = {"hit": 5, "hit_light": 5, "smash": 4, "smash_heavy": 4, "power": 3, "serve": 2, "net": 2, "land": 2, "swing": 5, "swing_big": 4, "squeak": 6, "step": 5,
         "slide": 2, "cheer": 2, "applause": 2, "ooh": 2, "groan": 2}
VARY = 0.035              # natural sounds: random change of the playing speed
SWING_LEAD = 0.095        # s from the start of a swing sound to its loudest moment: just before the shuttle is hit
AMBIENT_VOLUME = 0.26     # relative playback volume of the ambient loop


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
    tmp = "%s.%d.tmp" % (path, os.getpid())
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
    try:
        os.replace(tmp, path)
    except PermissionError:                 # a second copy of the game has just written the same sound
        os.remove(tmp)
        if not os.path.exists(path):
            raise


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
    r = _VRNG.random
    ph = r() * _TABLE
    mask = _MASK
    tail = n - nr
    wob = drift = 0.0
    for i in range(end - start):
        if i < na:
            e = i * ia
        elif i > tail:
            e = (n - i) * ir
        else:
            e = amp
        if not i & 127:                    # nobody holds a pitch: it wanders and trembles
            drift = 0.86 * drift + 0.012 * (r() - 0.5)
            wob = step * (drift + 0.010 * (r() - 0.5))
        dst[start + i] += table[int(ph) & mask] * e
        ph += step + wob
        step += dstep


# ---------------------------------------------------------------------------
# Building blocks of real sounds
# ---------------------------------------------------------------------------

_ECHOES = ((0.0113, 0.30), (0.0171, 0.24), (0.0237, 0.26), (0.0319, 0.17), (0.0437, 0.15), (0.0593, 0.11), (0.0787, 0.08))


def _hall(x, rng, wet, tail=0.16, dark=2600.0):
    """Impact x as heard in the hall: first echoes from floor, walls and stands, then a short diffuse tail.
    Only for impacts: the tail starts at once with the energy of all of x.  Under a long sound (the crowd) that is a
    bang at the beginning, use _distant() there."""
    n = len(x)
    soft = _lowpass(x, dark)
    out = list(x)
    for t, g in _ECHOES:
        _add(out, soft, g * wet, _n(t * rng.uniform(0.94, 1.06)))
    d = _n(0.018)
    power = math.sqrt(sum(v * v for v in x) / SR) * 26.0
    haze = _dull(_highpass(_noise(n - d, rng), 220), dark * 0.8, 2)
    _add(out, _mul(haze, _decay(n - d, tail, 0.020), power), wet, d)
    return out


def _modes(n, rng, modes, detune=0.05, attack=0.0004):
    """Struck body: (frequency, decay time, level) for every mode, each take tuned a little differently."""
    x = _zeros(n)
    for f, tau, g in modes:
        _add(x, _tone(min(n, _n(tau * 9.0) + 1), f * rng.uniform(1.0 - detune, 1.0 + detune), tau,
                      phase=rng.random() * TWO_PI, attack=attack), g * rng.uniform(0.75, 1.25))
    return x


def _dull(x, fc, times=3):
    """Steep low-pass: takes away the hiss that a single filter leaves."""
    for _ in range(times):
        x = _lowpass(x, fc)
    return x


def _sweep(x, centre, q):
    """State-variable band-pass whose centre frequency follows centre(0..1)."""
    n = len(x)
    low = band = 0.0
    out = [0.0] * n
    f = 0.0
    for i, v in enumerate(x):
        if not i & 31:
            f = 2.0 * math.sin(math.pi * min(centre(i / n), SR / 7.0) / SR)
        low += f * band
        band += f * (v - low - band / q)
        out[i] = band / q
    return out


# ---------------------------------------------------------------------------
# Racket, shuttle, shoes
# ---------------------------------------------------------------------------

# Strokes and swings are real recordings (samples.py).  Here they only get what a microphone at a big match adds:
# two of them on top of each other for a full first 15 ms, a firm level, and the answer of the arena, which on
# television stays about 19 dB below the stroke for a fifth of a second.  Without it a hit sounds small and electronic.
_NEAR = ("hit_a", "hit_b")                              # recorded in a room, the most like a match
_CLOSE = ("hit_c", "hit_d", "hit_e", "hit_f")           # close to the racket, bright
_SWINGS = ("swing_a", "swing_b", "swing_c", "swing_d", "swing_e", "swing_f", "swing_g")


def _play(x, rate, n=None):
    """Recording x played faster or slower, as n samples."""
    m = int((len(x) - 1) / rate)
    out = _zeros(m if n is None else n)
    for i in range(min(m, len(out))):
        p = i * rate
        k = int(p)
        out[i] = x[k] + (x[k + 1] - x[k]) * (p - k)
    return out


def _arena(x, rng, level, tail, dark=3400.0):
    """The stroke x in the arena.  level: how far the reverberation starts below the stroke (dB), tail: its decay (s).
    It consists of hundreds of echoes of the stroke itself, sparse at first, then dense and ever duller."""
    n, sr = len(x), SR
    core = x[:_n(0.012)]
    m = len(core)
    for i in range(m // 2):
        core[m - 1 - i] *= i / (m // 2)
    early = bright = _highpass(_lowpass(core, 6500), 180)
    dull = _dull(core, dark, 2)
    top = max(sum(v * v for v in x[i:i + 32]) for i in range(0, _n(0.004), 32)) / 32.0
    count = 420
    g0 = 10.0 ** (level / 20.0) * math.sqrt(top * tail * 2.2 * sr / count)
    dull, bright = [[v / math.sqrt(sum(w * w for w in e) + 1e-12) for v in e] for e in (dull, bright)]      # equally loud
    out = list(x)
    for t, g in ((0.0085, 0.24), (0.0122, 0.20), (0.0187, 0.17), (0.0263, 0.12)):       # floor, umpire's chair, boards
        _add(out, early, g * rng.uniform(0.8, 1.2), _n(t * rng.uniform(0.92, 1.08)))
    for k in range(count):
        t = 0.014 + tail * 2.6 * (k + rng.random()) / count                 # evenly spread: piled up they are a second hit
        _add(out, dull if t > 0.05 else bright, g0 * math.exp(-t / tail) * rng.choice((-1.0, 1.0)) * rng.uniform(0.7, 1.3), _n(t))
    return out


def _snap(x, drive):
    """Limiter of the broadcast: rounds the tip off so that the stroke behind it is heard."""
    k = drive / max(abs(v) for v in x)
    t = math.tanh
    return [t(v * k) for v in x]


def _only_hit(x, until, fade=0.008):
    """What follows the stroke on the recording (rattles, a second touch) is taken away: the arena takes over there."""
    k, g = math.exp(-1.0 / (fade * SR)), 1.0
    for i in range(_n(until), len(x)):
        g *= k
        x[i] *= g
    return x


def _layers(n, rng, first, second, under=0.5, rate=1.0, body=0.0):
    """Two recordings hit at the same moment, plus the deep part of a full stroke."""
    x = _play(samples.take(first), rate * rng.uniform(0.97, 1.03), n)
    _add(x, _play(samples.take(second), rate * rng.uniform(0.94, 1.04)), under, _n(rng.uniform(0.0, 0.0012)))
    if body:
        _add(x, _dull(_play(samples.take("body"), rate * rng.uniform(0.92, 1.0)), 1300.0, 2), body)
    return _only_hit(_highpass(x, 90), 0.016)


def gen_hit(rng):
    """Clear, lift, drive."""
    n = _n(0.42)
    x = _layers(n, rng, rng.choice(_NEAR), rng.choice(_CLOSE), 0.50, body=0.60)
    return _finalize(_arena(_snap(x, 1.9), rng, -15.0, 0.13), -1.0, fade_in=0.0002, fade_out=0.12)


def gen_hit_light(rng):
    """Net shot, drop, block: the same strings, only touched."""
    n = _n(0.28)
    x = _layers(n, rng, rng.choice(_NEAR), rng.choice(_CLOSE), 0.35, 0.95, 0.35)
    return _finalize(_arena(_snap(_lowpass(x, 4800), 1.5), rng, -17.0, 0.10), -2.0, fade_in=0.0003, fade_out=0.08)


def gen_smash(rng):
    """Everything at once and hard into the limiter; the whole arena answers."""
    n = _n(0.70)
    x = _layers(n, rng, rng.choice(_NEAR), rng.choice(_CLOSE), 0.70, 0.96, 0.85)
    return _finalize(_arena(_snap(x, 2.0), rng, -13.0, 0.18, 3000.0), -1.2, fade_in=0.0002, fade_out=0.20)


def gen_serve(rng):
    n = _n(0.34)
    x = _layers(n, rng, rng.choice(_NEAR), rng.choice(_CLOSE), 0.40, 0.97, 0.5)
    return _finalize(_arena(_snap(_lowpass(x, 6000), 1.6), rng, -16.5, 0.12), -1.5, fade_in=0.0003, fade_out=0.10)


def gen_power(rng):
    """Lies under every smash: a full stroke at half speed, only its deep part.  That is the punch in the chest."""
    n = _n(0.45)
    x = _dull(_play(samples.take("body"), rng.uniform(0.50, 0.58), n), 900.0, 2)
    x = _zeros(_n(0.008)) + _snap(_only_hit(_highpass(x, 60), 0.055, 0.022), 3.6)         # behind the crack, not on top of it: no clipping
    return _finalize(_arena(x, rng, -14.0, 0.12, 900.0), -3.0, fade_in=0.003, fade_out=0.15)


def gen_smash_heavy(rng):
    """Charged smash: crack and punch through one limiter, as loud and dense as a sound can get without clipping."""
    crack, punch = gen_smash(rng), gen_power(rng)
    x = [v / 32768.0 for v in crack] + _zeros(_n(0.05))
    _add(x, [v / 32768.0 for v in punch], 0.95)
    return _finalize(_snap(x, 1.7), -0.3, fade_in=0.0002, fade_out=0.10)


def _swish(name, rate, low):
    """A racket swing, its loudest moment SWING_LEAD after the start whatever the playing speed."""
    x = _play(samples.take(name), rate)
    x = _highpass(_highpass(x, low), low)
    w = _n(0.012)
    peak = max(range(0, len(x) - w, w // 4), key=lambda i: sum(v * v for v in x[i:i + w])) + w // 2
    skip = peak - _n(SWING_LEAD)
    return x[skip:] if skip >= 0 else _zeros(-skip) + x


def gen_swing(rng):
    """Ordinary stroke."""
    return _finalize(_swish(rng.choice(_SWINGS), rng.uniform(1.10, 1.25), 130.0), fade_in=0.015, fade_out=0.04)


def gen_swing_big(rng):
    """Full smash swing: two swings in one, faster and with more air."""
    a, b = rng.sample(_SWINGS, 2)
    x, y = _swish(a, rng.uniform(1.18, 1.30), 110.0), _swish(b, rng.uniform(1.45, 1.6), 200.0)
    x += _zeros(max(0, len(y) - len(x)))
    _add(x, y, 0.6)
    return _finalize(_snap(x, 1.6), -1.5, fade_in=0.012, fade_out=0.05)


def gen_net(rng):
    """Shuttle dropping into the mesh: a dull pat and the rustle of cords and feathers."""
    n = _n(0.34)
    raw = _noise(n, rng)
    x = _mul(_lowpass(_lowpass(raw, 520), 700), _decay(n, 0.016, 0.002), 3.2)
    rustle = _dull(_bandpass(raw, 1700, 0.8), 2600, 2)
    e = 0.0
    for i in range(n):
        if rng.random() < 0.012 * math.exp(-i / (0.07 * SR)):
            e += rng.uniform(0.2, 0.7)
        e *= 0.9965
        x[i] += rustle[i] * e * 0.42
    return _finalize(_hall(x, rng, 0.25), fade_in=0.002, fade_out=0.05)


def gen_land(rng):
    """Cork on the mat, one tiny bounce, feathers scraping."""
    n = _n(0.32)
    raw = _noise(n, rng)
    tick = _mul(_bandpass(raw, 1100, 0.7), _decay(n, 0.0030, 0.0005), 1.0)
    _add(tick, _modes(n, rng, ((240, .011, .8), (470, .008, .7), (930, .005, .4), (1700, .003, .25))), 1.0)
    tick = _dull(tick, 3600, 2)
    x = list(tick)
    _add(x, tick, 0.28, _n(rng.uniform(0.070, 0.095)))
    _add(x, _mul(_bandpass(raw, 3800, 0.8), _decay(n, 0.030, 0.012)), 0.10, _n(0.01))
    return _finalize(_hall(x, rng, 0.28), fade_in=0.0005, fade_out=0.05)


def gen_step(rng):
    """Rubber sole on a sprung floor: soft, low, short."""
    n = _n(0.20)
    raw = _noise(n, rng)
    x = _mul(_lowpass(_lowpass(raw, 260), 420), _decay(n, 0.014, 0.003), 4.0)
    _add(x, _modes(n, rng, ((88, .022, .7), (152, .016, .5)), 0.10, 0.003), 0.7)
    _add(x, _mul(_bandpass(raw, 900 * rng.uniform(0.8, 1.2), 0.8), _decay(n, 0.0065, 0.002)), 0.20)
    return _finalize(_hall(_dull(x, 1100), rng, 0.12, 0.10, 700.0), fade_in=0.002, fade_out=0.05)


def gen_squeak(rng):
    """Shoe on the court mat: the rubber sticks and slips hundreds of times a second, never evenly."""
    n = _n(rng.uniform(0.07, 0.15))
    x = [0.0] * (n + _n(0.12))
    f = rng.uniform(820, 1250)
    bend = rng.uniform(-0.16, 0.22)
    ph, jit, grip = 0.0, 0.0, 1.0
    for i in range(n):
        u = i / n
        ph += f * (1.0 + bend * math.sin(math.pi * u) + jit) / SR
        if ph >= 1.0:                                   # one slip
            ph -= 1.0
            jit = 0.7 * jit + rng.gauss(0.0, 0.020)
            grip = max(0.15, min(1.0, grip + rng.gauss(0.0, 0.22)))
        env = min(1.0, u / 0.12, (1.0 - u) / 0.35)
        x[i] = ((1.0 - 2.0 * ph) * grip + rng.uniform(-0.35, 0.35)) * env
    y = _bandpass(x, rng.uniform(2000, 2700), 2.2)
    _add(y, _bandpass(x, rng.uniform(3500, 4500), 2.5), 0.55)
    _add(y, _bandpass(x, 1050, 1.0), 0.25)
    return _finalize(_hall(y, rng, 0.35), fade_in=0.004, fade_out=0.05)


def gen_slide(rng):
    """Body and shirt sliding over the mat after a dive."""
    n = _n(0.62)
    raw = _noise(n, rng)
    x = _mul(_lowpass(_lowpass(raw, 210), 300), _decay(n, 0.045, 0.004), 6.0)
    _add(x, _modes(n, rng, ((72, .045, .9), (118, .030, .6)), 0.08, 0.004), 0.9)
    rub = _sweep(_noise(n, rng), lambda u: 1500.0 - 900.0 * u, 0.9)
    _add(x, _mul(_dull(rub, 1800, 2), _decay(n, 0.17, 0.09)), 0.60)
    return _finalize(_hall(x, rng, 0.15, 0.12, 900.0), fade_in=0.003, fade_out=0.08)


# ---------------------------------------------------------------------------
# Crowd
# ---------------------------------------------------------------------------

def _claps(n, rng, env, count):
    """`count` single hand claps spread over the envelope env(t in s): near ones clear, most far away."""
    kinds = []
    for _ in range(18):
        m = _n(0.030)
        raw = _noise(m, rng)
        k = _mul(_bandpass(raw, rng.uniform(750, 1900), rng.uniform(0.8, 1.6)), _decay(m, rng.uniform(.0035, .0075), .0008))
        _add(k, _mul(_highpass(raw, 2500), _decay(m, 0.0016)), 0.25)
        kinds.append((k, _lowpass(k, 1700)))
    x = _zeros(n)
    dur = n / SR
    people = [(rng.uniform(0.0, 0.3), rng.uniform(0.17, 0.29), rng.choice(kinds), 0.5 * rng.random() ** 2)
              for _ in range(count)]                # nobody claps right next to the ear: that would be a bang
    for start, beat, (near, far), dist in people:       # everybody claps in a rhythm of his own
        t = start
        while t < dur - 0.04:
            e = env(t)
            if rng.random() < e * 1.3:
                _add(x, near if dist > 0.30 else far, (0.10 + dist) * (0.4 + 0.6 * e) * rng.uniform(0.7, 1.1), _n(t))
            t += beat * rng.uniform(0.90, 1.10)
    return x


def _roar(n, rng, env, formants):
    """Hundreds of voices blurred into one: breath through the resonances of open mouths."""
    raw = _noise(n, rng)
    x = _zeros(n)
    for f, q, g in formants:
        _add(x, _bandpass(raw, f, q), g)
    lvl = 1.0
    for i in range(n):
        if not i & 511:
            lvl = max(0.6, min(1.3, lvl + rng.gauss(0.0, 0.05)))
            e = env(i / SR) * lvl
        x[i] *= e
    return x


def _voices(x, rng, tables, count, names, span, dur, pitch, glide, env, level):
    n = len(x)
    for _ in range(count):
        t0, d = rng.uniform(*span), rng.uniform(*dur)
        man = rng.random() < 0.6
        f0 = rng.uniform(*pitch) * (1.0 if man else 1.75)
        _voice(x, tables[rng.choice(names)], _n(t0), min(_n(d), n - _n(t0)), f0, f0 * rng.uniform(*glide),
               level * rng.uniform(0.3, 1.0) * env(t0 + 0.4 * d), 0.07, d * 0.5)


def _burst(up, hold, down):
    """Swells, holds, fades.  A crowd needs a good part of a second to rise: anything faster is an explosion."""
    def env(t):
        if t < up:
            return 0.5 - 0.5 * math.cos(math.pi * t / up)
        return 1.0 if t < hold else max(0.0, 1.0 - (t - hold) / down) ** 1.7
    return env


def _distant(x, rng, dark, level_db, fade_out):
    """The crowd as heard from the court: dark, blurred by the hall, and levelled by loudness instead of peak, so that
    it stays behind the sound of the rackets.  level_db: RMS of its loudest tenth of a second."""
    x = _dull(x, dark, 2)
    soft = _lowpass(x, 1600.0)
    for k in range(14):                                 # late echoes, they follow the swell of the sound itself
        t = 0.02 + 0.40 * (k + rng.random()) / 14
        _add(x, soft, 0.30 * math.exp(-t / 0.16) * rng.choice((-1.0, 1.0)), _n(t))
    x = _highpass(x, 140)
    w = _n(0.1)
    top = max(sum(v * v for v in x[i:i + w]) / w for i in range(0, max(1, len(x) - w), w // 2))
    g = 10.0 ** (level_db / 20.0) / math.sqrt(top + 1e-12)
    peak = 0.45                                         # single shouts and claps are rounded off
    x = [peak * math.tanh(v * g / peak) for v in x]
    return _finalize(x, 20.0 * math.log10(max(abs(v) for v in x)), fade_in=0.30, fade_out=fade_out)     # single voices start fast: all rise together


_OPEN = ((620, 1.3, 1.0), (1080, 1.8, 0.75), (2500, 2.0, 0.22))
_ROUND = ((430, 1.5, 1.0), (820, 2.0, 0.55), (2300, 2.0, 0.08))


def gen_cheer(rng, tables):
    """Point won: a shout goes up and turns into applause."""
    n = _n(3.0)
    shout, clap = _burst(0.60, 0.95, 1.7), _burst(1.0, 1.5, 1.45)
    x = _roar(n, rng, shout, _OPEN)
    _voices(x, rng, tables, 46, ("ah", "ah", "eh", "oh"), (0.05, 0.9), (0.45, 1.1), (140, 205), (0.88, 1.15), shout, 0.070)
    x = _dull(x, 3200, 2)
    _add(x, _claps(n, rng, clap, 90), 0.62)
    return _distant(x, rng, 2600, -23.0, 0.25)


def gen_applause(rng, tables):
    n = _n(3.2)
    x = _claps(n, rng, _burst(0.90, 1.6, 1.6), 105)
    _add(x, _dull(_roar(n, rng, _burst(0.8, 1.2, 1.6), _OPEN), 2000, 2), 0.18)
    return _distant(x, rng, 3000, -25.0, 0.25)


def gen_ooh(rng, tables):
    """A heavy smash or a dive: the stands gasp."""
    n = _n(1.25)
    env = _burst(0.42, 0.52, 0.80)
    x = _roar(n, rng, env, _ROUND)
    _voices(x, rng, tables, 34, ("oh", "oh", "oo"), (0.0, 0.16), (0.5, 1.0), (125, 195), (1.02, 1.22), env, 0.10)
    return _distant(x, rng, 1700, -22.0, 0.20)


def gen_groan(rng, tables):
    """Point lost: a disappointed, falling 'ohh' and a little polite clapping."""
    n = _n(2.0)
    env = _burst(0.45, 0.65, 1.15)
    x = _roar(n, rng, env, _ROUND)
    _voices(x, rng, tables, 38, ("oh", "oh", "oo", "ah"), (0.0, 0.22), (0.6, 1.2), (120, 190), (0.68, 0.84), env, 0.10)
    x = _dull(x, 1900)
    _add(x, _claps(n, rng, _burst(0.9, 1.2, 0.8), 14), 0.30)
    return _distant(x, rng, 1700, -23.0, 0.25)


def gen_ambient(rng, tables):
    """A waiting crowd: babble of many talkers, the air of a big hall, now and then a clap."""
    loop, xf = _n(9.0), _n(1.0)
    n = loop + xf
    x = _mul(_lowpass(_lowpass(_noise(n, rng), 130), 200), [1.0] * n, 1.1)
    for _ in range(7):                                  # groups of talkers: noise cut into syllables
        f1, f2 = rng.uniform(320, 650), rng.uniform(900, 1700)
        raw = _noise(n, rng)
        y = _bandpass(raw, f1, 1.6)
        _add(y, _bandpass(raw, f2, 2.2), 0.40)
        e = goal = 0.3
        left = 0
        for i in range(n):
            if left <= 0:
                left = _n(rng.uniform(0.07, 0.24))
                goal = rng.uniform(0.05, 0.35) if rng.random() < 0.35 else rng.uniform(0.4, 1.0)
            left -= 1
            e += (goal - e) * 0.0011
            y[i] *= e
        _add(x, y, 0.42)
    _voices(x, rng, tables, 110, ("ah", "eh", "oh", "ee", "oo"), (0.0, 9.5), (0.09, 0.26), (95, 150), (0.85, 1.12),
            lambda t: 1.0, 0.035)
    _add(x, _claps(n, rng, lambda t: 0.03, 14), 0.35)
    x = _dull(x, 2400, 2)
    out = x[:loop]                                      # seamless: the tail fades into the head
    for i in range(xf):
        th = (math.pi * 0.5) * i / xf
        out[i] = x[i] * math.sin(th) + x[loop + i] * math.cos(th)
    return _to_pcm(out, -10.0)


# ---------------------------------------------------------------------------
# Interface: short and unobtrusive
# ---------------------------------------------------------------------------

def gen_click(rng):
    n = _n(0.05)
    x = _mul(_bandpass(_noise(n, rng), 2100, 0.9), _decay(n, 0.0020, 0.0004), 1.0)
    _add(x, _modes(n, rng, ((620, .006, .6), (1350, .004, .4)), 0.0), 0.8)
    return _finalize(x, peak_db=-15.0, fade_in=0.0005, fade_out=0.01)


def gen_hover(rng):
    n = _n(0.03)
    x = _mul(_bandpass(_noise(n, rng), 2600, 1.0), _decay(n, 0.0014, 0.0004), 1.0)
    return _finalize(x, peak_db=-16.0, fade_in=0.0005, fade_out=0.008)


def gen_error(rng):
    """Out of breath / not possible: two dull knocks."""
    n = _n(0.24)
    knock = _modes(n, rng, ((135, .022, 1.0), (260, .014, .5), (480, .006, .2)), 0.0, 0.002)
    x = list(knock)
    _add(x, knock, 0.8, _n(0.105))
    return _finalize(x, peak_db=-6.0, fade_in=0.002, fade_out=0.03)


_SIMPLE = {"hit_light": gen_hit_light, "hit": gen_hit, "smash": gen_smash, "serve": gen_serve, "swing": gen_swing,
           "swing_big": gen_swing_big, "power": gen_power, "smash_heavy": gen_smash_heavy,
           "net": gen_net, "land": gen_land, "step": gen_step, "squeak": gen_squeak, "slide": gen_slide,
           "click": gen_click, "hover": gen_hover, "error": gen_error}
_CROWD = {"cheer": gen_cheer, "applause": gen_applause, "ooh": gen_ooh, "groan": gen_groan, "ambient": gen_ambient}
SOUND_NAMES = tuple(_SIMPLE) + tuple(_CROWD)


def wav_path(cache_dir, name, take=0):
    return os.path.join(cache_dir, "%s_%d_v%d.wav" % (name, take, VERSION))


def missing(cache_dir, names):
    return [n for n in names if not all(os.path.exists(wav_path(cache_dir, n, t)) for t in range(TAKES.get(n, 1)))]


def generate_all(cache_dir, force=False, names=SOUND_NAMES):
    """Write any missing WAVs into cache_dir. Returns list of generated names."""
    os.makedirs(cache_dir, exist_ok=True)
    made = []
    tables = None
    for idx, name in enumerate(SOUND_NAMES):
        if name not in names:
            continue
        for take in range(TAKES.get(name, 1)):
            path = wav_path(cache_dir, name, take)
            if not force and os.path.exists(path):
                continue
            rng = random.Random(1000 + idx * 7919 + take * 104729)
            _VRNG.seed(idx * 100 + take)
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
        self._loader, self._dir = loader, cache_dir
        try:
            generate_all(cache_dir, names=tuple(_SIMPLE))
            late = missing(cache_dir, _CROWD)
        except Exception as e:     # disk problems etc.
            print("[sound] generation failed:", e)
            return
        self._load([n for n in SOUND_NAMES if n not in late])
        if late:                   # first start: the crowd takes some seconds, the game does not wait for it
            self._worker = threading.Thread(target=self._make_crowd, args=(late,), daemon=True)
            self._worker.start()
            from direct.task.TaskManagerGlobal import taskMgr
            taskMgr.doMethodLater(0.5, self._crowd_ready, "sound-crowd", extraArgs=[late])

    def _make_crowd(self, late):
        try:
            for name in late:
                generate_all(self._dir, names=(name,))
        except Exception as e:
            print("[sound] generation failed:", e)

    def _crowd_ready(self, late):
        """Task: load the crowd as soon as it has been written."""
        from direct.task import Task
        if self._worker.is_alive():
            return Task.again
        self._load([n for n in late if not missing(self._dir, (n,))])
        if self._ambient_on:
            self.start_ambient()
        return Task.done

    def _load(self, names):
        try:
            from panda3d.core import Filename
            for name in names:
                inst = []
                for take in range(TAKES.get(name, 1)):
                    s = self._loader.loadSfx(Filename.fromOsSpecific(wav_path(self._dir, name, take)))
                    if s is not None:
                        inst.append(s)
                if inst:
                    self._sounds[name] = inst
                    self._rr[name] = 0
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
            i = 0
            if len(inst) > 1:                    # any take but the last one
                i = (self._rr[name] + random.randrange(1, len(inst))) % len(inst)
                self._rr[name] = i
                rate *= random.uniform(1.0 - VARY, 1.0 + VARY)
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
        self._ambient_on = True
        amb = self._sounds.get("ambient")
        if not amb:
            return
        try:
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
