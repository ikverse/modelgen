"""A four-legged animal built from its sheet (tools.animals.clean_sheet), on a four-legged skeleton.
Experimental. Runs inside Blender only.

What it makes, and how:
- the skeleton (32 bones): root, pelvis, two spine bones, chest, two neck bones, head, two ears,
  four tail bones, and per leg the upper and lower leg, the cannon and the foot (and a shoulder
  blade in front), placed from the sheet's measurements as a real animal's joints sit;
- the body: soft tubes along the skeleton (trunk, neck, head with its muzzle, legs, tail, ears)
  merged into one watertight surface (voxel remesh), smoothed and thinned to the triangle budget;
  horns and eyes are their own pieces on the head bone. No fur, folds or patterns: flat colours
  with a lighter belly and darker feet when the sheet asks;
- the skin weights: Blender's bone-heat weighting, at most four bones a vertex, any vertex it
  misses given to its nearest bone;
- the clips, made in code: Walk (a lateral-sequence walk in place: left hind, left fore, right
  hind, right fore, each foot planted for 65% of the stride, placed by two-bone IK so a planted
  foot stays on the floor) and Idle (breathing, a slow look around, ear flicks, a swaying tail).
The report measures how far planted feet leave the floor in the walk and how much the skin
stretches in each clip, so a poor result is reported, not hidden.
"""

import math

import bmesh
import bpy
from mathutils import Matrix, Vector

from . import character_body as cb
from . import helpers as h

RING = 20
SIDES = (("L", 1.0), ("R", -1.0))
WALK_FRAMES = 32
IDLE_FRAMES = 72
DUTY = 0.65                       # share of the stride a foot is on the floor
PHASE = {"back_L": 0.0, "front_L": 0.25, "back_R": 0.5, "front_R": 0.75}


# --- the measurements -----------------------------------------------------------------------

def layout(s):
    """Every joint of the animal, in metres (head towards -Y, left side +X, floor Z = 0)."""
    sh, bl, d, w = s["shoulder_height"], s["body_length"], s["body_depth"], s["body_width"]
    hh = s["hip_height"]
    legs = s["legs"]["type"]
    yc, yr = -bl / 2, bl / 2                         # chest front, rump back
    out = {"chest_c": Vector((0, yc + 0.18 * bl, sh - d / 2)), "rump_c": Vector((0, yr - 0.15 * bl, hh - 0.47 * d)),
           "yc": yc, "yr": yr}
    out["mid_c"] = (out["chest_c"] + out["rump_c"]) / 2 + Vector((0, 0, -0.03 * d))
    elbow = {"hoof": 0.58, "paw": 0.52, "pillar": 0.5}[legs]
    knee = {"hoof": 0.3, "paw": 0.25, "pillar": 0.24}[legs]
    fet = {"hoof": 0.09, "paw": 0.07, "pillar": 0.06}[legs]
    # the legs under the body, never so close that the left and right legs touch
    xf = xb = max(0.3 * w, 1.3 * s["legs"]["upper_thickness"])
    ys = yc + 0.16 * bl
    out["front"] = {"top": Vector((0, ys - 0.04 * sh, sh - 0.05 * d)),
                    "joint": Vector((0, ys, sh - 0.62 * d)),
                    "elbow": Vector((0, ys + 0.11 * sh, elbow * sh)),
                    "knee": Vector((0, ys + 0.05 * sh, knee * sh)),
                    "fetlock": Vector((0, ys + 0.03 * sh, fet * sh)),
                    "toe": Vector((0, ys - (0.03 if legs != "pillar" else 0.0) * sh, 0.0)), "x": xf}
    yh = yr - 0.18 * bl
    out["back"] = {"joint": Vector((0, yh, hh - 0.4 * d)),
                   "stifle": Vector((0, yh - 0.13 * hh, 0.6 * hh * (0.92 if legs == "pillar" else 1.0))),
                   "hock": Vector((0, yh + 0.07 * hh, (0.33 if legs != "pillar" else 0.27) * hh)),
                   "fetlock": Vector((0, yh + 0.04 * hh, fet * hh)),
                   "toe": Vector((0, yh - (0.03 if legs != "pillar" else 0.0) * hh, 0.0)), "x": xb}
    # neck and head
    r = math.radians(s["neck_raise_deg"])
    n0 = Vector((0, yc + 0.1 * bl, sh - 0.42 * d))
    n1 = n0 + Vector((0, -math.cos(r), math.sin(r))) * max(s["neck_length"], 0.05 * sh)
    drop = math.radians(s["head_drop_deg"])
    axis = Vector((0, -math.cos(drop), -math.sin(drop)))
    out["neck"] = (n0, (n0 + n1) / 2, n1)
    out["head"] = (n1 - axis * 0.12 * s["head_length"], n1 + axis * 0.88 * s["head_length"])
    out["head_axis"] = axis
    out["head_up"] = Vector((0, -math.sin(drop), math.cos(drop)))
    # tail
    t0 = Vector((0, yr + 0.02 * bl, hh - 0.14 * d))
    tl = s["tail"]["length"]
    pts = [t0]
    for i in range(1, 5):
        a = math.radians(35 + 12 * i)
        pts.append(pts[-1] + Vector((0, math.cos(a), -math.sin(a))) * tl / 4)
    out["tail"] = pts
    return out


def _head_radii(s, t):
    """The head's half depth and half width at t (0 the back of the skull, 1 the tip of the muzzle)."""
    hd, hw, sn, tp = s["head_depth"] / 2, s["head_width"] / 2, s["snout"], s["snout_taper"]
    keys = [(0.0, 0.7), (0.12, 1.0), (max(0.2, 1 - sn), 0.92), (1.0, tp * 0.92)]
    for (t0, a), (t1, b) in zip(keys, keys[1:]):
        if t <= t1:
            k = (t - t0) / max(t1 - t0, 1e-6)
            f = a + (b - a) * k
            return hd * f, hw * (f if t < 1 - sn else f * 0.95)
    return hd * keys[-1][1], hw * keys[-1][1]


def _head_point(L, s, t):
    a, b = L["head"]
    return a + (b - a) * t


# --- the body ---------------------------------------------------------------------------------

def _frame(tangent, ref=Vector((0, 0, 1))):
    t = tangent.normalized()
    side = t.cross(ref)
    if side.length < 1e-4:
        side = t.cross(Vector((0, 1, 0)))
    side.normalize()
    return side, side.cross(t).normalized()


def loft(bm, pts, rx, rz, ref=Vector((0, 0, 1)), caps=True, rz_low=None, round_ends=True):
    """A closed tube through pts, an ellipse rx (across) by rz (up) at each point (rz_low: the
    lower half's own depth). round_ends (first end, last end) closes an end with a rounded dome,
    not a flat disc, so a tube that ends inside another never shows a flat face; a foot keeps its
    flat sole."""
    pts, rx, rz = list(pts), list(rx), list(rz)
    rz_low = list(rz_low) if rz_low is not None else list(rz)
    if round_ends is True or round_ends is False:
        round_ends = (round_ends, round_ends)
    if any(round_ends) and len(pts) > 1:
        def dome(i, j):
            out = (pts[i] - pts[j]).normalized()
            r = max(rx[i], rz[i], rz_low[i])
            return [(pts[i] + out * r * k, rx[i] * f, rz[i] * f, rz_low[i] * f) for k, f in ((0.45, 0.85), (0.8, 0.45))]
        head = dome(0, 1) if round_ends[0] else []
        tail = dome(-1, -2) if round_ends[1] else []
        rows = list(reversed(head)) + list(zip(pts, rx, rz, rz_low)) + tail
        pts, rx, rz, rz_low = (list(c) for c in zip(*rows))
    rings = []
    for i, p in enumerate(pts):
        tan = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)])
        side, up = _frame(tan, ref)
        ring = []
        for k in range(RING):
            a = 2 * math.pi * k / RING
            depth = rz[i] if math.sin(a) >= 0 else rz_low[i]
            ring.append(bm.verts.new(p + side * rx[i] * math.cos(a) + up * depth * math.sin(a)))
        rings.append(ring)
    for a, b in zip(rings, rings[1:]):
        for k in range(RING):
            bm.faces.new((a[k], a[(k + 1) % RING], b[(k + 1) % RING], b[k]))
    if caps:
        for ring, flip in ((rings[0], True), (rings[-1], False)):
            c = bm.verts.new(sum((v.co for v in ring), Vector()) / RING)
            for k in range(RING):
                tri = (c, ring[k], ring[(k + 1) % RING])
                bm.faces.new(tri[::-1] if flip else tri)
    return rings


def _dense(keys, n=6):
    """Points along the key points (straight between them), n per span, with each key's values
    interpolated: keys are (point, rx, rz)."""
    pts, rx, rz = [], [], []
    for (p0, a0, b0), (p1, a1, b1) in zip(keys, keys[1:]):
        for i in range(n):
            k = i / n
            pts.append(p0.lerp(p1, k))
            rx.append(a0 + (a1 - a0) * k)
            rz.append(b0 + (b1 - b0) * k)
    p, a, b = keys[-1]
    return pts + [p], rx + [a], rz + [b]


def _body_shapes(bm, s, L, voxel):
    sh, d, w = s["shoulder_height"], s["body_depth"], s["body_width"]
    hump = s.get("hump") or 0.0
    # trunk: the top line (withers highest, a dip behind them, the rump) and the bottom line (the
    # chest, the belly hanging lowest in the middle, the flank rising to the hind legs)
    yc, yr = L["yc"], L["yr"]
    hh = s["hip_height"]
    # t, top z, bottom z, half width share
    prof = [(0.02, sh - 0.25 * d, sh - 0.8 * d, 0.62), (0.15, sh, sh - 1.0 * d, 0.95),
            (0.32, sh - 0.03 * d, sh - 1.05 * d, 1.0), (0.55, (sh + hh) / 2 - 0.05 * d, sh - 1.07 * d, 1.04),
            (0.78, hh, hh - 0.85 * d, 0.97), (0.92, hh - 0.08 * d, hh - 0.6 * d, 0.82),
            (0.99, hh - 0.3 * d, hh - 0.55 * d, 0.5)]
    keys = []
    for t, top, bottom, fx in prof:
        if t < 0.5:   # a hump is part of the shoulder height: the back in front of the hips sits lower
            top += hump * (math.exp(-((t - 0.15) / 0.1) ** 2) - 1.0)
        mid = (top + bottom) / 2
        keys.append((Vector((0, yc + (yr - yc) * t, mid)), w / 2 * fx, (top - bottom) / 2))
    pts, rx, rz = _dense(keys, 5)
    loft(bm, pts, rx, rz, ref=Vector((0, 0, 1)))
    # neck: thick at the shoulders, thinner at the head
    n0, nm, n1 = L["neck"]
    nt = s["neck_thickness"] / 2
    base = min(max(nt * 1.2, d * 0.3), d * 0.4)
    hz, hx = _head_radii(s, 0.12)
    end_z, end_x = min(nt, hz * 1.05), min(nt, hx * 1.05)   # never thicker than the head it carries
    keys = [(n0 + Vector((0, 0.15 * d, 0.0)), base * 0.9, base), (nm, (nt + end_x) * 0.55, (nt + end_z) * 0.58),
            (n1, end_x, end_z)]
    loft(bm, *_dense(keys, 5))
    # head: skull to muzzle
    keys = []
    for t in (0.0, 0.06, 0.12, 0.25, 0.4, 0.55, 0.7, 0.85, 0.95, 1.0):
        rz, rx = _head_radii(s, t)
        k = 0.6 if t in (0.0, 1.0) else 1.0
        keys.append((_head_point(L, s, t), rx * k, rz * k))
    loft(bm, *_dense(keys, 2), ref=Vector((0, 0, 1)))
    # legs
    up, low, foot = s["legs"]["upper_thickness"], s["legs"]["lower_thickness"], s["legs"]["foot_size"]
    pillar = s["legs"]["type"] == "pillar"
    for _, sign in SIDES:
        f, b = L["front"], L["back"]
        x = Vector((f["x"] * sign, 0, 0))
        keys = [(f["joint"] + x * 0.8 + Vector((0, 0, 0.12 * d)), up * 1.1, up * 1.2), (f["joint"] + x, up * 1.25, up * 1.35),
                (f["elbow"] + x, up * 0.85, up * 0.9), (f["knee"] + x, low * 1.15, low * 1.1),
                ((f["knee"] + f["fetlock"]) / 2 + x, low, low), (f["fetlock"] + x, low * 1.05, low * 1.05),
                (f["toe"] + x + Vector((0, 0, 0.012 * s["shoulder_height"])), foot, foot), (f["toe"] + x, foot, foot)]
        loft(bm, *_dense(keys, 4), ref=Vector((0, 1, 0)), round_ends=(True, False))
        x = Vector((b["x"] * sign, 0, 0))
        keys = [(b["joint"] + x * 0.8 + Vector((0, 0, 0.12 * d)), up * 1.25, up * 1.35), (b["joint"] + x, up * 1.45, up * 1.5),
                (b["stifle"] + x, up * 1.05, up * 1.1), (b["hock"] + x, low * 1.15, low * 1.1),
                ((b["hock"] + b["fetlock"]) / 2 + x, low, low), (b["fetlock"] + x, low * 1.05, low * 1.05),
                (b["toe"] + x + Vector((0, 0, 0.012 * s["shoulder_height"])), foot, foot), (b["toe"] + x, foot, foot)]
        loft(bm, *_dense(keys, 4), ref=Vector((0, 1, 0)), round_ends=(True, False))
    # tail
    th = s["tail"]["thickness"]
    if s["tail"]["length"] > 0.02:
        pts = L["tail"]
        keys = [(p, max(th * (1 - 0.65 * i / 4), voxel * 1.3), max(th * (1 - 0.65 * i / 4), voxel * 1.3))
                for i, p in enumerate(pts)]
        loft(bm, *_dense(keys, 3), ref=Vector((1, 0, 0)))
        if s["tail"]["tuft"]:
            tip = pts[-1]
            r = max(th * 0.9, voxel * 2)
            loft(bm, *_dense([(tip, r * 0.5, r * 0.5), (tip + Vector((0, 0.3, -1)).normalized() * r * 2.5, r, r),
                              (tip + Vector((0, 0.3, -1)).normalized() * r * 4, r * 0.3, r * 0.3)], 3),
                 ref=Vector((1, 0, 0)))
    # ears: flattened, pointing up and a little out and back
    el, ew = s["ears"]["length"], s["ears"]["width"]
    if el > 0.01:
        rz0, rx0 = _head_radii(s, 0.12)
        for _, sign in SIDES:
            base = _head_point(L, s, 0.1) + L["head_up"] * rz0 * 0.75 + Vector((sign * rx0 * 0.6, 0, 0))
            out = (L["head_up"] * 1.0 + Vector((sign * 0.55, 0.35, 0))).normalized()
            thin = max(ew * 0.18, voxel * 1.6)
            tipk = {"pointed": 0.05, "round": 0.55, "long": 0.25}[s["ears"]["shape"]]
            keys = [(base - out * el * 0.15, ew * 0.45, thin), (base + out * el * 0.4, ew / 2, thin),
                    (base + out * el * 0.8, ew / 2 * max(tipk, 0.35), thin * 0.9), (base + out * el, ew / 2 * tipk, thin * 0.7)]
            loft(bm, *_dense(keys, 3), ref=Vector((0, 1, 0)))


def _horns(s, L):
    """The horns as one mesh (crisp, not remeshed): curved cones from the sheet."""
    bm = bmesh.new()
    for horn in s["horns"]:
        place = horn["place"]
        if place == "nose":
            t = (1 - s["snout"]) + s["snout"] * horn["forward"] * 0.95
            rz, _ = _head_radii(s, t)
            bases = [(_head_point(L, s, t) + L["head_up"] * rz * 0.8, (Vector((0, 0, 1)) * 1.4 + L["head_up"]).normalized())]
        elif place == "forehead":
            rz, rx = _head_radii(s, 0.2)
            c = _head_point(L, s, 0.2) + L["head_up"] * rz * 0.85
            bases = [(c + Vector((sg * rx * 0.45, 0, 0)), (L["head_up"] + Vector((sg * 0.25, 0.4, 0))).normalized())
                     for _, sg in SIDES]
        else:
            rz, rx = _head_radii(s, 0.12)
            c = _head_point(L, s, 0.12) + L["head_up"] * rz * 0.5
            bases = [(c + Vector((sg * rx * 0.9, 0, 0)), Vector((sg, 0, 0.35)).normalized()) for _, sg in SIDES]
        n = 10
        for base, direction in bases:
            pts, rad = [], []
            p = base - direction * horn["base"] * 0.6
            d = direction
            bend = math.radians(horn["curve_deg"]) / n
            axis = Vector((1, 0, 0))   # a positive curve bends the horn back (towards +Y)
            for i in range(n + 1):
                pts.append(p.copy())
                rad.append(horn["base"] * (1 - i / n) + 0.0015)
                p = p + d * horn["length"] / n
                d = (Matrix.Rotation(-bend, 3, axis) @ d).normalized()
            loft(bm, pts, rad, rad, ref=Vector((0, 1, 0)) if abs(d.y) < 0.9 else Vector((1, 0, 0)))
    if not bm.verts:
        bm.free()
        return None
    me = bpy.data.meshes.new("horns")
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new("horns", me)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _eyes(s, L):
    bm = bmesh.new()
    t = max(0.18, 1 - s["snout"] - 0.06)
    rz, rx = _head_radii(s, t)
    r = max(0.11 * s["head_depth"] * 0.5, 0.004)
    for _, sg in SIDES:
        c = _head_point(L, s, t) + Vector((sg * rx * 0.93, 0, 0)) + L["head_up"] * rz * 0.3
        bmesh.ops.create_uvsphere(bm, u_segments=12, v_segments=8, radius=r, matrix=Matrix.Translation(c))
    me = bpy.data.meshes.new("eyes")
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new("eyes", me)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _material(name, hex_colour, rough=0.75):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    c = tuple(int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
    lin = tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c)
    bsdf.inputs["Base Color"].default_value = (*lin, 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    mat["mg_base_color"] = [*lin, 1.0]
    mat["mg_metallic"] = 0.0
    mat["mg_roughness"] = rough
    return mat


def build_body(s, L, budget):
    """The one-piece body: tubes merged by a voxel remesh, smoothed, thinned to the budget."""
    sh = s["shoulder_height"]
    voxel = max(sh / 85, 0.002)
    bm = bmesh.new()
    _body_shapes(bm, s, L, voxel)
    me = bpy.data.meshes.new("body")
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new("body", me)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    mod = obj.modifiers.new("remesh", "REMESH")
    mod.mode, mod.voxel_size, mod.use_smooth_shade = "VOXEL", voxel, True
    sm = obj.modifiers.new("smooth", "LAPLACIANSMOOTH")
    sm.iterations, sm.lambda_factor, sm.use_volume_preserve = 4, 0.4, True
    h.apply_modifiers(obj)
    obj.data.calc_loop_triangles()
    have = len(obj.data.loop_triangles)
    if have > budget:
        dec = obj.modifiers.new("thin", "DECIMATE")
        dec.ratio = budget / have
        h.apply_modifiers(obj)
    low = min(v.co.z for v in obj.data.vertices)
    for v in obj.data.vertices:  # the feet on the floor
        v.co.z -= low
    # each sole on the floor (smoothing lifts a thinner foot more than a thicker one): the foot is
    # drawn down, fully at the sole and not at all at the fetlock
    for end in ("front", "back"):
        leg = L[end]
        top = leg["fetlock"].z
        for _, sg in SIDES:
            toe = leg["toe"] + Vector((leg["x"] * sg, 0, 0))
            reach = s["legs"]["foot_size"] * 2.2
            near = [v for v in obj.data.vertices if v.co.z < top and (v.co.xy - toe.xy).length < reach]
            if not near:
                continue
            drop = min(v.co.z for v in near)
            for v in near:
                v.co.z -= drop * max(0.0, 1.0 - v.co.z / top)
    for p in obj.data.polygons:
        p.use_smooth = True
    return obj


def _colour_body(obj, s):
    """The body's colour; a lighter belly and darker feet when the sheet asks."""
    c = s["colours"]
    sh, d = s["shoulder_height"], s["body_depth"]
    mats = [_material("body", c["body"])]
    belly = feet = None
    if c.get("belly"):
        mats.append(_material("belly", c["belly"]))
        belly = len(mats) - 1
    if c.get("feet") and s["legs"]["type"] in ("hoof", "pillar"):
        mats.append(_material("feet", c["feet"], 0.6))
        feet = len(mats) - 1
    for m in mats:
        obj.data.materials.append(m)
    chest_floor = sh - d   # the underside of the chest
    for p in obj.data.polygons:
        z = p.center.z
        if feet is not None and z < 0.045 * sh:
            p.material_index = feet
        elif belly is not None and p.normal.z < -0.45 and 0.4 * sh < z < chest_floor + 0.4 * d:
            p.material_index = belly


# --- the skeleton -----------------------------------------------------------------------------

def bones_of(s, L):
    """(name, head, tail, parent, deform) of every bone."""
    bl, sh = s["body_length"], s["shoulder_height"]
    rc, cc, mc = L["rump_c"], L["chest_c"], L["mid_c"]
    out = [("root", Vector((0, 0, 0)), Vector((0, -0.2 * sh, 0)), None, False),
           ("pelvis", rc + Vector((0, 0.12 * bl, 0)), rc.lerp(mc, 0.5), "root", True),
           ("spine1", rc.lerp(mc, 0.5), mc, "pelvis", True),
           ("spine2", mc, mc.lerp(cc, 0.6), "spine1", True),
           ("chest", mc.lerp(cc, 0.6), L["neck"][0], "spine2", True),
           ("neck1", L["neck"][0], L["neck"][1], "chest", True),
           ("neck2", L["neck"][1], L["neck"][2], "neck1", True),
           ("head", L["head"][0].lerp(L["head"][1], 0.12), L["head"][1], "neck2", True)]
    rz, rx = _head_radii(s, 0.12)
    el = max(s["ears"]["length"], 0.02 * sh)
    for side, sg in SIDES:
        base = _head_point(L, s, 0.1) + L["head_up"] * rz * 0.75 + Vector((sg * rx * 0.6, 0, 0))
        tip = base + (L["head_up"] + Vector((sg * 0.55, 0.35, 0))).normalized() * el
        out.append((f"ear.{side}", base, tip, "head", True))
    tail = L["tail"]
    for i in range(4):
        out.append((f"tail{i + 1}", tail[i], tail[i + 1], "pelvis" if i == 0 else f"tail{i}", True))
    for side, sg in SIDES:
        f, b = L["front"], L["back"]
        x = Vector((f["x"] * sg, 0, 0))
        out += [(f"shoulder.{side}", f["top"] + x * 0.4, f["joint"] + x, "chest", True),
                (f"upperarm.{side}", f["joint"] + x, f["elbow"] + x, f"shoulder.{side}", True),
                (f"forearm.{side}", f["elbow"] + x, f["knee"] + x, f"upperarm.{side}", True),
                (f"cannon_front.{side}", f["knee"] + x, f["fetlock"] + x, f"forearm.{side}", True),
                (f"foot_front.{side}", f["fetlock"] + x, f["toe"] + x, f"cannon_front.{side}", True)]
        x = Vector((b["x"] * sg, 0, 0))
        out += [(f"thigh.{side}", b["joint"] + x, b["stifle"] + x, "pelvis", True),
                (f"shin.{side}", b["stifle"] + x, b["hock"] + x, f"thigh.{side}", True),
                (f"cannon_back.{side}", b["hock"] + x, b["fetlock"] + x, f"shin.{side}", True),
                (f"foot_back.{side}", b["fetlock"] + x, b["toe"] + x, f"cannon_back.{side}", True)]
    return out


LOWER_LEG = tuple(f"{b}.{side}" for b in ("forearm", "cannon_front", "foot_front", "shin", "cannon_back", "foot_back")
                  for side in ("L", "R"))
CONNECTED = ("neck1", "neck2", "spine1", "spine2", "chest", "tail2", "tail3", "tail4")


def make_skeleton(s, L):
    arm_data = bpy.data.armatures.new(cb.RIG_NAME)
    arm = bpy.data.objects.new(cb.RIG_NAME, arm_data)
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    made = {}
    for name, head, tail, parent, deform in bones_of(s, L):
        eb = arm_data.edit_bones.new(name)
        eb.head, eb.tail = head, tail
        eb.roll = 0.0
        eb.use_deform = deform
        if parent:
            eb.parent = made[parent]
            leg = any(name.startswith(p) for p in ("forearm", "cannon", "foot", "shin"))
            eb.use_connect = (leg or name in CONNECTED) and (eb.head - made[parent].tail).length < 1e-5
        made[name] = eb
    bpy.ops.object.mode_set(mode="OBJECT")
    arm[cb.RIG_KEY] = 1
    arm.data.display_type = "STICK"
    for pb in arm.pose.bones:
        pb.rotation_mode = "QUATERNION"
    return arm


BODY_BONES = ("pelvis", "spine1", "spine2", "chest", "neck1")


def _segment_distance(p, a, b):
    ab = b - a
    k = max(0.0, min(1.0, (p - a).dot(ab) / max(ab.length_squared, 1e-12)))
    return (a + ab * k - p).length


def bone_radii(arm, s):
    """How thick the body is around each bone: a bone owns the skin about this far from it."""
    up, low, foot = (s["legs"][k] for k in ("upper_thickness", "lower_thickness", "foot_size"))
    trunk = (s["body_width"] + s["body_depth"]) / 4
    radii = {"pelvis": trunk, "spine1": trunk, "spine2": trunk, "chest": trunk,
             "neck1": max(s["neck_thickness"] / 2, trunk * 0.7), "neck2": s["neck_thickness"] / 2,
             "head": s["head_depth"] / 2, "ear.L": s["ears"]["width"] / 2, "ear.R": s["ears"]["width"] / 2}
    for i in range(4):   # the last tail bone carries the tuft, about three times the tail's thickness
        radii[f"tail{i + 1}"] = max(s["tail"]["thickness"], 0.01) * (3.0 if i == 3 and s["tail"]["tuft"] else 1.0)
    for side, _ in SIDES:
        radii.update({f"shoulder.{side}": trunk, f"upperarm.{side}": up * 0.95, f"thigh.{side}": up * 1.0,
                      f"forearm.{side}": (up + low) / 2, f"shin.{side}": (up + low) / 2,
                      f"cannon_front.{side}": low, f"cannon_back.{side}": low,
                      f"foot_front.{side}": foot, f"foot_back.{side}": foot})
    return radii


def skin(arm, body, extras, s):
    """The skin weights, from where each vertex lies: every bone owns the skin within its own
    thickness of it (distance over that thickness, weighted by its inverse fourth power), a leg
    bone only its own leg's skin (within 1.6 of its thickness, and a lower leg bone only below its
    top: the chest, belly and flank beside a leg follow the body), then blended over the joints;
    at most four bones a vertex, normalised. The horns and eyes follow the head."""
    body.parent = arm
    mod = body.modifiers.new("skeleton", "ARMATURE")
    mod.object = arm
    radii = bone_radii(arm, s)
    seg = {b.name: (b.head_local.copy(), b.tail_local.copy()) for b in arm.data.bones if b.use_deform}
    groups = {name: body.vertex_groups.new(name=name) for name in seg}
    legs = set(LOWER_LEG) | {f"{b}.{side}" for b in ("upperarm", "thigh") for side in ("L", "R")}
    small = {"ear.L", "ear.R"} | {f"tail{i + 1}" for i in range(4)}
    table = {}
    for v in body.data.vertices:
        co = v.co
        found = []
        for name, (a, b) in seg.items():
            d = _segment_distance(co, a, b)
            r = radii.get(name, 0.1)
            if name in legs:
                if d > 1.6 * r:
                    continue
                if name in LOWER_LEG and co.z > a.z + 0.03 * s["shoulder_height"]:
                    continue
            if name in small and d > 2.5 * r:
                continue
            found.append((max(d / r, 0.05) ** -4, name))
        if not found:
            found = [(1.0, min(BODY_BONES, key=lambda n: _segment_distance(co, *seg[n])))]
        found.sort(reverse=True)
        table[v.index] = {n: w for w, n in found[:4]}
    near = {i: [] for i in table}
    for e in body.data.edges:
        a, b = e.vertices
        near[a].append(b)
        near[b].append(a)
    for _ in range(3):
        new = {}
        for i, own in table.items():
            tot = sum(own.values()) or 1.0
            mix = {n: 0.5 * w / tot for n, w in own.items()}
            for j in near[i]:
                tj = sum(table[j].values()) or 1.0
                for n, w in table[j].items():
                    mix[n] = mix.get(n, 0.0) + 0.5 * w / tj / max(len(near[i]), 1)
            new[i] = mix
        table = new
    for i, own in table.items():
        top = sorted(own.items(), key=lambda kv: -kv[1])[:4]
        total = sum(w for _, w in top) or 1.0
        for n, w in top:
            if w / total > 0.02:
                groups[n].add([i], w / total, "REPLACE")
    for obj in extras:
        if obj is None:
            continue
        obj.parent = arm
        g = obj.vertex_groups.new(name="head")
        g.add([v.index for v in obj.data.vertices], 1.0, "REPLACE")
        m = obj.modifiers.new("skeleton", "ARMATURE")
        m.object = arm


# --- the clips ----------------------------------------------------------------------------------

def _aim(arm, name, head, tail):
    """Pose one bone so it runs from head to tail (armature space), keeping its roll."""
    pb = arm.pose.bones[name]
    rest = pb.bone.matrix_local
    rest_dir = (pb.bone.tail_local - pb.bone.head_local).normalized()
    want = (tail - head)
    if want.length < 1e-9:
        return
    q = rest_dir.rotation_difference(want.normalized())
    m = q.to_matrix().to_4x4() @ rest.to_3x3().to_4x4()
    m.translation = head
    pb.matrix = m
    bpy.context.view_layer.update()


def _ik(s0, target, l1, l2, rest_joint, rest_s, rest_t):
    """The middle joint of a two-bone chain from s0 reaching target, bent to the side it bends at
    rest (in the leg's YZ plane)."""
    d = target - s0
    dist = max(min(d.length, (l1 + l2) * 0.999), abs(l1 - l2) + 1e-4)
    u = d.normalized()
    n = Vector((0, -u.z, u.y))   # u turned 90 degrees in the YZ plane
    rd = rest_t - rest_s
    side = 1.0 if (rest_joint - rest_s).dot(Vector((0, -rd.z, rd.y))) >= 0 else -1.0
    a = math.acos(max(-1.0, min(1.0, (l1 * l1 + dist * dist - l2 * l2) / (2 * l1 * dist))))
    return s0 + (u * math.cos(a) + n * side * math.sin(a)) * l1


def _key_all(arm, frame):
    for pb in arm.pose.bones:
        pb.keyframe_insert("rotation_quaternion", frame=frame)
        pb.keyframe_insert("location", frame=frame)


def _reset(arm):
    for pb in arm.pose.bones:
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.location = (0, 0, 0)
        pb.scale = (1, 1, 1)
    bpy.context.view_layer.update()


def _turn(arm, name, axis, deg):
    pb = arm.pose.bones[name]
    pb.rotation_quaternion = pb.rotation_quaternion @ Matrix.Rotation(math.radians(deg), 4, axis).to_quaternion()


LEG_CHAINS = {"front": ("upperarm", "forearm", "cannon_front", "foot_front"),
              "back": ("thigh", "shin", "cannon_back", "foot_back")}


def _place_legs(arm, feet, lift_pitch):
    """Pose every leg so its foot (toe) is where feet[(end, side)] says; lift_pitch tips the
    lower leg back while the foot swings."""
    for (end, side), toe in feet.items():
        up, low, cannon, foot = (f"{b}.{side}" for b in LEG_CHAINS[end])
        bones = arm.data.bones
        l1 = (bones[up].tail_local - bones[up].head_local).length
        l2 = (bones[low].tail_local - bones[low].head_local).length
        rest_c = bones[cannon].tail_local - bones[cannon].head_local
        rest_f = bones[foot].tail_local - bones[foot].head_local
        pitch = lift_pitch.get((end, side), 0.0)
        rot = Matrix.Rotation(math.radians(pitch), 3, Vector((1, 0, 0)))
        fet = toe - rot @ rest_f
        knee = fet - rot @ rest_c
        s0 = arm.pose.bones[up].head.copy()
        joint = _ik(s0, knee, l1, l2, bones[up].tail_local, bones[up].head_local, bones[low].tail_local)
        k2 = s0 + (knee - s0).normalized() * min((knee - s0).length, (l1 + l2) * 0.999)
        _aim(arm, up, s0, joint)
        _aim(arm, low, joint, k2)
        _aim(arm, cannon, k2, k2 + rot @ rest_c)
        _aim(arm, foot, k2 + rot @ rest_c, k2 + rot @ rest_c + rot @ rest_f)


def _new_clip(arm, name, frames):
    act = bpy.data.actions.new(name)
    act.use_fake_user = True
    if arm.animation_data is None:
        arm.animation_data_create()
    arm.animation_data.action = act
    return act


def _reach(arm):
    """The longest sweep every foot can make while its leg reaches the floor (the upper two leg
    bones straight at most 97%, the lower leg upright as at rest)."""
    best = math.inf
    for end, chain in LEG_CHAINS.items():
        for side, _ in SIDES:
            b = arm.data.bones
            up, low, cannon = (b[f"{n}.{side}"] for n in chain[:3])
            l12 = 0.985 * ((up.tail_local - up.head_local).length + (low.tail_local - low.head_local).length)
            s0, knee = up.head_local, cannon.head_local
            dz = s0.z - knee.z + 0.015 * s0.z   # with room for the body's bob
            if dz >= l12:
                return 0.0
            half = math.sqrt(l12 * l12 - dz * dz) - abs(knee.y - s0.y)
            best = min(best, 2 * max(half, 0.0))
    return best


def make_walk(arm, s):
    sh = s["shoulder_height"]
    stride = {"hoof": 0.45, "paw": 0.42, "pillar": 0.32}[s["legs"]["type"]] * sh   # the planted foot's sweep
    stride = min(stride, _reach(arm))   # every foot sweeps the same, so the shortest reach decides
    lift = 0.1 * sh
    # how far the lower leg folds back in the swing: a horse folds its knee far, a rhino hardly
    fold = {"hoof": {"front": 35.0, "back": 25.0}, "paw": {"front": 25.0, "back": 20.0},
            "pillar": {"front": 10.0, "back": 8.0}}[s["legs"]["type"]]
    rests = {(end, side): arm.data.bones[f"{LEG_CHAINS[end][3]}.{side}"].tail_local.copy()
             for end in LEG_CHAINS for side, _ in SIDES}
    act = _new_clip(arm, "Walk", WALK_FRAMES)
    stance = {}
    for f in range(WALK_FRAMES + 1):
        t = f / WALK_FRAMES
        _reset(arm)
        bob = 0.012 * sh * math.cos(4 * math.pi * t)
        arm.pose.bones["pelvis"].location = (0, 0, bob)   # the pelvis lies level: its own Z is up
        _turn(arm, "spine1", Vector((0, 1, 0)), 2.0 * math.sin(2 * math.pi * t))
        _turn(arm, "neck1", Vector((1, 0, 0)), 3.0 * math.sin(4 * math.pi * t))
        _turn(arm, "head", Vector((1, 0, 0)), -2.0 * math.sin(4 * math.pi * t + 0.5))
        for i in range(4):
            _turn(arm, f"tail{i + 1}", Vector((0, 0, 1)), 6.0 * math.sin(2 * math.pi * t - i * 0.6))
        bpy.context.view_layer.update()
        feet, pitch = {}, {}
        for (end, side), rest in rests.items():
            u = (t - PHASE[f"{end}_{side}"]) % 1.0
            if u < DUTY:                     # on the floor, moving back under the body
                k = u / DUTY
                feet[(end, side)] = rest + Vector((0, (k - 0.5) * stride, 0))
                stance.setdefault((end, side), []).append(f)
            else:                            # lifted and brought forward
                k = (u - DUTY) / (1 - DUTY)
                e = 0.5 - 0.5 * math.cos(math.pi * k)
                feet[(end, side)] = rest + Vector((0, (0.5 - e) * stride, lift * math.sin(math.pi * k)))
                pitch[(end, side)] = fold[end] * math.sin(math.pi * k)
        _place_legs(arm, feet, pitch)
        _key_all(arm, f)
    return act, stance


def make_idle(arm, s):
    rests = {(end, side): arm.data.bones[f"{LEG_CHAINS[end][3]}.{side}"].tail_local.copy()
             for end in LEG_CHAINS for side, _ in SIDES}
    act = _new_clip(arm, "Idle", IDLE_FRAMES)
    for f in range(IDLE_FRAMES + 1):
        t = f / IDLE_FRAMES
        _reset(arm)
        _turn(arm, "spine2", Vector((1, 0, 0)), 0.8 * math.sin(4 * math.pi * t))
        _turn(arm, "chest", Vector((1, 0, 0)), 0.6 * math.sin(4 * math.pi * t + 0.4))
        _turn(arm, "neck1", Vector((0, 0, 1)), 7.0 * math.sin(2 * math.pi * t))
        _turn(arm, "neck2", Vector((1, 0, 0)), 3.0 * math.sin(2 * math.pi * t + 1.0))
        _turn(arm, "head", Vector((0, 0, 1)), 4.0 * math.sin(2 * math.pi * t + 0.3))
        flick = math.exp(-((t - 0.4) / 0.03) ** 2) * 18.0
        _turn(arm, "ear.L", Vector((1, 0, 0)), flick)
        _turn(arm, "ear.R", Vector((1, 0, 0)), math.exp(-((t - 0.75) / 0.03) ** 2) * 18.0)
        for i in range(4):
            _turn(arm, f"tail{i + 1}", Vector((0, 0, 1)), 9.0 * math.sin(2 * math.pi * t - i * 0.7))
        bpy.context.view_layer.update()
        _place_legs(arm, dict(rests), {})
        _key_all(arm, f)
    return act


# --- the report ---------------------------------------------------------------------------------

def _posed_coords(obj):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    out = [ev.matrix_world @ v.co for v in me.vertices]
    ev.to_mesh_clear()
    return out


def _stretch(body, rest, coords):
    """The most any edge of ordinary length grows from rest (slivers the thinning leaves, under
    half the median edge, are skipped: a few millimetres moved reads as a huge factor on them)."""
    lengths = sorted((rest[e.vertices[0]] - rest[e.vertices[1]]).length for e in body.data.edges)
    floor = lengths[len(lengths) // 2] * 0.5 if lengths else 0.0
    worst = 1.0
    for e in body.data.edges:
        a, b = e.vertices
        r = (rest[a] - rest[b]).length
        if r < max(floor, 1e-6):
            continue
        worst = max(worst, (coords[a] - coords[b]).length / r)   # stretching; a crease squeezes, it does not tear
    return worst


def report(arm, body, acts, stance):
    """How far planted feet are from the floor in the walk, and the worst stretch in each clip."""
    bpy.context.view_layer.update()
    arm.animation_data.action = None
    _reset(arm)
    bpy.context.view_layer.update()
    rest = _posed_coords(body)
    foot_group = {}
    groups = {g.index: g.name for g in body.vertex_groups}
    for v in body.data.vertices:
        if not v.groups:
            continue
        g = max(v.groups, key=lambda g: g.weight)
        name = groups.get(g.group, "")
        if name.startswith("foot_") and g.weight > 0.5:
            foot_group.setdefault(name, []).append(v.index)
    stretch, feet = {}, {}
    for act in acts:
        arm.animation_data.action = act
        a, b = (int(v) for v in act.frame_range)
        worst = 1.0
        for f in range(a, b + 1, 2):
            bpy.context.scene.frame_set(f)
            coords = _posed_coords(body)
            worst = max(worst, _stretch(body, rest, coords))
            if act.name == "Walk":
                for (end, side), frames in stance.items():
                    if f not in frames:
                        continue
                    idx = foot_group.get(f"foot_{end}.{side}") or []
                    if idx:
                        low = min(coords[i].z for i in idx)
                        key = f"{end}_{side}"
                        feet[key] = max(feet.get(key, 0.0), abs(low))
        stretch[act.name] = round(worst, 3)
    return stretch, {k: round(v, 4) for k, v in feet.items()}


def _box(objs):
    bpy.context.view_layer.update()
    pts = [p for o in objs for p in _posed_coords(o)]
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return lo, hi


def build_quadruped(step):
    """The job step: {"sheet", "budget"}. Builds the animal and returns what was made."""
    s = step["sheet"]
    budget = int(step.get("budget") or 20000)
    L = layout(s)
    horns = _horns(s, L)
    eyes = _eyes(s, L)
    extra_tris = sum(len(o.data.polygons) * 2 for o in (horns, eyes) if o is not None)
    body = build_body(s, L, max(4000, int(budget * 0.95) - extra_tris))
    _colour_body(body, s)
    if horns is not None:
        horns.data.materials.append(_material("horns", s["colours"]["horns"], 0.55))
    eyes.data.materials.append(_material("eyes", s["colours"]["eyes"], 0.15))
    arm = make_skeleton(s, L)
    skin(arm, body, [horns, eyes], s)
    walk, stance = make_walk(arm, s)
    idle = make_idle(arm, s)
    stretch, feet = report(arm, body, [idle, walk], stance)
    parts = [o for o in (body, horns, eyes) if o is not None]
    for o in parts:
        o[h.PART_KEY] = o.name
        o[h.NO_BEVEL_KEY] = 1
        for p in o.data.polygons:
            p.use_smooth = True
    arm.animation_data.action = idle
    bpy.context.scene.frame_start, bpy.context.scene.frame_end = 0, IDLE_FRAMES
    bpy.context.scene.frame_set(0)

    def withers():
        near = [p for p in _posed_coords(body) if abs(p.y - L["front"]["joint"].y * arm.scale.y) < 0.06 * s["body_length"]
                and abs(p.x) < 0.15 * s["body_width"]]
        return max((p.z for p in near), default=0.0)

    # the remesh and smoothing swell the body by a few centimetres: the whole animal, skeleton and
    # clips with it, is scaled so its withers stand at the sheet's shoulder height
    measured = withers()
    k = s["shoulder_height"] / measured if measured > 0 else 1.0
    if abs(k - 1.0) > 0.003:
        arm.scale = (k, k, k)
        bpy.context.view_layer.update()
        feet = {key: round(v * k, 4) for key, v in feet.items()}
    lo, hi = _box(parts)
    tris = 0
    loose, most = {}, 0
    names = {b.name for b in arm.data.bones}
    for o in parts:
        o.data.calc_loop_triangles()
        tris += len(o.data.loop_triangles)
        gi = {g.index for g in o.vertex_groups if g.name in names}
        n = 0
        for v in o.data.vertices:
            ws = [g for g in v.groups if g.group in gi and g.weight > 1e-4]
            most = max(most, len(ws))
            n += not ws
        loose[o.name] = n
    shoulder = withers()
    warnings = []
    if stretch.get("Walk", 1) > 1.8:
        warnings.append(f"the skin stretches {stretch['Walk']:.1f}x in the walk (where the legs meet the body)")
    return {"animal": s["species"], "width": round(hi.x - lo.x, 4), "length": round(hi.y - lo.y, 4),
            "height": round(hi.z - lo.z, 4), "shoulder_height": round(shoulder, 4), "ground": round(lo.z, 5),
            "triangles": tris, "bones": len(arm.data.bones),
            "clips": [{"name": a.name, "frames": [int(v) for v in a.frame_range]} for a in (idle, walk)],
            "unweighted": loose, "max_influences": most, "skinned": True, "stretch": stretch, "feet": feet,
            "scaled": round(k, 4),
            "warnings": warnings}
