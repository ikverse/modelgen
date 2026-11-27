"""The container path's sheet (OBJECTS_PLAN.md, "No old build"): mugs, cups, glasses, bowls, plates,
vases, bottles, jars, jugs, teapots, kettles, cooking pots, buckets and flowerpots, built whole by
code on the tested container kit (bpy_lib/kits.vessel and kits.handle) and the prop path's pieces.

The sheet picks a type and gives only what the request says; everything else comes from the real
range of that type. Each type has its own features (a handle, a spout, a lid with a knob, a cap, a
stem and foot, a bail), named in the inventory the acceptance list is matched to.
"""

import math
import random

from ..paths import SheetError
from . import prop as tp

TRIANGLES = 8000

# type: height, widest outer diameter, wall (each least, usual, most; metres), shape, material, features
TYPES = {
    "mug": {"height": (0.085, 0.095, 0.105), "diameter": (0.075, 0.082, 0.09), "wall": (0.004, 0.005, 0.006),
            "shape": "straight", "material": "ceramic", "features": ["handle", "foot"]},
    "cup": {"height": (0.055, 0.065, 0.075), "diameter": (0.08, 0.088, 0.095), "wall": (0.003, 0.0035, 0.004),
            "shape": "flared", "material": "ceramic", "features": ["handle", "foot"]},
    "glass": {"height": (0.09, 0.12, 0.15), "diameter": (0.065, 0.075, 0.085), "wall": (0.002, 0.003, 0.004),
              "shape": "tapered", "material": "clear_glass", "features": []},
    "wine_glass": {"height": (0.18, 0.2, 0.23), "diameter": (0.075, 0.085, 0.095), "wall": (0.0015, 0.002, 0.003),
                   "shape": "bowl", "material": "clear_glass", "features": ["stem"]},
    "bowl": {"height": (0.05, 0.07, 0.09), "diameter": (0.14, 0.16, 0.2), "wall": (0.004, 0.005, 0.007),
             "shape": "bowl", "material": "ceramic", "features": ["foot"]},
    "plate": {"height": (0.015, 0.022, 0.03), "diameter": (0.22, 0.26, 0.28), "wall": (0.004, 0.005, 0.006),
              "shape": "plate", "material": "ceramic", "features": ["foot"]},
    "vase": {"height": (0.2, 0.3, 0.45), "diameter": (0.1, 0.15, 0.2), "wall": (0.003, 0.005, 0.007),
             "shape": "shouldered", "material": "ceramic", "features": []},
    "bottle": {"height": (0.22, 0.28, 0.33), "diameter": (0.06, 0.075, 0.09), "wall": (0.002, 0.003, 0.004),
               "shape": "bottle", "material": "glass", "features": ["cap"]},
    "jar": {"height": (0.1, 0.14, 0.2), "diameter": (0.08, 0.1, 0.12), "wall": (0.003, 0.004, 0.005),
            "shape": "straight", "material": "clear_glass", "features": ["lid"]},
    "jug": {"height": (0.18, 0.21, 0.25), "diameter": (0.11, 0.13, 0.15), "wall": (0.004, 0.005, 0.006),
            "shape": "bellied", "material": "ceramic", "features": ["handle", "lip"]},
    "teapot": {"height": (0.12, 0.14, 0.18), "diameter": (0.14, 0.17, 0.2), "wall": (0.004, 0.005, 0.006),
               "shape": "round", "material": "ceramic", "features": ["handle", "spout", "lid"]},
    "kettle": {"height": (0.18, 0.21, 0.25), "diameter": (0.15, 0.18, 0.2), "wall": (0.001, 0.0015, 0.002),
               "shape": "tapered_in", "material": "metal", "features": ["top_handle", "spout", "lid"]},
    "cooking_pot": {"height": (0.12, 0.15, 0.2), "diameter": (0.18, 0.22, 0.28), "wall": (0.002, 0.003, 0.004),
                    "shape": "straight", "material": "metal", "features": ["side_handles", "lid"]},
    "bucket": {"height": (0.25, 0.28, 0.32), "diameter": (0.26, 0.29, 0.32), "wall": (0.0008, 0.001, 0.0015),
               "shape": "tapered", "material": "metal", "features": ["bail"]},
    "flowerpot": {"height": (0.12, 0.18, 0.25), "diameter": (0.12, 0.18, 0.25), "wall": (0.006, 0.008, 0.012),
                  "shape": "tapered", "material": "terracotta", "features": ["rim_band"]},
}
MATERIALS = ("ceramic", "glass", "clear_glass", "metal", "polished", "plastic", "enamel", "terracotta", "wood")
DEFAULT_COLOURS = {"ceramic": ("#f2efe8", "#f2efe8"), "glass": ("#2f5d3a", "#2f5d3a"),
                   "clear_glass": ("#e8eef0", "#e8eef0"), "metal": ("#b8bcc2", "#9ea3a9"),
                   "polished": ("#d8dade", "#c8cbd0"), "plastic": ("#3a6ea5", "#3a6ea5"), "enamel": ("#2a5d8f", "#f4f2ec"),
                   "terracotta": ("#b5562f", "#9a4526"), "wood": ("#8a5a32", "#7a4e2b")}
WORDS = {"mug": r"mugs?|tankards?", "cup": r"teacups?|coffee cups?|(?<!ear )(?<!ear-)cups?", "glass": r"tumblers?|drinking glass(es)?",
         "wine_glass": r"wine ?glass(es)?|goblets?", "bowl": r"bowls?", "plate": r"plates?|dinner plates?",
         "vase": r"vases?|urns?", "bottle": r"bottles?|flasks?", "jar": r"jars?|canisters?",
         "jug": r"jugs?|pitchers?|ewers?", "teapot": r"teapots?", "kettle": r"kettles?",
         "cooking_pot": r"cooking pots?|stock ?pots?|saucepans?|casseroles?|pots and pans",
         "bucket": r"buckets?|pails?", "flowerpot": r"flower ?pots?|plant ?pots?|planters?"}


NOT_CONTAINERS = r"head ?phones?|headsets?|ear ?phones?|ear ?buds?|ear ?cups?|ear ?muffs?|bras?|cupboards?|cup holders?"


def type_of(text):
    import re
    low = str(text or "").lower()
    if re.search(rf"\b({NOT_CONTAINERS})\b", low):
        return None  # a thing with "cups" that holds nothing: the forms path's
    for t in ("wine_glass", "teapot", "flowerpot", "cooking_pot", "kettle", "bucket", "bottle", "jar", "jug",
              "vase", "mug", "cup", "glass", "plate", "bowl"):
        if re.search(rf"\b({WORDS[t]})\b", low):
            return t
    return None


def clean(raw):
    """The container sheet checked: {type, style, height, diameter, wall, material, colours,
    features, seed}; numbers outside the type's real range are brought back into it."""
    if not isinstance(raw, dict):
        raise SheetError("the container sheet is an object with a `type`")
    assumed = []
    typ = str(raw.get("type") or "").lower().replace(" ", "_")
    if typ not in TYPES:
        raise SheetError(f"type is one of {', '.join(TYPES)}")
    row = TYPES[typ]
    out = {"type": typ, "style": "stylised" if raw.get("style") == "stylised" else "realistic",
           "seed": tp.seed_of(raw)}
    rng = random.Random(out["seed"])
    for key in ("height", "diameter", "wall"):
        out[key] = tp.number(raw, key, row[key], rng, assumed)
    material = str(raw.get("material") or row["material"]).lower()
    if material not in MATERIALS:
        raise SheetError(f"material is one of {', '.join(MATERIALS)}")
    out["material"] = material
    feats = raw.get("features")
    out["features"] = list(row["features"]) if feats is None else [f for f in feats if f in FEATURE_WORDS]
    if feats is None:
        assumed.append(f"features: {', '.join(row['features']) or 'none'} (the type's own)")
    out_c, in_c = DEFAULT_COLOURS[material]
    out["colours"] = tp.colours(raw, {"outside": out_c, "inside": in_c, "accent": "#2b2b2e"}, assumed)
    return out, assumed


FEATURE_WORDS = {"handle": "handle", "foot": "foot ring", "stem": "stem and foot", "cap": "cap", "lid": "lid with knob",
                 "lip": "pouring lip", "spout": "spout", "top_handle": "handle over the top", "side_handles":
                 "side handles", "bail": "bail handle", "rim_band": "rim band"}


def profile(sheet):
    """The body's outer outline, (radius, z) from the base up, for the type's shape."""
    H, R = sheet["height"], sheet["diameter"] / 2
    shape = TYPES[sheet["type"]]["shape"]
    if shape == "straight":
        return [(R * 0.93, 0.0), (R * 0.98, H * 0.04), (R, H * 0.5), (R, H)]
    if shape == "flared":
        return [(R * 0.5, 0.0), (R * 0.62, H * 0.12), (R * 0.88, H * 0.6), (R, H)]
    if shape == "tapered":
        return [(R * 0.8, 0.0), (R * 0.84, H * 0.08), (R * 0.95, H * 0.7), (R, H)]
    if shape == "tapered_in":
        return [(R * 0.98, 0.0), (R, H * 0.08), (R * 0.88, H * 0.65), (R * 0.62, H * 0.9), (R * 0.55, H)]
    if shape == "bowl":
        return [(R * 0.42, 0.0), (R * 0.68, H * 0.18), (R * 0.9, H * 0.55), (R, H)]
    if shape == "plate":
        return [(R * 0.55, 0.0), (R * 0.62, H * 0.35), (R * 0.95, H * 0.8), (R, H)]
    if shape == "shouldered":  # a vase: a full body, a shoulder, a narrow neck and a flared lip
        return [(R * 0.62, 0.0), (R * 0.92, H * 0.22), (R, H * 0.42), (R * 0.7, H * 0.72), (R * 0.42, H * 0.86),
                (R * 0.4, H * 0.93), (R * 0.5, H)]
    if shape == "bottle":
        neck = max(0.012, min(R * 0.42, 0.016))
        return [(R * 0.96, 0.0), (R, H * 0.05), (R, H * 0.6), (R * 0.75, H * 0.72), (neck * 1.15, H * 0.84),
                (neck, H * 0.9), (neck, H * 0.97), (neck * 1.12, H)]
    if shape == "bellied":
        return [(R * 0.72, 0.0), (R * 0.95, H * 0.22), (R, H * 0.42), (R * 0.82, H * 0.78), (R * 0.86, H)]
    if shape == "round":  # a teapot: a squat round body
        return [(R * 0.55, 0.0), (R * 0.85, H * 0.12), (R, H * 0.4), (R * 0.88, H * 0.72), (R * 0.55, H * 0.9)]
    return [(R, 0.0), (R, H)]


def smooth_profile(prof):
    """The body's outline as a smooth curve through its points (no band where two straight runs meet),
    every radius kept above zero and every height rising."""
    out, last = [], -1.0
    for r, z in tp.smooth(prof, 4):
        if z > last + 1e-5:
            out.append((max(0.0005, r), z))
            last = z
    return out


def _radius_at(prof, z):
    for (r0, z0), (r1, z1) in zip(prof, prof[1:]):
        if z0 <= z <= z1:
            t = (z - z0) / max(1e-9, z1 - z0)
            return r0 + (r1 - r0) * t
    return prof[-1][0]


def layout(sheet, detail="full"):
    b = tp.Model()
    typ, H, R, wall = sheet["type"], sheet["height"], sheet["diameter"] / 2, sheet["wall"]
    feats = set(sheet["features"])
    prof = smooth_profile(profile(sheet))
    base = 0.0
    if "stem" in feats:  # a wine glass: the bowl stands on a stem and a foot
        stem_h = H * 0.45
        base = stem_h
        with b.named("stem and foot"):
            b.add("stem", tp.lathe([(0.0, 0.0), (R * 0.85, 0.0), (R * 0.82, 0.003), (R * 0.12, 0.006),
                                    (0.0045, 0.02), (0.004, stem_h - 0.01), (0.009, stem_h + 0.004), (0.0, stem_h + 0.006)],
                                   "outside", seg=40), role="foot")
        prof = smooth_profile([(max(0.004, r * 0.95), base + z * (H - base) / H) for r, z in
                               [(R * 0.08, 0.0), (R * 0.55, H * 0.12), (R * 0.95, H * 0.5), (R * 0.88, H)]])
    lidded = "lid" in feats
    top = prof[-1][1]
    body = tp.kit("vessel", {"profile": [[round(r, 5), round(z, 5)] for r, z in prof], "wall": wall,
                             "rim": True, "segments": 40 if detail == "full" else 24,
                             "foot": [0.003, 0.004] if "foot" in feats else None, "name": typ})
    widest = max(r for r, _ in prof)
    body["bounds"] = [[-widest, -widest, prof[0][1]], [widest, widest, top]]
    b.add("body", body, role="foot" if "stem" not in feats else None, feature=f"{typ.replace('_', ' ')} body")
    b.note("rolled rim", part="body", surface="outside", wall=wall)
    if "foot" in feats:  # turned in the vessel itself: a ring under the base, the base recessed inside it
        b.note("foot ring", part="body", surface="outside", height=0.003, width=0.004)
    if "handle" in feats:
        z_top, z_bot = base + top * 0.8, base + top * 0.28
        reach = round(max(0.018, min(0.032, R * 0.5)), 5)
        section = [round(max(0.01, R * 0.32), 5), round(max(0.007, R * 0.22), 5)]
        grip = tp.kit("handle", {"top_z": round(z_top, 5), "bottom_z": round(z_bot, 5),
                                 "body_radius": [round(_radius_at(prof, z_top), 5), round(_radius_at(prof, z_bot), 5)],
                                 "reach": reach, "section": section})
        near = min(_radius_at(prof, z_top), _radius_at(prof, z_bot))
        far = max(_radius_at(prof, z_top), _radius_at(prof, z_bot)) + reach + section[1]
        grip["bounds"] = [[near, -section[0] / 2, z_bot - section[1]], [far, section[0] / 2, z_top + section[1]]]
        b.add("handle", grip, feature="handle")
    if "side_handles" in feats:
        z = top * 0.82
        for side in (1, -1):
            x0 = side * (_radius_at(prof, z) - 0.002)
            x1 = side * (_radius_at(prof, z) + 0.03)
            b.add(f"handle_{'r' if side > 0 else 'l'}", tp.tube([(x0, -0.03, z), (x1, -0.025, z + 0.008),
                                                                (x1, 0.025, z + 0.008), (x0, 0.03, z)], 0.0055,
                                                               "accent", sides=10), feature="side handles")
    if "top_handle" in feats or "bail" in feats:
        span = (prof[-1][0] if "bail" in feats else prof[-1][0] * 0.85)
        rise = H * (0.55 if "bail" in feats else 0.4)
        pts = [(span * math.cos(math.pi * i / 24), 0.0, top + rise * math.sin(math.pi * i / 24)) for i in range(25)]
        if "top_handle" in feats:
            pts = [(0.0, p[0], p[2]) for p in pts]
        b.add("carry_handle", tp.tube(pts, 0.004 if "bail" in feats else 0.009, "accent", sides=10),
              feature=FEATURE_WORDS["bail" if "bail" in feats else "top_handle"])
    if "spout" in feats:  # on the side away from the handle: two cones, rising and leaning out
        z0 = base + top * 0.3
        r0 = _radius_at(prof, z0)
        mid = (-(r0 + R * 0.35), 0.0, base + top * 0.62)
        tip = (-(r0 + R * 0.62), 0.0, base + top * 0.95)
        with b.named("spout"):
            b.add("spout", tp.cyl((-(r0 - 0.004), 0.0, z0), mid, R * 0.17, "outside", r1=R * 0.11, seg=20))
            b.add("spout", tp.cyl(mid, tip, R * 0.11, "outside", r1=R * 0.07, seg=20))
    if "lip" in feats:  # a pinched spout at the rim, opposite the handle, rising a little above it
        r = prof[-1][0]
        reach = max(0.022, r * 0.42)
        ring = lambda x, w, h, z: [(x, w * math.cos(a), z + h * math.sin(a))  # an oval across the spout
                                   for a in [2 * math.pi * i / 14 for i in range(14)]]
        b.add("lip", tp.loft([ring(-r * 0.88, r * 0.42, 0.012, base + top - 0.012),
                              ring(-r - reach * 0.45, r * 0.3, 0.008, base + top - 0.004),
                              ring(-r - reach, r * 0.1, 0.004, base + top + 0.004)], "outside"),
              feature="pouring lip")
    if lidded:
        r = prof[-1][0] - wall * 0.5
        dome = [(0.0, 0.0), (r + 0.004, 0.0), (r + 0.004, 0.004), (r * 0.85, 0.012), (r * 0.45, 0.02), (0.0, 0.022)]
        with b.named("lid with knob"):
            b.add("lid", tp.lathe(dome, "outside", base=(0, 0, base + top - 0.001), seg=40))
            b.add("lid", tp.lathe([(0.0, 0.0), (0.008, 0.0), (0.005, 0.008), (0.011, 0.014), (0.0, 0.018)], "accent",
                                  base=(0, 0, base + top + 0.02), seg=24))
    if "cap" in feats:
        r = prof[-1][0] + 0.0015
        b.add("cap", tp.cyl((0, 0, base + top - 0.012), (0, 0, base + top + 0.004), r, "accent", seg=24, r_edge=0.001),
              feature="cap")
    if "rim_band" in feats:
        r = prof[-1][0]
        b.add("rim_band", tp.lathe([(r - wall, 0.0), (r + 0.006, 0.0), (r + 0.006, H * 0.14), (r - wall, H * 0.14)],
                                   "outside", base=(0, 0, base + top - H * 0.14), seg=48), feature="rim band")
    names = list(b.parts)
    for a in names[1:]:
        b.join(names[0], a)
    b.facts.update({"type": typ, "height": H, "diameter": sheet["diameter"]})
    return b.layout(paint(sheet))


def paint(sheet):
    c = {k: tp.rgb(v) for k, v in sheet["colours"].items()}
    mat = sheet["material"]
    kind = {"ceramic": "ceramic", "glass": "glass", "clear_glass": "clear_glass", "metal": "metal",
            "polished": "polished", "plastic": "plastic", "enamel": "paint", "terracotta": "matte", "wood": "wood"}[mat]
    out = {}
    for slot in ("outside", "inside"):
        spec = {"kind": kind, "color": c[slot]}
        if kind == "matte":
            spec["roughness"] = 0.85
        if kind == "paint":
            spec.update(roughness=0.3, wear=0.0, under_metallic=0.0)
        if sheet["style"] == "stylised" and kind in ("ceramic", "plastic", "matte", "paint"):
            spec = {"kind": "stylised", "color": c[slot]}
        out[slot] = spec
    out["accent"] = {"kind": "plastic" if mat not in ("metal", "polished") else "metal", "color": c["accent"],
                     "roughness": 0.4}
    return out


def describe(sheet):
    typ = sheet["type"].replace("_", " ")
    mat = {"clear_glass": "glass", "enamel": "enamel", "terracotta": "terracotta"}.get(sheet["material"], sheet["material"])
    return f"a {mat} {typ}, {sheet['height'] * 100:.0f} cm tall"


def schema():
    return {"type": "one of: " + ", ".join(TYPES),
            "height, diameter, wall": "metres, each inside the type's real range (below); leave out what the request "
                                      "does not say",
            "material": "one of: " + ", ".join(MATERIALS),
            "features": "the type's own unless the request says otherwise: " + ", ".join(FEATURE_WORDS),
            "colours": "{outside, inside, accent}: #rrggbb",
            "style": "realistic or stylised", "seed": "a whole number: another of the same type",
            "types": {t: {k: list(v) for k, v in row.items() if k in ("height", "diameter", "wall")} | {
                "features": row["features"], "material": row["material"]} for t, row in TYPES.items()}}


def kinds():
    return {"types": list(TYPES), "materials": list(MATERIALS), "features": list(FEATURE_WORDS)}


def size(sheet):
    lo, hi = tp.extent(layout(sheet, "background"))
    return (hi[0] - lo[0], hi[1] - lo[1], hi[2] - max(0.0, lo[2]))


def scripts(sheet, detail="full"):
    return tp.write_scripts(layout(sheet, detail), describe(sheet), "container", "prop")


def plan_entries(sheet):
    return tp.entries(layout(sheet, "background"), "container")


def checks(sheet, measure, report):
    lay = layout(sheet, "background")
    parts, missing = tp.built_parts(lay, report)
    gates = {}
    if missing:
        gates["parts_built"] = tp.gate(False, "not built: " + ", ".join(missing))
    gates["on_floor"] = tp.on_floor_gate(lay, report)
    sz = ((measure or {}).get("bbox") or {}).get("size")
    if sz:
        lo, _, hi = TYPES[sheet["type"]]["height"]
        extra = 0.03 if {"lid", "cap"} & set(sheet["features"]) else 0.0
        extra += sheet["height"] * 0.6 if {"bail", "top_handle"} & set(sheet["features"]) else 0.0
        gates["real_height"] = tp.range_gate("height", sz[2], lo * 0.97, hi + extra + 0.005)
    gates["triangles"] = tp.triangles_gate(report, TRIANGLES)
    return gates
