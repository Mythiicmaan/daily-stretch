"""A tiny pictogram engine for exercise illustrations.

A figure is a set of rigid segments (trunk, neck/head, upper arm, forearm, hand, thigh, shin,
foot) with fixed lengths, posed with absolute angles in degrees (0 = the way the figure faces,
90 = up, -90 = down, 180 = behind). Limbs can also be placed with two-bone IK by giving the
point the wrist or ankle should reach, so feet land exactly on the floor and hands exactly on a
wall. World units are roughly centimetres for a 175 cm adult; the floor is y = 0 and y points up.

Views:
- ``side``: the figure faces right. "n" limbs are nearest the viewer (dark), "f" limbs are
  the far side (light).
- ``front``: the figure faces the viewer (or lies on its back, seen from above). "l" and "r"
  are the left and right of the IMAGE.

Each exercise is drawn as 1-2 frames that share the same camera, so a crossfade between them
shows only the movement. Highlights (orange) mark the target muscles, and arrows (teal) show
the direction of movement or pressure.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

# ---------------------------------------------------------------- body model

LEN = {
    "trunk": 54,
    "neck": 9,
    "head_r": 11,
    "upper_arm": 32,
    "forearm": 27,
    "hand": 10,
    "thigh": 45,
    "shin": 43,
    "foot": 15,
    "heel": 4,
}
WID = {
    "trunk": 25,
    "trunk_front": 0,  # front view uses a polygon
    "neck": 8,
    "upper_arm": 10,
    "forearm": 8.5,
    "hand": 6.5,
    "thigh": 14,
    "shin": 10.5,
    "foot": 6.5,
}
FRONT = {"shoulder_half": 15, "hip_half": 9}
ANKLE_H = 3.6  # ankle height above the floor when the foot is flat
HALO = 3.2  # width of the background outline around limbs

NEAR = "#33507a"
FAR = "#9fb6d6"
HL = "#e8643c"
ARROW = "#169c8a"
PROP = "#cdd2d9"
PROP_DARK = "#a9b0ba"
BAND = "#e3b23c"
BG = "#f5f7fa"
FLOOR = "#aab1bb"

W, H = 320, 240
FLOOR_Y = 222  # SVG y of the world floor (before scaling)


def rad(a: float) -> float:
    return math.radians(a)


def unit(a: float) -> tuple[float, float]:
    return (math.cos(rad(a)), math.sin(rad(a)))


def add(p, a, length):
    u = unit(a)
    return (p[0] + u[0] * length, p[1] + u[1] * length)


def lerp(p, q, t):
    return (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)


def angle_of(p, q) -> float:
    return math.degrees(math.atan2(q[1] - p[1], q[0] - p[0]))


def dist(p, q) -> float:
    return math.hypot(q[0] - p[0], q[1] - p[1])


@dataclass(frozen=True)
class IK:
    """Place the end of a two-bone limb at ``target`` (world coords).

    ``bend`` picks which way the middle joint points: +1 bends counter-clockwise
    from the root->target line, -1 clockwise. For a right-facing figure, knees in front
    of the hip->ankle line use bend=+1 when the ankle is below the hip; elbows behind the
    shoulder->wrist line use bend=-1 when the wrist is below the shoulder.
    ``extra`` is the angle of the last small segment (foot/hand); None = default.
    """

    target: tuple[float, float]
    bend: int = 1
    extra: float | None = None


def solve_ik(root, target, l1, l2, bend):
    d = dist(root, target)
    d = min(max(d, abs(l1 - l2) + 1e-6), l1 + l2 - 1e-6)
    base = angle_of(root, target)
    cos_a = (l1 * l1 + d * d - l2 * l2) / (2 * l1 * d)
    a = math.degrees(math.acos(max(-1.0, min(1.0, cos_a))))
    a1 = base + bend * a
    mid = add(root, a1, l1)
    a2 = angle_of(mid, target)
    return a1, a2


@dataclass
class Pose:
    """One frame of a figure. Angles are absolute degrees; see the module docstring."""

    view: str = "side"
    hip: tuple[float, float] = (0.0, 93.0)
    trunk: float = 90
    head: float | None = None  # neck direction; default continues the trunk
    face: float | None = None  # side view: direction of the nose; default head-90
    # side view limbs: (upper, lower[, end]) angles, or IK
    arm_n: tuple | IK = (-90, -90)
    arm_f: tuple | IK | None = None
    leg_n: tuple | IK = (-90, -90)
    leg_f: tuple | IK | None = None
    # front view limbs
    arm_l: tuple | IK = (-100, -95)
    arm_r: tuple | IK = (-80, -85)
    leg_l: tuple | IK = (-95, -90)
    leg_r: tuple | IK = (-85, -90)
    hide: tuple[str, ...] = ()  # limb names to omit (e.g. hidden behind the body)
    behind: tuple[str, ...] = ()  # limb names drawn behind the torso
    lengths: dict = field(default_factory=dict)  # per-pose overrides, e.g. {"thigh_l": 5}
    curve: float = 0.0  # side view: + rounds the back (flexion), - arches it (extension)


def _limb(root, spec, l1, l2, default_end):
    if isinstance(spec, IK):
        a1, a2 = solve_ik(root, spec.target, l1, l2, spec.bend)
        a3 = spec.extra
    else:
        a1, a2 = spec[0], spec[1]
        a3 = spec[2] if len(spec) > 2 else None
    mid = add(root, a1, l1)
    end = add(mid, a2, l2)
    if a3 is None:
        a3 = default_end(a1, a2)
    return mid, end, a1, a2, a3


def foot_default(a_thigh, a_shin):
    return a_shin + 90  # foot at a right angle to the shin, toes forward


def hand_default(a_upper, a_fore):
    return a_fore


def kinematics(p: Pose) -> dict:
    """Return named joints and segment angles for a pose."""
    J: dict = {"hip": p.hip}
    A: dict = {"trunk": p.trunk}
    ln = p.lengths

    def L(name, side=""):
        return ln.get(f"{name}_{side}", ln.get(name, LEN[name]))

    sh = add(p.hip, p.trunk, L("trunk"))
    J["shoulder"] = sh
    # Control point of the spine curve (side view): + bulges toward the back.
    J["spine_ctrl"] = add(lerp(p.hip, sh, 0.5), p.trunk + 90, p.curve)
    head_a = p.trunk if p.head is None else p.head
    A["head"] = head_a
    J["neck_top"] = add(sh, head_a, LEN["neck"])
    J["head"] = add(sh, head_a, LEN["neck"] + LEN["head_r"])
    if p.view == "side":
        limbs = {
            "arm_n": (sh, p.arm_n),
            "arm_f": (sh, p.arm_f if p.arm_f is not None else p.arm_n),
            "leg_n": (p.hip, p.leg_n),
            "leg_f": (p.hip, p.leg_f if p.leg_f is not None else p.leg_n),
        }
    else:
        perp = p.trunk - 90  # image-right of the spine when upright
        sh_r = add(sh, perp, FRONT["shoulder_half"])
        sh_l = add(sh, perp + 180, FRONT["shoulder_half"])
        hip_r = add(p.hip, perp, FRONT["hip_half"])
        hip_l = add(p.hip, perp + 180, FRONT["hip_half"])
        J.update(sh_r=sh_r, sh_l=sh_l, hip_r=hip_r, hip_l=hip_l)
        limbs = {
            "arm_l": (sh_l, p.arm_l),
            "arm_r": (sh_r, p.arm_r),
            "leg_l": (hip_l, p.leg_l),
            "leg_r": (hip_r, p.leg_r),
        }
    for name, (root, spec) in limbs.items():
        side = name.split("_")[1]
        if name.startswith("arm"):
            l1, l2 = L("upper_arm", side), L("forearm", side)
            mid, end, a1, a2, a3 = _limb(root, spec, l1, l2, hand_default)
            J[f"elbow_{side}"], J[f"wrist_{side}"] = mid, end
            J[f"hand_{side}"] = add(end, a3, L("hand", side))
            A[f"upper_arm_{side}"], A[f"forearm_{side}"], A[f"hand_{side}"] = a1, a2, a3
        else:
            l1, l2 = L("thigh", side), L("shin", side)
            mid, end, a1, a2, a3 = _limb(root, spec, l1, l2, foot_default)
            J[f"knee_{side}"], J[f"ankle_{side}"] = mid, end
            if p.view == "front":
                J[f"toe_{side}"] = add(end, a3, ln.get(f"foot_{side}", 7))
                J[f"heel_{side}"] = end
            else:
                J[f"toe_{side}"] = add(end, a3, L("foot", side))
                J[f"heel_{side}"] = add(end, a3 + 180, LEN["heel"])
            A[f"thigh_{side}"], A[f"shin_{side}"], A[f"foot_{side}"] = a1, a2, a3
        J[f"root_{name}"] = root
    return {"J": J, "A": A}


# ---------------------------------------------------------------- drawing primitives


@dataclass
class Item:
    z: float
    svg: str


@dataclass
class Frame:
    pose: Pose
    highlights: list = field(default_factory=list)
    arrows: list = field(default_factory=list)
    props: list = field(default_factory=list)  # callables (K) -> list[Item]


class Camera:
    def __init__(self, scale: float, cx: float, floor_y: float = FLOOR_Y):
        self.s, self.cx, self.fy = scale, cx, floor_y

    def pt(self, p):
        return ((p[0] - self.cx) * self.s + W / 2, self.fy - p[1] * self.s)

    def xy(self, p) -> str:
        x, y = self.pt(p)
        return f"{x:.1f},{y:.1f}"


def seg(cam, p, q, width, color, z, opacity=1.0) -> Item:
    a, b = cam.pt(p), cam.pt(q)
    op = f' stroke-opacity="{opacity}"' if opacity < 1 else ""
    return Item(
        z,
        f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}" '
        f'stroke="{color}" stroke-width="{width * cam.s:.1f}" stroke-linecap="round"{op}/>',
    )


def circle(cam, c, r, color, z, stroke=None) -> Item:
    x, y = cam.pt(c)
    st = f' stroke="{stroke}" stroke-width="{1.5 * cam.s:.1f}"' if stroke else ""
    return Item(z, f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r * cam.s:.1f}" fill="{color}"{st}/>')


def poly(cam, pts, fill, z, stroke=None, sw=1.5, opacity=1.0) -> Item:
    d = " ".join(cam.xy(p) for p in pts)
    st = (
        f' stroke="{stroke}" stroke-width="{sw * cam.s:.1f}" stroke-linejoin="round"'
        if stroke
        else ""
    )
    op = f' fill-opacity="{opacity}"' if opacity < 1 else ""
    return Item(z, f'<polygon points="{d}" fill="{fill}"{st}{op}/>')


def rect(cam, x0, y0, x1, y1, fill, z, stroke=None, rx=1.5) -> Item:
    a, b = cam.pt((x0, y1)), cam.pt((x1, y0))
    st = f' stroke="{stroke}" stroke-width="{1.2 * cam.s:.1f}"' if stroke else ""
    return Item(
        z,
        f'<rect x="{a[0]:.1f}" y="{a[1]:.1f}" width="{b[0] - a[0]:.1f}" height="{b[1] - a[1]:.1f}" '
        f'rx="{rx * cam.s:.1f}" fill="{fill}"{st}/>',
    )


def path(cam, pts, color, width, z, closed=False, dash=None) -> Item:
    d = "M " + " L ".join(cam.xy(p) for p in pts) + (" Z" if closed else "")
    da = f' stroke-dasharray="{dash}"' if dash else ""
    return Item(
        z,
        f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width * cam.s:.1f}" '
        f'stroke-linecap="round" stroke-linejoin="round"{da}/>',
    )


# ---------------------------------------------------------------- figure rendering


def draw_figure(cam: Camera, p: Pose, K: dict) -> list[Item]:
    J, A = K["J"], K["A"]
    out: list[Item] = []
    hide = set(p.hide)

    behind = set(p.behind)

    def zfor(name, z):
        return 0.9 if name in behind else z

    def limb(parts, color, z):
        """Draw a limb with a thin background-coloured outline (halo) so it stays readable
        where it crosses the body. The halo skips the root of the limb to avoid a ring at
        the shoulder or hip joint."""
        for i, (a, b, w) in enumerate(parts):
            start = lerp(a, b, 0.3) if i == 0 else a
            out.append(seg(cam, start, b, w + HALO, BG, z - 0.05))
        for a, b, w in parts:
            out.append(seg(cam, a, b, w, color, z))

    def arm(side, color, z):
        if f"arm_{side}" in hide:
            return
        z = zfor(f"arm_{side}", z)
        limb(
            [
                (J[f"root_arm_{side}"], J[f"elbow_{side}"], WID["upper_arm"]),
                (J[f"elbow_{side}"], J[f"wrist_{side}"], WID["forearm"]),
                (J[f"wrist_{side}"], J[f"hand_{side}"], WID["hand"]),
            ],
            color,
            z,
        )

    def leg(side, color, z):
        if f"leg_{side}" in hide:
            return
        z = zfor(f"leg_{side}", z)
        limb(
            [
                (J[f"root_leg_{side}"], J[f"knee_{side}"], WID["thigh"]),
                (J[f"knee_{side}"], J[f"ankle_{side}"], WID["shin"]),
                (J[f"heel_{side}"], J[f"toe_{side}"], WID["foot"]),
            ],
            color,
            z,
        )

    def head():
        out.append(circle(cam, J["head"], LEN["head_r"] + HALO / 2, BG, 2.05))
        out.append(circle(cam, J["head"], LEN["head_r"], NEAR, 2.1))

    def nose(face):
        tip = add(J["head"], face, LEN["head_r"] + 3.2)
        b1 = add(J["head"], face + 32, LEN["head_r"] - 1)
        b2 = add(J["head"], face - 32, LEN["head_r"] - 1)
        out.append(poly(cam, [b1, tip, b2], NEAR, 2.1))

    if p.view == "side":
        leg("f", FAR, 1)
        arm("f", FAR, 1.2)
        spine = spine_points(K)
        out.append(path(cam, spine, BG, WID["trunk"] + HALO, 1.95))
        out.append(path(cam, spine, NEAR, WID["trunk"], 2))
        out.append(seg(cam, J["shoulder"], J["neck_top"], WID["neck"], NEAR, 2))
        head()
        nose(A["head"] - 90 if p.face is None else p.face)
        leg("n", NEAR, 3)
        arm("n", NEAR, 3.2)
    else:
        leg("l", NEAR, 1)
        leg("r", NEAR, 1)
        torso = [J["sh_l"], J["sh_r"], J["hip_r"], J["hip_l"]]
        out.append(poly(cam, torso, NEAR, 2, stroke=NEAR, sw=9))
        out.append(seg(cam, J["shoulder"], J["neck_top"], WID["neck"], NEAR, 2))
        head()
        if p.face is not None:
            nose(p.face)
        arm("l", NEAR, 3)
        arm("r", NEAR, 3)
    return out


def bezier(p0, c, p1, t):
    u = 1 - t
    return (
        u * u * p0[0] + 2 * u * t * c[0] + t * t * p1[0],
        u * u * p0[1] + 2 * u * t * c[1] + t * t * p1[1],
    )


def spine_points(K, t0=0.0, t1=1.0, offset=0.0, n=12):
    """Points along the (possibly curved) spine, optionally offset toward the back (+)."""
    J = K["J"]
    p0, c, p1 = J["hip"], J["spine_ctrl"], J["shoulder"]
    pts = []
    for i in range(n + 1):
        t = t0 + (t1 - t0) * i / n
        a = bezier(p0, c, p1, max(0.0, t - 0.01))
        b = bezier(p0, c, p1, min(1.0, t + 0.01))
        q = bezier(p0, c, p1, t)
        pts.append(add(q, angle_of(a, b) + 90, offset))
    return pts


# ---------------------------------------------------------------- highlights & arrows

# For each segment: (start joint, end joint, sign of the anterior side relative to the
# counter-clockwise normal of the segment). Positive = CCW normal is the front of the body.
SEGMENTS = {
    "trunk": ("hip", "shoulder", -1),
    "neck": ("shoulder", "head", -1),
    **{f"upper_arm_{s}": (f"root_arm_{s}", f"elbow_{s}", 1) for s in "nflr"},
    **{f"forearm_{s}": (f"elbow_{s}", f"wrist_{s}", 1) for s in "nflr"},
    **{f"thigh_{s}": (f"root_leg_{s}", f"knee_{s}", 1) for s in "nflr"},
    **{f"shin_{s}": (f"knee_{s}", f"ankle_{s}", 1) for s in "nflr"},
    **{f"foot_{s}": (f"heel_{s}", f"toe_{s}", 1) for s in "nflr"},
}
SEG_WIDTH = {
    "trunk": WID["trunk"],
    "neck": WID["neck"],
    "upper_arm": WID["upper_arm"],
    "forearm": WID["forearm"],
    "thigh": WID["thigh"],
    "shin": WID["shin"],
    "foot": WID["foot"],
}


def _seg_z(name: str) -> float:
    if name in ("trunk", "neck"):
        return 2.5
    side = name.rsplit("_", 1)[-1]
    return 1.5 if side == "f" else 3.5


@dataclass(frozen=True)
class HL_:
    """Highlight part of a segment: ``side`` is 'ant', 'post', 'mid', or a number in
    [-1, 1] (signed offset along the CCW normal, as a fraction of half the segment width).
    ``t0``/``t1`` are the fractions of the segment to cover."""

    segment: str
    side: str | float = "mid"
    t0: float = 0.15
    t1: float = 0.85
    width: float = 0.55  # fraction of segment width
    z: float | None = None  # draw order override (e.g. for limbs drawn behind the body)


def draw_highlight(cam, K, h: HL_) -> list[Item]:
    J = K["J"]
    a_name, b_name, ant = SEGMENTS[h.segment]
    p, q = J[a_name], J[b_name]
    base = h.segment.rsplit("_", 1)[0] if h.segment not in SEG_WIDTH else h.segment
    sw = SEG_WIDTH.get(base, 10)
    named = {"ant": ant, "post": -ant, "mid": 0}
    off = named[h.side] * 0.45 if isinstance(h.side, str) else h.side
    z = _seg_z(h.segment) + 0.1 if h.z is None else h.z
    shift = off * sw / 2
    if h.segment == "trunk" and "spine_ctrl" in J:
        pts = spine_points(K, h.t0, h.t1, shift)
        return [path(cam, pts, HL, sw * h.width, z)]
    n = angle_of(p, q) + 90
    p2 = add(lerp(p, q, h.t0), n, shift)
    q2 = add(lerp(p, q, h.t1), n, shift)
    return [seg(cam, p2, q2, sw * h.width, HL, z, opacity=0.95)]


@dataclass(frozen=True)
class Line:
    """Highlight along the line between two joints (useful in front view), e.g. the side of
    the torso from ``hip_l`` to ``sh_l``. ``shift`` moves it sideways (CCW normal)."""

    a: str
    b: str
    t0: float = 0.1
    t1: float = 0.9
    width: float = 8
    shift: float = 0
    z: float = 3.6


def draw_line(cam, K, ln: Line) -> list[Item]:
    p, q = resolve(K, (ln.a,)), resolve(K, (ln.b,))
    n = angle_of(p, q) + 90
    p2 = add(lerp(p, q, ln.t0), n, ln.shift)
    q2 = add(lerp(p, q, ln.t1), n, ln.shift)
    return [seg(cam, p2, q2, ln.width, HL, ln.z, opacity=0.95)]


@dataclass(frozen=True)
class Blob:
    """A round highlight at a joint, pushed out along a direction (degrees) by ``d``."""

    joint: str
    angle: float
    d: float = 8
    r: float = 7
    z: float = 3.6


def draw_blob(cam, K, b: Blob) -> list[Item]:
    c = add(K["J"][b.joint], b.angle, b.d)
    return [circle(cam, c, b.r, HL, b.z)]


@dataclass(frozen=True)
class Arrow:
    """Arrow from ``a`` to ``b``. Points are (joint, dx, dy) or (x, y). ``bow`` curves it
    (positive = bulge to the left of the direction of travel)."""

    a: tuple
    b: tuple
    bow: float = 0.0
    z: float = 6
    dash: bool = False  # dashed = slow movement


def resolve(K, p):
    if isinstance(p[0], str):
        j = K["J"][p[0]]
        dx = p[1] if len(p) > 1 else 0
        dy = p[2] if len(p) > 2 else 0
        return (j[0] + dx, j[1] + dy)
    return p


def draw_arrow(cam, K, ar: Arrow) -> list[Item]:
    a, b = resolve(K, ar.a), resolve(K, ar.b)
    mid = lerp(a, b, 0.5)
    n = angle_of(a, b) + 90
    ctrl = add(mid, n, ar.bow)
    A, C, B = cam.pt(a), cam.pt(ctrl), cam.pt(b)
    # direction at the end of a quadratic bezier = B - C
    ang = math.atan2(B[1] - C[1], B[0] - C[0])
    hl = 9 * cam.s
    left = (B[0] - hl * math.cos(ang - 0.45), B[1] - hl * math.sin(ang - 0.45))
    right = (B[0] - hl * math.cos(ang + 0.45), B[1] - hl * math.sin(ang + 0.45))
    # stop the shaft a little short so the head is crisp
    sx, sy = B[0] - 0.6 * hl * math.cos(ang), B[1] - 0.6 * hl * math.sin(ang)
    w = 3.6 * cam.s
    da = f' stroke-dasharray="{5 * cam.s:.1f} {4 * cam.s:.1f}"' if ar.dash else ""
    return [
        Item(
            ar.z,
            f'<path d="M {A[0]:.1f},{A[1]:.1f} Q {C[0]:.1f},{C[1]:.1f} {sx:.1f},{sy:.1f}" '
            f'fill="none" stroke="{ARROW}" stroke-width="{w:.1f}" stroke-linecap="round"{da}/>',
        ),
        Item(
            ar.z,
            f'<polygon points="{B[0]:.1f},{B[1]:.1f} {left[0]:.1f},{left[1]:.1f} '
            f'{right[0]:.1f},{right[1]:.1f}" fill="{ARROW}"/>',
        ),
    ]


# ---------------------------------------------------------------- props


def floor(x0=-400, x1=400):
    return lambda cam, K: [seg(cam, (x0, -1), (x1, -1), 2, FLOOR, 0)]


def wall(x, top=200, side="right"):
    def f(cam, K):
        x0, x1 = (x, x + 7) if side == "right" else (x - 7, x)
        return [rect(cam, x0, 0, x1, top, PROP, 0.2, stroke=PROP_DARK, rx=0.5)]

    return f


def doorframe(x, top=203, side="right"):
    """Side view of a door frame: the vertical post the hand or forearm rests on."""

    def f(cam, K):
        x0, x1 = (x, x + 9) if side == "right" else (x - 9, x)
        return [
            rect(cam, x0, 0, x1, top, PROP, 0.2, stroke=PROP_DARK, rx=0.5),
            rect(cam, x0 - 12, top, x1 + 12, top + 7, PROP, 0.2, stroke=PROP_DARK, rx=0.5),
        ]

    return f


def chair(x_front, seat=46, depth=40, facing=1, back=True, z=0.3):
    """Side view chair. ``x_front`` is the seat's front edge; the seat extends behind it
    (away from ``facing``)."""

    def f(cam, K):
        xb = x_front - facing * depth
        lo, hi = sorted((x_front, xb))
        items = [rect(cam, lo, seat - 4, hi, seat, PROP_DARK, z, rx=1.5)]
        items.append(
            seg(cam, (x_front - facing * 3, 0), (x_front - facing * 3, seat - 4), 3, PROP_DARK, z)
        )
        items.append(seg(cam, (xb + facing * 3, 0), (xb + facing * 3, seat - 4), 3, PROP_DARK, z))
        if back:
            items.append(
                seg(cam, (xb + facing * 2, seat), (xb + facing * 1, seat + 42), 4, PROP_DARK, z)
            )
        return items

    return f


def box(x0, x1, top, z=0.3, color=PROP):
    return lambda cam, K: [rect(cam, x0, 0, x1, top, color, z, stroke=PROP_DARK, rx=1.5)]


def table(x_edge, top=74, depth=55, facing=1):
    def f(cam, K):
        xb = x_edge + facing * depth
        lo, hi = sorted((x_edge, xb))
        return [
            rect(cam, lo, top - 4, hi, top, PROP_DARK, 0.3, rx=1),
            seg(cam, (x_edge + facing * 4, 0), (x_edge + facing * 4, top - 4), 3, PROP_DARK, 0.3),
            seg(cam, (xb - facing * 4, 0), (xb - facing * 4, top - 4), 3, PROP_DARK, 0.3),
        ]

    return f


def couch(x_front, seat=44, depth=60, facing=1, z=0.3):
    def f(cam, K):
        xb = x_front - facing * depth
        lo, hi = sorted((x_front, xb))
        back_lo, back_hi = sorted((xb, xb + facing * 14))
        return [
            rect(cam, lo, 6, hi, seat, PROP, z, stroke=PROP_DARK, rx=5),
            rect(cam, back_lo, 6, back_hi, seat + 38, PROP, z, stroke=PROP_DARK, rx=5),
        ]

    return f


def mat(x0, x1, y0, y1):
    """Top-view floor mat behind a lying figure."""
    return lambda cam, K: [rect(cam, x0, y0, x1, y1, "#e4e8ee", 0, stroke=PROP, rx=6)]


def towel(x0, x1, h=3):
    return lambda cam, K: [rect(cam, x0, 0, x1, h, "#8fc1b5", 0.4, rx=1)]


def roller(joint, dx=0, dy=0, r=7.5, z=0.5):
    def f(cam, K):
        c = resolve(K, (joint, dx, dy))
        return [circle(cam, c, r, "#7fb3a6", z, stroke="#5f9488")]

    return f


def roller_at(x, r=7.5, z=0.5):
    return lambda cam, K: [circle(cam, (x, r), r, "#7fb3a6", z, stroke="#5f9488")]


def band(*points, z=4.5, dash=None):
    """A band or strap through points ((joint, dx, dy) or (x, y))."""

    def f(cam, K):
        return [path(cam, [resolve(K, p) for p in points], BAND, 3.2, z, dash=dash)]

    return f


def cushion(x0, x1, h=4):
    return lambda cam, K: [rect(cam, x0, 0, x1, h, "#d9c7e8", 0.4, rx=2)]


# ---------------------------------------------------------------- exercise -> SVG


@dataclass
class Drawing:
    frames: list[Frame]
    static: list = field(default_factory=list)  # props drawn identically in every frame
    view_pad: float = 14
    extent: list = field(default_factory=list)  # extra world points to keep in view
    focus: list | None = None  # only frame these joints (close-ups)
    max_scale: float = 1.0
    floorless: bool = False  # top views: center vertically instead of standing on the floor


def _bbox(points):
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def make_camera(drawing: Drawing, kins) -> Camera:
    pts = list(drawing.extent)
    for K in kins:
        if drawing.focus:
            pts.extend(K["J"][j] for j in drawing.focus)
        else:
            pts.extend(v for k, v in K["J"].items() if k != "spine_ctrl")
    x0, y0, x1, y1 = _bbox(pts)
    pad = drawing.view_pad + 12
    x0, x1, y0, y1 = x0 - pad, x1 + pad, y0 - pad, y1 + pad
    if drawing.floorless or drawing.focus:
        s = min(drawing.max_scale, W / (x1 - x0), H / (y1 - y0))
        cy = (y0 + y1) / 2
        return Camera(s, (x0 + x1) / 2, H / 2 + cy * s)
    y0 = min(0, y0)
    s = min(drawing.max_scale, W / (x1 - x0), (FLOOR_Y - 8) / (y1 - y0))
    return Camera(s, (x0 + x1) / 2, FLOOR_Y + min(0, y0) * s)


def render(drawing: Drawing) -> list[str]:
    """Render all frames with one shared camera. Returns SVG strings."""
    kins = [kinematics(fr.pose) for fr in drawing.frames]
    cam = make_camera(drawing, kins)
    out = []
    for fr, K in zip(drawing.frames, kins, strict=True):
        items: list[Item] = []
        for prop in drawing.static:
            items.extend(prop(cam, kins[0]))
        for prop in fr.props:
            items.extend(prop(cam, K))
        items.extend(draw_figure(cam, fr.pose, K))
        for h in fr.highlights:
            if isinstance(h, Blob):
                items.extend(draw_blob(cam, K, h))
            elif isinstance(h, Line):
                items.extend(draw_line(cam, K, h))
            else:
                items.extend(draw_highlight(cam, K, h))
        for ar in fr.arrows:
            items.extend(draw_arrow(cam, K, ar))
        items.sort(key=lambda it: it.z)
        body = "\n  ".join(it.svg for it in items)
        out.append(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" '
            f'width="{W}" height="{H}" role="img">\n'
            f'  <rect width="{W}" height="{H}" rx="14" fill="{BG}"/>\n  {body}\n</svg>\n'
        )
    return out


def contacts_report(drawing: Drawing, contacts: list[list[str]], tol: float = 2.5) -> list[str]:
    """Check that named joints sit on the floor in each frame (y ~ ANKLE_H for ankles/feet,
    ~half the segment width for knees, hands, hips, shoulders)."""
    expect = {
        "ankle": ANKLE_H,
        "toe": ANKLE_H,
        "heel": ANKLE_H,
        "knee": WID["shin"] / 2,
        "wrist": WID["forearm"] / 2,
        "elbow": WID["forearm"] / 2,
        "hand": WID["hand"] / 2,
        "hip": WID["trunk"] / 2,
        "shoulder": WID["trunk"] / 2,
        "head": LEN["head_r"],
    }
    problems = []
    for i, (fr, names) in enumerate(zip(drawing.frames, contacts, strict=False)):
        J = kinematics(fr.pose)["J"]
        for n in names:
            want = expect[n.split("_")[0]]
            got = J[n][1]
            if abs(got - want) > tol:
                problems.append(f"frame {i + 1}: {n} at y={got:.1f}, expected ~{want:.1f}")
    return problems
