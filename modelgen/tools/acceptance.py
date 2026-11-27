"""The acceptance list: what a model must show, fixed before anything is built (OBJECTS_PLAN.md).

The acceptance agent writes it from the request and the research, about the real object and never
about what a kit can make: 8 to 15 features, the key sizes with where each number comes from, the
colours and the pose. It is saved with the project (acceptance.json) and copied into every version;
only the person's own words can add to it, so every version is judged against the same list.

Before the build, each item is matched to the inventory of what the sheet will build
(tools/inventory.py): an item no inventory row makes is a gap, known and shown before any render.
After the build, the sizes and colours are computed from what was measured. Nothing here runs an
agent or Blender.
"""

import json
import re
from pathlib import Path

from . import inventory

FILE = "acceptance.json"
MIN_FEATURES, MAX_FEATURES = 8, 15
AXES = ("width", "depth", "height", "length", "largest", "top")  # top: its highest point above the floor
SOURCES = ("request", "published", "photo", "typical")  # typical: the usual range of real ones of the kind
WHOLE = "whole"


class AcceptanceError(ValueError):
    """A list that cannot be checked: the message names the item, for the agent to fix."""


def _words(text, n=200):
    return " ".join(str(text or "").split())[:n]


def _num(v, what):
    try:
        out = float(v)
    except (TypeError, ValueError):
        raise AcceptanceError(f"{what} must be a number")
    if out < 0:
        raise AcceptanceError(f"{what} cannot be negative")
    return out


HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def clean(raw):
    """The list checked: {"object", "features": [{id, name, what, must}], "sizes": [{id, feature,
    axis, min, max, source, note}], "colours": [{id, feature, hex, tolerance, source}], "pose"}.
    Raises AcceptanceError naming what to fix."""
    if not isinstance(raw, dict):
        raise AcceptanceError("the acceptance list is an object with features, sizes and colours")
    feats = raw.get("features") or []
    if not (MIN_FEATURES <= len(feats) <= MAX_FEATURES):
        raise AcceptanceError(f"give {MIN_FEATURES} to {MAX_FEATURES} features the real object must show "
                              f"(you gave {len(feats)}); the pose goes in `pose`, not in the features")
    out = {"object": _words(raw.get("object"), 120) or "the model", "features": [], "sizes": [], "colours": [],
           "pose": _words(raw.get("pose"), 120)}
    seen = set()
    for i, f in enumerate(feats, 1):
        if not isinstance(f, dict) or not _words(f.get("name"), 80):
            raise AcceptanceError(f"feature {i} needs a short `name`")
        name = _words(f["name"], 80)
        if name.lower() in seen:
            raise AcceptanceError(f"feature {i}: {name!r} is listed twice")
        seen.add(name.lower())
        what = _words(f.get("what"), 240)
        if not what:
            raise AcceptanceError(f"feature {i} ({name}): say in `what` how it looks on the real thing, so it "
                                  "can be checked on a picture")
        out["features"].append({"id": i, "name": name, "what": what, "must": bool(f.get("must", True))})
    ids = {f["id"] for f in out["features"]}

    def feature_of(v, where):
        if v in (None, "", WHOLE):
            return WHOLE
        try:
            n = int(v)
        except (TypeError, ValueError):
            raise AcceptanceError(f"{where}: `feature` is a feature's number or \"whole\"")
        if n not in ids:
            raise AcceptanceError(f"{where}: there is no feature {n}")
        return n

    for i, s in enumerate(raw.get("sizes") or [], 1):
        where = f"size {i}"
        if not isinstance(s, dict):
            raise AcceptanceError(f"{where} must be an object")
        axis = str(s.get("axis") or "").lower()
        if axis not in AXES:
            raise AcceptanceError(f"{where}: `axis` is one of {', '.join(AXES)}")
        lo, hi = _num(s.get("min"), f"{where} min (metres)"), _num(s.get("max"), f"{where} max (metres)")
        if not 0 < lo <= hi:
            raise AcceptanceError(f"{where}: min and max are metres, min no bigger than max")
        source = str(s.get("source") or "").lower().split(":")[0].strip()
        if source not in SOURCES:
            raise AcceptanceError(f"{where}: `source` says where the numbers come from: one of {', '.join(SOURCES)}")
        out["sizes"].append({"id": i, "feature": feature_of(s.get("feature"), where), "axis": axis,
                             "min": round(lo, 5), "max": round(hi, 5), "source": _words(s.get("source"), 160),
                             "note": _words(s.get("note"), 160)})
    if not any(s["feature"] == WHOLE for s in out["sizes"]):
        raise AcceptanceError("give the whole object's size: at least one size with feature \"whole\"")
    for i, c in enumerate(raw.get("colours") or [], 1):
        where = f"colour {i}"
        if not isinstance(c, dict) or not HEX.match(str(c.get("hex") or "")):
            raise AcceptanceError(f"{where}: `hex` is #rrggbb")
        tol = c.get("tolerance", 0.12)
        out["colours"].append({"id": i, "feature": feature_of(c.get("feature"), where), "hex": str(c["hex"]).upper(),
                               "tolerance": max(0.04, min(0.4, _num(tol, f"{where} tolerance"))),
                               "source": _words(c.get("source"), 160)})
    if not out["colours"]:
        raise AcceptanceError("give the main colours, each with the feature it is on")
    if out["pose"]:  # how it stands is a feature too: every critic marks it, nothing builds it as a piece
        out["features"].append({"id": len(out["features"]) + 1, "name": "pose as asked", "what": out["pose"],
                                "must": True, "kind": "pose"})
    return out


def add_items(listing, extra):
    """The list with the person's own extra items added at the end (their words can add to it;
    nothing else can). extra: features [{name, what}] and sizes/colours as in clean."""
    base = json.loads(json.dumps(listing))
    start = len(base["features"])
    for i, f in enumerate(extra.get("features") or [], start + 1):
        base["features"].append({"id": i, "name": _words(f.get("name"), 80), "what": _words(f.get("what"), 240),
                                 "must": True, "added": True})
    for key in ("sizes", "colours"):
        for item in extra.get(key) or []:
            base[key].append({**item, "id": len(base[key]) + 1, "added": True})
    return base


def save(folder, listing):
    Path(folder).mkdir(parents=True, exist_ok=True)
    (Path(folder) / FILE).write_text(json.dumps(listing, indent=1, ensure_ascii=False), encoding="utf-8")


def load(folder):
    f = Path(folder) / FILE
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None
    except ValueError:
        return None


# --- matching the list to what the sheet builds ---------------------------------------------------

HOWS = ("built", "cannot")


def clean_mapping(raw, listing, rows):
    """Each feature matched to the inventory rows that make it: [{feature, how, makes, note}].
    `built` must name at least one row of the inventory; `cannot` says what the kit lacks. Raises
    AcceptanceError naming the feature."""
    names = set(inventory.names(rows))
    by_id = {}
    for m in raw or []:
        if not isinstance(m, dict):
            continue
        try:
            fid = int(m.get("feature"))
        except (TypeError, ValueError):
            continue
        how = str(m.get("how") or "").lower()
        if how not in HOWS:
            raise AcceptanceError(f"feature {fid}: `how` is built or cannot")
        makes = [str(n) for n in m.get("makes") or []]
        unknown = [n for n in makes if n not in names]
        if unknown:
            raise AcceptanceError(f"feature {fid}: {unknown} are not built by this sheet; name rows of the "
                                  f"inventory exactly: {sorted(names)}")
        if how == "built" and not makes:
            raise AcceptanceError(f"feature {fid}: `built` names the inventory rows that make it")
        by_id[fid] = {"feature": fid, "how": how, "makes": makes if how == "built" else [],
                      "note": _words(m.get("note"), 200)}
    for f in listing["features"]:
        if f.get("kind") == "pose":  # the pose is judged by eye: no inventory row makes it
            by_id[f["id"]] = {"feature": f["id"], "how": "built", "makes": [], "note": "judged by eye"}
    missing = [f["id"] for f in listing["features"] if f["id"] not in by_id]
    if missing:
        raise AcceptanceError(f"answer every feature: missing {missing}")
    return [by_id[f["id"]] for f in listing["features"]]


def gaps(listing, mapping):
    """The features the sheet does not build, in words: [{feature, name, note}]."""
    names = {f["id"]: f["name"] for f in listing["features"]}
    return [{"feature": m["feature"], "name": names[m["feature"]], "note": m.get("note") or ""}
            for m in mapping or [] if m["how"] == "cannot"]


# --- after the build: sizes, colours, presence, computed ---------------------------------------

def _rows_of(fid, mapping, rows):
    want = set()
    for m in mapping or []:
        if m["feature"] == fid:
            want.update(m["makes"])
    return [r for r in rows if r["name"] in want]


def _box(rows):
    """(size, top) of the box round the rows' pieces: its [width, depth, height] and its highest z."""
    boxed = [r for r in rows if r.get("lo") and r.get("hi")]
    if not boxed:
        return None
    lo = [min(r["lo"][i] for r in boxed) for i in range(3)]
    hi = [max(r["hi"][i] for r in boxed) for i in range(3)]
    return [hi[i] - lo[i] for i in range(3)] + [hi[2]]


def _along(size, axis, front_back="y"):
    """A box's size along an axis word: width is x, depth y, height z, length the longest flat side,
    top the box's highest point above the floor (the whole model's: its height)."""
    w, d, h = size[:3]
    top = size[3] if len(size) > 3 else h
    return {"width": w, "depth": d, "height": h, "length": max(w, d), "largest": max(size[:3]), "top": top}[axis]


def measured_sizes(listing, mapping, rows, whole_size):
    """Each size of the list against what was built: [{id, feature, axis, min, max, built, credit,
    off}] where credit is 1 inside the range, falling to 0 at 25 % outside it; built None when the
    feature has no measured box."""
    out = []
    for s in listing.get("sizes") or []:
        made = [] if s["feature"] == WHOLE else _rows_of(s["feature"], mapping, rows)
        box = list(whole_size) if s["feature"] == WHOLE else _box(made)
        if not box or not all(v is not None for v in box):
            if made:  # built, but its own box is not known (a car's detail, a person's garment): judged by eye
                out.append({**s, "built": None, "credit": None, "off": "built but not measurable: judged by eye"})
            else:
                out.append({**s, "built": None, "credit": 0.0, "off": "not measured: the feature is not built"})
            continue
        built = _along(box, s["axis"])
        if s["min"] - 1e-4 <= built <= s["max"] + 1e-4:
            credit, off = 1.0, ""
        else:
            edge = s["min"] if built < s["min"] else s["max"]
            share = abs(built - edge) / max(1e-6, edge)
            credit = max(0.0, 1.0 - share / 0.25)
            off = f"{'short' if built < s['min'] else 'long'} by {share * 100:.0f}%"
        out.append({**s, "built": round(built, 4), "credit": round(credit, 3), "off": off})
    return out


def measured_colours(listing, mapping, rows, colours_by_surface=None):
    """Each colour of the list against the colours the built features really wear (the version's
    material report wins over the sheet's colours): [{id, feature, hex, built, distance, credit}]."""
    out = []
    every = [r.get("colour") for r in rows if r.get("colour")]
    for c in listing.get("colours") or []:
        mine = rows if c["feature"] == WHOLE else _rows_of(c["feature"], mapping, rows)
        worn = []
        for r in mine:
            real = (colours_by_surface or {}).get(r.get("surface"))
            if real or r.get("colour"):
                worn.append(real or r["colour"])
        if c["feature"] == WHOLE and not worn:
            worn = every
        if not worn:
            out.append({**c, "built": None, "distance": None, "credit": 0.0})
            continue
        best = min(worn, key=lambda h: inventory.contrast(h, c["hex"]) or 1.0)
        dist = inventory.contrast(best, c["hex"]) or 0.0
        credit = 1.0 if dist <= c["tolerance"] else max(0.0, 1.0 - (dist - c["tolerance"]) / 0.3)
        out.append({**c, "built": best, "distance": round(dist, 3), "credit": round(credit, 3)})
    return out


def presence(listing, mapping, rows):
    """Each feature by what the inventory says: built and readable, built but too small or faint to
    read, or not built. [{feature, name, built, reads, rows, why}]."""
    merged = {r["name"]: r for r in inventory.merged(rows)}
    out = []
    for f in listing["features"]:
        if f.get("kind") == "pose":  # built by the sheet's pose, judged by eye
            out.append({"feature": f["id"], "name": f["name"], "built": True, "reads": True, "rows": ["pose"]})
            continue
        made = [merged[n] for m in mapping or [] if m["feature"] == f["id"] for n in m["makes"] if n in merged]
        reads = any(r.get("reads", True) for r in made)
        why = "; ".join(sorted({r.get("why") for r in made if r.get("why")}))
        out.append({"feature": f["id"], "name": f["name"], "built": bool(made), "reads": bool(made) and reads,
                    "rows": [r["name"] for r in made], **({"why": why} if why and not reads else {})})
    return out


def table(listing, mapping, rows, whole_size, colours_by_surface=None):
    """Everything computed for a version: presence, sizes and colours, as saved in features.json
    and shown to the designer, the critic and the person."""
    return {"presence": presence(listing, mapping, rows),
            "sizes": measured_sizes(listing, mapping, rows, whole_size),
            "colours": measured_colours(listing, mapping, rows, colours_by_surface)}


def size_gate(tab, tolerance=0.05):
    """The correct_size gate from the list's whole-object sizes: every one inside its real range
    (within `tolerance` of it). None when the list gives none. A path whose spec takes its size from
    the model itself (a vehicle) can only be held to its real size this way."""
    whole = [s for s in (tab or {}).get("sizes") or [] if s["feature"] == WHOLE and s["built"] is not None]
    if not whole:
        return None
    bad = [f"{s['axis']} {s['built']:.3f} m (real {s['min']:g} to {s['max']:g} m)" for s in whole
           if not s["min"] * (1 - tolerance) <= s["built"] <= s["max"] * (1 + tolerance)]
    return {"pass": not bad, "detail": "the overall size is inside the real range" if not bad
            else "outside the real size: " + "; ".join(bad)}


def measured_score(tab):
    """One number for how close a version is to its list from the measurements alone (0-100): what
    a further round must raise. Presence counts 2, sizes 2, colours 1."""
    pres = tab.get("presence") or []
    p = sum(1.0 if x["reads"] else 0.5 if x["built"] else 0.0 for x in pres) / max(1, len(pres))
    sizes = [x for x in tab.get("sizes") or [] if x["credit"] is not None]
    s = sum(x["credit"] for x in sizes) / len(sizes) if sizes else 1.0
    cols = [x for x in tab.get("colours") or [] if x["credit"] is not None]
    c = sum(x["credit"] for x in cols) / len(cols) if cols else 1.0
    return round(100.0 * (2 * p + 2 * s + c) / 5, 1)


def off_list(tab):
    """What the measurements show is off, in words for the designer: sizes outside their range,
    colours off, features not built. [] when everything measured matches."""
    out = []
    for s in tab.get("sizes") or []:
        if s["credit"] is not None and s["credit"] < 1.0:
            what = "the whole model" if s["feature"] == WHOLE else f"feature {s['feature']}"
            got = f"{s['built']:.3f} m" if s["built"] is not None else "nothing built"
            out.append(f"size {s['id']}: {what} {s['axis']} is {got}; the real range is {s['min']:g} to "
                       f"{s['max']:g} m ({s['source']})")
    for c in tab.get("colours") or []:
        if c["credit"] < 1.0:
            what = "the whole model" if c["feature"] == WHOLE else f"feature {c['feature']}"
            out.append(f"colour {c['id']}: {what} wears {c['built'] or 'no colour'}; it should be {c['hex']}")
    for p in tab.get("presence") or []:
        if not p["built"]:
            out.append(f"feature {p['feature']} ({p['name']}): not built")
    return out


def lines(listing):
    """The list as numbered lines for an agent's prompt."""
    out = [f"Object: {listing.get('object')}", "Features:"]
    out += [f"{f['id']}. {f['name']}: {f['what']}" + ("" if f.get("must", True) else " (nice to have)")
            for f in listing["features"]]
    out.append("Sizes (metres):")
    out += [f"S{s['id']}. {'the whole model' if s['feature'] == WHOLE else 'feature ' + str(s['feature'])} "
            f"{s['axis']} {s['min']:g} to {s['max']:g} ({s['source']})" for s in listing.get("sizes") or []]
    out.append("Colours:")
    out += [f"C{c['id']}. {'the whole model' if c['feature'] == WHOLE else 'feature ' + str(c['feature'])} "
            f"{c['hex']} ({c['source']})" for c in listing.get("colours") or []]
    if listing.get("pose"):
        out.append(f"Pose: {listing['pose']}")
    return out


SCHEMA = {
    "type": "object",
    "properties": {
        "object": {"type": "string", "description": "what the real object is, in a few words"},
        "features": {"type": "array", "minItems": MIN_FEATURES, "maxItems": MAX_FEATURES, "items": {
            "type": "object", "properties": {
                "name": {"type": "string", "description": "a short name (\"bucket linkage\", \"turned legs\")"},
                "what": {"type": "string", "description": "how it looks on the real thing, enough to check it "
                                                          "on a picture"},
                "must": {"type": "boolean", "description": "false only for a feature that is nice to have"}},
            "required": ["name", "what"]}},
        "sizes": {"type": "array", "items": {"type": "object", "properties": {
            "feature": {"description": "the feature's number, or \"whole\" for the whole object"},
            "axis": {"type": "string", "enum": list(AXES),
                     "description": "width (left to right), depth (front to back), height (its own height), length "
                                    "(its longer flat side), largest, or top (how high its highest point stands above "
                                    "the floor: a cab roof at 3 m). A feature is measured on the box round ALL the "
                                    "pieces that make it (both tracks together): for one of a pair, give the pair's "
                                    "span or list that piece as a feature of its own"},
            "min": {"type": "number"}, "max": {"type": "number"},
            "source": {"type": "string", "description": "request, published (name the page), photo (which), or "
                                                        "typical (the usual range of real ones)"},
            "note": {"type": "string"}}, "required": ["feature", "axis", "min", "max", "source"]}},
        "colours": {"type": "array", "items": {"type": "object", "properties": {
            "feature": {"description": "the feature's number, or \"whole\""},
            "hex": {"type": "string"}, "tolerance": {"type": "number"},
            "source": {"type": "string"}}, "required": ["feature", "hex", "source"]}},
        "pose": {"type": "string", "description": "how it stands or is posed, when the request says"}},
    "required": ["object", "features", "sizes", "colours"]}

MAPPING_SCHEMA = {
    "type": "array", "items": {"type": "object", "properties": {
        "feature": {"type": "integer"}, "how": {"type": "string", "enum": list(HOWS)},
        "makes": {"type": "array", "items": {"type": "string"},
                  "description": "the inventory rows that make it, named exactly"},
        "note": {"type": "string", "description": "for cannot: what the kit lacks"}},
        "required": ["feature", "how"]}}
