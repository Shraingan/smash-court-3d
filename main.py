"""极速羽球 3D — entry point."""
import os
import sys

from panda3d.core import loadPrcFileData

loadPrcFileData("", """
window-title 极速羽球 3D · Smash Court
win-size 1600 900
framebuffer-multisample 1
multisamples 4
sync-video 1
textures-power-2 none
audio-library-name p3openal_audio
notify-level warning
default-directnotify-level warning
show-frame-rate-meter 0
""")
if getattr(sys, "frozen", False):
    # PyInstaller build: point Panda3D at its bundled display/audio plugins
    _pd = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(sys.executable)), "panda3d")
    loadPrcFileData("", "plugin-path %s\nload-display pandagl\n" % _pd.replace("\\", "/"))
if "--fps" in sys.argv:
    loadPrcFileData("", "show-frame-rate-meter 1")


def main():
    from game.app import Game
    app = Game(splash=True)
    if "--selftest" in sys.argv:
        # auto-start a match, save screenshots, then quit (used for verification)
        out = sys.argv[sys.argv.index("--selftest") + 1]
        state = {"n": 0}

        def tick(task):
            if not app.ready:               # the opening animation is still running
                return task.cont
            state["n"] += 1
            n = state["n"]
            if n == 90:
                app.win.saveScreenshot(Filename.fromOsSpecific(os.path.join(out, "selftest_menu.png")))
                app.start_match()
            if n == 300:
                app.win.saveScreenshot(Filename.fromOsSpecific(os.path.join(out, "selftest_game.png")))
                app.on_shot("clear")
            if n == 480:
                app.win.saveScreenshot(Filename.fromOsSpecific(os.path.join(out, "selftest_game2.png")))
                print("SELFTEST OK fps=%.1f" % ClockObject.getGlobalClock().getAverageFrameRate(), flush=True)
                app.userExit()
            return task.cont

        from panda3d.core import Filename, ClockObject
        app.taskMgr.add(tick, "selftest")
    app.run()


if __name__ == "__main__":
    main()
