"""Draw every exercise illustration as SVG frames under static/exercises/.

    python scripts/draw_exercises.py              # all exercises
    python scripts/draw_exercises.py --only butterfly,sphinx
    python scripts/draw_exercises.py --sheet      # also render PNG contact sheets for review

The illustrations are original work for this project, released under CC0 1.0. Each drawing
is a small function returning a ``Drawing`` (1-2 frames). See ``figure.py`` for conventions:
side view faces right ("n" = near limb, dark; "f" = far limb, light); front view faces the
viewer ("l"/"r" = image left/right); angles are absolute degrees (0 = forward, 90 = up).
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from figure import (
    ANKLE_H,
    FRONT,
    IK,
    LEN,
    PROP_DARK,
    Arrow,
    Blob,
    Drawing,
    Frame,
    Line,
    Pose,
    add,
    band,
    box,
    chair,
    circle,
    contacts_report,
    couch,
    cushion,
    doorframe,
    floor,
    kinematics,
    mat,
    rect,
    render,
    roller_at,
    seg,
    table,
    towel,
    wall,
)
from figure import HL_ as HL

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "static" / "exercises"
CHECK = ROOT / ".render-check"
LEG = LEN["thigh"] + LEN["shin"]
TRUNK = LEN["trunk"]
F = ANKLE_H  # ankle height, foot flat
SUP = 12.5  # trunk centre height lying down
KN = 5.3  # knee centre height kneeling
WR = 4.3  # wrist height, hand flat on the floor
SEAT, SEAT_HIP = 40, 47
STAND_HIP = F + LEG - 0.5

DRAW: dict = {}
CONTACTS: dict = {}


def drawing(name, contacts=None):
    def deco(fn):
        DRAW[name] = fn
        if contacts:
            CONTACTS[name] = contacts
        return fn

    return deco


def straight_leg_hip(ankle, angle):
    """Hip position for a straight leg whose ankle is at ``ankle``; ``angle`` points
    hip -> ankle."""
    return add(ankle, angle + 180, LEG)


def reach_y(hip_x, ankle_x, slack=0.6):
    """Hip height so a leg can just reach an ankle on the floor at ``ankle_x``."""
    return F + math.sqrt(max(0.0, (LEG - slack) ** 2 - (hip_x - ankle_x) ** 2))


def body_line(ankle, angle):
    """Straight body from the ankle: returns (hip, shoulder) along ``angle``."""
    hip = add(ankle, angle, LEG)
    return hip, add(hip, angle, TRUNK)


def joints(pose):
    return kinematics(pose)["J"]


ARMS_DOWN = {"arm_n": (-95, -88), "arm_f": (-85, -92)}
FRONT_ARMS_DOWN = {"arm_l": (-100, -95), "arm_r": (-80, -85)}
FRONT_LEGS = {"leg_l": IK((-12, F), -1, 200), "leg_r": IK((12, F), 1, -20)}


def standing(**kw):
    base = dict(hip=(0, STAND_HIP), leg_n=IK((2, F), 1, 0), leg_f=IK((-2, F), 1, 0), **ARMS_DOWN)
    base.update(kw)
    return Pose(**base)


def front_standing(**kw):
    base = dict(view="front", hip=(0, STAND_HIP), **FRONT_LEGS, **FRONT_ARMS_DOWN)
    base.update(kw)
    return Pose(**base)


SIT_LEGS = {"leg_l": (-95, -92, 200), "leg_r": (-85, -88, -20)}
SIT_LEN = {"thigh_l": 2.5, "thigh_r": 2.5}


def front_sitting(**kw):
    base = dict(view="front", hip=(0, 49), lengths=dict(SIT_LEN), **SIT_LEGS, **FRONT_ARMS_DOWN)
    base.update(kw)
    return Pose(**base)


def chair_front(seat=SEAT, half=26):
    def f(cam, K):
        return [
            rect(cam, -half, seat - 5, half, seat, PROP_DARK, 0.3, rx=1.5),
            seg(cam, (-half + 3, 0), (-half + 3, seat - 5), 3, PROP_DARK, 0.3),
            seg(cam, (half - 3, 0), (half - 3, seat - 5), 3, PROP_DARK, 0.3),
        ]

    return f


def backdrop(x0, x1, top):
    return lambda cam, K: [rect(cam, x0, 0, x1, top, "#e6e9dc", 0.05, rx=2)]


def anchor_dot(p):
    return lambda cam, K: [circle(cam, p, 3.2, PROP_DARK, 0.4)]


def fingers_up(side="n"):
    """Curled fingers at the hand tip (shows the palm faces up)."""

    def f(cam, K):
        tip = K["J"][f"hand_{side}"]
        return [seg(cam, tip, add(tip, 115, 5), 5, "#262a2f", 3.3)]

    return f


# ================================================================== A1 lower body


@drawing("calf-wall-straight", contacts=[["ankle_n", "ankle_f"]] * 2)
def calf_wall_straight():
    wall_x = 72
    back, front = (-40, F), (25, F)
    f1 = Pose(
        hip=(-8, 84.5),
        trunk=72,
        leg_n=IK(back, 1, 0),
        leg_f=IK(front, 1, 0),
        arm_n=IK((wall_x - 10, 136), -1, 0),
        arm_f=IK((wall_x - 10, 139), -1, 0),
    )
    f2 = Pose(
        hip=straight_leg_hip(back, -118),
        trunk=62,
        leg_n=IK(back, 1, 0),
        leg_f=IK(front, 1, 0),
        arm_n=IK((wall_x - 10, 128), -1, 0),
        arm_f=IK((wall_x - 10, 131), -1, 0),
    )
    hl = [HL("shin_n", "post", 0.06, 0.55)]
    return Drawing(
        static=[floor(), wall(wall_x)],
        frames=[
            Frame(f1, hl, [Arrow(("hip", -36, 2), ("hip", -12, 2))]),
            Frame(f2, hl, [Arrow(("heel_n", -7, 24), ("heel_n", -7, 7))]),
        ],
    )


@drawing("calf-wall-bent", contacts=[["ankle_n", "ankle_f"]] * 2)
def calf_wall_bent():
    wall_x = 72
    back, front = (-25, F), (25, F)
    f1 = Pose(
        hip=(-2, 86.5),
        trunk=76,
        leg_n=IK(back, 1, 0),
        leg_f=IK(front, 1, 0),
        arm_n=IK((wall_x - 10, 136), -1, 0),
        arm_f=IK((wall_x - 10, 139), -1, 0),
    )
    f2 = Pose(
        hip=(-6, 66),
        trunk=66,
        leg_n=IK(back, 1, 0),
        leg_f=IK(front, 1, 0),
        arm_n=IK((wall_x - 10, 113), -1, 0),
        arm_f=IK((wall_x - 10, 116), -1, 0),
    )
    hl = [HL("shin_n", "post", 0.45, 0.92)]
    return Drawing(
        static=[floor(), wall(wall_x)],
        frames=[
            Frame(f1, hl, [Arrow(("hip", -28, 12), ("hip", -28, -14))]),
            Frame(f2, hl, [Arrow(("knee_n", 2, 14), ("knee_n", 16, 4), bow=-4)]),
        ],
    )


@drawing("standing-quad", contacts=[["ankle_f", "ankle_n"], ["ankle_f"]])
def standing_quad():
    wall_x = 40
    f1 = standing(arm_f=IK((wall_x - 10, 128), -1, 0))
    hip = (0, STAND_HIP)
    knee = add(hip, -95, LEN["thigh"])
    ankle = add(knee, 115, LEN["shin"])
    f2 = standing(
        leg_n=(-95, 115),
        arm_n=IK((ankle[0] + 2, ankle[1] + 6), -1, -100),
        arm_f=IK((wall_x - 10, 128), -1, 0),
    )
    hl = [HL("thigh_n", "ant", 0.1, 0.9), Blob("hip", 0, 9, 6)]
    return Drawing(
        static=[floor(), wall(wall_x)],
        frames=[
            Frame(f1, [], [Arrow(("ankle_n", -8, 10), ("hip", -22, -18), bow=-16)]),
            Frame(f2, hl),
        ],
    )


@drawing("lying-hamstring", contacts=[["shoulder", "hip", "ankle_f"]] * 2)
def lying_hamstring():
    hip = (0, SUP)
    common = dict(hip=hip, trunk=180, head=180, leg_f=IK((86, KN), 1, 90))
    f1 = Pose(**common, leg_n=(38, 38, 128), arm_n=IK((-14, 42), -1), arm_f=IK((-16, 40), -1))
    f2 = Pose(**common, leg_n=(78, 78, 168), arm_n=IK((-22, 54), -1), arm_f=IK((-24, 52), -1))
    strap = [band(("wrist_n",), ("toe_n", -1, 0)), band(("wrist_f",), ("toe_n", -1, 0))]
    hl = [HL("thigh_n", "post", 0.12, 0.88)]
    return Drawing(
        static=[floor()],
        frames=[
            Frame(f1, hl, [Arrow(("ankle_n", 10, -6), ("ankle_n", -18, 22), bow=-12)], strap),
            Frame(f2, hl, [], strap),
        ],
    )


@drawing("butterfly")
def butterfly():
    p = Pose(
        view="front",
        hip=(0, SUP),
        leg_l=(-176, -4, -60),
        leg_r=(-4, 184, -120),
        arm_l=IK((-13, 9), -1, -80),
        arm_r=IK((13, 9), 1, -100),
    )
    hl = [HL("thigh_l", "mid", 0.1, 0.85), HL("thigh_r", "mid", 0.1, 0.85)]
    arrows = [
        Arrow(("knee_l", 0, 26), ("knee_l", 0, 9)),
        Arrow(("knee_r", 0, 26), ("knee_r", 0, 9)),
    ]
    return Drawing(static=[floor()], frames=[Frame(p, hl, arrows)])


@drawing("kneeling-toe", contacts=[["knee_n", "toe_n", "wrist_n"]] * 2)
def kneeling_toe():
    knee = (0, KN)
    ankle = (-41.4, 16.9)
    shin_a = math.degrees(math.atan2(ankle[1] - knee[1], ankle[0] - knee[0]))
    legs = dict(leg_n=(-90, shin_a, -115), leg_f=(-90, shin_a, -115))
    hip1 = add(knee, 90, LEN["thigh"])
    f1 = Pose(
        hip=hip1,
        trunk=8,
        head=-5,
        **legs,
        arm_n=IK((54, WR), -1, 0),
        arm_f=IK((54, WR), -1, 0),
    )
    hip2 = add(knee, 118, LEN["thigh"])
    th2 = math.degrees(math.atan2(knee[1] - hip2[1], knee[0] - hip2[0]))
    legs2 = dict(leg_n=(th2, shin_a, -115), leg_f=(th2, shin_a, -115))
    f2 = Pose(
        hip=hip2,
        trunk=6,
        head=-5,
        **legs2,
        arm_n=IK((54, WR), -1, 0),
        arm_f=IK((54, WR), -1, 0),
    )
    hl = [HL("foot_n", "post", 0.25, 1.0, width=0.8)]
    return Drawing(
        static=[floor()],
        frames=[Frame(f1, hl, [Arrow(("hip", 6, 18), ("hip", -24, 6), bow=8)]), Frame(f2, hl)],
    )


# ================================================================== A2 hips & back


def _half_kneel(hip_angle_from_knee, knee=(-8, KN + 4), front_ankle=(40, F), **kw):
    hip = add(knee, hip_angle_from_knee, LEN["thigh"])
    thigh = hip_angle_from_knee + 180
    return Pose(
        hip=hip,
        trunk=kw.pop("trunk", 92),
        leg_n=(thigh, 185, 180),
        leg_f=IK(front_ankle, 1, 0),
        **kw,
    )


@drawing("half-kneeling-hip-flexor", contacts=[["ankle_f"]] * 2)
def half_kneeling_hip_flexor():
    f1 = _half_kneel(88, **ARMS_DOWN)
    f2 = _half_kneel(72, arm_n=(101, 99, 99), arm_f=(-85, -92))
    hl = [HL("thigh_n", "ant", 0.0, 0.55), Blob("hip", 0, 9, 6.5)]
    return Drawing(
        static=[floor(), cushion(-19, 3)],
        frames=[Frame(f1, hl, [Arrow(("hip", -32, 2), ("hip", -9, 2))]), Frame(f2, hl)],
    )


@drawing("sphinx", contacts=[["hip"]] * 2)
def sphinx():
    legs = dict(leg_n=IK((-86, KN), -1, 180), leg_f=IK((-86, KN), -1, 180))
    f1 = Pose(hip=(0, SUP), trunk=0, head=0, face=-90, **legs, arm_n=(-15, 0, 0), arm_f=(-15, 0, 0))
    f2 = Pose(
        hip=(0, SUP),
        trunk=25,
        head=60,
        **legs,
        arm_n=(-90, 0, 0),
        arm_f=(-90, 0, 0),
    )
    hl = [HL("trunk", "ant", 0.12, 0.6), Blob("hip", -60, 8, 5.5)]
    return Drawing(
        static=[floor()],
        frames=[
            Frame(f1, hl, [Arrow(("shoulder", 4, 16), ("shoulder", -4, 36), bow=-6)]),
            Frame(f2, hl),
        ],
    )


@drawing("childs-pose", contacts=[["knee_n", "wrist_n"], ["knee_n"]])
def childs_pose():
    knee = (0, KN)
    f1 = Pose(
        hip=add(knee, 90, LEN["thigh"]),
        trunk=9,
        head=-10,
        face=-70,
        leg_n=(-90, 180, 180),
        leg_f=(-90, 180, 180),
        arm_n=IK((54, WR), -1, 0),
        arm_f=IK((54, WR), -1, 0),
    )
    hip2 = add(knee, 143.4, LEN["thigh"])
    th2 = 143.4 + 180
    f2 = Pose(
        hip=hip2,
        trunk=-16,
        head=-8,
        face=-90,
        curve=5,
        leg_n=(th2, 180, 180),
        leg_f=(th2, 180, 180),
        arm_n=(-14, -12, 0),
        arm_f=(-14, -12, 0),
    )
    hl = [HL("trunk", "post", 0.05, 0.42), HL("trunk", "post", 0.55, 0.92)]
    return Drawing(
        static=[floor()],
        frames=[Frame(f1, hl, [Arrow(("hip", -4, 18), ("hip", -34, 4), bow=10)]), Frame(f2, hl)],
    )


@drawing("figure-four")
def figure_four():
    # Top view, lying on the back, head to the left. The image-bottom leg ("l") is the
    # bent supporting leg (foreshortened: its knee points at the ceiling); the image-top
    # leg ("r") crosses over it, knee out to the side, ankle resting on the other knee.
    hip_l = (0, -FRONT["hip_half"])

    def pose(thigh_l_len, knee_l_x, arms):
        knee_l = (knee_l_x, hip_l[1])
        cross_knee = (22, 36)
        ankle = (knee_l[0] + 2, knee_l[1] + 2)
        hip_r = (0, FRONT["hip_half"])
        th_r = math.degrees(math.atan2(cross_knee[1] - hip_r[1], cross_knee[0] - hip_r[0]))
        sh_r = math.degrees(math.atan2(ankle[1] - cross_knee[1], ankle[0] - cross_knee[0]))
        return Pose(
            view="front",
            hip=(0, 0),
            trunk=180,
            leg_l=(0, 0, 0),
            leg_r=(th_r, sh_r, sh_r + 90),
            lengths={
                "thigh_l": thigh_l_len,
                "shin_l": 4,
                "foot_l": 4,
                "thigh_r": math.dist(hip_r, cross_knee),
                "shin_r": math.dist(cross_knee, ankle),
                "foot_r": 7,
            },
            **arms,
        )

    f1 = pose(34, 34, dict(arm_l=(-8, -4, -4), arm_r=(8, 4, 4)))
    f2 = pose(14, 14, dict(arm_l=IK((10, -18), 1), arm_r=IK((10, 0), -1)))
    hl = [Blob("hip_r", 95, 6, 7), HL("thigh_r", -0.5, 0.0, 0.5)]
    return Drawing(
        static=[mat(-105, 90, -60, 70)],
        floorless=True,
        extent=[(-105, -60), (90, 70)],
        frames=[Frame(f1, hl, [Arrow(("knee_l", 6, -16), ("knee_l", -22, -16))]), Frame(f2, hl)],
    )


@drawing("lying-outer-hip")
def lying_outer_hip():
    common = dict(view="front", hip=(0, 0), trunk=180, leg_l=(-1, -1, 0), arm_r=(100, 100))
    f1 = Pose(**common, leg_r=(1, 1, 5), arm_l=IK((-14, -26), 1))
    f2 = Pose(**common, leg_r=(-38, -38, -30), arm_l=IK((-10, -32), 1))
    strap = [band(("hand_l",), ("toe_r",))]
    hl = [HL("thigh_r", 0.6, 0.0, 0.65), Blob("hip_r", 60, 6, 6)]
    return Drawing(
        static=[mat(-105, 120, -72, 62)],
        floorless=True,
        extent=[(-105, -72), (120, 62)],
        frames=[
            Frame(f1, hl, [Arrow(("toe_r", 6, -8), ("toe_r", -10, -50), bow=-14)], strap),
            Frame(f2, hl, [], strap),
        ],
    )


@drawing("supine-twist")
def supine_twist():
    p = Pose(
        view="front",
        hip=(0, 0),
        trunk=180,
        arm_r=(90, 90, 90),
        arm_l=(-90, -90, -90),
        leg_r=(-58, 8, 5),
        leg_l=(-68, 2, 0),
    )
    hl = [Line("hip_r", "sh_r", 0.05, 0.85, width=7, shift=-3), Blob("hip_r", 30, 7, 6)]
    return Drawing(
        static=[mat(-105, 110, -80, 80)],
        floorless=True,
        extent=[(-105, -80), (110, 80)],
        frames=[Frame(p, hl, [Arrow((52, 22), (40, -30), bow=-18)])],
    )


# ================================================================== A3 upper body & neck


@drawing("doorway-chest", contacts=[["ankle_n", "ankle_f"]] * 2)
def doorway_chest():
    post = -10
    f1 = standing(arm_n=(180, 90, 90), lengths={"upper_arm_n": 10})
    hip2 = (18, reach_y(18, -8))
    sh2 = add(hip2, 88, TRUNK)
    f2 = Pose(
        hip=hip2,
        trunk=88,
        leg_n=IK((40, F), 1, 0),
        leg_f=IK((-8, F), 1, 0),
        arm_n=(180, 90, 90),
        lengths={"upper_arm_n": sh2[0] - post},
        arm_f=(-85, -92),
    )
    hl = [HL("trunk", "ant", 0.62, 0.95), Blob("shoulder", 0, 8, 6)]
    return Drawing(
        static=[floor(), doorframe(post - 4.5)],
        frames=[
            Frame(f1, hl, [Arrow(("shoulder", 14, -14), ("shoulder", 40, -14))]),
            Frame(f2, hl),
        ],
    )


@drawing("cross-body-shoulder")
def cross_body_shoulder():
    f1 = front_standing()
    f2 = front_standing(arm_l=(-8, -8, -8), arm_r=IK((12, 136), 1, 150))
    hl = [Blob("sh_l", 150, 6, 6.5)]
    return Drawing(
        static=[floor()],
        frames=[
            Frame(f1, hl, [Arrow(("hand_l", 0, 8), ("sh_r", 26, -10), bow=-22)]),
            Frame(f2, hl, [Arrow(("elbow_l", -10, -16), ("elbow_l", 14, -16))]),
        ],
    )


@drawing("overhead-triceps")
def overhead_triceps():
    f1 = front_standing(arm_l=(93, 92, 92))
    f2 = front_standing(
        trunk=84,
        arm_l=(82, -75, -75),
        arm_r=IK((-6, 176), -1, 180),
        behind=("arm_l",),
    )
    hl = [HL("upper_arm_l", "mid", 0.15, 0.85, z=0.95), Line("hip_l", "sh_l", 0.35, 0.95, width=7)]
    return Drawing(
        static=[floor()],
        frames=[
            Frame(f1, [], [Arrow(("hand_l", 8, 0), ("head", -4, 6), bow=-16)]),
            Frame(f2, hl),
        ],
    )


@drawing("upper-back-round", contacts=[["ankle_n"]] * 2)
def upper_back_round():
    f1 = standing(arm_n=(0, 0, 0), arm_f=(2, 0, 0))
    f2 = standing(trunk=95, curve=8, head=58, face=-25, arm_n=(-10, -8, -8), arm_f=(-8, -8, -8))
    hl = [HL("trunk", "post", 0.55, 0.95)]
    return Drawing(
        static=[floor()],
        frames=[
            Frame(f1, [], [Arrow(("hand_n", 2, 9), ("hand_n", 24, 9))]),
            Frame(f2, hl, [Arrow(("shoulder", -20, -24), ("shoulder", -20, 6), bow=10)]),
        ],
    )


def _desk_lean(hip_x, trunk):
    hip = (hip_x, reach_y(hip_x, -8))
    return Pose(
        hip=hip,
        trunk=trunk,
        head=trunk + 10,
        leg_n=IK((-6, F), 1, 0),
        leg_f=IK((-10, F), 1, 0),
        arm_n=IK((36, 77.6), -1, 180),
        arm_f=IK((37, 77.6), -1, 180),
    )


@drawing("wrist-flexor", contacts=[["ankle_n"]] * 2)
def wrist_flexor():
    f1, f2 = _desk_lean(-6, 48), _desk_lean(-22, 44)
    hl = [HL("forearm_n", -0.5, 0.1, 0.9)]
    return Drawing(
        static=[floor(), table(24, 74, 50)],
        frames=[Frame(f1, hl, [Arrow(("hip", 6, 12), ("hip", -18, 12))]), Frame(f2, hl)],
    )


@drawing("wrist-extensor", contacts=[["ankle_n"]] * 2)
def wrist_extensor():
    f1, f2 = _desk_lean(-6, 48), _desk_lean(-22, 44)
    hl = [HL("forearm_n", 0.5, 0.1, 0.9)]
    return Drawing(
        static=[floor(), table(24, 74, 50)],
        frames=[
            Frame(f1, hl, [Arrow(("hip", 6, 12), ("hip", -18, 12))], [fingers_up()]),
            Frame(f2, hl, [], [fingers_up()]),
        ],
    )


@drawing("upper-trap-neck")
def upper_trap_neck():
    hold = IK((-21, 52), -1, -90)
    f1 = front_sitting(arm_l=hold)
    f2 = front_sitting(arm_l=hold, head=62, arm_r=IK((-2, 134), -1, 200))
    hl = [Line("neck_top", "sh_l", 0.05, 0.85, width=7)]
    return Drawing(
        static=[floor(), chair_front()],
        frames=[Frame(f1, hl, [Arrow(("head", 4, 18), ("head", 20, 6), bow=-8)]), Frame(f2, hl)],
    )


# ================================================================== more stretches


@drawing("seated-hamstring", contacts=[["ankle_f"]] * 2)
def seated_hamstring():
    legs = dict(leg_n=IK((78, 6), 1, 70), leg_f=IK((40, F), 1, 0))
    f1 = Pose(hip=(0, SEAT_HIP), trunk=90, **legs, arm_n=IK((24, 52), -1), arm_f=IK((22, 52), -1))
    f2 = Pose(hip=(0, SEAT_HIP), trunk=58, **legs, arm_n=IK((36, 53), -1), arm_f=IK((34, 53), -1))
    hl = [HL("thigh_n", "post", 0.12, 0.88)]
    return Drawing(
        static=[floor(), chair(10, SEAT, 40, 1)],
        frames=[
            Frame(f1, hl, [Arrow(("shoulder", 8, 14), ("shoulder", 30, 0), bow=-8)]),
            Frame(f2, hl),
        ],
    )


@drawing("standing-hip-flexor", contacts=[["ankle_f", "toe_n"]] * 2)
def standing_hip_flexor():
    back = (-46, 12)
    legs = dict(leg_n=IK(back, -1, -35), leg_f=IK((32, F), 1, 0))
    f1 = Pose(hip=(-6, 82.3), trunk=92, **legs, **ARMS_DOWN)
    f2 = Pose(hip=(4, 78), trunk=92, **legs, **ARMS_DOWN)
    hl = [HL("thigh_n", "ant", 0.0, 0.5), Blob("hip", 0, 9, 6.5)]
    return Drawing(
        static=[floor()],
        frames=[Frame(f1, hl, [Arrow(("hip", -32, 2), ("hip", -9, 2))]), Frame(f2, hl)],
    )


@drawing("couch-stretch", contacts=[["ankle_f"]] * 2)
def couch_stretch():
    knee = (-34, KN + 4)

    def pose(hip_from_knee, trunk, hands):
        hip = add(knee, hip_from_knee, LEN["thigh"])
        return Pose(
            hip=hip,
            trunk=trunk,
            leg_n=(hip_from_knee + 180, 90, 180),
            leg_f=IK((16, F), 1, 0),
            arm_n=hands,
            arm_f=hands,
        )

    f1 = pose(68, 50, IK((14, 50), -1, -60))
    f2 = pose(80, 86, IK((10, 55), -1, -60))
    hl = [HL("thigh_n", "ant", 0.05, 0.9), Blob("hip", 0, 9, 6.5)]
    return Drawing(
        static=[floor(), couch(-39, 48, 40, 1), cushion(-45, -23)],
        frames=[
            Frame(f1, hl, [Arrow(("shoulder", -14, 10), ("shoulder", -24, 34), bow=8)]),
            Frame(f2, hl),
        ],
    )


@drawing("seated-figure-four", contacts=[["ankle_f"]] * 2)
def seated_figure_four():
    legs = dict(leg_f=(0, -90, 0), leg_n=IK((46, 56), 1), lengths={"thigh_n": 30, "shin_n": 28})
    f1 = Pose(hip=(0, SEAT_HIP), trunk=90, **legs, arm_n=IK((30, 66), -1), arm_f=IK((28, 64), -1))
    f2 = Pose(hip=(0, SEAT_HIP), trunk=62, **legs, arm_n=IK((36, 64), -1), arm_f=IK((34, 62), -1))
    hl = [Blob("hip", 200, 6, 7), HL("thigh_n", "post", 0.0, 0.45)]
    return Drawing(
        static=[floor(), chair(12, SEAT, 40, 1)],
        frames=[
            Frame(f1, hl, [Arrow(("shoulder", 8, 14), ("shoulder", 30, 0), bow=-8)]),
            Frame(f2, hl),
        ],
    )


@drawing("pigeon", contacts=[["knee_n", "ankle_f"]] * 2)
def pigeon():
    legs = dict(
        leg_n=(-29, 185, 200),
        leg_f=IK((-86, KN), -1, 180),
        lengths={"thigh_n": 34, "shin_n": 18, "foot_n": 8},
    )
    f1 = Pose(
        hip=(0, 22), trunk=60, **legs, arm_n=IK((31, 13.5), -1, -90), arm_f=IK((29, 13.5), -1, -90)
    )
    f2 = Pose(
        hip=(0, 22), trunk=14, head=-20, face=-80, **legs, arm_n=(-90, 0, 0), arm_f=(-90, 0, 0)
    )
    hl = [Blob("hip", 130, 7, 7), HL("thigh_n", "post", 0.0, 0.5)]
    return Drawing(
        static=[floor()],
        frames=[
            Frame(f1, hl, [Arrow(("shoulder", 16, 4), ("shoulder", 32, -22), bow=-8)]),
            Frame(f2, hl),
        ],
    )


@drawing("levator-neck")
def levator_neck():
    # Side view: the key movement is the head turning and bending forward and down
    # (nose toward the armpit), which sets it apart from the upper-trap side tilt.
    common = dict(
        hip=(0, SEAT_HIP),
        trunk=90,
        leg_n=(0, -90, 0),
        leg_f=(0, -90, 0),
        arm_f=IK((-6, 52), -1, -90),
    )
    f1 = Pose(**common, arm_n=(-70, -10, -10))
    f2 = Pose(**common, head=35, face=-80, arm_n=IK((6, 126), -1, -30))
    hl = [HL("neck", "post", 0.0, 1.0, width=0.9), Blob("shoulder", 150, 7, 6)]
    return Drawing(
        static=[floor(), chair(14, SEAT, 40, 1)],
        frames=[Frame(f1, hl, [Arrow(("head", 16, 8), ("head", 20, -12), bow=-8)]), Frame(f2, hl)],
    )


@drawing("standing-side-bend")
def standing_side_bend():
    f1 = front_standing(arm_l=(95, 95, 95))
    f2 = front_standing(trunk=76, arm_l=(70, 40, 35), arm_r=IK((20, 92), 1, 180))
    hl = [Line("hip_l", "sh_l", 0.1, 0.95, width=8)]
    return Drawing(
        static=[floor()],
        frames=[
            Frame(f1, [], [Arrow(("hand_l", 6, 0), ("hand_l", 42, -22), bow=-14)]),
            Frame(f2, hl),
        ],
    )


@drawing("seated-toe-pull")
def seated_toe_pull():
    p = front_sitting(
        leg_l=(160, -2, 60),
        leg_r=(-85, -88, -20),
        lengths={"thigh_l": 18, "thigh_r": 2.5, "foot_l": 9},
        arm_r=IK((24, 64), 1, 90),
        arm_l=IK((8, 56), -1, -20),
    )
    hl = [HL("foot_l", "mid", 0.0, 1.0, width=1.0)]
    return Drawing(
        static=[floor(), chair_front()],
        frames=[Frame(p, hl, [Arrow(("toe_l", 12, -4), ("toe_l", 4, 10), bow=6)])],
    )


# ================================================================== mobility & warm-ups


@drawing("march-warm-up", contacts=[["ankle_f"], ["ankle_n"]])
def march_warm_up():
    hip = (0, STAND_HIP)
    f1 = Pose(
        hip=hip, leg_n=(0, -90, 0), leg_f=IK((0, F), 1, 0), arm_n=(-125, -100), arm_f=(-55, -20)
    )
    f2 = Pose(
        hip=hip, leg_f=(0, -90, 0), leg_n=IK((0, F), 1, 0), arm_f=(-125, -100), arm_n=(-55, -20)
    )
    return Drawing(
        static=[floor()],
        frames=[
            Frame(f1, [], [Arrow(("knee_n", 12, -24), ("knee_n", 12, -4))]),
            Frame(f2, [], [Arrow(("knee_f", 12, -24), ("knee_f", 12, -4))]),
        ],
    )


@drawing("dynamic-warm-up", contacts=[["ankle_f"]] * 2)
def dynamic_warm_up():
    # The support (a wall or chair back) is beside the person, so it's drawn as a backdrop
    # and the far hand reaches out to the side (foreshortened).
    hip = (0, STAND_HIP)
    common = dict(
        hip=hip,
        leg_f=IK((0, F), 1, 0),
        arm_f=(-60, -40, -30),
        arm_n=(-80, -70),
        lengths={"upper_arm_f": 16, "forearm_f": 14},
    )
    f1 = Pose(**common, leg_n=(-30, -30, 60))
    f2 = Pose(**common, leg_n=(-122, -122, -32))
    return Drawing(
        static=[floor(), backdrop(-24, 40, 190)],
        frames=[
            Frame(f1, [], [Arrow((68, 30), (-34, 14), bow=26)]),
            Frame(f2, [], [Arrow((-38, 22), (64, 38), bow=-26)]),
        ],
    )


@drawing("chin-tuck")
def chin_tuck():
    common = dict(
        hip=(0, SEAT_HIP),
        trunk=90,
        leg_n=(0, -90, 0),
        leg_f=(0, -90, 0),
        arm_n=(-90, -20),
        arm_f=(-90, -20),
    )
    f1 = Pose(**common, head=76, face=0)
    f2 = Pose(**common, head=100, face=0)
    hl = [HL("neck", "post", 0.0, 0.7, width=0.9)]
    return Drawing(
        static=[chair(14, SEAT, 40, 1)],
        focus=["head", "shoulder", "neck_top", "elbow_n"],
        max_scale=2.0,
        view_pad=20,
        frames=[Frame(f1, hl, [Arrow(("head", 30, -5), ("head", 16, -5))]), Frame(f2, hl)],
    )


@drawing("seated-thoracic-extension")
def seated_thoracic_extension():
    legs = dict(leg_n=(0, -90, 0), leg_f=(0, -90, 0))
    f1 = Pose(hip=(0, SEAT_HIP), trunk=90, **legs, arm_n=(65, 160, 250), arm_f=(63, 162, 250))
    f2 = Pose(
        hip=(0, SEAT_HIP),
        trunk=112,
        curve=-5,
        head=125,
        **legs,
        arm_n=(88, 182, 272),
        arm_f=(86, 184, 272),
    )
    hl = [HL("trunk", "post", 0.5, 0.95)]
    return Drawing(
        static=[floor(), chair(14, SEAT, 40, 1)],
        frames=[
            Frame(f1, hl, [Arrow(("shoulder", 6, 24), ("shoulder", -18, 16), bow=8)]),
            Frame(f2, hl),
        ],
    )


def _quadruped(curve=0.0, head=-10, face=-70, **kw):
    knee = (0, KN)
    base = dict(
        hip=add(knee, 90, LEN["thigh"]),
        trunk=14,
        head=head,
        face=face,
        curve=curve,
        leg_n=(-90, 180, 180),
        leg_f=(-90, 180, 180),
        arm_n=IK((54, WR), -1, 0),
        arm_f=IK((54, WR), -1, 0),
    )
    base.update(kw)
    return Pose(**base)


@drawing("cat-cow", contacts=[["knee_n", "wrist_n"]] * 2)
def cat_cow():
    f1 = _quadruped(curve=10, head=-55, face=-130)
    f2 = _quadruped(curve=-8, head=35, face=0)
    return Drawing(
        static=[floor()],
        frames=[
            Frame(f1, [HL("trunk", "post", 0.1, 0.9)], [Arrow(("hip", 27, 26), ("hip", 27, 42))]),
            Frame(f2, [HL("trunk", "ant", 0.15, 0.75)], [Arrow(("hip", 27, -8), ("hip", 27, -24))]),
        ],
    )


# ================================================================== foam roller


@drawing("roll-upper-back", contacts=[["ankle_n"]] * 2)
def roll_upper_back():
    def pose(shift):
        hip = (40 + shift, 24)
        return Pose(
            hip=hip,
            trunk=175.8,
            head=168,
            leg_n=IK((90, F), 1, 0),
            leg_f=IK((92, F), 1, 0),
            arm_n=(60, 200, 200),
            arm_f=(58, 202, 202),
        )

    hl = [HL("trunk", "post", 0.62, 0.98)]
    return Drawing(
        static=[floor(), roller_at(0)],
        frames=[Frame(pose(0), hl, [Arrow(("hip", 0, 24), ("hip", 20, 24))]), Frame(pose(14), hl)],
    )


@drawing("roll-quads")
def roll_quads():
    def pose(shift):
        hip = (12 + shift, 24)
        return Pose(
            hip=hip,
            trunk=11.2,
            head=20,
            face=-60,
            leg_n=(185, 195, 200),
            leg_f=(186, 197, 202),
            arm_n=(-90, 0, 0),
            arm_f=(-90, 0, 0),
        )

    hl = [HL("thigh_n", "ant", 0.1, 0.9)]
    return Drawing(
        static=[floor(), roller_at(0)],
        frames=[
            Frame(pose(0), hl, [Arrow(("shoulder", -6, 20), ("shoulder", 18, 20))]),
            Frame(pose(26), hl),
        ],
    )


@drawing("roll-calves")
def roll_calves():
    def pose(shift):
        hip = (-70 + shift, 24)
        return Pose(
            hip=hip,
            trunk=145,
            head=110,
            leg_n=IK((18 + shift, 19), 1, 80),
            leg_f=IK((20 + shift, 30), 1, 80),
            arm_n=IK((-120 + shift, WR), 1, 180),
            arm_f=IK((-118 + shift, WR), 1, 180),
        )

    hl = [HL("shin_n", "post", 0.15, 0.85)]
    return Drawing(
        static=[floor(), roller_at(0)],
        frames=[Frame(pose(0), hl, [Arrow(("hip", -2, 22), ("hip", 22, 22))]), Frame(pose(30), hl)],
    )


# ================================================================== B deep-squat practice


@drawing("ankle-rocks", contacts=[["ankle_n", "ankle_f"]] * 2)
def ankle_rocks():
    wall_x = 45
    ankle = (21, F)

    def pose(knee_x, hip_from_knee, trunk):
        dy = math.sqrt(LEN["shin"] ** 2 - (knee_x - ankle[0]) ** 2)
        knee = (knee_x, ankle[1] + dy)
        hip = add(knee, hip_from_knee, LEN["thigh"])
        shin = math.degrees(math.atan2(ankle[1] - knee[1], ankle[0] - knee[0]))
        return Pose(
            hip=hip,
            trunk=trunk,
            leg_n=(hip_from_knee + 180, shin, 0),
            leg_f=IK((-38, F), 1, 0),
            arm_n=IK((wall_x - 10, 126), -1, 0),
            arm_f=IK((wall_x - 10, 129), -1, 0),
        )

    f1 = pose(25.5, 148, 76)
    f2 = pose(wall_x - 5.3, 140, 78)
    hl = [HL("shin_n", "post", 0.4, 0.95)]
    return Drawing(
        static=[floor(), wall(wall_x)],
        frames=[Frame(f1, hl, [Arrow(("knee_n", 8, 8), ("knee_n", 18, 4))]), Frame(f2, hl)],
    )


@drawing("adductor-rock-back")
def adductor_rock_back():
    # Top view, head to the right. Image-top leg ("l") is straight out to the side with the
    # foot planted, toes forward; image-bottom leg ("r") kneels with the knee under the hip
    # and the shin back along the floor. Rocking back moves the hips toward the kneeling
    # heel while both the knee and the straight leg's foot stay put.
    foot = (3, 66)
    knee_r = (-2, -13)

    def pose(hip_x):
        hip_l, hip_r = (hip_x, 9), (hip_x, -9)
        a_l = math.degrees(math.atan2(foot[1] - hip_l[1], foot[0] - hip_l[0]))
        d_l = math.dist(hip_l, foot)
        a_r = math.degrees(math.atan2(knee_r[1] - hip_r[1], knee_r[0] - hip_r[0]))
        d_r = max(math.dist(hip_r, knee_r), 2)
        arm = (58 - (hip_x + TRUNK)) / 2
        return Pose(
            view="front",
            hip=(hip_x, 0),
            trunk=0,
            leg_l=(a_l, a_l, 0),
            leg_r=(a_r, 180, 180),
            arm_l=(0, 0, 0),
            arm_r=(0, 0, 0),
            lengths={
                "thigh_l": d_l / 2,
                "shin_l": d_l / 2,
                "thigh_r": d_r,
                "shin_r": 40,
                "foot_l": 9,
                "foot_r": 8,
                "upper_arm": max(arm, 2),
                "forearm": max(arm, 2),
                "hand": 7,
            },
        )

    f1, f2 = pose(0), pose(-24)
    hl = [HL("thigh_l", "mid", 0.05, 0.95)]
    return Drawing(
        static=[mat(-70, 110, -40, 84)],
        floorless=True,
        extent=[(-70, -40), (110, 84)],
        frames=[Frame(f1, hl, [Arrow(("hip", -12, 0), ("hip", -36, 0))]), Frame(f2, hl)],
    )


def _deep_squat(ankle=(0, F), shin_from_ankle=55, thigh_back=190, trunk=62, foot=0, **kw):
    knee = add(ankle, shin_from_ankle, LEN["shin"])
    hip = add(knee, thigh_back, LEN["thigh"])
    thigh = thigh_back - 180
    shin = shin_from_ankle + 180
    base = dict(hip=hip, trunk=trunk, leg_n=(thigh, shin, foot), leg_f=(thigh, shin, foot))
    base.update(kw)
    return Pose(**base)


SQUAT_HL = [HL("shin_n", "post", 0.4, 0.9), Blob("hip", 200, 7, 7)]


@drawing("squat-hold-supported", contacts=[["ankle_n"]] * 2)
def squat_hold_supported():
    f1 = standing(
        hip=(2, STAND_HIP), trunk=82, arm_n=IK((36, 102), -1, 0), arm_f=IK((36, 106), -1, 0)
    )
    f2 = _deep_squat(arm_n=IK((36, 62), -1, 0), arm_f=IK((36, 66), -1, 0))
    return Drawing(
        static=[floor(), doorframe(42)],
        frames=[Frame(f1, [], [Arrow(("hip", -28, 6), ("hip", -28, -36))]), Frame(f2, SQUAT_HL)],
    )


@drawing("squat-hold-heels-raised", contacts=[[], []])
def squat_hold_heels_raised():
    ankle = (0, F + 4.5)
    f1 = standing(
        hip=(0, F + 4.5 + LEG - 0.5),
        leg_n=IK(ankle, 1, -12),
        leg_f=IK(ankle, 1, -12),
        arm_n=(-5, -5, 0),
        arm_f=(-3, -5, 0),
    )
    f2 = _deep_squat(
        ankle=ankle,
        shin_from_ankle=62,
        thigh_back=192,
        trunk=60,
        foot=-12,
        arm_n=(-5, -5, 0),
        arm_f=(-3, -5, 0),
    )
    return Drawing(
        static=[floor(), towel(-12, 9, 4.5)],
        frames=[Frame(f1, [], [Arrow(("hip", -28, 6), ("hip", -28, -36))]), Frame(f2, SQUAT_HL)],
    )


ELBOWS_IN = dict(arm_n=IK((40, 56), -1, 30), arm_f=IK((38, 54), -1, 30))


@drawing("squat-hold-short", contacts=[["ankle_n"]] * 2)
def squat_hold_short():
    f1 = standing(arm_n=(0, 0, 0), arm_f=(2, 0, 0))
    f2 = _deep_squat(**ELBOWS_IN)
    return Drawing(
        static=[floor()],
        frames=[Frame(f1, [], [Arrow(("hip", -28, 6), ("hip", -28, -36))]), Frame(f2, SQUAT_HL)],
    )


@drawing("squat-hold-long", contacts=[["ankle_n"]] * 2)
def squat_hold_long():
    f1 = _deep_squat(arm_n=(-6, -6, 0), arm_f=(-4, -6, 0))
    f2 = _deep_squat(trunk=56, **ELBOWS_IN)
    return Drawing(
        static=[floor()],
        frames=[
            Frame(f1, SQUAT_HL),
            Frame(f2, SQUAT_HL, [Arrow(("hip", -24, -10), ("hip", -4, -14), bow=-6)]),
        ],
    )


@drawing("resting-squat", contacts=[["ankle_n"]])
def resting_squat():
    p = _deep_squat(
        trunk=55,
        curve=6,
        head=35,
        face=-40,
        arm_n=IK((42, 36), -1, -70),
        arm_f=IK((40, 34), -1, -70),
    )
    return Drawing(static=[floor()], frames=[Frame(p, SQUAT_HL)])


# ================================================================== C strength: squat


@drawing("sit-to-stand", contacts=[["ankle_n"]] * 2)
def sit_to_stand():
    f1 = Pose(
        hip=(0, SEAT_HIP),
        trunk=75,
        leg_n=IK((40, F), 1, 0),
        leg_f=IK((38, F), 1, 0),
        arm_n=(0, 0, 0),
        arm_f=(2, 0, 0),
    )
    f2 = standing(
        hip=(38, STAND_HIP),
        leg_n=IK((40, F), 1, 0),
        leg_f=IK((38, F), 1, 0),
        arm_n=(0, 0, 0),
        arm_f=(2, 0, 0),
    )
    hl = [HL("thigh_n", "ant", 0.1, 0.9), Blob("hip", 200, 7, 7)]
    return Drawing(
        static=[floor(), chair(6, SEAT, 40, 1)],
        frames=[Frame(f1, hl, [Arrow(("hip", -4, 18), ("hip", 22, 44), bow=-8)]), Frame(f2, hl)],
    )


@drawing("bodyweight-squat", contacts=[["ankle_n"]] * 2)
def bodyweight_squat():
    f1 = standing(arm_n=(0, 0, 0), arm_f=(2, 0, 0))
    f2 = _deep_squat(shin_from_ankle=64, thigh_back=183, trunk=48, arm_n=(0, 0, 0), arm_f=(2, 0, 0))
    hl = [HL("thigh_n", "ant", 0.1, 0.9), Blob("hip", 200, 7, 7)]
    return Drawing(
        static=[floor()],
        frames=[
            Frame(f1, hl, [Arrow(("hip", -26, 6), ("hip", -26, -30))]),
            Frame(f2, hl, [Arrow(("hip", -20, -6), ("hip", -20, 30))]),
        ],
    )


@drawing("split-squat", contacts=[["ankle_n", "toe_f"]] * 2)
def split_squat():
    legs = dict(leg_n=IK((30, F), 1, 0), leg_f=IK((-46, 12.5), 1, -38))
    f1 = Pose(hip=(-8, 82.3), trunk=88, **legs, **ARMS_DOWN)
    f2 = Pose(hip=(-8, 50), trunk=88, **legs, **ARMS_DOWN)
    hl = [HL("thigh_n", "ant", 0.1, 0.9), Blob("hip", 200, 7, 7)]
    return Drawing(
        static=[floor()],
        frames=[
            Frame(f1, hl, [Arrow(("hip", -26, 4), ("hip", -26, -26))]),
            Frame(f2, hl, [Arrow(("hip", -24, -4), ("hip", -24, 26))]),
        ],
    )


@drawing("rfe-split-squat", contacts=[["ankle_n"]] * 2)
def rfe_split_squat():
    legs = dict(leg_n=IK((25, F), 1, 0), leg_f=IK((-55, 45), 1, 180))
    f1 = Pose(hip=(-8, reach_y(-8, 25)), trunk=86, **legs, **ARMS_DOWN)
    f2 = Pose(hip=(-10, 48), trunk=84, **legs, **ARMS_DOWN)
    hl = [HL("thigh_n", "ant", 0.1, 0.9), Blob("hip", 200, 7, 7)]
    return Drawing(
        static=[floor(), chair(-46, SEAT, 40, 1, back=False)],
        frames=[
            Frame(f1, hl, [Arrow(("hip", 18, 4), ("hip", 18, -26))]),
            Frame(f2, hl, [Arrow(("hip", 20, -4), ("hip", 20, 26))]),
        ],
    )


# ================================================================== C strength: hip hinge

SHOULDER_FLOOR = (-TRUNK, SUP)
ARMS_FLOOR = dict(arm_n=(-15, 0, 0), arm_f=(-15, 0, 0))


def _bridge_pose(lift_deg, near_leg, far_leg=None):
    hip = add(SHOULDER_FLOOR, lift_deg, TRUNK)
    return Pose(
        hip=hip,
        trunk=lift_deg + 180,
        head=180,
        leg_n=near_leg,
        leg_f=far_leg or near_leg,
        **ARMS_FLOOR,
    )


@drawing("glute-bridge", contacts=[["shoulder", "hip", "ankle_n"], ["shoulder", "ankle_n"]])
def glute_bridge():
    leg = IK((42, F), 1, 0)
    f1, f2 = _bridge_pose(0, leg), _bridge_pose(24, leg)
    hl = [Blob("hip", -80, 5, 7), HL("thigh_n", "post", 0.1, 0.6)]
    return Drawing(
        static=[floor()],
        frames=[Frame(f1, hl, [Arrow(("hip", 0, 16), ("hip", 0, 40))]), Frame(f2, hl)],
    )


def _leg_in_line(pose_fn, lift):
    """Single-leg bridge: the free (far) leg extended in line with the planted thigh."""
    tmp = pose_fn(lift, IK((42, F), 1, 0))
    th = kinematics(tmp)["A"]["thigh_n"]
    return pose_fn(lift, IK((42, F), 1, 0), (th, th, th + 90))


@drawing(
    "single-leg-glute-bridge", contacts=[["shoulder", "hip", "ankle_n"], ["shoulder", "ankle_n"]]
)
def single_leg_glute_bridge():
    f1, f2 = _leg_in_line(_bridge_pose, 0), _leg_in_line(_bridge_pose, 24)
    hl = [Blob("hip", -80, 5, 7), HL("thigh_n", "post", 0.1, 0.6)]
    return Drawing(
        static=[floor()],
        frames=[Frame(f1, hl, [Arrow(("hip", 0, 16), ("hip", 0, 40))]), Frame(f2, hl)],
    )


COUCH_SH = (-40, 48.5)


def _thrust_pose(drop_deg, near_leg, far_leg=None):
    hip = add(COUCH_SH, drop_deg, TRUNK)
    trunk = drop_deg + 180
    return Pose(
        hip=hip,
        trunk=trunk,
        head=max(trunk, 150),
        leg_n=near_leg,
        leg_f=far_leg or near_leg,
        arm_n=(196, 182, 180),
        arm_f=(198, 184, 182),
    )


@drawing("hip-thrust", contacts=[["ankle_n"]] * 2)
def hip_thrust():
    leg = IK((58, F), 1, 0)
    f1, f2 = _thrust_pose(-38, leg), _thrust_pose(0, leg)
    hl = [Blob("hip", -80, 5, 7), HL("thigh_n", "post", 0.1, 0.6)]
    return Drawing(
        static=[floor(), couch(-34, 36, 40, 1)],
        frames=[Frame(f1, hl, [Arrow(("hip", 4, 18), ("hip", 4, 44))]), Frame(f2, hl)],
    )


@drawing("single-leg-hip-thrust", contacts=[["ankle_n"]] * 2)
def single_leg_hip_thrust():
    leg = IK((58, F), 1, 0)
    f1 = _thrust_pose(-38, leg, (60, -25, 70))
    f2 = _thrust_pose(0, leg, (70, -15, 75))
    hl = [Blob("hip", -80, 5, 7), HL("thigh_n", "post", 0.1, 0.6)]
    return Drawing(
        static=[floor(), couch(-34, 36, 40, 1)],
        frames=[Frame(f1, hl, [Arrow(("hip", 4, 18), ("hip", 4, 44))]), Frame(f2, hl)],
    )


# ================================================================== C strength: row

BACK_HL = [HL("trunk", "post", 0.55, 0.95), Blob("shoulder", 180, 6, 6)]


@drawing("doorframe-row", contacts=[["ankle_n"]] * 2)
def doorframe_row():
    ankle = (0, F)

    def pose(angle):
        hip, _ = body_line(ankle, angle)
        return Pose(
            hip=hip,
            trunk=angle,
            head=angle - 10,
            leg_n=IK(ankle, 1, 0),
            leg_f=IK(ankle, 1, 0),
            arm_n=IK((13, 124), -1, 0),
            arm_f=IK((13, 130), -1, 0),
        )

    return Drawing(
        static=[floor(), doorframe(22)],
        frames=[
            Frame(pose(104), BACK_HL, [Arrow(("shoulder", 6, -8), ("shoulder", 30, -4))]),
            Frame(pose(95), BACK_HL),
        ],
    )


@drawing("band-seated-row", contacts=[["hip"]] * 2)
def band_seated_row():
    legs = dict(leg_n=IK((86, KN), 1, 80), leg_f=IK((86, KN), 1, 80))
    f1 = Pose(hip=(0, SUP), trunk=88, **legs, arm_n=IK((50, 42), -1, 0), arm_f=IK((50, 44), -1, 0))
    f2 = Pose(hip=(0, SUP), trunk=88, **legs, arm_n=IK((16, 48), -1, 0), arm_f=IK((16, 50), -1, 0))
    bands = [band(("wrist_n",), ("toe_n", -2, -2)), band(("wrist_f",), ("toe_n", -2, -2))]
    return Drawing(
        static=[floor()],
        frames=[
            Frame(f1, BACK_HL, [Arrow(("wrist_n", -2, 12), ("wrist_n", -28, 16))], bands),
            Frame(f2, BACK_HL, [], bands),
        ],
    )


ANCHOR_CHEST = (92, 124)


def _door_edge():
    return [box(94, 100, 200), anchor_dot(ANCHOR_CHEST)]


@drawing("band-standing-row", contacts=[["ankle_n"]] * 2)
def band_standing_row():
    hip = (0, STAND_HIP - 2)
    f1 = standing(hip=hip, arm_n=IK((52, 126), -1, 0), arm_f=IK((52, 128), -1, 0))
    f2 = standing(hip=hip, arm_n=IK((14, 120), -1, 0), arm_f=IK((14, 122), -1, 0))
    bands = [band(("wrist_n",), ANCHOR_CHEST), band(("wrist_f",), ANCHOR_CHEST)]
    return Drawing(
        static=[floor(), *_door_edge()],
        frames=[
            Frame(f1, BACK_HL, [Arrow(("wrist_n", -2, 12), ("wrist_n", -28, 12))], bands),
            Frame(f2, BACK_HL, [], bands),
        ],
    )


@drawing("band-single-arm-row", contacts=[["ankle_n", "ankle_f"]] * 2)
def band_single_arm_row():
    legs = dict(leg_n=IK((-24, F), 1, 0), leg_f=IK((22, F), 1, 0))
    hip = (-2, reach_y(-2, -24))
    f1 = Pose(hip=hip, **legs, arm_n=IK((50, 126), -1, 0), arm_f=(-80, -88))
    f2 = Pose(hip=hip, **legs, arm_n=IK((6, 118), -1, 0), arm_f=(-80, -88))
    bands = [band(("wrist_n",), ANCHOR_CHEST)]
    return Drawing(
        static=[floor(), *_door_edge()],
        frames=[
            Frame(f1, BACK_HL, [Arrow(("wrist_n", -2, 12), ("wrist_n", -30, 12))], bands),
            Frame(f2, BACK_HL, [], bands),
        ],
    )


# ================================================================== C strength: upper back


@drawing("wall-slide")
def wall_slide():
    f1 = front_standing(arm_l=(200, 95, 95), arm_r=(-20, 85, 85))
    f2 = front_standing(arm_l=(118, 112, 112), arm_r=(62, 68, 68))
    hl = [Blob("sh_l", 160, 4, 6), Blob("sh_r", 20, 4, 6)]
    return Drawing(
        static=[floor(), backdrop(-80, 80, 205)],
        frames=[
            Frame(
                f1,
                hl,
                [
                    Arrow(("wrist_l", -6, 6), ("wrist_l", -2, 32), bow=6),
                    Arrow(("wrist_r", 6, 6), ("wrist_r", 2, 32), bow=-6),
                ],
            ),
            Frame(f2, hl),
        ],
    )


@drawing("band-pull-apart")
def band_pull_apart():
    # Arms reaching forward at shoulder height point at the viewer, so they're drawn short.
    short = {"upper_arm": 11, "forearm": 9, "hand": 6}
    f1 = front_standing(arm_l=(-100, -82, -90), arm_r=(-80, -98, -90), lengths=short)
    f2 = front_standing(arm_l=(178, 180, 180), arm_r=(2, 0, 0))
    bands = [band(("hand_l",), ("hand_r",))]
    hl = [Blob("sh_l", 150, 4, 6), Blob("sh_r", 30, 4, 6)]
    return Drawing(
        static=[floor()],
        frames=[
            Frame(
                f1,
                hl,
                [
                    Arrow(("wrist_l", -10, 10), ("wrist_l", -42, 10)),
                    Arrow(("wrist_r", 10, 10), ("wrist_r", 42, 10)),
                ],
                bands,
            ),
            Frame(f2, hl, [], bands),
        ],
    )


ANCHOR_HEAD = (92, 150)


@drawing("band-face-pull", contacts=[["ankle_n"]] * 2)
def band_face_pull():
    f1 = standing(arm_n=IK((52, 150), -1, 0), arm_f=IK((52, 152), -1, 0))
    f2 = standing(
        arm_n=(170, 80, 80), arm_f=(172, 82, 82), lengths={"upper_arm_n": 14, "upper_arm_f": 14}
    )
    bands = [band(("wrist_n",), ANCHOR_HEAD), band(("wrist_f",), ANCHOR_HEAD)]
    return Drawing(
        static=[floor(), box(94, 100, 200), anchor_dot(ANCHOR_HEAD)],
        frames=[
            Frame(f1, BACK_HL, [Arrow(("wrist_n", -4, 12), ("wrist_n", -34, 16))], bands),
            Frame(f2, BACK_HL, [], bands),
        ],
    )


# ================================================================== C strength: core

CORE_HL = [HL("trunk", "ant", 0.15, 0.7)]


@drawing("bird-dog", contacts=[["knee_n", "wrist_n"], ["knee_n", "wrist_f"]])
def bird_dog():
    f1 = _quadruped(head=-5, face=-80)
    f2 = _quadruped(head=0, face=-70, arm_n=(9, 9, 9), leg_f=(182, 182, 182))
    hl = [*CORE_HL, Blob("hip", 160, 7, 6.5)]
    return Drawing(
        static=[floor()],
        frames=[
            Frame(
                f1,
                hl,
                [
                    Arrow(("wrist_n", 10, 14), ("wrist_n", 36, 50), bow=8),
                    Arrow(("knee_f", -10, 14), ("knee_f", -60, 42), bow=-8),
                ],
            ),
            Frame(f2, hl),
        ],
    )


@drawing("dead-bug", contacts=[["shoulder", "hip"]] * 2)
def dead_bug():
    common = dict(hip=(0, SUP), trunk=180, head=180)
    f1 = Pose(
        **common, arm_n=(90, 90, 90), arm_f=(92, 92, 92), leg_n=(90, 0, 90), leg_f=(88, -2, 88)
    )
    f2 = Pose(
        **common, arm_n=(168, 168, 168), arm_f=(92, 92, 92), leg_n=(90, 0, 90), leg_f=(10, 10, 100)
    )
    return Drawing(
        static=[floor()],
        frames=[
            Frame(
                f1,
                CORE_HL,
                [
                    Arrow(("hand_n", -8, 2), ("hand_n", -46, -36), bow=14),
                    Arrow(("ankle_f", 8, -4), ("ankle_f", 44, -30), bow=-12),
                ],
            ),
            Frame(f2, CORE_HL),
        ],
    )


@drawing("forearm-plank", contacts=[["elbow_n", "knee_n"], ["elbow_n", "toe_n"]])
def forearm_plank():
    sh = (70, 34.5)
    arms = dict(arm_n=(-90, 0, 0), arm_f=(-90, 0, 0))
    knee = (sh[0] - 94.6, KN)
    th1 = math.degrees(math.atan2(sh[1] - knee[1], sh[0] - knee[0]))
    hip1 = add(sh, th1 + 180, TRUNK)
    f1 = Pose(
        hip=hip1,
        trunk=th1,
        head=th1,
        face=-80,
        leg_n=(th1 + 180, 180, 180),
        leg_f=(th1 + 180, 180, 180),
        **arms,
    )
    ankle = (sh[0] - 141, 18)
    th2 = math.degrees(math.atan2(sh[1] - ankle[1], sh[0] - ankle[0]))
    hip2 = add(sh, th2 + 180, TRUNK)
    f2 = Pose(
        hip=hip2,
        trunk=th2,
        head=th2,
        face=-80,
        leg_n=(th2 + 180, th2 + 180, -80),
        leg_f=(th2 + 180, th2 + 180, -80),
        **arms,
    )
    hl = [*CORE_HL, Blob("shoulder", -20, 9, 5.5)]
    return Drawing(
        static=[floor()],
        frames=[Frame(f1, hl, [Arrow(("knee_n", 4, 6), ("knee_n", 4, 26))]), Frame(f2, hl)],
    )


def _high_plank(ankle=(-65.9, 18), sh=(70, 63.3), foot=-80, **kw):
    th = math.degrees(math.atan2(sh[1] - ankle[1], sh[0] - ankle[0]))
    length = math.dist(ankle, sh)
    leg_len = length - TRUNK
    hip = add(ankle, th, leg_len)
    lengths = kw.pop("lengths", {})
    if abs(leg_len - LEG) > 0.5:
        scale = leg_len / LEG
        lengths = {"thigh": LEN["thigh"] * scale, "shin": LEN["shin"] * scale, **lengths}
    base = dict(
        hip=hip,
        trunk=th,
        head=th,
        face=-80,
        leg_n=(th + 180, th + 180, foot),
        leg_f=(th + 180, th + 180, foot),
        arm_n=IK((sh[0], WR), 1, 0),
        arm_f=IK((sh[0], WR), 1, 0),
        lengths=lengths,
    )
    base.update(kw)
    return Pose(**base)


@drawing("plank-shoulder-taps", contacts=[["wrist_n", "toe_n"], ["wrist_f", "toe_n"]])
def plank_shoulder_taps():
    f1 = _high_plank()
    f2 = _high_plank(arm_n=(-112, 76, 76))
    hl = [*CORE_HL]
    return Drawing(
        static=[floor()],
        frames=[
            Frame(f1, hl, [Arrow(("wrist_n", 12, 4), ("shoulder", 14, 4), bow=-14)]),
            Frame(f2, hl),
        ],
    )


def _side_plank(trunk, legs, **kw):
    """Front view side plank on the image-left forearm. The bottom shoulder stays over the
    elbow; ``legs`` is a function hip_l, hip_r -> dict of leg specs."""
    sh_l = (-40, 34.5)
    perp = trunk - 90
    shoulder = add(sh_l, perp, FRONT["shoulder_half"])
    hip = add(shoulder, trunk + 180, TRUNK)
    hip_l = add(hip, perp + 180, FRONT["hip_half"])
    hip_r = add(hip, perp, FRONT["hip_half"])
    leg_spec = dict(legs(hip_l, hip_r))
    lengths = {"forearm_l": 9, "hand_l": 6, **leg_spec.pop("lengths", {}), **kw.pop("lengths", {})}
    base = dict(
        view="front",
        hip=hip,
        trunk=trunk,
        arm_l=(-90, 190, 190),
        arm_r=IK((hip_r[0] + 2, hip_r[1] + 4), 1, -60),
        **leg_spec,
    )
    base.update(kw)
    return Pose(lengths=lengths, **base)


def _knees(hip_l, hip_r):
    def ang(h, target):
        return math.degrees(math.atan2(target[1] - h[1], target[0] - h[0]))

    return {
        "leg_l": (ang(hip_l, (hip_l[0] + 44, KN)), -20, 0),
        "leg_r": (ang(hip_l, (hip_l[0] + 44, KN)), -20, 0),
        "lengths": {"shin_l": 6, "shin_r": 6, "foot_l": 3, "foot_r": 3},
    }


def _straight(lift_r=0.0):
    def legs(hip_l, hip_r):
        a = math.degrees(
            math.atan2(F - hip_l[1], math.sqrt(max(1.0, LEG**2 - (hip_l[1] - F) ** 2)))
        )
        return {"leg_l": (a, a, 0), "leg_r": (a + lift_r, a + lift_r, lift_r)}

    return legs


SIDE_HL = [Line("hip_l", "sh_l", 0.1, 0.9, width=7, shift=3), Blob("hip_l", 250, 5, 6)]


@drawing("side-plank-knees", contacts=[["elbow_l"], ["elbow_l", "knee_l"]])
def side_plank_knees():
    f1 = _side_plank(145, _knees)
    f2 = _side_plank(160, _knees)
    return Drawing(
        static=[floor()],
        frames=[Frame(f1, SIDE_HL, [Arrow(("hip", 12, -2), ("hip", 12, 20))]), Frame(f2, SIDE_HL)],
    )


@drawing("side-plank", contacts=[["elbow_l", "ankle_l"], ["elbow_l", "ankle_l"]])
def side_plank():
    f1 = _side_plank(145, _straight())
    f2 = _side_plank(160, _straight())
    return Drawing(
        static=[floor()],
        frames=[Frame(f1, SIDE_HL, [Arrow(("hip", 12, -2), ("hip", 12, 20))]), Frame(f2, SIDE_HL)],
    )


@drawing("side-plank-leg-lift", contacts=[["elbow_l", "ankle_l"]] * 2)
def side_plank_leg_lift():
    f1 = _side_plank(160, _straight())
    f2 = _side_plank(160, _straight(lift_r=18))
    hl = [*SIDE_HL, Blob("hip_r", 60, 6, 6)]
    return Drawing(
        static=[floor()],
        frames=[
            Frame(f1, hl, [Arrow(("ankle_r", 0, 8), ("ankle_r", -6, 34), bow=6)]),
            Frame(f2, hl),
        ],
    )


# ================================================================== C strength: push

PUSH_HL = [HL("trunk", "ant", 0.65, 0.95), HL("upper_arm_n", "post", 0.15, 0.85)]


@drawing("wall-push-up", contacts=[["ankle_n"]] * 2)
def wall_push_up():
    ankle = (-26, F)

    def pose(angle):
        hip, _ = body_line(ankle, angle)
        return Pose(
            hip=hip,
            trunk=angle,
            head=angle,
            leg_n=IK(ankle, 1, 0),
            leg_f=IK(ankle, 1, 0),
            arm_n=IK((57, 140), -1, 90),
            arm_f=IK((57, 143), -1, 90),
        )

    return Drawing(
        static=[floor(), wall(60)],
        frames=[
            Frame(pose(78), PUSH_HL, [Arrow(("head", -12, 24), ("head", 14, 24))]),
            Frame(pose(72), PUSH_HL, [Arrow(("head", 10, 24), ("head", -16, 24))]),
        ],
    )


@drawing("incline-push-up", contacts=[["ankle_n"]] * 2)
def incline_push_up():
    ankle = (-40, F)

    def pose(angle):
        hip, _ = body_line(ankle, angle)
        return Pose(
            hip=hip,
            trunk=angle,
            head=angle,
            leg_n=IK(ankle, 1, -10),
            leg_f=IK(ankle, 1, -10),
            arm_n=IK((52, 78), -1, 0),
            arm_f=IK((53, 78), -1, 0),
        )

    return Drawing(
        static=[floor(), table(48, 74, 50)],
        frames=[
            Frame(pose(60), PUSH_HL, [Arrow(("head", -4, 28), ("head", 14, 14))]),
            Frame(pose(50), PUSH_HL, [Arrow(("head", 10, 18), ("head", -8, 32))]),
        ],
    )


def _push_low(ankle=(-65.9, 18), wrist_x=70, sh_y=24, foot=-80):
    sh_x = ankle[0] + math.sqrt((TRUNK + LEG) ** 2 - (sh_y - ankle[1]) ** 2)
    return _high_plank(
        ankle=ankle,
        sh=(sh_x, sh_y),
        foot=foot,
        arm_n=IK((wrist_x, WR), -1, 0),
        arm_f=IK((wrist_x, WR), -1, 0),
    )


@drawing("push-up", contacts=[["wrist_n", "toe_n"]] * 2)
def push_up():
    f1, f2 = _high_plank(), _push_low()
    return Drawing(
        static=[floor()],
        frames=[
            Frame(f1, PUSH_HL, [Arrow(("shoulder", -26, 30), ("shoulder", -26, 8))]),
            Frame(f2, PUSH_HL, [Arrow(("shoulder", -26, 14), ("shoulder", -26, 38))]),
        ],
    )


@drawing("slow-push-up", contacts=[["wrist_n", "toe_n"]] * 2)
def slow_push_up():
    f1, f2 = _high_plank(), _push_low(sh_y=26)
    return Drawing(
        static=[floor()],
        frames=[
            Frame(f1, PUSH_HL, [Arrow(("shoulder", -26, 30), ("shoulder", -26, 8), dash=True)]),
            Frame(f2, PUSH_HL, [Arrow(("shoulder", -26, 14), ("shoulder", -26, 38))]),
        ],
    )


@drawing("feet-elevated-push-up", contacts=[["wrist_n"]] * 2)
def feet_elevated_push_up():
    ankle = (-72, 56)
    f1 = _high_plank(ankle=ankle, sh=(70, 63.3), foot=-75)
    f2 = _push_low(ankle=ankle, sh_y=26, foot=-75)
    return Drawing(
        static=[floor(), chair(-48, SEAT, 40, 1, back=False)],
        frames=[
            Frame(f1, PUSH_HL, [Arrow(("shoulder", -26, 30), ("shoulder", -26, 8))]),
            Frame(f2, PUSH_HL, [Arrow(("shoulder", -26, 14), ("shoulder", -26, 38))]),
        ],
    )


# ================================================================== CLI


def frames_of(name: str) -> list[Path]:
    """Existing frame files for exactly this exercise (``side-plank`` must not match
    ``side-plank-knees``)."""
    return [p for p in OUT.glob(f"{name}-*.svg") if p.stem[len(name) + 1 :].isdigit()]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="comma-separated exercise ids")
    ap.add_argument("--sheet", action="store_true", help="render PNG contact sheets")
    ap.add_argument("--clean", action="store_true", help="delete SVGs with no drawing")
    args = ap.parse_args(argv)
    names = args.only.split(",") if args.only else list(DRAW)
    OUT.mkdir(parents=True, exist_ok=True)
    problems, rendered = [], []
    for name in names:
        d = DRAW[name]()
        for old in frames_of(name):
            old.unlink()
        for i, svg in enumerate(render(d), 1):
            (OUT / f"{name}-{i}.svg").write_text(svg, encoding="utf-8", newline="\n")
            rendered.append((name, i, svg))
        if name in CONTACTS:
            problems += [f"{name}: {p}" for p in contacts_report(d, CONTACTS[name])]
    if args.clean:
        for svg in OUT.glob("*.svg"):
            if svg.stem.rsplit("-", 1)[0] not in DRAW:
                svg.unlink()
    print(f"wrote {len(rendered)} frames for {len(names)} exercises")
    for p in problems:
        print("CONTACT", p)
    if args.sheet:
        make_sheets(rendered)
    return 0


def make_sheets(rendered, per_sheet=12, cols=3):
    import io

    import resvg_py
    from PIL import Image, ImageDraw

    CHECK.mkdir(exist_ok=True)
    for old in CHECK.glob("sheet-*.png"):
        old.unlink()
    tile_w, tile_h, label_h = 480, 360, 26
    for s in range(0, len(rendered), per_sheet):
        chunk = rendered[s : s + per_sheet]
        rows = (len(chunk) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * tile_w, rows * (tile_h + label_h)), "white")
        draw = ImageDraw.Draw(sheet)
        for k, (name, i, svg) in enumerate(chunk):
            png = bytes(resvg_py.svg_to_bytes(svg_string=svg, width=tile_w, height=tile_h))
            img = Image.open(io.BytesIO(png)).convert("RGB")
            x, y = (k % cols) * tile_w, (k // cols) * (tile_h + label_h)
            sheet.paste(img, (x, y + label_h))
            draw.text((x + 8, y + 6), f"{name}  [{i}]", fill="black")
        out = CHECK / f"sheet-{s // per_sheet + 1:02d}.png"
        sheet.save(out)
        print("sheet", out)


if __name__ == "__main__":
    sys.exit(main())
