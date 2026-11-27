"""The vehicle path (OBJECTS_PLAN.md, Stage 3): vehicles that are not cars, built whole from a sheet.

Five body plans, each laid out from the real sizes in vehicle_types.yaml:

    box          bus, coach, school bus, van, minibus, rigid truck, tractor unit and trailer, pickup,
                 tipper, fire engine: the kit's vehicle body, hood and wheels on real tables
    two_wheels   bicycle, mountain bike, sport bike, cruiser, dirt bike, scooter: a tube frame from the
                 real angles, spoked or cast wheels, a fork that steers
    tracks_arms  excavator, bulldozer, wheel loader, forklift, farm tractor, tank: track loops round
                 their wheels, booms, sticks and buckets each on its own pin, a turret on its ring
    rail         steam locomotive (from its wheel arrangement), diesel and electric locomotives,
                 railway coach, tram: wheelsets on the 1435 mm gauge, bogies, a short piece of track
    hull         boat and light aircraft: one simple lofted hull or fuselage (the stage's stated gap)

`clean` keeps every number inside the type's real range and fills what is missing from the usual
value, nudged by the seed. `layout` turns a clean sheet into parts made of plain pieces (boxes,
cylinders, lathe profiles, lofted rings) whose every point is worked out here, in plain Python, so
the layout can be tested without Blender; `bpy_lib.vehicle_kit` only turns those pieces into meshes.
Every moving piece is its own part with its pivot where it turns: wheels and wheelsets, the fork,
the bogies, the excavator's house, boom, stick and bucket, the tipping bed, the turret and its gun.

Axes are ModelGen's: metres, Z up, the front toward -Y, X to the vehicle's right.
"""

import json
import math
import random
import re
from functools import lru_cache

import yaml

from .. import config
from ..bpy_lib import forms
from ..paths import SheetError

TYPES_FILE = config.PACKAGE / "vehicle_types.yaml"
PLANS = ("box", "two_wheels", "tracks_arms", "rail", "hull")
PLAN_WORDS = {"box": "box body", "two_wheels": "two wheels", "tracks_arms": "tracks and arms", "rail": "rail",
              "hull": "simple hull"}
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
GAUGE = 1.435
INF = float("inf")


@lru_cache(maxsize=1)
def table():
    return yaml.safe_load(TYPES_FILE.read_text(encoding="utf-8")) or {}


@lru_cache(maxsize=1)
def types():
    """{type: its row, with "plan"}."""
    out = {}
    for plan in PLANS:
        for name, row in (table().get(plan) or {}).items():
            out[name] = dict(row, plan=plan)
    return out


def _is_range(v):
    return isinstance(v, list) and len(v) == 3 and all(isinstance(x, (int, float)) for x in v)


def numbers(kind):
    """The type's ranged numbers: {field: [least, usual, most]}."""
    return {k: v for k, v in types()[kind].items() if _is_range(v)}


def type_of(text):
    """The type a word or phrase names ("school bus" -> school_bus), or None. The latest match in the
    text wins, and of two ending together the longer ("fire truck" beats "truck")."""
    text = str(text or "").strip().lower()
    key = re.sub(r"[\s-]+", "_", text)
    if key in types():
        return key
    best = None
    for name, row in types().items():
        words = "|".join(sorted(str(row.get("words") or name).split("|"), key=len, reverse=True))  # longest first
        for m in re.finditer(rf"\b({words})\b", text):
            cand = (m.end(), m.end() - m.start(), name)
            if best is None or cand[:2] > best[:2]:
                best = cand
    return best[2] if best else None


# --- colours --------------------------------------------------------------------------------

PALETTES = {
    "city_bus": ["#d22630", "#1f5fa8", "#f2f2f0", "#2e8b57", "#f0b400"],
    "coach": ["#f4f4f2", "#1d3c78", "#7a1f2b", "#3b3f45"],
    "school_bus": ["#f5b301"],
    "van": ["#f4f4f2", "#c9ccd1", "#20406e", "#b3262d"],
    "minibus": ["#f4f4f2", "#c9ccd1", "#20406e", "#2e8b57"],
    "rigid_truck": ["#f4f4f2", "#d22630", "#1f5fa8", "#2b2d31", "#f0b400"],
    "tractor_unit": ["#d22630", "#1f5fa8", "#f4f4f2", "#2b2d31", "#2e8b57"],
    "pickup": ["#7d0f12", "#20262e", "#c9ccd1", "#2f4a2b", "#e9e9e6"],
    "tipper": ["#f0b400", "#e46c0a", "#f4f4f2", "#d22630"],
    "fire_engine": ["#c8102e"],
    "bicycle": ["#1f5fa8", "#d22630", "#2b2d31", "#3a7d44", "#e9e9e6"],
    "mountain_bike": ["#e46c0a", "#2b2d31", "#3a7d44", "#5b2a86"],
    "sport_bike": ["#d22630", "#1f5fa8", "#f4f4f2", "#2b2d31", "#2e8b57"],
    "cruiser": ["#141517", "#7d0f12", "#20406e", "#c9ccd1"],
    "dirt_bike": ["#e46c0a", "#f0b400", "#1f5fa8", "#d22630", "#3a9b3a"],
    "scooter": ["#9fd3c7", "#f4f4f2", "#d22630", "#f0b400", "#20406e"],
    "excavator": ["#f2b300", "#f4c430", "#e46c0a"],
    "bulldozer": ["#f2b300", "#f4c430", "#e46c0a"],
    "wheel_loader": ["#f2b300", "#f4c430", "#e46c0a"],
    "forklift": ["#f2b300", "#e46c0a", "#d22630", "#2e8b57"],
    "farm_tractor": ["#2e7d32", "#c62828", "#1565c0", "#f2b300", "#5a6b2a"],
    "tank": ["#5b6346", "#7b7a58", "#4b5320", "#8a8466"],
    "steam_locomotive": ["#1d4d2b", "#141517", "#6d1a1a", "#1c3f73"],
    "diesel_locomotive": ["#1f5fa8", "#d22630", "#f0b400", "#2b2d31", "#2e8b57"],
    "electric_locomotive": ["#c8102e", "#1f5fa8", "#e9e9e6", "#2e8b57"],
    "rail_coach": ["#7a1f2b", "#1d3c78", "#e9e9e6", "#2e8b57"],
    "tram": ["#f0b400", "#d22630", "#e9e9e6", "#1f5fa8"],
    "boat": ["#f4f4f2", "#1d3c78", "#d22630"],
    "aircraft": ["#f4f4f2", "#d22630", "#f0b400", "#1f5fa8"],
}
ACCENTS = {"school_bus": "#141517", "fire_engine": "#f4f4f2", "steam_locomotive": "#b3262d",
           "excavator": "#2b2d31", "bulldozer": "#2b2d31", "wheel_loader": "#2b2d31", "forklift": "#2b2d31",
           "tank": "#3d4230", "farm_tractor": "#f2f2f0"}
NAMES = [("black", (20, 21, 23)), ("white", (244, 244, 242)), ("silver", (201, 204, 209)), ("grey", (59, 63, 69)),
         ("red", (210, 38, 48)), ("maroon", (122, 31, 43)), ("blue", (31, 95, 168)), ("navy", (29, 60, 120)),
         ("green", (46, 125, 50)), ("dark green", (29, 77, 43)), ("yellow", (245, 179, 1)), ("orange", (228, 108, 10)),
         ("olive", (91, 99, 70)), ("teal", (159, 211, 199)), ("purple", (91, 42, 134))]


def colour_name(hexa):
    rgb = tuple(int(hexa[i:i + 2], 16) for i in (1, 3, 5))
    return min(NAMES, key=lambda n: sum((a - b) ** 2 for a, b in zip(rgb, n[1])))[0]


def rgb(hexa):
    return [round(int(hexa[i:i + 2], 16) / 255, 4) for i in (1, 3, 5)]


# --- cleaning --------------------------------------------------------------------------------

UNITS = {"head_angle": "°", "seat_angle": "°", "operating_tonnes": " t", "road_wheels": ""}
OPTIONS = {
    "box": {"axles": "2 to 4 axles (the type's usual count, or one more: a tag axle on a coach, a third on a "
                     "rigid truck, a fourth on a tipper)",
            "trailer": "true or false (tractor unit only: pull a box trailer; default true)"},
    "rail": {"arrangement": "steam only, Whyte notation: " + "?",
             "tender": "steam only: true (a tender engine) or false (a tank engine with side tanks and bunker)",
             "style": "steam only: british, continental or american (its loading gauge, height and outline)",
             "track": "true (default) or false: stand it on a short piece of track"},
    "tracks_arms": {"pose": "excavator, loader and dozer: working (arm reaching down to dig) or folded (arm "
                            "tucked in)"},
}


def _jitter(rng, lo, mid, hi):
    if hi <= lo:
        return mid
    span = (hi - lo) / 2
    return min(hi, max(lo, mid + rng.uniform(-0.3, 0.3) * span))


def _number(raw, key, rg, rng, assumed, scale=1.0, label=None):
    lo, mid, hi = (float(v) * scale for v in rg)
    unit = UNITS.get(key, " m")
    name = (label or key).replace("_", " ")
    given = raw.get(key)
    if given is None:
        value = _jitter(rng, lo, mid, hi)
        value = round(value) if key == "road_wheels" else round(value, 3)
        assumed.append(f"{name} {value:g}{unit}")
        return value
    try:
        value = float(given)
    except (TypeError, ValueError):
        raise SheetError(f"{key} must be a number ({lo:g} to {hi:g}{unit})")
    if not math.isfinite(value):
        raise SheetError(f"{key} must be a number ({lo:g} to {hi:g}{unit})")
    if value < lo or value > hi:
        kept = min(hi, max(lo, value))
        assumed.append(f"{name} {value:g}{unit} is outside the real range for this type; kept to {kept:g}{unit}")
        value = kept
    return round(value) if key == "road_wheels" else round(value, 3)


def _bool(raw, key, default):
    v = raw.get(key)
    if v is None:
        return default
    if isinstance(v, bool):
        return v
    if str(v).strip().lower() in ("true", "yes", "1", "on"):
        return True
    if str(v).strip().lower() in ("false", "no", "0", "off"):
        return False
    raise SheetError(f"{key} must be true or false")


def _choice(raw, key, choices, default):
    v = raw.get(key)
    if v is None:
        return default
    v = str(v).strip().lower()
    if v not in choices:
        raise SheetError(f"{key} must be one of: {', '.join(choices)}")
    return v


def clean(raw):
    """(sheet, assumed): the sheet checked against the type's real ranges and filled in. Raises
    SheetError naming the field."""
    if not isinstance(raw, dict):
        raise SheetError("the sheet must be an object")
    raw = dict(raw)
    dims = raw.get("dimensions")
    if isinstance(dims, dict):  # {"length", "width", "height"} is the same as giving them at the top
        for k in ("length", "width", "height"):
            if dims.get(k) is not None and raw.get(k) is None:
                raw[k] = dims[k]
    kind = type_of(raw.get("type"))
    if kind is None:
        raise SheetError("type must be one of: " + ", ".join(types()))
    row = types()[kind]
    plan = row["plan"]
    try:
        seed = int(raw.get("seed", 1))
    except (TypeError, ValueError):
        raise SheetError("seed must be a whole number")
    rng = random.Random(f"{kind}-{seed}")
    assumed = []
    sheet = {"type": kind, "plan": plan, "seed": seed}

    scale = 1.0
    if kind == "excavator":
        tonnes = _number(raw, "operating_tonnes", row["operating_tonnes"], rng, assumed, label="operating weight")
        sheet["operating_tonnes"] = tonnes
        scale = (tonnes / 20.0) ** (1 / 3)
    for key, rg in numbers(kind).items():
        if key == "operating_tonnes":
            continue
        sheet[key] = _number(raw, key, rg, rng, assumed, scale=scale)

    if plan == "box":
        base = int(row.get("axles", 2))
        axles = raw.get("axles", base)
        try:
            axles = int(axles)
        except (TypeError, ValueError):
            raise SheetError("axles must be a whole number")
        top = base + (1 if kind in ("coach", "rigid_truck", "tipper", "tractor_unit") else 0)
        if not base <= axles <= top:
            raise SheetError(f"axles must be {base}" + (f" or {top}" if top > base else "") + f" for a {kind.replace('_', ' ')}")
        sheet["axles"] = axles
        if kind == "tractor_unit":
            sheet["trailer"] = _bool(raw, "trailer", True)
        _fix_box(sheet, row, assumed)
    elif plan == "rail":
        sheet["track"] = _bool(raw, "track", True)
        if kind == "steam_locomotive":
            arr = str(raw.get("arrangement") or "4-6-2").strip()
            if arr not in table()["steam"]["arrangements"]:
                raise SheetError("arrangement must be one of: " + ", ".join(table()["steam"]["arrangements"]))
            sheet["arrangement"] = arr
            sheet["tender"] = _bool(raw, "tender", True)
            sheet["style"] = _choice(raw, "style", list(table()["steam"]["styles"]), "british")
            leading, drivers, trailing = (int(v) for v in arr.split("-"))
            if drivers <= 4 and raw.get("driver") is None and sheet["driver"] > 1.9 and leading == 0:
                sheet["driver"] = 1.45  # a shunting or goods engine has small wheels
                assumed.append("driver 1.45 m (an engine with no leading wheels is a goods or shunting engine)")
            if leading + trailing == 0 and drivers >= 6 and raw.get("driver") is None:
                sheet["driver"] = min(sheet["driver"], 1.55)
            sheet["coupled_spacing"] = max(sheet["coupled_spacing"], round(sheet["driver"] + 0.16, 3))
        else:
            _fix_rail(sheet, assumed)
    elif plan == "tracks_arms":
        if kind in ("excavator", "wheel_loader", "bulldozer"):
            sheet["pose"] = _choice(raw, "pose", ["working", "folded"], "working")
    elif plan == "two_wheels":
        need = sheet["wheelbase"] + sheet["wheel"] + 0.04
        if sheet["length"] < need:
            sheet["length"] = round(need, 3)

    palette = PALETTES.get(kind) or ["#8a8f96"]
    colours = raw.get("colours") or {}
    if not isinstance(colours, dict):
        raise SheetError("colours must be an object {body, accent, trim} of #rrggbb")
    out = {}
    for key, default in (("body", palette[seed % len(palette)]), ("accent", ACCENTS.get(kind, "#e9e9e6")),
                         ("trim", "#1c1d20")):
        value = str(colours.get(key) or default)
        if not HEX.match(value):
            raise SheetError(f"colours.{key} must be #rrggbb")
        out[key] = value.lower()
        if not colours.get(key) and key == "body":
            assumed.append(f"{colour_name(value)} paint")
    sheet["colours"] = out
    return sheet, assumed


def _fix_box(sheet, row, assumed):
    """The box body's numbers made to agree: the rear overhang stays between 8 and 40 % of the length
    (the wheelbase moves inside its range first, then the length), and a hood is shorter than half the
    wheelbase."""
    lo_wb, _, hi_wb = row["wheelbase"]
    L = sheet["length"]
    last = _box_axles(sheet)[-1]
    rear = L - last
    lo_r, hi_r = 0.08 * L, 0.4 * L
    if rear < lo_r or rear > hi_r:
        want = min(hi_r, max(lo_r, rear))
        wb = min(hi_wb, max(lo_wb, sheet["wheelbase"] + (rear - want)))
        if wb != sheet["wheelbase"]:
            assumed.append(f"wheelbase {wb:.2f} m so the rear overhang is a real one")
            sheet["wheelbase"] = round(wb, 3)
        last = _box_axles(sheet)[-1]
        if L - last < lo_r:
            sheet["length"] = round(last / 0.92, 3)
            assumed.append(f"length {sheet['length']:g} m to make room for the rear overhang")
    if "hood" in sheet and sheet["hood"] > 0.5 * sheet["wheelbase"]:
        sheet["hood"] = round(0.5 * sheet["wheelbase"], 3)
        assumed.append(f"hood {sheet['hood']:g} m (a hood is never longer than half the wheelbase)")


def _fix_rail(sheet, assumed):
    room = sheet["length"] - sheet["bogie_wheelbase"] - 1.6
    if sheet["bogie_centres"] > room:
        sheet["bogie_centres"] = round(room, 3)
        assumed.append(f"bogie centres {room:.2f} m so the bogies stay under the body")


def _box_axles(sheet):
    """The axles' distances from the front face, for a box body."""
    fo, wb, kind, n = sheet["front_overhang"], sheet["wheelbase"], sheet["type"], sheet.get("axles", 2)
    if kind == "tipper":
        if n >= 4:
            return [fo, fo + 1.95, fo + wb - 0.675, fo + wb + 0.675]
        return [fo, fo + wb - 0.675, fo + wb + 0.675]
    if n == 3 and kind == "coach":
        return [fo, fo + wb, fo + wb + 1.45]
    if n == 3:
        return [fo, fo + wb - 0.68, fo + wb + 0.68]
    return [fo, fo + wb]


# --- the layout: parts made of plain pieces ---------------------------------------------------

def _r(v, n=4):
    return round(float(v), n)


def _pt(p):
    return [_r(v) for v in p]


class Build:
    """The parts of one vehicle, each a list of pieces in world coordinates with the part's pivot
    `at`; the kit moves each piece by -at, so a part's own origin is its pivot."""

    def __init__(self, sheet, detail="full"):
        self.sheet = sheet
        self.full = detail != "background"
        self.parts = {}
        self.lo = [INF] * 3
        self.hi = [-INF] * 3
        self.axles = []      # {"y", "ground", "parts": [...]} front to back
        self.glass = []      # parts that must carry dark glass
        self.pairs = []      # (left part, right part) that mirror each other
        self.facts = {}      # measured-by-construction numbers the checks compare (nose, hood, arms)
        self.seg = 32 if self.full else 16
        self.tag = None      # the feature the pieces added from here on make ("bucket linkage"): tools/inventory.py
        self.notes = []      # features that are a shape inside a piece, with their numbers

    def part(self, name, at=(0, 0, 0), parent=None, attach=None):
        self.parts[name] = {"name": name, "at": _pt(at), "parent": parent,
                            "attach": list(attach if attach is not None else ([parent] if parent else [])), "pieces": []}
        return name

    def _grow(self, pts):
        for p in pts:
            for i in range(3):
                self.lo[i] = min(self.lo[i], p[i])
                self.hi[i] = max(self.hi[i], p[i])

    def note(self, name, part=None, surface=None, **numbers):
        self.notes.append({"name": name, "part": part, "surface": surface, **numbers})

    def _add(self, part, piece, pts):
        if self.tag:
            piece.setdefault("feature", self.tag)
        self.parts[part]["pieces"].append(piece)
        self._grow(pts)

    # pieces ---------------------------------------------------------------------------------
    def box(self, part, slot, centre, size):
        c, s = centre, size
        self._add(part, {"kind": "box", "slot": slot, "centre": _pt(c), "size": _pt(s)},
                  [[c[i] - s[i] / 2 for i in range(3)], [c[i] + s[i] / 2 for i in range(3)]])

    def cyl(self, part, slot, p0, p1, r, r1=None, seg=None):
        r1 = r if r1 is None else r1
        d = [p1[i] - p0[i] for i in range(3)]
        n = math.sqrt(sum(v * v for v in d)) or 1.0
        d = [v / n for v in d]
        rr = max(r, r1)
        ext = [rr * math.sqrt(max(0.0, 1 - d[i] ** 2)) for i in range(3)]
        pts = [[p[i] - ext[i] for i in range(3)] for p in (p0, p1)] + [[p[i] + ext[i] for i in range(3)] for p in (p0, p1)]
        self._add(part, {"kind": "cyl", "slot": slot, "p0": _pt(p0), "p1": _pt(p1), "r": _r(r), "r1": _r(r1),
                         "seg": seg or max(8, self.seg // 2)}, pts)

    def lathe(self, part, slot, profile, base, axis="z", closed=False, seg=None):
        """A turned solid: profile (radius, distance along the axis from base); axis x, -x, y, -y, z."""
        rmax = max(p[0] for p in profile)
        zs = [p[1] for p in profile]
        sign = -1 if axis.startswith("-") else 1
        ax = "xyz".index(axis[-1])
        pts = []
        for z in (min(zs), max(zs)):
            for s in (-1, 1):
                p = list(base)
                p[ax] += sign * z
                for j in range(3):
                    if j != ax:
                        p[j] = base[j] + s * rmax
                pts.append(p)
        self._add(part, {"kind": "lathe", "slot": slot, "profile": [[_r(a), _r(b)] for a, b in profile],
                         "base": _pt(base), "axis": axis, "closed": bool(closed), "seg": seg or self.seg}, pts)

    def sections(self, part, slot, rings):
        """A closed body lofted through rings of the same point count, capped at both ends."""
        rings = [[_pt(p) for p in ring] for ring in rings]
        self._add(part, {"kind": "sections", "slot": slot, "rings": rings}, [p for ring in rings for p in ring])

    def ring(self, part, slot, rings):
        """A closed loop of rings (a track): the last ring joins the first, no caps."""
        rings = [[_pt(p) for p in ring] for ring in rings]
        self._add(part, {"kind": "ring", "slot": slot, "rings": rings}, [p for ring in rings for p in ring])

    def prism(self, part, slot, outline, plane, a0, a1):
        """A closed outline in plane "yz" (extruded along X from a0 to a1), "xz" (along Y) or "xy" (along Z)."""
        axes = {"yz": (1, 2, 0), "xz": (0, 2, 1), "xy": (0, 1, 2)}[plane]
        pts = []
        for u, v in outline:
            for a in (a0, a1):
                p = [0.0, 0.0, 0.0]
                p[axes[0]], p[axes[1]], p[axes[2]] = u, v, a
                pts.append(p)
        self._add(part, {"kind": "prism", "slot": slot, "outline": [[_r(u), _r(v)] for u, v in outline],
                         "plane": plane, "a0": _r(a0), "a1": _r(a1)}, pts)

    def beam(self, part, slot, path, x, w, d):
        """A beam of rectangular section along a path of (y, z) points at x: w across (X), d deep; w and d
        may be one number or one per point. Mitred at the bends so it keeps its depth."""
        self.sections(part, slot, beam_rings(path, x, w, d))

    def tube(self, part, slot, points, r, sides=8):
        self.sections(part, slot, forms.tube_rings(points, r, sides if self.full else max(6, sides - 2)))

    def loft(self, part, slot, stations, axis="y", count=16, offset=(0, 0, 0)):
        secs = forms.station_sections(stations, count if self.full else max(8, count // 2), axis)
        self.sections(part, slot, [[(p[0] + offset[0], p[1] + offset[1], p[2] + offset[2]) for p in s] for s in secs])

    def body(self, part, args, move, pockets=(), arches=None, extra=None):
        """The kit's k.vehicle_body (built centred on the origin, z from the ground) with pockets
        [face, (cu, cv, w, h, r), depth, slot] and wheel arches (axles, radius, depth) in its own frame,
        then moved by `move`."""
        W, L, H, fl = args["width"], args["length"], args["height"], args.get("floor", 0.3)
        self._add(part, {"kind": "body", "args": args, "move": _pt(move),
                         "pockets": [[f, [_r(v) for v in rect], _r(dep), slot] for f, rect, dep, slot in pockets],
                         "arches": arches},
                  [[move[0] - W / 2, move[1] - L / 2, move[2] + fl], [move[0] + W / 2, move[1] + L / 2, move[2] + H]])

    def hood(self, part, args, move, arches=None):
        W, L, H, fl = args["width"], args["length"], args["height"], args.get("floor", 0.45)
        self._add(part, {"kind": "hood", "args": args, "move": _pt(move), "arches": arches},
                  [[move[0] - W / 2 - 0.02, move[1] - L / 2, move[2] + fl], [move[0] + W / 2 + 0.02, move[1] + L / 2, move[2] + H]])

    def wheel(self, part, args, at, turn=0):
        """The kit's k.wheel: centred on its outer tyre, axle along X, outer face +X (turn 180 for the left)."""
        r, w = args["radius"], args["width"]
        inner = w * (1.12 + 0.5) if args.get("dual") else w * 0.5
        side = 1 if turn == 0 else -1
        xs = [at[0] + side * w / 2, at[0] - side * inner - side * args.get("hub_reach", 0.0)]
        self._add(part, {"kind": "wheel", "args": args, "at": _pt(at), "turn": turn},
                  [[min(xs), at[1] - r, at[2] - r], [max(xs), at[1] + r, at[2] + r]])

    # whole pieces made of several ----------------------------------------------------------
    def plate_band(self, part, slot, path, thick, x0, x1, side=1):
        """A bent plate along a (y, z) polyline, `thick` to its left (side 1) or right (-1), from x0 to x1."""
        off = offset_path(path, thick * side)
        self.prism(part, slot, list(path) + list(reversed(off)), "yz", x0, x1)

    def result(self):
        size = [self.hi[i] - self.lo[i] for i in range(3)]
        return {"parts": self.parts, "size": [_r(v, 3) for v in size], "lo": _pt(self.lo), "hi": _pt(self.hi),
                "axles": self.axles, "glass": self.glass, "pairs": self.pairs, "facts": self.facts,
                "features": self.notes}


def beam_rings(path, x, w, d):
    n = len(path)
    ws = list(w) if isinstance(w, (list, tuple)) else [w] * n
    ds = list(d) if isinstance(d, (list, tuple)) else [d] * n
    dirs = []
    for a, b in zip(path, path[1:]):
        dy, dz = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dy, dz) or 1.0
        dirs.append((dy / length, dz / length))
    rings = []
    for i, (y, z) in enumerate(path):
        before = dirs[i - 1] if i > 0 else None
        after = dirs[i] if i < len(dirs) else None
        if before and after:
            ty, tz = before[0] + after[0], before[1] + after[1]
            length = math.hypot(ty, tz) or 1.0
            ty, tz = ty / length, tz / length
            stretch = 1.0 / max(0.3, ty * after[0] + tz * after[1])
        else:
            ty, tz = after or before
            stretch = 1.0
        ny, nz = -tz, ty
        hd = ds[i] / 2 * stretch
        hw = ws[i] / 2
        rings.append([(x - hw, y + ny * hd, z + nz * hd), (x + hw, y + ny * hd, z + nz * hd),
                      (x + hw, y - ny * hd, z - nz * hd), (x - hw, y - ny * hd, z - nz * hd)])
    return rings


def offset_path(path, dist):
    """The (y, z) polyline moved `dist` to its left (negative: right), mitred at the bends."""
    out = []
    n = len(path)
    for i, (y, z) in enumerate(path):
        normals = []
        segs = []
        if i > 0:
            segs.append((path[i - 1], path[i]))
        if i < n - 1:
            segs.append((path[i], path[i + 1]))
        for a, b in segs:
            dy, dz = b[0] - a[0], b[1] - a[1]
            length = math.hypot(dy, dz) or 1.0
            normals.append((-dz / length, dy / length))
        ny = sum(v[0] for v in normals) / len(normals)
        nz = sum(v[1] for v in normals) / len(normals)
        length = math.hypot(ny, nz) or 1.0
        ny, nz = ny / length, nz / length
        cos = max(0.3, ny * normals[0][0] + nz * normals[0][1])
        out.append((y + ny * dist / cos, z + nz * dist / cos))
    return out


def arc(cy, cz, r, a0, a1, n):
    return [(cy + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)), cz + r * math.sin(math.radians(a0 + (a1 - a0) * i / n)))
            for i in range(n + 1)]


def rotate2(p, origin, deg):
    a = math.radians(deg)
    y, z = p[0] - origin[0], p[1] - origin[1]
    return (origin[0] + y * math.cos(a) - z * math.sin(a), origin[1] + y * math.sin(a) + z * math.cos(a))


# --- shared assemblies ------------------------------------------------------------------------

def road_wheels(b, Y, axles, r, tw, xw, dual_rear, style, parent, under, spring_x=0.5, start=1):
    """A wheel part each side of each axle (front wheels steer, so each is its own part), the axle beam
    and the springs up to `under` (the height of whatever the axle hangs from) in the parent part."""
    rim = 0.62 if r > 0.42 else 0.66
    for i, s in enumerate(axles):
        y = Y(s)
        dual = dual_rear and i > 0
        b.cyl(parent, "metal", (-(xw - 0.1), y, r), (xw - 0.1, y, r), 0.07)
        if under > r + 0.02:
            for sx in (-spring_x, spring_x):
                b.box(parent, "metal", (sx, y, (r + under + 0.03) / 2), (0.1, 0.4, under + 0.03 - r))
        names = []
        for side in (1, -1):
            name = f"wheel_{start + i}_{'right' if side > 0 else 'left'}"
            b.part(name, at=(side * xw, y, r), parent=parent)
            b.wheel(name, {"radius": _r(r), "width": _r(tw), "rim_ratio": rim, "style": style, "spokes": 5,
                           "dual": bool(dual), "segments": b.seg}, (side * xw, y, r), 0 if side > 0 else 180)
            names.append(name)
        b.pairs.append((names[1], names[0]))
        b.axles.append({"y": _r(y), "ground": 0.0, "parts": names, "radius": _r(r)})


def mirrors(b, part, x_half, y, z, reach=0.22):
    for side in (1, -1):
        tip = (side * (x_half + reach), y - 0.12, z - 0.08)
        b.tube(part, "trim", [(side * (x_half - 0.04), y, z), tip], 0.022, 6)
        b.box(part, "trim", (tip[0], tip[1], tip[2] - 0.12), (0.16, 0.05, 0.32))


def window_row(y0, y1, z0, z1, pitch=1.3, gap=0.1, count=None):
    """Rects (cu, cv, w, h, r) of equal windows filling y0..y1 on a side face."""
    span = y1 - y0
    if span < 0.3 or z1 - z0 < 0.1:
        return []
    n = count or max(1, int(round(span / pitch)))
    w = (span - gap * (n - 1)) / n
    return [(y0 + w / 2 + i * (w + gap), (z0 + z1) / 2, w, z1 - z0, min(0.06, w * 0.15)) for i in range(n)]


def split_row(y0, y1, holes, margin=0.12):
    """y0..y1 with the (centre, width) holes cut out: the spans left over."""
    spans = [(y0, y1)]
    for c, w in holes:
        a, bnd = c - w / 2 - margin, c + w / 2 + margin
        out = []
        for s0, s1 in spans:
            if bnd <= s0 or a >= s1:
                out.append((s0, s1))
                continue
            if a > s0:
                out.append((s0, a))
            if bnd < s1:
                out.append((bnd, s1))
        spans = out
    return [s for s in spans if s[1] - s[0] > 0.35]


def side_windows(y0, y1, z0, z1, doors_right=(), pitch=1.3, both=True, left_doors=()):
    """Pockets for the side glass: the left side's row and the right side's around its doors."""
    out = []
    for face, holes in (("left", left_doors), ("right", doors_right)):
        if face == "left" and not both:
            continue
        for s0, s1 in split_row(y0, y1, holes):
            for rect in window_row(s0, s1, z0, z1, pitch):
                out.append([face, rect, 0.035, "glass"])
    return out


# --- box bodies -------------------------------------------------------------------------------

HOOD_TOP = {"school_bus": 1.72, "van": 1.12, "minibus": 1.15, "pickup": 1.22}


def box_plan(b, s):
    kind = s["type"]
    row = types()[kind]
    L, W, H = s["length"], s["width"], s["height"]
    wb, fo, D, floor = s["wheelbase"], s["front_overhang"], s["wheel"], s["floor"]
    r = D / 2
    tw = 0.3 if D >= 0.9 else (0.265 if D >= 0.78 else 0.235)
    xw = W / 2 - tw / 2 - 0.035
    axles = _box_axles(s)
    total = L
    trailer = row.get("load") == "trailer" and s.get("trailer")
    if trailer:
        s_fw = fo + wb - 0.45
        t0 = s_fw - 1.6
        total = max(L, t0 + s["trailer_length"])
    Y = lambda v: v - total / 2
    dual = bool(row.get("dual"))
    style = "steel" if D >= 0.9 else "disc"
    b.facts["front_overhang"] = _r(fo)
    b.facts["nose_range"] = row["front_overhang"]
    b.facts["front_y"] = _r(Y(0))  # the bumper's face: mirrors may stand ahead of it

    if kind in ("city_bus", "coach"):
        coach = kind == "coach"
        body_h = H if coach else H - 0.2
        Lb = L - 0.1
        zb, zt = (H * 0.47, H - 0.28) if coach else (1.12, body_h - 0.32)
        d1 = (-Lb / 2 + (0.75 if coach else 0.8), 0.95 if coach else 1.2)
        d2 = (Y(fo + wb * (0.55 if coach else 0.5)), 0.9 if coach else 1.2)
        doors = [("right", _r(c), _r(w), _r(floor + 0.03), _r(zt - 0.05)) for c, w in (d1, d2)]
        pockets = side_windows(-Lb / 2 + 0.35, Lb / 2 - 0.45, zb, zt, [d1, d2], pitch=1.6 if coach else 1.3)
        pockets.append(["front", (0.0, body_h - 0.26, W * 0.6, 0.2, 0.02), 0.02, "lamp_amber"])
        pockets.append(["back", (0.0, 0.8, W * 0.6, 0.42, 0.03), 0.025, "trim"])
        lamps = []
        for side in (1, -1):
            lamps += [("front", side * (W / 2 - 0.3), 0.72, (0.32, 0.14), "lamp_clear"),
                      ("front", side * (W / 2 - 0.1), 0.72, 0.1, "lamp_amber"),
                      ("back", side * (W / 2 - 0.2), 1.05, (0.16, 0.3), "lamp_red"),
                      ("back", side * (W / 2 - 0.2), 1.35, (0.16, 0.13), "lamp_amber")]
        ws = (1.2, body_h - 0.42, 0.1) if coach else (0.78, body_h - 0.42, 0.08)
        b.part("body")
        b.body("body", {"width": W, "length": Lb, "height": body_h, "floor": floor,
                        "roof_radius": 0.35 if coach else 0.25, "windshield": ws,
                        "rear_window": (H * 0.62, body_h - 0.35) if coach else (body_h * 0.6, body_h - 0.35),
                        "doors": doors, "lamps": lamps}, (0, 0, 0), pockets,
               {"axles": [_r(Y(a)) for a in axles], "radius": _r(r + 0.08), "depth": 0.75 if dual else 0.45})
        b.glass.append("body")
        if not coach:
            b.box("body", "body", (0, Y(L * 0.42), body_h + 0.1), (1.9, 2.6, 0.24))
        for y in (Y(0.07), Y(L - 0.07)):
            b.box("body", "trim", (0, y, max(0.52, floor - 0.05)), (W - 0.06, 0.16, 0.34))
        for side in (1, -1):  # the tall mirrors on their arms
            root = (side * (W / 2 - 0.05), Y(0.12), body_h - 0.35)
            tip = (side * (W / 2 + 0.14), Y(-0.28), body_h - 0.6)
            b.tube("body", "trim", [root, tip], 0.025, 6)
            b.box("body", "trim", (tip[0], tip[1], tip[2] - 0.18), (0.2, 0.05, 0.36))
        road_wheels(b, Y, axles, r, tw, xw, dual, style, "body", floor)
    elif row["nose"] == "hood":
        _hooded(b, s, row, Y, axles, r, tw, xw, dual, style)
    else:
        _cab_over(b, s, row, Y, axles, r, tw, xw, dual, style, total)
    return b


def _hooded(b, s, row, Y, axles, r, tw, xw, dual, style):
    kind = s["type"]
    L, W, H, floor, hood = s["length"], s["width"], s["height"], s["floor"], s["hood"]
    fo = s["front_overhang"]
    top = HOOD_TOP[kind]
    h0 = 0.12
    b.facts["hood"] = _r(hood)
    b.facts["hood_range"] = row["hood"]
    b.facts["hood_offset"] = 0.13  # the bumper in front of it
    hood_floor = max(floor, r * 1.25) if kind == "school_bus" else floor
    b.part("hood")
    mid = h0 + hood / 2
    lamps = []
    for side in (1, -1):
        if kind == "school_bus":
            lamps.append((side * W * 0.3, hood_floor + 0.32, 0.2, "lamp_clear"))
        else:
            lamps.append((side * W * 0.34, top - 0.22, (0.3, 0.13), "lamp_clear"))
    gh = (top - 0.12 - hood_floor) * 0.55
    b.hood("hood", {"width": _r(W * 0.9), "length": _r(hood), "height": _r(top), "floor": _r(hood_floor),
                    "nose_height": _r(top - (0.14 if kind == "school_bus" else 0.1)),
                    "grille": (_r(W * 0.42), _r(gh), _r(hood_floor + gh / 2 + 0.06)), "lamps": lamps},
           (0, Y(mid), 0), {"axles": [_r(fo - mid)], "radius": _r(r + 0.08), "depth": 0.45})
    b.box("hood", "trim", (0, Y(0.08), hood_floor + 0.05), (W * 0.96, 0.18, 0.24))
    start = h0 + hood - 0.03
    if kind == "pickup":
        cab = 2.3
        _pickup(b, s, Y, start, cab, top, axles, r)
        road_wheels(b, Y, axles[:1], r, tw, xw, False, style, "hood", hood_floor)
        road_wheels(b, Y, axles[1:], r, tw, xw, False, style, "bed", floor, start=2)
        b.axles.sort(key=lambda a: a["y"])
        return
    Lb = L - 0.1 - start
    yc = Y(start + Lb / 2)
    loc = lambda v: Y(v) - yc  # a distance from the front -> the body's own y
    pockets, doors, lamps = [], [], []
    roof = {"school_bus": 0.3, "van": 0.16, "minibus": 0.18}[kind]
    if kind == "school_bus":
        door = (loc(start + 0.48), 0.78)
        doors.append(("right", _r(door[0]), door[1], _r(floor + 0.02), _r(H - 0.32)))
        doors.append(("back", 0.0, 0.9, _r(floor + 0.05), _r(H - 0.34)))
        pockets += side_windows(-Lb / 2 + 0.2, Lb / 2 - 0.35, floor + 0.68, floor + 1.42, [door], pitch=0.86)
        for face in ("front", "back"):
            for side in (1, -1):
                lamps.append((face, side * (W / 2 - 0.24), H - 0.17, 0.16, "lamp_red"))
                lamps.append((face, side * (W / 2 - 0.5), H - 0.17, 0.16, "lamp_amber"))
        lamps += [("back", side * (W / 2 - 0.22), floor + 0.25, 0.18, "lamp_red") for side in (1, -1)]
    else:
        sliding = (loc(start + 1.5), 1.25)
        doors.append(("right", _r(sliding[0]), sliding[1], _r(floor + 0.05), _r(H - 0.32), kind == "minibus"))
        for side in (1, -1):
            doors.append(("back", _r(side * 0.45), 0.86, _r(floor + 0.05), _r(H - 0.3)))
            lamps.append(("back", side * (W / 2 - 0.1), floor + 0.55, (0.12, 0.42), "lamp_red"))
        front_win = (loc(start + 0.45), 0.72)
        if kind == "minibus":
            pockets += side_windows(-Lb / 2 + 0.12, Lb / 2 - 0.25, top + 0.12, H - 0.36, [sliding], pitch=1.0)
        else:
            for face in ("left", "right"):
                pockets.append([face, (front_win[0], (top + 0.1 + H - 0.38) / 2, front_win[1], H - 0.48 - top, 0.05),
                                0.035, "glass"])
    if "body" not in b.parts:
        b.part("body")
    b.body("body", {"width": W, "length": _r(Lb), "height": H, "floor": floor, "roof_radius": roof,
                    "windshield": (_r(top + 0.04), _r(H - 0.24), 0.1), "doors": doors, "lamps": lamps},
           (0, yc, 0), pockets, {"axles": [_r(Y(a) - yc) for a in axles], "radius": _r(r + 0.08),
                                 "depth": 0.75 if dual else 0.45})
    if kind == "school_bus":
        for z in (floor + 0.1, floor + 0.42, H - 0.95):
            for side in (1, -1):
                b.box("body", "accent", (side * (W / 2 - 0.005), yc, z), (0.04, Lb - 0.3, 0.07))
    b.glass.append("body")
    b.box("body", "trim", (0, Y(L - 0.08), floor + 0.08), (W * 0.96, 0.16, 0.24))
    mirrors(b, "body", W / 2, Y(start + 0.1), top + 0.55)
    road_wheels(b, Y, axles[:1], r, tw, xw, False, style, "hood", hood_floor)
    road_wheels(b, Y, axles[1:], r, tw, xw, dual, style, "body", floor, start=2)


def _pickup(b, s, Y, start, cab, top, axles, r):
    L, W, H, floor = s["length"], s["width"], s["height"], s["floor"]
    yc = Y(start + cab / 2)
    pockets = []
    for face in ("left", "right"):
        for rect in window_row(-cab / 2 + 0.25, cab / 2 - 0.2, top + 0.1, H - 0.14, count=2, gap=0.12):
            pockets.append([face, rect, 0.035, "glass"])
    doors = [(face, _r(c), 0.98, _r(floor + 0.08), _r(top + 0.05), False)
             for face in ("left", "right") for c in (-cab / 2 + 0.68, cab / 2 - 0.55)]
    b.part("body")
    b.body("body", {"width": W, "length": cab, "height": H, "floor": floor, "roof_radius": 0.14,
                    "windshield": (_r(top + 0.06), _r(H - 0.12), 0.12), "rear_window": (_r(top + 0.12), _r(H - 0.16)),
                    "doors": doors}, (0, yc, 0), pockets)
    b.glass.append("body")
    mirrors(b, "body", W / 2, Y(start + 0.15), top + 0.3, reach=0.16)
    bed0 = start + cab - 0.01
    bl = L - 0.1 - bed0
    yb = Y(bed0 + bl / 2)
    b.part("bed")
    b.body("bed", {"width": W, "length": _r(bl), "height": _r(top + 0.06), "floor": floor, "roof_radius": 0.04,
                   "lamps": [("back", side * (W / 2 - 0.08), top - 0.2, (0.1, 0.34), "lamp_red") for side in (1, -1)]},
           (0, yb, 0), [["top", (0.0, 0.0, W - 0.16, bl - 0.16, 0.02), 0.48, "trim"]],
           {"axles": [_r(Y(axles[-1]) - yb)], "radius": _r(r + 0.08), "depth": 0.45})
    b.box("bed", "trim", (0, Y(L - 0.08), floor + 0.1), (W * 0.96, 0.16, 0.22))
    b.parts["bed"]["attach"] = ["body"]


def _cab_over(b, s, row, Y, axles, r, tw, xw, dual, style, total):
    kind = s["type"]
    L, W, H, floor = s["length"], s["width"], s["height"], s["floor"]
    cab, ch, fo = s["cab"], s["cab_height"], s["front_overhang"]
    cf = 0.95
    crew = kind == "fire_engine"
    loc = lambda v: Y(v) - Y(cab / 2)
    door_c = [-cab / 2 + 0.78] + ([-cab / 2 + 1.9] if crew else [])
    doors, pockets = [], []
    for face in ("left", "right"):
        for c in door_c:
            doors.append((face, _r(c), 0.9, _r(cf + 0.08), _r(cf + 0.82), False))
            pockets.append([face, (_r(c), _r((cf + 0.9 + ch - 0.32) / 2), 0.82, _r(ch - 0.32 - cf - 0.9), 0.05),
                            0.035, "glass"])
    pockets.append(["front", (0.0, cf + 0.45, W * 0.55, 0.36, 0.03), 0.03, "trim"])
    lamps = []
    for side in (1, -1):
        lamps += [("front", side * (W / 2 - 0.32), cf + 0.14, (0.3, 0.15), "lamp_clear"),
                  ("front", side * (W / 2 - 0.1), cf + 0.14, 0.1, "lamp_amber")]
    b.part("cab")
    b.body("cab", {"width": W, "length": cab, "height": ch, "floor": cf, "roof_radius": 0.14,
                   "windshield": (_r(cf + 0.82), _r(ch - 0.26), 0.12), "doors": doors, "lamps": lamps},
           (0, Y(cab / 2), 0), pockets, {"axles": [_r(loc(fo))], "radius": _r(r + 0.08), "depth": 0.45})
    b.glass.append("cab")
    mirrors(b, "cab", W / 2, Y(0.25), ch - 0.45)
    b.part("chassis")
    end = L - 0.15
    for side in (1, -1):
        b.box("chassis", "trim", (side * 0.43, Y((0.2 + end) / 2), floor - 0.15), (0.09, end - 0.2, 0.3))
    bump_top = max(cf, floor - 0.3) + 0.04
    b.box("chassis", "trim", (0, Y(0.16), (0.35 + bump_top) / 2), (W - 0.04, 0.3, bump_top - 0.35))
    b.box("chassis", "trim", (0, Y(cab / 2), floor - 0.15), (0.95, 0.3, 0.3))
    tank_y0, tank_y1 = cab + 0.25, min(cab + 1.35, axles[-1] - r - 0.25)
    if tank_y1 - tank_y0 > 0.5:
        b.cyl("chassis", "metal", (-(W / 2 - 0.32), Y(tank_y0), floor - 0.5), (-(W / 2 - 0.32), Y(tank_y1), floor - 0.5), 0.28)
        b.box("chassis", "metal", (-(0.43 + (W / 2 - 0.32 - 0.43) / 2), Y((tank_y0 + tank_y1) / 2), floor - 0.2),
              (W / 2 - 0.32 - 0.43 + 0.1, 0.3, 0.2))
    load = row.get("load")
    rear_parent = "chassis"
    if load == "box":
        bl = L - 0.05 - (cab + 0.25)
        yb = Y(cab + 0.25 + bl / 2)
        b.part("cargo_box", parent="chassis")
        b.body("cargo_box", {"width": W, "length": _r(bl), "height": H, "floor": _r(floor - 0.01), "roof_radius": 0.05,
                             "doors": [("back", _r(side * 0.6), 1.15, _r(floor + 0.08), _r(H - 0.1), False) for side in (1, -1)],
                             "lamps": [("back", side * (W / 2 - 0.15), floor + 0.25, (0.14, 0.2), "lamp_red") for side in (1, -1)]},
               (0, yb, 0))
        b.box("chassis", "trim", (0, Y(L - 0.2), 0.52), (W - 0.2, 0.12, 0.14))
        for side in (1, -1):
            b.box("chassis", "trim", (side * 0.43, Y(L - 0.2), (0.52 + floor) / 2), (0.08, 0.1, floor - 0.52))
    elif load == "tipper":
        bl = L - 0.12 - (cab + 0.3)
        top = min(H, floor + 1.5)
        b.box("chassis", "trim", (0, Y(cab + 0.3 + bl / 2), floor + 0.05), (1.0, bl, 0.1))
        hinge = (0, Y(L - 0.25), floor + 0.1)
        b.part("tipping_bed", at=hinge, parent="chassis")
        yb = Y(cab + 0.3 + bl / 2)
        b.body("tipping_bed", {"width": W, "length": _r(bl), "height": _r(top), "floor": _r(floor + 0.1), "roof_radius": 0.05,
                               "lamps": [("back", side * (W / 2 - 0.15), floor + 0.3, (0.14, 0.18), "lamp_red") for side in (1, -1)]},
               (0, yb, 0), [["top", (0.0, 0.0, W - 0.16, bl - 0.16, 0.05), _r(top - floor - 0.3), "body"]])
        b.box("tipping_bed", "body", (0, Y(cab + 0.12), top - 0.04), (W - 0.3, 0.42, 0.08))
        b.facts["hinge"] = _pt(hinge)
    elif load == "lockers":
        bl = L - 0.05 - (cab + 0.12)
        hb = ch + 0.05
        yb = Y(cab + 0.12 + bl / 2)
        pockets = []
        n = 3
        lockers = []
        for face in ("left", "right"):
            for rect in window_row(-bl / 2 + 0.15, bl / 2 - 0.15, floor + 0.25, hb - 0.15, count=n, gap=0.12):
                lockers.append((face, _r(rect[0]), _r(rect[2]), _r(rect[1] - rect[3] / 2), _r(rect[1] + rect[3] / 2), False))
        b.part("equipment_body", parent="chassis")
        b.body("equipment_body", {"width": W, "length": _r(bl), "height": _r(hb), "floor": _r(floor - 0.01), "roof_radius": 0.05,
                                  "doors": lockers,  # the locker shutters: the kit's door panels, slot "door"
                                  "lamps": [("back", side * (W / 2 - 0.15), floor + 0.3, (0.14, 0.2), "lamp_red") for side in (1, -1)]},
               (0, yb, 0), pockets)
        b.part("ladder", at=(0, yb, hb), parent="equipment_body")
        lad0, lad1 = Y(cab * 0.35), Y(L - 0.25)
        for side in (1, -1):
            b.box("ladder", "metal", (side * 0.26, (lad0 + lad1) / 2, hb + 0.3), (0.06, lad1 - lad0, 0.1))
        k = 0
        y = lad0 + 0.15
        while y < lad1 - 0.1:
            b.box("ladder", "metal", (0, y, hb + 0.3), (0.5, 0.035, 0.035))
            y += 0.3
            k += 1
        for y in (yb - bl * 0.3, yb + bl * 0.35):
            b.box("ladder", "metal", (0, y, hb + 0.18), (0.62, 0.08, 0.4))
        b.part("light_bar", parent="cab")
        b.box("light_bar", "beacon", (0, Y(cab * 0.3), ch + 0.04), (W * 0.7, 0.24, 0.12))
    elif load == "trailer":
        s_fw = s["front_overhang"] + s["wheelbase"] - 0.45
        b.cyl("chassis", "metal", (0, Y(s_fw), floor), (0, Y(s_fw), floor + 0.16), 0.45)
        if s.get("trailer"):
            t0 = s_fw - 1.6
            Lt = s["trailer_length"]
            tf = floor + 0.16
            king = (0, Y(s_fw), tf)
            b.part("trailer", at=king, parent="chassis")
            yt = Y(t0 + Lt / 2)
            b.body("trailer", {"width": 2.55, "length": _r(Lt), "height": 4.0, "floor": _r(tf - 0.01), "roof_radius": 0.05,
                               "doors": [("back", _r(side * 0.62), 1.2, _r(tf + 0.06), 3.9, False) for side in (1, -1)],
                               "lamps": [("back", side * 1.1, tf + 0.15, (0.16, 0.2), "lamp_red") for side in (1, -1)]},
                   (0, yt, 0))
            t_axles = [t0 + Lt - 1.45 - 1.31 * k for k in (2, 1, 0)]
            for side in (1, -1):
                b.box("trailer", "metal", (side * 0.9, Y(t0 + 2.4), (0.32 + tf) / 2 + 0.01), (0.12, 0.12, tf - 0.32 + 0.02))
                b.box("trailer", "metal", (side * 0.9, Y(t0 + 2.4), 0.3), (0.3, 0.3, 0.04))
            b.box("trailer", "trim", (0, Y(t0 + Lt - 0.15), 0.55), (2.3, 0.12, 0.14))
            for side in (1, -1):
                b.box("trailer", "trim", (side * 0.6, Y(t0 + Lt - 0.15), (0.55 + tf) / 2), (0.08, 0.1, tf - 0.55 + 0.02))
            road_wheels(b, Y, t_axles, r, tw, xw, True, style, "trailer", tf, start=len(axles) + 1)
    road_wheels(b, Y, axles, r, tw, xw, dual, style, "chassis", floor - 0.3)
    b.axles.sort(key=lambda a: a["y"])


# --- two wheels -------------------------------------------------------------------------------

def spoked_wheel(b, part, centre, R, tyre, spokes, hub_w, rim_depth, slot_rim="rim", cast=False):
    """A wire-spoked wheel in the YZ plane about `centre` (axle along X): tyre, rim, hub and spokes."""
    x, y, z = centre
    seg = b.seg
    tyre_r = tyre / 2
    ring = [(R - tyre_r + tyre_r * math.cos(2 * math.pi * k / 10), tyre_r * math.sin(2 * math.pi * k / 10)) for k in range(10)]
    b.lathe(part, "tyre", [(a, bb) for a, bb in ring], (x, y, z), "x", closed=True, seg=seg)
    rim_out = R - tyre + 0.006
    rim_in = rim_out - rim_depth
    hw = max(0.011, tyre * 0.32)
    b.lathe(part, slot_rim, [(rim_in, -hw * 0.8), (rim_out, -hw), (rim_out, hw), (rim_in, hw * 0.8)], (x, y, z), "x",
            closed=True, seg=seg)
    hub_r = 0.022 if tyre < 0.08 else 0.06
    b.lathe(part, "metal", [(0, -hub_w / 2), (hub_r, -hub_w / 2), (hub_r * 1.5, -hub_w / 2 + 0.008),
                            (hub_r * 1.5, -hub_w / 2 + 0.016), (hub_r, -hub_w / 2 + 0.02), (hub_r, hub_w / 2 - 0.02),
                            (hub_r * 1.5, hub_w / 2 - 0.016), (hub_r * 1.5, hub_w / 2 - 0.008), (hub_r, hub_w / 2),
                            (0, hub_w / 2)], (x, y, z), "x", seg=12)
    if cast:
        for k in range(spokes):
            a = 2 * math.pi * (k + 0.25) / spokes
            p0 = (y + hub_r * 1.2 * math.cos(a), z + hub_r * 1.2 * math.sin(a))
            p1 = (y + (rim_in + 0.01) * math.cos(a), z + (rim_in + 0.01) * math.sin(a))
            b.beam(part, slot_rim, [p0, p1], x, 0.03, [0.05, 0.035])
        return
    if not b.full:
        b.lathe(part, "metal", [(hub_r, -0.004), (rim_in + 0.004, -0.002), (rim_in + 0.004, 0.002), (hub_r, 0.004)],
                (x, y, z), "x", closed=True, seg=seg)
        return
    flange = hub_w / 2 - 0.012
    for k in range(spokes):
        a = 2 * math.pi * k / spokes
        side = 1 if k % 2 else -1
        lead = 2 * math.pi * (3 if k % 4 < 2 else -3) / spokes
        p0 = (x + side * flange, y + hub_r * 1.4 * math.cos(a), z + hub_r * 1.4 * math.sin(a))
        p1 = (x + side * 0.003, y + (rim_in + 0.006) * math.cos(a + lead), z + (rim_in + 0.006) * math.sin(a + lead))
        b.tube(part, "metal", [p0, p1], 0.0022 if tyre < 0.08 else 0.0035, 4)


def two_wheels_plan(b, s):
    kind = s["type"]
    row = types()[kind]
    wb = s["wheelbase"]
    if row["kind"] == "pedal":
        return _bicycle(b, s, kind == "mountain_bike")
    return _motorbike(b, s, row.get("style"))


def _axis(ha):
    a = math.radians(ha)
    return (math.cos(a), math.sin(a))  # up and back along the steering axis, in (y, z)


def _steer(front, ha, offset, length):
    """Points on the steering axis: (where it passes the fork's foot, the lower crown) in (y, z)."""
    ay, az = _axis(ha)
    q0 = (front[0] + offset * az, front[1] - offset * ay)  # behind the axle by the fork offset
    return q0, (q0[0] + length * ay, q0[1] + length * az)


def _bicycle(b, s, mtb):
    wb, R = s["wheelbase"], s["wheel"] / 2
    yf, yr = -wb / 2, wb / 2
    tyre = s["tyre"]
    ha, sa = s["head_angle"], s["seat_angle"]
    bb_h = s["bb_height"]
    cs = 0.435 if mtb else 0.41
    drop = R - bb_h
    bb = (yr - math.sqrt(max(0.05, cs * cs - drop * drop)), bb_h)
    sd = (math.cos(math.radians(sa)), math.sin(math.radians(sa)))
    st_len = 0.44 if mtb else 0.53
    st_top = (bb[0] + st_len * sd[0], bb[1] + st_len * sd[1])
    fork_len = 0.55 if mtb else 0.37
    q0, crown = _steer((yf, R), ha, 0.044, fork_len)
    ay, az = _axis(ha)
    ht_len = 0.11 if mtb else 0.14
    hb = (crown[0] + 0.01 * ay, crown[1] + 0.01 * az)
    ht = (hb[0] + ht_len * ay, hb[1] + ht_len * az)
    saddle_z = s["saddle_height"]
    t = (saddle_z - 0.06 - bb[1]) / sd[1]
    saddle = (bb[0] + t * sd[0], bb[1] + t * sd[1])
    b.facts["head_angle"] = s["head_angle"]
    P = lambda yz, x=0.0: (x, yz[0], yz[1])
    b.part("frame")
    dt_r = 0.025 if mtb else 0.019
    b.tube("frame", "body", [P(ht), P(hb)], 0.022, 10)
    b.tube("frame", "body", [P((ht[0] - 0.02 * ay, ht[1] - 0.02 * az)), P(st_top)], 0.018 if mtb else 0.015, 8)
    b.tube("frame", "body", [P((hb[0] + 0.03 * ay, hb[1] + 0.03 * az)), P(bb)], dt_r, 8)
    b.tube("frame", "body", [P(bb), P((st_top[0] + 0.02 * sd[0], st_top[1] + 0.02 * sd[1]))], 0.016, 8)
    b.cyl("frame", "body", (-0.036, bb[0], bb[1]), (0.036, bb[0], bb[1]), 0.022)
    for side in (1, -1):
        b.tube("frame", "body", [(side * 0.03, bb[0], bb[1]), (side * 0.066, yr, R)], 0.01, 6)
        b.tube("frame", "body", [(side * 0.02, st_top[0] - 0.03 * sd[0], st_top[1] - 0.03 * sd[1]), (side * 0.066, yr, R)], 0.008, 6)
    b.cyl("frame", "metal", (-0.07, yr, R), (0.07, yr, R), 0.007, seg=8)
    b.tube("frame", "metal", [P(st_top), P(saddle)], 0.0135, 8)
    b.loft("frame", "seat", [{"at": saddle[0] - 0.14, "width": 0.045, "height": 0.035, "lift": saddle[1] + 0.02},
                             {"at": saddle[0] - 0.02, "width": 0.09, "height": 0.05, "lift": saddle[1] + 0.018},
                             {"at": saddle[0] + 0.1, "width": 0.15, "height": 0.06, "lift": saddle[1] + 0.02}], "y", 12)
    b.part("fork", at=P(hb), attach=["frame"])
    steer_top = (ht[0] + 0.03 * ay, ht[1] + 0.03 * az)
    b.tube("fork", "metal", [P(crown), P(steer_top)], 0.0145, 8)
    b.cyl("fork", "body", (-0.05, crown[0], crown[1]), (0.05, crown[0], crown[1]), 0.022, seg=8)
    for side in (1, -1):
        mid = (q0[0] + 0.5 * (crown[0] - q0[0]) - 0.01, q0[1] + 0.5 * (crown[1] - q0[1]))
        b.tube("fork", "body" if not mtb else "metal",
               [(side * 0.048, crown[0], crown[1]), (side * 0.05, mid[0], mid[1]), (side * 0.052, yf, R)],
               0.018 if mtb else 0.011, 8)
    b.cyl("fork", "metal", (-0.055, yf, R), (0.055, yf, R), 0.007, seg=8)
    stem_end = (steer_top[0] - 0.09, steer_top[1] + 0.03)
    b.tube("fork", "trim", [P(steer_top), P(stem_end)], 0.016, 8)
    bw = s["bar_width"]
    if mtb or bw > 0.5:
        b.tube("fork", "trim", [(-bw / 2, stem_end[0] + 0.02, stem_end[1] + 0.02), (-0.08, stem_end[0], stem_end[1]),
                                (0.08, stem_end[0], stem_end[1]), (bw / 2, stem_end[0] + 0.02, stem_end[1] + 0.02)], 0.012, 8)
        for side in (1, -1):
            b.cyl("fork", "tyre", (side * (bw / 2 - 0.13), stem_end[0] + 0.02, stem_end[1] + 0.02),
                  (side * bw / 2, stem_end[0] + 0.02, stem_end[1] + 0.02), 0.017, seg=8)
    else:
        for side in (1, -1):
            hx = side * bw / 2
            b.tube("fork", "trim", [(-side * 0.02, stem_end[0], stem_end[1]), (hx, stem_end[0], stem_end[1]),
                                    (hx, stem_end[0] - 0.07, stem_end[1] - 0.03), (hx, stem_end[0] - 0.06, stem_end[1] - 0.12),
                                    (hx, stem_end[0] + 0.02, stem_end[1] - 0.14)], 0.012, 8)
    b.part("front_wheel", at=(0, yf, R), parent="fork")
    spoked_wheel(b, "front_wheel", (0, yf, R), R, tyre, 24 if not mtb else 32, 0.1, 0.03)
    b.part("rear_wheel", at=(0, yr, R), parent="frame")
    spoked_wheel(b, "rear_wheel", (0, yr, R), R, tyre, 28 if not mtb else 32, 0.13, 0.03)
    b.lathe("rear_wheel", "metal", [(0.02, 0), (0.05, 0), (0.05, 0.03), (0.02, 0.03)], (0.025, yr, R), "x", closed=True, seg=16)
    b.part("cranks", at=P(bb), parent="frame")
    b.cyl("cranks", "metal", (-0.07, bb[0], bb[1]), (0.07, bb[0], bb[1]), 0.012, seg=8)
    b.lathe("cranks", "metal", [(0.06, 0), (0.105, 0), (0.105, 0.005), (0.06, 0.005)], (0.045, bb[0], bb[1]), "x", closed=True, seg=b.seg)
    for side, ang in ((1, -60), (-1, 120)):
        tip = rotate2((bb[0] + 0.17, bb[1]), bb, ang)
        b.beam("cranks", "metal", [bb, tip], side * 0.075, 0.014, 0.032)
        b.box("cranks", "trim", (side * 0.125, tip[0], tip[1]), (0.09, 0.06, 0.02))
    b.axles = [{"y": _r(yf), "ground": 0.0, "parts": ["front_wheel"], "radius": _r(R)},
               {"y": _r(yr), "ground": 0.0, "parts": ["rear_wheel"], "radius": _r(R)}]
    b.facts["nose_range"] = None
    return b


def _motorbike(b, s, style):
    wb, D = s["wheelbase"], s["wheel"]
    Rf = D / 2
    Rr = D / 2 * (0.95 if style in ("dirt", "cruiser") else 1.0)
    yf, yr = -wb / 2, wb / 2
    tf, tr = s["tyre"], s["rear_tyre"]
    W = s["width"]
    seat_h = s["seat_height"]
    ha = s["head_angle"]
    fork_len = {"fairing": 0.6, "cruiser": 0.64, "dirt": 0.76, "scooter": 0.42}[style]
    q0, crown = _steer((yf, Rf), ha, 0.03 if style != "cruiser" else 0.045, fork_len)
    ay, az = _axis(ha)
    top = (crown[0] + 0.14 * ay, crown[1] + 0.14 * az)
    sa_len = wb * (0.43 if style != "scooter" else 0.36)
    pivot = (yr - sa_len, Rr + (0.07 if style == "fairing" else 0.13 if style == "dirt" else 0.02))
    gc = {"fairing": 0.13, "cruiser": 0.12, "dirt": 0.33, "scooter": 0.14}[style]
    P = lambda yz, x=0.0: (x, yz[0], yz[1])
    b.part("frame")
    b.facts["head_angle"] = ha
    # engine
    e0 = yf + Rf + 0.08
    e1 = pivot[0] - 0.02
    if style == "scooter":
        e0, e1 = pivot[0] - 0.05, yr - 0.08
    ew = {"fairing": 0.36, "cruiser": 0.34, "dirt": 0.26, "scooter": 0.28}[style]
    eh = {"fairing": 0.4, "cruiser": 0.32, "dirt": 0.32, "scooter": 0.26}[style]
    if style != "scooter":
        b.box("frame", "metal", (0, (e0 + e1) / 2, gc + eh / 2), (ew, e1 - e0, eh))
        b.cyl("frame", "metal", (-ew / 2 - 0.03, (e0 + e1) / 2 + 0.05, gc + eh * 0.45), (ew / 2 + 0.03, (e0 + e1) / 2 + 0.05, gc + eh * 0.45), 0.11, seg=16)
    if style == "cruiser":
        base = ((e0 + e1) / 2, gc + eh)
        for ang in (-22.5, 22.5):
            tipp = rotate2((base[0], base[1] + 0.36), base, ang)
            b.beam("frame", "metal", [base, tipp], 0, 0.2, 0.19)
            b.beam("frame", "chrome", [tipp, rotate2((base[0], base[1] + 0.42), base, ang)], 0, 0.22, 0.21)
    elif style in ("fairing", "dirt"):
        head0 = ((e0 + e1) / 2 - 0.02, gc + eh - 0.02)
        head1 = (head0[0] - (0.1 if style == "fairing" else 0.04), head0[1] + (0.2 if style == "fairing" else 0.24))
        b.beam("frame", "metal", [head0, head1], 0, ew * (0.85 if style == "fairing" else 0.6), 0.22)
    # frame tubes or spars
    if style == "fairing":
        for side in (1, -1):
            b.beam("frame", "metal", [crown, ((crown[0] + pivot[0]) / 2, crown[1] - 0.02), (pivot[0], pivot[1] + 0.06)],
                   side * 0.15, 0.05, [0.12, 0.16, 0.12])
    elif style in ("cruiser", "dirt"):
        back = (yr - 0.25, seat_h - 0.08)
        b.tube("frame", "metal", [P(top), P(back)], 0.022, 8)
        for side in (1, -1):
            b.tube("frame", "metal", [(side * 0.03, crown[0], crown[1]), (side * 0.12, e0 - 0.02, gc + 0.04),
                                      (side * 0.12, pivot[0], gc + 0.04), (side * 0.11, pivot[0], pivot[1])], 0.018, 8)
            b.tube("frame", "metal", [(side * 0.11, pivot[0], pivot[1]), (side * 0.07, back[0], back[1])], 0.016, 8)
    b.tube("frame", "metal", [P(crown), P(top)], 0.035, 12)
    b.cyl("frame", "metal", (-0.13, pivot[0], pivot[1]), (0.13, pivot[0], pivot[1]), 0.025, seg=10)
    # tank, seat, tail
    tank0, tank1 = top[0] + 0.06, top[0] + 0.5
    tz = top[1] + (0.02 if style == "fairing" else -0.02)
    if style == "scooter":
        floor_z = 0.3
        b.box("frame", "body", (0, (crown[0] + pivot[0]) / 2 + 0.12, floor_z), (0.36, pivot[0] - crown[0] + 0.05, 0.1))
        b.loft("frame", "body", [{"at": crown[0] - 0.02, "width": 0.36, "height": top[1] - floor_z + 0.1, "lift": (top[1] + floor_z) / 2, "exponent": 3},
                                 {"at": crown[0] + 0.12, "width": 0.4, "height": top[1] - floor_z, "lift": (top[1] + floor_z) / 2, "exponent": 3}], "y", 16)
        b.loft("frame", "body", [{"at": pivot[0] - 0.08, "width": 0.3, "height": 0.36, "lift": seat_h - 0.22, "exponent": 2.6},
                                 {"at": pivot[0] + 0.25, "width": 0.46, "height": 0.5, "lift": seat_h - 0.27, "exponent": 2.6},
                                 {"at": yr + 0.2, "width": 0.3, "height": 0.34, "lift": seat_h - 0.2, "exponent": 2.6}], "y", 16)
        b.loft("frame", "seat", [{"at": pivot[0] - 0.05, "width": 0.26, "height": 0.08, "lift": seat_h - 0.03},
                                 {"at": pivot[0] + 0.35, "width": 0.3, "height": 0.1, "lift": seat_h - 0.03},
                                 {"at": yr + 0.12, "width": 0.22, "height": 0.08, "lift": seat_h - 0.03}], "y", 12)
        b.box("frame", "lamp_red", (0, yr + 0.2, seat_h - 0.22), (0.14, 0.04, 0.06))
    else:
        tw_ = {"fairing": 0.38, "cruiser": 0.36, "dirt": 0.26}[style]
        b.loft("frame", "body", [{"at": tank0, "width": tw_ * 0.7, "height": 0.16, "lift": tz - 0.06},
                                 {"at": (tank0 + tank1) / 2, "width": tw_, "height": 0.28, "lift": tz - 0.1},
                                 {"at": tank1, "width": tw_ * 0.6, "height": 0.16, "lift": seat_h - 0.02}], "y", 16)
        seat1 = yr - (0.05 if style == "fairing" else 0.0 if style == "dirt" else 0.25)
        b.loft("frame", "seat", [{"at": tank1 - 0.04, "width": 0.24, "height": 0.08, "lift": seat_h - 0.03},
                                 {"at": (tank1 + seat1) / 2, "width": 0.3 if style != "dirt" else 0.2, "height": 0.1, "lift": seat_h - 0.03},
                                 {"at": seat1, "width": 0.2, "height": 0.08, "lift": seat_h + (0.06 if style == "fairing" else 0.0)}], "y", 12)
        if style == "fairing":
            b.loft("frame", "body", [{"at": seat1 - 0.3, "width": 0.24, "height": 0.16, "lift": seat_h - 0.08},
                                     {"at": seat1 + 0.1, "width": 0.16, "height": 0.14, "lift": seat_h + 0.02}], "y", 12)
            b.box("frame", "lamp_red", (0, seat1 + 0.1, seat_h + 0.02), (0.12, 0.04, 0.05))
        else:
            b.box("frame", "lamp_red", (0, seat1 + 0.02, seat_h - 0.03), (0.1, 0.06, 0.05))
        b.facts["tank"] = _r(tank1 - tank0)
    if style == "fairing":
        nose = max(crown[0] - 0.34, yf + 0.02)
        b.loft("frame", "body", [{"at": nose, "width": 0.2, "height": 0.2, "lift": top[1] - 0.06, "exponent": 2.2},
                                 {"at": crown[0] - 0.12, "width": 0.56, "height": 0.48, "lift": top[1] - 0.18, "exponent": 2.6},
                                 {"at": crown[0] + 0.25, "width": W * 0.88, "height": 0.62, "lift": top[1] - 0.3, "exponent": 2.8},
                                 {"at": (e0 + e1) / 2 + 0.1, "width": 0.46, "height": 0.42, "lift": gc + 0.32, "exponent": 2.8}], "y", 16)
        b.box("frame", "lamp_clear", (0, nose + 0.005, top[1] - 0.07), (0.16, 0.04, 0.08))
        b.loft("frame", "glass", [{"at": crown[0] - 0.2, "width": 0.3, "height": 0.05, "lift": top[1] + 0.06},
                                  {"at": crown[0] + 0.02, "width": 0.36, "height": 0.08, "lift": top[1] + 0.15}], "y", 12)
        b.glass.append("frame")
        b.facts["nose"] = _r(nose - yf)
        b.facts["nose_range"] = [-0.12, 0.3]
    # exhaust
    if style == "cruiser":
        for k, dz in enumerate((0.0, 0.1)):
            b.tube("frame", "chrome", [(0.16, (e0 + e1) / 2, gc + eh + 0.05 + dz), (0.22, (e0 + e1) / 2 + 0.1, gc + 0.12 + dz),
                                       (0.22, yr + 0.2, gc + 0.14 + dz * 1.5)], 0.032, 10)
    elif style == "dirt":
        b.tube("frame", "metal", [(0.1, e0 + 0.05, gc + eh), (0.14, e0 - 0.05, gc + 0.1), (0.16, pivot[0], gc + 0.18),
                                  (0.16, yr - 0.25, seat_h - 0.2)], 0.022, 8)
        b.cyl("frame", "metal", (0.16, yr - 0.45, seat_h - 0.26), (0.16, yr - 0.05, seat_h - 0.16), 0.055, seg=12)
    elif style == "fairing":
        b.tube("frame", "metal", [(0.05, e0 + 0.02, gc + eh - 0.05), (0.06, e0 - 0.03, gc + 0.04), (0.12, pivot[0] + 0.1, gc + 0.05)], 0.025, 8)
        b.cyl("frame", "metal", (0.16, pivot[0] + 0.05, gc + 0.05), (0.18, pivot[0] + 0.42, gc + 0.16), 0.065, seg=12)
    else:
        b.cyl("frame", "metal", (0.17, pivot[0] + 0.1, 0.2), (0.17, yr + 0.08, 0.26), 0.05, seg=12)
    # pegs
    for side in (1, -1):
        b.cyl("frame", "metal", (side * 0.1, pivot[0] + 0.04, pivot[1] - 0.03), (side * 0.22, pivot[0] + 0.04, pivot[1] - 0.03), 0.012, seg=8)
    # swingarm and rear wheel
    b.part("swingarm", at=P(pivot), parent="frame")
    for side in (1, -1):
        b.beam("swingarm", "metal", [pivot, (yr, Rr)], side * (tr / 2 + 0.035), 0.04, [0.08, 0.05])
    b.cyl("swingarm", "metal", (-(tr / 2 + 0.06), yr, Rr), (tr / 2 + 0.06, yr, Rr), 0.012, seg=8)
    b.tube("frame", "metal", [(0, pivot[0] + 0.05, pivot[1] + 0.1), (0, pivot[0] - 0.08, seat_h - 0.04)], 0.03, 8)
    b.part("rear_wheel", at=(0, yr, Rr), parent="swingarm")
    _moto_wheel(b, "rear_wheel", (0, yr, Rr), Rr, tr, style)
    # fork, bars, front wheel
    b.part("fork", at=P(crown), attach=["frame"])
    fx = tf / 2 + 0.045
    for side in (1, -1):
        b.tube("fork", "chrome" if style == "cruiser" else "metal", [(side * fx, top[0], top[1]), (side * fx, q0[0], q0[1])],
               0.024 if style != "dirt" else 0.026, 10)
    for c in (crown, top):
        b.box("fork", "metal", (0, c[0], c[1]), (2 * fx + 0.06, 0.07, 0.04))
    b.cyl("fork", "metal", (-(fx + 0.01), yf, Rf), (fx + 0.01, yf, Rf), 0.012, seg=8)
    bar_z = top[1] + {"fairing": -0.02, "cruiser": 0.1, "dirt": 0.05, "scooter": 0.08}[style]
    bar_y = top[0] + {"fairing": 0.02, "cruiser": 0.12, "dirt": 0.02, "scooter": 0.04}[style]
    bw = {"fairing": 0.62, "cruiser": W * 0.92, "dirt": W * 0.96, "scooter": W * 0.9}[style]
    b.tube("fork", "metal", [(0, top[0], top[1]), (0, bar_y, bar_z)], 0.016, 8)
    b.tube("fork", "chrome" if style == "cruiser" else "trim",
           [(-bw / 2, bar_y + 0.06, bar_z + 0.02), (-0.1, bar_y, bar_z), (0.1, bar_y, bar_z), (bw / 2, bar_y + 0.06, bar_z + 0.02)], 0.013, 8)
    for side in (1, -1):
        b.cyl("fork", "tyre", (side * (bw / 2 - 0.12), bar_y + 0.05, bar_z + 0.018), (side * bw / 2, bar_y + 0.06, bar_z + 0.02), 0.018, seg=8)
        if style != "dirt":
            b.tube("fork", "trim", [(side * 0.1, bar_y, bar_z), (side * 0.3, bar_y - 0.02, bar_z + 0.18)], 0.007, 6)
            b.box("fork", "trim", (side * 0.31, bar_y - 0.02, bar_z + 0.2), (0.11, 0.03, 0.06))
    if style in ("cruiser", "dirt", "scooter"):
        hl = (top[0] - 0.12, top[1] + (0.0 if style != "scooter" else 0.06))
        if style == "dirt":
            b.box("fork", "body", (0, hl[0] - 0.02, hl[1] - 0.05), (0.24, 0.05, 0.26))
            b.box("fork", "lamp_clear", (0, hl[0] - 0.05, hl[1] - 0.05), (0.1, 0.02, 0.06))
        else:
            b.lathe("fork", "chrome" if style == "cruiser" else "body", [(0, 0), (0.09, 0.0), (0.11, 0.1), (0, 0.12)],
                    (0, hl[0] + 0.06, hl[1]), "-y", seg=16)
            b.lathe("fork", "lamp_clear", [(0, 0), (0.1, 0), (0.1, 0.01), (0, 0.025)], (0, hl[0] - 0.05, hl[1]), "-y", seg=16)
            b.box("fork", "metal", (0, (hl[0] + top[0]) / 2 + 0.03, hl[1] - 0.02), (0.06, top[0] - hl[0] + 0.06, 0.05))
    # fenders
    fa = 0.0 if style != "dirt" else 0.12
    band = arc(yf, Rf, Rf + 0.04 + fa, 35 if style != "dirt" else 60, 150 if style != "dirt" else 130, 10)
    band = [(y, z) for y, z in band]
    b.plate_band("fork", "body", band, 0.008, -(tf / 2 + 0.03), tf / 2 + 0.03, -1)
    lo_b = band[0]
    for side in (1, -1):
        b.box("fork", "metal", (side * (tf / 2 + 0.035), lo_b[0], (lo_b[1] + Rf) / 2), (0.02, 0.03, abs(lo_b[1] - Rf) + 0.02))
    b.part("front_wheel", at=(0, yf, Rf), parent="fork")
    _moto_wheel(b, "front_wheel", (0, yf, Rf), Rf, tf, style, front=True)
    b.axles = [{"y": _r(yf), "ground": 0.0, "parts": ["front_wheel"], "radius": _r(Rf)},
               {"y": _r(yr), "ground": 0.0, "parts": ["rear_wheel"], "radius": _r(Rr)}]
    return b


def _moto_wheel(b, part, centre, R, tyre, style, front=False):
    if style == "dirt":
        spoked_wheel(b, part, centre, R, tyre, 36, 0.12, 0.03, slot_rim="metal")
        return
    rim = 0.6 if style == "cruiser" else 0.7 if style == "fairing" else 0.62
    b.wheel(part, {"radius": _r(R), "width": _r(tyre), "rim_ratio": rim,
                   "style": "spoke" if style != "scooter" else "disc", "spokes": 5 if style != "cruiser" else 9,
                   "segments": b.seg}, (centre[0] + tyre / 2, centre[1], centre[2]), 0)
    if style != "scooter":
        for side in ((1, -1) if front else (-1,)):
            b.lathe(part, "metal", [(R * 0.1, 0), (R * 0.5, 0), (R * 0.5, 0.006), (R * 0.1, 0.006)],
                    (centre[0] + side * (tyre / 2 - 0.005), centre[1], centre[2]), "x" if side > 0 else "-x", closed=True, seg=24)
    b.cyl(part, "metal", (centre[0] - tyre / 2 - 0.02, centre[1], centre[2]), (centre[0] + tyre / 2 + 0.02, centre[1], centre[2]),
          R * 0.12, seg=12)


# --- tracks and arms --------------------------------------------------------------------------

def track_loop(b, part, x0, x1, y0, y1, th, t=0.06, g=0.03, pitch=0.19):
    """A track belt round two end wheels as one closed ring: its inner run sits at z = t + g, the
    grouser tips touch the ground. Returns (inner radius of the ends, centre height)."""
    g = g if b.full else 0.0
    Ri = th / 2 - t - g
    zc = t + g + Ri
    step = pitch / (4 if b.full else 1)
    path = []

    def run(a, bnd, z, ny):
        n = max(1, int(abs(bnd - a) / step))
        for i in range(n):
            path.append(((a + (bnd - a) * i / n, z), (0.0, ny)))

    def turn(cy, a0, a1):
        n = max(4, int(abs(math.radians(a1 - a0)) * Ri / step))
        for i in range(n):
            a = math.radians(a0 + (a1 - a0) * i / n)
            path.append(((cy + Ri * math.cos(a), zc + Ri * math.sin(a)), (math.cos(a), math.sin(a))))

    run(y0, y1, zc - Ri, -1.0)
    turn(y1, -90, 90)
    run(y1, y0, zc + Ri, 1.0)
    turn(y0, 90, 270)
    rings, length = [], 0.0
    prev = None
    for (p, n) in path:
        if prev is not None:
            length += math.hypot(p[0] - prev[0], p[1] - prev[1])
        prev = p
        thick = t + (g if (length % pitch) < pitch * 0.3 else 0.0)
        o = (p[0] + n[0] * thick, p[1] + n[1] * thick)
        rings.append([(x0, p[0], p[1]), (x1, p[0], p[1]), (x1, o[0], o[1]), (x0, o[0], o[1])])
    b.ring(part, "track", rings)
    return Ri, zc


def bucket_shape(b, part, pin, angle, width, radius, x, slot="body"):
    """An excavator's bucket on its pin: side plates, the curved back, the top plate and the teeth,
    turned `angle` degrees about the pin (positive curls it toward the machine). pin is (y, z)."""
    k = radius / 1.486
    shell = [(-0.18, 0.22), (-0.42, -0.35), (-0.3, -0.95), (0.1, -1.3), (0.55, -1.38)]
    lip = (0.3, 0.05)
    # canonical points are (forward, up); forward is -Y
    place = lambda p: rotate2((pin[0] - p[0] * k, pin[1] + p[1] * k), pin, -angle)
    sh = [place(p) for p in shell]
    side = [place(p) for p in [shell[0], lip, shell[-1], shell[3], shell[2], shell[1]]]
    hw = width / 2
    for sx in (-1, 1):
        b.prism(part, slot, side, "yz", x + sx * hw - 0.025 * sx, x + sx * hw)
    b.plate_band(part, slot, sh, 0.035, x - hw + 0.012, x + hw - 0.012, -1)
    b.plate_band(part, slot, [place((-0.16, 0.214)), place(lip)], 0.035, x - hw + 0.012, x + hw - 0.012, 1)
    b.prism(part, slot, [place(p) for p in [(-0.17, -0.12), (0.17, -0.12), (0.17, 0.26), (-0.17, 0.26)]], "yz", x - 0.24, x + 0.24)
    tip, before = sh[-1], sh[-2]
    dy, dz = tip[0] - before[0], tip[1] - before[1]
    n = math.hypot(dy, dz) or 1.0
    dy, dz = dy / n, dz / n
    count = 5 if width > 0.8 else 4
    for i in range(count):
        tx = x - hw + 0.1 + (width - 0.2) * i / (count - 1)
        b.beam(part, "metal", [(tip[0] - dy * 0.06, tip[1] - dz * 0.06), (tip[0] + dy * 0.17 * k, tip[1] + dz * 0.17 * k)],
               tx, 0.08, [0.07, 0.025])
    return [place(p) for p in shell] + [tip]


def tracks_plan(b, s):
    kind = s["type"]
    return {"excavator": _excavator, "bulldozer": _dozer, "wheel_loader": _loader, "forklift": _forklift,
            "farm_tractor": _farm_tractor, "tank": _tank}[kind](b, s)


def _undercarriage(b, s, TL, G, S, TH, rollers=7, parent="undercarriage", y_mid=0.0):
    x_out = G / 2
    y0, y1 = y_mid - (TL - TH) / 2, y_mid + (TL - TH) / 2
    for side, name in ((-1, "track_left"), (1, "track_right")):
        b.part(name, parent=parent)
        b.tag = "tracks (shoes with grousers)"
        Ri, zc = track_loop(b, name, side * x_out - S / 2, side * x_out + S / 2, y0, y1, TH)
        cx = side * x_out
        hw = S * 0.32
        b.tag = "sprocket and idler wheels"
        for yy in (y0, y1):
            b.cyl(parent, "metal", (cx - hw, yy, zc), (cx + hw, yy, zc), Ri + 0.004, seg=b.seg)
            b.cyl(parent, "trim", (cx - hw - 0.03, yy, zc), (cx + hw + 0.03, yy, zc), Ri * 0.4, seg=16)
        b.tag = "track frames"
        b.box(parent, "body", (cx, (y0 + y1) / 2, zc), (S * 0.5, y1 - y0, Ri * 1.1))
        rr = min(0.1, Ri * 0.28)
        bottom = zc - Ri
        b.tag = "bottom rollers"
        for k in range(rollers):
            yy = y0 + Ri * 0.9 + (y1 - y0 - 1.8 * Ri) * k / max(1, rollers - 1)
            b.cyl(parent, "metal", (cx - hw, yy, bottom + rr - 0.004), (cx + hw, yy, bottom + rr - 0.004), rr, seg=12)
        b.tag = "carrier rollers"
        for yy in (y0 + (y1 - y0) * 0.33, y0 + (y1 - y0) * 0.67):
            b.cyl(parent, "metal", (cx - hw * 0.8, yy, zc + Ri - rr + 0.004), (cx + hw * 0.8, yy, zc + Ri - rr + 0.004), rr * 0.8, seg=12)
        b.pairs.append(("track_left", "track_right")) if side > 0 else None
    b.tag = None
    return y0, y1


def _excavator(b, s):
    sc = (s["operating_tonnes"] / 20.0) ** (1 / 3)
    TL, G, S, TH = s["track_length"], s["gauge"], s["shoe"], s["track_height"]
    HW, TR, cwc, HT, CH = s["house_width"], s["tail_radius"], s["counterweight_clearance"], s["house_top"], s["cab_height"]
    B, K, BW, BR = s["boom"], s["stick"], s["bucket_width"], s["bucket_radius"]
    b.part("undercarriage")
    _undercarriage(b, s, TL, G, S, TH)
    b.tag = "car body between the tracks"
    b.box("undercarriage", "body", (0, 0, 0.66 * sc), (G - S * 0.5, 1.8 * sc, 0.42 * sc))
    b.tag = "slew ring"
    b.cyl("undercarriage", "metal", (0, 0, 0.84 * sc), (0, 0, cwc), 0.92 * sc, seg=b.seg)
    b.tag = "house deck"
    # the house, turning on its ring
    b.part("house", at=(0, 0, cwc), parent="undercarriage")
    yF = -1.3 * sc
    half = HW / 2
    ys = math.sqrt(max(0.1, TR * TR - half * half))
    a0 = math.degrees(math.atan2(ys, half))
    back = [(TR * math.cos(math.radians(a)), TR * math.sin(math.radians(a))) for a in
            [a0 + (180 - 2 * a0) * i / 10 for i in range(11)]]
    plan = [(-half, yF), (half, yF)] + back[::-1][::-1]  # front edge, then the tail from right to left
    plan = [(-half, yF), (half, yF), (half, ys)] + [(x, y) for x, y in back[1:-1]] + [(-half, ys)]
    deck = cwc + 0.28 * sc
    b.prism("house", "body", plan, "xy", cwc, deck)
    # the engine house, then the counterweight: its own rounded block at the tail, a little lower,
    # with a dark joint between the two
    y_e = 0.15 * sc
    y_c = max(y_e + 0.8 * sc, min(TR - 0.62 * sc, ys - 0.1 * sc))
    engine = [(-half, y_e), (half, y_e), (half, y_c - 0.035), (-half, y_c - 0.035)]
    b.tag = "engine house and hood"
    b.prism("house", "body", engine, "xy", deck - 0.02, HT - 0.12 * sc)
    b.prism("house", "accent", [(x * 0.97, y_e + 0.03 if y < y_c - 0.5 else y - 0.03) for x, y in engine], "xy",
            HT - 0.14 * sc, HT)
    weight = [(-half, y_c), (half, y_c), (half, ys)] + [(x, y) for x, y in back[1:-1]] + [(-half, ys)]
    b.tag = "counterweight"
    b.prism("house", "body", weight, "xy", deck - 0.02, HT - 0.24 * sc)
    b.prism("house", "trim", [(-half * 0.985, y_c - 0.045), (half * 0.985, y_c - 0.045), (half * 0.985, y_c + 0.01),
                              (-half * 0.985, y_c + 0.01)], "xy", deck - 0.02, HT - 0.26 * sc)
    b.tag = "counterweight lifting eyes"
    for sx in (-1, 1):  # the counterweight's lifting eyes
        b.cyl("house", "metal", (sx * half * 0.5, (y_c + ys) / 2, HT - 0.25 * sc), (sx * half * 0.5, (y_c + ys) / 2, HT - 0.17 * sc),
              0.07 * sc, seg=10)
    # the right side: two service doors, each with its handle; the left side, behind the cab: the
    # engine's grille, dark behind its louvres
    z_lo, z_hi = deck + 0.1 * sc, HT - 0.26 * sc
    run = y_c - 0.12 - (y_e + 0.1)
    b.tag = "service doors with handles"
    for i in range(2):
        y0 = y_e + 0.1 + run * i / 2
        b.box("house", "body", (half + 0.006, y0 + run / 4, (z_lo + z_hi) / 2), (0.014, run / 2 - 0.05, z_hi - z_lo))
        b.box("house", "metal", (half + 0.02, y0 + run / 2 - 0.16 * sc, (z_lo + z_hi) / 2), (0.022, 0.13 * sc, 0.035))
    g0, g1 = 0.62 * sc, y_c - 0.12
    b.tag = "engine grille with louvres"
    if g1 - g0 > 0.4:
        b.box("house", "trim", (-half - 0.004, (g0 + g1) / 2, (z_lo + z_hi) / 2), (0.01, g1 - g0, z_hi - z_lo))
        for i in range(5):
            z = z_lo + (z_hi - z_lo) * (i + 0.5) / 5
            b.box("house", "body", (-half - 0.012, (g0 + g1) / 2, z), (0.016, g1 - g0 - 0.05, (z_hi - z_lo) / 5 * 0.45))
    x_b = 0.18 * sc
    b.tag = "front right body (tank and tool box)"
    b.box("house", "body", ((x_b + 0.32 * sc + half) / 2, (yF + 0.15 * sc) / 2, deck + 0.38 * sc),
          (half - x_b - 0.32 * sc, 0.15 * sc - yF, 0.8 * sc))
    pin_f = (yF - 0.05 * sc, cwc + 0.95 * sc)  # (y, z) of the boom foot pin
    b.tag = "boom foot tower"
    b.box("house", "body", (x_b, yF + 0.2 * sc, (deck + pin_f[1] + 0.2 * sc) / 2), (0.56 * sc, 0.9 * sc, pin_f[1] + 0.2 * sc - deck))
    b.tag = "exhaust stack"
    b.cyl("house", "metal", (0.5 * sc, 0.6 * sc, HT - 0.05), (0.5 * sc, 0.6 * sc, HT + 0.35 * sc), 0.06 * sc, seg=10)
    b.tag = "cab (glazed, door on the left)"
    cab_w, cab_l = 0.98 * sc, 1.75 * sc
    cx, cy = -half + cab_w / 2 + 0.02, yF + cab_l / 2 + 0.02
    cab_door = -cab_l / 2 + 0.55 * sc
    b.body("house", {"width": _r(cab_w), "length": _r(cab_l), "height": _r(CH), "floor": _r(deck - 0.02), "roof_radius": 0.06,
                     "windshield": (_r(deck + 0.35 * sc), _r(CH - 0.12 * sc), 0.06), "rear_window": (_r(CH - 0.75 * sc), _r(CH - 0.2 * sc)),
                     "doors": [("left", _r(cab_door), _r(0.72 * sc), _r(deck + 0.05), _r(CH - 0.15 * sc))]},
           (cx, cy, 0), [["left", (_r(cab_l / 2 - 0.32 * sc), _r(CH - 0.6 * sc), _r(0.42 * sc), _r(0.75 * sc), 0.04), 0.03, "glass"],
                         ["right", (0.0, _r(CH - 0.62 * sc), _r(cab_l - 0.3 * sc), _r(0.8 * sc), 0.04), 0.03, "glass"]])
    b.glass.append("house")
    rail_x = half - 0.06
    rail = [(rail_x, -0.6 * sc, HT + 0.0), (rail_x, -0.6 * sc, HT + 0.32 * sc), (rail_x, 1.3 * sc, HT + 0.32 * sc), (rail_x, 1.3 * sc, HT + 0.0)]
    b.tag = "handrail on the engine deck"
    if b.full:
        b.tube("house", "metal", rail, 0.02, 6)
    b.tag = None
    # the arm, in its pose
    pose = s.get("pose", "working")
    alpha, beta, gamma = (8.0, -64.0, 20.0) if pose == "working" else (32.0, -100.0, 95.0)
    for _ in range(40):  # raise the boom until the bucket clears the ground
        pts = _arm_points(pin_f, alpha, beta, B, K, sc)
        low = min(z for _, z in bucket_points(pts["bucket_pin"], gamma, BR))
        if low >= 0.04:
            break
        alpha += 0.5
    pts = _arm_points(pin_f, alpha, beta, B, K, sc)
    b.facts.update({"boom": _r(B), "stick": _r(K), "boom_angle": _r(alpha), "pose": pose})
    b.part("boom", at=(x_b, pin_f[0], pin_f[1]), parent="house")
    bw = 0.56 * sc
    b.tag = "boom (gooseneck, deepest at its bend)"
    b.beam("boom", "body", pts["boom_path"], x_b, bw, pts["boom_depths"])  # a gooseneck: deepest at its bend
    b.note("boom taper", part="boom", surface="body", depth_at_foot=_r(pts["boom_depths"][0]),
           depth_at_bend=_r(max(pts["boom_depths"])), depth_at_tip=_r(pts["boom_depths"][-1]), width=_r(bw))
    b.tag = "boom pins"
    for p in (pin_f, pts["tip"]):
        b.cyl("boom", "metal", (x_b - bw / 2 - 0.06, p[0], p[1]), (x_b + bw / 2 + 0.06, p[0], p[1]), 0.1 * sc, seg=12)
    b.part("stick", at=(x_b, pts["tip"][0], pts["tip"][1]), parent="boom")
    b.tag = "stick (tapered)"
    b.beam("stick", "body", pts["stick_path"], x_b, 0.42 * sc, [v * sc for v in STICK_DEPTHS])  # tapering to the bucket
    b.tag = "bucket pin"
    b.cyl("stick", "metal", (x_b - 0.28 * sc, pts["bucket_pin"][0], pts["bucket_pin"][1]),
          (x_b + 0.28 * sc, pts["bucket_pin"][0], pts["bucket_pin"][1]), 0.08 * sc, seg=12)
    b.part("bucket", at=(x_b, pts["bucket_pin"][0], pts["bucket_pin"][1]), parent="stick")
    b.tag = "bucket with teeth"
    bucket_shape(b, "bucket", pts["bucket_pin"], gamma, BW, BR, x_b)
    b.tag = None
    # the hydraulic cylinders: a barrel from one pin, a rod to the other, an eye at each end, a cap on
    # the barrel's foot and the gland where the rod leaves it
    def ram(part, a, c, x, r):
        length = math.dist(a, c) or 1.0
        u = ((c[0] - a[0]) / length, (c[1] - a[1]) / length)
        at = lambda t: (x, a[0] + u[0] * t, a[1] + u[1] * t)
        m = length * 0.58
        what = part.replace("_", " ").rstrip("s")
        b.tag = f"{what} barrels"
        b.cyl(part, "metal", at(0.0), at(m), r, seg=12)
        b.cyl(part, "metal", at(0.0), at(0.1 * sc), r * 1.16, seg=12)
        b.cyl(part, "metal", at(m - 0.12 * sc), at(m + 0.02 * sc), r * 1.2, seg=12)
        b.tag = f"{what} rods (chrome)"
        b.cyl(part, "chrome", at(m), at(length), r * 0.55, seg=10)
        b.tag = f"{what} end eyes"
        for p in (a, c):
            b.cyl(part, "metal", (x - r * 1.15, p[0], p[1]), (x + r * 1.15, p[0], p[1]), r * 0.85, seg=10)
        b.tag = None

    def lugs(part, pin, feet, x, gap, r):
        """Two bracket plates standing on `part` between two points of its surface, round a pin."""
        n = math.dist(feet[0], feet[1]) or 1.0
        u = ((feet[1][0] - feet[0][0]) / n, (feet[1][1] - feet[0][1]) / n)
        outline = [feet[0], feet[1], (pin[0] + u[0] * r * 1.5, pin[1] + u[1] * r * 1.5),
                   (pin[0] - u[0] * r * 1.5, pin[1] - u[1] * r * 1.5)]
        b.tag = f"cylinder brackets on the {part}"
        for sx in (-1, 1):
            b.prism(part, "body", outline, "yz", x + sx * gap - 0.02 * sc, x + sx * gap + 0.02 * sc)
        b.cyl(part, "metal", (x - gap - 0.05 * sc, pin[0], pin[1]), (x + gap + 0.05 * sc, pin[0], pin[1]), r * 0.6, seg=10)
        b.tag = None

    on_boom = lambda t, off: _along(pin_f, pts, t, off, alpha)
    top = lambda t: _boom_depth(t / B) * sc / 2  # from the boom's centre line to its top (or bottom) face
    # the boom's two cylinders stand on brackets at the front of the house, one each side of the boom,
    # and push on a pin through the boom's sides
    ba = (pin_f[0] - 0.25 * sc, pin_f[1] - 0.72 * sc)
    bb = on_boom(0.42 * B, -0.2 * sc)
    b.part("boom_cylinders", at=(x_b, ba[0], ba[1]), parent="house", attach=["house", "boom"])
    for sx in (-1, 1):
        x = x_b + sx * 0.4 * sc
        ram("boom_cylinders", ba, bb, x, 0.09 * sc)
        b.tag = "boom cylinder mounts"
        b.box("house", "body", (x, (ba[0] - 0.16 * sc + yF + 0.05) / 2, ba[1] - 0.06 * sc),
              (0.3 * sc, yF + 0.05 - (ba[0] - 0.16 * sc), 0.34 * sc))
        b.cyl("boom", "body", (x_b + sx * bw / 2, bb[0], bb[1]), (x_b + sx * (bw / 2 + 0.035 * sc), bb[0], bb[1]), 0.15 * sc, seg=12)
    b.cyl("boom_cylinders", "metal", (x_b - 0.52 * sc, bb[0], bb[1]), (x_b + 0.52 * sc, bb[0], bb[1]), 0.05 * sc, seg=10)
    b.tag = None
    # the stick's cylinder lies along the top of the boom, from a bracket there to the stick's rear end
    t_s = 0.36 * B
    sa = on_boom(t_s, top(t_s) + 0.17 * sc)
    sb = pts["stick_rear_top"]
    lugs("boom", sa, [on_boom(t_s - 0.24 * sc, top(t_s - 0.24 * sc) - 0.03), on_boom(t_s + 0.24 * sc, top(t_s + 0.24 * sc) - 0.03)],
         x_b, 0.13 * sc, 0.085 * sc)
    lugs("stick", sb, [pts["stick_lug_a"], pts["stick_lug_b"]], x_b, 0.13 * sc, 0.085 * sc)
    b.part("stick_cylinder", at=(x_b, sa[0], sa[1]), parent="boom", attach=["boom", "stick"])
    ram("stick_cylinder", sa, sb, x_b, 0.085 * sc)
    # the bucket's cylinder runs down the stick to a pair of links: one back to the stick, one on to
    # the bucket, so the rod's push turns the bucket about its pin
    ka, kb = pts["stick_bucket_a"], pts["stick_bucket_b"]
    lugs("stick", ka, [pts["stick_lug_c"], pts["stick_lug_d"]], x_b, 0.11 * sc, 0.07 * sc)
    b.part("bucket_cylinder", at=(x_b, ka[0], ka[1]), parent="stick", attach=["stick", "bucket"])
    ram("bucket_cylinder", ka, kb, x_b, 0.07 * sc)
    link = pts["stick_link"]
    ear = bucket_point(pts["bucket_pin"], gamma, BR, (-0.34, 0.36))
    b.tag = "bucket linkage (links and pins)"
    b.cyl("stick", "metal", (x_b - 0.31 * sc, link[0], link[1]), (x_b + 0.31 * sc, link[0], link[1]), 0.05 * sc, seg=10)
    lugs("bucket", ear, [bucket_point(pts["bucket_pin"], gamma, BR, (0.06, 0.22)),
                         bucket_point(pts["bucket_pin"], gamma, BR, (-0.2, 0.16))], x_b, 0.19 * sc, 0.07 * sc)
    b.tag = "bucket linkage (links and pins)"
    for sx in (-1, 1):
        b.beam("bucket_cylinder", "metal", [kb, link], x_b + sx * 0.27 * sc, 0.05 * sc, 0.12 * sc)
        b.beam("bucket_cylinder", "metal", [kb, ear], x_b + sx * 0.12 * sc, 0.05 * sc, 0.12 * sc)
    b.cyl("bucket_cylinder", "metal", (x_b - 0.31 * sc, kb[0], kb[1]), (x_b + 0.31 * sc, kb[0], kb[1]), 0.045 * sc, seg=10)
    b.tag = None
    b.note("pose", part="boom", pose=pose, boom_angle_deg=_r(alpha))
    b.facts["nose_range"] = None
    return b


def _arm_points(pin_f, alpha, beta, B, K, sc):
    """(y, z) points of an excavator arm: front is -Y, so a reach forward lowers y."""
    a = math.radians(alpha)
    c = (-math.cos(a), math.sin(a))
    nrm = (-math.sin(a), -math.cos(a))  # perpendicular to c
    if nrm[1] < 0:
        nrm = (-nrm[0], -nrm[1])  # pointing up, away from the ground
    tip = (pin_f[0] + B * c[0], pin_f[1] + B * c[1])
    # the boom's centre line: a smooth curve standing off the line between its pins, most near the
    # middle, with a short straight run past each pin
    shares = [-0.2 * sc / B] + [i / 10 for i in range(11)] + [1 + 0.12 * sc / B]
    boom_path = [(pin_f[0] + u * B * c[0] + BOOM_HUMP * B * _boom_bend(u) * nrm[0],
                  pin_f[1] + u * B * c[1] + BOOM_HUMP * B * _boom_bend(u) * nrm[1]) for u in shares]
    for end, near, far, reach in ((0, 1, 2, 0.2 * sc), (-1, -2, -3, 0.12 * sc)):  # the runs past the pins carry
        run = math.dist(boom_path[far], boom_path[near]) or 1.0                       # straight on, with no kink
        boom_path[end] = tuple(boom_path[near][i] + (boom_path[near][i] - boom_path[far][i]) / run * reach for i in (0, 1))
    knee = boom_path[6]
    bt = math.radians(beta)
    d = (-math.cos(bt), math.sin(bt))
    dn = (math.sin(bt), math.cos(bt))  # the stick's outer side
    rear = (tip[0] - 0.62 * sc * d[0], tip[1] - 0.62 * sc * d[1])
    bucket_pin = (tip[0] + K * d[0], tip[1] + K * d[1])
    end = (bucket_pin[0] + 0.08 * sc * d[0], bucket_pin[1] + 0.08 * sc * d[1])
    out = lambda p, t, o: (p[0] + t * d[0] + o * dn[0], p[1] + t * d[1] + o * dn[1])
    stick_path = [rear, tip, out(tip, 0.3 * K, 0), out(tip, 0.65 * K, 0), end]
    return {"knee": knee, "tip": tip, "boom_path": boom_path, "boom_depths": [_boom_depth(u) * sc for u in shares],
            "stick_path": stick_path, "bucket_pin": bucket_pin,
            # the stick cylinder's pin behind the stick's rear end, and where its bracket stands
            "stick_rear_top": out(rear, 0.05 * sc, -0.36 * sc),
            "stick_lug_a": out(rear, -0.02 * sc, -0.12 * sc), "stick_lug_b": out(rear, 0.32 * sc, -0.2 * sc),
            # the bucket cylinder: its foot on the stick below the boom's end, its rod end at the links by the bucket
            "stick_bucket_a": out(tip, 0.75 * sc, -0.46 * sc),
            "stick_lug_c": out(tip, 0.53 * sc, -0.25 * sc), "stick_lug_d": out(tip, 0.97 * sc, -0.25 * sc),
            "stick_bucket_b": out(bucket_pin, -0.5 * sc, -0.46 * sc), "stick_link": out(bucket_pin, -0.42 * sc, 0.0)}


BOOM_HUMP = 0.16  # how far a boom's centre line stands off the line between its pins, as a share of its length
STICK_DEPTHS = [0.36, 0.6, 0.56, 0.42, 0.3]  # a stick's depth at its rear end, the boom's pin, two points along and its end


def _boom_bend(u):
    """How far along its hump a boom is at share u of its length: 0 at each pin, 1 just past the middle."""
    return math.sin(math.pi * u ** 1.15) if 0.0 < u < 1.0 else 0.0


def _boom_depth(u):
    """A 20-tonne boom's depth at share u of its length: 0.5 m at the foot, 0.87 m at the bend, 0.46 m at the tip."""
    u = max(0.0, min(1.0, u))
    return 0.5 - 0.04 * u + 0.38 * math.sin(math.pi * u ** 1.15)


def bucket_point(pin, angle, radius, p):
    """A point of the bucket's own (forward, up) drawing, where it is with the bucket on its pin."""
    k = radius / 1.486
    return rotate2((pin[0] - p[0] * k, pin[1] + p[1] * k), pin, -angle)


def _along(pin_f, pts, t, off, alpha):
    a = math.radians(alpha)
    c = (-math.cos(a), math.sin(a))
    nrm = (math.sin(a), math.cos(a))
    L = math.dist(pin_f, pts["tip"])
    bend = BOOM_HUMP * L * _boom_bend(t / L)  # follow the boom's curve
    return (pin_f[0] + t * c[0] + (bend + off) * nrm[0], pin_f[1] + t * c[1] + (bend + off) * nrm[1])


def bucket_points(pin, angle, radius):
    k = radius / 1.486
    shell = [(-0.18, 0.22), (-0.42, -0.35), (-0.3, -0.95), (0.1, -1.3), (0.55, -1.38), (0.75, -1.45)]
    return [rotate2((pin[0] - p[0] * k, pin[1] + p[1] * k), pin, -angle) for p in shell]


def _dozer(b, s):
    L, TL, G, S, TH, H = s["length"], s["track_length"], s["gauge"], s["shoe"], s["track_height"], s["height"]
    BWd, BH = s["blade_width"], s["blade_height"]
    b.part("undercarriage")
    y0, y1 = _undercarriage(b, s, TL, G, S, TH, rollers=6, y_mid=0.25)
    hull_w = G - S * 0.4
    b.box("undercarriage", "body", (0, (y0 + y1) / 2, TH * 0.55), (G - S * 0.6, y1 - y0, TH * 0.5))
    deck = TH + 0.05
    b.box("undercarriage", "body", (0, 0.4, (TH * 0.7 + deck) / 2), (hull_w, TL * 0.95, deck - TH * 0.7 + 0.02))
    hood_len = 1.65
    hood_mid = y0 - 0.25 + hood_len / 2
    b.hood("undercarriage", {"width": _r(hull_w * 0.62), "length": _r(hood_len), "height": _r(deck + 1.05), "floor": _r(deck - 0.02),
                             "nose_height": _r(deck + 0.92), "grille": (_r(hull_w * 0.45), 0.55, _r(deck + 0.4))}, (0, hood_mid, 0))
    cab_l = 1.55
    cy = hood_mid + hood_len / 2 + cab_l / 2 - 0.05
    b.body("undercarriage", {"width": _r(hull_w * 0.75), "length": cab_l, "height": _r(H), "floor": _r(deck - 0.02), "roof_radius": 0.06,
                             "windshield": (_r(deck + 0.75), _r(H - 0.15), 0.06), "rear_window": (_r(deck + 0.9), _r(H - 0.2)),
                             "doors": [(f, 0.1, 0.75, _r(deck + 0.1), _r(H - 0.15)) for f in ("left", "right")]}, (0, cy, 0))
    b.glass.append("undercarriage")
    b.cyl("undercarriage", "metal", (0.35, hood_mid - 0.2, deck + 0.85), (0.35, hood_mid - 0.2, H - 0.2), 0.07, seg=10)
    # blade on its push arms
    yb = y0 - TH / 2 - 0.35
    pose = s.get("pose", "working")
    lift = 0.0 if pose == "working" else 0.35
    piv = (0, y0 + 0.9, TH * 0.5)
    b.part("blade", at=piv, parent="undercarriage")
    prof = [(yb, lift + 0.0), (yb - 0.12, lift + BH * 0.3), (yb - 0.12, lift + BH * 0.7), (yb + 0.02, lift + BH)]
    b.plate_band("blade", "body", prof, 0.07, -BWd / 2, BWd / 2, -1)
    b.box("blade", "metal", (0, yb - 0.08, lift + 0.03), (BWd, 0.14, 0.06))
    for side in (1, -1):
        b.beam("blade", "body", [(yb + 0.02, lift + BH * 0.35), (piv[1], piv[2])], side * (G / 2), 0.16, 0.2)
        b.prism("blade", "body", [(yb - 0.02, lift + 0.05), (yb + 0.4, lift + 0.3), (yb + 0.4, lift + BH * 0.8), (yb - 0.02, lift + BH * 0.9)],
                "yz", side * BWd / 2 - side * 0.05, side * BWd / 2)
    b.part("ripper", at=(0, y1 + 0.3, TH), parent="undercarriage")
    b.box("ripper", "body", (0, y1 + 0.55, TH * 0.9), (1.5, 0.5, 0.3))
    b.beam("ripper", "metal", [(y1 + 0.7, TH * 0.9), (y1 + 0.85, 0.1)], 0, 0.1, [0.25, 0.12])
    b.box("ripper", "body", (0, y1 + 0.25, TH * 0.95), (1.0, 0.7, 0.2))
    b.facts["nose_range"] = None
    return b


def _loader(b, s):
    L, W, H, wb, D, BWl = s["length"], s["width"], s["height"], s["wheelbase"], s["wheel"], s["bucket_width"]
    R = D / 2
    tw = 0.6
    xw = W / 2 - tw / 2
    yfa, yra = -wb / 2 - 0.3, wb / 2 - 0.3
    b.part("rear_frame")
    b.part("front_frame", at=(0, -0.3, R + 0.1), parent="rear_frame")
    b.box("front_frame", "body", (0, (yfa - 0.6 - 0.3) / 2, R + 0.1), (1.0, abs(yfa - 0.6 + 0.3), 0.6))
    b.box("rear_frame", "body", (0, (yra + 1.4 - 0.35) / 2, R + 0.2), (1.2, yra + 1.4 + 0.35, 0.7))
    cab_y = -0.3 + 0.9
    b.body("rear_frame", {"width": 1.45, "length": 1.6, "height": _r(H), "floor": _r(R + 0.5), "roof_radius": 0.08,
                          "windshield": (_r(R + 0.75), _r(H - 0.15), 0.06), "rear_window": (_r(R + 1.1), _r(H - 0.2)),
                          "doors": [("left", 0.0, 0.8, _r(R + 0.55), _r(H - 0.15))]},
           (0, cab_y, 0), [["right", (0.0, _r(H - 0.7), 1.3, 0.9, 0.04), 0.03, "glass"]])
    b.glass.append("rear_frame")
    b.hood("rear_frame", {"width": 1.5, "length": 1.9, "height": _r(R + 1.15), "floor": _r(R + 0.15), "nose_height": _r(R + 1.05)},
           (0, cab_y + 0.8 + 0.95, 0))
    b.box("rear_frame", "accent", (0, cab_y + 0.8 + 1.95, R + 0.55), (1.8, 0.35, 0.8))
    for side in (1, -1):
        b.plate_band("rear_frame", "body", arc(yra, R, R + 0.12, 10, 170, 10), 0.03, side * (xw - tw / 2 - 0.02), side * (xw + tw / 2 + 0.02), -1)
        b.box("rear_frame", "body", (side * (W / 2 - 0.3), yra, (3 * R + 0.55) / 2), (0.35, 0.2, R - 0.25))
    # arms and bucket
    pose = s.get("pose", "working")
    piv = (-0.3 - 0.4, R + 0.9)
    tip = (yfa - 1.45, 0.65 if pose == "working" else 1.3)
    b.part("lift_arms", at=(0, piv[0], piv[1]), parent="front_frame")
    for side in (1, -1):
        b.beam("lift_arms", "body", [piv, ((piv[0] + tip[0]) / 2, (piv[1] + tip[1]) / 2 + 0.35), tip], side * 0.55, 0.16, [0.3, 0.42, 0.26])
    b.cyl("lift_arms", "body", (-0.62, (piv[0] + tip[0]) / 2, (piv[1] + tip[1]) / 2 + 0.35), (0.62, (piv[0] + tip[0]) / 2, (piv[1] + tip[1]) / 2 + 0.35), 0.1)
    b.box("front_frame", "body", (0, piv[0], piv[1] - 0.25), (1.3, 0.35, 0.55))
    b.part("bucket", at=(0, tip[0], tip[1]), parent="lift_arms")
    k = 1.0
    p = [(tip[0] + 0.15, tip[1] + 0.55), (tip[0] + 0.25, tip[1] - 0.1), (tip[0] - 0.05, tip[1] - 0.62), (tip[0] - 1.2, tip[1] - 0.6)]
    p = [(y, max(z, 0.1)) for y, z in p]
    b.plate_band("bucket", "body", p, 0.04, -BWl / 2 + 0.012, BWl / 2 - 0.012, 1)
    for sx in (-1, 1):
        b.prism("bucket", "body", [p[0], p[1], p[2], p[3], (p[3][0] + 0.3, p[3][1] + 0.5), (tip[0] - 0.3, tip[1] + 0.6)], "yz",
                sx * BWl / 2 - sx * 0.03, sx * BWl / 2)
    b.box("bucket", "metal", (0, p[3][0], p[3][1] + 0.02), (BWl, 0.14, 0.04))
    b.box("bucket", "body", (0, tip[0] + 0.2, tip[1]), (1.3, 0.3, 0.3))
    # wheels
    for i, (yy, parent) in enumerate(((yfa, "front_frame"), (yra, "rear_frame"))):
        b.cyl(parent, "metal", (-(xw - 0.1), yy, R), (xw - 0.1, yy, R), 0.12)
        names = []
        for side in (1, -1):
            name = f"wheel_{i + 1}_{'right' if side > 0 else 'left'}"
            b.part(name, at=(side * xw, yy, R), parent=parent)
            b.wheel(name, {"radius": _r(R - 0.045), "width": tw, "rim_ratio": 0.6, "style": "disc", "spokes": 8, "segments": b.seg},
                    (side * xw, yy, R), 0 if side > 0 else 180)
            _lugs(b, name, side * xw, yy, R, tw)
            names.append(name)
        b.pairs.append((names[1], names[0]))
        b.axles.append({"y": _r(yy), "ground": 0.0, "parts": names, "radius": _r(R)})
    b.facts["nose_range"] = None
    return b


def _lugs(b, part, x, y, R, tw, n=22):
    """Chevron tread lugs on a big tyre, sunk a little into it."""
    if not b.full:
        return
    for k in range(n):
        for half in (-1, 1):  # one lug of each row straight down, the other row a half pitch on: a chevron
            a = -math.pi / 2 + 2 * math.pi * (k + (0.0 if half < 0 else 0.5)) / n
            p0 = (y + (R - 0.07) * math.cos(a), R + (R - 0.07) * math.sin(a))
            p1 = (y + R * math.cos(a), R + R * math.sin(a))
            b.beam(part, "tyre", [p0, p1], x + half * tw * 0.22, tw * 0.4, 0.07)


def _forklift(b, s):
    L, W, H, wb, D, Dr, FL, MH = (s["length"], s["width"], s["height"], s["wheelbase"], s["wheel"], s["rear_wheel"],
                                  s["fork_length"], s["mast_height"])
    Rf, Rr = D / 2, Dr / 2
    yf = -L / 2 + 0.45
    yr = yf + wb
    b.part("body")
    b.box("body", "body", (0, (yf + 0.1 + L / 2 - 0.55) / 2, 0.6), (W - 0.06, L / 2 - 0.55 - yf - 0.1, 0.7))
    cw = [(-W / 2 + 0.03, 0), (W / 2 - 0.03, 0)]
    b.loft("body", "accent", [{"at": L / 2 - 0.62, "width": W - 0.04, "height": 0.85, "lift": 0.72, "exponent": 4},
                              {"at": L / 2 - 0.2, "width": W - 0.08, "height": 0.8, "lift": 0.72, "exponent": 4},
                              {"at": L / 2, "width": W - 0.3, "height": 0.6, "lift": 0.75, "exponent": 4}], "y", 16)
    b.box("body", "seat", (0, yr - 0.55, 1.0), (0.48, 0.45, 0.14))
    b.box("body", "seat", (0, yr - 0.32, 1.25), (0.46, 0.1, 0.42))
    b.beam("body", "trim", [(yf + 0.25, 0.85), (yf + 0.45, 1.25)], 0, 0.3, 0.12)
    b.cyl("body", "trim", (0, yf + 0.45, 1.25), (0, yf + 0.38, 1.33), 0.16, seg=16)
    posts = [(side, yy) for side in (1, -1) for yy in (yf + 0.25, yr - 0.15)]
    for side, yy in posts:
        z0 = 0.8
        b.tube("body", "trim", [(side * (W / 2 - 0.1), yy, z0), (side * (W / 2 - 0.1), yy, H - 0.04)], 0.03, 6)
    b.box("body", "trim", (0, (yf + 0.25 + yr - 0.15) / 2, H - 0.03), (W - 0.12, yr - 0.15 - yf - 0.25 + 0.1, 0.06))
    for side in (1, -1):
        b.plate_band("body", "body", arc(yf, Rf, Rf + 0.06, 30, 150, 8), 0.03, side * (W / 2 - 0.25), side * (W / 2 - 0.02), -1)
    # mast and forks
    ym = yf - Rf - 0.08
    b.part("mast", at=(0, ym, 0.3), parent="body")
    for side in (1, -1):
        b.box("mast", "trim", (side * 0.32, ym, (0.15 + MH) / 2), (0.1, 0.12, MH - 0.15))
    for z in (0.3, MH - 0.05):
        b.box("mast", "trim", (0, ym, z), (0.74, 0.1, 0.1))
    b.box("mast", "trim", (0, ym + 0.2, 0.42), (0.5, 0.35, 0.18))
    b.part("forks", at=(0, ym - 0.1, 0.12), parent="mast")
    b.box("forks", "trim", (0, ym - 0.1, 0.45), (0.95, 0.1, 0.5))
    for side in (1, -1):
        b.box("forks", "metal", (side * 0.3, ym - 0.15 - FL / 2, 0.07), (0.1, FL, 0.045))
        b.box("forks", "metal", (side * 0.3, ym - 0.16, 0.35), (0.1, 0.045, 0.6))
    # wheels
    for i, (yy, R, w, parent) in enumerate(((yf, Rf, 0.22, "body"), (yr, Rr, 0.18, "body"))):
        xw = W / 2 - w / 2 - 0.02
        b.cyl(parent, "metal", (-(xw - 0.05), yy, R), (xw - 0.05, yy, R), 0.06)
        names = []
        for side in (1, -1):
            name = f"wheel_{i + 1}_{'right' if side > 0 else 'left'}"
            b.part(name, at=(side * xw, yy, R), parent=parent)
            b.wheel(name, {"radius": _r(R), "width": w, "rim_ratio": 0.55, "style": "disc", "segments": b.seg},
                    (side * xw, yy, R), 0 if side > 0 else 180)
            names.append(name)
        b.pairs.append((names[1], names[0]))
        b.axles.append({"y": _r(yy), "ground": 0.0, "parts": names, "radius": _r(R)})
    b.facts["nose_range"] = None
    return b


def _farm_tractor(b, s):
    L, W, H, wb, fo, hood, D, Df = (s["length"], s["width"], s["height"], s["wheelbase"], s["front_overhang"], s["hood"],
                                    s["wheel"], s["front_wheel"])
    Rr, Rf = D / 2, Df / 2
    Y = lambda v: v - L / 2
    yf, yr = Y(fo), Y(fo + wb)
    twr, twf = 0.55, 0.38
    xr, xf = W / 2 - twr / 2, W / 2 - twf / 2 - 0.15
    b.part("body")
    hood_top = Rr + 0.75
    mid = 0.12 + hood / 2
    b.hood("body", {"width": 0.95, "length": _r(hood), "height": _r(hood_top), "floor": _r(Rf + 0.05), "nose_height": _r(hood_top - 0.06),
                    "grille": (0.62, _r(hood_top - Rf - 0.3), _r((hood_top + Rf) / 2)),
                    "lamps": [(side * 0.3, hood_top - 0.18, (0.16, 0.08), "lamp_clear") for side in (1, -1)]},
           (0, Y(mid), 0))
    b.box("body", "metal", (0, Y(mid + 0.2), Rf - 0.05), (0.6, hood + 0.6, 0.4))
    b.box("body", "metal", (0, yr - 0.1, Rr + 0.05), (0.9, 1.5, 0.75))
    b.cyl("body", "metal", (-(xr - 0.1), yr, Rr), (xr - 0.1, yr, Rr), 0.12)
    cab_l = 1.5
    cy = Y(0.12 + hood) + cab_l / 2 - 0.05
    cab_floor = Rr + 0.3
    b.body("body", {"width": 1.55, "length": cab_l, "height": _r(H), "floor": _r(cab_floor), "roof_radius": 0.06,
                    "windshield": (_r(cab_floor + 0.25), _r(H - 0.2), 0.05), "rear_window": (_r(cab_floor + 0.25), _r(H - 0.2), 0.05),
                    "doors": [("left", 0.05, 0.9, _r(cab_floor + 0.05), _r(H - 0.15))]},
           (0, cy, 0), [["right", (0.0, _r((cab_floor + 0.3 + H - 0.2) / 2), 1.3, _r(H - 0.5 - cab_floor), 0.04), 0.03, "glass"]])
    b.box("body", "body", (0, cy, H - 0.02), (1.75, cab_l + 0.15, 0.1))
    b.glass.append("body")
    b.cyl("body", "metal", (0.32, Y(0.12 + hood) - 0.25, hood_top - 0.02), (0.32, Y(0.12 + hood) - 0.25, H - 0.25), 0.055, seg=10)
    for side in (1, -1):
        b.plate_band("body", "body", arc(yr, Rr, Rr + 0.1, 15, 165, 12), 0.04, side * (xr - twr / 2 - 0.03), side * (xr + twr / 2 + 0.03), -1)
        b.box("body", "body", (side * (xr - twr / 2 - 0.05), yr, Rr + 0.35), (0.12, 0.6, 0.6))
    b.box("body", "metal", (0, yf, Rf), (2 * xf - 0.3, 0.2, 0.2))
    b.box("body", "metal", (0, yf, (Rf + hood_top - 0.6) / 2 + 0.05), (0.3, 0.25, hood_top - 0.6 - Rf + 0.2))
    for i, (yy, R, w, xw) in enumerate(((yf, Rf, twf, xf), (yr, Rr, twr, xr))):
        names = []
        for side in (1, -1):
            name = f"wheel_{i + 1}_{'right' if side > 0 else 'left'}"
            b.part(name, at=(side * xw, yy, R), parent="body")
            b.wheel(name, {"radius": _r(R - 0.045), "width": w, "rim_ratio": 0.58, "style": "disc", "spokes": 8, "segments": b.seg},
                    (side * xw, yy, R), 0 if side > 0 else 180)
            _lugs(b, name, side * xw, yy, R, w, n=18 if i else 16)
            names.append(name)
        b.pairs.append((names[1], names[0]))
        b.axles.append({"y": _r(yy), "ground": 0.0, "parts": names, "radius": _r(R)})
    b.facts["hood"] = _r(hood)
    b.facts["hood_range"] = types()["farm_tractor"]["hood"]
    b.facts["front_overhang"] = _r(fo)
    b.facts["nose_range"] = types()["farm_tractor"]["front_overhang"]
    return b


def _tank(b, s):
    L, HL, W, H, TL, n, Dw = s["length"], s["hull_length"], s["width"], s["height"], s["track_length"], int(s["road_wheels"]), s["wheel"]
    S = 0.64
    TH = 1.05
    G = W - S - 0.12
    b.part("hull")
    y0, y1 = _undercarriage(b, s, TL + TH * 0.6, G, S, TH, rollers=0, parent="hull", y_mid=0.15)
    Rw = Dw / 2
    for side in (1, -1):
        for k in range(n):
            yy = y0 + Rw * 0.3 + (y1 - y0 - Rw * 0.6) * k / max(1, n - 1)
            b.cyl("hull", "metal", (side * G / 2 - S * 0.35, yy, 0.06 + 0.03 + Rw - 0.004), (side * G / 2 + S * 0.35, yy, 0.06 + 0.03 + Rw - 0.004), Rw, seg=b.seg)
    hz0, hz1 = 0.45, 1.6
    prof = [(-HL / 2, hz0 + 0.35), (-HL / 2 + 0.5, hz0), (HL / 2 - 0.2, hz0), (HL / 2, hz0 + 0.3), (HL / 2, hz1),
            (-HL / 2 + 1.6, hz1), (-HL / 2 + 0.05, hz0 + 0.6)]
    b.prism("hull", "body", prof, "yz", -(G / 2 - S / 2 + 0.02), G / 2 - S / 2 + 0.02)
    for side in (1, -1):
        b.prism("hull", "body", [(-HL / 2 + 0.3, TH - 0.15), (HL / 2 - 0.05, TH - 0.15), (HL / 2 - 0.05, hz1 - 0.05), (-HL / 2 + 1.2, hz1 - 0.05)],
                "yz", side * (W / 2 - 0.05), side * (G / 2 - S / 2))
        b.box("hull", "body", (side * (W / 2 - 0.04), 0.0, TH - 0.2), (0.06, HL - 0.6, 0.55))
    ring = (0, 0.35, hz1)
    b.part("turret", at=ring, parent="hull")
    tw_, tl_ = W * 0.62, HL * 0.52
    plan = [(-tw_ * 0.3, -tl_ * 0.5), (tw_ * 0.3, -tl_ * 0.5), (tw_ * 0.5, -tl_ * 0.15), (tw_ * 0.5, tl_ * 0.5),
            (-tw_ * 0.5, tl_ * 0.5), (-tw_ * 0.5, -tl_ * 0.15)]
    plan = [(x, y + ring[1]) for x, y in plan]
    b.prism("turret", "body", plan, "xy", hz1 - 0.02, H - 0.1)
    b.prism("turret", "body", [(x * 0.92, ring[1] + (y - ring[1]) * 0.92) for x, y in plan], "xy", H - 0.12, H)
    b.cyl("turret", "metal", (0, ring[1], hz1 - 0.02), (0, ring[1], hz1 + 0.05), tw_ * 0.48, seg=b.seg)
    b.cyl("turret", "trim", (tw_ * 0.25, ring[1] + tl_ * 0.15, H - 0.02), (tw_ * 0.25, ring[1] + tl_ * 0.15, H + 0.12), 0.32, seg=16)
    trun = (0, ring[1] - tl_ * 0.5 + 0.1, (hz1 + H) / 2)
    b.part("gun", at=trun, parent="turret")
    tip_y = -L / 2 + 0.15  # the barrel reaches the vehicle's overall length
    b.box("gun", "body", (0, trun[1] - 0.1, trun[2]), (0.75, 0.4, 0.55))
    b.cyl("gun", "metal", (0, trun[1] - 0.25, trun[2]), (0, tip_y, trun[2]), 0.085, 0.07, seg=16)
    mid_y = (trun[1] + tip_y) / 2
    b.cyl("gun", "metal", (0, mid_y + 0.3, trun[2]), (0, mid_y - 0.3, trun[2]), 0.13, seg=16)
    b.facts["nose_range"] = None
    return b


# --- rail ---------------------------------------------------------------------------------------

RAIL_X = GAUGE / 2 + 0.035   # the rail head's middle
BACK = 0.68                  # a wheel's inner (flange) face: 1.36 m back to back


def track_piece(b, y0, y1):
    """Two rails on sleepers from y0 to y1; returns the rail top's height."""
    b.part("track")
    st = 0.14
    y = y0 + 0.2
    while y < y1 - 0.1:
        b.box("track", "sleeper", (0, y, st / 2), (2.5, 0.24, st))
        y += 0.65
    rail = [(-0.07, 0), (0.07, 0), (0.07, 0.012), (0.009, 0.03), (0.009, 0.115), (0.035, 0.122), (0.035, 0.16),
            (-0.035, 0.16), (-0.035, 0.122), (-0.009, 0.115), (-0.009, 0.03), (-0.07, 0.012)]
    rail = [(u, -0.006 if v == 0 else v + 0.002 if v == 0.16 else v) for u, v in rail]
    for side in (1, -1):
        b.prism("track", "rail", [(side * RAIL_X + u, st + v) for u, v in rail], "xz", y0, y1)
    return st + 0.16  # the wheels' treads; the rail heads stand 2 mm into them so they touch


def rail_wheelset(b, part, y, z0, r, spokes=0, crank=None, weight=False, hub=0.16):
    """A wheelset on the gauge: two wheels with flanges (tyre, hub, spokes or a disc), the axle, and
    the crankpins of a coupled wheel at crank = (radius, angle_right, angle_left) degrees."""
    zc = z0 + r
    wt = 0.135
    ri = r - min(0.075, r * 0.12)
    for side in (1, -1):
        axis = "x" if side > 0 else "-x"
        base = (side * BACK, y, zc)
        b.lathe(part, "rim", [(ri, 0), (r + 0.028, 0), (r + 0.028, 0.022), (r + 0.003, 0.038), (r, wt), (ri, wt)], base, axis,
                closed=True, seg=b.seg)
        b.lathe(part, "metal", [(0, 0.005), (hub, 0.005), (hub, wt + 0.02), (0, wt + 0.02)], base, axis, seg=16)
        xm = side * (BACK + wt / 2)
        if spokes and b.full:
            for k in range(spokes):
                a = 2 * math.pi * (k + 0.5) / spokes
                p0 = (y + hub * 0.85 * math.cos(a), zc + hub * 0.85 * math.sin(a))
                p1 = (y + (ri + 0.015) * math.cos(a), zc + (ri + 0.015) * math.sin(a))
                b.beam(part, "body" if False else "rim", [p0, p1], xm, 0.055, [0.075, 0.05])
        else:
            b.lathe(part, "rim", [(hub * 0.9, 0.035), (ri + 0.01, 0.05), (ri + 0.01, 0.09), (hub * 0.9, 0.105)], base, axis,
                    closed=True, seg=b.seg)
        if crank:
            rc, ang = crank[0], crank[1] if side > 0 else crank[2]
            a = math.radians(ang)
            py, pz = y + rc * math.cos(a), zc + rc * math.sin(a)
            b.cyl(part, "metal", (side * (BACK + 0.02), py, pz), (side * (BACK + wt + 0.02), py, pz), 0.11, seg=12)
            b.cyl(part, "metal", (side * (BACK + wt), py, pz), (side * (BACK + wt + 0.17), py, pz), 0.06, seg=10)
            if weight:
                opp = ang + 180
                outer = arc(y, zc, ri - 0.01, opp - 38, opp + 38, 8)
                inner = arc(y, zc, hub + 0.08, opp + 38, opp - 38, 6)
                b.prism(part, "rim", outer + inner, "yz", side * (BACK + 0.04), side * (BACK + 0.1))
    b.cyl(part, "metal", (-(BACK + 0.04), y, zc), (BACK + 0.04, y, zc), 0.09, seg=12)


def rail_plan(b, s):
    if s["type"] == "steam_locomotive":
        return _steam(b, s)
    return _railcar(b, s)


def _steam(b, s):
    st = table()["steam"]
    style = st["styles"][s["style"]]
    lead, drv, trail = (int(v) for v in s["arrangement"].split("-"))
    D, Dl, Dt, Dtd = s["driver"], s["leading_wheel"], s["trailing_wheel"], s["tender_wheel"]
    sp = s["coupled_spacing"]
    W, H = style["width"], style["height"]
    tender = bool(s["tender"])
    # distances from the front buffer face
    fo = {0: 1.75, 2: 1.45, 4: 1.55}[lead]
    lead_s = {0: [], 2: [fo], 4: [fo, fo + st["bogie_wheelbase"]]}[lead]
    first = fo if lead == 0 else (lead_s[-1] + (st["pony_to_driver"] if lead == 2 else st["bogie_to_driver"]))
    drivers = [first + sp * k for k in range(drv // 2)]
    trail_s = {0: [], 2: [drivers[-1] + st["driver_to_trailing"]], 4: [drivers[-1] + st["driver_to_trailing"], drivers[-1] + st["driver_to_trailing"] + 1.6]}[trail]
    last = (trail_s or drivers)[-1]
    engine_end = last + (1.1 if trail else 1.55) + (0.0 if tender else 1.6)
    t0 = engine_end + 0.3
    Lt = s["tender_length"] if tender else 0.0
    total = (t0 + Lt + 0.55) if tender else engine_end + 0.55
    Y = lambda v: v - total / 2
    z0 = track_piece(b, Y(-0.4), Y(total + 0.4)) if s["track"] else 0.028
    # the running plate runs level with the driving wheels' tops (higher still on an american engine)
    # and drops at the front, over the cylinders, to the buffer beam
    rp = z0 + max(style["running_plate"], D - 0.08) if s["style"] != "american" else z0 + max(style["running_plate"], D + 0.12)
    rp_lo = min(rp, z0 + 1.32)
    step1 = drivers[0] - D / 2 - 0.12
    step0 = max(0.9, step1 - 0.6)
    if rp - rp_lo < 0.1:
        rp_lo, step0, step1 = rp, 0.6, 0.6
    bc = z0 + style["boiler_centre"]
    rb = style["boiler_diameter"] / 2
    rs = rb + 0.05
    cab_roof = z0 + style["cab_roof"]
    b.facts.update({"arrangement": s["arrangement"], "drivers": len(drivers), "rail_top": _r(z0)})
    # frames, running plate, buffers, cylinders
    b.part("frames", attach=["track"] if s["track"] else [])
    fz0 = z0 + 0.6
    b.tag = "frames"
    frame = [(Y(0.6), fz0), (Y(engine_end - 0.05), fz0), (Y(engine_end - 0.05), rp), (Y(step1), rp), (Y(step0), rp_lo), (Y(0.6), rp_lo)]
    for side in (1, -1):
        b.prism("frames", "trim", frame, "yz", side * 0.575, side * 0.625)
    b.tag = "front buffer beam"
    b.box("frames", "accent" if s["style"] == "british" else "trim", (0, Y(0.635), z0 + 1.07), (2.6, 0.17, 0.46))
    for side in (1, -1):
        b.tag = "front buffers"
        bx = side * 0.87
        b.lathe("frames", "metal", [(0, 0), (0.1, 0), (0.1, 0.59), (0.0, 0.59)], (bx, Y(0.6), z0 + 1.065), "-y", seg=12)
        b.lathe("frames", "metal", [(0, 0), (0.21, 0), (0.22, 0.03), (0.21, 0.06), (0, 0.06)], (bx, Y(0.0), z0 + 1.065), "y", seg=16)
    b.tag = "front coupling hook"
    b.box("frames", "trim", (0, Y(0.45), z0 + 1.0), (0.12, 0.25, 0.1))
    b.tag = "rear drag beam"
    b.box("frames", "trim", (0, Y(engine_end - 0.08), (fz0 + rp) / 2), (2.4, 0.16, rp - fz0))
    b.tag = "running plate with valance"
    pw = W - 0.1
    plate = [(Y(0.55), rp_lo), (Y(step0), rp_lo), (Y(step1), rp), (Y(engine_end), rp)]
    b.plate_band("frames", "body", plate, 0.05, -pw / 2, pw / 2, -1)
    for side in (1, -1):
        b.plate_band("frames", "trim", [(Y(0.7), rp_lo - 0.04), (Y(step0), rp_lo - 0.04), (Y(step1), rp - 0.04), (Y(engine_end - 0.1), rp - 0.04)],
                     0.2, side * (pw / 2 - 0.04), side * pw / 2, -1)
    b.tag = "front lamp"
    b.box("frames", "lamp_clear", (0, Y(0.62), z0 + 1.38), (0.2, 0.16, 0.24))
    b.tag = "splashers"
    # splashers over the coupled wheels where they rise above the plate
    if z0 + D > rp - 0.02:
        for sv in drivers:
            outline = [(Y(sv) + (D / 2 + 0.06) * math.cos(math.radians(a)), z0 + D / 2 + (D / 2 + 0.06) * math.sin(math.radians(a)))
                       for a in range(0, 181, 10)]
            outline = [(y, z) for y, z in outline if z > rp - 0.03]
            if len(outline) >= 3:
                for side in (1, -1):
                    b.prism("frames", "body", outline, "yz", side * (BACK - 0.02), side * (BACK + 0.155))
    # cylinders, slide bars
    b.tag = None
    zc_cyl = min(z0 + D / 2 + 0.08, rp_lo - 0.33)
    cyl_c = (lead_s[0] + lead_s[-1]) / 2 + 0.5 if lead_s else drivers[0] - D / 2 - 0.75
    cyl_f, cyl_b = cyl_c - 0.55, cyl_c + 0.55
    cx = W / 2 - 0.36
    stroke = 0.33 if D > 1.6 else 0.3
    driven = drivers[min(1, len(drivers) - 1)] if len(drivers) >= 3 else drivers[0] if lead == 0 else drivers[-1]
    if len(drivers) == 4:
        driven = drivers[1]
    for side in (1, -1):
        b.tag = "outside cylinders"
        b.lathe("frames", "body", [(0, 0), (0.32, 0), (0.32, 0.06), (0.29, 0.06), (0.29, 1.04), (0.32, 1.04), (0.32, 1.1), (0, 1.1)],
                (side * cx, Y(cyl_f), zc_cyl), "y", seg=20)
        b.tag = "cylinder steam chests"
        b.box("frames", "trim", (side * (0.6 + cx - 0.2) / 2, Y(cyl_c), zc_cyl), (cx - 0.2 - 0.6 + 0.1, 0.9, 0.42))
        b.tag = "slide bars"
        for dz in (0.11, -0.11):
            b.box("frames", "metal", (side * 0.95, Y((cyl_b + driven - 1.6) / 2 + 0.05), zc_cyl + dz),
                  (0.06, max(0.4, driven - 1.6 - cyl_b + 0.1), 0.04))
    # saddle
    b.tag = "smokebox saddle"
    sb0 = 1.15 if lead else 0.9
    Lsb = 1.75
    b.box("frames", "trim", (0, Y(sb0 + Lsb / 2), (rp_lo + bc - rs * 0.6) / 2), (1.25, Lsb * 0.8, bc - rs * 0.6 - rp_lo + 0.04))
    # the boiler
    b.tag = None
    cab_l = 2.3
    cab_end = engine_end - 0.08 - (1.6 if not tender else 0.0)
    cab_front = cab_end - cab_l
    fb_back = cab_front + 0.55
    fb_len = min(2.9, 1.6 + 0.45 * len(drivers))
    fb_front = fb_back - fb_len
    b.part("boiler", parent="frames")
    b.tag = "smokebox"
    b.lathe("boiler", "trim", [(0, 0), (rs, 0), (rs, Lsb), (0, Lsb)], (0, Y(sb0), bc), "y", seg=b.seg)
    b.tag = "smokebox door (domed)"
    b.lathe("boiler", "trim", [(0, -0.12), (0.3, -0.11), (0.62, -0.07), (rs - 0.07, -0.02), (rs - 0.07, 0.01), (0, 0.01)],
            (0, Y(sb0), bc), "y", seg=b.seg)
    b.tag = "smokebox door dart"
    b.cyl("boiler", "metal", (0, Y(sb0 - 0.1), bc), (0, Y(sb0 - 0.16), bc), 0.07, seg=10)
    b.tag = "boiler barrel"
    b.lathe("boiler", "body", [(0, 0), (rb * 0.96, 0), (rb, fb_front - sb0 - Lsb + 0.1), (0, fb_front - sb0 - Lsb + 0.1)],
            (0, Y(sb0 + Lsb - 0.05), bc), "y", seg=b.seg)
    b.tag = "firebox"
    fw = min(W - 0.72, 2.0)
    fb_h = bc + rb - rp
    b.loft("boiler", "body", [{"at": Y(fb_front), "width": fw * 0.95, "height": fb_h, "lift": rp + fb_h / 2, "exponent": 3.2},
                              {"at": Y(fb_back), "width": fw, "height": fb_h + 0.02, "lift": rp + fb_h / 2 + 0.01, "exponent": 3.2}], "y", 24)
    b.tag = "chimney"
    ch_base = bc + rs * 0.92
    chh = z0 + H - ch_base
    chy = Y(sb0 + Lsb * 0.55)
    b.lathe("boiler", "trim", [(0, 0), (0.46, 0), (0.34, 0.1), (0.29, max(0.12, chh - 0.08)), (0.33, max(0.14, chh - 0.04)),
                               (0.33, chh), (0, chh)], (0, chy, ch_base), "z", seg=20)
    b.tag = "dome"
    dbase = bc + rb * 0.9
    dh = z0 + H - 0.08 - dbase
    dy = Y((sb0 + Lsb + fb_front) / 2)
    b.lathe("boiler", "body", [(0, 0), (0.52, 0), (0.42, 0.12), (0.38, max(0.15, dh - 0.22)), (0.3, max(0.2, dh - 0.07)),
                               (0.15, dh - 0.01), (0, dh)], (0, dy, dbase), "z", seg=20)
    b.tag = "safety valve"
    b.lathe("boiler", "metal", [(0, 0), (0.1, 0), (0.1, 0.16), (0.13, 0.19), (0, 0.21)], (0, Y(fb_front + 0.25), bc + rb - 0.05), "z", seg=12)
    b.tag = "boiler bands"
    for k in range(3):
        bz = Y(sb0 + Lsb + (fb_front - sb0 - Lsb) * (k + 1) / 4)
        b.lathe("boiler", "metal", [(0, 0), (rb + 0.012, 0), (rb + 0.012, 0.05), (0, 0.05)], (0, bz, bc), "y", seg=b.seg)
    # the cab
    b.tag = "cab with side windows and spectacles"
    b.part("cab", parent="frames")
    cy = Y(cab_front + cab_l / 2)
    spec_z = (rp + 1.62 - z0 + z0, rp + 2.0)
    pockets = [["front", (side * (W / 2 - 0.27), (spec_z[0] + spec_z[1]) / 2, 0.3, 0.32, 0.12), 0.04, "glass"] for side in (1, -1)]
    for face in ("left", "right"):
        pockets.append([face, (-cab_l / 2 + 0.5, _r(rp + 1.55), 0.5, 0.5, 0.05), 0.035, "glass"])
        pockets.append([face, (cab_l / 2 - 0.5, _r(rp + 0.85), 0.62, 1.45, 0.08), 0.06, "trim"])
    b.body("cab", {"width": W, "length": cab_l, "height": _r(cab_roof), "floor": _r(rp - 0.02), "roof_radius": 0.5},
           (0, cy, 0), pockets)
    b.glass.append("cab")
    b.tag = "side tanks and bunker"
    if not tender:  # a tank engine: side tanks and a coal bunker
        for side in (1, -1):
            b.box("cab", "body", (side * (W / 2 - 0.35), Y((fb_front - 0.6 + cab_front) / 2), rp + 0.65),
                  (0.62, cab_front - fb_front + 0.6, 1.3))
        b.box("cab", "body", (0, Y(cab_end + 0.8), rp + 0.6), (W - 0.2, 1.55, 1.2))
    # wheels: the leading bogie or pony, the coupled wheels, the trailing truck
    b.tag = None
    def truck(name, axles, dia, kind):
        mid = (axles[0] + axles[-1]) / 2
        b.tag = "carrying wheels and truck"
        b.part(name, at=(0, Y(mid), z0 + dia / 2), parent="frames")
        span = axles[-1] - axles[0] + 0.8
        b.box(name, "trim", (0, Y(mid), (z0 + dia / 2 - 0.15 + fz0 + 0.15) / 2), (1.25, span, fz0 + 0.15 - (z0 + dia / 2 - 0.15)))
        for k, sv in enumerate(axles):
            wname = f"{name}_wheelset_{k + 1}"
            b.part(wname, at=(0, Y(sv), z0 + dia / 2), parent=name)
            rail_wheelset(b, wname, Y(sv), z0, dia / 2, spokes=10 if dia > 0.9 else 0)
            b.axles.append({"y": _r(Y(sv)), "ground": _r(z0 - 0.028), "parts": [wname], "radius": _r(dia / 2)})
    if lead_s:
        truck("bogie" if lead == 4 else "pony_truck", lead_s, Dl, "lead")
    b.tag = None
    rc = stroke
    ang_r, ang_l = 245.0, 335.0
    nsp = max(12, int(round(D * 9)))
    for k, sv in enumerate(drivers):
        b.tag = "driving wheels (spoked, with crankpins)"
        name = f"driving_wheelset_{k + 1}"
        b.part(name, at=(0, Y(sv), z0 + D / 2), parent="frames")
        rail_wheelset(b, name, Y(sv), z0, D / 2, spokes=nsp, crank=(rc, ang_r, ang_l), weight=True, hub=0.2)
        b.axles.append({"y": _r(Y(sv)), "ground": _r(z0 - 0.028), "parts": [name], "radius": _r(D / 2)})
    b.tag = None
    if trail_s:
        truck("trailing_truck", trail_s, Dt, "trail")
    # rods: the coupling rods join the crankpins, the connecting rod runs to the crosshead
    zc_d = z0 + D / 2
    for side, ang in ((1, ang_r), (-1, ang_l)):
        a = math.radians(ang)
        pin = lambda sv: (Y(sv) + rc * math.cos(a), zc_d + rc * math.sin(a))
        nm = "right" if side > 0 else "left"
        if len(drivers) > 1:
            b.tag = "coupling rods"
            cname = f"coupling_rod_{nm}"
            p_driven = pin(driven)
            b.part(cname, at=(side * 0.87, p_driven[0], p_driven[1]), parent=f"driving_wheelset_{drivers.index(driven) + 1}")
            b.beam(cname, "metal", [pin(drivers[0]), pin(drivers[-1])], side * 0.87, 0.045, 0.12)
            for sv in drivers:
                p = pin(sv)
                b.cyl(cname, "metal", (side * 0.845, p[0], p[1]), (side * 0.895, p[0], p[1]), 0.085, seg=12)
        b.tag = None
        p = pin(driven)
        xh = (Y(cyl_b) + 0.35 + rc * (1 + math.cos(a)) * 0.5, zc_cyl)
        b.tag = "connecting rods and crossheads"
        rname = f"connecting_rod_{nm}"
        b.part(rname, at=(side * 0.95, p[0], p[1]), parent=f"driving_wheelset_{drivers.index(driven) + 1}")
        b.beam(rname, "metal", [xh, p], side * 0.95, 0.05, [0.12, 0.16])
        b.cyl(rname, "metal", (side * 0.925, p[0], p[1]), (side * 0.975, p[0], p[1]), 0.1, seg=12)
        b.box(rname, "metal", (side * 0.95, xh[0], xh[1]), (0.12, 0.3, 0.26))
    # the tender
    if tender:
        b.tag = "tender body with coal space"
        b.part("tender", attach=["track"] if s["track"] else [])
        tw = min(W, 2.72)
        tf = z0 + 1.25
        ttop = cab_roof - 0.5
        ty = Y(t0 + Lt / 2)
        b.body("tender", {"width": _r(tw), "length": _r(Lt), "height": _r(ttop), "floor": _r(tf), "roof_radius": 0.06},
               (0, ty, 0), [["top", (0.0, _r(-Lt / 2 + Lt * 0.36), _r(tw - 0.22), _r(Lt * 0.62), 0.05), 0.5, "coal"]])
        for side in (1, -1):
            b.tag = "tender frames"
            b.box("tender", "trim", (side * 0.6, ty, (z0 + 0.6 + tf) / 2), (0.05, Lt - 0.2, tf - z0 - 0.6 + 0.02))
            b.tag = "tender rear buffers"
            b.lathe("tender", "metal", [(0, 0), (0.1, 0), (0.1, 0.37), (0.0, 0.37)], (side * 0.87, Y(t0 + Lt), z0 + 1.065), "y", seg=12)
            b.lathe("tender", "metal", [(0, 0), (0.21, 0), (0.22, 0.03), (0.21, 0.06), (0, 0.06)], (side * 0.87, Y(t0 + Lt + 0.35), z0 + 1.065), "y", seg=16)
        b.tag = "tender rear beam"
        b.box("tender", "trim", (0, Y(t0 + Lt - 0.05), z0 + 1.07), (2.5, 0.17, 0.4))
        b.tag = "fall plate between engine and tender"
        b.box("tender", "trim", (0, Y((engine_end - 0.15 + t0 + 0.15) / 2), rp - 0.03), (1.0, t0 - engine_end + 0.3, 0.05))
        b.tag = "tender wheels"
        n_t = 4 if Lt >= 7.0 else 3
        span = min(1.9 * (n_t - 1), Lt - 2.4)
        tax = [t0 + Lt / 2 - span / 2 + span * k / (n_t - 1) for k in range(n_t)]
        for k, sv in enumerate(tax):
            name = f"tender_wheelset_{k + 1}"
            b.part(name, at=(0, Y(sv), z0 + Dtd / 2), parent="tender")
            rail_wheelset(b, name, Y(sv), z0, Dtd / 2, spokes=0)
            b.axles.append({"y": _r(Y(sv)), "ground": _r(z0 - 0.028), "parts": [name], "radius": _r(Dtd / 2)})
    b.tag = None
    b.facts["front_overhang"] = _r((lead_s or drivers)[0])
    b.facts["front_y"] = _r(Y(0))  # the buffers' faces
    b.facts["nose_range"] = [1.2, 2.0]
    b.facts["smokebox_ahead"] = _r((lead_s or drivers)[0] - (sb0 - 0.12))
    return b


def _railcar(b, s):
    kind = s["type"]
    L, W, H = s["length"], s["width"], s["height"]
    bcen, bwb, D = s["bogie_centres"], s["bogie_wheelbase"], s["wheel"]
    n_ax = int(types()[kind]["axles_per_bogie"])
    R = D / 2
    tram = kind == "tram"
    coach = kind == "rail_coach"
    loco = kind in ("diesel_locomotive", "electric_locomotive")
    z0 = track_piece(b, -L / 2 - 0.4, L / 2 + 0.4) if s["track"] else 0.028
    floor = z0 + (s["floor"] if tram else 1.18 if loco else 1.2)
    pant = kind in ("electric_locomotive", "tram")
    body_top = z0 + H - (0.35 if pant else 0.0)
    Lb = L - (0.0 if tram else 0.7)
    pockets, doors, lamps = [], [], []
    for face, sgn in (("front", 1), ("back", 1)):
        for side in (1, -1):
            lamps.append((face, side * (W / 2 - 0.35), floor + 0.35 - z0 * 0 + 0.0, 0.18, "lamp_clear"))
            lamps.append((face, side * (W / 2 - 0.6), floor + 0.35, 0.12, "lamp_red"))
    ws = (body_top - (1.15 if loco else 1.25), body_top - 0.35, 0.3 if loco else 0.18)
    if coach:
        ws = None
        for face in ("left", "right"):
            for c in (-Lb / 2 + 0.9, Lb / 2 - 0.9):
                doors.append((face, _r(c), 0.8, _r(floor + 0.05), _r(body_top - 0.35)))
        pockets += side_windows(-Lb / 2 + 1.5, Lb / 2 - 1.5, floor + 0.85, body_top - 0.55, (), pitch=1.9)
        lamps = []
    elif tram:
        dpos = [(-Lb / 2 + 1.8 + (Lb - 3.6) * k / 3) for k in range(4)]
        for face in ("left", "right"):
            for c in dpos:
                doors.append((face, _r(c), 1.3, _r(floor + 0.03), _r(body_top - 0.4)))
        pockets += side_windows(-Lb / 2 + 0.8, Lb / 2 - 0.8, floor + 0.85, body_top - 0.4, [(c, 1.3) for c in dpos], pitch=1.6,
                                left_doors=[(c, 1.3) for c in dpos])
        ws = (floor + 0.85, body_top - 0.25, 0.12)
    else:
        for face in ("left", "right"):
            for c in (-Lb / 2 + 1.05, Lb / 2 - 1.05):
                pockets.append([face, (c, _r(body_top - 0.85), 0.55, 0.5, 0.05), 0.035, "glass"])
                doors.append((face, _r(c + (0.55 if c < 0 else -0.55)), 0.7, _r(floor + 0.1), _r(body_top - 0.4), False))
            for k in range(4):
                gy = -Lb / 2 + 2.4 + (Lb - 4.8) * (k + 0.5) / 4
                pockets.append([face, (_r(gy), _r(body_top - 0.75), _r((Lb - 4.8) / 4 - 0.25), 0.55, 0.03), 0.03, "trim"])
    b.part("body", attach=["track"] if s["track"] else [])
    b.body("body", {"width": W, "length": _r(Lb), "height": _r(body_top), "floor": _r(floor), "roof_radius": 0.4 if not loco else 0.3,
                    "windshield": ws, "rear_window": ws, "doors": doors, "lamps": lamps}, (0, 0, 0), pockets,
           {"axles": [_r(c + d) for c in (-bcen / 2, bcen / 2) for d in ([-bwb / 2, 0, bwb / 2] if n_ax == 3 else [-bwb / 2, bwb / 2])],
            "radius": _r(R + 0.06), "depth": _r(W / 2 - 0.55)} if tram else None)
    b.glass.append("body")
    if not tram:
        b.box("body", "trim", (0, 0, floor - 0.3), (W - 0.6, bcen - bwb - 1.4, 0.6))
        for yy in (-Lb / 2, Lb / 2):
            sgn = -1 if yy < 0 else 1
            b.box("body", "trim", (0, yy + sgn * 0.08, z0 + 1.07), (2.4, 0.2, 0.4))
            for side in (1, -1):
                b.lathe("body", "metal", [(0, 0), (0.1, 0), (0.1, 0.32), (0, 0.32)], (side * 0.87, yy, z0 + 1.065), "y" if sgn > 0 else "-y", seg=12)
                b.lathe("body", "metal", [(0, 0), (0.2, 0), (0.21, 0.03), (0.2, 0.05), (0, 0.05)], (side * 0.87, yy + sgn * 0.3, z0 + 1.065),
                        "y" if sgn > 0 else "-y", seg=16)
    else:
        for side in (1, -1):
            b.box("body", "trim", (side * (W / 2 - 0.01), 0, floor + 0.15), (0.03, Lb - 0.4, 0.1))
    if pant:
        b.part("pantograph", at=(0, -L * 0.18, body_top), parent="body")
        py = -L * 0.18
        b.box("pantograph", "trim", (0, py, body_top + 0.06), (1.2, 1.1, 0.12))
        top_z = z0 + H - 0.04
        b.beam("pantograph", "metal", [(py + 0.4, body_top + 0.1), (py - 0.6, top_z - 0.08)], 0, 0.06, 0.06)
        b.beam("pantograph", "metal", [(py - 0.6, top_z - 0.08), (py + 0.5, top_z)], 0, 0.05, 0.05)
        b.box("pantograph", "metal", (0, py + 0.5, top_z), (1.7, 0.1, 0.05))
    for k, yc in enumerate((-bcen / 2, bcen / 2)):
        name = f"bogie_{k + 1}"
        b.part(name, at=(0, yc, z0 + R), parent="body")
        sf_top = floor + 0.02
        for side in (1, -1):
            b.box(name, "trim", (side * 0.95, yc, z0 + R + 0.05), (0.12, bwb + 0.9, 0.42))
        b.box(name, "trim", (0, yc, (z0 + R + 0.22 + sf_top) / 2), (2.0, 0.5, sf_top - z0 - R - 0.22))
        axles = [yc + d for d in ([-bwb / 2, 0, bwb / 2] if n_ax == 3 else [-bwb / 2, bwb / 2])]
        for j, ya in enumerate(axles):
            wname = f"{name}_wheelset_{j + 1}"
            b.part(wname, at=(0, ya, z0 + R), parent=name)
            rail_wheelset(b, wname, ya, z0, R)
            for side in (1, -1):
                b.box(name, "metal", (side * 0.92, ya, z0 + R), (0.2, 0.32, 0.3))
            b.axles.append({"y": _r(ya), "ground": _r(z0 - 0.028), "parts": [wname], "radius": _r(R)})
    b.axles.sort(key=lambda a: a["y"])
    b.facts["front_overhang"] = _r(b.axles[0]["y"] + L / 2) if b.axles else None
    half = (L - bcen - bwb) / 2
    b.facts["nose_range"] = [_r(half * 0.85), _r(half * 1.15 + 0.8)]
    return b


# --- hulls --------------------------------------------------------------------------------------

def hull_plan(b, s):
    return _boat(b, s) if s["type"] == "boat" else _aircraft(b, s)


def _boat(b, s):
    L, B, Dp = s["length"], s["beam"], s["depth"]
    n = 14
    stations = 12
    rings = []
    for i in range(stations + 1):
        t = i / stations
        half = B / 2 * (math.sin(math.pi / 2 * min(1.0, t / 0.5)) ** 0.75 if t < 0.5 else 1 - 0.1 * (t - 0.5) / 0.5)
        half = max(0.02, half)
        zk = Dp * 0.55 * (1 - t / 0.35) ** 2 if t < 0.35 else 0.0
        zd = Dp + 0.25 * Dp * (1 - t) ** 2
        zc = zk + min(zd - zk - 0.05, 0.25 * half + 0.1)
        y = -L / 2 + L * t
        ring = []
        side_pts = [(0.0, zk), (half * 0.45, zk + (zc - zk) * 0.5), (half * 0.92, zc), (half, zc + (zd - zc) * 0.4),
                    (half * 0.99, zd), (half * 0.6, zd + 0.02), (0.0, zd + 0.03)]
        right = side_pts
        left = [(-x, z) for x, z in reversed(side_pts[1:-1])]
        for x, z in right + left:
            ring.append((x, y, z))
        rings.append(ring)
    b.part("hull")
    b.sections("hull", "body", rings)
    cab_l = L * 0.3
    b.body("hull", {"width": _r(B * 0.6), "length": _r(cab_l), "height": _r(Dp + 1.05), "floor": _r(Dp * 0.9), "roof_radius": 0.12,
                    "windshield": (_r(Dp + 0.45), _r(Dp + 0.95), 0.06)}, (0, -L * 0.02, 0),
           [[f, (0.0, _r(Dp + 0.7), _r(cab_l - 0.5), 0.3, 0.04), 0.03, "glass"] for f in ("left", "right")])
    b.glass.append("hull")
    for side in (1, -1):
        b.tube("hull", "chrome", [(side * B * 0.3, -L * 0.42, Dp + 0.28), (side * B * 0.44, -L * 0.2, Dp + 0.28),
                                  (side * B * 0.44, L * 0.1, Dp + 0.28)], 0.02, 6)
        for yy in (-L * 0.42, -L * 0.2, L * 0.1):
            xx = side * (B * 0.3 if yy < -L * 0.4 else B * 0.44)
            b.tube("hull", "chrome", [(xx, yy, Dp + 0.0), (xx, yy, Dp + 0.3)], 0.015, 6)
    b.part("motor", at=(0, L / 2 + 0.1, Dp), parent="hull")
    b.box("motor", "trim", (0, L / 2 + 0.2, Dp + 0.1), (0.4, 0.5, 0.55))
    b.box("motor", "trim", (0, L / 2 + 0.25, (0.03 + Dp * 0.9) / 2), (0.12, 0.18, Dp * 0.9 - 0.03))
    b.facts["nose_range"] = None
    return b


def _aircraft(b, s):
    L, span, H = s["length"], s["span"], s["height"]
    gear = 0.55
    fz = gear + 0.75
    st = [{"at": -L / 2 + 0.05, "width": 0.3, "height": 0.3, "lift": fz + 0.1},
          {"at": -L / 2 + 0.45, "width": 0.95, "height": 0.95, "lift": fz + 0.12},
          {"at": -L / 2 + 1.6, "width": 1.12, "height": 1.35, "lift": fz + 0.25},
          {"at": -L / 2 + 3.0, "width": 1.08, "height": 1.3, "lift": fz + 0.25},
          {"at": -L / 2 + 4.6, "width": 0.6, "height": 0.7, "lift": fz + 0.38},
          {"at": L / 2 - 0.05, "width": 0.12, "height": 0.3, "lift": fz + 0.55}]
    b.part("fuselage")
    b.loft("fuselage", "body", st, "y", 20)
    b.loft("fuselage", "glass", [{"at": -L / 2 + 1.25, "width": 1.0, "height": 0.6, "lift": fz + 0.62},
                                 {"at": -L / 2 + 2.0, "width": 1.15, "height": 0.95, "lift": fz + 0.55},
                                 {"at": -L / 2 + 2.9, "width": 1.08, "height": 0.85, "lift": fz + 0.55}], "y", 20)
    b.glass.append("fuselage")
    wz = fz + 0.86
    wy = -L / 2 + 2.1
    b.loft("fuselage", "body", [{"at": -span / 2, "width": 1.25, "height": 0.1, "lift": wz},
                                {"at": 0, "width": 1.5, "height": 0.17, "lift": wz},
                                {"at": span / 2, "width": 1.25, "height": 0.1, "lift": wz}], "x", 12, offset=(0, wy, 0))
    for side in (1, -1):
        b.tube("fuselage", "body", [(side * 0.5, wy + 0.2, fz - 0.1), (side * span * 0.17, wy + 0.1, wz - 0.03)], 0.04, 6)
    ty = L / 2 - 0.45
    b.loft("fuselage", "body", [{"at": -1.6, "width": 0.7, "height": 0.06, "lift": fz + 0.55},
                                {"at": 0, "width": 0.9, "height": 0.08, "lift": fz + 0.55},
                                {"at": 1.6, "width": 0.7, "height": 0.06, "lift": fz + 0.55}], "x", 10, offset=(0, ty, 0))
    b.loft("fuselage", "accent", [{"at": fz + 0.5, "width": 0.08, "height": 1.2, "lift": 0},
                                  {"at": H - 0.02, "width": 0.05, "height": 0.7, "lift": 0}], "z", 10, offset=(0, ty - 0.1, 0))
    for side in (1, -1):
        foot = (side * 1.15, wy + 0.45, gear * 0.5 + 0.05)
        b.tube("fuselage", "metal", [(side * 0.4, wy + 0.45, fz - 0.2), foot], 0.035, 6)
        b.part(f"wheel_main_{'right' if side > 0 else 'left'}", at=(side * 1.15, wy + 0.45, 0.25), parent="fuselage")
        b.lathe(f"wheel_main_{'right' if side > 0 else 'left'}", "tyre", [(0, -0.07), (0.2, -0.07), (0.25, -0.04), (0.25, 0.04), (0.2, 0.07), (0, 0.07)],
                (side * 1.15, wy + 0.45, 0.25), "x", seg=20)
    nose = (0, -L / 2 + 0.7, 0.2)
    b.tube("fuselage", "metal", [(0, nose[1], fz - 0.3), (0, nose[1], 0.2)], 0.03, 6)
    b.part("wheel_nose", at=nose, parent="fuselage")
    b.lathe("wheel_nose", "tyre", [(0, -0.05), (0.15, -0.05), (0.2, -0.03), (0.2, 0.03), (0.15, 0.05), (0, 0.05)], nose, "x", seg=20)
    b.part("propeller", at=(0, -L / 2 + 0.05, fz + 0.1), parent="fuselage")
    b.lathe("propeller", "trim", [(0, 0), (0.14, 0), (0.08, 0.2), (0, 0.26)], (0, -L / 2 + 0.06, fz + 0.1), "-y", seg=16)
    b.tube("propeller", "trim", [(0, -L / 2 - 0.06, fz + 0.1 - 0.95), (0, -L / 2 - 0.06, fz + 0.1 + 0.95)], 0.04, 6)
    b.axles = [{"y": _r(nose[1]), "ground": 0.0, "parts": ["wheel_nose"], "radius": 0.2},
               {"y": _r(wy + 0.45), "ground": 0.0, "parts": ["wheel_main_left", "wheel_main_right"], "radius": 0.25}]
    b.pairs.append(("wheel_main_left", "wheel_main_right"))
    b.facts["nose_range"] = None
    return b


PLANNERS = {"box": box_plan, "two_wheels": two_wheels_plan, "tracks_arms": tracks_plan, "rail": rail_plan, "hull": hull_plan}


def layout(sheet, detail="full"):
    """The vehicle's parts from a clean sheet: {"parts": {name: {at, parent, attach, pieces}}, "size",
    "lo", "hi", "axles", "glass", "pairs", "facts", "paint"}."""
    b = Build(sheet, detail)
    PLANNERS[sheet["plan"]](b, sheet)
    out = b.result()
    out["paint"] = paint(sheet)
    return out


# --- materials ----------------------------------------------------------------------------------

def paint(sheet):
    c = sheet["colours"]
    body, accent, trim = rgb(c["body"]), rgb(c["accent"]), rgb(c["trim"])
    kind = sheet["type"]
    rough = 0.55 if sheet["plan"] in ("tracks_arms",) else 0.38
    out = {"body": {"kind": "paint", "color": body, "roughness": rough},
           "door": {"kind": "paint", "color": [v * 0.9 for v in body], "roughness": rough},
           "accent": {"kind": "paint", "color": accent, "roughness": rough},
           "trim": {"kind": "matte", "color": trim, "roughness": 0.6},
           "glass": {"kind": "glass"},
           "lamp_clear": {"kind": "lamp", "color": [0.94, 0.94, 0.9]},
           "lamp_red": {"kind": "lamp", "color": [0.75, 0.04, 0.04]},
           "lamp_amber": {"kind": "lamp", "color": [0.95, 0.55, 0.05]},
           "beacon": {"kind": "lamp", "color": [0.1, 0.25, 0.95]},
           "tyre": {"kind": "rubber"},
           "rim": {"kind": "metal", "color": [0.72, 0.73, 0.75]},
           "metal": {"kind": "metal", "color": [0.36, 0.37, 0.39]},
           "chrome": {"kind": "chrome"},
           "seat": {"kind": "leather", "color": [0.08, 0.08, 0.085]},
           "track": {"kind": "metal", "color": [0.2, 0.2, 0.21]},
           "coal": {"kind": "matte", "color": [0.04, 0.04, 0.045], "roughness": 0.9},
           "rail": {"kind": "metal", "color": [0.45, 0.42, 0.4]},
           "sleeper": {"kind": "matte", "color": [0.3, 0.24, 0.18], "roughness": 0.9}}
    if sheet["plan"] in ("rail", "tracks_arms"):  # satin paint: a mirror clear coat is a car's, not a machine's
        for slot in ("body", "door", "accent"):
            out[slot] = dict(out[slot], kind="satin", roughness=0.48)
    if sheet["plan"] == "rail":
        out["rim"] = {"kind": "satin", "color": body if kind == "steam_locomotive" else [0.12, 0.12, 0.13], "roughness": 0.45}
    if kind in ("bicycle", "mountain_bike"):
        out["rim"] = {"kind": "metal", "color": [0.15, 0.15, 0.16]}
    if kind in ("excavator", "bulldozer", "wheel_loader", "forklift", "tank"):
        out["metal"] = {"kind": "matte", "color": [0.17, 0.17, 0.18], "roughness": 0.55}
    if kind == "fire_engine":
        out["door"] = {"kind": "metal", "color": [0.78, 0.79, 0.8]}
    return out


# --- what the path offers: describe, schema, kinds, scripts, checks ------------------------------

def describe(sheet):
    kind = sheet["type"].replace("_", " ")
    paint_name = colour_name(sheet["colours"]["body"])
    if sheet["type"] == "steam_locomotive":
        return (f"a {paint_name} {sheet['arrangement']} steam locomotive " + ("with its tender" if sheet["tender"] else "(a tank engine)")
                + f", {sheet['style']} outline")
    if sheet["type"] == "excavator":
        return f"a {sheet['operating_tonnes']:g}-tonne {paint_name} crawler excavator, arm {sheet.get('pose', 'working')}"
    if sheet["type"] == "tractor_unit" and sheet.get("trailer"):
        return f"a {paint_name} tractor unit with a {sheet['trailer_length']:g} m box trailer"
    size = sheet.get("length")
    return f"a {paint_name} {kind}" + (f", {size:g} m long" if size else "")


def schema():
    out = {"type": "one of: " + ", ".join(types()),
           "seed": "a whole number: change it for another vehicle of the same type (colour, proportions inside the real ranges)",
           "colours": "{body, accent, trim}: #rrggbb paint colours (body is the main paint)",
           "numbers": "any of the type's numbers below, in metres (angles in degrees); leave out what you have no reason to "
                      "set. Each is [least, usual, most].",
           "types": {}}
    for kind, row in types().items():
        out["types"][kind] = {"plan": PLAN_WORDS[row["plan"]], **{k: v for k, v in numbers(kind).items()}}
    out["options"] = {"axles": OPTIONS["box"]["axles"], "trailer": OPTIONS["box"]["trailer"],
                      "arrangement": "steam_locomotive only, Whyte notation: " + ", ".join(table()["steam"]["arrangements"]),
                      "tender": OPTIONS["rail"]["tender"], "style": OPTIONS["rail"]["style"], "track": OPTIONS["rail"]["track"],
                      "pose": OPTIONS["tracks_arms"]["pose"]}
    return out


def kinds():
    return {"types": list(types()), "plans": {p: [k for k, r in types().items() if r["plan"] == p] for p in PLANS},
            "styles": list(table()["steam"]["styles"]), "arrangements": table()["steam"]["arrangements"]}


def size(sheet):
    w, d, h = layout(sheet, "background")["size"]
    return (w, d, h)


def _json(obj):
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=True)


PART = '''"""A part of {what}, built by the vehicle path from its sheet (pivot at its own origin)."""
import json

from bpy_lib import vehicle_kit as vk

PART = json.loads(r\'\'\'{spec}\'\'\')


def build():
    return vk.build_part(PART)
'''

ASSEMBLY = '''"""{what}: every part placed on its pivot, the moving ones parented, and what the checks need measured."""
import json
import os

from bpy_lib import vehicle_kit as vk

LAYOUT = json.loads(r\'\'\'{spec}\'\'\')


def assemble(parts):
    vk.assemble(parts, LAYOUT, os.path.join(os.path.dirname(__file__), "path_report.json"))
'''

MATERIALS = '''"""{what}: each surface slot filled with its material."""
import json

from bpy_lib import vehicle_kit as vk

PAINT = json.loads(r\'\'\'{spec}\'\'\')


def apply(parts):
    vk.paint(parts, PAINT)
'''


def scripts(sheet, detail="full"):
    lay = layout(sheet, detail)
    what = describe(sheet).replace('"', "'")
    code = {}
    for name, p in lay["parts"].items():
        code[f"parts/{name}.py"] = PART.format(what=what, spec=_json(p))
    places = {n: {"at": p["at"], "parent": p["parent"], "attach": p["attach"]} for n, p in lay["parts"].items()}
    code["assembly.py"] = ASSEMBLY.format(what=what[0].upper() + what[1:], spec=_json({"parts": places}))
    code["materials.py"] = MATERIALS.format(what=what[0].upper() + what[1:], spec=_json(lay["paint"]))
    return code


def plan_entries(sheet):
    lay = layout(sheet, "background")
    out = []
    for name, p in lay["parts"].items():
        moves = p["parent"] is not None and p["at"] != [0, 0, 0]
        out.append({"name": name, "description": f"built by the vehicle path from its sheet"
                    + (f"; turns about its pivot at {p['at']}" if moves else "")})
    return out


TOL = 0.03


def checks(sheet, measure, report):
    """The vehicle judged from what was built: wheelbase, overhangs and wheel size against the
    type's table, the nose first; wheels on the ground and in their arches; both sides alike; dark
    glass where the vehicle has glass."""
    lay = layout(sheet, "background")
    parts = (report or {}).get("parts") or {}
    gates, warnings = {}, []
    row = types()[sheet["type"]]
    # wheels on the ground
    bad, centres = [], []
    for axle in lay["axles"]:
        ys = []
        for name in axle["parts"]:
            p = parts.get(name)
            if not p:
                bad.append(f"{name} was not built")
                continue
            lo, hi = p["lo"], p["hi"]
            if abs(lo[2] - axle["ground"]) > 0.012:
                bad.append(f"{name}'s lowest point is at {lo[2]:.3f} m, the ground under it at {axle['ground']:.3f} m")
            ys.append((lo[1] + hi[1]) / 2)
        if ys:
            centres.append(sum(ys) / len(ys))
    if lay["axles"]:
        gates["wheels_on_ground"] = {"pass": not bad, "detail": "every wheel stands on the ground" if not bad else "; ".join(bad[:6])}
    # wheelbase and overhangs, measured on the built wheels
    if len(centres) >= 2 and "wheelbase" in sheet:
        model_front = (measure or {}).get("bbox", {}).get("min", [0, 0, 0])[1] if measure else lay["lo"][1]
        wb_m = centres[-1] - centres[0]
        if sheet["plan"] == "box":  # the vehicle's own axles, not a trailer's
            n_own = len(_box_axles(sheet))
            wb_m = (centres[n_own - 1] if len(centres) >= n_own else centres[-1]) - centres[0]
        want = _box_axles(sheet)[-1] - _box_axles(sheet)[0] if sheet["plan"] == "box" else sheet["wheelbase"]
        lo_wb, _, hi_wb = row["wheelbase"]
        ok = abs(wb_m - want) <= max(TOL, 0.02 * want) and lo_wb - 0.01 <= sheet["wheelbase"] <= hi_wb + 0.01
        gates["wheelbase"] = {"pass": ok, "detail": f"first to last axle {wb_m:.2f} m (sheet {want:.2f} m; the type's "
                                                    f"wheelbase is {lo_wb:g} to {hi_wb:g} m)"}
    if "wheel" in sheet and lay["axles"]:
        r_want = max(a["radius"] for a in lay["axles"])
        built = [(parts[n]["hi"][2] - parts[n]["lo"][2]) / 2 for a in lay["axles"] for n in a["parts"] if n in parts]
        if built:
            lo_w, _, hi_w = row["wheel"]
            r_got = max(built)
            ok = lo_w / 2 - 0.035 <= r_got <= hi_w / 2 + 0.035
            gates["wheel_size"] = {"pass": ok, "detail": f"largest wheel {2 * r_got:.2f} m across (the type's {lo_w:g} to {hi_w:g} m)"}
    # the nose: the user's first complaint on vehicles
    facts = lay["facts"]
    nose = facts.get("nose_range")
    if nose and centres:
        own = [p["lo"][1] for n, p in parts.items() if n != "track"]
        model_front = facts["front_y"] if facts.get("front_y") is not None else (min(own) if own else lay["lo"][1])
        fo_m = centres[0] - model_front
        ok = nose[0] - 0.05 <= fo_m <= nose[1] + 0.05
        gates["nose"] = {"pass": ok, "detail": f"front face to first axle {fo_m:.2f} m (real range {nose[0]:g} to {nose[1]:g} m)"}
    elif facts.get("nose") is not None and facts.get("nose_range"):
        pass
    if facts.get("hood") is not None and "hood" in parts:
        p = parts["hood"]
        got = p["hi"][1] - p["lo"][1] - facts.get("hood_offset", 0.0)
        lo_h, _, hi_h = facts["hood_range"]
        ok = lo_h - 0.1 <= got <= hi_h + 0.15
        gates["hood_length"] = {"pass": ok, "detail": f"hood {got:.2f} m from the cab to the bumper's back (real {lo_h:g} to {hi_h:g} m)"}
    if facts.get("smokebox_ahead") is not None:
        v = facts["smokebox_ahead"]
        gates["smokebox"] = {"pass": 0.0 <= v <= 1.0, "detail": f"smokebox front {v:.2f} m ahead of the leading axle (real 0 to 1 m)"}
    # both sides alike
    asym = []
    for left, right in lay["pairs"]:
        a, c = parts.get(left), parts.get(right)
        if not a or not c:
            continue
        if abs(a["lo"][0] + c["hi"][0]) > 0.02 or abs(a["hi"][0] + c["lo"][0]) > 0.02 or abs(a["lo"][1] - c["lo"][1]) > 0.02 \
                or abs(a["lo"][2] - c["lo"][2]) > 0.02:
            asym.append(f"{left} and {right}")
    if measure and measure.get("bbox") and sheet["type"] not in ("excavator",):
        lo, hi = measure["bbox"]["min"][0], measure["bbox"]["max"][0]
        if abs(lo + hi) > 0.04:
            asym.append(f"the model is {lo:.2f} to {hi:.2f} m across, not centred")
    gates["both_sides_match"] = {"pass": not asym, "detail": "left and right mirror each other" if not asym else
                                 "not mirrored: " + ", ".join(asym[:5])}
    # glass
    if lay["glass"]:
        missing = [n for n in lay["glass"] if "glass" not in (parts.get(n) or {}).get("slots", [])]
        gates["dark_glass"] = {"pass": not missing, "detail": "the glass is dark and sunk into the body" if not missing else
                               "no glass in: " + ", ".join(missing)}
    return {**gates, "warnings": warnings}
