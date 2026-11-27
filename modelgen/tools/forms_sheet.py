"""The forms path's sheet (OBJECTS_PLAN.md, "No old build"): any object no other path makes,
described as a set of tested forms with real sizes and surfaces, and built by code.

A designer writes the sheet: each part is ONE form (turned, lofted, box, tube, cylinder, ball,
slab, ring), sized in metres in the part's own frame, then turned and placed; a part may be mirrored
across x = 0. Each part names the feature it makes (its name in the inventory, which the acceptance
list is matched to) and the surface it wears. This module checks the sheet against real limits and
writes the part, assembly and materials files that bpy_lib/prop.py builds in one Blender run. It is
also how a custom part of any other path is built: a custom part is a forms sheet of its own.

What forms make well: anything of turned, swept, extruded, lofted and boxed pieces (headphones,
controllers' shells as lofts, lamps, watches, tools, instruments, bottles, signs). What they do not
make well yet, and the path says so in its gaps: double-curved shells with openings (a shoe upper),
cloth and soft goods that drape, lettering, and pieces that must bend with a skinned body.
"""

import math
import re

from ..paths import SheetError
from . import prop as tp

TRIANGLES = 15000
MAX_PARTS = 40
NAME = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
FINISHES = ("plastic", "metal", "polished", "rubber", "leather", "fabric", "wood", "ceramic", "glass", "clear_glass",
            "paint", "matte", "screen", "lamp", "stone", "gold")
FORMS = ("turned", "lofted", "box", "tube", "cylinder", "ball", "slab", "ring")
SHAPES = ("round", "rect", "rounded")
AXES = ("x", "y", "z")
SIZE = (0.0005, 60.0)  # metres: the smallest and largest size any form may have


def _num(v, where, lo=SIZE[0], hi=SIZE[1]):
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise SheetError(f"{where} must be a number in metres")
    if not lo <= x <= hi:
        raise SheetError(f"{where} must be {lo:g} to {hi:g} m (it is {x:g})")
    return round(x, 5)


def _point(v, where):
    if not isinstance(v, (list, tuple)) or len(v) != 3:
        raise SheetError(f"{where} is [x, y, z] in metres")
    try:
        return [round(float(a), 5) for a in v]
    except (TypeError, ValueError):
        raise SheetError(f"{where} is [x, y, z] in metres")


def _angles(v, where):
    if v in (None, 0, [0, 0, 0]):
        return [0.0, 0.0, 0.0]
    if isinstance(v, (int, float)):
        return [0.0, 0.0, float(v)]
    return [round(float(a), 3) for a in _point(v, where)]


def _form(raw, where):
    if not isinstance(raw, dict):
        raise SheetError(f"{where}: `form` is an object with its `kind`, one of {', '.join(FORMS)}")
    kind = str(raw.get("kind") or "").lower()
    if kind not in FORMS:
        raise SheetError(f"{where}: form kind is one of {', '.join(FORMS)}")
    out = {"kind": kind}
    if kind == "turned":
        prof = raw.get("profile") or []
        if len(prof) < 2:
            raise SheetError(f"{where}: a turned form's profile is two or more [radius, height] points, bottom first")
        pts = []
        for i, p in enumerate(prof):
            if not isinstance(p, (list, tuple)) or len(p) != 2:
                raise SheetError(f"{where}: profile point {i + 1} is [radius, height]")
            r = _num(p[0], f"{where} profile {i + 1} radius", 0.0)
            z = _num(p[1], f"{where} profile {i + 1} height", -SIZE[1])
            if pts and z < pts[-1][1] - 1e-9:
                raise SheetError(f"{where}: the profile's heights go up from the bottom")
            pts.append([r, z])
        if max(p[0] for p in pts) < SIZE[0]:
            raise SheetError(f"{where}: a turned form needs some radius")
        out["profile"] = pts
        out["smooth"] = bool(raw.get("smooth", False))  # true: a smooth curve through the profile's points
        out["axis"] = str(raw.get("axis") or "z").lower()
        if out["axis"] not in AXES:
            raise SheetError(f"{where}: axis is x, y or z")
        if raw.get("hollow"):
            out["hollow"] = _num(raw["hollow"], f"{where} hollow (the wall thickness)", 0.0005, 0.1)
            out["open"] = bool(raw.get("open", True))
        out["segments"] = int(max(8, min(64, int(raw.get("segments") or 24))))
    elif kind == "lofted":
        secs = raw.get("sections") or []
        if len(secs) < 2:
            raise SheetError(f"{where}: a lofted form has two or more sections along its axis")
        out["axis"] = str(raw.get("axis") or "z").lower()
        if out["axis"] not in AXES:
            raise SheetError(f"{where}: axis is x, y or z")
        rows = []
        for i, s in enumerate(secs):
            w = f"{where} section {i + 1}"
            shape = str((s or {}).get("shape") or "rounded").lower()
            if shape not in SHAPES:
                raise SheetError(f"{w}: shape is round, rect or rounded")
            off = (s or {}).get("offset") or [0, 0]
            rows.append({"at": _num(s.get("at", 0), f"{w} at", -SIZE[1]), "width": _num(s.get("width"), f"{w} width"),
                         "depth": _num(s.get("depth"), f"{w} depth"), "shape": shape,
                         "radius": _num(s.get("radius") or 0, f"{w} radius", 0.0),
                         "offset": [round(float(off[0]), 5), round(float(off[1]), 5)]})
        if any(b["at"] <= a["at"] for a, b in zip(rows, rows[1:])):
            raise SheetError(f"{where}: the sections' `at` go up along the axis")
        out["sections"] = rows
        out["points"] = int(max(8, min(48, int(raw.get("points") or 20))))
    elif kind == "box":
        out["size"] = [_num(v, f"{where} size") for v in (raw.get("size") or [None] * 3)][:3]
        if len(out["size"]) != 3:
            raise SheetError(f"{where}: size is [width, depth, height]")
        out["round"] = _num(raw.get("round") or 0, f"{where} round", 0.0, min(out["size"]) / 2)
    elif kind == "tube":
        pts = [_point(p, f"{where} point {i + 1}") for i, p in enumerate(raw.get("points") or [])]
        if len(pts) < 2:
            raise SheetError(f"{where}: a tube runs through two or more [x, y, z] points")
        out["points"] = pts
        out["radius"] = _num(raw.get("radius"), f"{where} radius")
        out["sides"] = int(max(6, min(32, int(raw.get("sides") or 12))))
        out["smooth"] = raw.get("smooth", True) is not False  # a curve through the points; false keeps sharp corners
    elif kind == "cylinder":
        out["from"] = _point(raw.get("from") or [0, 0, 0], f"{where} from")
        out["to"] = _point(raw.get("to"), f"{where} to")
        if math.dist(out["from"], out["to"]) < SIZE[0]:
            raise SheetError(f"{where}: a cylinder's from and to must be apart")
        out["radius"] = _num(raw.get("radius"), f"{where} radius")
        out["radius_end"] = _num(raw.get("radius_end", out["radius"]), f"{where} radius_end", 0.0)
        out["round"] = _num(raw.get("round") or 0, f"{where} round", 0.0, out["radius"] / 2)
        out["segments"] = int(max(8, min(64, int(raw.get("segments") or 24))))
    elif kind == "ball":
        r = raw.get("radii") if raw.get("radii") is not None else raw.get("radius")
        out["radii"] = [_num(v, f"{where} radii") for v in (r if isinstance(r, (list, tuple)) else [r] * 3)][:3]
    elif kind == "slab":
        plane = str(raw.get("plane") or "xz").lower()
        if plane not in ("xy", "xz", "yz"):
            raise SheetError(f"{where}: plane is xy, xz or yz (the plane its outline is drawn in)")
        outline = raw.get("outline") or []
        if len(outline) < 3:
            raise SheetError(f"{where}: a slab's outline is three or more [u, v] points")
        out["outline"] = [[round(float(u), 5), round(float(v), 5)] for u, v in outline]
        out["plane"] = plane
        out["thickness"] = _num(raw.get("thickness"), f"{where} thickness")
        out["round"] = _num(raw.get("round") or 0, f"{where} round", 0.0, out["thickness"] / 2)
    elif kind == "ring":
        out["radius"] = _num(raw.get("radius"), f"{where} radius")
        out["thickness"] = _num(raw.get("thickness"), f"{where} thickness")
        if out["thickness"] >= out["radius"]:
            raise SheetError(f"{where}: a ring's thickness must be less than its radius")
        out["axis"] = str(raw.get("axis") or "z").lower()
        if out["axis"] not in AXES:
            raise SheetError(f"{where}: axis is x, y or z")
    return out


def clean_surfaces(raw, assumed):
    surfaces = {}
    for name, s in (raw or {}).items():
        key = str(name).strip().lower().replace(" ", "_")
        if not NAME.match(key):
            raise SheetError(f"surface {name!r}: a short name in lowercase letters, digits and _")
        s = s if isinstance(s, dict) else {"colour": s}
        finish = str(s.get("finish") or "plastic").lower()
        if finish not in FINISHES:
            raise SheetError(f"surface {key}: finish is one of {', '.join(FINISHES)}")
        colour = str(s.get("colour") or s.get("color") or "").strip()
        if not tp.HEX.match(colour):
            raise SheetError(f"surface {key}: colour is #rrggbb")
        rough = s.get("roughness")
        surfaces[key] = {"finish": finish, "colour": colour.lower(),
                         **({"roughness": max(0.0, min(1.0, float(rough)))} if rough is not None else {})}
    if not surfaces:
        surfaces["body"] = {"finish": "plastic", "colour": "#808080"}
        assumed.append("surfaces: one grey plastic surface (none given)")
    return surfaces


def clean(raw):
    """The forms sheet checked: {object, style, surfaces, parts, floor, seed}. Raises SheetError
    naming the part or field."""
    if not isinstance(raw, dict):
        raise SheetError("the forms sheet is an object with `parts` and `surfaces`")
    assumed = []
    out = {"object": " ".join(str(raw.get("object") or "an object").split())[:120],
           "style": "stylised" if str(raw.get("style") or "").lower() == "stylised" else "realistic",
           "floor": raw.get("floor", True) is not False, "seed": int(raw.get("seed") or 0)}
    out["surfaces"] = clean_surfaces(raw.get("surfaces"), assumed)
    parts = raw.get("parts") or []
    if not parts:
        raise SheetError("parts: give at least one part, each one form")
    if len(parts) > MAX_PARTS:
        raise SheetError(f"parts: at most {MAX_PARTS}; merge small details into their part")
    seen, rows = set(), []
    for i, p in enumerate(parts, 1):
        if not isinstance(p, dict):
            raise SheetError(f"part {i} must be an object")
        name = str(p.get("name") or "").strip().lower().replace(" ", "_")
        if not NAME.match(name) or name in seen or name.endswith("_mirror"):
            raise SheetError(f"part {i}: a short unique `name` in lowercase letters, digits and _")
        seen.add(name)
        where = f"part {name}"
        surface = str(p.get("surface") or next(iter(out["surfaces"]))).lower()
        if surface not in out["surfaces"]:
            raise SheetError(f"{where}: surface {surface!r} is not one of the sheet's surfaces "
                             f"({', '.join(out['surfaces'])})")
        feature = " ".join(str(p.get("feature") or name.replace("_", " ")).split())[:60]
        rows.append({"name": name, "feature": feature, "surface": surface, "form": _form(p.get("form"), where),
                     "at": _point(p.get("at") or [0, 0, 0], f"{where} at"),
                     "turn": _angles(p.get("turn"), f"{where} turn"), "mirror": bool(p.get("mirror"))})
    out["parts"] = rows
    return out, assumed


# --- the layout: forms as the prop path's pieces -----------------------------------------------------

def _ring_points(shape, w, d, r, n, off):
    if shape == "round":
        return [(off[0] + w / 2 * math.cos(2 * math.pi * i / n), off[1] + d / 2 * math.sin(2 * math.pi * i / n))
                for i in range(n)]
    pts = tp.rounded_rect(w, d, min(r if shape == "rounded" else 0.0, w / 2 - 1e-5, d / 2 - 1e-5), off,
                          seg=max(1, (n - 4) // 4))
    return pts


AXIS_OF = {"z": (0, 1, 2), "x": (1, 2, 0), "y": (2, 0, 1)}  # (u, v, along) -> world index


def _loft_rings(f):
    n = f["points"]
    rings = []
    for s in f["sections"]:
        flat = _ring_points(s["shape"], s["width"], s["depth"], s["radius"], n, s["offset"])
        if len(flat) != len(_ring_points(f["sections"][0]["shape"], 1, 1, 0.1, n, [0, 0])):
            flat = _resample(flat, len(_ring_points(f["sections"][0]["shape"], 1, 1, 0.1, n, [0, 0])))
        iu, iv, ia = AXIS_OF[f["axis"]]
        ring = []
        for u, v in flat:
            q = [0.0, 0.0, 0.0]
            q[iu], q[iv], q[ia] = u, v, s["at"]
            ring.append(q)
        rings.append(ring)
    same = min(len(r) for r in rings)
    return [r if len(r) == same else _resample3(r, same) for r in rings]


def _resample(pts, n):
    idx = [round(i * (len(pts) - 1) / max(1, n - 1)) for i in range(n)]
    return [pts[i] for i in idx]


def _resample3(pts, n):
    return _resample(pts, n)


def pieces_of(part):
    """The prop pieces that build one part's form, in its own frame, then turned and placed (and
    mirrored across x = 0 for the mirrored copy)."""
    f, slot = part["form"], part["surface"]
    k = f["kind"]
    if k == "turned":
        prof = tp.smooth(f["profile"], 5) if f.get("smooth") else [list(p) for p in f["profile"]]
        prof = [[max(0.0, r), z] for r, z in prof]
        if f.get("hollow"):
            pc = tp.kit("vessel", {"profile": prof, "wall": f["hollow"], "rim": True,
                                   "segments": max(24, f["segments"]), "name": part["name"]})
            pc["slot"] = slot
            pc["own_slots"] = {"outside": slot, "inside": slot}
            if f["axis"] != "z":
                pc.setdefault("place", []).append({"turn": -90.0 if f["axis"] == "y" else 90.0,
                                                   "axis": "x" if f["axis"] == "y" else "y"})
        else:
            pc = tp.lathe(prof, slot, axis=f["axis"], seg=f["segments"])
    elif k == "lofted":
        pc = tp.loft(_loft_rings(f), slot, r=0.0)
    elif k == "box":
        pc = tp.box(f["size"], (0, 0, 0), slot, r=f["round"], seg=3 if f["round"] else 2)
    elif k == "tube":
        pts = tp.smooth(f["points"], 6) if f.get("smooth", True) else f["points"]
        pc = tp.tube(pts, f["radius"], slot, sides=f["sides"])
    elif k == "cylinder":
        pc = tp.cyl(f["from"], f["to"], f["radius"], slot, r1=f["radius_end"], seg=f["segments"], r_edge=f["round"])
    elif k == "ball":
        pc = tp.ball((0, 0, 0), f["radii"], slot, seg=20, rings=12)
    elif k == "slab":
        t = f["thickness"]
        pc = tp.prism(f["plane"], f["outline"], -t / 2, t / 2, slot, r=f["round"], seg=3 if f["round"] else 2)
    elif k == "ring":
        sec = [(f["radius"] + f["thickness"] * math.cos(2 * math.pi * i / 12),
                f["thickness"] * math.sin(2 * math.pi * i / 12)) for i in range(12)]
        pc = {"kind": "lathe", "profile": [[round(a, 5), round(b, 5)] for a, b in sec], "base": [0, 0, 0],
              "axis": f["axis"], "slot": slot, "seg": 32, "ring": True}
    else:
        raise SheetError(f"part {part['name']}: unknown form {k}")
    place = list(pc.get("place") or [])
    for axis, deg in zip("xyz", part["turn"]):
        if deg:
            place.append({"turn": deg, "axis": axis, "about": [0, 0, 0]})
    if any(part["at"]):
        place.append({"move": list(part["at"])})
    pc["place"] = place
    return [pc]


def mirrored(pieces):
    out = []
    for pc in pieces:
        pc = dict(pc)
        pc["place"] = list(pc.get("place") or []) + [{"mirror": "x"}]
        out.append(pc)
    return out


FINISH_TO_KIND = {"plastic": "plastic", "metal": "metal", "polished": "polished", "rubber": "rubber",
                  "leather": "leather", "fabric": "fabric", "wood": "wood", "ceramic": "ceramic", "glass": "glass",
                  "clear_glass": "clear_glass", "paint": "paint", "matte": "matte", "screen": "screen", "lamp": "lamp",
                  "stone": "matte", "gold": "polished"}


def paint(sheet):
    out = {}
    for name, s in sheet["surfaces"].items():
        spec = {"kind": FINISH_TO_KIND[s["finish"]], "color": tp.rgb(s["colour"])}
        if s.get("roughness") is not None:
            spec["roughness"] = s["roughness"]
        if s["finish"] == "paint":
            spec.update(wear=0.0, under_metallic=0.0)
        if sheet["style"] == "stylised" and spec["kind"] in ("plastic", "matte", "paint"):
            spec = {"kind": "stylised", "color": spec["color"]}
        out[name] = spec
    return out


def layout(sheet, detail="full"):
    b = tp.Model()
    for part in sheet["parts"]:
        pieces = pieces_of(part)
        b.add(part["name"], *pieces, feature=part["feature"])
        if part["mirror"]:
            b.add(f"{part['name']}_mirror", *mirrored(pieces_of(part)), feature=part["feature"])
    names = list(b.parts)
    for a, c in zip(names, names[1:]):  # one object: every part is declared joined to the next
        b.join(a, c)
    b.facts["type"] = "forms"
    lay = b.layout(paint(sheet))
    lay["floor"] = sheet.get("floor", True)
    return lay


def describe(sheet):
    return sheet["object"]


def schema():
    return {
        "object": "what it is, in a few words",
        "style": "realistic or stylised",
        "surfaces": {"<name>": {"finish": "one of: " + ", ".join(FINISHES), "colour": "#rrggbb",
                                "roughness": "0 to 1 (optional)"}},
        "parts": [{"name": "lowercase_name", "feature": "the feature it makes, in plain words (\"ear cups\")",
                   "surface": "a surface's name", "at": "[x, y, z] metres: where the form's own origin goes",
                   "turn": "[x, y, z] degrees, turned about the form's own origin before it is placed",
                   "mirror": "true: a copy mirrored across x = 0 as well (left and right)",
                   "form": {
                       "turned": "{kind, profile: [[radius, height], ...] bottom first, axis z|x|y, hollow: wall "
                                 "thickness (an open vessel), segments 8-64}",
                       "lofted": "{kind, axis z|x|y, sections: [{at, width, depth, shape round|rect|rounded, radius, "
                                 "offset [u, v]}, ...] along the axis, points 8-48}",
                       "box": "{kind, size [width, depth, height] centred on the origin, round: edge radius}",
                       "tube": "{kind, points: [[x, y, z], ...], radius, sides}",
                       "cylinder": "{kind, from [x, y, z], to [x, y, z], radius, radius_end, round, segments}",
                       "ball": "{kind, radii [x, y, z] or radius}",
                       "slab": "{kind, plane xy|xz|yz, outline [[u, v], ...], thickness, round}",
                       "ring": "{kind, radius, thickness, axis}"}}],
        "floor": "true (default): the whole object is set down on the floor",
        "units": f"metres; every size {SIZE[0]:g} to {SIZE[1]:g}",
        "limits": f"at most {MAX_PARTS} parts and about {TRIANGLES} triangles"}


def kinds():
    return {"forms": list(FORMS), "finishes": list(FINISHES)}


def scripts(sheet, detail="full"):
    return tp.write_scripts(layout(sheet, detail), describe(sheet), "forms", "prop")


def plan_entries(sheet):
    return [{"name": n, "description": f"{p['pieces'][0].get('feature') or n}: built by the forms path from its sheet"}
            for n, p in layout(sheet, "background")["parts"].items()]


def checks(sheet, measure, report):
    """Every part built, standing on the floor when the sheet says so, within the triangle limit,
    and every part touching the model (no part placed in the air beside it)."""
    lay = layout(sheet, "background")
    parts, missing = tp.built_parts(lay, report)
    gates = {}
    if missing:
        gates["parts_built"] = tp.gate(False, "not built: " + ", ".join(missing))
    if sheet.get("floor", True) and parts:
        low = min(p["lo"][2] for p in parts.values())
        gates["stands_on_floor"] = tp.gate(abs(low) <= 0.002, f"lowest point at {low * 1000:.1f} mm")
    gates["triangles"] = tp.triangles_gate(report, TRIANGLES)
    return gates


ONE_FILE = '''"""{what}: one piece built by the forms path from its sheet (a custom part of another model)."""
import json

from mathutils import Matrix, Vector

from bpy_lib import helpers as h
from bpy_lib import prop as kit

PARTS = json.loads(r\'\'\'{spec}\'\'\')
PAINT = json.loads(r\'\'\'{paint}\'\'\')
RECENTRE = {recentre}


def _paint(objs):
    """Its own surfaces' materials, so it is never left bare whatever model it is placed on."""
    made = {{}}
    for obj in objs:
        for i, mat in enumerate(obj.data.materials):
            slot = mat.get("mg_slot") if mat is not None else None
            if slot in PAINT:
                if slot not in made:
                    made[slot] = kit.material(PAINT[slot])
                    made[slot].name = slot
                    made[slot]["mg_slot"] = slot
                obj.data.materials[i] = made[slot]


def build():
    objs = []
    for part in PARTS:
        objs += kit.build_part(part)
    _paint(objs)
    if RECENTRE and objs:  # its base centre at the origin: ModelGen places it on the model
        lo, hi = h.bounds(objs)
        shift = Vector((-(lo.x + hi.x) / 2, -(lo.y + hi.y) / 2, -lo.z))
        for o in objs:
            o.data.transform(Matrix.Translation(shift))
    return objs
'''


def one_file(sheet, recentre=True):
    """The whole forms sheet as ONE part file whose build() returns its pieces: how a custom part of
    another path (a sheet path's ornament, a character's sword, a mechanism's housing) is built."""
    lay = layout(sheet, "full")
    parts = [{"name": n, **p} for n, p in lay["parts"].items()]
    what = describe(sheet).replace('"', "'")
    return ONE_FILE.format(what=what[0].upper() + what[1:], spec=tp._json(parts), paint=tp._json(lay["paint"]),
                           recentre=bool(recentre))


def piece_size(sheet):
    """(width, depth, height) of a forms sheet from its pieces' own numbers (kit pieces aside)."""
    lo, hi = tp.extent(layout(sheet, "background"))
    if not all(math.isfinite(v) for v in lo + hi):
        return None
    return tuple(round(hi[i] - lo[i], 4) for i in range(3))
