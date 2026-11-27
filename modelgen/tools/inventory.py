"""What a build made, by name: the inventory the acceptance list is checked against.

Every way of building a model (the sheet paths, the car builder, the character path, the mechanism
tools) says here what its code builds from a sheet, before Blender runs: one row per feature with
how many pieces make it, where it is, how big, which surface it wears and that surface's colour.
A path's builder names a group of pieces with a `feature` word on each piece (Model.tag / Build.tag);
pieces nobody named are grouped by their part and surface, so nothing built is left out. A builder
can also note a feature that is a shape inside a piece, not a piece of its own (a blade's fuller,
a cushion's crown), with the numbers that make it (`note`).

The critic may only call a feature missing when no row here makes it; a row that is small, shallow
or the colour of what it sits on is marked `reads: false`, which is a fault of the kit, not a
missing part. Nothing here runs Blender.
"""

import math

SMALL = 0.006      # a feature whose biggest side is under this share of the model's diagonal may not read
FAINT = 0.10       # nor one whose colour is this close (0-1, largest channel) to what it sits on
SHALLOW = 0.0025   # nor a relief shallower than this share of the model's diagonal


def hexa(colour):
    """A 0-1 picker colour as #RRGGBB; a hex string stays as it is; None for anything else."""
    if isinstance(colour, str):
        return colour.upper() if colour.startswith("#") and len(colour) == 7 else None
    try:
        return "#" + "".join(f"{max(0, min(255, round(float(c) * 255))):02X}" for c in list(colour)[:3])
    except (TypeError, ValueError):
        return None


def channels(colour):
    h = hexa(colour)
    return [int(h[i:i + 2], 16) / 255.0 for i in (1, 3, 5)] if h else None


def contrast(a, b):
    """How far two colours are apart, 0 to 1 (the largest channel step); None when one is unknown."""
    a, b = channels(a), channels(b)
    return round(max(abs(x - y) for x, y in zip(a, b)), 3) if a and b else None


def _triples(obj, out):
    if isinstance(obj, (list, tuple)):
        if len(obj) == 3 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in obj):
            out.append([float(v) for v in obj])
        else:
            for v in obj:
                _triples(v, out)
    elif isinstance(obj, dict):
        for v in obj.values():
            _triples(v, out)


def piece_box(pc):
    """(lo, hi) of one piece from its own numbers, or None. Exact for boxes, cylinders, balls, soft
    forms and lofts; close for turned and kit pieces."""
    k = pc.get("kind") or pc.get("k")
    pts = []
    if k in ("box", "soft") and pc.get("centre") and pc.get("size"):
        c, s = pc["centre"], pc["size"]
        pts = [[c[i] - s[i] / 2 for i in range(3)], [c[i] + s[i] / 2 for i in range(3)]]
    elif k == "box" and pc.get("c") and pc.get("s"):
        c, s = pc["c"], pc["s"]
        pts = [[c[i] - s[i] / 2 for i in range(3)], [c[i] + s[i] / 2 for i in range(3)]]
    elif k == "cyl":
        r = max(pc.get("r", 0), pc.get("r1", pc.get("r", 0)))
        pts = [[q[i] + s * r for i in range(3)] for q in (pc["p0"], pc["p1"]) for s in (-1, 1)]
    elif k == "ball":
        c, r = pc["centre"], pc["radii"]
        pts = [[c[i] - r[i] for i in range(3)], [c[i] + r[i] for i in range(3)]]
    elif k == "lathe" and pc.get("profile") and pc.get("base"):
        r = max(p[0] for p in pc["profile"])
        zs = [p[1] for p in pc["profile"]]
        axis = str(pc.get("axis", "z"))
        sign, ax = (-1 if axis.startswith("-") else 1), "xyz".index(axis[-1])
        for z in (min(zs), max(zs)):
            for s in (-1, 1):
                p = list(pc["base"])
                p[ax] += sign * z
                for j in range(3):
                    if j != ax:
                        p[j] += s * r
                pts.append(p)
    elif k == "prism" and pc.get("outline"):
        au, av, aw = {"yz": (1, 2, 0), "xz": (0, 2, 1), "xy": (0, 1, 2)}[pc["plane"]]
        for u, v in pc["outline"]:
            for w in (pc["a0"], pc["a1"]):
                q = [0.0, 0.0, 0.0]
                q[au], q[av], q[aw] = u, v, w
                pts.append(q)
    elif k == "tube" and pc.get("points"):
        r = pc.get("radius", 0)
        pts = [[q[i] + s * r for i in range(3)] for q in pc["points"] for s in (-1, 1)]
    elif k == "kit":
        if not pc.get("bounds"):
            return None  # a kit piece's box is only known once it is built (measured: with_measured)
        pts = list(pc["bounds"])
    elif k == "wheel" and pc.get("at"):
        a, r = pc["at"], pc["args"]["radius"]
        w = pc["args"]["width"]
        pts = [[a[0] - w, a[1] - r, a[2] - r], [a[0] + w, a[1] + r, a[2] + r]]
    elif k in ("body", "hood") and pc.get("move"):
        m, a = pc["move"], pc["args"]
        pts = [[m[0] - a["width"] / 2, m[1] - a["length"] / 2, m[2]],
               [m[0] + a["width"] / 2, m[1] + a["length"] / 2, m[2] + a["height"]]]
    else:
        _triples({k_: v for k_, v in pc.items() if k_ not in ("rot", "step", "swell", "f")}, pts)
    if not pts:
        return None
    return ([min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)])


def _slot(pc):
    return pc.get("slot") or (pc.get("args") or {}).get("slot") or pc.get("fn") or pc.get("kind") or pc.get("k")


def _row(name, part, slot, boxes, count, paint, named, note=None):
    lo = [min(b[0][i] for b in boxes) for i in range(3)] if boxes else None
    hi = [max(b[1][i] for b in boxes) for i in range(3)] if boxes else None
    spec = (paint or {}).get(slot) or {}
    row = {"name": name, "part": part, "surface": slot, "pieces": count, "named": bool(named)}
    if lo:
        row.update(lo=[round(v, 4) for v in lo], hi=[round(v, 4) for v in hi],
                   size=[round(hi[i] - lo[i], 4) for i in range(3)])
        each = [[b[1][i] - b[0][i] for i in range(3)] for b in boxes]
        row["piece_size"] = [round(max(e[i] for e in each), 4) for i in range(3)]
    if spec:
        row["finish"] = spec.get("kind")
        if hexa(spec.get("color")):
            row["colour"] = hexa(spec.get("color"))
        if spec.get("roughness") is not None:
            row["roughness"] = spec["roughness"]
    if note:
        row["numbers"] = note
    return row


def of_layout(lay):
    """The inventory of a layout whose parts are lists of pieces (prop, furniture, device, vehicle):
    one row per named feature and, for the pieces nobody named, one per part and surface."""
    paint = lay.get("paint") or {}
    found = {}
    for part, p in (lay.get("parts") or {}).items():
        for pc in p.get("pieces") or []:
            name = pc.get("feature")
            slot = _slot(pc)
            key = (name or str(part).replace("_", " "), part, slot, bool(name))
            entry = found.setdefault(key, {"boxes": [], "count": 0})
            entry["count"] += 1
            box = piece_box(pc)
            if box:
                entry["boxes"].append(box)
    rows = [_row(name, part, slot, e["boxes"], e["count"], paint, named) for (name, part, slot, named), e in found.items()]
    for n in lay.get("features") or []:  # shapes inside a piece, noted by the builder with their numbers
        rows.append({"name": n["name"], "part": n.get("part"), "surface": n.get("surface"), "pieces": 0, "named": True,
                     "numbers": {k: v for k, v in n.items() if k not in ("name", "part", "surface")},
                     **({"colour": hexa((paint.get(n.get("surface")) or {}).get("color"))}
                        if hexa((paint.get(n.get("surface")) or {}).get("color")) else {})})
    return finish(rows, lay)


def _diagonal(rows, lay=None):
    size = (lay or {}).get("size") or ((lay or {}).get("facts") or {}).get("size")
    if not size:
        los = [r["lo"] for r in rows if r.get("lo")]
        his = [r["hi"] for r in rows if r.get("hi")]
        if not los:
            return 0.0
        size = [max(h[i] for h in his) - min(l[i] for l in los) for i in range(3)]
    return math.sqrt(sum(float(v) ** 2 for v in size[:3]))


def finish(rows, lay=None):
    """Each row told whether it can be seen: its contrast with the biggest surface of its part, and
    `reads` false when it is too small, too shallow or too close in colour to show in a render."""
    diag = _diagonal(rows, lay)
    ground = {}
    for r in rows:  # the biggest coloured row of each part is what the others sit on
        if r.get("colour") and r.get("size"):
            big = max(r["size"])
            if big > ground.get(r["part"], (0, None))[0]:
                ground[r["part"]] = (big, r["colour"])
    for r in rows:
        why = []
        base = ground.get(r.get("part"), (0, None))[1]
        if r.get("colour") and base and r["colour"] != base:
            r["contrast"] = contrast(r["colour"], base)
        own = r.get("piece_size") or r.get("size")
        if own and diag and max(own) < SMALL * diag:
            why.append(f"its pieces are at most {max(own) * 1000:.0f} mm on a {diag:.2f} m model")
        depth = (r.get("numbers") or {}).get("depth")
        if depth is not None and diag and float(depth) < SHALLOW * diag:
            why.append(f"it is {float(depth) * 1000:.1f} mm deep")
        if r.get("contrast") is not None and r["contrast"] < FAINT and own and diag and max(own) < 0.05 * diag:
            why.append(f"its colour {r['colour']} is close to the {base} it sits on")
        r["reads"] = not why
        if why:
            r["why"] = "; ".join(why)
    return rows


def plain(name, count=1, part=None, colour=None, numbers=None, size=None):
    """A row for a feature known from a sheet, not from pieces (a building's windows, a person's coat)."""
    row = {"name": name, "part": part, "surface": None, "pieces": int(count), "named": True, "reads": True}
    if hexa(colour):
        row["colour"] = hexa(colour)
    if numbers:
        row["numbers"] = numbers
    if isinstance(size, (list, tuple)) and len(size) == 3:
        row["size"] = [round(float(v), 4) for v in size]
    return row


def names(rows):
    return sorted({r["name"] for r in rows or []})


def find(rows, name):
    return [r for r in rows or [] if r["name"] == name]


def with_measured(rows, measured):
    """The rows with each feature's box as Blender measured it on its own pieces (measure.json's
    `features`, bpy_lib/features.py), which wins over the box worked out from the numbers; then each
    row is told again whether it can be seen."""
    boxes = {}
    for m in measured or []:
        key = (m.get("name"), m.get("part"))
        old = boxes.get(key)
        if old is None:
            boxes[key] = {"lo": list(m["lo"]), "hi": list(m["hi"])}
        else:
            old["lo"] = [min(a, b) for a, b in zip(old["lo"], m["lo"])]
            old["hi"] = [max(a, b) for a, b in zip(old["hi"], m["hi"])]
    out = []
    for r in rows or []:
        r = dict(r)
        got = boxes.get((r["name"], r.get("part")))
        if got and r.get("pieces"):
            r["lo"], r["hi"] = [round(v, 4) for v in got["lo"]], [round(v, 4) for v in got["hi"]]
            r["size"] = [round(b - a, 4) for a, b in zip(got["lo"], got["hi"])]
            r.setdefault("piece_size", r["size"])
            if not any(r["piece_size"]):
                r["piece_size"] = r["size"]
            r["measured"] = True
        r.pop("reads", None)
        r.pop("why", None)
        r.pop("contrast", None)
        out.append(r)
    return finish(out)


def merged(rows):
    """One row per feature name: the pieces of a feature spread over several parts or surfaces (the
    wheels of every wheelset) counted together, its box the box round all of them, every colour it
    wears listed. What the acceptance check and the critic read."""
    out = {}
    for r in rows or []:
        m = out.get(r["name"])
        if m is None:
            m = out[r["name"]] = {"name": r["name"], "pieces": 0, "parts": [], "surfaces": [], "colours": [],
                                  "reads": True}
        m["pieces"] += int(r.get("pieces") or 0)
        for key, val in (("parts", r.get("part")), ("surfaces", r.get("surface")), ("colours", r.get("colour"))):
            if val and val not in m[key]:
                m[key].append(val)
        if r.get("lo"):
            m["lo"] = [min(a, b) for a, b in zip(m.get("lo", r["lo"]), r["lo"])]
            m["hi"] = [max(a, b) for a, b in zip(m.get("hi", r["hi"]), r["hi"])]
            m["size"] = [round(b - a, 4) for a, b in zip(m["lo"], m["hi"])]
        if r.get("numbers"):
            m.setdefault("numbers", {}).update(r["numbers"])
        if r.get("reads") is False and m["reads"]:  # the biggest of its pieces decides; one that reads is enough
            m["reads"] = any(x.get("reads") is not False for x in rows if x["name"] == r["name"])
            if not m["reads"]:
                m["why"] = r.get("why")
        if r.get("contrast") is not None:
            m["contrast"] = max(m.get("contrast", 0.0), r["contrast"])
    return list(out.values())


def colours(rows):
    """{surface: #RRGGBB} over every row that wears a known colour."""
    out = {}
    for r in rows or []:
        if r.get("surface") and r.get("colour"):
            out.setdefault(r["surface"], r["colour"])
    return out


# --- kinds whose layouts are not lists of pieces: rows from the sheet and the layout's own facts -----

def _count_by(items, key):
    out = {}
    for it in items or []:
        k = it.get(key) if isinstance(it, dict) else it
        out[k] = out.get(k, 0) + 1
    return out


def building(sheet, facts):
    """A building's features from its layout's facts: its masses and roofs, windows and doors by
    kind with their sizes, bays, plinth, landmarks and the style's ornament."""
    mats = {k: (v or {}).get("color") for k, v in (sheet.get("materials") or {}).items()}
    rows = []
    for m in sheet.get("masses") or []:
        rows.append(plain(f"{m.get('role', 'main')} mass ({m.get('name')})", part="walls", colour=mats.get("wall"),
                          numbers={"storeys": m.get("storeys"), "size": m.get("size"), "shape": m.get("shape")}))
    for r in facts.get("roofs") or []:
        rows.append(plain(f"{r.get('kind')} roof", part="roof", colour=mats.get("roof"),
                          numbers={k: r.get(k) for k in ("pitch", "eaves", "parapet") if r.get(k) is not None}))
    for kind, n in _count_by(facts.get("windows"), "kind").items():
        sizes = [(w.get("w"), w.get("h")) for w in facts["windows"] if w.get("kind") == kind]
        w, h = sizes[0]
        rows.append(plain(f"{kind} windows", count=n, part="windows", colour=mats.get("frame"),
                          numbers={"width": w, "height": h, "with_sills": any(x.get("sill") for x in facts["windows"]),
                                   "reveal": facts["windows"][0].get("reveal")}))
    for kind, n in _count_by(facts.get("doors"), "kind").items():
        d = next(x for x in facts["doors"] if x.get("kind") == kind)
        rows.append(plain(f"{kind} door", count=n, part="doors", colour=mats.get("door"),
                          numbers={"width": d.get("w"), "height": d.get("h"), "steps": d.get("step"),
                                   "shape": d.get("shape")}))
    bays = facts.get("bays") or []
    if bays:
        rows.append(plain("bays and piers", count=sum(int(b.get("count") or 0) for b in bays), part="walls",
                          numbers={"pier": bays[0].get("pier")}))
    if (facts.get("plinth") or {}).get("height"):
        rows.append(plain("plinth", part="trim", colour=mats.get("plinth"), numbers=facts["plinth"]))
    for name in facts.get("landmarks") or []:
        rows.append(plain(str(name).replace("_", " "), part="landmarks", colour=mats.get("dome") or mats.get("roof")))
    for name in facts.get("features") or []:
        rows.append(plain(str(name).replace("_", " "), part="trim", colour=mats.get("trim")))
    feats = sheet.get("features") or {}
    for name, on in (feats.items() if isinstance(feats, dict) else ((f, True) for f in feats)):
        label = str(name).replace("_", " ")
        if on and not isinstance(on, (int, float)) or on is True:
            if label not in names(rows):
                rows.append(plain(label, part="features"))
    for lm in sheet.get("landmarks") or []:
        if isinstance(lm, dict) and lm.get("kind"):
            row = find(rows, str(lm["kind"]).replace("_", " "))
            numbers = {k: v for k, v in lm.items() if k not in ("kind", "on", "at")}
            if row:
                row[0]["numbers"] = numbers
            else:
                rows.append(plain(str(lm["kind"]).replace("_", " "), part="landmarks", numbers=numbers))
    if facts.get("size"):
        rows.append(plain("whole building", part=None, size=facts["size"]))
    return rows


CREATURE_PARTS = {"body": "body", "eyes": "eyes", "teeth": "teeth", "mouth": "mouth", "wings": "wings",
                  "plinth": "plinth", "frame": "frame and joints", "accent": "accent plates", "core": "glowing core"}


def creature(sheet, lay):
    """A creature's features from its layout's pieces (prims) and its sheet: the body, head, horns,
    claws, spines, teeth, eyes, wings and tail tip, with the sheet's measures and colours."""
    colours_ = sheet.get("colours") or {}
    rows, groups = [], {}
    for p in lay.get("prims") or []:
        part, bone = p.get("part"), str(p.get("bone") or "")
        if part == "horns":
            name = ("claws" if bone.startswith(("hand", "foot")) else "horns" if bone == "head" else "spines")
        elif part == "cut":
            continue
        else:
            name = CREATURE_PARTS.get(part, str(part).replace("_", " "))
        if p.get("kind") == "cut":
            continue
        groups[name] = groups.get(name, 0) + 1
    for name, n in groups.items():
        colour = colours_.get({"body": "main", "eyes": "eyes", "wings": "membrane", "horns": "accent",
                               "claws": "accent", "spines": "accent", "teeth": "accent"}.get(name, "main"))
        rows.append(plain(name, count=n, part=name, colour=colour))
    head = sheet.get("head") or {}
    if head.get("horns", {}).get("count"):
        rows.append(plain(f"{head['horns'].get('kind')} horns ({head['horns']['count']})", part="horns",
                          colour=colours_.get("accent"), numbers=head["horns"]))
    if sheet.get("tail_tip") and sheet.get("tail_tip") != "none":
        rows.append(plain(f"{sheet['tail_tip']} tail tip", part="body", colour=colours_.get("main")))
    if sheet.get("wings") and (sheet["wings"] or {}).get("kind") not in (None, "none"):
        rows.append(plain(f"{sheet['wings'].get('kind')} wings", part="wings", colour=colours_.get("membrane"),
                          numbers={k: v for k, v in sheet["wings"].items() if k != "kind"}))
    rows.append(plain(f"{sheet.get('finish')} skin", part="body", colour=colours_.get("main")))
    rows.append(plain("whole creature", numbers={"plan": sheet.get("plan"), "size_m": sheet.get("size"),
                                                  **(sheet.get("measures") or {})}, size=lay.get("size")))
    return rows


def scene(sheet):
    """A scene's features from its sheet: the ground and its relief, water, routes, zones, the
    buildings by type, the placed items and furniture, fences, the landmark and what is scattered."""
    rows = [plain(f"{(sheet.get('terrain') or {}).get('kind', 'flat')} ground", numbers=sheet.get("terrain"),
                  size=list(sheet.get("size") or []) + [0.0])]
    water = sheet.get("water") or {}
    for i, r in enumerate(water.get("rivers") or []):
        rows.append(plain("river", numbers={"width": r.get("width"), "depth": r.get("depth")}))
    for lake in water.get("lakes") or []:
        rows.append(plain("lake", numbers={k: lake.get(k) for k in ("radius", "size") if lake.get(k)}))
    if water.get("sea_level") is not None:
        rows.append(plain("sea", numbers={"level": water["sea_level"]}))
    for kind, n in _count_by(sheet.get("routes"), "kind").items():
        rows.append(plain(f"{kind}s" if n > 1 else str(kind), count=n))
    for kind, n in _count_by(sheet.get("zones"), "kind").items():
        rows.append(plain(f"{kind} zone", count=n))
    types = {}
    for b in sheet.get("buildings") or []:
        t = ((b.get("sheet") or {}).get("type") or b.get("type") or "building")
        types[t] = types.get(t, 0) + 1
    for t, n in types.items():
        rows.append(plain(f"{t.replace('_', ' ')} buildings" if n > 1 else t.replace("_", " "), count=n))
    for key in ("items", "furniture", "fences"):
        for it in sheet.get(key) or []:
            if not isinstance(it, dict):
                continue
            what = (it.get("what") or it.get("kind") or it.get("type") or ((it.get("sheet") or {}).get("type"))
                    or (f"{it['style']} fence" if key == "fences" and it.get("style") else key))
            row = find(rows, str(what).replace("_", " "))
            if row:
                row[0]["pieces"] += 1
            else:
                rows.append(plain(str(what).replace("_", " ")))
    lm = sheet.get("landmark")
    if isinstance(lm, dict) and "item" in lm:  # the landmark is one of the placed items, by its number
        try:
            it = (sheet.get("items") or [])[int(lm["item"])]
            rows.append(plain(f"landmark: {str(it.get('kind') or it.get('what')).replace('_', ' ')}"))
        except (IndexError, TypeError, ValueError):
            pass
    elif lm:
        rows.append(plain("landmark: " + str(lm.get("what") or lm.get("kind") if isinstance(lm, dict) else lm)
                          .replace("_", " ")))
    scattered = set()
    for s in list(sheet.get("scatter") or []) + [s for z in sheet.get("zones") or [] for s in z.get("scatter") or []]:
        scattered.add(s.get("what"))
    for what in sorted(w for w in scattered if w):
        rows.append(plain(f"scattered {what}"))
    return rows


def person(sheet):
    """A person's features from the character sheet: the body (age, sex, height, build), the face,
    hair, beard, brows, each garment and shoe with its colour, accessories and the pieces."""
    rows = [plain("body", numbers={k: sheet.get(k) for k in ("age", "sex", "height_cm", "build", "species")
                                   if sheet.get(k) is not None}, colour=(sheet.get("skin") or {}).get("colour")
                  if isinstance(sheet.get("skin"), dict) else None),
            plain("face", numbers={"eyes": sheet.get("eyes")} if sheet.get("eyes") else None)]
    look = sheet.get("look") or sheet
    hair = look.get("hair") or {}
    if hair.get("style") and hair.get("style") != "bald":
        rows.append(plain(f"{hair['style'].replace('_', ' ')} hair", colour=hair.get("colour")))
    for k in ("beard", "moustache"):
        if hair.get(k) and hair.get(k) != "none":
            rows.append(plain(f"{hair[k]} {k}", colour=hair.get("colour")))
    for g in look.get("outfit") or []:
        rows.append(plain(str(g.get("type")).replace("_", " "), colour=g.get("colour"),
                          numbers={k: v for k, v in g.items() if k not in ("type", "colour")} or None))
    for a in look.get("accessories") or []:
        rows.append(plain(str(a.get("type") if isinstance(a, dict) else a).replace("_", " ")))
    for p in sheet.get("pieces") or []:
        rows.append(plain(str(p.get("name")).replace("_", " "), colour=p.get("colour"),
                          numbers={"bone": p.get("bone"), "held": p.get("held"), "about": p.get("about")}))
    return rows


def car(sheet, features_list):
    """A car's features: its body and the details (features) of its sheet."""
    rows = [plain("body", numbers={k: sheet.get(k) for k in ("style", "length", "width", "height", "wheelbase")
                                   if sheet.get(k) is not None}, colour=sheet.get("paint") or sheet.get("colour"))]
    for f in features_list or []:
        rows.append(plain(str(f.get("name")).replace("_", " "), part="body",
                          numbers={k: f.get(k) for k in ("kind", "view") if f.get(k)}))
    rows.append(plain("wheels", count=4, part="wheels"))
    return rows


def mechanism(sheet):
    """A mechanism's features: every part of its sheet with its kind, teeth and module."""
    rows = []
    for p in sheet.get("parts") or []:
        rows.append(plain(str(p.get("name") or p.get("kind")).replace("_", " "), part=p.get("name"),
                          numbers={k: p.get(k) for k in ("kind", "teeth", "module", "radius", "length")
                                   if p.get(k) is not None}))
    return rows


_VOCAB = {}


def vocabulary(name, raws):
    """Every feature name a path's code builds over a set of sample requests (each cleaned by the
    path, so the samples are real sheets): what the path can make at all, known with no Blender."""
    if name in _VOCAB:
        return _VOCAB[name]
    from .. import paths
    path = paths.get(name)
    found = set()
    for raw in raws:
        try:
            sheet, _ = path.clean(dict(raw))
            found.update(r["name"] for r in path.inventory_of(sheet))
        except Exception:
            continue
    _VOCAB[name] = sorted(found)
    return _VOCAB[name]
