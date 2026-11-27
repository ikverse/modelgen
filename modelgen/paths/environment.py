"""The environment path (OBJECTS_PLAN.md, Stage 2): a scene on its own ground (a park, a playground,
a village on a hillside, an island) built whole from a sheet.

The designer fills the sheet (size, style, terrain, water, routes, zones, buildings, items,
scatter, furniture, boundary, landmark); `clean` corrects it against real ranges and adds what a
scene of that kind must have (a bridge where a route crosses a river, the play pieces, soft surface
and railing of a playground); `scripts` writes one part per ground piece and one per mesh that is
copied across the scene (bpy_lib.terrain, nature, street); the assembly places the copies and
writes path_report.json; `checks` judges the 12 checks of the plan from it.

Buildings are real buildings from the building path at background detail, and an item may be a
model of another path (a vehicle, a piece of furniture, a prop): each is built by its own path's
scripts (paths.build), its own assembly and materials run for it, and the scene stands it on its
pad. A building given only a size is a house fitted to it. Where a path is not installed, a box of
the size stands in.
"""

import hashlib
import json
import math
from pathlib import Path

from . import SheetError, SheetPath

PACKAGE = Path(__file__).resolve().parent.parent
STYLES = ("realistic", "lowpoly")
STYLE_WORDS = {"low-poly": "lowpoly", "low poly": "lowpoly", "lowpoly": "lowpoly", "flat": "lowpoly",
               "stylised": "lowpoly", "stylized": "lowpoly", "cartoon": "lowpoly", "realistic": "realistic",
               "real": "realistic", "photo": "realistic"}
TERRAIN_WORDS = {"hillside": "hills", "hilly": "hills", "mountain": "hills", "mountains": "hills", "plain": "flat",
                 "lowland": "flat", "gentle": "rolling"}
ROUTE_WORDS = {"path": "footpath", "trail": "footpath", "walkway": "footpath", "pavement": "footpath",
               "avenue": "street", "highway": "road", "dirt": "track", "farm_track": "track", "alley": "lane"}
ZONE_WORDS = {"park": "lawn", "grass": "lawn", "forest": "woodland", "woods": "woodland", "wood": "woodland",
              "square": "plaza", "parking": "car_park", "carpark": "car_park", "sand": "beach",
              "orchard": "meadow", "flowerbed": "garden"}
DENSITY = {"tree": (0.02, 3.0), "bush": (0.05, 8.0), "rock": (0.05, 5.0), "boulder": (0.02, 1.0),
           "grass": (0.5, 40.0), "flower": (0.3, 30.0), "log": (0.01, 0.5), "stump": (0.01, 0.5)}
EVERY = {"lamp": (10.0, 15.0), "street_lamp": (20.0, 30.0), "bench": (15.0, 60.0), "bin": (15.0, 80.0),
         "bollard": (1.5, 20.0), "sign": (30.0, 200.0), "hydrant": (50.0, 150.0), "picnic_table": (15.0, 80.0)}
PLAY = ("swing", "slide", "seesaw", "climbing_frame")
MODEL_PATHS = ("vehicle", "furniture", "prop")  # the other paths whose models a scene may place as items
MAX_MODELS = 6
TRIANGLES = 60000


def _species():
    import yaml
    return yaml.safe_load((PACKAGE / "species.yaml").read_text(encoding="utf-8"))


def _kits():
    from ..bpy_lib import nature, street, terrain
    return terrain, nature, street


# --- cleaning ------------------------------------------------------------------------------

def _num(raw, key, rng, default, field, assumed, unit="m"):
    v = raw.get(key) if isinstance(raw, dict) else None
    if v is None:
        if default is not None:
            assumed.append(f"{field} {default:g} {unit}".strip())
        return default
    try:
        v = float(v)
    except (TypeError, ValueError):
        raise SheetError(f"{field} must be a number ({unit})")
    lo, hi = rng
    if not lo <= v <= hi:
        clamped = min(hi, max(lo, v))
        assumed.append(f"{field} {v:g} {unit} kept to {clamped:g} (the real range is {lo:g} to {hi:g})")
        v = clamped
    return round(v, 3)


def _point(p, field, W, D, inset=0.0):
    try:
        x, y = float(p[0]), float(p[1])
    except (TypeError, ValueError, IndexError):
        raise SheetError(f"{field} must be [x, y] in metres from the scene's centre")
    return [round(min(W / 2 - inset, max(-W / 2 + inset, x)), 3), round(min(D / 2 - inset, max(-D / 2 + inset, y)), 3)]


def _line(raw, field, W, D):
    pts = raw if isinstance(raw, list) else None
    if not pts or len(pts) < 2:
        raise SheetError(f"{field} must be a list of at least two [x, y] points")
    out = [_point(p, f"{field} point {i + 1}", W, D) for i, p in enumerate(pts)]
    if sum(math.dist(a, b) for a, b in zip(out, out[1:])) < 2.0:
        raise SheetError(f"{field} is shorter than 2 m inside the scene")
    return out


def _word(value, choices, words, field):
    v = str(value or "").strip().lower().replace(" ", "_").replace("-", "_")
    v = words.get(v, words.get(v.replace("_", " "), v))
    if v not in choices:
        raise SheetError(f"{field} must be one of: {', '.join(choices)} (got {value!r})")
    return v


def _zone_poly(z, i, W, D):
    from ..bpy_lib import terrain
    if z.get("points"):
        pts = [_point(p, f"zone {i + 1} point", W, D) for p in z["points"]]
        if len(pts) < 3:
            raise SheetError(f"zone {i + 1}: points needs at least three corners")
        return pts
    if z.get("at") is not None and z.get("size") is not None:
        at = _point(z["at"], f"zone {i + 1} at", W, D)
        try:
            size = [max(2.0, float(v)) for v in z["size"]][:2]
        except (TypeError, ValueError):
            raise SheetError(f"zone {i + 1}: size is [width, depth] in metres")
        pts = terrain.rect_polygon(at, size, float(z.get("rotation_deg") or 0.0))
        return [_point(p, f"zone {i + 1}", W, D) for p in pts]
    raise SheetError(f"zone {i + 1}: give `points` (its outline) or `at` and `size`")


def _scatter(raw, field, species, assumed):
    from ..bpy_lib import nature
    out = []
    for j, sc in enumerate(raw or []):
        what = str(sc.get("what") or "").strip().lower()
        if what in ("tree", "trees"):
            what = "oak"
        if what not in species and what not in nature.PLANTS:
            raise SheetError(f"{field} {j + 1}: what must be a species ({', '.join(species)}) or one of "
                             f"{', '.join(nature.PLANTS)}")
        kind = "tree" if what in species else what
        dens = _num(sc, "density", DENSITY[kind], {"tree": 0.3, "bush": 0.5, "rock": 0.3, "boulder": 0.05,
                                                     "grass": 4.0, "flower": 2.0, "log": 0.05, "stump": 0.05}[kind],
                    f"{field} {what} density", assumed, "per 100 m2")
        out.append({"what": what, "density": dens})
    return out


DEFAULT_SCATTER = {
    "woodland": [{"what": "oak", "density": 0.9}, {"what": "birch", "density": 0.5}, {"what": "bush", "density": 0.6},
                 {"what": "log", "density": 0.04}, {"what": "grass", "density": 2.0}],
    "lawn": [{"what": "oak", "density": 0.06}],
    "meadow": [{"what": "grass", "density": 6.0}, {"what": "flower", "density": 3.0}, {"what": "bush", "density": 0.2}],
    "garden": [{"what": "flower", "density": 6.0}, {"what": "bush", "density": 1.0}],
    "beach": [{"what": "palm", "density": 0.15}, {"what": "rock", "density": 0.2}],
}


def clean(raw):
    """The sheet checked and filled in: (sheet, assumed)."""
    if not isinstance(raw, dict):
        raise SheetError("the sheet must be an object")
    terrain, nature, street = _kits()
    species_table = _species()
    assumed = []
    style = raw.get("style") or "realistic"
    style = STYLE_WORDS.get(str(style).strip().lower(), str(style).strip().lower())
    if style not in STYLES:
        raise SheetError("style must be realistic or lowpoly (one style for the whole scene)")
    size = raw.get("size")
    if size is None:
        size = [80, 60]
        assumed.append("size 80 x 60 m")
    try:
        W, D = (float(v) for v in list(size)[:2])
    except (TypeError, ValueError):
        raise SheetError("size is [width, depth] in metres")
    W, D = (round(min(400.0, max(20.0, v)), 2) for v in (W, D))
    seed = raw.get("seed")
    if seed is None:
        seed = int(hashlib.sha1(json.dumps(raw, sort_keys=True, default=str).encode()).hexdigest()[:6], 16)
    t = raw.get("terrain") or {}
    if isinstance(t, str):
        t = {"kind": t}
    kind = _word(t.get("kind") or "flat", terrain.TERRAINS, TERRAIN_WORDS, "terrain.kind")
    if str(t.get("kind") or "").lower() == "hillside" and not t.get("high_side"):
        t = {**t, "high_side": "back"}
    lo, hi, dflt = terrain.RELIEF[kind]
    relief = _num(t, "relief", (lo, hi), dflt, "terrain relief", assumed)
    side = _word(t.get("high_side") or "none", terrain.SIDES, {}, "terrain.high_side")
    sheet = {"style": style, "size": [W, D], "seed": int(seed) % 1000003,
             "terrain": {"kind": kind, "relief": relief, "high_side": side}}

    water = raw.get("water") or {}
    rivers = []
    for i, r in enumerate(water.get("rivers") or []):
        rivers.append({"points": _line(r.get("points"), f"river {i + 1}", W, D),
                       "width": _num(r, "width", (2.0, 25.0), 6.0, f"river {i + 1} width", assumed),
                       "depth": _num(r, "depth", (0.5, 3.0), 1.2, f"river {i + 1} depth", assumed)})
    lakes = []
    for i, lk in enumerate(water.get("lakes") or []):
        lakes.append({"at": _point(lk.get("at"), f"lake {i + 1} at", W, D),
                      "radius": _num(lk, "radius", (3.0, min(W, D) / 3), 8.0, f"lake {i + 1} radius", assumed),
                      "depth": _num(lk, "depth", (0.8, 4.0), 1.5, f"lake {i + 1} depth", assumed)})
    sea = water.get("sea_level")
    if kind == "island" and sea is None:
        sea = round(relief * 0.12, 2)
        assumed.append(f"sea level {sea:g} m above the sea floor")
    if sea is not None:
        sea = _num({"v": sea}, "v", (0.3, max(0.31, relief * 0.4)), None, "sea level", assumed)
    sheet["water"] = {"sea_level": sea, "rivers": rivers, "lakes": lakes}

    routes = []
    for i, r in enumerate(raw.get("routes") or []):
        rk = _word(r.get("kind") or "footpath", tuple(terrain.ROUTES), ROUTE_WORDS, f"route {i + 1} kind")
        wlo, whi, wd = terrain.ROUTES[rk]["width"]
        routes.append({"kind": rk, "points": _line(r.get("points"), f"route {i + 1}", W, D),
                       "width": _num(r, "width", (wlo, whi), wd, f"route {i + 1} ({rk}) width", assumed)})
    sheet["routes"] = routes

    zones = []
    for i, z in enumerate(raw.get("zones") or []):
        zk = _word(z.get("kind") or "lawn", tuple(terrain.ZONES), ZONE_WORDS, f"zone {i + 1} kind")
        sc = _scatter(z.get("scatter"), f"zone {i + 1} scatter", species_table, assumed)
        if not sc and "scatter" not in z and zk in DEFAULT_SCATTER:
            sc = [dict(s) for s in DEFAULT_SCATTER[zk]]
            assumed.append(f"the {zk.replace('_', ' ')} gets its usual plants")
        zones.append({"kind": zk, "points": _zone_poly(z, i, W, D), "scatter": sc})
    sheet["zones"] = zones
    open_sc = _scatter(raw.get("scatter"), "scatter", species_table, assumed)
    if "scatter" not in raw:
        open_sc = [{"what": "grass", "density": 2.0}, {"what": "bush", "density": 0.15},
                   {"what": "rock", "density": 0.3 if kind in ("hills", "valley", "island") else 0.08}]
        assumed.append("grass clumps, a few bushes and rocks on the open ground")
    sheet["scatter"] = open_sc

    # buildings, then the models of other paths (a cleaned sheet lists both here, each with its path)
    # One building style for the scene's houses (the scene's one style): the sheet's, else the one the
    # building path picks for the scene's seed. A building with its own sheet may say otherwise.
    house_style = str(raw.get("building_style") or "").strip().lower().replace(" ", "_") or None
    if raw.get("buildings") and house_style is None:
        house_style = _house_style(sheet["seed"])
        if house_style:
            assumed.append(f"the houses in one style: {house_style.replace('_', ' ')}")
    if house_style:
        sheet["building_style"] = house_style
    buildings = [_placed(b, str(b.get("path") or "building"), f"building {i + 1}", W, D, sheet["seed"] + i,
                         house_style)
                 for i, b in enumerate(raw.get("buildings") or [])]
    for i, it in enumerate(raw.get("items") or []):
        if isinstance(it, dict) and it.get("path"):
            buildings.append(_placed(it, str(it["path"]).strip().lower(), f"item {i + 1}", W, D, sheet["seed"] + i))
    if sum(1 for b in buildings if b["path"] != "building") > MAX_MODELS:
        raise SheetError(f"at most {MAX_MODELS} items from other paths (vehicles, furniture, props) in one scene")
    sheet["buildings"] = buildings

    items = []
    for i, it in enumerate(raw.get("items") or []):
        if it.get("path"):
            continue  # a model of another path: placed with the buildings, above
        ik = str(it.get("kind") or "").strip().lower().replace(" ", "_")
        if ik == "bridge":
            continue  # bridges are put where routes cross rivers, below
        if ik == "statue":
            ik = "monument"
        if ik not in street.SIZES:
            raise SheetError(f"item {i + 1}: kind must be one of {', '.join(sorted(street.SIZES))} "
                             "(anything else is a custom part)")
        items.append({"kind": ik, "at": _point(it.get("at"), f"item {i + 1} at", W, D, 1.0),
                      "rotation_deg": round(float(it.get("rotation_deg") or 0.0), 2),
                      "radius": street.SIZES[ik]["radius"]})
    fences = []
    for i, f in enumerate(raw.get("fences") or []):
        st = str(f.get("style") or f.get("kind") or "rail").strip().lower().replace(" ", "_")
        st = {"fence": "rail", "wall": "stone_wall", "hedge": "hedge"}.get(st, st)
        if st not in street.LINE_KINDS:
            raise SheetError(f"fence {i + 1}: style must be one of {', '.join(street.LINE_KINDS)}")
        fences.append({"style": st, "points": _line(f.get("points"), f"fence {i + 1}", W, D),
                       "closed": bool(f.get("closed"))})
    # a playground has its play pieces, its soft surface (the zone's) and a railing round it
    for z in zones:
        if z["kind"] != "playground":
            continue
        _playground(z, items, fences, assumed, street, terrain)
    sheet["items"] = items
    sheet["fences"] = fences
    _bridges(sheet, assumed, terrain)

    furniture = []
    for i, f in enumerate(raw.get("furniture") or []):
        fk = str(f.get("kind") or "").strip().lower().replace(" ", "_")
        if fk not in EVERY:
            raise SheetError(f"furniture {i + 1}: kind must be one of {', '.join(EVERY)}")
        route = f.get("route")
        if route is not None and not (isinstance(route, int) and 0 <= route < len(routes)):
            raise SheetError(f"furniture {i + 1}: route is a route's number from 0, or null for every route")
        furniture.append({"kind": fk, "route": route,
                          "every": _num(f, "every", EVERY[fk], sum(EVERY[fk]) / 2, f"{fk} spacing", assumed),
                          "side": f.get("side") if f.get("side") in ("left", "right", "both", "alternate") else
                          "alternate"})
    sheet["furniture"] = furniture

    b = raw.get("boundary") or {}
    if isinstance(b, str):
        b = {"kind": b}
    bk = str(b.get("kind") or "none").lower()
    if bk not in ("none", "fence", "hedge", "wall", "falls_away"):
        raise SheetError("boundary.kind must be none, fence, hedge, wall or falls_away")
    sheet["boundary"] = {"kind": bk, "style": b.get("style") if b.get("style") in street.LINE_KINDS else None}

    lm = raw.get("landmark")
    if isinstance(lm, dict) and (lm.get("item") is not None or lm.get("building") is not None):
        which = "item" if lm.get("item") is not None else "building"
        idx = int(lm.get(which))
        pool = items if which == "item" else buildings
        if not 0 <= idx < len(pool):
            raise SheetError(f"landmark: there is no {which} {idx}")
        sheet["landmark"] = {which: idx}
    else:
        big = [i for i, it in enumerate(items) if it["kind"] in ("fountain", "monument", "climbing_frame", "slide",
                                                                   "market_stall", "well")]
        sheet["landmark"] = {"item": big[0]} if big else ({"building": 0} if buildings else
                                                          ({"item": 0} if items else None))
    used = {s["what"] for z in zones for s in z["scatter"]} | {s["what"] for s in open_sc}
    sheet["species"] = {n: species_table[n] for n in sorted(used) if n in species_table}
    sheet["sun_elevation_deg"] = _num(raw, "sun_elevation_deg", (35.0, 50.0), 42.0, "sun height", [], "deg")
    if raw.get("play_colours"):
        sheet["play_colours"] = raw["play_colours"]
    return sheet, assumed


def _house_style(seed):
    """The style the building path gives a plain house for this seed, or None without that path."""
    from . import enabled, get
    path = get("building")
    if path is None or not enabled(path):
        return None
    try:
        return path.clean({"type": "house", "seed": int(seed)})[0].get("style")
    except SheetError:
        return None


def _placed(b, path_name, field, W, D, seed, house_style=None):
    """One building, or one model of another path, as the scene places it: {at, rotation_deg, size,
    sheet, path}. Its sheet is cleaned by its own path and its size is the size that path will build.
    A building given only a size becomes a house fitted to it."""
    from . import enabled, get
    if not isinstance(b, dict):
        raise SheetError(f"{field} must be an object")
    if path_name != "building" and path_name not in MODEL_PATHS:
        raise SheetError(f"{field}: path must be one of {', '.join(MODEL_PATHS)} (or give a street piece's kind)")
    bs = dict(b.get("sheet") or {})
    sz = b.get("size") or bs.get("size") or ([8, 10, 7] if path_name == "building" else None)
    if isinstance(sz, dict):
        sz = [sz.get("width"), sz.get("depth"), sz.get("height")]
    if sz is not None:
        try:
            sz = [round(min(60.0, max(0.05, float(v))), 2) for v in sz][:3]
        except (TypeError, ValueError):
            sz = []
        if len(sz) != 3:
            raise SheetError(f"{field}: size is [width, depth, height] in metres")
    path = get(path_name)
    if path is not None and not enabled(path):
        path = None
    if path is None and path_name != "building":
        raise SheetError(f"{field}: the {path_name} path is not installed or is turned off")
    if path is not None:
        if path_name == "building":
            sz = [max(3.0, v) for v in sz]
            if not bs.get("type"):  # only a size: a plain house of that footprint, in the scene's house style
                bs = {"type": "house", "plan": "rect", "width": sz[0], "depth": sz[1],
                      "storeys": int(max(1, min(3, round((sz[2] - 2.5) / 3.0)))), "seed": int(seed), **bs}
            if house_style and not bs.get("style"):
                bs["style"] = house_style
            bs.pop("size", None)
        elif not bs:
            raise SheetError(f"{field}: give the {path_name}'s own sheet in `sheet`")
        try:
            bs, _ = path.clean(bs)
        except SheetError as exc:
            raise SheetError(f"{field} ({path_name} sheet): {exc}")
        built = path.size(bs) if path.size else None
        if built:
            sz = [round(float(v), 2) for v in built]
        if not sz:
            raise SheetError(f"{field}: size is [width, depth, height] in metres")
    else:
        sz = [max(3.0, v) for v in sz]
        bs = {**bs, "size": sz}  # no building path: a box of this size stands in
    return {"at": _point(b.get("at"), f"{field} at", W, D, 3.0 if path_name == "building" else 1.0),
            "rotation_deg": round(float(b.get("rotation_deg") or 0.0), 2), "size": sz, "sheet": bs, "path": path_name}


def _playground(z, items, fences, assumed, street, terrain):
    import numpy as np
    poly = np.asarray(z["points"], dtype=float)
    have = {it["kind"] for it in items
            if terrain.in_polygon(np.array([it["at"][0]]), np.array([it["at"][1]]), poly)[0]}
    lo, hi = poly.min(axis=0), poly.max(axis=0)
    cx, cy = (lo + hi) / 2
    w, d = hi - lo
    spots = [(cx - w * 0.25, cy + d * 0.22, 0.0), (cx + w * 0.25, cy + d * 0.2, 90.0),
             (cx - w * 0.24, cy - d * 0.24, 90.0), (cx + w * 0.24, cy - d * 0.22, 0.0)]
    added = []
    for kind, (x, y, rot) in zip(PLAY, spots):
        if kind in have:
            continue
        items.append({"kind": kind, "at": [round(float(x), 2), round(float(y), 2)], "rotation_deg": rot,
                      "radius": street.SIZES[kind]["radius"]})
        added.append(kind.replace("_", " "))
    if added:
        assumed.append("the playground gets " + ", ".join(added))
    if not any(f["style"] == "railing" for f in fences):
        grow = poly + (poly - poly.mean(axis=0)) * (0.8 / max(1.0, float(np.linalg.norm(poly - poly.mean(axis=0),
                                                                                         axis=1).mean())))
        fences.append({"style": "railing", "points": grow.round(3).tolist(), "closed": True})
        assumed.append("a 1.2 m railing round the playground, open where paths come in")


def _seg_cross(a, b, c, d):
    """Where segments ab and cd cross, or None."""
    r = (b[0] - a[0], b[1] - a[1])
    s = (d[0] - c[0], d[1] - c[1])
    den = r[0] * s[1] - r[1] * s[0]
    if abs(den) < 1e-9:
        return None
    t = ((c[0] - a[0]) * s[1] - (c[1] - a[1]) * s[0]) / den
    u = ((c[0] - a[0]) * r[1] - (c[1] - a[1]) * r[0]) / den
    if 0 <= t <= 1 and 0 <= u <= 1:
        return (a[0] + t * r[0], a[1] + t * r[1]), math.degrees(math.atan2(r[1], r[0]))
    return None


def _bridges(sheet, assumed, terrain):
    """A bridge wherever a route crosses a river: spanning the river and its banks."""
    for k, route in enumerate(sheet["routes"]):
        for j, river in enumerate(sheet["water"]["rivers"]):
            for a, b in zip(route["points"], route["points"][1:]):
                for c, d in zip(river["points"], river["points"][1:]):
                    hit = _seg_cross(a, b, c, d)
                    if hit is None:
                        continue
                    (x, y), heading = hit
                    rh = math.atan2(d[1] - c[1], d[0] - c[0])
                    cross = abs(math.sin(math.radians(heading) - rh)) or 1.0
                    span = (river["width"] + 2 * terrain.BANK + 2.0) / max(0.5, cross)
                    style = "stone_arch" if terrain.ROUTES[route["kind"]]["vehicles"] else "timber"
                    sheet["items"].append({"kind": "bridge", "route": k, "river": j, "at": [round(x, 3), round(y, 3)],
                                           "rotation_deg": round(heading, 2), "span": round(span, 2),
                                           "style": style, "radius": span / 2})
                    assumed.append(f"a {style.replace('_', ' ')} bridge where route {k} crosses the river")


# --- scripts ---------------------------------------------------------------------------------

PART = '''import json
from bpy_lib import {mod}

SHEET = json.loads({sheet})


def build():
    return {mod}.{fn}(SHEET{arg})
'''
ASSEMBLY = '''import json
from bpy_lib import terrain

SHEET = json.loads({sheet})


def assemble(parts):
    terrain.assemble_scene(SHEET, parts, __file__)
'''
MATERIALS = '''import json
from bpy_lib import terrain

SHEET = json.loads({sheet})


def apply(parts):
    terrain.apply_materials(SHEET, parts, __file__)
'''


def pieces(sheet):
    """The parts a sheet's scene is built from, as (name, module, function, takes the name)."""
    terrain, nature, street = _kits()
    L = terrain.layout(sheet)
    out = [("ground", "terrain", "build_ground", False)]
    if L.rivers or L.lakes or L.sea_level is not None:
        out.append(("water", "terrain", "build_water", False))
    if L.routes:
        out.append(("routes", "terrain", "build_routes", False))
    if any(terrain.ZONES[z["kind"]].get("surface") and z["level"] is not None for z in L.zones):
        out.append(("surfaces", "terrain", "build_surfaces", False))
    if street._boundary_lines(L):
        out.append(("boundary", "street", "build_lines", False))
    if any(rec["spans"] for rec in L.routes):
        out.append(("bridges", "street", "build_bridges", False))
    for name in nature.meshes_used(L.placements):
        out.append((name, "street" if name.startswith("prop_") else "nature", "build_piece", True))
    return out


def scripts(sheet, detail="full"):
    from . import build as other_path
    s = dict(sheet, detail=detail)
    code, placed = {}, []
    for i, b in enumerate(s.get("buildings") or []):
        # another path's model: its part files under this slot's names, its own assembly and materials
        # kept beside the scene's (placed/<slot>/), which run them and then stand the model on its pad
        slot = f"building_{i}"
        kind = b.get("path") or "building"
        # a building in a scene is one of many, seen from afar: the building path's far level
        made = other_path(kind, b["sheet"], "far" if kind == "building" else "background", part=slot)
        names = {}
        for rel in sorted(r for r in made if r.startswith("parts/")):
            stem = Path(rel).stem
            names[stem] = slot if stem == slot else f"{slot}_{stem}"
            code[f"parts/{names[stem]}.py"] = made[rel]
        for own in ("assembly.py", "materials.py"):
            if made.get(own):
                code[f"placed/{slot}/{own}"] = made[own]
        placed.append(dict(b, parts=names))
    if placed:
        s["buildings"] = placed
    text = repr(json.dumps(s, sort_keys=True))
    for name, mod, fn, named in pieces(s):
        code[f"parts/{name}.py"] = PART.format(mod=mod, fn=fn, sheet=text, arg=f", {name!r}" if named else "")
        if named:  # build_piece(name, sheet)
            code[f"parts/{name}.py"] = code[f"parts/{name}.py"].replace(f"{fn}(SHEET, {name!r})", f"{fn}({name!r}, SHEET)")
    code["assembly.py"] = ASSEMBLY.format(sheet=text)
    code["materials.py"] = MATERIALS.format(sheet=text)
    return code


def plan_entries(sheet):
    out = []
    for name, mod, _, _ in pieces(dict(sheet, detail="full")):
        out.append({"name": name, "description": f"built by the environment path ({mod}) from the scene's sheet"})
    code = scripts(sheet, "background")
    for i, b in enumerate(sheet.get("buildings") or []):
        kind = b.get("path") or "building"
        for rel in sorted(code):
            name = Path(rel).stem
            if rel.startswith("parts/") and (name == f"building_{i}" or name.startswith(f"building_{i}_")):
                out.append({"name": name, "description": f"a {kind} from the {kind} path, at background detail, "
                                                         "placed by the scene"})
    return out


# --- checks ----------------------------------------------------------------------------------

def _gate(ok, detail):
    return {"pass": bool(ok), "detail": detail}


def checks(sheet, measure, report):
    """The plan's twelve checks, from what the assembly measured (path_report.json)."""
    from ..bpy_lib import street
    if not report:
        return {"scene_report": _gate(False, "the assembly wrote no report")}
    rows = report.get("placed") or []
    g = {}
    warnings = []
    # 1 on the ground
    bad = []
    for r in rows:
        if r["kind"] in ("prop", "item"):
            if r["gap"] > 0.02 or r["base_z"] < r["ground_centre"] - 0.05 - 0.0:
                bad.append(f"{r['what']} at {r['at']} ({r['gap'] * 100:+.0f} cm)")
        elif r["kind"] == "rock" and r["sink_share"] > 0.35:
            bad.append(f"rock at {r['at']} sunk {r['sink_share']:.0%}")
        elif r["kind"] in ("tree", "bush") and r["gap"] > 0.02:
            bad.append(f"{r['what']} at {r['at']} floats {r['gap'] * 100:.0f} cm")
    g["on_the_ground"] = _gate(not bad, "every piece stands on the ground (props within 2 cm above and 5 cm into "
                                        "it, rocks sunk at most 35 %, trunks rooted)" if not bad else
                                "off the ground: " + "; ".join(bad[:6]))
    # 2 level ground under buildings and benches
    bad = [f"building {b['index']} ({b['spread']:.2f} m)" for b in report.get("buildings") or [] if b["spread"] > 0.3]
    bad += [f"{r['what']} at {r['at']} ({r['ground_spread']:.2f} m)" for r in rows
            if r["kind"] in ("prop", "item") and r["ground_spread"] > 0.3]
    g["level_under"] = _gate(not bad, "the ground under every building and prop varies by less than 0.3 m" if not bad
                             else "uneven ground under: " + "; ".join(bad[:6]))
    # 3 not a grid
    import numpy as np
    flora = [r for r in rows if r["kind"] in ("tree", "bush", "rock")]
    if len(flora) >= 8:
        P = np.array([r["at"] for r in flora])
        d = np.sqrt(((P[:, None, :] - P[None, :, :]) ** 2).sum(-1))
        np.fill_diagonal(d, np.inf)
        nn = d.min(axis=1)
        cv = float(nn.std() / max(1e-9, nn.mean()))
        turns = float(np.std([r["rotation_deg"] % 360 for r in flora]))
        sizes = float(np.std([r["scale"] for r in flora]))
        ok = cv > 0.15 and turns > 30 and sizes > 0.03
        g["no_grid"] = _gate(ok, f"spacing varies by {cv:.0%}, turns by {turns:.0f} deg, sizes by {sizes:.2f}"
                             + ("" if ok else " (too even: it reads as a grid)"))
    # 4 overlaps, roads, water
    bad = []
    hard = [r for r in rows if r["kind"] in ("prop", "item", "tree")]
    for i, a in enumerate(hard):
        for b in hard[i + 1:]:
            need = (a["radius"] * a["scale"] + b["radius"] * b["scale"]) * (0.6 if "tree" in (a["kind"], b["kind"]) else 0.9)
            if math.dist(a["at"], b["at"]) < need:
                bad.append(f"{a['what']} and {b['what']} at {a['at']}")
    g["no_overlaps"] = _gate(not bad, "no piece overlaps another, a road or the water" if not bad else
                             "overlapping: " + "; ".join(bad[:6]))
    # 5 trees
    bad = []
    for name, t in (report.get("trees") or {}).items():
        spec = (sheet.get("species") or {}).get(t["species"])
        if not spec:
            continue
        if t["clusters"] < 8:
            bad.append(f"{name}: only {t['clusters']} leaf masses")
        if t["kind"] == "broadleaf" and t["branches"] < 5:
            bad.append(f"{name}: {t['branches']} branches (a stick)")
        ratio = t["crown_width"] / max(0.1, t["height"])
        lo, hi = spec["crown_width"]
        if not lo * 0.75 <= ratio <= hi * 1.25:
            bad.append(f"{name}: crown {ratio:.2f} of its height, {t['species']} is {lo:g} to {hi:g}")
    for r in rows:
        if r["kind"] == "tree":
            spec = (sheet.get("species") or {}).get(r["what"])
            if spec and not spec["height"][0] * 0.95 <= r["height"] <= spec["height"][1] * 1.05:
                bad.append(f"{r['what']} at {r['at']} is {r['height']:.1f} m (a {r['what']} is {spec['height'][0]:g} to "
                           f"{spec['height'][1]:g} m)")
    g["trees_by_species"] = _gate(not bad, "every tree has a branched crown of many leaf masses, its height and crown "
                                           "in its species' range" if not bad else "; ".join(bad[:6]))
    # 6 real sizes
    bad = []
    for name, p in (report.get("pieces") or {}).items():
        size = street.SIZES.get(p["kind"])
        if not size:
            continue
        h = p["size"][2]
        if "h" in size and not size["h"][0] * 0.97 <= h <= size["h"][1] * 1.03:
            bad.append(f"{p['kind']} {h:.2f} m tall (real {size['h'][0]:g} to {size['h'][1]:g})")
        if "w" in size and not size["w"][0] * 0.95 <= max(p["size"][:2]) <= size["w"][1] * 1.08:
            bad.append(f"{p['kind']} {max(p['size'][:2]):.2f} m wide (real {size['w'][0]:g} to {size['w'][1]:g})")
    g["real_sizes"] = _gate(not bad, "every piece is inside its real size range" if not bad else "; ".join(bad))
    # 7 ground layers
    gaps = list(report.get("route_gaps") or []) + list(report.get("surface_gaps") or [])
    low = min(gaps) if gaps else None
    g["layers_apart"] = _gate(low is None or low >= 0.01, "no surface is closer than 1 cm to the ground under it"
                              + (f" (closest {low * 100:.1f} cm)" if low is not None else "")
                              if low is None or low >= 0.01 else f"a route or surface is {low * 100:.1f} cm from the "
                                                                  "ground (flickers)")
    # 8 water
    bad = [f"river {i}" for i, r in enumerate(report.get("rivers") or []) if not r["falls"]]
    bad += [f"lake at {lk['at']}" for lk in report.get("lakes") or []
            if lk["highest_ground_inside"] is not None and lk["highest_ground_inside"] > lk["level"]]
    if report.get("rivers") or report.get("lakes"):
        g["water_runs_down"] = _gate(not bad, "rivers fall all along their course; no ground above a lake's water" if
                                     not bad else "wrong: " + ", ".join(bad))
    # 9 washed out (measured on the renders when they are there)
    shot = _render_stats(report.get("folder"))
    if shot:
        ok = shot["clipped"] < 0.02 and shot["saturation"] > 0.16 and shot["contrast"] > 0.1 and \
            0.2 < shot["brightness"] < 0.72
        g["not_washed_out"] = _gate(ok, f"brightness {shot['brightness']:.2f}, contrast {shot['contrast']:.2f}, "
                                        f"colour strength {shot['saturation']:.2f}, clipped {shot['clipped']:.1%}"
                                        + ("" if ok else " (washed out or burnt)"))
    else:
        warnings.append("the render's brightness and colour were not measured (no renders yet)")
    # 10 coverage and landmark
    cov = float(report.get("coverage") or 0.0)
    g["coverage"] = _gate(0.05 <= cov <= 0.6, f"the scene's pieces cover {cov:.0%} of the ground (5 to 60 %)")
    lm = sheet.get("landmark")
    if lm:
        W, D = sheet["size"]
        at = (sheet["items"][lm["item"]]["at"] if "item" in lm else sheet["buildings"][lm["building"]]["at"])
        inside = abs(at[0]) <= W * 0.4 and abs(at[1]) <= D * 0.4
        g["landmark_in_view"] = _gate(inside, f"the landmark at {at} is in the opening view (inside the middle 80 %)"
                                      if inside else f"the landmark at {at} is near the edge of the opening view")
    # 11 no bare edge
    gr = report.get("ground") or {}
    g["closed_edges"] = _gate(gr.get("closed_sides"), "the ground is a closed block with soil sides down to its base"
                              if gr.get("closed_sides") else "the ground's edge is open")
    # 12 one style, triangles, shared meshes
    styles = report.get("styles") or []
    tris = int(report.get("unique_triangles") or 0)
    objs, meshes = int(report.get("objects") or 0), int(report.get("meshes") or 0)
    ok = len(styles) == 1 and tris <= TRIANGLES and meshes <= objs
    g["one_style_budget"] = _gate(ok, f"style {', '.join(styles)}; {tris} triangles in {meshes} meshes shared by "
                                      f"{objs} objects (limit {TRIANGLES})")
    for n in report.get("notes") or []:
        warnings.append(n)
    g["warnings"] = warnings
    return g


def _render_stats(folder):
    """Brightness, contrast, colour strength and clipped share of the opening view, or None."""
    if not folder:
        return None
    # the opening view: the sample command's three-quarter view, a job's first turntable picture
    files = (sorted(Path(folder).glob("renders/*three_quarter*.png")) + sorted(Path(folder).glob("renders/turntable*.png"))
             + sorted(Path(folder).glob("renders/*.png")))
    if not files:
        return None
    try:
        import numpy as np
        from PIL import Image
        img = np.asarray(Image.open(files[0]).convert("RGB"), dtype=float) / 255.0
    except Exception:
        return None
    lum = img @ np.array([0.2126, 0.7152, 0.0722])
    mx, mn = img.max(axis=2), img.min(axis=2)
    sat = np.where(mx > 1e-6, (mx - mn) / np.maximum(mx, 1e-6), 0.0)
    return {"brightness": float(lum.mean()), "contrast": float(lum.std()), "saturation": float(sat.mean()),
            "clipped": float((img.max(axis=2) > 0.985).mean())}


# --- what the designer and the critic are told ---------------------------------------------

def schema():
    terrain, nature, street = _kits()
    sp = _species()
    return {
        "style": "realistic or lowpoly (flat colours); one style for the whole scene",
        "size": "[width, depth] m, 20 to 400; a playground 30 to 60, a park 80 to 200, a village 120 to 300",
        "seed": "any whole number (a different one gives a different scene)",
        "terrain": {"kind": list(terrain.TERRAINS),
                    "relief": {k: f"{v[0]:g} to {v[1]:g} m height range" for k, v in terrain.RELIEF.items()},
                    "high_side": "none, back, front, left or right: the side the land rises toward (a hillside)"},
        "water": {"sea_level": "m above the lowest ground (island scenes)",
                  "rivers": "[{points: [[x, y]...], width: 2 to 25 m, depth: 0.5 to 3 m}]: it runs downhill by itself",
                  "lakes": "[{at: [x, y], radius m, depth 0.8 to 4 m}]"},
        "routes": {"kinds": {k: f"width {v['width'][0]:g} to {v['width'][1]:g} m" for k, v in terrain.ROUTES.items()},
                   "each": "{kind, points: [[x, y]...] in metres from the scene's centre, +Y away from the front, "
                           "width}; a route that crosses a river gets its bridge by itself"},
        "zones": {"kinds": list(terrain.ZONES),
                  "each": "{kind, points: [[x, y]...] or at: [x, y] + size: [w, d] + rotation_deg, scatter}"},
        "scatter": {"what": sorted(sp) + sorted(nature.PLANTS),
                    "density": "per 100 m2: trees 0.02 to 3 (a wood about 1), bushes 0.05 to 8, rocks 0.05 to 5, "
                               "grass 0.5 to 40, flowers 0.3 to 30",
                    "where": "zone.scatter for a zone, top-level scatter for the open ground"},
        "building_style": "the one style of the scene's houses (a building style: mediterranean, timber_frame, "
                          "georgian...); left out, the seed picks one",
        "buildings": "[{at: [x, y], rotation_deg, size: [w, d, h] m, sheet}]: a real building at background detail. "
                     "With only a size it is a house of that footprint; give `sheet` (the building path's sheet: "
                     "type, style, width, depth, storeys...) for a church, a shop, a barn or a chosen style",
        "items": {"kinds": sorted(street.SIZES), "each": "{kind, at: [x, y], rotation_deg}: front faces -Y",
                  "from_other_paths": "{path: vehicle, furniture or prop, sheet: that path's sheet, at: [x, y], "
                                      f"rotation_deg}}: a bus on the road, a crate by the well; at most {MAX_MODELS}"},
        "furniture": {"kinds": {k: f"every {v[0]:g} to {v[1]:g} m" for k, v in EVERY.items()},
                      "each": "{kind, route: a route's number from 0 or null for all, every m, side: left, right, "
                              "both or alternate}"},
        "fences": {"styles": list(street.LINE_KINDS), "each": "{style, points, closed}"},
        "boundary": "{kind: none, fence, hedge, wall or falls_away, style}",
        "landmark": "{item: n} or {building: n}: the one thing seen first, near the middle",
        "custom_parts": "at most 4 pieces the sheet cannot make (a statue of a named figure, a carousel)",
    }


GUIDE = """- Lay the scene out as the real place is: routes first, then where buildings, play pieces and the
  landmark go, then what grows where. Coordinates are metres from the centre, +X right, +Y away from the
  front; keep pieces 3 m off the scene's edge.
- Real sizes: a footpath 1.5 m, a village lane 3.4 m, a street 6.2 m with 1.8 m pavements; a house
  plot 10 to 20 m wide; a bench every 20 to 40 m along a park path, lamps every 10 to 15 m.
- Trees by species: oak and birch in a park or a wood, fir and pine on hills, olive and cypress in a
  Mediterranean scene, palm on a beach, willow by water, acacia on a savanna. Mix two or three species.
- Leave clearings and edges: a wood is denser in the middle and thins at its edge; a lawn has a few
  single big trees, not rows.
- A playground is a zone of kind playground (it gets its soft surface, its swing, slide, seesaw and
  climbing frame and a railing round it unless you place them); give a footpath into it and benches.
- A village on a hillside: terrain hills with a high side, the river along the low side, a lane
  winding up across the slope, houses beside the lane facing it, gardens and trees between them.
- Buildings are real buildings seen from afar. Give each its size and, when the place calls for it, a
  short building sheet (type and style; the code fills the rest): one style for a village's houses, the
  church or the shop as its own type. Turn each to face its lane (`rotation_deg`; the front faces -Y).
- A vehicle, a piece of furniture or a prop from its own path may stand in the scene as an item with
  `path` and that path's `sheet` (a few words are enough: `{"type": "city_bus"}`): a vehicle on a road or
  a car park, never on a footpath or in water. Use them sparingly, at most six."""

REVIEW = """- Judge it as a real place seen from a low drone: do the trees read as their species (branched
  crowns of many leaf masses, never a ball on a stick), does every prop stand on the ground, is the
  scale right between a bench, a lamp, a tree and a house, is the light a clear day (not washed out)?
- Look for a grid: trees in rows, the same turn on every bench, the same tree repeated next to itself."""


def describe(sheet):
    t = sheet["terrain"]["kind"]
    zones = sorted({z["kind"].replace("_", " ") for z in sheet.get("zones") or []})
    what = ", ".join(zones) if zones else "open ground"
    water = " with a river" if sheet["water"]["rivers"] else (" with a lake" if sheet["water"]["lakes"] else "")
    return (f"a {sheet['style']} {sheet['size'][0]:g} x {sheet['size'][1]:g} m scene on {t} ground{water}: {what}"
            + "".join(_count(sheet, p) for p in ("building",) + MODEL_PATHS))


def _count(sheet, path_name):
    n = sum(1 for b in sheet.get("buildings") or [] if (b.get("path") or "building") == path_name)
    word = "piece of furniture" if path_name == "furniture" else path_name
    many = "pieces of furniture" if path_name == "furniture" else f"{path_name}s"
    return f", {n} {word if n == 1 else many}" if n else ""


def kinds():
    terrain, nature, street = _kits()
    return {"types": list(terrain.TERRAINS), "styles": list(STYLES), "zones": list(terrain.ZONES),
            "species": sorted(_species()), "items": sorted(street.SIZES), "routes": list(terrain.ROUTES)}


PATH = SheetPath(
    name="environment", family="scene", noun="scene", sheet_key="scene", source="environment",
    clean=clean, scripts=scripts, describe=describe, schema=schema, designer="scene_designer", guide=GUIDE,
    rubric="rubric_scene.yaml", plan_entries=plan_entries, checks=checks, review=REVIEW, kinds=kinds,
    family_entry={"words": r"forests?|woods|woodlands?|meadows?|hillsides?|riversides?|beach(es)?|terrains?|"
                           r"valleys?|savannas?", "budget": TRIANGLES,
                  "studio": "outdoor"})  # daylight: a sun and a sky (bpy_lib.rig), no grey backdrop
