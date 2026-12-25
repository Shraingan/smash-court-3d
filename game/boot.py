"""Fast start: a disk cache for generated geometry, and the heartbeat that keeps the splash alive.

The heavy part of starting the game is building meshes and textures in Python.  `cached()` stores finished
node trees as .bam under the data folder; the file name contains a fingerprint of the code that made them,
so a changed model never shows an old mesh.  While something still has to be built, the mesh helpers call
`tick()`, which lets the splash screen draw its next frame."""
import hashlib
import json
import os
import sys

from panda3d.core import (CardMaker, GeomNode, NodePath, PandaSystem, ShaderAttrib, TextNode,
                          TextureAttrib)

SOURCES = ("models", "arena", "anim", "sim", "view")       # packages whose code shapes the cached geometry
INPUTS = ("u_gloss", "u_spec", "u_unlit", "u_shadow_on", "u_rim", "u_spot0", "u_spot1", "u_sky", "u_ground")
_TAG = "boot_meta"
_heartbeat = None
_dir = None
_code = None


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


def _fingerprint():
    """Changes with every edit of the modelling code (packaged build: with every new exe)."""
    global _code
    if _code is None:
        h = hashlib.sha1(PandaSystem.getVersionString().encode())
        if getattr(sys, "frozen", False):
            st = os.stat(sys.executable)
            h.update(b"%d %d" % (st.st_size, st.st_mtime_ns))
        else:
            root = os.path.dirname(os.path.abspath(__file__))
            files = [__file__] + [os.path.join(root, p, n) for p in SOURCES
                                  for n in sorted(os.listdir(os.path.join(root, p))) if n.endswith(".py")]
            for name in files:
                with open(name, "rb") as f:
                    h.update(f.read())
        _code = h.hexdigest()[:12]
    return _code


# ---------------------------------------------------------------- shader inputs (a .bam cannot hold them)
def _read_inputs(state):
    a = state.getAttrib(ShaderAttrib)
    if a is None:
        return None
    if a.getShader() is not None:
        raise ValueError("a node with its own shader cannot be cached")
    vals = {n: list(a.getShaderInput(n).getVector()) for n in INPUTS if a.getShaderInput(n).getName() is not None}
    off = a.hasShader()                              # setShaderOff()
    return [int(off), state.getOverride(ShaderAttrib), vals]


def _attrib(meta):
    off, override, vals = meta
    np = NodePath("t")
    for n, v in vals.items():
        np.setShaderInput(n, tuple(v))
    if off:
        np.setShaderOff(override)
    return np.getState().getAttrib(ShaderAttrib), override


def _nodes(np):
    return [np] + list(np.findAllMatches("**/*"))


def _pack(np):
    box = NodePath("box")
    np.copyTo(box)
    meta = []
    for i, n in enumerate(_nodes(box)):
        node = n.node()
        if isinstance(node, TextNode):
            raise ValueError("text must be generated before caching")
        m = _read_inputs(node.getState())
        if m:
            meta.append([i, -1, m])
            node.setState(node.getState().removeAttrib(ShaderAttrib))
        if isinstance(node, GeomNode):
            for k in range(node.getNumGeoms()):
                m = _read_inputs(node.getGeomState(k))
                if m:
                    meta.append([i, k, m])
                    node.setGeomState(k, node.getGeomState(k).removeAttrib(ShaderAttrib))
    box.setTag(_TAG, json.dumps(meta))
    return box.encodeToBamStream()


def _unpack(data):
    box = NodePath.decodeFromBamStream(data)
    nodes = _nodes(box)
    for i, k, m in json.loads(box.getTag(_TAG)):
        node = nodes[i].node()
        a, override = _attrib(m)
        if k < 0:
            node.setState(node.getState().setAttrib(a, override))
        else:
            node.setGeomState(k, node.getGeomState(k).setAttrib(a, override))
    np = box.getChild(0)
    np.detachNode()
    return np


# ---------------------------------------------------------------- the cache
def cached(name, args, build):
    """NodePath made by build(), or its copy from disk.  args: everything the result depends on besides the code."""
    if _dir is None:
        return build()
    prefix = "%s-%s-" % (name, hashlib.sha1(repr(args).encode()).hexdigest()[:10])
    path = os.path.join(_dir, prefix + _fingerprint() + ".bam")
    try:
        with open(path, "rb") as f:
            np = _unpack(f.read())
        tick()
        return np
    except Exception:
        pass                                   # missing or damaged: build it again
    np = build()
    try:
        data = _pack(np)
        os.makedirs(_dir, exist_ok=True)
        for old in os.listdir(_dir):           # the same mesh from older code
            if old.startswith(prefix) and old.endswith(".bam"):
                os.remove(os.path.join(_dir, old))
        tmp = "%s.%d.tmp" % (path, os.getpid())
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except Exception as e:                     # read-only folder, full disk ...: play without the cache
        print("mesh cache: %s not stored (%s)" % (name, e))
    return np


def cached_texture(name, args, build):
    """The same for a generated Texture."""
    if _dir is None:
        return build()

    def card():
        np = NodePath(CardMaker(name).generate())
        np.setTexture(build())
        return np
    np = cached("tex_" + name, args, card)
    return np.getState().getAttrib(TextureAttrib).getTexture()
