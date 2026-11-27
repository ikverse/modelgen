"""The furniture path (OBJECTS_PLAN.md, Stage 5): chairs, armchairs, stools, tables, desks, beds,
sofas, shelves, cabinets, wardrobes and kitchen units, built whole from a sheet in one of six styles.

Real sizes are enforced (seat 0.43 to 0.48 m, dining table 0.72 to 0.78 m, boards 18 mm, kitchen units
in 0.6 m steps). Every board edge is rounded 2 to 3 mm, square legs taper on their inner faces,
aprons are set in 10 to 20 mm from the legs' faces, cushions are swollen and piped, and a Victorian
piece is buttoned. The pieces are bpy_lib/prop.py's and bpy_lib/furniture.py's (upholstery);
everything here is plain Python. Conventions: metres, Z up, standing on z = 0, centred on x = 0,
the front toward -Y.
"""

import math
import random

from ..paths import SheetError
from . import prop as tp

TRIANGLES = 12000  # a buttoned piece's folds are real edges: a sofa is about 10,000
EDGE = 0.0025  # every board edge's rounding

STYLES = {
    "scandinavian": {"wood": "#c9a46e", "fabric": "#b8b4ab", "metal": "#2b2b2c", "accent": "#e9e6df",
                     "legs": "tapered_round", "upholstery": "cushions", "pull": "knob", "board": 0.020, "top": 0.022},
    "industrial": {"wood": "#6b4a2f", "fabric": "#5b4636", "metal": "#232324", "accent": "#3a3b3d",
                   "legs": "steel", "upholstery": "cushions", "pull": "bar", "board": 0.022, "top": 0.04},
    "victorian": {"wood": "#4a2216", "fabric": "#1f4a3a", "metal": "#b08a3c", "accent": "#efe6d2",
                  "legs": "turned", "upholstery": "buttoned", "pull": "knob", "board": 0.022, "top": 0.028},
    "rustic": {"wood": "#8a5a32", "fabric": "#8b7d6b", "metal": "#2f2f30", "accent": "#d8cfbf",
               "legs": "square", "upholstery": "cushions", "pull": "bar", "board": 0.025, "top": 0.04},
    "modern": {"wood": "#5c3b24", "fabric": "#3c4048", "metal": "#9a9ca0", "accent": "#e8e8e6",
               "legs": "slim_metal", "upholstery": "cushions", "pull": "none", "board": 0.018, "top": 0.025},
    "japanese": {"wood": "#d8b98a", "fabric": "#d9d2c0", "metal": "#3a3a3a", "accent": "#f1ece0",
                 "legs": "square_slim", "upholstery": "pad", "pull": "recessed", "board": 0.020, "top": 0.025},
}

LEGS = ("tapered", "tapered_round", "turned", "square", "square_slim", "steel", "hairpin", "slim_metal", "plinth")
SCROLL = 0.075  # a Victorian scroll arm's roll: its radius, and how far it stands out past the arm's side
UPHOLSTERY = ("none", "pad", "cushions", "buttoned")

# Real sizes, metres (least, usual, most): BS EN 1335/12520/12521 and maker catalogues.
TYPES = {
    "chair": {"width": (0.42, 0.46, 0.52), "depth": (0.45, 0.50, 0.56), "height": (0.78, 0.86, 0.98),
              "seat": (0.43, 0.455, 0.48)},
    "armchair": {"width": (0.70, 0.82, 0.98), "depth": (0.75, 0.85, 0.96), "height": (0.75, 0.90, 1.05),
                 "seat": (0.40, 0.43, 0.46), "arm": (0.58, 0.63, 0.70)},
    "stool": {"width": (0.30, 0.35, 0.42), "depth": (0.30, 0.35, 0.42), "height": (0.43, 0.46, 0.78)},
    "table": {"kinds": {"dining": {"width": (0.80, 1.60, 2.40), "depth": (0.70, 0.90, 1.10), "height": (0.72, 0.75, 0.78)},
                        "coffee": {"width": (0.80, 1.10, 1.40), "depth": (0.45, 0.60, 0.80), "height": (0.38, 0.42, 0.46)},
                        "side": {"width": (0.40, 0.50, 0.60), "depth": (0.40, 0.50, 0.60), "height": (0.50, 0.55, 0.62)}}},
    "desk": {"width": (1.00, 1.40, 1.80), "depth": (0.60, 0.70, 0.80), "height": (0.72, 0.74, 0.76)},
    "bed": {"kinds": {"single": {"width": (0.90, 0.90, 0.92), "depth": (1.90, 1.90, 2.00)},
                      "double": {"width": (1.35, 1.40, 1.40), "depth": (1.90, 2.00, 2.00)},
                      "queen": {"width": (1.50, 1.52, 1.60), "depth": (2.00, 2.00, 2.03)},
                      "king": {"width": (1.80, 1.83, 1.93), "depth": (2.00, 2.03, 2.03)}},
            "height": (0.85, 1.05, 1.35), "mattress_top": (0.50, 0.55, 0.62)},
    "sofa": {"width": (1.60, 2.00, 2.40), "depth": (0.80, 0.90, 0.98), "height": (0.75, 0.88, 1.00),
             "seat": (0.40, 0.43, 0.46), "arm": (0.55, 0.64, 0.72)},
    "shelf": {"width": (0.60, 0.80, 1.20), "depth": (0.25, 0.30, 0.40), "height": (0.80, 1.80, 2.10)},
    "cabinet": {"kinds": {"sideboard": {"width": (1.20, 1.60, 2.00), "depth": (0.40, 0.45, 0.50), "height": (0.70, 0.80, 0.90)},
                          "dresser": {"width": (0.70, 0.90, 1.20), "depth": (0.40, 0.47, 0.55), "height": (0.75, 0.90, 1.20)},
                          "nightstand": {"width": (0.40, 0.48, 0.60), "depth": (0.35, 0.40, 0.45), "height": (0.45, 0.55, 0.65)},
                          "cupboard": {"width": (0.60, 0.90, 1.20), "depth": (0.35, 0.42, 0.50), "height": (0.90, 1.20, 1.80)}}},
    "wardrobe": {"width": (0.90, 1.20, 2.00), "depth": (0.55, 0.60, 0.62), "height": (1.80, 2.00, 2.20)},
    "kitchen_unit": {"width": (0.60, 1.80, 3.60), "depth": (0.60, 0.62, 0.65), "height": (0.88, 0.90, 0.92)},
}
KINDS = {t: list(r["kinds"]) for t, r in TYPES.items() if "kinds" in r}
ALIASES = {"couch": ("sofa", None), "settee": ("sofa", None), "loveseat": ("sofa", None), "bookcase": ("shelf", None),
           "bookshelf": ("shelf", None), "shelves": ("shelf", None), "shelving": ("shelf", None),
           "dresser": ("cabinet", "dresser"), "chest of drawers": ("cabinet", "dresser"), "drawers": ("cabinet", "dresser"),
           "sideboard": ("cabinet", "sideboard"), "nightstand": ("cabinet", "nightstand"),
           "bedside table": ("cabinet", "nightstand"), "cupboard": ("cabinet", "cupboard"), "crib": ("bed", "single"),
           "cot": ("bed", "single"), "throne": ("armchair", None), "coffee table": ("table", "coffee"),
           "side table": ("table", "side"), "dining table": ("table", "dining"), "kitchen": ("kitchen_unit", None),
           "kitchen cabinet": ("kitchen_unit", None), "kitchen units": ("kitchen_unit", None), "stool": ("stool", None),
           "armchair": ("armchair", None), "wardrobe": ("wardrobe", None), "desk": ("desk", None),
           "chair": ("chair", None), "table": ("table", None), "bed": ("bed", None), "sofa": ("sofa", None),
           "shelf": ("shelf", None), "cabinet": ("cabinet", None)}


def type_of(text):
    """(type, kind) the words name, or (None, None): the alias that comes last in the text wins."""
    text = " " + str(text or "").lower().replace("_", " ") + " "
    best, where = (None, None), (-1, 0)
    for word, found in ALIASES.items():
        i = text.rfind(" " + word)
        end = i + 1 + len(word)
        if i >= 0 and text[end:end + 1] in (" ", "s", "e") and (end, len(word)) > where:
            best, where = found, (end, len(word))
    return best


def clean(raw):
    """(sheet, assumed): a furniture sheet checked against real sizes and its style, filled in."""
    if not isinstance(raw, dict):
        raise SheetError("the sheet must be an object")
    assumed = []
    given = str(raw.get("type") or "").strip().lower().replace("_", " ")
    typ, kind = (given.replace(" ", "_"), None) if given.replace(" ", "_") in TYPES else type_of(given)
    if typ is None:
        raise SheetError("type must be one of: " + ", ".join(TYPES))
    row = TYPES[typ]
    seed = tp.seed_of(raw)
    style = tp.choice(raw, "style", tuple(STYLES), None)
    if style is None:
        style = random.Random(f"furniture-style-{seed}").choice(list(STYLES))
        assumed.append(f"style {style}")
    st = STYLES[style]
    rng = random.Random(f"furniture-{typ}-{style}-{seed}")
    sheet = {"type": typ, "style": style, "seed": seed}
    sizes = dict(row)
    if "kinds" in row:
        kinds = KINDS[typ]
        kind = tp.choice(raw, "kind", kinds, kind or kinds[0 if typ != "bed" else 1])
        sheet["kind"] = kind
        sizes = {**{k: v for k, v in row.items() if k != "kinds"}, **row["kinds"][kind]}
    for key, rg in sizes.items():
        sheet[key] = tp.number(raw, key, rg, rng, assumed)
    if typ == "kitchen_unit":  # whole 0.6 m modules
        n = max(1, min(6, int(round(sheet["width"] / 0.6))))
        if abs(n * 0.6 - sheet["width"]) > 1e-6:
            assumed.append(f"width {sheet['width']:g} m made {n * 0.6:g} m: kitchen units come in 0.6 m steps")
        sheet["width"] = round(n * 0.6, 3)
        sheet["modules"] = n
        sheet["hob"] = tp.flag(raw, "hob", n >= 2)
    if typ in ("chair", "armchair", "sofa") and sheet.get("seat", 0) > sheet["height"] - 0.25:
        sheet["height"] = round(sheet["seat"] + 0.3, 3)
    if typ in ("armchair", "sofa"):
        sheet["arm"] = min(sheet["arm"], sheet["height"] - 0.04)
        sheet["seats"] = 1 if typ == "armchair" else tp.number(raw, "seats", (2, 3 if sheet["width"] > 1.85 else 2, 4), rng,
                                                               assumed, unit="", whole=True)
    legs_default = st["legs"]
    if typ in ("cabinet", "wardrobe", "kitchen_unit", "shelf") and style in ("modern", "japanese"):
        legs_default = "plinth"
    if typ == "kitchen_unit":
        legs_default = "plinth"
    sheet["legs"] = tp.choice(raw, "legs", LEGS, legs_default)
    up_default = st["upholstery"] if typ in ("chair", "armchair", "sofa", "bed", "stool") else "none"
    if typ == "chair" and style not in ("victorian",):
        up_default = "none" if style in ("rustic", "scandinavian", "japanese") else "pad"
    if typ == "stool":
        up_default = "pad" if style in ("victorian", "modern") else "none"
    sheet["upholstery"] = tp.choice(raw, "upholstery", UPHOLSTERY, up_default)
    sheet["castors"] = tp.flag(raw, "castors", style == "victorian" and typ in ("sofa", "armchair"))
    sheet["board"] = tp.number(raw, "board", (0.016, st["board"], 0.028), rng, [], unit=" m")
    if typ in ("table", "desk", "cabinet", "kitchen_unit"):
        sheet["top"] = tp.number(raw, "top", (0.018, st["top"] if typ != "kitchen_unit" else 0.038, 0.05), rng, [], unit=" m")
    if typ in ("cabinet", "wardrobe"):
        defaults = {"sideboard": (1, 3), "dresser": (4, 0), "nightstand": (1, 1), "cupboard": (0, 2)}.get(
            sheet.get("kind"), (0, 2 if sheet["width"] < 1.4 else 3))
        sheet["drawers"] = tp.number(raw, "drawers", (0, defaults[0], 6), rng, [], unit="", whole=True)
        sheet["doors"] = tp.number(raw, "doors", (0, defaults[1], 4), rng, [], unit="", whole=True)
        if sheet["drawers"] + sheet["doors"] == 0:
            sheet["doors"] = 2
    if typ == "shelf":
        sheet["shelves"] = tp.number(raw, "shelves", (1, max(1, int(sheet["height"] / 0.36) - 1), 7), rng, [], unit="",
                                     whole=True)
    sheet["colours"] = tp.colours(raw, {k: st[k] for k in ("wood", "fabric", "metal", "accent")}, assumed)
    return sheet, assumed


# --- pieces --------------------------------------------------------------------------------------

def board(b, part, size, centre, grain="x", r=EDGE, slot="wood", role=None):
    """A board with its edges rounded; its wood's grain runs along `grain`."""
    b.add(part, tp.box(size, centre, f"{slot}_{grain}", r=min(r, min(size) * 0.45)), role=role)


def turned_profile(h, sec, foot=0.0):
    """A Victorian turned leg's (radius, z) profile from the floor up: a bun or a ring at the foot,
    a long taper, a vase and a collar, then the square block where it meets the frame."""
    r = sec / 2
    z = foot
    pts = [(0.0, 0.0), (r * 0.62, 0.0), (r * 0.7, 0.03), (r * 0.55, 0.06), (r * 0.5, 0.1), (r * 0.62, 0.45),
           (r * 0.8, 0.55), (r * 0.82, 0.6), (r * 0.6, 0.66), (r * 0.72, 0.7), (r * 0.72, 0.73), (r * 0.6, 0.76),
           (r * 0.88, 0.8), (r * 0.88, 0.83), (r * 0.7, 0.85), (0.0, 0.86)]
    return [(rr, z + h * t / 0.86) for rr, t in pts]


@tp.feature(lambda kind, *a, **k: f"{str(kind).replace('_', ' ')} legs")
def leg(b, kind, x, y, h, sec, part="legs", inward=(0, 0), z0=0.0, slot="wood"):
    """One leg standing on z0, its top at z0 + h, centred on (x, y). inward: the unit direction toward
    the piece's middle, for a taper on the inner faces and for splayed legs."""
    ix, iy = inward
    if kind in ("tapered", "square", "square_slim"):
        top = sec
        bot = sec * (0.62 if kind == "tapered" else 1.0)
        # the outer faces stay plumb; the inner faces taper
        def ring(z, s):
            cx = x - ix * (top - s) / 2
            cy = y - iy * (top - s) / 2
            return [(cx - s / 2, cy - s / 2, z), (cx + s / 2, cy - s / 2, z), (cx + s / 2, cy + s / 2, z),
                    (cx - s / 2, cy + s / 2, z)]
        b.add(part, tp.loft([ring(z0, bot), ring(z0 + h, top)], f"{slot}_z", r=0.003), role="foot")
    elif kind == "tapered_round":
        splay = 0.06 * h
        dip = sec * 0.32 * 0.06 * math.hypot(ix, iy)  # the tilted foot's low edge stands on the floor
        b.add(part, tp.cyl((x - ix * splay, y - iy * splay, z0 + dip), (x, y, z0 + h), sec * 0.32, f"{slot}_z", r1=sec / 2, seg=12),
              role="foot")
    elif kind == "turned":
        block = min(0.12, h * 0.28)
        b.add(part, tp.lathe(turned_profile(h - block + 0.004, sec, 0.0), f"{slot}_z", base=(x, y, z0), seg=10), role="foot")
        b.add(part, tp.box((sec, sec, block), (x, y, z0 + h - block / 2), f"{slot}_z", r=0.003))
    elif kind in ("steel", "slim_metal"):
        s = 0.03 if kind == "steel" else 0.018
        if kind == "slim_metal":
            b.add(part, tp.cyl((x - ix * 0.02, y - iy * 0.02, z0), (x, y, z0 + h), s / 2, "metal", seg=12), role="foot")
            b.add(part, tp.cyl((x - ix * 0.02, y - iy * 0.02, z0), (x - ix * 0.02, y - iy * 0.02, z0 + 0.006), s / 2 + 0.003,
                               "rubber", seg=12), role="foot")
        else:
            b.add(part, tp.box((s, s, h), (x, y, z0 + h / 2), "metal", r=0.002), role="foot")
    elif kind == "hairpin":
        dx, dy = (0.0, 0.07) if abs(ix) >= abs(iy) else (0.07, 0.0)
        fx, fy = x - ix * 0.01, y - iy * 0.01
        ux, uy = (dx / 0.07, dy / 0.07)  # the rod's bend is a small half circle, so no joint is sharp
        c = z0 + 0.0185
        arc = [(-0.012, 0.0), (-0.0104, -0.006), (-0.006, -0.0104), (0.0, -0.012), (0.006, -0.0104), (0.0104, -0.006),
               (0.012, 0.0)]
        pts = [(x - dx, y - dy, z0 + h)] + [(fx + ux * a, fy + uy * a, c + dz) for a, dz in arc] + [(x + dx, y + dy, z0 + h)]
        b.add(part, tp.tube(pts, 0.0055, "metal", sides=8), role="foot")
        b.add(part, tp.box((0.1 if dx else 0.04, 0.1 if dy else 0.04, 0.005), (x, y, z0 + h - 0.0025), "metal"))
    else:  # plinth legs are drawn by the carcass
        b.add(part, tp.box((sec, sec, h), (x, y, z0 + h / 2), f"{slot}_z", r=0.003), role="foot")


@tp.feature("castors")
def castor(b, x, y, part="legs"):
    """A brass castor cup with its wheel: 45 mm tall, its wheel standing on the floor."""
    b.add(part, tp.cyl((x, y, 0.028), (x, y, 0.046), 0.022, "brass", r1=0.019, seg=8), role="foot")
    b.add(part, tp.cyl((x - 0.009, y, 0.016), (x + 0.009, y, 0.016), 0.016, "brass", seg=8))
    return 0.044


@tp.feature("pulls")
def pull(b, kind, x, y, z, part, width=0.1, vertical=False):
    """A pull on a front whose face is at y: a knob, a bar on two posts, an iron drop handle; none
    for a handleless front, a finger hole for a recessed one."""
    if kind == "knob":
        b.add(part, tp.lathe([(0.0, 0.0), (0.006, 0.0), (0.005, 0.012), (0.014, 0.022), (0.013, 0.03), (0.0, 0.031)],
                             "brass" if part != "kitchen" else "metal", base=(x, y + 0.001, z), axis="-y", seg=14))
    elif kind == "bar":
        if vertical:
            b.add(part, tp.cyl((x, y - 0.03, z - width / 2), (x, y - 0.03, z + width / 2), 0.006, "metal", seg=10, r_edge=0.002))
            for dz in (-width / 2 + 0.012, width / 2 - 0.012):
                b.add(part, tp.cyl((x, y + 0.001, z + dz), (x, y - 0.03, z + dz), 0.004, "metal", seg=8))
        else:
            b.add(part, tp.cyl((x - width / 2, y - 0.03, z), (x + width / 2, y - 0.03, z), 0.006, "metal", seg=10, r_edge=0.002))
            for dx in (-width / 2 + 0.012, width / 2 - 0.012):
                b.add(part, tp.cyl((x + dx, y + 0.001, z), (x + dx, y - 0.03, z), 0.004, "metal", seg=8))
    elif kind == "recessed":
        b.add(part, tp.cyl((x, y + 0.001, z), (x, y - 0.002, z), 0.016, "metal", seg=16))


@tp.feature("fronts")
def front(b, part, x, z, w, h, y, t, style, slot="wood", grain="x", panel=False):
    """A door or drawer front lying on the carcass face at y (its back on the face), w x h, t thick;
    with `panel` a raised panel and its frame (Victorian, rustic), with Japanese style a lattice."""
    if panel and style == "victorian":
        board(b, part, (w, t, h), (x, y - t / 2, z), grain, slot=slot)
        board(b, part, (w - 0.1, t * 0.6, h - 0.1), (x, y - t - t * 0.25, z), grain, r=0.006, slot=slot)
    elif panel and style == "rustic":
        n = max(2, int(round(w / 0.12)))
        for i in range(n):
            board(b, part, (w / n - 0.003, t, h), (x - w / 2 + w / n * (i + 0.5), y - t / 2, z), "z", slot=slot)
        for zz in (z - h / 2 + 0.08, z + h / 2 - 0.08):
            board(b, part, (w - 0.04, t * 0.8, 0.07), (x, y - t - t * 0.4, zz), "x", slot=slot)
    elif panel and style == "japanese":
        b.add(part, tp.box((w, t * 0.6, h), (x, y - t * 0.3, z), "accent", r=0.001))  # the paper behind the lattice
        fw = 0.022
        for zz in (z - h / 2 + fw / 2, z + h / 2 - fw / 2):
            board(b, part, (w, t, fw), (x, y - t / 2 - 0.002, zz), "x", r=0.0015)
        for xx in (x - w / 2 + fw / 2, x + w / 2 - fw / 2):
            board(b, part, (fw, t, h), (xx, y - t / 2 - 0.002, z), "z", r=0.0015)
        rows, cols = max(2, int(h / 0.2)), max(1, int(w / 0.18))
        for i in range(1, rows):
            board(b, part, (w - fw, t * 0.6, 0.008), (x, y - t * 0.7, z - h / 2 + h * i / rows), "x", r=0.001)
        for j in range(1, cols + 1):
            if j < cols + 1 and cols > 0:
                xx = x - w / 2 + w * j / (cols + 1)
                board(b, part, (0.008, t * 0.6, h - fw), (xx, y - t * 0.7, z), "z", r=0.001)
    else:
        board(b, part, (w, t, h), (x, y - t / 2, z), grain, slot=slot)


# --- the types -----------------------------------------------------------------------------------

def _leg_sec(s):
    return {"tapered": 0.045, "tapered_round": 0.04, "turned": 0.065, "square": 0.07, "square_slim": 0.04,
            "steel": 0.03, "hairpin": 0.03, "slim_metal": 0.02, "plinth": 0.05}[s["legs"]] * (1.15 if s["style"] == "rustic" else 1.0)


def _four_legs(b, s, W, D, h, inset, part="legs", z0=0.0):
    sec = _leg_sec(s)
    for sx in (-1, 1):
        for sy in (-1, 1):
            x = sx * (W / 2 - inset - sec / 2)
            y = sy * (D / 2 - inset - sec / 2)
            leg(b, s["legs"], x, y, h, sec, part, inward=(-sx, -sy), z0=z0)
    return sec


def _aprons(b, s, W, D, z_top, inset, sec, depth=0.085, part="frame", t=0.02):
    """Aprons between the legs, set in 15 mm from the legs' outer faces."""
    setin = 0.015
    for sy in (-1, 1):
        y = sy * (D / 2 - inset - setin - t / 2)
        board(b, part, (W - 2 * inset - sec, t, depth), (0, y, z_top - depth / 2), "x")
    for sx in (-1, 1):
        x = sx * (W / 2 - inset - setin - t / 2)
        board(b, part, (t, D - 2 * inset - sec, depth), (x, 0, z_top - depth / 2), "y")


def _table(b, s):
    W, D, H, T = s["width"], s["depth"], s["height"], s["top"]
    style = s["style"]
    over = 0.03 if s.get("kind") != "side" else 0.02
    if style == "rustic":  # a plank top with its boards showing
        n = max(3, int(round(W / 0.22)))
        for i in range(n):
            board(b, "top", (W / n - 0.0008, D, T), (-W / 2 + W / n * (i + 0.5), 0, H - T / 2), "y", r=0.004)
    elif style in ("scandinavian", "modern"):
        b.add("top", tp.prism("xy", tp.rounded_rect(W, D, 0.03 if style == "modern" else 0.05, seg=6), H - T, H, "wood_x",
                              r=0.003))
    else:
        board(b, "top", (W, D, T), (0, 0, H - T / 2), "x", r=0.003)
    legs_h = H - T
    if s["legs"] == "hairpin":
        _four_legs(b, s, W, D, legs_h, 0.05)
        for sy in (-1, 1):
            board(b, "frame", (W - 0.1, 0.02, 0.02), (0, sy * (D / 2 - 0.08), H - T - 0.01), "x")
    else:
        sec = _four_legs(b, s, W, D, legs_h, over)
        apron = 0.09 if s.get("kind") == "dining" else 0.07
        if style != "industrial":
            _aprons(b, s, W, D, H - T, over, sec, apron)
        else:
            for sy in (-1, 1):
                b.add("frame", tp.box((W - 2 * over, 0.03, 0.03), (0, sy * (D / 2 - over - 0.015), H - T - 0.015), "metal", r=0.002))
            for sx in (-1, 1):
                b.add("frame", tp.box((0.03, D - 2 * over, 0.03), (sx * (W / 2 - over - 0.015), 0, H - T - 0.015), "metal", r=0.002))
                b.add("frame", tp.box((0.03, D - 2 * over, 0.03), (sx * (W / 2 - over - 0.015), 0, 0.12), "metal", r=0.002))
        if style in ("rustic", "victorian") and s.get("kind") == "dining":
            board(b, "frame", (W - 2 * over - sec, 0.04, 0.05), (0, 0, 0.12), "x")  # a long stretcher low down
            for sx in (-1, 1):
                board(b, "frame", (0.04, D - 2 * over - sec, 0.05), (sx * (W / 2 - over - sec / 2), 0, 0.12), "y")
        if s.get("kind") == "coffee" and style in ("scandinavian", "japanese", "modern"):
            board(b, "frame", (W - 2 * over - sec * 0.5, D - 2 * over - sec * 0.5, s["board"]), (0, 0, 0.12), "x")  # a shelf
    b.facts.update({"top_z": H, "top_t": T, "size": [W, D, H]})
    for p in ("legs", "frame"):
        b.join("top", p)
    b.join("legs", "frame")


def _drawer_stack(b, s, x, w, z0, z1, y_face, n, part="fronts", t=0.018, gap=0.003, pull_kind=None):
    pull_kind = pull_kind or STYLES[s["style"]]["pull"]
    h = (z1 - z0 - gap * (n + 1)) / n
    for i in range(n):
        zc = z0 + gap + h / 2 + i * (h + gap)
        front(b, part, x, zc, w, h, y_face, t, s["style"], panel=s["style"] in ("victorian", "japanese") and h > 0.15)
        if pull_kind == "knob" and w > 0.6:
            for dx in (-w * 0.27, w * 0.27):
                pull(b, "knob", x + dx, y_face - t, zc, part)
        elif pull_kind != "none":
            pull(b, pull_kind, x, y_face - t, zc + (h * 0.25 if pull_kind == "recessed" else 0), part,
                 width=min(0.16, w * 0.4))


def _desk(b, s):
    W, D, H, T = s["width"], s["depth"], s["height"], s["top"]
    board(b, "top", (W, D, T), (0, 0, H - T / 2), "x", r=0.003)
    style = s["style"]
    ped_w = min(0.42, W * 0.32)
    if style in ("victorian", "rustic"):  # a pedestal of drawers on the right, legs on the left
        x0 = W / 2 - 0.02 - ped_w / 2
        carcass_h = H - T
        board(b, "frame", (ped_w, D - 0.04, carcass_h - 0.06), (x0, 0.01, 0.06 + (carcass_h - 0.06) / 2), "z")
        board(b, "frame", (ped_w + 0.02, D - 0.02, 0.06), (x0, 0.01, 0.03), "x", role="foot")
        _drawer_stack(b, s, x0, ped_w - 0.03, 0.07, carcass_h - 0.005, -D / 2 + 0.03, 3)
        sec = _leg_sec(s)
        for sy in (-1, 1):
            leg(b, s["legs"], -W / 2 + 0.03 + sec / 2, sy * (D / 2 - 0.03 - sec / 2), H - T, sec, inward=(1, -sy))
        board(b, "frame", (W - ped_w - 0.06, 0.02, 0.08), (-ped_w / 2 - 0.01, -D / 2 + 0.05, H - T - 0.04), "x")
        board(b, "frame", (W - ped_w - 0.06, 0.02, 0.2), (-ped_w / 2 - 0.01, D / 2 - 0.05, H - T - 0.1), "x")
    else:
        sec = _four_legs(b, s, W, D, H - T, 0.02)
        if style != "industrial":
            _aprons(b, s, W, D, H - T, 0.02, sec, 0.07)
            _drawer_stack(b, s, W * 0.25, W * 0.3, H - T - 0.085, H - T - 0.005, -D / 2 + 0.02 + 0.015, 1)
        else:
            b.add("frame", tp.box((W - 0.06, 0.03, 0.03), (0, D / 2 - 0.05, 0.2), "metal", r=0.002))
            for sx in (-1, 1):
                b.add("frame", tp.box((0.03, D - 0.06, 0.03), (sx * (W / 2 - 0.035), 0, H - T - 0.015), "metal", r=0.002))
    b.facts.update({"top_z": H, "top_t": T, "size": [W, D, H]})
    for p in ("legs", "frame", "fronts"):
        b.join("top", p)
        b.join("frame", p)


def _seat_frame(b, s, W, D, z_top, inset, sec, depth=0.07):
    _aprons(b, s, W, D, z_top, inset, sec, depth)


def _chair(b, s):
    W, D, H, seat = s["width"], s["depth"], s["height"], s["seat"]
    style = s["style"]
    t = s["board"] + 0.004
    sec = _leg_sec(s) * (0.85 if s["legs"] not in ("steel", "slim_metal") else 1.0)
    kind = s["legs"] if s["legs"] not in ("hairpin", "plinth") else "square"
    seat_z = seat - (0.05 if s["upholstery"] != "none" else 0.0)
    # front legs to the seat; back legs rise into the back posts, raked back
    for sx in (-1, 1):
        x = sx * (W / 2 - sec / 2 - 0.01)
        leg(b, kind, x, -D / 2 + sec / 2 + 0.01, seat_z - t, sec, inward=(-sx, 1))
    rake = 0.06
    yb = D / 2 - sec / 2 - 0.01
    post = sec * 0.9
    for sx in (-1, 1):
        x = sx * (W / 2 - sec / 2 - 0.01)
        if s["legs"] in ("steel", "slim_metal"):
            b.add("legs", tp.box((sec, sec, seat_z - t), (x, yb, (seat_z - t) / 2), "metal", r=0.002), role="foot")
            b.add("back", tp.loft([[(x - post / 2, yb - post / 2, seat_z - t), (x + post / 2, yb - post / 2, seat_z - t),
                                    (x + post / 2, yb + post / 2, seat_z - t), (x - post / 2, yb + post / 2, seat_z - t)],
                                   [(x - post / 2, yb - post / 2 + rake, H), (x + post / 2, yb - post / 2 + rake, H),
                                    (x + post / 2, yb + post / 2 + rake, H), (x - post / 2, yb + post / 2 + rake, H)]],
                                  "metal", r=0.002))
        else:
            ring = lambda z, dy, sz: [(x - sz / 2, yb - sz / 2 + dy, z), (x + sz / 2, yb - sz / 2 + dy, z),  # noqa: E731
                                      (x + sz / 2, yb + sz / 2 + dy, z), (x - sz / 2, yb + sz / 2 + dy, z)]
            b.add("legs", tp.loft([ring(0.0, -0.025, sec * 0.8), ring(seat_z - t, 0.0, sec)], "wood_z", r=0.003), role="foot")
            b.add("back", tp.loft([ring(seat_z - t - 0.001, 0.0, sec), ring(H, rake, post * 0.85)], "wood_z", r=0.003))
    # the seat: a board, or a board with a pad, or an upholstered seat
    board(b, "seat", (W, D, t), (0, 0, seat_z - t / 2), "x", r=0.004)
    _aprons(b, s, W, D, seat_z - t, 0.01, sec, 0.06)
    if s["upholstery"] != "none":
        b.add("seat", {"kind": "soft", "size": [tp._r(W - 0.02), tp._r(D - 0.03), 0.055], "centre": [0.0, -0.005, tp._r(seat_z + 0.025)],
                       "r": 0.02, "step": [0.06, 0.06, 0.03], "swell": [0.0, 0.0, 0.012], "slot": "fabric",
                       "piping": {"radius": 0.0035, "edges": [1], "slot": "piping"} if style != "modern" else None})
    # the back between the posts
    span = W - 2 * (sec / 2 + 0.01) - sec * 0.6
    zb0, zb1 = seat + 0.12, H - 0.03
    ymid = lambda z: yb + rake * (z - seat_z) / (H - seat_z)  # noqa: E731
    if s["upholstery"] in ("buttoned",) or style == "victorian":
        b.smooth["back"] = 55.0
        zc = (zb0 + zb1) / 2
        pts = [(u * 0.1, v * 0.09) for u in (-1, 0, 1) for v in (-1, 0, 1) if (u + v) % 2 == 0]
        b.add("back", {"kind": "soft", "size": [tp._r(span), 0.04, tp._r(zb1 - zb0)], "centre": [0.0, tp._r(ymid(zb0)), tp._r(zc)],
                       "r": 0.015, "step": [0.1, 0.1, 0.1], "swell": [0.0, 0.01, 0.0], "slot": "fabric",
                       "lean": math.degrees(math.atan2(rake, H - seat_z)),
                       "tufts": {"face": "-y", "puff": 0.006, "points": [[tp._r(u), tp._r(v)] for u, v in pts], "depth": 0.014, "radius": 0.016,
                                 "pitch": [0.2, 0.18], "button": 0.007, "button_slot": "button"}})
    elif style in ("scandinavian", "japanese"):
        n = 5 if style == "scandinavian" else 4
        for z in (zb1 - 0.03, zb0):
            board(b, "back", (span + 0.01, 0.022, 0.05), (0, ymid(z), z), "x")
        for i in range(n):
            x = -span / 2 + span * (i + 0.5) / n
            zc = (zb0 + zb1) / 2
            b.add("back", tp.box((0.018 if style == "scandinavian" else 0.03, 0.016, zb1 - zb0 - 0.02), (x, ymid(zc), zc - 0.015),
                                 "wood_z", r=0.003, rot=(-math.degrees(math.atan2(rake, H - seat_z)), 0, 0)))
    elif style == "rustic":
        for i in range(3):
            z = zb0 + 0.04 + (zb1 - zb0 - 0.08) * i / 2
            board(b, "back", (span + 0.01, 0.022, 0.07), (0, ymid(z), z), "x", r=0.006)
    else:  # modern / industrial: one shaped back board
        zc = zb1 - 0.12
        b.add("back", tp.box((span + 0.01, 0.02, 0.2), (0, ymid(zc), zc), "wood_x", r=0.006,
                             rot=(-math.degrees(math.atan2(rake, H - seat_z)), 0, 0)))
    if style in ("rustic", "victorian"):
        for sx in (-1, 1):
            board(b, "legs", (0.025, D - 0.06, 0.03), (sx * (W / 2 - sec / 2 - 0.01), 0, 0.16), "y")
    b.facts.update({"seat_z": seat, "size": [W, D + rake + (0.05 if style == "victorian" else 0.0), H]})
    for p in ("legs", "back"):
        b.join("seat", p)
    b.join("legs", "back")
    b.join("frame", "seat")
    b.join("frame", "legs")


def _stool(b, s):
    W, H = s["width"], s["height"]
    t = 0.035
    seat_z = H - (0.03 if s["upholstery"] != "none" else 0.0)
    b.add("seat", tp.lathe([(0.0, seat_z - t), (W / 2 - 0.004, seat_z - t), (W / 2, seat_z - t + 0.006),
                            (W / 2, seat_z - 0.006), (W / 2 - 0.006, seat_z), (0.0, seat_z)], "wood_x", seg=36))
    if s["upholstery"] != "none":
        b.add("seat", tp.lathe([(0.0, seat_z - 0.002), (W / 2 - 0.01, seat_z - 0.002), (W / 2 - 0.006, seat_z + 0.012),
                                (W / 2 - 0.02, seat_z + 0.03), (0.0, seat_z + 0.034)], "fabric", seg=36))
    n = 3 if s["style"] in ("scandinavian", "rustic") else 4
    sec = _leg_sec(s) * 0.9
    r_top, r_bot = W / 2 - sec, W / 2 + 0.02
    kind = s["legs"] if s["legs"] in ("steel", "slim_metal", "tapered_round", "turned") else "tapered_round"
    for i in range(n):
        a = 2 * math.pi * (i + 0.5) / n
        top = (r_top * 0.8 * math.cos(a), r_top * 0.8 * math.sin(a), seat_z - t + 0.004)
        lean = (r_bot - r_top) * 0.8 / (seat_z - t)  # a splayed leg's foot is a tilted disc: lift it onto the floor
        foot_r = 0.011 if kind in ("steel", "slim_metal") else sec * (0.38 if kind == "turned" else 0.36)
        bot = (r_bot * 0.8 * math.cos(a), r_bot * 0.8 * math.sin(a), foot_r * lean / math.sqrt(1 + lean * lean))
        if kind in ("steel", "slim_metal"):
            b.add("legs", tp.cyl(bot, top, 0.011, "metal", seg=10), role="foot")
        elif kind == "turned":
            b.add("legs", tp.cyl(bot, top, sec * 0.38, "wood_z", r1=sec * 0.5, seg=14), role="foot")
        else:
            b.add("legs", tp.cyl(bot, top, sec * 0.36, "wood_z", r1=sec * 0.5, seg=12), role="foot")
    zr = min(0.3, H * 0.4)
    k = zr / (seat_z - t)
    rr = r_bot * 0.8 + (r_top * 0.8 - r_bot * 0.8) * k
    ring = [(rr * math.cos(2 * math.pi * i / 24), rr * math.sin(2 * math.pi * i / 24), zr) for i in range(25)]
    b.add("legs", tp.tube(ring, 0.009 if H > 0.6 else 0.008, "metal" if kind in ("steel", "slim_metal") or H > 0.6 else "wood_x",
                          sides=8))
    b.facts.update({"seat_z": H, "size": [W, W, H]})
    b.join("seat", "legs")


def _diamond(x0, x1, z0, z1, du, dz):
    """Button points on a diamond grid over a rectangle: rows dz apart, every other row shifted by
    exactly half a button (du / 2), the whole grid centred between x0 and x1, so each button's four
    neighbours lie on its diagonals."""
    pts = []
    rows = max(1, int(round((z1 - z0) / dz)))
    cx = (x0 + x1) / 2
    half = du / 2
    reach = int((x1 - x0) / 2 / half + 1e-6)
    for r in range(rows + 1):
        z = z0 + (z1 - z0) * r / rows
        for k in range(-reach, reach + 1):
            if (k + r) % 2 == 0:
                pts.append((cx + k * half, z))
    return pts


def _sofa(b, s):
    """A sofa or an armchair: legs (or castors), a base, the seat, the back and two arms. Victorian is
    a camel back buttoned in diamonds with a carved crest rail, a tight seat with piping, and scroll
    arms rolled outward with a show-wood rail round their fronts; the others have loose seat and
    back cushions. The whole piece keeps within the sheet's width, depth and height."""
    W, D, H, seat, arm = s["width"], s["depth"], s["height"], s["seat"], s["arm"]
    style = s["style"]
    victorian = style == "victorian" or s["upholstery"] == "buttoned"
    sec = _leg_sec(s)
    leg_h = 0.15 if victorian else (0.12 if style in ("scandinavian", "modern", "industrial") else 0.09)
    if style == "japanese":
        leg_h = 0.06
    roll = SCROLL if victorian else 0.0  # how far a scroll arm stands out past the arm's own side
    arm_w = 0.13 if victorian else (0.16 if style != "japanese" else 0.06)
    back_t = 0.2 if victorian else 0.16
    lean = 8.0 if victorian else 0.0
    base_h = (seat - 0.13) - leg_h
    base_z = leg_h + base_h / 2
    # legs: turned front legs on castors, tapered back legs (Victorian); else the style's own
    for sx in (-1, 1):
        for sy in (-1, 1):
            x, y = sx * (W / 2 - roll - 0.08), sy * (D / 2 - 0.1)
            z0 = castor(b, x, y) if s["castors"] else 0.0
            kind = s["legs"]
            if victorian and sy > 0:
                kind = "tapered"
            if kind in ("plinth",):
                kind = "square"
            leg(b, kind, x, y, leg_h - z0 + 0.01, sec if kind != "turned" else 0.075, inward=(-sx, -sy), z0=z0)
    # the base: upholstered round the seat frame, with a serpentine show-wood rail along the front
    bw = W - 2 * roll
    b.add("base", {"kind": "soft", "size": [tp._r(bw), tp._r(D - 0.02), tp._r(base_h)], "centre": [0.0, 0.0, tp._r(base_z)],
                   "r": 0.03, "step": [0.4, 0.4, 0.2], "swell": [0.0, 0.006, 0.0], "slot": "fabric"},
          feature="upholstered base")
    if victorian:
        rail = []
        for i in range(13):
            u = -1 + 2 * i / 12
            rail.append((u * (bw / 2 - 0.02), -(D - 0.02) / 2 - 0.004, leg_h + 0.014 + 0.035 * (1 - u * u) ** 2))
        b.add("base", tp.tube(rail, 0.015, "wood_x", sides=6), feature="serpentine front rail (show wood)")
    # the back: it leans back, so it starts forward by its lean and its top ends at the sheet's depth
    back_h = H - (leg_h + base_h)
    crest = 0.023 if victorian else 0.0
    top_rise = min(0.1, back_h * 0.18) if victorian else 0.0
    bh = back_h - top_rise - crest
    shift = (bh + top_rise) * math.tan(math.radians(lean))
    back_y = D / 2 - back_t / 2 - shift - 0.01
    # the seat
    seat_w = W - 2 * (arm_w + roll) + 0.02
    seat_d = (back_y - back_t / 2) + D / 2 + 0.01
    seat_t = seat - (leg_h + base_h)
    seat_c = (0.0, -D / 2 + seat_d / 2 + 0.005, leg_h + base_h + seat_t / 2 - 0.01)
    if victorian:  # one sprung cushion to a seat, each piped round its top edge
        n = s["seats"]
        cw = seat_w / n
        for i in range(n):
            cx = -seat_w / 2 + cw * (i + 0.5)
            b.add("seat", {"kind": "soft", "size": [tp._r(cw - 0.004), tp._r(seat_d), tp._r(seat_t + 0.02)],
                           "centre": [tp._r(cx), tp._r(seat_c[1]), tp._r(seat_c[2])], "r": 0.035,
                           "step": [0.25, 0.25, 0.1], "swell": [0.004, 0.01, 0.018], "slot": "fabric",
                           "fine": False,  # the piping covers the top edge: a coarser rounding keeps the count down
                           "piping": {"radius": 0.005, "edges": [1], "slot": "piping", "count": 12}},
                  feature="seat cushions")
    else:
        n = s["seats"]
        cw = seat_w / n
        for i in range(n):
            cx = -seat_w / 2 + cw * (i + 0.5)
            b.add("seat", {"kind": "soft", "size": [tp._r(cw - 0.006), tp._r(seat_d), tp._r(seat_t + 0.02)],
                           "centre": [tp._r(cx), tp._r(seat_c[1]), tp._r(seat_c[2])], "r": 0.03, "step": [0.25, 0.25, 0.1],
                           "swell": [0.006, 0.0, 0.02], "slot": "fabric",
                           "piping": {"radius": 0.0045, "edges": [1], "slot": "piping", "count": 20} if style not in ("modern",) else None},
                  feature="seat cushions")
    if victorian:
        inner_w = seat_w
        du, dz = tp._r(0.16 + max(0.0, W - 2.0) * 0.14, 3), 0.1  # past 2 m the diamonds widen, to 22 cm at 2.4 m
        z_lo = -bh / 2 + seat_t + 0.08
        z_hi = bh / 2 - 0.05
        pts = _diamond(-inner_w / 2 + 0.06, inner_w / 2 - 0.06, z_lo, z_hi, du, dz)
        b.smooth["back"] = 75.0
        # grid lines through every button and halfway between the rows: each button pulls a vertex
        xs = sorted({round(u, 4) for u, _ in pts})
        zs = sorted({round(v + k * dz / 2, 4) for _, v in pts for k in (-1, 0, 1)})
        b.add("back", {"kind": "soft", "size": [tp._r(W - 2 * roll - 0.02), tp._r(back_t), tp._r(bh)],
                       "centre": [0.0, tp._r(back_y), tp._r(leg_h + base_h + bh / 2)], "r": 0.04,
                       "step": [0.3, 0.3, 0.3], "lines": {"x": xs, "z": zs}, "swell": [0.0, 0.01, 0.0], "slot": "fabric",
                       "top": {"rise": tp._r(top_rise), "kind": "camel"}, "lean": lean,
                       # each button sits at the bottom of its own dimple: the folds between run half as deep
                       "tufts": {"face": "-y", "puff": 0.016, "points": [[tp._r(u), tp._r(v)] for u, v in pts], "depth": 0.045,
                                 "radius": 0.026, "pitch": [du, dz], "button": 0.014, "button_slot": "button",
                                 "fold": 0.5, "rear": "grid"},
                       "ridge": {"radius": 0.016, "slot": "wood_x", "lift": 0.007, "y": tp._r(back_t * 0.08), "span": 0.96,
                                 "count": 18}}, feature="buttoned back")
    else:
        b.add("back", {"kind": "soft", "size": [tp._r(W - 0.02), tp._r(back_t * 0.55), tp._r(back_h * 0.75)],
                       "centre": [0.0, tp._r(D / 2 - back_t * 0.275), tp._r(leg_h + base_h + back_h * 0.375)], "r": 0.03,
                       "step": [0.3, 0.2, 0.15], "swell": [0.0, 0.004, 0.0], "slot": "fabric"}, feature="back")
        n = s["seats"]
        cw = (W - 2 * arm_w) / n
        for i in range(n):
            cx = -(W - 2 * arm_w) / 2 + cw * (i + 0.5)
            ch = back_h - seat_t - 0.03
            b.add("back", {"kind": "soft", "size": [tp._r(cw - 0.008), 0.15, tp._r(ch)],
                           "centre": [tp._r(cx), tp._r(D / 2 - back_t * 0.55 - 0.07), tp._r(seat - 0.01 + ch / 2)],
                           "r": 0.04, "step": [0.25, 0.1, 0.25], "swell": [0.0, 0.025, 0.006], "slot": "fabric", "lean": 12.0},
                  feature="back cushions")
    # the arms: a Victorian scroll arm rolls outward to the sheet's width, a carved rail round its front
    arm_h = arm - (leg_h + base_h) - (0.012 if victorian else 0.0)
    arm_z = leg_h + base_h + arm_h / 2 - 0.002
    for sx in (-1, 1):
        cx = sx * (W / 2 - roll - arm_w / 2)
        piece = {"kind": "soft", "size": [tp._r(arm_w), tp._r(D - 0.03), tp._r(arm_h)],
                 "centre": [tp._r(cx), -0.01, tp._r(arm_z)], "r": 0.03 if not victorian else 0.05,
                 "step": [0.12, 0.25, 0.1], "swell": [0.006, 0.0, 0.006], "slot": "fabric"}
        if victorian:
            # the scroll: the arm's top rolls over its outer side round a circle `roll` in radius, so the
            # piece is exactly the sheet's width; grid lines close together round the roll keep it round
            r, top = piece["r"], arm_h / 2
            zb = top - 2 * roll
            low = max(1, int(round((zb + top - r) / 0.12)))
            lines = [-top + r + (zb + top - r) * i / low for i in range(1, low)]
            lines += [zb + (top - r - zb) * i / 5 for i in range(5)]
            piece["lines"] = {"z": [tp._r(v) for v in lines]}
            piece["roll"] = {"side": sx, "radius": roll}
            piece["face_rail"] = {"radius": 0.011, "slot": "wood_z", "outer": sx, "from": 0.02, "inner_from": tp._r(arm_h * 0.45),
                                  "count": 6, "side_count": 10}
        b.add("arms", piece, feature="scroll arms" if victorian else "arms")
        if victorian:  # a turned wooden boss in the eye of the scroll, front and back
            ex = cx + sx * arm_w / 2
            ez = arm_z + arm_h / 2 - roll
            for y0, y1 in ((-D / 2 + 0.002, -D / 2 + 0.03), (D / 2 - 0.05, D / 2 - 0.022)):
                b.add("arms", tp.cyl((tp._r(ex), tp._r(y0), tp._r(ez)), (tp._r(ex), tp._r(y1), tp._r(ez)), 0.024, "wood_z", seg=10),
                      feature="scroll bosses (turned wood)")
    if style == "japanese":  # a slatted wooden frame round the base instead of upholstery
        for sy in (-1, 1):
            board(b, "base", (W + 0.02, 0.025, base_h + 0.02), (0, sy * (D / 2 + 0.006), base_z), "x")
    b.facts.update({"seat_z": seat, "arm_z": arm, "size": [W, D, H]})
    for p in ("legs", "seat", "back", "arms"):
        b.join("base", p)
    b.join("seat", "back")
    b.join("seat", "arms")
    b.join("back", "arms")


def _bed(b, s):
    Wm, Lm = s["width"], s["depth"]
    top, H = s["mattress_top"], s["height"]
    style = s["style"]
    frame_t = 0.03
    W, L = Wm + 2 * frame_t + 0.02, Lm + frame_t + 0.06
    matt_h = 0.22 if style != "japanese" else 0.16
    rail_top = top - matt_h + 0.06
    rail_h = 0.18
    sec = _leg_sec(s) * 1.2
    leg_h = rail_top - rail_h
    if style == "japanese":  # a low platform
        board(b, "frame", (W, L, rail_top), (0, 0.02, rail_top / 2), "x", role="foot")
    else:
        for sx in (-1, 1):
            for y in (-L / 2 + sec / 2, L / 2 - sec / 2 - 0.02):
                leg(b, s["legs"] if s["legs"] != "plinth" else "square", sx * (W / 2 - sec / 2), y, leg_h + 0.02, sec,
                    inward=(-sx, 0))
        for sx in (-1, 1):
            board(b, "frame", (frame_t, L - 0.02, rail_h), (sx * (W / 2 - frame_t / 2), 0, rail_top - rail_h / 2), "y")
        board(b, "frame", (W, frame_t, rail_h), (0, -L / 2 + frame_t / 2, rail_top - rail_h / 2), "x")
        board(b, "frame", (W - 2 * frame_t, L - 0.1, 0.02), (0, 0, rail_top - 0.07), "x")
    # the headboard at +y (the bed's head is at the back)
    hb_y = L / 2 - 0.02
    hb_rise = 0.06 if style == "victorian" else 0.0
    hb_h = H - rail_top + rail_h - hb_rise
    if style in ("victorian", "modern") or s["upholstery"] == "buttoned":
        zc = rail_top - rail_h + hb_h / 2
        tufts = None
        if style == "victorian" or s["upholstery"] == "buttoned":
            # buttoned from just above the mattress to near the top edge; the diamonds grow with the
            # headboard (about 20 cm wide on a single, 26 cm on a tall king), as real ones do
            z_lo = (top + 0.1) - (rail_top - rail_h) - hb_h / 2
            z_hi = hb_h / 2 - 0.08
            area = (W - 0.24) * max(0.1, z_hi - z_lo)
            du = min(0.34, max(0.22, 0.24 * (area / 0.75) ** 0.5))
            dz = du * 0.62
            pts = _diamond(-W / 2 + 0.12, W / 2 - 0.12, z_lo, z_hi, du, dz)
            b.smooth["head"] = 75.0
            tufts = {"face": "-y", "puff": 0.014, "points": [[tp._r(u), tp._r(v)] for u, v in pts], "depth": 0.03, "radius": 0.02,
                     "pitch": [tp._r(du), tp._r(dz)], "button": 0.008, "button_slot": "button"}
        b.add("head", {"kind": "soft", "size": [tp._r(W + 0.04), 0.1, tp._r(hb_h)], "centre": [0.0, tp._r(hb_y), tp._r(zc)],
                       "r": 0.035, "step": [0.3, 0.3, 0.2], "swell": [0.0, 0.01, 0.0],
                       "slot": "fabric", "top": {"rise": hb_rise, "kind": "arch"},
                       "tufts": tufts}, role="foot")
        for sx in (-1, 1):
            leg(b, "square", sx * (W / 2 - 0.02), hb_y, 0.08, 0.04, "head", inward=(-sx, 0))
    else:
        for sx in (-1, 1):
            board(b, "head", (0.06, 0.06, H), (sx * (W / 2 - 0.03), hb_y, H / 2), "z", role="foot")
        board(b, "head", (W - 0.12, 0.03, 0.08), (0, hb_y, H - 0.06), "x")
        n = 7 if style in ("scandinavian", "japanese") else 5
        for i in range(n):
            x = -(W - 0.12) / 2 + (W - 0.12) * (i + 0.5) / n
            zz0, zz1 = rail_top - 0.02, H - 0.1
            board(b, "head", ((W - 0.12) / n - (0.025 if style != "rustic" else 0.006), 0.02, zz1 - zz0), (x, hb_y, (zz0 + zz1) / 2),
                  "z")
    if style in ("victorian", "rustic"):
        fb_h = rail_top + 0.18
        for sx in (-1, 1):
            board(b, "foot", (0.06, 0.06, fb_h), (sx * (W / 2 - 0.03), -L / 2 - 0.012, fb_h / 2), "z", role="foot")
        board(b, "foot", (W - 0.12, 0.025, fb_h - 0.12), (0, -L / 2 - 0.012, (fb_h - 0.12) / 2 + 0.08), "x")
    # the mattress; a puffed duvet with soft folds, hanging over the sides (and the foot, when no
    # footboard stands there), its top turned back in a band; full pillows leaning on the headboard
    mz = top - matt_h / 2
    b.add("bedding", {"kind": "soft", "size": [tp._r(Wm), tp._r(Lm), tp._r(matt_h)], "centre": [0.0, 0.01, tp._r(mz)], "r": 0.04,
                      "step": [0.5, 0.5, 0.2], "swell": [0.0, 0.0, 0.01], "slot": "mattress", "fine": False,
                      "piping": {"radius": 0.005, "edges": [1], "slot": "mattress", "count": 24}})
    footboard = style in ("victorian", "rustic")
    hang = 0.17
    duv_t = 0.075
    cover = Lm * 0.66  # how much of the mattress the duvet covers, from the foot
    over_foot = 0.0 if footboard else hang
    duv_l = cover + over_foot
    duv_y = -Lm / 2 + 0.01 + cover - duv_l / 2
    b.add("bedding", {"kind": "soft", "size": [tp._r(Wm + 2 * hang), tp._r(duv_l), duv_t],
                      "centre": [0.0, tp._r(duv_y), tp._r(top + duv_t / 2 - 0.004)], "r": 0.03,
                      "step": [0.14, 0.14, 0.1], "swell": [0.0, 0.0, 0.03], "slot": "linen",
                      "wrinkle": {"height": 0.016, "count": 7, "seed": s["seed"], "length": 1.0},
                      "drape": {"x": tp._r(Wm / 2 + 0.004), "y_foot": None if footboard else tp._r(duv_l / 2 - over_foot + 0.004)}})
    band_y = -Lm / 2 + 0.01 + cover - 0.15  # the sheet turned back over the duvet's top edge
    b.add("bedding", {"kind": "soft", "size": [tp._r(Wm - 0.01), 0.32, 0.03],
                      "centre": [0.0, tp._r(band_y), tp._r(top + duv_t + 0.014)], "r": 0.014, "step": [0.3, 0.3, 0.1],
                      "swell": [0.0, 0.0, 0.012], "slot": "mattress", "fine": False})
    n_p = 1 if Wm < 1.2 else 2
    pw = min(0.72, (Wm - 0.06) / n_p)
    head_face = hb_y - (0.05 if "head" in b.parts and b.parts["head"][0].get("kind") == "soft" else 0.03)
    for row in range(2 if Wm >= 1.35 else 1):
        lean = 22.0 if row == 0 else 12.0
        ph, pt = (0.46, 0.16) if row == 0 else (0.4, 0.15)
        shift = ph * math.tan(math.radians(lean))  # how far its top leans back from its foot
        back = head_face - 0.012 if row == 0 else head_face - 0.012 - 0.46 * math.tan(math.radians(22.0)) - 0.13
        for i in range(n_p):
            cx = (i - (n_p - 1) / 2) * (pw + 0.02)
            # a pillow stands on its long edge and leans back until its top rests on what is behind it
            wob = ((i * 7 + row * 3 + s["seed"]) % 5 - 2) * 0.006  # no two pillows sit quite alike
            b.add("bedding", {"kind": "soft", "size": [tp._r(pw - 0.07 - 0.05 * row), pt + 0.03, ph],
                              "centre": [tp._r(cx + wob), tp._r(back - shift - pt / 2), tp._r(top + ph / 2 - 0.012 + abs(wob))],
                              "r": 0.012, "step": [0.085, 0.3, 0.085], "fine": False,
                              "pillow": {"thin": "y", "seam": 0.006, "pinch": 0.03, "sag": 0.14, "crease": 0.004,
                                         "seed": s["seed"] * 10 + i + 2 * row},
                              "slot": "mattress" if row == 0 else "linen", "lean": lean + wob * 200})
    b.facts.update({"top_z": top})
    for p in ("legs", "head", "foot", "bedding"):
        b.join("frame", p)
    b.join("head", "bedding")


def _carcass(b, s, W, D, H, base_h, part="carcass", top_over=0.015, top_t=None):
    """A box carcass: sides, bottom, back, a top with a small overhang, on a plinth, feet or legs."""
    t = s["board"]
    top_t = top_t or s.get("top", t)
    style = s["style"]
    body_h = H - base_h - top_t
    z0 = base_h
    for sx in (-1, 1):
        board(b, part, (t, D, body_h), (sx * (W / 2 - t / 2), 0, z0 + body_h / 2), "z")
    board(b, part, (W - 2 * t, D, t), (0, 0, z0 + t / 2), "x")
    board(b, part, (W - 2 * t, 0.006, body_h - t), (0, D / 2 - 0.003, z0 + t + (body_h - t) / 2), "x", r=0.001)
    board(b, part, (W + 2 * top_over, D + top_over, top_t), (0, -top_over / 2, H - top_t / 2), "x", r=0.003)
    if style == "victorian":  # a moulded edge under the top
        board(b, part, (W + top_over, D + top_over * 0.5, 0.018), (0, -top_over / 4, H - top_t - 0.009), "x", r=0.006)
    legs = s["legs"]
    if base_h > 0:
        if legs == "plinth" or style in ("modern", "japanese") and legs not in ("tapered_round", "slim_metal", "hairpin"):
            board(b, part, (W - 0.06, D - 0.06, base_h), (0, 0.01, base_h / 2), "x", r=0.002, role="foot")
        elif legs == "turned" or style == "victorian":
            for sx in (-1, 1):
                for sy in (-1, 1):
                    b.add(part, tp.lathe([(0.0, 0.0), (0.03, 0.0), (0.04, base_h * 0.35), (0.032, base_h * 0.8),
                                          (0.036, base_h + 0.002), (0.0, base_h + 0.002)], f"wood_z",
                                         base=(sx * (W / 2 - 0.045), sy * (D / 2 - 0.045), 0.0), seg=16), role="foot")
        else:
            sec = _leg_sec(s)
            for sx in (-1, 1):
                for sy in (-1, 1):
                    leg(b, legs, sx * (W / 2 - sec / 2 - 0.01), sy * (D / 2 - sec / 2 - 0.01), base_h + 0.002, sec, part,
                        inward=(-sx, -sy))
    return z0 + t, H - top_t


def _fronts(b, s, W, D, z0, z1, drawers, doors, part="fronts", t=0.018):
    """Drawers above doors over the carcass's face; each front 3 mm from its neighbours."""
    yf = -D / 2
    style = s["style"]
    pk = STYLES[style]["pull"]
    inner_w = W - 0.004
    if drawers and doors:
        dz = min(0.18, (z1 - z0) * 0.25)
        n_d = max(1, min(drawers, doors if doors else 1))
        cw = inner_w / n_d
        for i in range(n_d):
            _drawer_stack(b, s, -inner_w / 2 + cw * (i + 0.5), cw - 0.003, z1 - dz, z1, yf, 1, part, t)
        z1 = z1 - dz
    elif drawers and not doors:
        _drawer_stack(b, s, 0, inner_w, z0, z1, yf, drawers, part, t)
        return
    n = doors
    dw = inner_w / n
    for i in range(n):
        x = -inner_w / 2 + dw * (i + 0.5)
        zc = (z0 + z1) / 2
        front(b, part, x, zc, dw - 0.003, z1 - z0 - 0.003, yf, t, style, panel=style in ("victorian", "rustic", "japanese"))
        side = -1 if i % 2 == 0 else 1  # pulls near the meeting edges
        if n == 1:
            side = 1
        px = x + side * (dw / 2 - 0.04)
        if pk == "knob":
            pull(b, "knob", px, yf - t, zc + (z1 - z0) * 0.1, part)
        elif pk == "bar":
            pull(b, "bar", px, yf - t, zc, part, width=min(0.2, (z1 - z0) * 0.4), vertical=True)
        elif pk == "recessed":
            pull(b, "recessed", px, yf - t, zc, part)


def _cabinet(b, s):
    W, D, H = s["width"], s["depth"], s["height"]
    base_h = 0.1 if s["legs"] == "plinth" else (0.18 if s["legs"] in ("tapered", "tapered_round", "slim_metal", "hairpin") else 0.09)
    z0, z1 = _carcass(b, s, W, D, H, base_h)
    _fronts(b, s, W, D, z0 - s["board"], z1, s["drawers"], s["doors"])
    b.facts.update({"top_z": H, "top_t": s.get("top", s["board"])})
    b.join("carcass", "fronts")


def _wardrobe(b, s):
    W, D, H = s["width"], s["depth"], s["height"]
    base_h = 0.08 if s["legs"] != "tapered_round" else 0.15
    z0, z1 = _carcass(b, s, W, D, H, base_h, top_over=0.02 if s["style"] == "victorian" else 0.005,
                      top_t=0.05 if s["style"] == "victorian" else s["board"])
    if s["style"] == "victorian":  # a cornice
        board(b, "carcass", (W + 0.07, D + 0.035, 0.03), (0, -0.0175, H + 0.015), "x", r=0.008)
    _fronts(b, s, W, D, z0 - s["board"], z1, s["drawers"], s["doors"])
    b.join("carcass", "fronts")


def _kitchen(b, s):
    """A run of base units: 0.6 m modules on a recessed plinth, drawers and doors alternating, a 38 mm
    worktop 0.9 m from the floor overhanging the fronts by 20 mm, a hob over the second module."""
    n, D, H = s["modules"], s["depth"], s["height"]
    W = n * 0.6
    T = s["top"]
    plinth = 0.12
    carcass_d = 0.56
    yb = D / 2 - carcass_d / 2 - 0.0
    board(b, "carcass", (W - 0.02, carcass_d - 0.06, plinth), (0, yb + 0.03, plinth / 2), "x", r=0.002, role="foot")
    style = s["style"]
    pk = STYLES[style]["pull"]
    for i in range(n):
        x0 = -W / 2 + 0.6 * i
        xc = x0 + 0.3
        bh = H - T - plinth
        board(b, "carcass", (0.6 - 0.002, carcass_d, bh), (xc, yb, plinth + bh / 2), "z", r=0.0015)
        yf = yb - carcass_d / 2
        if i % 2 == 0:  # three drawers
            hs = [0.16, 0.28, bh - 0.44 - 0.012]
            z = plinth + bh - 0.003
            for hh in hs:
                zc = z - hh / 2
                front(b, "fronts", xc, zc, 0.6 - 0.004, hh - 0.003, yf, 0.019, style, panel=style in ("victorian", "japanese"))
                if pk not in ("none",):
                    pull(b, "bar" if pk in ("bar", "knob") else pk, xc, yf - 0.019, zc + (hh * 0.25 if pk != "recessed" else 0),
                         "fronts", width=0.16)
                z -= hh
        else:  # a drawer over a door
            front(b, "fronts", xc, plinth + bh - 0.08, 0.6 - 0.004, 0.157, yf, 0.019, style)
            front(b, "fronts", xc, plinth + (bh - 0.16) / 2, 0.6 - 0.004, bh - 0.163, yf, 0.019, style,
                  panel=style in ("victorian", "rustic", "japanese"))
            if pk not in ("none",):
                pull(b, "bar" if pk in ("bar", "knob") else pk, xc, yf - 0.019, plinth + bh - 0.06, "fronts", width=0.16)
                pull(b, "bar" if pk in ("bar", "knob") else pk, xc + 0.24, yf - 0.019, plinth + bh - 0.28, "fronts",
                     width=0.16, vertical=True)
        if pk == "none":  # handleless: a dark grip channel under the worktop
            b.add("fronts", tp.box((0.6 - 0.006, 0.02, 0.02), (xc, yf - 0.008, plinth + bh - 0.005), "metal", r=0.002))
    top_d = D + 0.0
    board(b, "top", (W + 0.004, top_d, T), (0, yb - (top_d - carcass_d) / 2 + 0.0, H - T / 2), "x", r=0.004, slot="worktop")
    if s.get("hob") and n >= 2:
        hx = -W / 2 + 0.9
        b.add("top", tp.prism("xy", tp.rounded_rect(0.58, 0.51, 0.01, c=(hx, 0.0)), H - 0.0005, H + 0.004, "glass", r=0.002))
        for dx, dy, r in ((-0.14, -0.12, 0.09), (0.14, -0.12, 0.07), (-0.14, 0.12, 0.07), (0.14, 0.12, 0.09)):
            b.add("top", tp.cyl((hx + dx, dy, H + 0.0035), (hx + dx, dy, H + 0.0042), r, "metal", seg=24))
    b.facts.update({"top_z": H, "top_t": T, "size": [W + 0.004, D, H], "modules": n})
    b.join("carcass", "fronts")
    b.join("carcass", "top")
    b.join("fronts", "top")


def _shelf(b, s):
    W, D, H = s["width"], s["depth"], s["height"]
    t = s["board"]
    style = s["style"]
    base = 0.08 if style not in ("industrial",) else 0.0
    if style == "industrial":  # a steel frame with wooden shelves
        for sx in (-1, 1):
            for sy in (-1, 1):
                b.add("carcass", tp.box((0.025, 0.025, H), (sx * (W / 2 - 0.0125), sy * (D / 2 - 0.0125), H / 2), "metal", r=0.002),
                      role="foot")
        n = s["shelves"] + 2
        for i in range(n):
            z = 0.1 + (H - 0.1 - t) * i / (n - 1) + t / 2
            board(b, "shelves", (W - 0.05, D, t * 1.4), (0, 0, z), "x")
            for sy in (-1, 1):
                b.add("carcass", tp.box((W - 0.05, 0.02, 0.02), (0, sy * (D / 2 - 0.01), z - t * 0.7 - 0.01), "metal", r=0.002))
        b.facts.update({"size": [W, D, H]})
        b.join("carcass", "shelves")
        return
    top_t = t if style not in ("victorian",) else 0.04
    for sx in (-1, 1):
        board(b, "carcass", (t, D, H - top_t), (sx * (W / 2 - t / 2), 0, (H - top_t) / 2), "z", role="foot")
    board(b, "carcass", (W + (0.03 if style == "victorian" else 0), D + (0.015 if style == "victorian" else 0), top_t),
          (0, -0.0075 if style == "victorian" else 0, H - top_t / 2), "x", r=0.004)
    board(b, "carcass", (W - 2 * t, t, base), (0, -D / 2 + 0.02 + t / 2, base / 2), "x", role="foot")
    board(b, "carcass", (W - 2 * t, D - 0.02, t), (0, 0.01, base + t / 2), "x")
    board(b, "carcass", (W - 2 * t, 0.006, H - top_t - base - t), (0, D / 2 - 0.003, base + t + (H - top_t - base - t) / 2), "x", r=0.001)
    n = s["shelves"]
    span = H - top_t - base - t
    for i in range(1, n + 1):
        z = base + t + span * i / (n + 1)
        board(b, "shelves", (W - 2 * t + 0.002, D - 0.03, t), (0, -0.003, z), "x")
    b.facts.update({"size": [W + (0.03 if style == "victorian" else 0), D + (0.015 if style == "victorian" else 0), H]})
    b.join("carcass", "shelves")


BUILDERS = {"chair": _chair, "armchair": _sofa, "stool": _stool, "table": _table, "desk": _desk, "bed": _bed,
            "sofa": _sofa, "shelf": _shelf, "cabinet": _cabinet, "wardrobe": _wardrobe, "kitchen_unit": _kitchen}


# How each style's wood and cloth look close up: the wood's contrast (late wood against the colour), its open
# pores, its finish (roughness) and how much its rings wander; the cloth's weave.
FINISH = {"scandinavian": {"contrast": 0.7, "pores": 0.35, "rough": 0.5, "figure": 0.3, "weave": "wool"},
          "industrial": {"contrast": 0.55, "pores": 0.7, "rough": 0.55, "figure": 0.5, "weave": "leather"},
          "victorian": {"contrast": 0.5, "pores": 0.3, "rough": 0.28, "figure": 0.45, "weave": "velvet"},
          "rustic": {"contrast": 0.55, "pores": 0.85, "rough": 0.62, "figure": 0.7, "weave": "linen"},
          "modern": {"contrast": 0.6, "pores": 0.2, "rough": 0.35, "figure": 0.3, "weave": "plain"},
          "japanese": {"contrast": 0.74, "pores": 0.25, "rough": 0.5, "figure": 0.25, "weave": "linen"}}


def paint(sheet):
    c = {k: tp.rgb(v) for k, v in sheet["colours"].items()}
    style = sheet["style"]
    fin = FINISH[style]
    wood = c["wood"]

    def board(axis):
        return {"kind": "board_wood", "color": wood, "axis": axis, "grain_scale": 24.0, "contrast": fin["contrast"],
                "pores": fin["pores"], "roughness": fin["rough"], "figure": fin["figure"]}

    def cloth(color, weave=None):
        weave = weave or fin["weave"]
        if weave == "leather":
            return {"kind": "aged_leather", "color": color}
        return {"kind": "upholstery", "color": color, "weave": weave}

    out = {f"wood_{a}": board(a.upper()) for a in ("x", "y", "z")}
    out["fabric"] = cloth(c["fabric"])
    out["piping"] = cloth([v * 0.8 for v in c["fabric"]])
    out["button"] = cloth([v * 0.7 for v in c["fabric"]])
    out["metal"] = {"kind": "metal", "color": c["metal"], "roughness": 0.35}
    out["brass"] = {"kind": "worn_metal", "color": [0.78, 0.6, 0.3], "roughness": 0.2}
    out["rubber"] = {"kind": "rubber"}
    out["accent"] = {"kind": "paint", "color": c["accent"], "roughness": 0.5, "wear": 0.0, "under_metallic": 0.0}
    out["glass"] = {"kind": "glass", "color": [0.02, 0.02, 0.024]}
    out["mattress"] = cloth([0.93, 0.92, 0.9], "plain")
    out["linen"] = cloth(c["accent"], "linen")
    if style == "modern":  # lacquered fronts and a pale worktop stay smooth
        out["worktop_x"] = {"kind": "paint", "color": [0.85, 0.85, 0.83], "roughness": 0.35, "wear": 0.0, "under_metallic": 0.0}
    else:
        out["worktop_x"] = board("X")
    return out


def layout(sheet, detail="full"):
    b = tp.Model()
    BUILDERS[sheet["type"]](b, sheet)
    b.facts["type"] = sheet["type"]
    lay = b.layout(paint(sheet))
    if "size" not in lay["facts"]:
        lo, hi = tp.extent(lay)
        lay["facts"]["size"] = [tp._r(hi[i] - lo[i]) for i in range(3)]
        if sheet["type"] == "bed":
            lay["facts"]["size"][2] = sheet["height"]  # a headboard's arched top is the sheet's height
    return lay


def describe(sheet):
    kind = sheet.get("kind")
    typ = sheet["type"].replace("_", " ")
    if sheet["type"] == "table":
        what = f"{kind} table"
    elif sheet["type"] == "cabinet":
        what = {"sideboard": "sideboard", "dresser": "chest of drawers", "nightstand": "nightstand", "cupboard": "cupboard"}[kind]
    elif sheet["type"] == "bed":
        what = f"{kind} bed"
    elif sheet["type"] == "kitchen_unit":
        what = f"run of {sheet['modules']} kitchen units"
    else:
        what = typ
    extra = ""
    if sheet["type"] in ("sofa", "armchair", "chair") and sheet.get("upholstery") == "buttoned":
        extra = ", buttoned"
    art = "an" if sheet["style"][0] in "aeiou" else "a"
    return f"{art} {sheet['style'].capitalize()} {what}{extra}, {sheet['width']:g} m wide"


def schema():
    out = {"type": "one of: " + ", ".join(TYPES) + " (a couch is a sofa, a bookcase a shelf, a dresser, sideboard, "
                                                   "nightstand or cupboard a cabinet of that kind)",
           "kind": "table: dining, coffee, side; bed: single, double, queen, king; cabinet: sideboard, dresser, nightstand, "
                   "cupboard",
           "style": "one of: " + ", ".join(STYLES),
           "legs": "one of: " + ", ".join(LEGS) + " (the style chooses when left out)",
           "upholstery": "one of: " + ", ".join(UPHOLSTERY) + " (buttoned: diamond buttoning, as a Victorian sofa)",
           "castors": "true or false (brass castors under the legs)",
           "board": "metres, the boards' thickness (16 to 28 mm)", "top": "metres, a top's thickness (18 to 50 mm)",
           "drawers, doors": "cabinet and wardrobe: how many", "shelves": "shelf: how many between top and bottom",
           "seats": "sofa: 2 to 4 seat cushions", "hob": "kitchen unit: true or false",
           "colours": "{wood, fabric, metal, accent}: #rrggbb",
           "seed": "a whole number: another piece of the same type and style",
           "sizes": {}}
    for typ, row in TYPES.items():
        if "kinds" in row:
            out["sizes"][typ] = {k: {n: list(v) for n, v in nums.items()} for k, nums in row["kinds"].items()}
        else:
            out["sizes"][typ] = {n: list(v) for n, v in row.items()}
    return out


def kinds():
    return {"types": list(TYPES), "kinds": KINDS, "styles": list(STYLES), "legs": list(LEGS), "upholstery": list(UPHOLSTERY)}


def size(sheet):
    w, d, h = layout(sheet, "background")["facts"]["size"]
    return (w, d, h)


def scripts(sheet, detail="full"):
    return tp.write_scripts(layout(sheet, detail), describe(sheet), "furniture", "furniture")


def plan_entries(sheet):
    return tp.entries(layout(sheet, "background"), "furniture")


DENSITY = {"*": 650.0, "legs": 700.0, "base": 250.0, "seat": 200.0, "back": 150.0, "arms": 200.0, "bedding": 150.0,
           "fronts": 650.0, "top": 700.0}


def checks(sheet, measure, report):
    """The piece judged against real furniture: seat, table and worktop heights, board and top
    thicknesses, kitchen units in 0.6 m modules, every foot on the floor, standing without tipping,
    and the triangle limit."""
    lay = layout(sheet, "background")
    facts = lay["facts"]
    parts, missing = tp.built_parts(lay, report)
    gates = {}
    if missing:
        gates["parts_built"] = tp.gate(False, "not built: " + ", ".join(missing))
    typ = sheet["type"]
    row = TYPES[typ]
    if "seat_z" in facts and "seat" in parts:
        got = parts["seat"]["hi"][2]
        lo, _, hi = row.get("seat", row.get("height"))
        tol = 0.035 if typ in ("sofa", "armchair") else 0.02  # a filled cushion stands proud of its height
        gates["seat_height"] = tp.range_gate("seat height", got, lo - 0.01, hi + tol, "mm", 1000.0)
    if "top_z" in facts and "top" in parts:
        top = parts["top"]
        got = top["hi"][2]
        rg = row["kinds"][sheet["kind"]]["height"] if "kinds" in row and typ != "bed" else row.get("height")
        if rg:
            lo, _, hi = rg
            gates["top_height"] = tp.range_gate("top height", got, lo - 0.002, hi + 0.006, "mm", 1000.0)
        if typ in ("table", "desk") and facts.get("top_t"):
            t = facts["top_t"]
            gates["top_thickness"] = tp.range_gate("top thickness", t, 0.018, 0.05, "mm", 1000.0)
    if typ == "kitchen_unit":
        w = sheet["width"]
        n = round(w / 0.6)
        gates["modules"] = tp.gate(abs(w - n * 0.6) < 1e-6, f"{n} modules of 0.6 m ({w:g} m)")
    gates["boards"] = tp.range_gate("board thickness", sheet["board"], 0.016, 0.028, "mm", 1000.0)
    gates["on_floor"] = tp.on_floor_gate(lay, report)
    gates["stable"] = tp.stable_gate(lay, report, DENSITY)
    sz = ((measure or {}).get("bbox") or {}).get("size")
    if sz and facts.get("size"):
        want = facts["size"]
        bad = [f"{a} {g:.3f} m (sheet {w:.3f} m)" for a, g, w in zip(("width", "depth", "height"), sz, want)
               if abs(g - w) > max(0.025, 0.05 * w)]
        gates["real_size"] = tp.gate(not bad, "the sheet's size" if not bad else "; ".join(bad))
    gates["triangles"] = tp.triangles_gate(report, TRIANGLES)
    return {**gates, "warnings": []}
