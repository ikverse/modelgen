"""The prop path (OBJECTS_PLAN.md, Stage 5): the things games ask for most, built whole from a sheet.

Types: sword, axe, bow, shield, staff, crate, barrel, chest, oil drum, pallet, sign, traffic cone,
hydrant, each with its real sizes. The first half of this module is shared with the furniture path
(tools/furniture.py) and the device path (paths/device.py): number cleaning, the pieces a part is
made of, the scripts written for one Blender run (bpy_lib/prop.py builds them) and the checks every
one of the three runs on what was built.

Conventions: metres, Z up, the model stands on z = 0, centred on x = 0, its front toward -Y. A
weapon stands upright on its butt with the flat of its blade or head toward -Y.
"""

import contextlib
import functools
import json
import math
import random
import re

from ..paths import SheetError

HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


# =================================================================================================
# Shared by the prop, furniture and device paths
# =================================================================================================

def rgb(hexa):
    hexa = hexa.lstrip("#")
    return [round(int(hexa[i:i + 2], 16) / 255.0, 4) for i in (0, 2, 4)]


COLOUR_NAMES = [("black", (20, 21, 23)), ("white", (240, 240, 236)), ("grey", (120, 122, 126)),
                ("silver", (196, 198, 202)), ("red", (170, 30, 30)), ("orange", (230, 110, 20)),
                ("yellow", (225, 190, 40)), ("green", (40, 110, 60)), ("blue", (35, 70, 150)),
                ("brown", (110, 70, 40)), ("tan", (190, 150, 100)), ("cream", (235, 225, 200)),
                ("pink", (220, 140, 160)), ("purple", (100, 50, 120)), ("teal", (30, 120, 120)),
                ("navy", (25, 35, 70)), ("burgundy", (100, 25, 35)), ("olive", (100, 105, 50)),
                ("dark brown", (60, 42, 30)), ("dark grey", (60, 62, 66)), ("graphite", (58, 60, 64)),
                ("sage green", (79, 107, 88))]


def colour_name(hexa):
    r, g, b = (int(hexa[i:i + 2], 16) for i in (1, 3, 5))
    return min(COLOUR_NAMES, key=lambda n: sum((a - c) ** 2 for a, c in zip((r, g, b), n[1])))[0]


def jitter(rng, lo, mid, hi, amount=0.3):
    if hi <= lo:
        return mid
    return min(hi, max(lo, mid + rng.uniform(-amount, amount) * (hi - lo) / 2))


def number(raw, key, rg, rng, assumed, unit=" m", label=None, whole=False):
    """A number from the sheet kept to its real range rg = (least, usual, most), or one chosen near
    the usual one from the seed; what was filled in or kept is said in `assumed`."""
    lo, mid, hi = (float(v) for v in rg)
    name = (label or key).replace("_", " ")
    given = raw.get(key)
    if given is None:
        value = jitter(rng, lo, mid, hi)
        value = int(round(value)) if whole else round(value, 4)
        assumed.append(f"{name} {value:g}{unit}")
        return value
    if isinstance(given, bool):
        raise SheetError(f"{key} must be a number ({lo:g} to {hi:g}{unit})")
    try:
        value = float(given)
    except (TypeError, ValueError):
        raise SheetError(f"{key} must be a number ({lo:g} to {hi:g}{unit})")
    if not math.isfinite(value):
        raise SheetError(f"{key} must be a number ({lo:g} to {hi:g}{unit})")
    if value < lo - 1e-9 or value > hi + 1e-9:
        kept = min(hi, max(lo, value))
        assumed.append(f"{name} {value:g}{unit} is outside the real range ({lo:g} to {hi:g}{unit}); kept to {kept:g}{unit}")
        value = kept
    return int(round(value)) if whole else round(value, 4)


def flag(raw, key, default):
    v = raw.get(key)
    if v is None:
        return default
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in ("true", "yes", "1", "on"):
        return True
    if s in ("false", "no", "0", "off"):
        return False
    raise SheetError(f"{key} must be true or false")


def choice(raw, key, choices, default):
    v = raw.get(key)
    if v is None or v == "":
        return default
    v = str(v).strip().lower().replace(" ", "_").replace("-", "_")
    if v not in choices:
        raise SheetError(f"{key} must be one of: {', '.join(choices)}")
    return v


def seed_of(raw):
    s = raw.get("seed", 0)
    try:
        return int(s)
    except (TypeError, ValueError):
        raise SheetError("seed must be a whole number")


def colours(raw, defaults, assumed):
    """{slot: #rrggbb}: the sheet's colours over the defaults; a colour that is not #rrggbb names its field."""
    given = raw.get("colours") or raw.get("colors") or {}
    if not isinstance(given, dict):
        raise SheetError("colours must be an object of #rrggbb colours")
    out = dict(defaults)
    for key, value in given.items():
        if key not in defaults:
            raise SheetError(f"colours.{key}: this model has no such surface (it has: {', '.join(defaults)})")
        if not isinstance(value, str) or not HEX.match(value.strip()):
            raise SheetError(f"colours.{key} must be a #rrggbb colour")
        out[key] = value.strip().lower()
    missing = [k for k in defaults if k not in given]
    if missing:
        assumed.append("colours from the style: " + ", ".join(f"{k} {out[k]}" for k in missing))
    return out


def _r(v, n=5):
    return round(float(v), n)


def _p(p):
    return [_r(v) for v in p]


# --- pieces (what bpy_lib/prop.py builds) --------------------------------------------------------

def box(size, centre, slot, r=0.0, rot=None, seg=2):
    out = {"kind": "box", "size": _p(size), "centre": _p(centre), "slot": slot, "r": _r(r), "seg": seg}
    if rot:
        out["rot"] = _p(rot)
    return out


def cyl(p0, p1, r, slot, r1=None, seg=16, r_edge=0.0):
    out = {"kind": "cyl", "p0": _p(p0), "p1": _p(p1), "r": _r(r), "slot": slot, "seg": int(seg)}
    if r1 is not None:
        out["r1"] = _r(r1)
    if r_edge:
        out["r_edge"] = _r(r_edge)
    return out


def lathe(profile, slot, base=(0, 0, 0), axis="z", seg=24):
    return {"kind": "lathe", "profile": [_p(v) for v in profile], "base": _p(base), "axis": axis, "slot": slot,
            "seg": int(seg)}


def loft(rings, slot, r=0.0):
    return {"kind": "loft", "rings": [[_p(v) for v in ring] for ring in rings], "slot": slot, "r": _r(r)}


def prism(plane, outline, a0, a1, slot, r=0.0, seg=2):
    return {"kind": "prism", "plane": plane, "outline": [_p(v) for v in outline], "a0": _r(min(a0, a1)),
            "a1": _r(max(a0, a1)), "slot": slot, "r": _r(r), "seg": seg}


def tube(points, radius, slot, sides=8):
    return {"kind": "tube", "points": [_p(v) for v in points], "radius": _r(radius), "slot": slot, "sides": int(sides)}


def ball(centre, radii, slot, seg=12, rings=6):
    if not isinstance(radii, (list, tuple)):
        radii = (radii, radii, radii)
    return {"kind": "ball", "centre": _p(centre), "radii": _p(radii), "slot": slot, "seg": seg, "rings": rings}


def kit(fn, args, ops=(), move=(0, 0, 0)):
    return {"kind": "kit", "fn": fn, "args": args, "ops": list(ops), "move": _p(move)}


def smooth(points, per=6):
    """A smooth curve through the points (centripetal Catmull-Rom), `per` points between each pair:
    a tube or a profile with no kink at the points it is given. Works in 2 or 3 dimensions."""
    pts = [tuple(float(v) for v in p) for p in points]
    if len(pts) < 3:
        return [list(p) for p in pts]
    ext = [tuple(2 * a - b for a, b in zip(pts[0], pts[1]))] + pts + [tuple(2 * a - b for a, b in zip(pts[-1], pts[-2]))]
    out = []
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        for k in range(per):
            t = k / per
            t2, t3 = t * t, t * t * t
            out.append([0.5 * (2 * b + (-a + c) * t + (2 * a - 5 * b + 4 * c - d) * t2 + (-a + 3 * b - 3 * c + d) * t3)
                        for a, b, c, d in zip(p0, p1, p2, p3)])
    out.append(list(pts[-1]))
    return [[_r(v) for v in p] for p in out]


def circle(r, n=16, c=(0.0, 0.0), start=0.0):
    return [(c[0] + r * math.cos(start + 2 * math.pi * i / n), c[1] + r * math.sin(start + 2 * math.pi * i / n))
            for i in range(n)]


def rounded_rect(w, hgt, r, c=(0.0, 0.0), seg=4):
    r = max(0.0, min(r, w / 2 - 1e-5, hgt / 2 - 1e-5))
    out = []
    for cx, cy, a0 in ((w / 2 - r, hgt / 2 - r, 0), (-w / 2 + r, hgt / 2 - r, 90), (-w / 2 + r, -hgt / 2 + r, 180),
                       (w / 2 - r, -hgt / 2 + r, 270)):
        for i in range(seg + 1):
            a = math.radians(a0 + 90 * i / seg)
            out.append((c[0] + cx + r * math.cos(a), c[1] + cy + r * math.sin(a)))
    return out


class Model:
    """The parts of one model, each a list of pieces, plus what the checks need to know (facts)."""

    def __init__(self):
        self.parts = {}
        self.joins = []
        self.facts = {}
        self.roles = {}
        self.smooth = {}  # part -> the angle in degrees under which its edges shade smooth (buttoned upholstery)
        self.tag = None    # the feature the pieces added from here on make ("castors"): tools/inventory.py
        self.notes = []    # features that are a shape inside a piece (a fuller, a cushion's crown), with their numbers

    def add(self, part, *pieces, role=None, feature=None):
        name = feature or self.tag
        if name:
            for pc in pieces:
                pc.setdefault("feature", name)
        self.parts.setdefault(part, []).extend(pieces)
        if role:
            self.roles.setdefault(role, [])
            if part not in self.roles[role]:
                self.roles[role].append(part)
        return self

    def join(self, a, b):
        if (a, b) not in self.joins and (b, a) not in self.joins:
            self.joins.append((a, b))

    @contextlib.contextmanager
    def named(self, name):
        """The pieces added inside are the feature `name` (an inner name wins over an outer one)."""
        old, self.tag = self.tag, name
        try:
            yield self
        finally:
            self.tag = old

    def note(self, name, part=None, surface=None, **numbers):
        """A feature that is a shape inside a piece, not a piece of its own, with the numbers that make it."""
        self.notes.append({"name": name, "part": part, "surface": surface, **numbers})

    def layout(self, paint):
        names = [n for n, p in self.parts.items() if p]
        joins = [(a, b) for i, a in enumerate(names) for b in names[i + 1:]]  # one object: its parts are all joined
        return {"parts": {n: {"pieces": self.parts[n]} for n in names}, "joins": joins,
                "facts": self.facts, "roles": self.roles, "paint": paint, "smooth": self.smooth,
                "features": self.notes}


def feature(name):
    """A builder helper whose pieces are one feature: @feature("castors"), or a function of the
    helper's own arguments (after the model) for a name that depends on them."""
    def deco(fn):
        @functools.wraps(fn)
        def inner(b, *args, **kwargs):
            model = getattr(b, "m", b)  # a Device carries its Model as .m
            with model.named(name(*args, **kwargs) if callable(name) else name):
                return fn(b, *args, **kwargs)
        return inner
    return deco


def _json(obj):
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=True)


PART = '''"""A part of {what}, built by the {noun} path from its sheet."""
import json

from bpy_lib import {module} as kit

PART = json.loads(r\'\'\'{spec}\'\'\')


def build():
    return kit.build_part(PART)
'''

ASSEMBLY = '''"""{what}: the parts stay where they were built; joined ones are declared attached, and what the checks
need is measured."""
import json
import os

from bpy_lib import {module} as kit

LAYOUT = json.loads(r\'\'\'{spec}\'\'\')


def assemble(parts):
    kit.assemble(parts, LAYOUT, os.path.join(os.path.dirname(__file__), "path_report.json"))
'''

MATERIALS = '''"""{what}: each surface slot filled with its material."""
import json

from bpy_lib import {module} as kit

PAINT = json.loads(r\'\'\'{spec}\'\'\')


def apply(parts):
    kit.paint(parts, PAINT)
'''


def write_scripts(lay, what, noun, module="prop"):
    """{relative path: code}: one part file per part, the assembly and the materials."""
    what = what.replace('"', "'").replace("\\", "/")
    title = what[0].upper() + what[1:]
    code = {}
    for name, p in lay["parts"].items():
        code[f"parts/{name}.py"] = PART.format(what=what, noun=noun, module=module, spec=_json({"name": name, **p}))
    code["assembly.py"] = ASSEMBLY.format(what=title, module=module,
                                          spec=_json({"joins": lay["joins"], "smooth": lay.get("smooth") or {},
                                                      "floor": bool(lay.get("floor"))}))
    code["materials.py"] = MATERIALS.format(what=title, module=module, spec=_json(lay["paint"]))
    return code


def entries(lay, noun):
    return [{"name": name, "description": f"built by the {noun} path from its sheet"} for name in lay["parts"]]


def extent(lay):
    """(lo, hi) of the pieces' own numbers, without Blender: a close estimate of the model's bounds."""
    lo, hi = [math.inf] * 3, [-math.inf] * 3

    def take(p):
        for i in range(3):
            lo[i] = min(lo[i], p[i])
            hi[i] = max(hi[i], p[i])

    for part in lay["parts"].values():
        for pc in part["pieces"]:
            k = pc["kind"]
            if k == "box":
                take([c - s / 2 for c, s in zip(pc["centre"], pc["size"])])
                take([c + s / 2 for c, s in zip(pc["centre"], pc["size"])])
            elif k == "cyl":
                r = max(pc["r"], pc.get("r1", pc["r"]))
                d = [b_ - a_ for a_, b_ in zip(pc["p0"], pc["p1"])]
                ln = math.sqrt(sum(v * v for v in d)) or 1.0
                e = [r * math.sqrt(max(0.0, 1 - (v / ln) ** 2)) for v in d]  # a disc's reach across each axis
                for q in (pc["p0"], pc["p1"]):
                    take([q[i] - e[i] for i in range(3)])
                    take([q[i] + e[i] for i in range(3)])
            elif k == "lathe":
                r = max(v[0] for v in pc["profile"])
                z0, z1 = min(v[1] for v in pc["profile"]), max(v[1] for v in pc["profile"])
                b, ax = pc["base"], pc["axis"]
                if ax.endswith("z"):
                    take([b[0] - r, b[1] - r, b[2] + (z0 if ax == "z" else -z1)])
                    take([b[0] + r, b[1] + r, b[2] + (z1 if ax == "z" else -z0)])
                elif ax.endswith("x"):
                    s = 1 if ax == "x" else -1
                    take([b[0] + s * z0, b[1] - r, b[2] - r])
                    take([b[0] + s * z1, b[1] + r, b[2] + r])
                else:
                    s = 1 if ax == "y" else -1
                    take([b[0] - r, b[1] + s * z0, b[2] - r])
                    take([b[0] + r, b[1] + s * z1, b[2] + r])
            elif k == "loft":
                for ring in pc["rings"]:
                    for q in ring:
                        take(q)
            elif k == "prism":
                au, av, aw = {"yz": (1, 2, 0), "xz": (0, 2, 1), "xy": (0, 1, 2)}[pc["plane"]]
                for u, v in pc["outline"]:
                    for w in (pc["a0"], pc["a1"]):
                        q = [0.0, 0.0, 0.0]
                        q[au], q[av], q[aw] = u, v, w
                        take(q)
            elif k == "tube":
                r, pts = pc["radius"], pc["points"]
                for i, q in enumerate(pts):
                    e = [r, r, r]
                    if i in (0, len(pts) - 1) and len(pts) > 1:  # an end is a flat disc across the tube
                        o = pts[1] if i == 0 else pts[-2]
                        d = [b_ - a_ for a_, b_ in zip(q, o)]
                        ln = math.sqrt(sum(v * v for v in d)) or 1.0
                        e = [r * math.sqrt(max(0.0, 1 - (v / ln) ** 2)) for v in d]
                    take([q[k] - e[k] for k in range(3)])
                    take([q[k] + e[k] for k in range(3)])
            elif k == "ball":
                take([c - r for c, r in zip(pc["centre"], pc["radii"])])
                take([c + r for c, r in zip(pc["centre"], pc["radii"])])
            elif k == "soft":
                half = [s / 2 for s in pc["size"]]
                low = pc["centre"][2] - half[2]
                drape = pc.get("drape") or {}
                if drape.get("x") is not None:  # the cover hangs down past this edge: narrower, and lower
                    low -= half[0] - drape["x"]
                    half[0] = drape["x"] + pc["size"][2]
                take([pc["centre"][0] - half[0], pc["centre"][1] - half[1], low])
                take([c + s for c, s in zip(pc["centre"], half)])
            elif k == "kit" and pc.get("bounds"):
                take(pc["bounds"][0])
                take(pc["bounds"][1])
    return lo, hi


# --- checks shared by the three paths ------------------------------------------------------------

def gate(ok, detail):
    return {"pass": bool(ok), "detail": detail}


def built_parts(lay, report):
    parts = (report or {}).get("parts") or {}
    missing = [n for n in lay["parts"] if n not in parts]
    return parts, missing


def on_floor_gate(lay, report, role="foot", tol=0.002):
    """Every part with the given role stands on the floor, and nothing is below it."""
    parts, _ = built_parts(lay, report)
    feet = lay["roles"].get(role) or []
    bad = []
    for n in feet:
        p = parts.get(n)
        if p is None:
            bad.append(f"{n} was not built")
        elif abs(p["lo"][2]) > tol:
            bad.append(f"{n}'s lowest point is at {p['lo'][2] * 1000:.1f} mm")
    low = [n for n, p in parts.items() if p["lo"][2] < -tol]
    bad += [f"{n} goes {-parts[n]['lo'][2] * 1000:.1f} mm below the floor" for n in low]
    what = "every foot stands on the floor" if role == "foot" else f"every {role} part stands on the floor"
    return gate(not bad, what if not bad else "; ".join(bad[:6]))


def mass_centre(report, density):
    """The centre of mass from each part's volume and centroid, density {part: kg/m3} (default 600)."""
    parts = (report or {}).get("parts") or {}
    total, c = 0.0, [0.0, 0.0, 0.0]
    for n, p in parts.items():
        w = p.get("volume", 0.0) * density.get(n, density.get("*", 600.0))
        total += w
        for i in range(3):
            c[i] += w * p["centroid"][i]
    if total <= 0:
        return None, 0.0
    return [v / total for v in c], total


def stable_gate(lay, report, density, margin=0.01):
    """The centre of mass stands over the feet: inside the box round what touches the floor."""
    parts, _ = built_parts(lay, report)
    feet = [parts[n] for n in lay["roles"].get("foot") or [] if n in parts]
    if not feet:
        feet = [p for p in parts.values() if abs(p["lo"][2]) < 0.002]
    if not feet:
        return gate(False, "nothing stands on the floor")
    com, mass = mass_centre(report, density)
    if com is None:
        return gate(False, "no volume measured")
    x0, x1 = min(p["lo"][0] for p in feet) + margin, max(p["hi"][0] for p in feet) - margin
    y0, y1 = min(p["lo"][1] for p in feet) + margin, max(p["hi"][1] for p in feet) - margin
    ok = x0 <= com[0] <= x1 and y0 <= com[1] <= y1
    return gate(ok, f"centre of mass at ({com[0]:.3f}, {com[1]:.3f}) m, {com[2]:.2f} m up, over feet spanning "
                    f"x {x0:.2f} to {x1:.2f} and y {y0:.2f} to {y1:.2f} m (about {mass:.1f} kg)")


def triangles_gate(report, budget):
    parts = (report or {}).get("parts") or {}
    tris = sum(int(p.get("triangles") or 0) for p in parts.values())
    return gate(tris <= budget, f"{tris} triangles (the limit is {budget})")


def range_gate(name, value, lo, hi, unit="m", scale=1.0):
    fmt = (lambda v: f"{v * scale:.0f}") if scale != 1.0 else (lambda v: f"{v:.3f}")
    return gate(lo - 1e-4 <= value <= hi + 1e-4, f"{name} {fmt(value)} {unit} (real {fmt(lo)} to {fmt(hi)} {unit})")


def mirrored_gate(report, names, tol=0.003):
    """The model is the same on both sides of x = 0 (the listed parts, or the whole model)."""
    parts = (report or {}).get("parts") or {}
    pick = [parts[n] for n in names if n in parts] if names else list(parts.values())
    if not pick:
        return gate(False, "nothing measured")
    lo = min(p["lo"][0] for p in pick)
    hi = max(p["hi"][0] for p in pick)
    return gate(abs(lo + hi) <= tol, f"{lo:.3f} to {hi:.3f} m across x" + ("" if abs(lo + hi) <= tol else ": not mirrored"))


# =================================================================================================
# The prop path
# =================================================================================================

TRIANGLES = 5000

STEEL, IRON, WOOD, LEATHER, BRASS = 7850.0, 7200.0, 650.0, 900.0, 8500.0

# Real sizes, metres: (least, usual, most). Sources: museum and maker measurements of reproduction
# swords (arming sword 0.91 m with a 0.74 m blade and a 0.2 m guard), axe and bow makers' tables,
# EPAL pallet drawings, the 55 US gallon drum standard, road-equipment catalogues.
TYPES = {
    "sword": {
        "kinds": {
            "arming": {"length": (0.85, 0.91, 0.98), "blade": (0.70, 0.74, 0.80), "blade_width": (0.045, 0.05, 0.056),
                       "guard": (0.17, 0.20, 0.24), "grip": (0.09, 0.10, 0.12), "pommel": (0.040, 0.046, 0.055),
                       "balance": (0.08, 0.12, 0.15)},
            "longsword": {"length": (1.10, 1.20, 1.30), "blade": (0.85, 0.92, 1.00), "blade_width": (0.045, 0.05, 0.056),
                          "guard": (0.22, 0.26, 0.30), "grip": (0.20, 0.24, 0.28), "pommel": (0.045, 0.052, 0.06),
                          "balance": (0.08, 0.11, 0.15)},
            "short": {"length": (0.62, 0.70, 0.78), "blade": (0.48, 0.55, 0.62), "blade_width": (0.05, 0.055, 0.065),
                      "guard": (0.10, 0.13, 0.16), "grip": (0.085, 0.095, 0.11), "pommel": (0.045, 0.055, 0.065),
                      "balance": (0.06, 0.09, 0.12)},
        },
        "colours": {"blade": "#b9bec4", "guard": "#8a8f96", "grip": "#3b2416", "pommel": "#8a8f96"},
    },
    "axe": {
        "kinds": {
            "hatchet": {"length": (0.33, 0.38, 0.45), "head": (0.13, 0.15, 0.17), "bit": (0.08, 0.095, 0.11)},
            "felling": {"length": (0.70, 0.80, 0.91), "head": (0.17, 0.19, 0.21), "bit": (0.10, 0.11, 0.125)},
            "bearded": {"length": (0.55, 0.70, 0.85), "head": (0.15, 0.17, 0.20), "bit": (0.15, 0.18, 0.22)},
            "double": {"length": (0.70, 0.85, 0.95), "head": (0.26, 0.30, 0.34), "bit": (0.13, 0.15, 0.18)},
        },
        "colours": {"head": "#7e848b", "haft": "#a8743f", "wrap": "#3b2416"},
    },
    "bow": {
        "kinds": {
            "longbow": {"length": (1.65, 1.80, 1.95), "brace": (0.15, 0.17, 0.19), "limb_width": (0.025, 0.03, 0.035)},
            "recurve": {"length": (1.45, 1.60, 1.72), "brace": (0.19, 0.21, 0.23), "limb_width": (0.03, 0.038, 0.045)},
        },
        "colours": {"limb": "#8a5a30", "grip": "#2e1c12", "string": "#d9d2c0"},
    },
    "shield": {
        "kinds": {
            "round": {"diameter": (0.60, 0.80, 0.91), "thickness": (0.007, 0.009, 0.012), "boss": (0.12, 0.14, 0.16)},
            "heater": {"height": (0.60, 0.68, 0.76), "width": (0.45, 0.50, 0.56), "thickness": (0.01, 0.012, 0.015)},
            "kite": {"height": (0.95, 1.05, 1.20), "width": (0.48, 0.55, 0.62), "thickness": (0.01, 0.012, 0.015)},
            "buckler": {"diameter": (0.25, 0.32, 0.40), "thickness": (0.002, 0.0025, 0.003), "boss": (0.10, 0.12, 0.14)},
        },
        "colours": {"face": "#8c2a22", "rim": "#5d6066", "boss": "#7e848b", "back": "#6b4a2f"},
    },
    "staff": {
        "kinds": {
            "quarterstaff": {"length": (1.70, 1.85, 2.10), "diameter": (0.026, 0.03, 0.035)},
            "wizard": {"length": (1.50, 1.70, 1.90), "diameter": (0.028, 0.034, 0.042)},
        },
        "colours": {"shaft": "#6e4a2c", "metal": "#8a8f96", "orb": "#5fb4e8"},
    },
    "crate": {
        "kinds": {
            "slatted": {"width": (0.40, 0.60, 1.20), "depth": (0.30, 0.40, 0.80), "height": (0.25, 0.40, 0.80)},
            "closed": {"width": (0.40, 0.60, 1.20), "depth": (0.30, 0.40, 0.80), "height": (0.30, 0.45, 0.80)},
        },
        "colours": {"wood": "#b78b57", "metal": "#5d6066"},
    },
    "barrel": {
        "kinds": {
            "wine": {"height": (0.85, 0.95, 1.00), "head": (0.53, 0.56, 0.60), "bilge": (0.64, 0.68, 0.72)},
            "keg": {"height": (0.45, 0.52, 0.60), "head": (0.30, 0.34, 0.38), "bilge": (0.38, 0.42, 0.46)},
        },
        "colours": {"wood": "#8a5a32", "hoop": "#3c3d40"},
    },
    "chest": {
        "kinds": {
            "treasure": {"width": (0.60, 0.85, 1.00), "depth": (0.40, 0.48, 0.60), "height": (0.40, 0.50, 0.62)},
            "flat": {"width": (0.60, 0.90, 1.20), "depth": (0.40, 0.50, 0.60), "height": (0.35, 0.45, 0.55)},
        },
        "colours": {"wood": "#7a4e2b", "metal": "#4a4c50", "trim": "#b08a3c"},
    },
    "oil_drum": {
        "kinds": {
            "200_litre": {"diameter": (0.571, 0.585, 0.597), "height": (0.851, 0.88, 0.889)},
            "steel_drum_small": {"diameter": (0.36, 0.40, 0.45), "height": (0.55, 0.60, 0.70)},
        },
        "colours": {"paint": "#1f4f9a", "top": "#1f4f9a", "metal": "#8a8f96"},
    },
    "pallet": {
        "kinds": {
            "euro": {"width": (1.2, 1.2, 1.2), "depth": (0.8, 0.8, 0.8), "height": (0.144, 0.144, 0.144)},
            "stringer": {"width": (1.219, 1.219, 1.219), "depth": (1.016, 1.016, 1.016), "height": (0.13, 0.14, 0.152)},
        },
        "colours": {"wood": "#c9a46e", "block": "#b8915a"},
    },
    "sign": {
        "kinds": {
            "road": {"height": (2.20, 2.60, 3.00), "panel": (0.60, 0.75, 0.90), "post": (0.06, 0.076, 0.09)},
            "signpost": {"height": (1.80, 2.10, 2.40), "panel": (0.45, 0.60, 0.75), "post": (0.08, 0.10, 0.12)},
            "hanging": {"height": (2.40, 2.70, 3.00), "panel": (0.50, 0.60, 0.80), "post": (0.04, 0.05, 0.06)},
        },
        "shapes": ("circle", "triangle", "square", "diamond", "octagon"),
        "colours": {"face": "#f2f2ee", "border": "#c4161c", "post": "#8a8f96", "wood": "#8a5a32"},
    },
    "traffic_cone": {
        "kinds": {
            "small": {"height": (0.45, 0.45, 0.50), "base": (0.27, 0.28, 0.30)},
            "standard": {"height": (0.70, 0.71, 0.75), "base": (0.36, 0.38, 0.40)},
            "tall": {"height": (0.90, 0.91, 1.00), "base": (0.38, 0.40, 0.42)},
        },
        "colours": {"body": "#ff5a14", "band": "#f2f2f2", "base": "#1a1a1a"},
    },
    "hydrant": {
        "kinds": {
            "pillar": {"height": (0.65, 0.78, 0.90), "barrel": (0.16, 0.19, 0.22)},
            "low": {"height": (0.50, 0.58, 0.65), "barrel": (0.15, 0.17, 0.20)},
        },
        "colours": {"body": "#c4161c", "cap": "#e8e6e0", "metal": "#5d6066"},
    },
}

STYLES = ("realistic", "stylised")
UNIT_MM = {"blade_width", "thickness", "diameter", "post", "limb_width"}

WORDS = {"sword": r"swords?|longswords?|broadswords?|gladius|sabres?|sabers?",
         "axe": r"axes?|hatchets?|battle ?axes?|tomahawks?",
         "bow": r"(long|recurve|short)?bows?(?! ?ties?)",
         "shield": r"shields?|bucklers?",
         "staff": r"staffs?|staves|quarterstaffs?",
         "crate": r"crates?|wooden box(es)?",
         "barrel": r"barrels?|kegs?|casks?",
         "chest": r"(treasure )?chests?(?! of drawers)",
         "oil_drum": r"(oil|fuel|steel|metal) drums?|drums? of oil",
         "pallet": r"pallets?",
         "sign": r"signs?|sign ?posts?|signboards?",
         "traffic_cone": r"(traffic|road|safety|construction) cones?",
         "hydrant": r"(fire )?hydrants?"}
KIND_WORDS = {"longsword": "longsword", "long sword": "longsword", "broadsword": "arming", "gladius": "short",
              "short sword": "short", "hatchet": "hatchet", "tomahawk": "hatchet", "bearded": "bearded",
              "viking": "bearded", "double": "double", "battle axe": "double", "felling": "felling",
              "longbow": "longbow", "recurve": "recurve", "buckler": "buckler", "kite": "kite", "heater": "heater",
              "round shield": "round", "wizard": "wizard", "magic": "wizard", "keg": "keg", "cask": "wine",
              "euro": "euro", "road": "road", "stop": "road", "warning": "road", "signpost": "signpost",
              "direction": "signpost", "shop": "hanging", "pub": "hanging", "tavern": "hanging", "inn": "hanging",
              "slatted": "slatted", "small": None}


def type_of(text):
    """The prop type the words name, or None."""
    text = str(text or "").lower().replace("_", " ")
    best, where = None, -1
    for kind, rx in WORDS.items():
        for m in re.finditer(rf"\b({rx})\b", text):
            if m.start() > where:
                best, where = kind, m.start()
    if text.strip().replace(" ", "_") in TYPES:
        return text.strip().replace(" ", "_")
    return best


def clean(raw):
    """(sheet, assumed): the sheet checked against the type's real ranges and filled in."""
    if not isinstance(raw, dict):
        raise SheetError("the sheet must be an object")
    assumed = []
    kind_raw = str(raw.get("type") or "").strip().lower().replace(" ", "_").replace("-", "_")
    typ = kind_raw if kind_raw in TYPES else type_of(kind_raw)
    if typ is None:
        raise SheetError("type must be one of: " + ", ".join(TYPES))
    row = TYPES[typ]
    kinds = list(row["kinds"])
    sub = raw.get("kind")
    if sub is None:
        found = [v for w, v in KIND_WORDS.items() if v in kinds and w in kind_raw.replace("_", " ")]
        sub = found[0] if found else kinds[0]
        assumed.append(f"kind {sub}")
    sub = choice({"kind": sub}, "kind", kinds, kinds[0])
    seed = seed_of(raw)
    rng = random.Random(f"{typ}-{sub}-{seed}")
    sheet = {"type": typ, "kind": sub, "seed": seed, "style": choice(raw, "style", STYLES, "realistic")}
    for key, rg in row["kinds"][sub].items():
        if key == "balance":
            continue
        sheet[key] = number(raw, key, rg, rng, assumed)
    if typ == "sword":
        if sheet["blade"] + sheet["grip"] + 0.02 > sheet["length"] + 0.06:
            sheet["blade"] = round(sheet["length"] - sheet["grip"] - 0.05, 4)
            assumed.append(f"blade shortened to {sheet['blade']:g} m to fit the length")
        sheet["fuller"] = flag(raw, "fuller", True)
    if typ == "sign":
        sheet["shape"] = choice(raw, "shape", row["shapes"], rng.choice(row["shapes"][:3]))
        sheet["arms"] = number(raw, "arms", (1, 2, 3), rng, assumed, unit="", whole=True) if sub == "signpost" else 0
    if typ == "crate":
        sheet["lid"] = flag(raw, "lid", sub == "closed")
    if typ == "chest":
        sheet["bands"] = number(raw, "bands", (2, 3, 4), rng, assumed, unit="", whole=True)
    if typ == "staff" and sub == "wizard":
        sheet["orb"] = flag(raw, "orb", True)
    if typ == "bow":
        sheet["strung"] = flag(raw, "strung", True)
    sheet["colours"] = colours(raw, row["colours"], assumed)
    return sheet, assumed


# --- the layouts ---------------------------------------------------------------------------------

def _st(sheet):
    return 1.0 if sheet["style"] == "realistic" else 1.35  # stylised props are chunkier


FULLER_WEB = 0.33  # the steel left at the bottom of a fuller, as a share of the blade's thickness there: a
# third, as on a real blade (at 0.62 the groove was about 1 mm deep and did not show)


def _blade_ring(z, half_w, half_t, fuller):
    """A blade's section at height z: a flattened diamond (lens) from edge to edge, with a fuller (a
    shallow groove) down both flats when `fuller` is its half-width. Twelve points always, so the
    loft through the sections cannot tear."""
    if fuller:
        f = fuller
        pts = [(half_w, 0.0), (f * 1.6, -half_t * 0.92), (f, -half_t * 0.92), (0.0, -half_t * FULLER_WEB),
               (-f, -half_t * 0.92), (-f * 1.6, -half_t * 0.92), (-half_w, 0.0),
               (-f * 1.6, half_t * 0.92), (-f, half_t * 0.92), (0.0, half_t * FULLER_WEB), (f, half_t * 0.92),
               (f * 1.6, half_t * 0.92)]
    else:
        pts = [(half_w, 0.0), (half_w * 0.55, -half_t * 0.9), (half_w * 0.2, -half_t), (0.0, -half_t),
               (-half_w * 0.2, -half_t), (-half_w * 0.55, -half_t * 0.9), (-half_w, 0.0),
               (-half_w * 0.55, half_t * 0.9), (-half_w * 0.2, half_t), (0.0, half_t),
               (half_w * 0.2, half_t), (half_w * 0.55, half_t * 0.9)]
    return [(x, y, z) for x, y in pts]


def _sword(b, s):
    st = _st(s)
    L, blade, grip = s["length"], s["blade"], s["grip"]
    half = s["blade_width"] / 2 * st
    thick = (0.0065 if s["kind"] != "short" else 0.007) * st
    guard_t = 0.013 * st
    pr = s["pommel"] / 2 * st
    z_grip0 = 2 * pr - 0.004
    lo_g, _, hi_g = TYPES["sword"]["kinds"][s["kind"]]["grip"]
    grip = min(hi_g, max(lo_g, L - blade - guard_t - z_grip0))  # the overall length is the sheet's
    z_grip1 = z_grip0 + grip
    z_guard1 = z_grip1 + guard_t
    z_tip = z_guard1 + blade
    # the blade: profile tapering to the point (distal taper in thickness too)
    rings = []
    steps = [0.0, 0.03, 0.15, 0.35, 0.55, 0.72, 0.84, 0.92, 0.97, 1.0]
    fuller_end = 0.55 if s["kind"] != "short" else 0.4
    for t in steps:
        if s["kind"] == "short":  # leaf-shaped Roman pattern: a long point after parallel edges
            w = half * (1.0 if t < 0.72 else max(0.02, (1 - t) / 0.28))
        else:
            w = half * (1.0 - 0.45 * t) if t < 0.84 else half * 0.62 * max(0.02, (1 - t) / 0.16)
        w = max(w, 0.0006)
        tk = max(0.0008, thick / 2 * (1 - 0.6 * t))
        z = z_guard1 + t * blade - (0.004 if t == 0 else 0)
        f = half * 0.22 if (s["fuller"] and t < fuller_end) else 0.0
        rings.append(_blade_ring(z, w, tk, f))
    b.add("blade", loft(rings, "blade"), role="steel", feature="blade")
    if s["fuller"]:
        b.note("fuller", part="blade", surface="blade", width=_r(2 * half * 0.22),
               depth=_r(thick / 2 * 0.92 * (1 - FULLER_WEB)), length=_r(fuller_end * blade), share_of_blade=fuller_end,
               faces=2)
    # the tang hidden inside grip and pommel holds it together as one sword
    b.add("blade", box((0.012, 0.0045, z_guard1 - z_grip0 + 0.006), (0, 0, (z_guard1 + z_grip0) / 2), "blade"),
          feature="tang (hidden in the grip)")
    # the cross guard: square bar, slightly thicker at the ends, drooping a little
    gw = s["guard"] / 2 * st
    ends = 0.012 * st
    g_rings = []
    for x in (-gw, -gw + ends, -0.02, 0.02, gw - ends, gw):
        droop = 0.006 * (abs(x) / gw) ** 2 * st
        t = 0.006 * st if abs(x) < gw - ends else 0.0075 * st
        zc = z_grip1 + guard_t / 2 - droop
        g_rings.append([(x, -t, zc - guard_t / 2), (x, t, zc - guard_t / 2), (x, t, zc + guard_t / 2),
                        (x, -t, zc + guard_t / 2)])
    b.add("guard", loft(g_rings, "guard", r=0.0025), role="steel", feature="crossguard")
    # the grip: an oval swell wrapped in leather, ferrules at both ends
    g = []
    for t in (0.0, 0.08, 0.3, 0.5, 0.7, 0.92, 1.0):
        r = (0.0125 + 0.002 * math.sin(math.pi * t)) * st
        z = z_grip0 + t * grip
        g.append([(r * math.cos(a), r * 0.78 * math.sin(a), z) for a in (2 * math.pi * i / 12 for i in range(12))])
    b.add("grip", loft(g, "grip"), role="wood", feature="grip")
    for z in (z_grip0 + 0.004, z_grip1 - 0.004):
        b.add("grip", cyl((0, 0, z - 0.005), (0, 0, z + 0.005), 0.0142 * st, "guard", seg=14), feature="grip ferrules")
    # the pommel: a wheel pommel, its axis along y, sized so the sword balances where real ones do
    pt = s["pommel"] * 0.55 * st
    prof = [(0.0, -pt / 2), (pr * 0.72, -pt / 2), (pr, -pt / 4), (pr, pt / 4), (pr * 0.72, pt / 2), (0.0, pt / 2)]
    b.add("pommel", lathe(prof, "pommel", base=(0, 0, pr), axis="y", seg=24), role="foot", feature="wheel pommel")
    for n in ("guard", "grip", "pommel"):
        b.join("blade", n)
    b.join("grip", "guard")
    b.join("grip", "pommel")
    b.facts.update({"guard_z": z_grip1 + guard_t / 2, "length": z_tip, "blade": z_tip - z_guard1,
                    "guard": 2 * gw, "balance": TYPES["sword"]["kinds"][s["kind"]]["balance"]})
    b.facts["density"] = {"blade": STEEL, "guard": STEEL, "pommel": STEEL, "grip": WOOD}


def _axe(b, s):
    st = _st(s)
    L, head, bit = s["length"], s["head"] * st, s["bit"] * st
    kind = s["kind"]
    r_haft = (0.016 if kind == "hatchet" else 0.019) * st
    top = L
    eye_h = max(0.05, bit * 0.55) if kind != "double" else bit * 0.6
    eye_z0 = top - eye_h - 0.008
    # the haft: an oval section, swelling to a knob at the butt, rising through the eye
    rings = []
    for t, sw in ((0.0, 1.25), (0.03, 1.32), (0.09, 1.0), (0.4, 0.95), (0.75, 1.0), (0.97, 1.05), (1.0, 1.0)):
        z = t * (top - 0.004)
        rx, ry = r_haft * sw * 1.2, r_haft * sw * 0.8
        rings.append([(rx * math.cos(a), ry * math.sin(a), z) for a in (2 * math.pi * i / 12 for i in range(12))])
    b.add("haft", loft(rings, "haft"), role="foot")
    if kind != "hatchet":
        b.add("haft", cyl((0, 0, 0.06), (0, 0, 0.16 * L), r_haft * 1.12, "wrap", seg=12))
    # the head, side profile in x-z: an eye round the haft, the cheek narrowing, then the bit flaring to its edge
    eye_w = r_haft * 2.6
    poll = r_haft * 1.6
    half_t = r_haft * 1.35

    def bit_side(sign, reach, flare, beard):
        secs = []
        xs = [eye_w / 2, eye_w / 2 + 0.25 * reach, eye_w / 2 + 0.55 * reach, eye_w / 2 + 0.85 * reach,
              eye_w / 2 + reach]
        for i, x in enumerate(xs):
            t = i / (len(xs) - 1)
            hgt = eye_h * (1 - t) * 0.95 + flare * t ** 1.6 + eye_h * 0.05
            zc = eye_z0 + eye_h / 2 - beard * t ** 2
            th = max(0.0007, half_t * (1 - t) ** 1.2)
            secs.append([(sign * x, -th, zc - hgt / 2), (sign * x, th, zc - hgt / 2), (sign * x, th, zc + hgt / 2),
                         (sign * x, -th, zc + hgt / 2)])
        return secs if sign > 0 else secs

    reach = (head - eye_w) / 2 if kind == "double" else head - eye_w - poll
    beard = bit * 0.35 if kind == "bearded" else 0.0
    b.add("head", box((eye_w + 2 * 0.004, half_t * 2, eye_h), (0, 0, eye_z0 + eye_h / 2), "head", r=0.003), role="steel")
    b.add("head", loft(bit_side(1, reach, bit, beard), "head", r=0.0008))
    if kind == "double":
        b.add("head", loft(list(reversed(bit_side(-1, reach, bit, 0.0))), "head", r=0.0008))
    else:
        b.add("head", box((poll, half_t * 1.9, eye_h * 0.9), (-eye_w / 2 - poll / 2 + 0.002, 0, eye_z0 + eye_h / 2), "head",
                          r=0.004))
    b.join("haft", "head")
    b.facts.update({"length": L, "head": head})
    b.facts["density"] = {"haft": WOOD, "head": STEEL}


def _bow(b, s):
    """A bow standing on its lower tip, its limbs in the x-z plane: the back toward -x, the string (when
    strung) straight from tip to tip at the brace height toward +x."""
    L, brace = s["length"], s["brace"]
    w = s["limb_width"]
    rec = s["kind"] == "recurve"
    half = L / 2
    zc = half - 0.01
    grip_h = 0.1
    n = 10

    def bend(t):
        if not rec:
            return brace * t ** 1.6
        curl = 0.06 * min(1.0, max(0.0, (t - 0.7) / 0.3)) ** 2
        return (brace + 0.06) * t ** 1.6 - curl

    def limb(sign):
        rings = []
        for i in range(n + 1):
            t = i / n
            z = zc + sign * (grip_h / 2 + t * (half - grip_h / 2 - 0.01))
            x = bend(t)
            wid = w * (1 - 0.6 * t) / 2
            th = (0.018 if not rec else 0.012) * (1 - 0.55 * t) / 2 + 0.002
            rings.append([(x - th, -wid, z), (x - th * 0.4, -wid * 1.05, z), (x + th, -wid * 0.7, z),
                          (x + th, wid * 0.7, z), (x - th * 0.4, wid * 1.05, z), (x - th, wid, z)])
        return rings if sign > 0 else list(reversed(rings))

    b.add("bow", loft(limb(1), "limb"), loft(limb(-1), "limb"), role="foot")
    b.add("bow", box((0.034, w * 1.05, grip_h + 0.012), (-0.002, 0, zc), "grip", r=0.009))
    tip_x = bend(1.0)
    tip_top, tip_bot = zc + half - 0.01, zc - half + 0.01
    if s["strung"]:
        b.add("bow", cyl((tip_x, 0, tip_bot + 0.012), (tip_x, 0, tip_top - 0.012), 0.0016, "string", seg=6))
    b.facts.update({"length": tip_top - tip_bot})
    b.facts["density"] = {"bow": WOOD}


def _shield(b, s):
    kind = s["kind"]
    t = s["thickness"]
    if kind in ("round", "buckler"):
        r = s["diameter"] / 2
        dome = r * (0.04 if kind == "round" else 0.12)
        prof = [(0.0, -t / 2 + dome), (r * 0.5, -t / 2 + dome * 0.7), (r, -t / 2), (r, t / 2),
                (r * 0.5, t / 2 + dome * 0.7), (0.0, t / 2 + dome)]
        b.add("shield", lathe(prof, "face" if kind == "round" else "boss", base=(0, 0, r + 0.004), axis="-y", seg=40),
              role="foot")
        rim = [(r - 0.004, -t / 2 - 0.004), (r + 0.004, -t / 2 - 0.003), (r + 0.004, t / 2 + 0.003),
               (r - 0.004, t / 2 + 0.004)]
        b.add("shield", {"kind": "lathe", "profile": [_p(v) for v in rim], "base": [0, 0, r + 0.004], "axis": "-y",
                         "slot": "rim", "seg": 40, "ring": True})
        boss_r = s["boss"] / 2
        bp = [(0.0, 0.0), (boss_r, 0.0), (boss_r, 0.006), (boss_r * 0.8, 0.012)]
        bp += [(boss_r * 0.8 * math.cos(a), 0.012 + boss_r * 0.65 * math.sin(a)) for a in (0.4, 0.8, 1.2, 1.5708)]
        b.add("shield", lathe(bp, "boss", base=(0, -t / 2 - dome + 0.001, r + 0.004), axis="-y", seg=28))
        b.add("shield", box((0.14, 0.03, 0.026), (0, t / 2 - dome + 0.012, r + 0.004), "back", r=0.006))
        b.facts.update({"size": [2 * r + 0.008, None, 2 * r + 0.008]})
    else:
        W, H = s["width"], s["height"]
        pts = []
        top = H
        sh = 0.25 if kind == "heater" else 0.18  # where the sides start to curve in to the point
        for i in range(9):
            a = i / 8
            pts.append((W / 2 * (1 - a ** 1.8) if a < 1 else 0.0, top - H * sh - (H * (1 - sh)) * a))
        outline = [(-W / 2, top), (W / 2, top)] + [(W / 2, top - H * sh)] + pts[1:] + \
                  [(-x, z) for x, z in reversed(pts[1:-1])] + [(-W / 2, top - H * sh)]
        outline = [(x, z + 0.007) for x, z in outline]
        b.add("shield", prism("xz", outline, -t / 2, t / 2, "face", r=0.003), role="foot")
        ring = outline + [outline[0]]
        b.add("shield", tube([(x, -t / 2 - 0.001, z) for x, z in ring], 0.006, "rim", sides=6))
        b.add("shield", box((0.03, 0.03, 0.14), (0, t / 2 + 0.012, H * 0.55), "back", r=0.006))
        b.facts.update({"size": [W + 0.012, None, H + 0.013]})
    b.facts["density"] = {"shield": WOOD}


def _staff(b, s):
    L, d = s["length"], s["diameter"]
    rng = random.Random(f"staff-{s['seed']}")
    if s["kind"] == "quarterstaff":
        prof = [(d / 2 * 0.92, 0.0), (d / 2, 0.06), (d / 2 * 1.04, L / 2), (d / 2, L - 0.06), (d / 2 * 0.92, L)]
        b.add("staff", lathe(prof, "shaft", seg=14), role="foot")
        for z0, z1 in ((0.0, 0.07), (L - 0.07, L)):
            b.add("staff", cyl((0, 0, z0), (0, 0, z1), d / 2 + 0.0015, "metal", seg=14, r_edge=0.001))
        b.facts["length"] = L
    else:
        shaft_top = L - 0.22
        pts = [(0.0, 0.0, 0.0)]
        for i in range(1, 9):
            z = shaft_top * i / 8
            pts.append((rng.uniform(-0.004, 0.004), rng.uniform(-0.004, 0.004), z))
        # gnarled crook: the top splits into a curl that cradles the orb
        cr = 0.07
        for i in range(1, 9):
            a = math.pi * 1.35 * i / 8
            pts.append((cr * math.sin(a) * 0.9, 0.0, shaft_top + cr * (1 - math.cos(a)) * 1.3))
        b.add("staff", tube(pts[:9], d / 2, "shaft", sides=10), role="foot")
        b.add("staff", tube([(x, y, z) for x, y, z in pts[8:]], d / 2 * 0.8, "shaft", sides=10))
        b.add("staff", cyl((0, 0, 0.0), (0, 0, 0.05), d / 2 + 0.002, "metal", seg=12))
        if s["orb"]:
            b.add("staff", ball((cr * 0.45, 0, shaft_top + cr * 1.25), 0.042, "orb", seg=16, rings=10))
        top = max(p[2] for p in pts) + d / 2
        b.facts["length"] = max(top, shaft_top + cr * 1.25 + 0.042)
    b.facts["density"] = {"staff": WOOD}


def _crate(b, s):
    W, D, H = s["width"], s["depth"], s["height"]
    t, frame = 0.015, 0.07
    rng = random.Random(f"crate-{s['seed']}")
    # corner posts and the frame round every face, then slats or planks between
    for sx in (-1, 1):
        for sy in (-1, 1):
            b.add("crate", box((frame * 0.5, frame * 0.5, H), (sx * (W / 2 - frame * 0.25), sy * (D / 2 - frame * 0.25), H / 2),
                               "wood", r=0.002), role="foot")
    for z in (frame / 2, H - frame / 2):
        for sy in (-1, 1):
            b.add("crate", box((W, t, frame), (0, sy * (D / 2 - t / 2), z), "wood", r=0.002))
        for sx in (-1, 1):
            b.add("crate", box((t, D - 2 * t, frame), (sx * (W / 2 - t / 2), 0, z), "wood", r=0.002))
    inner = H - 2 * frame
    if s["kind"] == "slatted":
        n = max(1, int(inner / 0.11))
        gap = (inner - n * 0.07) / (n + 1)
        for i in range(n):
            z = frame + gap * (i + 1) + 0.07 * i + 0.035
            for sy in (-1, 1):
                b.add("crate", box((W - 2 * frame * 0.5, t, 0.07), (0, sy * (D / 2 - t / 2), z), "wood", r=0.002))
            for sx in (-1, 1):
                b.add("crate", box((t, D - 2 * frame * 0.5, 0.07), (sx * (W / 2 - t / 2), 0, z), "wood", r=0.002))
    else:
        for sy in (-1, 1):
            b.add("crate", box((W - frame, t * 0.9, inner + 0.004), (0, sy * (D / 2 - t * 0.55), H / 2), "wood"))
        for sx in (-1, 1):
            b.add("crate", box((t * 0.9, D - frame, inner + 0.004), (sx * (W / 2 - t * 0.55), 0, H / 2), "wood"))
        # a diagonal brace on the long faces
        ang = math.degrees(math.atan2(inner, W - frame))
        ln = math.hypot(inner, W - frame) - 0.02
        for sy in (-1, 1):
            b.add("crate", box((ln, t, 0.06), (0, sy * (D / 2 + t / 2 - 0.001), H / 2), "wood", r=0.002, rot=(0, -ang * sy, 0)))
    if s["lid"]:
        boards = max(2, int(W / 0.14))
        bw = W / boards
        for i in range(boards):
            b.add("crate", box((bw - 0.004, D, t), (-W / 2 + bw * (i + 0.5), 0, H + t / 2), "wood", r=0.002))
    b.add("crate", box((W - frame * 0.5, D - frame * 0.5, t), (0, 0, t / 2 + 0.001), "wood"))
    b.facts["size"] = [W, D + (2 * t if s["kind"] == "closed" else 0), H + (t if s["lid"] else 0)]
    b.facts["density"] = {"crate": WOOD}
    _ = rng


def _barrel(b, s):
    H, head, bilge = s["height"], s["head"] / 2, s["bilge"] / 2
    stave = 0.022 if s["kind"] == "wine" else 0.016
    chime = 0.03 if s["kind"] == "wine" else 0.02
    prof = [(0.0, chime), (head - stave * 0.9, chime), (head - stave * 0.8, 0.003), (head - 0.003, 0.0)]
    n = 10
    for i in range(n + 1):
        z = H * i / n
        r = head + (bilge - head) * math.sin(math.pi * i / n)
        prof.append((r, z))
    prof += [(head - 0.003, H), (head - stave * 0.8, H - 0.003), (head - stave * 0.9, H - chime), (0.0, H - chime)]
    # the faceted lathe shows its staves
    staves = 18 if s["kind"] == "wine" else 14
    b.add("barrel", {"kind": "lathe", "profile": [_p(v) for v in prof], "base": [0, 0, 0], "axis": "z", "slot": "wood",
                     "seg": staves, "flat": True}, role="foot")
    hoops = [0.04, 0.12, 0.35, 0.65, 0.88, 0.96] if s["kind"] == "wine" else [0.06, 0.3, 0.7, 0.94]
    for t in hoops:
        z = H * t
        r = head + (bilge - head) * math.sin(math.pi * t)
        w = 0.035 if s["kind"] == "wine" else 0.025
        rr = [(r - 0.004, z - w / 2), (r + 0.003, z - w / 2), (r + 0.003, z + w / 2), (r - 0.004, z + w / 2)]
        b.add("barrel", {"kind": "lathe", "profile": [_p(v) for v in rr], "base": [0, 0, 0], "axis": "z", "slot": "hoop",
                         "seg": staves * 2, "ring": True})
    b.add("barrel", cyl((0, 0, H - chime - 0.001), (0, 0, H - chime + 0.004), 0.02, "wood", seg=10))
    b.facts["size"] = [2 * bilge + 0.006, 2 * bilge + 0.006, H]
    b.facts["density"] = {"barrel": WOOD}


def _chest(b, s):
    W, D, H = s["width"], s["depth"], s["height"]
    treasure = s["kind"] == "treasure"
    lid_h = D * 0.32 if treasure else 0.09
    body_h = H - lid_h
    t = 0.02
    # the body of planks laid edge to edge (their rounded edges make the joints), on four feet
    planks = max(3, int(round((body_h - 0.03) / 0.11)))
    ph = (body_h - 0.03) / planks
    for i in range(planks):
        b.add("chest", box((W, D, ph), (0, 0, 0.03 + ph * (i + 0.5)), "wood", r=0.004))
    for sx in (-1, 1):
        for sy in (-1, 1):
            b.add("chest", box((0.06, 0.06, 0.032), (sx * (W / 2 - 0.04), sy * (D / 2 - 0.04), 0.016), "wood", r=0.003),
                  role="foot")
    # the lid: a barrel top (a half-round arc) or a flat lid, hinged at the back
    if treasure:
        for k in range(4):  # four staves of the barrel lid, each a wedge of the half-round
            arc = [(-(D / 2) * math.cos(a), body_h + lid_h * math.sin(a)) for a in (math.pi * i / 12 for i in range(3 * k, 3 * k + 4))]
            b.add("lid", prism("yz", [(0.0, body_h)] + arc, -W / 2, W / 2, "wood", r=0.004))
    else:
        b.add("lid", box((W + 0.02, D + 0.02, lid_h), (0, 0, body_h + lid_h / 2 + 0.001), "wood", r=0.006))
    # metal bands over body and lid, corner brackets, a lock plate and hasp, side handles
    n = s["bands"]
    for i in range(n):
        x = -W / 2 + 0.07 + (W - 0.14) * i / max(1, n - 1)
        bw = 0.04
        b.add("chest", box((bw, D + 0.008, 0.008), (x, 0, 0.034 + 0.004), "metal"),
              box((bw, 0.006, body_h - 0.03), (x, -D / 2 - 0.002, 0.03 + (body_h - 0.03) / 2), "metal"),
              box((bw, 0.006, body_h - 0.03), (x, D / 2 + 0.002, 0.03 + (body_h - 0.03) / 2), "metal"))
        if treasure:
            band = []
            for j in range(13):
                a = math.pi * j / 12
                band.append((-(D / 2 + 0.004) * math.cos(a), body_h + (lid_h + 0.004) * math.sin(a)))
            inner = [(-(D / 2 - 0.001) * math.cos(a), body_h + (lid_h - 0.001) * math.sin(a))
                     for a in (math.pi * j / 12 for j in range(12, -1, -1))]
            b.add("lid", prism("yz", band + inner, x - bw / 2, x + bw / 2, "metal"))
        else:
            b.add("lid", box((bw, D + 0.03, 0.006), (x, 0, body_h + lid_h + 0.004), "metal"))
    for sx in (-1, 1):
        for sy in (-1, 1):
            b.add("chest", box((0.006, 0.07, 0.07), (sx * (W / 2 + 0.002), sy * (D / 2 - 0.035), 0.065), "trim"),
                  box((0.07, 0.006, 0.07), (sx * (W / 2 - 0.035), sy * (D / 2 + 0.002), 0.065), "trim"))
    b.add("chest", box((0.09, 0.008, 0.11), (0, -D / 2 - 0.004, body_h - 0.055), "trim", r=0.002))
    b.add("chest", box((0.02, 0.012, 0.02), (0, -D / 2 - 0.01, body_h - 0.06), "metal", r=0.002))
    b.add("lid", box((0.05, 0.008, 0.08), (0, -D / 2 - 0.009, body_h + 0.01), "trim", r=0.002))
    for sx in (-1, 1):
        x = sx * (W / 2 + 0.004)
        b.add("chest", tube([(x, -0.07, body_h * 0.62), (x + sx * 0.03, -0.06, body_h * 0.6), (x + sx * 0.03, 0.06, body_h * 0.6),
                             (x, 0.07, body_h * 0.62)], 0.006, "metal", sides=6),
              box((0.006, 0.03, 0.04), (x - sx * 0.003, -0.07, body_h * 0.62), "metal"),
              box((0.006, 0.03, 0.04), (x - sx * 0.003, 0.07, body_h * 0.62), "metal"))
    b.join("chest", "lid")
    b.facts["size"] = [W + 0.08, D + 0.021, H]
    b.facts["density"] = {"chest": WOOD, "lid": WOOD}


def _oil_drum(b, s):
    D, H = s["diameter"], s["height"]
    r = D / 2
    chime = 0.012
    prof = [(0.0, H - 0.012), (r - 0.012, H - 0.012), (r - 0.008, H - 0.004), (r + 0.004, H - 0.002),
            (r + 0.005, H - chime), (r, H - chime - 0.006)]
    for t in (0.66, 0.335):
        z = H * t
        prof += [(r, z + 0.02), (r + 0.012, z + 0.006), (r + 0.012, z - 0.006), (r, z - 0.02)]
    prof += [(r, chime + 0.006), (r + 0.005, chime), (r + 0.004, 0.002), (r - 0.008, 0.0), (0.0, 0.0)]
    prof = list(reversed(prof))
    b.add("drum", lathe(prof, "paint", seg=36), role="foot")
    # the two bungs on the top
    for x, rr in ((r * 0.62, 0.03), (-r * 0.62, 0.018)):
        b.add("drum", cyl((x, 0, H - 0.014), (x, 0, H - 0.002), rr, "metal", seg=12, r_edge=0.001))
    b.facts["size"] = [D + 0.024, D + 0.024, H]
    b.facts["density"] = {"drum": 1200.0}


def _pallet(b, s):
    W, D = s["width"], s["depth"]
    t = 0.022
    if s["kind"] == "euro":
        widths = [0.145, 0.1, 0.145, 0.1, 0.145]
        gap = (D - sum(widths)) / 4
        y = -D / 2
        for w in widths:
            b.add("pallet", box((W, w, t), (0, y + w / 2, 0.144 - t / 2), "wood", r=0.0015))
            y += w + gap
        for x in (-W / 2 + 0.0725, 0.0, W / 2 - 0.0725):
            b.add("pallet", box((0.145, D, t), (x, 0, 0.144 - t - t / 2), "wood", r=0.0015))
            for yy in (-D / 2 + 0.05, 0.0, D / 2 - 0.05):
                b.add("pallet", box((0.145, 0.1, 0.078), (x, yy, t + 0.039), "block", r=0.002))
        for yy in (-D / 2 + 0.05, 0.0, D / 2 - 0.05):
            b.add("pallet", box((W, 0.1 if yy else 0.145, t), (0, yy, t / 2), "wood", r=0.0015), role="foot")
    else:
        H = s["height"]
        n = 7
        bw = 0.09
        gap = (W - n * bw) / (n - 1)
        for i in range(n):
            b.add("pallet", box((bw, D, 0.016), (-W / 2 + bw / 2 + i * (bw + gap), 0, H - 0.008), "wood", r=0.0015))
        for i, y in enumerate((-D / 2 + 0.019, 0.0, D / 2 - 0.019)):
            b.add("pallet", box((W, 0.038, H - 0.032), (0, y, 0.016 + (H - 0.032) / 2), "block", r=0.002))
        for x in (-W / 2 + bw / 2, 0.0, W / 2 - bw / 2):
            b.add("pallet", box((bw, D, 0.016), (x, 0, 0.008), "wood", r=0.0015), role="foot")
    b.facts["size"] = [W, D, s["height"]]
    b.facts["density"] = {"pallet": WOOD}


def _sign_panel_outline(shape, size, c):
    r = size / 2
    if shape == "circle":
        return circle(r, 32, c)
    if shape == "triangle":
        return [(c[0], c[1] + r * 1.05), (c[0] - r * 1.1, c[1] - r * 0.85), (c[0] + r * 1.1, c[1] - r * 0.85)]
    if shape == "diamond":
        return [(c[0], c[1] + r), (c[0] - r, c[1]), (c[0], c[1] - r), (c[0] + r, c[1])]
    if shape == "octagon":
        return circle(r, 8, c, math.pi / 8)
    return rounded_rect(size, size, size * 0.06, c, 3)


def _shrink(outline, c, k):
    return [(c[0] + (x - c[0]) * k, c[1] + (y - c[1]) * k) for x, y in outline]


def _sign(b, s):
    H, P, post = s["height"], s["panel"], s["post"]
    kind = s["kind"]
    if kind == "road":
        b.add("sign", cyl((0, 0.02, 0), (0, 0.02, H - P * 0.15), post / 2, "post", seg=14), role="foot")
        b.add("sign", cyl((0, 0.02, H - P * 0.15), (0, 0.02, H - P * 0.15 + 0.004), post / 2 + 0.002, "post", seg=14))
        c = (0.0, H - P / 2)
        outline = _sign_panel_outline(s["shape"], P, c)
        yb = 0.02 - post / 2 - 0.001
        b.add("sign", prism("xz", outline, yb - 0.003, yb, "border"))
        b.add("sign", prism("xz", _shrink(outline, c, 0.84), yb - 0.0036, yb - 0.0025, "face"))
        for z in (H - P * 0.25, H - P * 0.75):
            b.add("sign", box((0.06, 0.012, 0.03), (0, yb + 0.006, z), "post", r=0.002))
        b.facts["size"] = [P * (1.1 if s["shape"] == "triangle" else 1.0), None, H]
    elif kind == "signpost":
        b.add("sign", box((post, post, H), (0, 0, H / 2), "wood", r=0.006), role="foot")
        b.add("sign", prism("xz", [(-post * 0.7, H), (0, H + post * 0.6), (post * 0.7, H)], -post * 0.7, post * 0.7, "wood"))
        for i in range(s["arms"]):
            z = H - 0.15 - i * 0.2
            sgn = 1 if i % 2 == 0 else -1
            L = P
            pts = [(0, z - 0.06), (sgn * (L - 0.1), z - 0.06), (sgn * L, z), (sgn * (L - 0.1), z + 0.06), (0, z + 0.06)]
            pts = pts if sgn > 0 else list(reversed(pts))
            b.add("sign", prism("xz", pts, -post / 2 - 0.022, -post / 2 + 0.003, "face", r=0.003))
        b.facts["size"] = [None, None, H + post * 0.6]
    else:  # a hanging shop sign: a wall bracket on a post, the board hanging from two rings
        b.add("sign", cyl((0, 0, 0), (0, 0, H), post / 2, "post", seg=12), role="foot")
        b.add("sign", cyl((0, 0, 0), (0, 0, 0.02), post * 2, "post", seg=16))
        arm = P + 0.15
        b.add("sign", box((arm, 0.018, 0.018), (arm / 2, 0, H - 0.05), "post"),
              tube([(0.0, 0, H - 0.35), (arm * 0.55, 0, H - 0.06)], 0.007, "post", sides=6))
        bz = H - 0.12 - P * 0.6
        for x in (0.1, P):
            b.add("sign", cyl((x + 0.02, 0, H - 0.06), (x + 0.02, 0, bz + P * 0.6), 0.003, "post", seg=6))
        b.add("sign", box((P, 0.03, P * 0.6), (0.02 + 0.05 + P / 2 - 0.01, 0, bz + P * 0.3), "wood", r=0.006))
        b.add("sign", box((P * 0.86, 0.034, P * 0.46), (0.02 + 0.05 + P / 2 - 0.01, 0, bz + P * 0.3), "face", r=0.004))
        b.facts["size"] = [None, None, H]
    b.facts["density"] = {"sign": 2000.0}


def _cone(b, s):
    H, base = s["height"], s["base"]
    r0, r1 = base * 0.36, 0.026
    b.add("cone", prism("xy", rounded_rect(base, base, base * 0.12, seg=3), 0.0, 0.035, "base", r=0.008), role="foot")
    bands = [(0.0, 0.55, "body"), (0.55, 0.68, "band"), (0.68, 0.74, "body"), (0.74, 0.83, "band"), (0.83, 1.0, "body")]
    if s["kind"] == "small":
        bands = [(0.0, 0.6, "body"), (0.6, 0.76, "band"), (0.76, 1.0, "body")]
    z0 = 0.03
    for a, c, slot in bands:
        za, zc = z0 + (H - z0) * a, z0 + (H - z0) * c
        ra, rc = r0 + (r1 - r0) * a, r0 + (r1 - r0) * c
        prof = [(0.0, za), (ra, za), (rc, zc), (0.0, zc)]
        if c >= 1.0:
            prof = [(0.0, za), (ra, za), (rc, zc - 0.004), (rc - 0.004, zc), (0.0, zc)]
        b.add("cone", lathe(prof, slot, seg=28))
    b.facts["size"] = [base, base, H]
    b.facts["density"] = {"cone": 1100.0}


def _hydrant(b, s):
    H, bar = s["height"], s["barrel"] / 2
    fl = bar + 0.03
    z_fl1 = H * 0.62
    prof = [(0.0, 0.0), (fl + 0.01, 0.0), (fl + 0.01, 0.03), (bar, 0.045), (bar, z_fl1 - 0.03), (fl, z_fl1 - 0.02),
            (fl, z_fl1), (bar * 0.98, z_fl1 + 0.01), (bar * 0.98, H * 0.8)]
    prof += [(bar * 0.98 * math.cos(a), H * 0.8 + bar * 0.75 * math.sin(a)) for a in (0.4, 0.8, 1.2)]
    prof += [(0.03, H - 0.035), (0.0, H - 0.035)]
    b.add("hydrant", lathe(prof, "body", seg=28), role="foot")
    # the operating nut on top: a pentagon, as real ones have
    b.add("hydrant", prism("xy", circle(0.022, 5, start=math.pi / 2), H - 0.04, H, "cap", r=0.002))
    zn = H * 0.5
    b.add("hydrant", cyl((0, -bar + 0.01, zn), (0, -bar - 0.05, zn), 0.05, "body", seg=20),
          cyl((0, -bar - 0.05, zn), (0, -bar - 0.075, zn), 0.055, "cap", seg=20, r_edge=0.003))
    b.add("hydrant", prism("xz", circle(0.016, 5, (0.0, zn), math.pi / 2), -bar - 0.095, -bar - 0.07, "cap"))
    for sx in (-1, 1):
        b.add("hydrant", cyl((sx * (bar - 0.01), 0, zn + 0.02), (sx * (bar + 0.045), 0, zn + 0.02), 0.035, "body", seg=16),
              cyl((sx * (bar + 0.045), 0, zn + 0.02), (sx * (bar + 0.065), 0, zn + 0.02), 0.04, "cap", seg=16, r_edge=0.002))
    for i in range(8):
        a = 2 * math.pi * (i + 0.5) / 8
        x, y = (fl - 0.012) * math.cos(a), (fl - 0.012) * math.sin(a)
        b.add("hydrant", cyl((x, y, z_fl1 - 0.004), (x, y, z_fl1 + 0.012), 0.008, "metal", seg=6))
    b.facts["size"] = [None, None, H]
    b.facts["density"] = {"hydrant": IRON}


BUILDERS = {"sword": _sword, "axe": _axe, "bow": _bow, "shield": _shield, "staff": _staff, "crate": _crate,
            "barrel": _barrel, "chest": _chest, "oil_drum": _oil_drum, "pallet": _pallet, "sign": _sign,
            "traffic_cone": _cone, "hydrant": _hydrant}


def paint(sheet):
    c = {k: rgb(v) for k, v in sheet["colours"].items()}
    stylised = sheet["style"] == "stylised"
    typ = sheet["type"]
    out = {}
    wood_kinds = {"haft", "grip", "shaft", "wood", "block", "limb", "back"}
    for slot, col in c.items():
        if slot in ("blade",):
            out[slot] = {"kind": "polished", "color": col, "roughness": 0.22}
        elif slot in ("guard", "pommel", "head", "boss", "metal", "rim", "hoop", "post"):
            out[slot] = {"kind": "metal", "color": col, "roughness": 0.4}
        elif slot == "trim":
            out[slot] = {"kind": "polished", "color": col, "roughness": 0.3}
        elif slot in ("wrap",) or (slot == "grip" and typ in ("sword", "bow")):
            out[slot] = {"kind": "leather", "color": col}
        elif slot in wood_kinds:
            out[slot] = {"kind": "wood", "color": col, "axis": "Z" if typ in ("axe", "staff", "sword", "bow", "barrel")
                         else "X", "grain_scale": 14.0}
        elif slot == "string":
            out[slot] = {"kind": "matte", "color": col, "roughness": 0.7}
        elif slot == "orb":
            out[slot] = {"kind": "lamp", "color": col, "glow": 2.0}
        elif typ in ("oil_drum", "hydrant", "sign"):
            out[slot] = {"kind": "paint", "color": col, "roughness": 0.45, "wear": 0.15}
        elif typ == "traffic_cone":
            out[slot] = {"kind": "plastic" if slot != "band" else "polished", "color": col, "roughness": 0.45}
        else:
            out[slot] = {"kind": "paint", "color": col, "roughness": 0.5, "wear": 0.0, "under": [0.4, 0.3, 0.2],
                         "under_metallic": 0.0}
        if stylised and out[slot]["kind"] in ("paint", "plastic", "matte"):
            out[slot] = {"kind": "stylised", "color": col}
    out.setdefault("face", {"kind": "paint", "color": [0.9, 0.9, 0.9]})
    return out


def layout(sheet, detail="full"):
    b = Model()
    BUILDERS[sheet["type"]](b, sheet)
    b.facts["type"] = sheet["type"]
    return b.layout(paint(sheet))


NOUNS = {("sword", "arming"): "arming sword", ("sword", "longsword"): "longsword", ("sword", "short"): "short sword",
         ("axe", "hatchet"): "hatchet", ("axe", "felling"): "felling axe", ("axe", "bearded"): "bearded axe",
         ("axe", "double"): "double-bitted axe", ("bow", "longbow"): "longbow", ("bow", "recurve"): "recurve bow",
         ("shield", "buckler"): "buckler", ("staff", "quarterstaff"): "quarterstaff", ("staff", "wizard"): "wizard's staff",
         ("barrel", "wine"): "wine barrel", ("barrel", "keg"): "keg", ("oil_drum", "200_litre"): "200-litre oil drum",
         ("oil_drum", "steel_drum_small"): "small steel drum", ("pallet", "euro"): "Euro pallet",
         ("pallet", "stringer"): "stringer pallet", ("sign", "road"): "road sign", ("sign", "signpost"): "signpost",
         ("sign", "hanging"): "hanging shop sign", ("traffic_cone", "standard"): "traffic cone",
         ("hydrant", "pillar"): "fire hydrant", ("hydrant", "low"): "low fire hydrant"}


def describe(sheet):
    typ, kind = sheet["type"], sheet["kind"]
    noun = NOUNS.get((typ, kind)) or f"{kind.replace('_', ' ')} {typ.replace('_', ' ')}"
    words = []
    if sheet["style"] == "stylised":
        words.append("stylised")
    if typ in ("shield", "hydrant", "traffic_cone", "oil_drum"):
        words.append(colour_name(next(iter(sheet["colours"].values()))))
    words.append(noun)
    text = " ".join(words)
    tail = ""
    if typ in ("sword", "axe", "bow", "staff"):
        tail = f", {sheet['length']:g} m long"
    elif typ in ("crate", "chest"):
        tail = f", {sheet['width']:g} m wide"
    elif typ == "sign" and kind == "road":
        tail = f" ({sheet['shape']} panel)"
    return ("an " if text[0].lower() in "aeiou" and not text.startswith("Euro") else "a ") + text + tail


def schema():
    out = {"type": "one of: " + ", ".join(TYPES),
           "kind": "the type's kind (below); its real sizes follow",
           "style": "realistic (true proportions) or stylised (chunkier, flat colours, for a cartoon game)",
           "seed": "a whole number: change it for another of the same kind (sizes vary inside the real ranges)",
           "colours": "#rrggbb per surface (the type's surfaces are listed below)",
           "numbers": "the kind's numbers below in metres, each [least, usual, most]; leave out what the request does "
                      "not say",
           "types": {}}
    for typ, row in TYPES.items():
        out["types"][typ] = {"kinds": {k: {n: list(v) for n, v in nums.items() if n != "balance"}
                                       for k, nums in row["kinds"].items()},
                             "surfaces": list(row["colours"])}
    out["options"] = {"fuller": "sword: true or false (a groove down the blade's flats)",
                      "shape": "road sign: circle, triangle, square, diamond or octagon (no lettering or symbols)",
                      "arms": "signpost: 1 to 3 pointing boards", "lid": "crate: true or false",
                      "bands": "chest: 2 to 4 metal bands", "orb": "wizard staff: true or false",
                      "strung": "bow: true or false"}
    return out


def kinds():
    return {"types": {t: list(r["kinds"]) for t, r in TYPES.items()}, "styles": list(STYLES)}


def size(sheet):
    lo, hi = extent(layout(sheet, "background"))
    return (hi[0] - lo[0], hi[1] - lo[1], hi[2] - max(0.0, lo[2]))


def scripts(sheet, detail="full"):
    return write_scripts(layout(sheet, detail), describe(sheet), "prop", "prop")


def plan_entries(sheet):
    return entries(layout(sheet, "background"), "prop")


def checks(sheet, measure, report):
    """The prop judged from what was built: its size in the type's real range, standing on the floor,
    a sword's balance point, both sides of a blade alike, and the triangle limit."""
    lay = layout(sheet, "background")
    parts, missing = built_parts(lay, report)
    gates, warnings = {}, []
    if missing:
        gates["parts_built"] = gate(False, "not built: " + ", ".join(missing))
    gates["on_floor"] = on_floor_gate(lay, report)
    nums = TYPES[sheet["type"]]["kinds"][sheet["kind"]]
    bbox = (measure or {}).get("bbox") or {}
    sz = bbox.get("size")
    if sheet["type"] == "sword" and parts:
        top = max(p["hi"][2] for p in parts.values())
        lo, _, hi = nums["length"]
        gates["length"] = range_gate("overall length", top, lo, hi + 0.01)
        g = parts.get("guard")
        if g:
            lo_g, _, hi_g = nums["guard"]
            st = _st(sheet)
            gates["guard"] = range_gate("guard", g["hi"][0] - g["lo"][0], lo_g * st, hi_g * st + 0.005)
        com, mass = mass_centre(report, lay["facts"]["density"])
        if com is not None:
            pob = com[2] - lay["facts"]["guard_z"]
            lo_b, _, hi_b = TYPES["sword"]["kinds"][sheet["kind"]]["balance"]
            gates["balance"] = gate(lo_b <= pob <= hi_b + 0.01,
                                    f"balances {pob * 100:.1f} cm in front of the guard (real swords {lo_b * 100:.0f} "
                                    f"to {hi_b * 100:.0f} cm), about {mass:.2f} kg")
        gates["both_sides_match"] = mirrored_gate(report, ["blade", "guard"])
    elif sheet["type"] in ("axe", "staff", "bow") and sz:
        want = lay["facts"].get("length")
        lo, _, hi = nums["length"]
        gates["length"] = range_gate("length", sz[2], lo - 0.02, hi + 0.08)
        _ = want
    elif sz:
        want = lay["facts"].get("size") or [None, None, None]
        bad = []
        for i, axis in enumerate(("width", "depth", "height")):
            if want[i] is not None and abs(sz[i] - want[i]) > max(0.01, 0.03 * want[i]):
                bad.append(f"{axis} {sz[i]:.3f} m (sheet {want[i]:.3f} m)")
        gates["real_size"] = gate(not bad, "size as the sheet's real numbers" if not bad else "; ".join(bad))
    gates["triangles"] = triangles_gate(report, TRIANGLES)
    return {**gates, "warnings": warnings}
