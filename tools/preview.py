"""Offscreen close-up sheets for modelling / animation / HUD work (no window, no clock).

    python tools/preview.py <out_dir> [stance|prep|body|face|racket|shuttle|arena|crowd|hud ...]

Every name writes one tiled PNG <out_dir>/<name>.png; without names all are rendered."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from panda3d.core import ClockObject, Filename, PNMImage, Vec3, loadPrcFileData  # noqa: E402

loadPrcFileData("", ("load-display p3headlessgl\n" if sys.platform.startswith("linux") else "")
                + "window-type offscreen\nwin-size 1280 720\nframebuffer-multisample 1\nmultisamples 4\n"
                  "textures-power-2 none\naudio-library-name null\nnotify-level error")
from game.app import Game  # noqa: E402

DT = 1 / 60.0
g = Game()
clock = ClockObject.getGlobalClock()
clock.setMode(ClockObject.MNonRealTime)
clock.setFrameRate(60)
OUT = sys.argv[1]
os.makedirs(OUT, exist_ok=True)


def steps(n):
    for _ in range(n):
        g.taskMgr.step()


def shoot(crop=None):
    """Current view as an image; crop = (x0, y0, x1, y1) in 0..1 of the frame."""
    g.graphicsEngine.renderFrame()
    g.graphicsEngine.renderFrame()
    img = PNMImage()
    g.win.getScreenshot(img)
    if crop:
        w, h = img.getXSize(), img.getYSize()
        x0, y0, x1, y1 = int(crop[0] * w), int(crop[1] * h), int(crop[2] * w), int(crop[3] * h)
        part = PNMImage(x1 - x0, y1 - y0)
        part.copySubImage(img, 0, 0, x0, y0, x1 - x0, y1 - y0)
        img = part
    return img


def sheet(name, imgs, cols):
    w, h = imgs[0].getXSize(), imgs[0].getYSize()
    out = PNMImage(w * cols, h * ((len(imgs) + cols - 1) // cols))
    for i, im in enumerate(imgs):
        out.copySubImage(im, (i % cols) * w, (i // cols) * h)
    out.write(Filename.fromOsSpecific(os.path.join(OUT, name + ".png")))
    print("wrote", name, flush=True)


def look(pos, at, fov=30):
    g.camera.setPos(*pos)
    g.camera.lookAt(*at)
    g.camLens.setFov(fov)


def studio():
    """Freeze the match: from here on only this script moves things."""
    g.start_match()
    steps(5)
    g.taskMgr.remove("loop")
    g.aspect2d.hide()
    g.shuttle.np.hide()


def pose(ready=1.0, prep=None, frames=90, vel=Vec3(0, 0, 0)):
    a = g.player
    c = a.char
    c.clip = None
    a.pos = Vec3(0, -3.5, 0)
    c.root.setPos(a.pos)
    c.look_target = Vec3(0.3, 4.0, 2.2)
    for _ in range(frames):
        c.set_readiness(ready)
        c.set_prep(prep, 1.0 if prep else 0.0)
        c.update(DT, vel)


CELL = (0.28, 0.0, 0.72, 1.0)
AROUND = ((0, 3.4), (2.4, 2.4), (3.4, 0), (0, -3.4))        # front, 3/4, racket side, back


def around(r=1.0, z=1.2, at=1.0, fov=66, views=AROUND):
    p = g.player.pos
    out = []
    for dx, dy in views:
        look((p.x + dx * r, p.y + dy * r, z), (p.x, p.y, at), fov)
        out.append(shoot(CELL))
    return out


def do_stance():
    """rows: relaxed carry, half ready, full ready stance"""
    imgs = []
    for r in (0.0, 0.5, 1.0):
        pose(r)
        imgs += around()
    sheet("stance", imgs, 4)


def do_prep():
    imgs = []
    for k in ("oh", "bh_oh", "fh", "bh", "fh_low", "bh_low"):
        pose(1.0, k)
        imgs += around(views=AROUND[:2])
    sheet("prep", imgs, 4)


def do_body():
    """whole body, bust and shoes of the player, bust of the opponent"""
    pose(1.0)
    imgs = around(1.0)
    imgs += around(0.42, 1.55, 1.38, 46)
    imgs += around(0.45, 0.5, 0.15, 44)
    sheet("body", imgs, 4)


def do_face():
    """heads of all four players (columns): front, 3/4, side, from the menu / replay distance; hall hidden"""
    g.arena.hall.hide()
    g.setBackgroundColor(0.30, 0.31, 0.36, 1)
    rows = [[], [], [], []]
    for a in (g.player, g.mate, g.ai, g.ai2):
        c = a.char
        c.clip = None
        c.root.show()
        for b in (g.player, g.mate, g.ai, g.ai2):
            b.char.root.setPos(0, -3.5 if b is a else 200, 0)
        c.root.setH(0)
        c.look_target = Vec3(0, 6.0, 1.6)
        for _ in range(60):
            c.set_readiness(0.0)
            c.set_prep(None, 0.0)
            c.update(DT, Vec3(0, 0, 0))
        h = c.head.getPos(g.render) + Vec3(0, 0, 0.10)
        for row, (d, fov) in zip(rows, (((0, 1.0, 0.02), 34), ((0.72, 0.72, 0.04), 34), ((1.0, 0.05, 0.0), 34),
                                        ((0.9, 2.6, 0.25), 34))):
            look(tuple(h + Vec3(*d)), tuple(h), fov)
            row.append(shoot(CELL))
    g.setBackgroundColor(0.02, 0.025, 0.04, 1)
    g.arena.hall.show()
    sheet("face", sum(rows, []), 4)


def _part(name, node, dists):
    p = node.getPos(g.render)
    imgs = []
    for d in dists:
        look(tuple(p + Vec3(*d)), tuple(p), 34)
        imgs.append(shoot())
    sheet(name, imgs, 2)


def do_racket():
    pose(1.0)
    r, c = g.player.char.racket, g.player.char.sweet
    n = g.render.getRelativeVector(r, Vec3(0, 1, 0))
    p = c.getPos(g.render)
    imgs = []
    for d, at in ((n * 0.75, p), (n * 0.30 + Vec3(0.1, 0.1, 0.05), p), (n * 0.8 + Vec3(0.4, 0, 0.2), p),
                  (n * 0.45, r.getPos(g.render) + (p - r.getPos(g.render)) * 0.35)):
        look(tuple(at + d), tuple(at), 40)
        imgs.append(shoot())
    sheet("racket", imgs, 2)


def do_shuttle():
    n = g.shuttle.np
    n.show()
    n.setPos(0, -2.0, 1.4)
    n.setHpr(20, 25, 0)
    _part("shuttle", n, ((0.35, 0.25, 0.1), (0.05, -0.4, 0.15), (0.4, 0, 0), (0.9, -0.9, 0.4)))
    n.hide()


def do_arena():
    imgs = []
    for pos, at, fov in (((0, -13.5, 7.5), (0, 0, 0.3), 52), ((7.5, -8, 2.0), (-3, 4, 1.5), 60),
                         ((2.2, -3, 1.0), (0, 0, 1.2), 45), ((0, -6, 1.7), (0, 8, 3.0), 75),
                         ((-6.5, 3, 2.2), (6, -1, 1.2), 55), ((0, 0, 3), (0.5, 9, 12), 80)):
        look(pos, at, fov)
        imgs.append(shoot())
    sheet("arena", imgs, 2)


def do_crowd():
    imgs = []
    g.arena.update(DT)
    for t, exc in ((0.0, 0.0), (1.3, 1.0)):
        g.arena.crowd_bounce(t, exc)
        for pos, at, fov in (((0, 4, 3.0), (0, 14, 3.6), 32), ((1, 2, 2.5), (12, 3, 3.2), 40)):
            look(pos, at, fov)
            imgs.append(shoot())
    sheet("crowd", imgs, 2)


def do_hud():
    """scoreboard over time: start, a point (0.1 / 0.3 / 1 s), interval, game point, second game, end screen"""
    g.settings["format"] = "21分 · 三局两胜"
    g.start_match()
    g.aspect2d.show()
    imgs = []
    steps(8)
    imgs.append(shoot())
    steps(80)
    imgs.append(shoot())
    m = g.match

    def score(p, a, server="P"):
        m.score.update(P=p, A=a)
        m.server = server
        g._update_score_ui()
    score(1, 0)
    for n in (6, 12, 60):
        steps(n)
        imgs.append(shoot())
    for p, a, s in ((11, 8, "P"), (20, 17, "P")):
        score(p, a, s)
        steps(45)
        imgs.append(shoot())
    score(21, 17)
    m.close_game()
    m.next_game()
    g._update_score_ui()
    steps(60)
    imgs.append(shoot())
    score(19, 20, "A")
    steps(60)
    imgs.append(shoot())
    m.games.update(P=2, A=0)
    g._match_end("P")
    steps(120)
    imgs.append(shoot())
    sheet("hud", imgs, 2)


ALL = ["stance", "prep", "body", "face", "racket", "shuttle", "arena", "crowd", "hud"]
names = sys.argv[2:] or ALL
if names != ["hud"]:
    studio()
for nm in sorted(names, key=ALL.index):
    if nm == "hud" and names != ["hud"]:
        print("run 'hud' on its own")
        continue
    globals()["do_" + nm]()
