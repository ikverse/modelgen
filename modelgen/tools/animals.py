"""Animals: free rigged and animated pack animals (the instant path) and, experimentally, a
four-legged animal no pack has, built from a sheet on a four-legged skeleton (bpy_lib.quadruped).

The packs are Quaternius's, all CC0 1.0 (see assets_cc0/animals/License.txt and CREDITS.md), one
GLB per animal under assets_cc0/animals/<pack>/ with its skeleton and clips. ANIMALS names each one,
the words that ask for it and its real size; `pick` finds the closest animal for a request, `plan`
says how it is made (colour, size), `changed` applies a change asked for in words.

    python -m modelgen.tools.animals --build    # read every pack file in Blender, write catalog.json
    python -m modelgen.tools.animals a white horse
"""

import copy
import json
import math
import re
import sys

from . import asset_catalog, car_library

ROOT = car_library.ASSETS / "animals"
CATALOG = ROOT / "catalog.json"

PACKS = {
    "quaternius_animals": {"name": "Quaternius Ultimate Animated Animal Pack",
                           "url": "https://quaternius.com/packs/ultimateanimatedanimals.html",
                           "files": "https://poly.pizza/bundle/Animated-Animal-Pack-ILAPXeUYiS"},
    "quaternius_farm": {"name": "Quaternius Farm Animal Pack", "url": "https://quaternius.com/packs/farmanimal.html",
                        "files": "https://poly.pizza/bundle/Farm-Animal-Pack-1kUvRTPLzT"},
    "quaternius_fish": {"name": "Quaternius Animated Fish Pack", "url": "https://quaternius.com/packs/animatedfish.html",
                        "files": "https://poly.pizza/bundle/Animated-Fish-Bundle-ZkGbjS8m8g"},
    "quaternius_dinosaurs": {"name": "Quaternius Animated Dinosaur Pack",
                             "url": "https://quaternius.com/packs/animateddinosaurs.html",
                             "files": "https://poly.pizza/bundle/Animated-Dinosaur-Bundle-SmoLdBLO2K"},
}

# (The dinosaur pack's triceratops is left out: its file lies on its side, the body along the up axis.)
# id (pack/file stem), the animal, its kind and group (the next candidates are its group), the words
# that ask for it, and its real size in metres: "height" standing in its idle pose (to the top of
# the head, ears or antlers) or "length" (nose to tail, or a ray's span).
_A = [
    ("quaternius_animals/Horse", "horse", "four_legged", "equine", r"horses?|stallions?|mares?|steeds?|colts?|fill(y|ies)|geldings?", {"height": 2.1}),
    ("quaternius_animals/White_Horse", "white horse", "four_legged", "equine", r"white horses?|grey horses?|gray horses?", {"height": 2.1}),
    ("quaternius_farm/Horse", "horse (farm pack)", "four_legged", "equine", "", {"height": 2.1}),
    ("quaternius_animals/Donkey", "donkey", "four_legged", "equine", r"donkeys?|burros?|asses|mules?", {"height": 1.55}),
    ("quaternius_farm/Zebra", "zebra", "four_legged", "equine", r"zebras?", {"height": 1.9}),
    ("quaternius_animals/Cow", "cow", "four_legged", "bovine", r"cows?|cattle|heifers?|dairy cows?", {"height": 1.5}),
    ("quaternius_farm/Cow", "cow (farm pack)", "four_legged", "bovine", "", {"height": 1.5}),
    ("quaternius_animals/Bull", "bull", "four_legged", "bovine", r"bulls?|ox|oxen|steers?|bullocks?", {"height": 1.6}),
    ("quaternius_animals/Deer", "deer", "four_legged", "deer", r"deers?|does?|hinds?|roe deers?|white-?tailed deers?", {"height": 1.35}),
    ("quaternius_animals/Stag", "stag", "four_legged", "deer", r"stags?|bucks?|red deers?|elks?|wapitis?|reindeers?|caribous?", {"height": 2.0}),
    ("quaternius_animals/Alpaca", "alpaca", "four_legged", "camelid", r"alpacas?|vicu(n|ñ)as?|guanacos?", {"height": 1.5}),
    ("quaternius_farm/Llama", "llama", "four_legged", "camelid", r"llamas?", {"height": 1.8}),
    ("quaternius_animals/Husky", "husky", "four_legged", "canine", r"dogs?|hounds?|huskies|husky|malamutes?|sled dogs?|sheep ?dogs?|shepherd dogs?|german shepherds?|labradors?|retrievers?", {"height": 0.8}),
    ("quaternius_animals/Shiba_Inu", "shiba inu", "four_legged", "canine", r"shiba( inu)?s?|akitas?|spitz", {"height": 0.55}),
    ("quaternius_farm/Pug", "pug", "four_legged", "canine", r"pugs?", {"height": 0.35}),
    ("quaternius_animals/Wolf", "wolf", "four_legged", "canine", r"wol(f|ves)|coyotes?|jackals?|dingos?|dingoes", {"height": 0.95}),
    ("quaternius_animals/Fox", "fox", "four_legged", "canine", r"fox(es)?|vixens?", {"height": 0.55}),
    ("quaternius_farm/Pig", "pig", "four_legged", "pig", r"pigs?|hogs?|sows?|swine|boars?|wild boars?|warthogs?", {"height": 0.9}),
    ("quaternius_farm/Sheep", "sheep", "four_legged", "sheep", r"sheep|rams?|ewes?", {"height": 1.0}),
    ("quaternius_fish/Dolphin", "dolphin", "fish", "sea_mammal", r"dolphins?|porpoises?", {"length": 2.5}),
    ("quaternius_fish/Whale", "whale", "fish", "sea_mammal", r"whales?|humpbacks?", {"length": 14.0}),
    ("quaternius_fish/Shark", "shark", "fish", "shark", r"sharks?|great whites?", {"length": 3.5}),
    ("quaternius_fish/Manta_Ray", "manta ray", "fish", "ray", r"manta( rays?)?s?|sting ?rays?|rays", {"length": 4.5}),
    ("quaternius_fish/Fish_1", "fish", "fish", "fish", r"fish(es)?|goldfish|carps?|trouts?|salmons?|bass|perch(es)?|cods?|tunas?|minnows?", {"length": 0.4}),
    ("quaternius_fish/Fish_2", "fish (second kind)", "fish", "fish", "", {"length": 0.4}),
    ("quaternius_fish/Fish_3", "fish (third kind)", "fish", "fish", "", {"length": 0.4}),
    ("quaternius_dinosaurs/T_Rex", "T. rex", "dinosaur", "dinosaur", r"dinosaurs?|dinos?|t-? ?rex|tyrannosaur(us|s)?( rex)?", {"length": 12.0}),
    ("quaternius_dinosaurs/Velociraptor", "velociraptor", "dinosaur", "dinosaur", r"velociraptors?|raptors?|deinonychus", {"length": 2.0}),
    ("quaternius_dinosaurs/Stegosaurus", "stegosaurus", "dinosaur", "dinosaur", r"stegosaur(us|s)?(es)?", {"length": 9.0}),
    ("quaternius_dinosaurs/Apatosaurus", "apatosaurus", "dinosaur", "dinosaur", r"apatosaur(us|s)?|brontosaur(us|s)?|brachiosaur(us|s)?|diplodocus|sauropods?|long-?neck(ed)? dinosaurs?", {"length": 22.0}),
    ("quaternius_dinosaurs/Parasaurolophus", "parasaurolophus", "dinosaur", "dinosaur", r"parasaurolophus|hadrosaur(us|s)?|duck-?billed dinosaurs?", {"length": 9.5}),
]
ANIMALS = [{"id": i, "pack": i.split("/")[0], "file": f"{i}.glb", "name": n, "kind": k, "group": g, "words": w,
            "size": s} for i, n, k, g, w, s in _A]
# The young and the small of an animal a pack has: that animal, at this real size.
YOUNG = {r"ponies|pony": ("quaternius_animals/Horse", 1.45), r"foals?": ("quaternius_animals/Horse", 1.4),
         r"calf|calves": ("quaternius_animals/Cow", 1.0), r"lambs?": ("quaternius_farm/Sheep", 0.6),
         r"piglets?": ("quaternius_farm/Pig", 0.35), r"pupp(y|ies)|pups?": ("quaternius_animals/Shiba_Inu", 0.35),
         r"fawns?": ("quaternius_animals/Deer", 0.9), r"cubs? fox(es)?|fox cubs?|kits?": ("quaternius_animals/Fox", 0.3),
         r"wolf cubs?|wolf pups?": ("quaternius_animals/Wolf", 0.45)}
_WORDS = [(a, re.compile(rf"\b({a['words']})\b", re.IGNORECASE)) for a in ANIMALS if a["words"]]
_YOUNG = [(re.compile(rf"\b({w})\b", re.IGNORECASE), i, hgt) for w, (i, hgt) in YOUNG.items()]


def by_id(animal_id):
    return next((a for a in ANIMALS if a["id"] == animal_id), None)


def path_of(entry):
    return ROOT / entry["file"]


def available(entry=None):
    """Whether the pack files are here (one animal's, or any)."""
    if entry is not None:
        return path_of(entry).is_file()
    return any(path_of(a).is_file() for a in ANIMALS)


def catalogue():
    """The animals with what the catalogue measured (clips, triangles, bones) when it was built."""
    try:
        measured = {e["id"]: e for e in json.loads(CATALOG.read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        measured = {}
    return [{**a, **{k: v for k, v in measured.get(a["id"], {}).items() if k not in a}} for a in ANIMALS]


def _matches(text):
    """(end, length, entry id, height or None) of every animal word in the text."""
    text = str(text or "")
    found = []
    for entry, rx in _WORDS:
        found += [(m.end(), m.end() - m.start(), entry["id"], None) for m in rx.finditer(text)]
    for rx, animal_id, height in _YOUNG:
        found += [(m.end(), m.end() - m.start(), animal_id, height) for m in rx.finditer(text)]
    return found


def pick(text):
    """The pack animal a request asks for, or None: the last animal word wins ("a dog chasing a
    fox" is a fox), a longer phrase over a shorter one ("white horse" over "horse"). Returns
    {"entry", "candidates" (ids, the chosen first, then its group), "height" (a young animal's
    size, else None)}. A colour word that names a pack's own variant takes it ("a white horse")."""
    found = _matches(text)
    if not found:
        return None
    _, _, animal_id, height = max(found, key=lambda f: (f[0], f[1]))
    entry = by_id(animal_id)
    group = [a["id"] for a in ANIMALS if a["group"] == entry["group"] and a["id"] != animal_id]
    return {"entry": entry, "candidates": [animal_id] + group, "height": height}


def plan(request, entry, size=None, height=None):
    """How one pack animal becomes the asset: its colour (a colour word recolours its coat, unless
    the animal already is that colour, as the white horse is) and its real size (a height on the
    page or in words, a young animal's height, else the animal's own)."""
    name, colour = asset_catalog.colour_in(request)
    if colour and name and name.lower() in entry["name"].lower():
        name, colour = None, None
    wanted = asset_catalog.metres(size)
    if not wanted and asset_catalog.height_in(request):
        wanted = {"height": asset_catalog.height_in(request)}
    if not wanted and height:
        wanted = {"height": height}
    real = dict(entry["size"])
    if wanted and wanted.get("height"):
        real = {"height": wanted["height"]}
    pack = PACKS[entry["pack"]]
    return {"kind": "animal", "asset": entry["id"], "name": entry["name"], "pack": entry["pack"],
            "pack_name": pack["name"], "request": str(request or ""), "colour": list(colour) if colour else None,
            "colour_name": name, "size": real, "animal_kind": entry["kind"]}


def changed(made, text):
    """The same animal with a change asked for in words: a colour ("make it black", "natural
    colour"), a height ("1.2 m tall") or bigger / smaller. What the words do not name stays."""
    new = copy.deepcopy(made)
    low = " " + " ".join(re.findall(r"[a-z0-9.]+", str(text or "").lower())) + " "
    name, colour = asset_catalog.colour_in(text)
    if colour:
        new["colour"], new["colour_name"] = list(colour), name
    elif any(f" {w} " in low for w in ("natural", "original colour", "original color", "no tint", "untinted")):
        new["colour"], new["colour_name"] = None, None
    height = asset_catalog.height_in(text)
    size = made.get("size") or {}
    key = "height" if size.get("height") else "length"
    if height:
        new["size"] = {"height": height}
    elif size.get(key) and any(f" {w} " in low for w in ("bigger", "larger", "taller", "longer")):
        new["size"] = {key: round(size[key] * 1.25, 4)}
    elif size.get(key) and any(f" {w} " in low for w in ("smaller", "shorter", "littler")):
        new["size"] = {key: round(size[key] * 0.8, 4)}
    new["request"] = f"{made.get('request', '')} | {text}".strip(" |")
    return new


def describe(made):
    """ "the horse from the Quaternius Ultimate Animated Animal Pack, recoloured black, 2.1 m tall"."""
    text = f"the {made['name']} from the {made['pack_name']}"
    if made.get("colour_name"):
        text += f", recoloured {made['colour_name']}"
    size = made.get("size") or {}
    if size.get("height"):
        text += f", {size['height']:g} m tall"
    elif size.get("length"):
        text += f", {size['length']:g} m long"
    return text


def build_step(made):
    """The Blender job step that brings the planned animal into the scene (bpy_lib.animals)."""
    entry = by_id(made["asset"])
    size = made.get("size") or {}
    return {"kind": "animal", "file": str(path_of(entry)), "name": made["name"], "height": size.get("height"),
            "length": None if size.get("height") else size.get("length"), "tint": made.get("colour"),
            "label": f"bring in the {made['name']}"}


def shown(entries=None):
    """The pack animals as the caster sees them: id, name, kind and the words that ask for each."""
    return [{"entry": {"id": a["id"], "name": a["name"], "description": f"a rigged, animated {a['name']} ({a['kind']})",
                       "categories": [a["kind"], a["group"]], "tags": [w for w in re.split(r"[|?()]+", a["words"]) if w][:12],
                       "size": a["size"], "triangles": a.get("triangles"), "style": "low poly", "library": a["pack"]}}
            for a in (entries or catalogue())]


# --- the four-legged sheet (experimental: bpy_lib.quadruped) ---------------------------------

class SheetError(ValueError):
    pass


LEG_TYPES = ("hoof", "paw", "pillar")
EAR_SHAPES = ("pointed", "round", "long")
HORN_PLACES = ("nose", "forehead", "head_side")
QUADRUPED_CLIPS = ("Idle", "Walk")
# field: (low, high, default as a share of the shoulder height, or a plain number when absolute)
_SHARE = {"body_length": (0.6, 3.5, 1.25), "body_depth": (0.25, 0.8, 0.45), "body_width": (0.15, 0.8, 0.32),
          "hip_height": (0.6, 1.3, 0.98), "neck_length": (0.0, 1.6, 0.4), "neck_thickness": (0.08, 0.6, 0.2),
          "head_length": (0.15, 1.0, 0.38), "head_depth": (0.08, 0.6, 0.2), "head_width": (0.06, 0.5, 0.16)}
_PLAIN = {"neck_raise_deg": (-20, 75, 25), "head_drop_deg": (-10, 80, 35), "snout": (0.0, 0.7, 0.4),
          "snout_taper": (0.25, 1.0, 0.6), "hump": (0.0, 0.4, 0.0)}
COLOUR_KEYS = ("body", "belly", "horns", "feet", "eyes")
DEFAULT_COLOURS = {"body": "#8a7a68", "belly": None, "horns": "#cfc4ad", "feet": "#3a332c", "eyes": "#111111"}
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _num(v, field):
    try:
        return float(v)
    except (TypeError, ValueError):
        raise SheetError(f"{field} must be a number, got {v!r}")


def _colour(v, field):
    v = str(v or "").strip()
    if _HEX.match(v):
        return v.lower()
    name, rgb = asset_catalog.colour_in(v)
    if rgb:
        return "#" + "".join(f"{round(c * 255):02x}" for c in rgb)
    raise SheetError(f"colours.{field} must be a colour like #7a6e60 or a colour name, got {v!r}")


def clean_sheet(raw):
    """A four-legged animal's sheet, checked and completed: sizes in metres, each within what a
    real four-legged animal of that shoulder height has. Returns (sheet, assumed), assumed naming
    every value filled in by default. Raises SheetError naming the field that cannot be built."""
    raw = dict(raw or {})
    assumed = []
    species = str(raw.get("species") or "").strip()
    if not species:
        raise SheetError("species is required (the animal's name, e.g. \"white rhinoceros\")")
    sh = _num(raw.get("shoulder_height"), "shoulder_height")
    if not 0.15 <= sh <= 4.5:
        raise SheetError(f"shoulder_height {sh} m is outside 0.15-4.5 m")
    out = {"species": species, "shoulder_height": round(sh, 4)}
    for key, (lo, hi, share) in _SHARE.items():
        if raw.get(key) in (None, ""):
            out[key] = round(share * sh, 4)
            assumed.append(f"{key}: {out[key]} m")
            continue
        v = _num(raw[key], key)
        if not lo * sh <= v <= hi * sh:
            raise SheetError(f"{key} {v} m is outside {lo * sh:.2f}-{hi * sh:.2f} m for a {sh} m shoulder height")
        out[key] = round(v, 4)
    for key, (lo, hi, default) in _PLAIN.items():
        if raw.get(key) in (None, ""):
            out[key] = default
            assumed.append(f"{key}: {default}")
            continue
        v = _num(raw[key], key)
        if not lo <= v <= hi:
            raise SheetError(f"{key} {v} is outside {lo}-{hi}")
        out[key] = round(v, 4)
    out["hump"] = round(out["hump"] * sh, 4)  # given as a share of the shoulder height, kept in metres
    out["weight_kg"] = None
    if raw.get("weight_kg") not in (None, ""):
        kg = _num(raw["weight_kg"], "weight_kg")
        if not 0.2 <= kg <= 12000:
            raise SheetError(f"weight_kg {kg} is outside 0.2-12000 kg")
        out["weight_kg"] = round(kg, 1)
        # the trunk as an elliptic tube of water-dense flesh: a real trunk tapers and the head, neck
        # and legs carry the rest, so the tube comes to about 0.75-1.3 x the whole animal's weight
        tube = math.pi / 4 * out["body_width"] * out["body_depth"] * out["body_length"] * 1000
        if not 0.75 <= tube / kg <= 1.3:
            k = math.sqrt(kg / tube)
            raise SheetError(
                f"body_width {out['body_width']} m and body_depth {out['body_depth']} m are too "
                f"{'thin' if tube < kg else 'thick'} for {kg:g} kg with a {out['body_length']} m trunk "
                f"(the trunk holds about {tube:.0f} kg): about body_width {out['body_width'] * k:.2f} m "
                f"and body_depth {out['body_depth'] * k:.2f} m fit that weight")
    legs = dict(raw.get("legs") or {})
    kind = str(legs.get("type") or "hoof").lower()
    if kind not in LEG_TYPES:
        raise SheetError(f"legs.type must be one of {list(LEG_TYPES)}, got {kind!r}")
    if not raw.get("legs") or not legs.get("type"):
        assumed.append("legs.type: hoof")
    up = _num(legs.get("upper_thickness") or 0.075 * sh * (1.6 if kind == "pillar" else 1.0), "legs.upper_thickness")
    low = _num(legs.get("lower_thickness") or up * (0.75 if kind == "pillar" else 0.45), "legs.lower_thickness")
    foot = _num(legs.get("foot_size") or low * (1.3 if kind == "pillar" else 1.1), "legs.foot_size")
    for f, v, lo_, hi_ in (("upper_thickness", up, 0.02, 0.25), ("lower_thickness", low, 0.01, 0.2),
                           ("foot_size", foot, 0.01, 0.3)):
        if not lo_ * sh <= v <= hi_ * sh:
            raise SheetError(f"legs.{f} {v} m (a radius) is outside {lo_ * sh:.3f}-{hi_ * sh:.3f} m")
    if low > up:
        raise SheetError("legs.lower_thickness cannot be more than legs.upper_thickness")
    out["legs"] = {"type": kind, "upper_thickness": round(up, 4), "lower_thickness": round(low, 4),
                   "foot_size": round(foot, 4)}
    tail = dict(raw.get("tail") or {})
    out["tail"] = {"length": round(_num(tail.get("length", 0.35 * sh), "tail.length"), 4),
                   "thickness": round(_num(tail.get("thickness", 0.03 * sh), "tail.thickness"), 4),
                   "tuft": bool(tail.get("tuft", False))}
    if not 0 <= out["tail"]["length"] <= 1.5 * sh:
        raise SheetError("tail.length must be between 0 and 1.5 x the shoulder height")
    ears = dict(raw.get("ears") or {})
    shape = str(ears.get("shape") or "pointed").lower()
    if shape not in EAR_SHAPES:
        raise SheetError(f"ears.shape must be one of {list(EAR_SHAPES)}")
    out["ears"] = {"length": round(_num(ears.get("length", 0.08 * sh), "ears.length"), 4),
                   "width": round(_num(ears.get("width", 0.05 * sh), "ears.width"), 4), "shape": shape}
    if not 0 <= out["ears"]["length"] <= 0.6 * sh:
        raise SheetError("ears.length must be between 0 and 0.6 x the shoulder height")
    horns = []
    for i, horn in enumerate(raw.get("horns") or []):
        horn = dict(horn or {})
        place = str(horn.get("place") or "forehead").lower()
        if place not in HORN_PLACES:
            raise SheetError(f"horns[{i}].place must be one of {list(HORN_PLACES)}")
        length = _num(horn.get("length"), f"horns[{i}].length")
        base = _num(horn.get("base") or length * 0.3, f"horns[{i}].base")
        if not 0.01 <= length <= 1.2 * sh or not 0.003 <= base <= 0.6 * length:
            raise SheetError(f"horns[{i}]: length or base radius out of range")
        horns.append({"place": place, "length": round(length, 4), "base": round(base, 4),
                      "curve_deg": max(-120.0, min(120.0, _num(horn.get("curve_deg") or 0, f"horns[{i}].curve_deg"))),
                      "forward": max(0.0, min(1.0, _num(horn.get("forward", 0.85 if place == "nose" else 0.5),
                                                       f"horns[{i}].forward")))})
    if len(horns) > 4:
        raise SheetError("at most 4 horns")
    out["horns"] = horns
    colours = {}
    for key in COLOUR_KEYS:
        given = (raw.get("colours") or {}).get(key)
        if given:
            colours[key] = _colour(given, key)
        else:
            colours[key] = DEFAULT_COLOURS[key]
            if key != "belly":
                assumed.append(f"colours.{key}: {colours[key]}")
    out["colours"] = colours
    out["clips"] = list(QUADRUPED_CLIPS)
    out["source"] = str(raw.get("source") or "")[:400]
    return out, assumed


def describe_sheet(sheet):
    """ "a white rhinoceros, 1.7 m at the shoulder, 2 horns, built on the four-legged skeleton"."""
    n = len(sheet.get("horns") or [])
    return (f"a {sheet['species']}, {sheet['shoulder_height']:g} m at the shoulder"
            + (f", {n} horn{'s' if n != 1 else ''}" if n else "") + ", built on the four-legged skeleton")


def quadruped_step(sheet):
    return {"kind": "quadruped", "sheet": sheet, "budget": 20000, "label": f"build the {sheet['species']}"}


def sheet_schema():
    """What the animal designer fills in, for its prompt."""
    return {"species": "the animal's name", "shoulder_height": "metres, at the withers (required)",
            "weight_kg": "a typical adult's weight, kg (the trunk's width and depth are checked against it)",
            **{k: f"metres (default {v[2]} x shoulder height)" for k, v in _SHARE.items()},
            **{k: f"default {v[2]}, range {v[0]} to {v[1]}" for k, v in _PLAIN.items()},
            "legs": {"type": list(LEG_TYPES), "upper_thickness": "radius, m", "lower_thickness": "radius, m",
                     "foot_size": "radius, m"},
            "tail": {"length": "m", "thickness": "radius at the root, m", "tuft": "bool"},
            "ears": {"length": "m", "width": "m", "shape": list(EAR_SHAPES)},
            "horns": [{"place": list(HORN_PLACES), "length": "m", "base": "radius, m",
                       "curve_deg": "bend backward (+) or forward (-)", "forward": "0 at the eyes to 1 at the nose tip"}],
            "colours": {k: "#rrggbb" for k in COLOUR_KEYS}, "source": "where the measurements come from"}


# --- the catalogue file ----------------------------------------------------------------------

def build():
    """Read every pack file in Blender (bpy_lib.animals.scan) and write catalog.json."""
    from . import blender
    steps = [{"kind": "animal", "scan": {a["id"]: str(path_of(a)) for a in ANIMALS if available(a)},
              "label": "read the pack animals"}]
    result = blender.run_job(steps)
    if not result.ok:
        raise RuntimeError(result.summary())
    found = result.outputs.get("animal") or {}
    rows = [{"id": a["id"], "name": a["name"], "pack": a["pack"], "kind": a["kind"], "size": a["size"],
             **found.get(a["id"], {})} for a in ANIMALS if a["id"] in found]
    CATALOG.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return rows


def main(args):
    if args[:1] == ["--build"]:
        rows = build()
        print(f"{len(rows)} animals written to {CATALOG}")
        return
    got = pick(" ".join(args))
    print(json.dumps(plan(" ".join(args), got["entry"], height=got["height"]) if got else None, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
