"""The creature path's rules (OBJECTS_PLAN.md, Stage 4): a dragon, a monster, a mummy, a robot dog, a
statue of a beast, built whole from a sheet.

A sheet names a body plan (two legs, four legs, serpent, blob, wings on top), the proportions as
shares of the creature's size, the head (shape, snout, jaw, eyes, horns, ears, crest), the tail, the
spines, a finish and colours. `clean` checks it against the ranges below and fills it from the
type's preset. `layout` turns it into a bone graph (every bone with its thickness at each joint) and
the shapes made round it, all in plain Python, so the same graph gives the skeleton, the skin and
its weights in Blender (bpy_lib/creature.py). Axes: the creature faces -Y, its left side is +X, the
floor is Z = 0.

Human-shaped creatures (a goblin, a dwarf, a troll...) are the people path's species
(tools/character.py), not this path's.
"""

import hashlib
import json
import math
import random
import re

from ..paths import SheetError
from . import creature_forms as cf

PLANS = ("biped", "quadruped", "serpent", "blob")
PLAN_WORDS = {"biped": "two legs", "quadruped": "four legs", "serpent": "serpent", "blob": "blob"}
FINISHES = ("skin", "scales", "fur", "plush", "hard", "bone", "wrapped", "stone", "bronze")
FINISH_WORDS = {"skin": "smooth skin", "scales": "scaled skin", "fur": "a shaggy coat: tufts along the neck, back, "
                "cheeks, forearms and tail, fur drawn on the skin", "plush": "soft plush, a toy", "hard":
                "hard plates with bevels and panel lines, each tied to one bone (a robot, a golem, a toy)",
                "bone": "bare bones (a skeleton)", "wrapped": "wrapped in bandages (a mummy)",
                "stone": "a stone statue on a plinth, no skeleton", "bronze": "a bronze statue on a plinth, no skeleton"}
STATUE = ("stone", "bronze")
RIGID = ("hard", "bone")
HEADS = ("beast", "reptile", "bird", "round", "insect", "skull")
WINGS = ("none", "bat", "feather", "insect")
HORNS = ("straight", "curved", "swept", "ram")
EARS = ("none", "pointed", "round", "fin")
CRESTS = ("none", "spikes", "frill")
TIPS = ("none", "spade", "club", "fin", "spikes")
SPINE_SHAPES = ("cone", "plate", "fin")
STANCES = ("plantigrade", "digitigrade")
STYLES = ("realistic", "stylised")
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")

# the size each plan is measured by, metres: [least, usual, most]
SIZE = {"biped": ("standing height", (0.25, 1.9, 9.0)), "quadruped": ("shoulder height", (0.15, 1.2, 7.0)),
        "serpent": ("length nose to tail", (0.4, 6.0, 40.0)), "blob": ("height", (0.15, 1.0, 5.0))}
# the proportions, as shares: [least, usual, most]
MEASURES = {
    "biped": {"head": ((0.08, 0.135, 0.3), "head height, share of the standing height (a person 0.13)"),
              "neck": ((0.015, 0.045, 0.14), "neck length, share of the height"),
              "torso": ((0.22, 0.3, 0.42), "hips to shoulders, share of the height"),
              "arms": ((0.0, 0.42, 0.6), "shoulder to fingertip, share of the height; 0 for no arms (a wyvern)"),
              "tail": ((0.0, 0.0, 1.6), "tail length, share of the height"),
              "girth": ((0.12, 0.2, 0.42), "shoulder width, share of the height (a person 0.22)"),
              "limb": ((0.022, 0.042, 0.1), "thigh radius, share of the height (a person 0.045)"),
              "hunch": ((0.0, 0.0, 70.0), "forward lean of the body in degrees (a theropod 55)")},
    "quadruped": {"body_length": ((0.8, 1.45, 2.6), "chest to rump, share of the shoulder height"),
                  "neck": ((0.08, 0.45, 1.3), "neck length, share of the body length"),
                  "head": ((0.18, 0.38, 0.75), "head length with its snout, share of the body length"),
                  "tail": ((0.0, 0.9, 2.6), "tail length, share of the body length"),
                  "girth": ((0.3, 0.5, 0.8), "chest depth, share of the shoulder height"),
                  "limb": ((0.04, 0.085, 0.2), "upper leg radius, share of the shoulder height"),
                  "neck_angle": ((5.0, 40.0, 80.0), "how steeply the neck rises, degrees")},
    "serpent": {"girth": ((0.015, 0.045, 0.14), "body thickness, share of the length"),
                "head": ((0.025, 0.06, 0.14), "head length, share of the length"),
                "coil": ((0.0, 0.5, 1.0), "how strongly the body lies in an S on the ground"),
                "rise": ((0.0, 0.12, 0.35), "share of the length raised off the ground at the front")},
    "blob": {"width": ((0.6, 1.1, 1.9), "width, share of the height"),
             "tentacles": ((0, 0, 8), "tentacles or legs round the base"),
             "reach": ((0.3, 0.9, 1.6), "tentacle length, share of the height")},
}
# the head: snout length as a share of the cranium's length, eyes as a share of its radius
HEAD_SHAPES = {"beast": {"snout": 0.85, "eyes": 0.17, "teeth": True}, "reptile": {"snout": 1.25, "eyes": 0.19, "teeth": True},
               "bird": {"snout": 0.0, "eyes": 0.24, "beak": True}, "round": {"snout": 0.12, "eyes": 0.22},
               "insect": {"snout": 0.0, "eyes": 0.5, "mandibles": True}, "skull": {"snout": 0.1, "eyes": 0.26}}
WING_SPAN = (1.0, 2.6, 4.0)  # tip to tip, share of the body length (four legs) or the height (two legs)

# a type sets the plan and its usual looks; the sheet's own fields then win
PRESETS = {
    "dragon": {"plan": "quadruped", "wings": {"kind": "bat", "span": 3.0}, "finish": "scales", "size": 2.0,
               "head": {"shape": "reptile", "horns": {"count": 2, "kind": "swept", "length": 1.1}, "ears": "none",
                        "crest": "spikes", "jaw_open": 8},
               "tail_tip": "spade", "claws": True, "spines": {"count": 16, "size": 0.09, "shape": "cone", "tail": True},
               "measures": {"body_length": 1.55, "neck": 0.5, "head": 0.38, "tail": 1.4, "girth": 0.62, "limb": 0.13,
                            "neck_angle": 42},
               "colours": {"main": "#5d2a24", "belly": "#c79f62", "accent": "#e6dbc0", "eyes": "#f2b01e",
                           "membrane": "#7d3a2e"}},
    "drake": {"plan": "quadruped", "finish": "scales", "size": 1.4,
              "head": {"shape": "reptile", "horns": {"count": 2, "kind": "swept", "length": 0.8}},
              "claws": True, "spines": {"count": 12, "size": 0.07, "tail": True},
              "measures": {"body_length": 1.6, "neck": 0.45, "tail": 1.5, "girth": 0.55, "limb": 0.1},
              "colours": {"main": "#3e5a2c", "belly": "#b8a56a", "accent": "#d9cfb4", "eyes": "#e0a020"}},
    "wyvern": {"plan": "biped", "stance": "digitigrade", "wings": {"kind": "bat", "span": 2.8}, "finish": "scales",
               "size": 2.4, "head": {"shape": "reptile", "horns": {"count": 2, "kind": "swept", "length": 0.9}},
               "claws": True, "tail_tip": "spade", "spines": {"count": 10, "size": 0.05, "tail": True},
               "measures": {"arms": 0.0, "tail": 1.2, "hunch": 50, "neck": 0.11, "head": 0.13, "girth": 0.24,
                            "limb": 0.05},
               "colours": {"main": "#4b5560", "belly": "#a8a08a", "accent": "#e6dbc0", "eyes": "#d84a1e",
                           "membrane": "#5a6470"}},
    "sea_serpent": {"plan": "serpent", "finish": "scales", "size": 12.0,
                    "head": {"shape": "reptile", "crest": "frill", "horns": {"count": 2, "kind": "swept", "length": 0.6}},
                    "spines": {"count": 22, "size": 0.012, "shape": "fin", "tail": True}, "tail_tip": "fin",
                    "colours": {"main": "#21505a", "belly": "#a9c2a6", "accent": "#7fb0a8", "eyes": "#f0d040"}},
    "serpent": {"plan": "serpent", "finish": "scales", "size": 5.0, "head": {"shape": "reptile"},
                "colours": {"main": "#3b4a26", "belly": "#c9b77a", "accent": "#d9cfb4", "eyes": "#e0b020"}},
    "werewolf": {"plan": "biped", "stance": "digitigrade", "finish": "fur", "size": 2.2,
                 "head": {"shape": "beast", "ears": "pointed", "jaw_open": 6}, "claws": True,
                 "measures": {"tail": 0.4, "hunch": 18, "girth": 0.27, "limb": 0.05, "arms": 0.5, "head": 0.13,
                              "neck": 0.075},
                 "colours": {"main": "#4e4338", "belly": "#7a6c5c", "accent": "#d8d0c0", "eyes": "#f0c020"}},
    "minotaur": {"plan": "biped", "finish": "skin", "size": 2.5,
                 "head": {"shape": "beast", "ears": "round", "horns": {"count": 2, "kind": "curved", "length": 1.3}},
                 "measures": {"tail": 0.3, "girth": 0.29, "limb": 0.055, "head": 0.13, "neck": 0.05},
                 "colours": {"main": "#4a3022", "belly": "#6b4a36", "accent": "#e6dbc0", "eyes": "#2a1a10"}},
    "demon": {"plan": "biped", "stance": "digitigrade", "finish": "skin", "size": 2.3, "wings": {"kind": "bat", "span": 2.4},
              "head": {"shape": "round", "snout": 0.25, "horns": {"count": 2, "kind": "ram", "length": 1.2},
                       "ears": "pointed"},
              "tail_tip": "spade", "claws": True, "measures": {"tail": 0.9, "girth": 0.25, "limb": 0.048, "hunch": 10},
              "colours": {"main": "#7a1f1a", "belly": "#5a1612", "accent": "#1a1412", "eyes": "#ffcc33",
                          "membrane": "#4a1410"}},
    "golem": {"plan": "biped", "finish": "hard", "size": 3.0, "head": {"shape": "round", "snout": 0.0},
              "measures": {"girth": 0.34, "limb": 0.08, "arms": 0.5, "head": 0.11, "neck": 0.02, "torso": 0.33},
              "colours": {"main": "#77736a", "belly": "#5f5b54", "accent": "#3fb0d0", "eyes": "#5ad1ff"}},
    "mummy": {"plan": "biped", "finish": "wrapped", "size": 1.75, "head": {"shape": "round", "snout": 0.05},
              "measures": {"girth": 0.19, "limb": 0.037},
              "colours": {"main": "#c9b994", "belly": "#b5a47e", "accent": "#6b5a40", "eyes": "#2a2016"}},
    "skeleton": {"plan": "biped", "finish": "bone", "size": 1.8, "head": {"shape": "skull"},
                 "measures": {"girth": 0.2, "limb": 0.042},
                 "colours": {"main": "#e3dac6", "belly": "#cfc4ad", "accent": "#8a7f6a", "eyes": "#000000"}},
    "slime": {"plan": "blob", "finish": "skin", "size": 0.8, "head": {"shape": "round", "eyes": {"count": 2, "size": 0.12}},
              "colours": {"main": "#5fbf4a", "belly": "#8fdc70", "accent": "#2a6a20", "eyes": "#101010"}},
    "kraken": {"plan": "blob", "finish": "skin", "size": 2.5, "measures": {"tentacles": 8, "reach": 1.3, "width": 1.0},
               "head": {"shape": "round", "eyes": {"count": 2, "size": 0.09}},
               "colours": {"main": "#7a2c3e", "belly": "#c98a8a", "accent": "#e0c0b0", "eyes": "#f0c020"}},
    "griffin": {"plan": "quadruped", "finish": "skin", "size": 1.4, "wings": {"kind": "feather", "span": 3.0},
                "head": {"shape": "bird", "ears": "pointed"}, "claws": True,
                "measures": {"body_length": 1.4, "neck": 0.35, "head": 0.3, "tail": 0.8, "girth": 0.55, "limb": 0.085,
                             "neck_angle": 55},
                "colours": {"main": "#b38a4e", "belly": "#e8dcc0", "accent": "#e0b030", "eyes": "#e8a010",
                            "membrane": "#f0e8d8"}},
    "beast": {"plan": "quadruped", "finish": "skin", "size": 1.3,
              "head": {"shape": "beast", "horns": {"count": 2, "kind": "straight", "length": 0.7}, "ears": "pointed",
                       "jaw_open": 10},
              "claws": True, "spines": {"count": 8, "size": 0.08}, "measures": {"girth": 0.62, "limb": 0.11, "tail": 0.6},
              "colours": {"main": "#3a3340", "belly": "#5a5260", "accent": "#d8d0c0", "eyes": "#ff5a20"}},
    "theropod": {"plan": "biped", "stance": "digitigrade", "finish": "scales", "size": 3.0,
                 "head": {"shape": "reptile", "jaw_open": 10}, "claws": True,
                 "measures": {"arms": 0.18, "tail": 1.4, "hunch": 62, "head": 0.16, "neck": 0.1, "girth": 0.26,
                              "limb": 0.06},
                 "colours": {"main": "#5a6a3a", "belly": "#c8b88a", "accent": "#e6dbc0", "eyes": "#e0a020"}},
    "robot_dog": {"plan": "quadruped", "finish": "hard", "size": 0.55, "head": {"shape": "beast", "snout": 0.5},
                  "measures": {"body_length": 1.3, "neck": 0.25, "head": 0.32, "tail": 0.25, "girth": 0.45, "limb": 0.07},
                  "colours": {"main": "#d8dadc", "belly": "#2a2c30", "accent": "#ffb020", "eyes": "#5ad1ff"}},
    "robot": {"plan": "biped", "finish": "hard", "size": 1.6, "head": {"shape": "round", "snout": 0.0},
              "measures": {"girth": 0.26, "limb": 0.05, "head": 0.15},
              "colours": {"main": "#c8ccd0", "belly": "#3a3e44", "accent": "#ff7a20", "eyes": "#5ad1ff"}},
    "toy": {"plan": "biped", "finish": "plush", "style": "stylised", "size": 0.4, "head": {"shape": "round", "ears": "round"},
            "measures": {"girth": 0.3, "limb": 0.07, "head": 0.26, "arms": 0.36},
            "colours": {"main": "#a8764a", "belly": "#e8d0b0", "accent": "#3a2a20", "eyes": "#101010"}},
    "monster": {"plan": "biped", "finish": "skin", "size": 2.4, "head": {"shape": "beast", "snout": 0.4, "jaw_open": 12,
                                                                        "horns": {"count": 2, "kind": "curved"}},
                "claws": True, "measures": {"girth": 0.3, "limb": 0.06, "arms": 0.52, "hunch": 15, "tail": 0.3},
                "colours": {"main": "#4a5a3a", "belly": "#7a7a5a", "accent": "#e0d8c0", "eyes": "#ffcc20"}},
}
TYPES = tuple(PRESETS)


class CreatureError(SheetError):
    """A creature sheet that cannot be built; the message names the field."""


# --- small vector maths (plain Python) ----------------------------------------------------------

def add(a, b):
    return [a[0] + b[0], a[1] + b[1], a[2] + b[2]]


def sub(a, b):
    return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]


def mul(a, k):
    return [a[0] * k, a[1] * k, a[2] * k]


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def length(a):
    return math.sqrt(dot(a, a))


def norm(a):
    n = length(a)
    return [a[0] / n, a[1] / n, a[2] / n] if n > 1e-12 else [0.0, 0.0, 1.0]


def lerp(a, b, t):
    return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t]


def turn(v, axis, deg):
    """v turned about axis (through the origin) by deg degrees."""
    k = norm(axis)
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return add(add(mul(v, c), mul(cross(k, v), s)), mul(k, dot(k, v) * (1 - c)))


def mirror(p):
    return [-p[0], p[1], p[2]]


def _r(v, n=4):
    return round(float(v), n)


def _pt(p):
    return [_r(p[0]), _r(p[1]), _r(p[2])]


# --- the sheet ----------------------------------------------------------------------------------

def _seed(raw):
    if raw.get("seed") is not None:
        try:
            return int(raw["seed"])
        except (TypeError, ValueError):
            raise CreatureError("creature.seed must be a whole number")
    text = json.dumps(raw, sort_keys=True, default=str)
    return int(hashlib.sha1(text.encode()).hexdigest()[:8], 16)


def _number(value, field, rg, assumed=None, default=None, rng=None):
    lo, mid, hi = rg
    if value is None:
        v = default if default is not None else mid
        if rng is not None and default is None and hi > lo:  # another creature of the type: inside the range
            v = mid + (rng.random() - 0.5) * 0.16 * (hi - lo)
        v = min(hi, max(lo, v))
        return v
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise CreatureError(f"{field} must be a number from {lo:g} to {hi:g}")
    if not math.isfinite(v):
        raise CreatureError(f"{field} must be a number from {lo:g} to {hi:g}")
    if v < lo or v > hi:
        if assumed is not None:
            assumed.append(f"{field} {v:g} brought inside its range ({lo:g} to {hi:g})")
        v = min(hi, max(lo, v))
    return v


def _choice(value, field, choices, default):
    if value in (None, ""):
        return default
    v = str(value).strip().lower().replace(" ", "_").replace("-", "_")
    if v not in choices:
        raise CreatureError(f"{field} must be one of {', '.join(choices)}, not {value!r}")
    return v


def _colour(value, field, default):
    if value in (None, ""):
        return default
    v = str(value).strip()
    if not HEX.match(v):
        raise CreatureError(f"{field} must be a colour #rrggbb, not {value!r}")
    return v.lower()


def _merge(base, over):
    out = dict(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def type_of(text):
    """The preset a request in words names, or None ("a fire dragon" -> dragon)."""
    t = str(text or "").lower()
    words = [("sea_serpent", r"sea ?(serpent|monster|dragon)s?|leviathans?"), ("wyvern", r"wyverns?"),
             ("griffin", r"gr[iy]ff?[io]ns?|gryphons?|hippogriffs?"), ("drake", r"drakes?|wyrms?|salamanders?"),
             ("dragon", r"dragons?"), ("werewolf", r"werewol(f|ves)|wolf ?m[ae]n|lycans?"),
             ("minotaur", r"minotaurs?"), ("demon", r"demons?|devils?|imps?|fiends?|gargoyles?"),
             ("golem", r"golems?"), ("mummy", r"mumm(y|ies)"), ("skeleton", r"skeletons?|liches?"),
             ("slime", r"slimes?|blobs?|oozes?|jell(y|ies)"), ("kraken", r"krakens?|octopus monsters?|tentacle"),
             ("robot_dog", r"robot(ic)? (dogs?|cats?|horses?|animals?)|mech(anical)? (dogs?|animals?)"),
             ("robot", r"robots?|mechs?|droids?"), ("toy", r"toys?|plush\w*|teddy|dolls?|mascots?"),
             ("theropod", r"raptors?|theropods?|dinosaur[- ]like|lizard ?m[ae]n"),
             ("serpent", r"serpents?|nagas?|basilisks?|giant snakes?"),
             ("beast", r"beasts?|hellhounds?|chimeras?|manticores?|behemoths?")]
    for name, rx in words:
        if re.search(rf"\b({rx})\b", t):
            return name
    if re.search(r"\b(monsters?|creatures?|aliens?|yetis?|cyclops)\b", t):
        return "monster"
    return None


def clean(raw):
    """A creature sheet checked and filled in: (sheet, assumed). Raises CreatureError naming the field."""
    if not isinstance(raw, dict):
        raise CreatureError('the creature sheet must be an object: {"type": "dragon", ...}')
    assumed = []
    kind = raw.get("type")
    kind = _choice(kind, "creature.type", TYPES, None) if kind not in (None, "") else None
    if kind is None and raw.get("plan") in (None, ""):
        kind = "monster"
        assumed.append("type: monster (neither a type nor a plan was given)")
    base = PRESETS.get(kind, {})
    src = _merge(base, {k: v for k, v in raw.items() if v is not None})
    rng = random.Random(_seed(raw))
    out = {"type": kind or "custom", "name": str(raw.get("name") or kind or "creature").strip()[:60]}
    out["plan"] = _choice(src.get("plan"), "creature.plan", PLANS, "biped")
    out["finish"] = _choice(src.get("finish"), "creature.finish", FINISHES, "skin")
    out["style"] = _choice(src.get("style"), "creature.style", STYLES, "realistic")
    out["stance"] = _choice(src.get("stance"), "creature.stance", STANCES, "plantigrade")
    what, rg = SIZE[out["plan"]]
    out["size"] = round(_number(src.get("size"), f"creature.size ({what}, m)", rg, assumed), 4)
    if src.get("size") is None:
        assumed.append(f"size: {out['size']:g} m {what}")
    m_in = src.get("measures") or {}
    if not isinstance(m_in, dict):
        raise CreatureError("creature.measures must be an object of shares, {name: number}")
    unknown = sorted(set(m_in) - set(MEASURES[out["plan"]]))
    if unknown:
        raise CreatureError(f"creature.measures: {', '.join(unknown)} is not a measure of a {out['plan']} "
                            f"(it has {', '.join(MEASURES[out['plan']])})")
    out["measures"] = {}
    for k, (r3, _) in MEASURES[out["plan"]].items():
        given = (raw.get("measures") or {}).get(k)
        preset = (base.get("measures") or {}).get(k)
        v = _number(given if given is not None else preset, f"creature.measures.{k}", r3, assumed,
                    rng=None if preset is not None else rng)
        out["measures"][k] = round(v) if k == "tentacles" else _r(v)
    if out["plan"] == "biped":  # the legs are what is left: never shorter than 0.3 nor longer than 0.56
        mm = out["measures"]
        rest = mm["head"] + mm["neck"] + mm["torso"]
        if rest > 0.7 or rest < 0.44:
            k = (0.7 if rest > 0.7 else 0.44) / rest
            for f in ("head", "neck", "torso"):
                mm[f] = _r(mm[f] * k)
            assumed.append("head, neck and torso scaled together so the legs are 0.3 to 0.56 of the height")
    # the head
    h_in = src.get("head") or {}
    if not isinstance(h_in, dict):
        raise CreatureError("creature.head must be an object {shape, snout, jaw_open, eyes, horns, ears, crest}")
    default_shape = "skull" if out["finish"] == "bone" else ("round" if out["plan"] == "blob" else "beast")
    shape = _choice(h_in.get("shape"), "creature.head.shape", HEADS, default_shape)
    hs = HEAD_SHAPES[shape]
    head = {"shape": shape,
            "snout": _r(_number(h_in.get("snout"), "creature.head.snout", (0.0, hs["snout"], 1.8), assumed,
                                default=hs["snout"])),
            "jaw_open": _r(_number(h_in.get("jaw_open"), "creature.head.jaw_open", (0.0, 0.0, 35.0), assumed, default=0.0)),
            "ears": _choice(h_in.get("ears"), "creature.head.ears", EARS, "none"),
            "crest": _choice(h_in.get("crest"), "creature.head.crest", CRESTS, "none"),
            "teeth": bool(h_in.get("teeth", hs.get("teeth", False))) and out["finish"] not in ("plush", "hard")}
    e_in = h_in.get("eyes") or {}
    if not isinstance(e_in, dict):
        raise CreatureError("creature.head.eyes must be {count, size, glow}")
    count = int(_number(e_in.get("count"), "creature.head.eyes.count", (1, 2, 8), assumed, default=2))
    if count > 1 and count % 2:
        count += 1
        assumed.append(f"eyes: {count} (eyes come in pairs, or one alone)")
    head["eyes"] = {"count": count, "size": _r(_number(e_in.get("size"), "creature.head.eyes.size",
                                                        (0.05, hs["eyes"], 0.6), assumed, default=hs["eyes"])),
                    "glow": bool(e_in.get("glow", out["finish"] in ("hard", "bone")))}
    o_in = h_in.get("horns") or {}
    if not isinstance(o_in, dict):
        raise CreatureError("creature.head.horns must be {count, kind, length}")
    n = int(_number(o_in.get("count"), "creature.head.horns.count", (0, 0, 6), assumed, default=0))
    if n > 1 and n % 2:
        n += 1
    head["horns"] = {"count": n, "kind": _choice(o_in.get("kind"), "creature.head.horns.kind", HORNS, "curved"),
                     "length": _r(_number(o_in.get("length"), "creature.head.horns.length", (0.2, 1.0, 2.5), assumed,
                                          default=1.0))}
    out["head"] = head
    # wings, tail, spines, claws
    w_in = src.get("wings") or {}
    if isinstance(w_in, str):
        w_in = {"kind": w_in}
    if not isinstance(w_in, dict):
        raise CreatureError("creature.wings must be {kind, span, fingers} or a kind")
    wk = _choice(w_in.get("kind"), "creature.wings.kind", WINGS, "none")
    if wk != "none" and out["plan"] in ("serpent", "blob"):
        assumed.append(f"wings left off: a {out['plan']} has none")
        wk = "none"
    out["wings"] = {"kind": wk, "span": _r(_number(w_in.get("span"), "creature.wings.span", WING_SPAN, assumed,
                                                    default=WING_SPAN[1])),
                    "fingers": int(_number(w_in.get("fingers"), "creature.wings.fingers", (3, 4, 5), assumed, default=4))}
    out["tail_tip"] = _choice(src.get("tail_tip"), "creature.tail_tip", TIPS, "none")
    s_in = src.get("spines") or {}
    if not isinstance(s_in, dict):
        raise CreatureError("creature.spines must be {count, size, shape, tail}")
    out["spines"] = {"count": int(_number(s_in.get("count"), "creature.spines.count", (0, 0, 40), assumed, default=0)),
                     "size": _r(_number(s_in.get("size"), "creature.spines.size", (0.005, 0.06, 0.3), assumed, default=0.06)),
                     "shape": _choice(s_in.get("shape"), "creature.spines.shape", SPINE_SHAPES, "cone"),
                     "tail": bool(s_in.get("tail", False))}
    out["claws"] = bool(src.get("claws", False)) and out["finish"] not in ("plush",)
    c_in = src.get("colours") or {}
    if not isinstance(c_in, dict):
        raise CreatureError("creature.colours must be {main, belly, accent, eyes, membrane}")
    main = _colour(c_in.get("main"), "creature.colours.main", "#6a6a5a")
    out["colours"] = {"main": main, "belly": _colour(c_in.get("belly"), "creature.colours.belly", main),
                      "accent": _colour(c_in.get("accent"), "creature.colours.accent", "#e6dbc0"),
                      "eyes": _colour(c_in.get("eyes"), "creature.colours.eyes", "#e0b020"),
                      "membrane": _colour(c_in.get("membrane"), "creature.colours.membrane", main)}
    if out["finish"] == "stone" and not c_in.get("main"):
        out["colours"] = {**out["colours"], "main": "#8f8a80", "belly": "#8f8a80", "membrane": "#8f8a80",
                          "accent": "#8f8a80"}
    if out["finish"] == "bronze" and not c_in.get("main"):
        out["colours"] = {**out["colours"], "main": "#8a5a2a", "belly": "#8a5a2a", "membrane": "#8a5a2a",
                          "accent": "#8a5a2a"}
    out["clips"] = [] if out["finish"] in STATUE else (["Idle", "Walk"] + (["Fly"] if wk != "none" else []))
    out["seed"] = _seed(raw)
    return out, assumed


# --- the bone graph and the shapes round it -----------------------------------------------------

class Graph:
    """Bones and shapes in metres as they are made; scaled once at the end."""

    def __init__(self, sheet, detail):
        self.s = sheet
        self.detail = detail
        self.bones = []
        self.by = {}
        self.prims = []
        self.dorsal = []       # (point, up offset, bone): where spines stand along the back and tail
        self.feet = []         # (bone, tip point, forward direction, radius): where claws grow
        self.facts = {}

    def bone(self, name, head, tail, parent, r0, r1, role, side=None, group=None, flat=1.0, deform=True):
        b = {"name": name, "head": list(head), "tail": list(tail), "parent": parent, "r0": float(r0), "r1": float(r1),
             "role": role, "side": side, "group": group, "flat": float(flat), "deform": deform}
        self.bones.append(b)
        self.by[name] = b
        return b

    def chain(self, names, part="body", round_ends=(True, True), flat=None, start=None, start_r=None):
        """A smooth tube through the chain's joints, its radius at each joint the bones'."""
        bs = [self.by[n] for n in names]
        pts = [list(start) if start is not None else bs[0]["head"]] + [b["tail"] for b in bs]
        r = [start_r if start_r is not None else bs[0]["r0"]] + [b["r1"] for b in bs]
        fl = [flat if flat is not None else bs[0]["flat"]] + [flat if flat is not None else b["flat"] for b in bs]
        self.prims.append({"kind": "tube", "part": part, "pts": pts, "r": r, "flat": fl, "bone": names[-1],
                           "bones": names, "round_ends": list(round_ends)})

    def tube(self, pts, r, part, bone, flat=1.0, round_ends=(True, True), up=None):
        fl = flat if isinstance(flat, list) else [flat] * len(pts)
        p = {"kind": "tube", "part": part, "pts": [list(q) for q in pts], "r": list(r), "flat": fl, "bone": bone,
             "round_ends": list(round_ends)}
        if up is not None:
            p["up"] = list(up)
        self.prims.append(p)

    def cone(self, base, tip, r, part, bone, flat=1.0, bend=None, segs=5, up=None, ring=6):
        """A horn, a claw, a tooth or a spine: from base (radius r) to a point, bent towards `bend`. Its root
        is sunk into what it grows from, so it never floats once the skin is smoothed."""
        root = sub(base, mul(norm(sub(tip, base)), r * 1.6))
        pts, rs = [root], [r]
        for i in range(segs + 1):
            t = i / segs
            p = lerp(base, tip, t)
            if bend is not None:
                p = add(p, mul(bend, math.sin(math.pi * t) * 0.5 * t))
            pts.append(p)
            rs.append(max(r * 0.04, r * (1 - t) ** 1.1))
        self.tube(pts, rs, part, bone, flat=flat, round_ends=(False, False), up=up)
        self.prims[-1]["ring"] = ring

    def loft(self, rings, part, bone):
        """One surface through rings of points (every ring the same count): a designed form, not a tube."""
        self.prims.append({"kind": "loft", "part": part, "rings": [[list(p) for p in r] for r in rings], "bone": bone})

    def cut(self, at, r):
        """A hollow cut out of the finished skin: an eye socket, a nostril."""
        self.prims.append({"kind": "cut", "part": "body", "at": list(at), "r": float(r), "bone": None})

    def sphere(self, at, r, part, bone, ring=None):
        p = {"kind": "sphere", "part": part, "at": list(at), "r": float(r), "bone": bone}
        if ring:
            p["ring"] = ring
        self.prims.append(p)

    def result(self, scale):
        def sc(p):
            return _pt(mul(p, scale))
        bones = [{**b, "head": sc(b["head"]), "tail": sc(b["tail"]), "r0": _r(b["r0"] * scale, 5),
                  "r1": _r(b["r1"] * scale, 5)} for b in self.bones]
        prims = []
        for p in self.prims:
            q = dict(p)
            if "pts" in q:
                q["pts"] = [sc(x) for x in q["pts"]]
                q["r"] = [_r(v * scale, 5) for v in q["r"]]
            if "at" in q:
                q["at"] = sc(q["at"])
                q["r"] = _r(q["r"] * scale, 5)
            if "grid" in q:
                q["grid"] = [[sc(x) for x in row] for row in q["grid"]]
                q["thickness"] = _r(q["thickness"] * scale, 5)
            if "rings" in q:
                q["rings"] = [[sc(x) for x in row] for row in q["rings"]]
            prims.append(q)
        return bones, prims


def _head(g, base, F, U, rc, bone_parent, side_scale=1.0):
    """The head: cranium, snout, jaw, eyes, ears, horns, crest, teeth. base: where the neck meets
    the head; F: the way the face points; U: the head's up; rc: the cranium's radius."""
    s, h = g.s, g.s["head"]
    shape = h["shape"]
    S = norm(cross(F, U))   # the head's left (+X when it faces -Y)
    if S[0] < 0:
        S = mul(S, -1)
    stylised = s["style"] == "stylised"
    if shape in cf.HEADS and g.s["finish"] not in RIGID:
        made = cf.designed_head(g, base, F, U, rc, bone_parent, add, mul, norm, cross)
        _head_extras(g, made["at"](0.24, 0, 0.32), F, U, S, rc * 0.92, h)
        return g.by["head"]
    C = add(add(base, mul(F, rc * 0.35)), mul(U, rc * 0.55))
    sl = h["snout"] * 2 * rc * (0.7 if stylised else 1.0)
    back = add(C, mul(F, -rc * 0.95))
    front = add(C, mul(F, rc * 0.8))
    top = add(C, mul(U, rc))
    hb = g.bone("head", base, add(C, mul(U, rc * 0.9)), bone_parent, rc * 0.5, rc * 0.5, "head")
    flat_up = 1.12 if shape in ("round", "skull") else 0.92
    if g.s["finish"] not in RIGID:
        g.tube([back, add(C, mul(F, -rc * 0.45)), C, add(C, mul(F, rc * 0.45)), front],
               [rc * 0.45, rc * 0.88, rc, rc * 0.92, rc * 0.62], "body", "head", flat=flat_up, up=U)
    tip = add(add(C, mul(F, rc * 0.7 + sl)), mul(U, -rc * 0.28))
    jaw_tip = tip
    if sl > 0.05 * rc and g.s["finish"] not in RIGID:
        tip_r = {"reptile": 0.42, "beast": 0.5, "skull": 0.35}.get(shape, 0.5) * rc
        mid = add(lerp(add(C, mul(F, rc * 0.3)), tip, 0.5), mul(U, rc * 0.05))
        g.tube([add(add(C, mul(F, rc * 0.2)), mul(U, -rc * 0.1)), mid, tip],
               [rc * 0.72, (rc * 0.72 + tip_r) / 2, tip_r], "body", "head", flat=0.72, up=U)
    # the jaw, on its own bone, open by jaw_open
    hinge = add(add(C, mul(F, -rc * 0.25)), mul(U, -rc * 0.45))
    reach = max(rc * 0.9, rc * 0.55 + sl * 0.92)
    jdir = turn(F, S, -h["jaw_open"])
    jaw_end = add(hinge, mul(jdir, reach))
    jaw_end = add(jaw_end, mul(U, -rc * 0.05))
    g.bone("jaw", hinge, jaw_end, "head", rc * 0.35, rc * 0.2, "jaw")
    if g.s["finish"] not in RIGID and shape not in ("bird", "insect"):
        jaw_flat = 0.55 if sl > 0.3 * rc else 0.8
        g.tube([add(hinge, mul(jdir, -rc * 0.1)), lerp(hinge, jaw_end, 0.55), jaw_end],
               [rc * 0.5, rc * 0.42, rc * 0.24 if sl > 0.3 * rc else rc * 0.35], "body", "jaw", flat=jaw_flat, up=U)
        jaw_tip = jaw_end
    if g.s["finish"] in RIGID:
        _rigid_head(g, C, F, U, S, rc, sl, hinge, jaw_end)
    # eyes
    e = h["eyes"]
    er = rc * e["size"] * (1.5 if stylised else 1.0)
    n = e["count"]
    lateral = 0.62 if shape in ("reptile", "bird") else 0.42
    spots = []
    if n == 1:
        spots = [norm(add(mul(F, 1.0), mul(U, 0.25)))]
    else:
        for k in range(n // 2):
            up_k = 0.28 - 0.32 * k
            spots += [norm(add(add(mul(F, 0.78 - 0.1 * k), mul(S, lateral + 0.1 * k)), mul(U, up_k)))]
            spots += [norm(add(add(mul(F, 0.78 - 0.1 * k), mul(S, -(lateral + 0.1 * k))), mul(U, up_k)))]
    eye_c = add(C, mul(F, rc * 0.1)) if shape != "insect" else C
    for d in spots:
        at = add(eye_c, mul(d, rc * (0.86 if shape != "insect" else 0.7)))
        g.sphere(at, er, "eyes", "head")
    # beak or mandibles
    if shape == "bird":
        bt = add(add(C, mul(F, rc * 1.9)), mul(U, -rc * 0.35))
        g.cone(add(C, mul(F, rc * 0.55)), bt, rc * 0.48, "horns", "head", flat=1.25, bend=mul(U, -rc * 0.6), up=U)
    if shape == "insect":
        for sg in (1, -1):
            b0 = add(add(C, mul(F, rc * 0.7)), add(mul(S, sg * rc * 0.35), mul(U, -rc * 0.35)))
            g.cone(b0, add(add(b0, mul(F, rc * 0.9)), mul(S, -sg * rc * 0.25)), rc * 0.16, "horns", "jaw",
                   bend=mul(S, -sg * rc * 0.5))
    _head_extras(g, C, F, U, S, rc, h)
    if h["teeth"] and sl > 0.3 * rc and g.detail == "full" and g.s["finish"] not in RIGID:
        start = add(C, mul(F, rc * 0.45))
        for k in range(6):
            t = (k + 0.5) / 6
            p = lerp(start, tip, t)
            r_here = rc * (0.72 + (0.42 - 0.72) * t)
            for sg in (1, -1):   # rooted well inside the snout, the point showing below its lip
                root = add(add(p, mul(S, sg * r_here * 0.55)), mul(U, -r_here * 0.2))
                drop = r_here * 0.72 * 0.75 + rc * (0.2 if k in (1, 4) else 0.11)
                g.cone(root, add(root, mul(U, -drop)), rc * 0.05, "teeth", "head", segs=2)
    g.facts["head_centre"] = _pt(C)
    g.facts["head_radius"] = rc
    g.facts["snout_tip"] = _pt(tip)
    g.facts["crown"] = _pt(top)
    return hb


def _head_extras(g, C, F, U, S, rc, h):
    """What grows on a head: ears, horns, a crest. C: the skull's centre, rc its radius."""
    # ears
    if h["ears"] != "none" and g.s["finish"] not in ("bone",):
        for sg in (1, -1):
            base_e = add(add(C, mul(S, sg * rc * 0.72)), add(mul(U, rc * 0.55), mul(F, -rc * 0.2)))
            if h["ears"] == "pointed":
                out_d = norm(add(add(mul(S, sg * 0.55), mul(U, 0.85)), mul(F, -0.25)))
                g.cone(base_e, add(base_e, mul(out_d, rc * 0.95)), rc * 0.3, "body", "head", flat=0.4, up=F, segs=4)
            elif h["ears"] == "round":
                c = add(base_e, mul(norm(add(mul(S, sg), mul(U, 0.9))), rc * 0.25))
                g.tube([base_e, c, add(c, mul(norm(add(mul(S, sg), mul(U, 0.9))), rc * 0.2))],
                       [rc * 0.2, rc * 0.32, rc * 0.12], "body", "head", flat=0.35, up=F)
            else:  # a fin
                out_d = norm(add(mul(S, sg), mul(F, -0.6)))
                g.cone(base_e, add(base_e, mul(out_d, rc * 0.8)), rc * 0.32, "horns", "head", flat=0.18, up=U)
    # horns
    o = h["horns"]
    for k in range(o["count"]):
        pair, sg = k // 2, (1 if k % 2 == 0 else -1)
        if o["count"] == 1:
            sg = 0
        L = o["length"] * rc * 2 * (1 - 0.3 * pair)
        rb = rc * 0.22 * (0.8 + 0.2 * o["length"]) * (1 - 0.25 * pair)
        base_h = add(C, mul(norm(add(add(mul(U, 0.82), mul(F, 0.3 - 0.45 * pair)), mul(S, sg * 0.45))), rc * 0.86))
        if o["kind"] == "straight":
            d, bend = norm(add(add(mul(U, 0.7), mul(F, 0.35)), mul(S, sg * 0.35))), None
        elif o["kind"] == "curved":   # out and up, the tip turned forward (a bull's)
            d = norm(add(add(mul(S, sg * 0.9), mul(U, 0.5)), mul(F, 0.1)))
            bend = add(mul(U, L * 0.6), mul(F, L * 0.35))
        elif o["kind"] == "swept":    # back along the head (a dragon's)
            d = norm(add(add(mul(F, -0.85), mul(U, 0.45)), mul(S, sg * 0.25)))
            bend = mul(U, L * 0.25)
        else:                          # ram: back, down and forward round the ear
            d = norm(add(add(mul(F, -0.6), mul(S, sg * 0.6)), mul(U, 0.3)))
            bend = add(mul(U, -L * 0.9), mul(F, L * 0.7))
        g.cone(base_h, add(base_h, mul(d, L)), rb, "horns", "head", bend=bend, segs=7, ring=10)
    # crest
    if h["crest"] == "frill" and g.detail == "full":
        for sg in (1, -1):
            for k in range(3):
                b0 = add(add(C, mul(F, -rc * (0.4 + 0.2 * k))), mul(S, sg * rc * 0.6))
                d = norm(add(add(mul(F, -0.7), mul(S, sg * 0.7)), mul(U, 0.2 - 0.3 * k)))
                g.cone(b0, add(b0, mul(d, rc * (1.0 - 0.2 * k))), rc * 0.25, "horns", "head", flat=0.15, up=U, segs=3)

def _rigid_head(g, C, F, U, S, rc, sl, hinge, jaw_end):
    """A hard or bone head: a bevelled shell (a robot's helmet, a skull), a separate jaw piece."""
    if g.s["finish"] == "bone":   # a skull: the rounded cranium, the face under its front, a U-shaped jaw
        g.tube([add(C, mul(F, -rc * 0.95)), add(C, mul(F, -rc * 0.45)), C, add(C, mul(F, rc * 0.5)), add(C, mul(F, rc * 0.85))],
               [rc * 0.5, rc * 0.88, rc * 0.95, rc * 0.82, rc * 0.48], "body", "head", flat=1.08, up=U)
        g.prims[-1]["ring"] = 14
        face0 = add(add(C, mul(F, rc * 0.35)), mul(U, -rc * 0.35))
        face1 = add(add(C, mul(F, rc * 0.72 + sl)), mul(U, -rc * 0.72))
        g.tube([face0, face1], [rc * 0.55, rc * 0.4], "body", "head", flat=0.85, up=U)
        g.prims[-1]["ring"] = 12
        pts = []
        for j in range(7):
            th = math.radians(-90 + 180 * j / 6)
            pts.append(add(add(add(C, mul(S, rc * 0.62 * math.sin(th))), mul(F, rc * (0.75 + sl / rc * 0.8) * math.cos(th) - rc * 0.15)),
                           mul(U, -rc * (0.55 + 0.45 * math.cos(th)))))
        g.tube(pts, [rc * 0.12] * len(pts), "body", "jaw", flat=1.6, up=U)
        g.prims[-1]["ring"] = 8
    else:
        g.prims.append({"kind": "box", "part": "body", "bone": "head", "a": add(C, mul(F, -rc * 0.9)),
                        "b": add(C, mul(F, rc * 0.9 + sl * 0.5)), "r": rc * 0.95, "flat": 1.05, "up": U, "sides": 8})
        g.prims.append({"kind": "box", "part": "body", "bone": "jaw", "a": add(hinge, mul(F, rc * 0.1)),
                        "b": jaw_end, "r": rc * 0.38, "flat": 0.55, "up": U, "sides": 8})


def _limb_end(g, bone, F, r, toes=3):
    """Where claws grow at the end of a hand or a foot."""
    b = g.by[bone]
    g.feet.append((bone, list(b["tail"]), list(F), r, toes))


def _claws(g):
    if not g.s["claws"] or g.detail != "full":
        return
    for bone, tip, F, r, toes in g.feet:
        S = norm(cross(F, [0, 0, 1])) if abs(F[2]) < 0.9 else [1, 0, 0]
        for k in range(toes):
            off = (k - (toes - 1) / 2) * r * 0.9
            base = add(add(tip, mul(S, off)), mul(F, -r * 0.25))
            tip_c = add(base, mul(F, r * 1.3))
            tip_c[2] = max(r * 0.06, tip_c[2] - r * 0.35)        # hooked down to the ground, never through it
            g.cone(base, tip_c, r * 0.3, "horns", bone, bend=[0, 0, r * 0.35], segs=3)


def _wings(g, root_l, ref, parent, hip_l):
    """Bat or feather wings: arm, forearm and fingers on their bones, the membrane between them, spread
    and a little raised. Insect wings: two flat pairs. root_l: where the left wing leaves the back."""
    w = g.s["wings"]
    if w["kind"] == "none":
        return
    hs = w["span"] * ref / 2
    for side, sg in (("l", 1), ("r", -1)):
        root = root_l if sg > 0 else mirror(root_l)
        if w["kind"] == "insect":
            for k, (fwd, ln) in enumerate(((-0.25, 1.0), (0.35, 0.8))):
                d = norm([sg * 1.0, 0.3 + fwd, 0.25])
                tip = add(root, mul(d, hs * ln))
                name = f"wing_{k + 1}_{side}"
                g.bone(name, root, tip, parent, ref * 0.01, ref * 0.005, "wing_upper", side)
                ax = norm(cross(d, [0, 0, 1]))
                grid = []
                for i in range(9):
                    t = i / 8
                    c = lerp(root, tip, t)
                    half = hs * ln * 0.16 * math.sin(math.pi * min(1.0, 0.05 + t * 0.95)) + ref * 0.004
                    grid.append([add(c, mul(ax, -half)), add(c, mul(ax, half))])
                g.prims.append({"kind": "membrane", "part": "wings", "grid": grid, "bones": [name],
                                "thickness": ref * 0.003})
            continue
        up = 0.75
        elbow = add(root, mul(norm([sg * 1.0, 0.3, up]), hs * 0.27))
        wrist = add(elbow, mul(norm([sg * 1.0, -0.35, 0.12]), hs * 0.3))
        r_root = ref * (0.03 if parent != "spine_03" or g.s["plan"] != "biped" else 0.035)
        if g.s["plan"] == "biped" and g.s["measures"].get("arms", 1) == 0:
            r_root = ref * 0.04   # a wyvern's wings are its arms
        g.bone(f"wing_upper_{side}", root, elbow, parent, r_root, r_root * 0.6, "wing_upper", side)
        g.bone(f"wing_fore_{side}", elbow, wrist, f"wing_upper_{side}", r_root * 0.6, r_root * 0.4, "wing_fore", side)
        part = "wings"
        g.tube([add(root, mul(norm(sub(root, elbow)), r_root * 1.5)), root, elbow, wrist],
               [r_root * 0.9, r_root, r_root * 0.62, r_root * 0.42], part, f"wing_fore_{side}", round_ends=(True, True))
        tips = []
        n = w["fingers"]
        out_d = norm([sg * 1.0, 0.0, 0.45])   # spread and raised, so the wing reads from the side and the front
        back = [0.0, 1.0, -0.05]
        d0 = norm(add(mul(out_d, math.cos(math.radians(-18))), mul(back, math.sin(math.radians(-18)))))
        reach = max(0.25 * hs, (hs - abs(wrist[0])) / max(0.3, abs(d0[0])))  # the first finger's tip is the span's end
        for k in range(n):
            ang = -18 + k * (125 / max(1, n - 1))
            d = norm(add(mul(out_d, math.cos(math.radians(ang))), mul(back, math.sin(math.radians(ang)))))
            ln = reach * (1.0 - 0.5 * k / max(1, n - 1))
            tip = add(wrist, mul(d, ln))
            if w["kind"] == "feather":
                tip = add(tip, [0, 0, -hs * 0.03 * k])
            name = f"wing_finger_{k + 1}_{side}"
            g.bone(name, wrist, tip, f"wing_fore_{side}", r_root * 0.35, r_root * 0.08, "wing_finger", side)
            if w["kind"] == "bat":
                g.tube([wrist, lerp(wrist, tip, 0.5), tip], [r_root * 0.38, r_root * 0.24, r_root * 0.08], part, name,
                       round_ends=(True, True))
                g.prims[-1]["ring"] = 8
            tips.append((name, tip))
        # the membrane between the arm, each pair of fingers and, last, the body
        scallop = 0.16 if w["kind"] == "bat" else 0.05
        thick = ref * (0.004 if w["kind"] == "bat" else 0.012)
        edges = [(f"wing_fore_{side}", [root, elbow, wrist])] + [(nm, [wrist, tp]) for nm, tp in tips]
        hip = hip_l if sg > 0 else mirror(hip_l)
        for (na, line_a), (nb, line_b) in zip(edges[1:], edges[2:]):
            g.prims.append({"kind": "membrane", "part": part, "grid": _panel(wrist, line_a[-1], line_b[-1], scallop),
                            "bones": [na, nb], "thickness": thick})
        # leading panel: the forearm to the first finger
        g.prims.append({"kind": "membrane", "part": part,
                        "grid": _quad(elbow, wrist, tips[0][1], lerp(elbow, tips[0][1], 0.5), 0.04),
                        "bones": [f"wing_fore_{side}", tips[0][0]], "thickness": thick})
        # the last finger back to the body's flank
        last = tips[-1][1]
        g.prims.append({"kind": "membrane", "part": part, "grid": _quad(root, wrist, last, hip, scallop),
                        "bones": [f"wing_upper_{side}", f"wing_fore_{side}", tips[-1][0], parent], "thickness": thick})
        g.facts.setdefault("wing_tips", []).append(_pt(tips[0][1]))


def _panel(apex, a, b, scallop, n=4):
    """A triangular membrane from apex out to a and b, its outer edge curved in (a bat's scallop)."""
    rows = []
    for i in range(n + 1):
        v = i / n
        edge = lerp(a, b, v)
        edge = lerp(apex, edge, 1 - scallop * math.sin(math.pi * v))
        rows.append([lerp(apex, edge, 0.03 + 0.97 * u / n) for u in range(n + 1)])  # never one shared point
    return rows


def _quad(p00, p10, p11, p01, scallop, n=5):
    """A four-cornered membrane; the edge from p11 to p01 curved in."""
    rows = []
    for i in range(n + 1):
        v = i / n
        a = lerp(p00, p01, v)
        b = lerp(p10, p11, v)
        row = []
        for j in range(n + 1):
            u = j / n
            p = lerp(a, b, u)
            if scallop:
                inward = scallop * math.sin(math.pi * u) * v * v
                p = lerp(p, lerp(p00, p10, u), inward)
            row.append(p)
        rows.append(row)
    return rows


def _tail(g, start, direction, ln, r0, parent, droop):
    """A tail of 6 to 10 bones from start, tapering from r0, falling and curling as it goes."""
    n = 8 if ln > 4 * r0 * 4 else 6
    pts = [list(start)]
    d = norm(direction)
    seg = ln / n
    names = []
    for i in range(n):
        d = norm(add(d, [0, 0, -droop * 0.18 if i < n * 0.6 else droop * 0.12]))
        q = add(pts[-1], mul(d, seg))
        floor = r0 * (1 - 0.8 * (i + 1) / n) ** 0.9 * 1.1 + 0.004   # a tail rests on the ground, never under it
        if q[2] < floor:
            q[2] = floor
            d = norm([d[0], d[1], max(d[2], 0.0)])
        pts.append(q)
    for i in range(n):
        t0, t1 = i / n, (i + 1) / n
        name = f"tail_{i + 1:02d}"
        g.bone(name, pts[i], pts[i + 1], parent if i == 0 else names[-1], r0 * (1 - 0.8 * t0) ** 0.9,
               max(r0 * 0.1, r0 * (1 - 0.8 * t1) ** 0.9), "tail")
        names.append(name)
    for i, p in enumerate(pts[1:-1]):
        g.dorsal.append((p, g.by[names[i]]["r1"], names[i], "tail"))
    tip = g.s["tail_tip"]
    end, before = pts[-1], pts[-2]
    fwd = norm(sub(end, before))
    rt = max(r0 * 0.35, g.by[names[-1]]["r1"] * 1.4)
    if tip == "spade":
        g.cone(add(end, mul(fwd, -rt * 1.2)), add(end, mul(fwd, rt * 2.6)), rt * 1.2, "horns", names[-1], flat=0.18, up=[0, 0, 1],
               segs=4)
    elif tip == "club":
        g.sphere(add(end, mul(fwd, rt * 0.4)), rt * 0.9, "horns", names[-1])
    elif tip == "fin":
        g.cone(add(end, mul(fwd, -rt * 1.5)), add(end, mul(fwd, rt * 2.0)), rt * 1.4, "horns", names[-1], flat=6.0,
               up=[0, 0, 1], segs=4)
    elif tip == "spikes":
        for k in range(4):
            a = math.radians(45 + 90 * k)
            d = norm(add(mul(fwd, 0.3), [math.cos(a), 0, math.sin(a)]))
            g.cone(end, add(end, mul(d, rt * 2.0)), rt * 0.35, "horns", names[-1], segs=3)
    return names


def _fur(g, girth, limb, rc):
    """A shaggy coat's outline, in forms thick enough to fuse cleanly into the skin: a mane standing
    along the back of the neck and down the spine, a ruff hanging from each cheek, a fringe down the
    back of each forearm. (Thin separate tufts were tried: fused, they left slivers and open edges.)"""
    line = [(p, r, bone) for p, r, bone, kind in g.dorsal if kind in ("neck", "back")]
    line.sort(key=lambda d: -d[0][2])                       # from the neck down
    if len(line) >= 2:
        pts = [add(p, [0, r * 0.75, 0]) for p, r, _ in line]
        n = len(pts)
        rs = [girth * (0.17 - 0.09 * i / (n - 1)) for i in range(n)]
        g.tube(pts, rs, "body", line[0][2], flat=1.5, up=[0, 1, 0])
    c = g.facts.get("head_centre")
    if c:
        for sg in (1, -1):
            top = add(c, [sg * rc * 0.72, rc * 0.25, -rc * 0.1])
            g.tube([top, add(top, [sg * rc * 0.12, rc * 0.3, -rc * 0.55]), add(top, [sg * rc * 0.02, rc * 0.45, -rc * 1.1])],
                   [rc * 0.34, rc * 0.36, rc * 0.14], "body", "head", flat=0.7, up=[0, 1, 0])
    for b in g.bones:
        if b["role"] == "arm_lower":
            a0, a1 = lerp(b["head"], b["tail"], 0.1), lerp(b["head"], b["tail"], 0.85)
            back = [0, b["r0"] * 0.75, 0]
            g.tube([add(a0, back), add(lerp(a0, a1, 0.5), mul(back, 1.5)), add(a1, mul(back, 0.6))],
                   [b["r0"] * 0.55, b["r0"] * 0.6, b["r0"] * 0.25], "body", b["name"], flat=0.6, up=[1, 0, 0])


def _biped(g):
    s, m = g.s, g.s["measures"]
    H = 1.0
    sty = s["style"] == "stylised"
    head_h = m["head"] * (1.3 if sty else 1.0)
    leg = H - head_h - m["neck"] - m["torso"]
    limb = m["limb"] * (1.25 if sty else 1.0)
    girth = m["girth"]
    hunch = m["hunch"]
    digi = s["stance"] == "digitigrade"
    hip_z = leg
    lean = lambda v: turn(v, [1, 0, 0], -hunch)           # the body leans forward about the hips
    hip_x = girth * 0.3
    pelvis_r = girth * 0.42
    root = g.bone("root", [0, 0, 0], [0, 0, 0.08], None, 0.01, 0.01, "root", deform=False)
    pel_top = add([0, 0, hip_z], lean([0, 0, m["torso"] * 0.2]))
    g.bone("pelvis", [0, 0, hip_z - 0.02], pel_top, "root", pelvis_r, pelvis_r * 0.92, "pelvis", flat=0.72)
    prev, top = "pelvis", pel_top
    for i, (share, rr) in enumerate(((0.27, 0.36), (0.27, 0.42), (0.26, 0.46))):
        nxt = add(top, lean([0, 0, m["torso"] * share]))
        g.bone(f"spine_0{i + 1}", top, nxt, prev, g.by[prev]["r1"], girth * rr, "spine", flat=0.68)
        g.dorsal.append((nxt, girth * rr * 0.68, f"spine_0{i + 1}", "back"))
        prev, top = f"spine_0{i + 1}", nxt
    shoulder_c = top
    rc = head_h / 2 * (0.95 if s["head"]["shape"] in ("round", "skull") else 0.9)
    neck_dir = turn([0, 0, 1], [1, 0, 0], -hunch * 0.45)
    neck_top = add(shoulder_c, mul(neck_dir, m["neck"] + rc * 0.25))
    neck_r = max(rc * 0.48, girth * 0.17) if s["finish"] not in RIGID else rc * 0.3
    g.bone("neck_01", shoulder_c, neck_top, "spine_03", girth * 0.3, neck_r, "neck")
    g.dorsal.append((lerp(shoulder_c, neck_top, 0.5), neck_r, "neck_01", "neck"))
    F, U = [0, -1, 0], [0, 0, 1]
    if hunch > 30:   # a leaning body carries its head forward and level
        F = norm([0, -1, -0.1])
        U = norm(cross(cross(F, [0, 0, 1]), F))
    _head(g, neck_top, F, U, rc, "neck_01")
    # legs
    r_th = limb
    ft = H * 0.04
    for side, sg in (("l", 1), ("r", -1)):
        hip = [sg * hip_x, 0, hip_z]
        if digi:
            knee = [sg * hip_x * 1.05, -leg * 0.14, leg * 0.58]
            hock = [sg * hip_x * 1.05, leg * 0.1, leg * 0.2]
            ball = [sg * hip_x * 1.05, -leg * 0.05, ft * 0.55]
            toe = [sg * hip_x * 1.05, -leg * 0.05 - H * 0.075, ft * 0.45]
        else:
            knee = [sg * hip_x * 1.02, -leg * 0.02, leg * 0.52]
            hock = [sg * hip_x * 1.0, leg * 0.005, ft * 1.15]
            ball = [sg * hip_x * 1.0, -H * 0.1, ft * 0.5]
            toe = [sg * hip_x * 1.0, -H * 0.14, ft * 0.45]
        g.bone(f"thigh_{side}", hip, knee, "pelvis", r_th, r_th * 0.66, "leg_upper", side, "back")
        g.bone(f"calf_{side}", knee, hock, f"thigh_{side}", r_th * 0.66, r_th * 0.42, "leg_lower", side, "back")
        g.bone(f"foot_{side}", hock, ball, f"calf_{side}", r_th * 0.42, r_th * 0.4, "foot", side, "back", flat=0.62)
        g.bone(f"ball_{side}", ball, toe, f"foot_{side}", r_th * 0.4, r_th * 0.3, "toe", side, "back", flat=0.55)
        _limb_end(g, f"ball_{side}", [0, -1, 0], r_th * 0.32)
    # arms (A pose, 35 degrees below level)
    if m["arms"] > 0:
        arm = m["arms"]
        for side, sg in (("l", 1), ("r", -1)):
            sh = add(shoulder_c, [sg * girth * 0.5, 0, -0.035])
            g.bone(f"clavicle_{side}", add(shoulder_c, [sg * girth * 0.06, 0, -0.03]), sh, "spine_03", girth * 0.18,
                   limb * 0.66, "clavicle", side)
            d = norm([sg * math.cos(math.radians(55)), 0.04, -math.sin(math.radians(55))])
            elbow = add(sh, mul(d, arm * 0.44))
            wrist = add(elbow, mul(norm(add(d, [0, -0.08, 0])), arm * 0.4))
            hand = add(wrist, mul(norm(add(d, [0, -0.04, -0.05])), arm * 0.16))
            ra = limb * 0.62
            g.bone(f"upperarm_{side}", sh, elbow, f"clavicle_{side}", ra, ra * 0.78, "arm_upper", side)
            g.bone(f"lowerarm_{side}", elbow, wrist, f"upperarm_{side}", ra * 0.78, ra * 0.55, "arm_lower", side)
            g.bone(f"hand_{side}", wrist, hand, f"lowerarm_{side}", ra * 0.55, ra * 0.42, "hand", side, flat=1.7)
            _limb_end(g, f"hand_{side}", norm(sub(hand, wrist)), ra * 0.38)
    # the tail
    if m["tail"] > 0.02:
        tail_down = max(5.0, 30.0 - hunch)          # carried out behind, clear of the legs
        start = [0, pelvis_r * 0.55, hip_z + pelvis_r * 0.25]
        d = [0, math.cos(math.radians(tail_down)), -math.sin(math.radians(tail_down))]
        _tail(g, start, d, m["tail"], pelvis_r * (0.62 if s["finish"] == "fur" else 0.55), "pelvis",
              -0.1 if hunch > 30 else 0.2)
    # wings from the upper back
    back3 = g.by["spine_03"]
    root_w = add(lerp(back3["head"], back3["tail"], 0.75), [girth * 0.18, girth * 0.3, 0])
    if m["arms"] == 0:
        root_w = add(shoulder_c, [girth * 0.4, 0.02, -0.02])
    _wings(g, root_w, H, "spine_03", [pelvis_r * 0.7, pelvis_r * 0.2, hip_z])
    designed = s["finish"] in ("skin", "scales", "fur", "stone", "bronze") and not sty
    if designed:
        # the trunk: hips, a waist, a deep ribcage and shoulders along the (leaning) spine
        spine = [g.by[n] for n in ("pelvis", "spine_01", "spine_02", "spine_03")]
        path = [add(spine[0]["head"], mul(norm(sub(spine[0]["head"], spine[0]["tail"])), girth * 0.16))] + \
            [spine[0]["head"]] + [b["tail"] for b in spine]
        path.insert(5, lerp(spine[3]["head"], spine[3]["tail"], 0.45))
        path.append(add(path[-1], mul(neck_dir, m["neck"] * 0.5)))
        cf.lofted_column(g, path[:7], cf.TORSO, girth, bone="spine_02")
        nb = g.by["neck_01"]
        cf.lofted_column(g, [lerp(nb["head"], nb["tail"], -0.5), nb["head"], nb["tail"], add(nb["tail"], mul(neck_dir, rc * 0.4))],
                         [(0.24, 0.22, 0.22), (0.2, 0.2, 0.19), (neck_r / girth, neck_r * 1.05 / girth, neck_r / girth),
                          (neck_r * 0.9 / girth, neck_r / girth, neck_r * 0.9 / girth)], girth, bone="neck_01")
        g.feet = []
        chest = lerp(spine[3]["head"], spine[3]["tail"], 0.45)
        fwd = norm(cross([1, 0, 0], norm(sub(spine[3]["tail"], spine[3]["head"]))))     # out of the chest
        if fwd[1] > 0:
            fwd = mul(fwd, -1)
        # No separate chest muscles: two rounded forms on the front of a ribcage read as breasts. The chest's
        # depth and breadth are the torso's own sections (creature_forms.TORSO); only the shoulder blades
        # are added, on the back.
        for sg in (1, -1):
            blade = add(add(chest, [sg * girth * 0.22, 0, girth * 0.1]), mul(fwd, -girth * 0.2))
            g.tube([add(blade, [0, 0, -girth * 0.12]), add(blade, [sg * girth * 0.06, 0, girth * 0.1])],
                   [girth * 0.13, girth * 0.15], "body", "spine_03", flat=0.7, up=fwd)
        for side, sg in (("l", 1), ("r", -1)):
            th, ca, fo, ba = (g.by[f"{n}_{side}"] for n in ("thigh", "calf", "foot", "ball"))
            tips = cf.leg(g, [th["head"], th["tail"], ca["tail"], fo["tail"]], limb, [th["name"], ca["name"], fo["name"]],
                          fore=False, toes=4 if digi else 3)
            g.feet += [(ba["name"], t, d, limb * 0.5, 1) for t, d in tips]
            g.sphere([sg * hip_x * 0.55, girth * 0.16, hip_z + limb * 0.3], limb * 1.05, "body", "pelvis")           # the buttock
            if m["arms"] > 0:
                ua, la, ha = (g.by[f"{n}_{side}"] for n in ("upperarm", "lowerarm", "hand"))
                tips = cf.arm(g, [ua["head"], ua["tail"], la["tail"], ha["tail"]], limb * 0.78,
                              [ua["name"], la["name"], ha["name"]])
                g.feet += [(ha["name"], t, d, limb * 0.3, 1) for t, d in tips]
                cl = g.by[f"clavicle_{side}"]
                g.tube([cl["head"], cl["tail"]], [girth * 0.2, limb * 0.8], "body", cl["name"])
        tails = [g.by[b["name"]] for b in g.bones if b["role"] == "tail"]
        if tails:
            tpts = [lerp(tails[0]["head"], [0, 0, hip_z], 0.6), tails[0]["head"]] + [b["tail"] for b in tails]
            rs = [tails[0]["r0"] * 1.3, tails[0]["r0"] * 1.1] + [b["r1"] for b in tails]
            cf.lofted_spine(g, list(reversed(tpts)), [(r / girth, r * 1.08 / girth, -r / girth, 0.0) for r in reversed(rs)],
                            girth, bone=tails[0]["name"], ridge=0.02)
        if s["finish"] == "fur":
            _fur(g, girth, limb, rc)
    elif s["finish"] not in RIGID:
        g.chain(["pelvis", "spine_01", "spine_02", "spine_03"], start=[0, 0, hip_z - pelvis_r * 0.55], start_r=pelvis_r * 0.7)
        g.chain(["neck_01"], round_ends=(True, False))
        for side in ("l", "r"):
            g.chain([f"thigh_{side}", f"calf_{side}", f"foot_{side}", f"ball_{side}"])
            if m["arms"] > 0:
                g.chain([f"clavicle_{side}", f"upperarm_{side}", f"lowerarm_{side}", f"hand_{side}"])
        tails = [b["name"] for b in g.bones if b["role"] == "tail"]
        if tails:
            g.chain(tails, round_ends=(True, True))
    g.facts["ref"] = H
    g.facts["hip_z"] = hip_z


def _quadruped(g):
    s, m = g.s, g.s["measures"]
    sh = 1.0
    sty = s["style"] == "stylised"
    bl = m["body_length"] * sh
    D = m["girth"] * sh
    W = 0.8 * D
    limb = m["limb"] * (1.2 if sty else 1.0)
    chest_z = sh - D / 2
    hip_h = sh * 0.97
    rump_z = hip_h - D * 0.47
    yc, yr = -bl / 2, bl / 2
    g.bone("root", [0, 0, 0], [0, 0, 0.08], None, 0.01, 0.01, "root", deform=False)
    # spine from the rump forward: pelvis, three spine bones, the chest
    pts = [[0, yr, rump_z + D * 0.05], [0, yr - 0.28 * bl, rump_z + D * 0.02], [0, 0.0, (rump_z + chest_z) / 2],
           [0, yc + 0.28 * bl, chest_z + 0.02 * D], [0, yc + 0.06 * bl, chest_z + 0.05 * D]]
    radii = [W * 0.42, W * 0.48, W * 0.52, W * 0.5, W * 0.46]
    names = ["pelvis", "spine_01", "spine_02", "spine_03"]
    flat = 0.6 * D / (W * 0.5)   # the trunk's bones as deep as its keeled chest, so its skin is the trunk's own
    for i, nm in enumerate(names):
        g.bone(nm, pts[i], pts[i + 1], "root" if i == 0 else names[i - 1], radii[i], radii[i + 1], "pelvis" if i == 0 else "spine",
               flat=flat)
        g.dorsal.append((pts[i + 1], radii[i + 1] * flat, nm, "back"))
    # the neck rises from the chest's front
    a = math.radians(m["neck_angle"])
    nl = m["neck"] * bl
    base = [0, yc + 0.02 * bl, chest_z + D * 0.12]
    nn = 3 if nl < 0.6 * sh else 4
    hl = m["head"] * bl * (1.25 if sty else 1.0)
    snout = s["head"]["snout"] * (0.7 if sty else 1.0)
    rc = hl / (2 * (1 + 0.6 * snout)) if s["head"]["shape"] not in ("bird", "insect") else hl / 2.4
    prev = "spine_03"
    p = base
    r_prev = W * 0.5
    for i in range(nn):
        t = (i + 1) / nn
        ang = a * (1.0 - 0.35 * t) if nn > 3 else a
        q = add(p, [0, -math.cos(ang) * nl / nn, math.sin(ang) * nl / nn])
        r_here = r_prev + (max(rc * 0.85, W * 0.26) - W * 0.5) / nn
        g.bone(f"neck_0{i + 1}", p, q, prev, r_prev, r_here, "neck")
        g.dorsal.append((q, r_here, f"neck_0{i + 1}", "neck"))
        prev, p, r_prev = f"neck_0{i + 1}", q, r_here
    F = norm([0, -1, -0.18])
    U = norm(cross(cross(F, [0, 0, 1]), F))
    _head(g, p, F, U, rc, prev)
    # legs: elbows and stifles where the leg leaves the body
    for side, sg in (("l", 1), ("r", -1)):
        x = sg * W * 0.32
        top = [x, yc + 0.17 * bl, chest_z - D * 0.05]
        belly = chest_z - 0.55 * D                     # the elbow sits at the chest's underline
        # clear of the chest by its own thickness, so the skin of the elbow never merges into the belly's
        elbow = [x * 1.04, top[1] + 0.05 * sh, min(sh * 0.5, belly - limb * 0.35)]
        wrist = [x * 1.04, top[1] + 0.01 * sh, sh * 0.13]
        toe = [x * 1.04, top[1] - 0.12 * sh, limb * 0.42]
        r = limb
        g.bone(f"upperarm_{side}", top, elbow, "spine_03", r * 1.05, r * 0.7, "leg_upper", side, "front")
        g.bone(f"lowerarm_{side}", elbow, wrist, f"upperarm_{side}", r * 0.7, r * 0.48, "leg_lower", side, "front")
        g.bone(f"hand_{side}", wrist, toe, f"lowerarm_{side}", r * 0.48, r * 0.46, "foot", side, "front", flat=0.6)
        if s["finish"] in RIGID:
            _limb_end(g, f"hand_{side}", [0, -1, 0], r * 0.42)
        hip = [x, yr - 0.15 * bl, rump_z - D * 0.05]
        knee = [x * 1.05, hip[1] - 0.14 * sh, min(sh * 0.55, rump_z - 0.42 * D - limb * 0.3)]
        hock = [x * 1.05, hip[1] + 0.06 * sh, min(sh * 0.22, knee[2] * 0.45)]   # the shin falls steeply to the hock
        foot = [x * 1.05, hip[1] - 0.03 * sh, limb * 0.42]
        g.bone(f"thigh_{side}", hip, knee, "pelvis", r * 1.25, r * 0.75, "leg_upper", side, "back")
        g.bone(f"calf_{side}", knee, hock, f"thigh_{side}", r * 0.75, r * 0.5, "leg_lower", side, "back")
        g.bone(f"foot_{side}", hock, foot, f"calf_{side}", r * 0.5, r * 0.46, "foot", side, "back", flat=0.6)
        if s["finish"] in RIGID:
            _limb_end(g, f"foot_{side}", [0, -1, 0], r * 0.42)
    if m["tail"] > 0.02:
        _tail(g, [0, yr - 0.02 * bl, rump_z + D * 0.05], [0, 1, -0.25], m["tail"] * bl, W * 0.4, "pelvis", 0.25)
    root_w = [W * 0.25, yc + 0.3 * bl, chest_z + D * 0.38]
    _wings(g, root_w, bl, "spine_03", [W * 0.42, yr - 0.25 * bl, rump_z + D * 0.15])
    if s["finish"] not in RIGID:
        # the trunk: one surface through a big cat's sections along the spine line
        line = [[0, yr + 0.04 * bl, rump_z + D * 0.02]] + pts[1:] + [[0, yc - 0.02 * bl, chest_z + D * 0.1]]

        def on_line(st):
            y = line[0][1] + (line[-1][1] - line[0][1]) * st
            for p0, p1 in zip(line, line[1:]):
                if p1[1] <= y <= p0[1]:
                    return lerp(p0, p1, (y - p0[1]) / min(p1[1] - p0[1], -1e-9))
            return line[-1]
        cf.lofted_spine(g, [on_line(r[0]) for r in cf.TRUNK], [r[1:] for r in cf.TRUNK], D, bone="spine_02")
        # the neck: a tall oval with a throat, from inside the chest to inside the skull
        necks = [g.by[f"neck_0{i + 1}"] for i in range(nn)]
        npts = [[0, yc + 0.12 * bl, chest_z + D * 0.02]] + [necks[0]["head"]] + [b["tail"] for b in necks]
        npts.append(add(npts[-1], mul(norm(sub(npts[-1], npts[-2])), rc * 0.35)))
        rows = []
        for i in range(len(npts)):
            t = i / (len(npts) - 1)
            w = (0.34 * D) * (1 - t) + (0.62 * rc) * t
            rows.append((w / D, w * 1.22 / D, -w * 1.25 / D, 0.0))
        cf.lofted_spine(g, npts, rows, D, bone="neck_01", ridge=0.02)
        # the tail: thick where it leaves the rump, a low ridge along its top
        tails = [g.by[b["name"]] for b in g.bones if b["role"] == "tail"]
        if tails:
            tpts = [[0, yr - 0.14 * bl, rump_z + D * 0.04]] + [tails[0]["head"]] + [b["tail"] for b in tails]
            rs = [0.36 * D, tails[0]["r0"] * 1.15] + [b["r1"] for b in tails]
            path = list(reversed(tpts))
            cf.lofted_spine(g, path, [(r / D, r * 1.08 / D, -r * 0.95 / D, 0.0) for r in reversed(rs)], D, bone=tails[0]["name"],
                            ridge=0.015)
        for side, sg in (("l", 1), ("r", -1)):
            ua, la, ha = (g.by[f"{n}_{side}"] for n in ("upperarm", "lowerarm", "hand"))
            tips = cf.leg(g, [ua["head"], ua["tail"], la["tail"], ha["tail"]], limb, [ua["name"], la["name"], ha["name"]],
                          fore=True)
            g.feet += [(ha["name"], t, d, limb * 0.5, 1) for t, d in tips]
            th, ca, fo = (g.by[f"{n}_{side}"] for n in ("thigh", "calf", "foot"))
            tips = cf.leg(g, [th["head"], th["tail"], ca["tail"], fo["tail"]], limb * 1.12, [th["name"], ca["name"], fo["name"]],
                          fore=False)
            g.feet += [(fo["name"], t, d, limb * 0.5, 1) for t, d in tips]
            # the shoulder blade and the haunch: the masses a leg hangs from
            g.tube([add(ua["head"], [sg * limb * 0.2, 0.06 * bl, D * 0.3]), add(ua["head"], [sg * limb * 0.45, 0, 0])],
                   [limb * 0.9, limb * 1.25], "body", "spine_03", flat=1.5, up=[0, 1, 0])
            g.tube([add(th["head"], [sg * limb * 0.2, 0.05 * bl, D * 0.2]), add(th["head"], [sg * limb * 0.5, -0.02 * bl, -D * 0.08])],
                   [limb * 1.2, limb * 1.6], "body", "pelvis", flat=1.5, up=[0, 1, 0])
    g.facts["ref"] = bl


def _serpent(g):
    s, m = g.s, g.s["measures"]
    L = 1.0
    gr = m["girth"] * L / 2
    hl = m["head"] * L
    n = 14
    amp = m["coil"] * 0.1 * L
    g.bone("root", [0, 0, 0], [0, 0, 0.02], None, 0.01, 0.01, "root", deform=False)
    pts = []
    body = L - hl
    rise = m["rise"] * L
    for i in range(n + 1):
        t = i / n                      # 0 at the tail tip, 1 at the head
        y = body / 2 - t * body
        x = amp * math.sin(t * math.pi * 2.2)
        z = gr
        front = max(0.0, (t - (1 - m["rise"] / max(body, 1e-6))) / max(m["rise"] / max(body, 1e-6), 1e-6))
        if rise > 0 and front > 0:
            z += rise * 0.55 * math.sin(front * math.pi / 2) ** 2
        pts.append([x, y, z])
    rad = []
    for i in range(n + 1):
        t = i / n
        rad.append(gr * (0.12 + 0.88 * min(1.0, t / 0.45)) * (1.0 - 0.18 * max(0.0, t - 0.8) / 0.2))
    mid = n // 2
    names = []
    for i in range(n):
        name = f"spine_{i + 1:02d}"
        parent = "root" if i == mid else (names[i - 1] if i > mid else None)
        names.append(name)
    # bones run head-ward from the middle and tail-ward from it, so the root is at the middle
    made = {}
    for i in range(mid, n):
        name = f"spine_{i + 1:02d}"
        g.bone(name, pts[i], pts[i + 1], "root" if i == mid else f"spine_{i:02d}", rad[i], rad[i + 1], "spine")
        g.dorsal.append((pts[i + 1], rad[i + 1], name, "back"))
    for i in range(mid - 1, -1, -1):
        name = f"tail_{mid - i:02d}"
        g.bone(name, pts[i + 1], pts[i], f"spine_{mid + 1:02d}" if i == mid - 1 else f"tail_{mid - i - 1:02d}",
               rad[i + 1], rad[i], "tail")
        g.dorsal.append((pts[i], rad[i], name, "tail"))
    head_base = pts[-1]
    F = norm(add(sub(pts[-1], pts[-2]), [0, 0, 0]))
    F = norm([F[0], F[1], 0])
    U = [0, 0, 1]
    rc = hl / (2 * (1 + s["head"]["snout"] * 0.6))
    _head(g, head_base, F, U, rc, f"spine_{n:02d}")
    if s["finish"] not in RIGID:
        g.tube(pts, rad, "body", f"spine_{n:02d}", flat=0.85)
    g.facts["ref"] = L * 0.25


def _blob(g):
    s, m = g.s, g.s["measures"]
    h = 1.0
    w = m["width"] * h
    g.bone("root", [0, 0, 0], [0, 0, 0.05], None, 0.01, 0.01, "root", deform=False)
    g.bone("pelvis", [0, 0, h * 0.05], [0, 0, h * 0.45], "root", w * 0.5, w * 0.5, "pelvis")
    g.bone("spine_01", [0, 0, h * 0.45], [0, 0, h * 0.8], "pelvis", w * 0.5, w * 0.38, "spine")
    prof = [(0.0, 0.42), (0.08, 0.5), (0.3, 0.52), (0.55, 0.48), (0.78, 0.38), (0.93, 0.22), (1.0, 0.02)]
    if s["finish"] not in RIGID:
        g.tube([[0, 0, z * h] for z, _ in prof], [r * w for _, r in prof], "body", "spine_01", round_ends=(False, False))
    rc = w * 0.38
    # the head is the blob's upper front: eyes, mouth and horns sit on it
    C = [0, -w * 0.12, h * 0.6]
    g.bone("head", [0, 0, h * 0.5], [0, -w * 0.05, h * 0.9], "spine_01", rc * 0.5, rc * 0.4, "head")
    e = s["head"]["eyes"]
    er = w * e["size"] * 0.6
    n = e["count"]
    for k in range(n):
        if n == 1:
            ang = 0
        else:
            ang = (k - (n - 1) / 2) * (50 / max(1, n - 1))
        d = turn([0, -1, 0.35], [0, 0, 1], ang)
        g.sphere(add(C, mul(norm(d), w * 0.42)), er, "eyes", "head")
    g.facts.update({"head_centre": _pt(C), "head_radius": rc, "crown": [0, 0, h]})
    o = s["head"]["horns"]
    for k in range(o["count"]):
        sg = 1 if k % 2 == 0 else -1
        b0 = [sg * w * 0.22, -w * 0.05, h * 0.88]
        g.cone(b0, add(b0, [sg * w * 0.15, -w * 0.05, o["length"] * w * 0.35]), w * 0.06, "horns", "head")
    nt = int(m["tentacles"])
    for k in range(nt):
        a = 2 * math.pi * (k + 0.5) / nt
        d = [math.sin(a), -math.cos(a), 0]
        start = [d[0] * w * 0.32, d[1] * w * 0.32, h * 0.12]
        reach = m["reach"] * h
        prev = "pelvis"
        joints = [start]
        for j in range(3):
            t = (j + 1) / 3
            q = add(start, add(mul(d, reach * t), [0, 0, -h * 0.06 * t + (h * 0.12 * t ** 3 if j == 2 else 0)]))
            joints.append(q)
        rs = [w * 0.12, w * 0.085, w * 0.05, w * 0.015]
        side = "l" if d[0] >= 0 else "r"
        for j in range(3):
            nm = f"tentacle_{k + 1}_{j + 1}"
            g.bone(nm, joints[j], joints[j + 1], prev, rs[j], rs[j + 1], "tentacle", side, group=f"t{k}")
            prev = nm
        if s["finish"] not in RIGID:
            g.tube(joints, rs, "body", f"tentacle_{k + 1}_3", round_ends=(True, True))
    g.facts["ref"] = h


def _rigid_pieces(g):
    """Hard plates or bare bones: every deforming bone gets its own piece, tied to it alone."""
    s = g.s
    bone_finish = s["finish"] == "bone"
    for b in g.bones:
        if not b["deform"] or b["role"] in ("head", "jaw", "wing_finger", "wing_upper", "wing_fore"):
            continue
        a, c = b["head"], b["tail"]
        r0, r1 = b["r0"], b["r1"]
        if bone_finish:
            if b["role"] in ("spine", "pelvis", "neck") and s["plan"] != "serpent":
                rr = min(r0, r1)
                g.tube([a, lerp(a, c, 0.5), c], [rr * 0.2, rr * 0.16, rr * 0.2], "body", b["name"])
                g.prims[-1]["ring"] = 10
                if b["role"] == "pelvis":
                    _pelvis(g, b)
                elif b["role"] == "spine" and b["name"] in ("spine_02", "spine_03"):
                    _ribs(g, b)
            elif b["role"] in ("hand", "foot", "toe") and s["plan"] == "biped":
                _digits(g, b)
            else:
                rr = (r0 + r1) / 2
                g.tube([a, lerp(a, c, 0.1), lerp(a, c, 0.5), lerp(a, c, 0.9), c],
                       [rr * 0.42, rr * 0.27, rr * 0.22, rr * 0.27, rr * 0.4], "body", b["name"])
                g.prims[-1]["ring"] = 10
        else:
            g.prims.append({"kind": "box", "part": "body", "bone": b["name"], "a": a, "b": c,
                            "r": (r0 + r1) / 2 * 0.96, "r0": r0 * 0.96, "r1": r1 * 0.96, "flat": b["flat"],
                            "sides": 8, "groove": g.detail == "full"})
            if b["parent"] and g.by.get(b["parent"], {}).get("deform") and b["role"] not in ("spine", "neck"):
                g.sphere(a, r0 * 0.92, "body", b["name"])


def _cage(b):
    """A chest bone's ribcage: its centre in front of the spine, half its width and half its depth."""
    a, c = b["head"], b["tail"]
    rx = max(b["r0"], b["r1"]) * 1.05
    rd = rx * 0.72
    return a, c, rx, rd


def _ribs(g, b):
    """Ribs round a chest bone, as a real ribcage: each leaves the spine at the back, sweeps out and round
    and falls a little to the front, the upper ones meeting the breastbone, the lowest ones short."""
    a, c, rx, rd = _cage(b)
    up = norm(sub(c, a))
    fwd = [0, -1, 0]
    upper = b["name"] == "spine_03"
    n = 4 if upper else 3
    for k in range(n):
        p = lerp(a, c, 0.12 + 0.8 * k / max(1, n - 1))
        top = upper and k == n - 1
        kx = rx * ((0.72 if top else 0.92 + 0.08 * (1 - k / n)) if upper else 1.0 - 0.06 * k)
        kd = rd * (0.85 if top else 1.0)
        end = 180 if upper else 150 - 25 * (n - 1 - k)
        for sg in (1, -1):
            pts = []
            for j in range(8):
                th = math.radians(end * j / 7)
                q = add(add(p, [sg * kx * math.sin(th), 0, 0]), mul(fwd, kd * (1 - math.cos(th))))
                pts.append(add(q, mul(up, -kx * 0.4 * (j / 7) ** 1.3)))
            g.tube(pts, [rx * 0.05] * len(pts), "body", b["name"], round_ends=(True, True))
            g.prims[-1]["ring"] = 6
    if upper:   # the breastbone, joining the upper ribs' front ends
        lo_p = add(lerp(a, c, 0.12), add(mul(fwd, rd * 2), mul(up, -rx * 0.4)))
        hi_p = add(lerp(a, c, 0.92), add(mul(fwd, rd * 0.85 * 2), mul(up, -rx * 0.4)))
        g.tube([lo_p, hi_p], [rx * 0.07, rx * 0.08], "body", b["name"], flat=0.5)
        g.prims[-1]["ring"] = 8


def _pelvis(g, b):
    """The hip bones: a bowl-shaped ring round the base of the spine, wide at the hip blades, open at
    the back where the spine runs into it."""
    a, c = b["head"], b["tail"]
    r = max(b["r0"], b["r1"])
    cp = add(lerp(a, c, 0.3), [0, -r * 0.35, 0])
    pts = []
    for j in range(11):
        th = math.radians(25 + 310 * j / 10)
        pts.append(add(cp, [r * 0.85 * math.sin(th), r * 0.5 * math.cos(th), r * 0.35 * (0.5 + 0.5 * math.cos(th))]))
    g.tube(pts, [r * 0.12] * len(pts), "body", b["name"], flat=1.8, up=[0, 0, 1])
    g.prims[-1]["ring"] = 8


def _digits(g, b):
    """A bare hand or foot: three or four thin bones fanned from the wrist or the ankle."""
    a, c = b["head"], b["tail"]
    d = sub(c, a)
    L = length(d)
    side = norm(cross(d, [0, 0, 1])) if abs(norm(d)[2]) < 0.9 else [1, 0, 0]
    rr = (b["r0"] + b["r1"]) / 2
    n = 4 if b["role"] == "hand" else 3
    for k in range(n):
        off = (k - (n - 1) / 2) * rr * 0.55
        tip = add(add(c, mul(side, off * 1.4)), mul(norm(d), L * 0.15))
        g.tube([a, lerp(a, tip, 0.5), tip], [rr * 0.22, rr * 0.13, rr * 0.11], "body", b["name"])
        g.prims[-1]["ring"] = 6


def _spines(g):
    sp = g.s["spines"]
    crest = g.s["head"]["crest"] == "spikes"
    rows = [d for d in g.dorsal if d[3] in ("back",) or (d[3] == "neck" and crest) or (d[3] == "tail" and sp["tail"])]
    n = sp["count"] + (4 if crest and sp["count"] == 0 else 0)
    if n <= 0 or not rows or g.detail != "full" or g.s["finish"] in ("bone", "plush"):
        return
    # order them nose to tail, then spaced evenly along the line
    order = {"neck": 0, "back": 1, "tail": 2}
    rows.sort(key=lambda d: (order[d[3]], d[0][1]))
    ref = g.facts["ref"]
    for k in range(n):
        t = (k + 0.5) / n
        i = min(len(rows) - 1, int(t * len(rows)))
        p, up_r, bone, kind = rows[i]
        size = sp["size"] * ref * (0.55 + 0.45 * math.sin(math.pi * min(1.0, t * 1.3))) * (0.6 if kind == "tail" else 1.0)
        base = add(p, [0, 0, up_r * 0.82])
        shape = sp["shape"]
        if shape == "cone":
            g.cone(base, add(base, [0, size * 0.45, size]), size * 0.32, "horns", bone, flat=0.6, up=[0, 0, 1], segs=3)
        elif shape == "plate":
            g.cone(base, add(base, [0, size * 0.1, size]), size * 0.6, "horns", bone, flat=0.12, up=[0, 1, 0], segs=3)
        else:
            g.cone(add(base, [0, -size * 0.5, 0]), add(base, [0, size * 0.6, size * 0.8]), size * 0.6, "horns", bone,
                   flat=0.1, up=[0, 1, 0], segs=3)


def _plinth(g, bones, prims, scale):
    """A statue's plinth under the creature: the creature raised onto it."""
    xs, ys = [], []
    for p in prims:
        for q in (p.get("pts") or ([p["at"]] if "at" in p else [])) + [x for row in p.get("rings") or [] for x in row]:
            xs.append(q[0])
            ys.append(q[1])
    lo_x, hi_x, lo_y, hi_y = min(xs), max(xs), min(ys), max(ys)
    hgt = max(0.05, 0.08 * max(hi_x - lo_x, hi_y - lo_y))
    margin = 0.06 * max(hi_x - lo_x, hi_y - lo_y) + 0.02
    lift = lambda q: [q[0], q[1], _r(q[2] + hgt)]
    for b in bones:
        b["head"], b["tail"] = lift(b["head"]), lift(b["tail"])
    for p in prims:
        if "pts" in p:
            p["pts"] = [lift(q) for q in p["pts"]]
        if "at" in p:
            p["at"] = lift(p["at"])
        if "grid" in p:
            p["grid"] = [[lift(q) for q in row] for row in p["grid"]]
        if "rings" in p:
            p["rings"] = [[lift(q) for q in row] for row in p["rings"]]
        for k in ("a", "b"):
            if k in p:
                p[k] = lift(p[k])
    prims.append({"kind": "plinth", "part": "plinth", "lo": [_r(lo_x - margin), _r(lo_y - margin), 0.0],
                  "hi": [_r(hi_x + margin), _r(hi_y + margin), _r(hgt)], "bone": None})
    return hgt


PLANNERS = {"biped": _biped, "quadruped": _quadruped, "serpent": _serpent, "blob": _blob}


def layout(sheet, detail="full"):
    """The creature from a clean sheet: {"bones", "prims", "facts", "size", "parts", ...}, metres."""
    g = Graph(sheet, detail)
    PLANNERS[sheet["plan"]](g)
    if sheet["finish"] in RIGID:
        _rigid_pieces(g)
    _claws(g)
    _spines(g)
    # scale: the plan's size is the measure the sheet gives
    if sheet["plan"] == "biped":   # the standing height is the crown of the head (horns stand above it)
        scale = sheet["size"] / max(1e-6, g.facts["crown"][2])
    else:
        scale = sheet["size"]
    bones, prims = g.result(scale)
    facts = {k: (_pt(mul(v, scale)) if isinstance(v, list) and len(v) == 3 and not isinstance(v[0], list) else v)
             for k, v in g.facts.items() if k not in ("wing_tips",)}
    facts["ref"] = _r(g.facts["ref"] * scale)
    facts["head_radius"] = _r(g.facts.get("head_radius", 0) * scale, 5)
    facts["wing_tips"] = [_pt(mul(p, scale)) for p in g.facts.get("wing_tips", [])]
    plinth = 0.0
    if sheet["finish"] in STATUE:
        plinth = _plinth(g, bones, prims, scale)
    budget = 15000 if detail == "full" else 5000
    parts = sorted({p["part"] for p in prims})
    lo, hi = _extent(prims)
    return {"bones": bones, "prims": prims, "facts": facts, "parts": parts, "budget": budget, "detail": detail,
            "plan": sheet["plan"], "finish": sheet["finish"], "plinth": _r(plinth), "lo": lo, "hi": hi,
            "clips": list(sheet["clips"]), "colours": dict(sheet["colours"]), "size": sheet["size"],
            "ring": 20 if detail == "full" else 12}


def _extent(prims):
    lo, hi = [1e9] * 3, [-1e9] * 3
    for p in prims:
        pts = list(p.get("pts") or []) + ([p["at"]] if "at" in p else []) + [q for row in p.get("grid") or [] for q in row] \
            + [q for row in p.get("rings") or [] for q in row]
        rs = list(p.get("r") or []) if isinstance(p.get("r"), list) else [p.get("r", 0)] * len(pts)
        for q, r in zip(pts, rs + [0] * (len(pts) - len(rs))):
            for i in range(3):
                lo[i] = min(lo[i], q[i] - r)
                hi[i] = max(hi[i], q[i] + r)
        for k in ("lo", "hi"):
            if k in p:
                for i in range(3):
                    lo[i] = min(lo[i], p[k][i])
                    hi[i] = max(hi[i], p[k][i])
    return [_r(v) for v in lo], [_r(v) for v in hi]


# --- what the path offers ------------------------------------------------------------------------

def describe(sheet):
    kind = sheet["type"].replace("_", " ") if sheet["type"] != "custom" else "creature"
    what, _ = SIZE[sheet["plan"]]
    wings = {"bat": "bat-winged ", "feather": "feather-winged ", "insect": "insect-winged "}.get(sheet["wings"]["kind"], "")
    finish = {"stone": "stone statue of a ", "bronze": "bronze statue of a "}.get(sheet["finish"], "")
    article = "an" if (finish or wings or kind)[0] in "aeiou" else "a"
    return f"{article} {finish}{wings}{kind} on {PLAN_WORDS[sheet['plan']]}, {sheet['size']:g} m {what}"


def schema():
    out = {"type": f"one of: {', '.join(TYPES)}: sets the plan and its usual looks (every other field may override it)",
           "plan": {"choices": list(PLANS), "about": PLAN_WORDS},
           "finish": {"choices": list(FINISHES), "about": FINISH_WORDS},
           "style": {"choices": list(STYLES), "about": "stylised: a bigger head and eyes, thicker limbs, a shorter snout"},
           "stance": {"choices": list(STANCES), "about": "two legs only: digitigrade walks on its toes with a "
                                                         "backward-bending ankle high off the ground (a werewolf)"},
           "size": {k: f"{v[0]}, metres: {v[1][0]:g} to {v[1][2]:g} (usual {v[1][1]:g})" for k, v in SIZE.items()},
           "measures": {plan: {k: f"{about}: {r[0]:g} to {r[2]:g} (usual {r[1]:g})" for k, (r, about) in ms.items()}
                        for plan, ms in MEASURES.items()},
           "head": {"shape": list(HEADS), "snout": "snout length, share of the cranium's length, 0 to 1.8",
                    "jaw_open": "degrees, 0 to 35", "eyes": "{count 1 to 8, size 0.05 to 0.6 of the cranium, glow}",
                    "horns": "{count 0 to 6, kind " + "|".join(HORNS) + ", length 0.2 to 2.5 times the head}",
                    "ears": list(EARS), "crest": list(CRESTS), "teeth": "true or false"},
           "wings": "{kind " + "|".join(WINGS) + f", span {WING_SPAN[0]:g} to {WING_SPAN[2]:g} (tip to tip, share of the "
                    "body length on four legs, of the height on two), fingers 3 to 5}",
           "tail_tip": list(TIPS), "spines": "{count 0 to 40, size 0.005 to 0.3 of the body, shape " + "|".join(SPINE_SHAPES)
                                             + ", tail true|false}",
           "claws": "true or false", "colours": "{main, belly, accent (horns, claws, spines), eyes, membrane} as #rrggbb",
           "seed": "a whole number: another creature of the same type"}
    return out


def kinds():
    return {"types": list(TYPES), "plans": list(PLANS), "finishes": list(FINISHES), "heads": list(HEADS),
            "wings": list(WINGS)}


def key_dimension(lay):
    """What the sheet's size measures on the built model: (name, axis or 'length', value)."""
    return SIZE[lay["plan"]][0]


def _json(obj):
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=True)


PART = '''"""{what}: the {part}, built by the creature path from its sheet."""
import json

from bpy_lib import creature as cr

LAYOUT = json.loads(r\'\'\'{spec}\'\'\')


def build():
    return cr.build_part("{part}", LAYOUT)
'''

ASSEMBLY = '''"""{what}: the skeleton from the bone graph, the skin weights, the clips, and what the checks need measured."""
import json
import os

from bpy_lib import creature as cr

LAYOUT = json.loads(r\'\'\'{spec}\'\'\')


def assemble(parts):
    cr.assemble(parts, LAYOUT, os.path.join(os.path.dirname(__file__), "path_report.json"))
'''

MATERIALS = '''"""{what}: the body, eyes, horns, teeth, wings and plinth each given their material."""
import json

from bpy_lib import creature as cr

LOOK = json.loads(r\'\'\'{spec}\'\'\')


def apply(parts):
    cr.paint(parts, LOOK)
'''


def prim_triangles(p, ring, ref):
    """About how many triangles bpy_lib.creature makes for one shape (the body's share is what is left)."""
    k = p["kind"]
    if k == "tube":
        n = len(p["pts"])
        rg = p.get("ring") or (max(8, ring // 2) if max(p["r"]) < 0.05 * ref else ring)
        dense = 1 if n > 5 or n < 3 or p.get("ring") else 4
        rows = (n - 1) * dense + 1 + 3 * sum(bool(e) for e in p.get("round_ends", (True, True)))
        return rows * rg * 2 + 2 * rg
    if k == "sphere":
        s = p.get("ring") or (12 if p["r"] < 0.03 * ref else ring)
        return s * max(6, s // 2) * 2
    if k == "membrane":
        nr, nc = len(p["grid"]), len(p["grid"][0])
        return (nr - 1) * (nc - 1) * 4 + 4 * (nr + nc)
    if k == "loft":
        return len(p["rings"]) * len(p["rings"][0]) * 2
    if k == "cut":
        return 0
    if k == "box":
        return int(p.get("sides", 8)) * (8 if p.get("groove") else 4) * 2 + 4 * int(p.get("sides", 8))
    return 12


def scripts(sheet, detail="full"):
    lay = layout(sheet, detail)
    ref = lay["facts"]["ref"]
    others = sum(prim_triangles(p, lay["ring"], ref) for p in lay["prims"] if p["part"] != "body")
    if sheet["finish"] in RIGID:
        lay["body_budget"] = lay["budget"]
    else:
        lay["body_budget"] = max(3000, int((lay["budget"] - others) * 0.95))
    what = describe(sheet).replace('"', "'")
    What = what[0].upper() + what[1:]
    code = {}
    for part in lay["parts"]:
        own = {**lay, "prims": [p for p in lay["prims"] if p["part"] == part]}
        code[f"parts/{part}.py"] = PART.format(what=What, part=part, spec=_json(own))
    slim = {k: v for k, v in lay.items() if k != "prims"}
    code["assembly.py"] = ASSEMBLY.format(what=What, spec=_json(slim))
    look = {"finish": sheet["finish"], "colours": sheet["colours"], "plan": sheet["plan"],
            "glow": sheet["head"]["eyes"]["glow"], "style": sheet["style"]}
    code["materials.py"] = MATERIALS.format(what=What, spec=_json(look))
    return code


def plan_entries(sheet):
    lay = layout(sheet, "background")
    about = {"body": "the body: tubes round the bone graph merged into one skin" if sheet["finish"] not in RIGID else
             "the body: one piece per bone, each tied to its bone", "eyes": "the eyes", "horns":
             "horns, claws, spines and the tail's tip", "teeth": "the teeth", "wings": "the wings: arm, fingers and membrane",
             "plinth": "the statue's plinth"}
    return [{"name": p, "description": f"{about.get(p, p)}, built by the creature path from its sheet"} for p in lay["parts"]]


SIZE_TOL = 0.06


def checks(sheet, measure, report):
    """The creature judged from what was built: a readable outline, both sides alike, no gap at a
    joint, every part on a bone, limbs that bend at their joints, the size the sheet asks for,
    feet on the ground and the triangle limit."""
    r = report or {}
    gates, warnings = {}, list(r.get("warnings") or [])
    if not r:
        return {"warnings": ["the creature's assembly wrote no report"]}
    fill = r.get("outline") or {}
    if fill:
        ok = all(0.08 <= v <= 0.8 for v in fill.values())
        gates["readable_outline"] = {"pass": ok, "detail": "share of the bounding box the outline fills: " +
                                     ", ".join(f"{k} {v:.0%}" for k, v in fill.items()) + " (8 to 80 %)"}
    sym = r.get("symmetry")
    if sym is not None:
        lim = 0.02 * max(1e-6, r.get("ref", 1.0))
        gates["both_sides_match"] = {"pass": sym <= lim, "detail": f"left and right differ by {sym * 100:.1f} cm at "
                                                                   f"most (95th percentile; at most {lim * 100:.1f} cm)"}
    if sheet["finish"] in RIGID:
        gaps = r.get("piece_gaps") or []
        gates["no_gap_at_joints"] = {"pass": not gaps, "detail": "every piece touches the one it hangs from" if not gaps
                                     else "pieces apart from their neighbour: " + ", ".join(gaps[:6])}
    else:
        n = r.get("body_islands", 1)
        gates["no_gap_at_joints"] = {"pass": n == 1, "detail": "the body is one closed skin" if n == 1 else
                                     f"the body is {n} separate pieces: a limb or the tail does not join it"}
    if sheet["finish"] in STATUE:
        gates["statue"] = {"pass": not r.get("bones"), "detail": "a statue: one solid on its plinth, no skeleton"
                           if not r.get("bones") else "a statue was given a skeleton"}
    else:
        loose = {k: v for k, v in (r.get("unweighted") or {}).items() if v}
        gates["every_part_has_a_bone"] = {"pass": not loose and r.get("bones", 0) > 0,
                                          "detail": f"{r.get('bones', 0)} bones; every vertex follows one" if not loose
                                          else "vertices with no bone: " + ", ".join(f"{k} {v}" for k, v in loose.items())}
        bends = r.get("bends") or {}
        bad = [f"{k} ({v.get('why')})" for k, v in bends.items() if not v.get("ok")]
        if bends:
            gates["limbs_bend_at_joints"] = {"pass": not bad, "detail": f"{len(bends)} joints bent 45 degrees in a test pose"
                                             + ("; each limb follows its bone" if not bad else ": " + ", ".join(bad[:5]))}
        clips = r.get("clips") or []
        want = set(sheet["clips"])
        got = {c.get("name") for c in clips}
        gates["clips"] = {"pass": want <= got, "detail": "clips: " + ", ".join(sorted(got)) if want <= got else
                          "missing clips: " + ", ".join(sorted(want - got))}
        st = r.get("stretch") or {}
        if any(v > 2.5 for v in st.values()):
            warnings.append("the skin stretches " + ", ".join(f"{k} {v:.1f}x" for k, v in st.items()) + " in its clips")
    key = r.get("key") or {}
    if key:
        got, want = key.get("built", 0), sheet["size"]
        ok = abs(got - want) <= SIZE_TOL * want
        gates["size"] = {"pass": ok, "detail": f"{key.get('what')} {got:.2f} m (sheet {want:g} m, within {SIZE_TOL:.0%})"}
    feet = r.get("feet_gap")
    if feet is not None:
        gates["feet_on_ground"] = {"pass": feet <= 0.015 * max(1.0, sheet["size"]) + 0.003,
                                   "detail": f"the lowest foot is {feet * 100:.1f} cm off the ground"}
    tris = r.get("triangles")
    if tris is not None:
        gates["triangles"] = {"pass": tris <= 15000, "detail": f"{tris} triangles (at most 15,000)"}
    return {**gates, "warnings": warnings}
