"""Every gameplay number and shot name in one place."""

TIME_SCALE = 0.80            # simulated seconds per real second
PHYS_DT = 1.0 / 120.0        # shuttle integration step (same as the solvers: predictions are exact)

# ---------------------------------------------------------------- stamina
# A trained player keeps attacking through a long rally: a dozen full jump smashes in a row with normal footwork, half of
# that when every step is sprinted (tests: Rules.test_stamina_lasts_for_a_long_attack).
MAX_STAMINA = 100.0
JUMP_COST = 3.0
COST = dict(clear=4, flat_clear=4, lift=3, push=3, drop=2, net=1, block=2, drive=3, smash=6, jump_smash=7,
            serve_high=1, serve_short=1, dive=8, dive_lift=0)
REGEN_STILL, REGEN_MOVING = 14.5, 7.0
SPRINT_DRAIN = 5.0

# ---------------------------------------------------------------- shots
SHOT_NAMES = dict(clear="高远球", flat_clear="平高球", lift="挑球", push="推后场", drop="吊球", net="放网",
                  block="挡网", drive="平抽", smash="杀球！", jump_smash="跳杀！！", serve_high="发高远球",
                  serve_short="发网前球", dive_lift="鱼跃救球！")
AIR_NAMES = dict(clear="起跳高远", flat_clear="起跳平高", drop="起跳吊球")
SHOT_COLORS = dict(smash=(1.0, 0.55, 0.15, 1), jump_smash=(1.0, 0.3, 0.2, 1), drop=(0.45, 0.9, 1.0, 1),
                   net=(0.45, 0.9, 1.0, 1), block=(0.45, 0.9, 1.0, 1), dive_lift=(0.24, 0.95, 0.84, 1),
                   flat_clear=(0.75, 1.0, 0.55, 1))
SMASHES = ("smash", "jump_smash")
# landing depth (short, normal, deep) when the player taps S / nothing / W
DEPTH = dict(clear=(5.15, 5.85, 6.3), flat_clear=(5.0, 5.75, 6.2), lift=(5.0, 5.7, 6.25), push=(4.2, 5.0, 5.7),
             smash=(2.9, 3.9, 4.9), jump_smash=(2.6, 3.4, 4.4), drop=(1.15, 1.7, 2.4), net=(0.5, 0.75, 1.05),
             block=(0.9, 1.3, 1.9), drive=(3.6, 4.6, 5.5))
AIM_X = 2.0                  # lateral target when tapping A / D
AIM_WINDOW = 0.28            # a direction tapped this long before the shot key still counts

SMASH_SPEED = (52.0, 56.0)   # m/s: ~187 km/h, up to ~389 km/h with a full charge
JUMP_SPEED = (60.0, 58.0)    # m/s: ~216 km/h, up to ~425 km/h
CHARGE_TIME = 0.45           # seconds of holding K for a full charge
AIR_CHARGE_TIME = 0.30       # ... while airborne (there is less time)
CHARGE_EXTRA = 3.0           # extra stamina at full charge

# ---------------------------------------------------------------- hitting
REACH = 1.30                 # body-zone radius
CONTACT_R = 0.95             # radius around the clip's real contact point
FULL_STRETCH = 0.35          # m: a stretched stroke reaches this far beyond the body zone
STRETCH = 0.10               # m: a shuttle this far out of reach (see REACH_BALL in hitting.py) is still worth trying
HIT_GAP = 0.30               # m: the shuttle is hit when racket head and shuttle really are this close
MIN_SWING = 0.085            # s: even the shortest reflex swing takes this long
SWING_RATE = 1.35            # fastest playing speed of a swing; what is left is cut from the backswing
LATE_FRAMES = 3              # racket and shuttle may still find each other this many frames after the ideal moment
SWING_WAIT = 0.8             # computer: a swing with no shuttle on its way expires after this long
SWING_LOOKAHEAD = 1.35       # how far ahead the meeting point of racket and shuttle is searched

# ---- the human's keys (simulated seconds)
SWING_PACE = 0.95            # the swing starts so late that it is played at this speed (1 = as animated): the racket
                             # goes up at once, the stroke itself never drags.  Pressed earlier it waits as an intent
SWING_BACK = 0.45            # K let go with more time than this left: back to an intent, run on
CHARGE_WINDOW = 0.75         # ... with K held down: time to load and charge a smash
CHARGE_PRESS = 0.10          # K held longer than this (real time) is a charge, shorter is a tap
WHIP_TIME = 0.06             # last part of the swing: always at full speed, no longer changeable
LATE_CONTACT = 0.10          # the shuttle can still be hit this long after the ideal contact moment
FOLLOW_CANCEL = 0.08         # after contact: from now on a new shot may start ...
RUN_CANCEL = 0.11            # ... and running breaks off the follow-through
AIR_SWING_SPEED = 1.2
# how loud the racket cuts the air before each stroke (smashes: see Hitting._whoosh)
SWING_VOLUME = {"clear": 0.34, "smash": 0.34, "jump_smash": 0.34, "bh_high": 0.30, "drive": 0.32, "bh_drive": 0.30,
                "lift": 0.26, "bh_lift": 0.26, "drop": 0.20, "net": 0.10}
INPUT_BUFFER = 0.40          # a key pressed a little too early is kept this long
SERVE_BUFFER = 0.80          # ... and during the own serve
AIR_BUFFER = 0.25            # jump / dive pressed this long before landing
SWING_RUN, CHARGE_RUN = 0.95, 0.90      # running speed during the backswing / while charging

# ---------------------------------------------------------------- movement
RUN_SPEED = 5.4
SPRINT = 1.28
ACCEL = 30.0                 # computer players
HUMAN_ACCEL = 58.0           # the human: legs answer the keys at once ...
HUMAN_BRAKE = 85.0           # ... and stop or turn round even faster
AIR_ACCEL = 5.0              # little steering while airborne
JUMP_H = 0.55                # apex height (m)
JUMP_CROUCH = 0.055          # loading time before take-off
JUMP_G = 9.81
LAND_LAG = 0.14              # seconds of reduced speed after landing

# position assist: small automatic adjusting steps toward the hitting spot (never against the keys)
ASSIST = {"第三人称": dict(range=0.75, speed=2.4, blend=0.18, reach=0.0, lunge=2.9),
          "第一人称": dict(range=1.55, speed=3.0, blend=0.42, reach=0.22, lunge=3.6)}
AI_LUNGE = 2.7               # same final adjusting step for the computer players
DOUBLES_ERRORS = 0.50        # doubles: share of their singles errors the opponents make (sets the balance)

# ---------------------------------------------------------------- dive
DIVE_BURST = 7.4             # initial horizontal lunge speed (m/s)
DIVE_SOFT = 0.25             # share of it that is left when the shuttle is almost within reach
DIVE_DUR = 0.94
DIVE_ACTIVE = 0.42
DIVE_MIN = 0.10              # s: the racket needs this long to get from the stance to the shuttle
DIVE_REACH = 0.95            # m: the racket can be led this far from the stretched dive pose
DIVE_GAP = 0.30              # m: the shuttle is saved when racket head and shuttle really are this close

# ---------------------------------------------------------------- match formats: points, games to win
FORMATS = {"11分 · 一局": (11, 1), "21分 · 一局": (21, 1), "21分 · 三局两胜": (21, 2)}
