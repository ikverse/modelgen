"""A stub sheet path for the tests (OBJECTS_PLAN.md, Stage 0): a box of the sheet's size. It is
written exactly as a real path module in modelgen\\paths is, and loaded with paths.discover()."""

from modelgen.paths import SheetError, SheetPath

RANGE = (0.1, 20.0)


def clean(raw):
    if not isinstance(raw, dict):
        raise SheetError("the sheet must be an object")
    out, assumed = {}, []
    for key, default in (("width", 1.0), ("depth", 1.0), ("height", 1.0)):
        value = raw.get(key)
        if value is None:
            value = default
            assumed.append(f"{key} {default} m")
        try:
            value = float(value)
        except (TypeError, ValueError):
            raise SheetError(f"{key} must be a number of metres")
        if not RANGE[0] <= value <= RANGE[1]:
            raise SheetError(f"{key} must be {RANGE[0]} to {RANGE[1]} m")
        out[key] = round(value, 4)
    colour = str(raw.get("colour") or "#8a8f96")
    if len(colour) != 7 or not colour.startswith("#"):
        raise SheetError("colour must be #rrggbb")
    out["colour"] = colour
    return out, assumed


PART = '''from bpy_lib import helpers as h


def build():
    return h.box(({w!r}, {d!r}, {h_!r}), anchor="bottom", name="box")
'''

ASSEMBLY = '''import json
import os


def assemble(parts):
    with open(os.path.join(os.path.dirname(__file__), "path_report.json"), "w", encoding="utf-8") as f:
        json.dump({"made": sorted(parts)}, f)
'''

MATERIALS = '''from bpy_lib import materials as m


def apply(parts):
    m.assign(parts["box"][0], m.matte(color={rgb!r}, roughness=0.7, name="box"))
'''


def scripts(sheet, detail="full"):
    rgb = tuple(round(int(sheet["colour"][i:i + 2], 16) / 255, 3) for i in (1, 3, 5))
    return {"parts/box.py": PART.format(w=sheet["width"], d=sheet["depth"], h_=sheet["height"]),
            "assembly.py": ASSEMBLY, "materials.py": MATERIALS.format(rgb=rgb)}


def checks(sheet, measure, report):
    return {"report_written": {"pass": "box" in (report.get("made") or []),
                               "detail": "the assembly wrote its report" if report else "no report"}}


PATH = SheetPath(
    name="stub_box", family="stub_box", clean=clean, scripts=scripts,
    describe=lambda s: f"a {s['width']:g} x {s['depth']:g} x {s['height']:g} m test box",
    schema=lambda: {"width": "metres, 0.1 to 20", "depth": "metres, 0.1 to 20", "height": "metres, 0.1 to 20",
                    "colour": "#rrggbb"},
    family_entry={"what": "a test box", "words": r"stub ?box(es)?", "budget": 2000},
    size=lambda s: (s["width"], s["depth"], s["height"]), checks=checks,
    kinds=lambda: {"types": ["box"], "styles": ["plain"]}, review="It is a plain box for the tests.")
