"""The Blender side of the prop, furniture and device paths (OBJECTS_PLAN.md, Stage 5), used as
`from bpy_lib import prop as pk`.

Every number and every point of a model is worked out in plain Python (modelgen/tools/prop.py,
modelgen/tools/furniture.py, modelgen/paths/device.py); this module only turns the pieces into
closed meshes, places the parts, measures what the checks need and fills the material slots.

Pieces (each a dict with "kind" and "slot"):

    box     size, centre; r rounds every edge (metres), rot turns it (degrees about x, y, z)
    cyl     a cylinder or cone from p0 to p1, radius r (r1 at p1), seg sides
    lathe   a (radius, z) profile turned about an axis through `base`, closed on the axis
    loft    rings of the same point count, capped (a blade, a tapered leg, a handle)
    prism   an outline in a plane (xz, yz, xy) extruded from a0 to a1 across it; r rounds its edges
    tube    a round tube along a polyline, mitred at the bends (forms.tube)
    ball    an ellipsoid with radii (rx, ry, rz)
    kit     any bpy_lib.kits function with its arguments, then pockets and slots cut into it (a device
            shell), moved by `move`; it keeps the kit's own slots

bpy_lib.furniture adds "soft" (upholstery) to BUILDERS when it is imported.
"""

import json
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

from . import features
from . import forms
from . import helpers as h
from . import kits as k
from . import materials as m

SLOT_COLOURS = {"wood": (0.45, 0.3, 0.18), "fabric": (0.3, 0.32, 0.36), "metal": (0.6, 0.6, 0.62),
                "brass": (0.75, 0.6, 0.3), "button": (0.2, 0.2, 0.2), "glass": (0.05, 0.06, 0.07)}


def _slot(name):
    """The placeholder material of a slot, the same one the kits use (tagged for m.assign_slot)."""
    mat = bpy.data.materials.get(f"slot_{name}")
    if mat is None:
        mat = k._slot(name, SLOT_COLOURS.get(name.split("_")[0]))
    return mat


def set_slot(obj, name):
    me = obj.data
    me.materials.clear()
    me.materials.append(_slot(name))
    for p in me.polygons:
        p.material_index = 0
    return obj


def mesh_object(bm, name):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def bake(obj):
    """Put the object's transform into its mesh, leaving it at the identity."""
    obj.data.transform(obj.matrix_basis)
    obj.matrix_basis = Matrix.Identity(4)
    return obj


def _round(obj, r, seg=2):
    """Round every edge of a closed solid by r (clamped so a thin board keeps its faces)."""
    if r and r > 0:
        lo, hi = h.bounds(obj)
        least = min(v for v in (hi - lo) if v > 1e-6)
        h.bevel(obj, min(r, least * 0.45), segments=seg, angle_deg=30.0)
    return obj


def _turn(obj, rot, about):
    if rot:
        mat = (Matrix.Rotation(math.radians(rot[2]), 4, "Z") @ Matrix.Rotation(math.radians(rot[1]), 4, "Y")
               @ Matrix.Rotation(math.radians(rot[0]), 4, "X"))
        c = Vector(about)
        obj.data.transform(Matrix.Translation(c) @ mat @ Matrix.Translation(-c))
    return obj


def _box(p):
    obj = h.box(tuple(p["size"]), location=tuple(p["centre"]), name="box")
    bake(obj)
    _round(obj, p.get("r", 0.0), int(p.get("seg", 2)))
    return _turn(obj, p.get("rot"), p["centre"])


def _cyl(p):
    a, b = Vector(p["p0"]), Vector(p["p1"])
    d = b - a
    obj = h.cylinder(p["r"], max(d.length, 1e-4), segments=int(p.get("seg", 16)), radius_top=p.get("r1", p["r"]),
                     name="cyl")
    bake(obj)
    rot = Vector((0.0, 0.0, 1.0)).rotation_difference(d.normalized()).to_matrix().to_4x4()
    obj.data.transform(Matrix.Translation((a + b) / 2) @ rot)
    return _round(obj, p.get("r_edge", 0.0))


AXES = {"z": Matrix.Identity(4), "-z": Matrix.Rotation(math.radians(180), 4, "X"),
        "x": Matrix.Rotation(math.radians(90), 4, "Y"), "-x": Matrix.Rotation(math.radians(-90), 4, "Y"),
        "y": Matrix.Rotation(math.radians(-90), 4, "X"), "-y": Matrix.Rotation(math.radians(90), 4, "X")}


def _lathe(p):
    """A turned solid; with "ring" the profile is a closed section turned into a ring (a hoop, a rim)."""
    if p.get("ring"):
        obj = h.revolve([tuple(v) for v in p["profile"]], segments=int(p.get("seg", 24)), closed=True, name="ring")
    else:
        obj = forms.lathe([tuple(v) for v in p["profile"]], segments=int(p.get("seg", 24)), name="lathe")
    bake(obj)
    obj.data.transform(Matrix.Translation(Vector(p.get("base", (0, 0, 0)))) @ AXES[p.get("axis", "z")])
    return obj


def _loft(p):
    obj = h.loft([[tuple(v) for v in ring] for ring in p["rings"]], closed=True, cap=True, name="loft")
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(obj.data)
    bm.free()
    return _round(obj, p.get("r", 0.0))


PLANES = {"yz": (1, 2, 0), "xz": (0, 2, 1), "xy": (0, 1, 2)}


def _prism(p):
    au, av, aw = PLANES[p["plane"]]
    pts = []
    for u, v in p["outline"]:
        if not pts or (abs(u - pts[-1][0]) > 1e-7 or abs(v - pts[-1][1]) > 1e-7):
            pts.append((u, v))
    if len(pts) > 2 and abs(pts[0][0] - pts[-1][0]) < 1e-7 and abs(pts[0][1] - pts[-1][1]) < 1e-7:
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
    obj = mesh_object(bm, "prism")
    return _round(obj, p.get("r", 0.0), int(p.get("seg", 2)))


def _tube(p):
    return forms.tube([tuple(v) for v in p["points"]], p["radius"], sides=int(p.get("sides", 8)), name="tube")


def _ball(p):
    rx, ry, rz = p["radii"]
    obj = h.sphere(1.0, segments=int(p.get("seg", 12)), rings=int(p.get("rings", 6)), name="ball")
    bake(obj)
    obj.data.transform(Matrix.Translation(Vector(p["centre"])) @ Matrix.Diagonal((rx, ry, rz, 1.0)))
    return obj


def _kit(p):
    fn = getattr(k, p["fn"])
    obj = fn(**dict(p.get("args") or {}))
    for op in p.get("ops") or []:
        kind = op["op"]
        args = {a: (tuple(v) if isinstance(v, list) else v) for a, v in op.items() if a != "op"}
        getattr(k, kind)(obj, **args)
    bake(obj)
    obj.data.transform(Matrix.Translation(Vector(p.get("move") or (0, 0, 0))))
    return obj


MATERIALS = {}  # material kinds a path adds: {kind: function(spec) -> material} (bpy_lib.furniture's)


def _number_board(obj, value):
    """Give every corner of a piece the same number (the colour attribute mg_board): a material can read
    it to make each board its own (bpy_lib.furniture.board_wood)."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    layer = bm.loops.layers.color.get("mg_board") or bm.loops.layers.color.new("mg_board")
    for f in bm.faces:
        for loop in f.loops:
            loop[layer] = (value, (value * 7.0) % 1.0, (value * 13.0) % 1.0, 1.0)
    bm.to_mesh(obj.data)
    bm.free()


BUILDERS = {"box": _box, "cyl": _cyl, "lathe": _lathe, "loft": _loft, "prism": _prism, "tube": _tube, "ball": _ball,
            "kit": _kit}
OWN_SLOTS = {"kit"}  # a kit's pieces carry their own slots


def build_part(spec):
    """The pieces of one part, in the model's own coordinates (a part's origin stays at the world's)."""
    out = []
    for piece in spec["pieces"]:
        made = BUILDERS[piece["kind"]](piece)
        for obj in made if isinstance(made, (list, tuple)) else [made]:
            bake(obj)
            # two boards that meet face to face share corner points; welded, their edges would carry four
            # faces. A few thousandths of a millimetre apart, each piece stays its own closed solid.
            i = len(out)
            obj.data.transform(Matrix.Translation(((i % 7 - 3) * 2e-6, (i % 5 - 2) * 2e-6, (i % 3 - 1) * 2e-6)))
            for step in piece.get("place") or []:  # moves and turns, in order (a laptop's lid opened)
                if "move" in step:
                    obj.data.transform(Matrix.Translation(Vector(step["move"])))
                if "turn" in step:
                    c = Vector(step.get("about") or (0, 0, 0))
                    rot = Matrix.Rotation(math.radians(step["turn"]), 4, step.get("axis", "x").upper())
                    obj.data.transform(Matrix.Translation(c) @ rot @ Matrix.Translation(-c))
                if step.get("mirror"):  # the left one of a pair: mirrored across the plane through the origin
                    axis = "xyz".index(step["mirror"])
                    obj.data.transform(Matrix.Diagonal([(-1.0 if i == axis else 1.0) for i in range(3)] + [1.0]))
                    bm = bmesh.new()
                    bm.from_mesh(obj.data)
                    bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
                    bm.to_mesh(obj.data)
                    bm.free()
            for old, new in (piece.get("own_slots") or {}).items():  # a kit's own slots named as the sheet's surfaces
                for i, mat in enumerate(obj.data.materials):
                    if mat is not None and mat.get("mg_slot") == old:
                        obj.data.materials[i] = _slot(new)
            if piece["kind"] not in OWN_SLOTS and not obj.get("mg_own_slots"):
                set_slot(obj, piece.get("slot") or "body")
            obj[h.NO_BEVEL_KEY] = 1
            features.record(obj, spec.get("name"), piece.get("feature"), piece.get("slot"))
            _number_board(obj, (0.137 + len(out) * 0.6180339887) % 1.0)
            out.append(obj)
    if not out:
        raise ValueError(f"part {spec.get('name')} has no pieces")
    return out


def _volume(obj):
    """(volume, centroid) of a closed mesh in world space, from signed tetrahedra."""
    me = obj.data
    me.calc_loop_triangles()
    mw = obj.matrix_world
    vs = [mw @ v.co for v in me.vertices]
    vol, c = 0.0, Vector((0.0, 0.0, 0.0))
    for t in me.loop_triangles:
        a, b, d = (vs[i] for i in t.vertices)
        v = a.dot(b.cross(d)) / 6.0
        vol += v
        c += v * (a + b + d) / 4.0
    if abs(vol) < 1e-12:
        lo, hi = h.bounds(obj)
        return 0.0, (lo + hi) / 2
    return abs(vol), c / vol


def assemble(parts, layout, report_path=None):
    """Every part stays where its pieces were built (the model's own coordinates). Parts the layout
    says are joined are declared attached; then a report of each part's bounds, slots, volume,
    centroid and triangles for the path's checks."""
    bpy.context.view_layer.update()
    if layout.get("floor"):  # set the whole object down on the floor (a forms sheet's parts are placed freely)
        objs = [o for o in parts.values() if o is not None]
        low = min(h.bounds(o)[0].z for o in objs) if objs else 0.0
        for o in objs:
            o.data.transform(Matrix.Translation((0.0, 0.0, -low)))
        bpy.context.view_layer.update()
    for a, b in layout.get("joins") or []:
        if a in parts and b in parts:
            h.attach(parts[a], b)
            h.attach(parts[b], a)
    report = {"parts": {}}
    for name, obj in parts.items():
        lo, hi = h.bounds(obj)
        vol, cen = _volume(obj)
        slots = sorted({mat.get("mg_slot") for mat in obj.data.materials if mat is not None and mat.get("mg_slot")})
        obj.data.calc_loop_triangles()
        report["parts"][name] = {"lo": [round(v, 5) for v in lo], "hi": [round(v, 5) for v in hi], "slots": slots,
                                 "volume": round(vol, 9), "centroid": [round(v, 5) for v in cen],
                                 "triangles": len(obj.data.loop_triangles)}
    if report_path:
        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=1)
    return report


def material(spec):
    kind = spec["kind"]
    if kind in MATERIALS:
        return MATERIALS[kind](spec)
    c = tuple(spec.get("color") or (0.5, 0.5, 0.5))
    rough = spec.get("roughness")
    if kind == "wood":
        return m.wood(color=c, grain_scale=spec.get("grain_scale", 10.0), grain_axis=spec.get("axis", "X"),
                      roughness=rough if rough is not None else 0.45, name="wood")
    if kind == "fabric":
        return m.fabric(color=c, weave_scale=spec.get("weave", 500.0), sheen=spec.get("sheen", 0.6),
                        roughness=rough if rough is not None else 0.85, name="fabric")
    if kind == "leather":
        return m.leather(color=c, roughness=rough if rough is not None else 0.5, name="leather")
    if kind == "paint":
        return m.painted(color=c, roughness=rough if rough is not None else 0.45, wear=spec.get("wear", 0.0),
                         under_color=tuple(spec.get("under") or (0.6, 0.6, 0.62)),
                         under_metallic=spec.get("under_metallic", 1.0), name="paint")
    if kind == "stylised":
        return m.stylised_paint(color=c, roughness=rough if rough is not None else 0.55, name="stylised")
    if kind == "plastic":
        return m.plastic(color=c, roughness=rough if rough is not None else 0.5, name="plastic")
    if kind == "matte":
        return m.matte(color=c, roughness=rough if rough is not None else 0.6, name="matte")
    if kind == "rubber":
        return m.rubber(color=c if spec.get("color") else (0.035, 0.035, 0.038), name="rubber")
    if kind == "glass":
        return m.window_glass(color=c if spec.get("color") else (0.06, 0.07, 0.08), name="glass")
    if kind == "clear_glass":
        return m.glass(color=c if spec.get("color") else (1.0, 1.0, 1.0), roughness=rough or 0.02, name="clear_glass")
    if kind == "ceramic":
        return m.ceramic(color=c, roughness=rough if rough is not None else 0.25, glaze=spec.get("glaze", 0.8),
                         name="ceramic")
    if kind == "screen":
        return m.screen(color=c, glow=spec.get("glow", 1.2), name="screen")
    if kind == "lamp":
        return m.lamp(color=c, glow=spec.get("glow", 0.0), name="lamp")
    if kind == "polished":
        return m.polished_metal(color=c, roughness=rough if rough is not None else 0.12, name="polished")
    if kind == "holes":
        return speaker_holes(spec)
    return m.brushed_metal(color=c, roughness=rough if rough is not None else 0.35, name="metal")


def speaker_holes(spec):
    """A speaker grille drawn as a texture (k.speaker_holes): round dark holes on a grid over the base
    material, so a grille costs no triangles."""
    base = material(spec.get("base") or {"kind": "metal", "color": spec.get("color") or (0.5, 0.5, 0.5)})
    return k.speaker_holes(base, pitch=float(spec.get("pitch", 0.0015)), hole=float(spec.get("hole", 0.0008)),
                           plane=spec.get("plane", "xz"))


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
