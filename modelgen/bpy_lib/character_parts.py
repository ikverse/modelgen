"""A character's hair, clothes, shoes and accessories. Runs inside Blender only.

Every piece is cut from geometry that already fits and already follows the skeleton: the MakeHuman
fitted shells (helper-tights for tops and trousers, helper-skirt for skirts, dresses and coat tails,
helper-hair for long hair) and the body itself (shoes, the scalp, eyebrows). A piece is chosen by
region, not by hand: each vertex's main bone says where on the body it is (torso, arm, leg, head),
and a cut line says how far a sleeve, a hem or a trouser leg goes (along the arm or leg, or by
height on the torso). The piece is then pushed out by its layer's thickness, given a real thickness
of its own, and keeps the skin weights it was cut from, so it moves with the body. Body faces fully
hidden under clothes are removed (fewer triangles, nothing pokes through).

A look is {"hair": {...}, "outfit": [{...}, ...], "accessories": [...], "brows": {...}}; the host
checks it (tools.character_look) before it reaches Blender.
"""

import math

import bmesh
import bpy
import numpy as np
from mathutils import Vector

from . import character_body as cb
from . import helpers

TORSO = {"pelvis", "spine_01", "spine_02", "spine_03", "clavicle_l", "clavicle_r", "neck_01"}
ARM_L, ARM_R = ("upperarm_l", "lowerarm_l", "hand_l"), ("upperarm_r", "lowerarm_r", "hand_r")
LEG_L, LEG_R = ("thigh_l", "calf_l", "foot_l", "ball_l"), ("thigh_r", "calf_r", "foot_r", "ball_r")
FINGERS = ("thumb", "index", "middle", "ring", "pinky")

# how far each layer sits off the skin (metres) and how thick the cloth is
LAYERS = {"under": (0.003, 0.0015), "shirt": (0.005, 0.002), "knit": (0.012, 0.003), "pants": (0.006, 0.003),
          "jacket": (0.018, 0.004), "coat": (0.024, 0.005), "shoes": (0.006, 0.004), "skirt": (0.012, 0.002)}
SMOOTHING = {"under": 1, "shirt": 1, "knit": 3, "pants": 2, "jacket": 4, "coat": 4, "skirt": 0}  # muscles ironed out

# garment kinds: what they cover and how they are made. fit: how loosely the cloth hangs (0 skin
# tight, 1 hangs straight from the widest point above); ease: how much wider than the wrist or ankle
# a cuff or a trouser hem is (metres of radius)
GARMENTS = {
    "tshirt": {"kind": "top", "layer": "shirt", "sleeves": 0.38, "hem": "hip", "neck": "crew", "fit": 0.6,
               "ease": 0.012},
    "tank_top": {"kind": "top", "layer": "shirt", "sleeves": 0.0, "hem": "hip", "neck": "scoop", "fit": 0.25},
    "shirt": {"kind": "top", "layer": "shirt", "sleeves": 0.97, "hem": "hip", "neck": "collar", "fit": 0.7,
              "ease": 0.01, "collar": 0.035},
    "blouse": {"kind": "top", "layer": "shirt", "sleeves": 0.9, "hem": "hip", "neck": "crew", "fit": 0.6,
               "ease": 0.012},
    "sweater": {"kind": "top", "layer": "knit", "sleeves": 0.98, "hem": "hip", "neck": "crew", "fit": 0.8,
                "ease": 0.008},
    "hoodie": {"kind": "top", "layer": "knit", "sleeves": 0.98, "hem": "hip", "neck": "crew", "fit": 0.9,
               "ease": 0.01},
    "cardigan": {"kind": "top", "layer": "knit", "sleeves": 0.98, "hem": "hip", "neck": "v", "open": 0.05,
                 "open_hem": 0.02, "fit": 0.8, "ease": 0.008},
    "turtleneck": {"kind": "top", "layer": "knit", "sleeves": 0.98, "hem": "hip", "neck": "turtle", "fit": 0.6,
                   "ease": 0.006},
    "jacket": {"kind": "top", "layer": "jacket", "sleeves": 0.99, "hem": "hip", "neck": "collar", "open": 0.06,
               "open_hem": 0.025, "fit": 0.9, "ease": 0.014, "collar": 0.05, "lapel": 0.2},
    "leather_jacket": {"kind": "top", "layer": "jacket", "sleeves": 0.99, "hem": "belt", "neck": "collar",
                       "open": 0.075, "open_hem": 0.02, "material": "leather", "fit": 0.85, "ease": 0.012,
                       "collar": 0.06, "lapel": 0.26, "zip": True, "belt": True, "epaulettes": True, "biker": True},
    # a coat's body ends at the waist; below it the tails (the skirt shell, on spring chains) hang free
    "coat": {"kind": "top", "layer": "coat", "sleeves": 0.99, "hem": "waist", "neck": "collar", "tails": "knee",
             "fit": 0.95, "ease": 0.018, "collar": 0.06},
    "pants": {"kind": "bottom", "layer": "pants", "length": 0.98, "fit": 0.8, "ease": 0.028, "loops": True},
    "jeans": {"kind": "bottom", "layer": "pants", "length": 0.98, "material": "denim", "fit": 0.7, "ease": 0.022,
              "loops": True},
    "chinos": {"kind": "bottom", "layer": "pants", "length": 0.98, "fit": 0.8, "ease": 0.024, "loops": True},
    "shorts": {"kind": "bottom", "layer": "pants", "length": 0.42, "fit": 0.8, "ease": 0.02, "loops": True},
    "leggings": {"kind": "bottom", "layer": "under", "length": 0.99, "fit": 0.0},
    "skirt": {"kind": "skirt", "layer": "skirt", "length": "knee"},
    "dress": {"kind": "dress", "layer": "shirt", "sleeves": 0.3, "neck": "scoop", "length": "knee", "fit": 0.4,
              "ease": 0.01},
    "onesie": {"kind": "onesie", "layer": "knit", "sleeves": 0.98, "length": 0.99, "neck": "crew", "fit": 0.6,
               "ease": 0.01},
    "sneakers": {"kind": "shoes", "layer": "shoes", "height": 0.012, "sole": 0.022, "heel": 0.0, "toe": 0.042,
                 "laces": True, "material": "canvas"},
    "shoes": {"kind": "shoes", "layer": "shoes", "height": 0.0, "sole": 0.012, "heel": 0.012, "toe": 0.036,
              "laces": True},
    "flats": {"kind": "shoes", "layer": "shoes", "height": -0.03, "sole": 0.006, "heel": 0.004, "toe": 0.03},
    "boots": {"kind": "shoes", "layer": "shoes", "height": 0.2, "sole": 0.024, "heel": 0.018, "toe": 0.05,
              "laces": True, "shaft": 0.013, "toe_round": 0.1, "tab": True},
}
ROUGHNESS = {"cotton": 0.8, "denim": 0.85, "leather": 0.35, "knit": 0.95, "silk": 0.3, "wool": 0.9, "rubber": 0.6}


# --- where every vertex is ------------------------------------------------------------

class Map:
    """Landmarks and, for every vertex of the body data, its main bone and how far along the arm or
    the leg it sits (0 at the shoulder or hip, 1 at the wrist or ankle)."""

    def __init__(self, made):
        self.v = np.asarray(made["vertices"])
        self.bones = {b["name"]: (np.array(b["head"]), np.array(b["tail"])) for b in made["bones"]}
        names = [b["name"] for b in made["bones"]]
        main = np.full(len(self.v), -1)
        for i, pairs in enumerate(made["weights"]):
            if pairs:
                main[i] = max(pairs, key=lambda p: p[1])[0]
        self.main = np.array([names[i] if i >= 0 else "" for i in main])
        self.along = np.full(len(self.v), -1.0)
        for chain in (ARM_L, ARM_R, LEG_L, LEG_R):
            self._chain(chain)
        b = self.bones
        z = lambda n, end=0: float(b[n][end][2])
        self.ankle, self.knee, self.hip_joint = z("foot_l"), z("calf_l"), z("thigh_l")
        self.waist = z("spine_02")
        self.belt = (z("spine_01") + z("pelvis")) / 2
        self.neck = z("neck_01")
        self.head = z("head")
        self.top = float(self.v[:, 2].max())
        self.crotch = self.hip_joint - 0.25 * (self.hip_joint - self.knee)
        self.hem = {"crop": self.waist + 0.3 * (self.neck - self.waist), "waist": self.belt + 0.02,
                    "hip": self.hip_joint - 0.02, "thigh": self.crotch - 0.05,
                    "belt": self.belt - 0.03}

    def _chain(self, chain):
        segs = [(n, *self.bones[n]) for n in chain if n in self.bones]
        lengths = [float(np.linalg.norm(t - h)) for _, h, t in segs]
        total = sum(lengths[:2]) or 1.0  # shoulder to wrist, hip to ankle
        start = 0.0
        for (name, h, t), L in zip(segs, lengths):
            idx = np.where(self.main == name)[0]
            if len(idx):
                d = t - h
                s = np.clip(((self.v[idx] - h) @ d) / max(d @ d, 1e-9), 0.0, 1.0)
                self.along[idx] = (start + s * L) / total
            start += L

    def group(self, idx):
        """Which body region each vertex is in: torso, arm, leg, hand, foot, head."""
        m = self.main[idx]
        out = np.full(len(idx), "other", dtype=object)
        out[np.isin(m, list(TORSO))] = "torso"
        out[np.isin(m, ["upperarm_l", "lowerarm_l", "upperarm_r", "lowerarm_r"])] = "arm"
        finger = np.array([str(n).split("_")[0] in FINGERS for n in m], dtype=bool)
        out[finger | np.isin(m, ["hand_l", "hand_r"])] = "hand"
        out[np.isin(m, ["thigh_l", "calf_l", "thigh_r", "calf_r"])] = "leg"
        out[np.isin(m, ["foot_l", "foot_r", "ball_l", "ball_r"])] = "foot"
        out[np.isin(m, ["head"])] = "head"
        return out


# --- choosing faces -----------------------------------------------------------------------

def _neckline(m, spec, front):
    """The height of the neckline for a vertex (front or back)."""
    neck = spec.get("neck", "crew")
    base = m.neck
    if neck == "turtle":
        return m.head - 0.01
    drop = {"crew": 0.012, "collar": 0.02, "scoop": 0.07, "v": 0.11}.get(neck, 0.012)
    return base - (drop if front else min(drop, 0.02))


def top_mask(m, idx, spec):
    """Vertices a top covers: the torso between its hem and neckline, the arms out to its sleeve
    length (0: none, 1: to the wrist), the hips above the hem."""
    g = m.group(idx)
    v = m.v[idx]
    hem = m.hem.get(spec.get("hem", "hip"), m.hem["hip"])
    front = v[:, 1] < m.bones["spine_03"][0][1]
    neckline = np.where(front, [_neckline(m, spec, True)] * len(idx), [_neckline(m, spec, False)] * len(idx))
    torso = (g == "torso") & (v[:, 2] >= hem) & (v[:, 2] <= neckline)
    arm = (g == "arm") & (m.along[idx] <= float(spec.get("sleeves", 0.4)))
    if float(spec.get("sleeves", 0.4)) <= 0.02:  # sleeveless: the shoulder's arm-weighted skin stays bare
        arm[:] = False
    hips = (g == "leg") & (v[:, 2] >= hem)
    keep = torso | arm | hips
    open_w = float(spec.get("open", 0) or 0)
    if open_w > 0:  # an open front: a strip down the middle is left out (one column of faces wide at
        # least; _close_front then brings its edges to the width asked for at each height)
        keep &= ~(front & (np.abs(v[:, 0]) < min(open_w, 0.02)) & (v[:, 2] < m.neck - 0.02))
    return keep


def bottom_mask(m, idx, spec):
    """Vertices trousers or shorts cover: the hips below the belt, each leg down to its length."""
    g = m.group(idx)
    v = m.v[idx]
    hips = (g == "torso") & (v[:, 2] <= m.belt)
    leg = (g == "leg") & (m.along[idx] <= float(spec.get("length", 0.98)))
    return hips | leg


def shoe_mask(m, idx, spec):
    """Vertices inside a shoe: the foot and the shin below the shoe's collar."""
    g = m.group(idx)
    v = m.v[idx]
    return ((g == "foot") | (g == "leg")) & (v[:, 2] <= m.ankle + float(spec.get("height", 0.0)))


def _faces_with(faces, verts_ok):
    return [i for i, f in enumerate(faces) if all(verts_ok.get(v, False) for v in f)]


def select(m, faces, mask_fn, spec):
    """The faces whose every vertex the mask keeps."""
    idx = np.array(sorted({v for f in faces for v in f}))
    keep = mask_fn(m, idx, spec)
    ok = dict(zip(idx.tolist(), keep.tolist()))
    return _faces_with(faces, ok)


# --- making a piece --------------------------------------------------------------------------

def _push(obj, distance, thickness, smooth=0, top_bias=None):
    """Push every vertex out along its normal by distance, then give the piece a thickness (a
    Solidify applied now; the skin weights carry over to the new vertices)."""
    me = obj.data
    me.update()
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    no = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("normal", no)
    no = no.reshape(-1, 3)
    if smooth:  # smoothed before it is pushed out: a smoothed outer layer would shrink into the one under it
        mod = obj.modifiers.new("smooth", "SMOOTH")
        mod.factor, mod.iterations = 0.5, smooth
        _apply_first(obj, mod)
        me.vertices.foreach_get("co", co.ravel())
        me.vertices.foreach_get("normal", no.ravel())
    d = np.full(len(co), distance)
    if top_bias is not None:
        d = d * top_bias(co)
    co = co + no * d[:, None]
    me.vertices.foreach_set("co", co.ravel())
    me.update()
    if thickness > 0:
        mod = obj.modifiers.new("cloth", "SOLIDIFY")
        mod.thickness = thickness
        mod.offset = 1.0
        mod.use_even_offset = False  # even thickness blows up at the sharp corners of toes and hairlines
        mod.use_quality_normals = True
        _apply_first(obj, mod)


def _apply_first(obj, mod):
    """Apply one modifier now, before the skin (the Armature modifier stays last in the stack)."""
    bpy.context.view_layer.objects.active = obj
    for o in bpy.context.scene.objects:
        o.select_set(o is obj)
    arm = [m for m in obj.modifiers if m.type == "ARMATURE"]
    for m in arm:
        m.show_viewport = False
    while obj.modifiers.find(mod.name) > 0:
        bpy.ops.object.modifier_move_up(modifier=mod.name)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    for m in arm:
        m.show_viewport = True


def _material(name, colour, kind="cotton"):
    return cb._material(name, colour, roughness=ROUGHNESS.get(kind, 0.8), specular=0.3 if kind != "leather" else 0.5)


def smooth_edges(obj, iterations=6):
    """Make every cut edge a clean line: each open-edge vertex moves towards the middle of its two
    open-edge neighbours, a few times over (faces chosen whole leave a zig-zag otherwise)."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    rim = {}
    for e in bm.edges:
        if e.is_boundary:
            a, b = e.verts
            rim.setdefault(a.index, []).append(b.index)
            rim.setdefault(b.index, []).append(a.index)
    bm.verts.ensure_lookup_table()
    bm.normal_update()
    normals = {i: bm.verts[i].normal.copy() for i in rim}
    for _ in range(iterations):
        new = {}
        for i, nb in rim.items():
            if len(nb) == 2:
                mid = (bm.verts[nb[0]].co + bm.verts[nb[1]].co) / 2
                move = (mid - bm.verts[i].co) * 0.5
                nrm = normals[i]
                move -= nrm * move.dot(nrm)  # along the surface only: a round cuff must not tighten into the arm
                new[i] = bm.verts[i].co + move
        for i, co in new.items():
            bm.verts[i].co = co
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()


def smooth_weights(obj, repeat=6, factor=0.5):
    """Blend a garment's skin weights over its surface: cloth that spans two bones (a crotch, an
    armpit) then stretches evenly across the gap instead of tearing at the line between them. At
    most four bones per vertex are kept, renormalised."""
    me = obj.data
    n, groups = len(me.vertices), list(obj.vertex_groups)
    if not n or not groups:
        return
    w = np.zeros((n, len(groups)))
    for v in me.vertices:
        for g in v.groups:
            w[v.index, g.group] = g.weight
    ed = np.empty(len(me.edges) * 2, dtype=np.int64)
    me.edges.foreach_get("vertices", ed)
    ed = ed.reshape(-1, 2)
    deg = np.bincount(ed.ravel(), minlength=n).astype(float)
    deg[deg == 0] = 1.0
    # an edge (a hem, a cuff, a neckline) keeps the skin's own weights, so it never slides into the
    # skin under it; the blending fades in over the next few rings of vertices
    bm = bmesh.new()
    bm.from_mesh(me)
    ring = np.full(n, 99)
    front = [v.index for v in bm.verts if v.is_boundary]
    bm.free()
    ring[front] = 0
    for depth in range(1, 5):
        nxt = set()
        for a, b in ed:
            if ring[a] == depth - 1 and ring[b] > depth:
                nxt.add(b)
            if ring[b] == depth - 1 and ring[a] > depth:
                nxt.add(a)
        for i in nxt:
            ring[i] = depth
    step = factor * np.clip(ring / 4.0, 0.0, 1.0)[:, None]
    for _ in range(repeat):
        acc = np.zeros_like(w)
        np.add.at(acc, ed[:, 0], w[ed[:, 1]])
        np.add.at(acc, ed[:, 1], w[ed[:, 0]])
        w = (1 - step) * w + step * acc / deg[:, None]
    keep = np.argsort(-w, axis=1)[:, :cb.MAX_INFLUENCES]
    for vi in range(n):
        cols = keep[vi]
        vals = w[vi, cols]
        total = vals.sum() or 1.0
        for gi in range(len(groups)):
            groups[gi].remove([vi])
        for gi, val in zip(cols, vals):
            if val > 1e-4:
                groups[gi].add([vi], float(val / total), "REPLACE")


def _crotch_to_pelvis(obj, m, width=0.08):
    """Trousers hang from the hips: cloth near the middle seam between the legs follows the pelvis
    as much as either thigh, so lifting one leg stretches it evenly instead of tearing the seam."""
    pelvis = obj.vertex_groups.get("pelvis")
    if pelvis is None:
        pelvis = obj.vertex_groups.new(name="pelvis")
    lo, hi = m.crotch - 0.1 * (m.hip_joint - m.knee), m.hip_joint + 0.02
    for v in obj.data.vertices:
        x, z = v.co.x, v.co.z
        if lo <= z <= hi and abs(x) < width:
            share = 0.75 * (1 - abs(x) / width)
            for g in v.groups:
                g.weight *= 1 - share
            pelvis.add([v.index], share, "ADD")


def _weld(obj, distance=2e-5):
    """Join vertices that sit on one spot (a shell's seam), so the piece cannot open along it when
    the two sides move differently. The texture corners stay; the skin weights of the kept vertex
    stay."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=distance)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()


# --- the cut: cloth hangs, it does not hug -----------------------------------------------------
#
# A piece starts as the skin's own shape a little way out. Real cloth bridges hollows: a jacket hangs
# from the chest and the shoulder blades past the waist, a sleeve is a tube from the upper arm to the
# cuff, a trouser leg falls from the calf to the hem, and the seat of a pair of trousers spans the
# cleft. Each piece carries where its vertices are on the body (REGION, ALONG) so these can be done
# on the piece itself, before it is given its thickness.

REGION, ALONG, EDGE, REST, FOLD, SIDE = "mg_region", "mg_along", "mg_edge", "mg_rest", "mg_fold", "mg_side"
REGIONS = {"torso": 0, "arm_l": 1, "arm_r": 2, "leg_l": 3, "leg_r": 4, "other": 5}
CHAINS = {1: ("upperarm_l", "lowerarm_l", "hand_l"), 2: ("upperarm_r", "lowerarm_r", "hand_r"),
          3: ("thigh_l", "calf_l", "foot_l"), 4: ("thigh_r", "calf_r", "foot_r")}


def _get(me, name, kind="f"):
    attr = me.attributes.get(name)
    if attr is None:
        return None
    if kind == "v":
        out = np.empty(len(me.vertices) * 3, dtype=np.float32)
        attr.data.foreach_get("vector", out)
        return out.reshape(-1, 3).astype(np.float64)
    out = np.empty(len(me.vertices), dtype=np.float32 if kind == "f" else np.int32)
    attr.data.foreach_get("value", out)
    return out.astype(np.float64) if kind == "f" else out


def _put(me, name, values, kind="f"):
    attr = me.attributes.get(name)
    if attr is None:
        attr = me.attributes.new(name, {"f": "FLOAT", "i": "INT", "v": "FLOAT_VECTOR"}[kind], "POINT")
    values = np.ascontiguousarray(np.asarray(values).ravel(), dtype=np.int32 if kind == "i" else np.float32)
    attr.data.foreach_set("vector" if kind == "v" else "value", values)


def _coords(me):
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    return co.reshape(-1, 3)


def _tag_where(obj, m, used):
    """Write on every vertex which part of the body it lies on and how far along its arm or leg."""
    used = np.asarray(used)
    main = m.main[used]
    region = np.full(len(used), REGIONS["other"], dtype=np.int32)
    region[np.isin(main, list(TORSO))] = 0
    for code, chain in CHAINS.items():
        region[np.isin(main, chain[:2])] = code
    _put(obj.data, REGION, region, "i")
    _put(obj.data, ALONG, np.where(m.along[used] < 0, 0.0, m.along[used]))


def _edge_distance(obj):
    """How far over the surface (metres) every vertex is from the piece's nearest open edge."""
    import heapq
    me = obj.data
    co = _coords(me)
    bm = bmesh.new()
    bm.from_mesh(me)
    start = [v.index for v in bm.verts if v.is_boundary]
    near = [[] for _ in range(len(co))]
    for e in bm.edges:
        i, j = e.verts[0].index, e.verts[1].index
        d = float(np.linalg.norm(co[i] - co[j]))
        near[i].append((j, d))
        near[j].append((i, d))
    bm.free()
    dist = np.full(len(co), 9.0)
    heap = [(0.0, i) for i in start]
    for i in start:
        dist[i] = 0.0
    while heap:
        d, i = heapq.heappop(heap)
        if d > dist[i] or d > 0.3:
            continue
        for j, w in near[i]:
            if d + w < dist[j]:
                dist[j] = d + w
                heapq.heappush(heap, (d + w, j))
    _put(me, EDGE, np.minimum(dist, 0.3))


def _fill(values):
    """Empty bins (NaN) take their neighbours' values."""
    x = np.arange(len(values))
    ok = ~np.isnan(values)
    return np.interp(x, x[ok], values[ok]) if ok.any() else np.zeros(len(values))


def _soft(values, times=2, wrap=False):
    for _ in range(times):
        pad = np.concatenate([values[-1:], values, values[:1]]) if wrap else np.concatenate(
            [values[:1], values, values[-1:]])
        values = 0.25 * pad[:-2] + 0.5 * pad[1:-1] + 0.25 * pad[2:]
    return values


def _on_chain(pts, p):
    """The nearest point to each p on the line through the chain's joints."""
    best, best_d = None, None
    for a, b in zip(pts[:-1], pts[1:]):
        d = b - a
        t = np.clip(((p - a) @ d) / max(float(d @ d), 1e-9), 0.0, 1.0)
        q = a + t[:, None] * d
        dist = np.linalg.norm(p - q, axis=1)
        if best is None:
            best, best_d = q, dist
        else:
            closer = dist < best_d
            best[closer], best_d[closer] = q[closer], dist[closer]
    return best


def _step(x, lo, hi):
    t = np.clip((x - lo) / max(hi - lo, 1e-9), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def drape_limb(co, sel, pts, along, fit, ease, end, fade=(0.06, 0.26), bins=22):
    """A sleeve or a trouser leg as a tube: from its hem or cuff (the wrist or ankle plus `ease`) the
    tube never gets narrower going up, so a calf fills the hollow of the knee and a forearm the
    elbow; `fit` is how much of that the cloth takes. The start (armpit, crotch) fades in."""
    idx = np.where(sel)[0]
    if len(idx) < 12 or fit <= 0:
        return
    p = co[idx]
    q = _on_chain(pts, p)
    d = p - q
    r = np.maximum(np.linalg.norm(d, axis=1), 1e-6)
    s = np.clip(along[idx], 0.0, end)
    which = np.minimum((s / max(end, 1e-6) * bins).astype(int), bins - 1)
    prof = np.full(bins, np.nan)
    for b in range(bins):
        mine = r[which == b]
        if len(mine) >= 3:
            prof[b] = np.percentile(mine, 80)
    prof = _fill(prof)
    prof[-1] += ease
    prof[-2] += ease * 0.8
    env = _soft(np.maximum.accumulate(prof[::-1])[::-1], 2)
    centre = (np.arange(bins) + 0.5) / bins * end
    target = np.interp(s, centre, env)
    w = _step(s, *fade) * fit
    r_new = r + w * np.maximum(target - r, 0.0)
    co[idx] = q + d * (r_new / r)[:, None]


def _around(co, idx, axis_y, n_theta):
    """Cylinder coordinates about the upright line x = 0, y = axis_y(z): radius and angle bin."""
    p = co[idx]
    dx, dy = p[:, 0], p[:, 1] - axis_y(p[:, 2])
    r = np.maximum(np.hypot(dx, dy), 1e-6)
    th = (np.arctan2(dy, dx) + math.pi) / (2 * math.pi) * n_theta
    return r, th, dx / r, dy / r


def _grid(r, th, zi, n_theta, n_z):
    grid = np.full((n_z, n_theta), np.nan)
    ti = np.floor(th).astype(int) % n_theta
    for k in range(len(r)):
        g = grid[zi[k], ti[k]]
        if np.isnan(g) or r[k] > g:
            grid[zi[k], ti[k]] = r[k]
    x = np.arange(n_theta)
    for z in range(n_z):  # an empty bin takes its row's neighbours, round the back too
        row = grid[z]
        ok = ~np.isnan(row)
        if ok.any():
            grid[z] = np.interp(x, np.concatenate([x[ok] - n_theta, x[ok], x[ok] + n_theta]), np.tile(row[ok], 3))
    known = np.where(~np.isnan(grid).any(axis=1))[0]
    if not len(known):
        return None
    for z in range(n_z):  # an empty row takes the nearest row
        if np.isnan(grid[z]).any():
            grid[z] = grid[known[np.argmin(np.abs(known - z))]]
    return grid


def _sample(grid, th, zf):
    n_z, n_theta = grid.shape
    t0 = np.floor(th - 0.5).astype(int)
    ft = th - 0.5 - t0
    z0 = np.clip(np.floor(zf - 0.5).astype(int), 0, n_z - 1)
    z1 = np.clip(z0 + 1, 0, n_z - 1)
    fz = np.clip(zf - 0.5 - z0, 0.0, 1.0)
    a = grid[z0, t0 % n_theta] * (1 - ft) + grid[z0, (t0 + 1) % n_theta] * ft
    b = grid[z1, t0 % n_theta] * (1 - ft) + grid[z1, (t0 + 1) % n_theta] * ft
    return a * (1 - fz) + b * fz


def drape_torso(co, sel, m, fit, top, bottom, n_theta=48, dz=0.015):
    """A top hangs: below `top` (the chest line) the cloth at every angle round the body is at least
    as far out as the widest point above it, so it falls straight past the waist and the small of
    the back instead of following them; `fit` is how much of that the cloth takes."""
    idx = np.where(sel & (co[:, 2] <= top + 0.03) & (co[:, 2] >= bottom - 0.02))[0]
    if len(idx) < 30 or fit <= 0:
        return
    pelvis_y, chest_y = float(m.bones["pelvis"][0][1]), float(m.bones["spine_03"][0][1])
    lo, hi = float(m.bones["pelvis"][0][2]), float(m.bones["spine_03"][0][2])
    axis_y = lambda z: pelvis_y + (chest_y - pelvis_y) * np.clip((z - lo) / max(hi - lo, 1e-6), 0.0, 1.0)
    r, th, ux, uy = _around(co, idx, axis_y, n_theta)
    n_z = max(2, int(math.ceil((top + 0.03 - bottom + 0.02) / dz)))
    zf = (top + 0.03 - co[idx, 2]) / dz  # 0 at the top, growing downwards
    grid = _grid(r, th, np.clip(zf.astype(int), 0, n_z - 1), n_theta, n_z)
    if grid is None:
        return
    env = np.maximum.accumulate(grid, axis=0)
    for z in range(n_z):
        env[z] = _soft(env[z], 2, wrap=True)
    target = _sample(env, th, zf)
    w = fit * _step(top + 0.03 - co[idx, 2], 0.0, 0.08)
    r_new = r + w * np.maximum(target - r, 0.0)
    co[idx, 0] = ux * r_new
    co[idx, 1] = uy * r_new + axis_y(co[idx, 2])


def drape_seat(co, sel, m, fit, top, bottom, n_theta=64, dz=0.012, span=5):
    """Trousers span the cleft of the seat and the creases of the groin: round the hips every hollow
    narrower than about 55 degrees is bridged (its two rims joined), nothing else is moved."""
    idx = np.where(sel & (co[:, 2] <= top) & (co[:, 2] >= bottom))[0]
    if len(idx) < 30 or fit <= 0:
        return
    y0 = float(m.bones["pelvis"][0][1])
    axis_y = lambda z: np.full(np.shape(z), y0)
    r, th, ux, uy = _around(co, idx, axis_y, n_theta)
    n_z = max(2, int(math.ceil((top - bottom) / dz)))
    zf = (top - co[idx, 2]) / dz
    grid = _grid(r, th, np.clip(zf.astype(int), 0, n_z - 1), n_theta, n_z)
    if grid is None:
        return
    for z in range(n_z):
        wide = np.max([np.roll(grid[z], k) for k in range(-span, span + 1)], axis=0)  # grow, then shrink back
        grid[z] = _soft(np.min([np.roll(wide, k) for k in range(-span, span + 1)], axis=0), 1, wrap=True)
    target = _sample(grid, th, zf)
    w = fit * _step(co[idx, 2] - bottom, 0.0, 0.05)
    r_new = r + w * np.maximum(target - r, 0.0)
    co[idx, 0] = ux * r_new
    co[idx, 1] = uy * r_new + y0


def _flat_front(co, sel, m, half=0.05):
    """The front of a pair of trousers is flat: down the middle, between the belt and the crotch, the
    cloth comes no further forward than the cloth on either side of it at that height."""
    cy = float(m.bones["pelvis"][0][1])
    lo, hi = m.crotch - 0.05, m.belt - 0.03
    front = sel & (co[:, 1] < cy) & (co[:, 2] > lo) & (co[:, 2] < hi)
    mid = np.where(front & (np.abs(co[:, 0]) < half))[0]
    side = np.where(front & (np.abs(co[:, 0]) >= half + 0.01) & (np.abs(co[:, 0]) < half + 0.06))[0]
    if len(mid) < 4 or len(side) < 8:
        return
    bins = max(2, int((hi - lo) / 0.02))
    which = np.minimum(((co[side, 2] - lo) / (hi - lo) * bins).astype(int), bins - 1)
    ref = np.full(bins, np.nan)
    for b in range(bins):
        if (which == b).any():
            ref[b] = np.percentile(co[side[which == b], 1], 20)  # how far forward the cloth beside it comes
    ref = _soft(_fill(ref), 1)
    centre = lo + (np.arange(bins) + 0.5) / bins * (hi - lo)
    limit = np.interp(co[mid, 2], centre, ref) - 0.004
    w = (1.0 - _step(np.abs(co[mid, 0]), half * 0.5, half)) * _step(co[mid, 2], lo, lo + 0.03)
    co[mid, 1] += w * np.maximum(limit - co[mid, 1], 0.0)


def drape(obj, m, spec):
    """Give a piece its cut (see the note above): the torso, the seat, the sleeves and the legs."""
    fit = float(spec.get("fit", 0.0) or 0.0)
    if fit <= 0:
        return
    me = obj.data
    co = _coords(me)
    region, along = _get(me, REGION, "i"), _get(me, ALONG)
    kind = spec.get("kind")
    ease = float(spec.get("ease", 0.01))
    if kind in ("top", "dress", "onesie"):
        body = (region == 0) | (region >= 3)
        if body.any():
            chest = m.neck - 0.38 * (m.neck - m.waist)
            drape_torso(co, body, m, fit, chest, float(co[body][:, 2].min()))
        if spec.get("belt") and body.any():
            hem = float(co[body][:, 2].min())
            cy = float(m.bones["pelvis"][0][1])
            idx = np.where(body & (co[:, 2] < hem + 0.09))[0]
            pull = 0.07 * (1.0 - _step(co[idx, 2], hem + 0.03, hem + 0.09))
            co[idx, 0] *= 1.0 - pull
            co[idx, 1] = cy + (co[idx, 1] - cy) * (1.0 - pull)
        end = float(spec.get("sleeves", 0.4))
        for code in (1, 2):
            pts = [np.array(m.bones[b][0]) for b in CHAINS[code]]
            drape_limb(co, region == code, pts, along, fit, ease, end)
    if kind in ("bottom", "onesie"):
        lower = (region == 0) | (region == 3) | (region == 4)
        drape_seat(co, lower, m, min(1.0, fit + 0.3), m.belt, m.crotch - 0.04)
        _flat_front(co, lower, m)
        end = float(spec.get("length", 0.98))
        for code in (3, 4):
            pts = [np.array(m.bones[b][0]) for b in CHAINS[code]]
            drape_limb(co, region == code, pts, along, fit, ease, end, fade=(0.1, 0.34))
            if end > 0.9:  # full-length trousers reach down onto the shoe
                leg = region == code
                co[leg, 2] -= float(spec.get("drop", 0.035)) * _step(along[leg], end - 0.3, end)
    me.vertices.foreach_set("co", co.ravel())
    me.update()


def _folds(obj, m, spec):
    """Where the cloth gathers into folds (0 none, 1 most): the elbow and the armpit, the knee, the
    crotch and the stack of cloth over the shoe, the waist of a top. Tight cloth has few. Also which
    way round its arm or leg each vertex is (SIDE: 0 on the line where front meets back, the seams)."""
    me = obj.data
    region, along, edge = _get(me, REGION, "i"), _get(me, ALONG), _get(me, EDGE)
    co = _coords(me)
    loose = 0.35 + 0.65 * float(spec.get("fit", 0.5) or 0.0)
    bell = lambda x, c, w: np.exp(-((x - c) / w) ** 2)
    fold = np.zeros(len(co))
    arm, leg = (region == 1) | (region == 2), (region == 3) | (region == 4)
    kind = spec.get("kind")
    if kind in ("top", "dress", "onesie"):
        end = float(spec.get("sleeves", 0.4))
        f = bell(along, 0.5, 0.09) + 0.5 * bell(along, 0.08, 0.08)
        if end > 0.8:
            f += 0.45 * _step(along, end - 0.14, end - 0.03)
        fold[arm] = f[arm]
        torso = region == 0
        fold[torso] = 0.4 * bell(co[torso, 2], m.waist - 0.02, 0.06)
        along = along.copy()
        along[torso] = (m.neck - co[torso, 2]) / 0.85  # the folds' waves run down the body as down a sleeve
        _put(me, ALONG, along)
    if kind in ("bottom", "onesie"):
        end = float(spec.get("length", 0.98))
        f = 0.8 * bell(along, 0.5, 0.08) + 0.7 * bell(along, 0.1, 0.09)
        if end > 0.8:
            f += 1.0 * _step(along, end - 0.16, end - 0.02)
        fold[leg] = np.maximum(fold[leg], f[leg])
    fold *= loose * _step(edge, 0.004, 0.03)  # a hem itself is flat
    _put(me, FOLD, np.clip(fold, 0.0, 1.0))
    side = np.full(len(co), 1.0)
    for code in (1, 2, 3, 4):
        sel = region == code
        if sel.any():
            q = _on_chain([np.array(m.bones[b][0]) for b in CHAINS[code]], co[sel])
            side[sel] = co[sel, 1] - q[:, 1]
    _put(me, SIDE, side)


def _collar(obj, m, spec):
    """A collar: the neckline's edge turned up, out and down again, deepest at the back of the neck
    and the shoulders and running out down the front opening as lapels. The new cloth moves with the
    neckline it grows from."""
    depth = float(spec.get("collar", 0) or 0)
    if depth <= 0:
        return
    line = _neckline(m, spec, True)
    cy = float(m.bones["neck_01"][0][1])
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    region = bm.verts.layers.int.get(REGION)
    edge_layer = bm.verts.layers.float.get(EDGE)
    low = line - float(spec.get("lapel", 0.12))  # how far down the front opening the collar runs on as lapels
    rim = [e for e in bm.edges if e.is_boundary and all(v.co.z > low and (region is None or v[region] == 0)
                                                        and abs(v.co.x) < 0.22 for v in e.verts)]
    if len(rim) < 6:
        bm.free()
        return
    beside = {}
    for e in rim:
        a, b = e.verts
        beside.setdefault(a, []).append(b)
        beside.setdefault(b, []).append(a)
    for _ in range(12):  # the neckline evened out: a collar shows every step in the edge it grows from
        new = {v: (v.co + sum((n.co for n in near), Vector())) / (1 + len(near)) for v, near in beside.items()
               if len(near) == 2}
        for v, c in new.items():
            v.co = v.co * 0.4 + c * 0.6

    from mathutils.bvhtree import BVHTree
    bm.normal_update()
    cloth = BVHTree.FromBMesh(bm)  # the piece as it is before its collar: the collar must lie outside it
    new_verts = []

    def turn(edges, out, down, neck_only=False):
        made = bmesh.ops.extrude_edge_only(bm, edges=edges)["geom"]
        verts = [g for g in made if isinstance(g, bmesh.types.BMVert)]
        new_verts.extend(verts)
        for v in verts:
            share = float(_step(np.array([v.co.z]), low, line - 0.02)[0])  # lapels thin out down the front
            if neck_only:  # a collar stands only round the neck; down the front a lapel lies flat
                share *= float(_step(np.array([v.co.z]), line - 0.07, line - 0.02)[0])
            d = Vector((v.co.x, v.co.y - cy, 0.0))
            d = d.normalized() if d.length > 1e-6 else Vector((0, 1, 0))
            v.co += d * out * (0.4 + 0.6 * share) + Vector((0, 0, down * share))
            if edge_layer is not None:
                v[edge_layer] = 0.3  # no hem band drawn across the collar's fold
        return [g for g in made if isinstance(g, bmesh.types.BMEdge)]

    stand = turn(rim, 0.003, 0.4 * depth, neck_only=True)   # up from the neckline: the collar's stand
    roll = turn(stand, 0.012, 0.006)             # over the top: the fold
    tip = turn(roll, 0.01 + 0.3 * depth, -(1.05 * depth))  # and down outside it: the collar's fall
    if edge_layer is not None:
        for e in tip:
            for v in e.verts:
                v[edge_layer] = 0.0
    # the collar and the lapels lie on the cloth, never in it: a fall that drops below a sloping
    # shoulder would cut through the jacket and show as a crack across the chest
    for v in new_verts:
        loc, nrm, _, dist = cloth.find_nearest(v.co, 0.08)
        if loc is None:
            continue
        ahead = (v.co - loc).dot(nrm)
        if ahead < 0.005 and dist < 0.08:
            v.co = v.co + nrm * (0.005 - ahead)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()


def _zip(obj, m, spec):
    """A zip down an open front: a narrow strip of teeth along each edge of the opening (the second
    material of the piece)."""
    if not spec.get("zip") or not spec.get("open"):
        return False
    line = _neckline(m, spec, True)
    front_y = float(m.bones["spine_03"][0][1])
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    edge_layer = bm.verts.layers.float.get(EDGE)
    lo = min(v.co.z for v in bm.verts) + 0.006
    rim = [e for e in bm.edges if e.is_boundary and all(
        v.co.y < front_y and abs(v.co.x) < float(spec["open"]) + 0.05 and lo < v.co.z < line - 0.06 for v in e.verts)
           and abs(e.verts[0].co.z - e.verts[1].co.z) > abs(e.verts[0].co.x - e.verts[1].co.x)]
    if len(rim) < 4:
        bm.free()
        return False
    made = bmesh.ops.extrude_edge_only(bm, edges=rim)["geom"]
    for v in (g for g in made if isinstance(g, bmesh.types.BMVert)):
        v.co.x -= math.copysign(0.007, v.co.x)
        v.co.y += 0.002
        if edge_layer is not None:
            v[edge_layer] = 0.3
    for f in (g for g in made if isinstance(g, bmesh.types.BMFace)):
        f.material_index = 1
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()
    return True


def _belt_loops(obj, m, width=0.011, height=0.05, thick=0.0035):
    """Belt loops on a waistband: five small straps (two at the front, one on each side, one at the
    back), each standing off the cloth where it is and moving with it."""
    me = obj.data
    co = _coords(me)
    cy = float(m.bones["pelvis"][0][1])
    z = m.belt - 0.022
    band = np.where(np.abs(co[:, 2] - z) < 0.02)[0]
    if len(band) < 12:
        return
    ang = np.degrees(np.arctan2(co[band, 0], -(co[band, 1] - cy)))  # 0 at the front, 90 on the left side
    rad = np.hypot(co[band, 0], co[band, 1] - cy)
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.verts.ensure_lookup_table()
    first = list(bm.verts)  # new vertices are added below: the piece's own are looked up here
    for want in (-32.0, 32.0, -100.0, 100.0, 180.0):
        off = np.abs((ang - want + 180.0) % 360.0 - 180.0)
        near = band[off < 9.0]
        if not len(near):
            continue
        src = first[int(near[np.argmax(rad[off < 9.0])])]  # the outer side of the cloth
        a = math.radians(want)
        out = Vector((math.sin(a), -math.cos(a), 0.0))
        side = Vector((out.y, -out.x, 0.0)) * (width / 2)
        base = Vector((src.co.x, src.co.y, z)) + out * 0.001
        ring = []
        for dz in (height / 2, -height / 2):
            for s, o in ((-1, 0.0), (1, 0.0), (1, thick), (-1, thick)):
                ring.append(bm.verts.new(base + side * s + out * o + Vector((0, 0, dz)), src))
        top, bot = ring[:4], ring[4:]
        for i in range(4):
            bm.faces.new((top[i], top[(i + 1) % 4], bot[(i + 1) % 4], bot[i]))
        bm.faces.new(top[::-1])
        bm.faces.new(bot)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(me)
    bm.free()
    me.update()


def _clear(obj, under, gap=0.004):
    """Keep a piece outside the pieces worn under it: wherever the cloth under it comes nearer than
    `gap` to this piece's inner side (or through it), this piece is moved out past it."""
    from mathutils.bvhtree import BVHTree
    if not under:
        return
    dg = bpy.context.evaluated_depsgraph_get()
    trees = [BVHTree.FromObject(o, dg) for o in under]
    me = obj.data
    me.update()
    moved = 0
    for v in me.vertices:
        n = v.normal
        push = 0.0
        for tree in trees:
            loc, _, _, dist = tree.find_nearest(v.co, 0.04)
            if loc is None:
                continue
            ahead = (loc - v.co).dot(n)
            if ahead > -gap:
                push = max(push, ahead + gap)
        if push > 0:
            v.co = v.co + n * min(push, 0.04)
            moved += 1
    if moved:
        me.update()


def _open_width(m, spec, z):
    """Half the width of an open front at a height: narrow at the hem, opening to a V at the chest."""
    wide = float(spec.get("open", 0) or 0)
    narrow = min(wide, float(spec.get("open_hem", wide)))
    return narrow + (wide - narrow) * _step(z, m.waist, m.neck - 0.06)


def _close_front(obj, m, spec):
    """Bring the two edges of an open front to the width asked for: cutting whole faces out of the
    shell leaves the opening as wide as the faces are, so the cloth beside each edge is drawn in
    towards the middle until the edge is where it should be."""
    if not spec.get("open"):
        return
    me = obj.data
    co = _coords(me)
    region = _get(me, REGION, "i")
    front_y = float(m.bones["spine_03"][0][1])
    line = _neckline(m, spec, True)
    front = (region == 0) | (region >= 3)
    front &= (co[:, 1] < front_y) & (co[:, 2] < line - 0.02) & (np.abs(co[:, 0]) < 0.14)
    if front.sum() < 10:
        return
    lo, hi = float(co[front, 2].min()), float(co[front, 2].max())
    bins = max(2, int((hi - lo) / 0.02))
    for sign in (1.0, -1.0):
        side = front & (co[:, 0] * sign > 0)
        idx = np.where(side)[0]
        if len(idx) < 5:
            continue
        which = np.minimum(((co[idx, 2] - lo) / max(hi - lo, 1e-6) * bins).astype(int), bins - 1)
        edge = np.full(bins, np.nan)
        for b in range(bins):
            mine = np.abs(co[idx[which == b], 0])
            if len(mine):
                edge[b] = mine.min()
        edge = _soft(_fill(edge), 1)
        centre = lo + (np.arange(bins) + 0.5) / bins * (hi - lo)
        at = np.interp(co[idx, 2], centre, edge)
        want = _open_width(m, spec, co[idx, 2])
        ax = np.abs(co[idx, 0])
        # the strip of cloth from the edge to 9 cm beside it is stretched evenly, so the edge lands on
        # the line asked for and stays a straight line
        inside = np.clip(ax - at, 0.0, 0.09)
        new = want + inside * (at + 0.09 - want) / 0.09
        co[idx, 0] = sign * np.where((ax <= at + 0.09) & (at > want), new, ax)
    me.vertices.foreach_set("co", co.ravel())
    me.update()


def _bar(bm, pts, normals, width, thick, mat, like):
    """A flat strap or strip along the points, lying `thick` proud of the surface (its normals), every
    new vertex moving as the piece's vertex nearest it does (like(point) gives that vertex)."""
    rows = []
    for i, (p, n) in enumerate(zip(pts, normals)):
        d = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)])
        side = d.cross(n)
        side = side.normalized() * (width / 2) if side.length > 1e-9 else Vector((width / 2, 0, 0))
        src = like(p)
        rows.append([bm.verts.new(p - side + n * 0.0005, src), bm.verts.new(p + side + n * 0.0005, src),
                     bm.verts.new(p + side + n * thick, src), bm.verts.new(p - side + n * thick, src)])
    faces = []
    for a, b in zip(rows[:-1], rows[1:]):
        for i in range(4):
            faces.append(bm.faces.new((a[i], a[(i + 1) % 4], b[(i + 1) % 4], b[i])))
    faces += [bm.faces.new(rows[0][::-1]), bm.faces.new(rows[-1])]
    for f in faces:
        f.material_index = mat
        f.smooth = False
    return faces


def _biker(obj, m, spec, metal=1):
    """What makes a leather jacket a biker's: a belt round the hem with a buckle, a strap on each
    shoulder, a zip up the back of each cuff and a slanted zipped pocket on each side of the chest.
    Each is a strap or a strip laid on the jacket where it is, moving with the cloth under it."""
    from mathutils.bvhtree import BVHTree
    from mathutils.kdtree import KDTree
    me = obj.data
    co = _coords(me)
    region, along = _get(me, REGION, "i"), _get(me, ALONG)
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.verts.ensure_lookup_table()
    bm.normal_update()
    first = list(bm.verts)
    tree = BVHTree.FromBMesh(bm)
    kd = KDTree(len(first))
    for i, v in enumerate(first):
        kd.insert(v.co, i)
    kd.balance()
    like = lambda p: first[kd.find(p)[1]]

    def onto(p, direction, reach=0.4):
        """The jacket's surface seen from p looking along direction: (point, outward normal)."""
        hit, n, _, _ = tree.ray_cast(p, direction, reach)
        if hit is None:
            return None
        return hit, (n if n.dot(direction) < 0 else -n)

    body = (region == 0) | (region >= 3)
    cy = float(m.bones["pelvis"][0][1])
    # the belt: round the hem, open where the jacket is open, a buckle at its left end
    if spec.get("belt") and body.any():
        z = float(co[body, 2].min()) + 0.03
        pts, nrm = [], []
        for k in range(49):
            a = math.radians(4.0 + 352.0 * k / 48)  # from the left front edge round the back to the right one
            out = Vector((math.sin(a), -math.cos(a), 0.0))
            found = onto(Vector((0.0, cy, z)) + out * 0.6, -out, 0.6)
            if found is None or (abs(found[0].x) < float(spec.get("open_hem", 0.0)) + 0.004 and found[0].y < cy):
                continue
            pts.append(found[0])
            nrm.append(out)
        if len(pts) > 8:
            _bar(bm, pts, nrm, 0.032, 0.004, 0, like)
            end, n = pts[0], nrm[0]
            _bar(bm, [end - Vector((0, 0, 0.0)), end + (pts[1] - pts[0]).normalized() * 0.03], [n, n], 0.044, 0.007, metal, like)
    # the shoulder straps: along each collar bone, from beside the collar out to the shoulder
    if spec.get("epaulettes"):
        for side in ("l", "r"):
            a, b = (Vector(m.bones[f"clavicle_{side}"][k]) for k in (0, 1))
            pts, nrm = [], []
            for t in (0.42, 0.62, 0.82, 1.0):
                p = a.lerp(b, t)
                found = onto(Vector((p.x, p.y - 0.005, p.z + 0.25)), Vector((0, 0, -1)), 0.4)
                if found:
                    pts.append(found[0])
                    nrm.append(found[1])
            if len(pts) >= 3:
                _bar(bm, pts, nrm, 0.042, 0.004, 0, like)
    # the cuff zips: up the back of each forearm from the cuff
    end = float(spec.get("sleeves", 0.99))
    for code in (1, 2):
        arm = np.where((region == code) & (along > end - 0.2))[0]
        if len(arm) < 8:
            continue
        pts, nrm = [], []
        for s in (end - 0.16, end - 0.1, end - 0.035):
            ring = arm[np.abs(along[arm] - s) < 0.03]
            if not len(ring):
                continue
            v = first[int(ring[np.argmax(co[ring, 1])])]  # the vertex furthest back on that ring
            pts.append(v.co.copy())
            nrm.append(v.normal.copy())
        if len(pts) >= 2:
            _bar(bm, pts, nrm, 0.006, 0.0025, metal, like)
    # the chest pockets: a slanted zip on each side of the front
    chest = m.neck - 0.4 * (m.neck - m.waist)
    front_y = float(co[body, 1].min()) - 0.2 if body.any() else -0.5
    for sign in (1.0, -1.0):
        pts, nrm = [], []
        for t in (0.0, 0.5, 1.0):
            x = sign * (0.125 - 0.045 * t)
            z = chest - 0.02 - 0.1 * t
            found = onto(Vector((x, front_y, z)), Vector((0, 1, 0)), 0.6)
            if found:
                pts.append(found[0])
                nrm.append(found[1])
        if len(pts) == 3:
            _bar(bm, pts, nrm, 0.007, 0.0025, metal, like)
    bm.to_mesh(me)
    bm.free()
    me.update()


def _thicken(obj, thickness):
    if thickness <= 0:
        return
    mod = obj.modifiers.new("cloth", "SOLIDIFY")
    mod.thickness = thickness
    mod.offset = 1.0
    mod.use_even_offset = False
    mod.use_quality_normals = True
    _apply_first(obj, mod)


def _piece(name, made, rig, faces, face_uvs, layer, colour, kind, smooth=0, bias=None, before=None, spec=None,
           m=None, under=()):
    """One skinned piece of cloth. With a spec and the body map it is given its cut, its folds and a
    cloth material; without, it is the skin's shape pushed out (shoes' old way, skirts)."""
    obj, used = cb.skinned_part(name, made, faces, face_uvs, rig)
    cut = spec is not None and m is not None
    if cut:
        _tag_where(obj, m, used)
    _weld(obj)
    smooth_edges(obj)
    if before:
        before(obj)
    if layer != "shoes":
        smooth_weights(obj, repeat=10 if layer in ("pants", "under") or cut else 6)
    gap, thick = LAYERS[layer]
    _push(obj, gap, 0 if cut else thick, SMOOTHING.get(layer, smooth) if cut else smooth, bias)
    if cut:
        smooth_edges(obj, 4)
        _edge_distance(obj)
        drape(obj, m, spec)
        _close_front(obj, m, spec)
        _clear(obj, under)
        _folds(obj, m, spec)
        _collar(obj, m, spec)
        zipped = _zip(obj, m, spec)
        _thicken(obj, thick)
        if spec.get("loops"):
            _belt_loops(obj, m)
        if spec.get("biker"):
            _biker(obj, m, spec)
        _put(obj.data, REST, _coords(obj.data), "v")
        obj.data.materials.append(cloth_material(name, colour, kind, spec, m))
        if zipped:
            from . import materials
            obj.data.materials.append(materials.brushed_metal((0.72, 0.72, 0.74), 0.32, 900.0, "Z", name=f"{name}_zip"))
    else:
        obj.data.materials.append(_material(name, colour, kind))
    for p in obj.data.polygons:
        p.use_smooth = True
    return obj


def cloth_material(name, colour, kind, spec, m):
    """The cloth of one garment (materials.cloth), with what is stitched on it: a waistband, a fly
    and back pockets on trousers."""
    from . import materials
    marks = []
    if spec.get("kind") == "bottom" and spec.get("layer") != "under":
        band = m.belt - 0.038
        seat = (m.belt + m.crotch) / 2 + 0.02
        y_mid = float(m.bones["pelvis"][0][1])
        marks = [{"line": "z", "z": band},
                 {"line": "x", "x": 0.014, "z": (band + m.crotch + 0.03) / 2, "h": band - m.crotch - 0.03,
                  "back": False, "y": y_mid},
                 {"x": 0.088, "z": seat, "w": 0.125, "h": 0.135, "back": True, "y": y_mid + 0.02}]
    rgb = tuple(int(colour.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4))
    mat = materials.cloth(rgb, kind, marks=marks, name=name,
                          fold_depth=0.004 if spec.get("layer") in ("shirt", "under") else 0.007)
    return mat


def _subset(faces, uvs, chosen):
    return [faces[i] for i in chosen], [uvs[i] for i in chosen]


def _stretch_skirt(obj, m, length):
    """Lengthen or shorten a skirt to its hem: below the hips the shell is stretched down (and
    flared a little) so its lowest ring sits at the hem."""
    hem = {"mini": m.crotch - 0.12 * (m.crotch - m.knee), "knee": m.knee - 0.02,
           "midi": m.knee - 0.45 * (m.knee - m.ankle), "long": m.ankle + 0.05}.get(length, m.knee)
    me = obj.data
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    top = m.hip_joint
    low = co[:, 2].min()
    if low >= top - 1e-3:
        return
    t = np.clip((top - co[:, 2]) / (top - low), 0.0, 1.0)
    z = top - t * (top - hem)
    flare = 1.0 + 0.18 * t * max(0.0, (top - hem) / max(top - low, 1e-6) - 1.0)
    co[:, 0] *= np.where(co[:, 2] < top, flare, 1.0)
    co[:, 1] = np.where(co[:, 2] < top, (co[:, 1] - m.bones["pelvis"][0][1]) * flare + m.bones["pelvis"][0][1],
                        co[:, 1])
    co[:, 2] = np.where(co[:, 2] < top, z, co[:, 2])
    me.vertices.foreach_set("co", co.ravel())
    me.update()
    # the stretched part follows the thighs less: weight it to the pelvis as it hangs down
    pelvis = obj.vertex_groups.get("pelvis")
    if pelvis is not None:
        for i, ti in enumerate(t):
            if ti > 0.3:
                pelvis.add([i], float(min(1.0, ti)), "ADD")
        _normalise(obj)


def _normalise(obj):
    for v in obj.data.vertices:
        total = sum(g.weight for g in v.groups)
        if total > 0:
            for g in v.groups:
                g.weight /= total


def garment(spec, made, m, rig, colour, under=()):
    """One garment as one or two skinned pieces; returns the objects. under: the pieces already made
    that this one is worn over."""
    kind = spec["kind"]
    name = spec.get("name") or spec["type"]
    tights = made["helpers"].get("helper-tights")
    skirt = made["helpers"].get("helper-skirt")
    material = spec.get("material") or ("knit" if spec.get("layer") == "knit" else "cotton")
    out = []
    if kind in ("top", "dress", "onesie"):
        top_spec = {**spec, "hem": "waist"} if kind == "dress" else spec
        mask = top_mask if kind != "onesie" else (lambda mm, i, s: top_mask(mm, i, {**s, "hem": "hip"})
                                                 | bottom_mask(mm, i, s))
        chosen = select(m, tights["faces"], mask, top_spec)
        f, u = _subset(tights["faces"], tights["face_uvs"], chosen)
        out.append(_piece(name, made, rig, f, u, spec["layer"], colour, material, smooth=1, spec=spec, m=m, under=under))
    if kind == "bottom":
        chosen = select(m, tights["faces"], bottom_mask, spec)
        f, u = _subset(tights["faces"], tights["face_uvs"], chosen)
        out.append(_piece(name, made, rig, f, u, spec["layer"], colour, material, smooth=1,
                          before=lambda o: _crotch_to_pelvis(o, m), spec=spec, m=m, under=under))
    if kind in ("skirt", "dress") or spec.get("tails"):
        length = spec.get("tails") or spec.get("length", "knee")
        obj = _piece(name + ("_tails" if spec.get("tails") else "_skirt" if kind == "dress" else ""), made, rig,
                     skirt["faces"], skirt["face_uvs"], "coat" if spec.get("tails") else "skirt", colour, material)
        _stretch_skirt(obj, m, length)
        out.append(obj)
    if kind == "shoes":
        out.append(shoes(spec, made, m, rig, colour))
    return out


# --- shoes ------------------------------------------------------------------------------------
#
# A shoe is built round the foot, not cut from its skin: slices across the foot from heel to toe give
# the foot's width and height, a shoe's cross-section (flat under, upright sides, a rounded top) is
# put round each slice with room for the toes and a rounded toe and heel, and the slices are joined.
# Under it goes a sole with a heel; over the instep, laces; round the leg of a boot, a shaft. The
# shoe's top stops at its collar, so the foot and the leg come out of it there.

def shoe_top(m, spec):
    """The height of a shoe's collar (a boot's shaft top) above the floor."""
    return m.ankle + float(spec.get("height", 0.0))


def _foot_frame(m, side):
    """A foot's own directions on the floor: the point under the ankle, forwards (heel to toe) and
    sideways."""
    ankle, ball = m.bones[f"foot_{side}"][0], m.bones[f"ball_{side}"]
    f = np.array([ball[1][0] - ankle[0], ball[1][1] - ankle[1], 0.0])
    f /= max(np.linalg.norm(f), 1e-9)
    across = np.array([f[1], -f[0], 0.0])
    origin = np.array([ankle[0], ankle[1], 0.0])
    u_ball = float((np.array(ball[0]) - origin) @ f)
    return origin, f, across, u_ball


def _shoe_slices(m, skin, side, spec, n=24):
    """The slices of one shoe: for each, where it is along the foot, its two sides, its top and the
    height of the sole's underside there (the arch between the heel and the ball is lifted)."""
    origin, f, across, u_ball = _foot_frame(m, side)
    collar = min(shoe_top(m, spec), m.ankle + 0.012)  # the shoe itself; above it a boot has its shaft
    mine = skin & np.isin(m.main, [f"foot_{side}", f"ball_{side}", f"calf_{side}"]) & (m.v[:, 2] <= collar + 0.01)
    p = m.v[mine] - origin
    u, w, z = p @ f, p @ across, p[:, 2]
    u0, u1 = float(u.min()) - 0.007, float(u.max()) + 0.012
    us = np.linspace(u0, u1, n)
    half = (u1 - u0) / (n - 1) * 0.8
    lo, hi, top = (np.full(n, np.nan) for _ in range(3))
    for j, uj in enumerate(us):
        near = np.abs(u - uj) < half
        if near.sum() >= 3:
            lo[j], hi[j], top[j] = w[near].min() - 0.005, w[near].max() + 0.005, z[near].max() + 0.006
    lo, hi, top = _soft(_fill(lo), 1), _soft(_fill(hi), 1), _soft(_fill(top), 1)
    toe_h = float(spec.get("toe", 0.04))
    room = _step(us, u_ball - 0.02, u_ball + 0.02)  # the toe box: room over the toes
    top = np.maximum(top, toe_h * room + top * (1 - room))
    top = _soft(np.minimum(top, collar), 1)
    mid = (lo + hi) / 2
    width = (hi - lo) / 2
    # the rounded toe and heel
    reach = float(spec.get("toe_round", 0.075))  # how far back from the tip the toe's rounding starts
    t_toe = np.clip((us - (u1 - reach)) / reach, 0.0, 1.0)
    t_heel = np.clip(((u0 + 0.032) - us) / 0.032, 0.0, 1.0)
    round_ = np.sqrt(1 - 0.96 * t_toe ** 2.1) * np.sqrt(1 - 0.8 * t_heel ** 2)
    tip_mid = float(np.mean(mid[-5:]))
    mid = mid * (1 - t_toe * 0.6) + tip_mid * t_toe * 0.6
    width = width * round_
    top = top * (0.5 + 0.5 * np.sqrt(1 - 0.96 * t_toe ** 2.1))
    heel = float(spec.get("heel", 0.0))
    heel_end = u0 + 0.3 * (u_ball - u0)
    under = heel * _step(us, heel_end - 0.004, heel_end + 0.004) * (1 - _step(us, heel_end + 0.01, u_ball - 0.01))
    return {"origin": origin, "f": f, "across": across, "u_ball": u_ball, "us": us, "mid": mid, "width": width,
            "top": top, "under": under, "collar": collar}


def _ring(sl, j, k, sole):
    """The points of one slice's outline, in the foot's own directions (u, w, z)."""
    a, top, mid = sl["width"][j], sl["top"][j], sl["mid"][j]
    waist = min(0.42 * top, 0.03) + sole * 0.3
    pts = []
    for i in range(k):
        phi = 2 * math.pi * i / k
        c, s = math.cos(phi), math.sin(phi)
        x = a * math.copysign(abs(c) ** 0.55, c)
        z = waist + (top - waist) * abs(s) ** 0.85 if s >= 0 else waist - (waist - 0.002) * abs(s) ** 0.5
        pts.append((sl["us"][j], mid + x, z))
    return pts


def _to_world(sl, p):
    return Vector(sl["origin"] + sl["f"] * p[0] + sl["across"] * p[1] + np.array([0.0, 0.0, p[2]]))


def _box(bm, a, b, up, width, thick, mat):
    """A thin bar from a to b (a lace)."""
    along = (b - a).normalized()
    side = along.cross(up).normalized() * (width / 2)
    lift = up.normalized() * thick
    ring_a = [bm.verts.new(a - side), bm.verts.new(a + side), bm.verts.new(a + side + lift), bm.verts.new(a - side + lift)]
    ring_b = [bm.verts.new(b - side), bm.verts.new(b + side), bm.verts.new(b + side + lift), bm.verts.new(b - side + lift)]
    faces = [bm.faces.new((ring_a[i], ring_a[(i + 1) % 4], ring_b[(i + 1) % 4], ring_b[i])) for i in range(4)]
    faces += [bm.faces.new(ring_a[::-1]), bm.faces.new(ring_b)]
    for fc in faces:
        fc.material_index = mat
    return ring_a + ring_b


def _shoe_mesh(bm, m, skin, side, spec, k=14):
    """One shoe into bm: the upper (material 0), the sole (1), the laces (2), a boot's shaft (0).
    Returns {vertex: (u along the foot, height)} for the skin weights."""
    sole = float(spec.get("sole", 0.012))
    sl = _shoe_slices(m, skin, side, spec)
    n = len(sl["us"])
    where = {}

    def vert(p):
        v = bm.verts.new(_to_world(sl, p))
        where[v] = (p[0], p[2])
        return v

    # the upper
    rings = [[vert(p) for p in _ring(sl, j, k, sole)] for j in range(n)]
    for a, b in zip(rings[:-1], rings[1:]):
        for i in range(k):
            bm.faces.new((a[i], a[(i + 1) % k], b[(i + 1) % k], b[i]))
    for ring, j, out in ((rings[0], 0, -0.004), (rings[-1], n - 1, 0.004)):
        zc = float(np.mean([where[v][1] for v in ring]))
        tip = vert((sl["us"][j] + out, sl["mid"][j], zc))
        for i in range(k):
            tri = (ring[(i + 1) % k], ring[i], tip) if j == 0 else (ring[i], ring[(i + 1) % k], tip)
            bm.faces.new(tri)
    # the sole: wider than the upper by a welt, flat on the floor, lifted under the arch
    welt = 0.004
    outline = []
    for j in range(n):
        a = sl["width"][j] + welt
        row = [(sl["us"][j], sl["mid"][j] - a, sl["under"][j]), (sl["us"][j], sl["mid"][j] - a, sole),
               (sl["us"][j], sl["mid"][j] + a, sole), (sl["us"][j], sl["mid"][j] + a, sl["under"][j])]
        outline.append([vert(p) for p in row])
    sole_faces = []
    for a, b in zip(outline[:-1], outline[1:]):
        for i in range(4):
            sole_faces.append(bm.faces.new((a[i], b[i], b[(i + 1) % 4], a[(i + 1) % 4])))
    sole_faces += [bm.faces.new(outline[0]), bm.faces.new(outline[-1][::-1])]
    for fc in sole_faces:
        fc.material_index = 1
    # the laces: crossed over the instep, from the front of the ankle to the ball of the foot
    if spec.get("laces"):
        start, end = 0.035, sl["u_ball"] - 0.012
        count = 5
        top_at = lambda uu: float(np.interp(uu, sl["us"], sl["top"]))
        mid_at = lambda uu: float(np.interp(uu, sl["us"], sl["mid"]))
        wide_at = lambda uu: float(np.interp(uu, sl["us"], sl["width"]))
        step = (end - start) / count
        for i in range(count):
            ua, ub = start + i * step, start + (i + 0.85) * step
            for sign in (1, -1):
                pa = (ua, mid_at(ua) - sign * 0.36 * wide_at(ua), top_at(ua) * 0.93 + 0.0015)
                pb = (ub, mid_at(ub) + sign * 0.36 * wide_at(ub), top_at(ub) * 0.93 + 0.0015)
                for v, p in zip(_box(bm, _to_world(sl, pa), _to_world(sl, pb), Vector((0, 0, 1)), 0.0045, 0.003, 2),
                                [pa] * 4 + [pb] * 4):
                    where[v] = (p[0], p[2])
    # a boot's shaft: rings round the leg from below the ankle up to the collar
    top = shoe_top(m, spec)
    if top > m.ankle + 0.05:
        leg = skin & np.isin(m.main, [f"calf_{side}", f"foot_{side}"])
        axis = np.array(m.bones[f"calf_{side}"][1])  # the ankle end of the shin
        seg = 14
        prev = None
        heights = list(np.arange(m.ankle - 0.03, top - 0.001, 0.025)) + [top]
        for zi, zk in enumerate(heights):
            near = leg & (np.abs(m.v[:, 2] - zk) < 0.02) & (np.hypot(m.v[:, 0] - axis[0], m.v[:, 1] - axis[1]) < 0.075)
            pts = m.v[near]
            if len(pts) < 6:
                continue
            c = pts[:, :2].mean(axis=0)
            d = pts[:, :2] - c
            ang = ((np.arctan2(d[:, 1], d[:, 0]) + math.pi) / (2 * math.pi) * seg).astype(int) % seg
            rad = np.full(seg, np.nan)
            for b in range(seg):
                if (ang == b).any():
                    rad[b] = np.hypot(d[ang == b, 0], d[ang == b, 1]).max()
            rad = _soft(np.interp(np.arange(seg), np.concatenate([np.where(~np.isnan(rad))[0] - seg,
                                                                   np.where(~np.isnan(rad))[0],
                                                                   np.where(~np.isnan(rad))[0] + seg]),
                                  np.tile(rad[~np.isnan(rad)], 3)), 1, wrap=True)
            # widest where it goes down into the shoe (no step there), slimmest just over the ankle,
            # then its own thickness up the shin
            rise = (zk - (m.ankle - 0.03)) / max(top - (m.ankle - 0.03), 1e-6)
            rad = rad + float(spec.get("shaft", 0.008)) * (0.75 + 0.25 * min(1.0, rise * 2.5)) \
                + 0.014 * max(0.0, 1.0 - rise * 5.0)
            ring = []
            for b in range(seg):
                a = (b + 0.5) / seg * 2 * math.pi - math.pi
                v = bm.verts.new(Vector((c[0] + rad[b] * math.cos(a), c[1] + rad[b] * math.sin(a), zk)))
                where[v] = (0.0, zk)
                ring.append(v)
            if prev:
                for b in range(seg):
                    bm.faces.new((prev[b], prev[(b + 1) % seg], ring[(b + 1) % seg], ring[b]))
            prev, last_c, last_rad = ring, c, rad
        if prev:  # the collar's thickness: a lip turned in and down
            lip = []
            for b in range(seg):
                a = (b + 0.5) / seg * 2 * math.pi - math.pi
                v = bm.verts.new(Vector((last_c[0] + (last_rad[b] - 0.005) * math.cos(a),
                                         last_c[1] + (last_rad[b] - 0.005) * math.sin(a), top - 0.012)))
                where[v] = (0.0, top)
                lip.append(v)
            for b in range(seg):
                bm.faces.new((prev[b], prev[(b + 1) % seg], lip[(b + 1) % seg], lip[b]))
            if spec.get("tab"):  # a pull tab at the back of the collar
                back = max(prev, key=lambda v: v.co.y)
                out = Vector((back.co.x - last_c[0], back.co.y - last_c[1], 0.0)).normalized()
                for v in _box(bm, back.co + out * 0.001 - Vector((0, 0, 0.022)), back.co + out * 0.001 + Vector((0, 0, 0.016)),
                              out, 0.014, 0.003, 0):
                    where[v] = (0.0, top)
    return where, sl


SOLE_COLOUR = {"sneakers": "#e9e6df", "flats": "#2a2622"}


def shoes(spec, made, m, rig, colour):
    """A pair of shoes as one skinned object: uppers, soles, laces and (boots) shafts. The toes
    follow the ball of the foot, the rest the foot, a shaft the shin."""
    from . import materials
    name = spec.get("name") or spec["type"]
    skin = np.zeros(len(m.v), dtype=bool)
    skin[[i for f in made["parts"]["body"]["faces"] for i in f]] = True
    bm = bmesh.new()
    weights = []
    for side in ("l", "r"):
        where, sl = _shoe_mesh(bm, m, skin, side, spec)
        for v, (u, z) in where.items():
            toes = float(_step(np.array([u]), sl["u_ball"] - 0.012, sl["u_ball"] + 0.02)[0]) if z < m.ankle else 0.0
            shin = float(_step(np.array([z]), m.ankle - 0.01, m.ankle + 0.05)[0])
            weights.append((v, {f"ball_{side}": toes * (1 - shin), f"foot_{side}": (1 - toes) * (1 - shin),
                                f"calf_{side}": shin}))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.verts.index_update()
    table = [(v.index, w) for v, w in weights]
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    obj[helpers.PART_KEY] = name
    obj[helpers.NO_BEVEL_KEY] = True
    groups = {}
    for index, w in table:
        for bone, value in w.items():
            if value > 1e-4:
                groups.setdefault(bone, obj.vertex_groups.new(name=bone) if bone not in groups else groups[bone])
                groups[bone].add([index], float(value), "REPLACE")
    obj.parent = rig
    mod = obj.modifiers.new("rig", "ARMATURE")
    mod.object = rig
    mod.use_vertex_groups = True
    co = _coords(me)
    n = len(co)
    _put(me, REST, co, "v")
    _put(me, ALONG, np.zeros(n))
    _put(me, EDGE, np.full(n, 0.3))
    _put(me, SIDE, np.ones(n))
    _put(me, FOLD, np.zeros(n))
    rgb = lambda h: tuple(int(h.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4))
    kind = spec.get("material") or "leather"
    upper = materials.cloth(rgb(colour), kind if kind in materials.CLOTH else "leather", hem=0.0, seams=False, name=name,
                            fold_depth=0.002)
    sole = materials.cloth(rgb(spec.get("sole_colour") or SOLE_COLOUR.get(spec["type"], "#161412")), "rubber",
                           hem=0.0, seams=False, name=f"{name}_sole")
    lace_colour = "#eeeae2" if spec["type"] == "sneakers" else colour
    laces = cb._material(f"{name}_laces", lace_colour, roughness=0.8, specular=0.2)
    for mat in (upper, sole, laces):
        me.materials.append(mat)
    for p in me.polygons:
        p.use_smooth = p.material_index == 0
    return obj


# --- hair, brows, glasses ------------------------------------------------------------------

HAIR_STYLES = ("bald", "buzz", "short", "crew", "undercut", "medium", "bob", "long", "ponytail", "bun", "spiky",
               "curly", "afro")


def _eye_centres(made):
    eyes = made["parts"].get("eyes")
    if not eyes:
        return None
    vs = np.asarray(made["vertices"])
    idx = np.array(sorted({v for f in eyes["faces"] for v in f}))
    pts = vs[idx]
    left, right = pts[pts[:, 0] > 0], pts[pts[:, 0] <= 0]
    return left.mean(axis=0), right.mean(axis=0)


HAIRLINE = 0.55   # the front hairline: this share of the way from the eyes up to the top of the head
LAST_SCALP = {}  # how many head vertices each test of the last scalp_mask kept (for checking it)


def scalp_mask(m, made, style):
    """Body vertices the hair covers: the head above a hairline, the face and the ears left bare,
    the nape covered down to the neck."""
    eyes = _eye_centres(made)
    eye_z = float((eyes[0][2] + eyes[1][2]) / 2) if eyes else m.head + 0.6 * (m.top - m.head)
    eye_y = float((eyes[0][1] + eyes[1][1]) / 2) if eyes else m.bones["head"][0][1] - 0.08
    skin = np.zeros(len(m.v), dtype=bool)  # the body's own vertices: not the hair, tights or eye shells
    skin[[i for f in made["parts"]["body"]["faces"] for i in f]] = True
    head_idx = np.where((m.main == "head") & skin)[0]
    v = m.v[head_idx]
    centre = np.array([0.0, float(v[:, 1].min() + v[:, 1].max()) / 2, eye_z])  # the middle of the skull
    hairline = eye_z + HAIRLINE * (m.top - eye_z)  # the same for every style: where hair grows from
    half_w = float(np.abs(v[:, 0]).max())
    d = v - centre
    d /= np.maximum(np.linalg.norm(d, axis=1), 1e-9)[:, None]
    front = d[:, 1] < -0.64  # within 50 degrees of straight ahead: the face, not the temples
    back = d[:, 1] > 0.2
    above = v[:, 2] >= hairline
    # the sides come down to the top of the ear, a little lower behind it; never over the ear
    side_line = eye_z + np.where(v[:, 1] > centre[1], 0.0, 0.1) * (m.top - eye_z)
    sides = (~front) & (v[:, 2] >= side_line)
    ears = np.zeros(len(v), dtype=bool)
    nape = back & (v[:, 2] >= m.neck + 0.45 * (eye_z - m.neck))
    ear_idx = np.asarray(made.get("ears", []), dtype=np.int64)
    if len(ear_idx):  # the ears themselves: the vertices the ear targets move
        ears = np.isin(head_idx, ear_idx)
    keep = above | ((sides | nape) & ~ears)
    keep &= ~ears
    LAST_SCALP.update(above=int(above.sum()), sides=int(sides.sum()), nape=int(nape.sum()), ears=int(ears.sum()),
                      front=int(front.sum()), kept=int(keep.sum()))
    if style in ("undercut",):
        keep = above | (back & (v[:, 2] >= eye_z + 0.4 * (m.top - eye_z)))
    full = np.zeros(len(m.v), dtype=bool)
    full[head_idx[keep]] = True
    return full, eye_z, centre


SCALP = "mg_scalp"
# How each style's hair lies. cap: the thickness of the solid under-layer (the old whole hair); locks:
# how many separate locks lie over it; length (m), flow (which way they run over the head), lift (how
# far they stand off it mid-way, as a quiff does), wave (sideways wander), width (m), tint (how much
# the scalp under and round the hair takes the hair's colour: all of a buzz cut, an undercut's sides)
HAIR_LOOK = {
    "buzz": {"cap": 0.0, "locks": 0, "tint": 1.0},
    "crew": {"cap": 0.004, "locks": 150, "length": 0.028, "flow": "crown", "lift": 0.003, "wave": 0.2, "width": 0.018},
    "short": {"cap": 0.007, "locks": 150, "length": 0.05, "flow": "side", "lift": 0.004, "wave": 0.2, "width": 0.022},
    # an undercut: a longer top swept back, fuller and higher at the front (a quiff), over short sides
    "undercut": {"cap": 0.014, "locks": 200, "length": 0.07, "flow": "back", "lift": 0.004, "wave": 0.1,
                 "width": 0.032, "tint": 0.9, "quiff": 1.0,
                 "sides": {"length": 0.004, "fade": 0.3}},
    "spiky": {"cap": 0.008, "locks": 0},
    "medium": {"cap": 0.012, "locks": 150, "length": 0.15, "flow": "part", "lift": 0.003, "wave": 0.15, "width": 0.028},
    "bob": {"cap": 0.014, "locks": 150, "length": 0.16, "flow": "part", "lift": 0.003, "wave": 0.12, "width": 0.028},
    "long": {"cap": 0.01, "locks": 150, "length": 0.17, "flow": "part", "lift": 0.003, "wave": 0.15, "width": 0.028},
    "ponytail": {"cap": 0.005, "locks": 140, "length": 0.12, "flow": "tie", "lift": 0.002, "wave": 0.08, "width": 0.024},
    "bun": {"cap": 0.005, "locks": 140, "length": 0.12, "flow": "tie", "lift": 0.002, "wave": 0.08, "width": 0.024},
    "curly": {"cap": 0.016, "locks": 190, "length": 0.045, "flow": "any", "lift": 0.012, "wave": 0.9, "width": 0.013},
    "afro": {"cap": 0.05, "locks": 170, "length": 0.04, "flow": "any", "lift": 0.012, "wave": 0.9, "width": 0.016},
}


def tint_scalp(body_obj, made, m, look):
    """Write on the body how much each vertex of the scalp takes the hair's colour (the skin's
    material draws it as fine dots): the whole hair-bearing scalp, fading out over the hairline, so
    hair never ends in a hard edge and cropped sides read as cropped hair."""
    spec = look.get("hair") or {}
    style = spec.get("style", "short")
    if style == "bald" or body_obj is None:
        return
    full, _, _ = scalp_mask(m, made, "short")  # where hair grows, whatever is cut short
    body = made["parts"]["body"]
    used = sorted({v for f in body["faces"] for v in f})
    where = {v: i for i, v in enumerate(used)}
    value = np.array([1.0 if full[v] else 0.0 for v in used])
    pairs = np.array(sorted({(min(where[a], where[b]), max(where[a], where[b]))
                             for f in body["faces"] for a, b in zip(f, list(f[1:]) + [f[0]])}))
    deg = np.bincount(pairs.ravel(), minlength=len(used)).astype(float)
    deg[deg == 0] = 1.0
    for _ in range(2):  # the hairline: a soft edge two rings of vertices wide
        acc = np.zeros(len(used))
        np.add.at(acc, pairs[:, 0], value[pairs[:, 1]])
        np.add.at(acc, pairs[:, 1], value[pairs[:, 0]])
        value = 0.5 * value + 0.5 * acc / deg
    if len(body_obj.data.vertices) != len(used):
        return
    _put(body_obj.data, SCALP, value * float(HAIR_LOOK.get(style, {}).get("tint", 0.9)))


def _flow(kind, p, centre, eye_z, top, rng):
    """Which way hair runs at a point of the scalp, for a style's flow."""
    h = top - eye_z
    side = 1.0 if p.x >= 0 else -1.0
    if kind == "crown":
        d = p - Vector((0.0, centre[1] + 0.3 * h, top))
        return Vector((d.x, d.y, -0.4 * h))
    if kind == "side":   # combed across from a parting on the left, forwards at the front, down behind
        if p.y > centre[1] + 0.2 * h:
            return Vector((-0.25, 0.45, -1.0))
        return Vector((-1.0, -0.35, -0.2)) if p.x > 0.35 * h else Vector((-0.8 if p.x > -0.2 * h else -0.3, -0.5, -0.6))
    if kind == "back":   # swept back from the forehead
        return Vector((0.12 * side, 1.0, 0.1))
    if kind == "part":   # down both sides from a parting on top, down the back behind
        if p.y > centre[1] + 0.35 * h:
            return Vector((0.25 * side, 0.5, -1.0))
        return Vector((side, 0.25, -0.7))
    if kind == "down":   # cropped sides and back: straight down, a little back
        return Vector((0.08 * side, 0.2, -1.0))
    if kind == "tie":    # drawn back to where it is tied
        return Vector((0.0, centre[1] + 0.85 * h, eye_z + 0.55 * h)) - p
    return Vector((rng.normal(), rng.normal(), rng.normal() * 0.5 - 0.3))


def _locks(cap, rig, look, style, centre, eye_z, top, mat, seed=11, name="hair_locks", weight=None):
    """Locks of hair lying over the cap: each a narrow strip rooted on the scalp, run along the
    style's flow over the head's surface (hanging free where it leaves it), arched off the head by
    the style's lift, narrowing to a point, a little raised along its middle. Layered, they break
    the hair's outline into tips and give the light strands to catch. weight(face centre) is how
    thickly locks grow there (1 everywhere when not given; a fade thins out to 0). The look's
    `quiff` makes the locks at the front longer and stand higher than those behind."""
    from mathutils.bvhtree import BVHTree
    count = int(look.get("locks", 0))
    if count <= 0 or not len(cap.data.polygons):
        return None
    me = cap.data
    me.update()
    tree = BVHTree.FromPolygons([v.co[:] for v in me.vertices], [p.vertices[:] for p in me.polygons])
    rng = np.random.default_rng(seed)
    # roots on the cap's outer side only (it has an inner side too, and a rim between them)
    middle = Vector((0.0, centre[1], eye_z + 0.3 * (top - eye_z)))
    areas = np.array([p.area * (weight(p.center) if weight else 1.0)
                      if p.normal.dot((p.center - middle).normalized()) > 0.35 else 0.0 for p in me.polygons])
    if areas.sum() <= 0:
        return None
    faces = rng.choice(len(me.polygons), size=count, p=areas / areas.sum())
    roots = []
    for fi in faces:
        poly = me.polygons[int(fi)]
        w = rng.dirichlet(np.ones(len(poly.vertices)))
        roots.append((sum((me.vertices[v].co * float(wi) for v, wi in zip(poly.vertices, w)), Vector()),
                      poly.normal.copy(), False))
    if look.get("front_row", True) and weight is None:
        # the front hairline: the cap's open edge over the forehead. A lock is rooted every few
        # millimetres along it, so the hair starts on the hairline with no thin band behind it
        h = top - eye_z
        bm_cap = bmesh.new()
        bm_cap.from_mesh(me)
        for e in bm_cap.edges:
            if not e.is_boundary:
                continue
            a, b = e.verts[0].co, e.verts[1].co
            mid = (a + b) / 2
            if mid.y > centre[1] - 0.05 * h or mid.z < eye_z + 0.3 * h:
                continue
            n = e.link_faces[0].normal
            if n.dot((mid - middle).normalized()) < 0.2:
                continue  # the cap's inner side
            steps = max(1, int((b - a).length / 0.006))
            for k in range(steps):
                roots.append((a.lerp(b, (k + 0.5) / steps) + n * 0.0005, n.copy(), True))
        bm_cap.free()
    length, lift, wave, width = (float(look[k]) for k in ("length", "lift", "wave", "width"))
    segs = 4
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    for li, (p, n, on_line) in enumerate(roots):
        p, n = p.copy(), n.copy()
        front = min(1.0, max(0.0, (centre[1] + 0.25 * (top - eye_z) - p.y) / (0.9 * (top - eye_z))))
        quiff = float(look.get("quiff", 0.0)) * front
        long_ = length * (0.75 + 0.5 * rng.random()) * (1.0 + 0.9 * quiff - 0.25 * float(look.get("quiff", 0.0)))
        seg = long_ / segs
        wide = width * (0.8 + 0.4 * rng.random())
        rise = 0.0005 + 0.003 * rng.random()
        sway = rng.normal() * wave
        tall = (0.6 + 0.8 * rng.random()) * (1.0 + 2.2 * quiff)
        free = False
        hangs = look["flow"] in ("part", "tie")  # long hair falls past the scalp's edge; short hair ends at it
        rows, last_dir, last_across = [], None, None
        for k in range(segs + 1):
            t = k / segs
            if free:  # off the scalp a lock falls: straight down, keeping a little of the way it was going
                d = (Vector((0.0, 0.0, -1.0)) + (last_dir or Vector((0, 1, 0))) * 0.12).normalized()
                n = (n - d * n.dot(d))
                n = n.normalized() if n.length > 1e-6 else Vector((0, 1, 0))
            else:
                d = _flow(look["flow"], p, centre, eye_z, top, rng)
                d = d - n * d.dot(n)
                if d.length < 1e-6:
                    d = last_dir or Vector((0, 1, 0))
                d.normalize()
            across = d.cross(n).normalized()
            if last_across is not None and across.dot(last_across) < 0:
                across = -across  # a lock never twists over
            last_across = across
            d = (d + across * sway * math.sin(t * 3.0 + li)).normalized()
            off = rise + lift * math.sin(math.pi * min(1.0, t * 1.15)) * tall
            rows.append((p + n * off, across, n.copy(), wide * (1.0 - 0.9 * t ** 1.6), t))
            last_dir = d
            if k == segs:
                break
            step = p + d * seg
            if not free:
                loc, nrm, _, dist = tree.find_nearest(step)
                if loc is not None and dist < 0.6 * seg:
                    p, n = loc, (nrm if nrm.dot(n) > 0 else -nrm)
                    continue
                # long hair falls past the scalp's edge behind the face only: never over the forehead,
                # the eyes or the cheeks
                if not hangs or p.y < centre[1] - 0.1 * (top - eye_z):
                    break
                free = True
                continue
            p = step
        if len(rows) < 3:
            continue
        # widest a quarter of the way along: the root is narrow and sunk in the hair, the tip a point
        base = 0.9 if on_line else 0.35  # a lock on the hairline is wide from its root: it is the hair's edge
        shape = lambda t: (base + (1.0 - base) * min(1.0, t / 0.25)) * (1.0 - 0.9 * t ** 1.6)
        rows = [(c - nn * (0.003 if i == 0 else 0.0), a, nn, wide * shape(i / (len(rows) - 1)), i / (len(rows) - 1))
                for i, (c, a, nn, _, _) in enumerate(rows)]
        prev = None
        for (c, across, nrm, wd, t) in rows[:-1]:
            # a rounded clump: its middle stands proud, its two edges sink into the hair under it
            ridge = 0.005 + 0.24 * wd
            row = [bm.verts.new(c - across * wd / 2 - nrm * 0.005), bm.verts.new(c + nrm * ridge),
                   bm.verts.new(c + across * wd / 2 - nrm * 0.005)]
            if prev:
                for a in range(2):
                    f = bm.faces.new((prev[0][a], prev[0][a + 1], row[a + 1], row[a]))
                    for loop, (uu, vv) in zip(f.loops, ((a / 2, prev[1]), ((a + 1) / 2, prev[1]), ((a + 1) / 2, t), (a / 2, t))):
                        loop[uv].uv = (li + uu, vv)
            prev = (row, t)
        tip = bm.verts.new(rows[-1][0] - rows[-1][2] * 0.003)  # the tip dips back into the hair
        for a in range(2):
            f = bm.faces.new((prev[0][a], prev[0][a + 1], tip))
            for loop, (uu, vv) in zip(f.loops, ((a / 2, prev[1]), ((a + 1) / 2, prev[1]), (0.5, 1.0))):
                loop[uv].uv = (li + uu, vv)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    if not len(mesh.polygons):
        bpy.data.meshes.remove(mesh)
        return None
    for p in mesh.polygons:
        p.use_smooth = True
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(mat)
    obj[cb.KEEP_DETAIL] = True
    return _rigid(obj, rig)


def _short_sides(made, m, rig, top_mask_, look, colour, skin=None):
    """Short hair on the sides and the back of the head, below a longer top: a thin layer of hair
    over the scalp, its strands running down, thickest under the top and thinning to nothing at its
    lower edge, which stops above the ears and the nape: below it the tinted scalp carries the hair's
    colour on and fades out (a fade, not a shaved edge and not a hard line)."""
    body = made["parts"]["body"]
    grows, _, _ = scalp_mask(m, made, "short")
    ok = {i: bool(grows[i]) for f in body["faces"] for i in f}
    high = {i: bool(top_mask_[i]) for f in body["faces"] for i in f}
    beside = {}
    for f in body["faces"]:
        for v in f:
            beside.setdefault(v, set()).update(f)
    for _ in range(2):  # the top drawn in by two rings: the sides run up under its edge, no skin between
        high = {v: is_top and all(high.get(w, False) for w in beside.get(v, ())) for v, is_top in high.items()}
    chosen = [i for i in _faces_with(body["faces"], ok) if not all(high.get(v, False) for v in body["faces"][i])]
    if not chosen:
        return None
    zs = [min(m.v[v][2] for v in body["faces"][i]) for i in chosen]
    low, top = min(zs), max(zs)
    mid_y = float(m.bones["head"][0][1])
    # across the forehead the top's own hairline is the edge: the sides stop at the temples (within
    # 3.5 cm of the middle they would only lie under the top's front row)
    brow = lambda i: all(abs(m.v[v][0]) < 0.035 and m.v[v][1] < mid_y for v in body["faces"][i])
    chosen = [i for i, z in zip(chosen, zs) if z >= low + float(look.get("fade", 0.3)) * (top - low) and not brow(i)]
    if not chosen:
        return None
    f, u = _subset(body["faces"], body["face_uvs"], chosen)
    sides = cb.skinned_part("hair_sides", made, f, u, rig)[0]
    smooth_edges(sides, 6)
    edge = _rings_from_edge(sides, 3)
    floor = float(min(v.co.z for v in sides.data.vertices))
    span = max(float(max(v.co.z for v in sides.data.vertices)) - floor, 1e-6)

    def bias(co):  # nothing at the lower edge, full under the top (whose locks cover the upper edge)
        return np.clip(np.minimum(edge / 3.0 + (co[:, 2] - floor) / span, 1.0), 0.0, 1.0) * \
            np.clip((co[:, 2] - floor) / (0.35 * span), 0.15, 1.0)

    _push(sides, float(look.get("length", 0.004)), 0.0, smooth=1, top_bias=bias)
    co = _coords(sides.data)
    _put(sides.data, EDGE, np.clip(np.minimum(edge / 3.0 + 1.2 * (co[:, 2] - floor) / span, 1.0), 0.0, 1.0))
    sides.data.materials.append(_strand_material(colour, name="hair_sides", fine=True, fade_to=skin))
    return sides


def hair(spec, made, m, rig):
    """The hair as skinned pieces: a cap over the scalp (the solid under-layer, its thickness by
    style), locks of hair lying over it (_locks) and, for longer styles, the fitted hair shell cut to
    length, a ponytail, a bun or spikes."""
    style = spec.get("style", "short")
    if style == "bald":
        return []
    look = HAIR_LOOK.get(style, HAIR_LOOK["short"])
    colour = spec.get("colour", "#3b2a1e")
    body = made["parts"]["body"]
    full, eye_z, centre = scalp_mask(m, made, style)
    ok = {i: bool(full[i]) for f in body["faces"] for i in f}
    chosen = _faces_with(body["faces"], ok)
    if not chosen or look["cap"] <= 0:
        return []  # a buzz cut is the scalp itself, tinted (tint_scalp)
    f, u = _subset(body["faces"], body["face_uvs"], chosen)
    volume = look["cap"] * float(spec.get("volume", 1.0))
    top = m.top

    cap = cb.skinned_part("hair", made, f, u, rig)[0]
    smooth_edges(cap, 8)
    edge = _rings_from_edge(cap, 4)

    def bias(co):  # more hair on the crown; thinning to nothing at its edge beside the ears and at the nape,
        # but full right up to the front hairline: hair starts on that line, not a few centimetres behind it
        crown = 0.35 + 0.65 * np.clip((co[:, 2] - eye_z) / max(top - eye_z, 1e-6), 0.0, 1.0)
        brow = _step(centre[1] - 0.05 * (top - eye_z) - co[:, 1], 0.0, 0.25 * (top - eye_z))  # 1 over the forehead
        rim = 0.15 + 0.85 * np.clip(edge / 4.0, 0.0, 1.0)
        return np.maximum(crown * rim, brow * (0.55 + 0.45 * np.clip(edge / 2.0, 0.0, 1.0)))

    _push(cap, volume, 0.002, smooth=2, top_bias=bias)
    mat = _hair_material(colour)
    cap.data.materials.append(_hair_material(colour, under=True))
    out = [cap]
    locks = _locks(cap, rig, {**look, "length": look.get("length", 0.05) * (0.6 + 0.4 * float(spec.get("volume", 1.0)))},
                   style, centre, eye_z, top, mat)
    if locks is not None:
        out.append(locks)
    if look.get("sides"):
        sides = _short_sides(made, m, rig, full, look["sides"], colour, spec.get("skin"))
        if sides is not None:
            out.append(sides)
    shell = made["helpers"].get("helper-hair")
    if style in ("medium", "bob", "long") and shell:
        cut = {"bob": eye_z - 0.6 * (eye_z - m.neck), "medium": m.neck - 0.02,
               "long": m.bones["spine_03"][0][2] - float(spec.get("length", 0.0) or 0.0)}[style]
        idx = np.array(sorted({v for fc in shell["faces"] for v in fc}))
        # the shell hangs all round the head, in front of the face too: there it is kept only above the
        # hairline (hair falls beside and behind a face, not over the eyes and the mouth)
        pts = m.v[idx]
        h = top - eye_z
        over_face = (pts[:, 1] < centre[1] - 0.12 * h) & (pts[:, 2] < eye_z + 0.5 * h)
        okh = dict(zip(idx.tolist(), ((pts[:, 2] >= cut) & ~over_face).tolist()))
        chosen = _faces_with(shell["faces"], okh)
        if chosen:
            f2, u2 = _subset(shell["faces"], shell["face_uvs"], chosen)
            strands = cb.skinned_part("hair_strands", made, f2, u2, rig)[0]
            _push(strands, 0.004, 0.006, smooth=1)
            strands.data.materials.append(_strand_material(colour))
            out.append(strands)
    if style == "ponytail":
        out.append(_tube_hair("ponytail", rig, centre, eye_z, top, _strand_material(colour), kind="ponytail"))
    if style == "bun":
        out.append(_tube_hair("bun", rig, centre, eye_z, top, _strand_material(colour), kind="bun"))
    if style == "spiky":
        out.append(_spikes(cap, rig, eye_z, top, _strand_material(colour), scale=float(spec.get("volume", 1.0))))
    return out


def _rings_from_edge(obj, most):
    """For every vertex, how many edges away the mesh's open edge is (capped at `most`)."""
    me = obj.data
    n = len(me.vertices)
    bm = bmesh.new()
    bm.from_mesh(me)
    ring = np.full(n, float(most))
    frontier = {v.index for v in bm.verts if v.is_boundary}
    seen = set(frontier)
    depth = 0
    while frontier and depth < most:
        for i in frontier:
            ring[i] = depth
        nxt = set()
        bm.verts.ensure_lookup_table()
        for i in frontier:
            for e in bm.verts[i].link_edges:
                j = e.other_vert(bm.verts[i]).index
                if j not in seen:
                    seen.add(j)
                    nxt.add(j)
        frontier, depth = nxt, depth + 1
    bm.free()
    return ring


def _hair_material(colour, under=False):
    """Hair: strands running the length of every lock (lighter and darker ones side by side, a fine
    ridge between them), darker at the root, with a soft sheen. under: the solid layer beneath the
    locks, darker and plain, so gaps between locks read as depth."""
    from . import materials as ml
    mat = cb._material("hair_under" if under else "hair", colour, roughness=0.75 if under else 0.5,
                       specular=0.2 if under else 0.5)
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    base = list(bsdf.inputs["Base Color"].default_value)
    if under:
        dark = [base[0] * 0.5, base[1] * 0.5, base[2] * 0.5, 1.0]
        bsdf.inputs["Base Color"].default_value = dark
        mat.diffuse_color = dark
        mat["mg_base_color"], mat["mg_metallic"], mat["mg_roughness"] = dark, 0.0, 0.75
        return mat
    mat["mg_base_color"], mat["mg_metallic"], mat["mg_roughness"] = list(base), 0.0, 0.4
    uv = nt.nodes.new("ShaderNodeUVMap")
    uv.uv_map = "UVMap"
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(uv.outputs["UV"], sep.inputs[0])
    across = nt.nodes.new("ShaderNodeCombineXYZ")  # many strands across a lock, each running its whole length
    nt.links.new(ml._math(nt, "MULTIPLY", sep.outputs["X"], 22.0), across.inputs["X"])
    nt.links.new(ml._math(nt, "MULTIPLY", sep.outputs["Y"], 0.8), across.inputs["Y"])
    strands = ml._noise(nt, across.outputs[0], 1.0, 2.0, 0.6).outputs["Fac"]
    c = tuple(base[:3])
    tone = ml._ramp(nt, strands, tuple(v * 0.55 for v in c), tuple(min(1.0, v * 1.5 + 0.015) for v in c), 0.3, 0.72)
    tone = ml._mix_color(nt, ml._map_range(nt, sep.outputs["Y"], 0.45, 0.0, 0.0, 0.5), tone, tuple(v * 0.4 for v in c))
    nt.links.new(tone, bsdf.inputs["Base Color"])
    nt.links.new(ml._map_range(nt, strands, 0.62, 0.45), bsdf.inputs["Roughness"])
    ml._bump(nt, bsdf, strands, 0.6, 0.0012)
    return mat


def _strand_material(colour, name="hair_strands", fine=False, fade_to=None):
    """Hair whose strands run down it: long hanging hair (the fitted hair shell, a ponytail, a bun)
    and, fine and matt, the short hair of cropped sides."""
    from . import materials as ml
    mat = cb._material(name, colour, roughness=0.7 if fine else 0.42, specular=0.25 if fine else 0.5)
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    c = tuple(bsdf.inputs["Base Color"].default_value)[:3]
    mat["mg_base_color"], mat["mg_metallic"], mat["mg_roughness"] = list(c) + [1.0], 0.0, 0.7 if fine else 0.42
    if fine:
        c = tuple(v * 0.75 for v in c)  # short hair shows the scalp through it: nearer the tinted scalp's tone
    coord = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (420.0, 420.0, 30.0) if fine else (190.0, 190.0, 5.0)
    nt.links.new(coord.outputs["Object"], mp.inputs["Vector"])
    strands = ml._noise(nt, mp.outputs["Vector"], 1.0, 2.0, 0.6).outputs["Fac"]
    tone = ml._ramp(nt, strands, tuple(v * 0.55 for v in c), tuple(min(1.0, v * 1.5 + 0.015) for v in c), 0.3, 0.72)
    if fade_to:
        # towards its open edge (mg_edge: 0 there) the hair thins to dots of hair on skin, as the tinted
        # scalp beyond the edge is drawn (character_body._skin_material), so no line shows where it ends
        skin = tuple(cb._srgb(fade_to)[:3])
        dots = nt.nodes.new("ShaderNodeMapping")
        dots.inputs["Scale"].default_value = (2200.0, 2200.0, 2200.0)
        nt.links.new(coord.outputs["Object"], dots.inputs["Vector"])
        speck = ml._map_range(nt, ml._noise(nt, dots.outputs["Vector"], 1.0, 1.0).outputs["Fac"], 0.55, 1.0, 0.38, 0.58)
        scalp = ml._mix_color(nt, ml._math(nt, "MULTIPLY", speck, 0.9), skin,
                              tuple(skin[i] * 0.25 + c[i] / 0.75 * 0.6 for i in range(3)))
        tone = ml._mix_color(nt, ml._map_range(nt, ml._attr(nt, "mg_edge"), 0.0, 1.0, 0.1, 0.75), scalp, tone)
    nt.links.new(tone, bsdf.inputs["Base Color"])
    ml._bump(nt, bsdf, strands, 0.6, 0.0012)
    return mat


def _rigid(obj, rig, bone="head"):
    """Skin a separate piece wholly to one bone."""
    obj.parent = rig
    g = obj.vertex_groups.new(name=bone)
    g.add(list(range(len(obj.data.vertices))), 1.0, "REPLACE")
    mod = obj.modifiers.new("rig", "ARMATURE")
    mod.object = rig
    obj[helpers.PART_KEY] = obj.name
    obj[helpers.NO_BEVEL_KEY] = True
    return obj


def _tube_hair(name, rig, centre, eye_z, top, mat, kind):
    bm = bmesh.new()
    h = top - eye_z
    back_y = centre[1] + 0.85 * h
    if kind == "bun":
        bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=10, radius=0.42 * h)
        bmesh.ops.translate(bm, verts=bm.verts[:], vec=Vector((0, back_y - 0.1 * h, top - 0.05 * h)))
    else:
        rings, seg = 9, 10
        root = Vector((0, back_y - 0.15 * h, eye_z + 0.55 * h))
        prev = None
        for i in range(rings):
            t = i / (rings - 1)
            r = 0.22 * h * (1 - 0.65 * t) + 0.02 * h
            c = root + Vector((0, 0.35 * h * math.sin(t * 1.2), -1.9 * h * t))
            ring = [bm.verts.new(c + Vector((r * math.cos(a), r * math.sin(a), 0)))
                    for a in np.linspace(0, 2 * math.pi, seg, endpoint=False)]
            if prev:
                for j in range(seg):
                    bm.faces.new((prev[j], prev[(j + 1) % seg], ring[(j + 1) % seg], ring[j]))
            prev = ring
        bm.faces.new(list(reversed(prev)))
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(mat)
    return _rigid(obj, rig)


def _spikes(cap, rig, eye_z, top, mat, count=26, scale=1.0):
    """Anime-style spikes: cones from the upper scalp, pointing out and swept back."""
    me = cap.data
    co = np.array([v.co[:] for v in me.vertices])
    no = np.array([v.normal[:] for v in me.vertices])
    upper = np.where(co[:, 2] > eye_z + 0.35 * (top - eye_z))[0]
    rng = np.random.default_rng(7)
    picks = rng.choice(upper, size=min(count, len(upper)), replace=False)
    bm = bmesh.new()
    h = top - eye_z
    for i in picks:
        base, n = Vector(co[i]), Vector(no[i]).normalized()
        direction = (n + Vector((0, 0.6, 0.25))).normalized()
        length = (0.5 + 0.4 * rng.random()) * h * scale
        r = 0.16 * h * min(scale, 1.3)
        tip = bm.verts.new(base + direction * length)
        side = direction.orthogonal().normalized()
        other = direction.cross(side)
        ring = [bm.verts.new(base - direction * 0.01 + (side * math.cos(a) + other * math.sin(a)) * r)
                for a in np.linspace(0, 2 * math.pi, 6, endpoint=False)]
        for j in range(6):
            bm.faces.new((ring[j], ring[(j + 1) % 6], tip))
    me2 = bpy.data.meshes.new("hair_spikes")
    bm.to_mesh(me2)
    bm.free()
    obj = bpy.data.objects.new("hair_spikes", me2)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(mat)
    return _rigid(obj, rig)


def _eye_radius(made):
    eyes = made["parts"].get("eyes")
    vs = np.asarray(made["vertices"])
    idx = np.array(sorted({v for f in eyes["faces"] for v in f}))
    pts = vs[idx]
    left = pts[pts[:, 0] > 0]
    return float((left[:, 0].max() - left[:, 0].min()) / 2)


def brows(spec, made, m, rig, body_obj):
    """Eyebrows, laid on the skin above each eye and sized from the eye (so a baby's are a baby's):
    a narrow core along the brow's arch with short hairs brushed up and out over it, thick at the
    inner end and thinning outwards, so a brow ends in hair tips and not in a drawn line."""
    from mathutils.bvhtree import BVHTree
    eyes = _eye_centres(made)
    if not eyes or body_obj is None:
        return []
    re = _eye_radius(made)
    thick = 0.5 + float(spec.get("thickness", 0.5))
    arch = float(spec.get("arch", 0.5))
    dg = bpy.context.evaluated_depsgraph_get()
    tree = BVHTree.FromObject(body_obj, dg)
    to_world = body_obj.matrix_world
    bm = bmesh.new()
    n = 12
    rng = np.random.default_rng(5)

    def spot(e, side, t, v):
        """A point of a brow on the skin: t along it (0 the inner end, 1 the outer), v across it in
        brow heights (0 its middle line); with the brow's height and the skin's normal there."""
        x = e[0] + side * (-1.15 + 2.55 * t) * re
        z = e[2] + (1.35 + 0.45 * arch * math.sin(math.pi * min(1.0, t * 1.25)) - 0.35 * t * t) * re
        h = (0.42 * (1 - 0.6 * t) + 0.12) * (0.25 + thick - 0.5) * re  # thickness 0..1 -> fine to bold
        hit, normal, _, _ = tree.ray_cast(Vector((x, e[1] - 0.2, z + v * h)), Vector((0, 1, 0)), 0.4)
        return (hit + normal * 0.0012, h, normal) if hit is not None else None

    for e in eyes:
        side = 1.0 if e[0] > 0 else -1.0
        # the core: a narrow strip along the middle of the brow, pointed at both ends
        upper, lower = [], []
        for i in range(n):
            t = i / (n - 1)
            narrow = 0.62 * math.sin(math.pi * (0.08 + 0.84 * t)) ** 0.6
            up, low = spot(e, side, t, narrow), spot(e, side, t, -narrow)
            if up and low:
                upper.append(bm.verts.new(up[0]))
                lower.append(bm.verts.new(low[0]))
        for i in range(len(upper) - 1):
            face = (lower[i], lower[i + 1], upper[i + 1], upper[i])
            bm.faces.new(face if side > 0 else tuple(reversed(face)))
        # the hairs: short strokes from inside the core up and outwards past its edge, and a thinner
        # row brushed down along the lower edge; the brow's outline is their tips, not a line
        for row, (v0, v1, lean, count) in enumerate(((-0.4, 1.0, 0.08, 34), (0.2, -0.85, 0.06, 22))):
            for k in range(count):
                t = min(0.97, max(0.0, (k + 0.5 * rng.random()) / count * 0.95))
                root, tip = spot(e, side, t, v0), spot(e, side, min(1.0, t + lean * (0.7 + 0.6 * rng.random())),
                                                       v1 * (0.75 + 0.5 * rng.random()) * (1.0 - 0.45 * t))
                if not root or not tip:
                    continue
                along = (tip[0] - root[0])
                if along.length < 1e-6:
                    continue
                wide = along.cross(root[2]).normalized() * (0.16 * root[1] + 0.0006)
                lift = root[2] * 0.0004 * (1 + row)
                tri = (bm.verts.new(root[0] - wide + lift), bm.verts.new(root[0] + wide + lift), bm.verts.new(tip[0] + lift))
                bm.faces.new(tri)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new("brows")
    bm.to_mesh(me)
    bm.free()
    if not me.polygons:
        return []
    obj = bpy.data.objects.new("brows", me)
    bpy.context.scene.collection.objects.link(obj)  # in the body's own space, like every other piece
    obj.data.materials.append(cb._material("brows", spec.get("colour", "#2a1e16"), roughness=0.75))
    for p in me.polygons:
        p.use_smooth = True
    return [_rigid(obj, rig)]


def glasses(spec, made, rig):
    """Glasses: a round or square frame in front of each eye, a bridge and arms back to the ears,
    all on the head bone."""
    eyes = _eye_centres(made)
    if not eyes:
        return []
    bm = bmesh.new()
    r = 0.021 if spec.get("shape", "round") == "round" else 0.022
    sq = spec.get("shape") == "square"
    wire = 0.0013 if spec.get("frame", "thin") == "thin" else 0.0028
    fronts = []
    for e in eyes:
        c = Vector((float(e[0]), float(e[1]) - 0.02, float(e[2])))
        fronts.append(c)
        pts = []
        for a in np.linspace(0, 2 * math.pi, 24, endpoint=False):
            x, z = math.cos(a), math.sin(a)
            if sq:
                k = max(abs(x), abs(z) * 1.25)
                x, z = x / k, z / k * 0.8
            pts.append(c + Vector((x * r, 0, z * r)))
        _ring_tube(bm, pts, wire, closed=True)
    a, b = sorted(fronts, key=lambda p: p.x)
    _ring_tube(bm, [a + Vector((r, 0, 0.004)), b + Vector((-r, 0, 0.004))], wire, closed=False)
    for c in fronts:
        side = 1 if c.x > 0 else -1
        start = c + Vector((side * r, 0, 0.004))
        _ring_tube(bm, [start, start + Vector((side * 0.012, 0.03, 0)), start + Vector((side * 0.014, 0.095, -0.012))],
                   wire, closed=False)
    me = bpy.data.meshes.new("glasses")
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new("glasses", me)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(cb._material("glasses", spec.get("colour", "#1b1b1b"), roughness=0.3))
    for p in me.polygons:
        p.use_smooth = True
    return [_rigid(obj, rig)]


def _ring_tube(bm, pts, radius, closed, seg=6):
    rings = []
    n = len(pts)
    for i, p in enumerate(pts):
        nxt = pts[(i + 1) % n] if (closed or i < n - 1) else p + (p - pts[i - 1])
        prv = pts[i - 1] if (closed or i > 0) else p - (pts[1] - p)
        d = (nxt - prv).normalized()
        s = d.orthogonal().normalized()
        o = d.cross(s)
        rings.append([bm.verts.new(p + (s * math.cos(a) + o * math.sin(a)) * radius)
                      for a in np.linspace(0, 2 * math.pi, seg, endpoint=False)])
    count = n if closed else n - 1
    for i in range(count):
        r1, r2 = rings[i], rings[(i + 1) % n]
        for j in range(seg):
            bm.faces.new((r1[j], r1[(j + 1) % seg], r2[(j + 1) % seg], r2[j]))


# --- hiding the body under clothes ---------------------------------------------------------------

def hide_covered(body_obj, made, m, garments):
    """Remove the body faces every garment hides: a face goes when all its vertices are covered and
    so are all their neighbours (a ring of skin stays under every edge, so nothing opens up)."""
    body = made["parts"]["body"]
    idx = np.array(sorted({v for f in body["faces"] for v in f}))
    covered = np.zeros(len(idx), dtype=bool)
    for spec in garments:
        kind = spec["kind"]
        if kind in ("top", "dress", "onesie"):
            s = {**spec, "hem": "waist"} if kind == "dress" else spec
            c = top_mask(m, idx, s)
            if kind == "onesie":
                c |= bottom_mask(m, idx, spec)
            covered |= c
        elif kind == "bottom":
            covered |= bottom_mask(m, idx, spec)
        elif kind == "shoes":
            covered |= shoe_mask(m, idx, {**spec, "height": float(spec.get("height", 0.0)) - 0.012})
    ok = dict(zip(idx.tolist(), covered.tolist()))
    neighbours = {}
    for f in body["faces"]:
        for v in f:
            neighbours.setdefault(v, set()).update(f)
    inner = {v: ok[v] and all(ok.get(w, False) for w in neighbours[v]) for v in ok}
    # the body object's own vertex order: the sorted used vertices of its faces
    gone = [i for i, f in enumerate(body["faces"]) if all(inner.get(v, False) for v in f)]
    if not gone:
        return 0
    me = body_obj.data
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.faces.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[bm.faces[i] for i in gone if i < len(bm.faces)], context="FACES_ONLY")
    loose = [v for v in bm.verts if not v.link_faces]
    bmesh.ops.delete(bm, geom=loose, context="VERTS")
    bm.to_mesh(me)
    bm.free()
    me.update()
    return len(gone)


# --- drawn styles -------------------------------------------------------------------------------------

OUTLINE_KEY = "mg_outline"


def _outline_material(width):
    """Ink for an outline shell: black where the shell's inside faces the camera (its silhouette),
    see-through elsewhere. Cycles shows back faces, so the see-through part is the shader's job."""
    mat = bpy.data.materials.get("mg_outline_ink")
    if mat is not None:
        return mat
    mat = bpy.data.materials.new("mg_outline_ink")
    mat.use_nodes = True
    mat.use_backface_culling = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    ink = nt.nodes.new("ShaderNodeEmission")
    ink.inputs["Color"].default_value = (0.02, 0.018, 0.02, 1)
    clear = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(geo.outputs["Backfacing"], mix.inputs["Fac"])
    nt.links.new(ink.outputs[0], mix.inputs[1])
    nt.links.new(clear.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    mat.diffuse_color = (0.02, 0.018, 0.02, 1)
    return mat


TOON_LIGHT = (0.35, -0.45, 0.82)  # the cel light's direction (Blender axes), as the viewer's default
# (where a band starts, its share of the colour): flat emission reads darker than lit cloth, so the
# lit band is brighter than the colour itself
TOON_BANDS = ((0.0, 0.8), (0.42, 1.15), (0.62, 1.45))


def _toon(mat):
    """Turn a material into cel bands: its colour in three flat tones by how much each surface faces
    the cel light, as an Emission (so Cycles draws it flat). rig._flatten_emission_materials keeps the
    bands as mg_toon_colors / mg_toon_stops / mg_toon_light in the GLB, which the viewer draws again."""
    bsdf = mat.node_tree.nodes.get("Principled BSDF") if mat.use_nodes else None
    base = list(bsdf.inputs["Base Color"].default_value) if bsdf else list(mat.diffuse_color)
    if "mg_base_color" in mat.keys():  # a stored plain colour (the hair's) would make the exporter skip the bands
        base = list(mat["mg_base_color"])
    for key in ("mg_base_color", "mg_metallic", "mg_roughness"):
        if key in mat.keys():
            del mat[key]
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    dot = nt.nodes.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    dot.inputs[1].default_value = TOON_LIGHT
    span = nt.nodes.new("ShaderNodeMapRange")
    span.inputs["From Min"].default_value = -1.0
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "CONSTANT"
    els = ramp.color_ramp.elements
    while len(els) < len(TOON_BANDS):
        els.new(0.5)
    for el, (pos, share) in zip(els, TOON_BANDS):
        el.position = pos
        el.color = (base[0] * share, base[1] * share, base[2] * share, 1.0)
    glow = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(geo.outputs["Normal"], dot.inputs[0])
    nt.links.new(dot.outputs["Value"], span.inputs["Value"])
    nt.links.new(span.outputs["Result"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], glow.inputs["Color"])
    nt.links.new(glow.outputs["Emission"], out.inputs["Surface"])
    mat.diffuse_color = base[:3] + [1.0]


def toonify(objs, rig, outline=0.004):
    """A drawn look: every material in flat cel bands (_toon), marked with its outline width for the
    viewer; and for Blender's renders an ink outline: a slightly bigger copy of each piece, inside
    out, skinned like it, kept out of the exported files (the viewer and game engines draw outlines
    themselves, without doubling the triangles)."""
    done = set()
    for obj in objs:
        for mat in obj.data.materials:
            if mat is None or mat.name in done:
                continue
            done.add(mat.name)
            _toon(mat)
            mat["mg_outline"] = float(outline)
    if outline <= 0:
        return []
    ink = _outline_material(outline)
    shells = []
    for obj in objs:
        if obj.name.startswith(("eyes", "eyelashes", "brows", "glasses")):
            continue
        shell = obj.copy()
        shell.data = obj.data.copy()
        bpy.context.scene.collection.objects.link(shell)
        for key in (helpers.PART_KEY,):
            if key in shell:
                del shell[key]
        shell[OUTLINE_KEY] = obj.name
        shell.name = obj.name + "_outline"
        # seen by the camera only: as a shadow or a reflection it would darken the character
        for attr in ("visible_shadow", "visible_diffuse", "visible_glossy", "visible_transmission",
                     "visible_volume_scatter"):
            if hasattr(shell, attr):
                setattr(shell, attr, False)
        shell.data.materials.clear()
        shell.data.materials.append(ink)
        me = shell.data
        co = np.empty(len(me.vertices) * 3)
        me.vertices.foreach_get("co", co)
        no = np.empty(len(me.vertices) * 3)
        me.vertices.foreach_get("normal", no)
        me.vertices.foreach_set("co", co + no * outline)
        me.flip_normals()
        me.update()
        shells.append(shell)
    return shells


# --- the whole look ----------------------------------------------------------------------------------

def dress_up(look, made, rig, parts):
    """Put the look on the character built by character_body.build: returns {name: object} of
    every piece made, and how many body faces were hidden."""
    m = Map(made)
    made_parts = {}
    tint_scalp(parts.get("body"), made, m, look)  # before any of the body is hidden: its vertices are still all there
    outfit = [{**GARMENTS[g["type"]], **g} for g in look.get("outfit") or [] if g.get("type") in GARMENTS]
    # made from the skin outwards, so each piece can be kept clear of what is worn under it: trousers,
    # then tops by how far off the skin their layer sits, then shoes
    rank = lambda g: (2 if g["kind"] == "shoes" else 0 if g["kind"] == "bottom" else 1, LAYERS[g["layer"]][0])
    if any(g["kind"] == "shoes" and float(g.get("height", 0)) > 0.08 for g in outfit):
        # over boots, trousers stop above the ankle (their hem rests on the boot's shaft and the shaft
        # shows below it) instead of reaching down onto the shoe
        outfit = [{"drop": -0.03, **g} if g["kind"] == "bottom" else g for g in outfit]
    worn = []
    for g in sorted(outfit, key=rank):
        for obj in garment(g, made, m, rig, g.get("colour", "#777777"), under=tuple(worn)):
            made_parts[obj.name] = obj
            if g["kind"] != "shoes":
                worn.append(obj)
    hidden = hide_covered(parts["body"], made, m, outfit) if outfit else 0
    if look.get("hair"):
        for obj in hair({**look["hair"], "skin": look.get("skin")}, made, m, rig):
            made_parts[obj.name] = obj
    if look.get("brows", {"colour": (look.get("hair") or {}).get("colour", "#2a1e16")}) is not None:
        brow_spec = look.get("brows") or {"colour": (look.get("hair") or {}).get("colour", "#2a1e16")}
        for obj in brows(brow_spec, made, m, rig, parts.get("body")):
            made_parts[obj.name] = obj
    for acc in look.get("accessories") or []:
        if acc.get("type") == "glasses":
            for obj in glasses(acc, made, rig):
                made_parts[obj.name] = obj
    bpy.context.view_layer.update()
    return {"pieces": made_parts, "hidden_faces": hidden}
