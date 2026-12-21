"""Pro Tournament Courtside Officials, Player Gear Zones, and TV Broadcast Equipment.

Builds courtside championship props cleanly outside the player clearance zone
[-4.1, +4.1] x [-8.1, +8.1] and inside the perimeter A-boards (x=+-6.8, y=+-9.6).
"""
import math
from panda3d.core import (
    Mat3,
    NodePath,
    Quat,
    TextNode,
    TransparencyAttrib,
    Vec3,
)

try:
    from . import meshes as M
    from . import shaders as S
    from .physics import HALF_L, HALF_W_D
except ImportError:
    from game import meshes as M
    from game import shaders as S
    from game.physics import HALF_L, HALF_W_D


# ------------------------------------------------------------------ Palette
OBSIDIAN = (0.07, 0.08, 0.11, 1.0)
SLATE_DARK = (0.12, 0.13, 0.17, 1.0)
GUNMETAL = (0.22, 0.24, 0.30, 1.0)
SILVER = (0.76, 0.79, 0.85, 1.0)
SILVER_BRIGHT = (0.86, 0.88, 0.93, 1.0)

VIOLET_DEEP = (0.19, 0.11, 0.34, 1.0)
VIOLET_MID = (0.31, 0.18, 0.52, 1.0)
LAVENDER = (0.64, 0.54, 0.90, 1.0)
GOLD = (0.88, 0.72, 0.32, 1.0)
GOLD_SOFT = (0.94, 0.82, 0.48, 1.0)

NAVY_BLAZER = (0.09, 0.13, 0.26, 1.0)
NAVY_LAPEL = (0.06, 0.09, 0.19, 1.0)
PLUM_POLO = (0.15, 0.12, 0.29, 1.0)
WHITE_CRISP = (0.95, 0.96, 0.98, 1.0)
SLACKS = (0.10, 0.11, 0.14, 1.0)
SHOE_DARK = (0.06, 0.06, 0.08, 1.0)
VEST_DARK = (0.11, 0.12, 0.15, 1.0)

SCREEN_GLOW = (0.44, 0.84, 0.97, 1.0)
SCREEN_UI = (0.76, 0.66, 0.98, 1.0)
GAUGE_GLASS = (0.66, 0.88, 0.98, 0.22)
GAUGE_LINE = (0.58, 0.96, 1.00, 0.96)
TALLY_RED = (1.00, 0.13, 0.15, 1.0)

SKINS = [
    (0.92, 0.75, 0.61, 1.0),
    (0.86, 0.68, 0.53, 1.0),
    (0.75, 0.56, 0.42, 1.0),
    (0.95, 0.80, 0.67, 1.0),
    (0.64, 0.46, 0.34, 1.0),
    (0.89, 0.72, 0.58, 1.0),
]
HAIRS = [
    (0.08, 0.07, 0.06, 1.0),
    (0.18, 0.13, 0.09, 1.0),
    (0.10, 0.09, 0.09, 1.0),
    (0.32, 0.24, 0.16, 1.0),
    (0.07, 0.06, 0.06, 1.0),
    (0.45, 0.45, 0.48, 1.0),
]

# ------------------------------------------------------------------ Material tiers
# Shared (u_gloss, u_spec) tiers so flattenStrong() merges static Geoms cleanly.
MATTE = (12.0, 0.08)   # uniforms, hair, skin, dark plastic, towels
SATIN = (40.0, 0.28)   # painted frames, chairs, camera bodies, bottles
METAL = (85.0, 0.65)   # aluminum umpire legs, lenses, chrome fittings


# ------------------------------------------------------------------ Geometry helpers
def _quat_from_z(z_dir):
    """Build a Panda3D Quat whose local +Z axis maps to unit vector z_dir."""
    z = Vec3(z_dir)
    if z.lengthSquared() < 1e-12:
        return Quat.identQuat()
    z.normalize()
    ref = Vec3(0, 1, 0) if abs(z.y) < 0.9 else Vec3(1, 0, 0)
    x = ref.cross(z)
    x.normalize()
    y = z.cross(x)
    y.normalize()
    q = Quat()
    q.setFromMatrix(Mat3(x, y, z))
    return q


def _cyl_between(parent, p0, p1, r, color, segs=10, name="strut", gloss=None):
    """Capped cylinder connecting local p0 -> p1."""
    a, b = Vec3(p0), Vec3(p1)
    d = b - a
    length = d.length()
    if length < 1e-5:
        return None
    np = M.cylinder(r, length, segs, color, name)
    np.reparentTo(parent)
    np.setPos(a)
    np.setQuat(_quat_from_z(d))
    if gloss is not None:
        S.glossy(np, gloss[0], gloss[1])
    return np


def _limb(parent, p0, p1, r0, r1, color, segs=10, name="limb", mid=None):
    """Tapered capsule limb from p0 (z=0) to p1 (z=-length)."""
    a, b = Vec3(p0), Vec3(p1)
    d = b - a
    length = d.length()
    if length < 1e-5:
        return None
    np = M.capsule(length, r0, r1, segs, color, name, mid=mid)
    np.reparentTo(parent)
    np.setPos(a)
    np.setQuat(_quat_from_z(-d))
    return np


def _heading_toward(src_xy, dst_xy):
    """Panda3D heading (deg) so local +Y at src_xy points toward dst_xy."""
    dx = dst_xy[0] - src_xy[0]
    dy = dst_xy[1] - src_xy[1]
    return math.degrees(math.atan2(-dx, dy))


def _make_label(parent, text, color, pos, hpr, max_w, scale_cap, font=None, name="lbl"):
    """Unlit crisp label baked from a TextNode into static geometry."""
    tn = TextNode(name)
    tn.setText(text)
    tn.setAlign(TextNode.ACenter)
    tn.setTextColor(*color)
    if font is not None:
        tn.setFont(font)
    w = max(0.1, tn.getWidth())
    sc = min(scale_cap, max_w / w)
    np = NodePath(tn.generate())
    np.reparentTo(parent)
    np.setPos(pos)
    np.setHpr(hpr)
    np.setScale(sc)
    np.setShaderOff(1)
    np.setLightOff(1)
    np.setDepthOffset(1)
    return np


def _add_head_details(pivot, skin, hair, headset=False, cap_color=None, cap_backward=False):
    """Build a sculpted head centered slightly above pivot (z = 0.09)."""
    # Sculpted cranium + subtle jaw taper
    head = M.loft(
        [
            (0.015, 0.048, 0.056, 0.0, 0.010),
            (0.048, 0.072, 0.084, 0.0, 0.008),
            (0.095, 0.082, 0.094, 0.0, 0.002),
            (0.145, 0.080, 0.091, 0.0, -0.002),
            (0.185, 0.062, 0.072, 0.0, -0.004),
            (0.205, 0.028, 0.032, 0.0, -0.005),
        ],
        segs=14,
        color=skin,
        name="head",
    )
    head.reparentTo(pivot)
    # Nose bridge + ears
    nose = M.ellipsoid(0.013, 0.020, 0.022, 8, 6, skin, "nose")
    nose.reparentTo(pivot)
    nose.setPos(0.0, 0.092, 0.095)
    for sx in (-1, 1):
        ear = M.ellipsoid(0.014, 0.018, 0.026, 8, 5, skin, "ear")
        ear.reparentTo(pivot)
        ear.setPos(sx * 0.082, -0.004, 0.100)
        # Subtle eyes
        eye = M.ellipsoid(0.010, 0.006, 0.008, 6, 4, (0.09, 0.08, 0.09, 1.0), "eye")
        eye.reparentTo(pivot)
        eye.setPos(sx * 0.030, 0.086, 0.114)
        brow = M.box(0.026, 0.008, 0.007, hair, "brow")
        brow.reparentTo(pivot)
        brow.setPos(sx * 0.030, 0.088, 0.130)

    # Hair volume (back + crown + side temples)
    crown = M.ellipsoid(0.088, 0.098, 0.080, 14, 7, hair, "hair_crown", zmin=-0.15)
    crown.reparentTo(pivot)
    crown.setPos(0.0, -0.010, 0.132)
    back_hair = M.ellipsoid(0.082, 0.068, 0.068, 12, 6, hair, "hair_back")
    back_hair.reparentTo(pivot)
    back_hair.setPos(0.0, -0.042, 0.102)

    if cap_color is not None:
        dome = M.ellipsoid(0.091, 0.100, 0.068, 14, 6, cap_color, "cap_dome", zmin=0.0)
        dome.reparentTo(pivot)
        dome.setPos(0.0, -0.004, 0.138)
        brim_y = -0.095 if cap_backward else 0.098
        brim_p = 10.0 if cap_backward else -10.0
        brim = M.ellipsoid(0.078, 0.064, 0.009, 12, 4, cap_color, "cap_brim")
        brim.reparentTo(pivot)
        brim.setPos(0.0, brim_y, 0.145)
        brim.setP(brim_p)

    if headset:
        # Pro tournament comms band + earcup + slim mic boom
        band_pts = [
            Vec3(0.092 * math.cos(a), -0.006, 0.105 + 0.112 * math.sin(a))
            for a in [math.pi * i / 10 for i in range(11)]
        ]
        band = M.tube_path(band_pts, 0.007, 6, OBSIDIAN, "hs_band")
        band.reparentTo(pivot)
        for sx in (-1, 1):
            cup = M.ellipsoid(0.018, 0.028, 0.032, 8, 5, SLATE_DARK, "hs_cup")
            cup.reparentTo(pivot)
            cup.setPos(sx * 0.092, -0.006, 0.104)
            trim = M.ellipsoid(0.010, 0.020, 0.024, 8, 4, SILVER, "hs_trim")
            trim.reparentTo(pivot)
            trim.setPos(sx * 0.104, -0.006, 0.104)
        boom = M.tube_path(
            [Vec3(-0.092, 0.006, 0.092), Vec3(-0.082, 0.065, 0.072), Vec3(-0.026, 0.105, 0.066)],
            0.0035,
            5,
            OBSIDIAN,
            "hs_boom",
        )
        boom.reparentTo(pivot)
        tip = M.ellipsoid(0.009, 0.012, 0.009, 6, 4, OBSIDIAN, "hs_tip")
        tip.reparentTo(pivot)
        tip.setPos(-0.024, 0.107, 0.066)


def _add_shoe(parent, pos, color=SHOE_DARK, length=0.22, width=0.085, height=0.065, gloss=SATIN):
    """Sculpted shoe centered horizontally at pos with sole on pos.z."""
    np = M.loft(
        [
            (0.0, width * 0.48, length * 0.48, 0.0, 0.0),
            (height * 0.28, width * 0.50, length * 0.50, 0.0, 0.004),
            (height * 0.65, width * 0.44, length * 0.43, 0.0, -0.012),
            (height, width * 0.34, length * 0.28, 0.0, -0.035),
        ],
        segs=12,
        color=color,
        name="shoe",
        power=2.5,
    )
    np.reparentTo(parent)
    np.setPos(pos)
    if gloss is not None:
        S.glossy(np, gloss[0], gloss[1])
    return np


# ------------------------------------------------------------------ 1. Umpire High-Chair & Umpire
def _build_umpire_station(static_root, anim_root, font=None):
    """Elevated Championship Umpire High-Chair + Detailed Seated Umpire at (+4.55, 0.0).

    Local +Y faces -X (toward court). All parts stay within local y <= +0.41
    so world x >= 4.14 (safely outside the 4.10 clearance boundary).
    """
    u = static_root.attachNewNode("umpire_station")
    u.setPos(4.55, 0.0, 0.0)
    u.setH(90.0)

    chair = u.attachNewNode("umpire_chair")
    metal_gloss = METAL
    dark_gloss = SATIN

    # Floor runner rails (obsidian + silver end-caps)
    for sx in (-1, 1):
        rail = M.box(0.055, 0.78, 0.036, OBSIDIAN, "u_rail")
        rail.reparentTo(chair)
        rail.setPos(sx * 0.34, -0.03, 0.018)
        S.glossy(rail, *dark_gloss)
        for ey in (-0.42, 0.36):
            cap = M.box(0.060, 0.032, 0.040, SILVER, "u_cap")
            cap.reparentTo(chair)
            cap.setPos(sx * 0.34, ey, 0.020)
            S.glossy(cap, *metal_gloss)

    # A-frame metallic-silver main legs & top seat frame
    for sx in (-1, 1):
        x0, x1 = sx * 0.34, sx * 0.28
        _cyl_between(chair, (x0, 0.33, 0.03), (x1, 0.20, 1.44), 0.022, SILVER, 10, "u_fleg", metal_gloss)
        _cyl_between(chair, (x0, -0.39, 0.03), (x1, -0.23, 1.44), 0.022, SILVER, 10, "u_rleg", metal_gloss)
        # Top side rail under seat
        _cyl_between(chair, (x1, -0.24, 1.44), (x1, 0.21, 1.44), 0.019, SILVER, 8, "u_toprail", metal_gloss)
        # Diagonal brace on rear-side
        _cyl_between(chair, (x0, -0.35, 0.16), (x1, 0.16, 1.12), 0.012, GUNMETAL, 8, "u_brace", dark_gloss)

    # Cross-beams connecting left/right A-frames
    for z, yf, yr in ((0.18, 0.31, -0.37), (0.98, 0.24, -0.28), (1.44, 0.20, -0.23)):
        _cyl_between(chair, (-0.31, yf, z), (0.31, yf, z), 0.015, GUNMETAL, 8, "u_xf", dark_gloss)
        _cyl_between(chair, (-0.31, yr, z), (0.31, yr, z), 0.015, GUNMETAL, 8, "u_xr", dark_gloss)

    # Side ladder rungs on the +X (North) side so South camera sees clean skirt + silver rungs peek
    # Plus rear ladder rungs along -Y for visual accessibility
    for z in (0.32, 0.62, 0.92, 1.22):
        f = (z - 0.03) / (1.44 - 0.03)
        x_side = 0.34 + (0.28 - 0.34) * f
        yf = 0.33 + (0.20 - 0.33) * f
        yr = -0.39 + (-0.23 - (-0.39)) * f
        _cyl_between(chair, (x_side, yr, z), (x_side, yf, z), 0.014, SILVER_BRIGHT, 8, "u_rung", metal_gloss)
        tread = M.box(0.036, (yf - yr) * 0.72, 0.010, OBSIDIAN, "u_tread")
        tread.reparentTo(chair)
        tread.setPos(x_side, 0.5 * (yf + yr), z + 0.012)

    # Dark-violet & gold tournament skirt panel wrapping base (front + South side + rear)
    # Front panel (faces +Y = court)
    f_skirt = M.box(0.60, 0.024, 0.80, VIOLET_DEEP, "u_skirt_f")
    f_skirt.reparentTo(chair)
    f_skirt.setPos(0.0, 0.275, 0.56)
    f_skirt.setP(-5.2)
    S.glossy(f_skirt, *SATIN)
    for dz, col, h in ((0.385, GOLD, 0.026), (-0.385, GOLD, 0.026), (0.345, LAVENDER, 0.012)):
        trim = M.box(0.604, 0.028, h, col, "u_trim_f")
        trim.reparentTo(chair)
        trim.setPos(0.0, 0.275 - dz * 0.091, 0.56 + dz)
        trim.setP(-5.2)
        S.glossy(trim, *METAL)

    # South-facing side panel (-X local = facing South gameplay camera!)
    s_skirt = M.box(0.024, 0.60, 0.78, VIOLET_DEEP, "u_skirt_s")
    s_skirt.reparentTo(chair)
    s_skirt.setPos(-0.312, -0.03, 0.56)
    s_skirt.setR(2.5)
    S.glossy(s_skirt, *SATIN)
    for dz, col, h in ((0.375, GOLD, 0.024), (-0.375, GOLD, 0.024), (0.335, LAVENDER, 0.011)):
        trim = M.box(0.028, 0.604, h, col, "u_trim_s")
        trim.reparentTo(chair)
        trim.setPos(-0.312 + dz * 0.043, -0.03, 0.56 + dz)
        trim.setR(2.5)
        S.glossy(trim, *METAL)

    # Rear modesty panel (-Y local)
    r_skirt = M.box(0.60, 0.022, 0.78, VIOLET_DEEP, "u_skirt_r")
    r_skirt.reparentTo(chair)
    r_skirt.setPos(0.0, -0.325, 0.56)
    r_skirt.setP(6.4)

    # Crisp gold "SMASH OPEN" tournament branding baked into static geometry
    u_labels = anim_root.attachNewNode("umpire_labels")
    u_labels.setPos(4.55, 0.0, 0.0)
    u_labels.setH(90.0)
    _make_label(
        u_labels,
        "SMASH OPEN",
        GOLD_SOFT,
        Vec3(0.0, 0.296, 0.55),
        Vec3(180.0, 5.2, 0.0),
        max_w=0.52,
        scale_cap=0.095,
        font=font,
        name="u_brand_f",
    )
    _make_label(
        u_labels,
        "SMASH OPEN",
        GOLD_SOFT,
        Vec3(-0.334, -0.03, 0.55),
        Vec3(-90.0, -2.5, 0.0),
        max_w=0.52,
        scale_cap=0.092,
        font=font,
        name="u_brand_s",
    )
    u_labels.flattenStrong()

    # Footrest bar (local y = +0.355 -> world x = 4.195)
    for sx in (-1, 1):
        _cyl_between(chair, (sx * 0.295, 0.24, 1.00), (sx * 0.26, 0.355, 0.99), 0.014, SILVER, 8, "u_fr_arm", metal_gloss)
    _cyl_between(chair, (-0.265, 0.355, 0.99), (0.265, 0.355, 0.99), 0.016, SILVER, 10, "u_fr_bar", metal_gloss)
    fpad = M.box(0.46, 0.055, 0.018, OBSIDIAN, "u_fr_pad")
    fpad.reparentTo(chair)
    fpad.setPos(0.0, 0.355, 1.004)

    # Ergonomic contoured seat pan (seat z = 1.48)
    base_plate = M.box(0.56, 0.48, 0.035, SLATE_DARK, "u_baseplate")
    base_plate.reparentTo(chair)
    base_plate.setPos(0.0, -0.01, 1.455)
    seat = M.loft(
        [
            (1.465, 0.265, 0.225),
            (1.485, 0.275, 0.235),
            (1.505, 0.255, 0.215),
        ],
        segs=18,
        color=OBSIDIAN,
        name="u_seat",
        power=3.0,
    )
    seat.reparentTo(chair)
    seat.setY(-0.01)
    S.glossy(seat, *SATIN)
    # Seat side bolsters (violet accent)
    for sx in (-1, 1):
        bol = M.box(0.045, 0.41, 0.045, VIOLET_MID, "u_seat_bol")
        bol.reparentTo(chair)
        bol.setPos(sx * 0.255, -0.01, 1.500)

    # Ergonomic backrest
    back_shell = M.loft(
        [
            (1.52, 0.26, 0.036, 0.0, -0.22),
            (1.74, 0.27, 0.042, 0.0, -0.24),
            (1.96, 0.24, 0.038, 0.0, -0.25),
            (2.04, 0.17, 0.030, 0.0, -0.245),
        ],
        segs=16,
        color=OBSIDIAN,
        name="u_back",
        power=3.0,
    )
    back_shell.reparentTo(chair)
    S.glossy(back_shell, *SATIN)
    # Backrest lavender piping & rear gold accent stripe
    for sx in (-1, 1):
        _cyl_between(chair, (sx * 0.255, -0.22, 1.53), (sx * 0.235, -0.25, 1.98), 0.014, VIOLET_MID, 8, "u_btrim")
        _cyl_between(chair, (sx * 0.22, -0.22, 1.46), (sx * 0.22, -0.25, 1.66), 0.016, SILVER, 8, "u_bsup", metal_gloss)
    gstripe = M.box(0.32, 0.012, 0.022, GOLD, "u_bstripe")
    gstripe.reparentTo(chair)
    gstripe.setPos(0.0, -0.285, 1.90)
    S.glossy(gstripe, *METAL)

    # Armrests (left & right)
    for sx in (-1, 1):
        _cyl_between(chair, (sx * 0.28, -0.14, 1.46), (sx * 0.295, -0.14, 1.71), 0.014, SILVER, 8, "u_arm_r", metal_gloss)
        _cyl_between(chair, (sx * 0.28, 0.16, 1.46), (sx * 0.295, 0.16, 1.71), 0.014, SILVER, 8, "u_arm_f", metal_gloss)
        pad = M.box(0.068, 0.39, 0.034, OBSIDIAN, "u_armpad")
        pad.reparentTo(chair)
        pad.setPos(sx * 0.295, 0.01, 1.725)
        S.glossy(pad, *SATIN)

    # Digital scoring console / tablet on articulated silver swing-arm (umpire's right = +X)
    _cyl_between(chair, (0.295, 0.19, 1.72), (0.27, 0.30, 1.75), 0.010, SILVER, 8, "u_tab_arm1", metal_gloss)
    _cyl_between(chair, (0.27, 0.30, 1.75), (0.19, 0.32, 1.79), 0.009, SILVER, 8, "u_tab_arm2", metal_gloss)
    tablet = u.attachNewNode("umpire_tablet")
    tablet.setPos(0.18, 0.32, 1.81)
    tablet.setHpr(22.0, -34.0, 0.0)
    bezel = M.box(0.25, 0.018, 0.175, OBSIDIAN, "u_tab_bezel")
    bezel.reparentTo(tablet)
    S.glossy(bezel, *SATIN)
    rim = M.box(0.258, 0.012, 0.182, SILVER, "u_tab_rim")
    rim.reparentTo(tablet)
    rim.setY(0.004)
    # Glowing cyan-lavender screen (faces -Y toward umpire and visible from angles)
    scr = M.quad(0.224, 0.148, SCREEN_GLOW, "u_tab_scr")
    scr.reparentTo(tablet)
    scr.setP(90.0)
    scr.setY(-0.011)
    S.unlit(scr)
    # Subtle unlit UI header & score bars on screen
    hdr = M.quad(0.214, 0.024, SCREEN_UI, "u_tab_hdr")
    hdr.reparentTo(tablet)
    hdr.setP(90.0)
    hdr.setPos(0.0, -0.0125, 0.054)
    S.unlit(hdr)
    for bx in (-0.055, 0.055):
        card = M.quad(0.088, 0.068, (0.90, 0.96, 1.0, 1.0), "u_tab_card")
        card.reparentTo(tablet)
        card.setP(90.0)
        card.setPos(bx, -0.0125, -0.006)
        S.unlit(card)

    # Slim curved gooseneck microphone on left front (-X)
    mic_pts = [
        Vec3(-0.275, 0.19, 1.73),
        Vec3(-0.275, 0.27, 1.80),
        Vec3(-0.240, 0.32, 1.91),
        Vec3(-0.165, 0.33, 1.99),
        Vec3(-0.085, 0.30, 2.01),
    ]
    goose = M.tube_path(mic_pts, 0.0055, 6, GUNMETAL, "u_mic_neck")
    goose.reparentTo(chair)
    S.glossy(goose, *METAL)
    mic_ring = M.ellipsoid(0.009, 0.009, 0.009, 8, 5, SILVER, "u_mic_ring")
    mic_ring.reparentTo(chair)
    mic_ring.setPos(-0.095, 0.305, 2.008)
    mic_foam = M.ellipsoid(0.015, 0.024, 0.015, 10, 6, OBSIDIAN, "u_mic_foam")
    mic_foam.reparentTo(chair)
    mic_foam.setPos(-0.072, 0.292, 2.012)
    mic_foam.setH(28.0)

    # ---------------- Detailed Seated Umpire ----------------
    ump = u.attachNewNode("umpire_body")

    # Pelvis / seated hips
    hips = M.ellipsoid(0.175, 0.135, 0.095, 14, 7, SLACKS, "u_hips")
    hips.reparentTo(ump)
    hips.setPos(0.0, -0.04, 1.545)

    # Tailored dark navy tournament blazer torso
    torso = M.loft(
        [
            (1.52, 0.165, 0.118, 0.0, -0.045),
            (1.66, 0.158, 0.112, 0.0, -0.045),
            (1.82, 0.188, 0.122, 0.0, -0.040),
            (1.94, 0.205, 0.112, 0.0, -0.038),
            (1.99, 0.135, 0.084, 0.0, -0.035),
            (2.02, 0.068, 0.062, 0.0, -0.032),
        ],
        segs=18,
        color=NAVY_BLAZER,
        name="u_blazer",
        power=2.4,
    )
    torso.reparentTo(ump)
    S.glossy(torso, *MATTE)

    # Crisp white collared shirt V-front & folded collar
    shirt_v = M.loft(
        [
            (1.76, 0.015, 0.014, 0.0, 0.078),
            (1.88, 0.048, 0.022, 0.0, 0.078),
            (1.97, 0.064, 0.026, 0.0, 0.064),
            (2.015, 0.056, 0.046, 0.0, -0.015),
        ],
        segs=12,
        color=WHITE_CRISP,
        name="u_shirt",
    )
    shirt_v.reparentTo(ump)
    # Collar points
    for sx in (-1, 1):
        col_pt = M.box(0.044, 0.016, 0.034, WHITE_CRISP, "u_collar")
        col_pt.reparentTo(ump)
        col_pt.setPos(sx * 0.036, 0.056, 1.985)
        col_pt.setHpr(sx * -26.0, 14.0, sx * 18.0)

    # Lavender & gold tournament tie
    tie_knot = M.ellipsoid(0.016, 0.014, 0.016, 8, 5, GOLD, "u_tieknot")
    tie_knot.reparentTo(ump)
    tie_knot.setPos(0.0, 0.088, 1.972)
    tie_blade = M.loft(
        [
            (1.74, 0.008, 0.007, 0.0, 0.085),
            (1.78, 0.022, 0.008, 0.0, 0.088),
            (1.96, 0.013, 0.008, 0.0, 0.090),
        ],
        segs=8,
        color=LAVENDER,
        name="u_tie",
    )
    tie_blade.reparentTo(ump)
    tie_bar = M.box(0.032, 0.006, 0.008, GOLD, "u_tiebar")
    tie_bar.reparentTo(ump)
    tie_bar.setPos(0.0, 0.096, 1.855)
    S.glossy(tie_bar, *METAL)

    # Blazer lapels & twin gold buttons + pocket square
    for sx in (-1, 1):
        lapel = M.box(0.036, 0.016, 0.21, NAVY_LAPEL, "u_lapel")
        lapel.reparentTo(ump)
        lapel.setPos(sx * 0.058, 0.082, 1.875)
        lapel.setHpr(sx * -16.0, 6.0, sx * -14.0)
    for bz in (1.71, 1.63):
        btn = M.ellipsoid(0.009, 0.006, 0.009, 8, 4, GOLD, "u_btn")
        btn.reparentTo(ump)
        btn.setPos(0.0, 0.082, bz)
        S.glossy(btn, *METAL)
    psq = M.box(0.036, 0.008, 0.014, LAVENDER, "u_psq")
    psq.reparentTo(ump)
    psq.setPos(-0.105, 0.088, 1.865)
    psq.setH(18.0)

    # Legs (thighs, shins, socks, dress shoes resting on footrest at y = +0.355)
    for sx in (-1, 1):
        hip_p = (sx * 0.105, -0.02, 1.555)
        knee_p = (sx * 0.115, 0.265, 1.525)
        ankle_p = (sx * 0.115, 0.330, 1.065)
        _limb(ump, hip_p, knee_p, 0.072, 0.058, SLACKS, 12, "u_thigh")
        _limb(ump, knee_p, ankle_p, 0.056, 0.042, SLACKS, 12, "u_shin")
        _add_shoe(ump, (sx * 0.115, 0.345, 1.012), SHOE_DARK, length=0.14, width=0.078, height=0.056)

    # Sculpted arms resting naturally on left armrest & poised by scoring tablet
    skin_u = SKINS[0]
    # Left arm (-X): resting on left armrest
    l_sh = (-0.205, -0.035, 1.925)
    l_el = (-0.285, 0.020, 1.755)
    l_wr = (-0.280, 0.205, 1.760)
    _limb(ump, l_sh, l_el, 0.056, 0.046, NAVY_BLAZER, 10, "u_l_ua")
    _limb(ump, l_el, l_wr, 0.045, 0.038, NAVY_BLAZER, 10, "u_l_fa")
    cuff_l = M.ellipsoid(0.038, 0.016, 0.038, 8, 5, WHITE_CRISP, "u_l_cuff")
    cuff_l.reparentTo(ump)
    cuff_l.setPos(-0.280, 0.215, 1.760)
    hand_l = M.ellipsoid(0.032, 0.048, 0.024, 10, 6, skin_u, "u_l_hand")
    hand_l.reparentTo(ump)
    hand_l.setPos(-0.275, 0.252, 1.755)

    # Right arm (+X): forearm angled inward toward the scoring tablet
    r_sh = (0.205, -0.035, 1.925)
    r_el = (0.280, 0.035, 1.755)
    r_wr = (0.220, 0.220, 1.790)
    _limb(ump, r_sh, r_el, 0.056, 0.046, NAVY_BLAZER, 10, "u_r_ua")
    _limb(ump, r_el, r_wr, 0.045, 0.038, NAVY_BLAZER, 10, "u_r_fa")
    cuff_r = M.ellipsoid(0.038, 0.016, 0.038, 8, 5, WHITE_CRISP, "u_r_cuff")
    cuff_r.reparentTo(ump)
    cuff_r.setPos(0.216, 0.230, 1.792)
    hand_r = M.ellipsoid(0.030, 0.046, 0.024, 10, 6, skin_u, "u_r_hand")
    hand_r.reparentTo(ump)
    hand_r.setPos(0.200, 0.262, 1.800)
    hand_r.setH(22.0)

    # Neck (static)
    _cyl_between(ump, (0.0, -0.028, 1.99), (0.0, -0.020, 2.06), 0.044, skin_u, 10, "u_neck")

    # Dedicated animated head pivot (flattened internally to 1 GeomNode, still freely animated)
    umpire_pivot = anim_root.attachNewNode("umpire_head_pivot")
    umpire_pivot.setPos(4.55, 0.0, 0.0)
    umpire_pivot.setH(90.0)
    umpire_head = umpire_pivot.attachNewNode("umpire_head")
    _add_head_details(umpire_head, skin_u, HAIRS[5], headset=True)
    S.glossy(umpire_head, *MATTE)
    umpire_head.flattenStrong()
    umpire_head.setPos(0.0, -0.015, 2.045)
    return umpire_head


# ------------------------------------------------------------------ 2. Service Judge & 1.15m Gauge
def _build_service_judge(static_root, anim_root):
    """Service Judge at (-4.55, 0.0) facing +X + 1.15m Service-Height Gauge at (-4.15, 0.45)."""
    sj = static_root.attachNewNode("service_judge_station")
    sj.setPos(-4.55, 0.0, 0.0)
    sj.setH(-90.0)  # local +Y -> world +X (toward net)

    # Sleek dark tournament official chair (seat z = 0.52)
    chair = sj.attachNewNode("sj_chair")
    metal_gloss = METAL
    for sx in (-1, 1):
        # Sled-frame tubular silver legs
        _cyl_between(chair, (sx * 0.23, -0.25, 0.018), (sx * 0.23, 0.22, 0.018), 0.014, SILVER, 8, "sj_rail", metal_gloss)
        _cyl_between(chair, (sx * 0.23, 0.21, 0.018), (sx * 0.23, 0.19, 0.50), 0.014, SILVER, 8, "sj_fl", metal_gloss)
        _cyl_between(chair, (sx * 0.23, -0.24, 0.018), (sx * 0.23, -0.21, 0.50), 0.014, SILVER, 8, "sj_rl", metal_gloss)
        # Armrests
        _cyl_between(chair, (sx * 0.24, 0.14, 0.50), (sx * 0.25, 0.14, 0.72), 0.011, GUNMETAL, 8, "sj_af")
        _cyl_between(chair, (sx * 0.24, -0.18, 0.50), (sx * 0.25, -0.18, 0.72), 0.011, GUNMETAL, 8, "sj_ar")
        arm = M.box(0.052, 0.34, 0.028, OBSIDIAN, "sj_armpad")
        arm.reparentTo(chair)
        arm.setPos(sx * 0.25, -0.02, 0.73)

    seat = M.loft(
        [(0.495, 0.23, 0.21), (0.525, 0.24, 0.22), (0.540, 0.22, 0.20)],
        segs=16,
        color=OBSIDIAN,
        name="sj_seat",
        power=3.0,
    )
    seat.reparentTo(chair)
    seat.setY(-0.02)
    back = M.loft(
        [
            (0.55, 0.23, 0.032, 0.0, -0.21),
            (0.76, 0.235, 0.036, 0.0, -0.23),
            (0.96, 0.21, 0.032, 0.0, -0.24),
        ],
        segs=14,
        color=OBSIDIAN,
        name="sj_back",
        power=3.0,
    )
    back.reparentTo(chair)
    btrim = M.box(0.36, 0.014, 0.022, VIOLET_MID, "sj_btrim")
    btrim.reparentTo(chair)
    btrim.setPos(0.0, -0.268, 0.88)

    # Seated uniformed service judge (matching dark navy blazer, headset & clipboard)
    body = sj.attachNewNode("sj_body")
    skin_sj = SKINS[1]
    hips = M.ellipsoid(0.165, 0.13, 0.09, 12, 6, SLACKS, "sj_hips")
    hips.reparentTo(body)
    hips.setPos(0.0, -0.04, 0.58)
    torso = M.loft(
        [
            (0.56, 0.155, 0.112, 0.0, -0.045),
            (0.72, 0.150, 0.108, 0.0, -0.040),
            (0.88, 0.180, 0.116, 0.0, -0.030),
            (0.98, 0.192, 0.105, 0.0, -0.025),
            (1.04, 0.064, 0.058, 0.0, -0.018),
        ],
        segs=16,
        color=NAVY_BLAZER,
        name="sj_blazer",
        power=2.4,
    )
    torso.reparentTo(body)
    shirt = M.loft(
        [
            (0.80, 0.014, 0.014, 0.0, 0.082),
            (0.92, 0.045, 0.020, 0.0, 0.078),
            (1.01, 0.052, 0.032, 0.0, 0.040),
        ],
        segs=10,
        color=WHITE_CRISP,
        name="sj_shirt",
    )
    shirt.reparentTo(body)
    tie = M.box(0.026, 0.012, 0.17, LAVENDER, "sj_tie")
    tie.reparentTo(body)
    tie.setPos(0.0, 0.088, 0.895)

    for sx in (-1, 1):
        _limb(body, (sx * 0.10, -0.02, 0.59), (sx * 0.11, 0.25, 0.54), 0.068, 0.054, SLACKS, 10, "sj_th")
        _limb(body, (sx * 0.11, 0.25, 0.54), (sx * 0.11, 0.27, 0.08), 0.052, 0.038, SLACKS, 10, "sj_sh")
        _add_shoe(body, (sx * 0.11, 0.305, 0.0), SHOE_DARK, length=0.16, width=0.076, height=0.054)

    # Arms holding dark tournament clipboard
    _limb(body, (-0.195, -0.02, 0.96), (-0.23, 0.07, 0.78), 0.052, 0.042, NAVY_BLAZER, 10, "sj_lua")
    _limb(body, (-0.23, 0.07, 0.78), (-0.10, 0.24, 0.76), 0.042, 0.034, NAVY_BLAZER, 10, "sj_lfa")
    _limb(body, (0.195, -0.02, 0.96), (0.23, 0.06, 0.78), 0.052, 0.042, NAVY_BLAZER, 10, "sj_rua")
    _limb(body, (0.23, 0.06, 0.78), (0.09, 0.23, 0.77), 0.042, 0.034, NAVY_BLAZER, 10, "sj_rfa")
    for hx in (-0.09, 0.08):
        h = M.ellipsoid(0.028, 0.038, 0.022, 8, 5, skin_sj, "sj_hand")
        h.reparentTo(body)
        h.setPos(hx, 0.255, 0.765)

    # Clipboard with white form sheet & silver clip
    cb = body.attachNewNode("sj_clipboard")
    cb.setPos(0.0, 0.255, 0.785)
    cb.setP(-36.0)
    board = M.box(0.22, 0.29, 0.012, OBSIDIAN, "cb_board")
    board.reparentTo(cb)
    paper = M.box(0.185, 0.245, 0.005, WHITE_CRISP, "cb_paper")
    paper.reparentTo(cb)
    paper.setPos(0.0, -0.005, 0.008)
    clip = M.box(0.075, 0.028, 0.014, SILVER, "cb_clip")
    clip.reparentTo(cb)
    clip.setPos(0.0, 0.125, 0.012)

    _cyl_between(body, (0.0, -0.015, 1.02), (0.0, -0.008, 1.085), 0.042, skin_sj, 10, "sj_neck")
    sj_head = body.attachNewNode("sj_head")
    sj_head.setPos(0.0, -0.005, 1.075)
    sj_head.setP(-4.0)
    _add_head_details(sj_head, skin_sj, HAIRS[1], headset=True)

    # ---------------- Iconic 1.15m Fixed-Height Service Gauge ----------------
    # Placed at x = -4.15, y = 0.45 with weighted base extending slightly toward -X
    # so EVERY vertex stays strictly <= -4.13 (< -4.10 clearance).
    gauge = static_root.attachNewNode("service_height_gauge")
    gauge.setPos(-4.155, 0.45, 0.0)

    g_opaque = gauge.attachNewNode("gauge_opaque")
    # Weighted dark-anodized base offset slightly toward -X (x in [-0.18, +0.025] local -> world [-4.335, -4.13])
    gbase = M.box(0.20, 0.28, 0.028, OBSIDIAN, "g_base")
    gbase.reparentTo(g_opaque)
    gbase.setPos(-0.075, 0.0, 0.014)
    S.glossy(gbase, *SATIN)
    gtrim = M.box(0.204, 0.284, 0.008, VIOLET_MID, "g_btrim")
    gtrim.reparentTo(g_opaque)
    gtrim.setPos(-0.075, 0.0, 0.028)

    # Slender dark-anodized mast centered at local x = -0.005 (world x = -4.16)
    mast = M.cylinder(0.014, 0.985, 12, OBSIDIAN, "g_mast")
    mast.reparentTo(g_opaque)
    mast.setPos(-0.005, 0.0, 0.024)
    S.glossy(mast, *SATIN)
    for cz in (0.04, 0.56, 0.965):
        col = M.cylinder(0.020, 0.026, 12, SILVER, "g_collar")
        col.reparentTo(g_opaque)
        col.setPos(-0.005, 0.0, cz)
        S.glossy(col, *METAL)

    # Aluminum frame holding the transparent glass sight-pane centered at z = 1.15m
    pane_w = 0.36
    pane_h = 0.32
    z_bot = 1.15 - pane_h * 0.5  # 0.99
    z_top = 1.15 + pane_h * 0.5  # 1.31
    # Horizontal bottom/top bars and side rails (in YZ plane at local x = 0)
    bot_bar = M.box(0.018, pane_w + 0.024, 0.018, OBSIDIAN, "g_botbar")
    bot_bar.reparentTo(g_opaque)
    bot_bar.setPos(0.0, 0.0, z_bot)
    top_bar = M.box(0.016, pane_w + 0.024, 0.014, OBSIDIAN, "g_topbar")
    top_bar.reparentTo(g_opaque)
    top_bar.setPos(0.0, 0.0, z_top)
    for sy in (-1, 1):
        rail = M.box(0.016, 0.014, pane_h, GUNMETAL, "g_rail")
        rail.reparentTo(g_opaque)
        rail.setPos(0.0, sy * (pane_w * 0.5 + 0.006), 1.15)
        S.glossy(rail, *METAL)
        # Small gold calibration ticks at exact z = 1.15m on both vertical frame edges
        tick = M.box(0.022, 0.022, 0.014, GOLD, "g_tick")
        tick.reparentTo(g_opaque)
        tick.setPos(0.0, sy * (pane_w * 0.5 + 0.008), 1.15)
        S.glossy(tick, *METAL)

    # Translucent glass sight-pane (kept separate from opaque flattened mesh)
    pane = M.box(0.005, pane_w - 0.004, pane_h - 0.016, GAUGE_GLASS, "g_glass")
    pane.reparentTo(anim_root)
    pane.setPos(-4.155, 0.45, 1.15)
    pane.setTransparency(TransparencyAttrib.MAlpha)
    pane.setTwoSided(True)
    pane.setDepthWrite(False)
    pane.setBin("transparent", 12)
    S.glossy(pane, *METAL)

    # Crisp glowing thin horizontal 1.15m sight-line (unlit)
    g_unlit = gauge.attachNewNode("gauge_unlit")
    sline = M.box(0.009, pane_w - 0.008, 0.0065, GAUGE_LINE, "g_sightline")
    sline.reparentTo(g_unlit)
    sline.setPos(0.0, 0.0, 1.15)
    # Secondary hairline ticks 4cm above/below for authentic optical sight feel
    for dz in (-0.04, 0.04):
        for sy in (-1, 1):
            st = M.box(0.008, 0.036, 0.003, (0.75, 0.92, 1.0, 0.85), "g_subtick")
            st.reparentTo(g_unlit)
            st.setPos(0.0, sy * (pane_w * 0.5 - 0.028), 1.15 + dz)
    S.unlit(g_unlit)


# ------------------------------------------------------------------ 3. Line Judges (6 officials)
def _add_line_judge(parent, pos, heading, idx):
    """Build one compact folding tournament chair + attentive seated line judge.

    Local footprint stays within y in [-0.30, +0.31], x in [-0.25, +0.25] so
    baseline judges at y=+-8.45 stay strictly outside |y| >= 8.14 (> 8.10).
    """
    lj = parent.attachNewNode(f"line_judge_{idx}")
    lj.setPos(pos)
    lj.setH(heading)

    # Compact dark-violet / charcoal X-frame folding tournament chair (seat z = 0.44)
    for sx in (-1, 1):
        x = sx * 0.205
        _cyl_between(lj, (x, -0.25, 0.012), (x, 0.18, 0.44), 0.011, SLATE_DARK, 6, "lj_l1")
        _cyl_between(lj, (x, 0.19, 0.012), (x, -0.22, 0.44), 0.011, SLATE_DARK, 6, "lj_l2")
        _cyl_between(lj, (x, -0.22, 0.43), (x, -0.27, 0.81), 0.011, SLATE_DARK, 6, "lj_bkpost")
    _cyl_between(lj, (-0.205, 0.15, 0.20), (0.205, 0.15, 0.20), 0.009, GUNMETAL, 6, "lj_xf")
    _cyl_between(lj, (-0.205, -0.21, 0.20), (0.205, -0.21, 0.20), 0.009, GUNMETAL, 6, "lj_xr")

    seat = M.box(0.41, 0.37, 0.036, VIOLET_DEEP, "lj_seat")
    seat.reparentTo(lj)
    seat.setPos(0.0, -0.02, 0.445)
    back = M.box(0.41, 0.032, 0.33, VIOLET_DEEP, "lj_back")
    back.reparentTo(lj)
    back.setPos(0.0, -0.245, 0.66)
    back.setP(8.0)
    bbar = M.box(0.414, 0.036, 0.020, LAVENDER, "lj_bbar")
    bbar.reparentTo(lj)
    bbar.setPos(0.0, -0.268, 0.815)

    # Seated Line Judge leaning attentively forward toward the court lines!
    skin = SKINS[idx % len(SKINS)]
    hair = HAIRS[idx % len(HAIRS)]
    has_cap = idx in (1, 4)

    hips = M.ellipsoid(0.155, 0.120, 0.085, 10, 6, SLACKS, "lj_hips")
    hips.reparentTo(lj)
    hips.setPos(0.0, -0.05, 0.505)

    # Torso leaning forward (~14 deg) in dark navy/plum tournament polo
    torso = M.loft(
        [
            (0.49, 0.148, 0.105, 0.0, -0.050),
            (0.65, 0.146, 0.102, 0.0, -0.015),
            (0.80, 0.172, 0.110, 0.0, 0.024),
            (0.90, 0.184, 0.100, 0.0, 0.048),
            (0.95, 0.062, 0.056, 0.0, 0.062),
        ],
        segs=14,
        color=PLUM_POLO,
        name="lj_polo",
        power=2.4,
    )
    torso.reparentTo(lj)
    # Crisp polo collar & lavender shoulder stripe
    collar = M.loft(
        [(0.915, 0.068, 0.062, 0.0, 0.056), (0.955, 0.064, 0.058, 0.0, 0.062)],
        segs=10,
        color=LAVENDER,
        name="lj_collar",
    )
    collar.reparentTo(lj)

    # Legs + shoes (front toe stays at y <= +0.305)
    for sx in (-1, 1):
        hip_p = (sx * 0.095, -0.03, 0.515)
        knee_p = (sx * 0.112, 0.215, 0.485)
        ankle_p = (sx * 0.112, 0.220, 0.065)
        _limb(lj, hip_p, knee_p, 0.064, 0.052, SLACKS, 8, "lj_th")
        _limb(lj, knee_p, ankle_p, 0.048, 0.036, SLACKS, 8, "lj_sh")
        _add_shoe(lj, (sx * 0.112, 0.235, 0.0), SHOE_DARK, length=0.14, width=0.072, height=0.050, gloss=None)

        # Arms leaning forward with hands resting attentively on knees!
        sh_p = (sx * 0.182, 0.045, 0.875)
        el_p = (sx * 0.195, 0.145, 0.675)
        wr_p = (sx * 0.125, 0.215, 0.545)
        _limb(lj, sh_p, el_p, 0.048, 0.040, PLUM_POLO, 8, "lj_ua")
        _limb(lj, el_p, wr_p, 0.038, 0.030, skin, 8, "lj_fa")
        hand = M.ellipsoid(0.026, 0.036, 0.020, 8, 5, skin, "lj_hand")
        hand.reparentTo(lj)
        hand.setPos(sx * 0.118, 0.225, 0.535)

    # Neck & head leaning forward watching the line
    _cyl_between(lj, (0.0, 0.062, 0.94), (0.0, 0.078, 1.00), 0.040, skin, 8, "lj_neck")
    hnode = lj.attachNewNode("lj_head")
    hnode.setPos(0.0, 0.080, 0.990)
    hnode.setHpr(((idx % 3) - 1) * 4.0, -10.0, 0.0)
    _add_head_details(hnode, skin, hair, headset=False, cap_color=(VIOLET_DEEP if has_cap else None))


def _build_line_judges(root):
    """Build 6 line judges grouped and flattened per court side for crisp FPS."""
    specs = {
        "north": [
            ((-2.55, 8.45, 0.0), 180.0, 0),
            ((2.55, 8.45, 0.0), 180.0, 1),
        ],
        "south": [
            ((-2.55, -8.45, 0.0), 0.0, 2),
            ((2.55, -8.45, 0.0), 0.0, 3),
        ],
        "west": [
            ((-4.95, 4.40, 0.0), -90.0, 4),
        ],
        "east": [
            ((4.95, -4.40, 0.0), 90.0, 5),
        ],
    }
    for side, items in specs.items():
        grp = root.attachNewNode(f"line_judges_{side}")
        for pos, heading, idx in items:
            _add_line_judge(grp, pos, heading, idx)


# ------------------------------------------------------------------ 4. Gear Boxes, Shuttle Dispenser, Coach Chairs
def _build_gear_basket(parent, pos, idx):
    """Sleek dark-obsidian / lavender-trimmed player equipment basket with towels, bottles & racket bag."""
    b = parent.attachNewNode(f"gear_basket_{idx}")
    b.setPos(pos)
    b.setH(-90.0)  # local +Y faces +X (toward court)

    # Molded tapered obsidian basket shell (0.56w x 0.40d x 0.34h)
    outer = M.loft(
        [
            (0.00, 0.255, 0.175),
            (0.03, 0.265, 0.185),
            (0.31, 0.285, 0.205),
            (0.34, 0.292, 0.212),
        ],
        segs=20,
        color=OBSIDIAN,
        name="gb_shell",
        power=5.0,
    )
    outer.reparentTo(b)
    S.glossy(outer, *SATIN)

    # Lavender top rim collar & gold front accent strip
    rim = M.loft(
        [(0.322, 0.294, 0.214), (0.346, 0.296, 0.216)],
        segs=20,
        color=LAVENDER,
        name="gb_rim",
        power=5.0,
    )
    rim.reparentTo(b)
    stripe = M.box(0.42, 0.012, 0.022, GOLD, "gb_gold")
    stripe.reparentTo(b)
    stripe.setPos(0.0, 0.206, 0.245)
    S.glossy(stripe, *METAL)

    # Recessed dark interior floor so props sit convincingly inside
    inner = M.box(0.48, 0.33, 0.24, (0.04, 0.04, 0.06, 1.0), "gb_inner")
    inner.reparentTo(b)
    inner.setPos(0.0, 0.0, 0.14)

    # Folded white & lavender towels stacked neatly inside & peeking above rim
    t1 = M.loft(
        [(0.24, 0.135, 0.125), (0.28, 0.142, 0.132), (0.315, 0.132, 0.122)],
        segs=16,
        color=WHITE_CRISP,
        name="gb_towel1",
        power=4.0,
    )
    t1.reparentTo(b)
    t1.setPos(-0.08, 0.02, 0.0)
    t2 = M.loft(
        [(0.31, 0.128, 0.118), (0.355, 0.134, 0.124), (0.382, 0.122, 0.112)],
        segs=16,
        color=LAVENDER if idx == 0 else (0.86, 0.84, 0.96, 1.0),
        name="gb_towel2",
        power=4.0,
    )
    t2.reparentTo(b)
    t2.setPos(-0.075, 0.015, 0.0)
    t2.setH(7.0)

    # Two sport water bottles standing upright on the right side
    bottle_specs = [
        ((0.155, 0.085, 0.20), (0.22, 0.68, 0.88, 1.0), OBSIDIAN),
        ((0.185, -0.055, 0.20), (0.88, 0.90, 0.94, 1.0), VIOLET_MID),
    ]
    for bpos, bcol, capcol in bottle_specs:
        bot = M.loft(
            [
                (0.0, 0.034, 0.034),
                (0.145, 0.036, 0.036),
                (0.185, 0.034, 0.034),
                (0.215, 0.022, 0.022),
                (0.235, 0.022, 0.022),
            ],
            segs=12,
            color=bcol,
            name="gb_bottle",
        )
        bot.reparentTo(b)
        bot.setPos(bpos)
        S.glossy(bot, *SATIN)
        cap = M.cylinder(0.023, 0.032, 10, capcol, "gb_bcap")
        cap.reparentTo(b)
        cap.setPos(bpos[0], bpos[1], bpos[2] + 0.232)
        sp = M.cylinder(0.008, 0.018, 8, WHITE_CRISP, "gb_spout")
        sp.reparentTo(b)
        sp.setPos(bpos[0], bpos[1], bpos[2] + 0.262)

    # Spare racket bag sleeve & racket handle peeking diagonally out of the back-left corner
    bag = b.attachNewNode("gb_racketbag")
    bag.setPos(-0.18, -0.09, 0.24)
    bag.setHpr(24.0, -24.0, 14.0)
    sleeve = M.loft(
        [(0.0, 0.095, 0.042), (0.14, 0.088, 0.038), (0.24, 0.052, 0.030)],
        segs=12,
        color=NAVY_BLAZER,
        name="gb_sleeve",
        power=2.6,
    )
    sleeve.reparentTo(bag)
    # Spare racket shaft + cream overgrip handle + gold butt cap protruding cleanly
    shaft = M.cylinder(0.005, 0.14, 8, NAVY_BLAZER, "gb_rshaft")
    shaft.reparentTo(bag)
    shaft.setZ(0.22)
    grip = M.cylinder(0.015, 0.165, 10, (0.94, 0.92, 0.87, 1.0), "gb_rgrip")
    grip.reparentTo(bag)
    grip.setZ(0.35)
    bcap = M.cylinder(0.0165, 0.018, 10, GOLD, "gb_rbcap")
    bcap.reparentTo(bag)
    bcap.setZ(0.515)
    S.glossy(bcap, *METAL)


def _build_shuttle_dispenser(parent):
    """Standing Shuttlecock Tube Dispenser beside the service judge at (-4.55, -0.75)."""
    sd = parent.attachNewNode("shuttle_dispenser")
    sd.setPos(-4.55, -0.75, 0.0)

    # Weighted obsidian round pedestal base with gold ring
    base = M.cylinder(0.155, 0.034, 18, OBSIDIAN, "sd_base")
    base.reparentTo(sd)
    S.glossy(base, *SATIN)
    gring = M.cylinder(0.158, 0.009, 18, GOLD, "sd_gring")
    gring.reparentTo(sd)
    gring.setZ(0.026)
    S.glossy(gring, *METAL)

    # Brushed-silver stand pole
    pole = M.cylinder(0.015, 0.88, 12, SILVER, "sd_pole")
    pole.reparentTo(sd)
    pole.setZ(0.03)
    S.glossy(pole, *METAL)

    # Angled twin-ring tube holder & crisp white shuttlecock tube
    cradle = sd.attachNewNode("sd_cradle")
    cradle.setPos(0.035, 0.0, 0.72)
    cradle.setR(-12.0)  # tilted slightly toward service judge/court
    for zc in (-0.04, 0.16):
        ring = M.cylinder(0.044, 0.022, 14, VIOLET_DEEP, "sd_ring")
        ring.reparentTo(cradle)
        ring.setZ(zc)
        arm = M.box(0.045, 0.018, 0.018, GUNMETAL, "sd_arm")
        arm.reparentTo(cradle)
        arm.setPos(-0.04, 0.0, zc + 0.011)

    # Crisp white shuttlecock tube (h = 0.40m, r = 0.034m) with violet/gold championship bands
    tube = M.cylinder(0.034, 0.40, 16, WHITE_CRISP, "sd_tube")
    tube.reparentTo(cradle)
    tube.setZ(-0.08)
    S.glossy(tube, *SATIN)
    for zb, bh, col in ((-0.08, 0.025, OBSIDIAN), (0.04, 0.065, VIOLET_DEEP), (0.105, 0.012, GOLD), (0.29, 0.022, LAVENDER)):
        band = M.cylinder(0.0352, bh, 16, col, "sd_tband")
        band.reparentTo(cradle)
        band.setZ(zb)

    # Top feathered shuttlecock peeking out of the open tube
    skirt = M.loft([(0.315, 0.016, 0.016), (0.370, 0.031, 0.031)], 14, WHITE_CRISP, "sd_shskirt", close=False)
    skirt.reparentTo(cradle)
    skirt.setTwoSided(True)
    cork = M.ellipsoid(0.014, 0.014, 0.014, 10, 6, WHITE_CRISP, "sd_shcork")
    cork.reparentTo(cradle)
    cork.setZ(0.318)


def _build_coach_chair(parent, pos, target_xy, idx):
    """Sleek dark-obsidian & deep-violet tournament coach chair tucked behind baseline corners."""
    c = parent.attachNewNode(f"coach_chair_{idx}")
    c.setPos(pos)
    c.setH(_heading_toward((pos[0], pos[1]), target_xy))

    metal_gloss = METAL
    for sx in (-1, 1):
        _cyl_between(c, (sx * 0.24, -0.24, 0.016), (sx * 0.24, 0.21, 0.016), 0.014, SILVER, 8, "cc_base", metal_gloss)
        _cyl_between(c, (sx * 0.24, 0.20, 0.016), (sx * 0.24, 0.18, 0.44), 0.014, SILVER, 8, "cc_fl", metal_gloss)
        _cyl_between(c, (sx * 0.24, -0.23, 0.016), (sx * 0.24, -0.20, 0.44), 0.014, SILVER, 8, "cc_rl", metal_gloss)
        _cyl_between(c, (sx * 0.25, 0.14, 0.44), (sx * 0.26, 0.14, 0.64), 0.011, GUNMETAL, 6, "cc_af")
        _cyl_between(c, (sx * 0.25, -0.17, 0.44), (sx * 0.26, -0.17, 0.64), 0.011, GUNMETAL, 6, "cc_ar")
        apad = M.box(0.048, 0.34, 0.026, OBSIDIAN, "cc_apad")
        apad.reparentTo(c)
        apad.setPos(sx * 0.26, -0.015, 0.65)

    seat = M.loft(
        [(0.435, 0.235, 0.205), (0.465, 0.245, 0.215), (0.480, 0.225, 0.195)],
        segs=14,
        color=OBSIDIAN,
        name="cc_seat",
        power=3.0,
    )
    seat.reparentTo(c)
    seat.setY(-0.015)

    back = M.loft(
        [
            (0.49, 0.235, 0.032, 0.0, -0.205),
            (0.70, 0.240, 0.036, 0.0, -0.225),
            (0.90, 0.215, 0.032, 0.0, -0.235),
        ],
        segs=14,
        color=VIOLET_DEEP,
        name="cc_back",
        power=3.0,
    )
    back.reparentTo(c)
    trim = M.box(0.36, 0.012, 0.020, GOLD, "cc_trim")
    trim.reparentTo(c)
    trim.setPos(0.0, -0.265, 0.82)
    S.glossy(trim, *METAL)

    # Subtle folded white towel draped over the top-right backrest on alternating chairs
    if idx % 2 == 0:
        towel = M.box(0.16, 0.082, 0.18, WHITE_CRISP, "cc_towel")
        towel.reparentTo(c)
        towel.setPos(0.09, -0.235, 0.83)


def _build_gear_and_coaches(root):
    """Build Player Equipment Baskets, Shuttle Dispenser, and Coach Chairs."""
    grp = root.attachNewNode("gear_and_coaches")

    # Two Player Equipment Baskets beside the service judge side
    _build_gear_basket(grp, (-5.45, 2.40, 0.0), 0)
    _build_gear_basket(grp, (-5.45, -2.40, 0.0), 1)

    # Standing Shuttlecock Tube Dispenser beside service judge
    _build_shuttle_dispenser(grp)

    # Twin Coach Chairs tucked behind the baseline corners (North chairs cleanly offset
    # behind the TV camera & photographer so zero geometry overlaps)
    coach_positions = [
        ((-5.15, -7.85, 0.0), (0.0, -2.0)),
        ((5.15, -7.85, 0.0), (0.0, -2.0)),
        ((-4.75, 8.55, 0.0), (0.0, 2.0)),
        ((4.75, 8.55, 0.0), (0.0, 2.0)),
    ]
    for i, (pos, tgt) in enumerate(coach_positions):
        _build_coach_chair(grp, pos, tgt, i)


# ------------------------------------------------------------------ 5. TV Broadcast Cameras & Photographer
def _build_tripod_broadcast_camera(static_root, anim_root, tally_lights):
    """Pro Broadcast TV Camera on heavy studio tripod + standing cameraman at (+5.55, +7.45)."""
    pos = (5.55, 7.45, 0.0)
    cam_root = static_root.attachNewNode("broadcast_tv_camera")
    cam_root.setPos(pos)
    cam_root.setH(_heading_toward((pos[0], pos[1]), (0.0, 0.0)))

    static = cam_root.attachNewNode("tv_cam_static")
    metal_gloss = METAL
    dark_gloss = SATIN

    # Heavy black studio tripod: 3 splayed twin-tube legs + floor spreader
    head_z = 1.36
    spreader_z = 0.24
    for k in range(3):
        ang = math.radians(k * 120.0 + 30.0)
        fx = 0.40 * math.cos(ang)
        fy = 0.40 * math.sin(ang)
        tx = 0.08 * math.cos(ang)
        ty = 0.08 * math.sin(ang)
        # Twin upper tubes per leg for heavy studio broadcast tripod look
        px, py = -math.sin(ang) * 0.022, math.cos(ang) * 0.022
        _cyl_between(static, (fx, fy, 0.015), (tx + px, ty + py, head_z), 0.013, OBSIDIAN, 8, "tp_leg1", dark_gloss)
        _cyl_between(static, (fx, fy, 0.015), (tx - px, ty - py, head_z), 0.013, OBSIDIAN, 8, "tp_leg2", dark_gloss)
        # Silver leg lock clamp & rubber foot
        clamp = M.ellipsoid(0.028, 0.028, 0.022, 8, 5, SILVER, "tp_clamp")
        clamp.reparentTo(static)
        clamp.setPos(0.55 * fx + 0.45 * tx, 0.55 * fy + 0.45 * ty, 0.64)
        foot = M.cylinder(0.028, 0.022, 8, OBSIDIAN, "tp_foot")
        foot.reparentTo(static)
        foot.setPos(fx, fy, 0.0)
        # Spreader strut
        sx = 0.31 * math.cos(ang)
        sy = 0.31 * math.sin(ang)
        _cyl_between(static, (0.0, 0.0, spreader_z), (sx, sy, spreader_z), 0.011, GUNMETAL, 6, "tp_spr")

    hub = M.cylinder(0.048, 0.04, 10, GUNMETAL, "tp_hub")
    hub.reparentTo(static)
    hub.setZ(spreader_z - 0.02)

    # Fluid pan/tilt studio head
    fhead = M.cylinder(0.092, 0.11, 14, GUNMETAL, "tp_fhead")
    fhead.reparentTo(static)
    fhead.setZ(head_z - 0.03)
    S.glossy(fhead, *SATIN)

    # Camera rig tilted slightly down (-5 deg) toward center court
    rig = static.attachNewNode("tv_cam_rig")
    rig.setPos(0.0, 0.0, head_z + 0.14)
    rig.setP(-5.0)

    # Camera body + rear battery pack + top carry handle
    cbody = M.box(0.21, 0.42, 0.22, OBSIDIAN, "cam_body")
    cbody.reparentTo(rig)
    S.glossy(cbody, *SATIN)
    for sx in (-1, 1):
        sidep = M.box(0.012, 0.28, 0.14, GUNMETAL, "cam_side")
        sidep.reparentTo(rig)
        sidep.setPos(sx * 0.106, -0.02, 0.0)
        accent = M.box(0.014, 0.22, 0.018, LAVENDER, "cam_acc")
        accent.reparentTo(rig)
        accent.setPos(sx * 0.108, -0.02, 0.075)
    batt = M.box(0.15, 0.09, 0.16, SLATE_DARK, "cam_batt")
    batt.reparentTo(rig)
    batt.setPos(0.0, -0.255, -0.01)
    # Top carry handle
    _cyl_between(rig, (0.0, -0.14, 0.11), (0.0, -0.14, 0.185), 0.014, GUNMETAL, 8, "cam_h1")
    _cyl_between(rig, (0.0, 0.14, 0.11), (0.0, 0.14, 0.185), 0.014, GUNMETAL, 8, "cam_h2")
    _cyl_between(rig, (0.0, -0.15, 0.185), (0.0, 0.16, 0.185), 0.016, OBSIDIAN, 8, "cam_htop")

    # Stepped telephoto broadcast lens + rectangular matte-box sun hood
    lens_b1 = M.cylinder(0.068, 0.16, 16, OBSIDIAN, "cam_l1")
    lens_b1.reparentTo(rig)
    lens_b1.setPos(0.0, 0.20, 0.0)
    lens_b1.setP(-90.0)
    S.glossy(lens_b1, *SATIN)
    lens_ring = M.cylinder(0.072, 0.032, 16, SILVER, "cam_lring")
    lens_ring.reparentTo(rig)
    lens_ring.setPos(0.0, 0.28, 0.0)
    lens_ring.setP(-90.0)
    S.glossy(lens_ring, *METAL)
    lens_b2 = M.cylinder(0.078, 0.12, 16, SLATE_DARK, "cam_l2")
    lens_b2.reparentTo(rig)
    lens_b2.setPos(0.0, 0.35, 0.0)
    lens_b2.setP(-90.0)
    # Matte box (flared rectangular hood)
    mbox = M.loft(
        [(0.45, 0.085, 0.080), (0.56, 0.118, 0.095)],
        segs=16,
        color=OBSIDIAN,
        name="cam_mbox",
        power=8.0,
    )
    mbox.reparentTo(rig)
    mbox.setP(-90.0)
    # Glossy dark optical glass front element
    glass = M.cylinder(0.072, 0.012, 16, (0.06, 0.12, 0.22, 1.0), "cam_glass")
    glass.reparentTo(rig)
    glass.setPos(0.0, 0.545, 0.0)
    glass.setP(-90.0)
    S.glossy(glass, *METAL)
    # Top French flag visor
    flag = M.box(0.22, 0.09, 0.008, OBSIDIAN, "cam_flag")
    flag.reparentTo(rig)
    flag.setPos(0.0, 0.59, 0.105)
    flag.setP(-16.0)

    # Viewfinder monitor on top-rear (with subtle glowing preview screen)
    vf = rig.attachNewNode("cam_vf")
    vf.setPos(0.0, -0.22, 0.21)
    vf.setP(-14.0)
    vf_box = M.box(0.18, 0.065, 0.125, OBSIDIAN, "vf_box")
    vf_box.reparentTo(vf)
    vf_scr = M.quad(0.155, 0.098, (0.32, 0.68, 0.58, 1.0), "vf_scr")
    vf_scr.reparentTo(vf)
    vf_scr.setP(90.0)
    vf_scr.setY(-0.035)
    S.unlit(vf_scr)

    # Dual tripod pan-bar handles extending back toward cameraman
    for sx in (-1, 1):
        _cyl_between(rig, (sx * 0.09, -0.06, -0.10), (sx * 0.21, -0.40, -0.16), 0.010, SILVER, 6, "cam_pan", metal_gloss)
        grip = M.cylinder(0.016, 0.11, 8, OBSIDIAN, "cam_pgrip")
        grip.reparentTo(rig)
        grip.setPos(sx * 0.21, -0.40, -0.16)
        grip.setQuat(_quat_from_z(Vec3(sx * 0.08, -0.22, -0.04)))

    # ---------------- Standing Cameraman in dark broadcast vest ----------------
    cm = static.attachNewNode("cameraman")
    cm.setPos(0.0, -0.60, 0.0)
    skin_cm = SKINS[2]

    # Athletic stance legs
    for sx in (-1, 1):
        _limb(cm, (sx * 0.11, 0.0, 0.90), (sx * 0.13, 0.05, 0.48), 0.072, 0.056, SLACKS, 10, "cm_th")
        _limb(cm, (sx * 0.13, 0.05, 0.48), (sx * 0.14, -0.02, 0.07), 0.054, 0.040, SLACKS, 10, "cm_sh")
        _add_shoe(cm, (sx * 0.14, 0.02, 0.0), SHOE_DARK, length=0.20, width=0.084, height=0.056)

    # Torso in dark broadcast utility vest over charcoal tee
    torso = M.loft(
        [
            (0.88, 0.165, 0.115, 0.0, 0.0),
            (1.06, 0.160, 0.112, 0.0, 0.02),
            (1.26, 0.192, 0.120, 0.0, 0.045),
            (1.38, 0.205, 0.110, 0.0, 0.060),
            (1.44, 0.066, 0.060, 0.0, 0.072),
        ],
        segs=16,
        color=VEST_DARK,
        name="cm_vest",
        power=2.4,
    )
    torso.reparentTo(cm)
    # Broadcast credential lanyard & back "TV" accent stripe
    stripe_bk = M.box(0.24, 0.012, 0.026, LAVENDER, "cm_bacc")
    stripe_bk.reparentTo(cm)
    stripe_bk.setPos(0.0, -0.082, 1.28)
    badge = M.box(0.055, 0.008, 0.075, GOLD_SOFT, "cm_badge")
    badge.reparentTo(cm)
    badge.setPos(0.075, 0.155, 1.18)

    # Arms gripping the tripod pan-bars
    for sx in (-1, 1):
        _limb(cm, (sx * 0.20, 0.055, 1.35), (sx * 0.24, 0.16, 1.18), 0.052, 0.042, SLATE_DARK, 8, "cm_ua")
        _limb(cm, (sx * 0.24, 0.16, 1.18), (sx * 0.21, 0.22, 1.32), 0.040, 0.032, skin_cm, 8, "cm_fa")
        hand = M.ellipsoid(0.028, 0.034, 0.024, 8, 5, skin_cm, "cm_hand")
        hand.reparentTo(cm)
        hand.setPos(sx * 0.21, 0.23, 1.33)

    _cyl_between(cm, (0.0, 0.072, 1.43), (0.0, 0.085, 1.50), 0.042, skin_cm, 8, "cm_neck")
    cm_head = cm.attachNewNode("cm_head")
    cm_head.setPos(0.0, 0.090, 1.49)
    cm_head.setP(-6.0)
    _add_head_details(cm_head, skin_cm, HAIRS[0], headset=True, cap_color=OBSIDIAN, cap_backward=True)

    # Dedicated animated ON-AIR Red Tally Light (NOT flattened!)
    tally = M.ellipsoid(0.024, 0.028, 0.020, 10, 6, TALLY_RED, "tally_tripod")
    tally.reparentTo(cam_root)
    tally.setPos(0.0, 0.145, head_z + 0.355)
    tally.wrtReparentTo(anim_root)
    S.unlit(tally)
    tally_lights.append(tally)


def _build_robotic_baseline_camera(static_root, anim_root, tally_lights):
    """Low-Angle Baseline Robotic TV Camera right in front of North center A-board (0.0, +8.85, 0.0)."""
    rob = static_root.attachNewNode("robotic_baseline_camera")
    rob.setPos(0.0, 8.85, 0.0)
    rob.setH(180.0)  # local +Y -> world -Y (toward center court)

    static = rob.attachNewNode("rob_static")
    dark_gloss = SATIN
    metal_gloss = METAL

    # Sleek beveled dark-obsidian low pedestal base
    ped = M.loft(
        [
            (0.00, 0.20, 0.18),
            (0.03, 0.20, 0.18),
            (0.14, 0.17, 0.15),
            (0.17, 0.14, 0.13),
        ],
        segs=16,
        color=OBSIDIAN,
        name="rob_ped",
        power=4.5,
    )
    ped.reparentTo(static)
    S.glossy(ped, *dark_gloss)
    collar = M.cylinder(0.11, 0.028, 16, SILVER, "rob_collar")
    collar.reparentTo(static)
    collar.setZ(0.165)
    S.glossy(collar, *metal_gloss)
    trim = M.box(0.28, 0.012, 0.018, LAVENDER, "rob_trim")
    trim.reparentTo(static)
    trim.setPos(0.0, 0.168, 0.075)

    # Motorized U-shaped pan/tilt yoke
    yoke_base = M.box(0.25, 0.11, 0.036, GUNMETAL, "rob_yb")
    yoke_base.reparentTo(static)
    yoke_base.setPos(0.0, 0.0, 0.21)
    for sx in (-1, 1):
        arm = M.box(0.036, 0.095, 0.21, GUNMETAL, "rob_ya")
        arm.reparentTo(static)
        arm.setPos(sx * 0.115, 0.0, 0.32)
        S.glossy(arm, *SATIN)
        pivot = M.cylinder(0.026, 0.016, 12, SILVER, "rob_piv")
        pivot.reparentTo(static)
        pivot.setPos(sx * 0.132, 0.0, 0.38)
        pivot.setR(-90.0 if sx > 0 else 90.0)

    # Compact cinema-grade robotic camera head aimed slightly upward (+6 deg) toward net
    head = static.attachNewNode("rob_head")
    head.setPos(0.0, 0.01, 0.38)
    head.setP(6.0)
    hbody = M.box(0.165, 0.26, 0.145, OBSIDIAN, "rob_body")
    hbody.reparentTo(head)
    S.glossy(hbody, *SATIN)
    lens1 = M.cylinder(0.056, 0.11, 16, SLATE_DARK, "rob_l1")
    lens1.reparentTo(head)
    lens1.setPos(0.0, 0.125, 0.0)
    lens1.setP(-90.0)
    lring = M.cylinder(0.059, 0.018, 16, GOLD, "rob_lring")
    lring.reparentTo(head)
    lring.setPos(0.0, 0.185, 0.0)
    lring.setP(-90.0)
    S.glossy(lring, *METAL)
    hood = M.loft([(0.22, 0.060, 0.056), (0.28, 0.076, 0.066)], 14, OBSIDIAN, "rob_hood", power=6.0)
    hood.reparentTo(head)
    hood.setP(-90.0)
    glass = M.cylinder(0.052, 0.010, 14, (0.06, 0.14, 0.24, 1.0), "rob_glass")
    glass.reparentTo(head)
    glass.setPos(0.0, 0.268, 0.0)
    glass.setP(-90.0)
    S.glossy(glass, *METAL)

    # Dedicated animated ON-AIR Red Tally Light (NOT flattened!)
    tally = M.ellipsoid(0.020, 0.024, 0.017, 10, 6, TALLY_RED, "tally_robotic")
    tally.reparentTo(rob)
    tally.setPos(0.0, 0.075, 0.478)
    tally.wrtReparentTo(anim_root)
    S.unlit(tally)
    tally_lights.append(tally)


def _build_courtside_photographer(root):
    """Courtside Sports Photographer crouched behind the West corner (-5.55, +7.55) with white telephoto lens."""
    pos = (-5.55, 7.55, 0.0)
    ph = root.attachNewNode("courtside_photographer")
    ph.setPos(pos)
    ph.setH(_heading_toward((pos[0], pos[1]), (0.0, 0.0)))

    skin = SKINS[3]

    # Compact low folding photo stool (z = 0.27) + black camera gear bag beside photographer
    for sx in (-1, 1):
        _cyl_between(ph, (sx * 0.15, -0.14, 0.01), (sx * 0.15, 0.12, 0.27), 0.009, SLATE_DARK, 6, "ph_st1")
        _cyl_between(ph, (sx * 0.15, 0.12, 0.01), (sx * 0.15, -0.14, 0.27), 0.009, SLATE_DARK, 6, "ph_st2")
    st_top = M.box(0.32, 0.26, 0.028, OBSIDIAN, "ph_sttop")
    st_top.reparentTo(ph)
    st_top.setPos(0.0, -0.01, 0.275)

    # Compact black padded DSLR gear bag on floor to photographer's left
    bag = M.box(0.24, 0.34, 0.22, OBSIDIAN, "ph_bag")
    bag.reparentTo(ph)
    bag.setPos(-0.34, -0.06, 0.11)
    bag.setH(16.0)
    bzip = M.box(0.244, 0.344, 0.014, GUNMETAL, "ph_bzip")
    bzip.reparentTo(ph)
    bzip.setPos(-0.34, -0.06, 0.19)
    bzip.setH(16.0)

    # Crouched / low-seated photographer leaning forward toward the net
    hips = M.ellipsoid(0.16, 0.125, 0.088, 12, 6, SLACKS, "ph_hips")
    hips.reparentTo(ph)
    hips.setPos(0.0, -0.04, 0.335)

    # Wide stable crouched legs
    _limb(ph, (-0.11, -0.02, 0.34), (-0.16, 0.24, 0.40), 0.066, 0.054, SLACKS, 10, "ph_lth")
    _limb(ph, (-0.16, 0.24, 0.40), (-0.17, 0.22, 0.06), 0.052, 0.038, SLACKS, 10, "ph_lsh")
    _add_shoe(ph, (-0.17, 0.26, 0.0), SHOE_DARK, length=0.18, width=0.08, height=0.052)

    _limb(ph, (0.11, -0.02, 0.34), (0.15, 0.22, 0.38), 0.066, 0.054, SLACKS, 10, "ph_rth")
    _limb(ph, (0.15, 0.22, 0.38), (0.16, 0.26, 0.06), 0.052, 0.038, SLACKS, 10, "ph_rsh")
    _add_shoe(ph, (0.16, 0.30, 0.0), SHOE_DARK, length=0.18, width=0.08, height=0.052)

    # Torso leaning intently forward in dark media vest
    torso = M.loft(
        [
            (0.33, 0.152, 0.108, 0.0, -0.04),
            (0.50, 0.152, 0.106, 0.0, 0.02),
            (0.66, 0.178, 0.112, 0.0, 0.08),
            (0.76, 0.188, 0.104, 0.0, 0.12),
            (0.81, 0.064, 0.056, 0.0, 0.145),
        ],
        segs=14,
        color=VEST_DARK,
        name="ph_vest",
        power=2.4,
    )
    torso.reparentTo(ph)
    # Credential badge & bright press vest tab
    press = M.box(0.12, 0.010, 0.036, GOLD_SOFT, "ph_press")
    press.reparentTo(ph)
    press.setPos(0.0, -0.032, 0.66)
    press.setP(-22.0)

    # Head pressed right up to the DSLR viewfinder, reversed cap
    _cyl_between(ph, (0.0, 0.145, 0.80), (0.0, 0.165, 0.86), 0.040, skin, 8, "ph_neck")
    phead = ph.attachNewNode("ph_head")
    phead.setPos(0.0, 0.165, 0.845)
    phead.setP(-6.0)
    _add_head_details(phead, skin, HAIRS[3], headset=False, cap_color=VIOLET_DEEP, cap_backward=True)

    # Arms: right hand on DSLR grip, left hand cradling the big white telephoto barrel
    _limb(ph, (0.185, 0.11, 0.74), (0.19, 0.25, 0.62), 0.048, 0.040, SLATE_DARK, 8, "ph_rua")
    _limb(ph, (0.19, 0.25, 0.62), (0.11, 0.30, 0.88), 0.038, 0.030, skin, 8, "ph_rfa")
    _limb(ph, (-0.185, 0.11, 0.74), (-0.17, 0.29, 0.66), 0.048, 0.040, SLATE_DARK, 8, "ph_lua")
    _limb(ph, (-0.17, 0.29, 0.66), (-0.04, 0.50, 0.90), 0.038, 0.030, skin, 8, "ph_lfa")
    for hp in ((0.09, 0.31, 0.90), (-0.02, 0.51, 0.91)):
        h = M.ellipsoid(0.028, 0.034, 0.024, 8, 5, skin, "ph_hand")
        h.reparentTo(ph)
        h.setPos(hp)

    # Pro DSLR Body + Iconic White Telephoto Lens + Slim Black Monopod
    cam = ph.attachNewNode("ph_dslr")
    cam.setPos(0.01, 0.31, 0.935)
    cam.setP(4.0)  # aimed slightly up toward net height (1.5m)

    dbody = M.box(0.155, 0.095, 0.125, OBSIDIAN, "ph_dbody")
    dbody.reparentTo(cam)
    S.glossy(dbody, *SATIN)
    prism = M.box(0.068, 0.078, 0.042, OBSIDIAN, "ph_prism")
    prism.reparentTo(cam)
    prism.setPos(0.0, -0.005, 0.075)

    # Iconic white sports telephoto barrel (e.g. 400mm f/2.8 style)
    white_lens = (0.94, 0.94, 0.96, 1.0)
    barrel = M.loft(
        [
            (0.04, 0.042, 0.042),
            (0.14, 0.046, 0.046),
            (0.24, 0.060, 0.060),
            (0.42, 0.066, 0.066),
        ],
        segs=16,
        color=white_lens,
        name="ph_wtele",
    )
    barrel.reparentTo(cam)
    barrel.setP(-90.0)
    S.glossy(barrel, *SATIN)

    # Dark rubber focus/zoom control rings & signature red pro ring
    for ly, lr, lh, col in (
        (0.15, 0.052, 0.036, OBSIDIAN),
        (0.29, 0.068, 0.044, OBSIDIAN),
        (0.39, 0.0675, 0.009, (0.88, 0.12, 0.14, 1.0)),
    ):
        ring = M.cylinder(lr, lh, 16, col, "ph_lring")
        ring.reparentTo(cam)
        ring.setPos(0.0, ly, 0.0)
        ring.setP(-90.0)

    # White + black lined telephoto lens hood & glossy dark front element
    hood = M.cylinder(0.069, 0.11, 16, white_lens, "ph_lhood")
    hood.reparentTo(cam)
    hood.setPos(0.0, 0.415, 0.0)
    hood.setP(-90.0)
    S.glossy(hood, *SATIN)
    hfront = M.cylinder(0.070, 0.015, 16, OBSIDIAN, "ph_hfront")
    hfront.reparentTo(cam)
    hfront.setPos(0.0, 0.515, 0.0)
    hfront.setP(-90.0)
    glass = M.cylinder(0.060, 0.010, 14, (0.06, 0.13, 0.22, 1.0), "ph_glass")
    glass.reparentTo(cam)
    glass.setPos(0.0, 0.518, 0.0)
    glass.setP(-90.0)
    S.glossy(glass, *METAL)

    # Slim black monopod supporting the telephoto lens collar down to the floor
    _cyl_between(ph, (0.01, 0.54, 0.0), (0.01, 0.54, 0.89), 0.014, OBSIDIAN, 8, "ph_mono")
    mfoot = M.cylinder(0.026, 0.018, 8, GUNMETAL, "ph_mfoot")
    mfoot.reparentTo(ph)
    mfoot.setPos(0.01, 0.54, 0.0)


# ------------------------------------------------------------------ Public API
def build_officials(root, font=None):
    """Build all courtside officials, gear zones, and TV broadcast rigs under `root`.

    Returns state dict: {"umpire_head": NodePath, "tally_lights": [NodePath, ...], "time": 0.0}.
    """
    container = root.attachNewNode("courtside_officials")
    static_root = container.attachNewNode("officials_static")
    S.glossy(static_root, *MATTE)
    tally_lights = []

    umpire_head = _build_umpire_station(static_root, container, font=font)
    _build_service_judge(static_root, container)
    _build_line_judges(static_root)
    _build_gear_and_coaches(static_root)
    _build_tripod_broadcast_camera(static_root, container, tally_lights)
    _build_robotic_baseline_camera(static_root, container, tally_lights)
    _build_courtside_photographer(static_root)

    static_root.flattenStrong()

    return {
        "umpire_head": umpire_head,
        "tally_lights": tally_lights,
        "time": 0.0,
    }


def update_officials(state, dt):
    """Subtle rally-tracking umpire head pan and broadcast ON-AIR tally light pulse."""
    if not state:
        return
    t = state.get("time", 0.0) + dt
    state["time"] = t

    head = state.get("umpire_head")
    if head is not None and not head.isEmpty():
        yaw = math.sin(t * 1.15) * 18.0 + math.sin(t * 2.55) * 4.5
        pitch = -4.0 + math.sin(t * 0.85 + 0.6) * 2.8
        head.setHpr(yaw, pitch, 0.0)

    for i, light in enumerate(state.get("tally_lights", ())):
        if light is not None and not light.isEmpty():
            pulse = 0.80 + 0.20 * math.sin(t * 3.6 + i * 1.4)
            light.setColorScale(pulse, pulse, pulse, 1.0)
