"""Designed forms for the creature path (OBJECTS_PLAN.md, Stage 4, route B): the shapes a creature's
skin is made from, as rings of points lofted into surfaces, the way a car's shell is lofted through
its sections. Nothing here is a plain tube: a head has a skull, a brow over each eye, eye sockets,
a snout with nostril mounds and a lower jaw on its hinge; a trunk has a deep keeled chest, a tucked
loin and hips; a leg has its muscle masses, its joints and separate toes.

Every table is in shares of one measure (a head's in cranium radii, a trunk's in chest depths), read
off side and top views of the nearest real animals: a monitor lizard's and a crocodile's skull for a
reptile head, a wolf's for a beast's, a big cat's trunk and limbs for a dragon's body.

Plain Python: the Graph these functions draw into is tools.creature.Graph.
"""

import math

RING = 16   # points round every lofted section


def _add(a, b):
    return [a[0] + b[0], a[1] + b[1], a[2] + b[2]]


def _mul(a, k):
    return [a[0] * k, a[1] * k, a[2] * k]


def _sub(a, b):
    return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def _norm(a):
    n = math.sqrt(_dot(a, a))
    return [a[0] / n, a[1] / n, a[2] / n] if n > 1e-12 else [0.0, 0.0, 1.0]


def _lerp(a, b, t):
    return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t]


def _turn(v, axis, deg):
    k = _norm(axis)
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return _add(_add(_mul(v, c), _mul(_cross(k, v), s)), _mul(k, _dot(k, v) * (1 - c)))


def ring(centre, side, up, w, top, bottom, e_top=2.4, e_bottom=2.2, ridge=0.0, keel=0.0, n=RING):
    """One section: half-width w across `side`, `top` above the centre and `bottom` below it along
    `up`, each half a superellipse (2 is an ellipse, higher is boxier). ridge raises the top's middle
    to a crest (a spine line), keel sharpens the bottom's middle (a breastbone)."""
    pts = []
    for k in range(n):
        a = 2 * math.pi * k / n
        c, s = math.cos(a), math.sin(a)
        e = e_top if s >= 0 else e_bottom
        x = w * math.copysign(abs(c) ** (2.0 / e), c)
        z = (top if s >= 0 else bottom) * math.copysign(abs(s) ** (2.0 / e), s)
        mid = max(0.0, 1.0 - abs(x) / max(w, 1e-9)) ** 3
        if s > 0:
            z += ridge * mid
        elif s < 0:
            z -= keel * mid
        pts.append(_add(_add(centre, _mul(side, x)), _mul(up, z)))
    return pts


def _interp(table, s):
    """A table of (station, values...) rows read at station s (linear between rows)."""
    if s <= table[0][0]:
        return table[0][1:]
    for a, b in zip(table, table[1:]):
        if s <= b[0]:
            t = (s - a[0]) / max(b[0] - a[0], 1e-9)
            return tuple(a[i] + (b[i] - a[i]) * t for i in range(1, len(a)))
    return table[-1][1:]


# --- heads ---------------------------------------------------------------------------------------
# rows: (station 0 back of the skull .. 1 snout tip, half-width, top, bottom) in cranium radii.
# `stop`: the station where the forehead falls to the snout; stations after it stretch with the snout.
HEADS = {
    "reptile": {"skull": [(0.00, 0.55, 0.50, -0.40), (0.10, 0.86, 0.74, -0.30), (0.22, 1.00, 0.82, -0.24),
                          (0.34, 0.95, 0.80, -0.20), (0.44, 0.78, 0.60, -0.17), (0.60, 0.64, 0.46, -0.15),
                          (0.80, 0.56, 0.40, -0.13), (0.92, 0.50, 0.40, -0.12), (1.00, 0.36, 0.24, -0.10)],
                "jaw": [(0.06, 0.62, -0.26, -0.58), (0.22, 0.92, -0.22, -0.66), (0.40, 0.74, -0.18, -0.50),
                        (0.62, 0.58, -0.15, -0.40), (0.84, 0.48, -0.13, -0.32), (0.98, 0.30, -0.11, -0.22)],
                "eye": (0.31, 0.80, 0.44), "brow": ((0.20, 0.66, 0.80), (0.44, 0.50, 0.62), 0.20),
                "nostril": (0.93, 0.27, 0.36), "hinge": (0.12, -0.30), "stop": 0.44, "e_top": 2.8},
    "beast": {"skull": [(0.00, 0.60, 0.60, -0.45), (0.12, 0.92, 0.92, -0.34), (0.26, 1.00, 1.00, -0.26),
                        (0.40, 0.90, 0.92, -0.22), (0.50, 0.66, 0.56, -0.18), (0.66, 0.52, 0.42, -0.16),
                        (0.84, 0.46, 0.38, -0.14), (0.95, 0.42, 0.38, -0.13), (1.00, 0.30, 0.26, -0.11)],
              "jaw": [(0.08, 0.66, -0.28, -0.62), (0.26, 0.86, -0.24, -0.66), (0.46, 0.60, -0.19, -0.46),
                      (0.66, 0.46, -0.16, -0.36), (0.86, 0.40, -0.14, -0.30), (0.97, 0.28, -0.12, -0.22)],
              "eye": (0.40, 0.62, 0.50), "brow": ((0.28, 0.56, 0.92), (0.48, 0.40, 0.66), 0.17),
              "nostril": (0.97, 0.16, 0.30), "hinge": (0.14, -0.32), "stop": 0.50, "e_top": 2.3},
    # a wolf's, read off side and front views of a wolf's head: a domed skull as wide as it is high, a clear
    # step down at the stop, a muzzle half the head's length that stays deep and ends blunt at the nose,
    # eyes set forward under the brow, a jaw deep under the muzzle
    "wolf": {"skull": [(0.00, 0.62, 0.62, -0.45), (0.12, 0.95, 0.95, -0.36), (0.26, 1.00, 1.02, -0.30),
                       (0.40, 0.94, 0.96, -0.26), (0.50, 0.66, 0.60, -0.22), (0.58, 0.50, 0.47, -0.20),
                       (0.76, 0.45, 0.44, -0.18), (0.92, 0.41, 0.42, -0.17), (0.98, 0.37, 0.40, -0.15),
                       (1.00, 0.27, 0.30, -0.08)],
             "jaw": [(0.08, 0.66, -0.30, -0.64), (0.26, 0.84, -0.26, -0.66), (0.46, 0.56, -0.22, -0.50),
                     (0.66, 0.43, -0.20, -0.43), (0.86, 0.37, -0.18, -0.37), (0.96, 0.27, -0.16, -0.28)],
             "eye": (0.45, 0.50, 0.54), "brow": ((0.30, 0.58, 0.94), (0.50, 0.36, 0.66), 0.15),
             "nostril": (0.985, 0.13, 0.27), "hinge": (0.14, -0.32), "stop": 0.50, "e_top": 2.3},
}


def designed_head(g, base, F, U, rc, parent, add, mul, norm, cross):
    """A reptile's or a beast's head from its table. base: where the neck ends; F the way the face
    points, U the head's up; rc the cranium radius. Returns nothing; fills g and g.facts."""
    s, h = g.s, g.s["head"]
    T = HEADS[h["shape"] if h["shape"] in HEADS else "beast"]
    S = norm(cross(F, U))
    if S[0] < 0:
        S = mul(S, -1)
    stylised = s["style"] == "stylised"
    snout = h["snout"] * (0.75 if stylised else 1.0)
    usual = {"reptile": 1.25, "beast": 0.85, "wolf": 0.85}.get(h["shape"], 1.0)
    wolf = h["shape"] == "wolf"
    stop = T["stop"]
    stretch = max(0.35, snout / usual)                 # a longer or shorter snout: the part after the stop
    L0 = 2.9 * rc                                      # the table's own head length
    O = add(base, add(mul(F, -0.25 * rc), mul(U, 0.1 * rc)))

    def along(st):
        return st * L0 if st <= stop else (stop + (st - stop) * stretch) * L0

    def at(st, x, z):
        return add(add(add(O, mul(F, along(st))), mul(S, x * rc)), mul(U, z * rc))

    # the skull and upper jaw
    rings = []
    for st, w, top, bottom in T["skull"]:
        mid_z = (top + bottom) / 2
        rings.append(ring(at(st, 0, mid_z), S, U, w * rc, (top - mid_z) * rc, (mid_z - bottom) * rc, e_top=T["e_top"],
                          e_bottom=3.2))
    g.loft(rings, "body", "head")
    # the lower jaw, opened about its hinge
    hs, hz = T["hinge"]
    hinge = at(hs, 0, hz)
    open_deg = h["jaw_open"]

    def swing(p):
        return add(hinge, _turn(_sub(p, hinge), S, open_deg))
    jrings = []
    for st, w, top, bottom in T["jaw"]:
        mid_z = (top + bottom) / 2
        r = ring(at(st, 0, mid_z), S, U, w * rc, (top - mid_z) * rc, (mid_z - bottom) * rc, e_top=3.6, e_bottom=2.0)
        jrings.append([swing(p) for p in r])
    g.loft(jrings, "body", "jaw")
    chin = swing(at(T["jaw"][-1][0], 0, T["jaw"][-1][3]))
    tip = at(1.0, 0, T["skull"][-1][3])
    crown = at(0.26, 0, max(r[2] for r in T["skull"]))
    hb_tail = at(0.5, 0, 0.5)
    g.bone("head", base, hb_tail, parent, rc * 0.5, rc * 0.5, "head")
    g.bone("jaw", hinge, chin, "head", rc * 0.35, rc * 0.2, "jaw")
    # a brow ridge over each eye, the cheek's muscle, the nostril mounds
    (b0, b1, br) = T["brow"]
    es, ex, ez = T["eye"]
    er = rc * h["eyes"]["size"] * (1.5 if stylised else 1.0)
    ns, nx, nz = T["nostril"]
    for sg in (1, -1):
        g.tube([at(b0[0], sg * b0[1], b0[2]), at((b0[0] + b1[0]) / 2, sg * (b0[1] + b1[1]) / 2 * 1.06, (b0[2] + b1[2]) / 2 + 0.05),
                at(b1[0], sg * b1[1], b1[2])], [br * rc * 0.8, br * rc, br * rc * 0.6], "body", "head")
        g.sphere(at(0.2, sg * 0.82, -0.02), rc * 0.34, "body", "head")                 # the jaw muscle
        g.sphere(at(ns - 0.02, sg * nx, nz - 0.04), rc * 0.15, "body", "head")          # the nostril's mound
        g.cut(at(ns + 0.01, sg * (nx + 0.07), nz + 0.03), rc * 0.06)                    # the nostril
        eye = at(es, sg * ex, ez)
        g.cut(add(eye, mul(S, sg * er * 0.1)), er * 1.18)                               # the socket
        g.sphere(add(eye, mul(S, -sg * er * 0.16)), er, "eyes", "head", ring=14)       # the eyeball, set back in it
    if g.s["head"]["eyes"]["count"] == 1:
        pass
    g.facts["head_centre"] = [round(v, 4) for v in at(0.26, 0, 0.3)]
    g.facts["head_radius"] = rc
    g.facts["snout_tip"] = [round(v, 4) for v in tip]
    g.facts["crown"] = [round(v, 4) for v in crown]
    g.facts["head_keep"] = [[round(v, 4) for v in at(0.5, 0, 0.2)], round(1.9 * rc * max(1.0, stretch), 4)]
    if wolf:
        # a black nose on the muzzle's blunt end, dark lips along the mouth's edge
        g.sphere(at(1.0, 0, 0.17), rc * 0.2, "dark", "head", ring=12)
        for sg in (1, -1):
            lip = []
            for st in (0.56, 0.7, 0.84, 0.95):
                w, _top, bottom = _interp(T["skull"], st)
                lip.append(at(st, sg * w * 0.93, bottom + 0.035))
            g.tube(lip, [rc * 0.05] * len(lip), "dark", "head")
            g.prims[-1]["ring"] = 6
    if wolf and h["teeth"] and g.detail == "full":
        # a wolf's teeth: four long canines, a row of small front teeth between them, a few low cheek teeth
        up = _turn(U, S, open_deg)
        for sg in (1, -1):
            w, _top, bottom = _interp(T["skull"], 0.9)
            root = at(0.9, sg * w * 0.8, bottom + 0.1)
            g.cone(root, add(root, mul(U, -rc * 0.36)), rc * 0.065, "teeth", "head", segs=3)
            jw, jtop, _ = _interp(T["jaw"], 0.84)
            root = swing(at(0.84, sg * jw * 0.82, jtop - 0.1))
            g.cone(root, add(root, mul(up, rc * 0.3)), rc * 0.055, "teeth", "jaw", segs=3)
            for st in (0.62, 0.72, 0.8):
                w, _top, bottom = _interp(T["skull"], st)
                root = at(st, sg * w * 0.82, bottom + 0.08)
                g.cone(root, add(root, mul(U, -rc * 0.14)), rc * 0.045, "teeth", "head", segs=2)
            for x in (0.07, 0.19):
                root = at(0.985, sg * x, T["skull"][-2][3] + 0.08)
                g.cone(root, add(root, mul(U, -rc * 0.12)), rc * 0.035, "teeth", "head", segs=2)
    # teeth: the upper row along the lip pointing down, the lower row on the jaw pointing up
    if h["teeth"] and g.detail == "full" and not wolf:
        n = 7
        for k in range(n):
            st = stop + 0.04 + (0.96 - stop) * (k + 0.5) / n
            _, w, top, bottom = (st,) + tuple(_interp(T["skull"], st))
            big = k in (n - 2, n - 4)                                    # two long fangs near the front
            for sg in (1, -1):
                root = at(st, sg * w * 0.8, bottom + 0.1)
                g.cone(root, add(root, mul(U, -rc * (0.3 if big else 0.16))), rc * (0.06 if big else 0.042), "teeth", "head",
                       segs=2)
            if k % 2 == 0:
                _, jw, jtop, _ = (st,) + tuple(_interp(T["jaw"], min(st, 0.95)))
                for sg in (1, -1):
                    root = swing(at(min(st, 0.95), sg * jw * 0.8, jtop - 0.1))
                    up = _turn(U, S, open_deg)
                    g.cone(root, add(root, mul(up, rc * 0.2)), rc * 0.04, "teeth", "jaw", segs=2)
    # a tongue in the open mouth
    if open_deg > 4 and g.detail == "full":
        pts = [swing(at(st, 0, _interp(T["jaw"], st)[1] + 0.02)) for st in (0.3, 0.55, 0.8, 0.93)]
        g.tube(pts, [rc * 0.2, rc * 0.2, rc * 0.15, rc * 0.07], "mouth", "jaw", flat=0.35, up=U)
    return {"S": S, "at": at, "rc": rc, "crown": crown, "T": T}


# --- the trunk of a four-legged creature -----------------------------------------------------------
# rows: (station 0 rump end .. 1 neck base, half-width, top, bottom, keel) in chest depths D, about
# the spine line's centre. A big cat's: hips, a tucked loin, a deep chest behind the elbows.
TRUNK = [(0.00, 0.20, 0.26, -0.22, 0.0), (0.10, 0.36, 0.44, -0.36, 0.0), (0.22, 0.40, 0.47, -0.40, 0.0),
         (0.40, 0.35, 0.45, -0.37, 0.0), (0.58, 0.41, 0.47, -0.47, 0.02), (0.74, 0.44, 0.50, -0.55, 0.05),
         (0.86, 0.43, 0.52, -0.52, 0.06), (0.95, 0.36, 0.47, -0.44, 0.04), (1.00, 0.30, 0.42, -0.36, 0.0)]


def lofted_spine(g, path, radii_table, D, part="body", bone=None, ridge=0.0):
    """One surface through rings set along a path (points from the tail towards the head): at each
    point a row (half-width, top, bottom, keel) in units of D."""
    rings = []
    n = len(path)
    for i, p in enumerate(path):
        a, b = path[max(0, i - 1)], path[min(n - 1, i + 1)]
        t = _norm(_sub(b, a))
        up = _norm(_sub([0, 0, 1], _mul(t, t[2])))
        w, top, bottom, keel = radii_table[i]
        rings.append(ring(p, [1, 0, 0], up, w * D, top * D, -bottom * D, ridge=ridge * D, keel=keel * D))
    g.loft(rings, part, bone)
    return rings


def leg(g, joints, r, bone, fore=True, toes=4, splay=0.9):
    """A leg with its masses from its joints [top (inside the body), elbow or knee, wrist or hock,
    ground]: a broad flat upper muscle, a knob at each joint, a lean lower leg, a paw and separate
    toes with a knuckle each. r: the upper leg's radius. Draws into g; returns the toe tips."""
    top, mid, low, ground = joints
    fwd = [0, 1, 0]
    up_pts = [top, _lerp(top, mid, 0.35), _lerp(top, mid, 0.75), mid]
    up_r = [r * 1.2, r * 1.28, r * 0.95, r * 0.78]
    g.tube(up_pts, up_r, "body", bone[0], flat=[1.5, 1.55, 1.3, 1.05], up=fwd)
    lo_pts = [mid, _lerp(mid, low, 0.3), _lerp(mid, low, 0.7), low]
    lo_r = [r * 0.78, r * 0.72 if fore else r * 0.66, r * 0.5, r * 0.5]
    g.tube(lo_pts, lo_r, "body", bone[1], flat=[1.05, 1.25, 1.1, 1.0], up=fwd)
    g.sphere(mid, r * 0.8, "body", bone[1])                       # the elbow or the knee
    g.sphere(low, r * 0.54, "body", bone[2])                      # the wrist or the hock
    pad = [ground[0], ground[1], r * 0.34]            # the pad's underside on the ground
    g.tube([low, _lerp(low, pad, 0.55), pad], [r * 0.48, r * 0.44, r * 0.5], "body", bone[2], flat=[1.0, 1.0, 0.7],
           up=[0, 0, 1])
    tips = []
    for k in range(toes):
        a = (k - (toes - 1) / 2) * splay * 0.42
        d = _norm([math.sin(a), -math.cos(a), 0.0])
        root = _add(pad, _mul(d, r * 0.3))
        knuckle = _add(_add(pad, _mul(d, r * 0.85)), [0, 0, r * 0.12])
        tip = [pad[0] + d[0] * r * 1.35, pad[1] + d[1] * r * 1.35, r * 0.2]
        g.tube([root, knuckle, tip], [r * 0.24, r * 0.25, r * 0.19], "body", bone[2], flat=0.85, up=[0, 0, 1])
        g.prims[-1]["ring"] = 8
        tips.append((tip, d))
    return tips


# --- the trunk and arms of a two-legged creature -------------------------------------------------
# rows: (half-width, depth behind the spine line, depth in front of it) in shoulder widths, from below
# the hips up to the base of the neck: hips, a waist, a deep ribcage, shoulders.
TORSO = [(0.20, 0.14, 0.14), (0.37, 0.29, 0.26), (0.35, 0.27, 0.27), (0.46, 0.35, 0.38), (0.56, 0.38, 0.40),
         (0.46, 0.31, 0.27), (0.22, 0.20, 0.20)]
# narrow hips, a straight waist, a deep barrel of a ribcage, the widest point at the chest: a male
# beast's wedge, with one unbroken chest (never two rounded forms on it)


def lofted_column(g, path, table, unit, part="body", bone=None):
    """One surface through rings set up a standing (or leaning) path: each row (half-width, back,
    front) in `unit`s; the back is +Y of the path."""
    rings = []
    n = len(path)
    for i, p in enumerate(path):
        a, b = path[max(0, i - 1)], path[min(n - 1, i + 1)]
        t = _norm(_sub(b, a))
        back = _norm(_cross(t, [1, 0, 0]))
        if back[1] < 0:
            back = _mul(back, -1)
        w, rear, front = table[i]
        rings.append(ring(p, [1, 0, 0], back, w * unit, rear * unit, front * unit, e_top=2.15, e_bottom=2.1))
    g.loft(rings, part, bone)
    return rings


def arm(g, joints, r, bones, fingers=4):
    """An arm with its masses from its joints [shoulder, elbow, wrist, hand end]: the shoulder's cap,
    the upper arm's and the forearm's bellies, a knob at the elbow, a palm and separate fingers.
    Returns the finger tips and their directions (where claws grow)."""
    sh, el, wr, hand = joints
    g.sphere(sh, r * 1.25, "body", bones[0])
    g.tube([sh, _lerp(sh, el, 0.4), _lerp(sh, el, 0.8), el], [r * 1.05, r * 1.18, r * 0.9, r * 0.8], "body", bones[0],
           flat=[1.0, 1.15, 1.05, 1.0])
    g.sphere(el, r * 0.82, "body", bones[1])
    g.tube([el, _lerp(el, wr, 0.3), _lerp(el, wr, 0.75), wr], [r * 0.8, r * 0.88, r * 0.6, r * 0.52], "body", bones[1],
           flat=[1.0, 1.2, 1.1, 1.0])
    d = _norm(_sub(hand, wr))
    palm = _lerp(wr, hand, 0.55)
    g.tube([wr, palm, hand], [r * 0.5, r * 0.6, r * 0.5], "body", bones[2], flat=[1.0, 1.7, 1.7])
    across = _norm(_cross(d, [1, 0, 0])) if abs(d[0]) < 0.9 else [0, 1, 0]
    tips = []
    L = math.sqrt(_dot(_sub(hand, wr), _sub(hand, wr)))
    for k in range(fingers):
        off = (k - (fingers - 1) / 2) * r * 0.42
        root = _add(palm, _mul(across, off))
        knuckle = _add(_add(hand, _mul(across, off * 1.25)), _mul(d, L * 0.25))
        tip = _add(_add(hand, _mul(across, off * 1.5)), _mul(d, L * 0.95))
        g.tube([root, knuckle, tip], [r * 0.2, r * 0.19, r * 0.14], "body", bones[2])
        g.prims[-1]["ring"] = 8
        tips.append((tip, d))
    return tips
