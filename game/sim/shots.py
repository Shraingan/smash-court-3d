"""Turns a shot key + contact situation into a concrete stroke, its animation clip and its target.

The four shot keys are intentions; what comes out depends on where the shuttle is met:

    key        high (overhead)      middle height     low
    clear  J   高远球                推后场             挑球
    drive  I   平高球                平抽               挑球
    drop   L   吊球                  放网 / 挡网         放网 / 挡网
    smash  K   杀球 (跳杀 in the air)  平抽               挑球

A jump is independent of the shot: any overhead can be played in the air."""
from ..config import AIM_X, COST, DEPTH

KEYS = ("clear", "drive", "drop", "smash")
OVERHEAD_Z = 1.75            # clips switch to an overhead stroke above this contact height
HIGH_Z = 1.55
AIR_SMASH_Z = 1.95


def clip_for(kind, z, lx, airborne=False):
    """Animation clip for shot key `kind` at contact height z, lateral offset lx (+ = racket side)."""
    if airborne or z >= OVERHEAD_Z:
        if lx < -0.38 and not airborne:
            return "bh_high"
        if kind == "smash":
            return "jump_smash" if airborne else "smash"
        return "drop" if kind == "drop" else "clear"
    if z >= 0.95:
        return "bh_drive" if lx < -0.1 else "drive"
    if lx < -0.1:
        return "bh_lift"
    return "net" if kind == "drop" else "lift"


def resolve(kind, z, y, stamina, airborne=False):
    """Shot that is really played."""
    if kind == "smash":
        if airborne and z >= AIR_SMASH_Z and stamina >= COST["jump_smash"]:
            return "jump_smash"
        if z >= 1.7 and stamina >= COST["smash"]:
            return "smash"
        return "drive" if z >= 0.6 else "lift"
    if kind == "clear":
        return "clear" if z >= HIGH_Z else ("push" if z >= 0.95 else "lift")
    if kind == "drive":
        return "flat_clear" if z >= OVERHEAD_Z else ("drive" if z >= 0.6 else "lift")
    if kind == "drop":
        if z >= HIGH_Z:
            return "drop"
        return "net" if abs(y) < 2.6 else "block"
    return "clear"


def aim_point(shot, aim):
    """Court point (x, depth) for the direction keys tapped with the shot."""
    return aim[0] * AIM_X, DEPTH.get(shot, (3.0, 4.0, 5.0))[aim[1] + 1]


def aim_text(aim):
    lr = {-1: "左", 0: "中", 1: "右"}[aim[0]]
    fb = {-1: "短", 0: "", 1: "深"}[aim[1]]
    return "落点 " + lr + ("·" + fb if fb else "")
