"""Hard creatures by designed pieces (route C of Stage 4, OBJECTS_PLAN.md): a robot of painted armour
shells over a dark frame with a joint at every bone, a golem of rock boulders round a glowing core.

Plain Python, no Blender. Every piece hangs wholly on one bone, so nothing stretches when the
skeleton moves. Parts: "body" (the painted shells, or the rock), "frame" (a robot's dark joints and
inner frame), "accent" (a robot's plates in its accent colour), "core" (what glows between a golem's
rocks, a robot's chest light), "eyes".

The robot's proportions are read off working humanoid robots (a small head, a deep chest over a
narrow, exposed waist, forearms and shins a little heavier than the upper arm and thigh, flat feet
as long as a sixth of the height). The golem's are the stone giant of games: a boulder chest wider
than it is tall, forearms heavier than the upper arms, a small head sunk between the shoulders."""
import math
import random


def add(a, b):
    return [a[0] + b[0], a[1] + b[1], a[2] + b[2]]


def sub(a, b):
    return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]


def mul(a, k):
    return [a[0] * k, a[1] * k, a[2] * k]


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def norm(a):
    n = math.sqrt(dot(a, a)) or 1.0
    return [a[0] / n, a[1] / n, a[2] / n]


def lerp(a, b, t):
    return [a[i] + (b[i] - a[i]) * t for i in range(3)]


def _frame(a, b, side):
    """The piece's own axes: along it, across it (as near `side` as can be), and the third."""
    d = norm(sub(b, a))
    s = sub(side, mul(d, dot(side, d)))
    if dot(s, s) < 1e-9:
        s = [1, 0, 0] if abs(d[0]) < 0.9 else [0, 1, 0]
        s = sub(s, mul(d, dot(s, d)))
    s = norm(s)
    return d, s, cross(d, s)


def _rows(profile, grooves=(), chamfer=0.07, groove_width=0.02, groove_depth=0.9):
    """A shell's stations from its key sections [(t, half-width, half-depth)]: both ends chamfered, a
    panel line sunk round it at each groove. Returns [(t, half-width, half-depth)]."""
    def at(t):
        if t <= profile[0][0]:
            return profile[0][1:]
        for p, q in zip(profile, profile[1:]):
            if t <= q[0]:
                k = (t - p[0]) / max(q[0] - p[0], 1e-9)
                return (p[1] + (q[1] - p[1]) * k, p[2] + (q[2] - p[2]) * k)
        return profile[-1][1:]
    t0, t1 = profile[0][0], profile[-1][0]
    span = t1 - t0
    marks = [(t0, 1 - chamfer * 2.2), (t0 + span * chamfer, 1.0)] if chamfer > 0 else [(t0, 1.0)]
    marks += [(p[0], 1.0) for p in profile[1:-1]]
    for gt in grooves:
        c = t0 + span * gt
        w = span * groove_width
        marks += [(c - w, 1.0), (c - w * 0.95, groove_depth), (c + w * 0.95, groove_depth), (c + w, 1.0)]
    marks += [(t1 - span * chamfer, 1.0), (t1, 1 - chamfer * 2.2)] if chamfer > 0 else [(t1, 1.0)]
    marks.sort(key=lambda mk: mk[0])
    return [(t, at(t)[0] * k, at(t)[1] * k) for t, k in marks]


def shell(g, a, b, profile, part, bone, side, grooves=(), n=16, e=4.0, shift=None, chamfer=0.07):
    """A bevelled plate from a to b: rounded-box sections (half-width across `side`, half-depth across
    the third axis) with chamfered ends and panel lines. `shift` moves the whole piece."""
    d, s, w = _frame(a, b, side)
    rings = []
    for t, hw, hd in _rows(profile, grooves, chamfer):
        c = lerp(a, b, t)
        if shift is not None:
            c = add(c, shift)
        ring = []
        for k in range(n):
            ang = 2 * math.pi * (k + 0.5) / n
            cs, sn = math.cos(ang), math.sin(ang)
            x = hw * math.copysign(abs(cs) ** (2.0 / e), cs)
            y = hd * math.copysign(abs(sn) ** (2.0 / e), sn)
            ring.append(add(add(c, mul(s, x)), mul(w, y)))
        rings.append(ring)
    g.loft(rings, part, bone)


def pin(g, at, axis, r, half, part, bone, ring=12):
    """A hinge: a short round drum across a joint."""
    ax = norm(axis)
    g.tube([sub(at, mul(ax, half)), add(at, mul(ax, half))], [r, r], part, bone, round_ends=(False, False))
    g.prims[-1]["ring"] = ring


def rod(g, a, b, r, bone, part="frame", ring=6):
    """A piston's barrel or rod, a cable's run: a thin straight tube."""
    g.tube([a, b], [r, r], part, bone, round_ends=(False, False))
    g.prims[-1]["ring"] = ring


def piston(g, upper, lower, off, r):
    """A piston across a joint: its barrel on the upper bone, its rod on the lower, meeting behind the joint."""
    joint = add(lower["head"], mul(off, 0.8))
    rod(g, add(_along(upper, 0.5), off), joint, r, upper["name"], ring=8)
    rod(g, joint, add(_along(lower, 0.42), off), r * 0.6, lower["name"])
    ball(g, joint, r * 1.25, "frame", lower["name"], ring=8)


def ball(g, at, r, part, bone, ring=12):
    g.sphere(at, r, part, bone, ring=ring)


def rock(g, at, ax, ay, az, bone, rnd, part="body", fine=2, tilt=14.0, sym=False, cuts=None):
    """A boulder: a ball cut by flat faces, with the half-sizes ax, ay, az (vectors), turned a little.
    sym: the same on its left and right (a piece on the middle line; ax must run left to right).
    cuts: faces that must be there, [x, y, z, depth] in the boulder's own axes (a foot's flat sole)."""
    def turned(v, axis, deg):
        c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
        return add(add(mul(v, c), mul(cross(axis, v), s)), mul(axis, dot(axis, v) * (1 - c)))
    axis = norm([rnd.uniform(-1, 1), rnd.uniform(-1, 1), rnd.uniform(-1, 1)])
    deg = rnd.uniform(-tilt, tilt)
    axes = [v if cuts else mul(v if sym else turned(v, axis, deg), 1.12) for v in (ax, ay, az)]     # 1.12: what the cuts take off
    p = {"kind": "rock", "part": part, "bone": bone, "pts": [list(at)] + [add(at, v) for v in axes], "r": [],
         "seed": rnd.randrange(1, 1 << 30), "fine": fine}
    if sym:
        p["sym"] = True
    if cuts:
        p["cuts"] = [list(c) for c in cuts]
    g.prims.append(p)


# --- the head ------------------------------------------------------------------------------------

def head(g, base, F, U, rc, parent):
    """A robot's helmet or a golem's head stone, on the head bone, with a jaw piece on the jaw bone."""
    S = norm(cross(F, U))
    if S[0] < 0:
        S = mul(S, -1)
    C = add(add(base, mul(F, rc * 0.2)), mul(U, rc * 0.55))
    top = add(C, mul(U, rc * (0.935 if g.s["finish"] == "rock" else 1.0)))
    hb = g.bone("head", base, add(C, mul(U, rc * 0.9)), parent, rc * 0.5, rc * 0.5, "head")
    hinge = add(add(C, mul(F, rc * 0.1)), mul(U, -rc * 0.5))
    jaw_end = add(add(C, mul(F, rc * 0.85)), mul(U, -rc * 0.8))
    g.bone("jaw", hinge, jaw_end, "head", rc * 0.3, rc * 0.2, "jaw")

    def at(f, s, u):
        return add(add(add(C, mul(F, rc * f)), mul(S, rc * s)), mul(U, rc * u))
    if g.s["finish"] == "rock":
        rnd = random.Random(g.s["seed"] + 7)
        rock(g, at(0, 0, 0.08), mul(S, rc * 0.98), mul(F, rc * 1.0), mul(U, rc * 0.95), "head", rnd, sym=True,
             cuts=[[0, 0, 1, 0.9]])
        rock(g, at(0.62, 0, 0.42), mul(S, rc * 1.02), mul(F, rc * 0.5), mul(U, rc * 0.3), "head", rnd, fine=1, sym=True)   # the brow
        rock(g, at(0.42, 0, -0.72), mul(S, rc * 0.8), mul(F, rc * 0.66), mul(U, rc * 0.36), "jaw", rnd, fine=1, sym=True)   # the jaw
        for sg in (1, -1):
            ball(g, at(0.84, sg * 0.4, 0.02), rc * 0.17, "eyes", "head")
        ball(g, at(0.1, 0, -0.5), rc * 0.4, "core", "head")
    else:
        # the helmet: a chin narrower than the cheeks, widest at the visor, a domed crown
        prof = [(0.0, 0.52, 0.58), (0.14, 0.76, 0.84), (0.42, 0.9, 0.98), (0.7, 0.88, 0.96), (0.86, 0.74, 0.82),
                (0.95, 0.54, 0.6), (1.0, 0.3, 0.34)]
        shell(g, at(0, 0, -0.85), at(0, 0, 1.0), [(t, w * rc, d * rc) for t, w, d in prof], "body", "head", S, e=3.0,
              chamfer=0.0, grooves=(0.3,))
        # the visor: a dark band wrapped round the face, the lit eyes behind it
        shell(g, at(0.16, 0, -0.02), at(0.16, 0, 0.44), [(0, 0.8 * rc, 0.9 * rc), (1, 0.78 * rc, 0.9 * rc)], "frame", "head", S,
              e=3.0, chamfer=0.12)
        for sg in (1, -1):
            ball(g, at(0.98, sg * 0.36, 0.2), rc * 0.17, "eyes", "head")
            pin(g, at(0, sg * 0.9, 0.12), S, rc * 0.3, rc * 0.1, "frame", "head")                 # the ear drums
        g.tube([at(0, 0.94, 0.2), at(-0.1, 0.98, 1.25)], [rc * 0.045, rc * 0.03], "accent", "head")      # an aerial
        g.prims[-1]["ring"] = 6
        # the chin guard, on the jaw's bone
        shell(g, at(0.3, 0, -0.9), at(0.3, 0, -0.52), [(0, 0.42 * rc, 0.5 * rc), (1, 0.6 * rc, 0.62 * rc)], "body", "jaw", S,
              e=3.0, chamfer=0.12)
    g.facts["head_centre"] = [round(v, 4) for v in C]
    g.facts["head_radius"] = rc
    g.facts["snout_tip"] = [round(v, 4) for v in at(1.0, 0, 0)]
    g.facts["crown"] = [round(v, 4) for v in top]
    return hb


# --- the body ------------------------------------------------------------------------------------

def _along(b, t):
    return lerp(b["head"], b["tail"], t)


def _len(b):
    return math.sqrt(dot(sub(b["tail"], b["head"]), sub(b["tail"], b["head"])))


def pieces(g):
    """Every bone's piece, by what the bone is."""
    (golem if g.s["finish"] == "rock" else robot)(g)


def robot(g):
    m = g.s["measures"]
    X, Fw = [1, 0, 0], [0, -1, 0]
    biped = g.s["plan"] == "biped"
    limb = m["limb"]
    done = set()

    def link(b, k=1.0):
        """A plain armoured link with a ball joint at its start: tails, necks, a four-legged robot's limbs."""
        r = (b["r0"] + b["r1"]) / 2 * k
        ln = _len(b)
        if ln < 1e-5:
            return
        ball(g, b["head"], min(b["r0"] * k * 0.8, ln * 0.6), "frame", b["name"])
        side = X if abs(norm(sub(b["tail"], b["head"]))[0]) < 0.9 else Fw
        shell(g, _along(b, 0.14), _along(b, 0.9), [(0, b["r0"] * k, b["r0"] * k * b["flat"]), (1, b["r1"] * k, b["r1"] * k * b["flat"])],
              "body", b["name"], side, grooves=(0.5,) if ln > r * 2.5 else ())

    if biped:
        girth = m["girth"]
        pel, s1, s2, s3 = (g.by[n] for n in ("pelvis", "spine_01", "spine_02", "spine_03"))
        up = norm(sub(s3["tail"], pel["head"]))
        # the hip block, the exposed waist, the abdomen and the chest
        shell(g, add(pel["head"], mul(up, -girth * 0.2)), pel["tail"],
              [(0, 0.12 * girth, 0.17 * girth), (0.45, 0.26 * girth, 0.26 * girth), (1, 0.3 * girth, 0.24 * girth)],
              "body", "pelvis", X, grooves=(0.7,))
        w0, w1 = s1["head"], s1["tail"]
        g.tube([lerp(w0, w1, t) for t in (-0.15, 0.1, 0.3, 0.5, 0.7, 0.9, 1.15)],
               [girth * k for k in (0.2, 0.235, 0.2, 0.235, 0.2, 0.235, 0.2)], "frame", "spine_01", flat=0.85,
               round_ends=(False, False), up=Fw)
        g.prims[-1]["ring"] = 14
        shell(g, _along(s2, -0.05), _along(s2, 1.02), [(0, 0.27 * girth, 0.22 * girth), (1, 0.37 * girth, 0.28 * girth)],
              "body", "spine_02", X)
        shell(g, _along(s3, 0.0), _along(s3, 1.08),
              [(0, 0.4 * girth, 0.3 * girth), (0.5, 0.5 * girth, 0.35 * girth), (1, 0.43 * girth, 0.27 * girth)],
              "body", "spine_03", X, grooves=(0.24, 0.8))
        front = norm(cross(X, up))
        if front[1] > 0:
            front = mul(front, -1)
        shell(g, _along(s3, 0.4), _along(s3, 0.88), [(0, 0.22 * girth, 0.05 * girth), (1, 0.3 * girth, 0.05 * girth)],
              "accent", "spine_03", X, shift=mul(front, 0.305 * girth), chamfer=0.14)
        light = add(_along(s3, 0.62), mul(front, 0.33 * girth))
        g.tube([light, add(light, mul(front, 0.04 * girth))], [0.07 * girth, 0.07 * girth], "core", "spine_03",
               round_ends=(False, False))
        g.prims[-1]["ring"] = 12
        shell(g, _along(s3, 0.1), _along(s3, 0.95), [(0, 0.25 * girth, 0.1 * girth), (1, 0.31 * girth, 0.1 * girth)],
              "body", "spine_03", X, shift=mul(front, -0.3 * girth), grooves=(0.5,), chamfer=0.12)      # the pack on its back
        nb = g.by["neck_01"]
        rc = g.facts["head_radius"]
        g.tube([_along(nb, -0.4), add(nb["tail"], mul(up, rc * 0.4))], [rc * 0.36, rc * 0.34], "frame", "neck_01",
               round_ends=(False, False))
        g.prims[-1]["ring"] = 12
        back = mul(front, -1)
        for sg in (1, -1):
            side = [sg, 0, 0]
            # cables up the back of the waist and the neck
            c0 = add(add(_along(pel, 0.9), mul(back, 0.2 * girth)), mul(side, 0.12 * girth))
            c1 = add(add(_along(s2, 0.15), mul(back, 0.2 * girth)), mul(side, 0.14 * girth))
            g.tube([c0, add(lerp(c0, c1, 0.5), mul(back, 0.06 * girth)), c1], [0.028 * girth] * 3, "frame", "spine_01")
            g.prims[-1]["ring"] = 6
            n0 = add(add(_along(s3, 1.0), mul(back, 0.16 * girth)), mul(side, 0.1 * girth))
            n1 = add(add(nb["tail"], mul(back, rc * 0.45)), mul(side, rc * 0.3))
            g.tube([n0, add(lerp(n0, n1, 0.5), mul(back, 0.05 * girth)), n1], [0.022 * girth] * 3, "frame", "neck_01")
            g.prims[-1]["ring"] = 6
            # bolts at the chest plate's corners
            for t in (0.14, 0.68):
                at_ = add(add(_along(s3, t), mul(front, (0.31 if t < 0.5 else 0.335) * girth)), mul(side, 0.34 * girth))
                pin(g, at_, front, 0.022 * girth, 0.02 * girth, "frame", "spine_03", ring=6)
        for i in range(3):                                           # vents in the pack
            shell(g, _along(s3, 0.3 + 0.17 * i), _along(s3, 0.38 + 0.17 * i), [(0, 0.2 * girth, 0.02 * girth), (1, 0.2 * girth, 0.02 * girth)],
                  "frame", "spine_03", X, shift=mul(back, 0.395 * girth), chamfer=0.2, n=8)
        for i in range(3):                                           # a block of marks on the left of the chest
            shell(g, _along(s3, 0.5), _along(s3, 0.62), [(0, 0.022 * girth, 0.012 * girth), (1, 0.022 * girth, 0.012 * girth)],
                  "frame", "spine_03", X, shift=add(mul(front, 0.338 * girth), [(0.2 + 0.065 * i) * girth, 0, 0]), chamfer=0.1, n=8)
        done |= {"pelvis", "spine_01", "spine_02", "spine_03", "neck_01", "head", "jaw"}
        for side, sg in (("l", 1), ("r", -1)):
            th, ca, fo, ba = (g.by[f"{n}_{side}"] for n in ("thigh", "calf", "foot", "ball"))
            L = limb
            ball(g, th["head"], L * 1.05, "frame", th["name"], ring=14)
            shell(g, _along(th, 0.1), _along(th, 0.89), [(0, 1.25 * L, 1.3 * L), (0.5, 1.15 * L, 1.22 * L), (1, 0.92 * L, 0.98 * L)],
                  "body", th["name"], X, grooves=(0.3, 0.62))
            piston(g, th, ca, [0, 1.12 * L, 0], 0.17 * L)
            for off in (-0.45, 0.45):                                # two struts from the shin to the heel
                rod(g, add(_along(ca, 0.7), [off * L, 0.95 * L, 0]), [fo["head"][0] + off * L, fo["head"][1] + 0.75 * L, fo["head"][2] * 0.9],
                    0.09 * L, ca["name"])
            for t, out in ((0.2, 1.2), (0.8, 0.96)):                 # bolts on the thigh's outer face
                pin(g, add(_along(th, t), [sg * out * L, 0, 0]), X, 0.09 * L, 0.08 * L, "frame", th["name"], ring=6)
            shell(g, _along(th, 0.2), _along(th, 0.55), [(0, 0.3 * L, 0.7 * L), (1, 0.3 * L, 0.6 * L)], "accent", th["name"], X,
                  shift=[sg * 1.02 * L, 0, 0], chamfer=0.16, n=12)                                # a stripe down the thigh
            pin(g, ca["head"], X, 0.85 * L, 0.88 * L, "frame", ca["name"])
            shell(g, _along(ca, -0.1), _along(ca, 0.16), [(0, 0.62 * L, 0.34 * L), (1, 0.72 * L, 0.34 * L)], "accent", ca["name"], X,
                  shift=[0, -0.72 * L, 0], chamfer=0.16, n=12)                                    # the knee cap
            shell(g, _along(ca, 0.1), _along(ca, 0.9), [(0, 0.86 * L, 0.92 * L), (0.3, 1.05 * L, 1.15 * L), (1, 0.9 * L, 0.98 * L)],
                  "body", ca["name"], X, grooves=(0.72,))
            ball(g, fo["head"], 0.56 * L, "frame", fo["name"])
            x, heel, by_, toe = fo["head"][0], fo["head"][1] + 0.9 * L, ba["head"][1], ba["tail"][1]
            hz = fo["head"][2] * 0.62
            shell(g, [x, heel, hz], [x, by_ + 0.1 * L, hz], [(0, 0.78 * L, hz), (0.35, 0.92 * L, hz * 1.15), (1, 0.98 * L, hz * 0.8)],
                  "body", fo["name"], X, chamfer=0.1)
            pin(g, [x, by_, hz * 0.7], X, hz * 0.6, 0.8 * L, "frame", ba["name"], ring=8)
            shell(g, [x, by_ - 0.05 * L, hz * 0.62], [x, toe - 0.5 * L, hz * 0.62], [(0, 0.98 * L, hz * 0.62), (1, 0.84 * L, hz * 0.5)],
                  "body", ba["name"], X, chamfer=0.14)
            shell(g, [x, heel + 0.03 * L, hz * 0.1], [x, by_ + 0.06 * L, hz * 0.1], [(0, 0.84 * L, hz * 0.16), (1, 1.04 * L, hz * 0.16)],
                  "frame", fo["name"], X, chamfer=0.05, n=12)                                    # the soles
            shell(g, [x, by_ - 0.03 * L, hz * 0.1], [x, toe - 0.45 * L, hz * 0.1], [(0, 1.04 * L, hz * 0.16), (1, 0.9 * L, hz * 0.16)],
                  "frame", ba["name"], X, chamfer=0.05, n=12)
            done |= {b["name"] for b in (th, ca, fo, ba)}
            if f"upperarm_{side}" not in g.by:
                continue
            cl, ua, la, ha = (g.by[f"{n}_{side}"] for n in ("clavicle", "upperarm", "lowerarm", "hand"))
            ra = limb * 0.66
            g.tube([cl["head"], cl["tail"]], [ra * 0.9, ra * 0.8], "frame", cl["name"], round_ends=(False, False))
            g.prims[-1]["ring"] = 10
            ball(g, ua["head"], ra * 1.15, "frame", ua["name"], ring=14)
            d = norm(sub(ua["tail"], ua["head"]))
            out = norm(sub([sg, 0, 0], mul(d, dot([sg, 0, 0], d))))
            shell(g, _along(ua, -0.16), _along(ua, 0.3), [(0, 1.15 * ra, 1.3 * ra), (0.45, 1.6 * ra, 1.65 * ra), (1, 1.5 * ra, 1.55 * ra)],
                  "accent", ua["name"], Fw, shift=mul(out, 0.45 * ra), chamfer=0.12, e=3.0)               # the shoulder pad
            shell(g, _along(ua, 0.2), _along(ua, 0.9), [(0, 1.12 * ra, 1.12 * ra), (1, 0.95 * ra, 0.95 * ra)], "body", ua["name"], Fw)
            hinge = cross(norm(sub(la["tail"], la["head"])), Fw)
            pin(g, la["head"], hinge, 1.0 * ra, 0.9 * ra, "frame", la["name"])
            shell(g, _along(la, 0.1), _along(la, 0.93), [(0, 0.9 * ra, 0.9 * ra), (0.35, 1.2 * ra, 1.25 * ra), (1, 1.02 * ra, 1.08 * ra)],
                  "body", la["name"], Fw, grooves=(0.72,))
            behind = [0, 1, 0]
            piston(g, ua, la, mul(behind, 1.2 * ra), 0.16 * ra)
            if sg < 0:                                               # a band of the accent colour on the right forearm
                shell(g, _along(la, 0.42), _along(la, 0.56), [(0, 1.2 * ra, 1.25 * ra), (1, 1.16 * ra, 1.21 * ra)], "accent",
                      la["name"], Fw, chamfer=0.1)
            ball(g, ha["head"], 0.62 * ra, "frame", ha["name"])
            # the hand: a palm plate facing the body, three fingers and a thumb in two links each
            hd = norm(sub(ha["tail"], ha["head"]))
            hl = _len(ha)
            shell(g, _along(ha, 0.1), _along(ha, 0.95), [(0, 0.7 * ra, 0.34 * ra), (1, 0.95 * ra, 0.34 * ra)], "body", ha["name"], Fw,
                  chamfer=0.12, n=12)
            _, hs, hw = _frame(ha["head"], ha["tail"], Fw)
            for k in (-1, 0, 1):
                root = add(_along(ha, 0.88), mul(hs, k * 0.6 * ra))
                mid = add(root, mul(hd, hl * 0.6))
                tip = add(add(mid, mul(hd, hl * 0.5)), mul(hw, sg * hl * 0.16))
                g.tube([root, mid], [0.26 * ra, 0.24 * ra], "frame", ha["name"])
                g.prims[-1]["ring"] = 6
                g.tube([mid, tip], [0.24 * ra, 0.2 * ra], "frame", ha["name"])
                g.prims[-1]["ring"] = 6
            troot = add(_along(ha, 0.35), mul(hs, 0.75 * ra))
            tmid = add(add(troot, mul(hs, 0.45 * ra)), mul(hd, hl * 0.4))
            g.tube([troot, tmid], [0.22 * ra, 0.19 * ra], "frame", ha["name"])
            g.prims[-1]["ring"] = 6
            g.tube([tmid, add(tmid, mul(hd, hl * 0.4))], [0.19 * ra, 0.16 * ra], "frame", ha["name"])
            g.prims[-1]["ring"] = 6
            done |= {b["name"] for b in (cl, ua, la, ha)}
    else:
        # four legs: a long body shell on each spine bone, then links
        for b in g.bones:
            if b["role"] in ("pelvis", "spine") and b["deform"]:
                shell(g, _along(b, -0.08), _along(b, 1.08), [(0, b["r0"], b["r0"] * 1.05), (1, b["r1"], b["r1"] * 1.05)],
                      "body", b["name"], X, grooves=(0.5,), chamfer=0.05)
                done.add(b["name"])
        done |= {"head", "jaw"}
    for b in g.bones:
        if b["deform"] and b["name"] not in done and not b["role"].startswith("wing"):
            link(b, 1.0 if b["role"] != "tail" else 0.9)


def golem(g):
    m = g.s["measures"]
    rnd = random.Random(g.s["seed"])
    X, Y, Z = [1, 0, 0], [0, 1, 0], [0, 0, 1]
    done = {"head", "jaw"}

    def stone(b, across, along=0.44, centre=0.5, fine=2, deep=None):
        """A boulder along a bone, leaving a gap at each joint for the core to show through."""
        d, s, w = _frame(b["head"], b["tail"], X if abs(norm(sub(b["tail"], b["head"]))[0]) < 0.9 else Y)
        rock(g, _along(b, centre), mul(s, across), mul(w, deep or across), mul(d, _len(b) * along), b["name"], rnd, fine=fine)

    if g.s["plan"] == "biped":
        girth, L = m["girth"], m["limb"]
        pel, s1, s2, s3 = (g.by[n] for n in ("pelvis", "spine_01", "spine_02", "spine_03"))
        nb = g.by["neck_01"]
        T = m["torso"]
        rock(g, _along(pel, 0.5), mul(X, 0.46 * girth), mul(Y, 0.36 * girth), mul(Z, 0.24 * T), "pelvis", rnd, sym=True)
        rock(g, _along(s1, 0.5), mul(X, 0.4 * girth), mul(Y, 0.32 * girth), mul(Z, 0.22 * T), "spine_01", rnd, sym=True)
        rock(g, s3["head"], mul(X, 0.72 * girth), mul(Y, 0.5 * girth), mul(Z, 0.38 * T), "spine_03", rnd, sym=True)   # the chest
        rock(g, _along(nb, 0.3), mul(X, 0.26 * girth), mul(Y, 0.24 * girth), mul(Z, max(_len(nb), 0.1 * girth)), "neck_01", rnd,
             fine=1, sym=True)
        ball(g, pel["tail"], 0.24 * girth, "core", "pelvis", ring=10)                    # the core glows through the trunk's gaps
        ball(g, s1["tail"], 0.27 * girth, "core", "spine_02", ring=10)
        done |= {"pelvis", "spine_01", "spine_02", "spine_03", "neck_01"}
        first = len(g.prims)
        for side, sg in (("l", 1),):                      # the left side is made, the right is its mirror image
            th, ca, fo, ba = (g.by[f"{n}_{side}"] for n in ("thigh", "calf", "foot", "ball"))
            ball(g, th["head"], L * 0.72, "core", th["name"], ring=10)
            stone(th, 1.4 * L, along=0.52, centre=0.5)
            ball(g, ca["head"], L * 0.56, "core", ca["name"], ring=10)
            stone(ca, 1.55 * L, along=0.52, centre=0.55)
            x, hz = fo["head"][0], fo["head"][2] * 0.95
            heel, toe = fo["head"][1] + 1.0 * L, ba["tail"][1]
            mid = (heel + ba["head"][1]) / 2
            sole = [[0, 0, -1, 0.7]]                      # a flat sole, on the ground
            rock(g, [x, mid, hz * 0.91], mul(X, 1.6 * L), mul(Y, (heel - ba["head"][1]) / 2 * 1.25), mul(Z, hz * 1.3), fo["name"],
                 rnd, cuts=sole)
            for k in (-1, 0, 1):
                rock(g, [x + k * 1.0 * L, (ba["head"][1] + toe) / 2, hz * 0.56], mul(X, 0.62 * L),
                     mul(Y, (ba["head"][1] - toe) / 2 * 2.0), mul(Z, hz * 0.8), ba["name"], rnd, fine=1, cuts=sole)
            if f"upperarm_{side}" not in g.by:
                continue
            cl, ua, la, ha = (g.by[f"{n}_{side}"] for n in ("clavicle", "upperarm", "lowerarm", "hand"))
            ra = L * 0.9
            rock(g, add(cl["tail"], [sg * 0.04 * girth, 0, 0.06 * girth]), mul(X, 0.34 * girth), mul(Y, 0.3 * girth),
                 mul(Z, 0.27 * girth), cl["name"], rnd)                                            # the shoulder boulder
            ball(g, ua["head"], ra * 0.7, "core", ua["name"], ring=10)
            stone(ua, 1.2 * ra, along=0.5, centre=0.55)
            ball(g, la["head"], ra * 0.6, "core", la["name"], ring=10)
            stone(la, 1.7 * ra, along=0.54, centre=0.55)
            ball(g, ha["head"], ra * 0.6, "core", ha["name"], ring=10)
            hd = norm(sub(ha["tail"], ha["head"]))
            fist = add(ha["head"], mul(hd, 1.0 * ra))
            rock(g, fist, mul(X, 1.5 * ra), mul(Y, 1.6 * ra), mul(Z, 1.45 * ra), ha["name"], rnd)
            for k in (-1, 0, 1):                                                                   # three finger stones
                rock(g, add(add(fist, mul(hd, 1.25 * ra)), [0, k * 0.95 * ra, 0]), mul(X, 0.62 * ra), mul(Y, 0.5 * ra),
                     mul(Z, 0.8 * ra), ha["name"], rnd, fine=1)
        for p in list(g.prims[first:]):
            q = dict(p)
            q["bone"] = p["bone"][:-2] + "_r"
            if "pts" in q:
                q["pts"] = [[-v[0], v[1], v[2]] for v in p["pts"]]
            if "at" in q:
                q["at"] = [-p["at"][0], p["at"][1], p["at"][2]]
            g.prims.append(q)
        done |= {b["name"] for b in g.bones if b["side"] in ("l", "r") and not b["role"].startswith("wing")}
    for b in g.bones:
        if b["deform"] and b["name"] not in done and not b["role"].startswith("wing") and _len(b) > 1e-5:
            r = (b["r0"] + b["r1"]) / 2
            ball(g, b["head"], r * 0.7, "core", b["name"], ring=10)
            stone(b, r * 1.05, deep=r * 1.05 * b["flat"])
