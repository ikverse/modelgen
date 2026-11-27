"""The vehicle path's Blender side (OBJECTS_PLAN.md, Stage 3), used as `from bpy_lib import vehicle_kit as vk`.

Every number and every point of a vehicle is worked out in plain Python by modelgen/tools/vehicle.py;
this module only turns its pieces into meshes, places the parts on their pivots and fills the
material slots. The pieces:

    box, cyl            a box; a cylinder or cone between two points
    lathe               a profile turned about an axis (x, -x, y, -y, z) through a base point
    sections            a closed body lofted through rings of the same point count, capped
    ring                a closed loop of rings with no caps (a track belt)
    prism               a closed outline in a plane, extruded across it
    body, hood, wheel   the kit's k.vehicle_body (with pockets and wheel arches), k.hood and k.wheel,
                        called as they are

A part's pieces are given in the vehicle's coordinates; each is moved by the part's pivot `at`, so
the part's own origin is where it turns, and the assembly puts it back there.
"""

import json
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

from . import features
from . import helpers as h
from . import kits as k
from . import materials as m

SLOT_COLOURS = {"accent": (0.9, 0.9, 0.88), "chrome": (0.85, 0.86, 0.88), "seat": (0.08, 0.08, 0.09),
                "track": (0.2, 0.2, 0.21), "coal": (0.04, 0.04, 0.045), "sleeper": (0.3, 0.24, 0.18),
                "beacon": (0.1, 0.25, 0.95)}


def _slot(name):
    """The placeholder material of a slot, the same one the kits use (tagged for m.assign_slot)."""
    mat = bpy.data.materials.get(f"slot_{name}")
    if mat is None:
        mat = k._slot(name, SLOT_COLOURS.get(name))
    return mat


def _set_slot(obj, name):
    me = obj.data
    me.materials.clear()
    me.materials.append(_slot(name))
    for p in me.polygons:
        p.material_index = 0
    return obj


def _mesh(bm, name):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _bake(obj):
    """Put the object's transform into its mesh, leaving it at the identity."""
    obj.data.transform(obj.matrix_basis)
    obj.matrix_basis = Matrix.Identity(4)
    return obj


AXES = {"z": Matrix.Identity(4), "x": Matrix.Rotation(math.radians(90), 4, "Y"),
        "-x": Matrix.Rotation(math.radians(-90), 4, "Y"), "y": Matrix.Rotation(math.radians(-90), 4, "X"),
        "-y": Matrix.Rotation(math.radians(90), 4, "X")}


def _box(p):
    return h.box(tuple(p["size"]), location=tuple(p["centre"]), name="box")


def _cyl(p):
    a, b = Vector(p["p0"]), Vector(p["p1"])
    d = b - a
    obj = h.cylinder(p["r"], max(d.length, 1e-4), segments=int(p.get("seg", 16)), radius_top=p.get("r1", p["r"]), name="cyl")
    rot = Vector((0.0, 0.0, 1.0)).rotation_difference(d.normalized()).to_matrix().to_4x4()
    obj.data.transform(Matrix.Translation((a + b) / 2) @ rot)
    return obj


def _lathe(p):
    obj = h.revolve([tuple(v) for v in p["profile"]], segments=int(p.get("seg", 32)), closed=bool(p.get("closed")), name="lathe")
    _bake(obj)
    obj.data.transform(Matrix.Translation(Vector(p["base"])) @ AXES[p["axis"]])
    return obj


def _sections(p):
    return h.loft([[tuple(v) for v in ring] for ring in p["rings"]], closed=True, cap=True, name="loft")


def _ring(p):
    bm = bmesh.new()
    rings = [[bm.verts.new(tuple(v)) for v in ring] for ring in p["rings"]]
    n = len(rings[0])
    for i in range(len(rings)):
        a, b = rings[i], rings[(i + 1) % len(rings)]
        for j in range(n):
            bm.faces.new((a[j], a[(j + 1) % n], b[(j + 1) % n], b[j]))
    return _mesh(bm, "ring")


PLANES = {"yz": (1, 2, 0), "xz": (0, 2, 1), "xy": (0, 1, 2)}


def _prism(p):
    au, av, aw = PLANES[p["plane"]]
    pts = []
    for u, v in p["outline"]:
        if not pts or (abs(u - pts[-1][0]) > 1e-6 or abs(v - pts[-1][1]) > 1e-6):
            pts.append((u, v))
    if len(pts) > 2 and abs(pts[0][0] - pts[-1][0]) < 1e-6 and abs(pts[0][1] - pts[-1][1]) < 1e-6:
        pts.pop()
    bm = bmesh.new()

    def vert(u, v, w):
        c = [0.0, 0.0, 0.0]
        c[au], c[av], c[aw] = u, v, w
        return bm.verts.new(c)

    lower = [vert(u, v, p["a0"]) for u, v in pts]
    upper = [vert(u, v, p["a1"]) for u, v in pts]
    n = len(pts)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((lower[i], lower[j], upper[j], upper[i]))
    bm.faces.new(lower)
    bm.faces.new(list(reversed(upper)))
    return _mesh(bm, "prism")


def _body(p):
    args = dict(p["args"])
    obj = k.vehicle_body(**args)
    for face, rect, depth, slot in p.get("pockets") or []:
        k.pocket(obj, tuple(rect), depth, face=face, slot=slot)
    arches = p.get("arches")
    if arches:
        k.wheel_arches(obj, list(arches["axles"]), arches["radius"], depth=arches["depth"])
    _bake(obj)
    obj.data.transform(Matrix.Translation(Vector(p["move"])))
    return obj


def _hood(p):
    obj = k.hood(**dict(p["args"]))
    arches = p.get("arches")
    if arches:
        k.wheel_arches(obj, list(arches["axles"]), arches["radius"], depth=arches["depth"])
    _bake(obj)
    obj.data.transform(Matrix.Translation(Vector(p["move"])))
    return obj


def _wheel(p):
    obj = k.wheel(**dict(p["args"]))
    _bake(obj)
    obj.data.transform(Matrix.Translation(Vector(p["at"])) @ Matrix.Rotation(math.radians(p.get("turn", 0)), 4, "Z"))
    return obj


BUILDERS = {"box": _box, "cyl": _cyl, "lathe": _lathe, "sections": _sections, "ring": _ring, "prism": _prism,
            "body": _body, "hood": _hood, "wheel": _wheel}
OWN_SLOTS = ("body", "hood", "wheel")  # the kit's pieces carry their own slots


def build_part(spec):
    """The pieces of one part, each moved so the part's pivot is the origin."""
    at = Vector(spec.get("at") or (0.0, 0.0, 0.0))
    out = []
    for piece in spec["pieces"]:
        obj = BUILDERS[piece["kind"]](piece)
        _bake(obj)
        if piece["kind"] not in OWN_SLOTS:
            _set_slot(obj, piece.get("slot") or "body")
        features.record(obj, spec.get("name"), piece.get("feature"), piece.get("slot"))
        obj.data.transform(Matrix.Translation(-at))
        obj[h.NO_BEVEL_KEY] = 1
        out.append(obj)
    if not out:
        raise ValueError(f"part {spec.get('name')} has no pieces")
    return out


def assemble(parts, layout, report_path=None):
    """Every part on its pivot; each moving part parented to what carries it, keeping where it is;
    then a report of each part's bounds and slots for the path's checks."""
    places = layout["parts"]
    for name, info in places.items():
        obj = parts.get(name)
        if obj is not None:
            obj.location = Vector(info["at"])
    bpy.context.view_layer.update()
    for name, info in places.items():
        obj = parts.get(name)
        if obj is None:
            continue
        for other in info.get("attach") or []:
            if other in parts:
                h.attach(obj, other)
                h.attach(parts[other], name)
        parent = parts.get(info.get("parent") or "")
        if parent is not None:
            obj.parent = parent
            obj.matrix_parent_inverse = parent.matrix_world.inverted()
    bpy.context.view_layer.update()
    report = {"parts": {}}
    for name, obj in parts.items():
        lo, hi = h.bounds(obj)
        slots = sorted({mat.get("mg_slot") for mat in obj.data.materials if mat is not None and mat.get("mg_slot")})
        report["parts"][name] = {"lo": [round(v, 5) for v in lo], "hi": [round(v, 5) for v in hi], "slots": slots,
                                 "parent": obj.parent.name if obj.parent else None}
    if report_path:
        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=1)
    return report


def material(spec):
    kind = spec["kind"]
    c = tuple(spec.get("color") or (0.5, 0.5, 0.5))
    if kind == "paint":
        return m.car_paint(color=c, roughness=spec.get("roughness", 0.4), metallic=0.0, flake=0.0, name="paint")
    if kind == "satin":
        return m.painted(color=c, roughness=spec.get("roughness", 0.48), wear=0.0, name="satin")
    if kind == "matte":
        return m.matte(color=c, roughness=spec.get("roughness", 0.6), name="matte")
    if kind == "glass":
        return m.window_glass()
    if kind == "lamp":
        return m.lamp(color=c, name="lamp")
    if kind == "rubber":
        return m.rubber()
    if kind == "chrome":
        return m.polished_metal(name="chrome")
    if kind == "leather":
        return m.leather(color=c, name="seat")
    return m.brushed_metal(color=c, roughness=spec.get("roughness", 0.42), name="metal")


def paint(groups, spec):
    """Fill every slot of every part with its material (one material per slot, shared by all parts)."""
    made = {}
    for objs in groups.values():
        for obj in objs:
            if obj.get("mg_asset"):
                continue
            for mat in list(obj.data.materials):
                slot = mat.get("mg_slot") if mat is not None else None
                if slot is None or slot not in spec:
                    continue
                if slot not in made:
                    made[slot] = material(spec[slot])
                    made[slot].name = f"{slot}"
                m.assign_slot(obj, slot, made[slot])
