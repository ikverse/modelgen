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
- the skin weights, from how the body was made: each point follows the bone it lies beside along
  its chain (spine, leg, tail), every joint blended over a band as wide as the limb, a leg taking
  over from the trunk as the skin leaves the trunk's surface; at most four bones a vertex;
- the clips, made in code: Walk (a lateral-sequence walk in place: left hind, left fore, right
  hind, right fore, each foot planted for 65% of the stride; the lower leg swings from the elbow
  or stifle, which sits where the leg leaves the body, so a planted foot stays on the floor) and
  Idle (breathing, a slow look around, ear flicks, a swaying tail).
The report measures how far planted feet leave the floor in the walk and how much the skin
stretches in each clip, so a poor result is reported, not hidden.
"""

import math

import bmesh
import bpy
from mathutils import Matrix, Vector

from . import character_body as cb
from . import helpers as h

RING = 48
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
    # the elbow and the stifle sit where the leg leaves the body (the underside of the chest, the
    # flank): a leg that swings from a joint deep inside the trunk drags its skin across the body
    elbow = min({"hoof": 0.58, "paw": 0.52, "pillar": 0.5}[legs], (sh - d) / sh + 0.03)
    knee = min({"hoof": 0.3, "paw": 0.25, "pillar": 0.24}[legs], 0.55 * elbow)
    stifle = min(0.6 * (0.92 if legs == "pillar" else 1.0), (hh - 0.85 * d) / hh + 0.03)
    fet = {"hoof": 0.09, "paw": 0.07, "pillar": 0.06}[legs]
    # the legs under the body, never so close that the left and right legs touch
    xf = xb = max(0.3 * w, 1.3 * s["legs"]["upper_thickness"])
    ys = yc + 0.16 * bl
    out["front"] = {"top": Vector((0, ys - 0.04 * sh, sh - 0.05 * d)),
                    "joint": Vector((0, ys, sh - 0.62 * d)),
                    "elbow": Vector((0, ys + 0.07 * sh, elbow * sh)),
                    "knee": Vector((0, ys + 0.05 * sh, knee * sh)),
                    "fetlock": Vector((0, ys + 0.03 * sh, fet * sh)),
                    "toe": Vector((0, ys - (0.03 if legs != "pillar" else 0.0) * sh, 0.0)), "x": xf}
    yh = yr - 0.18 * bl
    out["back"] = {"joint": Vector((0, yh, hh - 0.4 * d)),
                   "stifle": Vector((0, yh - 0.1 * hh, stifle * hh)),
                   "hock": Vector((0, yh + 0.05 * hh, min(0.33 if legs != "pillar" else 0.27, 0.58 * stifle) * hh)),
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
    """Points along a smooth curve through the key points (a Catmull-Rom spline, so the tube has no
    kink at a key), n per span, each key's radii following the same curve: keys are (point, rx, rz)."""
    def at(i):
        return keys[max(0, min(len(keys) - 1, i))]

    def spline(a, b, c, d, k):
        return 0.5 * ((2 * b) + (c - a) * k + (2 * a - 5 * b + 4 * c - d) * k * k + (3 * b - a - 3 * c + d) * k ** 3)
    pts, rx, rz = [], [], []
    for i in range(len(keys) - 1):
        k0, k1, k2, k3 = at(i - 1), at(i), at(i + 1), at(i + 2)
        for j in range(n):
            k = j / n
            pts.append(spline(k0[0], k1[0], k2[0], k3[0], k))
            lo, hi = sorted((k1[1], k2[1]))
            rx.append(max(lo * 0.9, min(hi * 1.1, spline(k0[1], k1[1], k2[1], k3[1], k))))
            lo, hi = sorted((k1[2], k2[2]))
            rz.append(max(lo * 0.9, min(hi * 1.1, spline(k0[2], k1[2], k2[2], k3[2], k))))
    p, a, b = keys[-1]
    return pts + [p], rx + [a], rz + [b]


def trunk_profile(s):
    """The trunk along its length: (t from chest 0 to rump 1, top z, bottom z, half width share)."""
    sh, d, hh, hump = s["shoulder_height"], s["body_depth"], s["hip_height"], s.get("hump") or 0.0
    prof = [(0.02, sh - 0.25 * d, sh - 0.8 * d, 0.62), (0.15, sh, sh - 1.0 * d, 0.95),
            (0.32, sh - 0.03 * d, sh - 1.05 * d, 1.0), (0.55, (sh + hh) / 2 - 0.05 * d, sh - 1.07 * d, 1.04),
            (0.78, hh, hh - 0.85 * d, 0.97), (0.92, hh - 0.08 * d, hh - 0.6 * d, 0.82),
            (0.99, hh - 0.3 * d, hh - 0.55 * d, 0.5)]
    out = []
    for t, top, bottom, fx in prof:
        if t < 0.5:   # a hump is part of the shoulder height: the back in front of the hips sits lower
            top += hump * (math.exp(-((t - 0.15) / 0.1) ** 2) - 1.0)
        out.append((t, top, bottom, fx))
    return out


def _body_shapes(bm, s, L, voxel):
    sh, d, w = s["shoulder_height"], s["body_depth"], s["body_width"]
    hump = s.get("hump") or 0.0
    # trunk: the top line (withers highest, a dip behind them, the rump) and the bottom line (the
    # chest, the belly hanging lowest in the middle, the flank rising to the hind legs)
    yc, yr = L["yc"], L["yr"]
    hh = s["hip_height"]
    # t, top z, bottom z, half width share
    keys = []
    for t, top, bottom, fx in trunk_profile(s):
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
    h.apply_modifiers(obj)
    # the trunk and the tops of the legs are smoothed hard, so a leg flows into the body with no
    # crease; the head, ears, tail and lower legs keep their shape
    soft = obj.vertex_groups.new(name="soft")
    knee = max(L["front"]["knee"].z, L["back"]["hock"].z)
    y0, y1 = L["yc"] + 0.06 * s["body_length"], L["yr"] - 0.02 * s["body_length"]
    band = 0.08 * s["body_length"]
    for v in obj.data.vertices:
        along = min(1.0, max(0.0, (v.co.y - y0) / band)) * min(1.0, max(0.0, (y1 - v.co.y) / band))
        up = min(1.0, max(0.0, (v.co.z - knee) / (0.12 * sh)))
        if along * up > 0:
            soft.add([v.index], along * up, "REPLACE")
    hard = obj.modifiers.new("blend", "LAPLACIANSMOOTH")
    hard.iterations, hard.lambda_factor, hard.use_volume_preserve, hard.vertex_group = 40, 1.5, True, "soft"
    sm = obj.modifiers.new("smooth", "LAPLACIANSMOOTH")
    sm.iterations, sm.lambda_factor, sm.use_volume_preserve = 4, 0.4, True
    h.apply_modifiers(obj)
    obj.vertex_groups.remove(obj.vertex_groups["soft"])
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


AXIAL = ("pelvis", "spine1", "spine2", "chest", "neck1", "neck2", "head")


def _segment_distance(p, a, b):
    ab = b - a
    k = max(0.0, min(1.0, (p - a).dot(ab) / max(ab.length_squared, 1e-12)))
    return (a + ab * k - p).length, k


def _smooth(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def _chain_weights(co, chain, seg, bands, shift=None):
    """Weights along a chain of bones for a point, from its place along the chain: each joint is
    blended over its band (half the band each side; shift moves a joint's blend up the chain, so a
    foot keeps its whole sole). Returns ({bone: weight}, distance from the chain)."""
    best, start = None, 0.0
    joints = []
    for i, name in enumerate(chain):
        a, b = seg[name]
        length = (b - a).length
        d, k = _segment_distance(co, a, b)
        if best is None or d < best[0]:
            best = (d, start + k * length)
        start += length
        joints.append(start)
    d, at = best
    joints = joints[:-1]

    def below(j):   # the share of the point that lies past joint j
        band = bands[j] if isinstance(bands, (list, tuple)) else bands
        centre = joints[j] - (shift[j] if shift else 0.0)
        return _smooth(0.5 + (at - centre) / max(2 * band, 1e-6))
    out = {}
    for i, name in enumerate(chain):
        w = (below(i - 1) if i > 0 else 1.0) - (below(i) if i < len(joints) else 0.0)
        if w > 1e-4:
            out[name] = w
    total = sum(out.values()) or 1.0
    return {n: w / total for n, w in out.items()}, d


def _trunk_shell(s, L):
    """e(co): 1 on the trunk's surface, under 1 inside it, growing outside (the trunk's own ellipse
    at the point's place along the body)."""
    d, w = s["body_depth"], s["body_width"]
    yc, yr = L["yc"], L["yr"]
    prof = trunk_profile(s)

    def e(co):
        t = (co.y - yc) / (yr - yc)
        tc = max(prof[0][0], min(prof[-1][0], t))
        for (t0, a0, b0, f0), (t1, a1, b1, f1) in zip(prof, prof[1:]):
            if tc <= t1:
                k = (tc - t0) / max(t1 - t0, 1e-6)
                top, bottom, fx = a0 + (a1 - a0) * k, b0 + (b1 - b0) * k, f0 + (f1 - f0) * k
                break
        mid, rz, rx = (top + bottom) / 2, (top - bottom) / 2, w / 2 * fx
        over = max(0.0, yc - co.y, co.y - yr)   # in front of the chest or behind the rump
        return math.sqrt((co.x / rx) ** 2 + ((co.z - mid) / rz) ** 2 + (over / (0.35 * d)) ** 2)
    return e


def skin(arm, body, extras, s, L):
    """The skin weights, from how the body was made. The trunk, neck and head follow the spine
    bones, each point the bone it lies beside, blended over each joint. A leg's skin follows the
    leg's bones by where it lies along the leg, and takes over from the trunk gradually as the
    skin leaves the trunk's own surface (so the flank and belly beside a leg stay with the spine).
    The tail and ears the same. At most four bones a vertex, normalised. Horns and eyes: the head."""
    body.parent = arm
    mod = body.modifiers.new("skeleton", "ARMATURE")
    mod.object = arm
    seg = {b.name: (b.head_local.copy(), b.tail_local.copy()) for b in arm.data.bones if b.use_deform}
    groups = {name: body.vertex_groups.new(name=name) for name in seg}
    up, low, foot = (s["legs"][n] for n in ("upper_thickness", "lower_thickness", "foot_size"))
    shell = _trunk_shell(s, L)
    trunk_r = (s["body_width"] + s["body_depth"]) / 4
    legs = []
    for end, chain in LEG_CHAINS.items():
        for side, sg in SIDES:
            names = [f"{b}.{side}" for b in chain]
            if shell(seg[names[0]][1]) < 1.1:   # the upper bone lies inside the trunk: it holds no skin
                names = names[1:]
            legs.append((names, sg, end))
    tail = [f"tail{i + 1}" for i in range(4)]
    tail_r = max(s["tail"]["thickness"], 0.01) * (4.0 if s["tail"]["tuft"] else 2.0)
    ymid = (L["front"]["joint"].y + L["back"]["joint"].y) / 2
    belly = s["shoulder_height"] - 0.5 * s["body_depth"]
    table = {}
    for v in body.data.vertices:
        co = v.co
        axial, _ = _chain_weights(co, AXIAL, seg, trunk_r * 0.5)
        out = dict(axial)
        e = shell(co)
        if co.z < belly:   # legs: the leg on this side and this end, below the middle of the trunk
            for chain, sg, end in legs:
                if co.x * sg <= 0 or (end == "front") != (co.y < ymid):
                    continue
                bands, shift = [up, (up + low) / 2, max(low, foot)], [0.0, 0.0, 0.9 * max(low, foot)]
                w, d = _chain_weights(co, chain, seg, bands[4 - len(chain):], shift[4 - len(chain):])
                if d > 2.2 * up:
                    continue
                share = _smooth((e - 1.0) / 0.45)
                share *= _smooth(1.0 - (co.z - seg[chain[0]][0].z) / up)   # none above the leg's top joint
                out = {n: x * (1 - share) for n, x in axial.items()}
                for n, x in w.items():
                    out[n] = out.get(n, 0.0) + x * share
        if co.y > L["yr"] - 0.1 * s["body_length"] and s["tail"]["length"] > 0.02:
            # the tail: more of it the further along the tail and the nearer the tail's own line
            w, d = _chain_weights(co, tail, seg, tail_r)
            along = (co - seg[tail[0]][0]).length / max(s["tail"]["length"], 1e-6)
            share = _smooth(along / 0.3) * _smooth((2.0 * tail_r - d) / tail_r)
            if share > 0:
                out = {n: x * (1 - share) for n, x in out.items()}
                for n, x in w.items():
                    out[n] = out.get(n, 0.0) + x * share
        for side, sg in SIDES:
            a, b = seg[f"ear.{side}"]
            d, kk = _segment_distance(co, a, b)
            reach = max(s["ears"]["width"], 0.02)
            if co.x * sg > 0 and d < reach:   # more of the ear the further up it and the nearer its line
                share = _smooth(kk / 0.6) * _smooth((reach - d) / (0.8 * reach))
                out = {n: x * (1 - share) for n, x in out.items()}
                out[f"ear.{side}"] = share
        table[v.index] = out
    for i, own in table.items():
        top = sorted(own.items(), key=lambda kv: -kv[1])[:4]
        total = sum(w for _, w in top) or 1.0
        for n, w in top:
            if w / total > 0.01:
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


UPPER_TURN = 12.0   # degrees the buried upper bone may turn to let the leg reach


def _leg_pose(bones, chain_names, s0, toe, pitch):
    """The joints of one leg with its toe at toe: (elbow, knee, fetlock, foot end, upper turn in
    degrees). The lower leg and cannon swing from the elbow (or stifle), which sits where the leg
    leaves the body; the upper bone, inside the body, turns only as far as the leg needs to reach."""
    up, low, cannon, foot = (bones[n] for n in chain_names)
    rest_u = up.tail_local - up.head_local
    rest_f = foot.tail_local - foot.head_local
    l1 = (low.tail_local - low.head_local).length
    l2 = (cannon.tail_local - cannon.head_local).length
    rot = Matrix.Rotation(math.radians(pitch), 3, Vector((1, 0, 0)))
    fet = toe - rot @ rest_f
    elbow = s0 + rest_u
    full = 0.985 * (l1 + l2)
    if (fet - elbow).length > full:
        elbow = _ik(s0, fet, rest_u.length, full, up.tail_local, up.head_local, cannon.tail_local)
    knee = _ik(elbow, fet, l1, l2, low.tail_local, low.head_local, cannon.tail_local)
    turn = math.degrees(rest_u.angle(elbow - s0)) if (elbow - s0).length > 1e-9 else 0.0
    return elbow, knee, fet, fet + rot @ rest_f, turn


def _place_legs(arm, feet, lift_pitch):
    """Pose every leg so its foot (toe) is where feet[(end, side)] says; lift_pitch tips the foot
    while it swings."""
    for (end, side), toe in feet.items():
        names = [f"{b}.{side}" for b in LEG_CHAINS[end]]
        s0 = arm.pose.bones[names[0]].head.copy()
        elbow, knee, fet, tip, _ = _leg_pose(arm.data.bones, names, s0, toe, lift_pitch.get((end, side), 0.0))
        _aim(arm, names[0], s0, elbow)
        _aim(arm, names[1], elbow, knee)
        _aim(arm, names[2], knee, fet)
        _aim(arm, names[3], fet, tip)


def _new_clip(arm, name, frames):
    act = bpy.data.actions.new(name)
    act.use_fake_user = True
    if arm.animation_data is None:
        arm.animation_data_create()
    arm.animation_data.action = act
    return act


def _reach(arm, want, bob):
    """The longest sweep, up to want, every planted foot can make with its leg reaching the floor
    and its upper bone turning no more than UPPER_TURN."""
    def fits(sweep):
        for end, chain in LEG_CHAINS.items():
            for side, _ in SIDES:
                names = [f"{n}.{side}" for n in chain]
                b = arm.data.bones
                s0 = b[names[0]].head_local + Vector((0, 0, bob))
                rest = b[names[3]].tail_local
                for k in (-0.5, 0.5):
                    toe = rest + Vector((0, k * sweep, 0))
                    elbow, knee, fet, _, turn = _leg_pose(b, names, s0, toe, 0.0)
                    if turn > UPPER_TURN or (fet - s0).length > 0.985 * ((elbow - s0).length + (fet - elbow).length) + 1e-6:
                        return False
                    l12 = (b[names[1]].tail_local - b[names[1]].head_local).length + \
                        (b[names[2]].tail_local - b[names[2]].head_local).length
                    if (fet - elbow).length > 0.99 * l12:
                        return False
        return True
    sweep = want
    while sweep > 0.02 and not fits(sweep):
        sweep *= 0.94
    return sweep if fits(sweep) else 0.0


def make_walk(arm, s):
    sh = s["shoulder_height"]
    stride = {"hoof": 0.45, "paw": 0.42, "pillar": 0.26}[s["legs"]["type"]] * sh   # the planted foot's sweep
    stride = _reach(arm, stride, 0.012 * sh)   # every foot sweeps the same, so the shortest reach decides
    lift = {"hoof": 0.1, "paw": 0.08, "pillar": 0.05}[s["legs"]["type"]] * sh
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
    skin(arm, body, [horns, eyes], s, L)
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
