"""Where each named feature really is, measured on its pieces as they are built (inside Blender).

A path's builder names groups of pieces with a `feature` word (tools/inventory.py). The part
builders call `record` on every piece object right after it is made, before the pieces of a part
are joined into one mesh, so the box of a feature is the box of its own pieces, not of the part.
The measure step adds `report()` to measure.json as `features`.
"""

_SEEN = {}  # (part, feature, slot) -> {"lo", "hi", "pieces"}


def reset():
    _SEEN.clear()


def record(obj, part, feature, slot=None, offset=(0.0, 0.0, 0.0)):
    """Add one piece object's box (its mesh in world space, plus `offset`) to its feature."""
    if not feature or obj is None or getattr(obj, "type", None) != "MESH":
        return
    mw = obj.matrix_world
    pts = [mw @ v.co for v in obj.data.vertices]
    if not pts:
        return
    lo = [min(p[i] for p in pts) + offset[i] for i in range(3)]
    hi = [max(p[i] for p in pts) + offset[i] for i in range(3)]
    key = (str(part), str(feature), str(slot or ""))
    e = _SEEN.get(key)
    if e is None:
        _SEEN[key] = {"lo": lo, "hi": hi, "pieces": 1}
    else:
        e["lo"] = [min(a, b) for a, b in zip(e["lo"], lo)]
        e["hi"] = [max(a, b) for a, b in zip(e["hi"], hi)]
        e["pieces"] += 1


def report():
    """[{part, name, surface, pieces, lo, hi, size}] in metres."""
    out = []
    for (part, name, slot), e in sorted(_SEEN.items()):
        out.append({"part": part, "name": name, "surface": slot or None, "pieces": e["pieces"],
                    "lo": [round(v, 4) for v in e["lo"]], "hi": [round(v, 4) for v in e["hi"]],
                    "size": [round(b - a, 4) for a, b in zip(e["lo"], e["hi"])]})
    return out
