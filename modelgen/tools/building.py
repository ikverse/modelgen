"""The building path's sheet, cleaned, laid out and judged (OBJECTS_PLAN.md, Stage 1). Plain Python.

clean(raw) holds a designer's building sheet to real ranges for its type and style
(building_types.yaml, building_styles.yaml), fills what it leaves out from the style and a seed, and
adds what the type must have (a church its tower, a mosque its dome and minaret, a lighthouse its
lantern...). layout(sheet) turns the clean sheet into the pieces bpy_lib.building makes, part by part,
and the facts the checks judge. scripts(sheet) writes the part, assembly and materials files of one
Blender run. checks(sheet, measure, report) are the plan's twelve building checks.

Conventions: metres, Z up, the front faces -Y, the footprint centred on the origin. A rectangular mass
has four sides: front (-Y), back (+Y), left (-X), right (+X); along each side u runs from its left end
as seen from outside, and d is the distance outward from the wall's outer face.
"""

import hashlib
import json
import math
import random
import re
from functools import lru_cache

from .. import config
from ..bpy_lib import building as geo
from ..bpy_lib import forms
from ..paths import SheetError

TYPES_FILE = config.PACKAGE / "building_types.yaml"
STYLES_FILE = config.PACKAGE / "building_styles.yaml"

E = geo.EMBED                 # pieces that meet are pushed this far into each other
DELTA = 0.05                  # how far outside a wall the cover test looks
TRIANGLES = 20000             # the building family's limit
SIDES = ("front", "back", "left", "right")
SHAPES = ("rect", "octagon", "circle")
ROLES = ("main", "wing", "tower", "podium", "shaft", "crown", "tier", "keep")
GROUNDS = ("plain", "shopfront", "arcade", "garage", "loading_dock")
WINDOWS = ("rect", "sash", "casement", "round", "pointed", "segmental", "horseshoe", "slit", "lattice", "ribbon",
           "curtain", "louvre", "none")
ARCH = {"round": "round", "horseshoe": "round", "pointed": "pointed", "segmental": "segmental", "louvre": "pointed"}
DOORS = ("single", "double", "portal", "barn", "none")
ROOFS = ("flat", "gable", "hip", "half_hip", "shed", "mansard", "gambrel", "pyramid", "cone", "dome", "onion",
         "pagoda", "spire")
ROUND_ROOFS = ("flat", "cone", "dome", "onion")
PITCHED = ("gable", "hip", "half_hip", "shed", "mansard", "gambrel", "pyramid", "pagoda")
GABLES = ("plain", "stepped", "neck", "bell")
FEATURES = ("plinth", "string_courses", "cornice", "quoins", "pilasters", "balconies", "porch", "stoop", "awning",
            "sign_board", "shutters", "buttresses", "battlements", "gutters", "timbers", "cresting")
LANDMARKS = ("dome", "minaret", "lantern", "sails", "finial")
SURFACES = ("wall", "trim", "roof", "frame", "door", "plinth", "glass", "metal", "dome", "shutter", "awning", "sign",
            "spandrel", "timber")
MATERIALS = ("brick", "plaster", "stone", "concrete", "timber", "metal", "slate", "clay_tiles", "metal_roof", "thatch",
             "shingles", "glass", "paint")
NUMBER_WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine",
                10: "ten", 11: "eleven", 12: "twelve"}


# --- the tables ---------------------------------------------------------------------------

@lru_cache(maxsize=1)
def types():
    import yaml
    return yaml.safe_load(TYPES_FILE.read_text(encoding="utf-8")) or {}


@lru_cache(maxsize=1)
def styles():
    import yaml
    return yaml.safe_load(STYLES_FILE.read_text(encoding="utf-8")) or {}


def _key(text):
    return re.sub(r"[\s\-]+", "_", str(text or "").strip().lower())


def _words_match(words, text):
    text = str(text or "").strip().lower().replace("_", " ")
    return bool(words) and re.fullmatch(rf"(?:{words})", text) is not None


def match_type(text):
    """The type a word names ("mosque", "corner shop", "apartment_block"), or None."""
    key = _key(text)
    if key in types():
        return key
    for name, t in types().items():
        if _words_match(t.get("words"), text) or _key(t.get("label")) == key:
            return name
    return None


def match_style(text):
    key = _key(text)
    if key in styles():
        return key
    for name, s in styles().items():
        if _words_match(s.get("words"), text) or _key(s.get("label")) == key:
            return name
    return None


def find_in_text(text, table):
    """The table's entry whose words appear in a request, or None."""
    for name, entry in table.items():
        if entry.get("words") and re.search(rf"\b(?:{entry['words']})\b", str(text or ""), re.IGNORECASE):
            return name
    return None


def style_of(name, kind):
    """A style's preset with its type's window rules on top."""
    out = json.loads(json.dumps(styles()[name]))
    over = types()[kind].get("window")
    if over:
        out["window"] = {**out["window"], **over}
    return out


# --- small helpers ------------------------------------------------------------------------

def _f(v, what, unit="m"):
    try:
        return float(v)
    except (TypeError, ValueError):
        raise SheetError(f"{what} must be a number of {unit}")


def _held(value, lo, hi, what, assumed, unit="m"):
    held = min(max(value, lo), hi)
    if abs(held - value) > 1e-9:
        assumed.append(f"{what} {value:g} {unit} held to {held:g} {unit} (the real range is {lo:g} to {hi:g})")
    return held


def _num(src, key, default, lo, hi, what, assumed, unit="m"):
    v = src.get(key) if isinstance(src, dict) else None
    if v is None:
        return round(min(max(default, lo), hi), 4)
    return round(_held(_f(v, what, unit), lo, hi, what, assumed, unit), 4)


def _int(src, key, default, lo, hi, what, assumed):
    v = src.get(key) if isinstance(src, dict) else None
    if v is None:
        return int(min(max(default, lo), hi))
    try:
        n = int(round(float(v)))
    except (TypeError, ValueError):
        raise SheetError(f"{what} must be a whole number")
    held = int(min(max(n, lo), hi))
    if held != n:
        assumed.append(f"{what} {n} held to {held} ({lo} to {hi})")
    return held


def _choice(src, key, choices, default, what):
    v = src.get(key) if isinstance(src, dict) else None
    if v is None or v == "":
        return default
    k = _key(v)
    if k not in choices:
        raise SheetError(f"{what} must be one of: {', '.join(choices)}")
    return k


def _mid(rng_pair):
    return (float(rng_pair[0]) + float(rng_pair[1])) / 2


def _pick(rng, pair, k=1.0):
    lo, hi = float(pair[0]), float(pair[1])
    return round(lo + (hi - lo) * (0.25 + 0.5 * rng.random()) * k, 2)


def _hex(v, what):
    s = str(v or "").strip()
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", s):
        raise SheetError(f"{what} must be a colour #rrggbb")
    return s.lower()


def _luma(hexcol):
    r, g, b = (int(hexcol[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _seed(raw):
    if raw.get("seed") is not None:
        try:
            return int(raw["seed"]) % 1000000
        except (TypeError, ValueError):
            raise SheetError("seed must be a whole number")
    text = json.dumps({k: v for k, v in raw.items() if k != "seed"}, sort_keys=True, default=str)
    return int(hashlib.sha1(text.encode("utf-8")).hexdigest()[:6], 16) % 1000000


# --- default massing ----------------------------------------------------------------------

def _plan_masses(plan, W, D, base):
    """Rectangles for a plan shape: L, T, U and courtyard plans are two to four wings."""
    main = {"name": "main", "role": "main", "at": [0, 0], "size": [W, D], **base}
    if plan == "L":
        ww, wd = round(W * 0.45, 2), round(D * 0.8, 2)
        return [main, {"name": "wing", "role": "wing", "at": [round(W / 2 - ww / 2, 3), round(D / 2 + wd / 2, 3)],
                       "size": [ww, wd], **base}]
    if plan == "T":
        ww, wd = round(W * 0.4, 2), round(D * 0.8, 2)
        return [main, {"name": "wing", "role": "wing", "at": [0, round(D / 2 + wd / 2, 3)], "size": [ww, wd], **base}]
    if plan == "U":
        ww, wd = round(W * 0.3, 2), round(D * 0.9, 2)
        return [main] + [{"name": f"wing_{s}", "role": "wing", "at": [round(k * (W / 2 - ww / 2), 3),
                                                                       round(D / 2 + wd / 2, 3)], "size": [ww, wd], **base}
                         for s, k in (("left", -1), ("right", 1))]
    if plan == "courtyard":
        side = max(W, 3 * D)
        front = {**main, "at": [0, round(-(side / 2 - D / 2), 3)], "size": [side, D]}
        back = {"name": "back", "role": "wing", "at": [0, round(side / 2 - D / 2, 3)], "size": [side, D], **base}
        return [front, back] + [{"name": f"wing_{s}", "role": "wing", "at": [round(k * (side / 2 - D / 2), 3), 0],
                                 "size": [D, round(side - 2 * D, 3)], **base} for s, k in (("left", -1), ("right", 1))]
    return [main]


def _massing(kind, S, raw, rng, assumed):
    """The masses of a type when the sheet gives none: a design of its own from the seed."""
    T = types()[kind]
    W = _f(raw["width"], "width") if raw.get("width") is not None else _pick(rng, T["width"])
    D = _f(raw["depth"], "depth") if raw.get("depth") is not None else _pick(rng, T["depth"])
    lo, hi = T["storeys"]
    n = int(raw["storeys"]) if raw.get("storeys") is not None else rng.randint(int(lo), int(hi))
    plan = _key(raw.get("plan") or "")
    plan = {"l": "L", "t": "T", "u": "U", "rect": "rect", "courtyard": "courtyard", "": ""}.get(plan, plan)
    if plan not in ("L", "T", "U", "rect", "courtyard", ""):
        raise SheetError("plan must be one of: rect, L, T, U, courtyard")
    assumed.append(f"the {T['label']}'s masses from its type and style ({W:g} x {D:g} m)")
    base = {"storeys": n}
    if kind in ("house", "shop", "townhouse", "apartment_block", "warehouse", "barn"):
        if not plan:
            plan = "L" if kind == "house" and rng.random() < 0.3 else "rect"
        out = _plan_masses(plan, W, D, base)
        if kind == "barn":
            out[0]["roof"] = {"ridge": "y", "kind": "gambrel" if S["roof"]["kinds"][0] != "flat" and rng.random() < 0.5
                              else "gable"}
        if kind == "townhouse" and S.get("roof", {}).get("gable"):
            out[0]["roof"] = {"ridge": "y", "kind": "gable"}
        elif kind == "townhouse":
            out[0]["roof"] = {"ridge": "x"}
        return out
    if kind == "church":
        nave = {"name": "nave", "role": "main", "at": [0, 0], "size": [W, D], "storeys": 1}
        ts = round(min(7.0, max(4.0, W * 0.5)), 2)
        tower = {"name": "tower", "role": "tower", "at": [0, round(-D / 2 - ts * 0.35, 3)], "size": [ts, ts],
                 "storeys": 4}
        out = [nave, tower]
        if D > 24:
            out.append({"name": "chancel", "role": "wing", "at": [0, round(D / 2 + D * 0.12, 3)],
                        "size": [round(W * 0.7, 2), round(D * 0.24, 2)], "storeys": 1})
        return out
    if kind == "mosque":
        return [{"name": "hall", "role": "main", "at": [0, 0], "size": [W, D], "storeys": 2}]
    if kind == "castle":
        keep = {"name": "keep", "role": "keep", "at": [0, 0], "size": [W, D], "storeys": n}
        r = round(min(5.0, max(3.0, min(W, D) * 0.14)), 2)
        towers = [{"name": f"tower_{a}", "role": "tower", "shape": "circle",
                   "at": [round(sx * W / 2, 3), round(sy * D / 2, 3)], "size": [2 * r, 2 * r], "storeys": n + 1}
                  for a, sx, sy in (("fl", -1, -1), ("fr", 1, -1), ("bl", -1, 1), ("br", 1, 1))]
        return [keep] + towers
    if kind == "lighthouse":
        return [{"name": "shaft", "role": "main", "shape": "circle", "at": [0, 0], "size": [W, W], "storeys": 1}]
    if kind == "windmill":
        return [{"name": "body", "role": "main", "shape": "octagon", "at": [0, 0], "size": [W, W], "storeys": 1}]
    if kind == "pagoda":
        tiers = n if n in (3, 5, 7) else (5 if n > 4 else 3)
        k = round(0.8 + 0.1 * rng.random(), 3)
        return [{"name": f"tier_{i + 1}", "role": "tier", "at": [0, 0],
                 "size": [round(W * k ** i, 2), round(W * k ** i, 2)], "storeys": 1} for i in range(tiers)]
    if kind == "office_tower":
        if S is styles().get("art_deco") or raw.get("style") and match_style(raw.get("style")) == "art_deco":
            parts, w, d, left = [], W, D, n
            for i, share in enumerate((0.55, 0.3, 0.15)):
                floors = max(1, int(round(n * share))) if i < 2 else max(1, left)
                left -= floors
                parts.append({"name": ("base", "middle", "top")[i], "role": ("podium", "shaft", "crown")[i] if i else
                              "podium", "at": [0, 0], "size": [round(w, 2), round(d, 2)], "storeys": floors,
                              "treatment": "walls"})
                w, d = w * 0.72, d * 0.72
            parts[2]["role"] = "shaft"
            return parts
        podium_floors = 2 if n < 20 else 3
        sw, sd = round(W - 4, 2), round(D - 4, 2)
        return [{"name": "podium", "role": "podium", "at": [0, 0], "size": [W, D], "storeys": podium_floors},
                {"name": "shaft", "role": "shaft", "at": [0, 0], "size": [sw, sd], "storeys": max(1, n - podium_floors - 1)},
                {"name": "crown", "role": "crown", "at": [0, 0], "size": [round(sw - 3, 2), round(sd - 3, 2)],
                 "storeys": 1, "treatment": "louvre"}]
    return _plan_masses("rect", W, D, base)


# --- cleaning -----------------------------------------------------------------------------

def _storey_ranges(kind, role, S):
    T = types()[kind]
    if role == "tower":
        return [3.0, 12.0], [3.0, 12.0], [1, 8]
    if role == "tier":
        return [2.4, 3.6], [2.6, 4.0], [1, 1]
    if role in ("podium",) and kind == "office_tower":
        return [3.6, 4.5], [4.5, 6.0], [1, 6]
    if role == "crown":
        return [3.0, 6.0], [3.0, 6.0], [1, 3]
    if role == "shaft" and kind == "office_tower":
        return T["storey"], T["storey"], [1, 60]
    lo, hi = T["storeys"]
    return T["storey"], T["ground"], [int(lo), int(hi) if role in ("main", "keep") else 60]


def _default_roof_kind(kind, role, shape, S, rng):
    if shape != "rect":
        if kind == "lighthouse":
            return "flat"
        if kind == "windmill":
            return "dome"
        return "cone" if S is not None and rng.random() < 0.5 else "flat"
    if role == "tier":
        return "pagoda"
    if role == "tower":
        return "pyramid" if "mediterranean" in S.get("label", "").lower() else "spire"
    if role in ("podium", "shaft", "crown", "keep") or kind in ("mosque", "castle", "office_tower", "apartment_block"):
        return "flat"
    if kind == "church":
        return "gable"
    kinds = [k for k in S["roof"]["kinds"] if k in ROOFS]
    return kinds[0] if rng.random() < 0.65 or len(kinds) == 1 else rng.choice(kinds)


def _clean_roof(raw, m, kind, S, rng, assumed, inherit=None):
    what = f"mass {m['name']}: roof"
    raw = raw if isinstance(raw, dict) else ({"kind": raw} if raw else {})
    choices = ROUND_ROOFS if m["shape"] != "rect" else ROOFS
    k = _choice(raw, "kind", choices, None, f"{what} kind")
    if k is None:
        k = _default_roof_kind(kind, m["role"], m["shape"], S, rng)
        if inherit and m["role"] == "wing" and m["shape"] == "rect" and inherit in ROOFS:
            k = inherit
    if m["role"] == "tier" and m["shape"] == "rect":
        k = "pagoda"
    out = {"kind": k}
    p_lo, p_hi = S["roof"]["pitch"]
    if kind == "church" and m["role"] != "tower":
        p_lo, p_hi = 45.0, 60.0
    if k in ("pagoda",):
        p_lo, p_hi = 25.0, 35.0
    if k in ("cone",):
        p_lo, p_hi = 45.0, 65.0
    if k in PITCHED or k == "cone":
        p_lo, p_hi = max(5.0, float(p_lo or 30)), max(8.0, float(p_hi or 40))
        out["pitch"] = _num(raw, "pitch", _mid((p_lo, p_hi)), p_lo, p_hi, f"{what} pitch", assumed, "degrees")
    else:
        out["pitch"] = 0.0
    e_lo, e_hi = S["roof"]["eaves"]
    if k == "pagoda":
        e_lo, e_hi = 1.0, 2.0
    if k in PITCHED or k == "cone":
        e_lo, e_hi = max(0.2, float(e_lo)), max(0.3, float(e_hi))
        out["eaves"] = _num(raw, "eaves", _mid((e_lo, e_hi)), e_lo, e_hi, f"{what} eaves", assumed)
    else:
        out["eaves"] = 0.0
    if k == "flat":
        default = 0.6 if S["ornament"].get("parapet") or kind in ("mosque", "castle") else 0.0
        if m["shape"] != "rect":
            default = 1.0 if kind == "castle" else 0.0
        p = raw.get("parapet")
        par = default if p is None else _f(p, f"{what} parapet")
        out["parapet"] = 0.0 if par <= 0.05 else round(_held(par, 0.3, 1.1, f"{what} parapet", assumed), 3)
        if out["parapet"] == 0.0 and m["shape"] == "rect":
            out["eaves"] = round(_num(raw, "eaves", 0.3, 0.2, 0.6, f"{what} eaves", assumed), 3)
    else:
        out["parapet"] = 0.0
    long_x = m["size"][0] >= m["size"][1]
    out["ridge"] = _choice(raw, "ridge", ("x", "y"), "x" if long_x else "y", f"{what} ridge")
    gable_default = "plain"
    gopts = S["roof"].get("gable")
    if gopts and k == "gable" and out["ridge"] == "y":
        gable_default = gopts[rng.randrange(len(gopts))]
    out["gable"] = _choice(raw, "gable", GABLES, gable_default, f"{what} gable")
    out["dormers"] = _int(raw, "dormers", 0, 0, 8, f"{what} dormers", assumed) if k in ("gable", "hip", "half_hip",
                                                                                         "mansard") else 0
    chim = 0
    if kind in ("house", "townhouse", "shop") and m["role"] in ("main", "wing") and k != "flat":
        chim = 1 if m["role"] == "wing" else 2
    out["chimneys"] = _int(raw, "chimneys", chim, 0, 4, f"{what} chimneys", assumed)
    if k == "spire":
        out["height"] = raw.get("height")
    return out


def _clean_mass(raw, i, kind, S, details, rng, assumed, names, inherit=None):
    if not isinstance(raw, dict):
        raise SheetError(f"mass {i + 1} must be an object")
    name = _key(raw.get("name") or ("main" if i == 0 else f"mass_{i + 1}"))
    name = re.sub(r"[^a-z0-9_]", "", name)[:24] or f"mass_{i + 1}"
    if name in names:
        name = f"{name}_{i + 1}"
    names.add(name)
    what = f"mass {name}"
    role = _choice(raw, "role", ROLES, "main" if i == 0 else "wing", f"{what} role")
    shape = _choice(raw, "shape", SHAPES, "rect", f"{what} shape")
    at = raw.get("at") or [0, 0]
    if not isinstance(at, (list, tuple)) or len(at) != 2:
        raise SheetError(f"{what}: at is [x, y] in metres, the centre of its footprint")
    at = [round(_f(at[0], f"{what} at"), 4), round(_f(at[1], f"{what} at"), 4)]
    size = raw.get("size")
    if not isinstance(size, (list, tuple)) or len(size) not in (1, 2):
        raise SheetError(f"{what}: size is [width, depth] in metres")
    w = _held(_f(size[0], f"{what} width"), 2.0, 150.0, f"{what} width", assumed)
    d = w if shape != "rect" or len(size) == 1 else _held(_f(size[1], f"{what} depth"), 2.0, 150.0, f"{what} depth",
                                                             assumed)
    storey, ground, count = _storey_ranges(kind, role, S)
    storeys = _int(raw, "storeys", 1, int(count[0]), int(count[1]), f"{what} storeys", assumed)
    s_pref = [max(storey[0], min(storey[1], v)) for v in S["storey"]]
    g_pref = [max(ground[0], min(ground[1], v)) for v in S["ground"]]
    sh = _num(raw, "storey_height", _mid(s_pref), storey[0], storey[1], f"{what} storey height", assumed)
    gh = _num(raw, "ground_height", _mid(g_pref) if storeys > 1 else sh, ground[0], ground[1],
              f"{what} ground floor height", assumed)
    t_lo, t_hi = S["wall_thickness"]
    if role == "tower" and shape == "rect":
        t_lo, t_hi = max(0.6, t_lo), max(1.0, t_hi) if t_hi < 1.5 else t_hi
    t = _num(raw, "wall_thickness", details["wall_thickness"], t_lo, t_hi, f"{what} wall thickness", assumed)
    base = _num(raw, "base", 0.0, 0.0, 400.0, f"{what} base", assumed)
    treat = _choice(raw, "treatment", ("walls", "curtain", "louvre"), None, f"{what} treatment")
    if treat is None:
        if role == "crown" and kind == "office_tower" and S["window"]["kind"] == "curtain":
            treat = "louvre"
        elif S["window"]["kind"] == "curtain" and shape == "rect":
            treat = "curtain"
        else:
            treat = "walls"
    if shape != "rect":
        treat = "walls"
    taper = 1.0
    if shape != "rect":
        lo_t, hi_t = (0.5, 0.65) if kind == "lighthouse" else ((0.55, 0.8) if kind == "windmill" else (0.85, 1.0))
        taper = _num(raw, "taper", hi_t if kind not in ("lighthouse", "windmill") else _mid((lo_t, hi_t)), lo_t, hi_t,
                     f"{what} taper", assumed, "of the base")
    m = {"name": name, "role": role, "shape": shape, "at": at, "size": [round(w, 3), round(d, 3)], "base": base,
         "storeys": storeys, "ground_height": gh, "storey_height": sh, "wall_thickness": t, "treatment": treat,
         "taper": taper}
    m["roof"] = _clean_roof(raw.get("roof"), m, kind, S, rng, assumed, inherit)
    m["cut_corners"] = _clean_cuts(raw.get("cut_corners"), m, assumed)
    if m["cut_corners"] and m["roof"]["kind"] in ("gable", "shed", "gambrel"):
        m["roof"]["kind"] = "hip"
        m["roof"]["dormers"] = 0
        assumed.append(f"mass {name}: a hipped roof, so it can turn over the cut corner")
    return m


CUT_NAMES = ("front_left", "front_right", "back_left", "back_right")


def _clean_cuts(raw, m, assumed):
    """{corner: size} for a mass's corners cut at 45 degrees (1 to 3 m across the plan)."""
    if not raw:
        return {}
    what = f"mass {m['name']}: cut_corners"
    if isinstance(raw, str):
        raw = [raw]
    if isinstance(raw, list):
        raw = {k: 2.0 for k in raw}
    if not isinstance(raw, dict):
        raise SheetError(f"{what} is a list of corners ({', '.join(CUT_NAMES)}) or {{corner: size in m}}")
    if m["shape"] != "rect" or m["treatment"] != "walls":
        assumed.append(f"{what} left out: only a walled rectangular mass can have its corners cut")
        return {}
    out = {}
    for k, v in raw.items():
        key = _key(k)
        if key not in CUT_NAMES:
            raise SheetError(f"{what}: corners are {', '.join(CUT_NAMES)}")
        size = _held(_f(v if v is not True else 2.0, what), 1.0, 3.0, what, assumed)
        size = min(size, min(m["size"]) / 3)
        out[key] = round(size, 3)
    return out


def _height(m):
    return m["ground_height"] + m["storey_height"] * (m["storeys"] - 1)


def pagoda_rings(w, d, eave, e, pitch, top=None):
    """The rings of a pagoda tier's roof: soffit, fascia, a flatter flared band and the top (the next
    tier's footprint plus a margin, or a point). Shared by the cleaner (where the next tier stands) and
    the layout."""
    p = math.radians(pitch)
    W, D = w + 2 * e, d + 2 * e
    z0 = eave - 0.05
    z1 = z0 + 0.22
    inset = 0.55 * e
    z2 = z1 + inset * math.tan(p * 0.4)
    W2, D2 = W - 2 * inset, D - 2 * inset
    if top is None:
        zt = z2 + min(W2, D2) / 2 * math.tan(p)
        return [(W, D, z0), (W, D, z1), (W2, D2, z2), (0.0, 0.0, zt)]
    tw, td = top
    run = max(0.2, (min(W2, D2) - min(tw, td)) / 2)
    zt = z2 + run * math.tan(p)
    return [(W, D, z0), (W, D, z1), (W2, D2, z2), (tw, td, zt)]


def _ratios(kind, masses, landmarks, assumed):
    """The type's proportions held to their real ranges (OBJECTS_PLAN.md, Stage 1 numbers)."""
    by = {m["name"]: m for m in masses}
    main = masses[0]
    if kind == "church":
        nave = next((m for m in masses if m["role"] == "main"), main)
        span = min(nave["size"])
        rise = span / 2 * math.tan(math.radians(nave["roof"]["pitch"] or 50))
        total = _height(nave) + rise
        lo, hi = 1.5 * span, 2.5 * span
        if not lo - 1e-6 <= total <= hi + 1e-6:
            want = min(max(total, lo), hi) - rise
            sh = round(min(20.0, max(8.0, want / nave["storeys"])), 3)
            assumed.append(f"the nave's height held to {1.5:g} to {2.5:g} times its width (walls {sh * nave['storeys']:g} m)")
            nave["storey_height"] = nave["ground_height"] = sh
        for t in (m for m in masses if m["role"] == "tower" and m["shape"] == "rect"):
            want = min(max(_height(t), 2.0 * _height(nave)), 3.0 * _height(nave))
            if abs(want - _height(t)) > 1e-3:
                n = t["storeys"]
                lo_s = math.ceil(2.0 * _height(nave) / n * 1e4) / 1e4
                hi_s = math.floor(3.0 * _height(nave) / n * 1e4) / 1e4
                t["storey_height"] = t["ground_height"] = min(max(round(want / n, 4), lo_s), hi_s)
                assumed.append(f"the tower's height held to 2 to 3 times the nave's walls ({want:.1f} m)")
            if t["roof"]["kind"] == "spire":
                h = t["roof"].get("height")
                h = _f(h, "the spire's height") if h is not None else 1.1 * _height(t)
                t["roof"]["height"] = round(_held(h, 1.0 * _height(t), 1.5 * _height(t), "the spire's height", assumed), 3)
    for t in (m for m in masses if m["roof"]["kind"] == "spire"):
        if t["roof"].get("height") is None:
            t["roof"]["height"] = round(1.1 * _height(t), 3)
    if kind == "lighthouse":
        w = main["size"][0]
        h = _held(_height(main), 4 * w, 6 * w, "the lighthouse's height", assumed)
        h = min(max(h, 16.0), 50.0)
        main["storeys"], main["storey_height"], main["ground_height"] = 1, round(h, 3), round(h, 3)
    if kind == "windmill":
        cap = main["size"][0] * main["taper"] * 0.55
        h = _held(_height(main) + cap, 10.0, 18.0, "the windmill's height", assumed) - cap
        main["storeys"], main["storey_height"], main["ground_height"] = 1, round(h, 3), round(h, 3)
    if kind == "pagoda":
        tiers = [m for m in masses if m["role"] == "tier"]
        if len(tiers) not in (3, 5, 7):
            keep = 7 if len(tiers) > 6 else (5 if len(tiers) > 4 else 3)
            assumed.append(f"a pagoda has 3, 5 or 7 tiers: {keep}")
            while len(tiers) > keep:
                masses.remove(tiers.pop())
            while len(tiers) < keep:
                last = dict(tiers[-1], name=f"tier_{len(tiers) + 1}", roof=dict(tiers[-1]["roof"]))
                last["size"] = [round(v * 0.85, 3) for v in last["size"]]
                masses.append(last)
                tiers.append(last)
        for a, b in zip(tiers, tiers[1:]):
            k = b["size"][0] / a["size"][0]
            if not 0.8 - 1e-6 <= k <= 0.9 + 1e-6:
                k = min(max(k, 0.8), 0.9)
                b["size"] = [round(a["size"][0] * k, 3), round(a["size"][1] * k, 3)]
                assumed.append(f"each pagoda tier held to 0.8 to 0.9 of the one below")
            b["at"] = list(a["at"])
        z = tiers[0]["base"]
        for i, t in enumerate(tiers):
            t["base"] = round(z, 4)
            eave = z + _height(t)
            nxt = tiers[i + 1]["size"] if i + 1 < len(tiers) else None
            rings = pagoda_rings(t["size"][0], t["size"][1], eave, t["roof"]["eaves"], t["roof"]["pitch"],
                                 None if nxt is None else (nxt[0] + 0.4, nxt[1] + 0.4))
            z = rings[-1][2] - 0.25
    for lm in landmarks:
        if lm["kind"] == "dome":
            on = by.get(lm["on"], main)
            room = min(on["size"]) - 1.5
            lm["width"] = round(_held(lm["width"], 3.0, max(3.0, room), "the dome's width", assumed), 3)
            lm["drum"] = round(_held(lm["drum"], 0.2 * lm["width"], 0.4 * lm["width"], "the dome's drum height",
                                     assumed), 3)
        if lm["kind"] == "minaret":
            lo, hi = (12.0, 15.0) if lm.get("ottoman") else (5.0, 8.0)
            lm["height"] = round(_held(lm["height"], lo * lm["width"], hi * lm["width"], "the minaret's height",
                                       assumed), 3)
        if lm["kind"] == "sails":
            on = by.get(lm["on"], main)
            total = _height(on) + on["size"][0] * on["taper"] * 0.55
            span = _held(lm["span"], 1.3 * total, 1.5 * total, "the sails' span", assumed)
            axis = _height(on) + 0.9
            span = min(span, 2 * (axis - 1.5))
            lm["span"] = round(span, 3)


def _clean_landmarks(raw, kind, S, masses, rng, assumed):
    by = {m["name"]: m for m in masses}
    main = masses[0]
    out = []
    for i, lm in enumerate(raw or []):
        if not isinstance(lm, dict):
            raise SheetError(f"landmark {i + 1} must be an object")
        k = _choice(lm, "kind", LANDMARKS + ("bell_tower", "spire", "tiers", "corner_towers", "crown"), None,
                    f"landmark {i + 1} kind")
        if k is None:
            raise SheetError(f"landmark {i + 1}: give its kind ({', '.join(LANDMARKS)})")
        if k in ("bell_tower", "spire", "tiers", "corner_towers", "crown"):
            continue  # made as masses and roofs below
        on = _key(lm.get("on") or main["name"])
        if on not in by:
            raise SheetError(f"landmark {k}: on names a mass ({', '.join(by)})")
        item = {"kind": k, "on": on}
        if k == "dome":
            item["width"] = _f(lm.get("width", round(min(by[on]["size"]) * 0.55, 2)), "the dome's width")
            item["shape"] = _choice(lm, "shape", ("round", "pointed", "onion"), "pointed" if rng.random() < 0.5 else "round",
                                    "the dome's shape")
            item["drum"] = _f(lm.get("drum", item["width"] * 0.3), "the dome's drum height")
        elif k == "minaret":
            item["width"] = round(_held(_f(lm.get("width", 3.0), "the minaret's width"), 2.0, 5.0, "the minaret's width",
                                        assumed), 3)
            item["ottoman"] = bool(lm.get("ottoman", False))
            item["height"] = _f(lm.get("height", item["width"] * (13.0 if item["ottoman"] else 6.5)),
                                "the minaret's height")
            item["galleries"] = _int(lm, "galleries", 2 if item["height"] > 30 else 1, 1, 3, "the minaret's galleries",
                                     assumed)
            item["shape"] = _choice(lm, "shape", ("octagon", "circle"), "circle" if item["ottoman"] else "octagon",
                                    "the minaret's shape")
            at = lm.get("at")
            item["at"] = [round(_f(at[0], "the minaret's at"), 3), round(_f(at[1], "the minaret's at"), 3)] if at else None
        elif k == "sails":
            item["span"] = _f(lm.get("span", 0), "the sails' span") or 1.4 * (_height(by[on]) + 2)
            item["tilt"] = round(_held(_f(lm.get("tilt", 8), "the sails' tilt", "degrees"), 5, 12, "the sails' tilt",
                                       assumed, "degrees"), 2)
        elif k == "finial":
            item["height"] = _f(lm.get("height", 0), "the finial's height")
        out.append(item)
    kinds = {lm["kind"] for lm in out}
    if kind == "mosque":
        hall = next((m for m in masses if m["role"] == "main"), main)
        if "dome" not in kinds:
            w = round(min(hall["size"]) * 0.55, 2)
            out.append({"kind": "dome", "on": hall["name"], "width": w, "drum": round(w * 0.3, 2),
                        "shape": "pointed" if rng.random() < 0.5 else "round"})
            assumed.append("a dome on a drum, as every mosque has")
        if "minaret" not in kinds:
            w = round(2.6 + 0.8 * rng.random(), 2)
            out.append({"kind": "minaret", "on": hall["name"], "width": w, "height": round(w * 6.5, 2), "galleries": 1,
                        "ottoman": False, "shape": "octagon", "at": None})
            assumed.append("a minaret at the front corner, as every mosque has")
    if kind == "lighthouse" and "lantern" not in kinds:
        out.append({"kind": "lantern", "on": main["name"]})
        assumed.append("the lantern room and its gallery on top, as every lighthouse has")
    if kind == "windmill" and "sails" not in kinds:
        out.append({"kind": "sails", "on": main["name"], "span": 1.4 * (_height(main) + 2), "tilt": 8.0})
        assumed.append("the cap and four sails, as every windmill has")
    if kind == "pagoda" and "finial" not in kinds:
        top = [m for m in masses if m["role"] == "tier"][-1]
        out.append({"kind": "finial", "on": top["name"], "height": 0})
    for lm in out:
        if lm["kind"] == "minaret" and not lm.get("at"):
            hall = by[lm["on"]]
            r = lm["width"] / 2
            lm["at"] = [round(hall["at"][0] - hall["size"][0] / 2 - r * 0.25, 3),
                        round(hall["at"][1] - hall["size"][1] / 2 - r * 0.25, 3)]
        if lm["kind"] == "finial" and not lm.get("height"):
            lm["height"] = round(max(1.5, by[lm["on"]]["size"][0] * 0.45), 3)
    return out


def _must_masses(kind, masses, S, rng, assumed):
    """Masses the type must have: a church's tower, a castle's corner towers, an office tower's crown."""
    main = masses[0]
    roles = [m["role"] for m in masses]
    if kind == "church" and "tower" not in roles:
        ts = round(min(7.0, max(4.0, main["size"][0] * 0.5)), 2)
        masses.append({"name": "tower", "role": "tower", "at": [main["at"][0], round(main["at"][1] - main["size"][1] / 2
                                                                                     - ts * 0.35, 3)],
                       "size": [ts, ts], "storeys": 4})
        assumed.append("a bell tower at the front, as every church has")
    if kind == "castle" and not any(m.get("shape") == "circle" for m in masses):
        W, D = main["size"]
        r = round(min(5.0, max(3.0, min(W, D) * 0.14)), 2)
        for a, sx, sy in (("fl", -1, -1), ("fr", 1, -1), ("bl", -1, 1), ("br", 1, 1)):
            masses.append({"name": f"tower_{a}", "role": "tower", "shape": "circle",
                           "at": [round(main["at"][0] + sx * W / 2, 3), round(main["at"][1] + sy * D / 2, 3)],
                           "size": [2 * r, 2 * r], "storeys": int(main.get("storeys", 2)) + 1})
        assumed.append("round towers at the four corners, as a castle has")
    if kind == "office_tower" and "crown" not in roles and len(masses) == 1:
        sw, sd = main["size"]
        masses.append({"name": "crown", "role": "crown", "at": list(main["at"]),
                       "size": [round(sw - 3, 2), round(sd - 3, 2)], "storeys": 1})
        assumed.append("a plant crown set back on the roof, as a tower needs")


def _stack(masses):
    """Masses that stand on another's roof (a shaft on its podium, a crown, a church tower's spire is
    its roof) start where the one under them stops, unless the sheet set their base."""
    for m in masses:
        if m.get("_base_given"):
            continue
        under = [o for o in masses if o is not m and o["role"] in ("podium", "shaft", "main") and o["shape"] == "rect"
                 and m["role"] in ("shaft", "crown") and abs(o["at"][0] - m["at"][0]) < o["size"][0] / 2
                 and abs(o["at"][1] - m["at"][1]) < o["size"][1] / 2 and o is not m]
        if m["role"] == "shaft":
            under = [o for o in under if o["role"] == "podium"]
        elif m["role"] == "crown":
            under = [o for o in under if o["role"] in ("shaft", "podium", "main")]
            under = [o for o in under if o["role"] == "shaft"] or under
        if under:
            o = under[0]
            m["base"] = round(o["base"] + _height(o), 4)


def _clean_facades(raw, masses, kind, S, rng, details, features, assumed):
    T = types()[kind]
    raw = raw if isinstance(raw, dict) else {}
    entrance = _entrance(kind, masses)
    win = S["window"]
    out = {}
    for m in masses:
        if m["shape"] != "rect" or m["treatment"] != "walls":
            continue
        mine = raw.get(m["name"]) if isinstance(raw.get(m["name"]), dict) else {}
        out[m["name"]] = {}
        for side in SIDES:
            src = mine.get(side) if isinstance(mine.get(side), dict) else {}
            what = f"facade {m['name']} {side}"
            front = (m["name"], side) == entrance
            ground = T.get("front", "plain") if front else "plain"
            if kind == "shop" and m["role"] == "main" and side == "right" and any(o["role"] == "wing" for o in masses):
                ground = "shopfront"  # the corner shop's second street side
            ground = _choice(src, "ground", GROUNDS, ground, f"{what} ground")
            party = bool(src.get("party_wall", kind == "townhouse" and side in ("left", "right") and m["role"] == "main"))
            n = m["storeys"]
            kinds_raw = src.get("window")
            default_kinds = [win["kind"]] * n
            if kind == "mosque" and m["role"] == "main":
                default_kinds = (["lattice"] + ["pointed"] * (n - 1)) if n > 1 else ["pointed"]
            if kind == "office_tower" and win["kind"] not in ("curtain",) and S.get("label") != "Art Deco tower":
                default_kinds = ["ribbon"] * n
            if m["role"] == "tower" and kind == "church":
                default_kinds = ["slit"] * (n - 1) + ["louvre"]
            if kind == "castle":
                default_kinds = ["slit"] * n
            if kinds_raw is None:
                kinds = default_kinds
            else:
                kinds = kinds_raw if isinstance(kinds_raw, list) else [kinds_raw] * n
                kinds = [_key(k) for k in kinds]
                bad = [k for k in kinds if k not in WINDOWS]
                if bad:
                    raise SheetError(f"{what} window must be one of: {', '.join(WINDOWS)}")
                kinds = (kinds + [kinds[-1]] * n)[:n]
            size = src.get("window_size")
            ww = _mid(win["width"])
            wh = _mid(win["height"])
            if isinstance(size, (list, tuple)) and len(size) == 2:
                ww = _held(_f(size[0], f"{what} window width"), win["width"][0], win["width"][1],
                           f"{what} window width", assumed)
                wh = _held(_f(size[1], f"{what} window height"), win["height"][0], win["height"][1],
                           f"{what} window height", assumed)
            door = T.get("door", "single") if front else "none"
            door = _choice(src, "door", DOORS, door, f"{what} door")
            if kind == "barn" and front:
                door = "barn"
            bays = src.get("bays")
            bays = None if bays is None else _int(src, "bays", 3, 1, 60, f"{what} bays", assumed)
            door_bay = src.get("door_bay")
            if door_bay is not None:
                door_bay = _int(src, "door_bay", 0, 0, 59, f"{what} door bay", assumed)
            elif kind == "townhouse":
                door_bay = 0 if rng.random() < 0.5 else -1
            balconies = src.get("balconies")
            if balconies is None:
                balconies = list(range(1, n)) if kind == "apartment_block" and side in ("front", "back") else []
            elif balconies is True:
                balconies = list(range(1, n))
            elif not balconies:
                balconies = []
            else:
                balconies = sorted({int(b) for b in balconies if 0 < int(b) < n})
            out[m["name"]][side] = {
                "ground": ground, "party_wall": party, "window": kinds, "window_size": [round(ww, 3), round(wh, 3)],
                "door": door if not party else "none", "door_bay": door_bay, "bays": bays, "balconies": balconies,
                "strips": bool(src.get("strips", S.get("label") == "Art Deco tower" and n > 2)),
                "shutters": bool(src.get("shutters", features.get("shutters", False))),
                "bay_windows": [] if party else _clean_bay_windows(src.get("bay_windows"), m, kind, S, front, ground,
                                                                   what, assumed),
            }
    return out


def _clean_bay_windows(raw, m, kind, S, front, ground, what, assumed):
    """The bay windows of a facade: [{bays: "auto" or [first, last], floors: [first, last], shape:
    canted or square, depth m}]. A Victorian front gets a canted bay on its ground and first floors
    (above the shopfront for a shop), a timber-framed one an oriel on its first floor."""
    n = m["storeys"]
    style_bay = S["ornament"].get("bay_windows")
    ground_ok = ground in ("plain",)

    def default():
        if kind == "shop" or not ground_ok or style_bay == "oriel":
            return [1, n - 1] if style_bay != "oriel" else [1, 1]
        return [0, min(1, n - 1)]
    if raw is None:
        if not (front and style_bay and kind in ("house", "townhouse", "shop") and n > 1):
            return []
        raw = [{}]
    elif raw is True:
        raw = [{}]
    elif not raw:
        return []
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        raise SheetError(f"{what} bay_windows is a list of {{bays, floors, shape, depth}}")
    out = []
    for i, b in enumerate(raw):
        if not isinstance(b, dict):
            raise SheetError(f"{what} bay window {i + 1} must be an object")
        bays = b.get("bays", "auto")
        if bays != "auto":
            bays = [bays, bays] if isinstance(bays, (int, float)) else list(bays)
            if len(bays) != 2:
                raise SheetError(f"{what} bay window {i + 1}: bays is a bay number or [first, last]")
            bays = [int(bays[0]), int(bays[1])]
        floors = b.get("floors")
        floors = default() if floors is None else ([floors, floors] if isinstance(floors, (int, float)) else list(floors))
        if len(floors) != 2:
            raise SheetError(f"{what} bay window {i + 1}: floors is a floor number or [first, last]")
        f0, f1 = (int(min(max(v, 0), n - 1)) for v in floors)
        if f0 == 0 and not ground_ok:
            f0 = min(1, n - 1)
            assumed.append(f"{what}: the bay window starts above the {ground.replace('_', ' ')}")
        if f1 < f0:
            continue
        shape = _choice(b, "shape", ("canted", "square"), "canted", f"{what} bay window shape")
        depth = _num(b, "depth", 0.7, 0.6, 0.9, f"{what} bay window depth", assumed)
        out.append({"bays": bays, "floors": [f0, f1], "shape": shape, "depth": depth})
    return out[:4]


def _entrance(kind, masses):
    """(mass, side) of the main door: the front-most front among the main masses."""
    pick = [m for m in masses if m["shape"] == "rect" and m["role"] in ("main", "tower", "podium", "keep", "tier")]
    if kind == "church":
        pick = [m for m in pick if m["role"] == "tower"] or pick
    elif kind == "pagoda":
        pick = [m for m in pick if m["role"] == "tier"][:1] or pick
    else:
        pick = [m for m in pick if m["role"] != "tower"] or pick
    if not pick:
        return (None, None)
    m = min(pick, key=lambda o: (o["base"], o["at"][1] - o["size"][1] / 2))
    return (m["name"], "front")


def _clean_features(raw, kind, S, masses, assumed):
    raw = raw if isinstance(raw, dict) else {}
    orn = S["ornament"]
    bad = [k for k in raw if _key(k) not in FEATURES]
    if bad:
        raise SheetError(f"features: {', '.join(bad)} is not one of: {', '.join(FEATURES)}")
    raw = {_key(k): v for k, v in raw.items()}
    lo, hi = S["plinth"]["height"]
    p = raw.get("plinth")
    if p in (None, True):
        plinth = _mid((lo, hi))
    else:
        plinth = _f(p, "the plinth's height") if p is not False else 0.0
        if plinth < 0.15:
            assumed.append("a plinth at least 0.15 m high: every building stands on one")
            plinth = 0.15
        plinth = _held(plinth, 0.15, 1.5, "the plinth's height", assumed)
    pitched = any(m["roof"]["kind"] in PITCHED for m in masses)
    defaults = {
        "string_courses": orn.get("string_courses", False), "cornice": orn.get("cornice", False),
        "quoins": orn.get("quoins", False), "pilasters": orn.get("pilasters", False),
        "shutters": orn.get("shutters", False), "timbers": orn.get("timbers", False),
        "cresting": orn.get("cresting", False) and kind in ("mosque",),
        "battlements": orn.get("battlements", False) or kind == "castle",
        "balconies": kind == "apartment_block", "porch": kind == "house" and S.get("label") == "American suburban",
        "stoop": kind == "townhouse", "awning": kind == "shop", "sign_board": kind == "shop",
        "buttresses": kind == "church",
        "gutters": pitched and kind in ("house", "townhouse", "shop", "warehouse", "barn", "apartment_block"),
    }
    out = {"plinth": round(plinth, 3)}
    for k, v in defaults.items():
        out[k] = bool(raw[k]) if k in raw else bool(v)
    must = {"house": [], "townhouse": [], "shop": ["sign_board"], "apartment_block": ["balconies"], "warehouse": ["gutters"],
            "church": ["buttresses"], "castle": ["battlements"]}.get(kind, [])
    for k in must:
        if not out.get(k) and not (k == "gutters" and not pitched):
            out[k] = True
            assumed.append(f"{k.replace('_', ' ')}: a {types()[kind]['label']} has them")
    return out


def _clean_materials(raw, S, rng, assumed):
    raw = raw if isinstance(raw, dict) else {}
    bad = [k for k in raw if _key(k) not in SURFACES]
    if bad:
        raise SheetError(f"materials: {', '.join(bad)} is not a surface ({', '.join(SURFACES)})")
    roof = S["roof"]

    def pick(colors):
        return colors[rng.randrange(len(colors))].lower()
    trim_kind = S["trim"]["material"]
    defaults = {
        "wall": (S["wall"]["material"], pick(S["wall"]["colors"])),
        "trim": (trim_kind, pick(S["trim"]["colors"])),
        "roof": (roof["material"], pick(roof["colors"])),
        "frame": ("paint", S["window"].get("frame", "#f0eee6").lower()),
        "door": ("paint", pick(S["door"]["colors"])),
        "plinth": (S["plinth"]["material"], pick(S["plinth"]["colors"])),
        "glass": ("glass", "#141b21"),
        "metal": ("metal", "#2b2d31"),
        "dome": ((S["wall"]["material"], None) if S.get("label") == "Islamic / Egyptian" else
                 ("metal" if roof.get("dome") else roof["material"], (roof.get("dome") or roof.get("cone")
                                                                      or pick(roof["colors"])).lower())),
        "shutter": ("paint", pick(S.get("shutter_colors") or ["#2f4a3a"])),
        "awning": ("paint", pick(["#7a1e1e", "#1e4a3a", "#2a3a5a", "#8a6a2a"])),
        "sign": ("paint", pick(["#1e2e3a", "#2a3a2a", "#3a1e1e", "#1a1a1a"])),
        "spandrel": ("paint", S["window"].get("spandrel", "#2c3438").lower()),
        "timber": ("timber", (S["trim"]["colors"][0] if trim_kind == "timber" else "#3a2a1e").lower()),
    }
    if defaults["dome"][1] is None:
        defaults["dome"] = (defaults["dome"][0], defaults["wall"][1])
    out = {}
    for surf, (kind, colour) in defaults.items():
        given = raw.get(surf)
        if isinstance(given, str):
            given = {"color": given} if given.startswith("#") else {"material": given}
        given = given if isinstance(given, dict) else {}
        mk = _key(given.get("material") or kind)
        if mk not in MATERIALS:
            raise SheetError(f"materials {surf}: material is one of {', '.join(MATERIALS)}")
        col = _hex(given["color"], f"materials {surf} color") if given.get("color") else colour
        out[surf] = {"material": mk, "color": col}
    if _luma(out["glass"]["color"]) > 0.12:
        out["glass"]["color"] = "#141b21"
        assumed.append("window glass kept dark and opaque (#141b21): nothing is built behind it")
    out["glass"]["material"] = "glass"
    return out


def clean(raw):
    """A building sheet checked and filled in: (sheet, assumed). Raises SheetError naming the field."""
    if not isinstance(raw, dict):
        raise SheetError("the sheet must be an object")
    assumed = []
    kind = match_type(raw.get("type"))
    if kind is None:
        raise SheetError(f"type must be one of: {', '.join(types())}")
    T = types()[kind]
    seed = _seed(raw)
    rng = random.Random(seed)
    sname = match_style(raw["style"]) if raw.get("style") else None
    if raw.get("style") and sname is None:
        raise SheetError(f"style must be one of: {', '.join(styles())}")
    if sname is None:
        options = T["styles"][:3]
        sname = options[0] if rng.random() < 0.6 else rng.choice(options)
        assumed.append(f"style {styles()[sname]['label']}")
    S = style_of(sname, kind)
    det_raw = raw.get("details") if isinstance(raw.get("details"), dict) else {}
    details = {
        "wall_thickness": _num(det_raw, "wall_thickness", _mid(S["wall_thickness"]), S["wall_thickness"][0],
                               S["wall_thickness"][1], "wall thickness", assumed),
        "reveal": _num(det_raw, "reveal", _mid(S["reveal"]), max(0.1, S["reveal"][0]), min(0.6, max(0.1, S["reveal"][1])),
                       "window reveal", assumed),
        "frame": _num(det_raw, "frame", 0.065, 0.05, 0.08, "window frame", assumed),
        "sill": _num(det_raw, "sill", 0.9, 0.3, 1.2, "window sill height", assumed),
    }
    raw_masses = raw.get("masses")
    if raw_masses is not None and (not isinstance(raw_masses, list) or not raw_masses):
        raise SheetError("masses is a list of the building's wings, each {name, shape, at, size, storeys, ...}")
    if not raw_masses:
        raw_masses = _massing(kind, S, raw, rng, assumed)
    if any(not isinstance(m, dict) for m in raw_masses):
        raise SheetError("each mass must be an object {name, shape, at, size, storeys, ...}")
    raw_masses = [dict(m) for m in raw_masses]
    if raw.get("cut_corners") and not raw_masses[0].get("cut_corners"):
        raw_masses[0]["cut_corners"] = raw["cut_corners"]
    elif (kind == "shop" and len(raw_masses) > 1 and raw.get("cut_corners") is None and not raw.get("masses")
          and _key(raw.get("plan") or "") == "l"):
        raw_masses[0]["cut_corners"] = {"front_right": 2.0}
        assumed.append("the street corner cut at 45 degrees, with the shop door in it")
    for i, m in enumerate(raw_masses):
        m["_base_given"] = m.get("base") is not None
        m.setdefault("role", "main" if i == 0 else "wing")
        m.setdefault("name", "main" if i == 0 else f"mass_{i + 1}")
        m.setdefault("at", [0, 0])
        m.setdefault("shape", "rect")
    _must_masses(kind, raw_masses, S, rng, assumed)
    names = set()
    masses = []
    for i, m in enumerate(raw_masses):
        c = _clean_mass(m, i, kind, S, details, rng, assumed, names,
                        masses[0]["roof"]["kind"] if masses else None)
        c["_base_given"] = m.get("_base_given")
        masses.append(c)
    if len(masses) > 12:
        raise SheetError("at most 12 masses")
    _stack(masses)
    landmarks = _clean_landmarks(raw.get("landmarks"), kind, S, masses, rng, assumed)
    _ratios(kind, masses, landmarks, assumed)
    for m in masses:
        m.pop("_base_given", None)
    # the footprint centred on the origin
    ground = [m for m in masses if m["base"] < 0.01] or masses
    x0 = min(m["at"][0] - m["size"][0] / 2 for m in ground)
    x1 = max(m["at"][0] + m["size"][0] / 2 for m in ground)
    y0 = min(m["at"][1] - m["size"][1] / 2 for m in ground)
    y1 = max(m["at"][1] + m["size"][1] / 2 for m in ground)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    for m in masses:
        m["at"] = [round(m["at"][0] - cx, 4), round(m["at"][1] - cy, 4)]
    for lm in landmarks:
        if lm.get("at"):
            lm["at"] = [round(lm["at"][0] - cx, 4), round(lm["at"][1] - cy, 4)]
    features = _clean_features(raw.get("features"), kind, S, masses, assumed)
    facades = _clean_facades(raw.get("facades"), masses, kind, S, rng, details, features, assumed)
    materials = _clean_materials(raw.get("materials"), S, rng, assumed)
    sheet = {"type": kind, "style": sname, "seed": seed, "masses": masses, "facades": facades, "features": features,
             "landmarks": landmarks, "materials": materials, "details": details,
             "lit_windows": bool(raw.get("lit_windows", False))}
    return sheet, assumed


# --- the layout ---------------------------------------------------------------------------

class _Mass:
    def __init__(self, m):
        self.raw = m
        self.name, self.role, self.shape = m["name"], m["role"], m["shape"]
        self.cx, self.cy = m["at"]
        self.w, self.d = m["size"]
        self.base = m["base"]
        self.floors = [m["ground_height"]] + [m["storey_height"]] * (m["storeys"] - 1)
        self.top = self.base + sum(self.floors)
        self.t = m["wall_thickness"]
        self.roof = m["roof"]
        self.treatment = m["treatment"]
        self.taper = m.get("taper", 1.0)
        self.cover_top = self.top + (self.roof.get("parapet") or 0.0) + (0.15 if self.roof["kind"] == "flat" else 0.0)
        self.cuts = dict(m.get("cut_corners") or {}) if self.shape == "rect" else {}

    def contains(self, x, y, tol=1e-4):
        if self.shape == "rect":
            if not (abs(x - self.cx) < self.w / 2 - tol and abs(y - self.cy) < self.d / 2 - tol):
                return False
            for corner, c in self.cuts.items():
                sx, sy = CORNERS[corner]
                xc, yc = self.cx + sx * self.w / 2, self.cy + sy * self.d / 2
                if (xc - x) * sx + (yc - y) * sy < c - tol:
                    return False
            return True
        r = self.w / 2
        return (x - self.cx) ** 2 + (y - self.cy) ** 2 < (r - tol) ** 2

    def edges(self):
        """The footprint's edges counter-clockwise from the front: (name, point, direction, outward
        normal); a cut corner adds its own edge between the two sides."""
        x0, x1 = self.cx - self.w / 2, self.cx + self.w / 2
        y0, y1 = self.cy - self.d / 2, self.cy + self.d / 2
        r = 1 / math.sqrt(2)
        out = []
        for name, p, d, n, corner, nxt in (("front", (x0, y0), (1, 0), (0, -1), "front_right", (0, 1)),
                                           ("right", (x1, y0), (0, 1), (1, 0), "back_right", (-1, 0)),
                                           ("back", (x1, y1), (-1, 0), (0, 1), "back_left", (0, -1)),
                                           ("left", (x0, y1), (0, -1), (-1, 0), "front_left", (1, 0))):
            out.append((name, p, d, n))
            c = self.cuts.get(corner)
            if c:
                sx, sy = CORNERS[corner]
                cx, cy = self.cx + sx * self.w / 2, self.cy + sy * self.d / 2
                a = (cx - d[0] * c, cy - d[1] * c)
                dd = ((d[0] + nxt[0]) * r, (d[1] + nxt[1]) * r)
                out.append(("cut_" + corner, a, dd, (dd[1], -dd[0])))
        return out

    def polygon(self, off=None, z=None):
        """The footprint's corners, counter-clockwise, each edge moved out by off[edge name] (a
        number for all of them, or a dict; 0 by default). With z, (x, y, z) points."""
        lines = []
        for name, p, d, n in self.edges():
            k = off if isinstance(off, (int, float)) else ((off or {}).get(name, 0.0))
            lines.append(((p[0] + n[0] * k, p[1] + n[1] * k), d))
        pts = []
        for i in range(len(lines)):
            (p1, d1), (p2, d2) = lines[i - 1], lines[i]
            den = d1[0] * d2[1] - d1[1] * d2[0]
            t = ((p2[0] - p1[0]) * d2[1] - (p2[1] - p1[1]) * d2[0]) / den
            pts.append((round(p1[0] + d1[0] * t, 6), round(p1[1] + d1[1] * t, 6)))
        return [(x, y, z) for x, y in pts] if z is not None else pts

    def floor_bottom(self, f):
        return self.base + sum(self.floors[:f])


CORNERS = {"front_left": (-1, -1), "front_right": (1, -1), "back_left": (-1, 1), "back_right": (1, 1)}
CUT_MITRE = math.tan(math.radians(22.5))   # a 45 degree cut: each wall meets the cut along the bisector


class _Side:
    TABLE = {"front": ("x", ("left", "right")), "back": ("x", ("right", "left")),
             "left": ("y", ("back", "front")), "right": ("y", ("front", "back"))}
    END_CORNERS = {"front": ("front_left", "front_right"), "back": ("back_right", "back_left"),
                   "left": ("back_left", "front_left"), "right": ("front_right", "back_right")}

    def __init__(self, mass, name):
        self.mass, self.name = mass, name
        m = mass
        x0, x1, y0, y1 = m.cx - m.w / 2, m.cx + m.w / 2, m.cy - m.d / 2, m.cy + m.d / 2
        self.o, self.u, self.n, self.L = {
            "front": ((x0, y0), (1.0, 0.0), (0.0, -1.0), m.w), "back": ((x1, y1), (-1.0, 0.0), (0.0, 1.0), m.w),
            "left": ((x0, y1), (0.0, -1.0), (-1.0, 0.0), m.d), "right": ((x1, y0), (0.0, 1.0), (1.0, 0.0), m.d)}[name]
        self.axis, self.adjacent = self.TABLE[name]
        c0, c1 = (m.cuts.get(k, 0.0) for k in self.END_CORNERS[name])
        self.lo, self.hi = c0, self.L - c1
        self.fixed = (c0 > 0, c1 > 0)               # a cut end meets the cut's wall along the bisector
        self.mitre = (CUT_MITRE if c0 > 0 else 0.0, CUT_MITRE if c1 > 0 else 0.0)
        self.face = False

    def at(self, u, d=0.0):
        return (self.o[0] + u * self.u[0] + d * self.n[0], self.o[1] + u * self.u[1] + d * self.n[1])

    def frame(self, u=0.0, d=0.0):
        x, y = self.at(u, d)
        return {"o": [round(x, 6), round(y, 6), 0.0], "u": list(self.u), "n": list(self.n)}

    def proj(self, x, y):
        return (x - self.o[0]) * self.u[0] + (y - self.o[1]) * self.u[1]


class _Face(_Side):
    """A wall at an angle: a cut corner's wall, from point a to point b (left to right seen from
    outside), meeting its neighbours along the bisectors."""

    def __init__(self, mass, name, a, b, neighbours=(None, None)):
        self.mass, self.name = mass, name
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        self.o = (a[0], a[1])
        self.u = ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
        self.n = (self.u[1], -self.u[0])
        self.L, self.lo, self.hi = L, 0.0, L
        self.axis, self.adjacent = "c", neighbours
        self.fixed = (True, True)
        self.mitre = (CUT_MITRE, CUT_MITRE)
        self.face = True


def _uniq(values, tol=1e-5):
    out = []
    for v in sorted(values):
        if not out or v - out[-1] > tol:
            out.append(round(v, 6))
    return out


def outline(shape, u0, u1, z0, z1, n=8):
    """A window or door's outline in its wall, counter-clockwise from the bottom left: a rectangle,
    or a rectangle under a round, pointed or segmental arch (n points on the arch, n even)."""
    shape = ARCH.get(shape, shape)
    w, uc = u1 - u0, (u0 + u1) / 2
    n = max(2, int(n) // 2 * 2)
    if shape not in ("round", "pointed", "segmental") or w <= 0:
        return [(u0, z0), (u1, z0), (u1, z1), (u0, z1)]
    pts = [(u0, z0), (u1, z0)]
    if shape == "round":
        r = w / 2
        zs = max(z0 + 0.05, z1 - r)
        rz = z1 - zs
        for k in range(n + 1):
            a = math.pi * k / n
            pts.append((uc + r * math.cos(a), zs + rz * math.sin(a)))
    elif shape == "segmental":
        rise = min(0.16 * w, max(0.02, (z1 - z0) * 0.3))
        R = (w * w / 4 + rise * rise) / (2 * rise)
        cz = z1 - R
        half = math.asin(min(1.0, (w / 2) / R))
        for k in range(n + 1):
            a = math.pi / 2 - half + 2 * half * k / n
            pts.append((uc + R * math.cos(a), cz + R * math.sin(a)))
        pts[2] = (u1, z1 - rise)
        pts[-1] = (u0, z1 - rise)
    else:  # pointed: two arcs of radius 0.9 of the width, meeting at the apex
        R = 0.9 * w
        top = math.acos(max(-1.0, min(1.0, (R - w / 2) / R)))
        rise = R * math.sin(top)
        if rise > (z1 - z0) * 0.7:
            rise = (z1 - z0) * 0.7
        zs = z1 - rise
        k_s = rise / (R * math.sin(top))
        half = n // 2
        for k in range(half + 1):
            a = top * k / half
            pts.append((u1 - R + R * math.cos(a), zs + k_s * R * math.sin(a)))
        for k in range(half - 1, -1, -1):
            a = top * k / half
            pts.append((u0 + R - R * math.cos(a), zs + k_s * R * math.sin(a)))
        pts[-1] = (u0, zs)
    return pts


def _spring(pts):
    """The height where an outline's arch starts (its top for a rectangle)."""
    return pts[2][1] if len(pts) > 4 else pts[2][1]


def _top_at(pts, u):
    """The outline's top edge height at u (for a bar under an arch)."""
    best = None
    top = pts[2:]
    for (ua, za), (ub, zb) in zip(top, top[1:]):
        lo, hi = min(ua, ub), max(ua, ub)
        if lo - 1e-9 <= u <= hi + 1e-9:
            z = za if abs(ub - ua) < 1e-9 else za + (zb - za) * (u - ua) / (ub - ua)
            best = z if best is None else max(best, z)
    return best if best is not None else max(z for _, z in pts)


def _like_rect(pts, u0, u1, z0, z1):
    """A rectangle u0..u1 x z0..z1 with as many points as an outline, each point of the outline
    moved onto the rectangle (for a surround round an arched opening)."""
    if len(pts) == 4:
        return [(u0, z0), (u1, z0), (u1, z1), (u0, z1)]
    out = [(u0, z0), (u1, z0)]
    xs = [p[0] for p in pts[2:]]
    lo, hi = min(xs), max(xs)
    for i, (u, z) in enumerate(pts[2:]):
        if i == 0:
            out.append((u1, z))
        elif i == len(pts) - 3:
            out.append((u0, z))
        else:
            t = (u - lo) / (hi - lo) if hi > lo else 0.5
            out.append((u0 + t * (u1 - u0), z1))
    return out


class Layout:
    """A clean sheet laid out as pieces, part by part, with the facts the checks judge."""

    def __init__(self, sheet, detail="full", step=0):
        """step: how far detail is cut to keep within the triangle limit, 0 (none) to 7. The back is
        cut first, then the sides, then the street front; domes, minarets and spires last."""
        self.sheet = sheet
        self.full = detail not in ("background", "far")
        # far: one of many buildings in a scene, seen from a drone's height. Its walls are plain, its
        # windows and doors flat dark panels on them (no reveal, frame or sill), a third of the triangles.
        self.far = detail == "far"
        self.step = step
        self.lod = self._lod(0)
        self.kind, self.style = sheet["type"], sheet["style"]
        self.S = style_of(self.style, self.kind)
        self.masses = [_Mass(m) for m in sheet["masses"]]
        self.by = {m.name: m for m in self.masses}
        self.feat, self.det, self.fac = sheet["features"], sheet["details"], sheet["facades"]
        self.rng = random.Random(sheet["seed"] + 101)
        self.parts = {}
        self.facts = {"type": self.kind, "style": self.style, "walls": [], "windows": [], "doors": [], "roofs": [],
                      "bays": [], "plinth": {"height": self.feat["plinth"], "runs": 0}, "landmarks": [], "features": [],
                      "tower_tops": {}, "lod": step, "simplified": []}
        self.side_info = {}

    # -- small tools --

    @property
    def arc(self):
        return 8 if self.lod < 3 else 4

    def _lod(self, offset):
        """The detail level for a step and how late a part of the building is cut (offset: 2 for the
        street front, 1 for the sides, 0 for the back, 3 for roofs and landmarks)."""
        lod = min(4, max(0, self.step - offset))
        return lod if self.full else max(lod, 3)

    def side_lod(self, m, S, fac):
        if S.name == "back" or S.name.startswith("cut_back"):
            offset = 0
        elif (S.name == "front" or S.name.startswith("cut_front") or fac.get("ground", "plain") != "plain"
              or fac.get("door", "none") != "none"):
            offset = 2
        else:
            offset = 1
        lod = self._lod(offset)
        if lod and self.full:
            self.facts["simplified"].append(f"{m.name} {S.name} (level {lod})")
        return lod

    def add(self, part, item):
        self.parts.setdefault(part, []).append(item)

    def cover(self, x, y, z, me=None):
        for m in self.masses:
            if m is not me and m.base - 1e-4 <= z <= m.cover_top + 1e-4 and m.contains(x, y):
                return m
        return None

    def level(self, m, f):
        """Floor level of storey f: the ground floor is raised on the plinth."""
        z = m.floor_bottom(f)
        return z + self.feat["plinth"] if f == 0 and m.base < 0.01 else z

    def party(self, m, side):
        return bool(self.fac.get(m.name, {}).get(side, {}).get("party_wall"))

    def end_kind(self, S, which, z, at=None, sgn=None):
        """How a piece along a side ends, at its end `which` or at a point `at` heading `sgn` along u:
        convex (the building turns away there), concave (another mass stands out from the wall there),
        continue (another mass's wall carries on in line) or party (the next side is a party wall).
        Returns (kind, the other mass or None)."""
        if at is None and S.fixed[which]:
            return "cut", None
        u = at if at is not None else (S.lo if which == 0 else S.hi)
        if sgn is None:
            sgn = -1.0 if which == 0 else 1.0
        px, py = S.at(u)
        dx, dy = S.u[0] * sgn * DELTA, S.u[1] * sgn * DELTA
        nx, ny = S.n[0] * DELTA, S.n[1] * DELTA
        o = self.cover(px + dx + nx, py + dy + ny, z, S.mass)
        if o:
            return "concave", o
        o = self.cover(px + dx - nx, py + dy - ny, z, S.mass)
        if o:
            return "continue", o
        if at is None and self.party(S.mass, S.adjacent[which]):
            return "party", None
        return "convex", None

    @staticmethod
    def ext(S, kind, other, din, dout, band):
        """How far a piece reaches past its end (negative: stops short of it). At a corner one of the
        two pieces runs on into the other and the other stops a hair short, so no two pieces ever have
        a vertex at the same point (welding them would give an edge four faces)."""
        if kind == "cut":
            return E / 2
        if kind == "continue":
            return E if other is None or S.mass.name < other.name else -E / 2
        if kind == "party":
            if band:
                return 0.0
            kind = "convex"
        if S.axis == "x":
            return dout if kind == "convex" else din - E / 2
        return -(din - E / 2) if kind == "convex" else -(dout + E / 2)

    def runs(self, S, z):
        """The stretches of a side that are outside every other mass at height z."""
        us = {S.lo, S.hi} | {u for u in self._cuts(S) if S.lo < u < S.hi}
        us = _uniq(us)
        out = []
        for a, b in zip(us, us[1:]):
            if b - a < 1e-3:
                continue
            if self.cover(*S.at((a + b) / 2, DELTA), z, S.mass):
                continue
            if out and abs(out[-1][1] - a) < 1e-6:
                out[-1] = (out[-1][0], b)
            else:
                out.append((a, b))
        return out

    def _cuts(self, S):
        """Where other masses' edges cross a side's line (u values)."""
        cuts = []
        for o in self.masses:
            if o is S.mass:
                continue
            if o.shape == "rect":
                for x in (o.cx - o.w / 2, o.cx + o.w / 2):
                    for y in (o.cy - o.d / 2, o.cy + o.d / 2):
                        cuts.append(S.proj(x, y))
            else:
                r = o.w / 2
                uc = S.proj(o.cx, o.cy)
                lx, ly = S.at(uc, DELTA)
                dist = math.hypot(o.cx - lx, o.cy - ly)
                if dist < r:
                    h = math.sqrt(r * r - dist * dist)
                    cuts += [uc - h, uc + h]
        return cuts

    def slab(self, part, S, z0, z1, din, dout, code="w", holes=(), tops=None, crenel=None, band=False,
             reveal="reveal", cover=True, back=None):
        """A wall-like piece along a side, from z0 to z1, its ends fitted to the corners (see ext)."""
        m = S.mass
        if z1 - z0 < 1e-4:
            return None
        zs = {z0, z1}
        for h in holes:
            zs |= {min(max(h["z0"], z0), z1), min(max(h["z1"], z0), z1)}
        for o in self.masses:
            if o is not m:
                for z in (o.base, o.cover_top):
                    if z0 < z < z1:
                        zs.add(z)
        if crenel:
            zs.add(crenel["z"])
        if tops:
            for _, _, zt in tops:
                if z0 < zt < z1:
                    zs.add(zt)
        zs = _uniq(zs)
        lo_e, hi_e = S.lo, S.hi
        cuts = _uniq({lo_e, hi_e} | {u for u in self._cuts(S) if lo_e < u < hi_e})
        exts, covered = [], []
        for za, zb in zip(zs, zs[1:]):
            zm = (za + zb) / 2
            exts.append((self.ext(S, *self.end_kind(S, 0, zm), din, dout, band),
                         self.ext(S, *self.end_kind(S, 1, zm), din, dout, band)))
            row = []
            if cover:
                for a, b in zip(cuts, cuts[1:]):
                    if b - a > 1e-4 and self.cover(*S.at((a + b) / 2, DELTA), zm, m):
                        if row and abs(row[-1][1] - a) < 1e-6:
                            row[-1][1] = b
                        else:
                            row.append([a, b])
                for iv in row:  # where another mass meets the wall, the wall's edge follows the corner rule
                    a, b = iv
                    if a > lo_e + 1e-6:
                        iv[0] = a + self.ext(S, *self.end_kind(S, 1, zm, at=a, sgn=1.0), din, dout, band)
                    if b < hi_e - 1e-6:
                        iv[1] = b - self.ext(S, *self.end_kind(S, 0, zm, at=b, sgn=-1.0), din, dout, band)
            covered.append(row)
        us = set()
        if not S.fixed[0]:
            us.add(lo_e)
        if not S.fixed[1]:
            us.add(hi_e)
        for e0, e1 in exts:
            us |= {lo_e - e0, hi_e + e1}
        for row in covered:
            for a, b in row:
                us |= {a, b}
        for h in holes:
            us |= {h["u0"], h["u1"]}
        if crenel:
            for a, b in crenel["gaps"]:
                us |= {a, b}
        if tops:
            for a, b, _ in tops:
                us |= {a, b}
        lo = min(lo_e - e0 for e0, _ in exts)
        hi = max(hi_e + e1 for _, e1 in exts)
        us = [u for u in _uniq(us) if lo - 1e-6 <= u <= hi + 1e-6]
        rows, any_solid = [], False
        for j, (za, zb) in enumerate(zip(zs, zs[1:])):
            zm = (za + zb) / 2
            e0, e1 = exts[j]
            row = []
            for ua, ub in zip(us, us[1:]):
                um = (ua + ub) / 2
                c = code
                if um < lo_e:
                    end_free = not any(a < lo_e + 1e-4 < b for a, b in covered[j])
                    c = code if e0 > 0 and um > lo_e - e0 and end_free else "."
                elif um > hi_e:
                    end_free = not any(a < hi_e - 1e-4 < b for a, b in covered[j])
                    c = code if e1 > 0 and um < hi_e + e1 and end_free else "."
                elif (e0 < 0 and um < lo_e - e0) or (e1 < 0 and um > hi_e + e1):
                    c = "."
                elif any(a < um < b for a, b in covered[j]):
                    c = "."
                else:
                    for h in holes:
                        if h["u0"] < um < h["u1"] and h["z0"] < zm < h["z1"]:
                            c = "o" if h.get("open", True) else "."
                            break
                if c not in (".", "o"):
                    if tops:
                        uu = min(max(um, 0.0), S.L)
                        for a, b, zt in tops:
                            if a <= uu <= b and zm > zt:
                                c = "."
                                break
                    if crenel and zm > crenel["z"] and lo_e < um < hi_e:
                        if any(a < um < b for a, b in crenel["gaps"]):
                            c = "."
                row.append(c)
                any_solid = any_solid or c not in (".", "o")
            rows.append("".join(row))
        if not any_solid:
            return None
        item = {"k": "slab", "f": S.frame(), "us": [round(u, 5) for u in us], "zs": [round(z, 5) for z in zs],
                "cells": rows, "din": round(din, 5), "dout": round(dout, 5), "reveal": reveal}
        if back:
            item["back"] = back
        for k, key in ((0, "m0"), (1, "m1")):
            if S.fixed[k] and S.mitre[k]:
                item[key] = round(S.mitre[k], 6)
        self.add(part, item)
        return item

    def fbox(self, part, S, u0, u1, d0, d1, z0, z1, slot, frame=None):
        """A box in a side's frame: u0..u1 along it, d0..d1 outward, z0..z1 up."""
        fr = frame or S.frame()
        o, u, n = fr["o"], fr["u"], fr["n"]
        uc, dc = (u0 + u1) / 2, (d0 + d1) / 2
        c = [o[0] + uc * u[0] + dc * n[0], o[1] + uc * u[1] + dc * n[1], (z0 + z1) / 2]
        item = {"k": "box", "c": [round(v, 6) for v in c], "s": [round(abs(u1 - u0), 6), round(abs(d1 - d0), 6),
                                                                   round(abs(z1 - z0), 6)], "slot": slot}
        ang = math.degrees(math.atan2(u[1], u[0]))
        if abs(ang) > 1e-6:
            item["rot"] = [0.0, 0.0, round(ang, 6)]
        self.add(part, item)

    def tilted_box(self, part, fr, uc, dc, zc, su, sd, sz, angle, slot):
        """A box in a frame's wall plane turned by angle (degrees) about the frame's n (a brace)."""
        o, u, n = fr["o"], fr["u"], fr["n"]
        a = math.radians(angle)
        a1 = (u[0] * math.cos(a), u[1] * math.cos(a), math.sin(a))
        a2 = (n[0], n[1], 0.0)
        a3 = (-u[0] * math.sin(a), -u[1] * math.sin(a), math.cos(a))
        m = [a1[0], a2[0], a3[0], a1[1], a2[1], a3[1], a1[2], a2[2], a3[2]]
        c = [o[0] + uc * u[0] + dc * n[0], o[1] + uc * u[1] + dc * n[1], zc]
        self.add(part, {"k": "box", "c": [round(v, 6) for v in c], "s": [su, sd, sz], "m": [round(v, 7) for v in m],
                        "slot": slot})

    # -- the whole building --

    def run(self):
        for m in self.masses:
            self.lod = self._lod(3)
            if m.shape != "rect":
                self.round_mass(m)
            elif m.treatment in ("curtain", "louvre"):
                self.curtain(m)
            else:
                for side in SIDES:
                    self.side(m, _Side(m, side))
                for face in self.cut_faces(m):
                    self.side(m, face)
                self.lod = self._lod(3)
                self.roof(m)
        self.lod = self._lod(3)
        for lm in self.sheet["landmarks"]:
            getattr(self, "lm_" + lm["kind"])(lm)
        self.facts["landmarks"] += [lm["kind"] for lm in self.sheet["landmarks"]]
        self.facts["features"] = sorted({k for k, v in self.feat.items() if v and k != "plinth"})
        self._sizes()
        return self

    # -- walls, openings and their fittings --

    @staticmethod
    def cut_faces(m):
        """The walls across a mass's cut corners."""
        out = []
        names = [e[0] for e in m.edges()]
        pts = m.polygon()
        for i, name in enumerate(names):
            if name.startswith("cut_"):
                a, b = pts[i], pts[(i + 1) % len(pts)]
                out.append(_Face(m, name, a, b, (names[i - 1], names[(i + 1) % len(names)])))
        return out

    def _face_facade(self, m, F):
        """A cut corner's facade, from its two neighbours: a shop's corner gets the shop door."""
        a, b = (self.fac.get(m.name, {}).get(k) or {} for k in F.adjacent)
        base = dict(a or b)
        if not base:
            return {}
        shop = a.get("ground") == "shopfront" and b.get("ground") == "shopfront"
        base.update({"ground": "shopfront" if shop else "plain", "door": "single" if shop else "none",
                     "door_bay": 0, "bays": 1, "balconies": [], "party_wall": False, "shutters": False,
                     "strips": False, "bay_windows": []})
        return base

    def side(self, m, S):
        fac = (self.fac.get(m.name, {}).get(S.name) if not S.face else self._face_facade(m, S)) or {}
        self.lod = self.side_lod(m, S, fac)
        party = bool(fac.get("party_wall"))
        z0 = m.base - (0.1 if m.base > 0.01 else 0.0)
        openings = [] if party else self.openings(m, S, fac)
        gable = self._front_gable(m, S)
        tops = gable["tops"] if gable else None
        z1 = max(m.top, gable["top"]) if gable else m.top
        if gable:
            openings += self._attic(m, S, fac, gable)
        holes = [{"u0": o["u0"], "u1": o["u1"], "z0": o["z0"], "z1": o["z1"]} for o in openings
                 if o["kind"] not in ("baywin", "balcony_only")]
        self.slab("walls", S, z0, z1, m.t, 0.0, "w", holes=[] if self.far else holes, tops=tops)
        for op in openings:
            if self.far:
                self.far_panel(S, op)
            else:
                self.fit(m, S, op)
        if gable:
            self._gable_dressing(m, S, gable)
        runs = self.runs(S, m.floor_bottom(len(m.floors) - 1) + m.floors[-1] * 0.5)
        H = m.top - m.base
        exempt = party or self.kind in ("castle",) or (self.kind in ("warehouse", "barn") and S.name in ("left", "right"))
        for r in runs:
            length = r[1] - r[0]
            area = sum(max(0.0, min(o["u1"], r[1]) - max(o["u0"], r[0])) * (min(o["z1"], m.top) - o["z0"])
                       * (0.5 if o["kind"] == "baywin" else
                          (min(1.0, o["wh"] / m.floors[o["floors"][0]]) if o["kind"] == "strip" else 1.0))
                       for o in openings if o["z0"] < m.top and o["kind"] not in ("attic", "balcony_only"))
            self.facts["walls"].append({"mass": m.name, "side": S.name, "length": round(length, 3), "height": round(H, 3),
                                        "area": round(length * H, 3), "opening_area": round(area, 3),
                                        "openings": sum(1 for o in openings if o["u0"] >= r[0] - 1e-6 and o["u1"] <= r[1] + 1e-6),
                                        "party": party, "exempt": exempt})
        if not party:
            self.dress(m, S, openings)

    def openings(self, m, S, fac):
        """Every window and door of a side, from its bays and floors. Windows line up floor over floor."""
        det, win = self.det, self.S["window"]
        out = []
        ztop = m.floor_bottom(len(m.floors) - 1) + m.floors[-1] * 0.5
        runs = [r for r in self.runs(S, ztop) if r[1] - r[0] >= 1.8]
        ww, wh = fac["window_size"]
        bay_target = _mid(self.S["bay"])
        if self.step > 7 and not (S.name == "front" or fac.get("door", "none") != "none"):
            widen = 1 + 0.5 * (self.step - 7)   # past the last detail cut: fewer, wider bays (and windows) off the front
            bay_target *= widen
            ww *= widen
        if self.kind == "church" and m.role != "tower":
            bay_target = max(bay_target, 3.6)
        for ri, (a, b) in enumerate(runs):
            Lr = b - a
            c = max(0.6, min(0.8, 0.5 * (bay_target - ww)))
            n = fac["bays"] or max(1, int(round((Lr - 2 * c) / bay_target + 0.15)))
            while n > 1 and (Lr - 2 * c) / n - 0.4 < min(ww, 0.6):
                n -= 1
            share = types()[self.kind].get("window_share")
            if share and not fac["bays"] and Lr >= 5.0 and not fac.get("party_wall") and not fac.get("bay_windows"):
                H = m.top - m.base
                per_bay = sum(min(wh, fh - 0.7) * ww for fh in m.floors)
                while (n * per_bay) / (Lr * H) < share[0] + 0.05 and (Lr - 2 * c) / (n + 1) - ww >= 0.45:
                    n += 1
            if share and not fac["bays"] and Lr >= 5.0:
                H = m.top - m.base
                est = n * sum(min(wh, fh - 0.7) * ww for fh in m.floors) / (Lr * H)
                if est > share[1] - 0.03:
                    ww = max(0.6, ww * (share[1] - 0.04) / est)
            bw = (Lr - 2 * c) / n
            w = min(ww, bw - 0.4)
            if w < 0.25:
                continue
            centres = [a + c + (k + 0.5) * bw for k in range(n)]
            door_bay = fac.get("door_bay")
            if door_bay is None:
                door_bay = n // 2
            door_bay = door_bay % n
            centre_bays = {n // 2} if n % 2 else {n // 2 - 1, n // 2}
            breaks = n <= 8 or fac["ground"] != "plain" or bool(fac["balconies"])
            balcony_bays = set(range(n)) if self.kind == "apartment_block" else centre_bays
            balconies = set(fac["balconies"])
            side_door = None
            if n > 8 and not breaks and len(m.floors) > 1:
                balconies = set(range(1, len(m.floors)))
                balcony_bays = centre_bays
                breaks = True
            elif n > 8 and not breaks:
                side_door = n // 2
                breaks = True
            self.facts["bays"].append({"mass": m.name, "side": S.name, "run": ri, "count": n, "break": breaks,
                                       "pier": round(bw - w, 3), "corner": round(c, 3)})
            strip_floors = set()
            coarse = (self.lod >= 3 and len(m.floors) > 3 and fac.get("ground") != "arcade"
                      and all(k not in ("pointed", "round", "slit", "louvre") for k in fac.get("window", [])))
            if (fac.get("strips") or coarse) and len(m.floors) > 2:
                strip_floors = set(range(1, len(m.floors)))
                for k, uc in enumerate(centres):
                    f0, f1 = 1, len(m.floors) - 1
                    z0 = self.level(m, f0) + min(det["sill"], m.floors[f0] - wh - 0.3)
                    z1 = self.level(m, f1) + min(det["sill"], m.floors[f1] - wh - 0.3) + min(wh, m.floors[f1] - 0.6)
                    out.append({"kind": "strip", "shape": "rect", "u0": uc - w / 2, "u1": uc + w / 2, "z0": z0, "z1": z1,
                                "floor": f0, "bay": k, "run": ri, "uc": uc, "w": w, "floors": [f0, f1], "wh": wh,
                                "span": [a + c * 0.5, b - c * 0.5]})
                    for f in sorted(balconies):
                        if k in balcony_bays and f0 <= f <= f1:
                            out.append({"kind": "balcony_only", "u0": uc - w / 2, "u1": uc + w / 2,
                                        "z0": self.level(m, f), "z1": self.level(m, f) + 1.0, "floor": f, "bay": k,
                                        "run": ri, "uc": uc})
            bay_cells = set()
            for spec in (fac.get("bay_windows") or []) if ri == 0 else []:
                op = self._bay_opening(m, spec, centres, bw, n, door_bay, fac, ri)
                if op:
                    out.append(op)
                    bay_cells |= {(k, f) for k in range(op["bays"][0], op["bays"][1] + 1)
                                  for f in range(op["floors"][0], op["floors"][1] + 1)}
            for f, fh in enumerate(m.floors):
                if f in strip_floors:
                    continue
                lv = self.level(m, f)
                kind_f = fac["window"][f] if f < len(fac["window"]) else fac["window"][-1]
                ground = fac["ground"] if f == 0 else "plain"
                head_room = (m.floor_bottom(f) + fh) - lv
                if ground == "shopfront":
                    head = m.floor_bottom(f) + fh - 0.95
                    for k, uc in enumerate(centres):
                        if (k, f) in bay_cells:
                            continue
                        half = bw / 2 - 0.22
                        if k == door_bay and fac["door"] != "none":
                            dw = min(1.1, 2 * half)
                            out.append({"kind": "shopdoor", "shape": "rect", "u0": uc - dw / 2, "u1": uc + dw / 2,
                                        "z0": lv, "z1": head, "floor": f, "bay": k, "run": ri, "uc": uc})
                        else:
                            out.append({"kind": "shop", "shape": "rect", "u0": uc - half, "u1": uc + half,
                                        "z0": lv + 0.5, "z1": head, "floor": f, "bay": k, "run": ri, "uc": uc})
                    continue
                if ground == "arcade":
                    shape = "pointed" if self.style == "islamic" else "round"
                    for k, uc in enumerate(centres):
                        half = bw / 2 - 0.35
                        out.append({"kind": "arcade", "shape": shape, "u0": uc - half, "u1": uc + half, "z0": lv,
                                    "z1": m.floor_bottom(f) + fh - 0.5, "floor": f, "bay": k, "run": ri, "uc": uc})
                    continue
                if ground == "loading_dock":
                    for k, uc in enumerate(centres):
                        if k == door_bay and n > 2:
                            out.append({"kind": "door", "door": "single", "shape": "rect", "u0": uc - 0.5, "u1": uc + 0.5,
                                        "z0": lv, "z1": lv + 2.2, "floor": f, "bay": k, "run": ri, "uc": uc})
                            continue
                        half = min(1.6, bw / 2 - 0.4)
                        z0 = m.floor_bottom(f) + 1.2
                        out.append({"kind": "dock", "shape": "rect", "u0": uc - half, "u1": uc + half, "z0": z0,
                                    "z1": min(z0 + 3.5, m.floor_bottom(f) + fh - 1.0), "floor": f, "bay": k, "run": ri,
                                    "uc": uc})
                    self._high_windows(m, f, centres, w, wh, ri, out, door_bay=-99)
                    continue
                garage_bays = set()
                if ground == "garage":
                    garage_bays = {n - 1}
                    uc = centres[-1]
                    gw = min(2.7, bw - 0.4)
                    out.append({"kind": "garage", "shape": "rect", "u0": uc - gw / 2, "u1": uc + gw / 2,
                                "z0": m.floor_bottom(f), "z1": m.floor_bottom(f) + 2.25, "floor": f, "bay": n - 1,
                                "run": ri, "uc": uc})
                if kind_f == "ribbon" and not (f == 0 and fac["door"] != "none"):
                    sill = min(det["sill"], fh - wh - 0.35)
                    out.append({"kind": "ribbon", "shape": "rect", "u0": a + c, "u1": b - c, "z0": lv + sill,
                                "z1": lv + sill + min(wh, head_room - sill - 0.35), "floor": f, "bay": -1, "run": ri,
                                "uc": (a + b) / 2, "mullions": [a + c + k * bw for k in range(1, n)]})
                    continue
                tall = fh > 5.0 and self.kind in ("warehouse", "barn")
                if tall and f == len(m.floors) - 1 and self.kind == "warehouse":
                    self._high_windows(m, f, centres, w, wh, ri, out)
                    for kd in {door_bay if fac["door"] != "none" else None, side_door} - {None}:
                        if f == 0:
                            self._door_opening(m, f, centres[kd], ri, kd, dict(fac, door=fac["door"] if
                                                                              fac["door"] != "none" else "double"),
                                               out, bw)
                    continue
                for k, uc in enumerate(centres):
                    if k in garage_bays or (k, f) in bay_cells:
                        continue
                    if f == 0 and k == door_bay and fac["door"] != "none":
                        self._door_opening(m, f, uc, ri, k, fac, out, bw)
                        continue
                    if f == 0 and k == side_door:
                        self._door_opening(m, f, uc, ri, k, dict(fac, door="double" if self.kind in
                                                                 ("warehouse", "barn") else "single"), out, bw)
                        continue
                    if kind_f == "none":
                        continue
                    kk = "sash" if kind_f in ("ribbon", "curtain") else kind_f
                    wwk = w if kk != "slit" else min(w, 0.45)
                    hk = min(wh, head_room - 0.35 - 0.3)
                    if self.kind == "church" and m.role != "tower":
                        hk = min(wh, head_room - 2.0)
                    if hk < 0.5:
                        continue
                    sill = min(det["sill"], head_room - hk - 0.35)
                    if self.kind == "church" and m.role != "tower":
                        sill = max(2.0, (head_room - hk) * 0.5)
                    if self.kind == "mosque" and f == 0:
                        sill = min(sill, 0.9)
                    if f in balconies and k in balcony_bays:
                        out.append({"kind": "balcony", "shape": ARCH.get(kk, "rect"), "u0": uc - wwk / 2,
                                    "u1": uc + wwk / 2, "z0": lv, "z1": lv + min(2.3, head_room - 0.35), "floor": f,
                                    "bay": k, "run": ri, "uc": uc, "window": kk})
                        continue
                    if m.role == "tower" and self.kind == "church" and kk == "louvre":
                        hk = min(head_room - 1.0, max(hk, 2.2))
                        wwk = min(bw - 0.5, max(wwk, 1.0))
                        sill = (head_room - hk) * 0.45
                    out.append({"kind": "window", "window": kk, "shape": ARCH.get(kk, "rect"), "u0": uc - wwk / 2,
                                "u1": uc + wwk / 2, "z0": lv + sill, "z1": lv + sill + hk, "floor": f, "bay": k,
                                "run": ri, "uc": uc, "gap": bw - wwk})
        return out

    def _bay_opening(self, m, spec, centres, bw, n, door_bay, fac, ri):
        """Where a bay window stands: its bays (auto: beside the door, or a shop's middle bays) and floors."""
        f0, f1 = spec["floors"]
        if f1 >= len(m.floors):
            return None
        has_door = fac.get("door", "none") != "none"
        if spec["bays"] == "auto":
            if self.kind == "shop" or n >= 4:
                k0, k1 = (n // 2, n // 2) if n % 2 else (n // 2 - 1, n // 2)
            elif n == 1:
                return None
            else:
                k0 = k1 = 0 if (door_bay != 0 or not has_door) else n - 1
        else:
            k0, k1 = (min(max(v % n if v < 0 else v, 0), n - 1) for v in spec["bays"])
            k0, k1 = min(k0, k1), max(k0, k1)
        if f0 == 0 and has_door and k0 <= door_bay <= k1:
            return None
        u0 = centres[k0] - bw / 2 + 0.2
        u1 = centres[k1] + bw / 2 - 0.2
        if u1 - u0 < 1.3:
            return None
        z0 = m.base if f0 == 0 else self.level(m, f0) - 0.3
        z1 = m.floor_bottom(f1) + m.floors[f1] - 0.2
        return {"kind": "baywin", "u0": u0, "u1": u1, "z0": z0, "z1": z1, "floors": [f0, f1], "floor": f0,
                "bays": [k0, k1], "bay": k0, "run": ri, "uc": (u0 + u1) / 2, "shape": spec["shape"],
                "depth": spec["depth"]}

    def bay_window(self, m, S, op):
        """A bay window standing out from the wall: a canted (or square) body over its floors, set into
        the wall, with a window in every face, a plinth on the ground or a corbel under an oriel, and a
        moulded cap and a flat lead roof."""
        u0, u1 = op["u0"], op["u1"]
        p = op["depth"]
        shape = op["shape"]
        W = u1 - u0
        if shape == "canted" and W - 2 * p < 0.8:
            p = max(0.35, (W - 0.8) / 2)
            if W - 2 * p < 0.6:
                shape = "square"
        if shape == "canted":
            outer = [(u0, 0.0), (u0 + p, p), (u1 - p, p), (u1, 0.0)]
        else:
            outer = [(u0, 0.0), (u0, p), (u1, p), (u1, 0.0)]
        plan = [(u0, -0.1)] + outer + [(u1, -0.1)]
        z0, z1 = op["z0"], op["z1"]
        f0, f1 = op["floors"]

        def ring(pts, z):
            return [[round(v, 6) for v in (*S.at(u, d), z)] for u, d in pts]
        self.add("walls", {"k": "rings", "rings": [ring(plan, z0), ring(plan, z1)], "slot": "wall"})
        ph = self.feat["plinth"]
        oriel = f0 > 0
        if not oriel and ph > 0:
            pl = _offset_convex(plan, [0.05] * (len(plan) - 1) + [-0.03])
            self.add("trim", {"k": "rings", "rings": [ring(pl, m.base), ring(pl, m.base + ph)], "slot": "plinth"})
        if oriel:
            squeezed = [(u, -0.1 + (d + 0.1) * 0.3) for u, d in plan]
            self.add("trim", {"k": "rings", "rings": [ring(squeezed, z0 - 0.55), ring(plan, z0 + E)], "slot": "trim"})
        cap = _offset_convex(plan, [0.07] * (len(plan) - 1) + [-0.04])
        self.add("trim", {"k": "rings", "rings": [ring(cap, z1 - E), ring(cap, z1 + 0.16)], "slot": "trim"})
        lead = _offset_convex(plan, [0.03] * (len(plan) - 1) + [-0.05])
        self.add("roof", {"k": "rings", "rings": [ring(lead, z1 + 0.16 - E), ring(lead, z1 + 0.25)], "slot": "roof"})
        wh = self.fac.get(m.name, {}).get(S.name, {}).get("window_size", [1.0, 1.6])[1]
        for (ua, da), (ub, db) in zip(outer, outer[1:]):
            ax, ay = S.at(ua, da)
            bx, by = S.at(ub, db)
            L = math.hypot(bx - ax, by - ay)
            if L < 0.62:
                continue
            ux, uy = (bx - ax) / L, (by - ay) / L
            F = {"o": [round(ax, 6), round(ay, 6), 0.0], "u": [round(ux, 7), round(uy, 7)],
                 "n": [round(uy, 7), round(-ux, 7)]}
            for f in range(f0, f1 + 1):
                lv = self.level(m, f)
                w0 = max(z0 + 0.35, lv + 0.6)
                w1 = min(m.floor_bottom(f) + m.floors[f] - 0.4, w0 + wh)
                if w1 - w0 > 0.6:
                    self.applied(F, 0.16, L - 0.16, w0, w1, "rect")
        self.facts.setdefault("bay_windows", 0)
        self.facts["bay_windows"] += 1

    def _high_windows(self, m, f, centres, w, wh, ri, out, door_bay=-99):
        fh = m.floors[f]
        top = m.floor_bottom(f) + fh
        for k, uc in enumerate(centres):
            hk = min(wh, fh * 0.35)
            out.append({"kind": "window", "window": self.S["window"]["kind"] if self.S["window"]["kind"] not in
                        ("ribbon", "curtain") else "rect", "shape": ARCH.get(self.S["window"]["kind"], "rect"),
                        "u0": uc - w / 2, "u1": uc + w / 2, "z0": top - 0.8 - hk, "z1": top - 0.8, "floor": f, "bay": k,
                        "run": ri, "uc": uc})

    def _door_opening(self, m, f, uc, ri, k, fac, out, bw):
        lv = self.level(m, f)
        kind = fac["door"]
        head_room = m.floor_bottom(f) + m.floors[f] - lv
        shape = "rect"
        if kind == "single":
            dw, dh = 0.95, 2.2
        elif kind == "double":
            dw, dh = 1.6, 2.3
        elif kind == "barn":
            dw, dh = min(3.6, bw * 0.9), min(3.6, head_room - 0.4)
        else:  # portal
            dw = min(2.6, bw - 0.8)
            dh = min(4.5, head_room - 0.8)
            shape = "pointed" if self.style in ("islamic", "victorian", "timber_frame") else "round"
        dw = min(dw, bw - 0.4)
        fan = bool(self.S["door"].get("fanlight")) and kind in ("single", "double") and head_room > dh + 0.9
        if fan:
            dh += 0.55
        out.append({"kind": "door", "door": kind, "shape": shape, "u0": uc - dw / 2, "u1": uc + dw / 2, "z0": lv,
                    "z1": lv + dh, "floor": f, "bay": k, "run": ri, "uc": uc, "fanlight": fan})

    # -- fittings in each opening --

    def fit(self, m, S, op):
        k = op["kind"]
        if k in ("window", "attic"):
            self.window(m, S, op, op.get("window", "sash"))
        elif k == "balcony":
            self.window(m, S, op, "door_glass")
            self.balcony(m, S, op)
        elif k == "shop":
            self.window(m, S, op, "shop")
        elif k == "arcade":
            self.window(m, S, op, "arcade")
        elif k == "ribbon":
            self.window(m, S, op, "ribbon")
        elif k == "strip":
            self.strip(m, S, op)
        elif k in ("door", "shopdoor"):
            self.door(m, S, op)
        elif k == "garage":
            self.door(m, S, dict(op, door="garage"))
        elif k == "dock":
            self.door(m, S, dict(op, door="dock"))
        elif k == "baywin":
            self.bay_window(m, S, op)
        elif k == "balcony_only":
            self.balcony(m, S, op)

    def far_panel(self, S, op):
        """An opening of a far building: a flat panel on the plain wall, dark glass for a window, the
        door's colour for a door."""
        k = op["kind"]
        if k in ("baywin", "balcony_only"):
            return
        door = k in ("door", "shopdoor", "garage", "dock")
        self.fbox("doors" if door else "windows", S, op["u0"], op["u1"], -E, 0.015, op["z0"], op["z1"],
                  ("metal" if k == "dock" else "door") if door else self._glass_slot())

    def window(self, m, S, op, kind):
        det = self.det
        r = det["reveal"] if kind != "arcade" else max(0.5, det["reveal"])
        fw = det["frame"] if kind not in ("slit", "shop") else (0.04 if kind == "slit" else 0.06)
        fd = 0.07
        u0, u1, z0, z1 = op["u0"], op["u1"], op["z0"], op["z1"]
        shape = op.get("shape", "rect")
        F = S.frame()
        outer = outline(shape, u0, u1, z0, z1, self.arc)
        inner = outline(shape, u0 + fw, u1 - fw, z0 + fw, z1 - fw, self.arc)
        self.add("windows", {"k": "ring", "f": F, "outer": _r(outer), "inner": _r(inner), "d0": -(r + fd), "d1": -r,
                             "slot": "frame"})
        dc = -(r + fd / 2)
        glass_pts = outline(shape, u0 + fw - E, u1 - fw + E, z0 + fw - E, z1 - fw + E, self.arc)
        bars = self._bars(kind, u1 - u0, z1 - z0)
        glass = self._glass_slot()
        if glass == "glass" and self.lod >= 1 and bars and (bars[0] or bars[1]) and kind not in ("shop", "louvre"):
            glass = "glass_lattice" if kind == "lattice" else "glass_bars"
        self.add("windows", {"k": "prism", "f": F, "pts": _r(glass_pts), "d0": round(dc - 0.006, 5),
                             "d1": round(dc + 0.006, 5), "slot": glass})
        if shape != "rect":
            self.spandrel(S, m, outer, u0, u1, z0, z1)
        if bars and self.lod < 1:
            nv, nh = bars
            ui0, ui1, zi0 = u0 + fw, u1 - fw, z0 + fw
            spring = _spring(inner)
            thick = 0.05 if kind in ("louvre",) else 0.03
            for kk in range(1, nv + 1):
                uu = ui0 + kk * (ui1 - ui0) / (nv + 1)
                top = _top_at(inner, uu)
                if top - zi0 > 0.1:
                    self.fbox("windows", S, uu - 0.015, uu + 0.015, dc - 0.02, dc + 0.02, zi0 - E, top + E, "frame")
            if kind == "ribbon":
                for uu in op.get("mullions") or []:
                    self.fbox("windows", S, uu - 0.04, uu + 0.04, dc - 0.03, dc + 0.03, zi0 - E, z1 - fw + E, "frame")
            for kk in range(1, nh + 1):
                zz = zi0 + kk * (spring - zi0) / (nh + 1)
                if kind == "shop":
                    zz = z1 - fw - 0.45
                self.fbox("windows", S, ui0 - E, ui1 + E, dc - 0.02, dc + 0.02, zz - thick / 2, zz + thick / 2, "frame")
        if kind in ("sash", "casement", "rect", "round", "pointed", "segmental", "horseshoe", "lattice", "door_glass"):
            self.surround(m, S, op, shape)
        sill = kind not in ("slit", "arcade", "door_glass") and op["z0"] - self.level(m, op["floor"]) > 0.25
        if sill and self.lod < 2:
            self.fbox("windows", S, u0 - 0.05, u1 + 0.05, -(r - 0.003), 0.05, z0 - 0.06, z0 + 0.012, "trim")
        if (self.fac.get(m.name, {}).get(S.name, {}).get("shutters") and kind in ("sash", "casement", "rect")
                and shape == "rect" and self.lod < 2):
            half = (u1 - u0) / 2
            gap = self._gap(S, op)
            if gap >= 2 * half + 0.16:   # both neighbours' shutters fit in the pier between them
                for a, b in ((u0 - half - 0.03, u0 - 0.03), (u1 + 0.03, u1 + half + 0.03)):
                    self.fbox("windows", S, a, b, -E, 0.04, z0, z1, "shutter")
        self.facts["windows"].append({"mass": m.name, "side": S.name, "run": op["run"], "floor": op["floor"],
                                      "bay": op["bay"], "uc": round(op["uc"], 4), "w": round(u1 - u0, 3),
                                      "h": round(z1 - z0, 3), "reveal": round(r, 3), "frame": fw, "sill": bool(sill),
                                      "setback": round(-dc, 3), "kind": kind})

    def surround(self, m, S, op, shape, door=False):
        """The style's dressing round an opening: a stone band (an architrave), a flat head or a
        cornice head over it, a keystone, and over the first floor's windows a small pediment."""
        style = self.S["ornament"].get("surround")
        if not style or self.lod >= 2:
            return
        u0, u1, z0, z1 = op["u0"], op["u1"], op["z0"], op["z1"]
        uc = (u0 + u1) / 2
        F = S.frame()
        sw = 0.22 if self.style == "islamic" else 0.14
        band = style in ("band", "band_pediment") or shape != "rect"
        low = z0 if door else z0 - 0.06
        top = z1
        if band:
            outer = outline(shape, u0 - sw, u1 + sw, low, z1 + sw, self.arc)
            inner = outline(shape, u0, u1, low, z1, self.arc)
            self.add("windows", {"k": "ring", "f": F, "outer": _r(outer), "inner": _r(inner), "d0": -E, "d1": 0.04,
                                 "slot": "trim"})
            top = z1 + sw
        if style in ("head", "head_key", "band_pediment") and shape == "rect":
            wide = (sw if band else 0.0) + 0.1
            self.fbox("windows", S, u0 - wide, u1 + wide, -E, 0.05, top - (0.0 if band else -E), top + 0.2, "trim")
            top += 0.2
        if style == "head_key":
            self.add("windows", {"k": "prism", "f": F, "pts": _r([(uc - 0.09, top - 0.26), (uc + 0.09, top - 0.26),
                                                                   (uc + 0.12, top + 0.04), (uc - 0.12, top + 0.04)]),
                                 "d0": -E, "d1": 0.08, "slot": "trim"})
        if style == "band_pediment" and shape == "rect":
            wide = sw + 0.16
            self.fbox("windows", S, u0 - wide, u1 + wide, -E, 0.12, top - E, top + 0.1, "trim")
            top += 0.1
            room = m.floor_bottom(op["floor"]) + m.floors[op["floor"]] - 0.12 - top if op["floor"] < len(m.floors) \
                else 0.0
            if (op["floor"] == 1 or door) and room > 0.25:
                rise = min(0.45, room)
                self.add("windows", {"k": "prism", "f": F, "pts": _r([(u0 - wide, top - E), (u1 + wide, top - E),
                                                                       (uc, top + rise)]),
                                     "d0": -E, "d1": 0.11, "slot": "trim"})

    @staticmethod
    def _gap(S, op):
        """The free wall between an opening and its neighbour."""
        return op.get("gap", 0.0)

    def _glass_slot(self):
        if self.sheet.get("lit_windows") and self.rng.random() < 0.25:
            return "glass_lit"
        return "glass"

    def _bars(self, kind, w, h):
        if kind in ("slit", "door_glass", "arcade"):
            return (0, 1) if kind == "door_glass" else None
        if kind == "shop":
            return (1 if w > 1.8 else 0, 1)
        if kind == "ribbon":
            return (0, 0)
        if kind == "louvre":
            return (0, max(4, int(h / 0.25)))
        bars = self.S["window"].get("bars") or [0, 0]
        if kind == "lattice":
            return (max(3, int(w / 0.22)), max(4, int(h / 0.22)))
        return (int(bars[0]), int(bars[1]))

    def spandrel(self, S, m, outer, u0, u1, z0, z1):
        """The wall over an arch: the opening is a rectangle in the wall's cells; this fills its top
        corners down to the arch, so the arch is built, not cut."""
        zs = outer[2][1]
        pts = [(u0 - E, zs), (u0 - E, z1 + E), (u1 + E, z1 + E), (u1 + E, zs)] + outer[2:]
        self.add("walls", {"k": "prism", "f": S.frame(), "pts": _r(pts), "d0": round(-m.t + 0.001, 5), "d1": -0.001,
                           "slot": "wall", "side_slot": "reveal"})

    def strip(self, m, S, op):
        """An Art Deco strip: one tall opening per bay through the upper floors, with a window on each
        floor and a dark spandrel panel between. A tall tower (or a cut detail level) gets one glass
        and frame per strip and one spandrel band per floor along the whole run."""
        r, fw = self.det["reveal"], self.det["frame"]
        f0, f1 = op["floors"]
        u0, u1 = op["u0"], op["u1"]
        wins = []
        for f in range(f0, f1 + 1):
            lv = self.level(m, f)
            hk = min(op["wh"], m.floors[f] - 0.6)
            z0 = lv + min(self.det["sill"], m.floors[f] - hk - 0.3)
            wins.append((max(z0, op["z0"]), min(z0 + hk, op["z1"]), f))
        cheap = self.lod >= 1 or len(wins) > 5
        if not cheap:
            for z0, z1, f in wins:
                self.window(m, S, {**op, "z0": z0, "z1": z1, "floor": f, "kind": "window"}, "sash")
            for (za, zb, _), (zc, _, _) in zip(wins, wins[1:]):
                self.fbox("windows", S, u0 - E, u1 + E, -(r + 0.03), -(r - 0.04), zb - E, zc + E, "spandrel")
            return
        F = S.frame()
        z0, z1 = op["z0"], op["z1"]
        if self.lod >= 4:  # far: two jambs stand for the frame
            for a, b in ((u0, u0 + fw), (u1 - fw, u1)):
                self.fbox("windows", S, a, b, -(r + 0.07), -r, z0, z1, "frame")
        else:
            outer = outline("rect", u0, u1, z0, z1)
            inner = outline("rect", u0 + fw, u1 - fw, z0 + fw, z1 - fw)
            self.add("windows", {"k": "ring", "f": F, "outer": _r(outer), "inner": _r(inner), "d0": -(r + 0.07),
                                 "d1": -r, "slot": "frame"})
        dc = -(r + 0.035)
        self.add("windows", {"k": "prism", "f": F, "pts": _r(outline("rect", u0 + fw - E, u1 - fw + E, z0 + fw - E,
                                                                       z1 - fw + E)),
                             "d0": round(dc - 0.006, 5), "d1": round(dc + 0.006, 5), "slot": self._glass_slot()})
        if op["bay"] == 0:  # the run's spandrel bands, through the piers, showing in every strip
            a, b = op["span"]
            for (za, zb, _), (zc, _, _) in zip(wins, wins[1:]):
                self.fbox("windows", S, a, b, -(r + 0.025), -(r - 0.03), zb, zc, "spandrel")
        for z0w, z1w, f in wins:
            self.facts["windows"].append({"mass": m.name, "side": S.name, "run": op["run"], "floor": f, "bay": op["bay"],
                                          "uc": round(op["uc"], 4), "w": round(u1 - u0, 3), "h": round(z1w - z0w, 3),
                                          "reveal": round(r, 3), "frame": fw, "sill": True, "setback": round(-dc, 3),
                                          "kind": "strip"})

    def door(self, m, S, op):
        r = self.det["reveal"]
        kind = op.get("door", "single")
        fw, fd = 0.09, 0.09
        u0, u1, z0, z1 = op["u0"], op["u1"], op["z0"], op["z1"]
        shape = op.get("shape", "rect")
        F = S.frame()
        outer = outline(shape, u0, u1, z0, z1, self.arc)
        inner = outline(shape, u0 + fw, u1 - fw, z0 + E, z1 - fw, self.arc)
        self.add("doors", {"k": "ring", "f": F, "outer": _r(outer), "inner": _r(inner), "d0": -(r + fd), "d1": -r,
                           "slot": "frame"})
        if shape != "rect":
            self.spandrel(S, m, outer, u0, u1, z0, z1)
        if kind in ("single", "double") and op["kind"] == "door":
            self.surround(m, S, op, shape, door=True)
        if kind == "portal" and self.lod < 3:
            side = 0.7 if self.style == "islamic" else 0.35
            top = z1 + (1.2 if self.style == "islamic" else 0.35)
            ring_out = _like_rect(outer, u0 - side, u1 + side, z0, top)
            self.add("doors", {"k": "ring", "f": F, "outer": _r(ring_out), "inner": _r(outer), "d0": -0.03,
                               "d1": 0.22 if self.style == "islamic" else 0.1, "slot": "trim"})
        leaf_slot = "metal" if kind == "dock" else "door"
        dc = -(r + 0.05)
        glazed = op["kind"] == "shopdoor"
        fan = op.get("fanlight") or (glazed and z1 - z0 > 2.5)
        if glazed and fan:
            op = dict(op, fanlight=True, transom=z0 + 2.3)
        top = z1 - fw + E
        if fan:
            zt = op.get("transom") or (z1 - fw - 0.5)
            self.fbox("doors", S, u0 + fw - E, u1 - fw + E, dc - 0.04, dc + 0.04, zt - 0.04, zt + 0.04, "frame")
            self.add("doors", {"k": "prism", "f": F, "pts": _r(outline("rect", u0 + fw - E, u1 - fw + E, zt, z1 - fw + E)),
                               "d0": dc - 0.006, "d1": dc + 0.006, "slot": "glass"})
            top = zt - 0.04 + E
        leaf_pts = outline(shape, u0 + fw - E, u1 - fw + E, z0 + E, top, self.arc) if not fan else \
            outline("rect", u0 + fw - E, u1 - fw + E, z0 + E, top)
        if glazed:
            zg = z0 + 1.0
            self.add("doors", {"k": "prism", "f": F, "pts": _r(outline("rect", u0 + fw - E, u1 - fw + E, z0 + E, zg)),
                               "d0": dc - 0.025, "d1": dc + 0.025, "slot": "door"})
            self.add("doors", {"k": "prism", "f": F, "pts": _r(outline("rect", u0 + fw - E, u1 - fw + E, zg - E, top)),
                               "d0": dc - 0.006, "d1": dc + 0.006, "slot": "glass"})
        else:
            self.add("doors", {"k": "prism", "f": F, "pts": _r(leaf_pts), "d0": dc - 0.025, "d1": dc + 0.025,
                               "slot": leaf_slot})
        w = u1 - u0
        if self.lod < 2 and not glazed:
            if kind in ("double", "portal", "barn") and w > 1.3:
                uc = (u0 + u1) / 2
                self.fbox("doors", S, uc - 0.025, uc + 0.025, dc - 0.02, dc + 0.04, z0 + E, min(top, _top_at(inner, uc)),
                          "frame")
            if kind == "barn":
                fr = S.frame()
                for a0, a1 in ((u0 + fw, (u0 + u1) / 2), ((u0 + u1) / 2, u1 - fw)):
                    length = math.hypot(a1 - a0, top - z0)
                    ang = math.degrees(math.atan2(top - z0 - 0.1, a1 - a0))
                    for sgn in (1, -1):
                        self.tilted_box("doors", fr, (a0 + a1) / 2, dc + 0.035, (z0 + top) / 2, round(length * 0.95, 4),
                                        0.03, 0.12, sgn * ang, "timber")
            elif kind in ("garage", "dock"):
                step = 0.5 if kind == "garage" else 0.6
                zz = z0 + step
                while zz < top - 0.2:
                    self.fbox("doors", S, u0 + fw, u1 - fw, dc + 0.02, dc + 0.035, zz - 0.02, zz + 0.02, leaf_slot)
                    zz += step
            elif kind in ("single", "double"):
                leaves = 2 if kind == "double" else 1
                lw = (w - 2 * fw) / leaves
                for li in range(leaves):
                    la = u0 + fw + li * lw
                    for pz0, pz1 in ((z0 + 0.15, z0 + 0.95), (z0 + 1.1, top - 0.15)):
                        if pz1 - pz0 > 0.2:
                            self.fbox("doors", S, la + 0.12, la + lw - 0.12, dc + 0.02, dc + 0.035, pz0, pz1, "door")
        ph = op["z0"] - m.floor_bottom(op["floor"])
        step = False
        if op["floor"] == 0 and m.base < 0.01 and ph > 0.15 and kind not in ("garage", "dock"):
            step = True
            n = max(1, int(math.ceil(ph / 0.18)))
            rise = ph / n
            wide = self.feat.get("stoop") and self.kind == "townhouse"
            tread = 0.3
            for kk in range(n):
                ztop = m.base + ph - kk * rise - 0.004
                ext = 0.01 * kk
                self.fbox("doors", S, u0 - 0.3 - ext, u1 + 0.3 + ext, -E - 0.001 * kk, tread * (kk + 1) + (0.2 if wide else 0),
                          m.base, ztop, "plinth")
        if self.feat.get("porch") and op["kind"] == "door" and self.lod < 3:
            self.porch(m, S, op)
        if kind == "dock":
            pass
        self.facts["doors"].append({"mass": m.name, "side": S.name, "floor": op["floor"], "w": round(w, 3),
                                    "h": round(min(z1, top) - z0, 3) if not fan else round(top - E + 0.04 - z0, 3),
                                    "kind": kind, "step": step, "plinth": round(ph, 3), "shape": shape})

    def balcony(self, m, S, op):
        u0, u1, zf = op["u0"] - 0.35, op["u1"] + 0.35, op["z0"]
        depth = 1.2 if self.kind == "apartment_block" else 0.9
        self.fbox("features", S, u0, u1, -E, depth, zf - 0.16, zf - 0.005, "trim")
        rail_slot = "metal"
        if self.lod >= 3:  # far: the slab and one front panel
            slot = "wall" if self.style == "brutalist" else "metal"
            self.fbox("features", S, u0 + 0.02, u1 - 0.02, depth - 0.07, depth - 0.02, zf - 0.01, zf + 1.0, slot)
            return
        if self.lod >= 2 or self.style in ("modern", "brutalist", "glass_tower"):
            slot = "wall" if self.style == "brutalist" else "metal"
            self.fbox("features", S, u0 + 0.02, u1 - 0.02, depth - 0.07, depth - 0.02, zf - 0.01, zf + 1.0, slot)
            for a, b in ((u0 + 0.02, u0 + 0.06), (u1 - 0.06, u1 - 0.02)):
                self.fbox("features", S, a, b, -E, depth - 0.05, zf - 0.01, zf + 1.0, slot)
            return
        self.fbox("features", S, u0, u1, depth - 0.06, depth, zf + 0.95, zf + 1.0, rail_slot)
        for a, b in ((u0, u0 + 0.05), (u1 - 0.05, u1)):  # side rails sit a hair under the front rail
            self.fbox("features", S, a, b, -E, depth - 0.003, zf + 0.945, zf + 0.995, rail_slot)
        u = u0 + 0.02
        while u <= u1 - 0.02:
            self.fbox("features", S, u - 0.012, u + 0.012, depth - 0.045, depth - 0.02, zf - 0.01, zf + 0.96, rail_slot)
            u += 0.28

    def porch(self, m, S, op):
        u0, u1, z1 = op["u0"] - 0.6, op["u1"] + 0.6, op["z1"] + 0.3
        self.fbox("features", S, u0, u1, -E, 1.6, z1, z1 + 0.14, "trim")
        for a in (u0 + 0.08, u1 - 0.08):
            self.fbox("features", S, a - 0.08, a + 0.08, 1.35, 1.5, m.base, z1 + E, "trim")

    # -- the dressing of a side: plinth, bands, cornice, quoins, pilasters, timbers, buttresses --

    def dress(self, m, S, openings):
        feat = self.feat
        ph = feat["plinth"]
        ground = m.base < 0.01
        if ground and ph > 0:
            holes = [{"u0": o["u0"], "u1": o["u1"], "z0": o["z0"], "z1": o["z1"], "open": False} for o in openings
                     if o["z0"] < ph + 0.01 and o["kind"] not in ("baywin", "balcony_only")]
            if self.slab("trim", S, 0.0, ph, E, 0.05, "p", holes=holes, band=True):
                self.facts["plinth"]["runs"] += 1
        fac = self.fac.get(m.name, {}).get(S.name, {})
        if feat.get("string_courses") and self.lod < 3:
            for f in range(1, len(m.floors)):
                z = m.floor_bottom(f)
                hl = [{"u0": o["u0"] - 0.02, "u1": o["u1"] + 0.02, "z0": o["z0"], "z1": o["z1"], "open": False}
                      for o in openings if o["z0"] < z + 0.1 and o["z1"] > z - 0.1]
                self.slab("trim", S, z - 0.08, z + 0.08, E, 0.05, "t", holes=hl, band=True)
        if fac.get("ground") == "shopfront":
            head = m.floor_bottom(0) + m.floors[0] - 0.95
            self.slab("features", S, head + 0.1, head + 0.72, E, 0.1, "n", band=True)
            self.slab("trim", S, head + 0.72 - E, head + 0.88, E, 0.2, "t", band=True)
            if feat.get("awning") and self.lod < 3:
                for o in openings:
                    if o["kind"] == "shop":
                        self.awning(S, o, head)
            for o in openings:
                if o["kind"] in ("shop", "shopdoor") and self.lod < 3:
                    for uu in (o["u0"] - 0.18, o["u1"] + 0.18):
                        if 0.15 < uu < S.L - 0.15:
                            self.fbox("trim", S, uu - 0.15, uu + 0.15, -E, 0.1, ph if ground else m.base,
                                      head + 0.1 + E, "trim")
        if fac.get("ground") == "loading_dock":
            for r in self.runs(S, m.base + 0.5):
                self.fbox("features", S, r[0] + 0.3, r[1] - 0.3, -E, 2.0, m.base, m.base + 1.2, "plinth")
                tops = [o["z1"] for o in openings if o["kind"] == "dock"]
                if tops:
                    zc = max(tops) + 0.35
                    self.fbox("features", S, r[0] + 0.3, r[1] - 0.3, -E, 2.6, zc, zc + 0.15, "metal")
        moulded = self.S["ornament"].get("cornice_profile") and self.lod < 3
        eave_side = S.name in self._eave_sides(m) or (S.face and m.roof["kind"] in ("hip", "half_hip", "mansard",
                                                                                     "pyramid"))
        if m.roof["kind"] == "flat" and m.roof["parapet"] > 0:
            if feat.get("cornice") and moulded:
                self.profile_band(m, S, m.top - 0.42, CORNICE)
            elif feat.get("cornice"):
                self.slab("trim", S, m.top - 0.36, m.top - 0.2, E, 0.12, "t", band=True)
                self.slab("trim", S, m.top - 0.2 - E, m.top + 0.02, E, 0.3, "t", band=True)
        elif feat.get("cornice") and m.roof["kind"] in PITCHED and eave_side:
            if moulded:
                self.profile_band(m, S, m.top - 0.34, EAVE_CORNICE)
            else:
                self.slab("trim", S, m.top - 0.32, m.top - 0.06, E, 0.14, "t", band=True)
        if m.roof["kind"] == "flat":
            self.parapet(m, S)
        if feat.get("quoins") and self.lod < 2:
            self.quoins(m, S)
        if (feat.get("pilasters") or self.style == "art_deco") and self.lod < 3:
            self.pilasters(m, S, openings)
        if feat.get("timbers") and self.lod < 3:
            self.timbers(m, S, openings)
        if feat.get("buttresses") and self.kind == "church" and m.role != "tower":
            self.buttresses(m, S, openings)

    def profile_band(self, m, S, z0, prof):
        """A moulded band (a cornice) along each stretch of a side: its profile swept along the wall,
        mitred where it turns a corner, with brackets (Victorian) or dentils (Georgian) under it at the
        fullest detail."""
        height = max(z for _, z in prof)
        for a, b in self.runs(S, z0 + height / 2):
            ends = []
            for which, u in ((0, a), (1, b)):
                at_end = abs(u - (S.lo if which == 0 else S.hi)) < 1e-6
                kind, other = self.end_kind(S, which, z0 + height / 2) if at_end else ("junction", None)
                if kind == "cut":
                    ends.append((E / 2, CUT_MITRE))
                elif kind == "convex":
                    ends.append((E / 2, 1.0))
                elif kind == "concave" and other is not None and abs(other.top - m.top) < 0.05:
                    ends.append((E / 2, -1.0))
                elif kind == "continue":
                    ends.append((E if other is None or m.name < other.name else -E / 2, 0.0))
                elif kind == "party":
                    ends.append((0.0, 0.0))
                else:
                    ends.append((E, 0.0))
            ox, oy = S.at(0.0, 0.0)
            item = {"k": "prism", "f": {"o": [round(ox, 6), round(oy, 6), 0.0], "u": list(S.n), "n": list(S.u)},
                    "pts": _r([(q, z0 + z) for q, z in prof]), "d0": round(a - ends[0][0], 6),
                    "d1": round(b + ends[1][0], 6), "slot": "trim"}
            if ends[0][1]:
                item["m0"] = round(ends[0][1], 6)
            if ends[1][1]:
                item["m1"] = round(ends[1][1], 6)
            self.add("trim", item)
            if self.lod >= 1:
                continue
            orn = self.S["ornament"]
            proud = max(q for q, _ in prof)
            if orn.get("brackets"):
                u = a + 0.45
                while u < b - 0.4:
                    self.fbox("trim", S, u - 0.06, u + 0.06, -E, proud * 0.8, z0 - 0.28, z0 + height * 0.55, "trim")
                    u += 0.75
            if orn.get("dentils"):
                u = a + 0.25
                while u < b - 0.2:
                    self.fbox("trim", S, u - 0.04, u + 0.04, -E, proud * 0.62, z0 + height * 0.36, z0 + height * 0.52,
                              "trim")
                    u += 0.17

    def _eave_sides(self, m):
        k = m.roof["kind"]
        if k in ("hip", "half_hip", "mansard", "pyramid", "pagoda"):
            return SIDES
        if k in ("gable", "gambrel"):
            return ("front", "back") if m.roof["ridge"] == "x" else ("left", "right")
        if k == "shed":
            return ("front", "back") if m.roof["ridge"] == "x" else ("left", "right")
        return ()

    def awning(self, S, o, head):
        u0, u1 = o["u0"] - 0.05, o["u1"] + 0.05
        zt = head + 0.05
        drop, out = 0.55, 1.1
        # the awning's sloped canvas as a prism across the bay: profile in (d, z), extruded along u
        side_frame = {"o": [*S.at(u0, 0.0), 0.0], "u": list(S.n), "n": list(S.u)}
        pts = [(-E, zt), (out, zt - drop), (out, zt - drop - 0.22), (out - 0.03, zt - drop - 0.22),
               (out - 0.03, zt - drop - 0.03), (-E, zt - 0.06)]
        self.add("features", {"k": "prism", "f": side_frame, "pts": _r(pts), "d0": 0.0, "d1": round(u1 - u0, 5),
                              "slot": "awning"})

    def parapet(self, m, S):
        par = m.roof["parapet"]
        if par <= 0:
            return
        tp = min(m.t, 0.8 if self.feat.get("battlements") else 0.3)
        z0, z1 = m.top - 0.05, m.top + par
        crenel = None
        if self.feat.get("battlements"):
            mw, gap, mh = 1.3, 0.75, 1.1
            z1 = m.top + 1.0 + mh
            crenel = {"z": m.top + 1.0, "gaps": self._gaps(S.L, mw, gap)}
        elif self.feat.get("cresting") and self.lod < 3:
            mw, gap, mh = 0.45, 0.25, 0.5
            z1 = m.top + par + mh
            crenel = {"z": m.top + par, "gaps": self._gaps(S.L, mw, gap)}
        self.slab("walls", S, z0, z1, tp, 0.0, "w", crenel=crenel)
        if not crenel and self.lod < 3:
            self.slab("trim", S, z1 - E, z1 + 0.08, tp + 0.04, 0.04, "t", band=True)

    @staticmethod
    def _gaps(L, mw, gap):
        n = max(1, int(round((L - mw) / (mw + gap))))
        pitch = (L - mw) / n
        g = min(gap, pitch * 0.45)
        return [(mw + k * pitch + (pitch - mw - g) / 2 + 0.0, mw + k * pitch + (pitch - mw - g) / 2 + g) for k in range(n)
                if pitch - mw > 0.1] if pitch > mw else []

    def quoins(self, m, S):
        ph = self.feat["plinth"] if m.base < 0.01 else 0.0
        z = m.base + ph + 0.02
        course = 0
        while z + 0.3 < m.top - 0.25:
            for which in (0, 1):
                kind, _ = self.end_kind(S, which, z + 0.15)
                if kind != "convex":
                    continue
                long = 0.6 if (course + which + (S.axis == "y")) % 2 == 0 else 0.36
                ext = self.ext(S, "convex", None, E, 0.04, True)
                if which == 1:
                    a, b = S.L - long, S.L + ext
                else:
                    a, b = -ext, long
                self.fbox("trim", S, a, b, -E, 0.04, z, z + 0.28, "trim")
            z += 0.31
            course += 1

    def pilasters(self, m, S, openings):
        ph = self.feat["plinth"] if m.base < 0.01 else 0.0
        top = m.top - (0.36 if self.feat.get("cornice") else 0.05)
        cols = {}
        for o in openings:
            if o["kind"] in ("window", "strip", "balcony", "ribbon"):
                cols.setdefault((o["run"],), []).append(o)
        width = 0.5 if self.style != "brutalist" else 0.3
        proud = 0.08 if self.style != "brutalist" else 0.45
        for b in (x for x in self.facts["bays"] if x["mass"] == m.name and x["side"] == S.name):
            run = self.runs(S, m.top - 0.3)[b["run"]] if b["run"] < len(self.runs(S, m.top - 0.3)) else None
            if not run:
                continue
            a, end = run
            c = b["corner"]
            n = b["count"]
            bw = (end - a - 2 * c) / n
            for k in range(1, n):
                u = a + c + k * bw
                if any(o["u0"] - 0.02 < u < o["u1"] + 0.02 for o in openings):
                    continue
                self.fbox("trim", S, u - width / 2, u + width / 2, -E, proud, m.base + ph, top, "trim")

    def timbers(self, m, S, openings):
        t, proud = 0.2, 0.025
        ph = self.feat["plinth"] if m.base < 0.01 else 0.0
        F = S.frame()
        for f, fh in enumerate(m.floors):
            zb = m.floor_bottom(f) + (ph if f == 0 else 0.0)
            zt = m.floor_bottom(f) + fh
            hl = [{"u0": o["u0"] - 0.02, "u1": o["u1"] + 0.02, "z0": o["z0"], "z1": o["z1"], "open": False}
                  for o in openings]
            self.slab("trim", S, zt - 0.11, zt + 0.11, E, proud, "b", holes=hl, band=True)
            if f == 0:
                self.slab("trim", S, zb - E, zb + 0.18, E, proud, "b", holes=[h for h in hl if h["z0"] < zb + 0.2],
                          band=True)
            for b in (x for x in self.facts["bays"] if x["mass"] == m.name and x["side"] == S.name):
                runs = self.runs(S, m.top - 0.3)
                if b["run"] >= len(runs):
                    continue
                a, end = runs[b["run"]]
                c, n = b["corner"], b["count"]
                bw = (end - a - 2 * c) / n
                posts = [a + c + k * bw for k in range(1, n)]
                if a < 1e-6 and self.end_kind(S, 0, zb + 0.5)[0] in ("convex", "party"):
                    posts.append(a + 0.1)
                if end > S.L - 1e-6 and self.end_kind(S, 1, zb + 0.5)[0] in ("convex", "party"):
                    posts.append(end - 0.1)
                for u in posts:
                    if any(o["u0"] - 0.12 < u < o["u1"] + 0.12 and o["z0"] < zt and o["z1"] > zb for o in openings):
                        continue
                    self.fbox("trim", S, u - t / 2, u + t / 2, -E, proud, zb + 0.18 - E, zt - 0.11 + E, "timber")
                if self.lod < 2 and c >= 0.9:
                    for u0, u1 in ((a + 0.2, a + c - 0.1), (end - c + 0.1, end - 0.2)):
                        if any(o["u0"] < u1 and o["u1"] > u0 and o["z0"] < zt and o["z1"] > zb for o in openings):
                            continue
                        h = (zt - 0.11) - (zb + 0.18)
                        length = math.hypot(u1 - u0, h)
                        ang = math.degrees(math.atan2(h, u1 - u0))
                        self.tilted_box("trim", F, (u0 + u1) / 2, proud / 2 - E / 2, (zb + 0.18 + zt - 0.11) / 2,
                                        round(length, 4), round(proud + E, 4), 0.16, ang, "timber")

    def buttresses(self, m, S, openings):
        if S.name not in (("left", "right") if m.d >= m.w else ("front", "back")):
            return
        for b in (x for x in self.facts["bays"] if x["mass"] == m.name and x["side"] == S.name):
            runs = self.runs(S, m.top - 0.3)
            if b["run"] >= len(runs):
                continue
            a, end = runs[b["run"]]
            c, n = b["corner"], b["count"]
            bw = (end - a - 2 * c) / n
            for k in range(0, n + 1):
                u = a + c + k * bw if 0 < k < n else (a + 0.4 if k == 0 else end - 0.4)
                if any(o["u0"] - 0.05 < u < o["u1"] + 0.05 for o in openings):
                    continue
                low = m.base + (m.top - m.base) * 0.5
                self.fbox("features", S, u - 0.35, u + 0.35, -E, 0.75, m.base, low, "trim")
                self.fbox("features", S, u - 0.3, u + 0.3, -E, 0.42, low - E, m.top - 0.5, "trim")

    # -- stepped and neck gables at a street front --

    def _front_gable(self, m, S):
        r = m.roof
        if r["kind"] != "gable" or r["gable"] == "plain":
            return None
        if not ((r["ridge"] == "y" and S.name == "front") or (r["ridge"] == "x" and S.name == "left" and False)):
            return None
        span = m.w
        p = math.radians(r["pitch"])
        th = 0.18 / math.cos(p)
        ze = m.top

        def roof_out(s):
            return ze - 0.05 + (span / 2 - abs(s)) * math.tan(p) + th
        tops = []
        half = span / 2
        if r["gable"] == "stepped":
            n = 4 if span < 7 else 5
            a = (half - 0.55) / n
            for k in range(n):
                s_in = half - (k + 1) * a
                zt = roof_out(s_in) + 0.35
                tops.append((k * a, (k + 1) * a, zt))
                tops.append((span - (k + 1) * a, span - k * a, zt))
            apex = roof_out(0) + 0.7
            tops.append((half - 0.55, half + 0.55, apex))
        else:
            nw = min(1.3, span / 4)
            mid = nw + (half - nw) / 2
            z_sh = roof_out(nw) + 0.3
            z_out = roof_out(mid) + 0.3
            tops += [(0.0, half - mid, z_out), (span - (half - mid), span, z_out),
                     (half - mid, half - nw, z_sh), (half + nw, half + mid, z_sh)]
            apex = roof_out(0) + 1.0
            tops.append((half - nw, half + nw, apex))
        return {"tops": tops, "top": apex, "kind": r["gable"], "span": span,
                "neck": None if r["gable"] == "stepped" else min(1.3, span / 4)}

    def _attic(self, m, S, fac, gable):
        out = []
        ww = fac["window_size"][0]
        bays = [b for b in self.facts["bays"] if b["mass"] == m.name and b["side"] == S.name]
        if not bays:
            return out
        b = bays[0]
        runs = self.runs(S, m.top - 0.3)
        if not runs:
            return out
        a, end = runs[0]
        c, n = b["corner"], b["count"]
        bw = (end - a - 2 * c) / n
        z = m.top + 0.5
        row = 0
        while z + 1.3 < gable["top"] - 0.6:
            h = 1.3 if row == 0 else 1.0
            for k in range(n):
                uc = a + c + (k + 0.5) * bw
                w = min(ww, bw - 0.4) * (1.0 if row == 0 else 0.85)
                ok = all(zt >= z + h + 0.45 for ua, ub, zt in gable["tops"] if ua <= uc + w / 2 and ub >= uc - w / 2)
                if ok:
                    out.append({"kind": "attic", "window": "sash", "shape": "rect", "u0": uc - w / 2, "u1": uc + w / 2,
                                "z0": z, "z1": z + h, "floor": len(m.floors) + row, "bay": k, "run": 0, "uc": uc})
            z += 2.6
            row += 1
        return out

    def _gable_dressing(self, m, S, gable):
        """The hoist beam at the top of a canal house's gable, and scrolls in a neck gable's steps."""
        span = gable["span"]
        uc = span / 2
        if self.lod < 3:
            self.fbox("features", S, uc - 0.09, uc + 0.09, -E, 0.85, gable["top"] - 1.05, gable["top"] - 0.87, "timber")
        cap = 0.0
        if self.lod < 3:  # stone coping on every step and the neck, overhanging a little
            cap = 0.1
            for ua, ub, zt in gable["tops"]:
                self.fbox("trim", S, ua - 0.05, ub + 0.05, -m.t - 0.03, 0.05, zt - E, zt + cap, "trim")
        if gable["neck"] and self.lod < 3:  # the neck's crowning pediment, on its coping
            nw = gable["neck"]
            top = gable["top"] + cap
            self.add("trim", {"k": "prism", "f": S.frame(), "pts": _r([(uc - nw - 0.12, top - E),
                                                                     (uc + nw + 0.12, top - E),
                                                                     (uc, top + 0.6)]),
                              "d0": round(-m.t + 0.01, 5), "d1": 0.04, "slot": "trim"})
        if gable["kind"] in ("neck", "bell") and self.lod < 3:
            tops = sorted(gable["tops"], key=lambda t: t[0])
            for (ua, ub, za), (uc2, ud, zb) in zip(tops, tops[1:]):
                if abs(ub - uc2) > 1e-6:
                    continue
                low, high = (za, zb) if za < zb else (zb, za)
                R = min(0.9 if gable["kind"] == "bell" else 0.6, (high - low) * 0.8)
                if R < 0.15:
                    continue
                if za < zb:  # the right block is higher: the scroll sits on the left step against it
                    u_wall = ub
                    pts = [(u_wall + E, low - E), (u_wall - R, low - E)]
                    for k in range(1, 7):
                        a = math.pi / 2 * k / 6
                        pts.append((u_wall - R + R * math.sin(a), low + R - R * math.cos(a)))
                    pts.append((u_wall + E, low + R))
                else:
                    u_wall = ub
                    pts = [(u_wall - E, low - E), (u_wall + R, low - E)]
                    for k in range(1, 7):
                        a = math.pi / 2 * k / 6
                        pts.append((u_wall + R - R * math.sin(a), low + R - R * math.cos(a)))
                    pts.append((u_wall - E, low + R))
                self.add("trim", {"k": "prism", "f": S.frame(), "pts": _r(pts), "d0": round(-m.t + 0.01, 5),
                                  "d1": -0.001, "slot": "trim"})

    # -- curtain-wall and louvred masses --

    def curtain(self, m):
        z0 = m.base - (0.1 if m.base > 0.01 else 0.0)
        z1 = m.top
        inset = 0.15
        louvre = m.treatment == "louvre"
        core = "metal" if louvre else "glass"
        self.add("walls", {"k": "box", "c": [m.cx, m.cy, (z0 + z1) / 2], "s": [m.w - 2 * inset, m.d - 2 * inset, z1 - z0],
                           "slot": core})
        col = 0.6
        top = z1 + (0.9 if not louvre else 0.0)
        band_slot = "trim" if m.role == "podium" or louvre else "spandrel"
        for sx in (-1, 1):
            for sy in (-1, 1):
                self.add("walls", {"k": "box", "c": [m.cx + sx * (m.w / 2 - col / 2 + 0.015), m.cy + sy * (m.d / 2 - col / 2 + 0.015),
                                                     (z0 + top) / 2], "s": [col + 0.03, col + 0.03, top - z0],
                                   "slot": "trim"})
        levels = [m.floor_bottom(f) for f in range(len(m.floors) + 1)]
        bay = 3.0 if m.role == "podium" else _mid(self.S["bay"])
        glass_area = 0.0
        for name in SIDES:
            S = _Side(m, name)
            a, b = col - E, S.L - col + E
            if louvre:
                z = z0 + 0.2
                while z < z1 - 0.1:
                    self.fbox("walls", S, a, b, -(inset + E), 0.0, z, z + 0.09, "metal")
                    z += 0.42
                continue
            spans = []
            for f, zf in enumerate(levels):
                lo = max(z0, zf - (0.35 if f else 0.0))
                hi = min(top, zf + (0.75 if f < len(levels) - 1 else 0.9))
                if f == 0:
                    hi = zf + (0.6 if m.base < 0.01 else 0.75)
                if hi - lo > 0.05:
                    self.fbox("walls", S, a, b, -(inset + E), 0.0, lo, hi,
                              "plinth" if f == 0 and m.base < 0.01 else band_slot)
                    spans.append((lo, hi))
                    if f == 0 and m.base < 0.01:
                        self.facts["plinth"]["runs"] += 1
            nb = max(1, int(round((S.L - 2 * col) / bay)))
            for k in range(1, nb):
                u = col + k * (S.L - 2 * col) / nb
                self.fbox("windows", S, u - 0.035, u + 0.035, -(inset + E), -0.03, z0, z1, "frame")
            glass_h = (z1 - max(z0, m.base)) - sum(min(hi, z1) - max(lo, m.base) for lo, hi in spans if lo < z1)
            area = (S.L - 2 * col) * (z1 - m.base)
            glass_area = max(0.0, glass_h) * (S.L - 2 * col)
            self.facts["walls"].append({"mass": m.name, "side": name, "length": round(S.L, 3), "height": round(z1 - m.base, 3),
                                        "area": round(area, 3), "opening_area": round(glass_area, 3),
                                        "openings": nb * len(m.floors), "party": False, "exempt": False, "curtain": True})
            self.facts["windows"].append({"mass": m.name, "side": name, "run": 0, "floor": 0, "bay": 0, "uc": 0.0,
                                          "w": round((S.L - 2 * col) / nb, 3), "h": round(m.floors[-1] - 1.1, 3),
                                          "reveal": inset, "frame": 0.07, "sill": True, "setback": inset,
                                          "kind": "curtain"})
            self.facts["bays"].append({"mass": m.name, "side": name, "run": 0, "count": nb, "break": True,
                                       "pier": 0.07, "corner": col})
            if m.base < 0.01 and name == "front":
                uc = S.L / 2
                op = {"kind": "door", "door": "double", "shape": "rect", "u0": uc - 0.9, "u1": uc + 0.9, "z0": z0 + 0.6,
                      "z1": z0 + 3.0, "floor": 0, "bay": 0, "run": 0, "uc": uc}
                self.fbox("doors", S, uc - 1.1, uc + 1.1, -inset - E, 0.0, m.base + 0.6 - E, m.base + 3.2, "trim")
                self.door(m, S, {**op, "z0": m.base + 0.6, "z1": m.base + 3.0})
                self.fbox("doors", S, uc - 1.4, uc + 1.4, -E, 0.9, m.base, m.base + 0.6 - 0.004, "plinth")
        deck_z = z1 + (0.05 if not louvre else 0.0)
        self.add("roof", {"k": "box", "c": [m.cx, m.cy, deck_z - 0.15], "s": [m.w - 0.7, m.d - 0.7, 0.3], "slot": "roof"})
        self.facts["roofs"].append({"mass": m.name, "kind": "flat", "parapet": 0.9 if not louvre else 0.0, "eaves": 0.0,
                                    "pitch": 0.0, "thickness": 0.3})
        if m.role in ("crown",) or louvre:
            self.facts["tower_tops"][m.name] = "plant screen"
        has_above = any(o.base >= m.top - 0.01 and o is not m and o.contains(m.cx, m.cy) for o in self.masses)
        if self.kind == "office_tower" and not has_above and not louvre:
            self.facts["tower_tops"].setdefault(m.name, "parapet only")
        if has_above:
            self.facts["tower_tops"][m.name] = "setback"

    # -- roofs --

    def roof(self, m):
        k = m.roof["kind"]
        fact = {"mass": m.name, "kind": k, "pitch": m.roof["pitch"], "eaves": m.roof["eaves"],
                "parapet": m.roof["parapet"], "thickness": 0.0}
        if k == "flat":
            self.deck(m)
            fact["thickness"] = 0.3
            if self.kind == "office_tower" or m.role in ("shaft",):
                has_above = any(o.base >= m.top - 0.01 and o is not m and o.contains(m.cx, m.cy) for o in self.masses)
                self.facts["tower_tops"][m.name] = "setback" if has_above else "parapet only"
        elif k in ("gable", "shed", "gambrel"):
            fact["thickness"] = self.roof_prism(m, k)
        elif k in ("hip", "half_hip", "pyramid", "mansard", "pagoda"):
            fact["thickness"] = self.roof_stack(m, k)
        elif k == "spire":
            self.deck(m, inset_only=True)
            self.spire(m)
            fact["thickness"] = 0.2
            self.facts["tower_tops"][m.name] = "spire"
        self.facts["roofs"].append(fact)
        if k in PITCHED and self.lod < 3:
            self.chimneys(m)
            if m.roof.get("dormers"):
                self.dormers(m)
            if self.feat.get("gutters"):
                self.gutters(m)

    def deck(self, m, inset_only=False):
        par = m.roof["parapet"]
        e = m.roof["eaves"] if par <= 0 and not inset_only else 0.0
        z = m.top + 0.05 + 0.004 * self.masses.index(m)
        ext = {}
        for S in [_Side(m, name) for name in SIDES] + self.cut_faces(m):
            px, py = S.at((S.lo + S.hi) / 2, DELTA)
            if self.cover(px, py, m.top - 0.1, m):
                ext[S.name] = 0.01
            elif e > 0:
                ext[S.name] = e
            else:
                ext[S.name] = -m.t / 2
        thick = 0.3 if e <= 0 else 0.25
        zb = z - thick if e <= 0 else m.top - 0.02
        zt = z if e <= 0 else zb + thick
        poly = m.polygon(ext)
        self.add("roof", {"k": "rings", "rings": [[[x, y, round(zb, 5)] for x, y in poly],
                                                  [[x, y, round(zt, 5)] for x, y in poly]], "slot": "roof"})

    def _end_covered(self, m, along, end, z):
        """Whether a roof's end (end -1 or +1 along its ridge axis) runs into another mass there."""
        samples = []
        if along == "x":
            x = m.cx + end * (m.w / 2 + DELTA)
            for f in (-0.3, 0.0, 0.3):
                samples.append((x, m.cy + f * m.d))
        else:
            y = m.cy + end * (m.d / 2 + DELTA)
            for f in (-0.3, 0.0, 0.3):
                samples.append((m.cx + f * m.w, y))
        found = [self.cover(x, y, z, m) for x, y in samples]
        if all(found):
            return found[1] or found[0]
        return None

    def roof_prism(self, m, k):
        r = m.roof
        p = math.radians(r["pitch"])
        e = r["eaves"]
        th = 0.18
        thv = th / math.cos(p)
        ridge = r["ridge"]
        if ridge == "x":
            span, length = m.d, m.w
            fr = {"o": [m.cx, m.cy, 0.0], "u": [0.0, 1.0], "n": [1.0, 0.0]}
        else:
            span, length = m.w, m.d
            fr = {"o": [m.cx, m.cy, 0.0], "u": [1.0, 0.0], "n": [0.0, 1.0]}
        ze = m.top
        half = span / 2
        if k == "gable":
            def under(s):
                return ze - 0.05 + (half - abs(s)) * math.tan(p)
            se = half + e
            line = [(-se, under(-se)), (0.0, under(0.0)), (se, under(se))]
            end_wall = [(-half, ze - 0.05), (0.0, under(0.0) + E), (half, ze - 0.05)]
        elif k == "shed":
            def under(s):
                return ze - 0.05 + (s + half) * math.tan(p)
            se = half + e
            line = [(-se, under(-se)), (se, under(se))]
            end_wall = [(-half, ze - 0.05), (half, under(half) + E), (half, ze - 0.05)]
        else:  # gambrel: a steep lower slope and a flat upper one
            p1, p2 = math.radians(max(55.0, r["pitch"] + 25)), math.radians(min(30.0, r["pitch"]))
            a = half * 0.3
            zb = ze - 0.05 + a * math.tan(p1)
            zr = zb + (half - a) * math.tan(p2)
            line = [(-half - e, ze - 0.05 - e * math.tan(p1)), (-half + a, zb), (0.0, zr), (half - a, zb),
                    (half + e, ze - 0.05 - e * math.tan(p1))]
            end_wall = [(-half, ze - 0.05), (-half + a, zb + E), (0.0, zr + E), (half - a, zb + E), (half, ze - 0.05)]
        pts = line + [(u, z + thv) for u, z in reversed(line)]
        verge = min(e, 0.35)
        ends = {}
        front_gable = self._front_gable(m, _Side(m, "front")) if ridge == "y" else None
        for end in (-1, 1):
            other = self._end_covered(m, ridge, end, ze + 0.3)
            if end == -1 and front_gable:
                ends[end] = ("inside", -m.t / 2)
            elif other is not None:
                reach = (other.w / 2 if ridge == "x" else other.d / 2) if other.shape == "rect" else other.w / 2
                ends[end] = ("into", min(reach, half + 0.5))
            else:
                ends[end] = ("verge", verge)
        d0 = -length / 2 - ends[-1][1]
        d1 = length / 2 + ends[1][1]
        self.add("roof", {"k": "prism", "f": fr, "pts": _r(pts), "d0": round(d0, 5), "d1": round(d1, 5), "slot": "roof"})
        if self.lod < 2 and k in ("gable", "gambrel"):
            ridge_z = max(z for _, z in line) + thv
            tile = [(0.1 * math.cos(math.pi * i / 6), ridge_z - 0.05 + 0.1 * math.sin(math.pi * i / 6)) for i in range(7)]
            self.add("roof", {"k": "prism", "f": fr, "pts": _r(tile), "d0": round(d0 - 0.02, 5),
                              "d1": round(d1 + 0.02, 5), "slot": "roof"})
            for end in (-1, 1):
                if ends[end][0] != "verge":
                    continue
                board = [(u, z + E) for u, z in line] + [(u, z - 0.22) for u, z in reversed(line)]
                a, b = (d0 + 0.01, d0 + 0.05) if end == -1 else (d1 - 0.05, d1 - 0.01)
                self.add("roof", {"k": "prism", "f": fr, "pts": _r(board), "d0": round(a, 5), "d1": round(b, 5),
                                  "slot": "trim"})
        for end in (-1, 1):
            if ends[end][0] != "verge":
                continue
            if end == 1:
                self.add("roof", {"k": "prism", "f": fr, "pts": _r(end_wall), "d0": round(length / 2 - m.t, 5),
                                  "d1": round(length / 2, 5), "slot": "wall"})
            else:
                self.add("roof", {"k": "prism", "f": fr, "pts": _r(end_wall), "d0": round(-length / 2, 5),
                                  "d1": round(-length / 2 + m.t, 5), "slot": "wall"})
        if k == "shed":  # the high side's wall up to the roof
            hi_side = "back" if ridge == "x" else "right"
            S = _Side(m, hi_side)
            self.slab("walls", S, ze - 0.05, under(half) + E, m.t, 0.0, "w", cover=False)
        return round(thv, 3)

    def roof_stack(self, m, k):
        r = m.roof
        p = math.radians(r["pitch"])
        e = r["eaves"]
        ze = m.top
        if k == "pagoda":
            nxt = self._next_tier(m)
            rings = pagoda_rings(m.w, m.d, ze, e, r["pitch"], None if nxt is None else (nxt.w + 0.4, nxt.d + 0.4))
            self.add("roof", {"k": "stack", "c": [m.cx, m.cy], "rings": [[round(a, 5) for a in rg] for rg in rings],
                              "slot": "roof"})
            return 0.22
        W, D = m.w + 2 * e, m.d + 2 * e
        z0 = ze - 0.05
        z1 = z0 + 0.2
        short, long_ = min(W, D), max(W, D)
        base = m.polygon(e)
        rings = [[(x, y, z0) for x, y in base], [(x, y, z1) for x, y in base]]
        if k == "mansard":
            a = min(1.2, max(0.6, short * 0.12))
            z2 = z1 + a * math.tan(math.radians(70))
            b = (short - 2 * a) / 2 * 0.7
            z3 = z2 + b * math.tan(math.radians(15))
            rings += [m.polygon(e - a, z2), m.polygon(e - a - b, z3)]
            ridge = None
        else:
            rise = short / 2 * math.tan(p)
            ridge_len = 0.0 if k == "pyramid" else max(0.0, long_ - short if k == "hip" else long_ - short * 0.45)
            zr = z1 + rise
            if W >= D:
                ridge = ((m.cx - ridge_len / 2, m.cy, zr), (m.cx + ridge_len / 2, m.cy, zr))
                top = [(min(max(x, m.cx - ridge_len / 2), m.cx + ridge_len / 2), m.cy, zr) for x, y in base]
            else:
                ridge = ((m.cx, m.cy - ridge_len / 2, zr), (m.cx, m.cy + ridge_len / 2, zr))
                top = [(m.cx, min(max(y, m.cy - ridge_len / 2), m.cy + ridge_len / 2), zr) for x, y in base]
            rings.append(top)
        self.add("roof", {"k": "rings", "rings": [[[round(v, 5) for v in pt] for pt in ring] for ring in rings],
                          "slot": "roof"})
        if ridge and self.lod < 2:
            self.ridge_tiles(ridge, [((x, y, z1), t) for (x, y), t in zip(base, top)])
        return 0.2

    def ridge_tiles(self, ridge, hips):
        """Ridge tiles along the ridge and down every hip: a strip standing a little proud."""
        a, b = ridge
        if math.dist(a, b) > 0.05:
            self.add("roof", _line_box(a, b, 0.2, 0.16, 0.05, "roof"))
        for k, (p0, t) in enumerate(hips):
            if math.dist(p0, t) > 0.1:
                self.add("roof", _line_box(p0, t, 0.18, 0.14, 0.04 + 0.003 * k, "roof"))

    def _next_tier(self, m):
        above = [o for o in self.masses if o.role == "tier" and o.base > m.base + 0.1]
        return min(above, key=lambda o: o.base) if above else None

    def _roof_height_at(self, m, inset):
        """The outer roof surface's height a distance inset inside the outer wall line (eave sides)."""
        r = m.roof
        p = math.radians(r["pitch"] or 30)
        if r["kind"] == "gable":
            return m.top - 0.05 + inset * math.tan(p) + 0.18 / math.cos(p)
        if r["kind"] == "mansard":
            return m.top + 0.15 + (r["eaves"] + inset) * math.tan(math.radians(70))
        return m.top + 0.15 + (r["eaves"] + inset) * math.tan(p)

    def _ridge_z(self, m):
        r = m.roof
        p = math.radians(r["pitch"] or 30)
        span = m.d if r["ridge"] == "x" else m.w
        if r["kind"] in ("gable", "shed"):
            return m.top - 0.05 + span / 2 * math.tan(p) + 0.18 / math.cos(p)
        short = min(m.w, m.d) + 2 * r["eaves"]
        return m.top + 0.15 + short / 2 * math.tan(p)

    def chimneys(self, m):
        n = m.roof.get("chimneys") or 0
        if n <= 0:
            return
        r = m.roof
        top = self._ridge_z(m) + 0.9
        along_x = r["ridge"] == "x" if r["kind"] in ("gable", "shed", "gambrel") else m.w >= m.d
        L = m.w if along_x else m.d
        spots = [-1, 1] if n >= 2 else [1 if self.rng.random() < 0.5 else -1]
        spots += [0] * max(0, n - 2)
        for s in spots[:n]:
            off = s * (L / 2 - 0.9) if r["kind"] in ("gable", "gambrel") else s * max(0.0, (L - min(m.w, m.d)) / 2) * 0.9
            cx = m.cx + (off if along_x else 0.0)
            cy = m.cy + (0.0 if along_x else off)
            sx, sy = (0.62, 0.95) if along_x else (0.95, 0.62)
            zb = m.top - 0.6
            self.add("features", {"k": "box", "c": [cx, cy, (zb + top) / 2], "s": [sx, sy, top - zb], "slot": "wall"})
            self.add("features", {"k": "box", "c": [cx, cy, top + 0.07 - E], "s": [sx + 0.12, sy + 0.12, 0.14], "slot": "trim"})
            if self.lod < 2:
                self.add("features", {"k": "box", "c": [cx, cy, top - 0.3], "s": [sx + 0.08, sy + 0.08, 0.14],
                                      "slot": "wall"})
            if self.lod < 2:
                for k in (-1, 1):
                    px = cx + (k * 0.22 if not along_x else 0.0)
                    py = cy + (k * 0.22 if along_x else 0.0)
                    self.add("features", {"k": "lathe", "c": [px, py], "z0": top + 0.14 - E,
                                          "prof": [(0.11, 0.0), (0.1, 0.4), (0.12, 0.45)], "seg": 8, "slot": "roof"})

    def dormers(self, m):
        r = m.roof
        side = "front" if r["kind"] != "gable" or r["ridge"] == "x" else None
        if side is None:
            return
        S = _Side(m, side)
        wins = [w for w in self.facts["windows"] if w["mass"] == m.name and w["side"] == side
                and w["floor"] == len(m.floors) - 1]
        centres = sorted({w["uc"] for w in wins}) or [S.L / 2]
        n = min(r["dormers"], len(centres))
        if n <= 0:
            return
        step = len(centres) / n
        picks = [centres[int(step * k + step / 2)] for k in range(n)]
        p = math.radians(r["pitch"])
        set_back = 0.6
        zs = self._roof_height_at(m, set_back)
        h, w = 1.45, 1.25
        depth = (h + 0.3) / max(0.3, math.tan(p if r["kind"] != "mansard" else math.radians(70))) + 0.4
        for uc in picks:
            self.fbox("features", S, uc - w / 2, uc + w / 2, -(set_back + depth), -set_back, zs - 0.4, zs + h, "wall")
            F = S.frame(0.0, -set_back)
            gw, gh = 0.75, 0.95
            z0 = zs + 0.25
            outer = outline("rect", uc - gw / 2 - 0.08, uc + gw / 2 + 0.08, z0 - 0.08, z0 + gh + 0.08)
            inner = outline("rect", uc - gw / 2, uc + gw / 2, z0, z0 + gh)
            self.add("features", {"k": "ring", "f": F, "outer": _r(outer), "inner": _r(inner), "d0": -0.05, "d1": 0.08,
                                  "slot": "frame"})
            self.add("features", {"k": "prism", "f": F, "pts": _r(outline("rect", uc - gw / 2 - E, uc + gw / 2 + E, z0 - E,
                                                                            z0 + gh + E)),
                                  "d0": -0.05, "d1": 0.004, "slot": self._glass_slot()})
            ox, oy = S.at(uc, -set_back + 0.12)
            fr = {"o": [ox, oy, 0.0], "u": list(S.u), "n": [-S.n[0], -S.n[1]]}
            pr = math.radians(45)
            hw = w / 2 + 0.12
            zt = zs + h - 0.05

            def under(s):
                return zt + (w / 2 - abs(s)) * math.tan(pr)
            line = [(-hw, under(-hw)), (0.0, under(0.0)), (hw, under(hw))]
            pts = line + [(u, z + 0.12) for u, z in reversed(line)]
            # the dormer's own little gable roof, from just in front of its face back into the main roof
            self.add("features", {"k": "prism", "f": fr, "pts": _r(pts), "d0": 0.0, "d1": round(depth + 0.1, 4),
                                  "slot": "roof"})
            self.add("features", {"k": "prism", "f": {"o": [ox, oy, 0.0], "u": list(S.u), "n": fr["n"]},
                                  "pts": _r([(-w / 2, zt), (0.0, under(0.0) + E), (w / 2, zt)]), "d0": 0.12 - E,
                                  "d1": 0.22, "slot": "wall"})

    def gutters(self, m):
        r = m.roof
        e = r["eaves"]
        p = math.radians(r["pitch"] or 30)
        faces = self.cut_faces(m) if r["kind"] in ("hip", "half_hip", "mansard", "pyramid") else []
        for S in [_Side(m, name) for name in self._eave_sides(m)] + faces:
            name = S.name
            px, py = S.at((S.lo + S.hi) / 2, DELTA)
            if self.cover(px, py, m.top - 0.1, m):
                continue
            if r["kind"] in ("gable", "shed", "gambrel"):
                pe = math.radians(max(55.0, r["pitch"] + 25)) if r["kind"] == "gambrel" else p
                zu = m.top - 0.05 - e * math.tan(pe)
                if r["kind"] == "shed" and name in ("back", "right"):
                    continue
                a, b = -min(e, 0.35), S.L + min(e, 0.35)
            else:
                zu = m.top - 0.05
                a = (-e + 0.05) if not S.fixed[0] else S.lo + 0.15
                b = (S.L + e - 0.05) if not S.fixed[1] else S.hi - 0.15
            self.fbox("features", S, a, b, e - 0.03, e + 0.11, zu - 0.12, zu + 0.02, "metal")
            if S.face:
                continue
            for u in (S.lo + 0.35, S.hi - 0.35):
                gx, gy = S.at(u, DELTA)
                if self.cover(gx, gy, m.base + 1.0, m):
                    continue
                self.fbox("features", S, u - 0.045, u + 0.045, -E, 0.09, m.base, zu - 0.2, "metal")
                self.fbox("features", S, u - 0.045, u + 0.045, -E, e + 0.06, zu - 0.3, zu - 0.12 + E, "metal")

    def spire(self, m):
        h = float(m.roof.get("height") or (m.top - m.base))
        r = min(m.w, m.d) / 2 / math.cos(math.pi / 8) * 0.96
        z = m.top - 0.1
        seg = 8
        self.add("roof", {"k": "lathe", "c": [m.cx, m.cy], "z0": z, "seg": seg, "start": 22.5,
                          "prof": [(r, 0.0), (r * 0.9, 0.5), (0.0, h)], "slot": "roof"})
        self.finial(m.cx, m.cy, z + h - 0.3, max(0.8, h * 0.05))
        if self.lod < 3:
            self.slab_band_round(m)

    def slab_band_round(self, m):
        for name in SIDES:
            S = _Side(m, name)
            self.slab("trim", S, m.top - 0.3, m.top, E, 0.15, "t", band=True)

    def finial(self, x, y, z, h):
        """A finial: a stem with two balls and a spike (never a cross bar or a symbol)."""
        k = h / 1.6
        prof = [(0.07 * k, 0.0), (0.06 * k, 0.25 * k)]
        for zc, rb in ((0.42 * k, 0.17 * k), (0.86 * k, 0.12 * k)):
            for i in range(7):
                a = -math.pi / 2 + math.pi * i / 6
                prof.append((max(0.035 * k, rb * math.cos(a)), zc + rb * math.sin(a)))
        prof += [(0.035 * k, 1.0 * k), (0.0, h)]
        self.add("landmarks", {"k": "lathe", "c": [x, y], "z0": z, "seg": 8, "prof": prof, "slot": "metal"})

    # -- round masses: towers, shafts, mill bodies --

    def round_mass(self, m):
        r0 = m.w / 2
        r1 = r0 * m.taper
        z0, z1 = m.base, m.top
        oct_ = m.shape == "octagon"
        seg = 8 if oct_ else (24 if self.lod < 3 else 12)
        start = 22.5 if oct_ else 0.0
        self.add("walls", {"k": "lathe", "c": [m.cx, m.cy], "z0": 0.0, "seg": seg, "start": start,
                           "prof": [(r0, z0), (r1, z1)], "slot": "wall"})
        ph = self.feat["plinth"] if z0 < 0.01 else 0.0
        if ph > 0:
            rp = r0 + 0.08
            rp1 = r0 + (r1 - r0) * ph / (z1 - z0) + 0.08
            self.add("trim", {"k": "lathe", "c": [m.cx, m.cy], "z0": 0.0, "seg": seg, "start": start,
                              "prof": [(rp, 0.0), (rp1, ph)], "slot": "plinth"})
            self.facts["plinth"]["runs"] += 1

        def radius(z):
            return r0 + (r1 - r0) * (z - z0) / max(1e-6, z1 - z0)
        face = math.cos(math.pi / 8) if oct_ else 1.0
        outward = math.atan2(m.cy, m.cx) if math.hypot(m.cx, m.cy) > 1.0 else -math.pi / 2
        door = self.kind in ("lighthouse", "windmill") and m.role == "main"
        if door:
            a = -math.pi / 2
            rz = radius(z0 + 1.2) * face
            F = {"o": [m.cx + rz * math.cos(a), m.cy + rz * math.sin(a), 0.0], "u": [-math.sin(a), math.cos(a)],
                 "n": [math.cos(a), math.sin(a)]}
            self.applied(F, -0.55, 0.55, z0 + ph, z0 + ph + 2.2, "round" if self.style != "modern" else "rect", door=True)
            step = ph > 0.15
            if step:
                steps = max(1, int(math.ceil(ph / 0.18)))
                for kk in range(steps):
                    ztop = z0 + ph - kk * ph / steps - 0.004
                    self.fbox("doors", None, -0.85 - 0.01 * kk, 0.85 + 0.01 * kk, -0.25 - 0.001 * kk,
                              0.18 + 0.3 * (kk + 1), z0, ztop, "plinth", frame=F)
            self.facts["doors"].append({"mass": m.name, "side": "front", "floor": 0, "w": 1.1, "h": 2.2, "kind": "single",
                                        "step": step, "plinth": ph, "shape": "round"})
        # windows: staggered up the shaft
        height = z1 - z0
        spacing = 4.5 if self.kind == "lighthouse" else (m.floors[0] if len(m.floors) > 1 else 3.6)
        rows = max(1, int((height - 3.5) / spacing))
        angles = [outward + math.radians(d) for d in ((-60, 0, 60) if self.kind == "castle" else (0, 90, 180, 270))]
        slit = self.kind == "castle"
        for i in range(rows):
            zc = z0 + 3.5 + i * spacing
            if zc + 1.2 > z1 - 0.6:
                break
            for j, a in enumerate(angles):
                if self.kind in ("lighthouse", "windmill") and (i + j) % 2:
                    continue
                if door and abs(math.remainder(a - (-math.pi / 2), 2 * math.pi)) < 0.2 and i == 0:
                    continue
                if self.kind == "castle" and self.cover(m.cx + (r0 + 0.1) * math.cos(a), m.cy + (r0 + 0.1) * math.sin(a),
                                                        zc, m):
                    continue
                rz = radius(zc) * face
                F = {"o": [m.cx + rz * math.cos(a), m.cy + rz * math.sin(a), 0.0], "u": [-math.sin(a), math.cos(a)],
                     "n": [math.cos(a), math.sin(a)]}
                w, h = (0.35, 1.2) if slit else (0.6, 1.1)
                self.applied(F, -w / 2, w / 2, zc, zc + h, "rect" if slit else "round")
        self.facts["walls"].append({"mass": m.name, "side": "round", "length": round(2 * math.pi * r0, 3),
                                    "height": round(height, 3), "area": round(2 * math.pi * r0 * height, 3),
                                    "opening_area": 0.0, "openings": rows, "party": False, "exempt": True})
        k = m.roof["kind"]
        self.facts["roofs"].append({"mass": m.name, "kind": k, "pitch": m.roof["pitch"], "eaves": m.roof["eaves"],
                                    "parapet": m.roof["parapet"], "thickness": 0.2})
        if k == "cone":
            e = m.roof["eaves"]
            p = math.radians(m.roof["pitch"])
            rr = r1 + e
            self.add("roof", {"k": "lathe", "c": [m.cx, m.cy], "z0": z1 - 0.05, "seg": seg, "start": start,
                              "prof": [(rr, 0.0), (rr, 0.2), (0.0, 0.2 + rr * math.tan(p))], "slot": "roof"})
            self.finial(m.cx, m.cy, z1 + 0.1 + rr * math.tan(p), 1.0)
        elif k in ("dome", "onion"):
            rr = r1 * 1.08
            prof = dome_shape(rr, "onion" if k == "onion" else "round", steps=10 if self.lod < 3 else 5)
            self.add("roof", {"k": "lathe", "c": [m.cx, m.cy], "z0": z1 - 0.05, "seg": seg, "start": start,
                              "prof": [(rr, -0.25)] + prof, "slot": "roof"})
        elif k == "flat":
            if self.feat.get("battlements") or m.roof["parapet"] > 0:
                rt = r1
                hp = 1.0 if self.feat.get("battlements") else m.roof["parapet"]
                self.add("walls", {"k": "lathe", "c": [m.cx, m.cy], "z0": z1, "seg": seg, "start": start, "closed": True,
                                   "prof": [(rt - 0.65, -0.05), (rt + 0.0001, -0.05), (rt + 0.0001, hp), (rt - 0.65, hp)],
                                   "slot": "wall"})
                if self.feat.get("battlements"):
                    rc = rt - 0.3
                    n = max(6, int(2 * math.pi * rc / 2.05))
                    for i in range(n):
                        a = 2 * math.pi * (i + 0.5) / n
                        self.add("walls", {"k": "box", "c": [m.cx + rc * math.cos(a), m.cy + rc * math.sin(a),
                                                             z1 + hp + 0.55 - E],
                                           "s": [1.2, 0.6, 1.1], "rot": [0.0, 0.0, round(math.degrees(a) + 90, 4)],
                                           "slot": "wall"})

    def applied(self, F, u0, u1, z0, z1, shape, door=False):
        """A window or door on a round wall: a surround standing proud of it, the glass (or leaf)
        set into the surround, so it reads recessed though the wall is not cut."""
        if door:
            z0 += 0.03
        outer = _like_rect(outline(shape, u0, u1, z0, z1, self.arc), u0 - 0.14, u1 + 0.14,
                           z0 - (0.03 if door else 0.12), z1 + 0.14)
        inner = outline(shape, u0, u1, z0, z1, self.arc)
        part = "doors" if door else "windows"
        self.add(part, {"k": "ring", "f": F, "outer": _r(outer), "inner": _r(inner), "d0": -0.2, "d1": 0.1,
                        "slot": "trim"})
        pts = outline(shape, u0 - E, u1 + E, z0 - E, z1 + E, self.arc)
        self.add(part, {"k": "prism", "f": F, "pts": _r(pts), "d0": -0.2, "d1": 0.004,
                        "slot": "door" if door else self._glass_slot()})
        if not door:
            self.facts["windows"].append({"mass": "round", "side": "round", "run": 0, "floor": 0, "bay": 0, "uc": 0.0,
                                          "w": round(u1 - u0, 3), "h": round(z1 - z0, 3), "reveal": 0.096, "frame": 0.14,
                                          "sill": True, "setback": 0.096, "kind": "applied", "round": True})

    # -- landmarks --

    def lm_dome(self, lm):
        m = self.by[lm["on"]]
        r = lm["width"] / 2
        dh = lm["drum"]
        z = m.top + 0.05
        islamic = self.style == "islamic"
        seg = 24 if self.lod < 3 else 12
        if islamic:
            zone = dh * 0.4
            self.add("landmarks", {"k": "lathe", "c": [m.cx, m.cy], "z0": z - 0.2, "seg": 8, "start": 22.5,
                                   "prof": [(r * 1.18, 0.0), (r * 1.18, zone + 0.2)], "slot": "wall"})
            z += zone
        rd = r * 1.04
        self.add("landmarks", {"k": "lathe", "c": [m.cx, m.cy], "z0": z - 0.1, "seg": seg,
                               "prof": [(rd, 0.0), (rd, dh + 0.1)], "slot": "wall"})
        n = max(8, min(16, int(2 * math.pi * rd / 2.4)))
        if self.lod < 3:
            for i in range(n):
                a = 2 * math.pi * (i + 0.5) / n
                F = {"o": [m.cx + rd * math.cos(a), m.cy + rd * math.sin(a), 0.0], "u": [-math.sin(a), math.cos(a)],
                     "n": [math.cos(a), math.sin(a)]}
                w = min(0.8, 2 * math.pi * rd / n * 0.4)
                self.applied(F, -w / 2, w / 2, z + dh * 0.22, z + dh * 0.22 + dh * 0.58,
                             "pointed" if lm["shape"] != "round" else "round")
            self.add("landmarks", {"k": "lathe", "c": [m.cx, m.cy], "z0": z + dh - 0.05, "seg": seg, "closed": True,
                                   "prof": [(rd - 0.1, 0.0), (rd + 0.18, 0.0), (rd + 0.18, 0.22), (rd - 0.1, 0.22)],
                                   "slot": "trim"})
        prof = dome_shape(r, lm["shape"], steps=12 if self.lod < 3 else 6)
        zd = z + dh + 0.1
        self.add("landmarks", {"k": "lathe", "c": [m.cx, m.cy], "z0": zd, "seg": seg, "prof": [(r, -0.12)] + prof,
                               "slot": "dome"})
        top = zd + prof[-1][1]
        self.finial(m.cx, m.cy, top - 0.15, max(1.2, r * 0.35))

    def lm_minaret(self, lm):
        x, y = lm["at"]
        rw = lm["width"] / 2
        H = lm["height"]
        oct_ = lm["shape"] == "octagon"
        seg = 8 if oct_ else (16 if self.lod < 3 else 10)
        st = 22.5 if oct_ else 0.0
        ped = min(4.0, H * 0.12)
        self.add("landmarks", {"k": "box", "c": [x, y, ped / 2], "s": [2 * rw + 0.8, 2 * rw + 0.8, ped], "slot": "wall"})
        self.add("landmarks", {"k": "box", "c": [x, y, ped + 0.1 - E], "s": [2 * rw + 1.0, 2 * rw + 1.0, 0.2],
                               "slot": "trim"})
        cap_h = rw * (4.0 if lm.get("ottoman") else 2.2)
        shaft_top = H - cap_h - 2.4
        g = lm["galleries"]
        zs = [ped - 0.05]
        for i in range(g):
            zs.append(ped + (shaft_top - ped) * (i + 1) / g)
        r = rw
        for i in range(g):
            za, zb = zs[i], zs[i + 1]
            self.add("landmarks", {"k": "lathe", "c": [x, y], "z0": 0.0, "seg": seg, "start": st,
                                   "prof": [(r, za), (r * 0.97, zb)], "slot": "wall"})
            ro = r + 0.7
            self.add("landmarks", {"k": "lathe", "c": [x, y], "z0": zb - 0.9, "seg": seg, "start": st,
                                   "prof": [(r * 0.97 - 0.05, 0.0), (ro, 0.9), (ro, 1.05)], "slot": "trim"})
            self.add("landmarks", {"k": "lathe", "c": [x, y], "z0": zb + 0.15 - E, "seg": seg, "start": st, "closed": True,
                                   "prof": [(ro - 0.15, 0.0), (ro, 0.0), (ro, 1.0), (ro - 0.15, 1.0)], "slot": "wall"})
            r = r * 0.8
            if self.lod < 3:
                a = -math.pi / 2
                for zz in (za + 2.0, (za + zb) / 2):
                    if zz + 1.0 < zb - 1.0:
                        rf = r / 0.8 * (math.cos(math.pi / 8) if oct_ else 1.0) * 0.98
                        F = {"o": [x + rf * math.cos(a), y + rf * math.sin(a), 0.0], "u": [-math.sin(a), math.cos(a)],
                             "n": [math.cos(a), math.sin(a)]}
                        self.applied(F, -0.2, 0.2, zz, zz + 0.9, "pointed")
        ztop = zs[-1] + 1.05
        self.add("landmarks", {"k": "lathe", "c": [x, y], "z0": 0.0, "seg": seg, "start": st,
                               "prof": [(r, zs[-1] - 0.05), (r, ztop + 2.4)], "slot": "wall"})
        zc = ztop + 2.4 - 0.05
        if lm.get("ottoman"):
            self.add("landmarks", {"k": "lathe", "c": [x, y], "z0": zc, "seg": seg, "start": st,
                                   "prof": [(r + 0.15, 0.0), (r + 0.15, 0.15), (0.0, cap_h)], "slot": "dome"})
        else:
            prof = [(rr, zz * cap_h * 0.75 / (1.35 * r * 1.05)) for rr, zz in dome_shape(r * 1.05, "onion", 8 if self.lod < 3 else 4)]
            self.add("landmarks", {"k": "lathe", "c": [x, y], "z0": zc, "seg": 16 if self.lod < 3 else 8,
                                   "prof": [(r * 1.05, -0.1)] + prof, "slot": "dome"})
        self.finial(x, y, zc + cap_h * (1.0 if lm.get("ottoman") else 0.75) - 0.2, max(1.0, rw * 0.7))
        if self.lod < 3:
            a = -math.pi / 2
            F = {"o": [x, y - rw - 0.4, 0.0], "u": [1.0, 0.0], "n": [0.0, -1.0]}
            self.applied(F, -0.45, 0.45, 0.0, 2.1, "pointed", door=True)

    def lm_lantern(self, lm):
        m = self.by[lm["on"]]
        rt = m.w / 2 * m.taper
        z = m.top
        seg = 16 if self.lod < 3 else 10
        part = "landmarks"
        self.add(part, {"k": "lathe", "c": [m.cx, m.cy], "z0": z - 0.9, "seg": seg,
                        "prof": [(rt - 0.05, 0.0), (rt + 0.7, 0.85), (rt + 0.75, 1.05)], "slot": "trim"})
        zg = z + 0.15
        ro = rt + 0.68
        if self.lod < 3:
            n = 16 if self.lod < 2 else 8
            for i in range(n):
                a = 2 * math.pi * i / n
                self.add(part, {"k": "box", "c": [m.cx + ro * math.cos(a), m.cy + ro * math.sin(a), zg + 0.5],
                                "s": [0.05, 0.05, 1.0 + 2 * E], "slot": "metal"})
            self.add(part, {"k": "lathe", "c": [m.cx, m.cy], "z0": zg + 1.0, "seg": seg, "closed": True,
                            "prof": [(ro - 0.04, 0.0), (ro + 0.04, 0.0), (ro + 0.04, 0.06), (ro - 0.04, 0.06)],
                            "slot": "metal"})
        rl = max(1.0, rt * 0.72)
        self.add(part, {"k": "lathe", "c": [m.cx, m.cy], "z0": zg - 0.05, "seg": seg,
                        "prof": [(rl, 0.0), (rl, 1.0)], "slot": "wall"})
        hl = 2.3
        self.add(part, {"k": "lathe", "c": [m.cx, m.cy], "z0": zg + 0.95, "seg": seg,
                        "prof": [(rl * 0.97, 0.0), (rl * 0.97, hl)], "slot": "glass"})
        if self.lod < 3:
            n = 8
            for i in range(n):
                a = 2 * math.pi * i / n
                self.add(part, {"k": "box", "c": [m.cx + rl * 0.97 * math.cos(a), m.cy + rl * 0.97 * math.sin(a),
                                                  zg + 0.95 + hl / 2], "s": [0.08, 0.08, hl + 2 * E],
                                "rot": [0.0, 0.0, round(math.degrees(a), 4)], "slot": "metal"})
        zr = zg + 0.95 + hl - 0.05
        prof = forms.dome_profile(rl * 1.12, rl * 0.75, "round", steps=6)
        self.add(part, {"k": "lathe", "c": [m.cx, m.cy], "z0": zr, "seg": seg, "prof": [(rl * 1.12, 0.0)] +
                        [(rr, zz + 0.12) for rr, zz in prof], "slot": "dome"})
        self.add(part, {"k": "lathe", "c": [m.cx, m.cy], "z0": zr + 0.12 + rl * 0.75 - 0.05, "seg": 10,
                        "prof": [(0.12, 0.0), (0.3, 0.25), (0.12, 0.5), (0.03, 0.55), (0.02, 1.2), (0.0, 1.25)],
                        "slot": "metal"})

    def lm_sails(self, lm):
        m = self.by[lm["on"]]
        rt = m.w / 2 * m.taper
        z = m.top
        cap_r = rt * 1.1
        cap_h = rt * 0.9
        seg = 8 if m.shape == "octagon" else 16
        tilt = math.radians(lm["tilt"])
        # the shaft points forward (-Y) and a little up
        fwd = (0.0, -math.cos(tilt), math.sin(tilt))
        za = z + cap_h * 0.45
        shaft_len = cap_r + 0.9
        hub = (m.cx + fwd[0] * shaft_len, m.cy + fwd[1] * shaft_len, za + fwd[2] * shaft_len)
        # windshaft as a lathe along fwd: a matrix taking Z to fwd
        side = (1.0, 0.0, 0.0)
        up = _cross(fwd, side)
        mtx = [side[0], up[0], fwd[0], side[1], up[1], fwd[1], side[2], up[2], fwd[2]]
        self.add("roof", {"k": "lathe", "c": [m.cx, m.cy], "z0": za, "seg": 10, "m": mtx,
                          "prof": [(0.3, 0.0), (0.3, shaft_len + 0.35)], "slot": "timber"})
        span = lm["span"]
        R = span / 2
        if R > za - 1.5:
            R = za - 1.5
        p1 = (1.0, 0.0, 0.0)
        p2 = _norm(_cross(fwd, p1))
        if p2[2] < 0:
            p2 = (-p2[0], -p2[1], -p2[2])
        hub_front = (hub[0] + fwd[0] * 0.3, hub[1] + fwd[1] * 0.3, hub[2] + fwd[2] * 0.3)
        for k in range(2):
            phi = math.radians(45 + 90 * k)
            arm = tuple(math.cos(phi) * p1[i] + math.sin(phi) * p2[i] for i in range(3))
            cross = tuple(-math.sin(phi) * p1[i] + math.cos(phi) * p2[i] for i in range(3))
            self.add("sails", _mbox(hub_front, arm, fwd, cross, 0.0, 2 * R, 0.28, 0.32, "timber"))
        lattice = R * 0.22
        for k in range(4):
            phi = math.radians(45 + 90 * k)
            arm = tuple(math.cos(phi) * p1[i] + math.sin(phi) * p2[i] for i in range(3))
            cross = tuple(-math.sin(phi) * p1[i] + math.cos(phi) * p2[i] for i in range(3))
            base = (hub_front[0] + fwd[0] * 0.18, hub_front[1] + fwd[1] * 0.18, hub_front[2] + fwd[2] * 0.18)
            r0 = R * 0.2
            # the two long rails of the sail frame, off to the trailing side of the stock
            for off in (0.16, lattice):
                c = tuple(base[i] + arm[i] * (r0 + R) / 2 + cross[i] * off for i in range(3))
                self.add("sails", _mbox(c, arm, fwd, cross, 0.0, R - r0, 0.08, 0.08, "timber", centred=True))
            step = 0.55 if self.lod < 2 else 1.1
            t = r0 + 0.2
            while t < R - 0.1:
                c = tuple(base[i] + arm[i] * t + cross[i] * ((0.16 + lattice) / 2 - 0.08) for i in range(3))
                self.add("sails", _mbox(c, cross, fwd, arm, 0.0, lattice - 0.16 + 0.16 + 0.08, 0.06, 0.05, "timber",
                                        centred=True))
                t += step
            # a short brace from the stock to the frame keeps the lattice joined to the stock
            c = tuple(base[i] + arm[i] * (r0 + 0.05) + cross[i] * ((0.16 + lattice) / 2 - 0.04) for i in range(3))
            self.add("sails", _mbox(c, cross, fwd, arm, 0.0, lattice + 0.3, 0.07, 0.08, "timber", centred=True))
        self.add("roof", {"k": "lathe", "c": [m.cx, m.cy], "z0": z - 0.1, "seg": seg,
                          "start": 22.5 if m.shape == "octagon" else 0.0,
                          "prof": [(cap_r, 0.0), (cap_r, 0.35)] + [(rr, zz + 0.35) for rr, zz in
                                                                  forms.dome_profile(cap_r, cap_h, "round", steps=6)],
                          "slot": "roof"})
        self.facts["sails"] = {"span": round(2 * R, 3), "axis": round(za, 3)}

    def lm_finial(self, lm):
        m = self.by[lm["on"]]
        h = lm["height"]
        top = m.top
        if m.roof["kind"] == "pagoda":
            rings = pagoda_rings(m.w, m.d, m.top, m.roof["eaves"], m.roof["pitch"], None)
            top = rings[-1][2]
        z = top - 0.4
        prof = [(0.25, 0.0), (0.18, 0.4)]
        n = 7 if self.lod < 3 else 3
        for i in range(n):
            zz = 0.4 + (h - 0.9) * i / n
            prof += [(0.18, zz), (0.32, zz + 0.05), (0.32, zz + 0.12), (0.18, zz + 0.17)]
        prof += [(0.08, h - 0.5), (0.22, h - 0.35), (0.08, h - 0.2), (0.0, h)]
        self.add("landmarks", {"k": "lathe", "c": [m.cx, m.cy], "z0": z, "seg": 8, "prof": prof, "slot": "metal"})

    # -- sizes --

    def _sizes(self):
        ground = [m for m in self.masses if m.base < 0.01] or self.masses
        x0 = min(m.cx - m.w / 2 for m in ground)
        x1 = max(m.cx + m.w / 2 for m in ground)
        y0 = min(m.cy - m.d / 2 for m in ground)
        y1 = max(m.cy + m.d / 2 for m in ground)
        self.facts["footprint"] = [round(x1 - x0, 4), round(y1 - y0, 4)]
        self.facts["wall_top"] = round(max(m.top for m in self.masses), 4)


def dome_shape(r, shape, steps=12):
    """(radius, z) points of a dome from its rim up: "round" a half sphere, "pointed" a two-centred
    pointed dome (convex sides rising to a point, as in Cairo), "onion" swelling past the rim first."""
    out = []
    if shape == "pointed":
        R = 1.6 * r
        top = math.acos((R - r) / R)
        for k in range(steps + 1):
            a = top * k / steps
            out.append((max(0.0, (r - R) + R * math.cos(a)), R * math.sin(a)))
    elif shape == "onion":
        for k in range(steps + 1):
            t = k / steps
            swell = 1.0 + 0.22 * math.sin(math.pi * min(1.0, t * 1.5))
            rr = r * swell * math.cos(t * math.pi / 2) ** 1.4
            out.append((rr, 1.35 * r * (1 - math.cos(t * math.pi / 2) ** 0.8) if t < 1 else 1.35 * r))
    else:
        for k in range(steps + 1):
            a = math.pi / 2 * k / steps
            out.append((r * math.cos(a), r * math.sin(a)))
    out[-1] = (0.0, out[-1][1])
    return out


# a classical cornice and a smaller eaves cornice: (outward, up) in metres, from the wall
CORNICE = [(-E, 0.0), (0.06, 0.0), (0.06, 0.06), (0.1, 0.08), (0.13, 0.12), (0.15, 0.17), (0.19, 0.21), (0.24, 0.24),
           (0.3, 0.25), (0.3, 0.36), (0.36, 0.38), (0.36, 0.44), (-E, 0.44)]
EAVE_CORNICE = [(-E, 0.0), (0.04, 0.0), (0.04, 0.05), (0.08, 0.08), (0.12, 0.14), (0.17, 0.17), (0.2, 0.18),
                (0.2, 0.26), (-E, 0.26)]


def _offset_convex(pts, dists):
    """A convex polygon of (u, d) points with each edge (point i to i + 1) moved outward by dists[i]."""
    n = len(pts)
    area = sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))
    sign = 1.0 if area > 0 else -1.0
    lines = []
    for i in range(n):
        (ax, ay), (bx, by) = pts[i], pts[(i + 1) % n]
        L = math.hypot(bx - ax, by - ay) or 1.0
        dx, dy = (bx - ax) / L, (by - ay) / L
        nx, ny = (dy * sign, -dx * sign)
        k = dists[i]
        lines.append(((ax + nx * k, ay + ny * k), (dx, dy)))
    out = []
    for i in range(n):
        (p1, d1), (p2, d2) = lines[i - 1], lines[i]
        den = d1[0] * d2[1] - d1[1] * d2[0]
        if abs(den) < 1e-9:
            out.append(p2)
            continue
        t = ((p2[0] - p1[0]) * d2[1] - (p2[1] - p1[1]) * d2[0]) / den
        out.append((p1[0] + d1[0] * t, p1[1] + d1[1] * t))
    return out


def _r(pts):
    return [[round(float(a), 5), round(float(b), 5)] for a, b in pts]


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _norm(a):
    n = math.sqrt(sum(v * v for v in a)) or 1.0
    return tuple(v / n for v in a)


def _line_box(p, q, w, h, over, slot):
    """A strip of w x h along the line p to q (run on by `over` past q), centred on the line: half of
    it sinks into the roof, half stands proud (a ridge or hip tile)."""
    d = _norm(tuple(q[i] - p[i] for i in range(3)))
    side = _norm(_cross(d, (0.0, 0.0, 1.0)))
    if side == (0.0, 0.0, 0.0) or abs(sum(v * v for v in side) - 1) > 1e-6:
        side = (1.0, 0.0, 0.0)
    up = _cross(side, d)
    length = math.dist(p, q) + over + 0.02
    c = tuple(p[i] + d[i] * (length / 2 - 0.02) for i in range(3))
    return _mbox(c, d, side, up, 0.0, length, w, h, slot, centred=True)


def _mbox(origin, ax, ay, az, start, length, sy, sz, slot, centred=False):
    """A box whose local x runs along ax from origin (start..start+length), or centred on origin."""
    if centred:
        c = origin
    else:
        mid = start + length / 2
        c = tuple(origin[i] + ax[i] * mid for i in range(3))
    m = [ax[0], ay[0], az[0], ax[1], ay[1], az[1], ax[2], ay[2], az[2]]
    return {"k": "box", "c": [round(v, 6) for v in c], "s": [round(length, 5), sy, sz], "m": [round(v, 7) for v in m],
            "slot": slot}


# --- the layout, within the triangle limit ------------------------------------------------

def _meshes(parts):
    return {name: geo.geometry(items) for name, items in parts.items()}


@lru_cache(maxsize=32)
def _built(sheet_json, detail):
    sheet = json.loads(sheet_json)
    limit = TRIANGLES * (0.99 if detail not in ("background", "far") else 0.3)
    for step in range(0, 10):
        lay = Layout(sheet, detail, step).run()
        meshes = _meshes(lay.parts)
        tris = {n: m.triangles() for n, m in meshes.items()}
        if sum(tris.values()) <= limit or step == 9:
            break
    lo = [math.inf] * 3
    hi = [-math.inf] * 3
    for mesh in meshes.values():
        b = geo.bounds(mesh)
        if b:
            lo = [min(lo[i], b[0][i]) for i in range(3)]
            hi = [max(hi[i], b[1][i]) for i in range(3)]
    lay.facts["triangles"] = tris
    lay.facts["size"] = [round(hi[0] - lo[0], 4), round(hi[1] - lo[1], 4), round(hi[2] - lo[2], 4)]
    lay.facts["min_z"] = round(lo[2], 5)
    return lay.parts, lay.facts


def layout(sheet, detail="full"):
    """({part: [pieces]}, facts) for a clean sheet, at a detail level that keeps it within the limit."""
    parts, facts = _built(json.dumps(sheet, sort_keys=True), detail)
    return json.loads(json.dumps(parts)), json.loads(json.dumps(facts))


# --- the scripts of one Blender run -------------------------------------------------------

PART = '''"""The building's {name}, built from its layout (modelgen\\\\tools\\\\building.py) by bpy_lib.building."""
import json

from bpy_lib import building as b

ITEMS = json.loads(r"""{items}""")


def build():
    return b.part("{name}", ITEMS)
'''

ASSEMBLY = '''"""The building's parts are built in place; this writes what they are for the checks."""
import json
import os

from bpy_lib import building as b
from bpy_lib import helpers as h

FACTS = json.loads(r"""{facts}""")


def assemble(parts):
    for name, obj in parts.items():  # the parts are built touching and set into each other on purpose
        for other in parts:
            if other != name:
                h.attach(obj, other)
    b.write_report(os.path.dirname(os.path.abspath(__file__)), FACTS)
'''

MATERIALS_CODE = '''"""The building's materials: one per surface kind, from its sheet."""
from bpy_lib import building_materials as bm

SURFACES = {mats}


def apply(parts):
    bm.apply(parts, SURFACES)
'''


def scripts(sheet, detail="full"):
    parts, facts = layout(sheet, detail)
    code = {}
    for name, items in parts.items():
        code[f"parts/{name}.py"] = PART.format(name=name, items=json.dumps(items, separators=(",", ":")))
    code["assembly.py"] = ASSEMBLY.format(facts=json.dumps(facts, separators=(",", ":")))
    mats = dict(sheet["materials"])
    mats["_style"] = sheet["style"]
    code["materials.py"] = MATERIALS_CODE.format(mats=json.dumps(mats, indent=1))
    return code


def plan_entries(sheet):
    parts, facts = layout(sheet, "full")
    about = {"walls": "the walls, built cell by cell round their openings, with parapets and gables",
             "windows": "every window: frame, glazing bars, dark glass set back in its reveal, sill",
             "doors": "the doors in their frames, with steps where the plinth is high",
             "roof": "the roofs, one per wing, meeting in valleys",
             "trim": "plinth, string courses, cornice, quoins, pilasters and timbers",
             "features": "chimneys, dormers, balconies, gutters, awnings and signs",
             "landmarks": "domes, minarets, lanterns, spires and finials",
             "sails": "the windmill's sails"}
    return [{"name": n, "description": about.get(n, f"the building's {n}"), "triangles": facts["triangles"].get(n, 0)}
            for n in sorted(parts)]


def size(sheet):
    _, facts = layout(sheet, "full")
    w, d, h = facts["size"]
    return (w, d, h)


# --- words --------------------------------------------------------------------------------

def _colour_word(hexcol, material):
    r, g, b = (int(hexcol[i:i + 2], 16) for i in (1, 3, 5))
    light = (r + g + b) / 3
    if material == "brick":
        return "dark-brick" if light < 70 else ("red-brick" if r > g * 1.3 else "yellow-brick")
    if material == "glass":
        return "glass"
    if light > 210:
        return f"white {material}"
    if light < 80:
        return f"dark {material}"
    return material.replace("_", " ")


def describe(sheet):
    T = types()[sheet["type"]]
    S = styles()[sheet["style"]]
    main = sheet["masses"][0]
    wall = sheet["materials"]["wall"]
    n = main["storeys"]
    plan = ""
    rects = [m for m in sheet["masses"] if m["shape"] == "rect" and m["role"] in ("main", "wing")]
    if len(rects) == 2:
        plan = " on an L plan" if abs(rects[1]["at"][0]) > 0.5 else " on a T plan"
    elif len(rects) == 3:
        plan = " on a U plan"
    elif len(rects) == 4:
        plan = " round a courtyard"
    storeys = "" if sheet["type"] in ("lighthouse", "windmill", "church", "mosque", "pagoda") else \
        f", {NUMBER_WORDS.get(n, str(n))} store{'y' if n == 1 else 'ys'}"
    if sheet["type"] == "pagoda":
        storeys = f", {NUMBER_WORDS.get(len(sheet['masses']), str(len(sheet['masses'])))} tiers"
    label = S["label"]
    noun = T["label"]
    if noun.split()[-1] in label.lower() or (noun in ("house", "townhouse") and "house" in label.lower()):
        noun = ""
    what = " ".join(x for x in (_colour_word(wall["color"], wall["material"]), label, noun) if x)
    article = "an" if what[0] in "aeiouAEIOU" else "a"
    return f"{article} {what}{plan}{storeys}"


def schema():
    """What the designer is shown: every field with its units, ranges and choices."""
    return {
        "type": f"one of: {', '.join(types())}",
        "style": f"one of: {', '.join(f'{k} ({v['label']})' for k, v in styles().items())}",
        "seed": "a whole number; a different seed gives a different design of the same sheet",
        "width / depth / storeys / plan": "shortcuts when you give no masses: metres, a count, and the plan shape "
                                          "(rect, L, T, U, courtyard)",
        "cut_corners": "shortcut for the main mass's cut_corners (a corner shop's street corner: front_right)",
        "masses": "list of the building's wings, the main one first: {name, role (main, wing, tower, podium, shaft, "
                  "crown, tier, keep), shape (rect, octagon, circle), at [x, y] m (footprint centre; front faces -Y), "
                  "size [width, depth] m, base m (0 on the ground; masses on a roof start where the one under them "
                  "stops), storeys, ground_height m, storey_height m, wall_thickness m, treatment (walls, curtain, "
                  "louvre), taper (round masses: top radius over base), roof {kind: " + ", ".join(ROOFS) +
                  "; pitch degrees, eaves m, ridge x|y, parapet m (flat roofs, 0.3 to 1.1), gable (plain, stepped, "
                  "neck, bell: a street gable), dormers, chimneys, height (a spire's)}, cut_corners (list of front_left, "
                  "front_right, back_left, back_right, or {corner: metres across, 1 to 3}: the corner cut at 45 degrees "
                  "with its own wall; a gable roof over a cut corner becomes a hip)}. Wings that touch share no wall; "
                  "their roofs meet in valleys. L, T, U and courtyard plans are two to four rectangles.",
        "facades": "{mass: {side (front, back, left, right): {ground (" + ", ".join(GROUNDS) + "), bays, window (one "
                   "kind, or a list bottom floor up: " + ", ".join(WINDOWS) + "), window_size [w, h] m, door (" +
                   ", ".join(DOORS) + "), door_bay (0 is the left bay seen from outside, -1 the right), party_wall "
                   "(true for a wall against a neighbour: no openings), balconies (list of floors, 1 is the first "
                   "floor above the ground), shutters, strips (Art Deco: one tall opening per bay), bay_windows (list of "
                   "{bays: a bay or [first, last] (auto by default), floors: [first, last], shape: canted|square, "
                   "depth 0.6 to 0.9 m}; true for the style's own; a Victorian front has one by default)}}}",
        "features": "{" + ", ".join(FEATURES) + "}: true or false; plinth is its height in metres (0.15 to 1.5)",
        "landmarks": "list of {kind: dome (on a mass; width m, shape round|pointed|onion, drum m), minaret (at [x, y] "
                     "m; width m, height m, galleries, shape octagon|circle, ottoman true for the tall pencil kind), "
                     "lantern (on a lighthouse's shaft), sails (on a windmill's body; span m, tilt degrees), finial (on "
                     "a mass; height m)}. A church's tower is a mass with role tower, its spire that mass's roof.",
        "materials": "{" + ", ".join(SURFACES) + "}: each {material: " + ", ".join(MATERIALS) + "; color #rrggbb} or "
                     "just a colour. Glass is always dark and opaque.",
        "details": "{wall_thickness m, reveal m (how deep windows sit, 0.1 to 0.6), frame m (0.05 to 0.08), sill m "
                   "(sill height above the floor)}",
        "lit_windows": "true lights about a quarter of the windows (for a night scene)",
    }


def kinds():
    return {"types": {k: v["label"] for k, v in types().items()},
            "styles": {k: v["label"] for k, v in styles().items()},
            "roofs": list(ROOFS), "grounds": list(GROUNDS), "windows": list(WINDOWS), "features": list(FEATURES),
            "landmarks": list(LANDMARKS)}


# --- the checks ---------------------------------------------------------------------------

def _gate(ok, good, bad):
    return {"pass": bool(ok), "detail": good if ok else bad}


def checks(sheet, measure, report):
    """The plan's building checks, from what the assembly reported and Blender measured."""
    if not report or "walls" not in report:
        return {"building_report": {"pass": False, "detail": "the assembly wrote no path_report.json"}}
    T = types()[sheet["type"]]
    out, warnings = {}, []
    walls = report["walls"]
    # 1 every wall over 3 m has openings
    blank = [f"{w['mass']} {w['side']} ({w['length']:.1f} m)" for w in walls
             if w["length"] > 3.0 and w["openings"] == 0 and not w["party"] and not w["exempt"]]
    out["openings_on_walls"] = _gate(not blank, "every wall over 3 m has its windows or doors",
                                     "blank walls: " + ", ".join(blank[:6]))
    # 2 window share
    share = T.get("window_share")
    if share:
        lo, hi = share
        if any(w.get("curtain") for w in walls):
            lo, hi = 0.4, 0.9
        bad = []
        for w in walls:
            if w["party"] or w["exempt"] or w["length"] < 5.0 or w["area"] < 9.0:
                continue
            s = w["opening_area"] / w["area"] if w["area"] else 0.0
            if not lo - 0.02 <= s <= hi + 0.02:
                bad.append(f"{w['mass']} {w['side']} {s:.0%}")
        out["window_share"] = _gate(not bad, f"window share of each wall within {lo:.0%} to {hi:.0%}",
                                    f"window share outside {lo:.0%} to {hi:.0%}: " + ", ".join(bad[:6]))
    # 3 every window has a reveal, a frame and a sill, glass set back
    wins = report.get("windows") or []
    bad = [f"{w['mass']} {w['side']} floor {w['floor']}" for w in wins
           if w["reveal"] < 0.08 - 1e-6 or w["frame"] <= 0 or w["setback"] <= 0.02
           or (not w["sill"] and w["kind"] in ("sash", "casement", "rect", "round", "pointed", "segmental", "lattice"))
           and w["floor"] >= 0 and w["kind"] not in ("attic",)]
    out["window_build"] = _gate(not bad and wins, f"all {len(wins)} windows sit in reveals of 8 cm or more, framed, "
                                "with sills, glass set back", ("no windows" if not wins else
                                                               "windows without reveal, frame or sill: " + ", ".join(bad[:6])))
    # 4 windows line up floor over floor; piers wide enough
    cols = {}
    for w in wins:
        if w.get("round") or w["kind"] in ("curtain", "attic") or w["bay"] < 0:
            continue
        cols.setdefault((w["mass"], w["side"], w["run"], w["bay"]), []).append(w["uc"])
    off = [f"{k[0]} {k[1]} bay {k[3]}" for k, v in cols.items() if max(v) - min(v) > 0.02]
    piers = [f"{b['mass']} {b['side']} ({b['pier']:.2f} m)" for b in report.get("bays") or []
             if b["pier"] < 0.4 - 1e-6 and b["pier"] > 0.1]
    corners = [f"{b['mass']} {b['side']} ({b['corner']:.2f} m)" for b in report.get("bays") or [] if b["corner"] < 0.6 - 1e-6]
    out["windows_aligned"] = _gate(not off and not piers and not corners,
                                   "windows line up floor over floor; piers 0.4 m and corners 0.6 m or more",
                                   "; ".join(x for x in ("out of line: " + ", ".join(off[:4]) if off else "",
                                                         "narrow piers: " + ", ".join(piers[:4]) if piers else "",
                                                         "narrow corners: " + ", ".join(corners[:4]) if corners else "")
                                             if x))
    # 5 a door on the ground floor at the front
    doors = [d for d in report.get("doors") or [] if d["floor"] == 0]
    front = [d for d in doors if d["side"] == "front"]
    portal = sheet["type"] in ("church", "mosque", "castle")
    hi = 5.0 if portal else (4.0 if sheet["type"] in ("barn", "warehouse") else 2.45)
    ok_doors = [d for d in front if 2.0 - 1e-6 <= d["h"] <= hi + 1e-6]
    no_step = [d for d in front if d["plinth"] > 0.15 and not d["step"] and d["kind"] not in ("garage", "dock")]
    out["front_door"] = _gate(ok_doors and not no_step, f"a front door {ok_doors[0]['h']:.2f} m high" if ok_doors else "",
                              "no front door 2.0 to %.1f m high on the ground floor" % hi if not ok_doors else
                              "a front door above a high plinth has no step")
    # 6 the plinth
    pl = report.get("plinth") or {}
    out["plinth"] = _gate(pl.get("height", 0) >= 0.15 and pl.get("runs", 0) > 0,
                          f"a {pl.get('height', 0):.2f} m plinth round the building", "no plinth")
    # 7 pitched roofs
    S = style_of(sheet["style"], sheet["type"])
    roofs = report.get("roofs") or []
    bad = []
    for r in roofs:
        if r["kind"] in PITCHED:
            if r["eaves"] < 0.2 - 1e-6:
                bad.append(f"{r['mass']} eaves {r['eaves']:.2f} m")
            if r["thickness"] < 0.1:
                bad.append(f"{r['mass']} roof edge {r['thickness']:.2f} m thick")
    if any(r["kind"] in PITCHED for r in roofs):
        out["pitched_roof"] = _gate(not bad, "pitched roofs overhang 0.2 m or more and show their thickness",
                                    "; ".join(bad))
    # 8 flat roofs
    flat = [r for r in roofs if r["kind"] == "flat"]
    if flat:
        bad = [f"{r['mass']} parapet {r['parapet']:.2f} m" for r in flat
               if r["parapet"] > 0 and not 0.3 - 1e-6 <= r["parapet"] <= 1.1 + 1e-6]
        tops = report.get("tower_tops") or {}
        if sheet["type"] == "office_tower":
            if not any(v in ("plant screen", "setback", "spire") for v in tops.values()):
                bad.append("the tower has no crown, plant screen or setback")
        out["flat_roof"] = _gate(not bad, "flat roofs have parapets of 0.3 to 1.1 m" +
                                 ("; the tower has its crown" if sheet["type"] == "office_tower" else ""), "; ".join(bad))
    # 9 long rows of bays are broken
    bad = [f"{b['mass']} {b['side']} ({b['count']} bays)" for b in report.get("bays") or [] if b["count"] > 8 and not b["break"]]
    out["bay_breaks"] = _gate(not bad, "no run of more than 8 identical bays", "unbroken rows: " + ", ".join(bad))
    # 10 brick courses and material scale
    mats = sheet["materials"]
    course = 0.075
    out["material_scale"] = _gate(True, f"brick courses {course * 1000:.0f} mm; every pattern in metres on unscaled "
                                  "parts, the same scale on every face", "")
    # 11 must-haves
    need = _must_list(sheet)
    have = set(report.get("landmarks") or []) | set(report.get("features") or [])
    tops = report.get("tower_tops") or {}
    if any(v == "spire" for v in tops.values()):
        have.add("spire")
    for r in sheet["masses"]:
        if r["role"] == "tower":
            have.add("bell_tower")
        if r["shape"] == "circle" and sheet["type"] == "castle":
            have.add("corner_towers")
        if r["role"] == "tier":
            have.add("tiers")
        if r["role"] in ("crown",) or tops:
            have.add("crown")
    missing = [n for n in need if n not in have]
    out["must_haves"] = _gate(not missing, "it has what a %s must: %s" % (T["label"], ", ".join(need) or "nothing more"),
                              "missing: " + ", ".join(missing))
    # 12 size and triangles
    want = report.get("size")
    bbox = ((measure or {}).get("bbox") or {}).get("size")
    if want and bbox:
        diff = [abs(a - b) / max(b, 1e-6) for a, b in zip(bbox, want)]
        out["matches_sheet"] = _gate(max(diff) <= 0.02, "the model is the sheet's size within 2 %",
                                     f"model {bbox[0]:.2f} x {bbox[1]:.2f} x {bbox[2]:.2f} m, sheet "
                                     f"{want[0]:.2f} x {want[1]:.2f} x {want[2]:.2f} m")
    tris = sum(int(p.get("triangles") or 0) for p in (measure or {}).get("parts") or []) or \
        sum((report.get("triangles") or {}).values())
    out["triangles"] = _gate(tris <= TRIANGLES, f"{tris} triangles, within {TRIANGLES}",
                             f"{tris} triangles, over the {TRIANGLES} limit")
    built = report.get("built") or {}
    leaky = [n for n, b in built.items() if b.get("open_edges")]
    if leaky:
        warnings.append("parts whose pieces share edges after welding: " + ", ".join(leaky))
    if report.get("simplified"):
        warnings.append(f"detail cut to stay within {TRIANGLES} triangles on: " + ", ".join(report["simplified"]))
    elif report.get("lod"):
        warnings.append(f"detail cut (step {report['lod']}) to stay within {TRIANGLES} triangles")
    out["warnings"] = warnings
    return out


def _must_list(sheet):
    kind = sheet["type"]
    need = {"church": ["bell_tower", "buttresses"], "mosque": ["dome", "minaret"], "castle": ["battlements", "corner_towers"],
            "lighthouse": ["lantern"], "windmill": ["sails"], "pagoda": ["tiers", "finial"], "office_tower": ["crown"],
            "shop": ["sign_board"], "apartment_block": ["balconies"]}.get(kind, [])
    return need
