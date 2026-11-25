"""What a beast-headed person has that a person does not (OBJECTS_PLAN.md, Stage 4, route A): a
werewolf's wolf head, the ruff that hides where it meets the neck, a mane, tufts, a tail and claws.
Runs inside Blender only.

The people body gives every measure: the head stands on the rig's head bone, sized from the body's
height; fur and claws are rooted on the body's own surface (found by casting onto it), each piece
wholly on one bone, so all of it moves with the same skeleton and clips as a person. The human head
is drawn in to a stub inside the wolf's skull (its skin is kept whole, so nothing opens at the neck).

The head itself is the creature path's designed beast head (tools/creature_forms.py), laid out by
tools/character.py in cranium radii and handed over in the look ("beast").
"""

import math
import random

import bmesh
import bpy
from mathutils import Vector

from . import creature as cr
from . import helpers

FINGERS = ("thumb", "index", "middle", "ring", "pinky")
PIECE_KEY = "mg_piece"      # character_body.PIECE_KEY (that module imports this one)


def _placed(prims, base, rc):
    """The head's shapes from cranium radii about the neck's end to metres on the body."""
    def pt(p):
        return [base[i] + p[i] * rc for i in range(3)]
    out = []
    for p in prims:
        q = dict(p)
        if "pts" in q:
            q["pts"] = [pt(x) for x in q["pts"]]
            q["r"] = [v * rc for v in q["r"]]
        if "at" in q:
            q["at"] = pt(q["at"])
            q["r"] = q["r"] * rc
        if "rings" in q:
            q["rings"] = [[pt(x) for x in row] for row in q["rings"]]
        out.append(q)
    return out


def _shrink_head(body, rig, centre, keep=0.42):
    """The human head drawn in towards the skull's middle, by how much of each vertex is the head's."""
    names = {g.index for g in body.vertex_groups if g.name == "head" or g.name.startswith(("jaw", "eye", "tongue", "face"))}
    for v in body.data.vertices:
        w = sum(g.weight for g in v.groups if g.group in names)
        if w > 1e-3:
            w = min(1.0, w)
            v.co = centre + (v.co - centre) * (1.0 - (1.0 - keep) * w * w * (3 - 2 * w))
    body.data.update()


class Fur:
    """Locks of fur and claws gathered into two meshes, each lock on one bone."""

    def __init__(self, made, seed):
        self.made = made
        self.body = made["parts"]["body"]
        self.bones = {b["name"]: (Vector(b["head"]), Vector(b["tail"])) for b in made["data"]["bones"]}
        self.H = float(made["height"])
        self.rnd = random.Random(seed)
        self.bm = {"wolf_fur": bmesh.new(), "wolf_claws": bmesh.new()}
        self.deform = {k: b.verts.layers.deform.verify() for k, b in self.bm.items()}
        self.groups = {k: [] for k in self.bm}
        bpy.context.view_layer.update()

    def g(self, mesh, bone):
        names = self.groups[mesh]
        if bone not in names:
            names.append(bone)
        return names.index(bone)

    def skin(self, origin, direction, reach):
        """Where a line from inside the body leaves its skin (or `reach` along it when it meets none)."""
        d = Vector(direction).normalized()
        start = Vector(origin) + d * reach * 2.5
        ok, loc, _n, _i = self.body.ray_cast(start, -d, distance=reach * 2.5)
        return loc if ok else Vector(origin) + d * reach

    def lock(self, root, direction, length, width, bone, out=None, flat=0.4, mesh="wolf_fur"):
        """One lock: rooted under the skin, swelling a little, ending in a point; it leans out from the body."""
        d = Vector(direction).normalized()
        o = Vector(out).normalized() if out is not None else Vector((0, 0, 0))
        j = self.rnd.uniform(0.85, 1.2)
        length, width = length * j, width * self.rnd.uniform(0.85, 1.15)
        sway = Vector((self.rnd.uniform(-1, 1), self.rnd.uniform(-1, 1), self.rnd.uniform(-1, 1))) * length * 0.08
        pts = [root - o * width * 0.5 - d * width * 0.3, root + d * length * 0.3 + o * width * 0.3,
               root + d * length * 0.7 + o * width * 0.25 + sway, root + d * length + o * width * 0.05 + sway * 2]
        cr.tube(self.bm[mesh], pts, [width * 0.9, width * 1.15, width * 0.9, width * 0.2], [flat] * 4, ring=8,
                round_ends=(False, True), up=tuple(o) if o.length > 0.1 else None, dense=3,
                group=self.g(mesh, bone), deform=self.deform[mesh])

    def claw(self, tip, direction, length, r, bone, down=0.35):
        d = Vector(direction).normalized()
        hook = Vector((0, 0, -1)) * length * down
        pts = [tip - d * r * 1.6, tip + d * length * 0.45 + hook * 0.25, tip + d * length + hook]
        pts[-1].z = max(pts[-1].z, self.H * 0.002)
        cr.tube(self.bm["wolf_claws"], pts, [r, r * 0.7, r * 0.06], [0.8] * 3, ring=6, round_ends=(False, False),
                dense=1, group=self.g("wolf_claws", bone), deform=self.deform["wolf_claws"])

    def objects(self, materials):
        out = []
        for name, bm in self.bm.items():
            if not bm.verts:
                bm.free()
                continue
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
            me = bpy.data.meshes.new(name)
            bm.to_mesh(me)
            bm.free()
            obj = bpy.data.objects.new(name, me)
            bpy.context.scene.collection.objects.link(obj)
            for g in self.groups[name]:
                obj.vertex_groups.new(name=g)
            for p in me.polygons:
                p.use_smooth = True
            me.materials.append(materials[name])
            out.append(obj)
        return out


def _ring(fur, bone, t, count, length, width, lean, skip=None, reach=None, bone_for=None):
    """A ring of locks round a bone at t along it, each lying along the bone (towards its end when
    lean > 0) and standing out from the skin."""
    a, b = fur.bones[bone]
    axis = (b - a).normalized()
    c = a + (b - a) * t
    side = axis.cross(Vector((0, 1, 0)))
    side = side.normalized() if side.length > 0.2 else Vector((1, 0, 0))
    other = axis.cross(side).normalized()
    start = fur.rnd.uniform(0, 2 * math.pi)
    for k in range(count):
        ang = start + 2 * math.pi * k / count
        out = side * math.cos(ang) + other * math.sin(ang)
        if skip is not None and skip(out):
            continue
        root = fur.skin(c, out, reach or fur.H * 0.12)
        fur.lock(root, axis * lean + out * 0.25, length, width, bone_for or bone, out=out)


def _fur(fur, base, rc, F, U):
    H, B = fur.H, fur.bones
    # the ruff: two rings of long locks from the back of the skull and the neck, lying back over the
    # shoulders, and a heavier fall from each cheek; this is what hides where the head meets the neck
    back = (-F).normalized()
    centre = base + U * rc * 0.55 + F * rc * 0.1
    S = F.cross(U).normalized()
    # a thick furred neck from the back of the skull to the shoulders (a wolf's neck is as wide as its head)
    n0, n1 = B["neck_01"]
    low = n0 + Vector((0, H * 0.012, -H * 0.015))
    pts = [centre + back * rc * 0.35, base + back * rc * 0.45 - U * rc * 0.35, (base + low) / 2 + back * rc * 0.25, low]
    cr.tube(fur.bm["wolf_fur"], pts, [rc * 0.86, rc * 0.98, rc * 1.08, rc * 1.2], [1.0, 1.0, 0.95, 0.9], ring=16,
            round_ends=(True, True), dense=4, group=fur.g("wolf_fur", "neck_01"), deform=fur.deform["wolf_fur"])
    for k in range(16):                                              # its lower edge breaks into locks over the shoulders
        ang = 2 * math.pi * (k + 0.5) / 16
        out = Vector((math.cos(ang), math.sin(ang) * 0.9, 0))
        root = low + out * rc * 1.0 + Vector((0, 0, rc * 0.25))
        fur.lock(root, Vector((0, 0, -1)) + out * 0.45, rc * 1.0, rc * 0.3, "spine_03" if out.y > -0.3 else "neck_01", out=out)
    for sg in (1, -1):                                               # a fall of fur from each cheek
        for k in range(3):
            root = centre + S * sg * rc * 0.8 + back * rc * (0.05 + 0.22 * k) - U * rc * (0.3 + 0.08 * k)
            fur.lock(root, -U * 0.8 + back * 0.55 + S * sg * 0.15, rc * (0.9 - 0.1 * k), rc * 0.24, "head", out=S * sg)
    # the mane: down the spine, thinning to the small of the back; a tuft on the chest
    spine = ["neck_01", "spine_03", "spine_02", "spine_01"]
    n = 0
    for name in spine:
        a, b = B[name]
        steps = 4 if name != "neck_01" else 2
        for i in range(steps):
            c = b + (a - b) * ((i + 0.5) / steps)
            fade = 1.0 - 0.5 * n / 14
            for off in (-1, 1):
                root = fur.skin(c + Vector((off * H * 0.012, 0, 0)), (off * 0.25, 1, 0.1), H * 0.2)
                fur.lock(root, (off * 0.12, 0.12, -1), H * 0.085 * fade, H * 0.026 * fade, name, out=(0, 1, 0))
            n += 1
    # the tail: a full brush carried low behind, curving up at its tip
    p0, p1 = B["pelvis"]
    root = fur.skin(p0 + (p1 - p0) * 0.3, (0, 1, -0.15), H * 0.2)
    ln = H * 0.3
    pts, rad = [], []
    for i in range(8):
        t = i / 7
        ang = math.radians(-58 + 42 * t * t)                        # down behind, lifting towards the tip
        if i == 0:
            p = root - Vector((0, 1, 0)) * H * 0.03
        else:
            p = pts[-1] + Vector((0, math.cos(ang), math.sin(ang))) * (ln / 7)
        pts.append(p)
        rad.append(H * (0.018 + 0.03 * math.sin(math.pi * min(1.0, t * 1.1) ** 0.8)) * (1.0 if t < 0.95 else 0.3))
    cr.tube(fur.bm["wolf_fur"], pts, rad, [0.95] * len(pts), ring=10, round_ends=(False, True), dense=3,
            group=fur.g("wolf_fur", "pelvis"), deform=fur.deform["wolf_fur"])


def _claws(fur):
    H, B = fur.H, fur.bones
    for s in ("l", "r"):
        for name in FINGERS:
            last = next((B[f"{name}_0{j}_{s}"] for j in (3, 2, 1) if f"{name}_0{j}_{s}" in B), None)
            if last is None:
                continue
            bone = next(f"{name}_0{j}_{s}" for j in (3, 2, 1) if f"{name}_0{j}_{s}" in B)
            d = (last[1] - last[0]).normalized()
            fur.claw(last[1] - d * H * 0.004, d, H * 0.02, H * 0.0048, bone, down=0.15)
        if f"ball_{s}" not in B:
            continue
        ball, toe = B[f"ball_{s}"]
        d = toe - ball
        d.z = 0
        d = d.normalized() if d.length > 1e-6 else Vector((0, -1, 0))
        across = d.cross(Vector((0, 0, 1))).normalized()
        for j in range(4):
            off = across * ((j - 1.5) * H * 0.011)
            tip = fur.skin(ball + off + Vector((0, 0, H * 0.004)), d, H * 0.08)
            fur.claw(tip - d * H * 0.004, d, H * 0.02, H * 0.0055, f"ball_{s}", down=0.3)


def build(made, look):
    """The beast's own parts for a built body: {name: object}, every vertex on a bone of the rig."""
    spec = look["beast"]
    rig = made["rig"]
    body = made["parts"]["body"]
    H = float(made["height"])
    bones = {b["name"]: (Vector(b["head"]), Vector(b["tail"])) for b in made["data"]["bones"]}
    rc = H * float(spec.get("cranium", 0.05))
    F, U = Vector(spec["forward"]).normalized(), Vector(spec["up"]).normalized()
    base = bones["head"][0] + U * rc * float(spec.get("lift", 0.15)) + F * rc * float(spec.get("ahead", 0.1))
    _shrink_head(body, rig, base + U * rc * 0.55 + F * rc * 0.2)
    prims = _placed(spec["prims"], base, rc)
    colour = look.get("skin") or "#4e4338"
    ref = max(0.2, H / 4)
    fur_mat = cr.fur_material(cr._rgb(colour), "wolf_fur", ref, height=H)
    body.data.materials.clear()
    body.data.materials.append(fur_mat)
    _bare(body)
    lay = {"ring": 20, "finish": "fur", "budget": 6000, "body_budget": int(spec.get("triangles", 5200)), "detail": "full",
           "bones": [{"name": "head", "deform": True, "head": list(bones["head"][0]), "tail": list(bones["head"][1])},
                     {"name": "jaw", "deform": True, "head": list(bones["head"][0]), "tail": list(bones["head"][1])}],
           "facts": {"ref": H, "head_radius": rc, "head_keep": None}}
    horn, _nt, _b = cr.m._new("wolf_claws", cr.m._linear((0.07, 0.06, 0.055)), 0.0, 0.35)
    tooth, _nt, _b = cr.m._new("wolf_teeth", cr.m._linear(cr._rgb("#ece4cf")), 0.0, 0.35)
    mouth, _nt, _b = cr.m._new("wolf_mouth", cr.m._linear((0.5, 0.15, 0.17)), 0.0, 0.3)
    dark, _nt, _b = cr.m._new("wolf_dark", cr.m._linear((0.03, 0.026, 0.024)), 0.0, 0.32)
    mats = {"body": fur_mat, "dark": dark, "eyes": cr._eye(look.get("eyes") or "#e0a820", slit=False), "teeth": tooth, "mouth": mouth,
            "horns": horn}
    out = {}
    for part in sorted({p["part"] for p in prims}):
        obj = cr.build_part(part, {**lay, "prims": [p for p in prims if p["part"] == part]})
        obj.name = obj.data.name = "wolf_head" if part == "body" else f"wolf_{part}"
        for vg in list(obj.vertex_groups):
            obj.vertex_groups.remove(vg)
        obj.vertex_groups.new(name="head").add(list(range(len(obj.data.vertices))), 1.0, "REPLACE")
        for p in obj.data.polygons:
            p.use_smooth = True
        obj.data.materials.clear()
        obj.data.materials.append(mats.get(part, fur_mat))
        out[obj.name] = obj
    fur = Fur(made, int(spec.get("seed", 1)))
    _fur(fur, base, rc, F, U)
    _claws(fur)
    for obj in fur.objects({"wolf_fur": fur_mat, "wolf_claws": horn}):
        out[obj.name] = obj
    for name, obj in out.items():
        obj.parent = rig
        mod = obj.modifiers.new("rig", "ARMATURE")
        mod.object = rig
        obj[helpers.PART_KEY] = name
        obj[helpers.NO_BEVEL_KEY] = True
        obj[PIECE_KEY] = name       # not clothes: the clothes check must not read fur or the head as a garment
        if name in ("wolf_eyes", "wolf_teeth"):
            obj["mg_keep_detail"] = 1
    return out


def _bare(body):
    """Where the fur gives way to dark bare skin: the fingers and the toes (an attribute the fur's
    material reads)."""
    names = {g.index for g in body.vertex_groups if g.name.split("_")[0] in FINGERS + ("ball",)}
    attr = body.data.attributes.get("mg_bare") or body.data.attributes.new("mg_bare", "FLOAT", "POINT")
    vals = [min(1.0, sum(g.weight for g in v.groups if g.group in names)) for v in body.data.vertices]
    attr.data.foreach_set("value", vals)
