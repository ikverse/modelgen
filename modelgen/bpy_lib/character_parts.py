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
          "jacket": (0.018, 0.004), "coat": (0.024, 0.005), "shoes": (0.006, 0.004), "skirt": (0.012, 0.002),
          "plate": (0.028, 0.003)}  # plate: worn over everything (armour, capes, hats, gloves, bags)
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
                 "open_hem": 0.02, "fit": 0.8, "ease": 0.008, "buttons": True, "closed_v": 0.1},
    "turtleneck": {"kind": "top", "layer": "knit", "sleeves": 0.98, "hem": "hip", "neck": "turtle", "fit": 0.6,
                   "ease": 0.006},
    "jacket": {"kind": "top", "layer": "jacket", "sleeves": 0.99, "hem": "hip", "neck": "collar", "open": 0.06,
               "open_hem": 0.025, "fit": 0.9, "ease": 0.014, "collar": 0.05, "lapel": 0.2, "buttons": True,
               "closed_v": 0.17},
    "leather_jacket": {"kind": "top", "layer": "jacket", "sleeves": 0.99, "hem": "belt", "neck": "collar",
                       "open": 0.075, "open_hem": 0.02, "material": "leather", "fit": 0.85, "ease": 0.012,
                       "collar": 0.06, "lapel": 0.26, "zip": True, "belt": True, "epaulettes": True, "biker": True,
                       "closed_v": 0.0},
    # a coat's body ends below the hips; under its hem the tails (the skirt shell, on spring chains) hang
    # free to the knee, their top tucked up inside the body, so the two read as one coat
    "coat": {"kind": "top", "layer": "coat", "sleeves": 0.99, "hem": "hip", "neck": "collar", "tails": "knee",
             "fit": 0.95, "ease": 0.018, "collar": 0.07, "lapel": 0.2, "open": 0.07, "open_hem": 0.03,
             "buttons": True, "closed_v": 0.14, "pockets": True, "material": "wool"},
    "pants": {"kind": "bottom", "layer": "pants", "length": 0.98, "fit": 0.8, "ease": 0.028, "loops": True},
    "jeans": {"kind": "bottom", "layer": "pants", "length": 0.98, "material": "denim", "fit": 0.7, "ease": 0.022,
              "loops": True},
    "chinos": {"kind": "bottom", "layer": "pants", "length": 0.98, "fit": 0.8, "ease": 0.024, "loops": True},
    "shorts": {"kind": "bottom", "layer": "pants", "length": 0.42, "fit": 0.8, "ease": 0.02, "loops": True},
    "leggings": {"kind": "bottom", "layer": "under", "length": 0.99, "fit": 0.0},
    "skirt": {"kind": "skirt", "layer": "skirt", "length": "knee"},
    # a dress: a fitted bodice to the waist, its skirt flaring from the hips
    "dress": {"kind": "dress", "layer": "shirt", "sleeves": 0.3, "neck": "scoop", "length": "knee", "fit": 0.12,
              "ease": 0.01, "flare": 0.45},
    # a baby's onesie: soft jersey close to the body, one piece from the neck over the feet
    "onesie": {"kind": "onesie", "layer": "shirt", "sleeves": 0.98, "length": 0.99, "neck": "crew", "fit": 0.25,
               "ease": 0.006, "feet": True, "seams": False, "drop": 0.0},
    # shoes: `height` is the collar above the ankle bone, `sole` the sole's thickness under the toes,
    # `heel` what the heel adds, `toe` the height of the toe box; `sole_kind` is one of SOLES and
    # `toe_shape` one of TOE_SHAPES; `throat` is how far in front of the ankle the opening ends
    "sneakers": {"kind": "shoes", "layer": "shoes", "height": 0.018, "sole": 0.024, "heel": 0.0, "toe": 0.044,
                 "laces": True, "material": "canvas", "toe_shape": "round", "sole_kind": "cup", "cap": True,
                 "panel": True},
    "high_tops": {"kind": "shoes", "layer": "shoes", "height": 0.075, "sole": 0.024, "heel": 0.0, "toe": 0.044,
                  "laces": True, "material": "canvas", "toe_shape": "round", "sole_kind": "cup", "cap": True,
                  "shaft": 0.006},
    "runners": {"kind": "shoes", "layer": "shoes", "height": 0.006, "sole": 0.022, "heel": 0.014, "toe": 0.042,
                "laces": True, "material": "canvas", "toe_shape": "almond", "sole_kind": "wedge", "panel": True},
    "shoes": {"kind": "shoes", "layer": "shoes", "height": 0.0, "sole": 0.009, "heel": 0.018, "toe": 0.036,
              "laces": True, "toe_shape": "almond", "sole_kind": "heeled"},
    "oxfords": {"kind": "shoes", "layer": "shoes", "height": 0.0, "sole": 0.009, "heel": 0.02, "toe": 0.035,
                "laces": True, "toe_shape": "almond", "sole_kind": "heeled", "cap": True},
    "loafers": {"kind": "shoes", "layer": "shoes", "height": -0.018, "sole": 0.008, "heel": 0.016, "toe": 0.034,
                "toe_shape": "round", "sole_kind": "heeled", "strap": True, "throat": 0.07},
    "flats": {"kind": "shoes", "layer": "shoes", "height": -0.03, "sole": 0.006, "heel": 0.004, "toe": 0.03,
              "toe_shape": "round", "sole_kind": "flat", "throat": 0.085},
    # ankle boots: the shaft ends about 9 cm above the ankle bone; a blunt round toe, a thick sole
    # and a heel; a pull tab at the back of the shaft
    "boots": {"kind": "shoes", "layer": "shoes", "height": 0.09, "sole": 0.026, "heel": 0.012, "toe": 0.054,
              "laces": True, "shaft": 0.01, "toe_shape": "round", "sole_kind": "lug", "tab": True, "backstay": True},
    "work_boots": {"kind": "shoes", "layer": "shoes", "height": 0.13, "sole": 0.03, "heel": 0.014, "toe": 0.058,
                   "laces": True, "shaft": 0.012, "toe_shape": "round", "sole_kind": "lug", "cap": True, "tab": True,
                   "backstay": True, "collar": True},
    "chelsea_boots": {"kind": "shoes", "layer": "shoes", "height": 0.09, "sole": 0.01, "heel": 0.02, "toe": 0.04,
                      "shaft": 0.007, "toe_shape": "almond", "sole_kind": "heeled", "gore": True, "tab": True},
    "tall_boots": {"kind": "shoes", "layer": "shoes", "height": 0.3, "sole": 0.01, "heel": 0.024, "toe": 0.04,
                   "shaft": 0.007, "toe_shape": "almond", "sole_kind": "heeled"},
    # a padded tunic, thigh-length: what is worn under armour
    "tunic": {"kind": "top", "layer": "knit", "sleeves": 0.97, "hem": "thigh", "neck": "crew", "fit": 0.85,
              "ease": 0.012, "material": "wool"},
    # a uniform's jacket: done up to a low stand collar, buttons down the front, flap pockets, a belt
    # round it and a board on each shoulder
    "uniform_jacket": {"kind": "top", "layer": "jacket", "sleeves": 0.99, "hem": "hip", "neck": "collar",
                       "open": 0.06, "open_hem": 0.02, "fit": 0.85, "ease": 0.012, "collar": 0.03, "lapel": 0.0,
                       "buttons": True, "closed_v": 0.0, "pockets": True, "material": "wool", "belt": True,
                       "epaulettes": True},
    # a robe: one piece from the shoulders to the ankle, its body loose, its sleeves wide at the wrist,
    # its skirt (the skirt shell, on spring chains) flaring from the hips
    "robe": {"kind": "dress", "layer": "knit", "sleeves": 0.98, "neck": "crew", "length": "long", "fit": 0.9,
             "ease": 0.045, "flare": 0.6, "material": "wool", "belt": True},
    # worn over the clothes (made by gear(); each plate of armour follows one bone)
    "cuirass": {"kind": "cuirass", "layer": "plate"}, "pauldrons": {"kind": "pauldrons", "layer": "plate"}, "gauntlets": {"kind": "hands", "layer": "plate"},
    "greaves": {"kind": "greaves", "layer": "plate"}, "gloves": {"kind": "hands", "layer": "plate"}, "cape": {"kind": "back", "layer": "plate"},
    "cap": {"kind": "head", "layer": "plate"}, "beanie": {"kind": "head", "layer": "plate"}, "brimmed_hat": {"kind": "head", "layer": "plate"},
    "pointed_hat": {"kind": "head", "layer": "plate"}, "helmet": {"kind": "head", "layer": "plate"}, "backpack": {"kind": "bag", "layer": "plate"},
    "satchel": {"kind": "bag", "layer": "plate"},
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
                    "belt": self.belt - 0.03, "tucked": self.belt - 0.035, "long": self.hip_joint - 0.075}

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


def front_line(m, spec, z):
    """An outer top's front at a height z: (where its middle is across the body, half the width of
    its opening there). Open: a V from the hem; half: done up to mid-chest, a narrow V above; closed:
    done up to `closed_v` below the neckline (a coat or a blazer shows its lapels; a zipped jacket
    none). A biker's front runs on a slant: from a little to one side at the hem across the chest to
    below the far collar point."""
    z = np.asarray(z, dtype=float)
    wide = float(spec.get("open", 0) or 0)
    hem = m.hem.get(spec.get("hem", "hip"), m.hem["hip"])
    top = m.neck - 0.04
    centre = np.zeros_like(z)
    if spec.get("slant"):
        t = np.clip((z - hem) / max(top - hem, 1e-6), 0.0, 1.0)
        centre = 0.035 + (-0.085 - 0.035) * t
    closure = spec.get("closure", "open")
    if closure == "open":
        return centre, _open_width(m, spec, z)
    start = done_up(m, spec)
    width = 0.004 + (wide - 0.004) * _step(z, start, max(top - 0.02, start + 0.02))
    return centre, np.where(z >= start, width, 0.0)


def done_up(m, spec):
    """The height an outer top is done up to (its hem when open)."""
    closure = spec.get("closure", "open")
    if closure == "open":
        return m.hem.get(spec.get("hem", "hip"), m.hem["hip"]) - 1.0
    if closure == "half":
        return m.neck - 0.45 * (m.neck - m.waist)
    return _neckline(m, spec, True) - float(spec.get("closed_v", 0.0) or 0.0)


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
    if open_w > 0:  # an open front: a strip down its line is left out (one column of faces wide at
        # least; _close_front then brings its edges to the width asked for at each height)
        centre, _ = front_line(m, spec, v[:, 2])
        keep &= ~(front & (np.abs(v[:, 0] - centre) < min(open_w, 0.02)) & (v[:, 2] < m.neck - 0.02)
                  & (v[:, 2] >= done_up(m, spec) - 0.01))
    return keep


def bottom_mask(m, idx, spec):
    """Vertices trousers or shorts cover: the hips below the belt, each leg down to its length."""
    g = m.group(idx)
    v = m.v[idx]
    hips = (g == "torso") & (v[:, 2] <= m.belt)
    leg = (g == "leg") & (m.along[idx] <= float(spec.get("length", 0.98)))
    if spec.get("feet"):  # a onesie with feet: the whole leg and over the feet, no ring of skin at the ankle
        leg = (g == "leg") | (g == "foot")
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
    if not spec.get("zip") or not spec.get("open") or spec.get("closure", "open") == "closed" and \
            not spec.get("closed_v"):
        return False
    line = _neckline(m, spec, True)
    front_y = float(m.bones["spine_03"][0][1])
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    edge_layer = bm.verts.layers.float.get(EDGE)
    lo = min(v.co.z for v in bm.verts) + 0.006
    mid = lambda z: float(front_line(m, spec, z)[0])
    rim = [e for e in bm.edges if e.is_boundary and all(
        v.co.y < front_y and abs(v.co.x - mid(v.co.z)) < float(spec["open"]) + 0.05 and lo < v.co.z < line - 0.06
        for v in e.verts) and abs(e.verts[0].co.z - e.verts[1].co.z) > abs(e.verts[0].co.x - e.verts[1].co.x)]
    if len(rim) < 4:
        bm.free()
        return False
    made = bmesh.ops.extrude_edge_only(bm, edges=rim)["geom"]
    for v in (g for g in made if isinstance(g, bmesh.types.BMVert)):
        v.co.x -= math.copysign(0.007, v.co.x - mid(v.co.z))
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
    mid_x, _ = front_line(m, spec, co[:, 2])
    x = co[:, 0] - mid_x
    front = (region == 0) | (region >= 3)
    front &= (co[:, 1] < front_y) & (co[:, 2] < line - 0.02) & (np.abs(x) < 0.14)
    front &= co[:, 2] >= done_up(m, spec) - 0.02
    if front.sum() < 10:
        return
    lo, hi = float(co[front, 2].min()), float(co[front, 2].max())
    bins = max(2, int((hi - lo) / 0.02))
    for sign in (1.0, -1.0):
        side = front & (x * sign > 0)
        idx = np.where(side)[0]
        if len(idx) < 5:
            continue
        which = np.minimum(((co[idx, 2] - lo) / max(hi - lo, 1e-6) * bins).astype(int), bins - 1)
        edge = np.full(bins, np.nan)
        for b in range(bins):
            mine = np.abs(x[idx[which == b]])
            if len(mine):
                edge[b] = mine.min()
        edge = _soft(_fill(edge), 1)
        centre = lo + (np.arange(bins) + 0.5) / bins * (hi - lo)
        at = np.interp(co[idx, 2], centre, edge)
        want = front_line(m, spec, co[idx, 2])[1]
        ax = np.abs(x[idx])
        # the strip of cloth from the edge to 9 cm beside it is stretched evenly, so the edge lands on
        # the line asked for and stays a straight line
        inside = np.clip(ax - at, 0.0, 0.09)
        new = want + inside * (at + 0.09 - want) / 0.09
        co[idx, 0] = mid_x[idx] + sign * np.where((ax <= at + 0.09) & (at > want), new, ax)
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
            gap = float(spec.get("open_hem", 0.0)) + 0.004 if spec.get("closure", "open") == "open" else -1.0
            if found is None or (abs(found[0].x - float(front_line(m, spec, z)[0])) < gap and found[0].y < cy):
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
    # the cuff zips: up the back of each forearm from the cuff (a biker's only: a uniform has none)
    end = float(spec.get("sleeves", 0.99))
    for code in ((1, 2) if spec.get("biker") else ()):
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
    for sign in ((1.0, -1.0) if spec.get("biker") else ()):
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


def _fastening(obj, m, spec, second=1):
    """What holds a done-up front shut, laid on the cloth along its front line from the hem to where
    it is done up: a zip (a strip of teeth, the piece's second material) or buttons (the edge of the
    overlapping front, and a button every 9 cm or so). And a coat's flap pockets. Returns whether it
    used the second material."""
    from mathutils.bvhtree import BVHTree
    from mathutils.kdtree import KDTree
    closure = spec.get("closure", "open")
    pockets = bool(spec.get("pockets"))
    if closure == "open" and not pockets:
        return False
    me = obj.data
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.verts.ensure_lookup_table()
    first = list(bm.verts)
    if not first:
        bm.free()
        return False
    tree = BVHTree.FromBMesh(bm)
    kd = KDTree(len(first))
    for i, v in enumerate(first):
        kd.insert(v.co, i)
    kd.balance()
    like = lambda p: first[kd.find(p)[1]]
    co = _coords(me)
    region = _get(me, REGION, "i")
    body = (region == 0) | (region >= 3)
    if not body.any():
        bm.free()
        return False
    front_y = float(co[body, 1].min()) - 0.2
    bottom = float(co[body, 2].min()) + 0.012

    def onto(x, z):
        hit, n, _, _ = tree.ray_cast(Vector((x, front_y, z)), Vector((0, 1, 0)), 0.6)
        if hit is None:
            return None
        return hit, (n if n.y < 0 else -n)

    used = False
    if closure != "open":
        top = done_up(m, spec)
        zs = list(np.arange(bottom, top, 0.02)) + [top]
        if spec.get("zip"):
            pts, nrm = [], []
            for z in zs:
                found = onto(float(front_line(m, spec, z)[0]), z)
                if found:
                    pts.append(found[0])
                    nrm.append(found[1])
            if len(pts) >= 3:
                _bar(bm, pts, nrm, 0.009, 0.0025, second, like)
                used = True
        elif spec.get("buttons"):
            pts, nrm = [], []
            for z in zs:  # the edge of the front that laps over: a fold of cloth 1 cm beside the middle
                found = onto(float(front_line(m, spec, z)[0]) + 0.012, z)
                if found:
                    pts.append(found[0])
                    nrm.append(found[1])
            if len(pts) >= 3:
                _bar(bm, pts, nrm, 0.006, 0.0025, 0, like)
            count = max(2, int((top - bottom) / 0.09))
            for k in range(count):
                z = top - 0.02 - k * (top - bottom - 0.05) / max(count - 1, 1)
                found = onto(float(front_line(m, spec, z)[0]), z)
                if found:
                    p, n = found
                    _disc(bm, p, n, 0.009 if spec.get("layer") == "coat" else 0.007, 0.003, second, like)
                    used = True
    if pockets:  # a flap over each pocket, low on the front, either side
        for sign in (1.0, -1.0):
            z = m.hip_joint + 0.02
            pts, nrm = [], []
            for t in np.linspace(0.0, 1.0, 5):
                found = onto(sign * (0.07 + 0.09 * t), z)
                if found:
                    pts.append(found[0])
                    nrm.append(found[1])
            if len(pts) >= 3:
                _bar(bm, pts, nrm, 0.045, 0.004, 0, like)
    bm.to_mesh(me)
    bm.free()
    me.update()
    return used


def _disc(bm, p, n, radius, thick, mat, like, seg=8):
    """A button: a short round disc lying on the surface at p (n its outward normal)."""
    n = n.normalized()
    a = n.orthogonal().normalized()
    b = n.cross(a)
    src = like(p)
    lo = [bm.verts.new(p + n * 0.0005 + (a * math.cos(t) + b * math.sin(t)) * radius, src)
          for t in np.linspace(0, 2 * math.pi, seg, endpoint=False)]
    hi = [bm.verts.new(p + n * thick + (a * math.cos(t) + b * math.sin(t)) * radius * 0.85, src)
          for t in np.linspace(0, 2 * math.pi, seg, endpoint=False)]
    faces = [bm.faces.new((lo[i], lo[(i + 1) % seg], hi[(i + 1) % seg], hi[i])) for i in range(seg)]
    faces.append(bm.faces.new(hi))
    for f in faces:
        f.material_index = mat
        f.smooth = False


def _meet_hem(obj, outer, m, reach=0.14, bins=36):
    """Widen the top of a hanging piece to the hem of the piece above it, round every side, fading
    to its own shape `reach` metres below that hem: the coat's tails carry on from its body."""
    oc = _coords(outer.data)
    hem = float(oc[:, 2].min())
    cy = float(m.bones["pelvis"][0][1])
    ring = oc[oc[:, 2] < hem + 0.025]
    if len(ring) < bins:
        return
    ang = ((np.arctan2(ring[:, 1] - cy, ring[:, 0]) + math.pi) / (2 * math.pi) * bins).astype(int) % bins
    wide = np.full(bins, np.nan)
    for b in range(bins):
        if (ang == b).any():
            wide[b] = np.hypot(ring[ang == b, 0], ring[ang == b, 1] - cy).max()
    ok = ~np.isnan(wide)
    idx = np.where(ok)[0]
    wide = np.interp(np.arange(bins), np.concatenate([idx - bins, idx, idx + bins]), np.tile(wide[ok], 3))
    me = obj.data
    co = _coords(me)
    a = np.arctan2(co[:, 1] - cy, co[:, 0])
    r = np.maximum(np.hypot(co[:, 0], co[:, 1] - cy), 1e-6)
    target = np.interp((a + math.pi) / (2 * math.pi) * bins - 0.5, np.arange(-1, bins + 1),
                       np.concatenate([[wide[-1]], wide, [wide[0]]])) + 0.002
    w = _step(co[:, 2], hem - reach, hem - 0.005)
    new = np.where(r < target, r + w * (target - r), r)
    co[:, 0] *= new / r
    co[:, 1] = cy + (co[:, 1] - cy) * new / r
    me.vertices.foreach_set("co", co.ravel())
    me.update()


def _inside(obj, outer, gap=0.004, blend=0.06):
    """Bring the top of a hanging piece inside the piece over it: every vertex outside the outer
    piece (or nearer than gap to it) is moved in under it, fully above the outer piece's hem and
    less and less over `blend` metres below it, so the two read as one."""
    from mathutils.bvhtree import BVHTree
    dg = bpy.context.evaluated_depsgraph_get()
    tree = BVHTree.FromObject(outer, dg)
    hem = min(v.co.z for v in outer.data.vertices)
    me = obj.data
    for v in me.vertices:
        w = float(_step(np.array([v.co.z]), hem - blend, hem + 0.01)[0])
        if w <= 0:
            continue
        loc, nrm, _, _ = tree.find_nearest(v.co, 0.1)
        if loc is None:
            continue
        out = (v.co - loc).dot(nrm)
        if out > -gap:
            v.co = v.co - nrm * (out + gap) * w
    me.update()


def _under_from(obj, outer, below, gap=0.005):
    """Move every vertex of a piece below the height `below` that is outside the piece over it (or
    nearer than gap to it) in under it."""
    from mathutils.bvhtree import BVHTree
    dg = bpy.context.evaluated_depsgraph_get()
    tree = BVHTree.FromObject(outer, dg)
    me = obj.data
    moved = False
    for v in me.vertices:
        if v.co.z > below:
            continue
        loc, nrm, _, _ = tree.find_nearest(v.co, 0.06)
        if loc is None:
            continue
        out = (v.co - loc).dot(nrm)
        if out > -gap:
            v.co = v.co - nrm * (out + gap)
            moved = True
    if moved:
        me.update()
        if REST in me.attributes:  # the piece's rest shape (for its springs) follows
            _put(me, REST, _coords(me), "v")


def _tuck(obj, m, spec, co0):
    """A top tucked into the trousers: below the waistband it lies on the skin (where it was before
    it was given its cut), so the trousers close over it; above, a little loose cloth gathers."""
    me = obj.data
    co = _coords(me)
    region = _get(me, REGION, "i")
    body = (region == 0) | (region >= 3)
    w = (1.0 - _step(co[:, 2], m.belt - 0.005, m.belt + 0.06)) * body
    co = co * (1 - w[:, None]) + co0 * w[:, None]
    me.vertices.foreach_set("co", co.ravel())
    me.update()


PENDING_THICK = "mg_pending_thick"  # a plate's thickness, given after it is thinned to its share (_to_share)


def _thicken_later(obj, thickness):
    """A plate, a glove or a helmet: its thickness waits until it is thinned (_to_share), so the
    thinning works on one surface. Thinning a shell after it has its thickness collapses its two
    sides into each other: the torn fingers and crumpled plate edges."""
    if thickness > 0:
        obj[PENDING_THICK] = float(thickness)


def settle_thickness(obj):
    """Give a plate the thickness it is still waiting for (one never thinned)."""
    t = obj.get(PENDING_THICK)
    if t:
        del obj[PENDING_THICK]
        _thicken(obj, float(t))


def surface_share(share):
    """How many triangles a plate's one surface may keep so that, given its thickness (two sides
    and a rim round its edge), it comes to its share."""
    return max(40, int(share * 0.48))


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
        before_cut = _coords(obj.data)
        drape(obj, m, spec)
        if spec.get("hem") == "tucked":
            _tuck(obj, m, spec, before_cut)
        _close_front(obj, m, spec)
        _clear(obj, under)
        _folds(obj, m, spec)
        _collar(obj, m, spec)
        zipped = _zip(obj, m, spec)
        _thicken(obj, thick)
        if spec.get("loops"):
            _belt_loops(obj, m)
        if spec.get("biker") or spec.get("epaulettes"):
            _biker(obj, m, spec)
        fastened = _fastening(obj, m, spec) if spec.get("kind") == "top" else False
        if spec.get("feet"):  # footed: the soles stand on the floor, not under it
            co = _coords(obj.data)
            co[:, 2] = np.maximum(co[:, 2], 0.0)
            obj.data.vertices.foreach_set("co", co.ravel())
            obj.data.update()
        _put(obj.data, REST, _coords(obj.data), "v")
        obj.data.materials.append(cloth_material(name, colour, kind, spec, m))
        if zipped or (fastened and spec.get("zip")):
            from . import materials
            obj.data.materials.append(materials.brushed_metal((0.72, 0.72, 0.74), 0.32, 900.0, "Z", name=f"{name}_zip"))
        elif fastened:
            obj.data.materials.append(cb._material(f"{name}_buttons", "#2a2420", roughness=0.35, specular=0.5))
    else:
        obj.data.materials.append(_material(name, colour, kind))
    for p in obj.data.polygons:
        p.use_smooth = True
    return obj


def cloth_material(name, colour, kind, spec, m):
    """The cloth of one garment (materials.cloth), with what is stitched on it: a waistband, a fly
    and back pockets on trousers. Mail (a tunic or trousers of chainmail) is steel rings instead."""
    from . import materials
    if kind == "mail":
        return materials.mail(_rgb(colour), name=name)
    marks = []
    if spec.get("kind") == "bottom" and spec.get("layer") != "under":
        band = m.belt - 0.038
        seat = (m.belt + m.crotch) / 2 + 0.02
        y_mid = float(m.bones["pelvis"][0][1])
        # the topstitching real trousers have, each a double row: the waistband's lower edge, the
        # fly, the back pockets and, on jeans, the yoke above them
        fly_h = band - m.crotch - 0.03
        marks = [{"line": "z", "z": band}, {"line": "z", "z": band - 0.006},
                 {"line": "x", "x": 0.014, "z": (band + m.crotch + 0.03) / 2, "h": fly_h, "back": False, "y": y_mid},
                 {"line": "x", "x": 0.02, "z": (band + m.crotch + 0.03) / 2, "h": fly_h, "back": False, "y": y_mid},
                 {"x": 0.088, "z": seat, "w": 0.125, "h": 0.135, "back": True, "y": y_mid + 0.02},
                 {"x": 0.088, "z": seat, "w": 0.113, "h": 0.123, "back": True, "y": y_mid + 0.02}]
        if kind == "denim":
            marks += [{"line": "z", "z": seat + 0.09, "back": True, "y": y_mid},
                      {"line": "z", "z": seat + 0.084, "back": True, "y": y_mid}]
    rgb = tuple(int(colour.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4))
    mat = materials.cloth(rgb, kind, marks=marks, name=name, seams=spec.get("seams", True),
                          fold_depth=0.004 if spec.get("layer") in ("shirt", "under") else 0.007)
    return mat


def _subset(faces, uvs, chosen):
    return [faces[i] for i in chosen], [uvs[i] for i in chosen]


def _stretch_skirt(obj, m, length, flare=0.18):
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
    flare = 1.0 + flare * t * max(0.0, (top - hem) / max(top - low, 1e-6) - 1.0)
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
        _stretch_skirt(obj, m, length, flare=float(spec.get("flare", 0.18)))
        if spec.get("tails") and out:  # the tails go on from the body's hem as wide as it, their top tucked
            _meet_hem(obj, out[0], m)     # up inside it: one coat, no step
            _inside(obj, out[0], gap=0.004)
            # what is worn under the coat stays under it where the tails begin: a sweater's hem at the
            # hip would otherwise lie over the tails' top, a band of it showing round the coat's waist
            body_hem = float(_coords(out[0].data)[:, 2].min())
            for inner in under:
                if inner.name.split(".")[0] not in GARMENTS or GARMENTS[inner.name.split(".")[0]]["kind"] != "top":
                    continue
                _under_from(inner, obj, body_hem + 0.03)
        out.append(obj)
    if kind == "shoes":
        out.append(shoes(spec, made, m, rig, colour))
    return out


# --- shoes ------------------------------------------------------------------------------------
#
# A shoe is built round the foot the way a real one is made, in its parts:
#   the last    the foot's width and height along its length (slices from heel to toe), closed by a
#               rounded heel and a toe of the shoe's shape (round, almond, square, pointed), its tip
#               towards the big toe, lifted a little off the floor (the toe spring)
#   the upper   a skin over the last from one edge of the sole over the top to the other, open where
#               the foot goes in: a collar with a turned-in rim, higher at the heel and at the tongue
#   the panels  raised pieces sewn on it, in their own colour: a toe cap, the lace stays, a heel
#               counter, a side panel, a loafer's strap, a chelsea boot's elastic
#   the sole    its own outline a welt wider than the upper: an outsole and over it a midsole, by kind
#               (SOLES): a sneaker's flat cup with a toe bumper, a runner's wedge, a leather sole with a
#               stacked heel, a boot's lug sole, a flat's thin one
#   the laces   round cord from eyelet to eyelet across the tongue, tied in a bow
#   the shaft   a boot's leg, round the shin from inside the upper to its collar
# All plain shapes of the kind: nothing of any one maker's.

TOE_SHAPES = {  # how far past the toes the tip is, the length the outline closes over, how blunt, the
    # tip's shift to the big toe (of the half width)
    "round": (0.012, 0.05, 2.3, 0.14), "almond": (0.02, 0.075, 1.75, 0.22),
    "square": (0.012, 0.032, 3.6, 0.05), "pointed": (0.034, 0.1, 1.35, 0.26)}
SOLES = {  # the welt (how much wider than the upper), the outsole's share of the wall, the toe bumper,
    # the toe spring
    "cup": (0.004, 0.3, 0.012, 0.006), "wedge": (0.006, 0.28, 0.006, 0.012), "heeled": (0.004, 1.0, 0.0, 0.005),
    "lug": (0.006, 0.55, 0.0, 0.006), "flat": (0.002, 1.0, 0.0, 0.003)}
SOLE_COLOUR = {"sneakers": "#ece9e2", "high_tops": "#ece9e2", "runners": "#f1efe9", "flats": "#2a2622"}
SHOE_CLOTH = {"leather": "leather", "suede": "wool", "canvas": "canvas", "patent": "silk"}
SHOE_K = 13  # points of an upper's cross-section, from one edge of the sole over the top to the other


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


def _shoe_last(m, skin, side, spec):
    """The last of one shoe: stations along the foot (close together round the heel and the toe) and
    at each the middle, the half width, the top, the sole's top and its underside."""
    origin, f, across, u_ball = _foot_frame(m, side)
    med = 1.0 if -origin[0] * across[0] > 0 else -1.0  # which way across the big toe is
    boot = float(spec.get("height", 0.0)) > 0.05
    collar = m.ankle + 0.035 if boot else shoe_top(m, spec)  # a boot's upper ends inside its shaft
    mine = skin & np.isin(m.main, [f"foot_{side}", f"ball_{side}", f"calf_{side}"]) & (m.v[:, 2] <= collar + 0.01)
    p = m.v[mine] - origin
    u, w, z = p @ f, p @ across, p[:, 2]
    past, reach, blunt, shift = TOE_SHAPES.get(spec.get("toe_shape"), TOE_SHAPES["round"])
    u0, u1 = float(u.min()) - 0.007, float(u.max()) + past
    r_heel = 0.034
    t_toe_at = np.array([0.3, 0.55, 0.75, 0.89, 0.965, 0.995])
    us = np.concatenate([u0 + r_heel * (1 - np.cos(np.radians([10.0, 28.0, 50.0, 72.0]))),
                         np.linspace(u0 + r_heel, u1 - reach, 11), u1 - reach * (1 - t_toe_at)])
    n = len(us)
    lo, hi, top = (np.full(n, np.nan) for _ in range(3))
    for j, uj in enumerate(us):
        near = np.abs(u - uj) < 0.008
        if near.sum() >= 3:
            lo[j], hi[j], top[j] = w[near].min(), w[near].max(), z[near].max()
    ease = 0.007 if boot else 0.005
    lo, hi, top = _soft(_fill(lo), 1) - ease, _soft(_fill(hi), 1) + ease, _soft(_fill(top), 1) + 0.006
    mid, width = (lo + hi) / 2, (hi - lo) / 2
    # in front of the ball the foot narrows to its toes; the shoe keeps the ball's width and closes
    # in its own shape
    at_ball = int(np.argmin(np.abs(us - u_ball)))
    wide = float(width[max(0, at_ball - 2):at_ball + 2].max())
    fore = us > us[at_ball]
    width[fore] = np.maximum(width[fore], wide * 0.97)
    mid[fore] = mid[at_ball]
    t_toe = np.clip((us - (u1 - reach)) / reach, 0.0, 1.0)
    t_heel = np.clip(((u0 + r_heel) - us) / r_heel, 0.0, 1.0)
    width = width * np.sqrt(np.maximum(1 - t_toe ** blunt, 0.0)) * np.sqrt(1 - t_heel ** 2)
    mid = mid + med * wide * shift * t_toe ** 1.5
    # the sole: its top (what the upper stands on) and its underside, by kind
    kind = spec.get("sole_kind", "cup")
    sole, heel = float(spec.get("sole", 0.012)), float(spec.get("heel", 0.0))
    heel_end = u0 + 0.27 * (u_ball - u0)
    arch = _step(us, heel_end - 0.003, heel_end + 0.003) * (1 - _step(us, heel_end + 0.012, u_ball - 0.008))
    if kind == "heeled":   # a thin sole pitched up on a heel block; lifted off the floor under the arch
        sole_top = sole + heel * (1 - _step(us, heel_end, u_ball))
        under = (sole_top - sole) * _step(us, heel_end - 0.003, heel_end + 0.003)
    elif kind == "lug":    # a thick flat sole, cut away under the arch in front of its heel
        sole_top, under = np.full(n, sole), heel * arch
    elif kind == "wedge":  # thicker under the heel than under the toes, its back end rounded up
        sole_top = sole + heel * (1 - _step(us, heel_end, u_ball))
        under = 0.008 * t_heel ** 2
    else:
        sole_top, under = np.full(n, sole), 0.002 * t_heel
    spring = SOLES.get(kind, SOLES["cup"])[3] * _step(us, u_ball, u1) ** 1.5  # the toe lifts off the floor
    sole_top, under = sole_top + spring, under + spring
    # the top: the foot's own, room over the toes, falling to the tip
    box = max(float(spec.get("toe", 0.04)), sole + 0.022)
    room = _step(us, u_ball - 0.02, u_ball + 0.02)
    top = np.maximum(top, box * room + top * (1 - room))
    top = np.minimum(top, collar + (0.014 if boot else 0.01))
    top = sole_top + np.maximum(top - sole_top, 0.018) * (0.4 + 0.6 * np.sqrt(np.maximum(1 - t_toe ** 2.5, 0.0)))
    top = top * (1 - 0.12 * t_heel ** 2)
    return {"origin": origin, "f": f, "across": across, "u_ball": u_ball, "us": us, "mid": mid, "width": width,
            "top": top, "sole_top": sole_top, "under": under, "collar": collar, "u0": u0, "u1": u1, "reach": reach,
            "t_toe": t_toe, "t_heel": t_heel, "med": med, "heel_end": heel_end, "boot": boot}


def _section(sl, uu):
    """The last at any point along the foot: (middle, half width, sole top, top)."""
    return tuple(float(np.interp(uu, sl["us"], sl[k])) for k in ("mid", "width", "sole_top", "top"))


def _on_upper(sl, uu, phi, off=0.0, top=None):
    """A point of the upper: at uu along the foot, phi round its cross-section (0 at one edge of the
    sole, pi / 2 on top, pi at the other edge), `off` out from the surface. (u, w, z)."""
    mid, a, zb, zt = _section(sl, uu)
    zt = zt if top is None else top
    c, s = math.cos(phi), math.sin(phi)
    w = a * math.copysign(abs(c) ** 0.6, c)
    z = (zt - zb) * abs(s) ** 0.8
    if off:
        ln = math.hypot(w, z - (zt - zb) * 0.35) or 1.0
        w, z = w + off * w / ln, z + off * (z - (zt - zb) * 0.35) / ln
    return (uu, mid - w, zb + z)


def _collar_at(sl, m, spec, uu):
    """The height of the opening's edge where the foot goes in (None in front of the throat and
    behind the heel, where the upper is closed over): one smooth line, higher at the heel and
    towards the tongue, lowest under the ankle bone. A boot's shaft grows from this edge."""
    ua, ub = sl["u0"] + 0.016, float(spec.get("throat", 0.05))
    if not ua <= uu <= ub:
        return None
    if sl["boot"]:
        return m.ankle + 0.02
    s = (uu - ua) / (ub - ua)
    return shoe_top(m, spec) + 0.006 * (1 - float(_step(np.array([s]), 0.0, 0.35)[0])) \
        + 0.008 * float(_step(np.array([s]), 0.65, 1.0)[0]) - 0.004 * math.sin(math.pi * s)


def _to_world(sl, p):
    return Vector(sl["origin"] + sl["f"] * p[0] + sl["across"] * p[1] + np.array([0.0, 0.0, p[2]]))


def _box(bm, a, b, up, width, thick, mat):
    """A thin bar from a to b (a pull tab)."""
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


def _cord(bm, pts, radius, mat, seg=4):
    """A round cord through these points (a lace). Returns [(vertex, index of its point)]."""
    rings, out = [], []
    for i, p in enumerate(pts):
        d = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized()
        s = d.orthogonal().normalized()
        o = d.cross(s)
        ring = [bm.verts.new(p + (s * math.cos(a) + o * math.sin(a)) * radius)
                for a in np.linspace(0, 2 * math.pi, seg, endpoint=False)]
        rings.append(ring)
        out += [(v, i) for v in ring]
    for r1, r2 in zip(rings[:-1], rings[1:]):
        for j in range(seg):
            bm.faces.new((r1[j], r1[(j + 1) % seg], r2[(j + 1) % seg], r2[j])).material_index = mat
    return out


def _shoe_mesh(bm, m, skin, side, spec):
    """One shoe into bm: the upper (material 0), the outsole (1), the laces (2), the panels (3), the
    midsole (4). Returns {vertex: (u along the foot, height)} for the skin weights, and the last."""
    sl = _shoe_last(m, skin, side, spec)
    us, n, k = sl["us"], len(sl["us"]), SHOE_K
    where = {}

    def vert(p):
        v = bm.verts.new(_to_world(sl, p))
        where[v] = (p[0], p[2])
        return v

    def face(vs, mat=0):
        try:
            fc = bm.faces.new(vs)
        except ValueError:
            return None
        fc.material_index = mat
        return fc

    # --- the upper: a ring per station; where the foot goes in, each side stops at the collar
    phis = np.linspace(0.0, math.pi, k)
    half = k // 2
    rings = []
    for j, uj in enumerate(us):
        mid, a, zb, zt = _section(sl, uj)
        zc = _collar_at(sl, m, spec, uj)
        if zc is not None:
            zc = max(zc, zb + 0.014)
            # the walls go nearly straight up to the edge (a dome's would lean in, inside the ankle)
            zt = max(zt, zb + (zc - zb) / 0.55)
            phi_c = math.asin(min(1.0, ((zc - zb) / (zt - zb)) ** (1 / 0.8)))
            left = [vert(_on_upper(sl, uj, phi_c * i / (half - 1), top=zt)) for i in range(half)]
            right = [vert(_on_upper(sl, uj, math.pi - phi_c * i / (half - 1), top=zt)) for i in range(half)][::-1]
            rings.append(left + [None] + right)
        else:
            rings.append([vert(_on_upper(sl, uj, ph)) for ph in phis])
    for j in range(n - 1):
        a, b = rings[j], rings[j + 1]
        for i in range(k - 1):
            if None in (a[i], a[i + 1], b[i], b[i + 1]):
                continue
            face((a[i], a[i + 1], b[i + 1], b[i]))

    # --- where the foot goes in: the loop of the opening's edge, drawn in to the leg. A low shoe's
    # collar rolls over onto the leg all the way round; a boot's shaft goes on up from the loop, the
    # same surface, from the foot's shape to the leg's
    top = shoe_top(m, spec)
    front = math.atan2(sl["f"][1], sl["f"][0])
    shaft = bool(sl["boot"])
    thick = float(spec.get("shaft", 0.008))
    open_js = [j for j in range(n) if rings[j][half] is None]
    shaft_point = None
    if open_js and open_js[0] > 0 and open_js[-1] < n - 1:
        jb, jf = open_js[0] - 1, open_js[-1] + 1
        loop = ([rings[j][half - 1] for j in open_js] + [rings[jf][half - 1], rings[jf][half], rings[jf][half + 1]]
                + [rings[j][half + 1] for j in reversed(open_js)]
                + [rings[jb][half + 1], rings[jb][half], rings[jb][half - 1]])
        knee_j, axis = np.array(m.bones[f"calf_{side}"][0]), np.array(m.bones[f"calf_{side}"][1])  # axis: the ankle end
        # the shin's middle at each height (a tall boot's shaft follows the shin's slant)
        t = np.clip((m.v[:, 2] - axis[2]) / max(knee_j[2] - axis[2], 1e-6), 0.0, 1.0)
        mid = axis[None, :2] + (knee_j[None, :2] - axis[None, :2]) * t[:, None]
        near_leg = skin & np.isin(m.main, [f"calf_{side}", f"foot_{side}"]) \
            & (np.hypot(m.v[:, 0] - mid[:, 0], m.v[:, 1] - mid[:, 1]) < 0.1)
        ref = near_leg & (np.abs(m.v[:, 2] - (m.ankle + 0.03)) < 0.02)
        c0 = m.v[ref][:, :2].mean(axis=0) if ref.sum() >= 6 else axis[:2]
        seg = 16
        lz = np.arange(m.ankle - 0.03, top + 0.06, 0.02)
        pts = m.v[near_leg]
        d = pts[:, :2] - c0
        ang = np.round(np.arctan2(d[:, 1], d[:, 0]) / (2 * math.pi) * seg).astype(int) % seg
        dist = np.hypot(d[:, 0], d[:, 1])
        table = np.full((len(lz), seg), 0.04)
        for zi, zk in enumerate(lz):  # the leg's radius round c0, by height and direction
            row = np.full(seg, np.nan)
            level = np.abs(pts[:, 2] - zk) < 0.015
            for b in range(seg):
                pick = level & (ang == b)
                if pick.any():
                    row[b] = dist[pick].max()
            if np.isnan(row).all():
                table[zi] = table[zi - 1] if zi else table[zi]
            else:
                full = _fill(np.concatenate([row, row, row]))[seg:2 * seg]
                table[zi] = np.maximum(full, _soft(full, 1, wrap=True))  # smoothed, never inside the leg

        def leg_r(theta, z):
            zi = float(np.clip((z - lz[0]) / 0.02, 0.0, len(lz) - 1.001))
            i0, tz = int(zi), zi - int(zi)
            pos = (theta / (2 * math.pi) * seg) % seg
            b0, fr = int(pos) % seg, pos - int(pos)
            at = lambda i: (1 - fr) * table[i][b0] + fr * table[i][(b0 + 1) % seg]
            return float(at(i0) * (1 - tz) + at(min(i0 + 1, len(lz) - 1)) * tz)

        polar = lambda v: (math.atan2(v.co.y - c0[1], v.co.x - c0[0]), math.hypot(v.co.x - c0[0], v.co.y - c0[1]))
        reach = thick + 0.02 if shaft else 0.014
        for v in loop:  # the edge leans in to the leg: no gap behind the heel or at the sides
            th, r = polar(v)
            leg_here = leg_r(th, v.co.z)
            lim = min(max(r, leg_here + (thick if shaft else 0.007)), leg_here + reach)  # never inside the leg
            if abs(lim - r) > 1e-6:
                v.co.x, v.co.y = c0[0] + lim * math.cos(th), c0[1] + lim * math.sin(th)
        th_l = np.array([polar(v)[0] for v in loop])
        r_l = np.array([polar(v)[1] for v in loop])
        z_l = np.array([v.co.z for v in loop])
        order = np.argsort(th_l)
        ths, rs, zs_ = th_l[order], r_l[order], z_l[order]
        count = len(loop)

        def shaft_point(theta, z, off=0.0):
            """A point of the shaft: over the loop's own shape at its edge, the leg's a little higher."""
            rl = float(np.interp(theta, ths, rs, period=2 * math.pi))
            zl = float(np.interp(theta, ths, zs_, period=2 * math.pi))
            b = float(_step(np.array([(z - zl) / 0.045]), 0.0, 1.0)[0])
            r = rl * (1 - b) + (leg_r(theta, z) + thick) * b + off
            return Vector((c0[0] + r * math.cos(theta), c0[1] + r * math.sin(theta), z))

        def band(lower, upper, mat=0):
            for i in range(count):
                face((lower[i], lower[(i + 1) % count], upper[(i + 1) % count], upper[i]), mat)

        def at(v, th, r, z):
            nv = bm.verts.new(Vector((c0[0] + r * math.cos(th), c0[1] + r * math.sin(th), z)))
            where[nv] = (where[v][0], z)
            return nv

        if not shaft:  # the padded collar: rolled over onto the leg, then down inside
            # (clear of the skin all the way: where the two cross, the edge would show ragged)
            inner = [at(v, th, min(r - 0.003, leg_r(th, z) + 0.004), z + 0.002) for v, th, r, z in zip(loop, th_l, r_l, z_l)]
            tuck = [at(v, th, min(r - 0.003, leg_r(th, z - 0.012) + 0.004), z - 0.012)
                    for v, th, r, z in zip(loop, th_l, r_l, z_l)]
            band(loop, inner)
            band(inner, tuck)
        else:
            levels = max(2, int(math.ceil((top - float(z_l.mean())) / 0.028)))
            prev = loop
            for lv in range(1, levels + 1):
                ring = []
                for v, th, zl in zip(loop, th_l, z_l):
                    z = zl + (top - zl) * lv / levels
                    nv = bm.verts.new(shaft_point(th, z, 0.002 if lv == levels else 0.0))
                    where[nv] = (0.0, float(z))
                    ring.append(nv)
                band(prev, ring)
                prev = ring
            lip = []  # the collar's thickness: turned in and down
            for th in th_l:
                nv = bm.verts.new(shaft_point(th, top - 0.014, -0.006))
                where[nv] = (0.0, top)
                lip.append(nv)
            band(prev, lip)

            def strip(a0, a1, z0, z1, off, cols, mat=3):
                """A piece sewn on the shaft: from a0 to a1 round it (from its front), z0 to z1 up it."""
                rows = max(1, int(round((z1 - z0) / 0.03)))
                grid = []
                for r_ in range(rows + 1):
                    z = z0 + (z1 - z0) * r_ / rows
                    line = []
                    for c in range(cols + 1):
                        nv = bm.verts.new(shaft_point(front + a0 + (a1 - a0) * c / cols, z, off))
                        where[nv] = (0.0, float(z))
                        line.append(nv)
                    grid.append(line)
                for la, lb in zip(grid[:-1], grid[1:]):
                    for c in range(cols):
                        face((la[c], la[c + 1], lb[c + 1], lb[c]), mat)

            z_base = float(z_l.max()) + 0.004
            z_stop = top - (0.03 if spec.get("collar") else 0.004)
            if spec.get("laces"):     # the lace stays go on up the shaft, either side of the tongue
                strip(0.2, 0.62, z_base, z_stop, 0.002, 2)
                strip(-0.62, -0.2, z_base, z_stop, 0.002, 2)
            if spec.get("backstay"):  # a strip up the back seam
                strip(math.pi - 0.22, math.pi + 0.22, z_base, z_stop, 0.002, 2)
            if spec.get("collar"):    # a padded band round the top
                strip(0.0, 2 * math.pi, top - 0.03, top + 0.001, 0.0045, 16)
            if spec.get("gore"):      # a chelsea boot's elastic, each side
                strip(1.1, 1.95, m.ankle + 0.035, top - 0.008, 0.0015, 3)
                strip(-1.95, -1.1, m.ankle + 0.035, top - 0.008, 0.0015, 3)
            if spec.get("tab"):       # a pull loop standing up at the back of the collar
                p0 = shaft_point(front + math.pi, top - 0.02, 0.005)
                out = Vector((math.cos(front + math.pi), math.sin(front + math.pi), 0.0))
                for v in _box(bm, p0, p0 + Vector((0, 0, 0.04)), out, 0.016, 0.003, 3):
                    where[v] = (0.0, top)
    shaft = shaft and shaft_point is not None

    tips = {}
    for j, out in ((0, -0.003), (n - 1, 0.003)):  # the heel's and the toe's own end
        ring = rings[j]
        mid, a, zb, zt = _section(sl, us[j])
        tip = vert((us[j] + out + (sl["u1"] - us[j] if j else sl["u0"] - us[j]), mid, zb + (zt - zb) * 0.45))
        tips[j] = tip
        for i in range(k - 1):
            face((ring[i + 1], ring[i], tip) if j == 0 else (ring[i], ring[i + 1], tip))

    # --- the panels: pieces sewn on the upper, a little proud of it
    def panel(u_from, u_to, i_from, i_to, lift=0.0018, tip=None):
        js = [j for j in range(n) if u_from - 1e-6 <= us[j] <= u_to + 1e-6]
        grid = {}
        for j in js:
            ring = rings[j]
            for i in range(i_from, i_to + 1):
                if ring[i] is None:
                    continue
                if ring[half] is None:   # an open station: its points stop at the collar
                    sign = 1.0 if i < half else -1.0
                    nv = bm.verts.new(Vector(ring[i].co) - Vector(sl["across"]) * sign * lift)
                    where[nv] = where[ring[i]]
                    grid[j, i] = nv
                else:
                    grid[j, i] = vert(_on_upper(sl, us[j], phis[i], lift))
        for j0, j1 in zip(js[:-1], js[1:]):
            for i in range(i_from, i_to):
                if all((jj, ii) in grid for jj in (j0, j1) for ii in (i, i + 1)):
                    face((grid[j0, i], grid[j0, i + 1], grid[j1, i + 1], grid[j1, i]), 3)
        if tip is not None and js:
            j = js[-1] if tip else js[0]
            mid, a, zb, zt = _section(sl, us[j])
            end = sl["u1"] + lift if tip else sl["u0"] - lift
            tv = vert((end, mid, zb + (zt - zb) * 0.45))
            for i in range(i_from, i_to):
                if (j, i) in grid and (j, i + 1) in grid:
                    face((grid[j, i], grid[j, i + 1], tv) if tip else (grid[j, i + 1], grid[j, i], tv), 3)

    throat = float(spec.get("throat", 0.05))
    if spec.get("cap"):       # a toe cap
        panel(sl["u1"] - sl["reach"] - 0.012, sl["u1"], 0, k - 1, tip=True)
    if spec.get("counter", True) and not sl["boot"]:  # a heel counter: round the back, up the heel
        panel(sl["u0"], sl["u0"] + 0.06, 0, half - 2, tip=False)
        panel(sl["u0"], sl["u0"] + 0.06, half + 2, k - 1, tip=False)
    if spec.get("laces"):     # the lace stays, either side of the tongue
        panel(throat - 0.004, sl["u_ball"] - 0.008, half - 2, half - 1)
        panel(throat - 0.004, sl["u_ball"] - 0.008, half + 1, half + 2)
    if spec.get("panel"):     # a side panel low along each side
        panel(sl["u0"] + 0.055, sl["u_ball"] + 0.005, 0, 2)
        panel(sl["u0"] + 0.055, sl["u_ball"] + 0.005, k - 3, k - 1)
    if spec.get("strap"):     # a loafer's strap across the instep
        panel(throat + 0.012, throat + 0.04, 1, k - 2, lift=0.0025)

    # --- the sole: an outsole and a midsole round the upper's outline, a welt wider
    welt, split, bumper, _spring = SOLES.get(spec.get("sole_kind", "cup"), SOLES["cup"])
    srings = []
    for j, uj in enumerate(us):
        mid, a, zt, _top = _section(sl, uj)
        zb = float(sl["under"][j])
        aw = a + welt
        bump = bumper * float(sl["t_toe"][j]) ** 1.5
        cut = 0.0
        zs = zb + (zt - zb) * (split if split < 1.0 else 0.5)
        row = [(-(aw - 0.004 - cut), zb), (-(aw - cut), zb + 0.004 + cut), (-(aw + 0.0015), zs), (-aw, zt + bump),
               (-(a - 0.003), zt + bump + 0.0008)]
        row = row + [(-w, z) for w, z in row[::-1]]
        srings.append([vert((uj, mid + w, z)) for w, z in row])
    band = [1, 1, 4 if split < 1.0 else 1, 4 if split < 1.0 else 1, None, 4 if split < 1.0 else 1,
            4 if split < 1.0 else 1, 1, 1, 1]
    for a, b in zip(srings[:-1], srings[1:]):
        for i in range(10):
            if band[i] is not None:
                face((a[i], b[i], b[(i + 1) % 10], a[(i + 1) % 10]), band[i])
    for j, end in ((0, sl["u0"] - 0.006), (n - 1, sl["u1"] + 0.006)):  # just past the upper's own ends
        ring = srings[j]
        zm = float(np.mean([where[v][1] for v in ring]))
        tv = vert((end, float(sl["mid"][j]), zm))
        for i in range(10):
            vs = (ring[i], ring[(i + 1) % 10], tv) if j == 0 else (ring[(i + 1) % 10], ring[i], tv)
            face(vs, band[i] if band[i] is not None else band[3])

    def on_shaft(z, a, off=0.0):
        """A point of the shaft at height z, `a` radians round from its front."""
        return shaft_point(front + a, z, off)

    # --- the laces: cord from eyelet to eyelet across the tongue, tied in a bow at the top
    if spec.get("laces"):
        cord, lift = 0.0021, 0.0035
        eye_l, eye_r = phis[half - 1] - 0.16, phis[half + 1] + 0.16
        rows = []  # (left eyelet, right eyelet, the point between them over the tongue), world
        u_first, u_last = sl["u_ball"] - 0.016, (0.066 if sl["boot"] else throat + 0.004)
        count = 5 if not sl["boot"] else 4
        for i in range(count):
            uu = u_first + (u_last - u_first) * i / (count - 1)
            rows.append(tuple((_to_world(sl, _on_upper(sl, uu, ph, lift)), (uu, None))
                              for ph in (eye_l, eye_r, math.pi / 2)))
        if shaft and spec.get("shaft_laces", True):
            z0 = float(np.interp(front, ths, zs_, period=2 * math.pi)) + 0.012
            z1 = top - (0.04 if spec.get("collar") else 0.016)
            for zz in np.arange(z0, z1 + 1e-6, max((z1 - z0) / max(1, round((z1 - z0) / 0.024)), 0.012)):
                rows.append(tuple((on_shaft(float(zz), a, lift), (0.0, float(zz))) for a in (-0.42, 0.42, 0.0)))

        def lace(points):
            for v, i in _cord(bm, [p for p, _w in points], cord, 2):
                uu, zz = points[i][1]
                where[v] = (uu, zz if zz is not None else float(v.co.z))

        def eyelet(p, w):
            q = p[0] - Vector((0.003, 0, 0))
            for v in _box(bm, q + Vector((0, 0, -0.0012)), q + Vector((0, 0, 0.0012)), Vector((1, 0, 0)), 0.006,
                          0.006, 3):
                where[v] = (w[0], w[1] if w[1] is not None else float(v.co.z))

        lace([rows[0][0], rows[0][2], rows[0][1]])  # straight across at the toe end
        for (l0, r0, _c0), (l1, r1, c1) in zip(rows[:-1], rows[1:]):
            cross = ((c1[0] + _c0[0]) / 2 + Vector((0, 0, 0.0015)), c1[1])
            lace([l0, cross, r1])
            lace([r0, (cross[0] + Vector((0, 0, 0.002)), cross[1]), l1])
        for row in rows:
            for p in row[:2]:
                eyelet(p, p[1])
        # the bow: a knot between the top eyelets, a loop out to each side, an end hanging from each
        l, r, c = rows[-1]
        knot = c[0] + Vector((0, 0, 0.002))
        side_dir = (r[0] - l[0]).normalized()
        fwd = Vector(sl["f"]) if not shaft else Vector((0, 0, -1))
        up = Vector((0, 0, 1)) if not shaft else Vector(sl["f"])
        lace([l, (knot, c[1]), r])
        for sgn in (-1.0, 1.0):
            a_ = knot + side_dir * sgn * 0.022 + fwd * 0.004 + up * 0.004
            b_ = knot + side_dir * sgn * 0.026 + fwd * 0.016 + up * 0.001
            lace([(knot, c[1]), (a_, c[1]), (b_, c[1]), (knot + fwd * 0.006, c[1])])
            lace([(knot, c[1]), (knot + side_dir * sgn * 0.012 + fwd * 0.02 - up * 0.004, c[1]),
                  (knot + side_dir * sgn * 0.02 + fwd * 0.034 - up * 0.012, c[1])])
    return where, sl


def shoes(spec, made, m, rig, colour):
    """A pair of shoes as one skinned object: uppers, soles, panels, laces and (boots) shafts. The
    toes follow the ball of the foot, the rest the foot, a shaft the shin."""
    from . import materials
    name = spec.get("name") or (spec["type"] if spec["type"] in ("sneakers", "shoes", "flats", "boots")
                                else f"shoes_{spec['type']}")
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
    obj[cb.KEEP_DETAIL] = True  # made at its own triangle count: the game files never thin a shoe's parts away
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
    shade = lambda c, k: tuple(min(1.0, x * k) for x in c)
    kind = SHOE_CLOTH.get(spec.get("material") or "leather", "leather")
    base = rgb(colour)
    upper = materials.cloth(base, kind, hem=0.0, seams=False, name=name, fold_depth=0.002)
    mid_colour = rgb(spec.get("sole_colour") or SOLE_COLOUR.get(spec["type"], "#161412"))
    cup = spec.get("sole_kind") in ("cup", "wedge")
    outsole = materials.cloth(shade(mid_colour, 0.8) if cup else mid_colour, "rubber", hem=0.0, seams=False,
                              name=f"{name}_sole")
    lace_colour = spec.get("lace_colour") or ("#eeeae2" if spec["type"] in ("sneakers", "high_tops", "runners")
                                              else None)
    laces = cb._material(f"{name}_laces", lace_colour, roughness=0.8, specular=0.2) if lace_colour else \
        materials.cloth(shade(base, 0.8), "cotton", hem=0.0, seams=False, name=f"{name}_laces")
    accent = rgb(spec["accent"]) if spec.get("accent") else shade(base, 0.74) if max(base) > 0.25 else \
        tuple(min(1.0, x * 1.5 + 0.04) for x in base)
    panels = materials.cloth(accent, kind, hem=0.0, seams=False, name=f"{name}_panels", fold_depth=0.002)
    midsole = materials.cloth(mid_colour, "rubber", hem=0.0, seams=False, name=f"{name}_midsole")
    used = {p.material_index for p in me.polygons}
    order = [i for i in range(5) if i in used]
    for i in order:
        me.materials.append((upper, outsole, laces, panels, midsole)[i])
    for p in me.polygons:
        p.material_index = order.index(p.material_index)
        p.use_smooth = True
    return obj


# --- hair, brows, glasses ------------------------------------------------------------------

HAIR_STYLES = ("bald", "buzz", "short", "crew", "undercut", "quiff", "fade", "side_part", "medium", "bob", "long",
               "wavy", "ponytail", "bun", "braids", "spiky", "curly", "afro")
TOP_ONLY = ("undercut", "quiff", "fade")  # styles whose cap is the top alone, over short sides of their own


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


def scalp_mask(m, made, style, front_limit=-0.64):
    """Body vertices the hair covers: the head above a hairline, the face and the ears left bare,
    the nape covered down to the neck. front_limit: how far round towards the face the sides come
    (the cosine from straight ahead; lower reaches further forward, over the temples)."""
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
    front = d[:, 1] < front_limit  # within 50 degrees of straight ahead: the face, not the temples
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
    if style in TOP_ONLY:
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
    # short: straight hair lying combed to the side (more, finer locks with little wander: few wide
    # wavy ones on a short cut read as curls)
    "short": {"cap": 0.008, "locks": 210, "length": 0.05, "flow": "side", "lift": 0.003, "wave": 0.06, "width": 0.018,
              "soft": True},
    # an undercut: a longer top swept back over short sides (real hair, fading shorter downwards)
    "undercut": {"cap": 0.012, "locks": 230, "length": 0.07, "flow": "back", "lift": 0.006, "wave": 0.08,
                 "width": 0.03, "tint": 0.9, "quiff": 0.6, "soft": True,
                 "sides": {"length": 0.006}},
    # a quiff: a full top swept up and back, highest at the front, over faded sides
    "quiff": {"cap": 0.014, "locks": 260, "length": 0.08, "flow": "back", "lift": 0.011, "wave": 0.07,
              "width": 0.032, "tint": 0.9, "quiff": 1.25, "soft": True,
              "sides": {"length": 0.006}},
    # a fade: a short textured top over sides faded nearly to the skin
    "fade": {"cap": 0.006, "locks": 210, "length": 0.03, "flow": "crown", "lift": 0.004, "wave": 0.35, "width": 0.017,
             "tint": 0.95, "sides": {"length": 0.003}},
    # a side parting: a short back and sides, the top combed across from a parting on the left
    "side_part": {"cap": 0.009, "locks": 210, "length": 0.065, "flow": "side", "lift": 0.004, "wave": 0.1,
                  "width": 0.026, "soft": True},
    "wavy": {"cap": 0.012, "locks": 170, "length": 0.17, "flow": "part", "lift": 0.004, "wave": 0.5, "width": 0.03},
    "braids": {"cap": 0.006, "locks": 0, "tint": 1.0},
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


def _locks(cap, rig, look, style, centre, eye_z, top, mat, seed=11, name="hair_locks", weight=None, face=None):
    """Locks of hair lying over the cap: each a narrow strip rooted on the scalp, run along the
    style's flow over the head's surface (hanging free where it leaves it), arched off the head by
    the style's lift, narrowing to a point, a little raised along its middle. Layered, they break
    the hair's outline into tips and give the light strands to catch. weight(face centre) is how
    thickly locks grow there (1 everywhere when not given; a fade thins out to 0). The look's
    `quiff` makes the locks at the front longer and stand higher than those behind; `soft` keeps the
    locks of a style together (little sway, a gentle rise: combed, not spiky). face (y in front of
    which, half width, height below which) is where hair never hangs: over the eyes and the face, so
    a fringe ends above the brows and long hair falls beside the face."""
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
        tall = ((0.85 + 0.3 * rng.random()) if look.get("soft") else (0.6 + 0.8 * rng.random())) * (1.0 + 2.2 * quiff)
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
            if face is not None and (p.y < face[0] and abs(p.x) < face[1] and p.z < face[2]):
                break  # a fringe ends above the brows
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
            # hanging free, hair falls: its way turns down, so no lock sticks out sideways
            fall = (d * 0.25 + Vector((0, 0, -1.0))).normalized()
            p = p + fall * seg
            if face is not None and p.y < face[0] and abs(p.x) < face[1] and p.z < face[2]:
                p = Vector((math.copysign(face[1], p.x if abs(p.x) > 1e-6 else 1.0), p.y, p.z))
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


def _short_sides(made, m, rig, top_mask_, look, colour, skin=None, centre=None, eye_z=None):
    """Short hair on the sides and the back of the head, below a longer top: a thin layer of hair
    over the scalp from the temples round to the nape and down to the ears, thickest under the top
    and fading shorter downwards (never to nothing: its lower edge is short hair over the tinted
    scalp, a fade and not a shaved edge), with short locks lying down over it."""
    body = made["parts"]["body"]
    grows, _, _ = scalp_mask(m, made, "short", front_limit=-0.82)
    ok = {i: bool(grows[i]) for f in body["faces"] for i in f}
    # under the top as well: the two overlap, so no strip of scalp shows between them
    chosen = _faces_with(body["faces"], ok)
    if not chosen:
        return None
    zs = [min(m.v[v][2] for v in body["faces"][i]) for i in chosen]
    low, top = min(zs), max(zs)
    mid_y = float(m.bones["head"][0][1])
    # across the forehead the top's own hairline is the edge: the sides stop at the temples (within
    # 3.5 cm of the middle they would only lie under the top's front row)
    brow = lambda i: all(abs(m.v[v][0]) < 0.035 and m.v[v][1] < mid_y for v in body["faces"][i])
    chosen = [i for i, z in zip(chosen, zs) if z >= low + float(look.get("fade", 0.0)) * (top - low) and not brow(i)]
    if not chosen:
        return None
    f, u = _subset(body["faces"], body["face_uvs"], chosen)
    sides = cb.skinned_part("hair_sides", made, f, u, rig)[0]
    smooth_edges(sides, 6)
    edge = _rings_from_edge(sides, 3)
    floor = float(min(v.co.z for v in sides.data.vertices))
    span = max(float(max(v.co.z for v in sides.data.vertices)) - floor, 1e-6)

    def bias(co):  # shorter downwards, fading out over its lowest band into the tinted scalp (a fade, no edge)
        up = np.clip((co[:, 2] - floor) / span, 0.0, 1.0)
        return np.clip(0.3 + 0.7 * up, 0.3, 1.0) * np.clip(0.15 + 0.85 * up / 0.3, 0.15, 1.0) *             np.clip(0.2 + 0.4 * edge, 0.2, 1.0)

    _push(sides, float(look.get("length", 0.004)), 0.0, smooth=1, top_bias=bias)
    co = _coords(sides.data)
    _put(sides.data, EDGE, np.clip(np.minimum(edge / 3.0 + 1.2 * (co[:, 2] - floor) / span, 1.0), 0.0, 1.0))
    sides.data.materials.append(_strand_material(colour, name="hair_sides", fine=True, fade_to=skin))
    out = [sides]
    if look.get("locks") and centre is not None:
        lay = {"locks": look["locks"], "length": look.get("lock_length", 0.015), "flow": "down", "lift": 0.0012,
               "wave": 0.12, "width": 0.011, "soft": True}
        locks = _locks(sides, rig, lay, "sides", centre, eye_z, m.top, _hair_material(colour), seed=17,
                       name="hair_sides_locks")
        if locks is not None:
            out.append(locks)
    return out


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
    h = top - eye_z
    face = (centre[1] - 0.3 * h, 0.55 * h, eye_z + 0.38 * h)  # in front of the face, eye-wide, below the brows
    locks = _locks(cap, rig, {**look, "length": look.get("length", 0.05) * (0.6 + 0.4 * float(spec.get("volume", 1.0)))},
                   style, centre, eye_z, top, mat, face=face)
    if locks is not None:
        out.append(locks)
    if look.get("sides"):
        out += _short_sides(made, m, rig, full, look["sides"], colour, spec.get("skin"), centre, eye_z) or []
    shell = made["helpers"].get("helper-hair")
    if style in ("medium", "bob", "long", "wavy") and shell:
        cut = {"bob": eye_z - 0.6 * (eye_z - m.neck), "medium": m.neck - 0.02, "wavy": m.neck - 0.07,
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
            _clear_face(strands, face)
            if style == "wavy":
                _ripple(strands, centre)
            strands.data.materials.append(_strand_material(colour))
            out.append(strands)
    if style == "ponytail":
        out.append(_tube_hair("ponytail", rig, centre, eye_z, top, _strand_material(colour), kind="ponytail"))
    if style == "bun":
        out.append(_tube_hair("bun", rig, centre, eye_z, top, _strand_material(colour), kind="bun"))
    if style == "spiky":
        out.append(_spikes(cap, rig, eye_z, top, _strand_material(colour), scale=float(spec.get("volume", 1.0))))
    if style == "braids":
        braids = _braids(cap, rig, m, centre, eye_z, top, _strand_material(colour))
        if braids is not None:
            out.append(braids)
    return out


def _clear_face(obj, face):
    """Move any of a hanging hair shell that comes in front of the face out beside it."""
    me = obj.data
    co = _coords(me)
    over = (co[:, 1] < face[0]) & (np.abs(co[:, 0]) < face[1]) & (co[:, 2] < face[2])
    if over.any():
        co[over, 0] = np.where(co[over, 0] >= 0, face[1], -face[1])
        me.vertices.foreach_set("co", co.ravel())
        me.update()


def _ripple(obj, centre, depth=0.006, period=0.05):
    """Waves down hanging hair: each ring pushed out and in from the head's axis as it goes down."""
    me = obj.data
    co = _coords(me)
    dx, dy = co[:, 0], co[:, 1] - centre[1]
    r = np.maximum(np.hypot(dx, dy), 1e-6)
    a = np.arctan2(dy, dx)
    off = depth * np.sin(co[:, 2] / period * 2 * math.pi + 2.0 * a) * _step(-co[:, 2], -float(co[:, 2].max()) + 0.04,
                                                                           -float(co[:, 2].max()) + 0.1)
    co[:, 0] += dx / r * off
    co[:, 1] += dy / r * off
    me.vertices.foreach_set("co", co.ravel())
    me.update()


def _braids(cap, rig, m, centre, eye_z, top, mat, count=14, seg=6, rings=18, radius=0.0055):
    """Braids: thin plaits rooted over the scalp, drawn back over it and hanging down the back to the
    shoulder blades; each a tube narrowing to its end, every ring a little twisted round (the plait).
    One piece, `hair_braids`, swung on spring chains (physics_bake)."""
    from mathutils.bvhtree import BVHTree
    me = cap.data
    me.update()
    tree = BVHTree.FromPolygons([v.co[:] for v in me.vertices], [p.vertices[:] for p in me.polygons])
    h = top - eye_z
    end_z = float(m.bones["spine_03"][0][2]) - 0.03
    rng = np.random.default_rng(23)
    roots = []
    for k in range(count):  # a ring of roots round the crown and the hairline, front to back on both sides
        a = (k + 0.5) / count * 2 * math.pi
        ring = 0.45 if k % 2 else 0.75
        p = Vector((math.sin(a) * ring * h * 0.9, centre[1] + math.cos(a) * ring * h - 0.1 * h, top + 0.2))
        hit, _, _, _ = tree.ray_cast(p, Vector((0, 0, -1)), 0.5)
        if hit is not None:
            roots.append(hit)
    if not roots:
        return None
    bm = bmesh.new()
    for li, p in enumerate(roots):
        path = [p.copy()]
        q = p.copy()
        for _ in range(30):  # over the scalp: back and down, a little out to its own side
            d = Vector((0.35 * math.copysign(1.0, q.x) * min(1.0, abs(q.x) / (0.4 * h)), 1.0, -0.6)).normalized()
            nxt = q + d * 0.015
            loc, nrm, _, dist = tree.find_nearest(nxt)
            if loc is None or dist > 0.012 or nxt.z < eye_z - 0.2 * h:
                break
            q = loc + nrm * 0.0
            path.append(q.copy())
        while q.z > end_z:  # then hanging, a little away from the neck
            q = q + Vector((0.0, 0.004, -0.02))
            path.append(q.copy())
        pts = np.array([v[:] for v in path])
        lengths = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])
        if lengths[-1] < 0.05:
            continue
        samples = [Vector(np.array([np.interp(t, lengths, pts[:, i]) for i in range(3)]))
                   for t in np.linspace(0.0, lengths[-1], rings)]
        prev = None
        for i, c in enumerate(samples):
            d = (samples[min(i + 1, rings - 1)] - samples[max(i - 1, 0)]).normalized()
            a_ = d.orthogonal().normalized()
            b_ = d.cross(a_)
            r = radius * (1.0 - 0.35 * i / (rings - 1)) * (1.0 + 0.12 * (i % 2))
            twist = i * 0.9 + rng.random() * 0.2
            ring = [bm.verts.new(c + (a_ * math.cos(t + twist) + b_ * math.sin(t + twist)) * r)
                    for t in np.linspace(0, 2 * math.pi, seg, endpoint=False)]
            if prev:
                for j in range(seg):
                    bm.faces.new((prev[j], prev[(j + 1) % seg], ring[(j + 1) % seg], ring[j]))
            prev = ring
        bm.faces.new(list(reversed(prev)))
    mesh = bpy.data.meshes.new("hair_braids")
    bm.to_mesh(mesh)
    bm.free()
    if not len(mesh.polygons):
        bpy.data.meshes.remove(mesh)
        return None
    for poly in mesh.polygons:
        poly.use_smooth = True
    obj = bpy.data.objects.new("hair_braids", mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(mat)
    obj[cb.KEEP_DETAIL] = True
    return _rigid(obj, rig)


BEARD_LOOK = {  # how far out each sits off the skin at its fullest, and how many short locks lie over it
    "short": {"length": 0.0035, "locks": 0}, "full": {"length": 0.01, "locks": 160},
    "goatee": {"length": 0.006, "locks": 0}, "thin": {"length": 0.0025, "locks": 0}, "moustache": {"length": 0.005, "locks": 0},
}


def _lips_mask(made):
    """For each body vertex, whether it is on the lips (the body model's own lips picture, read at
    the vertex's place on the skin's texture); None when the picture is not loaded."""
    img = next((im for im in bpy.data.images if "mpfb_lips" in im.name), None)
    if img is None or not img.size[0]:
        return None
    w, h_ = img.size
    px = np.asarray(img.pixels[:], dtype=np.float32).reshape(h_, w, -1)[:, :, 0]
    uvs = np.asarray(made["uvs"])
    out = np.zeros(len(made["vertices"]), dtype=bool)
    body = made["parts"]["body"]
    for f, fu in zip(body["faces"], body["face_uvs"]):
        for v, t in zip(f, fu):
            u, vv = uvs[t]
            x, y = min(w - 1, max(0, int(u * w))), min(h_ - 1, max(0, int(vv * h_)))
            if px[y, x] > 0.35:
                out[v] = True
    return out


def beard(spec, made, m, rig):
    """A beard and a moustache: the face's own skin where they grow, pushed out to their length,
    fullest at the chin and thinning out to nothing at their edge, the lips always bare. short: a
    close beard over the jaw, the chin and the cheeks; full: a thick one, longest at the chin, with
    short locks over it; goatee: the chin and round the mouth. moustache thin or full: over the lip."""
    kind, tache = spec.get("beard", "none"), spec.get("moustache", "none")
    if kind in ("none", "stubble") and tache == "none":
        return []
    marks = cb._face_marks(made)
    if marks is None:
        return []
    colour = spec.get("colour", "#3b2a1e")
    body = made["parts"]["body"]
    skin = np.zeros(len(m.v), dtype=bool)
    skin[[i for f in body["faces"] for i in f]] = True
    eye, D, chin = marks["eye"], marks["drop"], marks["chin"]
    v = m.v
    head = skin & ((m.main == "head") | (m.main == "neck_01"))
    front = v[:, 1] < marks["mid_y"] + 0.012
    ax = np.abs(v[:, 0])
    nose_base = eye[2] - 0.47 * D
    mouth_z = eye[2] - 0.72 * D
    lips = _lips_mask(made)
    if lips is None:  # no picture: the mouth by where it is
        lips = (ax < 0.3 * D) & (np.abs(v[:, 2] - mouth_z) < 0.06 * D) & (v[:, 1] < marks["nose_y"] + 0.4 * D)
    lip_zone = np.zeros(len(v), dtype=bool)
    if lips.any():  # the lips and a hair's breadth round them stay bare
        lp = v[lips]
        lip_zone = (ax <= np.abs(lp[:, 0]).max() + 0.002) & (v[:, 2] <= lp[:, 2].max() + 0.002) &                    (v[:, 2] >= lp[:, 2].min() - 0.002) & (v[:, 1] < marks["mid_y"])
    pieces = []
    out = []
    if kind in ("short", "full", "goatee"):
        if kind == "goatee":
            grow = head & front & (ax < 0.36 * D) & (v[:, 2] < nose_base - 0.12 * D) & (v[:, 2] > chin - 0.15 * D)
        else:  # under the cheekbones, along the jaw back to below the ear, under the chin onto the neck
            # the cheek line as a real beard's: low and nearly level from the corner of the moustache,
            # curving up across the cheek into a sideburn that rises to the hair by the ear (a
            # straight slanted cut reads as drawn on); never up beside the eye
            t = ax / (0.95 * D)
            curve = nose_base - 0.07 * D + D * (0.3 * t + 0.8 * t ** 4)
            line = np.minimum(curve, np.where(ax > 0.82 * D, eye[2] + 0.1 * D, eye[2] - 0.22 * D))
            grow = head & front & (v[:, 2] < line) & (v[:, 2] > chin - 0.16 * D) & (ax < 0.95 * D)
        pieces.append(("hair_beard", grow & ~lip_zone, BEARD_LOOK["full" if kind == "full" else kind]))
    if tache != "none":
        top_lip = lips & (v[:, 2] > mouth_z) if lips.any() else np.zeros(len(v), dtype=bool)
        lip_top = float(v[top_lip, 2].max()) if top_lip.any() else mouth_z + 0.05 * D
        width = 0.38 * D if tache == "full" else 0.3 * D
        grow = head & front & (ax < width) & (v[:, 2] > lip_top - 0.004) & (v[:, 2] < nose_base - 0.02 * D)
        pieces.append(("hair_moustache", grow & ~lip_zone, BEARD_LOOK["moustache" if tache == "full" else "thin"]))
    for name, grow, look in pieces:
        ok = {i: bool(grow[i]) for f in body["faces"] for i in f}
        chosen = _faces_with(body["faces"], ok)
        if len(chosen) < 4:
            continue
        f, u = _subset(body["faces"], body["face_uvs"], chosen)
        obj = cb.skinned_part(name, made, f, u, rig)[0]
        smooth_edges(obj, 4)
        edge = _rings_from_edge(obj, 6)
        full_at_chin = name == "hair_beard" and kind == "full"

        def bias(co, edge=edge, full_at_chin=full_at_chin):
            fade = np.clip(edge / 6.0, 0.03, 1.0) ** 1.5  # a beard thins out over its edge, it is not cut
            if full_at_chin:  # longest at the chin, half as long up the cheeks
                fade = fade * (0.5 + 0.5 * np.clip((nose_base - co[:, 2]) / max(nose_base - chin, 1e-6), 0.0, 1.0))
            return fade

        _push(obj, look["length"], 0.0, smooth=1, top_bias=bias)
        obj.data.materials.append(_strand_material(colour, name=name, fine=True))
        obj[cb.KEEP_DETAIL] = True
        out.append(obj)
        if look.get("locks"):
            middle = Vector((0.0, marks["mid_y"], eye[2]))
            lay = {"locks": look["locks"], "length": 0.02, "flow": "down", "lift": 0.002, "wave": 0.2, "width": 0.01,
                   "soft": True}
            locks = _locks(obj, rig, lay, "beard", np.array([0.0, marks["mid_y"], nose_base]), chin - 0.3 * D,
                           eye[2], _hair_material(colour), seed=29, name="hair_beard_locks")
            if locks is not None:
                out.append(locks)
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
    upper = np.where(co[:, 2] > eye_z + 0.55 * (top - eye_z))[0]  # the crown: none stick out at the sides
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
    many short hairs, each a thin stroke tapering to its tip, growing as real brows grow (straight
    up at the inner end, up and outwards along the body, outwards and down at the tail), densest at
    the inner end and thinning outwards; under them a soft shadow on the skin itself (the body's
    `mg_brow`, drawn by the skin material), so a brow reads as hair and not as a drawn line."""
    from mathutils.bvhtree import BVHTree
    eyes = _eye_centres(made)
    if not eyes or body_obj is None:
        return []
    re = _eye_radius(made)
    thick = float(spec.get("thickness", 0.5))
    arch = float(spec.get("arch", 0.5))
    dg = bpy.context.evaluated_depsgraph_get()
    tree = BVHTree.FromObject(body_obj, dg)
    bm = bmesh.new()
    rng = np.random.default_rng(5)
    height = lambda t: (0.42 * (1 - 0.6 * t) + 0.12) * (0.75 + thick) * re  # thickness 0..1: fine to bold

    def line(e, side, t):
        """The middle of a brow at t along it (0 the inner end, 1 the outer): x, z."""
        x = e[0] + side * (-1.15 + 2.55 * t) * re
        z = e[2] + (1.35 + 0.45 * arch * math.sin(math.pi * min(1.0, t * 1.25)) - 0.35 * t * t) * re
        return x, z

    def spot(e, side, t, v):
        x, z = line(e, side, t)
        hit, normal, _, _ = tree.ray_cast(Vector((x, e[1] - 0.2, z + v * height(t))), Vector((0, 1, 0)), 0.4)
        return (hit + normal * 0.0008, normal) if hit is not None else None

    drawn = bool(spec.get("toon"))  # a drawn face: fewer, bolder strokes that read at a distance
    count = int((70 + 40 * thick) * (0.55 if drawn else 1.0))
    for e in eyes:
        side = 1.0 if e[0] > 0 else -1.0
        for k in range(count):
            t = float(rng.beta(1.2, 1.5))  # more hairs at the inner end and the body than at the tail
            v = float(rng.uniform(-0.5, 0.45)) * (1.0 - 0.35 * t)
            root = spot(e, side, t, v)
            if root is None:
                continue
            # the way a hair grows: up at the inner end, up and out along the body, out and down at the tail
            angle = math.radians(80 - 75 * min(1.0, t / 0.35) if t < 0.35 else 5 - 25 * (t - 0.35) / 0.65)
            angle += math.radians(rng.normal(0, 8))
            length = height(t) * (0.55 + 0.35 * rng.random())
            dx, dz = side * math.cos(angle) * length, math.sin(angle) * length
            x0, z0 = line(e, side, t)
            v_tip = v + dz / max(height(t), 1e-6)
            t_tip = min(1.0, max(0.0, t + dx * side / (2.55 * re)))
            tip = spot(e, side, t_tip, max(-0.6, min(0.6, v_tip)))
            mid = spot(e, side, (t + t_tip) / 2, max(-0.6, min(0.6, (v + v_tip) / 2)))
            if tip is None or mid is None:
                continue
            along = tip[0] - root[0]
            if along.length < 1e-6:
                continue
            wide = along.cross(root[1]).normalized() * (0.0004 + 0.00018 * thick + 0.0002 * rng.random()) *                 (3.0 if drawn else 1.0)
            lift = root[1] * 0.0002 * (k % 3)
            a, b = bm.verts.new(root[0] - wide + lift), bm.verts.new(root[0] + wide + lift)
            c, d = bm.verts.new(mid[0] + wide * 0.6 + lift), bm.verts.new(mid[0] - wide * 0.6 + lift)
            tipv = bm.verts.new(tip[0] + lift)
            bm.faces.new((a, b, c, d))
            bm.faces.new((d, c, tipv))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new("brows")
    bm.to_mesh(me)
    bm.free()
    if not me.polygons:
        return []
    _brow_shadow(body_obj, eyes, re, line, height)
    obj = bpy.data.objects.new("brows", me)
    bpy.context.scene.collection.objects.link(obj)  # in the body's own space, like every other piece
    obj.data.materials.append(cb._material("brows", spec.get("colour", "#2a1e16"), roughness=0.75))
    obj[cb.KEEP_DETAIL] = True
    for p in me.polygons:
        p.use_smooth = True
    return [_rigid(obj, rig)]


BROW = "mg_brow"


def _brow_shadow(body_obj, eyes, re, line, height):
    """How much of a brow's shade each vertex of the body's skin takes (1 in the middle of a brow,
    fading out past its edge): written on the body as mg_brow for the skin's material."""
    me = body_obj.data
    co = _coords(me)
    value = np.zeros(len(co))
    ts = np.linspace(0.0, 1.0, 24)
    for e in eyes:
        side = 1.0 if e[0] > 0 else -1.0
        near = (co[:, 1] < e[1] + 0.01) & (np.abs(co[:, 0] - e[0]) < 2.2 * re) & (np.abs(co[:, 2] - e[2] - 1.4 * re) < 1.2 * re)
        idx = np.where(near)[0]
        best = np.full(len(idx), 9.0)
        for t in ts:
            x, z = line(e, side, t)
            d = np.hypot((co[idx, 0] - x) / (0.14 * re), (co[idx, 2] - z) / (0.5 * height(t)))
            best = np.minimum(best, d)
        value[idx] = np.maximum(value[idx], np.clip(1.4 - best, 0.0, 1.0) * 0.85)
    _put(me, BROW, value)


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
        elif kind == "hands":  # inside gloves: the hand and the wrist under the glove's cuff
            g = m.group(idx)
            covered |= (g == "hand") | ((g == "arm") & (m.along[idx] >= 0.965))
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
# (where a band starts, its share of the colour): drawn styles render flat with no tone mapping in
# Blender, the viewer and game engines alike, so the lit band is the colour itself and the others
# darker steps of it
TOON_BANDS = ((0.0, 0.66), (0.42, 0.84), (0.62, 1.0))
# skin keeps its own tone in cel shading: two tones only, a shadow on the side turned away from the
# light (a middle step catches every small bump of the face and patches the cheeks)
SKIN_BANDS = ((0.0, 0.8), (0.3, 1.0), (0.62, 1.0))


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
    bands = SKIN_BANDS if mat.name.split(".")[0] in ("skin", "eye") else TOON_BANDS
    for el, (pos, share) in zip(els, bands):
        el.position = pos
        el.color = (base[0] * share, base[1] * share, base[2] * share, 1.0)
    glow = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(geo.outputs["Normal"], dot.inputs[0])
    nt.links.new(dot.outputs["Value"], span.inputs["Value"])
    nt.links.new(span.outputs["Result"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], glow.inputs["Color"])
    nt.links.new(glow.outputs["Emission"], out.inputs["Surface"])
    mat.diffuse_color = base[:3] + [1.0]


def _face_outline(shell, co, no):
    """How much of the outline each body vertex gets (1 full): none round the eyes (the eyeballs sit
    deeper in their sockets than the outline stands off, so the shell's inside showed through the
    eye openings as black hollows) and a thin one over the front of the face (at the nose and the
    cheeks a full one pokes through the skin as dark creases); the face's edge keeps its line."""
    width = np.ones(len(co))
    names = {g.index: g.name for g in shell.vertex_groups}
    head = np.array([bool(v.groups) and names.get(max(v.groups, key=lambda g: g.weight).group, "") == "head"
                     for v in shell.data.vertices], dtype=bool)
    front = head & (no[:, 1] < -0.2)
    width[front] = 0.35 + 0.65 * np.clip((no[front, 1] + 0.6) / 0.4, 0.0, 1.0)  # thin where it faces the camera
    eyes = next((o for o in bpy.context.scene.objects if o.type == "MESH" and o.name.split(".")[0] == "eyes"), None)
    if eyes is not None and len(eyes.data.vertices):
        ec = np.empty(len(eyes.data.vertices) * 3)
        eyes.data.vertices.foreach_get("co", ec)
        ec = ec.reshape(-1, 3)
        for side in (ec[:, 0] > 0, ec[:, 0] <= 0):
            if not side.any():
                continue
            c = ec[side].mean(axis=0)
            r = float(np.linalg.norm(ec[side] - c, axis=1).max())
            d = np.linalg.norm(co - c, axis=1)
            width = np.minimum(width, np.clip((d - 1.6 * r) / (1.4 * r), 0.0, 1.0) * 0.35 + (d >= 3.0 * r) * 0.65)
    return width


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
        width = _face_outline(shell, co.reshape(-1, 3), no.reshape(-1, 3)) if obj.name.split(".")[0] == "body" \
            else np.ones(len(me.vertices))
        me.vertices.foreach_set("co", (co.reshape(-1, 3) + no.reshape(-1, 3) * (outline * width)[:, None]).ravel())
        me.flip_normals()
        me.update()
        shells.append(shell)
    return shells


# --- armour, capes, hats, helmets, gloves, bags, built pieces ------------------------------------------
#
# Worn over the clothes. Armour is rigid: every plate follows one bone, as real plates are strapped to
# one limb segment, and the plates of a joint overlap so none opens a gap when it bends (a breastplate
# on the chest bone over a fauld on the lower spine over two tassets on the thighs). Plates are the
# skin's shape pushed out past what is worn under them, smoothed to a hard shell and hung straight
# where a plate bridges a hollow; domes (pauldrons, knee guards, helmets, hats) are shrink-wrapped
# round a centre onto what is under them. A cape hangs from the shoulders on spring chains
# (physics_bake). Each piece keeps to its triangle share (TRI_SHARE) so the game file stays near its
# budget, and the export then never thins it.

GEAR_KINDS = ("cuirass", "pauldrons", "greaves", "hands", "back", "bag", "head")
PLATE = {"plate": (0.028, 0.003), "leather": (0.022, 0.0045)}  # how far off what is under it, how thick
TRI_SHARE = {"cuirass": 2600, "pauldrons": 1000, "gauntlets": 1300, "greaves": 1100, "gloves": 1400, "cape": 1700,
             "helmet": 1500, "cap": 700, "beanie": 700, "brimmed_hat": 900, "pointed_hat": 900, "backpack": 900,
             "satchel": 700}
PLATE_COLOUR = "#9a9ea3"


def _one_bone(obj, rig, bone):
    """A piece follows one bone alone (rigid): every vertex weighted wholly to it."""
    obj.vertex_groups.clear()
    g = obj.vertex_groups.new(name=bone)
    g.add(list(range(len(obj.data.vertices))), 1.0, "REPLACE")
    obj.parent = rig
    if not any(md.type == "ARMATURE" for md in obj.modifiers):
        mod = obj.modifiers.new("rig", "ARMATURE")
        mod.object = rig
    obj[helpers.PART_KEY] = obj.name
    obj[helpers.NO_BEVEL_KEY] = True
    return obj


def _rgb(colour):
    return tuple(int(colour.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4))


def gear_material(name, colour, material):
    """Steel plate (brushed, a little worn), hardened leather, or cloth."""
    from . import materials
    if material == "plate":
        mat = materials.brushed_metal(_rgb(colour), 0.3, 900.0, "Z", name=name)
    elif material == "leather":
        mat = materials.leather(_rgb(colour), 0.5, 320.0, name=name)
    else:
        mat = materials.cloth(_rgb(colour), material if material in ROUGHNESS else "cotton", name=name, seams=False)
    return mat


def _to_share(obj, share):
    """Thin a piece to its triangle share now (the export then keeps it as it is). A plate still
    waiting for its thickness is thinned first, on its one surface, then given it."""
    tris = sum(len(p.vertices) - 2 for p in obj.data.polygons)
    pending = obj.get(PENDING_THICK)
    if pending:
        want = surface_share(share) if share else tris
        if tris > want:
            mod = obj.modifiers.new("share", "DECIMATE")
            mod.decimate_type = "COLLAPSE"
            mod.ratio = max(0.02, want / tris)
            mod.use_collapse_triangulate = True
            _apply_first(obj, mod)
            _limit(obj)
        settle_thickness(obj)
        obj[cb.KEEP_DETAIL] = True
        return obj
    if share and tris > share:
        mod = obj.modifiers.new("share", "DECIMATE")
        mod.decimate_type = "COLLAPSE"
        mod.ratio = max(0.05, share / tris)
        mod.use_collapse_triangulate = True
        _apply_first(obj, mod)
        _limit(obj)
    obj[cb.KEEP_DETAIL] = True
    return obj


def _trees(objs):
    from mathutils.bvhtree import BVHTree
    dg = bpy.context.evaluated_depsgraph_get()
    return [BVHTree.FromObject(o, dg) for o in objs if o is not None and o.type == "MESH" and len(o.data.polygons)]


def _outermost(trees, origin, direction, reach):
    """How far from `origin` along `direction` the outermost surface is, cast inwards from `reach`
    beyond it (None when nothing is there)."""
    d = Vector(direction).normalized()
    start = Vector(origin) + d * reach
    best = None
    for t in trees:
        hit = t.ray_cast(start, -d, reach)
        if hit[0] is not None:
            r = reach - hit[3]
            best = r if best is None else max(best, r)
    return best


def _mesh(name, verts, faces, colour_mat=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(map(float, v)) for v in verts], [], faces)
    me.validate()
    me.update()
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    if colour_mat is not None:
        me.materials.append(colour_mat)
    for p in me.polygons:
        p.use_smooth = True
    return obj


def _grid_faces(rows, cols, wrap=False):
    faces = []
    for i in range(rows - 1):
        for j in range(cols if wrap else cols - 1):
            j2 = (j + 1) % cols
            faces.append((i * cols + j, i * cols + j2, (i + 1) * cols + j2, (i + 1) * cols + j))
    return faces


def _lip(obj, out=0.003):
    """A plate's rolled edge: the open edge pushed out a little, so the rim reads as turned over."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.normal_update()
    for v in bm.verts:
        if v.is_boundary:
            v.co += v.normal * out
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()


def _shell(name, made, m, rig, mask, gap, thick, smooth=8, under=(), source="tights", shape=None):
    """A plate or a glove cut from the skin's shape: the faces the mask keeps, pushed `gap` out
    (smoothed first, so muscles do not show through steel), shaped (shape(obj)), kept clear of what is
    under it, given its thickness. Keeps the skin weights (rigid plates are given one bone after)."""
    src = made["helpers"]["helper-tights"] if source == "tights" else made["parts"]["body"]
    chosen = select(m, src["faces"], mask, {})
    if len(chosen) < 6:
        return None
    f, u = _subset(src["faces"], src["face_uvs"], chosen)
    obj, used = cb.skinned_part(name, made, f, u, rig)
    _tag_where(obj, m, used)
    _weld(obj)
    smooth_edges(obj)
    _smooth_inside(obj, smooth)
    _push(obj, gap, 0, 0)
    if shape is not None:
        shape(obj)
    smooth_edges(obj, 4)
    _clear(obj, under, gap=0.006)
    _outside(obj, under)
    if thick > 0.0025:
        _lip(obj, min(0.004, thick))
    _thicken_later(obj, thick)
    for p in obj.data.polygons:
        p.use_smooth = True
    return obj


def _outside(obj, under, gap=0.006, reach=0.07):
    """Move a plate out past everything under it, however far that hangs (a tunic's flared hem): from
    each vertex look outwards along its normal; whatever is found within `reach` the vertex goes past.
    The moves are spread over the plate's surface so it stays one smooth shell."""
    trees = _trees(under)
    if not trees:
        return
    me = obj.data
    me.update()
    co = _coords(me)
    no = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("normal", no)
    no = no.reshape(-1, 3)
    move = np.zeros(len(co))
    for i in range(len(co)):
        p, n = Vector(co[i]), Vector(no[i])
        far = 0.0
        for _ in range(3):
            best = None
            for t in trees:
                hit = t.ray_cast(p + n * (far + 1e-4), n, reach)
                if hit[0] is not None:
                    d = far + 1e-4 + hit[3]
                    best = d if best is None else min(best, d)
            if best is None:
                break
            far = best + gap
        move[i] = min(far, reach)
    if not move.any():
        return
    ed = np.empty(len(me.edges) * 2, dtype=np.int64)
    me.edges.foreach_get("vertices", ed)
    ed = ed.reshape(-1, 2)
    deg = np.maximum(np.bincount(ed.ravel(), minlength=len(co)), 1)
    for _ in range(6):  # spread: never less than its own need, eased towards its neighbours'
        acc = np.zeros(len(co))
        np.add.at(acc, ed[:, 0], move[ed[:, 1]])
        np.add.at(acc, ed[:, 1], move[ed[:, 0]])
        move = np.maximum(move, 0.5 * move + 0.5 * acc / deg)
    me.vertices.foreach_set("co", (co + no * move[:, None]).ravel())
    me.update()


def _body_points(made, m, bones):
    """The skin's own points (not the helper shells the body data carries) that follow these bones."""
    body = np.zeros(len(m.v), dtype=bool)
    body[sorted({i for f in made["parts"]["body"]["faces"] for i in f})] = True
    return m.v[body & np.isin(m.main, list(bones))]


def _smooth_inside(obj, iterations):
    """Smooth a plate's surface with its open edge held where it is (a plain smooth draws an open
    edge in, and a small plate shrinks to a blob)."""
    if not iterations:
        return
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    inner = [v.index for v in bm.verts if not v.is_boundary]
    bm.free()
    group = obj.vertex_groups.new(name="mg_inner")
    group.add(inner, 1.0, "REPLACE")
    mod = obj.modifiers.new("smooth", "SMOOTH")
    mod.factor, mod.iterations, mod.vertex_group = 0.5, iterations, group.name
    _apply_first(obj, mod)
    done = obj.vertex_groups.get("mg_inner")  # looked up again: applying a modifier renews the groups
    if done is not None:
        obj.vertex_groups.remove(done)


def _hang(m, top, ridge=0.0):
    """A breastplate's shape: below `top` it falls straight from the chest (a plate bridges the
    belly and the small of the back), and a low ridge runs down the middle of its front."""
    def shape(obj):
        co = _coords(obj.data)
        sel = np.ones(len(co), dtype=bool)
        drape_torso(co, sel, m, 1.0, top, float(co[:, 2].min()))
        if ridge:
            cy = float(m.bones["spine_03"][0][1])
            front = co[:, 1] < cy
            co[front, 1] -= ridge * np.clip(1.0 - np.abs(co[front, 0]) / 0.07, 0.0, 1.0)
        obj.data.vertices.foreach_set("co", co.ravel())
        obj.data.update()
    return shape


def _tube(m, chain, fit=0.9, ease=0.008, end=1.0, flare=0.0, flare_from=0.85):
    """A greave or a cuff: a straight tube down its limb (it bridges the hollows a cloth sleeve would
    follow), flaring out towards its end."""
    def shape(obj):
        me = obj.data
        co = _coords(me)
        along = _get(me, ALONG)
        region = _get(me, REGION, "i")
        pts = [np.array(m.bones[b][0]) for b in chain]
        code = next((c for c, ch in CHAINS.items() if ch[0] == chain[0]), None)
        sel = region == code if code is not None else np.ones(len(co), dtype=bool)
        drape_limb(co, sel, pts, along, fit, ease, end, fade=(0.0, 0.01))
        if flare:
            q = _on_chain(pts, co)
            d = co - q
            r = np.maximum(np.linalg.norm(d, axis=1), 1e-6)
            grow = flare * _step(along, flare_from, end)
            co = q + d * ((r + grow) / r)[:, None]
        me.vertices.foreach_set("co", co.ravel())
        me.update()
    return shape


def _cloud(objs, centre, reach, extra=None):
    """The points of what lies near `centre` (within `reach`): every vertex of these objects as they
    stand in the rest pose, and `extra` points (the body's own)."""
    pts = [] if extra is None else [np.asarray(extra)]
    for o in objs:
        if o is None or o.type != "MESH" or not len(o.data.vertices):
            continue
        pts.append(_coords(o.data) @ np.array(o.matrix_world)[:3, :3].T + np.array(o.matrix_world)[:3, 3])
    if not pts:
        return np.zeros((0, 3))
    allp = np.concatenate(pts)
    return allp[np.linalg.norm(allp - np.array(tuple(centre)), axis=1) < reach]


def _wrap(cloud, centre, dirs, gap, floor_r, cone=0.3):
    """How far out along each direction a shell round `centre` must sit to clear the cloud of points:
    the furthest projection of the points within `cone` radians of it, plus `gap`."""
    c = np.array(tuple(centre))
    d = np.asarray(dirs, dtype=float).reshape(-1, 3)
    if not len(cloud):
        return np.full(len(d), floor_r + gap)
    rel = cloud - c
    ln = np.maximum(np.linalg.norm(rel, axis=1), 1e-9)
    proj = d @ rel.T                       # (dirs, points): along each direction
    near = proj / ln[None, :] > math.cos(cone)
    far = np.where(near, proj, -1.0).max(axis=1)
    return np.maximum(far, floor_r) + gap


def _smooth_grid(r, passes=3, wrap=True, outward=True):
    """Smooth a grid of radii (rows by angle from the pole, columns round it); outward: never in, so a
    hollow is bridged and the shell reads as one hard piece."""
    for _ in range(passes):
        pad = np.pad(r, ((1, 1), (0, 0)), mode="edge")
        down = (pad[:-2] + 2 * pad[1:-1] + pad[2:]) / 4
        if wrap:
            across = (np.roll(down, 1, axis=1) + 2 * down + np.roll(down, -1, axis=1)) / 4
        else:
            padc = np.pad(down, ((0, 0), (1, 1)), mode="edge")
            across = (padc[:, :-2] + 2 * padc[:, 1:-1] + padc[:, 2:]) / 4
        r = np.maximum(r, across) if outward else across
    return r


def _dome(cloud, centre, axis, ref, phis, thetas, gap, floor_r, cone=0.3, smooth=3, wrap=True, outward=True):
    """A dome round `centre` over the cloud of points: rows by angle from the pole (`axis`), columns
    round it from `ref` by `thetas`. Returns the points (rows, columns, 3)."""
    axis = Vector(axis).normalized()
    ref = (Vector(ref) - axis * Vector(ref).dot(axis)).normalized()
    side = axis.cross(ref)
    A, R, S = (np.array(tuple(v)) for v in (axis, ref, side))
    ph = np.asarray(phis)[:, None]
    th = np.asarray(thetas)[None, :]
    dirs = (A[None, None, :] * np.cos(ph)[..., None]
            + (R[None, None, :] * np.cos(th)[..., None] + S[None, None, :] * np.sin(th)[..., None]) * np.sin(ph)[..., None])
    r = _wrap(cloud, centre, dirs.reshape(-1, 3), gap, floor_r, cone).reshape(len(phis), len(thetas))
    r = _smooth_grid(r, smooth, wrap, outward)
    if not outward:  # smoothed, but never into what it covers
        r = np.maximum(r, _wrap(cloud, centre, dirs.reshape(-1, 3), gap * 0.6, floor_r, cone).reshape(r.shape))
    return np.array(tuple(centre)) + dirs * r[..., None]


def _flip_out(obj, centre):
    """Faces of a shell pointing away from `centre`."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    c = Vector(tuple(centre))
    score = sum((f.calc_center_median() - c).dot(f.normal) for f in bm.faces)
    if score < 0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()


def _limit(obj):
    """At most four bones per vertex, renormalised (a thinned piece blends its neighbours' weights)."""
    groups = list(obj.vertex_groups)
    for v in obj.data.vertices:
        pairs = sorted(((g.group, g.weight) for g in v.groups if g.weight > 1e-4), key=lambda p: -p[1])
        keep = pairs[:cb.MAX_INFLUENCES]
        total = sum(w for _, w in keep) or 1.0
        for gi, _ in pairs:
            groups[gi].remove([v.index])
        for gi, w in keep:
            groups[gi].add([v.index], w / total, "REPLACE")


# --- armour ---

def _cuirass(spec, made, m, rig, under, colour, mat):
    material = spec.get("material", "plate")
    gap, thick = PLATE[material]
    # each plate reaches well under the one above it: a smoothed shell's edge draws in a little
    low = m.waist - 0.02    # the breastplate's lower edge (the chest bone's plate)
    fauld_low = m.hip_joint - 0.005
    out = []

    def chest(mm, idx, s):
        g, v = mm.group(idx), mm.v[idx]
        return (g == "torso") & (v[:, 2] >= low) & (v[:, 2] <= mm.neck - 0.012)

    def fauld(mm, idx, s):
        g, v = mm.group(idx), mm.v[idx]
        return (np.isin(g, ["torso", "leg"])) & (v[:, 2] >= fauld_low) & (v[:, 2] <= low + 0.08)

    top = m.neck - 0.38 * (m.neck - m.waist)
    plate = _shell("cuirass", made, m, rig, chest, gap + 0.008, thick, 10, under,
                   shape=_hang(m, top, ridge=0.006 if material == "plate" else 0.0))
    if plate is not None:
        out.append(_one_bone(plate, rig, "spine_03"))
    belly = _shell("cuirass_fauld", made, m, rig, fauld, gap, thick, 10, under, shape=_hang(m, low + 0.04))
    if belly is not None:
        out.append(_one_bone(belly, rig, "spine_01"))
    tasset_low = m.hip_joint - 0.38 * (m.hip_joint - m.knee)
    for side, sign in (("l", 1.0), ("r", -1.0)):
        thigh_y = float(m.bones[f"thigh_{side}"][0][1])

        def tasset(mm, idx, s, sign=sign, thigh_y=thigh_y):
            g, v = mm.group(idx), mm.v[idx]
            return ((g == "leg") & (v[:, 0] * sign > 0.025) & (v[:, 1] < thigh_y + 0.01) & (v[:, 2] <= fauld_low + 0.05)
                    & (v[:, 2] >= tasset_low))
        t = _shell(f"cuirass_tasset_{side}", made, m, rig, tasset, gap - 0.004, thick, 10, under)
        if t is not None:
            out.append(_one_bone(t, rig, f"thigh_{side}"))
    share = TRI_SHARE["cuirass"]
    for o in out:
        o.data.materials.append(mat)
        _to_share(o, share * (0.46 if o.name == "cuirass" else 0.2 if "fauld" in o.name else 0.17))
    return out


def _pauldrons(spec, made, m, rig, under, colour, mat, body):
    """A pauldron on each shoulder: a rounded cop over the point of the shoulder and two lames below
    it down the outside of the upper arm, each lying over the one below; open on the inner side (it
    covers the shoulder, not the collar), fixed to the upper arm."""
    material = spec.get("material", "plate")
    gap, thick = PLATE[material]
    out = []
    for side, sign in (("l", 1.0), ("r", -1.0)):
        joint = Vector(m.bones[f"upperarm_{side}"][0])
        elbow = Vector(m.bones[f"upperarm_{side}"][1])
        down_arm = (elbow - joint).normalized()
        centre = joint + Vector((-sign * 0.015, 0.0, -0.015))
        axis = (Vector((0, 0, 1)) * 0.8 + Vector((sign, 0, 0)) * 0.6).normalized()
        body_pts = _body_points(made, m, [f"upperarm_{side}", f"clavicle_{side}"])
        cloud = _cloud(under, centre, 0.2, body_pts)
        out_dir = Vector((sign, 0, 0))
        ref = (out_dir - axis * out_dir.dot(axis)).normalized()  # theta 0: straight out over the arm
        thetas = np.linspace(-1.75, 1.75, 15)  # the outer side only, from the front round to the back
        verts, faces = [], []
        for k, (a, b) in enumerate(((0.0, 0.7), (0.62, 1.0), (0.92, 1.3))):
            phis = np.linspace(a, b, 5 if k == 0 else 3)
            pts = _dome(cloud, centre, axis, ref, phis, thetas, gap + 0.006 * (2 - k), 0.07, cone=0.28, smooth=3,
                        wrap=False)
            base = len(verts)
            verts += [tuple(p) for row in pts for p in row]
            faces += [tuple(base + i for i in f) for f in _grid_faces(len(phis), len(thetas))]
        obj = _mesh(f"pauldron_{side}", verts, faces, mat)
        _flip_out(obj, centre)
        _lip(obj, 0.003)
        _thicken_later(obj, thick)
        _one_bone(obj, rig, f"upperarm_{side}")
        _to_share(obj, TRI_SHARE["pauldrons"] // 2)
        out.append(obj)
    return out


def _palm_frame(m, side):
    """A hand's grip: (centre of the closed fist, grip axis from the little finger to the index,
    forwards from the wrist to the knuckles, the palm's normal)."""
    hand = np.array(m.bones[f"hand_{side}"][0])
    idx = np.array(m.bones.get(f"index_01_{side}", m.bones[f"hand_{side}"])[0])
    pinky = np.array(m.bones.get(f"pinky_01_{side}", m.bones[f"hand_{side}"])[0])
    middle = np.array(m.bones[f"middle_01_{side}"][0] if f"middle_01_{side}" in m.bones else m.bones[f"hand_{side}"][1])
    thumb = np.array(m.bones[f"thumb_01_{side}"][1] if f"thumb_01_{side}" in m.bones else m.bones[f"hand_{side}"][1])
    grip = idx - pinky
    grip /= max(np.linalg.norm(grip), 1e-9)
    fwd = middle - hand
    fwd /= max(np.linalg.norm(fwd), 1e-9)
    # a grip lies across the palm on a slant (from the heel of the hand to the index's root), so what is
    # held leans forward of the knuckle line by about 35 degrees
    grip = grip * math.cos(math.radians(35)) + fwd * math.sin(math.radians(35))
    grip /= max(np.linalg.norm(grip), 1e-9)
    fwd = middle - hand
    fwd -= grip * (fwd @ grip)
    fwd /= max(np.linalg.norm(fwd), 1e-9)
    palm = np.cross(fwd, grip)
    if palm @ (thumb - hand) < 0:
        palm = -palm
    centre = hand + (middle - hand) * 0.72 + palm * 0.028
    return centre, grip, fwd, palm


GAUNTLET_GLOVE = 700  # a plate gauntlet's glove, each hand: steel fingers that stay whole (the hidden cloth gives way)
KNUCKLE_REACH = 0.015  # a gauntlet's back plate runs this far down each finger from its knuckle
PALM_FACING = 0.3  # a plate gauntlet's glove: faces turned this much towards the palm stay leather


def palm_faces(normals, palm):
    """Of a glove's face normals, those on the palm side (leather on a plate gauntlet)."""
    n = np.asarray(normals, dtype=float).reshape(-1, 3)
    return n @ np.asarray(palm, dtype=float) > PALM_FACING


def _gauntlets(spec, made, m, rig, under, colour, mat, gloves_only=False):
    material = spec.get("material", "plate" if not gloves_only else "leather")
    out = []
    glove_colour = colour if gloves_only else "#3a2a1e"
    glove_mat = gear_material(f"{spec['type']}_glove", glove_colour, "leather" if material != "cloth" else "cloth")
    for side in ("l", "r"):
        chain = ARM_L if side == "l" else ARM_R

        def hand(mm, idx, s, chain=chain):
            g, main = mm.group(idx), mm.main[idx]
            mine = np.array([str(n).endswith("_" + chain[0][-1]) for n in main])
            return mine & ((g == "hand") | ((g == "arm") & (mm.along[idx] >= 0.95)))
        glove = _shell(f"{spec['type']}_{side}", made, m, rig, hand, 0.0022, 0.0016, 1, (), source="body")
        if glove is None:
            continue
        smooth_weights(glove, repeat=3)
        if gloves_only or material != "plate":
            glove.data.materials.append(glove_mat)
        else:  # plate gauntlets: steel over the back of the hand and the fingers, leather on the palm
            centres, normals = _face_table(glove.data)
            glove.data.materials.append(mat)
            glove.data.materials.append(glove_mat)
            palm_side = palm_faces(normals, _palm_frame(m, side)[3])
            glove.data.polygons.foreach_set("material_index", palm_side.astype(np.int32))
            glove.data.update()
        _to_share(glove, TRI_SHARE["gloves"] // 2 if gloves_only else GAUNTLET_GLOVE)
        out.append(glove)
        if gloves_only:
            continue
        gap, thick = PLATE[material]

        def cuff(mm, idx, s, chain=chain):
            g, main = mm.group(idx), mm.main[idx]
            return (main == chain[1]) & (mm.along[idx] >= 0.7)
        c = _shell(f"gauntlet_cuff_{side}", made, m, rig, cuff, gap - 0.01, thick, 6, under,
                   shape=_tube(m, chain, 0.95, 0.012, 1.0, flare=0.016, flare_from=0.84))
        if c is not None:
            c.data.materials.append(mat)
            out.append(_to_share(_one_bone(c, rig, chain[1]), TRI_SHARE["gauntlets"] * 0.3 // 2))
        # the plate over the back of the hand
        centre, grip, fwd, palm = _palm_frame(m, side)

        knuckles = {f"{f}_01_{side}": np.array(m.bones[f"{f}_01_{side}"][0])
                    for f in ("index", "middle", "ring", "pinky") if f"{f}_01_{side}" in m.bones}

        def back(mm, idx, s, side=side, palm=palm, centre=centre, knuckles=knuckles):
            main = mm.main[idx]
            on = main == f"hand_{side}"
            for name, head in knuckles.items():  # down over the knuckles: the first 1.5 cm of each finger
                on |= (main == name) & (np.linalg.norm(mm.v[idx] - head, axis=1) < KNUCKLE_REACH)
            return on & (((mm.v[idx] - centre) @ palm) < -0.012)
        b = _shell(f"gauntlet_plate_{side}", made, m, rig, back, 0.009, thick, 4, (), source="body")
        if b is not None:
            b.data.materials.append(mat)
            out.append(_to_share(_one_bone(b, rig, f"hand_{side}"), TRI_SHARE["gauntlets"] * 0.2 // 2))
    return out


GREAVE_ANKLE = 0.015  # a greave ends this far above the ankle bone, over a boot's shaft


def _leg_frame(a, b):
    """Down a leg bone from joint a to joint b: (unit axis down, front, outward side (+X for the
    left leg, -X for the right), both square to the axis)."""
    axis = (b - a).normalized()
    front = Vector((0, -1, 0))
    front = (front - axis * front.dot(axis)).normalized()
    side = axis.cross(front).normalized()
    if side.x * (1 if a.x >= 0 else -1) < 0:
        side = -side
    return axis, front, side


def _ring_loft(cloud, centres, front, side, thetas, gap, floor_r, slab=0.03):
    """Rings round a limb: at each centre, a point at every angle (0 = the front, then towards
    `side`), each as far out as the cloud there plus `gap`; only the cloud's points within `slab` of
    the ring's own plane count (not a boot's toe below it). Returns (points, radii, directions)."""
    F, S = np.array(tuple(front)), np.array(tuple(side))
    A = np.cross(F, S)
    dirs = np.cos(thetas)[:, None] * F[None, :] + np.sin(thetas)[:, None] * S[None, :]
    radii = []
    for c in centres:
        c0 = np.array(tuple(c))
        near = cloud[np.abs((cloud - c0) @ A) < slab] if len(cloud) else cloud
        radii.append(_wrap(near, c, dirs, gap, floor_r, 0.6))
    radii = np.stack(radii)
    pts = np.array([[np.array(tuple(c)) + d * r for d, r in zip(dirs, row)] for c, row in zip(centres, radii)])
    return pts, radii, dirs


def _greaves(spec, made, m, rig, under, colour, mat, body):
    """Each leg: a greave and a knee guard, the way real leg armour is made.
    The greave is one closed steel tube from just under the knee to over the boot's top: it follows
    the calf (widest in its upper third, narrow at the ankle; steel bridges the hollows), with a ridge
    down the front of the shin, sides a little flatter, a small flare over the boot. On the calf.
    The knee guard is a cup over the kneecap (about 12 cm) with a wing on the outer side and a narrow
    lame under it (on the calf) and one over it (on the thigh, so the knee can bend)."""
    material = spec.get("material", "plate")
    gap, _thick = PLATE[material]
    gap = min(gap, 0.006)  # a greave fits close: a shin has no folds of cloth over it
    out = []
    nth = 16
    thetas = np.linspace(0, 2 * math.pi, nth, endpoint=False)
    thetas = np.where(thetas > math.pi, thetas - 2 * math.pi, thetas)  # -pi..pi, 0 at the front
    for side, chain in (("l", LEG_L), ("r", LEG_R)):
        hip, knee, ankle = (Vector(m.bones[b][0]) for b in chain[:3])
        axis, front, out_side = _leg_frame(knee, ankle)
        sgn = 1.0 if knee.x >= 0 else -1.0

        def own(pts, sgn=sgn):  # this leg's points only (the other leg is not under this greave)
            return pts[pts[:, 0] * sgn > 0.01] if len(pts) else pts
        body_pts = _body_points(made, m, chain[:3])
        cloud = own(_cloud(under, (knee + ankle) / 2, 0.45, body_pts))
        # the greave: rings from under the knee to just over the boot's top edge
        z_top = knee.z - 0.06
        z_bot = min(z_top - 0.18, m.ankle + GREAVE_ANKLE)  # down to the ankle, over the boot's shaft
        rings = 10
        zs = np.linspace(z_top, z_bot, rings)
        centres = [knee + axis * ((knee.z - z) / max(1e-6, -axis.z)) for z in zs]
        _pts, radii, dirs = _ring_loft(cloud, centres, front, out_side, thetas, gap, 0.035)
        need = radii.copy()  # never inside this: what it must clear
        # the calf's own profile, smoothed outward only (steel bridges the hollows, never dips in)
        r = _smooth_grid(radii, 1, wrap=True, outward=True)
        flat = 1.0 - 0.05 * np.sin(thetas) ** 2  # flatter sides
        r = np.maximum(r * flat[None, :], need)
        ridge = 0.007 * np.clip(1.0 - np.abs(thetas) / 0.5, 0.0, 1.0)  # down the front of the shin
        r += ridge[None, :] * np.linspace(0.6, 1.0, rings)[:, None]
        r[-1] += 0.006  # a small flare over the boot
        r[-2] += 0.002
        r[0] += 0.003  # a turned top edge
        pts = np.array([[np.array(tuple(c)) + d * rr for d, rr in zip(dirs, row)] for c, row in zip(centres, r)])
        g = _mesh(f"greave_{side}", [tuple(p) for p in pts.reshape(-1, 3)], _grid_faces(rings, nth, wrap=True), mat)
        _flip_out(g, (knee + ankle) / 2)
        _lip(g, 0.003)
        out.append(_to_share(_one_bone(g, rig, chain[1]), TRI_SHARE["greaves"] * 0.32))
        # the knee guard's cup with its outer wing: a dome looking forward from the knee joint, each
        # column reaching further round on the outer side
        kcloud = own(_cloud(under, knee, 0.16, _body_points(made, m, chain[:2])))
        kcloud = kcloud[np.abs(kcloud[:, 2] - knee.z) < 0.08] if len(kcloud) else kcloud  # not the tunic or tassets above
        ncol, nrow = 12, 5
        cth = np.linspace(0, 2 * math.pi, ncol, endpoint=False)
        F, S, U = np.array(tuple(front)), np.array(tuple(out_side)), np.array(tuple(-axis))
        cup = np.zeros((nrow, ncol, 3))
        for j, th in enumerate(cth):
            wing = max(0.0, math.cos(th)) ** 2  # th = 0: towards the outer side
            phi_max = 1.0 + 0.5 * wing
            for i in range(nrow):
                ph = phi_max * i / (nrow - 1)
                d = F * math.cos(ph) + (S * math.cos(th) + U * math.sin(th)) * math.sin(ph)
                cup[i, j] = d
        dirs_c = cup.reshape(-1, 3)
        rc = _wrap(kcloud, knee, dirs_c, 0.018, 0.05, 0.3).reshape(nrow, ncol)  # clear of the trousers as the knee bends
        rc = np.minimum(rc, 0.075)  # a knee, not the thigh above it
        rc = np.maximum(_smooth_grid(rc, 2, wrap=True, outward=True), rc)
        kpts = np.array(tuple(knee)) + cup * rc[..., None]
        kpts[0] += F * 0.006  # a low boss on the kneecap
        guard = _mesh(f"knee_guard_{side}", [tuple(p) for p in kpts.reshape(-1, 3)], _grid_faces(nrow, ncol, wrap=True),
                      mat)
        bm = bmesh.new()  # the dome's pole: one point, not a fan of empty faces
        bm.from_mesh(guard.data)
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-5)
        bm.to_mesh(guard.data)
        bm.free()
        _flip_out(guard, knee)
        _lip(guard, 0.002)
        # the lames: narrow bands round the front of the leg, under the cup (on the calf, over the
        # greave's top) and over it (on the thigh)
        lth = np.linspace(-1.75, 1.75, 9)
        for name, a, b, z0, z1, bone, over in (
                (f"knee_guard_{side}", knee, ankle, knee.z - 0.045, knee.z - 0.08, chain[1], [g, guard]),
                (f"knee_lame_{side}", hip, knee, knee.z + 0.075, knee.z + 0.045, chain[0], [guard])):
            ax, fr, sd = _leg_frame(a, b)
            lcloud = own(_cloud([*under, *over], knee, 0.2, _body_points(made, m, chain[:2])))
            zz = [z0, (z0 + z1) / 2, z1]
            cs = [a + ax * ((a.z - z) / max(1e-6, -ax.z)) for z in zz]
            lp, lr, ld = _ring_loft(lcloud, cs, fr, sd, lth, 0.012, 0.045)
            lr = np.maximum(_smooth_grid(lr, 2, wrap=False, outward=True), lr)
            lr = np.repeat(lr.max(axis=0, keepdims=True), 3, axis=0)
            lr[1] += 0.003  # a rounded band
            lp = np.array([[np.array(tuple(c)) + d * rr for d, rr in zip(ld, row)] for c, row in zip(cs, lr)])
            band = _mesh(name + "_band", [tuple(p) for p in lp.reshape(-1, 3)], _grid_faces(3, len(lth)), mat)
            _flip_out(band, a + (b - a) * 0.5)
            if name == guard.name:  # the lower lame joins the cup: one piece on the calf
                bpy.ops.object.select_all(action="DESELECT")
                guard.select_set(True)
                band.select_set(True)
                bpy.context.view_layer.objects.active = guard
                bpy.ops.object.join()
            else:
                band.name = band.data.name = name
                out.append(_to_share(_one_bone(band, rig, bone), TRI_SHARE["greaves"] * 0.04))
        out.append(_to_share(_one_bone(guard, rig, chain[1]), TRI_SHARE["greaves"] * 0.14))
    return out


# --- head pieces ---

def _head_frame(made, m):
    """The head: (centre, half width, depth to the front and to the back, eye height, top, chin)."""
    head = _body_points(made, m, ["head"])
    eyes = _eye_centres(made)
    eye_z = float(np.mean([e[2] for e in eyes])) if eyes else float(head[:, 2].mean())
    cx = 0.0
    cy = float(np.median(head[:, 1]))
    top = float(head[:, 2].max())
    chin = float(head[:, 2].min())
    return {"centre": Vector((cx, cy, (eye_z + top) / 2)), "eye_z": eye_z, "top": top, "chin": chin,
            "half_w": float(np.abs(head[:, 0]).max()), "front": float(head[:, 1].min()), "back": float(head[:, 1].max())}


def _rim(hf, front, side_, back):
    """A rim's height round the head, by direction: `front`, `side_`, `back` are heights above the
    eyes at the front, the sides (over the ears) and the back."""
    def z(direction):
        d = Vector(direction)
        a = math.atan2(d.x, -d.y)  # 0 at the front, pi at the back
        t = abs(a) / math.pi
        h = front + (side_ - front) * min(1.0, t * 2) if t < 0.5 else side_ + (back - side_) * (t - 0.5) * 2
        return hf["eye_z"] + h
    return z


def _cap_dome(name, made, m, cloud, rim_fn, gap, mat, rows=9, cols=24, extra=None, cone=0.3, scale=None):
    """A dome over the head down to its rim (rim_fn: the rim height in each direction), each column
    ending where it meets the rim. extra(direction, share down): more distance off the head there;
    scale(direction, z): how much of its radius the shell keeps there (a helmet narrows to the chin)."""
    hf = _head_frame(made, m)
    centre = hf["centre"]
    fine = np.linspace(0.0, 2.7, 46)
    thetas = np.linspace(0, 2 * math.pi, cols, endpoint=False)
    # the head's radius in every direction; below the rim (the face, the chin) each column keeps its
    # radius at the rim, so the face never drags the shell out where it ends
    c0 = np.array(tuple(centre))
    dirs = np.stack([np.stack([np.array((math.sin(ph) * math.sin(th), -math.sin(ph) * math.cos(th), math.cos(ph)))
                               for th in thetas]) for ph in fine])
    r = _wrap(cloud, centre, dirs.reshape(-1, 3), gap, 0.07, cone).reshape(len(fine), len(thetas))
    for j, th in enumerate(thetas):
        rim_z = rim_fn(Vector((math.sin(th), -math.cos(th), 0.0)))
        z = c0[2] + dirs[:, j, 2] * r[:, j]
        below = np.where(z < rim_z - 0.01)[0]
        if len(below):
            r[below[0]:, j] = r[max(below[0] - 1, 0), j]
    r = _smooth_grid(r, 4, True, outward=False)
    full = c0 + dirs * r[..., None]
    columns = []
    for j, th in enumerate(thetas):
        horiz = Vector((math.sin(th), -math.cos(th), 0.0))
        col = full[:, j, :].copy()
        if scale is not None:
            c = np.array(tuple(centre))
            for i in range(len(col)):
                f = scale(horiz, col[i, 2])
                col[i, :2] = c[:2] + (col[i, :2] - c[:2]) * f
        rim_z = rim_fn(horiz)
        below = np.where(col[:, 2] <= rim_z)[0]
        last = below[0] if len(below) else len(col) - 1
        # the column's length to the rim, then `rows` points evenly along it
        seg = np.linalg.norm(np.diff(col[: last + 1], axis=0), axis=1)
        if last > 0 and col[last - 1, 2] > rim_z:  # end exactly on the rim
            t = (col[last - 1, 2] - rim_z) / max(col[last - 1, 2] - col[last, 2], 1e-9)
            col[last] = col[last - 1] + (col[last] - col[last - 1]) * t
            seg = np.linalg.norm(np.diff(col[: last + 1], axis=0), axis=1)
        s = np.concatenate([[0.0], np.cumsum(seg)])
        want = np.linspace(0.0, s[-1], rows)
        pts = np.stack([np.interp(want, s, col[: last + 1, k]) for k in range(3)], axis=1)
        if extra is not None:
            for i in range(rows):
                d = pts[i] - np.array(tuple(centre))
                pts[i] += d / max(np.linalg.norm(d), 1e-9) * extra(horiz, i / (rows - 1))
        columns.append(pts)
    pts = np.stack(columns, axis=1)
    flat = [tuple(p) for row in pts[1:] for p in row]
    verts = [tuple(pts[0].mean(axis=0))] + flat
    faces = [(0, 1 + (j + 1) % cols, 1 + j) for j in range(cols)]
    faces += [tuple(1 + i for i in f) for f in _grid_faces(rows - 1, cols, wrap=True)]
    obj = _mesh(name, verts, faces, mat)
    _flip_out(obj, centre)
    return obj, pts, hf


def _ring_mesh(rings, cap_top=True):
    """Verts and faces of stacked rings (each the same count), capped with a vertex at the top."""
    n = len(rings[0])
    verts = [tuple(p) for ring in rings for p in ring]
    faces = _grid_faces(len(rings), n, wrap=True)
    if cap_top:
        verts.append(tuple(np.mean(rings[-1], axis=0)))
        top = len(verts) - 1
        base = (len(rings) - 1) * n
        faces += [(base + j, base + (j + 1) % n, top) for j in range(n)]
    return verts, faces


def _head_ring(made, m, cloud, z, gap, n=32):
    """The ring round the head at height z, `gap` outside the head's points there."""
    hf = _head_frame(made, m)
    c = Vector((0.0, (hf["front"] + hf["back"]) / 2, z))
    band = cloud[np.abs(cloud[:, 2] - z) < 0.02]
    dirs = [(math.sin(2 * math.pi * j / n), -math.cos(2 * math.pi * j / n), 0.0) for j in range(n)]
    r = _wrap(band, c, dirs, gap, 0.07, cone=0.35)
    arr = np.array(tuple(c)) + np.array(dirs) * r[:, None]
    rad = arr - np.array(tuple(c))
    ln0 = np.maximum(np.linalg.norm(rad, axis=1), 1e-9)
    ln = ln0.copy()
    for _ in range(3):  # smooth round the ring, never inwards
        ln = np.maximum(ln, (np.roll(ln, 1) + 2 * ln + np.roll(ln, -1)) / 4)
    return np.array(tuple(c)) + rad / ln0[:, None] * ln[:, None], c, hf


# helmets with an open face whose edge sits above the brows: the rim's height above the eyes at the
# front, the sides and the back. bare: a plain skull cap, no nose bar; kettle: a brimmed war hat
HELMET_ABOVE_BROWS = {"bare": (0.05, 0.015, -0.02), "kettle": (0.055, 0.03, 0.0)}
KETTLE_BRIM, KETTLE_DROP = 0.065, 0.03  # how far out and down a kettle hat's brim reaches


def _helmet(spec, made, m, rig, trees, colour, mat):
    material = spec.get("material", "plate")
    gap, thick = (0.012, 0.0032) if material == "plate" else (0.012, 0.0045)
    details = spec.get("details", "open")
    closed = details == "closed"
    hf = _head_frame(made, m)
    below_eye = hf["eye_z"] - hf["chin"]
    if closed:  # the whole head to under the chin, the nape covered
        rim = _rim(hf, -below_eye - 0.012, -below_eye - 0.01, -below_eye + 0.005)
    elif details in HELMET_ABOVE_BROWS:  # a skull cap whose front edge sits above the brows
        rim = _rim(hf, *HELMET_ABOVE_BROWS[details])
    else:       # a skull over the brow, the ears and the back of the head
        rim = _rim(hf, 0.035, 0.012, -0.02)
    narrow = (lambda d, z: 1.0 - 0.12 * _step(hf["eye_z"] - z, 0.0, below_eye)) if closed else None
    # a helmet's crown rises to a low point (a round skull cap reads as a bowl, not a helm)
    crown = lambda d, t: 0.03 * max(0.0, 1.0 - t / 0.55) ** 2
    obj, pts, _ = _cap_dome("helmet", made, m, trees, rim, gap, mat, rows=11, cols=28, cone=0.22, scale=narrow,
                            extra=crown)
    edge = np.array([tuple(p) for p in pts[-1]], dtype=float)  # the rim, before the slit and the lip
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    if closed:  # the eye slit: a band across the front at the eyes
        slit = [f for f in bm.faces if abs(f.calc_center_median().z - (hf["eye_z"] + 0.004)) < 0.011
                and f.calc_center_median().y < hf["centre"].y - 0.04
                and abs(math.atan2(f.calc_center_median().x, hf["centre"].y - f.calc_center_median().y)) < 1.05]
        bmesh.ops.delete(bm, geom=slit, context="FACES")
        # a ridge down the middle of the face
        for v in bm.verts:
            if v.co.y < hf["centre"].y and abs(v.co.x) < 0.02:
                v.co.y -= 0.005 * (1 - abs(v.co.x) / 0.02)
    bm.to_mesh(obj.data)
    bm.free()
    _lip(obj, 0.003)
    _thicken_later(obj, thick)
    out = [obj]
    if details == "kettle":  # a kettle hat: a brim all round, sloping down and out from the rim
        mid = np.array(tuple(hf["centre"]))
        rad = edge - mid
        unit = rad / np.maximum(np.linalg.norm(rad[:, :2], axis=1), 1e-6)[:, None]
        unit[:, 2] = 0.0
        rings = [edge - unit * 0.004] + [edge + unit * KETTLE_BRIM * t - np.array([0, 0, KETTLE_DROP * t])
                                         for t in (0.5, 1.0)]
        brim = _mesh("helmet_brim", [tuple(p) for r in rings for p in r], _grid_faces(3, len(edge), wrap=True), mat)
        _flip_out(brim, hf["centre"])
        _lip(brim, 0.002)
        _thicken_later(brim, thick)
        out.append(brim)
    if details == "open":  # the nose bar, from the brow to the tip of the nose
        face_trees = trees
        bm = bmesh.new()
        top_z, low_z = rim(Vector((0, -1, 0))) + 0.01, hf["eye_z"] - 0.045
        prev = None
        for k, z in enumerate(np.linspace(top_z, low_z, 6)):
            row = face_trees[(np.abs(face_trees[:, 2] - z) < 0.008) & (np.abs(face_trees[:, 0]) < 0.014)]
            y = (float(row[:, 1].min()) if len(row) else hf["front"]) - (0.013 - 0.007 * k / 5)
            w = 0.007 - 0.0025 * k / 5
            ring = [bm.verts.new((x, y + dy, z)) for x, dy in ((-w, 0), (w, 0), (w, -thick * 1.6), (-w, -thick * 1.6))]
            if prev:
                for i in range(4):
                    bm.faces.new((prev[i], prev[(i + 1) % 4], ring[(i + 1) % 4], ring[i]))
            else:
                bm.faces.new(ring[::-1])
            prev = ring
        bm.faces.new(prev)
        me = bpy.data.meshes.new("helmet_nasal")
        bm.to_mesh(me)
        bm.free()
        nasal = bpy.data.objects.new("helmet_nasal", me)
        bpy.context.scene.collection.objects.link(nasal)
        me.materials.append(mat)
        out.append(nasal)
    for o in out:
        _one_bone(o, rig, "head")
        _to_share(o, TRI_SHARE["helmet"] * (0.9 if o.name == "helmet" else 0.1) if len(out) > 1 else TRI_SHARE["helmet"])
    return out, rim


def _hat(spec, made, m, rig, trees, colour, mat):
    kind = spec["type"]
    hf = _head_frame(made, m)
    out = []
    if kind in ("beanie", "cap"):
        rim = _rim(hf, 0.045, 0.005, -0.03) if kind == "beanie" else _rim(hf, 0.06, 0.035, 0.012)
        cuff = (lambda d, t: 0.006 * _step(np.array(t), 0.75, 0.9)) if kind == "beanie" else None
        dome, pts, _ = _cap_dome(kind, made, m, trees, rim, 0.007, mat, rows=9, cols=24, extra=cuff)
        _thicken_later(dome, 0.003)
        out.append(dome)
        if kind == "cap":  # the peak: a curved plate out from the front of the rim
            front = [p for p in pts[-1] if p[1] < hf["centre"].y - 0.02]
            front.sort(key=lambda p: p[0])
            rows = []
            for k, depth in enumerate((0.0, 0.035, 0.07)):
                rows.append([(p[0] * (1 - 0.15 * k / 2), p[1] - depth * (1 - (p[0] / 0.1) ** 2 * 0.4),
                              p[2] - 0.006 * k - 0.012 * (k / 2) ** 2) for p in front])
            verts = [v for r in rows for v in r]
            peak = _mesh("cap_peak", verts, _grid_faces(len(rows), len(front)), mat)
            _thicken_later(peak, 0.004)
            out.append(peak)
        rim_fn = rim
    else:  # a crown and a brim all round (a brimmed hat; a pointed hat's crown is a tall bent cone)
        z0 = hf["eye_z"] + 0.055
        ring, c, _ = _head_ring(made, m, trees, z0, 0.012)
        rim_fn = lambda d: z0
        rings = [ring]
        height = (hf["top"] - z0) + (0.06 if kind == "brimmed_hat" else 0.36)
        steps = 6 if kind == "brimmed_hat" else 12
        for k in range(1, steps + 1):
            t = k / steps
            if kind == "brimmed_hat":
                shrink, lean = 1.0 - 0.1 * t, 0.0
            else:
                shrink, lean = (1.0 - t) ** 1.25 * 0.98 + 0.02, 0.12 * t ** 2.2
            cz = Vector((0.0, c.y + lean, z0 + height * t))
            rings.append(np.array(tuple(cz)) + (ring - np.array(tuple(c))) * shrink * np.array([1, 1, 0]))
        verts, faces = _ring_mesh(rings)
        crown = _mesh(kind, verts, faces, mat)
        bm = bmesh.new()
        bm.from_mesh(crown.data)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        bm.to_mesh(crown.data)
        bm.free()
        _thicken_later(crown, 0.003)
        out.append(crown)
        wide = 0.07 if kind == "brimmed_hat" else 0.085
        rad = ring - np.array(tuple(c))
        unit = rad / np.linalg.norm(rad[:, :2], axis=1)[:, None]
        brim_rings = [ring - unit * 0.006, ring + unit * wide * 0.5, ring + unit * wide]
        brim_rings[2] = brim_rings[2] + np.array([0, 0, 0.008])  # its edge turned up a little
        bverts = [tuple(p) for r in brim_rings for p in r]
        brim = _mesh(f"{kind}_brim", bverts, _grid_faces(3, len(ring), wrap=True), mat)
        _thicken_later(brim, 0.004)
        out.append(brim)
    for o in out:
        _one_bone(o, rig, "head")
        _to_share(o, TRI_SHARE[kind] // max(1, len(out)))
    return out, rim_fn


def _trim_hair(pieces, rim_fn, hf, closed=False):
    """Hair under a hat or a helmet: every hair face above the rim is taken away (a closed helmet
    takes the beard as well)."""
    for name, obj in list(pieces.items()):
        base = name.split(".")[0]
        if not base.startswith(("hair", "ponytail", "bun")):
            continue
        if base.startswith(("hair_beard", "hair_moustache")) and not closed:
            continue
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        gone = []
        for f in bm.faces:
            c = f.calc_center_median()
            d = Vector((c.x, c.y - hf["centre"].y, 0.0))
            if d.length > 0.22:
                continue
            if closed or c.z > rim_fn(d if d.length > 1e-6 else Vector((0, -1, 0))) - 0.004:
                gone.append(f)
        if gone:
            bmesh.ops.delete(bm, geom=gone, context="FACES")
            bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
        bm.to_mesh(obj.data)
        bm.free()
        obj.data.update()
        if not obj.data.polygons:
            bpy.data.objects.remove(obj)
            del pieces[name]


# --- a cape ---

CAPE_HEM = {"knee": lambda m: m.knee - 0.03, "midi": lambda m: m.knee - 0.45 * (m.knee - m.ankle),
            "long": lambda m: m.ankle + 0.07}
CAPE_U, CAPE_V = "mg_cape_u", "mg_cape_v"  # across the cape (0 its left edge .. 1 its right), down it


def cape(spec, made, m, rig, under, colour, body):
    """A cape from the shoulders to its hem: wrapped over the shoulders to a clasp under the throat,
    then hanging behind the arms, at every point at least as far out as the widest part above it
    (the shoulder blades, the seat), flaring a little to the hem. Its chains are planned from
    CAPE_U and CAPE_V (physics_bake)."""
    trees = _trees([body, *under])
    hem = CAPE_HEM.get(spec.get("length", "midi"), CAPE_HEM["midi"])(m)
    top = m.neck - 0.03
    cy = float(m.bones["spine_03"][0][1])
    # made at its triangle share (thickened: about 4 (rows-1)(cols-1) triangles), so the export never
    # thins it and smooths its folds away
    rows, cols = 13, 31
    zs = np.concatenate([np.linspace(top, m.neck - 0.08, 3), np.linspace(m.neck - 0.12, hem, rows - 3)])
    pts = np.zeros((rows, cols, 3))
    radii = np.zeros((rows, cols))
    angles = np.zeros((rows, cols))
    for i, z in enumerate(zs):
        # the top three rows wrap over the shoulders towards the front; below they stay behind the arms
        span = math.radians(236 - 66 * min(1.0, i / 3))
        for j in range(cols):
            a = math.pi + (j / (cols - 1) - 0.5) * span  # pi: straight behind (+Y)
            d = Vector((math.sin(a), -math.cos(a), 0.0))
            centre = Vector((0.0, cy, float(z)))
            r = _outermost(trees, centre, d, 0.34)
            radii[i, j] = (r if r is not None else 0.12) + 0.022
            angles[i, j] = a
    # hang: never narrower than the widest point above (per column), then a flare to the hem
    for j in range(cols):
        radii[3:, j] = np.maximum.accumulate(np.maximum(radii[3:, j], radii[2, j] * 0.97))
    flare = np.linspace(0.0, 1.0, rows - 3) ** 1.3 * 0.05
    radii[3:] += flare[:, None]
    for _ in range(2):  # smooth across, never in (the ends are the cape's edges: not wrapped round)
        pad = np.pad(radii, ((0, 0), (1, 1)), mode="edge")
        radii = np.maximum(radii, (pad[:, :-2] + 2 * pad[:, 1:-1] + pad[:, 2:]) / 4)
    for i, z in enumerate(zs):
        for j in range(cols):
            a = angles[i, j]
            pts[i, j] = (math.sin(a) * radii[i, j], cy - math.cos(a) * radii[i, j], z)
    # the folds a heavy wool cape falls in: six rounded ridges out from the back with sharp creases
    # between them, of uneven size, flat at the shoulder blades and growing to the hem (so the hem
    # waves); never in, so nothing under it shows through
    u_ = np.linspace(0, 1, cols)
    warp = u_ + 0.035 * np.sin(u_ * math.pi * 2.3 + 0.4)  # folds of uneven width
    ridge = np.abs(np.sin(warp * math.pi * 6.0)) ** 0.55  # round on the outside, a crease between
    ridge *= 0.8 + 0.2 * np.sin(u_ * math.pi * 4.7 + 1.3)  # of uneven depth
    ridge *= _step(u_, 0.0, 0.08) * _step(1.0 - u_, 0.0, 0.08)  # the front edges hang plain
    wave = ridge
    depth = np.concatenate([np.zeros(3), np.linspace(0.0, 1.0, rows - 3) ** 0.8]) * 0.075
    for i in range(rows):
        for j in range(cols):
            a = angles[i, j]
            pts[i, j, 0] += math.sin(a) * wave[j] * depth[i]
            pts[i, j, 1] -= math.cos(a) * wave[j] * depth[i]
    verts = [tuple(p) for row in pts for p in row]
    mat = cloth_material("cape", colour, "wool", {"seams": False}, m)
    obj = _mesh("cape", verts, _grid_faces(rows, cols), mat)
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    if bm.faces and bm.faces[len(bm.faces) // 2].normal.dot(Vector((0, 1, 0))) < 0:  # outward is away from the back
        bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
    bm.to_mesh(obj.data)
    bm.free()
    u = np.tile(np.linspace(0.0, 1.0, cols), rows)
    v = np.repeat(np.linspace(0.0, 1.0, rows), cols)
    _put(obj.data, CAPE_U, u)
    _put(obj.data, CAPE_V, v)
    _put(obj.data, REST, _coords(obj.data), "v")
    _thicken(obj, 0.004)
    _one_bone(obj, rig, "spine_03")
    _to_share(obj, TRI_SHARE["cape"])
    out = [obj]
    # the clasp: a round brooch on each front corner and a short chain between them
    metal = gear_material("cape_clasp", "#b08d57", "plate")
    bm = bmesh.new()
    left, right = Vector(pts[0, 0]), Vector(pts[0, -1])
    for p in (left, right):
        n = Vector((p.x, p.y - cy, 0.0)).normalized()
        _disc(bm, p + n * 0.004, n, 0.016, 0.005, 0, lambda q: None, seg=12)
    me = bpy.data.meshes.new("cape_clasp")
    bm.to_mesh(me)
    bm.free()
    _ring_tube_obj = bmesh.new()
    _ring_tube_obj.from_mesh(me)
    _ring_tube(_ring_tube_obj, [left + Vector((0, -0.006, -0.012)), (left + right) / 2 + Vector((0, -0.02, -0.03)),
                                right + Vector((0, -0.006, -0.012))], 0.0025, closed=False)
    _ring_tube_obj.to_mesh(me)
    _ring_tube_obj.free()
    clasp = bpy.data.objects.new("cape_clasp", me)
    bpy.context.scene.collection.objects.link(clasp)
    me.materials.append(metal)
    out.append(_one_bone(clasp, rig, "spine_03"))
    return out


# --- bags ---

def _rounded_box(name, centre, size, mat, bevel=0.015):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=tuple(centre))
    obj = bpy.context.active_object
    obj.name = name
    obj.data.name = name
    obj.scale = tuple(size)
    bpy.ops.object.transform_apply(scale=True)
    mod = obj.modifiers.new("round", "BEVEL")
    mod.width, mod.segments = bevel, 2
    helpers.apply_modifiers(obj)
    obj.data.materials.append(mat)
    for p in obj.data.polygons:
        p.use_smooth = True
    return obj


def _strap(name, trees, path, mat, width=0.035, thick=0.004, out=0.006):
    """A strap laid over what is under it: each point of `path` (around an axis point, a direction)
    is cast onto the outermost surface and lifted `out` off it."""
    bm = bmesh.new()
    prev = None
    pts = []
    for centre, d in path:
        r = _outermost(trees, centre, d, 0.4)
        if r is None:
            continue
        pts.append((Vector(centre) + Vector(d).normalized() * (r + out), Vector(d).normalized()))
    for k, (p, n) in enumerate(pts):
        nxt = pts[min(k + 1, len(pts) - 1)][0] - pts[max(k - 1, 0)][0]
        side = nxt.cross(n).normalized() * width / 2 if nxt.length > 1e-6 else Vector((width / 2, 0, 0))
        ring = [bm.verts.new(p - side), bm.verts.new(p + side), bm.verts.new(p + side + n * thick),
                bm.verts.new(p - side + n * thick)]
        if prev:
            for i in range(4):
                bm.faces.new((prev[i], prev[(i + 1) % 4], ring[(i + 1) % 4], ring[i]))
        prev = ring
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    me.materials.append(mat)
    return obj


def _bag(spec, made, m, rig, under, colour, body):
    trees = _trees([body, *under])
    mat = gear_material(spec["type"], colour, "leather" if spec["type"] == "satchel" else "cotton")
    cy = float(m.bones["spine_03"][0][1])
    out = []
    if spec["type"] == "backpack":
        z = (m.neck + m.waist) / 2 - 0.03
        back = _outermost(trees, Vector((0, cy, z)), Vector((0, 1, 0)), 0.4) or 0.12
        pack = _rounded_box("backpack", (0.0, cy + back + 0.075, z), (0.3, 0.14, 0.4), mat, 0.04)
        out.append(_one_bone(pack, rig, "spine_03"))
        for sign in (1.0, -1.0):
            path = []
            for k in range(9):
                t = k / 8  # from the pack's top, over the shoulder, down the front to under the arm
                a = math.pi * (1.0 - t * 0.92)
                x = sign * (0.085 + 0.02 * math.sin(t * math.pi))
                zz = m.neck - 0.02 - (1 - math.sin(a)) * 0.0 + (math.sin(t * math.pi) * 0.04) - t * t * 0.2
                path.append((Vector((x, cy, zz)), Vector((0.0, -math.cos(a), math.sin(a)))))
            out.append(_one_bone(_strap(f"backpack_strap_{'l' if sign > 0 else 'r'}", trees, path, mat), rig, "spine_03"))
    else:  # a satchel on the left hip, its strap across the body from the right shoulder
        z = m.hip_joint + 0.02
        hip = _outermost(trees, Vector((0, float(m.bones["pelvis"][0][1]), z)), Vector((1, 0, 0)), 0.4) or 0.17
        bag = _rounded_box("satchel", (hip + 0.05, float(m.bones["pelvis"][0][1]) - 0.02, z), (0.08, 0.26, 0.2), mat, 0.02)
        out.append(_one_bone(bag, rig, "pelvis"))
        path = []
        for k in range(15):
            t = k / 14
            zz = m.neck - 0.01 + (z + 0.1 - (m.neck - 0.01)) * t
            x = -0.11 + (hip + 0.03 + 0.11) * t
            path.append((Vector((x * 0.6, cy, zz)), Vector((x, -0.18, 0.12 * (1 - t) + 0.0)).normalized()))
        out.append(_one_bone(_strap("satchel_strap", trees, path, mat, 0.03), rig, "spine_03"))
    for o in out:
        _to_share(o, TRI_SHARE[spec["type"]] // len(out))
    return out


def gear(spec, made, m, rig, pieces, body, colour):
    """One piece of armour, a cape, a hat or a helmet, gloves or a bag over what is worn (pieces:
    {name: object} so far). Returns (objects, the hair rim (a hat's or helmet's) or None)."""
    under = [o for o in pieces.values() if o.type == "MESH" and not o.name.startswith(("hair", "ponytail", "bun",
                                                                                     "brows", "glasses"))]
    material = spec.get("material", "cotton")
    t = spec["type"]
    mat = gear_material(t, colour, material if t in ("cuirass", "pauldrons", "gauntlets", "greaves", "helmet")
                        else "wool")
    if t == "cuirass":
        return _cuirass(spec, made, m, rig, under, colour, mat), None
    if t == "pauldrons":
        return _pauldrons(spec, made, m, rig, under, colour, mat, body), None
    if t == "gauntlets":
        return _gauntlets(spec, made, m, rig, under, colour, mat), None
    if t == "gloves":
        return _gauntlets(spec, made, m, rig, under, colour, mat, gloves_only=True), None
    if t == "greaves":
        return _greaves(spec, made, m, rig, under, colour, mat, body), None
    if t == "cape":
        return cape(spec, made, m, rig, under, colour, body), None
    if t in ("backpack", "satchel"):
        return _bag(spec, made, m, rig, under, colour, body), None
    if t in ("helmet", "cap", "beanie", "brimmed_hat", "pointed_hat"):
        # the head's own points (the hair under it is trimmed away): what a hat or a helmet sits over
        trees = _body_points(made, m, ["head"])
        if t == "helmet":
            objs, rim = _helmet(spec, made, m, rig, trees, colour, mat)
        else:
            knit = gear_material(t, colour, "knit" if t == "beanie" else "wool" if "hat" in t else "cotton")
            objs, rim = _hat(spec, made, m, rig, trees, colour, knit)
        return objs, rim
    return [], None


# --- tusks ---

def tusks(made, m, rig, colour="#e8dfc4"):
    """An orc's two lower tusks: short curved cones rising from inside the lower lip near the mouth's
    corners, past the upper lip. They move with the lower lip (character_body.FOLLOW_SKIN)."""
    hf = _head_frame(made, m)
    v = m.v
    lips = _lips_mask(made)
    if lips is not None and lips.any():
        lp = v[lips]
        mouth_z = float(np.median(lp[:, 2]))
        half = float(np.percentile(np.abs(lp[:, 0]), 95))
        front = float(lp[np.abs(lp[:, 0]) < 0.6 * half, 1].min()) if (np.abs(lp[:, 0]) < 0.6 * half).any() else hf["front"]
    else:
        mouth_z = hf["eye_z"] - 0.55 * (hf["eye_z"] - hf["chin"])
        half, front = 0.024, hf["front"] + 0.02
    bm = bmesh.new()
    for sign in (1.0, -1.0):
        base = Vector((sign * 0.72 * half, front + 0.011, mouth_z - 0.012))
        prev = None
        for k in range(5):
            t = k / 4
            r = 0.0052 * (1 - t) + 0.0009
            c = base + Vector((sign * 0.003 * t, -0.008 * t * t - 0.004 * t, 0.032 * t))
            ring = [bm.verts.new(c + Vector((r * math.cos(a), r * math.sin(a) * 0.85, 0)))
                    for a in np.linspace(0, 2 * math.pi, 8, endpoint=False)]
            if prev:
                for j in range(8):
                    bm.faces.new((prev[j], prev[(j + 1) % 8], ring[(j + 1) % 8], ring[j]))
            else:
                bm.faces.new(ring[::-1])
            prev = ring
        tip = bm.verts.new(c + Vector((0, -0.001, 0.003)))
        for j in range(8):
            bm.faces.new((prev[j], prev[(j + 1) % 8], tip))
    me = bpy.data.meshes.new("tusks")
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new("tusks", me)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(cb._material("tusks", colour, roughness=0.4, specular=0.5))
    for p in me.polygons:
        p.use_smooth = True
    obj[cb.KEEP_DETAIL] = True
    return [_rigid(obj, rig)]


def cord_belt(robe, m, rig, colour="#8a7350"):
    """A robe's rope belt: a cord round the waist over the robe, knotted at the front with its two
    ends hanging down; it hides where the robe's body meets its skirt."""
    co = _coords(robe.data)
    region = _get(robe.data, REGION, "i")
    torso = (region == 0) if region is not None else np.abs(co[:, 0]) < 0.22  # not the sleeves beside it
    co = co[torso]
    z = float(co[:, 2].min()) + 0.02
    band = co[np.abs(co[:, 2] - z) < 0.02]
    if len(band) < 12:
        return []
    cy = float(m.bones["pelvis"][0][1])
    dirs = [(math.sin(2 * math.pi * j / 28), -math.cos(2 * math.pi * j / 28), 0.0) for j in range(28)]
    r = _wrap(band, Vector((0.0, cy, z)), dirs, 0.006, 0.1, cone=0.25)
    ring = [Vector((d[0] * ri, cy + d[1] * ri, z)) for d, ri in zip(dirs, r)]
    bm = bmesh.new()
    _ring_tube(bm, ring, 0.0075, closed=True, seg=8)
    knot = ring[0] + Vector((0.035, -0.004, 0.0))
    for dx, length in ((0.0, 0.26), (0.03, 0.22)):
        top = knot + Vector((dx, -0.006, -0.005))
        _ring_tube(bm, [top, top + Vector((0.004, -0.01, -length * 0.5)), top + Vector((0.008, -0.012, -length))],
                   0.0065, closed=False, seg=8)
    me = bpy.data.meshes.new("robe_belt")
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new("robe_belt", me)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(gear_material("robe_belt", colour, "cotton"))
    for p in me.polygons:
        p.use_smooth = True
    return [_to_share(_one_bone(obj, rig, "spine_01"), 500)]


# --- pieces built from scratch by the build team -------------------------------------------------

GRIP_COLOUR = "#3b2416"  # a steel piece's grip: dark-brown leather wrap
INSIDE_COLOUR = "#0b0b0c"  # a worn piece's inside: dark, so a helm's slit and holes read as openings
GRIP_HALF = 0.055  # the grip in the fist: this far each way along Z from the origin ...
GRIP_RADIUS = 0.024  # ... and this close to the Z axis (a guard and a pommel are wider)


def fit_scale(size, most):
    """How much a worn piece of `size` [w, d, h] is shrunk to fit within `most` (1.0: it fits)."""
    if not most:
        return 1.0
    return min([1.0] + [float(b) / float(a) for a, b in zip(size, most) if float(a) > 1e-6])


def grip_faces(centres):
    """Of a held piece's face centres (its own frame), those of the grip inside the fist."""
    c = np.asarray(centres, dtype=float).reshape(-1, 3)
    return (np.abs(c[:, 2]) <= GRIP_HALF) & (np.hypot(c[:, 0], c[:, 1]) <= GRIP_RADIUS)


def inside_faces(centres, normals):
    """Of a worn piece's faces, those that face in, towards the middle of the piece (a helm's lining)."""
    c = np.asarray(centres, dtype=float).reshape(-1, 3)
    n = np.asarray(normals, dtype=float).reshape(-1, 3)
    if not len(c):
        return np.zeros(0, dtype=bool)
    mid = (c.min(axis=0) + c.max(axis=0)) / 2
    return np.einsum("ij,ij->i", n, mid - c) > 0


def _piece_material(spec):
    """The main material of a built piece: brushed steel, leather, cloth, wood or a plain colour."""
    from . import materials
    kind = spec.get("material") or ("plate" if not spec.get("colour") else "plain")
    colour = spec.get("colour") or (PLATE_COLOUR if kind == "plate" else "#8a7a66")
    if kind in ("plate", "leather"):
        return gear_material(spec["name"], colour, kind)
    if kind == "cloth":
        return gear_material(spec["name"], colour, "cotton")
    if kind == "wood":
        return materials.wood(_rgb(colour), name=spec["name"])
    return cb._material(spec["name"], colour, roughness=0.45)


def _face_table(me):
    n = len(me.polygons)
    centres, normals = np.empty(n * 3), np.empty(n * 3)
    me.polygons.foreach_get("center", centres)
    me.polygons.foreach_get("normal", normals)
    return centres.reshape(-1, 3), normals.reshape(-1, 3)


def attach_piece(obj, rig, m, spec):
    """A piece a builder made (its own frame: a held piece has its grip's centre at the origin and
    the grip along +Z, its front (a blade's edge, a barrel) towards -Y; a worn piece is built about
    its bone's joint in the rest pose, Z up, front -Y) moved onto its bone and skinned wholly to it.
    A worn piece bigger than spec["max_m"] (the body round its bone and a little room) is shrunk
    about its middle to fit. Materials from the sheet (spec["material"], "colour", "grip_colour"):
    a steel or wooden held piece's grip gets a leather wrap, a worn piece a dark inside.
    mirror: a copy on the bone's _l twin, mirrored across the body's middle. Returns the objects."""
    bone = spec["bone"]
    obj.name = spec["name"]
    me = obj.data
    co = _coords(me)
    if not spec.get("held") and len(co) and spec.get("max_m"):
        low, high = co.min(axis=0), co.max(axis=0)
        k = fit_scale(high - low, spec["max_m"])
        if k < 1.0:
            mid = (low + high) / 2
            co = (co - mid) * k + mid
            me.vertices.foreach_set("co", co.ravel())
            me.update()
    if not me.materials:  # a builder sets no materials: they come from the sheet
        me.materials.append(_piece_material(spec))
        centres, normals = _face_table(me)
        second = None
        if spec.get("held") and spec.get("material") in ("plate", "wood"):
            second, extra = grip_faces(centres), gear_material(f"{spec['name']}_grip",
                                                               spec.get("grip_colour") or GRIP_COLOUR, "leather")
        elif not spec.get("held") and spec.get("material") in ("plate", "leather"):
            second, extra = inside_faces(centres, normals), cb._material(f"{spec['name']}_inside", INSIDE_COLOUR,
                                                                          roughness=0.9, specular=0.1)
        if second is not None and second.any():
            me.materials.append(extra)
            me.polygons.foreach_set("material_index", second.astype(np.int32))
            me.update()
    co = _coords(me)
    if spec.get("held"):
        side = bone[-1]
        centre, grip, fwd, palm = _palm_frame(m, side)
        x = np.cross(-fwd, grip)  # local X, so (X, -fwd as Y, grip as Z) is right-handed
        rot = np.stack([x, -fwd, grip], axis=1)  # columns: where local X, Y, Z go
        co = co @ rot.T + centre
    else:
        co = co + np.array(m.bones[bone][0])
    me.vertices.foreach_set("co", co.ravel())
    me.update()
    out = [_one_bone(obj, rig, bone)]
    if spec.get("mirror") and bone.endswith("_r"):
        twin = obj.copy()
        twin.data = obj.data.copy()
        twin.name = spec["name"] + "_l"
        bpy.context.scene.collection.objects.link(twin)
        c2 = _coords(twin.data)
        c2[:, 0] *= -1
        twin.data.vertices.foreach_set("co", c2.ravel())
        twin.data.flip_normals()
        twin.data.update()
        out.append(_one_bone(twin, rig, bone[:-1] + "l"))
    for o in out:
        _to_share(o, int(spec.get("triangles") or 1500))
    return out


# --- the whole look ----------------------------------------------------------------------------------

BOOT_HEIGHT = {"ankle": 0.09, "calf": 0.2, "knee": 0.3}  # a boot's shaft top above the ankle bone, per length


def worn(g):
    """A garment of the look as the tools make it: its kind's defaults, then how the sheet says it is
    worn (an inner top's length, an outer top's closure, a leather jacket's details, a boot's height)."""
    spec = {**GARMENTS[g["type"]], **g}
    if g["type"] == "boots" and g.get("length") in BOOT_HEIGHT:
        spec["height"] = BOOT_HEIGHT[g["length"]]
    if spec["kind"] == "top" and g.get("length") in ("tucked", "long"):
        spec["hem"] = g["length"]
    if spec["kind"] == "top" and g.get("length") in ("tucked", "normal", "long"):
        spec.pop("length")
    if spec.get("open"):
        spec["closure"] = g.get("closure") or ("closed" if g["type"] in ("coat", "uniform_jacket") else "open")
    if g["type"] == "leather_jacket":
        biker = g.get("details", "biker") == "biker"
        spec.update(biker=biker, belt=biker, epaulettes=biker)
        spec["slant"] = biker and spec["closure"] != "open"
    if spec.get("closure") == "half":
        spec["lapel"] = min(float(spec.get("lapel", 0.12)), 0.2)
    elif spec.get("closure") == "closed":
        spec["lapel"] = float(spec.get("closed_v", 0.0) or 0.0) * 0.9
    return spec


def dress_up(look, made, rig, parts):
    """Put the look on the character built by character_body.build: returns {name: object} of
    every piece made, and how many body faces were hidden."""
    m = Map(made)
    made_parts = {}
    tint_scalp(parts.get("body"), made, m, look)  # before any of the body is hidden: its vertices are still all there
    every = [worn(g) for g in look.get("outfit") or [] if g.get("type") in GARMENTS]
    outfit = [g for g in every if g["kind"] not in GEAR_KINDS]
    worn_over = [g for g in every if g["kind"] in GEAR_KINDS]  # made last, over everything (gear())
    # made from the skin outwards, so each piece can be kept clear of what is worn under it: trousers,
    # then tops by how far off the skin their layer sits, then shoes
    rank = lambda g: (2 if g["kind"] == "shoes" else 0 if g["kind"] == "bottom" else 1, LAYERS[g["layer"]][0])
    if any(g["kind"] == "greaves" for g in worn_over):
        # under greaves the trousers close round the calf like hose, so the plate can hug the shin
        outfit = [{**g, "ease": 0.004, "fit": 0.2} if g["kind"] == "bottom" else g for g in outfit]
    if any(g["kind"] == "shoes" and float(g.get("height", 0)) > 0.06 for g in outfit):
        # over boots, trousers stop above the ankle: their hem rests on the boot's shaft, about 5 cm
        # above the ankle bone, and the shaft shows below it
        outfit = [{"drop": -0.075, **g} if g["kind"] == "bottom" else g for g in outfit]
    under = []  # (piece, kind) of what is already on
    for g in sorted(outfit, key=rank):
        # a top tucked in goes inside the trousers, so it is not kept clear of them
        beneath = tuple(o for o, k in under if not (g.get("hem") == "tucked" and k == "bottom"))
        for obj in garment(g, made, m, rig, g.get("colour", "#777777"), under=beneath):
            made_parts[obj.name] = obj
            if g["kind"] != "shoes":
                under.append((obj, g["kind"]))
    covers = outfit + [g for g in worn_over if g["kind"] == "hands"]
    hidden = hide_covered(parts["body"], made, m, covers) if covers else 0
    if look.get("hair"):
        for obj in hair({**look["hair"], "skin": look.get("skin")}, made, m, rig) + beard(look["hair"], made, m, rig):
            made_parts[obj.name] = obj
    if look.get("brows", {"colour": (look.get("hair") or {}).get("colour", "#2a1e16")}) is not None:
        brow_spec = look.get("brows") or {"colour": (look.get("hair") or {}).get("colour", "#2a1e16")}
        brow_spec = {**brow_spec, "toon": look.get("shading") == "toon"}
        for obj in brows(brow_spec, made, m, rig, parts.get("body")):
            made_parts[obj.name] = obj
    for acc in look.get("accessories") or []:
        if acc.get("type") == "glasses":
            for obj in glasses(acc, made, rig):
                made_parts[obj.name] = obj
    if look.get("tusks"):
        for obj in tusks(made, m, rig):
            made_parts[obj.name] = obj
    if "robe" in made_parts:
        for obj in cord_belt(made_parts["robe"], m, rig):
            made_parts[obj.name] = obj
    # armour, then gloves, the cape, a bag and what goes on the head, each over what is on already
    order = {k: i for i, k in enumerate(("greaves", "cuirass", "pauldrons", "hands", "back", "bag", "head"))}
    covered_head = None
    for g in sorted(worn_over, key=lambda g: order[g["kind"]]):
        bpy.context.view_layer.update()
        objs, rim = gear(g, made, m, rig, made_parts, parts.get("body"), g.get("colour", "#777777"))
        for obj in objs:
            settle_thickness(obj)  # every plate has its thickness before the next piece goes over it
            made_parts[obj.name] = obj
        if rim is not None:
            covered_head = (rim, g.get("type") == "helmet" and g.get("details") == "closed")
    if covered_head is not None:
        _trim_hair(made_parts, covered_head[0], _head_frame(made, m), closed=covered_head[1])
    bpy.context.view_layer.update()
    return {"pieces": made_parts, "hidden_faces": hidden}
