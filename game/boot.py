"""Fast start: a disk cache for generated geometry, and the heartbeat that keeps the splash alive.

The heavy part of starting the game is building meshes in Python.  `cached()` stores finished geometry
as .bam under the data folder; the file name contains a fingerprint of the code that made it, so a
changed model never shows an old mesh.  While something still has to be built, the mesh helpers call
`tick()`, which lets the splash screen draw its next frame."""
import hashlib
import os
import sys

from panda3d.core import NodePath, PandaSystem

_heartbeat = None
_dir = None
_code = {}


def tick():
    if _heartbeat is not None:
        _heartbeat()


def set_heartbeat(fn):
    global _heartbeat
    _heartbeat = fn


def set_cache_dir(path):
    """Folder for cached meshes; None (tests, tools) builds everything afresh."""
    global _dir
    _dir = path


def _fingerprint(package):
    """Changes whenever a source file of game/<package> changes (packaged build: whenever the exe does)."""
    if package not in _code:
        h = hashlib.sha1(PandaSystem.getVersionString().encode())
        if getattr(sys, "frozen", False):
            st = os.stat(sys.executable)
            h.update(b"%d %d" % (st.st_size, st.st_mtime_ns))
        else:
            root = os.path.join(os.path.dirname(os.path.abspath(__file__)), package)
            for name in sorted(os.listdir(root)):
                if name.endswith(".py"):
                    with open(os.path.join(root, name), "rb") as f:
                        h.update(f.read())
        _code[package] = h.hexdigest()[:12]
    return _code[package]


def cached(package, name, args, build):
    """NodePath made by build(), or its copy from disk.  Shader inputs are not stored: set them afterwards."""
    if _dir is None:
        return build()
    tag = hashlib.sha1(repr(args).encode()).hexdigest()[:10]
    prefix = "%s-%s-" % (name, tag)
    path = os.path.join(_dir, prefix + _fingerprint(package) + ".bam")
    try:
        with open(path, "rb") as f:
            np = NodePath.decodeFromBamStream(f.read())
        if not np.isEmpty():
            return np
    except Exception:
        pass                                   # missing or damaged: build it again
    np = build()
    try:
        os.makedirs(_dir, exist_ok=True)
        for old in os.listdir(_dir):           # the same mesh from older code
            if old.startswith(prefix) and old.endswith(".bam"):
                os.remove(os.path.join(_dir, old))
        tmp = "%s.%d.tmp" % (path, os.getpid())
        with open(tmp, "wb") as f:
            f.write(np.encodeToBamStream())
        os.replace(tmp, path)
    except Exception as e:                     # read-only folder, full disk: play without the cache
        print("mesh cache:", e)
    return np
