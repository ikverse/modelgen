"""A character's body and skeleton in the scene. Runs inside Blender only.

The body is the MakeHuman base mesh (CC0, as packaged by the Anny body model, assets_cc0/anny_body)
shaped by its macro targets the way Anny and MakeHuman blend them: age in years (newborn to 90),
sex, muscle, weight, height, proportions and ancestry, each target weighted by the product of its
sliders' interpolation coefficients. The skeleton is the 53-bone game-engine rig of that data (the
usual game skeleton: pelvis, spine_01..03, thigh_l, upperarm_l, fingers...), its joints placed from
the shaped mesh, its skin weights as MPFB2 painted them. numpy does the maths (Blender ships it).
It becomes what a game engine expects:

    <armature "rig">          the skeleton, tagged mg_rig, at the origin, feet on the floor
      body (mesh)             parented to it with an Armature modifier, one vertex group per bone,
                              tagged mg_part = "body"
      eyes (mesh)             the eyeballs, skinned to the head the same way, mg_part = "eyes"

Z is up, the character faces -Y (the studio's front), lengths in metres. Only the four strongest
weights per vertex are kept (what game engines blend), renormalised to sum to one.
"""

import gzip
import hashlib
import json
import math
import os

import bpy
import numpy as np
from mathutils import Euler, Vector

from . import helpers

RIG_KEY = "mg_rig"
RIG_NAME = "rig"
MAX_INFLUENCES = 4
RIG_FILE = "rigs/standard/rig.game_engine.json"
WEIGHTS_FILE = "rigs/standard/weights.game_engine.json"

# --- the body model ---------------------------------------------------------------------

# the macro sliders and their anchors: a target named by an anchor gets that anchor's coefficient
AGES = (("newborn", 0.0), ("baby", 1.0), ("child", 11.0), ("young", 25.0), ("old", 90.0))  # in years
LEVELS = {"muscle": ("minmuscle", "averagemuscle", "maxmuscle"),
          "weight": ("minweight", "averageweight", "maxweight"),
          "height": ("minheight", "maxheight"),
          "proportions": ("idealproportions", "uncommonproportions"),
          "cupsize": ("mincup", "averagecup", "maxcup"),
          "firmness": ("minfirmness", "averagefirmness", "maxfirmness")}
RACES = ("african", "asian", "caucasian")
# a newborn is the baby targets scaled down (Anny's empirical numbers, in its Z-up axes)
NEWBORN_SCALE = np.array([0.922, 0.922, 0.75])
NEWBORN_BLOCKS = 3.0  # universal, race and height targets each carry a full share of the newborn's scaling
# faces Anny removes from the base mesh (nudity edits), and the quads that close the gap
_DISCARD = set(range(1778, 1794)) | set(range(8450, 8466))
_CAPS = [[8437, 8438, 8439, 8440], [8436, 8437, 8440, 8441], [8435, 8436, 8441, 8442], [8434, 8435, 8442, 8443],
         [8449, 8434, 8443, 8444], [8448, 8449, 8444, 8445], [8447, 8448, 8445, 8446],
         [1762, 1771, 1770, 1763], [1763, 1770, 1769, 1764], [1764, 1769, 1768, 1765], [1765, 1768, 1767, 1766],
         [1762, 1777, 1772, 1771], [1777, 1776, 1773, 1772], [1776, 1775, 1774, 1773]]
EYE_GROUPS = ("helper-l-eye", "helper-r-eye")
HELPER_GROUPS = ("helper-tights", "helper-skirt", "helper-hair")


def _to_z_up(a):
    """MakeHuman's decimetres, Y up and facing +Z, to metres, Z up and facing -Y."""
    a = np.asarray(a, dtype=np.float64) * 0.1
    return np.stack([a[..., 0], -a[..., 2], a[..., 1]], axis=-1)


def interpolate(value, anchors):
    """Linear interpolation coefficients of value between increasing anchors (clamped)."""
    value = min(max(float(value), anchors[0]), anchors[-1])
    out = [0.0] * len(anchors)
    for i in range(1, len(anchors)):
        if value <= anchors[i] or i == len(anchors) - 1:
            lo, hi = anchors[i - 1], anchors[i]
            a = (value - lo) / (hi - lo) if hi > lo else 0.0
            out[i - 1], out[i] = 1.0 - a, a
            return out
    return out


def coefficients(body):
    """{anchor name: coefficient} for a body's sliders: age (years), female (0 male .. 1 female),
    muscle, weight, height, proportions, cupsize, firmness (0..1, 0.5 average) and ancestry
    (african, asian, caucasian: shares, normalised; equal when left out)."""
    c = dict(zip([a for a, _ in AGES], interpolate(body.get("age", 25.0), [y for _, y in AGES])))
    female = min(max(float(body.get("female", 0.5)), 0.0), 1.0)
    c["female"], c["male"] = female, 1.0 - female
    for name, keys in LEVELS.items():
        anchors = [i / (len(keys) - 1) for i in range(len(keys))]
        c.update(zip(keys, interpolate(body.get(name, 0.5), anchors)))
    shares = [max(0.0, float(body.get(r, 1.0))) for r in RACES]
    total = sum(shares) or 3.0
    c.update({r: (s / total if sum(shares) else 1 / 3) for r, s in zip(RACES, shares)})
    return c


def target_list(body):
    """[(file relative to the data root, weight, newborn)] of every macro target the body uses,
    those with a weight under 1e-6 left out."""
    c = coefficients(body)
    out = []

    def add(rel, keys, newborn=False):
        w = 1.0
        for k in keys:
            w *= c[k]
        if w > 1e-6:
            out.append((rel, w, newborn))

    ages = [a for a, _ in AGES]
    for g in ("male", "female"):
        for age in ages:
            load = "baby" if age == "newborn" else age
            nb = age == "newborn"
            for mu in LEVELS["muscle"]:
                for we in LEVELS["weight"]:
                    add(f"targets/macrodetails/universal-{g}-{load}-{mu}-{we}.target.gz", (g, age, mu, we), nb)
                    for he in LEVELS["height"]:
                        add(f"targets/macrodetails/height/{g}-{load}-{mu}-{we}-{he}.target.gz",
                            (g, age, mu, we, he), nb)
                    if age not in ("newborn", "baby"):
                        for pr in LEVELS["proportions"]:
                            add(f"targets/macrodetails/proportions/{g}-{age}-{mu}-{we}-{pr}.target.gz",
                                (g, age, mu, we, pr))
                        if g == "female":
                            for cu in LEVELS["cupsize"]:
                                for fi in LEVELS["firmness"]:
                                    add(f"targets/breast/female-{age}-{mu}-{we}-{cu}-{fi}.target.gz",
                                        (g, age, mu, we, cu, fi))
            for race in RACES:
                add(f"targets/macrodetails/{race}-{g}-{load}.target.gz", (race, g, age), nb)
    return out


class BodyData:
    """The base mesh, its groups, the rig and the weights, read once from the data folder."""

    def __init__(self, root, cache_dir=None):
        self.root = root
        self.cache_dir = cache_dir
        self._read_obj(os.path.join(root, "3dobjs", "base.obj"))
        self.rig = json.load(open(os.path.join(root, RIG_FILE), encoding="utf-8"))
        self.rig = self.rig.get("bones", self.rig)
        self.bone_weights = json.load(open(os.path.join(root, WEIGHTS_FILE), encoding="utf-8"))["weights"]

    def _read_obj(self, path):
        verts, uvs, groups, current = [], [], {}, None
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.startswith("v "):
                    verts.append([float(x) for x in line.split()[1:4]])
                elif line.startswith("vt "):
                    uvs.append([float(x) for x in line.split()[1:3]])
                elif line.startswith("g "):
                    current = groups.setdefault(line.split(None, 1)[1].strip(), {"faces": [], "uvs": []})
                elif line.startswith("f ") and current is not None:
                    corners = [c.split("/") for c in line.split()[1:]]
                    current["faces"].append([int(c[0]) - 1 for c in corners])
                    current["uvs"].append([int(c[1]) - 1 if len(c) > 1 and c[1] else 0 for c in corners])
        self.template = _to_z_up(verts)
        self.uvs = uvs
        self.groups = groups
        for g in groups.values():
            g["verts"] = sorted({v for face in g["faces"] for v in face})

    def target(self, rel):
        """One target's offsets for every vertex (metres, Z up), cached as .npy when a cache folder is set."""
        cached = None
        if self.cache_dir:
            key = hashlib.sha1(rel.encode()).hexdigest()[:16]
            cached = os.path.join(self.cache_dir, key + ".npy")
            if os.path.isfile(cached):
                return np.load(cached)
        out = np.zeros_like(self.template)
        with gzip.open(os.path.join(self.root, rel), "rt") as f:
            rows = [line.split() for line in f if line.strip()]
        if rows:
            idx = np.array([int(r[0]) for r in rows])
            out[idx] = _to_z_up([[float(x) for x in r[1:4]] for r in rows])
        if cached:
            os.makedirs(self.cache_dir, exist_ok=True)
            np.save(cached, out)
        return out

    def local_targets(self):
        """{slider name: (negative target, positive target)} of the local sliders (target.json):
        nose, eyes, mouth, chin, head shape, torso, legs... Each slider runs from -1 to 1."""
        if getattr(self, "_local", None) is None:
            meta = json.load(open(os.path.join(self.root, "targets", "target.json"), encoding="utf-8"))
            out = {}
            for key, group in meta.items():
                if key == "genitals":
                    continue
                for cat in group.get("categories", []):
                    opp = cat.get("opposites") or {}
                    for side in ("unsided", "left", "right"):
                        neg, pos = opp.get(f"negative-{side}"), opp.get(f"positive-{side}")
                        if neg and pos:
                            name = cat["name"] if side == "unsided" else f"{cat['name']}-{side[0]}"
                            out[name] = (f"targets/{key}/{neg}.target.gz", f"targets/{key}/{pos}.target.gz")
            self._local = out
        return self._local

    def shape(self, body):
        """The base mesh's vertices shaped to the body's sliders, then its local sliders
        (body["local"]: {slider: -1..1}; a sided slider without its -l/-r suffix moves both sides)."""
        verts = self.template.copy()
        table = self.local_targets()
        for name, value in (body.get("local") or {}).items():
            value = max(-1.0, min(1.0, float(value)))
            names = [name] if name in table else [n for n in (f"{name}-l", f"{name}-r") if n in table]
            for n in names:
                rel = table[n][1] if value > 0 else table[n][0]
                if abs(value) > 1e-4 and os.path.isfile(os.path.join(self.root, rel)):
                    verts += abs(value) * self.target(rel)
        # a creature's features past a person's limits (tools.character SPECIES "over"): the same targets,
        # carried further than any human face goes (a goblin's ears, a troll's brow); never clamped
        for name, value in (body.get("over") or {}).items():
            names = [name] if name in table else [n for n in (f"{name}-l", f"{name}-r") if n in table]
            for n in names:
                rel = table[n][1] if value > 0 else table[n][0]
                if abs(value) > 1e-4 and os.path.isfile(os.path.join(self.root, rel)):
                    verts += abs(float(value)) * self.target(rel)
        for rel, w, newborn in target_list(body):
            if rel.startswith("targets/breast/") and not os.path.isfile(os.path.join(self.root, rel)):
                continue  # the average breast is the base shape itself: MakeHuman ships no file for it
            t = self.target(rel)
            if newborn:
                t = NEWBORN_SCALE[None, :] * t + ((NEWBORN_SCALE[None, :] - 1) / NEWBORN_BLOCKS) * self.template
            verts += w * t
        return creature_features(self, verts, body.get("features") or {})

    def region(self, folder, words=("flap", "lobe", "wing")):
        """The vertices a folder of local targets really moves (targets/ears: the ears): those a
        target named with one of `words` moves by at least 30% of its largest move (a target also
        nudges the skin round it a little; that is not the ear)."""
        key = "_region_" + folder
        if not hasattr(self, key):
            idx = set()
            base = os.path.join(self.root, "targets", folder)
            for name in os.listdir(base) if os.path.isdir(base) else []:
                if name.endswith(".target.gz") and any(w in name for w in words):
                    d = np.linalg.norm(self.target(f"targets/{folder}/{name}"), axis=1)
                    if d.max() > 0:
                        idx.update(np.where(d >= 0.5 * d.max())[0].tolist())
            setattr(self, key, np.array(sorted(idx), dtype=np.int64))
        return getattr(self, key)

    def _point(self, verts, spec):
        if spec["strategy"] == "VERTEX":
            idx = [spec["vertex_index"]]
        elif spec["strategy"] == "CUBE":
            idx = self.groups[spec["cube_name"]]["verts"]
        else:
            idx = spec["vertex_indices"]
        return verts[np.asarray(idx, dtype=np.int64)].mean(axis=0)

    def bones(self, verts):
        """The rig's bones, parents first: [{"name", "parent", "head", "tail", "roll"}]."""
        order, seen = [], set()

        def visit(name):
            if name in seen:
                return
            parent = self.rig[name].get("parent") or ""
            if parent:
                visit(parent)
            seen.add(name)
            order.append(name)

        for name in self.rig:
            visit(name)
        return [{"name": n, "parent": self.rig[n].get("parent") or "",
                 "head": self._point(verts, self.rig[n]["head"]).tolist(),
                 "tail": self._point(verts, self.rig[n]["tail"]).tolist(),
                 "roll": float(self.rig[n].get("roll", 0.0))} for n in order]

    def faces(self, groups):
        """The faces (and their texture corners) of the named groups, with the nudity edits applied."""
        faces, uvf = [], []
        for name in groups:
            g = self.groups[name]
            for f, u in zip(g["faces"], g["uvs"]):
                if name == "body" and any(v in _DISCARD for v in f):
                    continue
                faces.append(f)
                uvf.append(u)
        if "body" in groups:
            corner_uv = {}
            g = self.groups["body"]
            for f, u in zip(g["faces"], g["uvs"]):
                for v, t in zip(f, u):
                    corner_uv.setdefault(v, t)
            for cap in _CAPS:
                faces.append(list(cap))
                uvf.append([corner_uv.get(v, 0) for v in cap])
        return faces, uvf


def creature_features(data, verts, features):
    """What no target of the body model reaches (tools.character SPECIES "features"), made on the mesh:
    ears: {"length", "out", "up", "back", "taper"}: each ear drawn out into a long point, further the
    further a vertex already is along that way, and narrowed towards the tip (a goblin's, an elf's).
    Lengths are metres on a grown person's head; the ear keeps its root, so it stays on the head."""
    ear = features.get("ears")
    if not ear:
        return verts
    idx = data.region("ears")
    if not len(idx):
        return verts
    verts = verts.copy()
    for sg in (1.0, -1.0):
        side = idx[verts[idx, 0] * sg > 0]
        if not len(side):
            continue
        d = np.array([sg * float(ear.get("out", 0.8)), float(ear.get("back", 0.25)), float(ear.get("up", 0.5))])
        d /= np.linalg.norm(d)
        p = verts[side]
        along = p @ d
        lo, hi = along.min(), along.max()
        t = np.clip((along - lo) / max(hi - lo, 1e-9), 0.0, 1.0)
        mid = p.mean(axis=0)
        on_line = mid + np.outer(along - mid @ d, d)        # each vertex's foot on the ear's long line
        grow = float(ear.get("length", 0.05)) * t ** 1.5
        narrow = 1.0 - float(ear.get("taper", 0.6)) * t ** 1.3
        verts[side] = on_line + (p - on_line) * narrow[:, None] + np.outer(grow, d)
    return verts


_DATA = {}


def body_data(root, cache_dir=None):
    key = (root, cache_dir)
    if key not in _DATA:
        _DATA[key] = BodyData(root, cache_dir)
    return _DATA[key]


# heights in cm by age (years) for (male, female): typical medians, used when the sheet gives none
HEIGHTS = [(0, 50, 49), (1, 76, 74), (2, 87, 86), (4, 103, 102), (6, 116, 115), (8, 128, 127), (10, 138, 138),
           (12, 149, 151), (14, 164, 160), (16, 174, 163), (18, 176, 164), (30, 177, 164), (50, 176, 163),
           (70, 173, 160), (90, 169, 156)]


def typical_height_cm(age, female):
    """The median height for this age (years) and sex (0 male .. 1 female)."""
    age = min(max(float(age), 0.0), 90.0)
    for (a0, m0, f0), (a1, m1, f1) in zip(HEIGHTS, HEIGHTS[1:]):
        if age <= a1:
            t = (age - a0) / (a1 - a0)
            male, fem = m0 + t * (m1 - m0), f0 + t * (f1 - f0)
            return male + float(female) * (fem - male)
    return HEIGHTS[-1][1] + float(female) * (HEIGHTS[-1][2] - HEIGHTS[-1][1])


def _bone_weight(data, n, names):
    w = np.zeros(n)
    for name in names:
        for vi, wt in data.bone_weights.get(name, []):
            w[int(vi)] += float(wt)
    return np.clip(w, 0.0, 1.0)


def restyle(data, verts, prop):
    """A drawing style's proportions, before the body is scaled to its height: the head (and what
    rides on it) and the hands grow about their joints by how much each vertex follows them, the
    legs lengthen below the hip joints. Every vertex array (body, eyes, shells) moves together, and
    the skeleton is placed from the result, so it fits."""
    head, hands, legs, eyes = (float(prop.get(k, 1.0)) for k in ("head", "hands", "legs", "eyes"))
    if all(abs(v - 1) < 1e-4 for v in (head, hands, legs, eyes)):
        return verts
    verts = verts.copy()
    bones = {b["name"]: b for b in data.bones(verts)}
    n = len(verts)
    if abs(eyes - 1) > 1e-4:  # drawn eyes: each eyeball and the skin round it grow about the eye's centre
        for group in EYE_GROUPS:
            if group not in data.groups:
                continue
            ball = np.asarray(data.groups[group]["verts"])
            c = verts[ball].mean(axis=0)
            r = float(np.linalg.norm(verts[ball] - c, axis=1).max())
            d = np.linalg.norm(verts - c, axis=1)
            # whole within 1.7 eye radii (the lids and lashes grow with the eyeball, which otherwise
            # stands out over the upper lid), none past 3.2
            fall = np.clip(1.0 - (d - 1.7 * r) / (1.5 * r), 0.0, 1.0)
            fall[ball] = 1.0
            verts += (eyes - 1) * fall[:, None] * (verts - c)
            # the grown eyeball sits a little back in its socket, under the lids, instead of standing
            # out over the upper lid (much further back and the empty socket shows round it)
            verts[ball, 1] += (eyes - 1) * r * 0.4
    if abs(head - 1) > 1e-4:
        w = _bone_weight(data, n, ["head"])
        c = np.array(bones["head"]["head"])
        verts += (head - 1) * w[:, None] * (verts - c)
    if abs(hands - 1) > 1e-4:
        for side in ("l", "r"):
            names = [b for b in bones if b.endswith("_" + side) and (b.startswith(("hand", "thumb", "index", "middle",
                                                                                   "ring", "pinky")))]
            w = _bone_weight(data, n, names)
            c = np.array(bones["hand_" + side]["head"])
            verts += (hands - 1) * w[:, None] * (verts - c)
    if abs(legs - 1) > 1e-4:
        hip = float(bones["thigh_l"]["head"][2])
        floor = float(verts[:, 2].min())
        z = verts[:, 2]
        below = z < hip
        verts[:, 2] = np.where(below, hip - (hip - z) * legs, z) + (hip - floor) * (legs - 1)
    return verts


# a hand at rest: how far each joint of a finger bends towards the palm (degrees), knuckle first;
# the outer fingers bend more, and the fingers close up beside each other
FINGER_CURL = {"index": (10.0, 15.0, 10.0), "pinky": (16.0, 22.0, 14.0), "thumb": (6.0, 10.0, 8.0)}
FINGER_CLOSE = 0.65  # share of the spread between the index and the little finger taken out


def _rotation(axis, degrees):
    axis = np.asarray(axis, dtype=float)
    axis = axis / max(np.linalg.norm(axis), 1e-12)
    a = math.radians(degrees)
    k = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    return np.eye(3) + math.sin(a) * k + (1 - math.cos(a)) * (k @ k)


def relax_hands(data, verts):
    """The body model's hands are spread flat, fingers stiff and wide apart; a real hand at rest
    curls a little and its fingers lie together. Each finger's vertices are turned about its own
    joints (by their skin weights, as the skeleton would turn them), so the bones placed from the
    result sit in the relaxed hand: the knuckles bend a little and more towards the little finger,
    the index and little fingers close in towards the middle, the thumb comes in towards the index."""
    bones = {b["name"]: b for b in data.bones(verts)}
    if "index_01_l" not in bones:
        return verts
    orig = verts.copy()
    acc = np.zeros_like(orig)
    n = len(verts)
    for side in ("l", "r"):
        hand = bones.get(f"hand_{side}")
        if hand is None:
            continue
        h0, h1 = np.array(hand["head"]), np.array(hand["tail"])
        idx0, pk0 = np.array(bones[f"index_01_{side}"]["head"]), np.array(bones[f"pinky_01_{side}"]["head"])
        normal = np.cross(h1 - h0, idx0 - pk0)
        normal /= max(np.linalg.norm(normal), 1e-12)
        thumb_tip = np.array(bones[f"thumb_03_{side}"]["tail"])
        if np.dot(thumb_tip - h0, normal) < 0:  # the palm is the side the thumb comes round to
            normal = -normal
        d_index = np.array(bones[f"index_01_{side}"]["tail"]) - idx0
        d_pinky = np.array(bones[f"pinky_01_{side}"]["tail"]) - pk0
        spread = math.degrees(math.atan2(np.dot(np.cross(d_index, d_pinky), normal), np.dot(d_index, d_pinky)))
        close = {"index": spread * FINGER_CLOSE / 2, "pinky": -spread * FINGER_CLOSE / 2,
                 "thumb": spread * FINGER_CLOSE / 3}
        for finger, curls in FINGER_CURL.items():
            # each bone's transform: its parent's, then its own turn about its head
            rot, shift = np.eye(3), np.zeros(3)
            for k, curl in enumerate(curls):
                name = f"{finger}_0{k + 1}_{side}"
                b = bones.get(name)
                if b is None:
                    break
                head = rot @ np.array(b["head"]) + shift
                tail = rot @ np.array(b["tail"]) + shift
                d = tail - head
                turn = _rotation(np.cross(d, normal), curl)
                if k == 0:
                    turn = turn @ _rotation(normal, close[finger])
                rot = turn @ rot
                shift = turn @ (shift - head) + head
                w = _bone_weight(data, n, [name])
                sel = w > 0
                # linear blend: each vertex moves by the share of it this bone carries, from where it was
                acc[sel] += w[sel, None] * ((orig[sel] @ rot.T) + shift - orig[sel])
    return orig + acc


def make_body(body, root, cache_dir=None):
    """The body as data: {"vertices", "bones", "parts": {name: {"faces", "face_uvs", "verts"}},
    "uvs", "weights" (per vertex [[bone index, weight]]), "height"}. The mesh is scaled to the
    body's height_cm (else the median for its age and sex), feet on the floor, centred on X and Y."""
    data = body_data(root, cache_dir)
    verts = data.shape(body)
    verts = restyle(data, verts, body.get("style_proportions") or {})
    verts = relax_hands(data, verts)
    body_faces, body_uvs = data.faces(["body"])
    used = sorted({v for f in body_faces for v in f})
    lo, hi = verts[used].min(axis=0), verts[used].max(axis=0)
    want = float(body.get("height_cm") or typical_height_cm(body.get("age", 25), body.get("female", 0.5))) / 100.0
    scale = want / max(hi[2] - lo[2], 1e-6)
    centre = np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]])
    verts = (verts - centre) * scale
    bones = data.bones(verts)
    feet = [b["head"] for b in bones if b["name"] in ("foot_l", "foot_r")]
    if len(feet) == 2:  # stand between the ankles, not the middle of the box the arms make
        mid = np.array([(feet[0][0] + feet[1][0]) / 2, (feet[0][1] + feet[1][1]) / 2, 0.0])
        verts = verts - mid
        bones = data.bones(verts)
    names = [b["name"] for b in bones]
    weights = [[] for _ in range(len(verts))]
    for bi, name in enumerate(names):
        for vi, w in data.bone_weights.get(name, []):
            weights[int(vi)].append([bi, float(w)])
    parts = {"body": {"faces": body_faces, "face_uvs": body_uvs}}
    eye_faces, eye_uvs = data.faces([g for g in EYE_GROUPS if g in data.groups])
    if eye_faces:
        parts["eyes"] = {"faces": eye_faces, "face_uvs": eye_uvs}
    lashes = [g for g in data.groups if "eyelashes" in g]
    if lashes:
        f, u = data.faces(lashes)
        parts["eyelashes"] = {"faces": f, "face_uvs": u}
    # the fitted shells clothes and hair are made from: shaped and skinned with the body
    helpers = {}
    for name in HELPER_GROUPS:
        if name in data.groups:
            f, u = data.faces([name])
            helpers[name] = {"faces": f, "face_uvs": u}
    return {"vertices": verts, "bones": bones, "parts": parts, "uvs": data.uvs, "weights": weights,
            "height": want, "head_top": float((hi[2] - lo[2]) * scale), "helpers": helpers,
            "ears": data.region("ears")}


# --- into the scene ---------------------------------------------------------------------

def rig_object():
    """The character's armature in the scene, or None."""
    return next((o for o in bpy.context.scene.objects if o.type == "ARMATURE" and o.get(RIG_KEY)), None)


def _link(obj):
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _armature(bones):
    """The armature from the bones: heads, tails and rolls as given, each bone under its parent."""
    arm = bpy.data.armatures.new(RIG_NAME)
    arm.display_type = "STICK"
    obj = _link(bpy.data.objects.new(RIG_NAME, arm))
    obj[RIG_KEY] = True
    obj.show_in_front = True
    bpy.context.view_layer.objects.active = obj
    for o in bpy.context.scene.objects:
        o.select_set(o is obj)
    bpy.ops.object.mode_set(mode="EDIT")
    made = {}
    for b in bones:
        eb = arm.edit_bones.new(b["name"])
        eb.head = Vector(b["head"])
        tail = Vector(b["tail"])
        if (tail - eb.head).length < 1e-4:
            tail = eb.head + Vector((0.0, 0.0, 0.01))
        eb.tail = tail
        eb.roll = float(b.get("roll", 0.0))
        eb.use_deform = b["name"] != "Root"
        made[b["name"]] = eb
    for b in bones:
        parent = made.get(b.get("parent") or "")
        if parent is not None:
            made[b["name"]].parent = parent
            made[b["name"]].use_connect = False
    bpy.ops.object.mode_set(mode="OBJECT")
    return obj


def _part_mesh(name, verts, faces, uvs, face_uvs):
    """A mesh of only the vertices its faces use; returns (mesh, the original index of each vertex)."""
    used = sorted({v for f in faces for v in f})
    remap = {v: i for i, v in enumerate(used)}
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(verts[v]) for v in used], [], [[remap[v] for v in f] for f in faces])
    me.validate(clean_customdata=False)
    if uvs and len(face_uvs) == len(me.polygons):
        layer = me.uv_layers.new(name="UVMap")
        for poly, fuv in zip(me.polygons, face_uvs):
            for li, ui in zip(poly.loop_indices, fuv):
                layer.data[li].uv = uvs[ui] if ui < len(uvs) else (0.0, 0.0)
    for poly in me.polygons:
        poly.use_smooth = True
    me.update()
    return me, used


def _weights(obj, bone_names, weights, used):
    """Vertex groups from per-vertex [[bone index, weight]], the strongest four kept, renormalised."""
    groups = [obj.vertex_groups.new(name=n) for n in bone_names]
    for new_i, old_i in enumerate(used):
        pairs = sorted(((b, w) for b, w in weights[old_i] if w > 1e-4), key=lambda p: -p[1])[:MAX_INFLUENCES]
        total = sum(w for _, w in pairs) or 1.0
        for b, w in pairs:
            groups[b].add([new_i], w / total, "REPLACE")


def _smooth_subdivide(obj, cuts):
    """Subdivide a mesh smoothly in place; its vertex groups (skin weights) are interpolated."""
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=cuts, use_grid_fill=True, smooth=1.0)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()


def build(body, root, cache_dir=None, eye_cuts=2):
    """Put a rigged body for these sliders in the scene; returns {"rig", "parts": {name: object},
    "height", "bones"}. eye_cuts: how finely the eyeballs are divided (2 when the iris is whole
    faces of the eyeball, 1 when the eye's material draws it)."""
    made = make_body(body, root, cache_dir)
    rig = _armature(made["bones"])
    names = [b["name"] for b in made["bones"]]
    parts = {}
    for name, part in made["parts"].items():
        me, used = _part_mesh(name, made["vertices"], part["faces"], made["uvs"], part["face_uvs"])
        obj = _link(bpy.data.objects.new(name, me))
        obj[helpers.PART_KEY] = name
        obj[helpers.NO_BEVEL_KEY] = True
        _weights(obj, names, made["weights"], used)
        if name == "eyes":
            _smooth_subdivide(obj, eye_cuts)  # the base mesh's eyeballs are too coarse for a round iris
        obj.parent = rig
        mod = obj.modifiers.new("rig", "ARMATURE")
        mod.object = rig
        mod.use_vertex_groups = True
        parts[name] = obj
    bpy.context.view_layer.update()
    return {"rig": rig, "parts": parts, "height": made["height"], "bones": len(names), "data": made}


def skinned_part(name, made, faces, face_uvs, rig, tag=True):
    """A mesh of the body data's vertices for these faces, skinned to the rig like the body."""
    me, used = _part_mesh(name, made["vertices"], faces, made["uvs"], face_uvs)
    obj = _link(bpy.data.objects.new(name, me))
    if tag:
        obj[helpers.PART_KEY] = name
        obj[helpers.NO_BEVEL_KEY] = True
    _weights(obj, [b["name"] for b in made["bones"]], made["weights"], used)
    obj.parent = rig
    mod = obj.modifiers.new("rig", "ARMATURE")
    mod.object = rig
    mod.use_vertex_groups = True
    return obj, used


def skinned(obj):
    """Whether a mesh object is driven by the character's skeleton."""
    return any(m.type == "ARMATURE" and m.object is not None for m in obj.modifiers)


# --- materials ------------------------------------------------------------------------

def _srgb(hex_colour):
    h = hex_colour.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c] + [1.0]


def _material(name, colour, roughness=0.5, subsurface=0.0, specular=0.5):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = _srgb(colour)
    bsdf.inputs["Roughness"].default_value = roughness
    if subsurface and "Subsurface Weight" in bsdf.inputs:
        bsdf.inputs["Subsurface Weight"].default_value = subsurface
        bsdf.inputs["Subsurface Radius"].default_value = (1.0, 0.35, 0.2)
        bsdf.inputs["Subsurface Scale"].default_value = 0.01
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = specular
    mat.diffuse_color = _srgb(colour)
    return mat


IRIS_DEG, PUPIL_DEG = 30.0, 12.0  # angles from the eye's forward axis: an iris about 12 mm across
KEEP_DETAIL = "mg_keep_detail"   # a part the game files never thin out (eyes, lashes, brows)
SKIN_MASKS = ("lips", "ears", "eyelids", "face", "fingernails", "toenails")


def _face_marks(data):
    """Where the face is: the eyes, the chin, the tip of the nose, the top of the head, and the
    distance from the eyes down to the chin (every other measure of a face is a share of it)."""
    from . import character_parts as cp
    m = cp.Map(data)
    eyes = cp._eye_centres(data)
    skin = np.zeros(len(m.v), dtype=bool)
    skin[[i for f in data["parts"]["body"]["faces"] for i in f]] = True
    head = m.v[skin & (m.main == "head")]
    if eyes is None or not len(head):
        return None
    eye = (np.asarray(eyes[0]) + np.asarray(eyes[1])) / 2
    front = head[head[:, 1] < eye[1] + 0.035]
    chin = float(front[:, 2].min())
    return {"eye": [float(v) for v in eye], "eye_x": float(abs(eyes[0][0])), "chin": chin,
            "nose_y": float(head[:, 1].min()), "top": float(head[:, 2].max()),
            "mid_y": float((head[:, 1].min() + head[:, 1].max()) / 2), "drop": float(eye[2] - chin)}


def _skin_material(sheet, marks, root):
    """Skin: its tone uneven as real skin is, warmer on the cheeks, the nose and the ears, darker in
    the eye sockets, with lips, nails, pores, lines that deepen with age and, when asked, stubble.
    The lips, ears, eyelids and nails are found by the body model's own masks (CC0 pictures in its
    textures folder); the rest by where it is on the face."""
    from . import materials as ml
    tone = sheet.get("skin") or "#e3b9a0"
    mat = _material("skin", tone, roughness=0.5, subsurface=0.25, specular=0.35)
    base = tuple(_srgb(tone)[:3])
    mat["mg_base_color"], mat["mg_metallic"], mat["mg_roughness"] = list(base) + [1.0], 0.0, 0.5
    if marks is None:
        return mat
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    M, mix, rng, scaled = ml._math, ml._mix_color, ml._map_range, ml._scaled
    rest = ml._attr(nt, "mg_rest", "Vector")
    xyz = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(rest, xyz.inputs[0])
    x, y, z = xyz.outputs["X"], xyz.outputs["Y"], xyz.outputs["Z"]
    ax = M(nt, "ABSOLUTE", x, 0.0)
    D, eye = marks["drop"], marks["eye"]

    def mask(name):
        path = os.path.join(root or "", "textures", f"mpfb_{name}.jpg")
        if not os.path.isfile(path):
            return None
        img = bpy.data.images.load(path, check_existing=True)
        img.colorspace_settings.name = "Non-Color"
        if not img.packed_file:
            img.pack()
        node = nt.nodes.new("ShaderNodeTexImage")
        node.image = img
        return node.outputs["Color"]

    def blob(cx, cy, cz, radius, mirror=False):
        """1 at a point on the face, fading to 0 at `radius` from it."""
        d = nt.nodes.new("ShaderNodeVectorMath")
        d.operation = "DISTANCE"
        if mirror:
            p = nt.nodes.new("ShaderNodeCombineXYZ")
            nt.links.new(ax, p.inputs["X"])
            nt.links.new(y, p.inputs["Y"])
            nt.links.new(z, p.inputs["Z"])
            nt.links.new(p.outputs[0], d.inputs[0])
        else:
            nt.links.new(rest, d.inputs[0])
        d.inputs[1].default_value = (cx, cy, cz)
        return rng(nt, d.outputs["Value"], 1.0, 0.0, radius * 0.25, radius)

    def noise(scale, detail=2.0):
        mp = nt.nodes.new("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = (scale, scale, scale)
        nt.links.new(rest, mp.inputs["Vector"])
        return ml._noise(nt, mp.outputs["Vector"], 1.0, detail).outputs["Fac"]

    face = mask("face")
    on_face = face if face is not None else rng(nt, y, 1.0, 0.0, marks["mid_y"] - 0.02, marks["mid_y"] + 0.02)
    colour = mix(nt, noise(45.0, 3.0), scaled(base, 0.93), tuple(min(1.0, c * 1.06) for c in base))
    warm = (min(1.0, base[0] * 1.12), base[1] * 0.8, base[2] * 0.78)
    creature = bool((sheet.get("skin_look") or {}).get("creature"))
    if creature:   # no rosy cheeks on green or grey skin: the thin skin of ears, nose and cheeks is darker and browner
        warm = (min(1.0, base[0] * 1.02), base[1] * 0.74, base[2] * 0.6)
    flush = M(nt, "MAXIMUM", blob(1.55 * marks["eye_x"], marks["nose_y"] + 0.3 * D, eye[2] - 0.42 * D, 0.34 * D, True),
              blob(0.0, marks["nose_y"], eye[2] - 0.4 * D, 0.17 * D))
    ears = mask("ears")
    if ears is not None:
        flush = M(nt, "MAXIMUM", flush, ears)
    colour = mix(nt, M(nt, "MULTIPLY", flush, 0.32), colour, warm)
    socket = blob(marks["eye_x"], eye[1] - 0.012, eye[2] + 0.01 * D, 0.2 * D, True)
    # a soft shadow in the socket only: darkened eyelids read as eyeliner
    colour = mix(nt, M(nt, "MULTIPLY", socket, 0.2), colour, (base[0] * 0.72, base[1] * 0.62, base[2] * 0.6))
    # a species' skin (tools.character.SPECIES skin_look): blotches and dark veins (a zombie's), how deep
    # the pores are, how glossy it is
    skin_look = sheet.get("skin_look") or {}
    mottle = float(skin_look.get("mottle", 0.0) or 0.0)
    if mottle > 0:
        blot = rng(nt, noise(6.0, 3.0), 0.0, 1.0, 0.42, 0.68)
        bruise = (base[0] * 0.62, base[1] * 0.52, base[2] * 0.58)
        colour = mix(nt, M(nt, "MULTIPLY", blot, 0.55 * mottle), colour, bruise)
        vein = rng(nt, M(nt, "ABSOLUTE", M(nt, "SUBTRACT", noise(38.0, 4.0), 0.5), 0.0), 1.0, 0.0, 0.0, 0.025)
        colour = mix(nt, M(nt, "MULTIPLY", vein, 0.45 * mottle), colour, (base[0] * 0.42, base[1] * 0.45, base[2] * 0.5))
    rough = 0.5 - 0.25 * float(skin_look.get("gloss", 0.0) or 0.0)
    if rough != 0.5:
        bsdf.inputs["Roughness"].default_value = rough
        mat["mg_roughness"] = rough
    rough_socket = None
    lips = mask("lips")
    female = float(sheet.get("female", 0.5) or 0.0)
    if lips is not None:
        his = (base[0] * 0.86, base[1] * 0.7, base[2] * 0.66)                      # darker and browner, no pink
        hers = (min(1.0, base[0] * 0.95 + 0.06), base[1] * 0.52, base[2] * 0.5)    # rosy
        lip = tuple(his[i] + (hers[i] - his[i]) * female for i in range(3))
        if creature:
            lip = (base[0] * 0.62, base[1] * 0.5, base[2] * 0.52)
        colour = mix(nt, M(nt, "MULTIPLY", lips, 0.5 + 0.35 * female), colour, lip)
        rough_socket = rng(nt, lips, rough, 0.47 - 0.13 * female)                  # a man's lips are matt
    for name in ("fingernails", "toenails"):
        nails = mask(name)
        if nails is not None:
            nail = (min(1.0, base[0] * 1.1 + 0.08), min(1.0, base[1] * 1.02 + 0.06), min(1.0, base[2] * 1.02 + 0.06))
            if creature:   # thick, dark, horny nails
                nail = (0.2 * base[0] + 0.05, 0.18 * base[1] + 0.04, 0.15 * base[2] + 0.03)
            colour = mix(nt, M(nt, "MULTIPLY", nails, 0.9 if creature else 0.6), colour, nail)
    # stubble: under the nose and over the jaw, rising towards the ears, never on the lips
    stubble = float(sheet.get("stubble") or 0.0)
    height = None
    if stubble > 0:
        nose_base = eye[2] - 0.47 * D
        line = M(nt, "ADD", M(nt, "MULTIPLY", ax, 0.7), nose_base)  # the beard line: higher at the sides
        area = M(nt, "MULTIPLY", rng(nt, M(nt, "SUBTRACT", line, z), 0.0, 1.0, 0.0, 0.035),
                 rng(nt, z, 0.0, 1.0, marks["chin"] - 0.4 * D, marks["chin"] - 0.2 * D))
        area = M(nt, "MULTIPLY", area, rng(nt, y, 1.0, 0.0, marks["mid_y"] - 0.015, marks["mid_y"] + 0.012))
        if lips is not None:
            area = M(nt, "MULTIPLY", area, M(nt, "SUBTRACT", 1.0, lips))
        dots = rng(nt, noise(1500.0, 1.0), 0.55, 1.0, 0.36, 0.52)
        hair = tuple(_srgb(sheet.get("hair_colour") or "#3b2a1e")[:3])
        shade = tuple(base[i] * 0.16 + hair[i] * 0.4 for i in range(3))
        # 0.35 reads as light stubble, 0.6 as clear stubble, 1 as a heavy shadow
        amount = ml._clamp01(nt, M(nt, "MULTIPLY", M(nt, "MULTIPLY", area, dots), min(1.0, 0.42 + 1.0 * stubble)))
        colour = mix(nt, amount, colour, shade)
        height = M(nt, "MULTIPLY", amount, 0.5)
    if sheet.get("hair_colour"):  # the scalp under and round the hair (character_parts.tint_scalp)
        hair = tuple(_srgb(sheet["hair_colour"])[:3])
        cropped = M(nt, "MULTIPLY", ml._attr(nt, "mg_scalp"), rng(nt, noise(2200.0, 1.0), 0.55, 1.0, 0.38, 0.58))
        colour = mix(nt, ml._clamp01(nt, cropped), colour, tuple(base[i] * 0.25 + hair[i] * 0.6 for i in range(3)))
    if sheet.get("hair_colour") is not None or sheet.get("brow_colour"):  # under the brow hairs (character_parts.brows)
        brow = tuple(_srgb(sheet.get("brow_colour") or sheet["hair_colour"])[:3])
        shade = M(nt, "MULTIPLY", ml._attr(nt, "mg_brow"), rng(nt, noise(1800.0, 1.0), 0.35, 1.0, 0.3, 0.7))
        colour = mix(nt, ml._clamp01(nt, M(nt, "MULTIPLY", shade, 0.55)), colour,
                     tuple(base[i] * 0.35 + brow[i] * 0.4 for i in range(3)))
    # a creature's hide (skin_look): warts as raised, darker spots in patches; blotches of a second tone; a fine
    # grain of lighter and darker skin over the whole body
    warts = float(skin_look.get("warts", 0.0) or 0.0)
    wart_height = None
    if warts > 0:
        cells = nt.nodes.new("ShaderNodeTexVoronoi")
        cells.inputs["Scale"].default_value = 85.0
        nt.links.new(rest, cells.inputs["Vector"])
        pick = rng(nt, noise(14.0, 2.0), 0.0, 1.0, 0.5, 0.62)                  # warts come in patches
        dot = M(nt, "MULTIPLY", rng(nt, cells.outputs["Distance"], 1.0, 0.0, 0.08, 0.3), pick)
        colour = mix(nt, M(nt, "MULTIPLY", dot, 0.5 * warts), colour, (base[0] * 0.6, base[1] * 0.62, base[2] * 0.4))
        wart_height = M(nt, "MULTIPLY", dot, 2.2 * warts)
    second = skin_look.get("second")
    if second:
        patch = rng(nt, noise(3.2, 4.0), 0.0, 1.0, 0.45, 0.62)
        colour = mix(nt, M(nt, "MULTIPLY", patch, 0.55), colour, tuple(_srgb(second)[:3]))
    if creature:
        fine = rng(nt, noise(260.0, 3.0), 0.0, 1.0, 0.3, 0.7)
        colour = mix(nt, M(nt, "MULTIPLY", fine, 0.22), colour, (base[0] * 0.55, base[1] * 0.55, base[2] * 0.5))
    # a mummy's wrappings (skin_look wraps): bands of linen wound round the body, each edge a dark groove,
    # each band a little proud of the one under it, old stains soaked through
    wraps = float(skin_look.get("wraps", 0.0) or 0.0)
    wrap_height = None
    if wraps > 0:
        # two windings crossing each other, each in patches: strips about 2.5 cm wide on a slant
        def winding(slant, seed):
            turn = M(nt, "ADD", M(nt, "MULTIPLY", z, 1.0 / 0.026), M(nt, "MULTIPLY", noise(5.0 + seed, 2.0), 3.0))
            turn = M(nt, "ADD", turn, M(nt, "MULTIPLY", x, slant))
            return M(nt, "FRACT", turn, 0.0)
        one, two = winding(9.0, 0.0), winding(-11.0, 3.0)
        which = rng(nt, noise(2.2, 2.0), 0.0, 1.0, 0.47, 0.53)                    # which winding lies on top here
        part = M(nt, "ADD", M(nt, "MULTIPLY", one, M(nt, "SUBTRACT", 1.0, which)), M(nt, "MULTIPLY", two, which))
        edge = rng(nt, part, 1.0, 0.0, 0.0, 0.2)                                 # 1 at each strip's lower edge
        under = rng(nt, part, 1.0, 0.0, 0.2, 0.75)                               # the shadow a strip throws on the next
        stain = rng(nt, noise(4.0, 4.0), 0.0, 1.0, 0.38, 0.7)
        colour = mix(nt, M(nt, "MULTIPLY", stain, 0.6), base, (base[0] * 0.55, base[1] * 0.42, base[2] * 0.26))
        colour = mix(nt, rng(nt, noise(1100.0, 2.0), 0.0, 0.3, 0.35, 0.65), colour, (base[0] * 0.8, base[1] * 0.77, base[2] * 0.68))
        colour = mix(nt, M(nt, "MULTIPLY", under, 0.38), colour, (base[0] * 0.45, base[1] * 0.38, base[2] * 0.27))
        colour = mix(nt, M(nt, "MULTIPLY", edge, 0.9), colour, (base[0] * 0.12, base[1] * 0.1, base[2] * 0.07))
        hollow = blob(marks["eye_x"], eye[1] - 0.012, eye[2] + 0.01 * D, 0.26 * D, True)     # sunken, dark eye hollows
        colour = mix(nt, M(nt, "MULTIPLY", hollow, 0.85), colour, (0.03, 0.025, 0.02))
        wrap_height = M(nt, "ADD", M(nt, "MULTIPLY", part, 9.0), M(nt, "MULTIPLY", edge, -14.0))
        wrap_height = M(nt, "ADD", wrap_height, M(nt, "MULTIPLY", noise(1100.0, 2.0), 1.2))
        bsdf.inputs["Roughness"].default_value = 0.92
        mat["mg_roughness"] = 0.92
        rough_socket = None
    nt.links.new(colour, bsdf.inputs["Base Color"])
    if rough_socket is not None:
        nt.links.new(rough_socket, bsdf.inputs["Roughness"])
    # the surface: pores on the face, lines across the forehead and round the eyes with age
    pores = M(nt, "MULTIPLY", noise(1700.0, 2.0), on_face)
    old = max(0.0, min(1.0, (float(sheet.get("age") or 30.0) - 38.0) / 40.0))
    old = max(old, float(skin_look.get("wrinkles", 0.0) or 0.0))
    bump = M(nt, "MULTIPLY", pores, 0.5 * float(skin_look.get("pores", 0.5)))
    if old > 0:
        wave = M(nt, "SINE", M(nt, "ADD", M(nt, "MULTIPLY", z, 2 * math.pi / (0.085 * D)), M(nt, "MULTIPLY", noise(30.0), 5.0)), 0.0)
        brow = M(nt, "MULTIPLY", rng(nt, z, 0.0, 1.0, eye[2] + 0.2 * D, eye[2] + 0.32 * D),
                 rng(nt, y, 1.0, 0.0, marks["nose_y"] + 0.25 * D, marks["nose_y"] + 0.5 * D))
        crease = nt.nodes.new("ShaderNodeTexVoronoi")
        crease.inputs["Scale"].default_value = 260.0
        nt.links.new(rest, crease.inputs["Vector"])
        lines = M(nt, "ADD", M(nt, "MULTIPLY", M(nt, "MULTIPLY", wave, brow), 0.9),
                  M(nt, "MULTIPLY", M(nt, "MULTIPLY", crease.outputs["Distance"], on_face), 0.9))
        bump = M(nt, "ADD", bump, M(nt, "MULTIPLY", lines, 1.6 * old))
    if height is not None:
        bump = M(nt, "ADD", bump, height)
    if wart_height is not None:
        bump = M(nt, "ADD", bump, wart_height)
    if wrap_height is not None:
        bump = M(nt, "MULTIPLY", wrap_height, 1.4)
    if creature:   # a leathery grain over the whole body, not only pores on the face
        hide = nt.nodes.new("ShaderNodeTexVoronoi")
        hide.inputs["Scale"].default_value = 420.0
        nt.links.new(rest, hide.inputs["Vector"])
        bump = M(nt, "ADD", bump, M(nt, "MULTIPLY", hide.outputs["Distance"], 0.9 * float(skin_look.get("pores", 0.5))))
    node = nt.nodes.new("ShaderNodeBump")
    node.inputs["Strength"].default_value = 0.35
    node.inputs["Distance"].default_value = 0.0012
    nt.links.new(bump, node.inputs["Height"])
    nt.links.new(node.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def _eye_material(sheet):
    """An eye in one material, drawn by where each point of the eyeball faces (mg_eye: its direction
    from the eye's centre): the white, warmer towards the corners, a dark ring round the iris, the
    iris with fibres running out from the pupil and lighter towards it, the pupil, a small catch
    light so the eye looks wet in any light."""
    from . import materials as ml
    tone = sheet.get("eyes") or "#4a3322"
    mat = _material("eye", "#ece8e2", 0.12, specular=0.6)
    mat["mg_base_color"], mat["mg_metallic"], mat["mg_roughness"] = [0.84, 0.8, 0.76, 1.0], 0.0, 0.12
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    M, mix, rng = ml._math, ml._mix_color, ml._map_range
    c = tuple(_srgb(tone)[:3])
    d = ml._attr(nt, "mg_eye", "Vector")
    xyz = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(d, xyz.inputs[0])
    iris_deg = float(sheet.get("iris_deg") or IRIS_DEG)
    angle = M(nt, "ARCCOSINE", ml._clamp01(nt, M(nt, "MULTIPLY", xyz.outputs["Y"], -1.0)), 0.0)
    r = M(nt, "DIVIDE", angle, math.radians(iris_deg))  # 0 at the pupil's centre, 1 at the iris's edge
    # fibres: a noise that only changes round the eye, not out from the pupil
    flat = nt.nodes.new("ShaderNodeCombineXYZ")
    nt.links.new(xyz.outputs["X"], flat.inputs["X"])
    nt.links.new(xyz.outputs["Z"], flat.inputs["Z"])
    unit = nt.nodes.new("ShaderNodeVectorMath")
    unit.operation = "NORMALIZE"
    nt.links.new(flat.outputs[0], unit.inputs[0])
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (9.0, 9.0, 9.0)
    nt.links.new(unit.outputs[0], mp.inputs["Vector"])
    fibres = ml._noise(nt, mp.outputs["Vector"], 1.0, 3.0, 0.7).outputs["Fac"]
    light = tuple(min(1.0, v * 1.9 + 0.03) for v in c)
    iris = mix(nt, fibres, tuple(v * 0.55 for v in c), light)
    iris = mix(nt, rng(nt, r, 0.45, 0.0, 0.38, 0.75), iris, light)               # lighter round the pupil
    iris = mix(nt, rng(nt, r, 0.0, 0.9, 0.8, 1.0), iris, tuple(v * 0.12 for v in c))  # the dark ring
    # the white darkens into the corners (they sit in the lids' shadow; left white they show as specks)
    white = mix(nt, rng(nt, r, 0.0, 0.85, 1.5, 2.7), (0.84, 0.8, 0.76), (0.42, 0.27, 0.24))
    colour = mix(nt, rng(nt, r, 1.0, 0.0, 0.97, 1.06), white, iris)
    colour = mix(nt, rng(nt, r, 1.0, 0.0, PUPIL_DEG / IRIS_DEG - 0.04, PUPIL_DEG / IRIS_DEG + 0.03), colour,
                 (0.004, 0.004, 0.005))
    glint = nt.nodes.new("ShaderNodeVectorMath")
    glint.operation = "DOT_PRODUCT"
    nt.links.new(d, glint.inputs[0])
    spot = np.array([-0.3, -1.0, 0.36])
    glint.inputs[1].default_value = tuple(spot / np.linalg.norm(spot))
    size = math.cos(math.radians((0.3 if sheet.get("glint") else 0.14) * iris_deg))
    colour = mix(nt, rng(nt, glint.outputs["Value"], 0.0, 1.0, size, size + 0.002), colour, (1.0, 1.0, 1.0))
    nt.links.new(colour, bsdf.inputs["Base Color"])
    return mat


def _eye_directions(eyes):
    """Write on every eyeball vertex the direction it faces from its own eye's centre."""
    me = eyes.data
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    left = co[:, 0] > 0
    d = np.zeros_like(co)
    for side in (left, ~left):
        if side.any():
            v = co[side] - co[side].mean(axis=0)
            d[side] = v / np.maximum(np.linalg.norm(v, axis=1), 1e-9)[:, None]
    attr = me.attributes.get("mg_eye") or me.attributes.new("mg_eye", "FLOAT_VECTOR", "POINT")
    attr.data.foreach_set("vector", np.ascontiguousarray(d.ravel(), dtype=np.float32))
    return left


def _fine_lashes(lashes, eyes, keep=0.5, lower=True):
    """Shorter, finer lashes: every lash tip is drawn back towards the lid (the base mesh's are made
    for a see-through lash picture; as solid shapes they are heavy black fringes that read as
    eyeliner). lower=False takes the lashes under the eye away altogether (a man's, a boy's)."""
    me = lashes.data
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    eco = np.empty(len(eyes.data.vertices) * 3)
    eyes.data.vertices.foreach_get("co", eco)
    eco = eco.reshape(-1, 3)
    for sign in (1, -1):
        mine = np.where(co[:, 0] * sign > 0)[0]
        ball = eco[eco[:, 0] * sign > 0]
        if not len(mine) or not len(ball):
            continue
        dist = np.linalg.norm(co[mine] - ball.mean(axis=0), axis=1)
        roots = mine[dist <= np.median(dist)]
        tips = mine[dist > np.median(dist)]
        for i in tips:
            near = roots[np.argmin(np.linalg.norm(co[roots] - co[i], axis=1))]
            co[i] = co[near] + (co[i] - co[near]) * keep
    me.vertices.foreach_set("co", co.ravel())
    me.update()
    if not lower:
        import bmesh
        centres = {sign: eco[eco[:, 0] * sign > 0].mean(axis=0) for sign in (1, -1) if (eco[:, 0] * sign > 0).any()}
        bm = bmesh.new()
        bm.from_mesh(me)
        under = [f for f in bm.faces
                 if f.calc_center_median().z < centres.get(1 if f.calc_center_median().x > 0 else -1, eco.mean(axis=0))[2]]
        bmesh.ops.delete(bm, geom=under, context="FACES")
        bm.to_mesh(me)
        bm.free()
        me.update()


def dress(parts, sheet, data=None, root=None):
    """Skin on the body; the eyes; the lashes. A drawn (toon) style keeps flat colours: the iris, the
    pupil and the highlight are then whole faces of the eyeball, each its own material."""
    body = parts.get("body")
    toon = sheet.get("shading") == "toon"
    if body is not None:
        marks = _face_marks(data) if data is not None and not toon else None
        if marks is not None:
            co = np.empty(len(body.data.vertices) * 3, dtype=np.float32)
            body.data.vertices.foreach_get("co", co)
            attr = body.data.attributes.get("mg_rest") or body.data.attributes.new("mg_rest", "FLOAT_VECTOR", "POINT")
            attr.data.foreach_set("vector", co)
        body.data.materials.append(_skin_material(sheet, marks, root))
    lashes = parts.get("eyelashes")
    eyes = parts.get("eyes")
    if lashes is not None:
        female = float(sheet.get("female", 0.5) or 0.0)
        child = float(sheet.get("age") or 30) < 13
        # a woman's lashes are dark and full; a man's short, brown and only above the eye
        lashes.data.materials.append(_material("eyelashes", "#1a1410" if female >= 0.5 or toon else "#3a2c22", 0.7))
        lashes[KEEP_DETAIL] = True
        if eyes is not None and not toon:
            _fine_lashes(lashes, eyes, 0.3 if child else 0.2 + 0.3 * female, lower=female >= 0.5)
        elif eyes is not None:  # a drawn eye: one bold line of upper lashes, none under the eye (a black band there
            _fine_lashes(lashes, eyes, 0.6, lower=False)  # read as a dark hollow from a distance)
    if eyes is None:
        return
    eyes[KEEP_DETAIL] = True
    if not toon:
        _eye_directions(eyes)
        eyes.data.materials.append(_eye_material(sheet))
        return
    for m in (_material("sclera", "#ece8e2", 0.25, specular=0.6), _material("iris", sheet.get("eyes") or "#4a3322", 0.3),
              _material("pupil", "#050505", 0.15), _material("eye_glint", "#ffffff", 0.2)):
        eyes.data.materials.append(m)
    iris_deg = float(sheet.get("iris_deg") or IRIS_DEG)
    pupil_deg = PUPIL_DEG * iris_deg / IRIS_DEG
    glint = sheet.get("glint")  # a drawn eye's white highlight, up and to one side of the pupil
    glint_dir = np.array([-0.35, -1.0, 0.4]) / np.linalg.norm([-0.35, -1.0, 0.4])
    me = eyes.data
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    left = co[:, 0] > 0
    centres = {True: co[left].mean(axis=0), False: co[~left].mean(axis=0)}
    forward = np.array([0.0, -1.0, 0.0])
    for poly in me.polygons:
        c = np.array(poly.center)
        d = c - centres[bool(c[0] > 0)]
        d /= max(np.linalg.norm(d), 1e-9)
        angle = math.degrees(math.acos(max(-1.0, min(1.0, float(d @ forward)))))
        poly.material_index = 2 if angle < pupil_deg else 1 if angle < iris_deg else 0
        if glint and math.degrees(math.acos(max(-1.0, min(1.0, float(d @ glint_dir))))) < 0.28 * iris_deg:
            poly.material_index = 3


# --- clips ----------------------------------------------------------------------------

def _key(rig, frames, values):
    """Key pose-bone rotations: values {bone: [(x, y, z) degrees per key]} over the frames."""
    for bone, keys in values.items():
        pb = rig.pose.bones.get(bone)
        if pb is None:
            continue
        pb.rotation_mode = "XYZ"
        for f, rot in zip(frames, keys):
            pb.rotation_euler = Euler([math.radians(a) for a in rot])
            pb.keyframe_insert("rotation_euler", frame=f)


def rig_test_clip(rig, fps=24, seconds=4.0):
    """A short loop that moves every main joint, so the skinning can be seen working before real
    clips exist: breathe, look round, raise the right arm and wave, bend a knee, back to rest."""
    action = bpy.data.actions.new("rig_test")
    action.use_fake_user = True  # kept and exported once the skeleton is back in its rest pose
    rig.animation_data_create()
    rig.animation_data.action = action
    n = int(round(fps * seconds))
    frames = [1, n // 4 + 1, n // 2 + 1, 3 * n // 4 + 1, n + 1]
    z = (0, 0, 0)
    _key(rig, frames, {
        "spine_03": [z, (3, 0, 0), z, (3, 0, 0), z],
        "head": [z, (0, 35, 0), (-8, 0, 0), (0, -35, 0), z],
        "upperarm_r": [z, (0, 0, -75), (0, 0, -80), (0, 0, -75), z],
        "lowerarm_r": [z, (40, 0, 0), (75, 0, 0), (40, 0, 0), z],
        "hand_r": [z, (0, 0, 25), (0, 0, -25), (0, 0, 25), z],
        "upperarm_l": [z, (0, 0, 10), (25, 0, 10), (0, 0, 10), z],
        "thigh_l": [z, z, (-35, 0, 0), z, z],
        "calf_l": [z, z, (50, 0, 0), z, z],
    })
    for fc in getattr(action, "fcurves", []) or []:
        for kp in fc.keyframe_points:
            kp.interpolation = "BEZIER"
    scene = bpy.context.scene
    scene.render.fps = fps
    scene.frame_start, scene.frame_end = 1, n
    return {"name": "rig_test", "frames": n, "fps": fps, "seconds": seconds}


CLIPS = {"rig_test": rig_test_clip}


def clip_actions(arm):
    """The clips on a character's skeleton (every action kept with it), in name order."""
    acts = [a for a in bpy.data.actions if a.use_fake_user or (arm.animation_data and a == arm.animation_data.action)]
    return sorted(acts, key=lambda a: a.name)


def render_clip_strips(out_dir, count=4):
    """`count` pictures across each clip (the studio's three-quarter view), for the clip strips the
    critic and the person see. Returns {clip: [paths]}; the skeleton is left on its first clip."""
    from . import rig as studio
    arm = rig_object()
    if arm is None or arm.animation_data is None:
        return {}
    first = arm.animation_data.action
    out = {}
    for act in clip_actions(arm):
        arm.animation_data.action = act
        a, b = (int(v) for v in act.frame_range)
        frames = [a + (b - a) * k // max(1, count - 1) for k in range(count)] if count > 1 else [a]
        paths = []
        for i, f in enumerate(frames):
            bpy.context.scene.frame_set(f)
            paths += studio.render_views(out_dir, ["three_quarter"], prefix=f"clip_{act.name}_{i}")
        out[act.name] = paths
    arm.animation_data.action = first
    return out


def _arm_clearance(made, pieces):
    """How far (radians) to turn the upper arms out so the hands clear the clothes: the library's
    arms swing past its own body, so what the clothes stand out past the body where the hands pass
    (the upper thigh, below the hips: a flared skirt, a coat) is made up by the upper arm. 0 when
    the clothes there lie close."""
    from . import character_parts as cp
    body = made["parts"].get("body")
    rig = made["rig"]
    if body is None or "thigh_l" not in rig.data.bones or "upperarm_l" not in rig.data.bones:
        return 0.0
    hip = rig.data.bones["thigh_l"].head_local.z
    # where the hands hang and swing: from just below the hip joint to the middle of the thigh,
    # where a coat's tails and a skirt flare out widest past them
    lo, hi = hip - 0.4, hip - 0.05
    upper = rig.data.bones["upperarm_l"].length

    arms = ("clavicle", "upperarm", "lowerarm") + HAND_PREFIXES  # the arms hang beside the hips at rest

    def widest(objs):
        best = 0.0
        for o in objs:
            co = np.empty(len(o.data.vertices) * 3)
            o.data.vertices.foreach_get("co", co)
            co = co.reshape(-1, 3)
            names = {g.index: g.name for g in o.vertex_groups}
            on_arm = np.array([bool(v.groups) and names.get(max(v.groups, key=lambda g: g.weight).group, "")
                               .startswith(arms) for v in o.data.vertices], dtype=bool)
            band = co[(co[:, 2] > lo) & (co[:, 2] < hi) & ~on_arm]
            if len(band):
                best = max(best, float(np.abs(band[:, 0]).max()))
        return best

    cloth = []
    for name, o in pieces.items():
        base = name.split(".")[0]
        for tail in ("_tails", "_skirt"):
            base = base[:-len(tail)] if base.endswith(tail) else base
        # what hangs beside the thighs; not shoes, greaves, gloves, a bag, or a cape (behind the arms)
        if o.type == "MESH" and base in cp.GARMENTS and cp.GARMENTS[base]["kind"] not in ("shoes", "greaves", "hands",
                                                                                         "bag", "back"):
            cloth.append(o)
    # the bare body from its own data (the skin under trousers is taken off the body mesh)
    m = cp.Map(made["data"])
    keep = ~np.array([str(n).startswith(arms) for n in m.main], dtype=bool)
    band = m.v[(m.v[:, 2] > lo) & (m.v[:, 2] < hi) & keep]
    bare = float(np.abs(band[:, 0]).max()) if len(band) else 0.0
    extra = widest(cloth) - bare if cloth and bare else 0.0
    # trousers stand off the thigh a couple of centimetres, which the library's swing already clears
    if extra <= 0.025 or upper <= 1e-6:
        return 0.0
    return math.asin(min(0.3, (extra - 0.015) / upper))


# bones a built piece may go on (tools.character.PIECE_BONES); a hand's piece measures the fingers too
FRAME_BONES = ("pelvis", "spine_01", "spine_02", "spine_03", "neck_01", "head", "clavicle_l", "clavicle_r",
               "upperarm_l", "upperarm_r", "lowerarm_l", "lowerarm_r", "hand_l", "hand_r", "thigh_l", "thigh_r",
               "calf_l", "calf_r", "foot_l", "foot_r")


def bone_frames(data):
    """For each bone a piece may be fixed to: where it runs from its joint ("to"), and the extent of
    the body whose skin follows it most ("x", "y", "z": [low, high] from the joint), in metres."""
    v = np.asarray(data["vertices"])
    names = [b["name"] for b in data["bones"]]
    main = np.full(len(v), -1)
    for i, pairs in enumerate(data["weights"]):
        if pairs:
            main[i] = max(pairs, key=lambda p: p[1])[0]
    bones = {b["name"]: b for b in data["bones"]}
    body = sorted({i for f in data["parts"]["body"]["faces"] for i in f})
    on_body = np.zeros(len(v), dtype=bool)
    on_body[body] = True
    out = {}
    for name in FRAME_BONES:
        if name not in bones:
            continue
        head, tail = np.array(bones[name]["head"]), np.array(bones[name]["tail"])
        side = name[-2:] if name.endswith(("_l", "_r")) else ""
        mine = [i for i, n in enumerate(names) if n == name or (name.startswith("hand_") and n.endswith(side)
                                                                and n.split("_")[0] in ("thumb", "index", "middle",
                                                                                         "ring", "pinky"))]
        pts = v[np.isin(main, mine) & on_body] - head
        entry = {"to": [round(float(x), 4) for x in tail - head]}
        if len(pts):
            for k, axis in enumerate("xyz"):
                entry[axis] = [round(float(pts[:, k].min()), 4), round(float(pts[:, k].max()), 4)]
        out[name] = entry
    return out


def _built_piece(spec, made):
    """A piece a builder wrote (spec["file"]: its module with build()), made, joined into one mesh
    and fixed to its bone (character_parts.attach_piece)."""
    import importlib.util
    from . import character_parts
    loader = importlib.util.spec_from_file_location("mg_piece_" + spec["name"], spec["file"])
    module = importlib.util.module_from_spec(loader)
    loader.loader.exec_module(module)
    obj = helpers.finalize_part(module.build(), spec["name"], 0.0015)
    obj[PIECE_KEY] = spec["name"]
    out = character_parts.attach_piece(obj, made["rig"], character_parts.Map(made["data"]), spec)
    for o in out:
        o[PIECE_KEY] = spec["name"]
    return out


PIECE_KEY = "mg_piece"  # on a built piece: not cloth (a sword's grip sits inside the fist by design)


def _feet_on_floor(objs):
    """A robot's foot plates, built about the ankle, set down so their soles touch the floor."""
    for obj in objs:
        co = np.empty(len(obj.data.vertices) * 3)
        obj.data.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)
        co[:, 2] -= co[:, 2].min()
        obj.data.vertices.foreach_set("co", co.ravel())
        obj.data.update()


def build_character(step):
    """The job step: the body for the sheet, its skin and eyes, its clips. Returns what was made."""
    from . import rig as studio
    bpy.context.scene[studio.COMPACT_BAKE] = True
    look = step.get("look") or {}
    toon = look.get("shading") == "toon"
    made = build(step["body"], step["root"], step.get("cache"), eye_cuts=2 if toon else 1)
    if step.get("frames_only"):  # the body measured round each bone, for the builders of pieces
        return {"height": round(made["height"], 4), "frames": {**bone_frames(made["data"]),
                                                               "height_m": round(made["height"], 4)}}
    hair_look = look.get("hair") or {}
    dress(made["parts"], {**(step.get("sheet") or {}),
                          **{k: look[k] for k in ("skin", "eyes", "iris_deg", "glint", "shading", "skin_look") if look.get(k)},
                          "stubble": hair_look.get("stubble"), "hair_colour": hair_look.get("colour")},
          made["data"], step["root"])
    pieces = {}
    if look:
        from . import character_parts
        dressed = character_parts.dress_up(look, made["data"], made["rig"], made["parts"])
        pieces = dressed["pieces"]
        for spec in step.get("pieces") or []:  # built from scratch by the build team, fixed to a bone
            for obj in _built_piece(spec, made):
                pieces[obj.name] = obj
        if look.get("bones"):  # a skeleton: a designed bone for every bone of the rig (skeleton_kit)
            from . import skeleton_kit
            for obj in skeleton_kit.build(made, look.get("skin") or "#e3dac6"):
                pieces[obj.name] = obj
        if look.get("beast"):  # a werewolf: a beast's head, fur and claws on the person's body (beast_kit)
            from . import beast_kit
            for name in ("eyes", "eyelashes"):
                obj = made["parts"].pop(name, None)
                if obj is not None:
                    bpy.data.objects.remove(obj)
            for name in [k for k in pieces if k.split(".")[0] in ("brows", "glasses", "tusks")
                         or k.startswith(("hair", "ponytail", "bun"))]:
                bpy.data.objects.remove(pieces.pop(name))
            pieces.update(beast_kit.build(made, look))
        if look.get("hide_body"):  # a robot or a skeleton: its plates or bones alone, no skin, eyes or mouth
            for name in ("body", "eyes", "eyelashes"):
                obj = made["parts"].pop(name, None)
                if obj is not None:
                    bpy.data.objects.remove(obj)
            for name in [k for k in pieces if k.split(".")[0] in ("brows", "glasses", "tusks")
                         or k.startswith(("hair", "ponytail", "bun"))]:
                bpy.data.objects.remove(pieces.pop(name))
            _feet_on_floor([o for o in pieces.values() if o.vertex_groups.get("foot_l") or o.vertex_groups.get("foot_r")])
        if look.get("shading") == "toon":
            character_parts.toonify([o for o in bpy.context.scene.objects if o.type == "MESH" and o.get(helpers.PART_KEY)],
                                    made["rig"], look.get("outline", 0.004))
    mouth, expressions = {}, []
    if step.get("expressions", True) and "body" in made["parts"] and not look.get("beast"):  # teeth, tongue, the face's shape keys
        mouth = mouth_parts(made["data"], made["rig"], step["root"], step.get("cache"))
        if look.get("shading") == "toon":  # made after the drawn look: the same cel bands (no ink shell inside the mouth)
            from . import character_parts
            for mat in {m for o in mouth.values() for m in o.data.materials if m is not None}:
                if "mg_outline" not in mat.keys():
                    character_parts._toon(mat)
                    mat["mg_outline"] = float(look.get("outline", 0.004))
        expressions = add_expressions({**made["parts"], **pieces, **mouth}, step["body"], made["data"], step["root"],
                                      step.get("cache"))
    clips = []
    if step.get("library") and step.get("library_clips"):
        from . import retarget
        moved, _ = retarget.library_clips(step["library"], made["rig"], step["library_clips"],
                                          arm_out=_arm_clearance(made, pieces))
        clips += moved
        if moved:  # the first clip is the one on the skeleton when the file opens
            made["rig"].animation_data.action = bpy.data.actions[moved[0]["name"]]
            first = bpy.data.actions[moved[0]["name"]]
            bpy.context.scene.frame_start, bpy.context.scene.frame_end = (int(v) for v in first.frame_range)
    for name in step.get("clips") or []:
        fn = CLIPS.get(name)
        if fn is not None:
            clips.append(fn(made["rig"]))
    springs = {}
    if pieces and step.get("physics", True) and "body" in made["parts"]:
        from . import physics_bake
        springs = physics_bake.run(made["rig"], list(pieces.values()), made["parts"]["body"],
                                   fps=bpy.context.scene.render.fps)
    # measured and saved in the rest pose: no clip on the skeleton (every clip is kept with it, marked
    # to keep, and exported all the same)
    if made["rig"].animation_data:
        made["rig"].animation_data.action = None
    for pb in made["rig"].pose.bones:
        pb.rotation_euler = Euler((0, 0, 0))
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.location = (0, 0, 0)
        pb.scale = (1, 1, 1)
    bpy.context.scene.frame_set(bpy.context.scene.frame_start)
    every = {**made["parts"], **pieces, **mouth}
    lo, hi = helpers.bounds(list(every.values()))
    return {"height": round(made["height"], 4), "bones": len(made["rig"].data.bones), "clips": clips,
            "springs": springs, "expressions": expressions,
            "size": [round(v, 4) for v in (hi - lo)], "ground": round(lo.z, 5),
            "parts": {o.name: {"vertices": len(o.data.vertices), "faces": len(o.data.polygons)}
                      for o in every.values()}}


# --- face expressions -------------------------------------------------------------------
#
# Shape keys made from the CC0 ARKit-style face units MakeHuman's community made for this same base
# mesh (assets_cc0/face_units: one "vertex dx dy dz" line per moved vertex, like the body targets).
# The units move the skin, the lashes, the lower teeth and the tongue (the base mesh carries teeth
# and a tongue as helper pieces), so the mouth opens with its teeth. A key is a mix of units; a game
# or the viewer sets each key's weight 0..1.

FACE_UNITS = "face_units/faceunits"  # beside the body data folder, in assets_cc0
EXPRESSIONS = {
    "blink_l": {"eyeBlinkLeft": 1.0},
    "blink_r": {"eyeBlinkRight": 1.0},
    "blink": {"eyeBlinkLeft": 1.0, "eyeBlinkRight": 1.0},
    "smile": {"mouthSmileLeft": 1.0, "mouthSmileRight": 1.0, "cheekSquintLeft": 0.8, "cheekSquintRight": 0.8,
              "eyeSquintLeft": 0.35, "eyeSquintRight": 0.35, "mouthDimpleLeft": 0.3, "mouthDimpleRight": 0.3,
              "jawOpen": 0.08},
    "angry": {"browDownLeft": 1.0, "browDownRight": 1.0, "noseSneerLeft": 0.8, "noseSneerRight": 0.8,
              "eyeSquintLeft": 0.5, "eyeSquintRight": 0.5, "mouthPressLeft": 0.6, "mouthPressRight": 0.6,
              "mouthFrownLeft": 0.6, "mouthFrownRight": 0.6, "mouthUpperUpLeft": 0.2, "mouthUpperUpRight": 0.2},
    # mouth shapes for talking: "ah", "oh", "ee" and the closed lips of m, b and p
    "mouth_open": {"jawOpen": 0.55, "mouthLowerDownLeft": 0.2, "mouthLowerDownRight": 0.2},
    "mouth_o": {"jawOpen": 0.3, "mouthFunnel": 0.7, "mouthPucker": 0.35},
    "mouth_ee": {"jawOpen": 0.15, "mouthStretchLeft": 0.55, "mouthStretchRight": 0.55, "mouthSmileLeft": 0.2,
                 "mouthSmileRight": 0.2},
    "mouth_mbp": {"mouthPressLeft": 0.7, "mouthPressRight": 0.7, "mouthRollLower": 0.25, "mouthRollUpper": 0.2},
}
# the base mesh's own pieces inside the mouth: (groups, colour, roughness)
MOUTH_PARTS = {"teeth": (("helper-upper-teeth", "helper-lower-teeth"), "#e9e3d3", 0.3),
               "tongue": (("helper-tongue",), "#b05a5e", 0.45)}
KEYED_PARTS = {"body": ("body",), "eyelashes": ("helper-l-eyelashes-1", "helper-l-eyelashes-2",
                                                 "helper-r-eyelashes-1", "helper-r-eyelashes-2"),
               "teeth": MOUTH_PARTS["teeth"][0], "tongue": MOUTH_PARTS["tongue"][0]}
FOLLOW_SKIN = ("brows", "tusks")  # pieces laid on the skin: each vertex moves as the nearest skin vertex does
SAME_VERTEX = 0.002       # metres: a part's vertex this close to a base-mesh vertex is that vertex
_UNITS = {}


def face_units_dir(root):
    return os.path.join(os.path.dirname(os.path.normpath(root)), *FACE_UNITS.split("/"))


def face_unit(path):
    """One face unit's offsets as (vertex indices, offsets), unscaled, Z up, read once."""
    if path not in _UNITS:
        with open(path, encoding="utf-8") as f:
            rows = [line.split() for line in f if line.strip() and not line.startswith("#")]
        idx = np.array([int(r[0]) for r in rows], dtype=np.int64)
        _UNITS[path] = (idx, _to_z_up([[float(x) for x in r[1:4]] for r in rows]).reshape(-1, 3))
    return _UNITS[path]


def expression_offsets(units_dir, recipe, count):
    """The offsets of every base-mesh vertex (count of them) for one expression's mix of units;
    units missing from the folder are skipped."""
    out = np.zeros((count, 3))
    for name, w in recipe.items():
        path = os.path.join(units_dir, name + ".target")
        if os.path.isfile(path):
            idx, off = face_unit(path)
            keep = idx < count
            out[idx[keep]] += w * off[keep]
    return out


def body_scale(body, root, cache_dir=None):
    """How much make_body scaled the shaped base mesh (to the body's height), times a drawn style's
    head size: the face units are made for the unscaled mesh."""
    data = body_data(root, cache_dir)
    prop = body.get("style_proportions") or {}
    verts = restyle(data, data.shape(body), prop)
    faces, _ = data.faces(["body"])
    z = verts[sorted({v for f in faces for v in f})][:, 2]
    want = float(body.get("height_cm") or typical_height_cm(body.get("age", 25), body.get("female", 0.5))) / 100.0
    return want / max(float(z.max() - z.min()), 1e-6) * float(prop.get("head", 1.0))


def mouth_parts(made, rig, root, cache_dir=None):
    """The teeth and the tongue: the base mesh's own pieces inside the mouth, skinned wholly to the
    head (the face units open the jaw), in plain materials. Returns {name: object}."""
    data = body_data(root, cache_dir)
    out = {}
    for name, (groups, colour, rough) in MOUTH_PARTS.items():
        groups = [g for g in groups if g in data.groups]
        faces = [f for g in groups for f in data.groups[g]["faces"]]
        uvs = [u for g in groups for u in data.groups[g]["uvs"]]
        if not faces:
            continue
        obj, _ = skinned_part(name, made, faces, uvs, rig)
        for vg in list(obj.vertex_groups):
            obj.vertex_groups.remove(vg)
        obj.vertex_groups.new(name="head").add(list(range(len(obj.data.vertices))), 1.0, "REPLACE")
        obj.data.materials.append(_material(f"{name}_mat", colour, roughness=rough, subsurface=0.1))
        out[name] = obj
    return out


def add_expressions(parts, body, made, root, cache_dir=None, units_dir=None):
    """Shape keys for every expression (EXPRESSIONS) on the body, lashes, teeth and tongue, and on
    the pieces laid on the skin (brows). parts: {name: object}. Returns the key names made ([]
    without the face units)."""
    from mathutils.kdtree import KDTree
    units_dir = units_dir or face_units_dir(root)
    if not os.path.isdir(units_dir):
        return []
    data = body_data(root, cache_dir)
    positions = np.asarray(made["vertices"])
    count = len(positions)
    scale = body_scale(body, root, cache_dir)
    offsets = {k: expression_offsets(units_dir, r, count) * scale for k, r in EXPRESSIONS.items()}
    keyed = []
    for name, groups in KEYED_PARTS.items():
        obj = parts.get(name)
        cand = sorted({v for g in groups if g in data.groups for v in data.groups[g]["verts"]})
        if obj is None or obj.type != "MESH" or not cand:
            continue
        tree = KDTree(len(cand))
        for i in cand:
            tree.insert(Vector(positions[i]), int(i))
        tree.balance()
        near = [tree.find(obj.matrix_world @ v.co) for v in obj.data.vertices]
        _keys(obj, {k: [Vector(off[i]) if d < SAME_VERTEX else Vector() for _, i, d in near]
                    for k, off in offsets.items()})
        keyed.append(name)
    skin = parts.get("body")
    if skin is not None and skin.data.shape_keys is not None:
        for name, obj in parts.items():
            if obj is not None and obj.type == "MESH" and name.split(".")[0].startswith(FOLLOW_SKIN):
                _follow(obj, skin)
                keyed.append(name)
    return list(EXPRESSIONS) if keyed else []


def _keys(obj, deltas):
    """A shape key per name on obj from per-vertex offsets (a Basis first), all at weight 0."""
    if obj.data.shape_keys is None:
        obj.shape_key_add(name="Basis", from_mix=False)
    for key, offs in deltas.items():
        kb = obj.shape_key_add(name=key, from_mix=False)
        for v, d in zip(kb.data, offs):
            v.co = v.co + d
        kb.value = 0.0


def _follow(obj, skin, reach=0.03):
    """Shape keys on a piece laid on the skin: each vertex moves as the nearest skin vertex does."""
    from mathutils.kdtree import KDTree
    basis = skin.data.shape_keys.key_blocks[0].data
    tree = KDTree(len(basis))
    for i, v in enumerate(basis):
        tree.insert(skin.matrix_world @ v.co, i)
    tree.balance()
    near = [tree.find(obj.matrix_world @ v.co) for v in obj.data.vertices]
    _keys(obj, {kb.name: [(kb.data[i].co - basis[i].co) if d < reach else Vector() for _, i, d in near]
                for kb in skin.data.shape_keys.key_blocks[1:]})


# --- checks ---------------------------------------------------------------------------

MIN_EDGE = 0.004  # edges shorter than this are left out of the stretch test
TEST_POSES = {
    "arms_up": {"upperarm_l": (0, 0, 60), "upperarm_r": (0, 0, -60)},
    "elbows_bent": {"lowerarm_l": (0, 0, 70), "lowerarm_r": (0, 0, -70)},
    "knee_up": {"thigh_l": (-70, 0, 0), "calf_l": (90, 0, 0)},
    "look_round": {"head": (0, 40, 0), "neck_01": (15, 0, 0)},
    "twist": {"spine_02": (0, 30, 0), "spine_03": (0, 20, 0)},
}


def _pose(rig, angles):
    """Rotate pose bones by {name: (x, y, z) degrees} from rest; names missing from the rig are
    skipped. A bone keeps its rotation mode (a spring bone's baked keys are quaternions, and a bone
    switched to Euler would ignore them)."""
    for pb in rig.pose.bones:
        pb.rotation_euler = Euler((0, 0, 0))
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.location = (0, 0, 0)
        pb.scale = (1, 1, 1)
    for name, rot in angles.items():
        pb = rig.pose.bones.get(name)
        if pb is not None:
            e = Euler([math.radians(a) for a in rot])
            if pb.rotation_mode == "QUATERNION":
                pb.rotation_quaternion = e.to_quaternion()
            else:
                pb.rotation_euler = e
    bpy.context.view_layer.update()


def _edge_lengths(obj, evaluated=True):
    if evaluated:
        dg = bpy.context.evaluated_depsgraph_get()
        ev = obj.evaluated_get(dg)
        me = ev.to_mesh()
    else:
        me = obj.data
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    ed = np.empty(len(me.edges) * 2, dtype=np.int64)
    me.edges.foreach_get("vertices", ed)
    ed = ed.reshape(-1, 2)
    out = np.linalg.norm(co[ed[:, 0]] - co[ed[:, 1]], axis=1)
    if evaluated:
        ev.to_mesh_clear()
    return out


def rig_report(test_poses=None):
    """What the skeleton and the skinning are like: bones, any vertex with no weight, the largest
    weight count per vertex, and how far edges stretch in test poses (the 99.9th percentile ratio of
    posed to rest length; near 1 means the skin follows the bones cleanly, over 3 means a vertex is
    weighted to the wrong bone)."""
    rig = rig_object()
    if rig is None:
        return {"rig": False}
    test_poses = TEST_POSES if test_poses is None else test_poses
    bodies = [o for o in bpy.context.scene.objects if o.type == "MESH" and o.get(helpers.PART_KEY) and skinned(o)]
    names = {b.name for b in rig.data.bones}
    out = {"rig": True, "bones": len(rig.data.bones), "deform_bones": sum(1 for b in rig.data.bones if b.use_deform),
           "bone_names": sorted(names), "skinned": sorted(o.name for o in bodies), "unweighted": {},
           "max_influences": 0, "stretch": {}, "foreign_groups": {}}
    for obj in bodies:
        missing, most = 0, 0
        for v in obj.data.vertices:
            n = sum(1 for g in v.groups if g.weight > 1e-4)
            most = max(most, n)
            missing += n == 0
        out["unweighted"][obj.name] = missing
        out["max_influences"] = max(out["max_influences"], most)
        out["foreign_groups"][obj.name] = sorted(g.name for g in obj.vertex_groups if g.name not in names)
    rest = {o.name: _edge_lengths(o, evaluated=False) for o in bodies}
    out["stretch_by_part"] = {}
    for label, angles in test_poses.items():
        _pose(rig, angles)
        worst = 1.0
        for obj in bodies:
            posed = _edge_lengths(obj)
            r = rest[obj.name]
            ok = r > MIN_EDGE  # a cloth's thickness edges are a few mm: their ratio swings without meaning
            ratio = posed[ok] / r[ok]  # stretching tears; squeezing (cloth bunching in a bend) does not
            value = float(np.percentile(ratio, 99.9)) if ratio.size else 1.0
            worst = max(worst, value)
            part = out["stretch_by_part"].setdefault(obj.name, {})
            part[label] = round(value, 3)
        out["stretch"][label] = round(worst, 3)
        if label in POKE_POSES:
            out.setdefault("poke", {})[label] = poke_through(bodies)
    out.setdefault("poke", {})["rest"] = (_pose(rig, {}), poke_through(bodies))[1]
    _pose(rig, {})
    out["scalp"] = scalp_cover(bodies)
    out["feet"], out["stance"] = foot_report(rig)
    _pose(rig, {})
    return out


HAIR_PIECES = ("hair", "hair_strands", "hair_spikes", "ponytail", "bun", "hair_locks", "hair_sides", "hair_sides_locks",
               "hair_braids", "hair_under")  # every piece the hair tools make (character_parts.hair)
SCALP_KEY = "mg_scalp"  # how much each body vertex takes the hair's colour (character_parts.tint_scalp)


def scalp_cover(objs, reach=0.03):
    """How much of the top of the scalp the hair covers, in the rest pose: of the body's hair-bearing
    vertices that face upwards (the crown, where a bald patch shows from every angle), the share with
    hair within `reach` metres straight out of the skin. Cropped sides are left out: there the tinted
    scalp is the hair."""
    from mathutils.bvhtree import BVHTree
    body = next((o for o in objs if o.name.split(".")[0] == "body"), None)
    hairs = [o for o in objs if o.name.split(".")[0] in HAIR_PIECES]
    attr = body.data.attributes.get(SCALP_KEY) if body is not None else None
    if attr is None or not hairs:
        return {"checked": 0, "covered": 0, "share": None, "hair": bool(hairs)}
    values = np.empty(len(attr.data), dtype=np.float32)
    attr.data.foreach_get("value", values)
    if not values.size or values.max() <= 0:
        return {"checked": 0, "covered": 0, "share": None, "hair": True}
    grows = values > 0.5 * values.max()
    dg = bpy.context.evaluated_depsgraph_get()
    trees = [BVHTree.FromObject(o, dg) for o in hairs]
    ev = body.evaluated_get(dg)
    me = ev.to_mesh()
    checked = covered = 0
    for v in me.vertices:
        if v.index >= len(grows) or not grows[v.index] or v.normal.z < 0.3:
            continue
        checked += 1
        p, n = v.co, v.normal
        covered += any(t.ray_cast(p + n * 0.0005, n, reach)[0] is not None for t in trees)
    ev.to_mesh_clear()
    return {"checked": checked, "covered": covered, "share": round(covered / checked, 4) if checked else None,
            "hair": True}


MOVING_CLIPS = ("walk", "jog", "run", "sprint", "strafe")  # in place: the planted foot runs back along Y by design
FREE_CLIPS = ("dance",)  # feet that pivot and shuffle on the floor by design: their slide is shown, not held to
PLANTED_M = 0.02  # a foot within this of its lowest point in the clip is on the ground


def _foot_points(rig, names):
    mw = rig.matrix_world
    return {n: mw @ rig.pose.bones[n].head for n in names if rig.pose.bones.get(n)}


def foot_report(rig, samples=40):
    """How the feet behave in the clips. feet: for each looping clip, how far each foot jumps between
    the loop's last frame and its first, beyond an ordinary frame's step (seam_m), and the worst slide of a planted foot during one
    stretch on the ground (slide_m): sideways only in a clip that walks or runs in place, every way
    in the others. stance: in the idle clip (else the rest pose), the ankles' spread against the
    hips' spread and how far the pelvis stands from the point between the feet."""
    feet, stance = {}, {}
    if rig.animation_data is None:
        rig.animation_data_create()
    before = rig.animation_data.action
    scene = bpy.context.scene
    names = ("ball_l", "ball_r", "foot_l", "foot_r", "thigh_l", "thigh_r", "pelvis")
    actions = sorted((a for a in bpy.data.actions if a.use_fake_user or a == before), key=lambda a: a.name)
    idle = next((a for a in actions if a.name.lower() == "idle_loop"), None) or next(
        (a for a in actions if a.name.lower().startswith("idle")), None)
    try:
        for act in actions:
            looping = "loop" in act.name.lower()
            if not looping and act is not idle:
                continue
            rig.animation_data.action = act
            a, b = (int(round(v)) for v in act.frame_range)
            step = max(1, (b - a) // samples)
            frames = list(range(a, b + 1, step)) + ([b] if (b - a) % step else [])
            track = []
            for f in frames:
                scene.frame_set(f)
                track.append(_foot_points(rig, names))
            if act is idle:
                stance = _stance(track) | {"from": act.name}
            if not looping or len(track) < 2:
                continue
            moving = any(w in act.name.lower() for w in MOVING_CLIPS)
            clip = {"seam_m": 0.0, "slide_m": 0.0, "moving": moving,
                    "free": any(w in act.name.lower() for w in FREE_CLIPS)}
            ends = []
            for f in (a, a + 1, b - 1, b):  # the seam, beside one ordinary frame's step at each end
                scene.frame_set(f)
                ends.append(_foot_points(rig, ("ball_l", "ball_r")))
            for foot in ("ball_l", "ball_r"):
                if all(foot in e for e in ends):
                    p0, p1, q1, q0 = (e[foot] for e in ends)
                    # a loop whose last frame is not a copy of its first steps once across the seam: only
                    # what is more than an ordinary step is a jump
                    jump = (q0 - p0).length - max((p1 - p0).length, (q0 - q1).length)
                    clip["seam_m"] = max(clip["seam_m"], round(max(0.0, jump), 4))
            for foot in ("ball_l", "ball_r"):
                pts = [t[foot] for t in track if foot in t]
                if len(pts) < 2:
                    continue
                low = min(p.z for p in pts)
                run = []
                for p in pts + [None]:  # stretches on the ground; None closes the last one
                    if p is not None and p.z <= low + PLANTED_M:
                        run.append(p)
                        continue
                    if len(run) > 1:
                        xs, ys = [q.x for q in run], [q.y for q in run]
                        slide = (max(xs) - min(xs)) if moving else math.hypot(max(xs) - min(xs), max(ys) - min(ys))
                        clip["slide_m"] = max(clip["slide_m"], round(slide, 4))
                    run = []
            feet[act.name] = clip
    finally:
        rig.animation_data.action = before
        scene.frame_set(scene.frame_start)
    if not stance:
        _pose(rig, {})
        stance = _stance([_foot_points(rig, names)]) | {"from": "rest"}
    return feet, stance


def _stance(track):
    """The ankles' spread over the hips' spread (mean) and the pelvis's furthest distance, on the
    floor plan, from the point between the ankles, over the sampled frames."""
    spreads, offsets = [], []
    for t in track:
        if not all(k in t for k in ("foot_l", "foot_r", "thigh_l", "thigh_r", "pelvis")):
            continue
        hips = abs(t["thigh_l"].x - t["thigh_r"].x)
        if hips > 1e-4:
            spreads.append(abs(t["foot_l"].x - t["foot_r"].x) / hips)
        mid = (t["foot_l"] + t["foot_r"]) / 2
        offsets.append(math.hypot(t["pelvis"].x - mid.x, t["pelvis"].y - mid.y))
    if not spreads:
        return {}
    return {"spread": round(sum(spreads) / len(spreads), 3), "pelvis_off_m": round(max(offsets), 4)}


POKE_POSES = ("arms_up", "knee_up", "twist")
SKIN_PARTS = ("body",)
# shoes are built round the foot and the foot inside them is removed, and an open shoe shows the
# instep by design: they are not cloth the skin could show through
NOT_CLOTH = ("body", "eyes", "eyelashes", "brows", "hair", "hair_strands", "hair_spikes", "ponytail", "bun", "glasses",
             "sneakers", "shoes", "flats", "boots", "teeth", "tongue", "tusks")  # teeth, tongue: inside the mouth by design


HAND_PREFIXES = ("hand_", "thumb_", "index_", "middle_", "ring_", "pinky_")


def _hand_vertices(body):
    """The body's vertices that follow a hand or finger bone most."""
    names = {g.index: g.name for g in body.vertex_groups}
    out = set()
    for v in body.data.vertices:
        if v.groups:
            top = max(v.groups, key=lambda g: g.weight)
            if names.get(top.group, "").startswith(HAND_PREFIXES):
                out.add(v.index)
    return out


def poke_through(objs, near=0.03, skip_hands=False):
    """How much skin shows through the clothes as the body is posed now: of the body vertices with
    a garment within `near` metres outside them, the share whose garment surface is found inside
    the skin instead (cast inwards along the vertex normal, up to 2 cm). 0 is perfect. With
    `skip_hands`, a hand pressing into a swinging skirt is left out (in motion it is the arm's
    clearance, not the clothes)."""
    from mathutils.bvhtree import BVHTree
    dg = bpy.context.evaluated_depsgraph_get()
    cloth = [o for o in objs if not o.name.split(".")[0].startswith(NOT_CLOTH) and not o.get(PIECE_KEY)]
    body = next((o for o in objs if o.name.split(".")[0] == "body"), None)
    if not cloth or body is None:
        return {"checked": 0, "through": 0, "share": 0.0}
    trees = [BVHTree.FromObject(o, dg) for o in cloth]
    hands = _hand_vertices(body) if skip_hands else set()
    ev = body.evaluated_get(dg)
    me = ev.to_mesh()
    checked = through = 0
    for v in me.vertices:
        if v.index in hands:
            continue
        p, n = v.co, v.normal
        outside = any(t.ray_cast(p + n * 0.0005, n, near)[0] is not None for t in trees)
        inside = any(t.ray_cast(p - n * 0.0005, -n, 0.012)[0] is not None for t in trees)
        if outside or inside:
            checked += 1
            if inside and not outside:
                through += 1
    ev.to_mesh_clear()
    return {"checked": checked, "through": through, "share": round(through / checked, 4) if checked else 0.0}
