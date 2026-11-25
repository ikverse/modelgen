"""A bare skeleton on the people rig (OBJECTS_PLAN.md, Stage 4, route A). Runs inside Blender only.

The people body gives the skeleton its measures: every bone of the game rig gets its own designed
bone, sized and placed from the rig's joints and from the body's own extent round each bone (so a
child's, a dwarf's or a troll's skeleton fits the body it came from): a skull with eye sockets, a
nose hole, cheekbones, teeth and a jaw; a beaded spine; a ribcage of ribs that leave the spine,
sweep round and fall to the breastbone; hip bones; collarbones and shoulder blades; the long bones
with their knobs, the forearm's and the shin's two bones; every finger bone and the foot's rays.

Everything is one mesh, each bone's vertices wholly in that bone's vertex group, so it moves rigidly
with the same skeleton and clips as a person. The dark hollows are a second mesh.
"""

import math

import bmesh
import bpy
import numpy as np
from mathutils import Vector

from . import character_body as cb
from . import creature as cr
from . import helpers

FINGERS = ("thumb", "index", "middle", "ring", "pinky")


def _lerp(a, b, t):
    return a + (b - a) * t


class Kit:
    def __init__(self, made):
        self.data = made["data"]
        self.bones = {b["name"]: (Vector(b["head"]), Vector(b["tail"])) for b in self.data["bones"]}
        self.H = float(made["height"])
        self.frames = cb.bone_frames(self.data)
        self.bm = bmesh.new()
        self.deform = self.bm.verts.layers.deform.verify()
        self.dark = bmesh.new()
        self.dark_deform = self.dark.verts.layers.deform.verify()
        self.groups = []
        self.dark_groups = []      # the hollows' own groups: a piece is set on the floor by its foot groups

    def g(self, bone, dark=False):
        names = self.dark_groups if dark else self.groups
        if bone not in names:
            names.append(bone)
        return names.index(bone)

    def tube(self, pts, radii, bone, flat=1.0, ring=8, up=None, round_ends=(True, True), dark=False):
        flats = flat if isinstance(flat, (list, tuple)) else [flat] * len(pts)
        cr.tube(self.dark if dark else self.bm, pts, radii, flats, ring=ring, round_ends=round_ends, up=up, dense=1,
                group=self.g(bone, dark), deform=self.dark_deform if dark else self.deform)

    def ball(self, at, r, bone, dark=False, segs=10):
        cr.sphere(self.dark if dark else self.bm, at, r, segs=segs, group=self.g(bone, dark),
                  deform=self.dark_deform if dark else self.deform)

    def long(self, a, b, r, bone, knob=1.7):
        """A long bone: a shaft that widens to a knob at each end."""
        self.tube([a, _lerp(a, b, 0.07), _lerp(a, b, 0.2), _lerp(a, b, 0.5), _lerp(a, b, 0.82), _lerp(a, b, 0.94), b],
                  [r * knob * 0.9, r * knob, r * 1.05, r * 0.85, r * 1.0, r * knob * 0.95, r * knob * 0.8], bone)

    def pair(self, a, b, r, bone, apart):
        """Two bones side by side (forearm, shin): a thicker and a thinner one."""
        d = (b - a).normalized()
        side = d.cross(Vector((0, 1, 0)))
        side = side.normalized() if side.length > 0.2 else Vector((1, 0, 0))
        self.long(a + side * apart, b + side * apart * 0.8, r, bone, knob=1.5)
        self.long(a - side * apart, b - side * apart * 0.8, r * 0.62, bone, knob=1.4)


def _spine(k, names, r0, r1, end=None):
    """A beaded column: a vertebra's body every step, a spur behind each. It runs joint to joint (each
    bone's start to the next one's start, then to `end`), so it has no gap where the rig's bones do
    not meet end to end."""
    pts = [k.bones[n][0] for n in names] + [end if end is not None else k.bones[names[-1]][1]]
    length = sum((b - a).length for a, b in zip(pts, pts[1:]))
    n = max(4, int(length / (k.H * 0.022)))
    done = 0.0
    for name, a, b in zip(names, pts, pts[1:]):
        seg = (b - a).length
        steps = max(1, round(n * seg / length))
        col, rad = [], []
        for i in range(steps * 2 + 1):
            t = i / (steps * 2)
            r = _lerp(r0, r1, (done + seg * t) / length)
            col.append(_lerp(a, b, t))
            rad.append(r * (1.0 if i % 2 else 0.62))
        k.tube(col, rad, name, flat=0.85)
        for i in range(steps):
            c = _lerp(a, b, (i + 0.5) / steps)
            r = _lerp(r0, r1, (done + seg * (i + 0.5) / steps) / length)
            k.tube([c + Vector((0, r * 0.5, 0)), c + Vector((0, r * 1.9, -r * 0.6))], [r * 0.4, r * 0.15], name)
        done += seg


def _ribs(k):
    """The ribcage from the body's own chest: twelve pairs, the upper ten to the breastbone."""
    f2, f3 = k.frames.get("spine_02"), k.frames.get("spine_03")
    a = k.bones["spine_02"][0]
    b = k.bones["neck_01"][0] + Vector((0, 0, -k.H * 0.012))     # the top rib sits just under the collarbones
    if not f3 or "x" not in f3:
        return
    h3 = k.bones["spine_03"][0]
    rx = max(abs(f3["x"][0]), abs(f3["x"][1])) * 0.7             # inside the skin and the arms' roots
    front, back = h3.y + f3["y"][0], h3.y + f3["y"][1]
    cy, ry = (front + back) / 2, (back - front) / 2 * 0.8
    H = k.H
    top_front = None
    for i in range(12):
        t = 1.0 - i / 11                                          # 1 at the top rib
        p = _lerp(a, b, 0.05 + 0.9 * t)
        bone = "spine_03" if t > 0.5 else "spine_02"
        wide = rx * (0.62 + 0.38 * math.sin(math.pi * min(1.0, 0.25 + 0.75 * (1 - t) * 1.25)))
        deep = ry * (0.75 + 0.25 * (1 - t))
        end = 178 if i < 7 else (150 if i < 10 else 105)          # true ribs, false ribs, floating ribs
        for sg in (1, -1):
            pts = []
            for j in range(9):
                th = math.radians(end * j / 8)
                pts.append(Vector((sg * wide * math.sin(th), cy + deep * math.cos(th), p.z - H * 0.03 * (j / 8) ** 1.2)))
            pts[0] = Vector((sg * H * 0.004, p.y + H * 0.004, p.z))
            k.tube(pts, [H * 0.0042] * len(pts), bone, flat=1.5, up=(0, 0, 1), ring=6)
        if i == 0:
            top_front = Vector((0, cy - ry * 0.75, p.z - H * 0.03))
        if i == 6:
            low_front = Vector((0, cy - deep, p.z - H * 0.03))
            k.tube([top_front, _lerp(top_front, low_front, 0.5), low_front, low_front + Vector((0, 0, -H * 0.02))],
                   [H * 0.011, H * 0.009, H * 0.008, H * 0.004], "spine_03", flat=0.45, up=(0, 1, 0))


def _pelvis(k):
    f = k.frames.get("pelvis") or {}
    a, b = k.bones["pelvis"]
    H = k.H
    rx = max(abs(v) for v in f.get("x", [-0.15 * H / 1.75, 0.15 * H / 1.75])) * 0.72
    ry = (f["y"][1] - f["y"][0]) / 2 * 0.6 if "y" in f else 0.08 * H / 1.75
    c = a + Vector((0, ry * 0.15, H * 0.012))
    for sg in (1, -1):                                             # each hip bone: a blade that flares up and out
        pts = []
        for j in range(8):
            th = math.radians(20 + 150 * j / 7)
            pts.append(c + Vector((sg * rx * math.sin(th), ry * math.cos(th), H * 0.03 * math.cos(th) - H * 0.012)))
        k.tube(pts, [H * 0.01, H * 0.013, H * 0.014, H * 0.013, H * 0.011, H * 0.009, H * 0.008, H * 0.008], "pelvis",
               flat=[2.6, 2.8, 2.6, 2.2, 1.6, 1.2, 1.0, 1.0], up=(0, 0, 1))
        hip = k.bones[f"thigh_{'l' if sg > 0 else 'r'}"][0]
        k.ball(hip, H * 0.017, "pelvis")
    k.tube([c + Vector((0, ry * 0.9, H * 0.02)), c + Vector((0, ry * 1.0, -H * 0.02)), c + Vector((0, ry * 0.7, -H * 0.05))],
           [H * 0.02, H * 0.016, H * 0.006], "pelvis", flat=0.6, up=(0, 1, 0))            # the sacrum and tailbone


# The skull as a stack of level sections from the crown down to the upper teeth: (height as a share of
# the head's, half-width as a share of the head's, how far the section reaches towards the face and
# towards the back as shares of the head's half-depth). Read off front and side views of a human
# skull: the cranium widest above the ears, the brow, the cheekbones nearly as wide, then the face
# narrowing to the upper jaw while the back cuts in to the skull's base.
SKULL = [(0.995, 0.22, 0.22, 0.28), (0.95, 0.62, 0.60, 0.70), (0.87, 0.86, 0.80, 0.92), (0.76, 0.95, 0.88, 1.00),
         (0.66, 0.93, 0.90, 0.97), (0.57, 0.90, 0.86, 0.84), (0.49, 0.88, 0.84, 0.62), (0.42, 0.72, 0.84, 0.36),
         (0.36, 0.56, 0.84, 0.16), (0.31, 0.50, 0.82, 0.08)]


def _level(c, w, front, back, n=16, e=2.4):
    """One level section of the skull: half-width w, reaching `front` towards the face (-Y) and `back`."""
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n
        cs, sn = math.cos(a), math.sin(a)
        x = w * math.copysign(abs(cs) ** (2 / e), cs)
        y = (back if sn >= 0 else front) * math.copysign(abs(sn) ** (2 / e), sn)
        pts.append(c + Vector((x, y, 0)))
    return pts


def _skull(k):
    from . import character_parts as cp
    f = k.frames.get("head") or {}
    base = k.bones["head"][0]
    if "z" not in f:
        return
    H = k.H
    hw = max(abs(f["x"][0]), abs(f["x"][1])) * 0.82              # the skull inside the head's skin and ears
    face, rear = base.y + f["y"][0], base.y + f["y"][1]
    low, top = base.z + f["z"][0], base.z + f["z"][1]
    hz = top - low
    yc, hd = (face + rear) / 2, (rear - face) / 2 * 0.93
    eyes = cp._eye_centres(k.data)
    ez = (eyes[0][2] + eyes[1][2]) / 2 if eyes is not None else low + hz * 0.58
    ex = abs(eyes[0][0]) if eyes is not None else hw * 0.45
    gi = k.g("head")
    rings = [_level(Vector((0, yc, low + hz * zf)), hw * w, hd * fr, hd * bk) for zf, w, fr, bk in SKULL]
    cr.loft(k.bm, list(reversed(rings)), group=gi, deform=k.deform)
    front_y = yc - hd * 0.86
    # the brow ridge and the cheekbones stand proud of the face; the sockets and the nose are dark hollows
    for sg in (1, -1):
        k.tube([Vector((sg * hw * 0.1, front_y - hd * 0.02, ez + hz * 0.075)), Vector((sg * ex * 1.05, front_y - hd * 0.03, ez + hz * 0.085)),
                Vector((sg * hw * 0.88, front_y + hd * 0.22, ez + hz * 0.05))], [hw * 0.09, hw * 0.1, hw * 0.08], "head")
        k.tube([Vector((sg * hw * 0.42, front_y, ez - hz * 0.1)), Vector((sg * hw * 0.84, front_y + hd * 0.18, ez - hz * 0.085)),
                Vector((sg * hw * 0.95, yc + hd * 0.05, ez - hz * 0.07))], [hw * 0.12, hw * 0.12, hw * 0.07], "head",
               flat=0.7, up=(0, 0, 1))
        k.ball(Vector((sg * ex, front_y + hd * 0.1, ez - hz * 0.005)), hw * 0.3, "head", dark=True, segs=12)
    k.tube([Vector((0, front_y + hd * 0.02, ez - hz * 0.03)), Vector((0, front_y - hd * 0.02, ez - hz * 0.145))],
           [hw * 0.04, hw * 0.14], "head", flat=0.7, up=(0, 1, 0), dark=True)
    # the teeth: one arch on the upper jaw, one on the lower
    teeth_z = low + hz * 0.3

    def arch(z, r, deep):
        return [Vector((r * math.sin(math.radians(a)), front_y + hd * 0.04 + deep * (1 - math.cos(math.radians(a))), z))
                for a in range(-85, 86, 17)]
    k.tube(arch(teeth_z, hw * 0.5, hd * 0.55), [hw * 0.06] * 11, "head", flat=1.7, up=(0, 0, 1), ring=6)
    k.tube(arch(teeth_z - hz * 0.055, hw * 0.47, hd * 0.52), [hw * 0.055] * 11, "head", flat=1.6, up=(0, 0, 1), ring=6)
    # the lower jaw: its body round under the teeth to a square chin, a branch up to each ear
    jz = teeth_z - hz * 0.14
    body = [Vector((sg_r * math.sin(math.radians(a)), front_y + hd * 0.06 + hd * 0.6 * (1 - math.cos(math.radians(a))), jz))
            for sg_r, a in [(hw * 0.62, a) for a in range(-90, 91, 20)]]
    k.tube(body, [hw * 0.1] * len(body), "head", flat=1.9, up=(0, 0, 1), ring=8)
    k.tube([Vector((-hw * 0.2, front_y + hd * 0.02, jz - hz * 0.035)), Vector((hw * 0.2, front_y + hd * 0.02, jz - hz * 0.035))],
           [hw * 0.11, hw * 0.11], "head")                                                    # the chin
    for sg in (1, -1):
        k.tube([Vector((sg * hw * 0.62, front_y + hd * 0.66, jz)), Vector((sg * hw * 0.74, yc + hd * 0.05, ez - hz * 0.16)),
                Vector((sg * hw * 0.8, yc + hd * 0.08, ez - hz * 0.07))], [hw * 0.11, hw * 0.1, hw * 0.08], "head",
               flat=1.6, up=(0, 1, 0))
    # the neck's top bones run up into the skull's base
    under = Vector((0, yc + hd * 0.2, low + hz * 0.4))
    k.tube([base, (base + under) / 2, under], [H * 0.0095, H * 0.0095, H * 0.009], "head")


def build(made, colour="#e3dac6"):
    """The skeleton's two meshes for a built body (character_body.build), each vertex on its bone."""
    k = Kit(made)
    H = k.H
    B = k.bones
    _skull(k)
    _spine(k, ["neck_01"], H * 0.011, H * 0.0095, end=B["head"][0])
    _spine(k, ["pelvis", "spine_01", "spine_02", "spine_03"], H * 0.0125, H * 0.0105, end=B["neck_01"][0])
    _ribs(k)
    _pelvis(k)
    for s in ("l", "r"):
        sg = 1 if s == "l" else -1
        ca, cb_ = B[f"clavicle_{s}"]
        k.tube([ca, _lerp(ca, cb_, 0.5) + Vector((0, -H * 0.008, 0)), cb_], [H * 0.006, H * 0.0048, H * 0.006], f"clavicle_{s}")
        blade = cb_ + Vector((-sg * H * 0.035, H * 0.03, -H * 0.045))                    # the shoulder blade, on the back
        k.tube([cb_ + Vector((0, H * 0.015, 0)), blade, blade + Vector((-sg * H * 0.01, 0, -H * 0.05))],
               [H * 0.012, H * 0.026, H * 0.008], f"clavicle_{s}", flat=0.25, up=(0, 1, 0))
        k.long(*B[f"upperarm_{s}"], H * 0.0085, f"upperarm_{s}")
        k.pair(*B[f"lowerarm_{s}"], H * 0.0062, f"lowerarm_{s}", H * 0.007)
        wrist = B[f"hand_{s}"][0]
        k.ball(wrist + (B[f"hand_{s}"][1] - wrist) * 0.12, H * 0.012, f"hand_{s}")       # the wrist's small bones
        for name in FINGERS:
            first = B.get(f"{name}_01_{s}")
            if first is None:
                continue
            k.tube([wrist + (first[0] - wrist) * 0.15, first[0]], [H * 0.0042, H * 0.0036], f"hand_{s}")   # the palm's ray
            for j in (1, 2, 3):
                seg = B.get(f"{name}_0{j}_{s}")
                if seg is not None:
                    r = H * (0.0034 - 0.0004 * j)
                    k.tube([seg[0], _lerp(seg[0], seg[1], 0.5), seg[1]], [r * 1.35, r, r * (1.25 if j < 3 else 0.7)],
                           f"{name}_0{j}_{s}", ring=6)
        k.long(*B[f"thigh_{s}"], H * 0.0115, f"thigh_{s}")
        k.ball(B[f"thigh_{s}"][0], H * 0.014, f"thigh_{s}")                              # the ball of the hip
        k.pair(*B[f"calf_{s}"], H * 0.0085, f"calf_{s}", H * 0.008)
        k.ball(B[f"calf_{s}"][0] + Vector((0, -H * 0.014, 0)), H * 0.011, f"calf_{s}")   # the kneecap
        ankle, ball = B[f"foot_{s}"]
        toe = B[f"ball_{s}"][1] if f"ball_{s}" in B else ball + (ball - ankle) * 0.4
        k.tube([ankle + Vector((0, H * 0.03, -H * 0.02)), ankle], [H * 0.013, H * 0.012], f"foot_{s}")       # the heel
        across = (ball - ankle).cross(Vector((0, 0, 1))).normalized()
        for j in range(5):
            off = across * ((j - 2) * H * 0.0085)
            k.tube([ankle + off * 0.35, ball + off], [H * 0.005, H * 0.0042], f"foot_{s}", ring=6)
            if f"ball_{s}" in B:
                k.tube([ball + off, _lerp(ball, toe, 0.6 if j else 0.8) + off * 1.1], [H * 0.004, H * 0.0028], f"ball_{s}", ring=6)
    out = []
    for name, bm, hexa, rough in (("skeleton", k.bm, colour, 0.62), ("skeleton_hollows", k.dark, "#0c0a08", 0.9)):
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        obj = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(obj)
        for g in (k.groups if name == "skeleton" else k.dark_groups):
            obj.vertex_groups.new(name=g)
        for p in me.polygons:
            p.use_smooth = True
        mat = cb._material(name, hexa, roughness=rough, specular=0.3)
        if name == "skeleton":
            from . import materials as ml
            nt = mat.node_tree
            bsdf = nt.nodes.get("Principled BSDF")
            mat["mg_base_color"] = list(cb._srgb(hexa)[:3]) + [1.0]
            mat["mg_metallic"], mat["mg_roughness"] = 0.0, rough
            base = tuple(cb._srgb(hexa)[:3])
            stain = ml._noise(nt, ml._coords(nt, (9.0, 9.0, 9.0)), 1.0, 4.0)
            grain = ml._noise(nt, ml._coords(nt, (160.0, 160.0, 160.0)), 1.0, 3.0)
            tone = ml._mix_color(nt, ml._map_range(nt, stain.outputs["Fac"], 0.0, 1.0, 0.35, 0.7), base,
                                 (base[0] * 0.62, base[1] * 0.52, base[2] * 0.36))        # old bone: yellowed, browner in patches
            ml._link(nt, tone, bsdf.inputs["Base Color"])
            ml._bump(nt, bsdf, grain.outputs["Fac"], 0.35, 0.0015)
        me.materials.append(mat)
        obj.parent = made["rig"]
        mod = obj.modifiers.new("rig", "ARMATURE")
        mod.object = made["rig"]
        obj[helpers.PART_KEY] = name
        obj[helpers.NO_BEVEL_KEY] = True
        out.append(obj)
    return out
