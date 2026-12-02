"""Export options: the built-in presets (one per engine or use) and the check every options dict
passes before an export runs.

An options dict:
    formats    ["glb", "fbx", "obj", "stl", "blend"], one or more
    unit       "m" | "cm" | "mm"            the unit one number in the file stands for
    up         "Y" | "Z"                    the up axis written into the file
    pivot      "base" | "centre" | "origin" centre of the base, centre of the box, or as built
    parts      "one" | "separate"           one joined mesh, or each part its own object
    lods       subset of [0, 1, 2, 3]       full detail, half, a fifth, a twelfth (LOD_RATIOS)
    collision  "none" | "box" | "hulls"     one box, or one convex hull per large part (UCX_...)
    motion     true | false                 keep the animation
    materials  "plain" | "baked" | "procedural" | "none"
    texture    512 | 1024 | 2048 | 4096     the size of the baked pictures
    thumbnail  true | false                 copy the first turntable picture
    renders    true | false                 copy every render
    name       file name pattern with {model} and {lod}, default "{model}_{lod}"
    preset     the preset's name
"""

import re
import string

FORMATS = ("glb", "fbx", "obj", "stl", "blend")
UNITS = ("m", "cm", "mm")
UNIT_FACTOR = {"m": 1.0, "cm": 100.0, "mm": 1000.0}  # file units per metre
UPS = ("Y", "Z")
PIVOTS = ("base", "centre", "origin")
PARTS = ("one", "separate")
LODS = (0, 1, 2, 3)
LOD_RATIOS = {0: 1.0, 1: 0.5, 2: 0.2, 3: 0.08}
COLLISIONS = ("none", "box", "hulls")
MATERIALS = ("plain", "baked", "procedural", "none")
TEXTURES = (512, 1024, 2048, 4096)
DEFAULT_NAME = "{model}_{lod}"
BAD_NAME_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def _preset(name, formats, unit, up, pivot, parts, lods, collision, materials, texture, motion=True):
    return {"formats": list(formats), "unit": unit, "up": up, "pivot": pivot, "parts": parts, "lods": list(lods),
            "collision": collision, "motion": motion, "materials": materials, "texture": texture,
            "thumbnail": True, "renders": False, "name": DEFAULT_NAME, "preset": name}


BUILTIN = {
    "Unity": _preset("Unity", ["fbx"], "m", "Y", "base", "separate", [0, 1, 2], "box", "baked", 2048),
    "Unreal": _preset("Unreal", ["fbx"], "cm", "Z", "base", "separate", [0, 1, 2, 3], "hulls", "baked", 2048),
    "Godot": _preset("Godot", ["glb"], "m", "Y", "base", "separate", [0, 1, 2], "hulls", "baked", 1024),
    "Web": _preset("Web", ["glb"], "m", "Y", "centre", "one", [0], "none", "baked", 1024),
    "Blender": _preset("Blender", ["blend"], "m", "Z", "base", "separate", [0], "none", "procedural", 1024),
    "3D print": _preset("3D print", ["stl"], "mm", "Z", "base", "one", [0], "none", "none", 1024, motion=False),
}

REQUIRED = ("formats", "unit", "up", "pivot", "parts", "lods", "collision", "motion", "materials")
OPTIONAL = {"texture": 1024, "thumbnail": True, "renders": False, "name": DEFAULT_NAME, "preset": "custom"}


def builtin():
    """A copy of the built-in presets, {name: options}."""
    return {k: dict(v, formats=list(v["formats"]), lods=list(v["lods"])) for k, v in BUILTIN.items()}


def fill(options, saved=None):
    """The options with every missing key taken from the preset they name (a built-in one, else one
    of `saved`), then checked (validate). No preset named: every required key must be given."""
    if not isinstance(options, dict):
        raise ValueError("the export options must be an object")
    name = options.get("preset")
    base = {}
    if name not in (None, ""):
        if not isinstance(name, str):
            raise ValueError("preset must be a name")
        presets = {**(saved or {}), **builtin()}
        if name in presets:
            base = dict(presets[name])
        elif name != "custom":
            raise ValueError(f"there is no preset called \"{name}\"")
    return validate({**base, **options})


def _choice(options, key, allowed):
    value = options[key]
    if value not in allowed:
        raise ValueError(f"{key} must be one of: {', '.join(str(a) for a in allowed)}")
    return value


def _flag(options, key):
    value = options[key]
    if not isinstance(value, bool):
        raise ValueError(f"{key} must be true or false")
    return value


def validate(options):
    """A clean copy of the options, or ValueError with a plain message saying what is wrong."""
    if not isinstance(options, dict):
        raise ValueError("the export options must be an object")
    unknown = sorted(set(options) - set(REQUIRED) - set(OPTIONAL))
    if unknown:
        raise ValueError(f"unknown export option: {unknown[0]}")
    missing = [k for k in REQUIRED if k not in options]
    if missing:
        raise ValueError(f"missing export option: {missing[0]}")
    opts = {**OPTIONAL, **{k: v for k, v in options.items() if v is not None or k in REQUIRED}}
    clean = {}
    formats = opts["formats"]
    if not isinstance(formats, list) or not formats:
        raise ValueError("formats must list at least one of: " + ", ".join(FORMATS))
    clean["formats"] = []
    for f in formats:
        if f not in FORMATS:
            raise ValueError(f"unknown format \"{f}\"; use " + ", ".join(FORMATS))
        if f not in clean["formats"]:
            clean["formats"].append(f)
    clean["unit"] = _choice(opts, "unit", UNITS)
    clean["up"] = _choice(opts, "up", UPS)
    clean["pivot"] = _choice(opts, "pivot", PIVOTS)
    clean["parts"] = _choice(opts, "parts", PARTS)
    lods = opts["lods"]
    if not isinstance(lods, list) or not lods or any(isinstance(v, bool) or v not in LODS for v in lods):
        raise ValueError("lods must list at least one of 0, 1, 2, 3")
    clean["lods"] = sorted(set(int(v) for v in lods))
    if 0 not in clean["lods"] and {"stl", "blend"} & set(clean["formats"]):
        raise ValueError("STL and .blend are written at full detail only: include LOD 0")
    clean["collision"] = _choice(opts, "collision", COLLISIONS)
    clean["motion"] = _flag(opts, "motion")
    clean["materials"] = _choice(opts, "materials", MATERIALS)
    texture = opts["texture"]
    if isinstance(texture, bool) or texture not in TEXTURES:
        raise ValueError("texture must be one of: " + ", ".join(str(t) for t in TEXTURES))
    clean["texture"] = int(texture)
    clean["thumbnail"] = _flag(opts, "thumbnail")
    clean["renders"] = _flag(opts, "renders")
    clean["name"] = _name(opts["name"], clean["lods"])
    preset = opts["preset"]
    if not isinstance(preset, str) or not preset.strip() or len(preset.strip()) > 40:
        raise ValueError("preset must be a name of 1 to 40 characters")
    clean["preset"] = preset.strip()
    return clean


def _name(pattern, lods):
    if not isinstance(pattern, str) or not pattern.strip():
        raise ValueError("name must be a file name pattern such as {model}_{lod}")
    pattern = pattern.strip()
    if len(pattern) > 80:
        raise ValueError("name must be 80 characters or fewer")
    try:
        fields = {f for _, f, _, _ in string.Formatter().parse(pattern) if f is not None}
    except ValueError:
        raise ValueError("name has an unmatched { or }")
    if fields - {"model", "lod"}:
        raise ValueError("name may only use {model} and {lod}")
    if BAD_NAME_CHARS.search(pattern.replace("{model}", "").replace("{lod}", "")):
        raise ValueError("name cannot hold any of \\ / : * ? \" < > |")
    if len(lods) > 1 and "lod" not in fields:
        raise ValueError("name must hold {lod} when more than one LOD is exported")
    return pattern


def slug(name):
    """A preset name as a folder name: "3D print" -> "3d-print"."""
    return re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-") or "custom"
