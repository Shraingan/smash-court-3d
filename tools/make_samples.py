"""Cuts single strokes and swings out of field recordings and writes them into game/audio/samples.py.

    python tools/make_samples.py <folder with 418533.ogg, 324244.ogg, ...>

Only needed to change the selection: the game itself reads nothing but samples.py.  All recordings come from
freesound.org (https://freesound.org/s/<number>/) under Creative Commons 0, that is free for any use.
"""
import array
import base64
import math
import os
import sys
import zlib

from panda3d.core import Datagram, Filename, MovieAudio

SR = 32000
# name: (recording, start of the sound in s, lead before it, length after it, fade out)
CUTS = {
    "hit_a": ("379325", 6.3039, 0.0010, 0.200, 0.080),      # shuttle on a badminton racket, in a room
    "hit_b": ("379325", 4.9700, 0.0010, 0.200, 0.080),
    "hit_c": ("324244", 0.1209, 0.0010, 0.110, 0.050),      # field recording of a hit
    "hit_d": ("497962", 5.4811, 0.0010, 0.080, 0.030),      # close and dry
    "hit_e": ("497962", 12.2365, 0.0010, 0.080, 0.030),
    "hit_f": ("497962", 7.7217, 0.0010, 0.080, 0.030),
    "body": ("418533", 0.7235, 0.0015, 0.160, 0.070),       # full hit in a sports hall
    "swing_a": ("651857", 1.832, 0.120, 0.110, 0.045),      # badminton racket cutting the air, time of the loudest moment
    "swing_b": ("651857", 3.224, 0.120, 0.120, 0.045),
    "swing_c": ("651857", 4.780, 0.120, 0.120, 0.045),
    "swing_d": ("651857", 6.304, 0.120, 0.130, 0.045),
    "swing_e": ("651857", 8.748, 0.120, 0.120, 0.045),
    "swing_f": ("651857", 9.996, 0.120, 0.120, 0.045),
    "swing_g": ("651857", 11.984, 0.120, 0.110, 0.045),
}


def load(path):
    """First channel of a recording as floats, and its sampling rate."""
    cur = MovieAudio.get(Filename.fromOsSpecific(os.path.abspath(path))).open()
    ch, sr = cur.audio_channels(), cur.audio_rate()
    want, got, d = int(cur.length() * sr) * ch * 2, bytearray(), Datagram()
    while len(got) < want:
        d.clear()
        cur.readSamples(min(sr, (want - len(got)) // (2 * ch)), d)
        if not d.getMessage():
            break
        got += d.getMessage()
    return [v / 32768.0 for v in array.array("h", bytes(got))[0::ch]], sr


def resample(x, sr, start, n):
    """n samples at SR from time `start` on (windowed sinc, so that nothing folds back into the audible range)."""
    step, cut, half = sr / SR, min(1.0, SR / sr) * 0.95, 24
    out = []
    for i in range(n):
        p = start * sr + i * step
        k0, s = int(math.floor(p)), 0.0
        for k in range(k0 - half + 1, k0 + half + 1):
            if 0 <= k < len(x):
                u = p - k
                a = math.pi * u * cut
                s += x[k] * cut * (math.sin(a) / a if abs(a) > 1e-9 else 1.0) * (0.5 + 0.5 * math.cos(math.pi * u / half))
        out.append(s)
    return out


def main(src):
    files, lines = {}, []
    for name, (rec, at, lead, length, fade) in CUTS.items():
        if rec not in files:
            files[rec] = load(os.path.join(src, rec + ".ogg"))
        x, sr = files[rec]
        n = int((lead + length) * SR)
        y = resample(x, sr, at - lead, n)
        up, down = max(2, int(lead * SR * 0.5)), int(fade * SR)
        for i in range(up):
            y[i] *= 0.5 - 0.5 * math.cos(math.pi * i / up)
        for i in range(down):
            y[n - 1 - i] *= 0.5 - 0.5 * math.cos(math.pi * i / down)
        g = 32000.0 / max(abs(v) for v in y)
        pcm = array.array("h", [int(round(v * g)) for v in y])
        if sys.byteorder != "little":
            pcm.byteswap()
        code = base64.b85encode(zlib.compress(pcm.tobytes(), 9)).decode()
        lines.append('    "%s": (\n%s),\n' % (name, "\n".join('        "%s"' % code[i:i + 108] for i in range(0, len(code), 108))))
        print("%-8s %5.0f ms %6d characters" % (name, 1000.0 * n / SR, len(code)))
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "game", "audio", "samples.py"), "w", encoding="ascii", newline="\n") as f:
        f.write('"""Real badminton strokes and racket swings, written by tools/make_samples.py: do not edit by hand.\n\n'
                "Field recordings from freesound.org, all Creative Commons 0 (public domain):\n"
                + "".join("    https://freesound.org/s/%s/\n" % r for r in files)
                + '16 bit, mono, 32 kHz, packed with zlib and base85.\n"""\nimport array\nimport base64\nimport sys\nimport zlib\n\n'
                "_DATA = {\n" + "".join(lines) + "}\n_cache = {}\n\n\n"
                'def take(name):\n    """The recording as a list of floats (-1..1).  It is shared: copy before changing it."""\n'
                "    if name not in _cache:\n        pcm = array.array(\"h\", zlib.decompress(base64.b85decode(_DATA[name])))\n"
                "        if sys.byteorder != \"little\":\n            pcm.byteswap()\n"
                "        _cache[name] = [v / 32768.0 for v in pcm]\n    return _cache[name]\n")


if __name__ == "__main__":
    main(sys.argv[1])
